#!/usr/bin/env python3
"""Inspects the logs of every run in a results folder.   python3 validate.py results/main"""
import csv, glob, json, os, sys
from collections import defaultdict
folder, bad, good = sys.argv[1], 0, 0
for d in sorted(glob.glob(os.path.join(folder, "[!f]*__*__r*"))):
    name, why = os.path.basename(d), []
    engine, state, _ = name.split("__")
    if not os.path.exists(d + "/summary.json"):
        print(f"UNFINISHED  {name}"); bad += 1; continue
    s = json.load(open(d + "/summary.json"))
    if "every record... ok" not in open(d + "/log.txt").read(): why.append("full data check missing")
    if not os.path.getsize(d + "/engine_report.txt"): why.append("empty engine report")
    secs, ops, last = defaultdict(list), defaultdict(float), {}
    for r in csv.DictReader(open(d + "/samples.csv")):
        t, v = float(r["t"]), float(r["value"])
        if v != v or v < 0: why.append(f"bad value in {r['metric']}")
        if r["window"] == "1":
            if r["metric"] == "disk_write_bytes": secs[r["phase"]].append(t)
            if r["metric"].endswith("_ops"): ops[r["phase"], r["metric"][:-4]] += v
        if r["window"] == "0": ops[r["phase"], r["metric"][:-6]] += v
    want = {"load", "read"} | ({"write"} if state != "fresh" else set()) | ({"rest"} if state == "rested" else set())
    want -= {p for p in want - set(secs) if s[p + "_secs"] < 1}  # over before the first sample
    if set(secs) != want: why.append(f"phases {sorted(secs)}")
    for p, t in secs.items():
        if t != [float(i) for i in range(1, len(t) + 1)]: why.append(f"missing seconds in {p}")
        if abs(len(t) - s[p + "_secs"]) > 2: why.append(f"{p}: {len(t)} samples for {s[p + '_secs']:.0f} s")
    # Every single operation must be in the log.
    for (p, o), n in ops.items():
        total = s[f"{p}_{o}_count"]
        if round(n) != total:
            why.append(f"{p} {o}: {n:.0f} logged of {total:.0f}")
    if s["load_update_count"] != s["cfg_records"]: why.append("wrong number of records loaded")
    if state != "fresh" and s["write_update_count"] != s["cfg_updates"]: why.append("wrong number of updates")
    if abs(s["read_secs"] - s["cfg_read_secs"]) > 3: why.append("wrong read time")
    if state == "cleanup" and not s.get("cleanup_secs"): why.append("no cleanup time")
    if state == "switch" and (s["write_end_is_leveled"], s["read_end_is_leveled"]) != (0, 1): why.append("not switched")
    if engine == "rocksdb-endure" and (s["read_end_size_ratio"], s["read_end_is_leveled"]) != (6, 1): why.append("wrong size ratio")
    if engine == "rocksdb-leveled" and s.get("read_end_size_ratio", 10) != 10: why.append("wrong size ratio")
    if "read_end_space_limit" in s and s["read_end_space_limit"] != (25 if engine == "rocksdb-universal25" else 200): why.append("wrong space limit")
    if engine == "rocksdb-universal25" and s["read_end_is_leveled"]: why.append("not universal")
    if "read_end_leaf_page_kb" in s and s["read_end_leaf_page_kb"] != (4 if engine == "wiredtiger-4k" else 32): why.append("wrong page size")
    if engine in ("rocksdb-universal25", "wiredtiger-4k") and not {"read_end_space_limit", "read_end_leaf_page_kb"} & set(s): why.append("setting not recorded")
    if state == "rested":
        if s["rest_became_quiet"] != 1: why.append("never became quiet")
        if engine in ("rocksdb-leveled", "rocksdb-endure", "rocksdb-universal", "rocksdb-universal25") and s["read_end_compact_write_bytes"] > 1e6:
            why.append(f"{s['read_end_compact_write_bytes'] / 1e6:.0f} MB compacted during rested reads")
    print(f"{'PROBLEM' if why else 'ok':11} {name}  {'; '.join(sorted(set(why)))}")
    bad += bool(why); good += not why
j = os.path.join(folder, "journal.csv")
if os.path.exists(j):
    rows = [r for r in csv.DictReader(open(j)) if r["exit"] == "0"]
    st = [float(r["stolen_cpu_pct"]) for r in rows if r["stolen_cpu_pct"]]
    if st: print(f"CPU taken by other customers: worst {max(st)}%")
print(f"{good} good, {bad} with problems")
sys.exit(bool(bad or not good))
