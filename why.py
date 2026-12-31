#!/usr/bin/env python3
"""What goes with the slowdown that stays after rest? RocksDB runs only.
Each rested run is divided by the fresh run of the same engine, batch and repeat."""
import json, glob, re, statistics as st
from scipy.stats import spearmanr
D = {}
for f in glob.glob("results/main/rocksdb*/summary.json") + glob.glob("results/endure/rocksdb*/summary.json"):
    b, e, s, r = re.match(r"results/(\w+)/rocksdb-(.+?)__(\w+?)__(r\d)", f).groups()
    D[b, e, s, r] = json.load(open(f))
def feats(s):
    n = s["read_scan_count"] + s["read_get_count"]
    return dict(scan=s["read_scan_mean_us"], get=s["read_get_mean_us"], size=s["read_db_bytes"] / 1e9,
        runs=s["read_end_sorted_runs"], files=s["read_end_files"],
        miss=s["read_end_cache_miss"] / n, hit=s["read_end_cache_hit"] / n,
        kb=s["read_disk_read_bytes"] / n / 1024, compact=s["read_end_compact_write_bytes"] / 1e9)
rows = []
for (b, e, s, r), v in sorted(D.items()):
    if s != "rested": continue
    a, f = feats(v), feats(D[b, e, "fresh", r])
    rows.append(dict(b=b, e=e, r=r, slow=100 * (a["scan"] / f["scan"] - 1), getslow=100 * (a["get"] / f["get"] - 1),
        extra=100 * (a["size"] / f["size"] - 1), runs=a["runs"], files=a["files"], miss=100 * (a["miss"] / f["miss"] - 1),
        kb=100 * (a["kb"] / f["kb"] - 1), us_kb=100 * (a["scan"] / a["kb"]) / (f["scan"] / f["kb"]) - 100, compact=a["compact"], frun=f["runs"]))
print("batch  engine    rep  scan+%  get+%  size+%  runs(fresh) files  blocks/op+% KB/op+%  compacted GB")
for x in sorted(rows, key=lambda x: x["slow"]):
    print(f"{x['b']:7}{x['e']:10}{x['r']} {x['slow']:7.0f}{x['getslow']:7.1f}{x['extra']:8.1f}{x['runs']:6.0f}({x['frun']:.0f}){x['files']:7.0f}{x['miss']:10.1f}{x['kb']:10.1f}{x['compact']:9.2f}")
def rho(sel, k):
    v = [x for x in rows if sel(x)]
    if len({x[k] for x in v}) < 2: return "constant"
    c = spearmanr([x["slow"] for x in v], [x[k] for x in v]); return f"{c.statistic:+.2f} (p={c.pvalue:.3g}, n={len(v)})"
for name, sel in [("all", lambda x: 1), ("leveled family only", lambda x: x["e"] != "universal"), ("universal only", lambda x: x["e"] == "universal")]:
    print("\nSpearman with scan slowdown,", name)
    for k in ("extra", "runs", "files", "miss", "kb"): print(f"  {k:6}", rho(sel, k))
