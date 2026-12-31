#!/usr/bin/env python3
"""Universal at a 25% space limit right after the burst, against the default limit.   python3 just25_check.py
Written before the runs finished. Rules for settling and recovering are the ones in analyze.py."""
import csv, json, os, statistics as st, sys
from functools import lru_cache
m = st.median
def f(v, p="{:.2f}"):
    if None in v: return f"{sum(x is not None for x in v)} of {len(v)}: {v}"
    return f"{p.format(m(v))} ({p.format(min(v))} to {p.format(max(v))})"
@lru_cache(None)
def d(b, e, s, r): return json.load(open(f"results/{b}/{e}__{s}__r{r}/summary.json"))
@lru_cache(None)
def rows(b, e, s, r): return [q for q in csv.DictReader(open(f"results/{b}/{e}__{s}__r{r}/samples.csv")) if q["phase"] == "read"]
def win(b, e, s, r, o): return [(float(q["t"]), float(q["value"])) for q in rows(b, e, s, r) if q["window"] == "10" and q["metric"] == o + "_mean_us"]
def mean(*a): return st.mean(v for _, v in win(*a))
def half(*a): v = [x for _, x in win(*a)]; return m(v[len(v) // 2:])
def before(*a): return d(*a)["save_secs"] + d(*a)["cold_secs"]
def reached(b, e, r, o, normal):  # first moment within 10% of normal for 60 s, counted from the last update
    w = win(b, e, "just", r, o)
    for i in range(len(w) - 5):
        if all(v <= 1.1 * normal for _, v in w[i:i + 6]): return w[i][0] - 10 + before(b, e, "just", r)
def curve(b, e, s, r):  # reads served by each second after the last update
    ops = {}
    for q in rows(b, e, s, r):
        if q["window"] == "1" and q["metric"] in ("get_ops", "scan_ops"): ops[float(q["t"])] = ops.get(float(q["t"]), 0) + float(q["value"])
    tot, c, b0 = 0, {}, before(b, e, s, r) if s == "just" else 0
    for t in sorted(ops): tot += ops[t]; c[round(t + b0)] = tot
    return c
U, V = ("main", "main", "rocksdb-universal"), ("settings-just", "settings", "rocksdb-universal25")
have = [r for r in range(1, 6) if os.path.exists(f"results/settings-just/{V[2]}__just__r{r}/summary.json")]
for (bj, bo, e), R in ((U, range(1, 6)), (V, have)):
    print(f"\n== {e}: just from {bj}, rested and fresh from {bo}, repeats {list(R)}")
    if not R: continue
    for o in ("scan", "get"):
        J, S, F = [[mean(b, e, s, r, o) for r in R] for b, s in ((bj, "just"), (bo, "rested"), (bo, "fresh"))]
        print(f" {o} us: just {f(J, '{:.0f}')} rested {f(S, '{:.0f}')} fresh {f(F, '{:.0f}')}")
        print(f"   just/fresh {f([a / b for a, b in zip(J, F)])}  removed by rest % {f([100 * (a - b) / (a - c) for a, b, c in zip(J, S, F)], '{:.0f}')}")
        print(f"   level at the end (second half) just/fresh {f([half(bj, e, 'just', r, o) / half(bo, e, 'fresh', r, o) for r in R])} just/rested {f([half(bj, e, 'just', r, o) / half(bo, e, 'rested', r, o) for r in R])}")
        print(f"   settled s {f([reached(bj, e, r, o, half(bj, e, 'just', r, o)) for r in R], '{:.0f}')}")
        print(f"   recovered s {f([reached(bj, e, r, o, half(bo, e, 'fresh', r, o)) for r in R], '{:.0f}')}")
        print(f"   first window ms {f([win(bj, e, 'just', r, o)[0][1] / 1e3 for r in R], '{:.1f}')}")
    D = [d(bj, e, "just", r) for r in R]
    print(" reads/s", f([(v["read_scan_count"] + v["read_get_count"]) / v["read_secs"] for v in D], "{:.0f}"), "p99 scan ms", f([v["read_scan_p99_us"] / 1e3 for v in D], "{:.1f}"))
    print(" updates/s", f([v["write_update_count"] / v["write_secs"] for v in D], "{:.0f}"), "written during reads GB", f([v["read_disk_write_bytes"] / 1e9 for v in D], "{:.1f}"))
    print(" written per byte of updates", f([(v["write_disk_write_bytes"] + v["read_disk_write_bytes"]) / (20e6 * 1016) for v in D]), "size GB", f([v["read_db_bytes"] / 1e9 for v in D], "{:.1f}"))
if have:
    print("\n== 25% against the default, both right after the burst, same seeds, different days")
    A = {r: curve("settings-just", V[2], "just", r) for r in have}; B = {r: curve("main", U[2], "just", r) for r in have}
    end = {r: min(max(A[r]), max(B[r])) for r in have}
    at = lambda c, t: c[max(k for k in c if k <= t)] if min(c) <= t else 0
    for t in (60, 120, 180, 300, 600): print(f" reads served by {t} s, 25%/default", f([at(A[r], min(t, end[r])) / max(1, at(B[r], min(t, end[r]))) for r in have]))
    ahead = []
    for r in have:
        behind = [t for t in range(1, end[r] + 1) if at(A[r], t) < at(B[r], t)]
        ahead.append(None if behind and behind[-1] == end[r] else (behind[-1] + 1 if behind else 0))
    print(" ahead for good after s", ahead)
    for o in ("scan", "get"): print(f" {o} ten-minute mean, 25%/default", f([mean("settings-just", V[2], "just", r, o) / mean("main", U[2], "just", r, o) for r in have]))
    print("\n ten-second windows, scan ms, per run"); [print("  r%d" % r, [round(v / 1e3, 1) for _, v in win("settings-just", V[2], "just", r, "scan")]) for r in have]
