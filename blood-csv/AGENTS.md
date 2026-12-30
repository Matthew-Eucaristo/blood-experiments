# blood-csv

From-scratch CSV reader and a small SQL subset in Blood. Not a DuckDB replacement.

## Layout

- `csv.blood` — RFC 4180 parser, SIMD `u8x32` structural scan, type inference, quote-aware `chunk_ranges`
- `sql.blood` — lexer/parser for the supported subset; clear errors for everything else
- `exec.blood` — scan, filter, projection, hash aggregate, inner equi-join, top-N, optional `PoolTasks` parallel
- `value.blood` — int64 / double / string / date / null
- `main.blood` — CLI
- `tests/diff_duckdb.py` — fixtures, ≥1000 random queries vs DuckDB, threads=1 vs parallel, malformed input
- `bench/gen_data.py` — deterministic generator (fixed seeds; data is gitignored)
- `bench/run.py` — campaign; child `VmHWM`, not `ru_maxrss`
- `bench/plot.py` — charts from `bench/results.json`

Do not use Blood first-party `csv`, `sql`, or `bsqlite` packages, FFI, or code copied from other engines.

## Speedup

`peer_median / blood_median` wall time. Above 1 means Blood finished sooner. ±5% is a tie. Never mix 1-thread and all-cores tables. DuckDB CSV scan is the main reference; DuckDB is normally used with its own storage or Parquet.

## Pin

Toolchain **0.0.28**. `BLOOD_CPU=native` for the published binary; disclose that.

```sh
BLOOD_TOOLCHAIN=0.0.28 BLOOD_CPU=native blood build --release -o blood-csv
BLOOD_TOOLCHAIN=0.0.28 blood test
python3 tests/diff_duckdb.py 1000
python3 bench/gen_data.py
python3 bench/run.py
python3 bench/plot.py
```
