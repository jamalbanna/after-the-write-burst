# Results from `results/endure`

Median over 5 repeat(s), range in brackets. Latency in microseconds.

## Range scan

| Engine | Just written | Rested | Fresh | Temporary part | Lasting part | Just written: settled (s) | Just written: recovered (s) | Not recovered |
|---|---|---|---|---|---|---|---|---|
| RocksDB leveled | 2296 (2126–2533) | 1068 (1038–1179) | 925 (919–936) | +1196 (+1069–+1465) | +140 (+112–+257) | 281 (271–310) | – | 5 of 5 |
| RocksDB leveled, Endure | 2480 (2054–2722) | 1191 (1119–1331) | 932 (916–942) | +1361 (+823–+1391) | +255 (+178–+415) | 272 (212–302) | – | 5 of 5 |

## Single-key lookup

| Engine | Just written | Rested | Fresh | Temporary part | Lasting part | Just written: settled (s) | Just written: recovered (s) | Not recovered |
|---|---|---|---|---|---|---|---|---|
| RocksDB leveled | 265 (254–280) | 167 (166–171) | 161 (160–162) | +95 (+87–+114) | +7 (+5–+11) | 291 (271–310) | 332 (321–361) | 0 of 5 |
| RocksDB leveled, Endure | 271 (243–283) | 169 (168–173) | 162 (159–163) | +101 (+72–+110) | +7 (+6–+14) | 272 (232–302) | 361 (282–382) | 0 of 5 |
