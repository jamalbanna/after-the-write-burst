#!/usr/bin/env bash
# ./main_runs.sh small   rehearsal: the whole process at 1/20 of the size
# ./main_runs.sh big     the real runs, only if the checks and rehearsal passed
# Starts itself again after a reboot. Finished runs are never repeated.
set -uo pipefail
cd "$(dirname "$0")"; HERE=$PWD; SIZE=${1:?small or big}
exec 9> ~/main.lock; flock -n 9 || { echo "already running"; exit 1; }
say() { echo "$(date -u +%FT%TZ) $*"; }
job="@reboot sleep 20; bash $HERE/main_runs.sh $SIZE >> ~/main_$SIZE.log 2>&1"
others() { crontab -l 2>/dev/null | grep -v main_runs.sh; }

until mountpoint -q /mnt; do sleep 2; done   # the test disk, after a reboot
[ -d /mnt/shift ] || { sudo mkdir -p /mnt/shift; sudo chown "$USER" /mnt/shift; }
until grep -q CHECKDONE ~/check.log 2>/dev/null; do sleep 5; done
stop() { say "GATE: $*"; exit 1; }
grep -q "CORRECTNESS bad=0" ~/check.log || stop "a correctness run failed"
for e in rocksdb-leveled rocksdb-readtrig rocksdb-universal wiredtiger; do
  python3 validate.py "results/check/$e" > /tmp/v.txt || { cat /tmp/v.txt; stop "checks have problems"; }
  grep -q "^3 good" /tmp/v.txt || stop "$e checks are incomplete"
done
if [ "$SIZE" = small ]; then
  REPEATS=1; EXTRA=(--cooldown 5)
  B=(--records=500000 --updates=1000000 --cache_mb=102 --memtable_mb=16 --read_secs=120 --rest_min=30)
elif [ "$SIZE" = big ]; then
  python3 validate.py results/rehearsal || stop "the rehearsal has problems"
  python3 validate.py results/rehearsal | grep -q "^12 good" || stop "the rehearsal is incomplete"
  now=$(sha256sum build/bench | cut -d' ' -f1)
  grep -q "$now" results/rehearsal/plan.json || stop "the program changed after the rehearsal"
  REPEATS=5; EXTRA=()
  B=(--records=10000000 --updates=20000000 --cache_mb=2048 --read_secs=600 --rest_min=300)
else stop "small or big?"; fi
[ "$SIZE" = small ] && OUT=results/rehearsal || OUT=results/main
say "GATE: passed, starting $SIZE"
{ others; echo "$job"; } | crontab -
python3 run_all.py --out "$OUT" --db /mnt/shift/runs --repeats "$REPEATS" --trim "${EXTRA[@]}" -- "${B[@]}"
code=$?
others | crontab -
python3 validate.py "$OUT"
python3 analyze.py "$OUT" > /dev/null && say "tables and graphs written"
say "FINISHED $SIZE, exit $code"
