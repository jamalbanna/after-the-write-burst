#!/usr/bin/env python3
"""Checks made after the internal review of 27 Dec 2026.   python3 review_check.py"""
import csv, statistics as st
from functools import lru_cache
from scipy.stats import spearmanr
from paper_numbers import D
R=[f"r{i}" for i in range(1,6)]; m=st.median
def f(v,p="{:.2f}"): return f"{p.format(m(v))} ({p.format(min(v))} to {p.format(max(v))})"
@lru_cache(None)
def win(b,e,s,r,metric,w="10"):
    return [float(q["value"]) for q in csv.DictReader(open(f"results/{b}/{e}__{s}__{r}/samples.csv")) if q["phase"]=="read" and q["window"]==w and q["metric"]==metric]
tw=lambda b,e,s,r,o="scan": st.mean(win(b,e,s,r,o+"_mean_us"))
print("1. each 10 s window weighted equally, us")
for o in ("scan","get"):
  for b,e in (("main","rocksdb-leveled"),("main","rocksdb-readtrig"),("main","rocksdb-universal"),("main","wiredtiger"),("endure","rocksdb-leveled"),("endure","rocksdb-endure")):
    j,q,z=([tw(b,e,s,r,o) for r in R] for s in ("just","rested","fresh"))
    print(o,b,e,"just",f(j,"{:.0f}"),"rested",f(q,"{:.0f}"),"fresh",f(z,"{:.0f}"),"| lasting %",f([100*(a/c-1) for a,c in zip(q,z)],"{:.1f}"),"| share removed %",f([100*(a-c)/(a-d) for a,c,d in zip(j,q,z)],"{:.0f}") if "wired" not in e else "")
U=20e6*1016/1e9
print("\n2/9/16. burst traffic")
for e in ("rocksdb-leveled","rocksdb-readtrig","rocksdb-universal","wiredtiger"):
    V=[D["main",e,"just",r] for r in R]
    rd=[v["write_disk_read_bytes"]/v["write_secs"]/1e6 for v in V]; wr=[v["write_disk_write_bytes"]/v["write_secs"]/1e6 for v in V]
    print(e,"read MB/s",f(rd,"{:.0f}"),"write",f(wr,"{:.0f}"),"sum",f([a+b for a,b in zip(rd,wr)],"{:.0f}"),"sum less log",f([a+b-20.7e3/v["write_secs"] for a,b,v in zip(rd,wr,V)],"{:.0f}"),
     "KB read/update",f([v["write_disk_read_bytes"]/20e6/1e3 for v in V],"{:.1f}"),"KB written/update",f([v["write_disk_write_bytes"]/20e6/1e3 for v in V],"{:.1f}"),"stall s",f([v.get("write_end_stall_micros",0)/1e6 for v in V],"{:.0f}"))
    if "rocks" in e: print("   flush+compaction per byte of updates, burst to end of reads",f([((v["write_end_flush_bytes"]-v["load_end_flush_bytes"]+v["write_end_compact_write_bytes"])+v["read_disk_write_bytes"])/1e9/U for v in V]))
print("\n6. lasting % of the 15 rested runs with ratio 10, sorted")
P=[(b,e,r) for b,e in (("main","rocksdb-leveled"),("main","rocksdb-readtrig"),("endure","rocksdb-leveled")) for r in R]
S="read_scan_mean_us"; L={p:100*(D[p[0],p[1],"rested",p[2]][S]/D[p[0],p[1],"fresh",p[2]][S]-1) for p in P}
print(sorted((round(v),p[0]+"/"+p[1][8:]+"/"+p[2]) for p,v in L.items()))
nb=lambda v:v["read_end_cache_miss"]/(v["read_scan_count"]+v["read_get_count"])
def xy(ps): return [nb(D[b,e,"rested",r])/nb(D[b,e,"fresh",r]) for b,e,r in ps],[D[b,e,"rested",r][S]/D[b,e,"fresh",r][S] for b,e,r in ps]
bad=("main","rocksdb-readtrig","r3"); E=[("endure","rocksdb-endure",r) for r in R]; N=[("main","rocksdb-universal",r) for r in R]
print("\n7/8. correlations")
for n,ps in (("ratio 10",P),("ratio 10 without r3",[p for p in P if p!=bad]),("leveled",P+E),("leveled without r3",[p for p in P+E if p!=bad]),("all",P+E+N),("all without r3",[p for p in P+E+N if p!=bad])): print(n,len(ps),round(spearmanr(*xy(ps)).statistic,2))
def late(b,e,s,r): return m(win(b,e,s,r,"scan_mean_us")[-30:])
print("\n5. leveled after the same burst, last 5 min of 30, vs full compaction: ",f([100*(late("switch","rocksdb-leveled","just",r)/late("switch","rocksdb-leveled","cleanup",r)-1) for r in R],"{:.0f}"),"%  cleaned us",f([late("switch","rocksdb-leveled","cleanup",r) for r in R],"{:.0f}"),"nothing us",f([late("switch","rocksdb-leveled","just",r) for r in R],"{:.0f}"))
print("universal",f([late("switch","rocksdb-universal","just",r)/late("switch","rocksdb-universal","cleanup",r) for r in R]))
print("\ncpu seconds field?",[k for k in D["main","rocksdb-leveled","just","r1"] if "cpu" in k])
print("\nA. Endure vs leveled, windows weighted equally")
for s in ("just","rested","fresh"):
    for o in ("scan","get"): print(s,o,f([100*(tw("endure","rocksdb-endure",s,r,o)/tw("endure","rocksdb-leveled",s,r,o)-1) for r in R],"{:+.1f}"))
print("B. lasting %, all ten leveled runs",[f([100*(tw(b,"rocksdb-leveled","rested",r,o)/tw(b,"rocksdb-leveled","fresh",r,o)-1) for b in ("main","endure") for r in R],"{:.1f}") for o in ("scan","get")])
gap=[(abs(100*(tw(b,e,"rested",r)/tw(b,e,"fresh",r)-D[b,e,"rested",r][S]/D[b,e,"fresh",r][S])),b,e,r) for b,e,r in P+E+N]; print("C. largest change from the averaging method, points",sorted(gap)[-3:])
print("D. bytes to data files per byte of updates")
for e in ("rocksdb-leveled","rocksdb-readtrig","rocksdb-universal"):
    print(e,f([(v["write_end_flush_bytes"]-v["load_end_flush_bytes"]+v["write_end_compact_write_bytes"]-v["load_end_compact_write_bytes"]+v["read_disk_write_bytes"])/1e9/U for v in [D["main",e,"just",r] for r in R]]))
print("E. just/fresh",{e:f([tw("main",e,"just",r)/tw("main",e,"fresh",r) for r in R],"{:.1f}") for e in ("rocksdb-leveled","rocksdb-readtrig","rocksdb-universal")})
w=[max(abs(tw("main","wiredtiger",a,r,o)/tw("main","wiredtiger",b,r,o)-1)*100 for a in("just","rested") for b in("rested","fresh") if a!=b) for r in R for o in("scan","get")]; print("F. WiredTiger largest gap %",round(max(w),2))
