#!/usr/bin/env python3
"""Paired details behind just25_check.py, written after its results were seen.   python3 just25_extra.py"""
import contextlib, io
with contextlib.redirect_stdout(io.StringIO()):
    exec(open("just25_check.py").read())
R = range(1, 6); E, G = V[2], U[2]
print("same-seed pairs, 25% / default, both just written")
for o in ("scan", "get"):
    print(f" {o} ten-minute mean", [round(mean("settings-just", E, "just", r, o) / mean("main", G, "just", r, o), 2) for r in R])
    print(f" {o} mean over operations us, 25% then default", [[round(d(b, e, "just", r)[f"read_{o}_mean_us"]) for r in R] for b, e in (("settings-just", E), ("main", G))])
    for b, bo, e in (("settings-just", "settings", E), ("main", "main", G)):
        print(f"  settled {e}", [round(reached(b, e, r, o, half(b, e, "just", r, o))) for r in R], "second half us", [round(half(b, e, "just", r, o)) for r in R], "fresh", [round(half(bo, e, "fresh", r, o)) for r in R])
for t in (60, 120, 180, 240, 300, 600): print(f" reads served by {t} s", [round(at(A[r], min(t, end[r])) / max(1, at(B[r], min(t, end[r]))), 2) for r in R])
print(" largest number of reads behind", [max(0, max(at(B[r], t) - at(A[r], t) for t in range(1, end[r] + 1))) for r in R], "at s", [max(range(1, end[r] + 1), key=lambda t: at(B[r], t) - at(A[r], t)) for r in R])
print("reads served in the first 180 s: 25%", [at(A[r], 180) for r in R], "default", [at(B[r], 180) for r in R])
print("per run: end size GB, runs, compactions during reads, GB read / written by the process during reads, blocks per read")
for b, e, s in (("settings-just", E, "just"), ("settings", E, "rested"), ("settings", E, "fresh"), ("main", G, "just"), ("drift-2", G, "just")):
    for r in (R if b != "drift-2" else [1]):
        q = d(b, e, s, r); n = q["read_get_count"] + q["read_scan_count"]
        pre = "rest_end" if s == "rested" else "write_end" if s == "just" else "load_end"
        print(f"  {b:13s} {e:20s} {s:6s} r{r} {q['read_db_bytes']/1e9:5.1f} runs {q['read_end_sorted_runs']} files {q['read_end_files']} L0 {q['read_end_l0_files']}"
              f" comp {q['read_end_compactions']} (before {q.get(pre+'_compactions')}) R {q['read_disk_read_bytes']/1e9:.1f} W {q['read_disk_write_bytes']/1e9:.1f}"
              f" reads/s {n/q['read_secs']:.0f} scan2nd {half(b,e,s,r,'scan'):.0f} blocks/read {(q['read_end_cache_miss']-q.get(pre+'_cache_miss',0))/n:.2f} upd/s {q['write_update_count']/q['write_secs'] if q.get('write_secs') else 0:.0f}"
              f" burst GB after {q.get('write_db_bytes',0)/1e9:.1f}")
print("drift-2 default just r1: scan mean", round(mean("drift-2", G, "just", 1, "scan")), "get mean", round(mean("drift-2", G, "just", 1, "get")), "settled", round(reached("drift-2", G, 1, "scan", half("drift-2", G, "just", 1, "scan"))))
C = curve("drift-2", G, "just", 1); print(" same-day pair, reads served 25%/default", {t: round(at(A[1], t) / at(C, t), 2) for t in (60, 120, 180, 300, 600)})
print("written per byte of updates, 25%/default pairs", [round((d("settings-just", E, "just", r)["write_disk_write_bytes"] + d("settings-just", E, "just", r)["read_disk_write_bytes"]) / (d("main", G, "just", r)["write_disk_write_bytes"] + d("main", G, "just", r)["read_disk_write_bytes"]), 3) for r in R])
