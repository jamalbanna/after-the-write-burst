#!/usr/bin/env python3
"""The 19 runs with other settings, against the default settings.   python3 settings_check.py
Compare ratios within a batch, not times across batches: the disk was slightly faster in this one."""
import csv, json, statistics as st
from functools import lru_cache
m=st.median
def f(v,p="{:.2f}"): return f"{p.format(m(v))} ({p.format(min(v))} to {p.format(max(v))})"
@lru_cache(None)
def d(b,e,s,r): return json.load(open(f"results/{b}/{e}__{s}__r{r}/summary.json"))
@lru_cache(None)
def rows(b,e,s,r): return [q for q in csv.DictReader(open(f"results/{b}/{e}__{s}__r{r}/samples.csv")) if q["phase"]=="read" and q["window"]=="10"]
def win(b,e,s,r,o): return [float(q["value"]) for q in rows(b,e,s,r) if q["metric"]==o+"_mean_us"]
tw=lambda b,e,s,r,o: st.mean(win(b,e,s,r,o))
G=[("main","rocksdb-leveled",5),("main","rocksdb-universal",5),("settings","rocksdb-universal25",5),("main","wiredtiger",5),("settings","wiredtiger-4k",3)]
for b,e,n in G:
    R=range(1,n+1); print(f"\n== {e}, {n} repeats")
    S=["just","rested","fresh"] if e!="rocksdb-universal25" else ["rested","fresh"]
    for o in ("scan","get"):
        for s in S: print(f"  {o} {s:7} us",f([tw(b,e,s,r,o) for r in R],"{:.0f}"),"| per run",[round(tw(b,e,s,r,o)) for r in R])
        for s in S[:-1]: print(f"  {o} {s}/fresh, times",f([tw(b,e,s,r,o)/tw(b,e,"fresh",r,o) for r in R],"{:.3f}"))
    W=[d(b,e,s,r) for s in S[:-1] for r in R]
    print("  updates/s",f([v["write_update_count"]/v["write_secs"] for v in W],"{:.0f}"),"rested only",f([d(b,e,"rested",r)["write_update_count"]/d(b,e,"rested",r)["write_secs"] for r in R],"{:.0f}"))
    print("  burst: KB read/update",f([v["write_disk_read_bytes"]/20e6/1e3 for v in W],"{:.1f}"),"written",f([v["write_disk_write_bytes"]/20e6/1e3 for v in W],"{:.1f}"),"MB/s",f([(v["write_disk_read_bytes"]+v["write_disk_write_bytes"])/v["write_secs"]/1e6 for v in W],"{:.0f}"))
    V=[d(b,e,"rested",r) for r in R]
    if "rocks" in e:
        print("  rested: flush+compaction GB, burst and rest",f([(v["write_end_flush_bytes"]-v["load_end_flush_bytes"]+v["write_end_compact_write_bytes"]-v["load_end_compact_write_bytes"]+v.get("rest_disk_write_bytes",0))/1e9 for v in V],"{:.1f}"))
        print("  compaction written during reads GB",[round(v["read_disk_write_bytes"]/1e9,1) for v in V],"sorted runs rested",[v["read_end_sorted_runs"] for v in V],"fresh",[d(b,e,"fresh",r)["read_end_sorted_runs"] for r in R])
        nb=lambda v:v["read_end_cache_miss"]/(v["read_scan_count"]+v["read_get_count"])
        print("  blocks per read, rested/fresh",f([nb(d(b,e,"rested",r))/nb(d(b,e,"fresh",r)) for r in R]))
    print("  size GB rested",f([v["read_db_bytes"]/1e9 for v in V],"{:.1f}"),"fresh",f([d(b,e,"fresh",r)["read_db_bytes"]/1e9 for r in R],"{:.1f}"))
    for s in S: print(f"  reads/s {s}",f([(v["read_scan_count"]+v["read_get_count"])/v["read_secs"] for v in [d(b,e,s,r) for r in R]],"{:.0f}"),"KB read per op",f([v["read_disk_read_bytes"]/(v["read_scan_count"]+v["read_get_count"])/1e3 for v in [d(b,e,s,r) for r in R]],"{:.1f}"))
