# blood-csv vs DuckDB, Polars, and Miller

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares a from-scratch Blood CSV reader and SQL subset with **DuckDB's CSV scan** (main reference), Polars lazy `scan_csv`, Miller where the query is equivalent, and a tiny C++/Rust scan+aggregate kernel. Every timing below is taken from `bench/results.json`. Charts live in `bench/charts/`.

This is an experiment, not a DuckDB replacement. DuckDB is normally used with its own storage or Parquet. Timed jobs all read the same CSV, so parse is included for every engine. One extra DuckDB `CREATE TABLE` then query row is labelled **not equivalent**.

Speedup is `peer_median / blood_median`. **Above 1 means Blood finished sooner.** A ratio inside ±5% is a tie. 1-thread and all-cores tables are never mixed.

## Correctness

Gated before these numbers: 26 / 26 Blood unit tests; 1000 / 1000 random table/query pairs vs DuckDB 2.0.1 (float rel 1e-6, abs 1e-9); every benchmark query shape; `--threads 1` matched `--threads 4` on COUNT/SUM/GROUP BY/filter; chunk splits at every byte of a quoted-newline file; unclosed quote is an error.

![summary](bench/charts/summary-card.png)

## Geometric means

Queries included in each mean are listed in the last column (shape names). Miller is omitted from a cell when there is no equivalent command.

### 1 thread (`taskset -c 0`)

| Tier | vs DuckDB | vs Polars | vs Miller | Queries in mean |
|---|---:|---:|---:|---|
| light | 5.305× | 20.728× | 6.645× | 30: count, sum, filter, project, group_low, group_high, multi_agg, count_distinct, topn, sort, count, sum, … |
| medium | 0.846× loss | 1.175× | 9.520× | 16: count, sum, filter, project, group_low, group_high, multi_agg, count_distinct, topn, sort, count, filter, … |
| heavy | 0.659× loss | 0.348× loss | 11.750× | 8: count, sum, filter, group_low, group_high, multi_agg, count_distinct, topn |

### All cores

| Tier | vs DuckDB | vs Polars | vs Miller | Queries in mean |
|---|---:|---:|---:|---|
| light | 6.057× | 22.310× | 5.836× | 30: count, sum, filter, project, group_low, group_high, multi_agg, count_distinct, topn, sort, count, sum, … |
| medium | 0.712× loss | 1.476× | 8.478× | 16: count, sum, filter, project, group_low, group_high, multi_agg, count_distinct, topn, sort, count, filter, … |
| heavy | 0.375× loss | 0.302× loss | 10.365× | 8: count, sum, filter, group_low, group_high, multi_agg, count_distinct, topn |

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
| Blood | blood-csv-0.1.0 (Blood 0.0.28, BLOOD_CPU=native) toolchain 0.0.28 `BLOOD_CPU=native` |
| DuckDB | v2.0.1 |
| Polars | 2.2.0 |
| Miller | mlr 6.13.0 |
| rustc | rustc 1.83.0 (90b35a623 2024-11-26) |
| g++ | g++ (Ubuntu 13.3.0-6ubuntu2~24.04.2) 13.3.0 |
| Page cache | warm (files read through once before each file's first timed job) |
| Pin | taskset -c 0 for 1-thread; taskset -c 0..N-1 for all-cores |
| RSS | child /proc/pid/status VmHWM, not wait4 ru_maxrss |
| DuckDB note | DuckDB is normally used with its own storage or Parquet. Timed jobs are CSV scans so parse is included. |
| Float SUM | Blood SUM(double) is sequential IEEE-754 addition in scan order. |
| Blood binary | 743,840 bytes |
| Blood clean build | 0.638 s |
| Rust kernel | 3,890,816 bytes |
| C++ kernel | 27,224 bytes |

## Methodology

- Official builds. Blood **0.0.28** release, `BLOOD_CPU=native` (disclosed).
- Explicit column types for every engine. Auto-detect is a separate extra row.
- Warm page cache (each file read through once before its first timed job). Cold cache was not measured.
- Pin: 1-thread `taskset -c 0`; all-cores `taskset -c 0..N-1`. DuckDB `SET threads=N`. Polars `POLARS_MAX_THREADS=N`.
- Warmup then ≥5 interleaved repeats (more on short jobs). Median and min–max recorded.
- Everyone writes a result sink so no engine can skip the work.
- Float SUM in Blood is sequential IEEE-754 in scan order.

## File sizes

| File | Bytes |
|---|---:|
| `numeric_1k.csv` | 21,640 (0.02 MiB) |
| `numeric_10k.csv` | 235,961 (0.23 MiB) |
| `join_left_100k.csv` | 884,260 (0.84 MiB) |
| `quoted_100k.csv` | 1,990,889 (1.90 MiB) |
| `numeric_100k.csv` | 2,458,174 (2.34 MiB) |
| `string_100k.csv` | 2,653,394 (2.53 MiB) |
| `join_left_1m.csv` | 10,041,378 (9.58 MiB) |
| `quoted_1m.csv` | 21,482,539 (20.49 MiB) |
| `numeric_1m.csv` | 25,579,538 (24.39 MiB) |
| `string_1m.csv` | 27,546,412 (26.27 MiB) |
| `numeric_10m.csv` | 265,778,025 (253.47 MiB) |

## 1 thread

| Job | File | Blood | DuckDB | vs DuckDB | Polars | vs Polars | Miller | vs Miller |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `count` * | numeric_1k.csv | 1.38 ms | 36.31 ms | 26.376× | 163.44 ms | 118.705× | 5.71 ms | 4.147× |
| `sum` * | numeric_1k.csv | 1.40 ms | 36.25 ms | 25.849× | 162.87 ms | 116.135× | 5.73 ms | 4.088× |
| `filter` * | numeric_1k.csv | 1.42 ms | 36.20 ms | 25.528× | 162.72 ms | 114.752× | 5.73 ms | 4.042× |
| `project` * | numeric_1k.csv | 2.46 ms | 34.08 ms | 13.843× | 182.43 ms | 74.102× | 5.81 ms | 2.360× |
| `group_low` * | numeric_1k.csv | 2.55 ms | 41.05 ms | 16.121× | 170.23 ms | 66.846× | 5.75 ms | 2.259× |
| `group_high` * | numeric_1k.csv | 3.53 ms | 38.30 ms | 10.849× | 171.62 ms | 48.610× | — | — |
| `multi_agg` * | numeric_1k.csv | 2.70 ms | 38.37 ms | 14.202× | 171.03 ms | 63.305× | — | — |
| `count_distinct` * | numeric_1k.csv | 2.46 ms | 38.40 ms | 15.619× | 170.76 ms | 69.464× | — | — |
| `topn` * | numeric_1k.csv | 2.48 ms | 47.37 ms | 19.093× | 184.51 ms | 74.374× | 5.79 ms | 2.336× |
| `sort` * | numeric_1k.csv | 3.59 ms | 37.48 ms | 10.434× | 172.46 ms | 48.007× | 5.75 ms | 1.600× |
| `count` * | numeric_10k.csv | 2.53 ms | 37.89 ms | 14.984× | 169.27 ms | 66.947× | 17.72 ms | 7.008× |
| `sum` * | numeric_10k.csv | 2.52 ms | 37.90 ms | 15.010× | 170.02 ms | 67.336× | 20.04 ms | 7.935× |
| `count` | numeric_100k.csv | 8.19 ms | 46.13 ms | 5.633× | 168.42 ms | 20.566× | 156.71 ms | 19.136× |
| `sum` * | numeric_100k.csv | 12.21 ms | 45.92 ms | 3.762× | 169.51 ms | 13.886× | 174.54 ms | 14.298× |
| `filter` * | numeric_100k.csv | 15.51 ms | 46.18 ms | 2.977× | 171.06 ms | 11.029× | 170.34 ms | 10.982× |
| `project` * | numeric_100k.csv | 19.05 ms | 47.23 ms | 2.479× | 170.48 ms | 8.947× | 179.16 ms | 9.403× |
| `group_low` * | numeric_100k.csv | 29.52 ms | 52.70 ms | 1.786× | 174.59 ms | 5.915× | 210.78 ms | 7.141× |
| `group_high` * | numeric_100k.csv | 36.94 ms | 51.36 ms | 1.390× | 173.09 ms | 4.686× | — | — |
| `multi_agg` * | numeric_100k.csv | 43.69 ms | 54.65 ms | 1.251× | 174.65 ms | 3.997× | — | — |
| `count_distinct` * | numeric_100k.csv | 14.38 ms | 49.39 ms | 3.435× | 170.42 ms | 11.851× | — | — |
| `topn` * | numeric_100k.csv | 26.27 ms | 45.77 ms | 1.742× | 170.41 ms | 6.487× | 345.60 ms | 13.156× |
| `sort` * | numeric_100k.csv | 267.53 ms | 62.31 ms | 0.233× loss | 170.92 ms | 0.639× loss | 475.31 ms | 1.777× |
| `count` * | string_100k.csv | 6.81 ms | 43.92 ms | 6.447× | 165.07 ms | 24.228× | 127.01 ms | 18.643× |
| `filter` * | string_100k.csv | 13.29 ms | 45.05 ms | 3.390× | 168.75 ms | 12.698× | 152.48 ms | 11.474× |
| `group_low` * | string_100k.csv | 25.22 ms | 46.97 ms | 1.863× | 173.41 ms | 6.877× | 150.71 ms | 5.976× |
| `group_high` | string_100k.csv | 28.60 ms | 47.94 ms | 1.676× | 171.02 ms | 5.981× | — | — |
| `count` | quoted_100k.csv | 6.79 ms | 44.74 ms | 6.591× | 166.04 ms | 24.457× | 109.92 ms | 16.190× |
| `sum` * | quoted_100k.csv | 8.95 ms | 44.77 ms | 5.000× | 178.93 ms | 19.985× | 143.00 ms | 15.972× |
| `filter` * | quoted_100k.csv | 13.43 ms | 46.00 ms | 3.425× | 169.74 ms | 12.640× | 141.00 ms | 10.500× |
| `count` * | numeric_1m.csv | 62.04 ms | 138.87 ms | 2.238× | 175.41 ms | 2.827× | 1.244 s | 20.052× |
| `sum` | numeric_1m.csv | 108.22 ms | 144.23 ms | 1.333× | 212.83 ms | 1.967× | 1.492 s | 13.788× |
| `filter` * | numeric_1m.csv | 142.07 ms | 137.93 ms | 0.971× tie | 210.96 ms | 1.485× | 1.530 s | 10.770× |
| `project` * | numeric_1m.csv | 183.74 ms | 187.98 ms | 1.023× tie | 258.03 ms | 1.404× | 1.622 s | 8.826× |
| `group_low` | numeric_1m.csv | 283.90 ms | 178.04 ms | 0.627× loss | 235.45 ms | 0.829× loss | 1.863 s | 6.564× |
| `group_high` | numeric_1m.csv | 279.25 ms | 159.94 ms | 0.573× loss | 231.62 ms | 0.829× loss | — | — |
| `multi_agg` * | numeric_1m.csv | 417.67 ms | 210.20 ms | 0.503× loss | 260.76 ms | 0.624× loss | — | — |
| `count_distinct` | numeric_1m.csv | 134.38 ms | 163.69 ms | 1.218× | 220.69 ms | 1.642× | — | — |
| `topn` | numeric_1m.csv | 245.53 ms | 141.88 ms | 0.578× loss | 218.16 ms | 0.889× loss | 3.480 s | 14.172× |
| `sort` | numeric_1m.csv | 7.433 s | 305.80 ms | 0.041× loss | 228.97 ms | 0.031× loss | 5.933 s | 0.798× loss |
| `count` * | string_1m.csv | 48.87 ms | 125.66 ms | 2.571× | 174.81 ms | 3.577× | 1.037 s | 21.216× |
| `filter` | string_1m.csv | 120.41 ms | 136.22 ms | 1.131× | 222.88 ms | 1.851× | 1.289 s | 10.702× |
| `group_low` * | string_1m.csv | 238.01 ms | 149.64 ms | 0.629× loss | 233.63 ms | 0.982× tie | 1.292 s | 5.430× |
| `count` * | quoted_1m.csv | 53.52 ms | 135.09 ms | 2.524× | 177.73 ms | 3.321× | 866.59 ms | 16.192× |
| `sum` * | quoted_1m.csv | 77.02 ms | 130.99 ms | 1.701× | 202.58 ms | 2.630× | 1.095 s | 14.223× |
| `count` | numeric_10m.csv | 636.13 ms | 1.011 s | 1.590× | 240.32 ms | 0.378× loss | 12.216 s | 19.204× |
| `sum` | numeric_10m.csv | 1.046 s | 996.23 ms | 0.952× tie | 581.36 ms | 0.556× loss | 14.651 s | 14.000× |
| `filter` | numeric_10m.csv | 1.385 s | 991.68 ms | 0.716× loss | 579.20 ms | 0.418× loss | 15.023 s | 10.844× |
| `group_low` | numeric_10m.csv | 2.786 s | 1.340 s | 0.481× loss | 761.04 ms | 0.273× loss | 18.214 s | 6.539× |
| `group_high` | numeric_10m.csv | 2.663 s | 1.192 s | 0.448× loss | 763.71 ms | 0.287× loss | — | — |
| `multi_agg` | numeric_10m.csv | 4.202 s | 1.664 s | 0.396× loss | 1.007 s | 0.240× loss | — | — |
| `count_distinct` | numeric_10m.csv | 1.325 s | 1.218 s | 0.919× loss | 680.20 ms | 0.513× loss | — | — |
| `topn` | numeric_10m.csv | 2.412 s | 1.012 s | 0.420× loss | 618.52 ms | 0.256× loss | fail | — |
| `join` * | join_left_100k.csv | 17.70 ms | 44.70 ms | 2.526× | 171.79 ms | 9.708× | fail | — |
| `join` * | join_left_1m.csv | 207.10 ms | 117.34 ms | 0.567× loss | 214.78 ms | 1.037× tie | fail | — |

**Wins vs DuckDB (1 thread)** (37):

- `light:numeric_1k.csv:count (26.376×)`
- `light:numeric_1k.csv:sum (25.849×)`
- `light:numeric_1k.csv:filter (25.528×)`
- `light:numeric_1k.csv:project (13.843×)`
- `light:numeric_1k.csv:group_low (16.121×)`
- `light:numeric_1k.csv:group_high (10.849×)`
- `light:numeric_1k.csv:multi_agg (14.202×)`
- `light:numeric_1k.csv:count_distinct (15.619×)`
- `light:numeric_1k.csv:topn (19.093×)`
- `light:numeric_1k.csv:sort (10.434×)`
- `light:numeric_10k.csv:count (14.984×)`
- `light:numeric_10k.csv:sum (15.010×)`
- `light:numeric_100k.csv:count (5.633×)`
- `light:numeric_100k.csv:sum (3.762×)`
- `light:numeric_100k.csv:filter (2.977×)`
- `light:numeric_100k.csv:project (2.479×)`
- `light:numeric_100k.csv:group_low (1.786×)`
- `light:numeric_100k.csv:group_high (1.390×)`
- `light:numeric_100k.csv:multi_agg (1.251×)`
- `light:numeric_100k.csv:count_distinct (3.435×)`
- `light:numeric_100k.csv:topn (1.742×)`
- `light:string_100k.csv:count (6.447×)`
- `light:string_100k.csv:filter (3.390×)`
- `light:string_100k.csv:group_low (1.863×)`
- `light:string_100k.csv:group_high (1.676×)`
- `light:quoted_100k.csv:count (6.591×)`
- `light:quoted_100k.csv:sum (5.000×)`
- `light:quoted_100k.csv:filter (3.425×)`
- `medium:numeric_1m.csv:count (2.238×)`
- `medium:numeric_1m.csv:sum (1.333×)`
- `medium:numeric_1m.csv:count_distinct (1.218×)`
- `medium:string_1m.csv:count (2.571×)`
- `medium:string_1m.csv:filter (1.131×)`
- `medium:quoted_1m.csv:count (2.524×)`
- `medium:quoted_1m.csv:sum (1.701×)`
- `heavy:numeric_10m.csv:count (1.590×)`
- `light:join:count (2.526×)`

**Ties vs DuckDB (1 thread)** (3):

- `medium:numeric_1m.csv:filter (0.971×)`
- `medium:numeric_1m.csv:project (1.023×)`
- `heavy:numeric_10m.csv:sum (0.952×)`

**Losses vs DuckDB (1 thread)** (14):

- `light:numeric_100k.csv:sort (0.233×)`
- `medium:numeric_1m.csv:group_low (0.627×)`
- `medium:numeric_1m.csv:group_high (0.573×)`
- `medium:numeric_1m.csv:multi_agg (0.503×)`
- `medium:numeric_1m.csv:topn (0.578×)`
- `medium:numeric_1m.csv:sort (0.041×)`
- `medium:string_1m.csv:group_low (0.629×)`
- `heavy:numeric_10m.csv:filter (0.716×)`
- `heavy:numeric_10m.csv:group_low (0.481×)`
- `heavy:numeric_10m.csv:group_high (0.448×)`
- `heavy:numeric_10m.csv:multi_agg (0.396×)`
- `heavy:numeric_10m.csv:count_distinct (0.919×)`
- `heavy:numeric_10m.csv:topn (0.420×)`
- `medium:join:count (0.567×)`

**Noisy cells (1 thread)** (67):

- `light:numeric_1k.csv:count blood`
- `light:numeric_1k.csv:count miller`
- `light:numeric_1k.csv:sum blood`
- `light:numeric_1k.csv:filter blood`
- `light:numeric_1k.csv:project blood`
- `light:numeric_1k.csv:project polars`
- `light:numeric_1k.csv:project miller`
- `light:numeric_1k.csv:group_low blood`
- `light:numeric_1k.csv:group_low miller`
- `light:numeric_1k.csv:group_low rust`
- `light:numeric_1k.csv:group_high blood`
- `light:numeric_1k.csv:multi_agg blood`
- `light:numeric_1k.csv:multi_agg duckdb`
- `light:numeric_1k.csv:count_distinct blood`
- `light:numeric_1k.csv:topn duckdb`
- `light:numeric_1k.csv:topn polars`
- `light:numeric_1k.csv:sort duckdb`
- `light:numeric_1k.csv:sort miller`
- `light:numeric_10k.csv:count duckdb`
- `light:numeric_10k.csv:count cpp`
- `light:numeric_10k.csv:sum blood`
- `light:numeric_10k.csv:sum duckdb`
- `light:numeric_10k.csv:sum miller`
- `light:numeric_10k.csv:sum cpp`
- `light:numeric_100k.csv:count cpp`
- `light:numeric_100k.csv:sum blood`
- `light:numeric_100k.csv:sum duckdb`
- `light:numeric_100k.csv:sum rust`
- `light:numeric_100k.csv:filter duckdb`
- `light:numeric_100k.csv:filter miller`
- `light:numeric_100k.csv:project blood`
- `light:numeric_100k.csv:project duckdb`
- `light:numeric_100k.csv:group_low duckdb`
- `light:numeric_100k.csv:group_low polars`
- `light:numeric_100k.csv:group_low miller`
- `light:numeric_100k.csv:group_low rust`
- `light:numeric_100k.csv:group_high blood`
- `light:numeric_100k.csv:group_high duckdb`
- `light:numeric_100k.csv:multi_agg duckdb`
- `light:numeric_100k.csv:count_distinct duckdb`
- `light:numeric_100k.csv:topn miller`
- `light:numeric_100k.csv:sort miller`
- `light:string_100k.csv:count blood`
- `light:string_100k.csv:filter miller`
- `light:string_100k.csv:group_low miller`
- `light:quoted_100k.csv:sum blood`
- `light:quoted_100k.csv:sum duckdb`
- `light:quoted_100k.csv:sum polars`
- `light:quoted_100k.csv:sum miller`
- `light:quoted_100k.csv:filter duckdb`
- `medium:numeric_1m.csv:count blood`
- `medium:numeric_1m.csv:count miller`
- `medium:numeric_1m.csv:filter blood`
- `medium:numeric_1m.csv:filter polars`
- `medium:numeric_1m.csv:project duckdb`
- `medium:numeric_1m.csv:project polars`
- `medium:numeric_1m.csv:multi_agg blood`
- `medium:string_1m.csv:count blood`
- `medium:string_1m.csv:group_low blood`
- `medium:string_1m.csv:group_low miller`
- `medium:quoted_1m.csv:count miller`
- `medium:quoted_1m.csv:sum miller`
- `heavy:numeric_10m.csv:sum rust`
- `light:join:count blood`
- `light:join:count duckdb`
- `light:join:count polars`
- `medium:join:count duckdb`

## All cores

| Job | File | Blood | DuckDB | vs DuckDB | Polars | vs Polars | Miller | vs Miller |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `count` * | numeric_1k.csv | 1.38 ms | 41.75 ms | 30.328× | 177.74 ms | 129.126× | 6.08 ms | 4.414× |
| `sum` * | numeric_1k.csv | 2.61 ms | 42.07 ms | 16.138× | 173.51 ms | 66.553× | 5.86 ms | 2.248× |
| `filter` * | numeric_1k.csv | 2.64 ms | 40.82 ms | 15.472× | 176.98 ms | 67.081× | 5.95 ms | 2.256× |
| `project` * | numeric_1k.csv | 2.63 ms | 39.58 ms | 15.066× | 173.46 ms | 66.027× | 6.83 ms | 2.600× |
| `group_low` * | numeric_1k.csv | 2.58 ms | 40.87 ms | 15.839× | 179.21 ms | 69.453× | 5.80 ms | 2.246× |
| `group_high` * | numeric_1k.csv | 3.71 ms | 41.52 ms | 11.198× | 191.89 ms | 51.747× | — | — |
| `multi_agg` * | numeric_1k.csv | 2.67 ms | 51.28 ms | 19.229× | 196.63 ms | 73.734× | — | — |
| `count_distinct` * | numeric_1k.csv | 2.80 ms | 44.87 ms | 16.032× | 181.32 ms | 64.780× | — | — |
| `topn` * | numeric_1k.csv | 2.61 ms | 43.96 ms | 16.821× | 176.50 ms | 67.543× | 6.02 ms | 2.303× |
| `sort` * | numeric_1k.csv | 3.63 ms | 41.77 ms | 11.520× | 176.25 ms | 48.614× | 6.08 ms | 1.676× |
| `count` * | numeric_10k.csv | 2.49 ms | 42.80 ms | 17.190× | 173.64 ms | 69.746× | 17.95 ms | 7.208× |
| `sum` * | numeric_10k.csv | 3.80 ms | 43.51 ms | 11.435× | 177.33 ms | 46.609× | 19.05 ms | 5.008× |
| `count` * | numeric_100k.csv | 8.03 ms | 53.10 ms | 6.615× | 176.63 ms | 22.004× | 129.94 ms | 16.188× |
| `sum` * | numeric_100k.csv | 11.78 ms | 51.56 ms | 4.378× | 182.57 ms | 15.505× | 122.59 ms | 10.411× |
| `filter` * | numeric_100k.csv | 13.31 ms | 51.40 ms | 3.862× | 177.05 ms | 13.301× | 126.15 ms | 9.478× |
| `project` * | numeric_100k.csv | 14.98 ms | 52.94 ms | 3.535× | 179.32 ms | 11.973× | 124.58 ms | 8.319× |
| `group_low` * | numeric_100k.csv | 15.92 ms | 54.59 ms | 3.429× | 182.59 ms | 11.470× | 126.90 ms | 7.971× |
| `group_high` * | numeric_100k.csv | 58.66 ms | 54.86 ms | 0.935× loss | 178.15 ms | 3.037× | — | — |
| `multi_agg` * | numeric_100k.csv | 19.92 ms | 60.00 ms | 3.012× | 179.92 ms | 9.031× | — | — |
| `count_distinct` * | numeric_100k.csv | 13.36 ms | 53.33 ms | 3.991× | 183.35 ms | 13.719× | — | — |
| `topn` * | numeric_100k.csv | 15.29 ms | 52.62 ms | 3.443× | 183.64 ms | 12.014× | 201.05 ms | 13.153× |
| `sort` * | numeric_100k.csv | 276.70 ms | 68.95 ms | 0.249× loss | 183.78 ms | 0.664× loss | 360.29 ms | 1.302× |
| `count` * | string_100k.csv | 6.82 ms | 49.42 ms | 7.247× | 175.89 ms | 25.796× | 116.60 ms | 17.101× |
| `filter` * | string_100k.csv | 10.83 ms | 50.40 ms | 4.652× | 178.92 ms | 16.514× | 113.37 ms | 10.464× |
| `group_low` * | string_100k.csv | 14.03 ms | 51.34 ms | 3.659× | 182.54 ms | 13.011× | 115.23 ms | 8.213× |
| `group_high` * | string_100k.csv | 35.38 ms | 53.85 ms | 1.522× | 183.82 ms | 5.196× | — | — |
| `count` * | quoted_100k.csv | 6.84 ms | 51.50 ms | 7.534× | 177.06 ms | 25.900× | 99.44 ms | 14.547× |
| `sum` * | quoted_100k.csv | 10.00 ms | 49.31 ms | 4.930× | 178.17 ms | 17.811× | 106.18 ms | 10.615× |
| `filter` * | quoted_100k.csv | 11.02 ms | 50.50 ms | 4.583× | 176.78 ms | 16.045× | 105.20 ms | 9.548× |
| `count` | numeric_1m.csv | 67.50 ms | 87.27 ms | 1.293× | 177.96 ms | 2.636× | 1.043 s | 15.445× |
| `sum` * | numeric_1m.csv | 94.66 ms | 86.61 ms | 0.915× loss | 204.60 ms | 2.161× | 1.083 s | 11.437× |
| `filter` * | numeric_1m.csv | 103.43 ms | 101.72 ms | 0.983× tie | 210.76 ms | 2.038× | 1.092 s | 10.554× |
| `project` * | numeric_1m.csv | 137.51 ms | 111.63 ms | 0.812× loss | 213.98 ms | 1.556× | 1.091 s | 7.932× |
| `group_low` * | numeric_1m.csv | 143.93 ms | 100.08 ms | 0.695× loss | 216.96 ms | 1.507× | 1.150 s | 7.993× |
| `group_high` * | numeric_1m.csv | 194.67 ms | 100.28 ms | 0.515× loss | 222.78 ms | 1.144× | — | — |
| `multi_agg` * | numeric_1m.csv | 186.57 ms | 113.24 ms | 0.607× loss | 229.13 ms | 1.228× | — | — |
| `count_distinct` * | numeric_1m.csv | 103.96 ms | 95.77 ms | 0.921× loss | 216.31 ms | 2.081× | — | — |
| `topn` * | numeric_1m.csv | 131.08 ms | 89.94 ms | 0.686× loss | 209.43 ms | 1.598× | 2.006 s | 15.305× |
| `sort` * | numeric_1m.csv | 6.973 s | 201.25 ms | 0.029× loss | 219.49 ms | 0.031× loss | 4.158 s | 0.596× loss |
| `count` * | string_1m.csv | 51.15 ms | 81.87 ms | 1.601× | 177.59 ms | 3.472× | 824.00 ms | 16.110× |
| `filter` | string_1m.csv | 84.59 ms | 82.02 ms | 0.970× tie | 213.01 ms | 2.518× | 827.89 ms | 9.787× |
| `group_low` * | string_1m.csv | 116.94 ms | 91.42 ms | 0.782× loss | 211.04 ms | 1.805× | 828.49 ms | 7.085× |
| `count` * | quoted_1m.csv | 55.71 ms | 87.40 ms | 1.569× | 175.85 ms | 3.156× | 685.83 ms | 12.310× |
| `sum` * | quoted_1m.csv | 77.81 ms | 89.01 ms | 1.144× | 200.80 ms | 2.581× | 722.82 ms | 9.290× |
| `count` * | numeric_10m.csv | 652.66 ms | 395.17 ms | 0.605× loss | 203.51 ms | 0.312× loss | 8.879 s | 13.604× |
| `sum` * | numeric_10m.csv | 932.11 ms | 381.01 ms | 0.409× loss | 326.90 ms | 0.351× loss | 8.845 s | 9.489× |
| `filter` * | numeric_10m.csv | 1.019 s | 384.46 ms | 0.377× loss | 345.07 ms | 0.339× loss | 9.335 s | 9.158× |
| `group_low` * | numeric_10m.csv | 1.409 s | 488.71 ms | 0.347× loss | 401.22 ms | 0.285× loss | 8.696 s | 6.170× |
| `group_high` * | numeric_10m.csv | 1.396 s | 426.50 ms | 0.306× loss | 379.95 ms | 0.272× loss | — | — |
| `multi_agg` * | numeric_10m.csv | 1.775 s | 549.29 ms | 0.310× loss | 465.13 ms | 0.262× loss | — | — |
| `count_distinct` * | numeric_10m.csv | 1.007 s | 441.63 ms | 0.439× loss | 346.34 ms | 0.344× loss | — | — |
| `topn` * | numeric_10m.csv | 1.292 s | 378.42 ms | 0.293× loss | 343.28 ms | 0.266× loss | 21.184 s | 16.399× |
| `join` * | join_left_100k.csv | 17.71 ms | 52.40 ms | 2.960× | 181.50 ms | 10.251× | fail | — |
| `join` * | join_left_1m.csv | 223.38 ms | 119.38 ms | 0.534× loss | 221.13 ms | 0.990× tie | fail | — |

**Wins vs DuckDB (all cores)** (32):

- `light:numeric_1k.csv:count (30.328×)`
- `light:numeric_1k.csv:sum (16.138×)`
- `light:numeric_1k.csv:filter (15.472×)`
- `light:numeric_1k.csv:project (15.066×)`
- `light:numeric_1k.csv:group_low (15.839×)`
- `light:numeric_1k.csv:group_high (11.198×)`
- `light:numeric_1k.csv:multi_agg (19.229×)`
- `light:numeric_1k.csv:count_distinct (16.032×)`
- `light:numeric_1k.csv:topn (16.821×)`
- `light:numeric_1k.csv:sort (11.520×)`
- `light:numeric_10k.csv:count (17.190×)`
- `light:numeric_10k.csv:sum (11.435×)`
- `light:numeric_100k.csv:count (6.615×)`
- `light:numeric_100k.csv:sum (4.378×)`
- `light:numeric_100k.csv:filter (3.862×)`
- `light:numeric_100k.csv:project (3.535×)`
- `light:numeric_100k.csv:group_low (3.429×)`
- `light:numeric_100k.csv:multi_agg (3.012×)`
- `light:numeric_100k.csv:count_distinct (3.991×)`
- `light:numeric_100k.csv:topn (3.443×)`
- `light:string_100k.csv:count (7.247×)`
- `light:string_100k.csv:filter (4.652×)`
- `light:string_100k.csv:group_low (3.659×)`
- `light:string_100k.csv:group_high (1.522×)`
- `light:quoted_100k.csv:count (7.534×)`
- `light:quoted_100k.csv:sum (4.930×)`
- `light:quoted_100k.csv:filter (4.583×)`
- `medium:numeric_1m.csv:count (1.293×)`
- `medium:string_1m.csv:count (1.601×)`
- `medium:quoted_1m.csv:count (1.569×)`
- `medium:quoted_1m.csv:sum (1.144×)`
- `light:join:count (2.960×)`

**Ties vs DuckDB (all cores)** (2):

- `medium:numeric_1m.csv:filter (0.983×)`
- `medium:string_1m.csv:filter (0.970×)`

**Losses vs DuckDB (all cores)** (20):

- `light:numeric_100k.csv:group_high (0.935×)`
- `light:numeric_100k.csv:sort (0.249×)`
- `medium:numeric_1m.csv:sum (0.915×)`
- `medium:numeric_1m.csv:project (0.812×)`
- `medium:numeric_1m.csv:group_low (0.695×)`
- `medium:numeric_1m.csv:group_high (0.515×)`
- `medium:numeric_1m.csv:multi_agg (0.607×)`
- `medium:numeric_1m.csv:count_distinct (0.921×)`
- `medium:numeric_1m.csv:topn (0.686×)`
- `medium:numeric_1m.csv:sort (0.029×)`
- `medium:string_1m.csv:group_low (0.782×)`
- `heavy:numeric_10m.csv:count (0.605×)`
- `heavy:numeric_10m.csv:sum (0.409×)`
- `heavy:numeric_10m.csv:filter (0.377×)`
- `heavy:numeric_10m.csv:group_low (0.347×)`
- `heavy:numeric_10m.csv:group_high (0.306×)`
- `heavy:numeric_10m.csv:multi_agg (0.310×)`
- `heavy:numeric_10m.csv:count_distinct (0.439×)`
- `heavy:numeric_10m.csv:topn (0.293×)`
- `medium:join:count (0.534×)`

**Noisy cells (all cores)** (152):

- `light:numeric_1k.csv:count blood`
- `light:numeric_1k.csv:count duckdb`
- `light:numeric_1k.csv:count polars`
- `light:numeric_1k.csv:count miller`
- `light:numeric_1k.csv:count rust`
- `light:numeric_1k.csv:sum blood`
- `light:numeric_1k.csv:sum duckdb`
- `light:numeric_1k.csv:sum polars`
- `light:numeric_1k.csv:sum rust`
- `light:numeric_1k.csv:filter blood`
- `light:numeric_1k.csv:filter duckdb`
- `light:numeric_1k.csv:filter miller`
- `light:numeric_1k.csv:project blood`
- `light:numeric_1k.csv:project duckdb`
- `light:numeric_1k.csv:project polars`
- `light:numeric_1k.csv:project miller`
- `light:numeric_1k.csv:group_low blood`
- `light:numeric_1k.csv:group_low duckdb`
- `light:numeric_1k.csv:group_low miller`
- `light:numeric_1k.csv:group_high blood`
- `light:numeric_1k.csv:group_high duckdb`
- `light:numeric_1k.csv:group_high polars`
- `light:numeric_1k.csv:multi_agg blood`
- `light:numeric_1k.csv:multi_agg duckdb`
- `light:numeric_1k.csv:multi_agg polars`
- `light:numeric_1k.csv:count_distinct blood`
- `light:numeric_1k.csv:count_distinct duckdb`
- `light:numeric_1k.csv:count_distinct polars`
- `light:numeric_1k.csv:topn blood`
- `light:numeric_1k.csv:topn duckdb`
- `light:numeric_1k.csv:topn miller`
- `light:numeric_1k.csv:sort duckdb`
- `light:numeric_1k.csv:sort polars`
- `light:numeric_1k.csv:sort miller`
- `light:numeric_10k.csv:count duckdb`
- `light:numeric_10k.csv:count polars`
- `light:numeric_10k.csv:count miller`
- `light:numeric_10k.csv:sum blood`
- `light:numeric_10k.csv:sum duckdb`
- `light:numeric_10k.csv:sum polars`
- `light:numeric_10k.csv:sum miller`
- `light:numeric_10k.csv:sum cpp`
- `light:numeric_100k.csv:count blood`
- `light:numeric_100k.csv:count duckdb`
- `light:numeric_100k.csv:count miller`
- `light:numeric_100k.csv:count rust`
- `light:numeric_100k.csv:count cpp`
- `light:numeric_100k.csv:sum blood`
- `light:numeric_100k.csv:sum duckdb`
- `light:numeric_100k.csv:sum polars`
- `light:numeric_100k.csv:sum miller`
- `light:numeric_100k.csv:sum rust`
- `light:numeric_100k.csv:sum cpp`
- `light:numeric_100k.csv:filter blood`
- `light:numeric_100k.csv:filter duckdb`
- `light:numeric_100k.csv:filter polars`
- `light:numeric_100k.csv:filter miller`
- `light:numeric_100k.csv:project blood`
- `light:numeric_100k.csv:project duckdb`
- `light:numeric_100k.csv:project miller`
- `light:numeric_100k.csv:group_low blood`
- `light:numeric_100k.csv:group_low duckdb`
- `light:numeric_100k.csv:group_low miller`
- `light:numeric_100k.csv:group_low rust`
- `light:numeric_100k.csv:group_high blood`
- `light:numeric_100k.csv:group_high duckdb`
- `light:numeric_100k.csv:group_high polars`
- `light:numeric_100k.csv:multi_agg blood`
- `light:numeric_100k.csv:multi_agg duckdb`
- `light:numeric_100k.csv:multi_agg polars`
- `light:numeric_100k.csv:count_distinct blood`
- `light:numeric_100k.csv:count_distinct duckdb`
- `light:numeric_100k.csv:topn blood`
- `light:numeric_100k.csv:topn polars`
- `light:numeric_100k.csv:sort miller`
- `light:string_100k.csv:count blood`
- `light:string_100k.csv:count duckdb`
- `light:string_100k.csv:count miller`
- `light:string_100k.csv:filter blood`
- `light:string_100k.csv:filter duckdb`
- `light:string_100k.csv:filter polars`
- `light:string_100k.csv:group_low blood`
- `light:string_100k.csv:group_low duckdb`
- `light:string_100k.csv:group_low miller`
- `light:string_100k.csv:group_high blood`
- `light:string_100k.csv:group_high duckdb`
- `light:quoted_100k.csv:count blood`
- `light:quoted_100k.csv:count duckdb`
- `light:quoted_100k.csv:count polars`
- `light:quoted_100k.csv:count miller`
- `light:quoted_100k.csv:sum blood`
- `light:quoted_100k.csv:sum duckdb`
- `light:quoted_100k.csv:sum miller`
- `light:quoted_100k.csv:filter blood`
- `light:quoted_100k.csv:filter duckdb`
- `light:quoted_100k.csv:filter miller`
- `medium:numeric_1m.csv:count cpp`
- `medium:numeric_1m.csv:sum blood`
- `medium:numeric_1m.csv:sum polars`
- `medium:numeric_1m.csv:sum miller`
- `medium:numeric_1m.csv:sum rust`
- `medium:numeric_1m.csv:sum cpp`
- `medium:numeric_1m.csv:filter blood`
- `medium:numeric_1m.csv:filter duckdb`
- `medium:numeric_1m.csv:filter polars`
- `medium:numeric_1m.csv:project blood`
- `medium:numeric_1m.csv:project duckdb`
- `medium:numeric_1m.csv:group_low blood`
- `medium:numeric_1m.csv:group_low duckdb`
- `medium:numeric_1m.csv:group_low polars`
- `medium:numeric_1m.csv:group_low miller`
- `medium:numeric_1m.csv:group_low rust`
- `medium:numeric_1m.csv:group_high blood`
- `medium:numeric_1m.csv:group_high polars`
- `medium:numeric_1m.csv:multi_agg blood`
- `medium:numeric_1m.csv:multi_agg duckdb`
- `medium:numeric_1m.csv:multi_agg polars`
- `medium:numeric_1m.csv:count_distinct blood`
- `medium:numeric_1m.csv:count_distinct polars`
- `medium:numeric_1m.csv:topn duckdb`
- `medium:numeric_1m.csv:sort blood`
- `medium:numeric_1m.csv:sort miller`
- `medium:string_1m.csv:count blood`
- `medium:string_1m.csv:count duckdb`
- `medium:string_1m.csv:group_low blood`
- `medium:quoted_1m.csv:count blood`
- `medium:quoted_1m.csv:count duckdb`
- `medium:quoted_1m.csv:count miller`
- `medium:quoted_1m.csv:sum miller`
- `heavy:numeric_10m.csv:count blood`
- `heavy:numeric_10m.csv:count duckdb`
- `heavy:numeric_10m.csv:count miller`
- `heavy:numeric_10m.csv:count rust`
- `heavy:numeric_10m.csv:sum duckdb`
- `heavy:numeric_10m.csv:filter duckdb`
- `heavy:numeric_10m.csv:filter polars`
- `heavy:numeric_10m.csv:group_low blood`
- `heavy:numeric_10m.csv:group_low polars`
- `heavy:numeric_10m.csv:group_low miller`
- `heavy:numeric_10m.csv:group_high duckdb`
- `heavy:numeric_10m.csv:group_high polars`
- `heavy:numeric_10m.csv:multi_agg polars`
- `heavy:numeric_10m.csv:count_distinct blood`
- `heavy:numeric_10m.csv:count_distinct duckdb`
- `heavy:numeric_10m.csv:topn duckdb`
- `heavy:numeric_10m.csv:topn polars`
- `heavy:numeric_10m.csv:topn miller`
- `light:join:count blood`
- `light:join:count duckdb`
- `light:join:count polars`
- `medium:join:count blood`
- `medium:join:count duckdb`

## Peak RSS (child VmHWM)

### 1 thread

| Job | File | Blood RSS | DuckDB RSS | Polars RSS |
|---|---|---:|---:|---:|
| `count` | numeric_100k.csv | 4.63 MiB | 44.53 MiB | 59.70 MiB |
| `sum` | numeric_100k.csv | 4.63 MiB | 44.80 MiB | 65.20 MiB |
| `group_low` | numeric_100k.csv | 4.64 MiB | 47.77 MiB | 68.09 MiB |
| `group_high` | numeric_100k.csv | 19.49 MiB | 48.55 MiB | 68.17 MiB |
| `topn` | numeric_100k.csv | 4.64 MiB | 45.03 MiB | 66.80 MiB |
| `sort` | numeric_100k.csv | 49.66 MiB | 47.61 MiB | 65.15 MiB |
| `count` | numeric_1m.csv | 26.68 MiB | 66.58 MiB | 81.74 MiB |
| `sum` | numeric_1m.csv | 26.68 MiB | 66.83 MiB | 87.42 MiB |
| `group_low` | numeric_1m.csv | 26.70 MiB | 68.97 MiB | 92.87 MiB |
| `group_high` | numeric_1m.csv | 41.54 MiB | 70.76 MiB | 95.74 MiB |
| `topn` | numeric_1m.csv | 26.68 MiB | 67.11 MiB | 88.77 MiB |
| `sort` | numeric_1m.csv | 476.83 MiB | 88.00 MiB | 108.75 MiB |
| `count` | numeric_10m.csv | 255.75 MiB | 164.46 MiB | 310.78 MiB |
| `sum` | numeric_10m.csv | 255.76 MiB | 164.72 MiB | 256.16 MiB |
| `group_low` | numeric_10m.csv | 255.77 MiB | 167.51 MiB | 260.70 MiB |
| `group_high` | numeric_10m.csv | 270.61 MiB | 168.13 MiB | 268.62 MiB |
| `topn` | numeric_10m.csv | 255.75 MiB | 164.99 MiB | 256.74 MiB |

### All cores

| Job | File | Blood RSS | DuckDB RSS | Polars RSS |
|---|---|---:|---:|---:|
| `count` | numeric_100k.csv | 4.61 MiB | 44.37 MiB | 61.46 MiB |
| `sum` | numeric_100k.csv | 5.83 MiB | 45.24 MiB | 67.19 MiB |
| `group_low` | numeric_100k.csv | 5.91 MiB | 45.94 MiB | 71.04 MiB |
| `group_high` | numeric_100k.csv | 59.19 MiB | 46.93 MiB | 73.77 MiB |
| `topn` | numeric_100k.csv | 5.84 MiB | 44.56 MiB | 69.04 MiB |
| `sort` | numeric_100k.csv | 54.46 MiB | 49.28 MiB | 70.28 MiB |
| `count` | numeric_1m.csv | 26.66 MiB | 66.96 MiB | 83.41 MiB |
| `sum` | numeric_1m.csv | 34.75 MiB | 67.14 MiB | 95.79 MiB |
| `group_low` | numeric_1m.csv | 34.84 MiB | 70.04 MiB | 113.63 MiB |
| `group_high` | numeric_1m.csv | 81.57 MiB | 73.49 MiB | 118.70 MiB |
| `topn` | numeric_1m.csv | 34.77 MiB | 68.11 MiB | 96.94 MiB |
| `sort` | numeric_1m.csv | 521.14 MiB | 113.73 MiB | 114.81 MiB |
| `count` | numeric_10m.csv | 255.74 MiB | 204.73 MiB | 312.70 MiB |
| `sum` | numeric_10m.csv | 364.00 MiB | 204.88 MiB | 332.76 MiB |
| `group_low` | numeric_10m.csv | 364.02 MiB | 229.52 MiB | 377.09 MiB |
| `group_high` | numeric_10m.csv | 364.02 MiB | 210.72 MiB | 373.79 MiB |
| `topn` | numeric_10m.csv | 364.02 MiB | 195.80 MiB | 338.10 MiB |

## Startup

| Binary | Median | Min | Max |
|---|---:|---:|---:|
| blood | 1.46 ms | 1.43 ms | 1.49 ms |
| duckdb | 31.78 ms | 31.71 ms | 32.37 ms |
| polars | 160.25 ms | 158.43 ms | 163.47 ms |
| miller | 3.68 ms | 3.57 ms | 3.87 ms |

## Auto-detect and DuckDB table load (not equivalent)

| Measurement | Median | Note |
|---|---:|---|
| `blood_autodetect_100k_count` | 8.02 ms | Blood, no `--types` |
| `blood_typed_100k_count` | 7.94 ms | Blood, explicit types |
| `duckdb_typed_scan_100k_count` | 46.88 ms | DuckDB CSV scan, typed |
| `duckdb_table_load_then_count_100k` | 62.29 ms | DuckDB CREATE TABLE then COUNT — **not equivalent** (parse amortized) |

## Batch (hundreds of small files)

Blood 727.46 ms, DuckDB 18.429 s, speedup 25.334× (500 files × 200 rows)

## Language-kernel comparison (numeric 1M, 1 thread)

Same CSV. The Rust/C++ programs only count / sum / group-sum; they are not SQL engines.

| Job | Blood | Rust kernel | C++ kernel | DuckDB |
|---|---:|---:|---:|---:|
| `count` | 62.04 ms | 100.05 ms | 116.77 ms | 138.87 ms |
| `sum` | 108.22 ms | 106.18 ms | 123.05 ms | 144.23 ms |
| `group_low` | 283.90 ms | 146.22 ms | — | 178.04 ms |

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

- Whole-file `Fs.read`, not mmap; RSS follows the input size
- Full `ORDER BY` without `LIMIT` materializes all rows (1M numeric sort is a large loss)
- 50M-row numeric file was not generated on this host (RAM)
- Miller output layout is not SQL-identical; it is timed only where the work is equivalent
- Miller join wrapper failed (`mlr join … then count`); Miller 10M `topn` (sort then head) was SIGKILL on 1 thread
- DuckDB `CREATE TABLE` then query is labelled not equivalent
- Light-tier geomeans vs DuckDB/Polars are dominated by process start / Python import
