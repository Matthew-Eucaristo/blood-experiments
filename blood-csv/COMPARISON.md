# blood-csv vs DuckDB, Polars, and Miller

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares a from-scratch Blood CSV reader and SQL subset with **DuckDB's CSV scan** (main reference), Polars lazy `scan_csv`, Miller where the query is equivalent, and a tiny C++/Rust scan+aggregate kernel. Every timing below is taken from `bench/results.json`. Charts live in `bench/charts/`.

This is an experiment, not a DuckDB replacement. DuckDB is normally used with its own storage or Parquet. Timed jobs all read the same CSV, so parse is included for every engine. One extra DuckDB `CREATE TABLE` then query row is labelled **not equivalent**.

Speedup is `peer_median / blood_median`. **Above 1 means Blood finished sooner.** A ratio inside ±5% is a tie. 1-thread and all-cores tables are never mixed. Light geomean is kept but is **not** the headline (process start / Python import).

## Engine fixes vs review of 2541675

| Path | Root cause | Before | After |
|---|---|---|---|
| FULL SORT 1M int64 | cloned `Vec<Value>` per comparison | 7.43 s vs DuckDB 0.31 s | **0.166 s** (1.88× vs DuckDB 0.313 s); radix i64 keys + `Bytes.push_i64` |
| GROUP BY / agg / top-N / join | `Vec<Value>` per row | 2–2.5× slower than DuckDB on heavy group-bys | typed columns + `Map<i64>`/`Map<str>`. Low-card 10M GROUP BY is a tie (1.00×). High-card 1M keys at 10M rows is still a loss (11.3 s vs 1.56 s) |
| PARALLEL COUNT 10M | serial whole-file read + serial boundary scan | 0.636 s (1t) / 0.653 s (4t) | **1.031 s / 0.291 s** (4t is 3.5× the 1-thread COUNT) |
| MEMORY | `Fs.read` of the whole file | RSS ≈ file size (10M COUNT ~256 MiB) | 8 MiB chunks + carry-over: 10M COUNT **20.5 MiB**, 50M COUNT **20.5 MiB** (file is 1.52 GiB) |

## Correctness

Gated before these numbers: Blood unit tests; fixtures; 200+ random pairs vs DuckDB (float rel 1e-6, abs 1e-9); **every published query on the actual benchmark files at 1 and 4 threads**; tables larger than one I/O chunk with joins, HAVING, multi-column GROUP BY, NULL ordering, LIKE, dates, and quoted newlines. Result hashes live in `bench/correctness.json` when generated.

![summary](bench/charts/summary-card.png)

## Geometric means

Queries included in each mean are listed in the last column (shape names). Miller is omitted from a cell when there is no equivalent command.

### 1 thread (`taskset -c 0`)

| Tier | vs DuckDB | vs Polars | vs Miller | Queries in mean |
|---|---:|---:|---:|---|
| light | 7.961× | 30.668× | 10.469× | 30: numeric_1k/count, numeric_1k/sum, numeric_1k/filter, numeric_1k/project, numeric_1k/group_low, numeric_1k/group_high, numeric_1k/multi_agg, numeric_1k/count_distinct, numeric_1k/topn, numeric_1k/sort, numeric_10k/count, numeric_10k/sum, numeric_100k/count, numeric_100k/sum, numeric_100k/filter, numeric_100k/project, numeric_100k/group_low, numeric_100k/group_high, numeric_100k/multi_agg, numeric_100k/count_distinct, numeric_100k/topn, numeric_100k/sort, string_100k/count, string_100k/filter, string_100k/group_low, string_100k/group_high, quoted_100k/count, quoted_100k/sum, quoted_100k/filter, join:count |
| medium | 1.206× | 1.646× | 14.615× | 16: numeric_1m/count, numeric_1m/sum, numeric_1m/filter, numeric_1m/project, numeric_1m/group_low, numeric_1m/group_high, numeric_1m/multi_agg, numeric_1m/count_distinct, numeric_1m/topn, numeric_1m/sort, string_1m/count, string_1m/filter, string_1m/group_low, quoted_1m/count, quoted_1m/sum, join:count |
| heavy | 0.787× loss | 0.335× loss | 12.431× | 11: numeric_10m/count, numeric_10m/sum, numeric_10m/filter, numeric_10m/group_low, numeric_10m/group_high, numeric_10m/multi_agg, numeric_10m/count_distinct, numeric_10m/topn, numeric_50m/count, numeric_50m/filter, numeric_50m/group_low |

### All cores

| Tier | vs DuckDB | vs Polars | vs Miller | Queries in mean |
|---|---:|---:|---:|---|
| light | 7.966× | 30.762× | 8.221× | 30: numeric_1k/count, numeric_1k/sum, numeric_1k/filter, numeric_1k/project, numeric_1k/group_low, numeric_1k/group_high, numeric_1k/multi_agg, numeric_1k/count_distinct, numeric_1k/topn, numeric_1k/sort, numeric_10k/count, numeric_10k/sum, numeric_100k/count, numeric_100k/sum, numeric_100k/filter, numeric_100k/project, numeric_100k/group_low, numeric_100k/group_high, numeric_100k/multi_agg, numeric_100k/count_distinct, numeric_100k/topn, numeric_100k/sort, string_100k/count, string_100k/filter, string_100k/group_low, string_100k/group_high, quoted_100k/count, quoted_100k/sum, quoted_100k/filter, join:count |
| medium | 1.722× | 3.687× | 24.365× | 16: numeric_1m/count, numeric_1m/sum, numeric_1m/filter, numeric_1m/project, numeric_1m/group_low, numeric_1m/group_high, numeric_1m/multi_agg, numeric_1m/count_distinct, numeric_1m/topn, numeric_1m/sort, string_1m/count, string_1m/filter, string_1m/group_low, quoted_1m/count, quoted_1m/sum, join:count |
| heavy | 0.934× loss | 0.589× loss | 27.850× | 11: numeric_10m/count, numeric_10m/sum, numeric_10m/filter, numeric_10m/group_low, numeric_10m/group_high, numeric_10m/multi_agg, numeric_10m/count_distinct, numeric_10m/topn, numeric_50m/count, numeric_50m/filter, numeric_50m/group_low |

## How to read the numbers

| Term | Meaning |
|---|---|
| median | Median whole-process wall time, warm page cache |
| speedup | `peer / Blood`. Above 1 means Blood finished sooner |
| win / tie / loss | ≥ 1.05 / inside 0.95–1.05 / ≤ 0.95 |
| RSS | Child `/proc/<pid>/status` `VmHWM`. Not `wait4` `ru_maxrss` |
| * | Noisy cell: (max−min) > 5% of that engine's median |

## Machine and versions

| Item | Value |
|---|---|
| CPU | Intel(R) Xeon(R) Processor |
| Cores | 4 |
| Platform | Linux-6.12.120+-x86_64-with-glibc2.39 |
| Blood | blood-csv-0.1.0 toolchain 0.0.28 `BLOOD_CPU=native` |
| DuckDB | v2.0.1 |
| Polars | 2.2.0 |
| Miller | mlr 6.13.0 |
| rustc | rustc 1.101.0 (4fe83d837 2026-12-22) |
| g++ | g++ (Ubuntu 13.3.0-6ubuntu2~24.04.2) 13.3.0 |
| Page cache | warm (files read through once before each file's first timed job) |
| Pin | taskset -c 0 for 1-thread; taskset -c 0..N-1 for all-cores |
| RSS | child /proc/pid/status VmHWM, not wait4 ru_maxrss |
| DuckDB note | DuckDB is normally used with its own storage or Parquet. Timed jobs are CSV scans so parse is included. |
| Float SUM | Blood SUM(double) is sequential IEEE-754 addition in scan order. |
| Polars | collect(engine='streaming') on every LazyFrame; POLARS_MAX_THREADS set to the job's thread count |
| Wall | blocking wait4; RSS sampled in a separate child |
| Headline | medium and heavy 1-thread vs DuckDB; light is startup-dominated and is not the headline |
| Blood binary | 924,064 bytes |
| Blood clean build | 4.926 s (ok; BLOOD_OBJ_CACHE=0; ~/.cache/blood/objs and ~/.cache/blood/v1/ws emptied. Incremental is a later default-cache release build (labelled separately).)
| Blood incremental build | 0.274 s (labelled separately; object cache on)
| rustc flags | `-O -C target-cpu=native -C opt-level=3` |
| g++ flags | `-O3 -march=native -mtune=native -std=c++17` |
| Rust kernel | 4,649,960 bytes |
| C++ kernel | 32,944 bytes |

## Methodology

- Official builds. Blood **0.0.28** release, `BLOOD_CPU=native` (disclosed).
- Explicit column types for every engine. Auto-detect is a separate extra row.
- Warm page cache (each file read through once before its first timed job). Cold cache was not measured.
- Pin: 1-thread `taskset -c 0`; all-cores `taskset -c 0..N-1`. DuckDB `SET threads=N`. Polars `POLARS_MAX_THREADS=N` and `collect(engine='streaming')` on every LazyFrame.
- Warmup then ≥5 interleaved repeats (21 when the median is under 50 ms). Median and min–max recorded. Wall time is a blocking `wait4`; RSS is a separate child.
- Everyone writes a result sink so no engine can skip the work.
- Float SUM in Blood is sequential IEEE-754 in scan order.
- Miller join is `mlr join -j id -f RIGHT then count LEFT` (`-f` is Miller's in-memory left file). Miller sort/top-N on 10M and 50M is omitted (materializes; previously SIGKILL/OOM). Miller output is not SQL.
- Clean Blood build: `BLOOD_OBJ_CACHE=0` and `~/.cache/blood/objs` emptied. Incremental is labelled separately.
- rustc flags `-O -C target-cpu=native -C opt-level=3`; g++ `-O3 -march=native -mtune=native -std=c++17`. C++ kernel includes GROUP BY (`groupsum`).

## File sizes

| File | Bytes |
|---|---:|
| `numeric_1k.csv` | 21,640 (0.02 MiB) |
| `numeric_10k.csv` | 235,961 (0.23 MiB) |
| `join_left_100k.csv` | 884,260 (0.84 MiB) |
| `quoted_100k.csv` | 1,990,889 (1.90 MiB) |
| `numeric_100k.csv` | 2,558,164 (2.44 MiB) |
| `string_100k.csv` | 2,653,394 (2.53 MiB) |
| `join_left_1m.csv` | 10,041,378 (9.58 MiB) |
| `quoted_1m.csv` | 21,482,539 (20.49 MiB) |
| `numeric_1m.csv` | 26,579,438 (25.35 MiB) |
| `string_1m.csv` | 27,546,412 (26.27 MiB) |
| `numeric_10m.csv` | 285,776,925 (272.54 MiB) |
| `numeric_50m.csv` | 1,517,779,143 (1447.47 MiB) |

Win / loss / tie is in the vs-peer columns. `*` on a time cell means that engine's (max−min) exceeded 5% of its median.

### Remaining noisy cells

1-thread: 69 — light:numeric_1k.csv:count blood, light:numeric_1k.csv:count miller, light:numeric_1k.csv:count rust, light:numeric_1k.csv:count cpp, light:numeric_1k.csv:sum blood, light:numeric_1k.csv:sum rust, light:numeric_1k.csv:sum cpp, light:numeric_1k.csv:filter blood, light:numeric_1k.csv:filter miller, light:numeric_1k.csv:project blood, light:numeric_1k.csv:project miller, light:numeric_1k.csv:group_low blood, light:numeric_1k.csv:group_low rust, light:numeric_1k.csv:group_low cpp, light:numeric_1k.csv:group_high blood, light:numeric_1k.csv:multi_agg blood, light:numeric_1k.csv:count_distinct blood, light:numeric_1k.csv:topn blood, light:numeric_1k.csv:topn miller, light:numeric_1k.csv:sort blood, light:numeric_10k.csv:count blood, light:numeric_10k.csv:count rust, light:numeric_10k.csv:count cpp, light:numeric_10k.csv:sum blood, light:numeric_10k.csv:sum polars, light:numeric_10k.csv:sum rust, light:numeric_10k.csv:sum cpp, light:numeric_100k.csv:sum duckdb, light:numeric_100k.csv:sum polars, light:numeric_100k.csv:filter blood, light:numeric_100k.csv:filter duckdb, light:numeric_100k.csv:filter polars, light:numeric_100k.csv:filter miller, light:numeric_100k.csv:project blood, light:numeric_100k.csv:project duckdb, light:numeric_100k.csv:project miller, light:numeric_100k.csv:group_low blood, light:numeric_100k.csv:group_low miller, light:numeric_100k.csv:group_low cpp, light:numeric_100k.csv:group_high blood, light:numeric_100k.csv:group_high duckdb, light:numeric_100k.csv:count_distinct duckdb, light:numeric_100k.csv:count_distinct polars, light:numeric_100k.csv:topn blood, light:numeric_100k.csv:topn duckdb, light:numeric_100k.csv:topn miller, light:numeric_100k.csv:sort blood, light:numeric_100k.csv:sort miller, light:string_100k.csv:count blood, light:string_100k.csv:count duckdb, light:string_100k.csv:count polars, light:string_100k.csv:group_low blood, light:string_100k.csv:group_high blood, medium:numeric_1m.csv:count rust, medium:numeric_1m.csv:sum miller, medium:numeric_1m.csv:project miller, medium:numeric_1m.csv:group_low miller, medium:numeric_1m.csv:topn miller, medium:string_1m.csv:count miller, medium:string_1m.csv:filter blood, medium:string_1m.csv:filter miller, medium:string_1m.csv:group_low blood, medium:string_1m.csv:group_low miller, medium:quoted_1m.csv:count miller, medium:quoted_1m.csv:sum miller, heavy:numeric_10m.csv:group_high blood, heavy:numeric_10m.csv:count_distinct polars, heavy:numeric_50m.csv:count miller, heavy:numeric_50m.csv:group_low cpp.

All-cores: 180 — light:numeric_1k.csv:count blood, light:numeric_1k.csv:count duckdb, light:numeric_1k.csv:count miller, light:numeric_1k.csv:count rust, light:numeric_1k.csv:count cpp, light:numeric_1k.csv:sum blood, light:numeric_1k.csv:sum duckdb, light:numeric_1k.csv:sum polars, light:numeric_1k.csv:sum miller, light:numeric_1k.csv:sum rust, light:numeric_1k.csv:sum cpp, light:numeric_1k.csv:filter blood, light:numeric_1k.csv:filter duckdb, light:numeric_1k.csv:filter miller, light:numeric_1k.csv:project blood, light:numeric_1k.csv:project duckdb, light:numeric_1k.csv:project polars, light:numeric_1k.csv:project miller, light:numeric_1k.csv:group_low blood, light:numeric_1k.csv:group_low duckdb, light:numeric_1k.csv:group_low polars, light:numeric_1k.csv:group_low miller, light:numeric_1k.csv:group_low rust, light:numeric_1k.csv:group_high blood, light:numeric_1k.csv:group_high duckdb, light:numeric_1k.csv:multi_agg blood, light:numeric_1k.csv:multi_agg duckdb, light:numeric_1k.csv:multi_agg polars, light:numeric_1k.csv:count_distinct blood, light:numeric_1k.csv:count_distinct duckdb, light:numeric_1k.csv:topn blood, light:numeric_1k.csv:topn polars, light:numeric_1k.csv:topn miller, light:numeric_1k.csv:sort blood, light:numeric_1k.csv:sort duckdb, light:numeric_1k.csv:sort polars, light:numeric_1k.csv:sort miller, light:numeric_10k.csv:count blood, light:numeric_10k.csv:count duckdb, light:numeric_10k.csv:count miller, light:numeric_10k.csv:count cpp, light:numeric_10k.csv:sum blood, light:numeric_10k.csv:sum duckdb, light:numeric_10k.csv:sum miller, light:numeric_10k.csv:sum rust, light:numeric_10k.csv:sum cpp, light:numeric_100k.csv:count blood, light:numeric_100k.csv:count duckdb, light:numeric_100k.csv:count miller, light:numeric_100k.csv:count rust, light:numeric_100k.csv:count cpp, light:numeric_100k.csv:sum blood, light:numeric_100k.csv:sum duckdb, light:numeric_100k.csv:sum polars, light:numeric_100k.csv:sum miller, light:numeric_100k.csv:filter blood, light:numeric_100k.csv:filter duckdb, light:numeric_100k.csv:filter polars, light:numeric_100k.csv:filter miller, light:numeric_100k.csv:project blood, light:numeric_100k.csv:project duckdb, light:numeric_100k.csv:project miller, light:numeric_100k.csv:group_low blood, light:numeric_100k.csv:group_low polars, light:numeric_100k.csv:group_low miller, light:numeric_100k.csv:group_high blood, light:numeric_100k.csv:group_high duckdb, light:numeric_100k.csv:multi_agg blood, light:numeric_100k.csv:multi_agg duckdb, light:numeric_100k.csv:count_distinct blood, light:numeric_100k.csv:count_distinct polars, light:numeric_100k.csv:topn blood, light:numeric_100k.csv:topn duckdb, light:numeric_100k.csv:topn polars, light:numeric_100k.csv:topn miller, light:numeric_100k.csv:sort blood, light:numeric_100k.csv:sort duckdb, light:numeric_100k.csv:sort miller, light:string_100k.csv:count blood, light:string_100k.csv:count duckdb, light:string_100k.csv:count polars, light:string_100k.csv:count miller, light:string_100k.csv:filter blood, light:string_100k.csv:filter duckdb, light:string_100k.csv:filter polars, light:string_100k.csv:filter miller, light:string_100k.csv:group_low blood, light:string_100k.csv:group_low duckdb, light:string_100k.csv:group_low miller, light:string_100k.csv:group_high blood, light:string_100k.csv:group_high duckdb, light:string_100k.csv:group_high polars, light:quoted_100k.csv:count blood, light:quoted_100k.csv:count duckdb, light:quoted_100k.csv:count polars, light:quoted_100k.csv:count miller, light:quoted_100k.csv:sum blood, light:quoted_100k.csv:sum duckdb, light:quoted_100k.csv:sum polars, light:quoted_100k.csv:sum miller, light:quoted_100k.csv:filter blood, light:quoted_100k.csv:filter duckdb, light:quoted_100k.csv:filter polars, light:quoted_100k.csv:filter miller, medium:numeric_1m.csv:count blood, medium:numeric_1m.csv:count duckdb, medium:numeric_1m.csv:count polars, medium:numeric_1m.csv:count miller, medium:numeric_1m.csv:count rust, medium:numeric_1m.csv:count cpp, medium:numeric_1m.csv:sum blood, medium:numeric_1m.csv:sum duckdb, medium:numeric_1m.csv:sum polars, medium:numeric_1m.csv:sum miller, medium:numeric_1m.csv:sum rust, medium:numeric_1m.csv:sum cpp, medium:numeric_1m.csv:filter blood, medium:numeric_1m.csv:filter polars, medium:numeric_1m.csv:project blood, medium:numeric_1m.csv:project polars, medium:numeric_1m.csv:project miller, medium:numeric_1m.csv:group_low blood, medium:numeric_1m.csv:group_low duckdb, medium:numeric_1m.csv:group_low polars, medium:numeric_1m.csv:group_low cpp, medium:numeric_1m.csv:group_high blood, medium:numeric_1m.csv:multi_agg blood, medium:numeric_1m.csv:multi_agg duckdb, medium:numeric_1m.csv:multi_agg polars, medium:numeric_1m.csv:count_distinct blood, medium:numeric_1m.csv:count_distinct duckdb, medium:numeric_1m.csv:topn blood, medium:numeric_1m.csv:topn duckdb, medium:numeric_1m.csv:topn polars, medium:numeric_1m.csv:topn miller, medium:numeric_1m.csv:sort blood, medium:numeric_1m.csv:sort polars, medium:numeric_1m.csv:sort miller, medium:string_1m.csv:count blood, medium:string_1m.csv:count duckdb, medium:string_1m.csv:count polars, medium:string_1m.csv:count miller, medium:string_1m.csv:filter blood, medium:string_1m.csv:filter duckdb, medium:string_1m.csv:filter polars, medium:string_1m.csv:group_low blood, medium:quoted_1m.csv:count blood, medium:quoted_1m.csv:count duckdb, medium:quoted_1m.csv:sum blood, medium:quoted_1m.csv:sum duckdb, medium:quoted_1m.csv:sum polars, heavy:numeric_10m.csv:count duckdb, heavy:numeric_10m.csv:count cpp, heavy:numeric_10m.csv:sum duckdb, heavy:numeric_10m.csv:sum miller, heavy:numeric_10m.csv:sum cpp, heavy:numeric_10m.csv:group_low blood, heavy:numeric_10m.csv:group_low duckdb, heavy:numeric_10m.csv:group_low polars, heavy:numeric_10m.csv:group_low cpp, heavy:numeric_10m.csv:multi_agg blood, heavy:numeric_10m.csv:multi_agg polars, heavy:numeric_10m.csv:count_distinct blood, heavy:numeric_10m.csv:count_distinct duckdb, heavy:numeric_10m.csv:count_distinct polars, heavy:numeric_10m.csv:topn duckdb, heavy:numeric_50m.csv:count miller, heavy:numeric_50m.csv:count cpp, heavy:numeric_50m.csv:filter polars, heavy:numeric_50m.csv:filter miller, heavy:numeric_50m.csv:group_low miller, heavy:numeric_50m.csv:group_low cpp, light:join:count blood, light:join:count duckdb, light:join:count polars, light:join:count miller, medium:join:count blood, medium:join:count duckdb, medium:join:count polars, medium:join:count miller.

## 1 thread

| Job | File | Blood | DuckDB | vs DuckDB | Polars | vs Polars | Miller | vs Miller |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `count` * | numeric_1k.csv | 1.26 ms* | 35.95 ms | 28.539× win | 163.06 ms | 129.431× win | 4.83 ms* | 3.833× win |
| `sum` * | numeric_1k.csv | 1.42 ms* | 36.49 ms | 25.690× win | 164.50 ms | 115.810× win | 5.26 ms | 3.700× win |
| `filter` * | numeric_1k.csv | 1.43 ms* | 36.51 ms | 25.465× win | 162.68 ms | 113.469× win | 5.32 ms* | 3.707× win |
| `project` * | numeric_1k.csv | 1.41 ms* | 34.16 ms | 24.149× win | 163.46 ms | 115.554× win | 5.33 ms* | 3.769× win |
| `group_low` * | numeric_1k.csv | 1.44 ms* | 37.16 ms | 25.793× win | 162.42 ms | 112.751× win | 5.65 ms | 3.922× win |
| `group_high` * | numeric_1k.csv | 2.92 ms* | 37.37 ms | 12.789× win | 164.36 ms | 56.245× win | — | — |
| `multi_agg` * | numeric_1k.csv | 1.46 ms* | 37.32 ms | 25.579× win | 163.44 ms | 112.036× win | — | — |
| `count_distinct` * | numeric_1k.csv | 1.35 ms* | 37.08 ms | 27.424× win | 161.55 ms | 119.475× win | — | — |
| `topn` * | numeric_1k.csv | 1.34 ms* | 36.18 ms | 27.042× win | 163.51 ms | 122.225× win | 5.33 ms* | 3.987× win |
| `sort` * | numeric_1k.csv | 1.44 ms* | 36.39 ms | 25.195× win | 163.15 ms | 112.957× win | 5.77 ms | 3.997× win |
| `count` * | numeric_10k.csv | 2.29 ms* | 37.16 ms | 16.251× win | 165.20 ms | 72.244× win | 16.94 ms | 7.406× win |
| `sum` * | numeric_10k.csv | 2.26 ms* | 37.06 ms | 16.416× win | 165.91 ms* | 73.494× win | 19.18 ms | 8.497× win |
| `count` | numeric_100k.csv | 9.07 ms | 45.71 ms | 5.037× win | 162.41 ms | 17.897× win | 146.60 ms | 16.154× win |
| `sum` * | numeric_100k.csv | 9.51 ms | 45.55 ms* | 4.791× win | 173.50 ms* | 18.247× win | 166.79 ms | 17.542× win |
| `filter` * | numeric_100k.csv | 9.41 ms* | 45.77 ms* | 4.866× win | 169.35 ms* | 18.002× win | 168.70 ms* | 17.933× win |
| `project` * | numeric_100k.csv | 10.10 ms* | 47.05 ms* | 4.658× win | 171.79 ms | 17.011× win | 188.83 ms* | 18.698× win |
| `group_low` * | numeric_100k.csv | 12.58 ms* | 50.19 ms | 3.990× win | 175.21 ms | 13.928× win | 207.62 ms* | 16.505× win |
| `group_high` * | numeric_100k.csv | 206.14 ms* | 69.97 ms* | 0.339× loss | 171.40 ms | 0.831× loss | — | — |
| `multi_agg` | numeric_100k.csv | 16.63 ms | 55.67 ms | 3.347× win | 171.53 ms | 10.313× win | — | — |
| `count_distinct` * | numeric_100k.csv | 11.96 ms | 50.09 ms* | 4.187× win | 167.62 ms* | 14.013× win | — | — |
| `topn` * | numeric_100k.csv | 9.54 ms* | 46.19 ms* | 4.840× win | 169.61 ms | 17.773× win | 306.14 ms* | 32.079× win |
| `sort` * | numeric_100k.csv | 14.41 ms* | 61.67 ms | 4.278× win | 165.46 ms | 11.478× win | 405.77 ms* | 28.149× win |
| `count` * | string_100k.csv | 7.21 ms* | 45.01 ms* | 6.245× win | 166.72 ms* | 23.131× win | 127.14 ms | 17.639× win |
| `filter` | string_100k.csv | 8.12 ms | 45.27 ms | 5.572× win | 172.13 ms | 21.187× win | 151.28 ms | 18.620× win |
| `group_low` * | string_100k.csv | 8.22 ms* | 48.17 ms | 5.861× win | 175.57 ms | 21.360× win | 150.18 ms | 18.271× win |
| `group_high` * | string_100k.csv | 15.95 ms* | 48.62 ms | 3.049× win | 176.03 ms | 11.040× win | — | — |
| `count` | quoted_100k.csv | 7.66 ms | 45.28 ms | 5.909× win | 167.36 ms | 21.841× win | 108.29 ms | 14.132× win |
| `sum` | quoted_100k.csv | 8.44 ms | 45.33 ms | 5.374× win | 168.82 ms | 20.014× win | 141.75 ms | 16.804× win |
| `filter` | quoted_100k.csv | 8.17 ms | 44.87 ms | 5.492× win | 169.58 ms | 20.758× win | 141.00 ms | 17.259× win |
| `count` | numeric_1m.csv | 107.23 ms | 143.62 ms | 1.339× win | 175.49 ms | 1.637× win | 1.283 s | 11.968× win |
| `sum` * | numeric_1m.csv | 111.87 ms | 139.74 ms | 1.249× win | 209.63 ms | 1.874× win | 1.487 s* | 13.292× win |
| `filter` | numeric_1m.csv | 112.22 ms | 145.20 ms | 1.294× win | 219.50 ms | 1.956× win | 1.559 s | 13.894× win |
| `project` * | numeric_1m.csv | 115.46 ms | 177.82 ms | 1.540× win | 227.54 ms | 1.971× win | 1.642 s* | 14.218× win |
| `group_low` * | numeric_1m.csv | 144.27 ms | 184.94 ms | 1.282× win | 238.52 ms | 1.653× win | 1.852 s* | 12.833× win |
| `group_high` | numeric_1m.csv | 640.24 ms | 196.23 ms | 0.307× loss | 268.99 ms | 0.420× loss | — | — |
| `multi_agg` | numeric_1m.csv | 183.38 ms | 217.24 ms | 1.185× win | 269.25 ms | 1.468× win | — | — |
| `count_distinct` | numeric_1m.csv | 139.21 ms | 171.05 ms | 1.229× win | 230.15 ms | 1.653× win | — | — |
| `topn` * | numeric_1m.csv | 110.94 ms | 146.63 ms | 1.322× win | 222.38 ms | 2.004× win | 3.410 s* | 30.737× win |
| `sort` | numeric_1m.csv | 166.34 ms | 313.11 ms | 1.882× win | 234.88 ms | 1.412× win | 5.340 s | 32.104× win |
| `count` * | string_1m.csv | 74.58 ms | 128.32 ms | 1.721× win | 172.48 ms | 2.313× win | 1.026 s* | 13.762× win |
| `filter` * | string_1m.csv | 89.85 ms* | 132.07 ms | 1.470× win | 218.02 ms | 2.426× win | 1.280 s* | 14.250× win |
| `group_low` * | string_1m.csv | 98.84 ms* | 150.67 ms | 1.524× win | 230.52 ms | 2.332× win | 1.218 s* | 12.324× win |
| `count` * | quoted_1m.csv | 88.44 ms | 134.59 ms | 1.522× win | 171.45 ms | 1.939× win | 876.04 ms* | 9.906× win |
| `sum` * | quoted_1m.csv | 99.67 ms | 133.38 ms | 1.338× win | 207.48 ms | 2.082× win | 1.114 s* | 11.180× win |
| `count` | numeric_10m.csv | 1.031 s | 1.042 s | 1.010× tie | 248.50 ms | 0.241× loss | 11.892 s | 11.534× win |
| `sum` | numeric_10m.csv | 1.075 s | 1.007 s | 0.936× loss | 570.55 ms | 0.531× loss | 13.661 s | 12.709× win |
| `filter` | numeric_10m.csv | 1.066 s | 985.75 ms | 0.925× loss | 537.12 ms | 0.504× loss | 14.340 s | 13.455× win |
| `group_low` | numeric_10m.csv | 1.378 s | 1.379 s | 1.001× tie | 712.94 ms | 0.517× loss | 17.081 s | 12.394× win |
| `group_high` * | numeric_10m.csv | 11.288 s* | 1.560 s | 0.138× loss | 977.50 ms | 0.087× loss | — | — |
| `multi_agg` | numeric_10m.csv | 1.759 s | 1.648 s | 0.937× loss | 962.51 ms | 0.547× loss | — | — |
| `count_distinct` * | numeric_10m.csv | 1.310 s | 1.195 s | 0.912× loss | 621.30 ms* | 0.474× loss | — | — |
| `topn` | numeric_10m.csv | 1.049 s | 1.007 s | 0.960× tie | 599.94 ms | 0.572× loss | — | — |
| `count` * | numeric_50m.csv | 5.067 s | 4.547 s | 0.897× loss | 526.91 ms | 0.104× loss | 59.289 s* | 11.702× win |
| `filter` | numeric_50m.csv | 5.354 s | 4.689 s | 0.876× loss | 1.764 s | 0.330× loss | 70.464 s | 13.162× win |
| `group_low` | numeric_50m.csv | 6.887 s | 6.355 s | 0.923× loss | 2.757 s | 0.400× loss | 83.895 s | 12.182× win |
| `join` | join_left_100k.csv | 17.91 ms | 43.25 ms | 2.416× win | 163.05 ms | 9.106× win | 189.41 ms | 10.578× win |
| `join` | join_left_1m.csv | 203.12 ms | 109.83 ms | 0.541× loss | 197.04 ms | 0.970× tie | 2.646 s | 13.029× win |

## All cores

| Job | File | Blood | DuckDB | vs DuckDB | Polars | vs Polars | Miller | vs Miller |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `count` * | numeric_1k.csv | 1.24 ms* | 36.59 ms* | 29.611× win | 164.84 ms | 133.404× win | 4.84 ms* | 3.920× win |
| `sum` * | numeric_1k.csv | 1.73 ms* | 36.36 ms* | 21.005× win | 161.76 ms* | 93.438× win | 5.02 ms* | 2.900× win |
| `filter` * | numeric_1k.csv | 1.64 ms* | 36.32 ms* | 22.126× win | 164.12 ms | 99.976× win | 5.13 ms* | 3.128× win |
| `project` * | numeric_1k.csv | 1.79 ms* | 34.17 ms* | 19.109× win | 164.76 ms* | 92.136× win | 5.05 ms* | 2.825× win |
| `group_low` * | numeric_1k.csv | 1.85 ms* | 36.95 ms* | 20.021× win | 164.48 ms* | 89.126× win | 5.34 ms* | 2.894× win |
| `group_high` * | numeric_1k.csv | 3.41 ms* | 36.73 ms* | 10.759× win | 162.43 ms | 47.580× win | — | — |
| `multi_agg` * | numeric_1k.csv | 1.95 ms* | 37.25 ms* | 19.112× win | 166.60 ms* | 85.477× win | — | — |
| `count_distinct` * | numeric_1k.csv | 1.75 ms* | 36.84 ms* | 21.016× win | 161.81 ms | 92.293× win | — | — |
| `topn` * | numeric_1k.csv | 1.78 ms* | 36.32 ms | 20.377× win | 163.38 ms* | 91.667× win | 5.01 ms* | 2.812× win |
| `sort` * | numeric_1k.csv | 1.83 ms* | 36.32 ms* | 19.895× win | 163.65 ms* | 89.651× win | 5.56 ms* | 3.046× win |
| `count` * | numeric_10k.csv | 2.15 ms* | 37.04 ms* | 17.221× win | 162.91 ms | 75.737× win | 15.71 ms* | 7.305× win |
| `sum` * | numeric_10k.csv | 2.73 ms* | 37.51 ms* | 13.745× win | 166.59 ms | 61.046× win | 15.69 ms* | 5.751× win |
| `count` * | numeric_100k.csv | 8.99 ms* | 46.06 ms* | 5.125× win | 162.83 ms | 18.119× win | 111.11 ms* | 12.364× win |
| `sum` * | numeric_100k.csv | 8.44 ms* | 45.75 ms* | 5.420× win | 173.58 ms* | 20.566× win | 110.37 ms* | 13.076× win |
| `filter` * | numeric_100k.csv | 8.08 ms* | 45.22 ms* | 5.595× win | 169.65 ms* | 20.989× win | 110.59 ms* | 13.682× win |
| `project` * | numeric_100k.csv | 8.79 ms* | 47.54 ms* | 5.411× win | 172.38 ms | 19.622× win | 109.52 ms* | 12.467× win |
| `group_low` * | numeric_100k.csv | 9.26 ms* | 49.08 ms | 5.300× win | 172.55 ms* | 18.633× win | 110.04 ms* | 11.883× win |
| `group_high` * | numeric_100k.csv | 158.19 ms* | 71.25 ms* | 0.450× loss | 172.45 ms | 1.090× win | — | — |
| `multi_agg` * | numeric_100k.csv | 11.16 ms* | 54.27 ms* | 4.862× win | 173.81 ms | 15.572× win | — | — |
| `count_distinct` * | numeric_100k.csv | 9.87 ms* | 48.67 ms | 4.933× win | 169.48 ms* | 17.179× win | — | — |
| `topn` * | numeric_100k.csv | 8.26 ms* | 45.62 ms* | 5.524× win | 164.81 ms* | 19.959× win | 148.72 ms* | 18.011× win |
| `sort` * | numeric_100k.csv | 12.55 ms* | 62.06 ms* | 4.946× win | 171.05 ms | 13.631× win | 250.15 ms* | 19.934× win |
| `count` * | string_100k.csv | 6.77 ms* | 45.43 ms* | 6.712× win | 168.30 ms* | 24.862× win | 110.12 ms* | 16.267× win |
| `filter` * | string_100k.csv | 7.45 ms* | 45.36 ms* | 6.087× win | 174.96 ms* | 23.476× win | 104.36 ms* | 14.002× win |
| `group_low` * | string_100k.csv | 7.77 ms* | 47.88 ms* | 6.165× win | 172.60 ms | 22.222× win | 108.12 ms* | 13.920× win |
| `group_high` * | string_100k.csv | 28.62 ms* | 48.38 ms* | 1.690× win | 174.70 ms* | 6.103× win | — | — |
| `count` * | quoted_100k.csv | 7.57 ms* | 46.63 ms* | 6.162× win | 175.11 ms* | 23.138× win | 94.05 ms* | 12.428× win |
| `sum` * | quoted_100k.csv | 6.46 ms* | 48.08 ms* | 7.438× win | 170.78 ms* | 26.418× win | 102.67 ms* | 15.881× win |
| `filter` * | quoted_100k.csv | 6.45 ms* | 47.56 ms* | 7.370× win | 170.86 ms* | 26.478× win | 99.39 ms* | 15.402× win |
| `count` * | numeric_1m.csv | 36.45 ms* | 79.65 ms* | 2.185× win | 169.66 ms* | 4.654× win | 978.43 ms* | 26.841× win |
| `sum` * | numeric_1m.csv | 37.85 ms* | 81.70 ms* | 2.159× win | 193.84 ms* | 5.121× win | 1.026 s* | 27.098× win |
| `filter` * | numeric_1m.csv | 37.44 ms* | 80.31 ms | 2.145× win | 198.28 ms* | 5.295× win | 1.028 s | 27.455× win |
| `project` * | numeric_1m.csv | 40.03 ms* | 99.57 ms | 2.487× win | 197.74 ms* | 4.939× win | 1.030 s* | 25.720× win |
| `group_low` * | numeric_1m.csv | 45.04 ms* | 101.39 ms* | 2.251× win | 219.46 ms* | 4.873× win | 1.113 s | 24.708× win |
| `group_high` * | numeric_1m.csv | 540.66 ms* | 128.09 ms | 0.237× loss | 213.67 ms | 0.395× loss | — | — |
| `multi_agg` * | numeric_1m.csv | 72.42 ms* | 100.51 ms* | 1.388× win | 218.42 ms* | 3.016× win | — | — |
| `count_distinct` * | numeric_1m.csv | 44.98 ms* | 87.60 ms* | 1.947× win | 203.88 ms | 4.532× win | — | — |
| `topn` * | numeric_1m.csv | 37.89 ms* | 79.34 ms* | 2.094× win | 201.22 ms* | 5.311× win | 1.772 s* | 46.780× win |
| `sort` * | numeric_1m.csv | 90.63 ms* | 191.07 ms | 2.108× win | 210.61 ms* | 2.324× win | 3.624 s* | 39.993× win |
| `count` * | string_1m.csv | 32.33 ms* | 74.93 ms* | 2.317× win | 203.63 ms* | 6.298× win | 821.06 ms* | 25.395× win |
| `filter` * | string_1m.csv | 35.90 ms* | 78.46 ms* | 2.185× win | 198.69 ms* | 5.534× win | 830.68 ms | 23.136× win |
| `group_low` * | string_1m.csv | 35.14 ms* | 81.76 ms | 2.327× win | 208.86 ms | 5.943× win | 831.69 ms | 23.666× win |
| `count` * | quoted_1m.csv | 32.55 ms* | 82.76 ms* | 2.542× win | 175.98 ms | 5.406× win | 706.79 ms | 21.711× win |
| `sum` * | quoted_1m.csv | 35.41 ms* | 84.27 ms* | 2.380× win | 198.17 ms* | 5.596× win | 657.86 ms | 18.578× win |
| `count` * | numeric_10m.csv | 291.39 ms | 407.52 ms* | 1.399× win | 199.44 ms | 0.684× loss | 8.762 s | 30.070× win |
| `sum` * | numeric_10m.csv | 316.87 ms | 363.66 ms* | 1.148× win | 335.49 ms | 1.059× win | 8.976 s* | 28.328× win |
| `filter` | numeric_10m.csv | 312.87 ms | 382.32 ms | 1.222× win | 332.27 ms | 1.062× win | 8.898 s | 28.441× win |
| `group_low` * | numeric_10m.csv | 400.74 ms* | 476.99 ms* | 1.190× win | 393.92 ms* | 0.983× tie | 9.673 s | 24.137× win |
| `group_high` | numeric_10m.csv | 6.597 s | 812.58 ms | 0.123× loss | 494.93 ms | 0.075× loss | — | — |
| `multi_agg` * | numeric_10m.csv | 582.92 ms* | 548.34 ms | 0.941× loss | 467.33 ms* | 0.802× loss | — | — |
| `count_distinct` * | numeric_10m.csv | 376.75 ms* | 434.43 ms* | 1.153× win | 354.61 ms* | 0.941× loss | — | — |
| `topn` * | numeric_10m.csv | 305.61 ms | 393.06 ms* | 1.286× win | 339.43 ms | 1.111× win | — | — |
| `count` * | numeric_50m.csv | 1.403 s | 1.557 s | 1.110× win | 290.72 ms | 0.207× loss | 41.500 s* | 29.579× win |
| `filter` * | numeric_50m.csv | 1.513 s | 1.558 s | 1.030× tie | 801.91 ms* | 0.530× loss | 45.254 s* | 29.915× win |
| `group_low` * | numeric_50m.csv | 1.939 s | 2.002 s | 1.033× tie | 1.089 s | 0.561× loss | 48.702 s* | 25.114× win |
| `join` * | join_left_100k.csv | 17.82 ms* | 47.09 ms* | 2.642× win | 183.51 ms* | 10.298× win | 166.19 ms* | 9.326× win |
| `join` * | join_left_1m.csv | 227.10 ms* | 119.19 ms* | 0.525× loss | 208.49 ms* | 0.918× loss | 1.819 s* | 8.010× win |

## Peak RSS (child VmHWM)

### 1 thread

| Job | File | Blood RSS | DuckDB RSS | Polars RSS |
|---|---|---:|---:|---:|
| `count` | numeric_100k.csv | 9.39 MiB | 44.65 MiB | 59.79 MiB |
| `sum` | numeric_100k.csv | 9.39 MiB | 44.98 MiB | 65.28 MiB |
| `group_low` | numeric_100k.csv | 9.39 MiB | 47.76 MiB | 67.73 MiB |
| `group_high` | numeric_100k.csv | 197.64 MiB | 53.66 MiB | 72.43 MiB |
| `topn` | numeric_100k.csv | 9.39 MiB | 45.01 MiB | 66.89 MiB |
| `sort` | numeric_100k.csv | 9.39 MiB | 47.66 MiB | 65.19 MiB |
| `count` | numeric_1m.csv | 20.50 MiB | 67.55 MiB | 82.70 MiB |
| `sum` | numeric_1m.csv | 20.51 MiB | 66.94 MiB | 88.40 MiB |
| `group_low` | numeric_1m.csv | 20.51 MiB | 70.94 MiB | 93.62 MiB |
| `group_high` | numeric_1m.csv | 297.67 MiB | 77.01 MiB | 114.58 MiB |
| `topn` | numeric_1m.csv | 20.51 MiB | 67.18 MiB | 89.65 MiB |
| `sort` | numeric_1m.csv | 28.51 MiB | 88.92 MiB | 109.68 MiB |
| `count` | numeric_10m.csv | 20.50 MiB | 164.46 MiB | 329.83 MiB |
| `sum` | numeric_10m.csv | 28.51 MiB | 164.81 MiB | 255.47 MiB |
| `group_low` | numeric_10m.csv | 28.50 MiB | 167.88 MiB | 261.03 MiB |
| `group_high` | numeric_10m.csv | 1132.60 MiB | 228.76 MiB | 417.04 MiB |
| `topn` | numeric_10m.csv | 28.51 MiB | 164.98 MiB | 256.89 MiB |
| `count` | numeric_50m.csv | 20.50 MiB | 225.15 MiB | 1505.13 MiB |
| `group_low` | numeric_50m.csv | 28.46 MiB | 166.89 MiB | 265.11 MiB |

### All cores

| Job | File | Blood RSS | DuckDB RSS | Polars RSS |
|---|---|---:|---:|---:|
| `count` | numeric_100k.csv | 9.33 MiB | 45.04 MiB | 61.78 MiB |
| `sum` | numeric_100k.csv | 10.98 MiB | 43.60 MiB | 67.31 MiB |
| `group_low` | numeric_100k.csv | 11.01 MiB | 46.17 MiB | 71.45 MiB |
| `group_high` | numeric_100k.csv | 221.61 MiB | 56.69 MiB | 76.47 MiB |
| `topn` | numeric_100k.csv | 11.00 MiB | 45.48 MiB | 69.18 MiB |
| `sort` | numeric_100k.csv | 11.00 MiB | 50.46 MiB | 70.31 MiB |
| `count` | numeric_1m.csv | 60.55 MiB | 67.74 MiB | 84.20 MiB |
| `sum` | numeric_1m.csv | 66.91 MiB | 67.57 MiB | 97.31 MiB |
| `group_low` | numeric_1m.csv | 60.59 MiB | 70.86 MiB | 117.75 MiB |
| `group_high` | numeric_1m.csv | 770.52 MiB | 129.30 MiB | 122.17 MiB |
| `topn` | numeric_1m.csv | 66.93 MiB | 68.39 MiB | 97.61 MiB |
| `sort` | numeric_1m.csv | 73.87 MiB | 114.19 MiB | 116.92 MiB |
| `count` | numeric_10m.csv | 76.86 MiB | 195.89 MiB | 331.63 MiB |
| `sum` | numeric_10m.csv | 124.89 MiB | 165.14 MiB | 351.07 MiB |
| `group_low` | numeric_10m.csv | 132.90 MiB | 198.34 MiB | 396.52 MiB |
| `group_high` | numeric_10m.csv | 4388.08 MiB | 732.41 MiB | 545.22 MiB |
| `topn` | numeric_10m.csv | 132.91 MiB | 165.00 MiB | 356.00 MiB |
| `count` | numeric_50m.csv | 68.84 MiB | 287.61 MiB | 1507.02 MiB |
| `group_low` | numeric_50m.csv | 140.89 MiB | 303.06 MiB | 562.93 MiB |

## Startup

| Binary | Median | Min | Max |
|---|---:|---:|---:|
| blood | 1.02 ms | 976.3 µs | 1.09 ms |
| duckdb | 31.33 ms | 31.00 ms | 31.69 ms |
| polars | 158.36 ms | 157.23 ms | 160.48 ms |
| miller | 3.07 ms | 3.03 ms | 3.24 ms |

## Auto-detect and DuckDB table load (not equivalent)

| Measurement | Median | Note |
|---|---:|---|
| `blood_autodetect_100k_count` | 8.87 ms | Blood, no `--types` |
| `blood_typed_100k_count` | 8.72 ms | Blood, explicit types |
| `duckdb_typed_scan_100k_count` | 44.94 ms | DuckDB CSV scan, typed |
| `duckdb_table_load_then_count_100k` | 59.11 ms | DuckDB CREATE TABLE then COUNT — **not equivalent** (parse amortized) |

## Batch (hundreds of small files)

Headline batch is **one process over all 500 files**. Per-file invocation is labelled separately (startup-dominated).

| Mode | Blood | DuckDB | vs DuckDB | Polars | vs Polars | Miller |
|---|---:|---:|---:|---:|---:|---:|
| one process / glob (Blood 4.49 ms–7.11 ms) | 5.07 ms | 82.40 ms | 16.260× | 176.07 ms | 34.742× | 96.47 ms |
| per-file invocation (Blood 616.18 ms–635.36 ms) | 626.75 ms | 17.881 s | 28.530× | 80.169 s | 127.913× | — |

### Group cardinalities

| File | Column | Distinct keys |
|---|---|---:|
| `numeric_1m.csv` | ghi | 100000 |
| `numeric_10m.csv` | ghi | 1000000 |
| `numeric_50m.csv` | ghi | 5000000 |
| `string_100k.csv` | name | 5001 |
| `string_1m.csv` | name | 5001 |

## Light, startup-adjusted (not the headline)

max(0, median_wall - process_startup). Not the headline. Light jobs are import/startup dominated.

| Engine | Startup-adjusted median | vs Blood |
|---|---:|---:|
| blood | 7.13 ms | — |
| duckdb | 13.81 ms | 3.203× |
| polars | 7.95 ms | 2.430× |
| miller | 137.93 ms | 15.371× |

## Language-kernel comparison (numeric 1M, 1 thread)

Same CSV. The Rust/C++ programs only count / sum / group-sum; they are not SQL engines.

| Job | Blood | Rust kernel | C++ kernel | DuckDB |
|---|---:|---:|---:|---:|
| `count` | 107.23 ms | 91.63 ms | 103.04 ms | 143.62 ms |
| `sum` | 111.87 ms | 99.89 ms | 115.81 ms | 139.74 ms |
| `group_low` | 144.27 ms | 140.68 ms | 137.14 ms | 184.94 ms |

Kernels parse RFC 4180 quotes, `""`, and quoted newlines. C++ unescapes `""` → `"` into an owned string. Rust keeps the interior slice and leaves `""` as two bytes — same record/field boundaries, different unescape. Numeric bench files have no quoted fields, so both kernels do the same parse work as Blood's COUNT/SUM/group-sum on those files. They are not SQL engines.

## Charts

- [summary-card.png](bench/charts/summary-card.png)
- [geomean-1thread.png](bench/charts/geomean-1thread.png)
- [geomean-allcores.png](bench/charts/geomean-allcores.png)
- [wall-thread_1-light.png](bench/charts/wall-thread_1-light.png)
- [wall-thread_1-medium.png](bench/charts/wall-thread_1-medium.png)
- [wall-thread_1-heavy.png](bench/charts/wall-thread_1-heavy.png)
- [wall-thread_all-light.png](bench/charts/wall-thread_all-light.png)
- [wall-thread_all-medium.png](bench/charts/wall-thread_all-medium.png)
- [wall-thread_all-heavy.png](bench/charts/wall-thread_all-heavy.png)
- [rss-1thread.png](bench/charts/rss-1thread.png)
- [rss-allcores.png](bench/charts/rss-allcores.png)
- [scaling-count.png](bench/charts/scaling-count.png)
- [count-mbps.png](bench/charts/count-mbps.png)
- [startup.png](bench/charts/startup.png)
- [kernel-1m.png](bench/charts/kernel-1m.png)
- [batch.png](bench/charts/batch.png)
- [wins-losses-duckdb.png](bench/charts/wins-losses-duckdb.png)
- [wins-losses-duckdb-medium-heavy.png](bench/charts/wins-losses-duckdb-medium-heavy.png)

## Known gaps

- Original Blood only: no first-party csv/sql, no FFI, no copied engine
- Join hash is in-memory; no outer/semi join, no UNION
- Float SUM is sequential IEEE-754; parallel float sums are not bit-identical to 1-thread
- Miller output layout is not SQL; 10M/50M sort and top-N omitted (Miller materializes and previously SIGKILL/OOM)
- Light geomean is kept but is not the headline (startup / Python import)
- DuckDB `CREATE TABLE` then query is labelled not equivalent
