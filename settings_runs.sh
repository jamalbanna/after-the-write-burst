#!/usr/bin/env bash
# Do the findings hold with other settings? Universal with a 25% space limit
# (10 runs) and WiredTiger with 4 KB pages (9 runs).
#   ./settings_runs.sh   checks -> rehearsal -> 3 old runs to compare speed -> 19 runs, stops at the first problem
# Starts itself again after a reboot. Finished runs are never repeated.
set -uo pipefail
cd "$(dirname "$0")"; HERE=$PWD
exec 9> ~/main.lock; flock -n 9 || { echo "already running"; exit 1; }
say() { echo "$(date -u +%FT%TZ) $*"; }
others() { crontab -l 2>/dev/null | grep -v settings_runs.sh; }
until mountpoint -q /mnt; do sleep 2; done
[ -d /mnt/shift ] || { sudo mkdir -p /mnt/shift; sudo chown "$USER" /mnt/shift; }
{ others; echo "@reboot sleep 20; bash $HERE/settings_runs.sh >> ~/settings.log 2>&1"; } | crontab -
stop() { say "GATE: $*"; others | crontab -; exit 1; }
run() { # folder, engine, states, repeats, cooldown, settings...
  local out=results/$1 e=$2 st=$3 rep=$4 cool=$5; shift 5
  say "starting $out $e"
  python3 run_all.py --out "$out" --db /mnt/shift/runs --engines "$e" --states "$st" --repeats "$rep" --cooldown "$cool" --trim -- "$@" || stop "$out $e had failed runs"
}
check() { # folder, number of good runs wanted
  python3 validate.py "results/$1" > "results/$1/validate.txt"; local bad=$?; tail -4 "results/$1/validate.txt"
  [ $bad = 0 ] && grep -q "^$2 good" "results/$1/validate.txt" || stop "$1 has problems"
  python3 analyze.py "results/$1" > /dev/null || stop "$1 could not be analysed"
}
SMALL="--records=200000 --updates=400000 --cache_mb=32 --memtable_mb=8 --read_secs=10 --rest_min=5"
MID="--records=500000 --updates=1000000 --cache_mb=102 --memtable_mb=16 --read_secs=60 --rest_min=30"
FULL="--records=10000000 --updates=20000000 --cache_mb=2048 --read_secs=600 --rest_min=300"
U=rocksdb-universal25; W=wiredtiger-4k
run settings-check $U,$W,rocksdb-universal,wiredtiger just,rested,fresh 1 1 $SMALL; check settings-check 12
run settings-rehearsal $U rested,fresh 1 5 $MID; run settings-rehearsal $W just,rested,fresh 1 5 $MID; check settings-rehearsal 5
[ "${1:-}" = small ] && { others | crontab -; say "FINISHED small"; exit; }
run drift rocksdb-universal fresh 1 30 $FULL; run drift wiredtiger fresh 1 30 $FULL; run drift rocksdb-leveled just 1 30 $FULL; check drift 3
python3 drift_check.py results/drift results/main || stop "the server is not as fast as in the main runs"
run settings $U rested,fresh 5 30 $FULL
run settings $W just,rested,fresh 3 30 $FULL
check settings 19
others | crontab -
say "FINISHED settings"
