#!/usr/bin/env bash
# Builds everything inside this folder on Linux. Needs no admin rights,
# apart from missing system packages, which it only names.
set -euo pipefail
cd "$(dirname "$0")"
[ "$(uname)" = Linux ] || { echo "This script is for the Linux server."; exit 1; }

missing=()
for c in cmake g++ make curl tar python3; do command -v $c >/dev/null || missing+=("$c"); done
python3 -c 'import sysconfig,os,sys;sys.exit(not os.path.exists(sysconfig.get_path("include")+"/Python.h"))' || missing+=(python3-dev)  # WiredTiger's setup insists on it
if [ ${#missing[@]} -gt 0 ]; then
  echo "Missing: ${missing[*]}"
  echo "On Ubuntu or Debian: sudo apt install cmake g++ make curl python3 python3-dev python3-matplotlib"
  exit 1
fi
gcc_major=$(g++ -dumpversion | cut -d. -f1)
[ "$gcc_major" -ge 11 ] || { echo "g++ 11 or newer is needed, found $gcc_major"; exit 1; }

# Same versions as on the Mac.
ROCKS=11.14.0
WT=11.3.1
D="$PWD/deps"; mkdir -p "$D"
# Limit the build to one job per 2 GB of memory so it does not run out.
mem_jobs=$(( $(awk '/MemAvailable/{print $2}' /proc/meminfo) / 2000000 ))
JOBS=$(nproc); [ "$mem_jobs" -lt "$JOBS" ] && JOBS=$mem_jobs; [ "$JOBS" -lt 1 ] && JOBS=1

get() { # name url
  [ -d "$D/$1" ] && return
  curl -fL --retry 3 -o "$D/$1.tar.gz" "$2"
  mkdir -p "$D/$1.part" && tar xzf "$D/$1.tar.gz" -C "$D/$1.part" --strip-components=1
  mv "$D/$1.part" "$D/$1"
}
get rocksdb "https://github.com/facebook/rocksdb/archive/refs/tags/v$ROCKS.tar.gz"
get wiredtiger "https://github.com/wiredtiger/wiredtiger/archive/refs/tags/$WT.tar.gz"
sha256sum "$D"/*.tar.gz | tee "$D/checksums.txt"

cmake -S "$D/rocksdb" -B "$D/rocksdb/out" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$D/install" \
  -DCMAKE_INSTALL_LIBDIR=lib -DWITH_GFLAGS=OFF -DWITH_TESTS=OFF -DWITH_BENCHMARK_TOOLS=OFF -DWITH_TOOLS=OFF
cmake --build "$D/rocksdb/out" -j "$JOBS" --target install
# GCC 13 wrongly warns about a "deleted page" branch that values never reach
# (cell_inline.h, __wt_cell_unpack_safe), and WiredTiger treats warnings as errors.
cmake -S "$D/wiredtiger" -B "$D/wiredtiger/out" -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS=-Wno-error=array-bounds -DCMAKE_INSTALL_PREFIX="$D/install" \
  -DCMAKE_INSTALL_LIBDIR=lib -DENABLE_PYTHON=0 -DENABLE_STATIC=0 -DENABLE_CPPSUITE=0 -DHAVE_UNITTEST=0
cmake --build "$D/wiredtiger/out" -j "$JOBS" --target install

cmake -S . -B build -DNO_RTTI=ON -DCMAKE_PREFIX_PATH="$D/install"
cmake --build build
python3 -c "import matplotlib" 2>/dev/null || echo "Note: graphs need python3-matplotlib (or make them on the Mac)."
echo "Built. Next: see README.md"
