# Results from `results/drift`

Median over 1 repeat(s), range in brackets. Latency in microseconds.

## Range scan

| Engine | Just written | Rested | Fresh | Temporary part | Lasting part | Just written: settled (s) | Just written: recovered (s) | Not recovered |
|---|---|---|---|---|---|---|---|---|
| RocksDB leveled | 1789 | – | – | – | – | 222 | – | 0 of 0 |
| RocksDB universal | – | – | 830 | – | – | – | – | 0 of 0 |
| WiredTiger (B-tree) | – | – | 1071 | – | – | – | – | 0 of 0 |

## Single-key lookup

| Engine | Just written | Rested | Fresh | Temporary part | Lasting part | Just written: settled (s) | Just written: recovered (s) | Not recovered |
|---|---|---|---|---|---|---|---|---|
| RocksDB leveled | 219 | – | – | – | – | 222 | – | 0 of 0 |
| RocksDB universal | – | – | 149 | – | – | – | – | 0 of 0 |
| WiredTiger (B-tree) | – | – | 388 | – | – | – | – | 0 of 0 |
