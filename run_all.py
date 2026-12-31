#!/usr/bin/env python3
"""Runs every engine and state in random order, one at a time.

Finished runs are skipped, so the same command continues after a crash.
  python3 run_all.py --out results/main --db /ssd/shift -- --records=10000000 ...
Everything after -- goes to the bench program.
"""
import argparse, csv, hashlib, json, os, platform, random, shutil, subprocess, sys, time

ENGINES = ["rocksdb-leveled", "rocksdb-readtrig", "rocksdb-universal", "wiredtiger"]
TUNED = ["rocksdb-endure",  # leveled with the size ratio Endure recommends (endure/tune.py)
         "rocksdb-universal25", "wiredtiger-4k"]  # not the defaults: 25% space limit, 4 KB pages
ARCE = ["arce-ontime", "arce-late"]  # need setup_arce.sh
STATES = ["just", "rested", "fresh"]
EXTRA = ["cleanup", "switch"]  # act when the reads start; switch is universal to leveled

def shell(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()

p = argparse.ArgumentParser()
p.add_argument("--out", required=True)
p.add_argument("--db", required=True, help="folder on the disk being tested")
p.add_argument("--repeats", type=int, default=3)
p.add_argument("--engines", default=",".join(ENGINES))
p.add_argument("--states", default=",".join(STATES))
p.add_argument("--cooldown", type=int, default=30, help="idle seconds between runs")
p.add_argument("--trim", action="store_true", help="Linux: tell the SSD which blocks are free before each run (needs sudo)")
p.add_argument("--min-free-gb", type=float, default=10)
p.add_argument("bench", nargs="*")
a = p.parse_args()
engines, states = a.engines.split(","), a.states.split(",")
if set(engines) - set(ENGINES + TUNED + ARCE) or set(states) - set(STATES + EXTRA):
    sys.exit("unknown engine or state")
if any(b.startswith(("--seed=", "--db=", "--out=", "--engine=", "--state=")) for b in a.bench):
    sys.exit("run_all.py sets seed, db, out, engine and state itself")

here = os.path.dirname(os.path.abspath(__file__))
os.makedirs(a.out, exist_ok=True)
os.makedirs(a.db, exist_ok=True)

def binary(engine):
    return os.path.join(here, "build-arce" if engine in ARCE else "build", "bench")
def fingerprint(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()
prints = {os.path.relpath(b, here): fingerprint(b) for b in sorted({binary(e) for e in engines})}

# Refuse to mix different settings or program versions in one results folder.
plan_path = os.path.join(a.out, "plan.json")
if os.path.exists(plan_path):
    old = json.load(open(plan_path))
    if (old["bench"], old.get("trim"), old.get("programs")) != (a.bench, a.trim, prints):
        sys.exit(f"{a.out} was made with different settings or another version of the program; use a new folder")
else:
    json.dump({"bench": a.bench, "trim": a.trim, "programs": prints, "started": time.ctime(), "machine": platform.platform(),
               "cpu": shell("lscpu || sysctl -n machdep.cpu.brand_string"),
               "memory": shell("free -b || sysctl -n hw.memsize"),
               "disks": shell("lsblk -o NAME,SIZE,ROTA,MODEL,MOUNTPOINT"),
               "db_disk": shell(f"df '{a.db}'")}, open(plan_path, "w"), indent=2)

# One seed per repeat: every engine and state in a repeat gets the same updates.
runs = []
for rep in range(1, a.repeats + 1):
    block = [(e, s, rep) for e in engines for s in states
             if s != "switch" or e == "rocksdb-universal"]
    random.Random(rep).shuffle(block)
    runs += block

def cpu():  # Linux: total, waiting for disk, taken by other customers' machines
    try: v = [int(x) for x in open("/proc/stat").readline().split()[1:9]]
    except OSError: return None
    return sum(v), v[4], v[7]

def journal(row):
    path = os.path.join(a.out, "journal.csv")
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, row.keys())
        if new: w.writeheader()
        w.writerow(row)

# A sleeping computer ruins timings, so keep a Mac awake during each run.
awake = ["caffeinate", "-is"] if sys.platform == "darwin" else []
utc = lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
def finished(name):
    return os.path.exists(os.path.join(a.out, name, "summary.json"))

def one(label, e, s, rep):
    name = f"{e}__{s}__r{rep}"
    out, db = os.path.join(a.out, name), os.path.join(a.db, "bench_db_" + name)
    for leftover in (out, db):  # from an unfinished run of this same name
        shutil.rmtree(leftover, ignore_errors=True)
    if shutil.disk_usage(a.db).free < a.min_free_gb * 1e9:
        sys.exit("disk is nearly full, stopping")
    if a.trim:  # stop rather than silently mix trimmed and untrimmed runs
        r = subprocess.run(["sudo", "-n", "fstrim", "-v", shell(f"df --output=target '{a.db}' | tail -1")],
                           capture_output=True, text=True)
        if r.returncode:
            sys.exit("fstrim failed: " + r.stderr)
    os.makedirs(out)
    start, t, c0 = utc(), time.time(), cpu()
    with open(os.path.join(out, "log.txt"), "w") as log:
        code = subprocess.run([*awake, binary(e), f"--engine={e}", f"--state={s}", f"--db={db}",
                               f"--out={out}", f"--seed={rep}", *a.bench],
                              stdout=log, stderr=log).returncode
    c1, secs = cpu(), time.time() - t
    shutil.rmtree(db, ignore_errors=True)
    share = lambda i: round(100 * (c1[i] - c0[i]) / max(1, c1[0] - c0[0]), 2) if c0 and c1 else ""
    journal(dict(run=name, start_utc=start, end_utc=utc(), secs=round(secs), exit=code,
                 stolen_cpu_pct=share(2), disk_wait_pct=share(1)))
    print(f"{utc()} [{label}] {name}: {'ok' if code == 0 else 'FAILED, see log.txt'} ({secs:.0f} s)", flush=True)
    if code:  # keep the evidence, a retry would overwrite it
        shutil.copy(os.path.join(out, "log.txt"), os.path.join(a.out, f"failed_{name}_{int(t)}.txt"))
    time.sleep(a.cooldown)

for i, r in enumerate(runs, 1):
    if not finished("{}__{}__r{}".format(*r)): one(f"{i}/{len(runs)}", *r)
for r in runs:  # one more chance for each failed run
    if not finished("{}__{}__r{}".format(*r)): one("retry", *r)
failed = sum(not finished("{}__{}__r{}".format(*r)) for r in runs)
print(f"done, {failed} failed")
sys.exit(1 if failed else 0)
