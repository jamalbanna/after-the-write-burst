#!/usr/bin/env bash
# Checks, then the rehearsal, then the real runs. Stops at the first problem.
cd "$(dirname "$0")"
bash server_check.sh nodisk > ~/check.log 2>&1
bash main_runs.sh small >> ~/main_small.log 2>&1
bash main_runs.sh big >> ~/main_big.log 2>&1
