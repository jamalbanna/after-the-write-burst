#!/usr/bin/env python3
"""Recomputes the claims in the paper's prose, separately from the tables.   python3 paper_check.py"""
import csv, statistics as st
from paper_numbers import D
R=[f"r{i}" for i in range(1,6)]; m=st.median; S,G="read_scan_mean_us","read_get_mean_us"
A={}
for f in ("results/main/summary.csv",):
    for r in csv.DictReader(open(f)): A[r["engine"],r["op"],r["state"],r["repeat"]]=r
def L(b,e,k): return [100*(D[b,e,"rested",r][k]/D[b,e,"fresh",r][k]-1) for r in R]
rng=lambda v,f=1:(round(m(v),f),round(min(v),f),round(max(v),f))
print("lasting scans",{e:rng(L("main",e,S)) for e in("rocksdb-leveled","rocksdb-readtrig","rocksdb-universal","wiredtiger")})
print("lasting gets",{e:rng(L("main",e,G)) for e in("rocksdb-leveled","rocksdb-readtrig","rocksdb-universal","wiredtiger")})
print("10 repeats scan/get",rng(L("main","rocksdb-leveled",S)+L("endure","rocksdb-leveled",S)),rng(L("main","rocksdb-leveled",G)+L("endure","rocksdb-leveled",G)))
wt=[abs(D["main","wiredtiger",a,r][k]/D["main","wiredtiger",b,r][k]-1)*100 for r in R for k in(S,G) for a in("just","rested") for b in("rested","fresh") if a!=b]
print("WiredTiger largest pair gap %",round(max(wt),2),"KB/op",{round(D["main","wiredtiger",s,r]["read_disk_read_bytes"]/1024/(D["main","wiredtiger",s,r]["read_scan_count"]+D["main","wiredtiger",s,r]["read_get_count"]),2) for s in("just","rested","fresh") for r in R})
print("burst minutes",{e:rng([D["main",e,s,r]["write_secs"]/60 for s in("just","rested") for r in R]) for e in("rocksdb-leveled","rocksdb-readtrig","rocksdb-universal","wiredtiger")})
print("WT/leveled updates",round(35772/4428,2),"universal/WT",round(29305/4428,2))
print("settle/recover",{(e,o):[ [round(float(x)) if x else None for x in (A[e,o,"just",r][c] for r in R)] for c in("settle_secs","recovery_secs")] for e in("rocksdb-leveled","rocksdb-readtrig","rocksdb-universal") for o in("scan","get")})
print("rested runs recovered scans",[ (e,r,A[e,"scan","rested",r]["recovery_secs"]) for e in("rocksdb-leveled","rocksdb-readtrig","rocksdb-universal") for r in R if A[e,"scan","rested",r]["recovery_secs"]])
print("read-triggered",[(s,r,D["main","rocksdb-readtrig",s,r]["read_end_read_triggered_compactions"],round(D["main","rocksdb-readtrig",s,r]["read_disk_write_bytes"]/1e9,1)) for s in("just","rested","fresh") for r in R])
print("fresh runs count",{(b,e):[D[b,e,"fresh",r]["read_end_sorted_runs"] for r in R] for b,e in(("main","rocksdb-leveled"),("main","rocksdb-universal"),("endure","rocksdb-endure"))})
print("rested size universal",rng([D["main","rocksdb-universal","rested",r]["read_db_bytes"]/1e9 for r in R]))
bl=[D[b,e,s,r]["read_end_cache_miss"]/600 for b,e in(("main","rocksdb-leveled"),("main","rocksdb-readtrig"),("main","rocksdb-universal"),("endure","rocksdb-leveled"),("endure","rocksdb-endure")) for s in("rested","fresh") for r in R]; print("blocks/s rested+fresh",rng(bl,0))
sw={(r["engine"],r["action"],r["repeat"]):r for r in csv.DictReader(open("results/switch/switch.csv"))}
print("extra GB leveled cleanup",rng([float(sw["rocksdb-leveled","cleanup",r]["extra_written_gb"]) for r in R]))
print("scan just per-run ratios",{e:rng([D["main",e,"just",r][S]/D["main",e,"fresh",r][S] for r in R],2) for e in("rocksdb-leveled","rocksdb-readtrig","rocksdb-universal")})
