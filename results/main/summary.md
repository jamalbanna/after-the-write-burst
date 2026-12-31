# Results from `results/main`

Median over 5 repeat(s), range in brackets. Latency in microseconds.

## Range scan

| Engine | Just written | Rested | Fresh | Temporary part | Lasting part | Just written: settled (s) | Just written: recovered (s) | Not recovered |
|---|---|---|---|---|---|---|---|---|
| RocksDB leveled | 2397 (1981–2575) | 1190 (1081–1204) | 929 (918–935) | +1307 (+786–+1481) | +266 (+150–+277) | 272 (241–331) | – | 5 of 5 |
| RocksDB read-triggered | 2032 (1926–2632) | 1110 (1066–1212) | 926 (912–933) | +922 (+836–+1420) | +177 (+153–+287) | 232 (222–321) | – | 5 of 5 |
| RocksDB universal | 2648 (2046–3461) | 2615 (2266–2868) | 918 (879–926) | +358 (-347–+641) | +1697 (+1348–+1942) | 112 (91–291) | 291 | 4 of 5 |
| WiredTiger (B-tree) | 1064 (1062–1073) | 1073 (1069–1079) | 1071 (1069–1075) | -7 (-16–+2) | +3 (-2–+4) | 2 (2–3) | 2 (2–3) | 0 of 5 |

## Single-key lookup

| Engine | Just written | Rested | Fresh | Temporary part | Lasting part | Just written: settled (s) | Just written: recovered (s) | Not recovered |
|---|---|---|---|---|---|---|---|---|
| RocksDB leveled | 269 (245–283) | 170 (168–170) | 162 (160–163) | +99 (+76–+115) | +8 (+6–+10) | 272 (251–341) | 352 (281–382) | 0 of 5 |
| RocksDB read-triggered | 250 (239–295) | 169 (166–183) | 161 (159–161) | +82 (+73–+123) | +7 (+7–+22) | 242 (222–321) | 282 (262–361) | 0 of 5 |
| RocksDB universal | 220 (204–229) | 186 (184–190) | 163 (162–165) | +34 (+20–+44) | +24 (+22–+25) | 112 (91–301) | 342 (321–362) | 3 of 5 |
| WiredTiger (B-tree) | 388 (388–389) | 388 (387–388) | 388 (387–388) | +1 (-0–+2) | -0 (-0–+1) | 2 (2–3) | 2 (2–3) | 0 of 5 |
