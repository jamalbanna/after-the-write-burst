#!/usr/bin/env bash
# Universal compaction with a 25% space limit, reads right after the burst (5 runs).
#   ./just25_runs.sh   rehearsal -> 2 old runs to compare speed -> 5 runs, stops at the first problem
# Starts itself again after a reboot. Finished runs are never repeated.
set -uo pipefail
cd "$(dirname "$0")"; HERE=$PWD
exec 9> ~/main.lock; flock -n 9 || { echo "already running"; exit 1; }
say() { echo "$(date -u +%FT%TZ) $*"; }
others() { crontab -l 2>/dev/null | grep -v just25_runs.sh; }
until mountpoint -q /mnt; do sleep 2; done
[ -d /mnt/shift ] || { sudo mkdir -p /mnt/shift; sudo chown "$USER" /mnt/shift; }
{ others; echo "@reboot sleep 20; bash $HERE/just25_runs.sh >> ~/just25.log 2>&1"; } | crontab -
stop() { say "GATE: $*"; others | crontab -; exit 1; }
run() { # folder, engine, states, repeats, cooldown, settings...
  local out=results/$1 e=$2 st=$3 rep=$4 cool=$5; shift 5
  say "starting $out $e"
  python3 run_all.py --out "$out" --db /mnt/shift/runs --engines "$e" --states "$st" --repeats "$rep" --cooldown "$cool" --trim -- "$@" || stop "$out $e had failed runs"
}
check() { # folder, number of good runs wanted
  python3 validate.py "results/$1" > "results/$1/validate.txt"; local bad=$?; tail -4 "results/$1/validate.txt"
  [ $bad = 0 ] && grep -q "^$2 good" "results/$1/validate.txt" || stop "$1 has problems"
}
MID="--records=500000 --updates=1000000 --cache_mb=102 --memtable_mb=16 --read_secs=60 --rest_min=30"
FULL="--records=10000000 --updates=20000000 --cache_mb=2048 --read_secs=600 --rest_min=300"
U=rocksdb-universal25
run just25-rehearsal $U just 1 5 $MID; check just25-rehearsal 1
run drift-2 $U fresh 1 30 $FULL; run drift-2 rocksdb-universal just 1 30 $FULL; check drift-2 2
mkdir -p results/drift-2/base; for b in settings/$U main/rocksdb-universal; do for d in results/${b}__*; do ln -sfn "$HERE/$d" results/drift-2/base/; done; done
python3 drift_check.py results/drift-2 results/drift-2/base || stop "the server is not as fast as before"
run settings-just $U just 5 30 $FULL
check settings-just 5
others | crontab -
say "FINISHED just25"
