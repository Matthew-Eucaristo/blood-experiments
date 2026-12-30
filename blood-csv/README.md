# blood-csv

An experimental [RFC 4180](https://datatracker.ietf.org/doc/html/rfc4180) CSV reader and a small SQL query engine, written from scratch in [Blood](https://blood-lang.org) 0.0.28. It exists to see what a SIMD structural scan, columnar-ish batches, a hash aggregate, and an inner equi-join look like in a young systems language, measured honestly against DuckDB's CSV scan, Polars `scan_csv`, Miller, and a tiny C++/Rust scan kernel.

This is not a DuckDB replacement. DuckDB is normally used with its own storage or Parquet; the timed jobs here all read the same CSV so parse is included for everyone. The SQL subset is small. The originals remain the right tools.

Part of [blood-experiments](../README.md). Full tables: [COMPARISON.md](COMPARISON.md).

## Quick start

Pinned to **Blood 0.0.28**. From a newer Blood on `PATH`, `blood toolchain install 0.0.28`.

```sh
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.28
export PATH="$HOME/.blood/bin:$PATH"

BLOOD_TOOLCHAIN=0.0.28 BLOOD_CPU=native blood build --release -o blood-csv
BLOOD_TOOLCHAIN=0.0.28 blood test
./blood-csv --types qty:int64 -f t=file.csv -q 'SELECT COUNT(*) AS c FROM t'
```

`BLOOD_CPU=native` is disclosed on the published binary (Blood's default is x86-64-v3).

```sh
python3 tests/diff_duckdb.py 1000
python3 bench/gen_data.py          # deterministic; data is gitignored
python3 bench/run.py
python3 bench/plot.py
```

## What it implements

- RFC 4180 CSV: quotes, `""`, embedded newlines and delimiters, CRLF, empty field vs quoted empty string, header, missing final newline, wide rows, malformed-row errors
- Types: `int64`, `double`, `string`, `date` (`YYYY-MM-DD`), `null`
- SQL: `SELECT` columns/expressions, `WHERE` (comparisons, `AND`/`OR`/`NOT`, `IS NULL`, `LIKE` prefix/contains/suffix), `COUNT`/`SUM`/`AVG`/`MIN`/`MAX`/`COUNT DISTINCT`, `GROUP BY`, `HAVING`, `ORDER BY`, `LIMIT`, inner equi-join of two files
- SIMD `u8x32` structural scan, projection and predicate pushdown, hash aggregate, top-N for `ORDER BY LIMIT`
- `--threads 1` sequential; `--threads 0` (or N) uses `std.tasks.PoolTasks` with quote-aware chunk splits

Not implemented: subqueries, outer joins, window functions, `UNION`, `LIKE` `_`, `SELECT DISTINCT`, Blood first-party `csv`/`sql`/`bsqlite`, FFI.

## Type inference

Unquoted empty → null. Quoted empty → empty string. Integers that fit in i64 → `int64`; overflow that still parses as double → `double`; otherwise string. `YYYY-MM-DD` with a real calendar day → `date`. Everything else → `string`. Least-upper-bound on the inference sample (default 4096 rows): int+float → float; mixing date with numbers → string. `--types` wins over inference. Integer `SUM` is checked and errors on overflow. Float `SUM`/`AVG` is sequential IEEE-754 addition in scan order (not pairwise or Kahan).

## Correctness

Speed claims are gated on this:

- Blood unit tests (`blood test`): 26 / 26
- Differential vs DuckDB CLI on every benchmark query shape, plus **1000** randomized table/query pairs (nulls, quotes, unicode, negatives, extreme values, duplicates)
- Order-insensitive comparison unless `ORDER BY` fixes the order
- Float cells: relative 1e-6, absolute 1e-9
- `--threads 1` matched `--threads 4` on COUNT/SUM/GROUP BY/filter
- Chunk splits at every byte offset of a quoted-newline file; malformed unclosed quote is an error

## Results

Measured on a 4-core Xeon guest, warm page cache, Blood 0.0.28 `BLOOD_CPU=native`. Speedup is `peer_median / blood_median`. **Above 1 means Blood finished sooner.** ±5% is a tie. Headlines are **1 thread**. DuckDB 2.0.1 CSV scan is the main reference. Polars 2.2.0 light numbers include Python import (~160 ms).

| 1 thread geomean | vs DuckDB 2.0.1 | vs Polars 2.2.0 | vs Miller 6.13.0 |
|---|---:|---:|---:|
| Light (30 queries) | 5.31× | 20.73× | 6.64× |
| Medium (16 queries) | 0.85× loss | 1.17× | 9.52× |
| Heavy (8 queries, 10M) | 0.66× loss | 0.35× loss | 11.75× |

Light vs DuckDB is process start. Medium is a loss overall (COUNT still leads; GROUP BY, top-N, and especially full sort lose). Heavy COUNT is 1.59× vs DuckDB; multi-agg is 0.40×. Full sort of 1M ints is 0.041×. All-cores heavy vs DuckDB is 0.38×. Batch of 500 tiny files: Blood 0.73 s, DuckDB 18.43 s (startup). Peak RSS on 10M COUNT: Blood 256 MiB (the file), DuckDB 164 MiB. Binary 744 KiB; clean Blood build 0.638 s.

Full tables, noisy cells, and every loss: [COMPARISON.md](COMPARISON.md). Raw rows: `bench/results.json`.

![summary](bench/charts/summary-card.png)

## Architecture

`find_struct` scans 32-byte lanes for `,` / `"` / CR / LF. Records are parsed into `Span`s; only needed columns are materialized. Aggregates without `GROUP BY` stream; `GROUP BY` uses `Map<Vec<u8>, GRow>`. `ORDER BY LIMIT` keeps a bounded top-N. Parallel mode splits on record starts, never inside a quoted field.

Files are read with `Fs.read` (whole file). Streaming filters still bound the output; the input buffer is the file.

## Known gaps

- Whole-file load, not mmap or chunked I/O; RSS tracks input size
- No spill-to-disk; high-cardinality `GROUP BY` and full `ORDER BY` (no `LIMIT`) materialize
- Join is in-memory hash join of two files
- No decimal type; dates are days since 1970-01-01
- 50M-row file skipped when RAM is tight
