#!/usr/bin/env bash
# The switching test: does acting at the shift pay off?
#   ./switch_runs.sh        checks -> rehearsal -> full size, stops at the first problem
# Starts itself again after a reboot. Finished runs are never repeated.
set -uo pipefail
cd "$(dirname "$0")"; HERE=$PWD
exec 9> ~/main.lock; flock -n 9 || { echo "already running"; exit 1; }
say() { echo "$(date -u +%FT%TZ) $*"; }
others() { crontab -l 2>/dev/null | grep -v switch_runs.sh; }
until mountpoint -q /mnt; do sleep 2; done
[ -d /mnt/shift ] || { sudo mkdir -p /mnt/shift; sudo chown "$USER" /mnt/shift; }
{ others; echo "@reboot sleep 20; bash $HERE/switch_runs.sh >> ~/switch.log 2>&1"; } | crontab -
stop() { say "GATE: $*"; others | crontab -; exit 1; }
stage() { # folder, number of good runs wanted, repeats, cooldown, settings...
  local out=results/$1 want=$2 rep=$3 cool=$4; shift 4
  say "starting $out"
  python3 run_all.py --out "$out" --db /mnt/shift/runs --engines rocksdb-leveled,rocksdb-universal \
    --states just,cleanup,switch --repeats "$rep" --cooldown "$cool" --trim -- "$@" || stop "$out had failed runs"
  python3 validate.py "$out" > "$out/validate.txt"; local bad=$?; tail -4 "$out/validate.txt"
  [ $bad = 0 ] && grep -q "^$want good" "$out/validate.txt" || stop "$out has problems"
  python3 switch_analysis.py "$out" || stop "$out could not be analysed"
}
stage switch-check 5 1 1 --records=200000 --updates=400000 --cache_mb=32 --memtable_mb=8 --read_secs=10
stage switch-rehearsal 5 1 5 --records=500000 --updates=1000000 --cache_mb=102 --memtable_mb=16 --read_secs=120
stage switch 25 5 30 --records=10000000 --updates=20000000 --cache_mb=2048 --read_secs=1800
others | crontab -
say "FINISHED switch"
