#!/usr/bin/env python3
"""When does acting at the shift pay off?   python3 switch_analysis.py results/switch

Rules, fixed before the full-size runs:
- Each action is compared with doing nothing ("just") on the same engine,
  the same updates (repeat) and the same batch of runs.
- The clock starts at the last update, so the time to save, to empty the cache
  and to reopen counts against each option.
- Paid off = the first second from which the total number of reads served stays
  at or above doing nothing until the end of the shorter run.
- Extra disk writes = everything written from the shift to the end of the reads,
  minus the same for doing nothing.
"""
import bisect, csv, glob, json, os, statistics as st, sys
from collections import defaultdict
folder = sys.argv[1]
NAMES = {"rocksdb-leveled": "Leveled", "rocksdb-universal": "Universal"}
ACTIONS = {"just": "do nothing", "cleanup": "clean up fully", "switch": "switch to leveled"}

runs = {}
for f in sorted(glob.glob(os.path.join(folder, "[!f]*__*__r*", "summary.json"))):
    e, s, r = os.path.basename(os.path.dirname(f)).split("__")
    d, ops = json.load(open(f)), defaultdict(float)
    for x in csv.DictReader(open(f.replace("summary.json", "samples.csv"))):
        if x["phase"] == "read" and x["window"] == "1" and x["metric"] in ("get_ops", "scan_ops"):
            ops[int(float(x["t"]))] += float(x["value"])
    before, total, curve = d["save_secs"] + d["cold_secs"], 0, [(0, 0.0)]
    for t in sorted(ops):
        total += ops[t]
        curve.append((t + before, total))
    late = [ops[t] for t in sorted(ops)[-len(ops) // 4:]]
    runs[e, s, r] = dict(d=d, curve=curve, before=before, total=total, late=st.mean(late))

def at(curve, t):  # total reads served t seconds after the last update
    i = bisect.bisect_left(curve, (t, -1))
    if i >= len(curve): return curve[-1][1]
    if i == 0: return 0.0
    (a, x), (b, y) = curve[i - 1], curve[i]
    a = max(a, b - 1)  # the first point is preceded by waiting, not reading
    return x + (y - x) * max(0, t - a) / (b - a)

rows, diffs = [], defaultdict(list)
for (e, s, r), v in runs.items():
    base = runs.get((e, "just", r))
    if not base: continue
    end = int(min(v["curve"][-1][0], base["curve"][-1][0]))
    diff = [at(v["curve"], t) - at(base["curve"], t) for t in range(end + 1)] if s != "just" else [0] * (end + 1)
    paid = None
    if s != "just" and diff[-1] >= 0:
        paid = max((t for t, x in enumerate(diff) if x < 0), default=-1) + 1
    diffs[e, s].append(diff)
    d = v["d"]
    rows.append(dict(engine=e, action=s, repeat=r, reads_total=at(v["curve"], end), reads_vs_nothing_pct=100 * diff[-1] / at(base["curve"], end),
        paid_off_secs=paid, worst_loss_reads=min(diff), late_reads_per_s=v["late"], before_reads_secs=v["before"],
        cleanup_secs=d.get("cleanup_secs"), written_gb=d["read_disk_write_bytes"] / 1e9,
        extra_written_gb=(d["read_disk_write_bytes"] - base["d"]["read_disk_write_bytes"]) / 1e9, db_gb=d["read_db_bytes"] / 1e9,
        scan_p99_us=d["read_scan_p99_us"], get_p99_us=d["read_get_p99_us"], runs_left=d["read_end_sorted_runs"]))
if not rows: sys.exit("no finished pairs of runs")
rows.sort(key=lambda r: (r["engine"], list(ACTIONS).index(r["action"]), r["repeat"]))
with open(os.path.join(folder, "switch.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)

def cell(v, fmt):
    v = [x for x in v if x is not None]
    if not v: return "–"
    m = fmt.format(st.median(v))
    return m if len(v) == 1 else f"{m} ({fmt.format(min(v))} to {fmt.format(max(v))})"
out = [f"# When does acting pay off? `{folder}`\n", "Median, range in brackets.\n",
       "| Policy | Action | Reads served vs nothing | Paid off after (s) | Never paid off | Reads/s at the end | Written after the shift (GB) | Final size (GB) | Cleanup took (s) |",
       "|---|---|---|---|---|---|---|---|---|"]
for e in NAMES:
    for s in ACTIONS:
        g = [r for r in rows if (r["engine"], r["action"]) == (e, s)]
        if not g: continue
        c = lambda k, fmt: cell([r[k] for r in g], fmt)
        no = s == "just"
        out.append(f"| {NAMES[e]} | {ACTIONS[s]} | {'–' if no else c('reads_vs_nothing_pct', '{:+.0f}%')} | {'–' if no else c('paid_off_secs', '{:.0f}')} "
                   f"| {'–' if no else str(sum(r['paid_off_secs'] is None for r in g)) + ' of ' + str(len(g))} | {c('late_reads_per_s', '{:.0f}')} "
                   f"| {c('written_gb', '{:.1f}')} | {c('db_gb', '{:.1f}')} | {c('cleanup_secs', '{:.0f}')} |")
open(os.path.join(folder, "switch.md"), "w").write("\n".join(out) + "\n")
print("\n".join(out))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams.update({"font.size": 9, "pdf.fonttype": 42, "axes.labelcolor": "#666666", "xtick.color": "#666666", "ytick.color": "#666666", "axes.edgecolor": "#cccccc"})
es = [e for e in NAMES if any(k[0] == e and k[1] != "just" for k in diffs)]
fig, axes = plt.subplots(1, len(es), figsize=(3.5 * len(es), 2.9), squeeze=False)
for ax, e in zip(axes[0], es):
    for s, color in (("cleanup", "#257de0"), ("switch", "#f47230")):
        g = diffs.get((e, s))
        if not g: continue
        n = min(map(len, g)); t = range(n)
        cols = [[d[i] / 1e6 for d in g] for i in t]
        ax.plot(t, [st.median(c) for c in cols], color=color, lw=2, label=ACTIONS[s].capitalize())
        ax.fill_between(t, [min(c) for c in cols], [max(c) for c in cols], color=color, alpha=.15, lw=0)
    ax.axhline(0, color="#666666", lw=1); ax.set_xlim(left=0)
    ax.set_title(NAMES[e], fontsize=9, loc="left"); ax.set_xlabel("Seconds since the last update")
    ax.grid(axis="y", color="#eeeeee"); ax.set_axisbelow(True); ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False)
axes[0][0].set_ylabel("Reads served compared\nwith doing nothing (millions)")
fig.tight_layout()
for x in ("png", "pdf"): fig.savefig(os.path.join(folder, f"payoff.{x}"), dpi=200)
