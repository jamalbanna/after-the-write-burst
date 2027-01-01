#!/usr/bin/env bash
# Validates every run and recomputes the paper's numbers from the raw results.
# Compares each output with the stored copy. Needs Python 3 with scipy.
cd "$(dirname "$0")"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; bad=0
for b in main switch endure settings settings-just skew; do
  python3 validate.py "results/$b" > "$T/v.txt" || bad=1; echo "$b: $(grep ' good, ' "$T/v.txt")"
done
for n in paper_numbers paper_extra paper_check review_check settings_check just25_check just25_extra skew_check skew_extra; do
  python3 $n.py > "$T/$n.txt" & done; wait
for n in paper_numbers paper_extra paper_check review_check settings_check just25_check just25_extra skew_check skew_extra; do
  cmp -s "$T/$n.txt" "results/$n.txt" && echo "same      $n" || { echo "DIFFERENT $n"; bad=1; }
done
exit $bad
