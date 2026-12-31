#!/usr/bin/env python3
"""Paired numbers used in the paper's text.   python3 paper_extra.py"""
import csv, glob, os, statistics as st
from collections import defaultdict
from paper_numbers import D
def c(v,f="{:.0f}"): return f"{f.format(st.median(v))} ({f.format(min(v))} to {f.format(max(v))}) n={len(v)}"
def late(b,e,s,r,m="scan"):
    n=t=0; x=defaultdict(dict)
    for q in csv.DictReader(open(f"results/{b}/{e}__{s}__{r}/samples.csv")):
        if q["phase"]=="read" and q["window"]=="1" and q["metric"] in (m+"_ops",m+"_mean_us"): x[float(q["t"])][q["metric"]]=float(q["value"])
    T=max(x); w=[y for k,y in x.items() if k>T-300 and y.get(m+"_ops")]
    return sum(y[m+"_ops"]*y[m+"_mean_us"] for y in w)/sum(y[m+"_ops"] for y in w)
S,G="read_scan_mean_us","read_get_mean_us"
groups={"leveled main":[("main","rocksdb-leveled")],"leveled endure batch":[("endure","rocksdb-leveled")],"leveled all 10":[("main","rocksdb-leveled"),("endure","rocksdb-leveled")],
 "readtrig":[("main","rocksdb-readtrig")],"universal":[("main","rocksdb-universal")],"endure":[("endure","rocksdb-endure")],"wiredtiger":[("main","wiredtiger")]}
R=[f"r{i}" for i in range(1,6)]
for n,g in groups.items():
    print("\n##",n)
    P=[(b,e,r) for b,e in g for r in R]; v=lambda k,s:[D[b,e,s,r][k] for b,e,r in P]
    for k,l in ((S,"scan"),(G,"get")):
        j,q,f=v(k,"just"),v(k,"rested"),v(k,"fresh")
        print(" ",l,"just/rested/fresh",c(j),"|",c(q),"|",c(f))
        print(" ",l,"just vs fresh, times",c([a/b for a,b in zip(j,f)],"{:.2f}"))
        print(" ",l,"lasting %",c([100*(a/b-1) for a,b in zip(q,f)],"{:.1f}"),"| temporary us",c([a-b for a,b in zip(j,q)]),"| lasting us",c([a-b for a,b in zip(q,f)]))
        if min(a-b for a,b in zip(j,f))>30: print(" ",l,"share removed by rest %",c([100*(a-b)/(a-d) for a,b,d in zip(j,q,f)]))
    J=[late(b,e,"just",r) for b,e,r in P]; Q=[late(b,e,"rested",r) for b,e,r in P]; F=[late(b,e,"fresh",r) for b,e,r in P]
    print("  last 5 min scan just/rested/fresh",c(J),"|",c(Q),"|",c(F),"| just vs rested %",c([100*(a/b-1) for a,b in zip(J,Q)],"{:+.1f}"))
    print("  idle work ended after s",c([D[b,e,"rested",r]["rest_quiet_at_secs"] for b,e,r in P]), "rest written GB",c([D[b,e,"rested",r]["rest_disk_write_bytes"]/1e9 for b,e,r in P],"{:.1f}"))
    nb=lambda x:x["read_end_cache_miss"]/x["read_secs"] if "read_end_cache_miss" in x else x["read_disk_read_bytes"]/1e6/x["read_secs"]
    for s in ("just","rested","fresh"): print("  blocks/s (or MB/s) from disk",s,c([nb(D[b,e,s,r]) for b,e,r in P]))
print("\n## universal just, each repeat: size, runs, last-5-min scan, fresh")
for r in R: print(r,round(D["main","rocksdb-universal","just",r]["read_db_bytes"]/1e9,1),D["main","rocksdb-universal","just",r]["read_end_sorted_runs"],round(late("main","rocksdb-universal","just",r)))
print("\n## Endure vs leveled, same batch, paired")
for s in ("just","rested","fresh"):
    for k,l in ((S,"scan"),(G,"get")): print(s,l,"%",c([100*(D["endure","rocksdb-endure",s,r][k]/D["endure","rocksdb-leveled",s,r][k]-1) for r in R],"{:+.1f}"))
for s in ("just","rested"):
    print(s,"updates/s %",c([100*(D["endure","rocksdb-leveled",s,r]["write_secs"]/D["endure","rocksdb-endure",s,r]["write_secs"]-1) for r in R],"{:+.1f}"))
print("\n## first 10 s of scans after the burst, ms")
for b,e in sorted({x for g in groups.values() for x in g}):
    v=[]
    for r in R:
        for q in csv.DictReader(open(f"results/{b}/{e}__just__{r}/samples.csv")):
            if q["phase"]=="read" and q["window"]=="10" and q["metric"]=="scan_mean_us": v.append(float(q["value"])/1e3); break
    print(b,e,c(v,"{:.1f}"))
