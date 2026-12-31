#!/usr/bin/env python3
"""Asks Endure's published tuner (unmodified) for RocksDB settings for our test.
  python3 tune.py <clone of github.com/BU-DiSC/endure, commit 6a67d12> <output.json>
Inputs were fixed before the first run. The answer is checked with a grid search.
"""
import sys, json, math, numpy as np
from scipy.optimize import minimize_scalar
sys.path.insert(0, sys.argv[1] + "/endure")
from lsm_tree.cost_function import CostFunction
from lsm_tree.nominal import NominalWorkloadTuning
from robust.workload_uncertainty import WorkloadUncertainty

N, BUF = 10_000_000, 64 * 2**20 * 8                 # records; write buffer in bits
BASE = dict(N=N, phi=1.0, s=50 / N, B=4, E=8192, M=float(BUF + 10 * N), is_leveling_policy=True)
MIX = dict(z0=0.0, z1=0.45, q=0.05, w=0.5)          # half updates, half reads (90/10)
RHO = math.log(2)                                   # just reaches all-writes and all-reads

def worst(cf, h, T, lev, rho):
    """Worst expected cost within KL distance rho, solved exactly in one variable."""
    cf.is_leveling_policy = lev
    c = np.array([cf.Z0(h, T), cf.Z1(h, T), cf.Q(h, T), cf.W(h, T)])
    p = np.array([cf.z0, cf.z1, cf.q, cf.w]); c, p = c[p > 0], p[p > 0]
    if rho == 0: return float(p @ c)
    f = lambda u: (l := math.exp(u)) * rho + c.max() + l * math.log(p @ np.exp((c - c.max()) / l))
    return minimize_scalar(f, bounds=(-8, 12), method="bounded").fun

def grid(cf, rho):
    top = (BASE["M"] - 2**23) / N
    return min((worst(cf, h, T, lev, rho), "leveling" if lev else "tiering", T, round(float(h), 2))
               for lev in (True, False) for T in range(2, 101) for h in np.arange(1, top, 0.5))

def run(mix, rho):
    cf = CostFunction(**BASE, **mix)
    nom = NominalWorkloadTuning(cf).get_nominal_design()
    r = WorkloadUncertainty(cf)
    ds = [r.get_robust_tiering_design(rho), r.get_robust_leveling_design(rho)]
    show = lambda d: dict(policy="leveling" if d["is_leveling_policy"] else "tiering", T=round(d["T"], 2),
                          bits=round(d["M_h"], 2), buffer_mb=round(d["M_buff"] / 2**23, 1),
                          exit=d.get("exit_mode"), obj=round(float(d.get("obj", d["cost"])), 4))
    g = grid(cf, rho)
    ours = worst(cf, 10, 10, True, rho)
    return dict(mix=mix, rho=round(rho, 3), nominal=show(nom), tiering=show(ds[0]), leveling=show(ds[1]),
                chosen=show(min(ds, key=lambda d: d["obj"])), grid=g, our_leveled_worst=round(ours, 4),
                chosen_exact=round(worst(cf, (d := min(ds, key=lambda d: d["obj"]))["M_h"], d["T"], d["is_leveling_policy"], rho), 4))

out = {"main": run(MIX, RHO)}
for name, m, rho in [("rho 0.25", MIX, .25), ("rho 1", MIX, 1.), ("rho 2", MIX, 2.),
                     ("1% empty lookups", dict(z0=.01, z1=.44, q=.05, w=.5), RHO)]:
    out[name] = run(m, rho)
cf = CostFunction(**BASE, **MIX)
def costs(h, T, lev):
    cf.is_leveling_policy = lev
    return [round(float(f(h, T)), 3) for f in (cf.Z1, cf.Q, cf.W)]
top = (BASE["M"] - 2**23) / N
out["best T at 10 bits"] = min((round(worst(cf, 10, T, lev, RHO), 4), "leveling" if lev else "tiering", T) for lev in (True, False) for T in range(2, 101))
out["cost lookup/scan/update"] = {f"{'lev' if l else 'tier'} T{T} h{h}": costs(h, T, l) for l, T, h in [(True,10,10),(True,6,10),(True,6,1),(True,6,5),(False,3,8)]}
json.dump(out, open(sys.argv[2], "w"), indent=1, default=float)
