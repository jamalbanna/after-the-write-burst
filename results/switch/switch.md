# When does acting pay off? `results/switch`

Median, range in brackets.

| Policy | Action | Reads served vs nothing | Paid off after (s) | Never paid off | Reads/s at the end | Written after the shift (GB) | Final size (GB) | Cleanup took (s) |
|---|---|---|---|---|---|---|---|---|
| Leveled | do nothing | – | – | – | 15070 (14607 to 15537) | 22.7 (20.3 to 30.0) | 11.5 (11.3 to 11.7) | – |
| Leveled | clean up fully | +5% (+0% to +13%) | 1029 (299 to 1721) | 0 of 5 | 16957 (16597 to 17070) | 33.6 (28.1 to 35.2) | 10.3 (10.3 to 11.4) | 338 (278 to 357) |
| Universal | do nothing | – | – | – | 9963 (8795 to 11103) | 9.9 (6.1 to 14.0) | 18.9 (14.6 to 24.2) | – |
| Universal | clean up fully | +66% (+46% to +76%) | 354 (187 to 380) | 0 of 5 | 16999 (16842 to 17089) | 16.6 (15.0 to 19.6) | 10.3 (10.3 to 10.3) | 208 (170 to 233) |
| Universal | switch to leveled | +42% (+32% to +68%) | 501 (347 to 776) | 0 of 5 | 15811 (15647 to 15944) | 19.3 (16.9 to 37.4) | 11.5 (11.3 to 11.6) | – |
