#!/usr/bin/env python3
"""Uneven requests: follow-up numbers used in the paper. Written AFTER seeing the results of skew_check.py,
to explain the spread between repeats, so these are descriptions, not questions fixed in advance."""
import csv, json, statistics as st
from scipy.stats import spearmanr
def d(b, e, s, r): return json.load(open(f"results/{b}/{e}__{s}__r{r}/summary.json"))
def win(b, e, s, r, o): return [(float(q["t"]), float(q["value"])) for q in csv.DictReader(open(f"results/{b}/{e}__{s}__r{r}/samples.csv"))
    if q["phase"] == "read" and q["window"] == "10" and q["metric"] == o]
mean = lambda *a: st.mean(v for _, v in win(*a, "scan_mean_us"))
blocks = lambda v: v["read_end_cache_miss"] / (v["read_scan_count"] + v["read_get_count"])
def f(v, p="{:.1f}"): return f"{p.format(st.median(v))} ({p.format(min(v))} to {p.format(max(v))})"
E = ["rocksdb-leveled", "rocksdb-universal", "rocksdb-universal25"]
print("rested runs: repeat, lasting %, size against fresh %, blocks against fresh %, sorted runs at the end of the reads")
P = []
for e in E:
    for r in range(1, 6):
        a, b = d("skew", e, "rested", r), d("skew", e, "fresh", r)
        x = (100 * (mean("skew", e, "rested", r) / mean("skew", e, "fresh", r) - 1), 100 * (a["read_db_bytes"] / b["read_db_bytes"] - 1), 100 * (blocks(a) / blocks(b) - 1))
        P.append((e, *x)); print(f"  {e[8:]:12} r{r} {x[0]:6.1f} {x[1]:6.1f} {x[2]:6.1f} {a['read_end_sorted_runs']:4.0f}   idle quiet after {a['rest_quiet_at_secs']:.0f} s")
for n, sel in (("all 15", lambda e: True), ("universal, both limits (10)", lambda e: "universal" in e), ("leveled (5)", lambda e: "leveled" in e)):
    Q = [p for p in P if sel(p[0])]
    print(f" Spearman {n}: size {spearmanr([p[1] for p in Q], [p[2] for p in Q]).statistic:.2f}, blocks {spearmanr([p[1] for p in Q], [p[3] for p in Q]).statistic:.2f}")
print("share of the extra scan time removed by rest, %")
for e in E:
    print(" ", e, f([100 * (1 - (mean("skew", e, "rested", r) - mean("skew", e, "fresh", r)) / (mean("skew", e, "just", r) - mean("skew", e, "fresh", r))) for r in range(1, 6)]))
print("no rest: 25% limit against default, same batch, same seed")
n = lambda e, r: d("skew", e, "just", r)["read_scan_count"] + d("skew", e, "just", r)["read_get_count"]
g = [100 * (n(E[2], r) / n(E[1], r) - 1) for r in range(1, 6)]
print("  reads in ten minutes, % more:", f(g), "more in", sum(x > 0 for x in g), "of 5", [round(x, 1) for x in g])
g = [100 * (mean("skew", E[2], "just", r) / mean("skew", E[1], "just", r) - 1) for r in range(1, 6)]
print("  mean scan latency, %:", f(g), [round(x) for x in g])
print("  size after the reads, just written:", {e[8:]: [round(d("skew", e, "just", r)["read_db_bytes"] / 1e9, 1) for r in range(1, 6)] for e in E})
def half(e, r): v = [x for _, x in win("skew", e, "just", r, "scan_mean_us")]; return st.median(v[len(v) // 2:])
def fr(e, r): v = [x for _, x in win("skew", e, "fresh", r, "scan_mean_us")]; return st.median(v[len(v) // 2:])
print("  second half of the reads against fresh, %:", {e[8:]: [round(100 * (half(e, r) / fr(e, r) - 1)) for r in range(1, 6)] for e in E})
# Reads served since the last update. The clock includes the time to save and to empty the cache, as in the other scripts.
def curve(e, r):
    v = d("skew", e, "just", r); off = v["save_secs"] + v["cold_secs"]; c = {}
    for q in csv.DictReader(open(f"results/skew/{e}__just__r{r}/samples.csv")):
        if q["phase"] == "read" and q["window"] == "1" and q["metric"] in ("get_ops", "scan_ops"):
            t = float(q["t"]) + off; c[t] = c.get(t, 0) + float(q["value"])
    out, n = [], 0
    for t in sorted(c): n += c[t]; out.append((t, n))
    return out
def at(c, t): return max([n for u, n in c if u <= t], default=0)
A, B = [{r: curve(e, r) for r in range(1, 6)} for e in (E[2], E[1])]
for t in (60, 120, 180, 300): print(f"  reads served by {t} s, 25% as % of default:", f([100 * at(A[r], t) / max(1, at(B[r], t)) for r in A], "{:.0f}"))
ahead = []
for r in A:
    end = int(min(A[r][-1][0], B[r][-1][0])); behind = [t for t in range(1, end + 1) if at(A[r], t) < at(B[r], t)]
    ahead.append(max(behind, default=0) + 1)
print("  ahead for good after s:", f(ahead, "{:.0f}"), ahead)
for e in E: # the two exceptions: share of reads
    print(" ", e, "reads in ten minutes, just written against fresh %:", f([100 * n(e, r) / (d("skew", e, "fresh", r)["read_scan_count"] + d("skew", e, "fresh", r)["read_get_count"]) for r in range(1, 6)], "{:.0f}"))
