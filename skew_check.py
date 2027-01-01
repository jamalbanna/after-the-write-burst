#!/usr/bin/env python3
"""The three states with uneven (Zipfian 0.99) requests.   python3 skew_check.py [batch]
Written before any full-size result; tested on the main batch, whose answers are known.
Rules for settling and recovering are the ones in analyze.py."""
import csv, json, os, statistics as st, sys
from functools import lru_cache
B = sys.argv[1] if len(sys.argv) > 1 else "skew"
ENG = ["rocksdb-leveled", "rocksdb-universal", "rocksdb-universal25", "wiredtiger"]
m = st.median
def f(v, p="{:.2f}"):
    if not v: return "no runs"
    if None in v: return f"{sum(x is not None for x in v)} of {len(v)}: {[None if x is None else round(x) for x in v]}"
    return f"{p.format(m(v))} ({p.format(min(v))} to {p.format(max(v))})"
@lru_cache(None)
def d(e, s, r): return json.load(open(f"results/{B}/{e}__{s}__r{r}/summary.json"))
@lru_cache(None)
def win(e, s, r, o):
    return [(float(q["t"]), float(q["value"])) for q in csv.DictReader(open(f"results/{B}/{e}__{s}__r{r}/samples.csv"))
            if q["phase"] == "read" and q["window"] == "10" and q["metric"] == o + "_mean_us"]
def mean(*a): return st.mean(v for _, v in win(*a))
def half(*a): v = [x for _, x in win(*a)]; return m(v[len(v) // 2:])
def reached(e, r, o, normal):  # within 10% of normal for 60 s, counted from the last update
    w = win(e, "just", r, o)
    for i in range(len(w) - 5):
        if all(v <= 1.1 * normal for _, v in w[i:i + 6]): return w[i][0] - 10 + d(e, "just", r)["save_secs"] + d(e, "just", r)["cold_secs"]
def reps(e): return [r for r in range(1, 6) if all(os.path.exists(f"results/{B}/{e}__{s}__r{r}/summary.json") for s in ("just", "rested", "fresh"))]
last, resc = {}, {}
for e in ENG:
    R = reps(e)
    print(f"\n== {B} {e}: repeats {R}")
    if not R: continue
    for o in ("scan", "get"):
        J, S, F = [[mean(e, s, r, o) for r in R] for s in ("just", "rested", "fresh")]
        L = [100 * (a / b - 1) for a, b in zip(S, F)]
        if o == "scan": last[e], resc[e] = dict(zip(R, L)), dict(zip(R, S))
        print(f" {o} us: just {f(J, '{:.0f}')} rested {f(S, '{:.0f}')} fresh {f(F, '{:.0f}')}")
        print(f"   just/fresh {f([a / b for a, b in zip(J, F)])}  lasting % {f(L, '{:.1f}')}  slower than fresh in {sum(x > 0 for x in L)} of {len(L)}")
        print(f"   settled s {f([reached(e, r, o, half(e, 'just', r, o)) for r in R], '{:.0f}')}  recovered s {f([reached(e, r, o, half(e, 'fresh', r, o)) for r in R], '{:.0f}')}")
        print(f"   first window ms {f([win(e, 'just', r, o)[0][1] / 1e3 for r in R], '{:.1f}')}")
    W, Q = [d(e, "just", r) for r in R], [d(e, "rested", r) for r in R]
    for s in ("just", "rested", "fresh"):
        D = [d(e, s, r) for r in R]
        print(f" reads/s {s} {f([(v['read_scan_count'] + v['read_get_count']) / v['read_secs'] for v in D], '{:.0f}')}  p99 scan ms {f([v['read_scan_p99_us'] / 1e3 for v in D], '{:.1f}')}  size GB {f([v['read_db_bytes'] / 1e9 for v in D], '{:.1f}')}")
    print(" updates/s", f([v["write_update_count"] / v["write_secs"] for v in W], "{:.0f}"), " written per byte of updates, burst to end", f([(v["write_disk_write_bytes"] + v["read_disk_write_bytes"]) / (20e6 * 1016) for v in W]))
    print(" idle work ended after s", f([v["rest_quiet_at_secs"] for v in Q], "{:.0f}"), " written while idle GB", f([v["rest_disk_write_bytes"] / 1e9 for v in Q], "{:.1f}"))
    if "read_end_cache_miss" in Q[0]:
        blocks = lambda s, r: d(e, s, r)["read_end_cache_miss"] / (d(e, s, r)["read_scan_count"] + d(e, s, r)["read_get_count"])
        print(" blocks fetched per read, rested/fresh", f([blocks("rested", r) / blocks("fresh", r) for r in R]))
print("\n== The questions fixed in advance (scans, pairs with the same seed)")
def pairs(a, b, t):
    R = [r for r in last.get(a, {}) if r in last.get(b, {})]
    if R: print(f" {t}: larger in {sum(last[a][r] > last[b][r] for r in R)} of {len(R)} pairs, difference in points {f([last[a][r] - last[b][r] for r in R], '{:.0f}')}")
pairs("rocksdb-universal", "rocksdb-leveled", "lasting slowdown, default universal against leveled")
pairs("rocksdb-universal", "rocksdb-universal25", "lasting slowdown, default universal against the 25% limit")
