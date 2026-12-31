#!/usr/bin/env python3
"""Every number used in the paper, straight from the raw run files.   python3 paper_numbers.py"""
import json, glob, re, statistics as st
D={}
for f in glob.glob("results/*/*__*__r*/summary.json"):
    m=re.match(r"results/(main|endure|switch)/(.+?)__(\w+?)__(r\d)/",f)
    if m: D[m.groups()]=json.load(open(f))
def g(b,e,s,fn): return [fn(v) for (B,E,S,r),v in sorted(D.items()) if (B,E,S)==(b,e,s)]
def c(v,f="{:.0f}"): return f"{f.format(st.median(v))} ({f.format(min(v))}-{f.format(max(v))})" if v else "-"
U=20e6*1016
F=dict(
 scan_us=(lambda v:v["read_scan_mean_us"],"{:.0f}"), get_us=(lambda v:v["read_get_mean_us"],"{:.0f}"),
 scan_p99_ms=(lambda v:v["read_scan_p99_us"]/1e3,"{:.2f}"), get_p99_ms=(lambda v:v["read_get_p99_us"]/1e3,"{:.2f}"),
 scan_p999_ms=(lambda v:v["read_scan_p999_us"]/1e3,"{:.1f}"),get_p999_ms=(lambda v:v["read_get_p999_us"]/1e3,"{:.1f}"),
 reads_s=(lambda v:(v["read_scan_count"]+v["read_get_count"])/v["read_secs"],"{:.0f}"),
 size_end=(lambda v:v["read_db_bytes"]/1e9,"{:.1f}"), size_afterwrite=(lambda v:v.get("write_db_bytes",0)/1e9,"{:.1f}"),
 upd_s=(lambda v:v["write_update_count"]/v["write_secs"] if v.get("write_secs") else 0,"{:.0f}"),
 upd_p99_ms=(lambda v:v.get("write_update_p99_us",0)/1e3,"{:.2f}"),
 stall_s=(lambda v:v.get("write_end_stall_micros",0)/1e6,"{:.0f}"),
 wamp=(lambda v:(v.get("write_disk_write_bytes",0)+v.get("rest_disk_write_bytes",0)+v["read_disk_write_bytes"])/U,"{:.2f}"),
 written_read_gb=(lambda v:v["read_disk_write_bytes"]/1e9,"{:.1f}"),
 pend_gb=(lambda v:v.get("write_end_pending_compaction_bytes",0)/1e9,"{:.1f}"),
 runs_w=(lambda v:v.get("write_end_sorted_runs",0),"{:.0f}"),runs_e=(lambda v:v.get("read_end_sorted_runs",0),"{:.0f}"),
 rest_s=(lambda v:v.get("rest_secs",0),"{:.0f}"), save_s=(lambda v:v.get("save_secs",0),"{:.1f}"), cold_s=(lambda v:v.get("cold_secs",0),"{:.1f}"),
 read_mbs=(lambda v:v["read_disk_read_bytes"]/1e6/v["read_secs"],"{:.0f}"), kb_op=(lambda v:v["read_disk_read_bytes"]/1024/(v["read_scan_count"]+v["read_get_count"]),"{:.1f}"), blocks_op=(lambda v:(v.get("read_end_cache_miss",0))/(v["read_scan_count"]+v["read_get_count"]),"{:.2f}"),
 rt=(lambda v:v.get("read_end_read_triggered_compactions",0) or 0,"{:.0f}"))
if __name__=="__main__":
    for k in sorted({k[:3] for k in D}):
        print("\n##",*k,"n=",len(g(*k,lambda v:1)))
        for n,(fn,f) in F.items(): print(f"  {n:16}",c(g(*k,fn),f))
