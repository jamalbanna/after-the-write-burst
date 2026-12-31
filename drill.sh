#!/usr/bin/env bash
# Breaks tiny runs on purpose to test the process around the benchmark.
cd "$(dirname "$0")"; rm -rf results/drill /mnt/shift/drill
B="--records=20000 --updates=40000 --cache_mb=8 --memtable_mb=4 --read_secs=5 --rest_min=11"
go() { python3 run_all.py --out results/drill --db /mnt/shift/drill --engines rocksdb-leveled --repeats 1 --cooldown 1 --trim -- $B "$@"; }
pid() { for i in $(seq 100); do p=$(pgrep -f "^[^ ]*build/bench .*--out=results/drill" | head -1); [ -n "$p" ] && { echo $p; return; }; sleep .1; done; }
echo "## 1 crash the first run, freeze the second"
go > drill.log 2>&1 & w=$!
sleep 2; a=$(pid); kill -9 $a; sleep 3; b=$(pid); kill -STOP $b; sleep 4; kill -CONT $b
wait $w; echo "exit $?"; cat drill.log; for f in results/drill/failed_*; do echo "$f: $(tail -1 $f)"; done
python3 validate.py results/drill
echo "## 2 stop everything half-way, then start again"
rm -rf results/drill/rocksdb-leveled__just__r1 results/drill/rocksdb-leveled__rested__r1
setsid bash -c "$(declare -f go); B='$B'; go" > drill2.log 2>&1 & sleep 4
pkill -9 -f "^python3 run_all.py --out results/drill"; pkill -9 -f "^[^ ]*build/bench .*--out=results/drill"; ls /mnt/shift/drill
go; echo "exit $?"; python3 validate.py results/drill; echo "left on disk: $(ls /mnt/shift/drill | wc -l)"
echo "## 3 different settings must be refused"
go --threads=2; echo "exit $?"
echo "## 4 the journal"; cat results/drill/journal.csv
echo DRILLDONE
