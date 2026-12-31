#!/usr/bin/env python3
"""Is the server as fast as in the main runs?   python3 drift_check.py results/drift results/main
Compares repeat 1 with the medians of the main runs. Fails above 10%."""
import glob, json, os, statistics as st, sys
new, old, bad = sys.argv[1], sys.argv[2], 0
load = lambda f: json.load(open(f))
for f in sorted(glob.glob(f"{new}/*__*__r1/summary.json")):
    n = os.path.basename(os.path.dirname(f)); e, s, _ = n.split("__"); a = load(f)
    base = [load(x) for x in glob.glob(f"{old}/{e}__{s}__r*/summary.json")]
    # Reads straight after a burst vary a lot between runs, so only writing speed is judged there.
    keys = ["updates/s"] if s == "just" else ["read_scan_mean_us", "read_get_mean_us"]
    val = lambda d, k: d["write_update_count"] / d["write_secs"] if k == "updates/s" else d[k]
    for k in keys:
        b = st.median(val(d, k) for d in base); diff = 100 * (val(a, k) / b - 1); bad += abs(diff) > 10
        print(f"{'DIFFERENT' if abs(diff) > 10 else 'ok':10}{n:32}{k:20}{val(a, k):10.0f} was {b:8.0f}  {diff:+.1f}%")
sys.exit(1 if bad else 0)
