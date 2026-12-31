#!/usr/bin/env python3
"""Turns a results folder into summary.csv, summary.md and graphs.

  python3 analyze.py results/main

Rules, fixed before the main runs:
- Normal speed = median 10-second mean latency in the second half of the
  fresh run of the same engine and repeat.
- Recovered = first moment the latency is within 10% of normal and stays
  there for --hold seconds. The time to save the last updates and empty the cache is added.
- Otherwise the run counts as "not recovered".
- Settled = the same test against the run's own second half, so it shows when
  the run stopped improving, even if it never got back to normal.
- Temporary part = just written minus rested. Lasting part = rested minus fresh.
  Both use the average latency over the whole read phase.
"""
import argparse, csv, glob, json, os, statistics as st
from collections import defaultdict

p = argparse.ArgumentParser()
p.add_argument("folder")
p.add_argument("--tolerance", type=float, default=0.10)
p.add_argument("--hold", type=int, default=60)
a = p.parse_args()

NAMES = {"rocksdb-leveled": "RocksDB leveled", "rocksdb-endure": "RocksDB leveled, Endure", "rocksdb-readtrig": "RocksDB read-triggered",
         "rocksdb-universal": "RocksDB universal", "rocksdb-universal25": "RocksDB universal, 25% space",
         "wiredtiger": "WiredTiger (B-tree)", "wiredtiger-4k": "WiredTiger, 4 KB pages",
         "arce-ontime": "ArceKV, hint on time", "arce-late": "ArceKV, late hint"}
STATES = [("just", "Just written", "#257de0"), ("rested", "Rested", "#f47230"),
          ("fresh", "Fresh", "#00b894")]
OPS = [("scan", "Range scan"), ("get", "Single-key lookup")]

runs = {}
for f in sorted(glob.glob(os.path.join(a.folder, "*", "summary.json"))):
    d = os.path.dirname(f)
    engine, state, rep = os.path.basename(d).split("__")
    series = defaultdict(list)
    with open(os.path.join(d, "samples.csv")) as fh:
        for r in csv.DictReader(fh):
            if r["phase"] == "read" and r["window"] == "10":
                series[r["metric"]].append((float(r["t"]), float(r["value"])))
    runs[engine, state, rep] = (json.load(open(f)), series)
if not runs:
    raise SystemExit("no finished runs found")
engines = [e for e in NAMES if any(k[0] == e for k in runs)]
reps = sorted({k[2] for k in runs})

def before_reads(s):
    # In "just", saving the last updates also delays the first read.
    save = s.get("save_secs", 0) if s["state"] == "just" else 0
    return s["cold_secs"] + save

def recovery(run, normal):
    s, series = run
    pts, need = series, max(1, a.hold // 10)
    for i in range(len(pts) - need + 1):
        if all(v <= normal * (1 + a.tolerance) for _, v in pts[i:i + need]):
            return pts[i][0] - 10 + before_reads(s)
    return None

rows = []
for e in engines:
    for op, _ in OPS:
        for rep in reps:
            fresh = runs.get((e, "fresh", rep))
            normal = None
            if fresh and fresh[1][op + "_mean_us"]:
                v = [y for _, y in fresh[1][op + "_mean_us"]]
                normal = st.median(v[len(v) // 2:])
            for state, _, _ in STATES:
                r = runs.get((e, state, rep))
                if not r:
                    continue
                s, series = r
                rec = recovery((s, series[op + "_mean_us"]), normal) if normal else None
                own = [y for _, y in series[op + "_mean_us"]]
                settle = recovery((s, series[op + "_mean_us"]), st.median(own[len(own) // 2:])) if own else None
                rows.append(dict(engine=e, op=op, state=state, repeat=rep,
                    mean_us=s[f"read_{op}_mean_us"], p99_us=s[f"read_{op}_p99_us"],
                    p999_us=s[f"read_{op}_p999_us"], count=s[f"read_{op}_count"],
                    normal_us=normal, recovery_secs=rec, settle_secs=settle, before_reads_secs=before_reads(s),
                    read_phase_disk_write_mb=s["read_disk_write_bytes"] / 1e6,
                    db_gb=s["read_db_bytes"] / 1e9,
                    read_triggered=s.get("read_end_read_triggered_compactions")))
with open(os.path.join(a.folder, "summary.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)

def pick(e, op, state, col):
    return [r[col] for r in rows if (r["engine"], r["op"], r["state"]) == (e, op, state)]
def cell(v, fmt="{:.0f}"):
    v = [x for x in v if x is not None]
    if not v: return "–"
    m = fmt.format(st.median(v))
    return m if len(v) == 1 else f"{m} ({fmt.format(min(v))}–{fmt.format(max(v))})"

with open(os.path.join(a.folder, "summary.md"), "w") as f:
    f.write(f"# Results from `{a.folder}`\n\nMedian over {len(reps)} repeat(s), range in brackets. "
            "Latency in microseconds.\n")
    for op, title in OPS:
        f.write(f"\n## {title}\n\n| Engine | Just written | Rested | Fresh | Temporary part | Lasting part "
                "| Just written: settled (s) | Just written: recovered (s) | Not recovered |\n|---|---|---|---|---|---|---|---|---|\n")
        for e in engines:
            m = {s: {r["repeat"]: r["mean_us"] for r in rows
                     if (r["engine"], r["op"], r["state"]) == (e, op, s)} for s, _, _ in STATES}
            tmp = [m["just"][r] - m["rested"][r] for r in reps if r in m["just"] and r in m["rested"]]
            last = [m["rested"][r] - m["fresh"][r] for r in reps if r in m["rested"] and r in m["fresh"]]
            rec = [r["recovery_secs"] for r in rows if (r["engine"], r["op"], r["state"]) == (e, op, "just")
                   and r["normal_us"]]
            f.write(f"| {NAMES[e]} | " + " | ".join(cell(list(m[s].values())) for s, _, _ in STATES)
                    + f" | {cell(tmp, '{:+.0f}')} | {cell(last, '{:+.0f}')} "
                    f"| {cell(pick(e, op, 'just', 'settle_secs'))} | {cell(rec)} "
                    f"| {sum(x is None for x in rec)} of {len(rec)} |\n")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams.update({"font.size": 9, "text.color": "#191919", "axes.labelcolor": "#666666",
    "xtick.color": "#666666", "ytick.color": "#666666", "axes.edgecolor": "#cccccc", "pdf.fonttype": 42})
for op, title in OPS:
    fig, axes = plt.subplots(1, len(engines), figsize=(2.6 * len(engines) + .6, 2.9), squeeze=False)
    for ax, e in zip(axes[0], engines):
        for state, label, color in STATES:
            by_t = defaultdict(list)
            for rep in reps:
                if (e, state, rep) in runs:
                    for t, v in runs[e, state, rep][1][op + "_mean_us"]:
                        by_t[t].append(v)
            if not by_t: continue
            t = sorted(by_t)
            ax.plot(t, [st.median(by_t[x]) for x in t], color=color, lw=2, label=label)
            if len(reps) > 1:
                ax.fill_between(t, [min(by_t[x]) for x in t], [max(by_t[x]) for x in t],
                                color=color, alpha=.15, lw=0)
        ax.set_title(NAMES[e], fontsize=9, loc="left")
        ax.set_ylim(0, ax.get_ylim()[1]); ax.set_xlim(left=0)
        ax.grid(axis="y", color="#eeeeee"); ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_xlabel("Seconds since reads began")
    axes[0][0].set_ylabel(f"{title}, mean latency (µs)")
    h, l = axes[0][0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=3, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, .92))
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(a.folder, f"recovery_{op}.{ext}"), dpi=200)
    plt.close(fig)
print(open(os.path.join(a.folder, "summary.md")).read())
