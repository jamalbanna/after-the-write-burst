# After the Write Burst

Code and data for the paper *After the Write Burst: What Rest Does and Does Not Repair in Key-Value Storage Engines* by Jamal Al Banna.

The benchmark measures how reads recover when a write-heavy phase turns into a read-heavy one. It compares three states that hold identical data:

| State | Meaning |
|---|---|
| `just` | reads start right after the updates |
| `rested` | reads start after the engine had time to finish its background work |
| `fresh` | the same final data, loaded once in key order |

`just` minus `rested` is the temporary slowdown. `rested` minus `fresh` is the lasting one.

## Check the paper's numbers

Needs Python 3 with scipy, and matplotlib for the figures. No database is needed.

```bash
./check_results.sh          # validates all runs, recomputes the numbers, compares with the stored output
python3 paper_figures.py    # redraws the figures into figures/ (the paper uses Times New Roman)
```

## Results

The paper uses 193 runs:

| Folder in `results/` | Runs | Content |
|---|---|---|
| `main` | 60 | RocksDB leveled, leveled with read-triggered compaction, universal, and WiredTiger |
| `switch` | 25 | acting at the shift: full compaction, or switching from universal to leveled |
| `endure` | 30 | leveled compaction with the size ratio recommended by Endure |
| `settings` | 19 | universal with a 25% space limit, WiredTiger with 4 KB leaf pages |
| `settings-just` | 5 | the 25% limit with reads right after the burst |
| `skew` | 54 | the three states again with uneven (Zipfian 0.99) requests |

Not counted in the 193: `drift`, `drift-2` and `drift-3` repeat seven runs to check that the server's speed had not changed. `skew_runs.sh` explains why the check in `drift-3` was compared with `main`. `void-1-reopen-compaction` holds two runs from an early version with a mistake, explained in its `NOTE.md`. Small trial runs are not included.

Each run folder has `summary.json` (totals), `samples.csv` (measurements over time), `engine_report.txt` and `log.txt`. `plan.json` records the options, the machine and the hash of the program used.

The benchmark grew between batches, so `main`, `switch`, `endure` and `settings` each keep their source as `bench_used.cc`. `settings-just` and `skew` used the same program as `settings`. Comparisons between batches are approximate, because the batches ran on different days.

## Files

| File | What it does |
|---|---|
| `bench.cc` | one run: one engine, one starting state |
| `run_all.py` | all runs in random order; skips finished ones |
| `validate.py` | checks that each run is complete and correct |
| `analyze.py` | tables and graphs; its header defines recovery |
| `switch_analysis.py` | when acting at the shift pays off |
| `paper_*.py`, `*_check.py`, `*_extra.py`, `why.py` | numbers and figures in the paper |
| `endure/` | how we got settings from the published [Endure](https://github.com/BU-DiSC/endure) tuner |
| `setup_server.sh` | builds RocksDB 11.14.0, WiredTiger 11.3.1 and the benchmark on Linux |
| `*_runs.sh` | the scripts that ran each batch |

`just25_check.py` and `skew_check.py` were written before their runs, and `just25_extra.py` and `skew_extra.py` after seeing the results. `setup_arce.sh` builds ArceKV, which we tried but which is not part of the paper's results.

## Run it yourself

Build on Linux with `./setup_server.sh`, then try a short test (a few minutes):

```bash
python3 run_all.py --out results/check --db /path/on/ssd --repeats 1 --cooldown 5 -- --records=200000 --updates=400000 --cache_mb=32 --memtable_mb=8 --read_secs=10 --rest_min=12
```

The full-size main batch:

```bash
python3 run_all.py --out results/my-main --db /path/on/ssd --repeats 5 --trim -- --records=10000000 --updates=20000000 --cache_mb=2048 --read_secs=600 --rest_min=300
```

`--db` must be on a local SSD. We used an Azure Standard_D4ds_v4 machine. The `*_runs.sh` scripts were written for that machine: they use `sudo` to create `/mnt/shift` and add an entry to your crontab, so read them before running one.

## Same for every engine

- 16-byte keys, 1,000-byte values, no compression
- Changes are logged but not forced to disk on every write
- The same updates in the same order per thread, so the final data is identical
- Every read phase starts with an empty engine cache
- Every value read is checked, and all records are checked at the end

## Known limits

- One machine type and one dataset size. Most runs update records evenly; only `skew` does not.
- Each thread waits for its last read before it sends the next.
- `cache_mb` is the engine's cache. RocksDB also uses write buffers on top of it.
- One thread loads the keys in order, the best case for a fresh database.
- On macOS WiredTiger cannot bypass the system cache, so use Linux for measurements.

## Use of AI

Claude (Anthropic) was used to write the benchmark and analysis code and to run the experiments, as the paper states.

## Licence

MIT, see `LICENSE`. It covers the code and the results in this repository. RocksDB, WiredTiger, Endure and ArceKV are not included and have their own licences.
