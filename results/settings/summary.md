# Results from `results/settings`

Median over 5 repeat(s), range in brackets. Latency in microseconds.

## Range scan

| Engine | Just written | Rested | Fresh | Temporary part | Lasting part | Just written: settled (s) | Just written: recovered (s) | Not recovered |
|---|---|---|---|---|---|---|---|---|
| RocksDB universal, 25% space | – | 910 (804–939) | 826 (809–837) | – | +83 (-22–+118) | – | – | 0 of 0 |
| WiredTiger, 4 KB pages | 2021 (2007–2054) | 2026 (2024–2029) | 2163 (2149–2170) | -8 (-19–+30) | -134 (-145–-125) | 20 (19–20) | 20 (19–20) | 0 of 3 |

## Single-key lookup

| Engine | Just written | Rested | Fresh | Temporary part | Lasting part | Just written: settled (s) | Just written: recovered (s) | Not recovered |
|---|---|---|---|---|---|---|---|---|
| RocksDB universal, 25% space | – | 151 (148–153) | 149 (148–150) | – | +3 (-1–+6) | – | – | 0 of 0 |
| WiredTiger, 4 KB pages | 120 (119–122) | 120 (120–120) | 129 (128–129) | -1 (-1–+2) | -9 (-9–-8) | 20 (19–30) | 20 (19–20) | 0 of 3 |
