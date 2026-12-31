#!/usr/bin/env bash
# Builds ArceKV and a second copy of the test program that uses it.
# Run setup_server.sh first.
set -euo pipefail
cd "$(dirname "$0")"
C=39086d62bd24d595d3e5ea11a9c12edc54c829b7
D="$PWD/deps"
if [ ! -d "$D/arce" ]; then
  curl -fL --retry 3 -o "$D/arce.tar.gz" "https://github.com/NTU-Siqiang-Group/ArceKV/archive/$C.tar.gz"
  mkdir -p "$D/arce.part" && tar xzf "$D/arce.tar.gz" -C "$D/arce.part" --strip-components=1
  mv "$D/arce.part" "$D/arce"
fi
cmake -S "$D/arce" -B "$D/arce/out" -DCMAKE_BUILD_TYPE=Release \
  -DWITH_GFLAGS=OFF -DWITH_TESTS=OFF -DWITH_BENCHMARK_TOOLS=OFF -DWITH_TOOLS=OFF
cmake --build "$D/arce/out" -j "$(nproc)" --target rocksdb-shared
cmake -S . -B build-arce -DARCE=ON -DNO_RTTI=ON -DROCKSDB_INC="$D/arce/include" -DROCKSDB_LIB="$D/arce/out/librocksdb.so" \
  -DWT_INC="$D/install/include" -DWT_LIB="$D/install/lib/libwiredtiger.so"
cmake --build build-arce
echo ARCEBUILT
