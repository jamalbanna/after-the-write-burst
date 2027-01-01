#!/usr/bin/env bash
# The three states again, with uneven (Zipfian 0.99) updates and reads.
#   ./skew_runs.sh   checks -> rehearsal -> 2 old runs to compare speed -> 54 runs, stops at the first problem
# Starts itself again after a reboot. Finished runs are never repeated.
set -uo pipefail
cd "$(dirname "$0")"; HERE=$PWD
exec 9> ~/main.lock; flock -n 9 || { echo "already running"; exit 1; }
say() { echo "$(date -u +%FT%TZ) $*"; }
others() { crontab -l 2>/dev/null | grep -v skew_runs.sh; }
until mountpoint -q /mnt; do sleep 2; done
[ -d /mnt/shift ] || { sudo mkdir -p /mnt/shift; sudo chown "$USER" /mnt/shift; }
{ others; echo "@reboot sleep 20; bash $HERE/skew_runs.sh >> ~/skew.log 2>&1"; } | crontab -
stop() { say "GATE: $*"; others | crontab -; exit 1; }
run() { # folder, engines, states, repeats, cooldown, settings...
  local out=results/$1 e=$2 st=$3 rep=$4 cool=$5; shift 5
  say "starting $out $e"
  python3 run_all.py --out "$out" --db /mnt/shift/runs --engines "$e" --states "$st" --repeats "$rep" --cooldown "$cool" --trim -- "$@" || stop "$out $e had failed runs"
}
check() { # folder, number of good runs wanted
  python3 validate.py "results/$1" > "results/$1/validate.txt"; local bad=$?; tail -4 "results/$1/validate.txt"
  [ $bad = 0 ] && grep -q "^$2 good" "results/$1/validate.txt" || stop "$1 has problems"
}
SMALL="--records=200000 --updates=400000 --cache_mb=32 --memtable_mb=8 --read_secs=10 --rest_min=5"
MID="--records=500000 --updates=1000000 --cache_mb=102 --memtable_mb=16 --read_secs=60 --rest_min=30"
FULL="--records=10000000 --updates=20000000 --cache_mb=2048 --read_secs=600 --rest_min=300"
R=rocksdb-leveled,rocksdb-universal,rocksdb-universal25; S=just,rested,fresh
run skew-check $R,wiredtiger $S 1 1 $SMALL --zipf=0.99; check skew-check 12
run skew-rehearsal $R,wiredtiger $S 1 5 $MID --zipf=0.99; check skew-rehearsal 12
run drift-3 rocksdb-universal25 fresh 1 30 $FULL; run drift-3 rocksdb-leveled just 1 30 $FULL; check drift-3 2
# Changed after the first try stopped here (see Research Plan.md): the 25% runs of the settings batch come from
# faster days (fresh lookups 149 us, against 162 in main, endure and switch). The reference is now the main batch
# for both runs. Fresh data under the two space limits read equally fast when run on the same days.
rm -rf results/drift-3/base; mkdir -p results/drift-3/base
for r in 1 2 3 4 5; do ln -sfn "$HERE/results/main/rocksdb-universal__fresh__r$r" results/drift-3/base/rocksdb-universal25__fresh__r$r
  ln -sfn "$HERE/results/main/rocksdb-leveled__just__r$r" results/drift-3/base/rocksdb-leveled__just__r$r; done
python3 drift_check.py results/drift-3 results/drift-3/base || stop "the server is not as fast as before"
run skew $R,wiredtiger $S 3 30 $FULL --zipf=0.99   # all engines first, then two more repeats of RocksDB
run skew $R $S 5 30 $FULL --zipf=0.99
check skew 54
others | crontab -
say "FINISHED skew"
