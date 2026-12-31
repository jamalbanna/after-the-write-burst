#!/usr/bin/env bash
# First checks on the server: correct data in every setup, then raw disk speed.
# The correctness runs share the machine, so their speeds mean nothing.
set -uo pipefail
cd "$(dirname "$0")"
DB=/mnt/shift; OUT=results/check; mkdir -p "$OUT"
pids=()
for e in rocksdb-leveled rocksdb-readtrig rocksdb-universal wiredtiger; do
  python3 run_all.py --out "$OUT/$e" --db "$DB/$e" --engines "$e" --repeats 1 --cooldown 1 -- \
    --records=200000 --updates=400000 --cache_mb=32 --memtable_mb=8 --read_secs=10 --rest_min=12 \
    --threads=2 > "$OUT/$e.log" 2>&1 & pids+=($!)
done
if [ -x build-arce/bench ]; then
  python3 run_all.py --out results/check-arce --db "$DB/arce" --engines arce-ontime,arce-late --repeats 1 --cooldown 1 -- \
    --records=200000 --updates=400000 --cache_mb=32 --memtable_mb=8 --read_secs=20 --rest_min=12 \
    --threads=2 --hint_delay=8 > results/check-arce.log 2>&1 & arce_pid=$!
fi
bad=0; for p in "${pids[@]}"; do wait "$p" || bad=1; done
echo "CORRECTNESS bad=$bad"; cat "$OUT"/*.log
# ArceKV is optional: its result is reported but does not hold up the others.
[ -n "${arce_pid:-}" ] && { wait "$arce_pid"; echo "ARCE exit $?"; cat results/check-arce.log; }
[ "${1:-}" = nodisk ] && { echo CHECKDONE; exit; }
command -v fio >/dev/null || sudo apt-get install -y -q fio >/dev/null 2>&1
f() { echo "FIO $1"; shift; fio --name=t --filename="$DB/fio.tmp" --size=20G --direct=1 --ioengine=libaio \
  --runtime=30 --time_based --group_reporting --minimal "$@" |
  awk -F';' '{printf "read %.0f MB/s %d IOPS mean %.0f us | write %.0f MB/s %d IOPS mean %.0f us\n",$7/1024,$8,$40,$48/1024,$49,$81}'; }
fio --name=fill --filename="$DB/fio.tmp" --size=20G --direct=1 --ioengine=libaio --rw=write --bs=1M --iodepth=16 --minimal >/dev/null
f "4K random read, 1 at a time" --rw=randread --bs=4k --iodepth=1
f "4K random read, 64 at a time" --rw=randread --bs=4k --iodepth=16 --numjobs=4
f "1M sequential write" --rw=write --bs=1M --iodepth=8
rm -f "$DB/fio.tmp"
sudo fstrim -v /mnt
echo CHECKDONE
