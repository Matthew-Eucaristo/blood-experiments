# blood-csv vs DuckDB, Polars, and Miller

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares a from-scratch Blood CSV reader and SQL subset with **DuckDB's CSV scan** (main reference), Polars lazy `scan_csv`, Miller where the query is equivalent, and a tiny C++/Rust scan+aggregate kernel. Every timing below is taken from `bench/results.json`. Charts live in `bench/charts/`.

This is an experiment, not a DuckDB replacement. DuckDB is normally used with its own storage or Parquet. Timed jobs all read the same CSV, so parse is included for every engine. One extra DuckDB `CREATE TABLE` then query row is labelled **not equivalent**.

Speedup is `peer_median / blood_median`. **Above 1 means Blood finished sooner.** A ratio inside ±5% is a tie. 1-thread and all-cores tables are never mixed. Light geomean is kept but is **not** the headline (process start / Python import). Startup-adjusted "vs Blood" uses the same formula on those medians (`adj_peer / adj_blood`), not a geomean of per-query ratios.

## Engine fixes vs review of 2541675 / 2b34f57

| Path | Root cause | Before (2b34f57) | After |
|---|---|---|---|
| FULL SORT 1M int64 | cloned `Vec<Value>` per comparison | 7.43 s vs DuckDB 0.31 s | **173.95 ms** (1.712× vs DuckDB 297.73 ms); radix i64 keys + `Bytes.push_i64` |
| HIGH-CARD GROUP BY | `Map<i64,GRow>` + per-key `Vec<Value>` (~1.2 KB/key) | 100k keys 0.640 s / 298 MiB; 1M keys 11.29 s / 1.13 GiB | open-addressing SoA: 100k keys **170.65 ms / 47.35 MiB**; 1M keys **2.130 s / 290.88 MiB** (DuckDB 1.536 s); 5M keys **19.675 s / 1130.91 MiB** |
| 1-THREAD COUNT 10M | chunk concat + lost newline SIMD + 8 MiB copies | 0.636 s whole-file mmap → 1.031 s / 20.5 MiB after chunked I/O | in-place 32 MiB reused buffer + newline popcount: **883.41 ms / 36.48 MiB** (4t 191.99 ms; DuckDB 1t 1.013 s) |
| MEMORY | whole-file `Fs.read` | RSS ≈ file size (10M COUNT ~256 MiB) | COUNT RSS **36.48 MiB** (10M), **36.51 MiB** (50M, file 1.52 GiB); GROUP BY RSS follows the hash table, not the file |

## Correctness

Gated before these numbers: Blood unit tests; fixtures; 1,000 random pairs vs DuckDB at 1 and 4 threads on tables larger than one I/O chunk (float rel 1e-6, abs 1e-9); **114 DuckDB matches over the 12 benchmark files**; joins, HAVING, multi-column GROUP BY, NULL ordering, LIKE, dates, and quoted newlines. Result hashes live in `bench/correctness.json`.

![summary](bench/charts/summary-card.png)

## Geometric means

Queries included in each mean are listed in the last column (shape names). Miller is omitted from a cell when there is no equivalent command.

### 1 thread (`taskset -c 0`)

| Tier | vs DuckDB | vs Polars | vs Miller | Queries in mean |
|---|---:|---:|---:|---|
| light | 9.864× | 37.016× | 11.497× | 30: numeric_1k/count, numeric_1k/sum, numeric_1k/filter, numeric_1k/project, numeric_1k/group_low, numeric_1k/group_high, numeric_1k/multi_agg, numeric_1k/count_distinct, numeric_1k/topn, numeric_1k/sort, numeric_10k/count, numeric_10k/sum, numeric_100k/count, numeric_100k/sum, numeric_100k/filter, numeric_100k/project, numeric_100k/group_low, numeric_100k/group_high, numeric_100k/multi_agg, numeric_100k/count_distinct, numeric_100k/topn, numeric_100k/sort, string_100k/count, string_100k/filter, string_100k/group_low, string_100k/group_high, quoted_100k/count, quoted_100k/sum, quoted_100k/filter, join:count |
| medium | 1.652× | 2.259× | 19.052× | 16: numeric_1m/count, numeric_1m/sum, numeric_1m/filter, numeric_1m/project, numeric_1m/group_low, numeric_1m/group_high, numeric_1m/multi_agg, numeric_1m/count_distinct, numeric_1m/topn, numeric_1m/sort, string_1m/count, string_1m/filter, string_1m/group_low, quoted_1m/count, quoted_1m/sum, join:count |
| heavy | 0.996× tie | 0.435× loss | 13.715× | 11: numeric_10m/count, numeric_10m/sum, numeric_10m/filter, numeric_10m/group_low, numeric_10m/group_high, numeric_10m/multi_agg, numeric_10m/count_distinct, numeric_10m/topn, numeric_50m/count, numeric_50m/filter, numeric_50m/group_low |

### All cores

| Tier | vs DuckDB | vs Polars | vs Miller | Queries in mean |
|---|---:|---:|---:|---|
| light | 9.482× | 35.603× | 8.893× | 30: numeric_1k/count, numeric_1k/sum, numeric_1k/filter, numeric_1k/project, numeric_1k/group_low, numeric_1k/group_high, numeric_1k/multi_agg, numeric_1k/count_distinct, numeric_1k/topn, numeric_1k/sort, numeric_10k/count, numeric_10k/sum, numeric_100k/count, numeric_100k/sum, numeric_100k/filter, numeric_100k/project, numeric_100k/group_low, numeric_100k/group_high, numeric_100k/multi_agg, numeric_100k/count_distinct, numeric_100k/topn, numeric_100k/sort, string_100k/count, string_100k/filter, string_100k/group_low, string_100k/group_high, quoted_100k/count, quoted_100k/sum, quoted_100k/filter, join:count |
| medium | 2.328× | 4.787× | 28.050× | 16: numeric_1m/count, numeric_1m/sum, numeric_1m/filter, numeric_1m/project, numeric_1m/group_low, numeric_1m/group_high, numeric_1m/multi_agg, numeric_1m/count_distinct, numeric_1m/topn, numeric_1m/sort, string_1m/count, string_1m/filter, string_1m/group_low, quoted_1m/count, quoted_1m/sum, join:count |
| heavy | 1.238× | 0.793× loss | 30.454× | 11: numeric_10m/count, numeric_10m/sum, numeric_10m/filter, numeric_10m/group_low, numeric_10m/group_high, numeric_10m/multi_agg, numeric_10m/count_distinct, numeric_10m/topn, numeric_50m/count, numeric_50m/filter, numeric_50m/group_low |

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
| Blood binary | 977,312 bytes |
| Blood clean build | 5.965 s (ok; BLOOD_OBJ_CACHE=0; ~/.cache/blood/objs and ~/.cache/blood/v1/ws emptied. Incremental is a later default-cache release build (labelled separately).)
| Blood incremental build | 0.293 s (labelled separately; object cache on)
| rustc flags | `-O -C target-cpu=native -C opt-level=3` |
| g++ flags | `-O3 -march=native -mtune=native -std=c++17` |
| Rust kernel | 4,649,960 bytes |
| C++ kernel | 32,944 bytes |

## Methodology

- Official builds. Blood **0.0.28** release, `BLOOD_CPU=native` (disclosed).
- Explicit column types for every engine. Auto-detect is a separate extra row.
- Warm page cache (each file read through once before its first timed job). Cold cache was not measured.
- Pin: 1-thread `taskset -c 0`; all-cores `taskset -c 0..N-1`. DuckDB `SET threads=N`. Polars `POLARS_MAX_THREADS=N` and `collect(engine='streaming')` on every LazyFrame.
- Warmup then ≥5 repeats (21 when the light median is under 50 ms). Medium and heavy, both modes: ≥11 interleaved repeats. Median and min–max recorded. Wall time is a blocking `wait4`; RSS is a separate child.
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

1-thread (all tiers): 74 — light:numeric_1k.csv:count blood, light:numeric_1k.csv:count duckdb, light:numeric_1k.csv:count rust, light:numeric_1k.csv:count cpp, light:numeric_1k.csv:sum blood, light:numeric_1k.csv:sum rust, light:numeric_1k.csv:sum cpp, light:numeric_1k.csv:filter blood, light:numeric_1k.csv:project blood, light:numeric_1k.csv:project miller, light:numeric_1k.csv:group_low blood, light:numeric_1k.csv:group_low duckdb, light:numeric_1k.csv:group_low rust, light:numeric_1k.csv:group_low cpp, light:numeric_1k.csv:group_high blood, light:numeric_1k.csv:multi_agg blood, light:numeric_1k.csv:count_distinct blood, light:numeric_1k.csv:topn blood, light:numeric_1k.csv:topn duckdb, light:numeric_1k.csv:topn miller, light:numeric_1k.csv:sort blood, light:numeric_10k.csv:count blood, light:numeric_10k.csv:count rust, light:numeric_10k.csv:count cpp, light:numeric_10k.csv:sum blood, light:numeric_10k.csv:sum rust, light:numeric_10k.csv:sum cpp, light:numeric_100k.csv:count blood, light:numeric_100k.csv:count cpp, light:numeric_100k.csv:sum rust, light:numeric_100k.csv:filter blood, light:numeric_100k.csv:group_low duckdb, light:numeric_100k.csv:group_low cpp, light:numeric_100k.csv:group_high duckdb, light:numeric_100k.csv:sort miller, light:string_100k.csv:count blood, light:quoted_100k.csv:filter duckdb, medium:numeric_1m.csv:count blood, medium:numeric_1m.csv:count miller, medium:numeric_1m.csv:sum miller, medium:numeric_1m.csv:filter miller, medium:numeric_1m.csv:project miller, medium:numeric_1m.csv:group_low miller, medium:numeric_1m.csv:group_low cpp, medium:numeric_1m.csv:topn polars, medium:string_1m.csv:count blood, medium:string_1m.csv:count miller, medium:string_1m.csv:filter polars, medium:string_1m.csv:filter miller, medium:string_1m.csv:group_low miller, medium:quoted_1m.csv:count miller, medium:quoted_1m.csv:sum miller, heavy:numeric_10m.csv:count duckdb, heavy:numeric_10m.csv:count miller, heavy:numeric_10m.csv:sum duckdb, heavy:numeric_10m.csv:sum polars, heavy:numeric_10m.csv:sum miller, heavy:numeric_10m.csv:sum rust, heavy:numeric_10m.csv:sum cpp, heavy:numeric_10m.csv:filter polars, heavy:numeric_10m.csv:filter miller, heavy:numeric_10m.csv:group_low polars, heavy:numeric_10m.csv:group_low miller, heavy:numeric_10m.csv:group_low cpp, heavy:numeric_50m.csv:count polars, heavy:numeric_50m.csv:count miller, heavy:numeric_50m.csv:count rust, heavy:numeric_50m.csv:count cpp, heavy:numeric_50m.csv:filter polars, heavy:numeric_50m.csv:filter miller, heavy:numeric_50m.csv:group_low polars, heavy:numeric_50m.csv:group_low miller, heavy:numeric_50m.csv:group_low rust, heavy:numeric_50m.csv:group_low cpp.

All-cores (all tiers): 201 — light:numeric_1k.csv:count blood, light:numeric_1k.csv:count duckdb, light:numeric_1k.csv:count polars, light:numeric_1k.csv:count rust, light:numeric_1k.csv:count cpp, light:numeric_1k.csv:sum blood, light:numeric_1k.csv:sum miller, light:numeric_1k.csv:sum cpp, light:numeric_1k.csv:filter blood, light:numeric_1k.csv:filter duckdb, light:numeric_1k.csv:filter polars, light:numeric_1k.csv:filter miller, light:numeric_1k.csv:project blood, light:numeric_1k.csv:project duckdb, light:numeric_1k.csv:project polars, light:numeric_1k.csv:project miller, light:numeric_1k.csv:group_low blood, light:numeric_1k.csv:group_low polars, light:numeric_1k.csv:group_low miller, light:numeric_1k.csv:group_low rust, light:numeric_1k.csv:group_low cpp, light:numeric_1k.csv:group_high blood, light:numeric_1k.csv:group_high duckdb, light:numeric_1k.csv:group_high polars, light:numeric_1k.csv:multi_agg blood, light:numeric_1k.csv:multi_agg duckdb, light:numeric_1k.csv:multi_agg polars, light:numeric_1k.csv:count_distinct blood, light:numeric_1k.csv:count_distinct duckdb, light:numeric_1k.csv:count_distinct polars, light:numeric_1k.csv:topn blood, light:numeric_1k.csv:topn duckdb, light:numeric_1k.csv:topn polars, light:numeric_1k.csv:topn miller, light:numeric_1k.csv:sort blood, light:numeric_1k.csv:sort duckdb, light:numeric_1k.csv:sort polars, light:numeric_1k.csv:sort miller, light:numeric_10k.csv:count blood, light:numeric_10k.csv:count polars, light:numeric_10k.csv:count rust, light:numeric_10k.csv:count cpp, light:numeric_10k.csv:sum blood, light:numeric_10k.csv:sum polars, light:numeric_10k.csv:sum miller, light:numeric_10k.csv:sum rust, light:numeric_100k.csv:count blood, light:numeric_100k.csv:count duckdb, light:numeric_100k.csv:count polars, light:numeric_100k.csv:count miller, light:numeric_100k.csv:count rust, light:numeric_100k.csv:count cpp, light:numeric_100k.csv:sum blood, light:numeric_100k.csv:sum duckdb, light:numeric_100k.csv:sum polars, light:numeric_100k.csv:sum miller, light:numeric_100k.csv:sum rust, light:numeric_100k.csv:filter blood, light:numeric_100k.csv:filter duckdb, light:numeric_100k.csv:filter polars, light:numeric_100k.csv:filter miller, light:numeric_100k.csv:project blood, light:numeric_100k.csv:project duckdb, light:numeric_100k.csv:project polars, light:numeric_100k.csv:project miller, light:numeric_100k.csv:group_low blood, light:numeric_100k.csv:group_low duckdb, light:numeric_100k.csv:group_low polars, light:numeric_100k.csv:group_low miller, light:numeric_100k.csv:group_high blood, light:numeric_100k.csv:group_high duckdb, light:numeric_100k.csv:group_high polars, light:numeric_100k.csv:multi_agg blood, light:numeric_100k.csv:multi_agg polars, light:numeric_100k.csv:count_distinct blood, light:numeric_100k.csv:count_distinct polars, light:numeric_100k.csv:topn blood, light:numeric_100k.csv:topn duckdb, light:numeric_100k.csv:topn polars, light:numeric_100k.csv:topn miller, light:numeric_100k.csv:sort blood, light:numeric_100k.csv:sort polars, light:numeric_100k.csv:sort miller, light:string_100k.csv:count blood, light:string_100k.csv:count duckdb, light:string_100k.csv:count polars, light:string_100k.csv:count miller, light:string_100k.csv:filter blood, light:string_100k.csv:filter duckdb, light:string_100k.csv:filter polars, light:string_100k.csv:filter miller, light:string_100k.csv:group_low blood, light:string_100k.csv:group_low duckdb, light:string_100k.csv:group_low polars, light:string_100k.csv:group_low miller, light:string_100k.csv:group_high blood, light:string_100k.csv:group_high duckdb, light:string_100k.csv:group_high polars, light:quoted_100k.csv:count blood, light:quoted_100k.csv:count duckdb, light:quoted_100k.csv:count polars, light:quoted_100k.csv:count miller, light:quoted_100k.csv:sum blood, light:quoted_100k.csv:sum duckdb, light:quoted_100k.csv:sum polars, light:quoted_100k.csv:sum miller, light:quoted_100k.csv:filter blood, light:quoted_100k.csv:filter duckdb, light:quoted_100k.csv:filter polars, light:quoted_100k.csv:filter miller, medium:numeric_1m.csv:count blood, medium:numeric_1m.csv:count duckdb, medium:numeric_1m.csv:count polars, medium:numeric_1m.csv:count miller, medium:numeric_1m.csv:count cpp, medium:numeric_1m.csv:sum blood, medium:numeric_1m.csv:sum duckdb, medium:numeric_1m.csv:sum polars, medium:numeric_1m.csv:sum miller, medium:numeric_1m.csv:filter blood, medium:numeric_1m.csv:filter duckdb, medium:numeric_1m.csv:project blood, medium:numeric_1m.csv:project duckdb, medium:numeric_1m.csv:project polars, medium:numeric_1m.csv:project miller, medium:numeric_1m.csv:group_low blood, medium:numeric_1m.csv:group_low duckdb, medium:numeric_1m.csv:group_low polars, medium:numeric_1m.csv:group_high blood, medium:numeric_1m.csv:group_high duckdb, medium:numeric_1m.csv:group_high polars, medium:numeric_1m.csv:multi_agg blood, medium:numeric_1m.csv:multi_agg duckdb, medium:numeric_1m.csv:multi_agg polars, medium:numeric_1m.csv:count_distinct blood, medium:numeric_1m.csv:count_distinct duckdb, medium:numeric_1m.csv:topn blood, medium:numeric_1m.csv:topn duckdb, medium:numeric_1m.csv:topn polars, medium:numeric_1m.csv:topn miller, medium:numeric_1m.csv:sort blood, medium:numeric_1m.csv:sort duckdb, medium:numeric_1m.csv:sort polars, medium:numeric_1m.csv:sort miller, medium:string_1m.csv:count blood, medium:string_1m.csv:count duckdb, medium:string_1m.csv:count polars, medium:string_1m.csv:filter blood, medium:string_1m.csv:filter duckdb, medium:string_1m.csv:filter polars, medium:string_1m.csv:filter miller, medium:string_1m.csv:group_low blood, medium:string_1m.csv:group_low duckdb, medium:string_1m.csv:group_low polars, medium:quoted_1m.csv:count blood, medium:quoted_1m.csv:count duckdb, medium:quoted_1m.csv:count polars, medium:quoted_1m.csv:count miller, medium:quoted_1m.csv:sum blood, medium:quoted_1m.csv:sum duckdb, medium:quoted_1m.csv:sum polars, medium:quoted_1m.csv:sum miller, heavy:numeric_10m.csv:count duckdb, heavy:numeric_10m.csv:count polars, heavy:numeric_10m.csv:count cpp, heavy:numeric_10m.csv:sum duckdb, heavy:numeric_10m.csv:sum polars, heavy:numeric_10m.csv:sum cpp, heavy:numeric_10m.csv:filter duckdb, heavy:numeric_10m.csv:filter polars, heavy:numeric_10m.csv:group_low blood, heavy:numeric_10m.csv:group_low duckdb, heavy:numeric_10m.csv:group_low polars, heavy:numeric_10m.csv:group_low rust, heavy:numeric_10m.csv:group_low cpp, heavy:numeric_10m.csv:group_high blood, heavy:numeric_10m.csv:group_high duckdb, heavy:numeric_10m.csv:multi_agg duckdb, heavy:numeric_10m.csv:multi_agg polars, heavy:numeric_10m.csv:count_distinct duckdb, heavy:numeric_10m.csv:count_distinct polars, heavy:numeric_10m.csv:topn duckdb, heavy:numeric_10m.csv:topn polars, heavy:numeric_50m.csv:count duckdb, heavy:numeric_50m.csv:count cpp, heavy:numeric_50m.csv:filter blood, heavy:numeric_50m.csv:filter duckdb, heavy:numeric_50m.csv:filter polars, heavy:numeric_50m.csv:filter miller, heavy:numeric_50m.csv:group_low polars, heavy:numeric_50m.csv:group_low miller, heavy:numeric_50m.csv:group_low rust, heavy:numeric_50m.csv:group_low cpp, light:join:count blood, light:join:count duckdb, light:join:count polars, light:join:count miller, medium:join:count blood, medium:join:count duckdb, medium:join:count polars, medium:join:count miller.

Medium/heavy 1-thread (37): blood 2: medium:numeric_1m.csv:count, medium:string_1m.csv:count; duckdb 2: heavy:numeric_10m.csv:count, heavy:numeric_10m.csv:sum; polars 8: medium:numeric_1m.csv:topn, medium:string_1m.csv:filter, heavy:numeric_10m.csv:sum, heavy:numeric_10m.csv:filter, heavy:numeric_10m.csv:group_low, heavy:numeric_50m.csv:count, heavy:numeric_50m.csv:filter, heavy:numeric_50m.csv:group_low; miller 17: medium:numeric_1m.csv:count, medium:numeric_1m.csv:sum, medium:numeric_1m.csv:filter, medium:numeric_1m.csv:project, medium:numeric_1m.csv:group_low, medium:string_1m.csv:count, medium:string_1m.csv:filter, medium:string_1m.csv:group_low, medium:quoted_1m.csv:count, medium:quoted_1m.csv:sum, heavy:numeric_10m.csv:count, heavy:numeric_10m.csv:sum, heavy:numeric_10m.csv:filter, heavy:numeric_10m.csv:group_low, heavy:numeric_50m.csv:count, heavy:numeric_50m.csv:filter, heavy:numeric_50m.csv:group_low; rust 3: heavy:numeric_10m.csv:sum, heavy:numeric_50m.csv:count, heavy:numeric_50m.csv:group_low; cpp 5: medium:numeric_1m.csv:group_low, heavy:numeric_10m.csv:sum, heavy:numeric_10m.csv:group_low, heavy:numeric_50m.csv:count, heavy:numeric_50m.csv:group_low.

Medium/heavy all-cores (87): blood 19: medium:numeric_1m.csv:count, medium:numeric_1m.csv:sum, medium:numeric_1m.csv:filter, medium:numeric_1m.csv:project, medium:numeric_1m.csv:group_low, medium:numeric_1m.csv:group_high, medium:numeric_1m.csv:multi_agg, medium:numeric_1m.csv:count_distinct, medium:numeric_1m.csv:topn, medium:numeric_1m.csv:sort, medium:string_1m.csv:count, medium:string_1m.csv:filter, medium:string_1m.csv:group_low, medium:quoted_1m.csv:count, medium:quoted_1m.csv:sum, heavy:numeric_10m.csv:group_low, heavy:numeric_10m.csv:group_high, heavy:numeric_50m.csv:filter, medium:join:count; duckdb 26: medium:numeric_1m.csv:count, medium:numeric_1m.csv:sum, medium:numeric_1m.csv:filter, medium:numeric_1m.csv:project, medium:numeric_1m.csv:group_low, medium:numeric_1m.csv:group_high, medium:numeric_1m.csv:multi_agg, medium:numeric_1m.csv:count_distinct, medium:numeric_1m.csv:topn, medium:numeric_1m.csv:sort, medium:string_1m.csv:count, medium:string_1m.csv:filter, medium:string_1m.csv:group_low, medium:quoted_1m.csv:count, medium:quoted_1m.csv:sum, heavy:numeric_10m.csv:count, heavy:numeric_10m.csv:sum, heavy:numeric_10m.csv:filter, heavy:numeric_10m.csv:group_low, heavy:numeric_10m.csv:group_high, heavy:numeric_10m.csv:multi_agg, heavy:numeric_10m.csv:count_distinct, heavy:numeric_10m.csv:topn, heavy:numeric_50m.csv:count, heavy:numeric_50m.csv:filter, medium:join:count; polars 23: medium:numeric_1m.csv:count, medium:numeric_1m.csv:sum, medium:numeric_1m.csv:project, medium:numeric_1m.csv:group_low, medium:numeric_1m.csv:group_high, medium:numeric_1m.csv:multi_agg, medium:numeric_1m.csv:topn, medium:numeric_1m.csv:sort, medium:string_1m.csv:count, medium:string_1m.csv:filter, medium:string_1m.csv:group_low, medium:quoted_1m.csv:count, medium:quoted_1m.csv:sum, heavy:numeric_10m.csv:count, heavy:numeric_10m.csv:sum, heavy:numeric_10m.csv:filter, heavy:numeric_10m.csv:group_low, heavy:numeric_10m.csv:multi_agg, heavy:numeric_10m.csv:count_distinct, heavy:numeric_10m.csv:topn, heavy:numeric_50m.csv:filter, heavy:numeric_50m.csv:group_low, medium:join:count; miller 11: medium:numeric_1m.csv:count, medium:numeric_1m.csv:sum, medium:numeric_1m.csv:project, medium:numeric_1m.csv:topn, medium:numeric_1m.csv:sort, medium:string_1m.csv:filter, medium:quoted_1m.csv:count, medium:quoted_1m.csv:sum, heavy:numeric_50m.csv:filter, heavy:numeric_50m.csv:group_low, medium:join:count; rust 2: heavy:numeric_10m.csv:group_low, heavy:numeric_50m.csv:group_low; cpp 6: medium:numeric_1m.csv:count, heavy:numeric_10m.csv:count, heavy:numeric_10m.csv:sum, heavy:numeric_10m.csv:group_low, heavy:numeric_50m.csv:count, heavy:numeric_50m.csv:group_low.

Light cells may stay noisy (startup); that is labelled with `*`.

## 1 thread

| Job | File | Blood | DuckDB | vs DuckDB | Polars | vs Polars | Miller | vs Miller |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `count` * | numeric_1k.csv | 1.36 ms* | 36.20 ms* | 26.572× win | 158.94 ms | 116.654× win | 5.00 ms | 3.671× win |
| `sum` * | numeric_1k.csv | 1.43 ms* | 36.15 ms | 25.357× win | 158.50 ms | 111.166× win | 5.25 ms | 3.683× win |
| `filter` * | numeric_1k.csv | 1.41 ms* | 36.06 ms | 25.524× win | 158.84 ms | 112.436× win | 5.37 ms | 3.801× win |
| `project` * | numeric_1k.csv | 1.42 ms* | 34.01 ms | 23.972× win | 158.70 ms | 111.852× win | 5.48 ms* | 3.865× win |
| `group_low` * | numeric_1k.csv | 1.45 ms* | 37.12 ms* | 25.568× win | 158.94 ms | 109.482× win | 5.92 ms | 4.080× win |
| `group_high` * | numeric_1k.csv | 1.64 ms* | 37.22 ms | 22.722× win | 159.11 ms | 97.125× win | — | — |
| `multi_agg` * | numeric_1k.csv | 1.54 ms* | 37.38 ms | 24.273× win | 159.02 ms | 103.262× win | — | — |
| `count_distinct` * | numeric_1k.csv | 1.43 ms* | 36.98 ms | 25.839× win | 158.68 ms | 110.875× win | — | — |
| `topn` * | numeric_1k.csv | 1.42 ms* | 36.35 ms* | 25.617× win | 159.55 ms | 112.449× win | 5.49 ms* | 3.868× win |
| `sort` * | numeric_1k.csv | 1.48 ms* | 36.47 ms | 24.564× win | 159.26 ms | 107.269× win | 5.96 ms | 4.012× win |
| `count` * | numeric_10k.csv | 1.91 ms* | 37.14 ms | 19.470× win | 159.44 ms | 83.592× win | 17.32 ms | 9.079× win |
| `sum` * | numeric_10k.csv | 2.37 ms* | 37.04 ms | 15.659× win | 159.69 ms | 67.516× win | 19.59 ms | 8.281× win |
| `count` * | numeric_100k.csv | 3.56 ms* | 45.48 ms | 12.761× win | 159.47 ms | 44.745× win | 136.92 ms | 38.419× win |
| `sum` | numeric_100k.csv | 8.31 ms | 45.31 ms | 5.453× win | 162.62 ms | 19.571× win | 155.70 ms | 18.738× win |
| `filter` * | numeric_100k.csv | 8.36 ms* | 45.27 ms | 5.418× win | 162.16 ms | 19.409× win | 155.88 ms | 18.657× win |
| `project` | numeric_100k.csv | 8.67 ms | 46.69 ms | 5.387× win | 163.29 ms | 18.837× win | 163.66 ms | 18.880× win |
| `group_low` * | numeric_100k.csv | 9.79 ms | 49.65 ms* | 5.069× win | 164.38 ms | 16.783× win | 188.90 ms | 19.286× win |
| `group_high` * | numeric_100k.csv | 32.05 ms | 68.77 ms* | 2.145× win | 167.21 ms | 5.216× win | — | — |
| `multi_agg` | numeric_100k.csv | 12.88 ms | 53.04 ms | 4.117× win | 166.98 ms | 12.962× win | — | — |
| `count_distinct` | numeric_100k.csv | 8.54 ms | 48.27 ms | 5.649× win | 163.29 ms | 19.111× win | — | — |
| `topn` | numeric_100k.csv | 8.18 ms | 45.48 ms | 5.559× win | 163.04 ms | 19.929× win | 255.03 ms | 31.174× win |
| `sort` * | numeric_100k.csv | 13.08 ms | 60.78 ms | 4.648× win | 163.37 ms | 12.491× win | 337.77 ms* | 25.827× win |
| `count` * | string_100k.csv | 2.99 ms* | 43.86 ms | 14.682× win | 158.97 ms | 53.210× win | 116.86 ms | 39.113× win |
| `filter` | string_100k.csv | 6.87 ms | 44.82 ms | 6.527× win | 163.08 ms | 23.748× win | 136.07 ms | 19.815× win |
| `group_low` | string_100k.csv | 7.58 ms | 46.97 ms | 6.198× win | 163.83 ms | 21.617× win | 135.44 ms | 17.871× win |
| `group_high` | string_100k.csv | 9.64 ms | 47.69 ms | 4.946× win | 165.49 ms | 17.164× win | — | — |
| `count` | quoted_100k.csv | 6.84 ms | 44.64 ms | 6.531× win | 159.01 ms | 23.263× win | 99.12 ms | 14.501× win |
| `sum` | quoted_100k.csv | 7.35 ms | 44.71 ms | 6.087× win | 162.26 ms | 22.089× win | 127.33 ms | 17.334× win |
| `filter` * | quoted_100k.csv | 7.34 ms | 44.81 ms* | 6.107× win | 162.29 ms | 22.119× win | 129.28 ms | 17.620× win |
| `count` * | numeric_1m.csv | 15.04 ms* | 135.88 ms | 9.035× win | 167.55 ms | 11.141× win | 1.166 s* | 77.505× win |
| `sum` * | numeric_1m.csv | 107.38 ms | 133.62 ms | 1.244× win | 203.11 ms | 1.892× win | 1.375 s* | 12.803× win |
| `filter` * | numeric_1m.csv | 111.68 ms | 136.22 ms | 1.220× win | 209.20 ms | 1.873× win | 1.440 s* | 12.891× win |
| `project` * | numeric_1m.csv | 115.49 ms | 169.67 ms | 1.469× win | 217.88 ms | 1.887× win | 1.564 s* | 13.543× win |
| `group_low` * | numeric_1m.csv | 116.68 ms | 170.83 ms | 1.464× win | 226.30 ms | 1.939× win | 1.736 s* | 14.877× win |
| `group_high` | numeric_1m.csv | 170.65 ms | 177.96 ms | 1.043× tie | 232.61 ms | 1.363× win | — | — |
| `multi_agg` | numeric_1m.csv | 146.54 ms | 197.48 ms | 1.348× win | 237.21 ms | 1.619× win | — | — |
| `count_distinct` | numeric_1m.csv | 102.97 ms | 153.01 ms | 1.486× win | 203.14 ms | 1.973× win | — | — |
| `topn` * | numeric_1m.csv | 113.89 ms | 138.58 ms | 1.217× win | 219.02 ms* | 1.923× win | 3.517 s | 30.877× win |
| `sort` | numeric_1m.csv | 173.95 ms | 297.73 ms | 1.712× win | 218.75 ms | 1.258× win | 5.654 s | 32.505× win |
| `count` * | string_1m.csv | 20.17 ms* | 122.15 ms | 6.056× win | 170.80 ms | 8.467× win | 970.53 ms* | 48.113× win |
| `filter` * | string_1m.csv | 90.40 ms | 130.31 ms | 1.442× win | 213.17 ms* | 2.358× win | 1.254 s* | 13.875× win |
| `group_low` * | string_1m.csv | 86.62 ms | 147.36 ms | 1.701× win | 226.92 ms | 2.620× win | 1.131 s* | 13.053× win |
| `count` * | quoted_1m.csv | 56.05 ms | 130.10 ms | 2.321× win | 169.53 ms | 3.024× win | 823.08 ms* | 14.684× win |
| `sum` * | quoted_1m.csv | 98.81 ms | 129.35 ms | 1.309× win | 199.77 ms | 2.022× win | 1.058 s* | 10.709× win |
| `count` * | numeric_10m.csv | 883.41 ms | 1.013 s* | 1.146× win | 261.97 ms | 0.297× loss | 11.518 s* | 13.038× win |
| `sum` * | numeric_10m.csv | 1.062 s | 999.51 ms* | 0.941× loss | 570.16 ms* | 0.537× loss | 14.082 s* | 13.259× win |
| `filter` * | numeric_10m.csv | 1.076 s | 1.002 s | 0.931× loss | 576.07 ms* | 0.535× loss | 14.400 s* | 13.378× win |
| `group_low` * | numeric_10m.csv | 1.171 s | 1.328 s | 1.134× win | 722.49 ms* | 0.617× loss | 17.073 s* | 14.580× win |
| `group_high` | numeric_10m.csv | 2.130 s | 1.536 s | 0.721× loss | 954.45 ms | 0.448× loss | — | — |
| `multi_agg` | numeric_10m.csv | 1.468 s | 1.637 s | 1.116× win | 951.28 ms | 0.648× loss | — | — |
| `count_distinct` | numeric_10m.csv | 1.030 s | 1.190 s | 1.155× win | 612.50 ms | 0.595× loss | — | — |
| `topn` | numeric_10m.csv | 1.052 s | 987.07 ms | 0.938× loss | 560.96 ms | 0.533× loss | — | — |
| `count` * | numeric_50m.csv | 4.510 s | 4.586 s | 1.017× tie | 630.34 ms* | 0.140× loss | 57.212 s* | 12.684× win |
| `filter` * | numeric_50m.csv | 5.328 s | 4.632 s | 0.869× loss | 1.804 s* | 0.339× loss | 78.574 s* | 14.748× win |
| `group_low` * | numeric_50m.csv | 5.838 s | 6.337 s | 1.085× win | 2.711 s* | 0.464× loss | 84.482 s* | 14.471× win |
| `join` | join_left_100k.csv | 17.88 ms | 43.46 ms | 2.431× win | 161.71 ms | 9.045× win | 193.59 ms | 10.828× win |
| `join` | join_left_1m.csv | 218.20 ms | 115.50 ms | 0.529× loss | 206.33 ms | 0.946× loss | 2.683 s | 12.297× win |

## All cores

| Job | File | Blood | DuckDB | vs DuckDB | Polars | vs Polars | Miller | vs Miller |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `count` * | numeric_1k.csv | 1.32 ms* | 37.14 ms* | 28.241× win | 159.63 ms* | 121.393× win | 4.80 ms | 3.653× win |
| `sum` * | numeric_1k.csv | 1.69 ms* | 36.31 ms | 21.471× win | 159.11 ms | 94.094× win | 4.95 ms* | 2.928× win |
| `filter` * | numeric_1k.csv | 1.69 ms* | 36.55 ms* | 21.654× win | 162.99 ms* | 96.549× win | 5.52 ms* | 3.269× win |
| `project` * | numeric_1k.csv | 1.94 ms* | 34.44 ms* | 17.751× win | 162.73 ms* | 83.868× win | 5.12 ms* | 2.638× win |
| `group_low` * | numeric_1k.csv | 1.84 ms* | 36.99 ms | 20.143× win | 163.18 ms* | 88.863× win | 5.34 ms* | 2.906× win |
| `group_high` * | numeric_1k.csv | 2.08 ms* | 37.02 ms* | 17.791× win | 163.00 ms* | 78.325× win | — | — |
| `multi_agg` * | numeric_1k.csv | 3.56 ms* | 50.34 ms* | 14.145× win | 175.25 ms* | 49.241× win | — | — |
| `count_distinct` * | numeric_1k.csv | 1.77 ms* | 37.29 ms* | 21.041× win | 166.47 ms* | 93.919× win | — | — |
| `topn` * | numeric_1k.csv | 1.81 ms* | 36.67 ms* | 20.225× win | 162.22 ms* | 89.479× win | 5.09 ms* | 2.806× win |
| `sort` * | numeric_1k.csv | 1.87 ms* | 37.03 ms* | 19.760× win | 163.45 ms* | 87.211× win | 5.61 ms* | 2.995× win |
| `count` * | numeric_10k.csv | 1.74 ms* | 37.42 ms | 21.473× win | 162.74 ms* | 93.401× win | 15.02 ms | 8.621× win |
| `sum` * | numeric_10k.csv | 2.65 ms* | 37.63 ms | 14.177× win | 163.08 ms* | 61.437× win | 15.53 ms* | 5.852× win |
| `count` * | numeric_100k.csv | 3.61 ms* | 46.43 ms* | 12.866× win | 163.24 ms* | 45.237× win | 115.22 ms* | 31.930× win |
| `sum` * | numeric_100k.csv | 8.19 ms* | 45.97 ms* | 5.610× win | 172.40 ms* | 21.042× win | 108.36 ms* | 13.225× win |
| `filter` * | numeric_100k.csv | 8.22 ms* | 45.95 ms* | 5.591× win | 166.34 ms* | 20.240× win | 106.34 ms* | 12.939× win |
| `project` * | numeric_100k.csv | 8.61 ms* | 47.36 ms* | 5.497× win | 169.29 ms* | 19.651× win | 108.47 ms* | 12.592× win |
| `group_low` * | numeric_100k.csv | 8.54 ms* | 50.74 ms* | 5.943× win | 169.14 ms* | 19.812× win | 115.01 ms* | 13.472× win |
| `group_high` * | numeric_100k.csv | 41.28 ms* | 72.76 ms* | 1.762× win | 172.03 ms* | 4.167× win | — | — |
| `multi_agg` * | numeric_100k.csv | 8.33 ms* | 53.66 ms | 6.439× win | 171.13 ms* | 20.532× win | — | — |
| `count_distinct` * | numeric_100k.csv | 8.13 ms* | 48.92 ms | 6.014× win | 167.39 ms* | 20.578× win | — | — |
| `topn` * | numeric_100k.csv | 8.15 ms* | 46.60 ms* | 5.715× win | 166.19 ms* | 20.380× win | 158.22 ms* | 19.403× win |
| `sort` * | numeric_100k.csv | 12.96 ms* | 62.29 ms | 4.806× win | 167.97 ms* | 12.961× win | 258.75 ms* | 19.965× win |
| `count` * | string_100k.csv | 3.03 ms* | 45.60 ms* | 15.033× win | 164.74 ms* | 54.306× win | 100.29 ms* | 33.060× win |
| `filter` * | string_100k.csv | 6.82 ms* | 45.78 ms* | 6.709× win | 169.42 ms* | 24.827× win | 92.09 ms* | 13.495× win |
| `group_low` * | string_100k.csv | 7.75 ms* | 50.08 ms* | 6.458× win | 169.27 ms* | 21.831× win | 108.20 ms* | 13.954× win |
| `group_high` * | string_100k.csv | 9.72 ms* | 50.02 ms* | 5.146× win | 174.28 ms* | 17.931× win | — | — |
| `count` * | quoted_100k.csv | 7.05 ms* | 46.78 ms* | 6.633× win | 170.84 ms* | 24.227× win | 95.35 ms* | 13.522× win |
| `sum` * | quoted_100k.csv | 6.82 ms* | 47.81 ms* | 7.015× win | 171.20 ms* | 25.120× win | 104.71 ms* | 15.364× win |
| `filter` * | quoted_100k.csv | 6.87 ms* | 46.86 ms* | 6.822× win | 168.61 ms* | 24.544× win | 98.05 ms* | 14.273× win |
| `count` * | numeric_1m.csv | 20.24 ms* | 82.59 ms* | 4.080× win | 173.26 ms* | 8.560× win | 1.011 s* | 49.959× win |
| `sum` * | numeric_1m.csv | 33.87 ms* | 81.70 ms* | 2.412× win | 200.22 ms* | 5.912× win | 1.010 s* | 29.812× win |
| `filter` * | numeric_1m.csv | 34.36 ms* | 84.61 ms* | 2.462× win | 199.99 ms | 5.820× win | 1.025 s | 29.842× win |
| `project` * | numeric_1m.csv | 37.42 ms* | 106.34 ms* | 2.842× win | 206.71 ms* | 5.524× win | 1.034 s* | 27.623× win |
| `group_low` * | numeric_1m.csv | 35.86 ms* | 92.66 ms* | 2.584× win | 203.57 ms* | 5.677× win | 1.071 s | 29.855× win |
| `group_high` * | numeric_1m.csv | 92.29 ms* | 129.71 ms* | 1.406× win | 210.31 ms* | 2.279× win | — | — |
| `multi_agg` * | numeric_1m.csv | 42.73 ms* | 100.42 ms* | 2.350× win | 208.23 ms* | 4.873× win | — | — |
| `count_distinct` * | numeric_1m.csv | 31.14 ms* | 87.46 ms* | 2.808× win | 192.25 ms | 6.173× win | — | — |
| `topn` * | numeric_1m.csv | 34.87 ms* | 84.41 ms* | 2.420× win | 201.58 ms* | 5.780× win | 1.865 s* | 53.471× win |
| `sort` * | numeric_1m.csv | 95.58 ms* | 195.84 ms* | 2.049× win | 208.35 ms* | 2.180× win | 3.623 s* | 37.904× win |
| `count` * | string_1m.csv | 22.20 ms* | 77.67 ms* | 3.498× win | 172.53 ms* | 7.771× win | 780.12 ms | 35.138× win |
| `filter` * | string_1m.csv | 31.64 ms* | 81.35 ms* | 2.571× win | 202.05 ms* | 6.387× win | 797.86 ms* | 25.220× win |
| `group_low` * | string_1m.csv | 33.91 ms* | 84.60 ms* | 2.495× win | 203.51 ms* | 6.002× win | 787.37 ms | 23.222× win |
| `count` * | quoted_1m.csv | 30.22 ms* | 84.83 ms* | 2.807× win | 172.48 ms* | 5.708× win | 660.09 ms* | 21.845× win |
| `sum` * | quoted_1m.csv | 30.80 ms* | 82.60 ms* | 2.682× win | 191.72 ms* | 6.225× win | 691.70 ms* | 22.461× win |
| `count` * | numeric_10m.csv | 191.99 ms | 385.52 ms* | 2.008× win | 199.99 ms* | 1.042× tie | 8.285 s | 43.153× win |
| `sum` * | numeric_10m.csv | 311.40 ms | 368.78 ms* | 1.184× win | 321.14 ms* | 1.031× tie | 8.413 s | 27.016× win |
| `filter` * | numeric_10m.csv | 312.33 ms | 379.60 ms* | 1.215× win | 331.98 ms* | 1.063× win | 8.533 s | 27.319× win |
| `group_low` * | numeric_10m.csv | 324.90 ms* | 475.37 ms* | 1.463× win | 394.19 ms* | 1.213× win | 9.342 s | 28.754× win |
| `group_high` * | numeric_10m.csv | 1.274 s* | 820.22 ms* | 0.644× loss | 498.28 ms | 0.391× loss | — | — |
| `multi_agg` * | numeric_10m.csv | 399.02 ms | 541.82 ms* | 1.358× win | 484.82 ms* | 1.215× win | — | — |
| `count_distinct` * | numeric_10m.csv | 290.03 ms | 433.09 ms* | 1.493× win | 364.60 ms* | 1.257× win | — | — |
| `topn` * | numeric_10m.csv | 315.03 ms | 394.12 ms* | 1.251× win | 350.06 ms* | 1.111× win | — | — |
| `count` * | numeric_50m.csv | 1.266 s | 1.511 s* | 1.194× win | 304.88 ms | 0.241× loss | 40.876 s | 32.288× win |
| `filter` * | numeric_50m.csv | 1.496 s* | 1.540 s* | 1.030× tie | 795.09 ms* | 0.532× loss | 42.911 s* | 28.688× win |
| `group_low` * | numeric_50m.csv | 1.611 s | 1.978 s | 1.228× win | 1.064 s* | 0.661× loss | 46.146 s* | 28.643× win |
| `join` * | join_left_100k.csv | 17.78 ms* | 45.38 ms* | 2.552× win | 169.92 ms* | 9.555× win | 159.03 ms* | 8.943× win |
| `join` * | join_left_1m.csv | 214.72 ms* | 115.16 ms* | 0.536× loss | 193.39 ms* | 0.901× loss | 1.905 s* | 8.870× win |

## Peak RSS (child VmHWM)

### 1 thread

| Job | File | Blood RSS | DuckDB RSS | Polars RSS |
|---|---|---:|---:|---:|
| `count` | numeric_100k.csv | 4.91 MiB | 44.57 MiB | 60.51 MiB |
| `sum` | numeric_100k.csv | 6.93 MiB | 44.89 MiB | 65.32 MiB |
| `group_low` | numeric_100k.csv | 6.94 MiB | 47.87 MiB | 67.71 MiB |
| `group_high` | numeric_100k.csv | 41.81 MiB | 53.57 MiB | 72.54 MiB |
| `topn` | numeric_100k.csv | 6.96 MiB | 44.96 MiB | 66.90 MiB |
| `sort` | numeric_100k.csv | 6.92 MiB | 47.61 MiB | 65.27 MiB |
| `count` | numeric_1m.csv | 29.82 MiB | 67.48 MiB | 83.38 MiB |
| `sum` | numeric_1m.csv | 20.49 MiB | 67.64 MiB | 88.41 MiB |
| `group_low` | numeric_1m.csv | 12.49 MiB | 70.89 MiB | 93.72 MiB |
| `group_high` | numeric_1m.csv | 47.35 MiB | 76.95 MiB | 107.23 MiB |
| `topn` | numeric_1m.csv | 20.47 MiB | 67.84 MiB | 89.62 MiB |
| `sort` | numeric_1m.csv | 32.49 MiB | 88.11 MiB | 109.65 MiB |
| `count` | numeric_10m.csv | 36.48 MiB | 164.40 MiB | 330.58 MiB |
| `sum` | numeric_10m.csv | 28.48 MiB | 164.52 MiB | 255.48 MiB |
| `group_low` | numeric_10m.csv | 12.49 MiB | 167.74 MiB | 259.48 MiB |
| `group_high` | numeric_10m.csv | 290.88 MiB | 228.62 MiB | 417.07 MiB |
| `topn` | numeric_10m.csv | 28.48 MiB | 164.79 MiB | 256.81 MiB |
| `count` | numeric_50m.csv | 36.51 MiB | 217.52 MiB | 1504.85 MiB |
| `group_low` | numeric_50m.csv | 12.51 MiB | 166.71 MiB | 267.00 MiB |

### All cores

| Job | File | Blood RSS | DuckDB RSS | Polars RSS |
|---|---|---:|---:|---:|
| `count` | numeric_100k.csv | 5.06 MiB | 44.95 MiB | 61.43 MiB |
| `sum` | numeric_100k.csv | 9.25 MiB | 45.53 MiB | 67.19 MiB |
| `group_low` | numeric_100k.csv | 9.34 MiB | 45.77 MiB | 70.54 MiB |
| `group_high` | numeric_100k.csv | 73.25 MiB | 56.84 MiB | 76.52 MiB |
| `topn` | numeric_100k.csv | 9.25 MiB | 44.56 MiB | 69.18 MiB |
| `sort` | numeric_100k.csv | 9.00 MiB | 49.80 MiB | 70.41 MiB |
| `count` | numeric_1m.csv | 35.27 MiB | 68.63 MiB | 84.35 MiB |
| `sum` | numeric_1m.csv | 35.29 MiB | 68.78 MiB | 96.61 MiB |
| `group_low` | numeric_1m.csv | 35.32 MiB | 70.94 MiB | 119.10 MiB |
| `group_high` | numeric_1m.csv | 184.48 MiB | 129.20 MiB | 120.34 MiB |
| `topn` | numeric_1m.csv | 41.65 MiB | 69.13 MiB | 98.13 MiB |
| `sort` | numeric_1m.csv | 58.58 MiB | 115.68 MiB | 116.76 MiB |
| `count` | numeric_10m.csv | 132.91 MiB | 195.95 MiB | 332.13 MiB |
| `sum` | numeric_10m.csv | 132.99 MiB | 195.66 MiB | 352.05 MiB |
| `group_low` | numeric_10m.csv | 37.05 MiB | 168.45 MiB | 388.34 MiB |
| `group_high` | numeric_10m.csv | 1022.18 MiB | 717.73 MiB | 543.63 MiB |
| `topn` | numeric_10m.csv | 124.95 MiB | 224.28 MiB | 355.39 MiB |
| `count` | numeric_50m.csv | 132.92 MiB | 348.21 MiB | 1506.83 MiB |
| `group_low` | numeric_50m.csv | 37.07 MiB | 351.32 MiB | 557.92 MiB |

## Startup

| Binary | Median | Min | Max |
|---|---:|---:|---:|
| blood | 1.20 ms | 1.06 ms | 1.29 ms |
| duckdb | 31.57 ms | 31.42 ms | 31.77 ms |
| polars | 155.66 ms | 155.18 ms | 157.64 ms |
| miller | 3.27 ms | 3.24 ms | 3.37 ms |

## Auto-detect and DuckDB table load (not equivalent)

| Measurement | Median | Note |
|---|---:|---|
| `blood_autodetect_100k_count` | 3.51 ms | Blood, no `--types` |
| `blood_typed_100k_count` | 3.52 ms | Blood, explicit types |
| `duckdb_typed_scan_100k_count` | 44.85 ms | DuckDB CSV scan, typed |
| `duckdb_table_load_then_count_100k` | 58.52 ms | DuckDB CREATE TABLE then COUNT — **not equivalent** (parse amortized) |

## Batch (hundreds of small files)

Headline batch is **one process over all 500 files**. Per-file invocation is labelled separately (startup-dominated).

| Mode | Blood | DuckDB | vs DuckDB | Polars | vs Polars | Miller |
|---|---:|---:|---:|---:|---:|---:|
| one process / glob (Blood 3.00 ms–3.93 ms) | 3.17 ms | 83.59 ms | 26.337× | 176.40 ms | 55.581× | 94.63 ms |
| per-file invocation (Blood 613.68 ms–631.45 ms) | 619.51 ms | 17.779 s | 28.698× | 79.142 s | 127.748× | — |

### Group cardinalities

| File | Column | Distinct keys |
|---|---|---:|
| `numeric_1m.csv` | ghi | 100000 |
| `numeric_10m.csv` | ghi | 1000000 |
| `numeric_50m.csv` | ghi | 5000000 |
| `string_100k.csv` | name | 5001 |
| `string_1m.csv` | name | 5001 |

## Light, startup-adjusted (not the headline)

max(0, median_wall - process_startup). vs Blood is that engine's startup-adjusted median divided by Blood's, the same peer/Blood formula as the rest of this note. Not the headline. Light jobs are import/startup dominated.

| Engine | Startup-adjusted median | vs Blood |
|---|---:|---:|
| blood | 5.66 ms | — |
| duckdb | 13.10 ms | 2.317× |
| polars | 5.04 ms | 0.891× loss |
| miller | 124.06 ms | 21.933× |

## Language-kernel comparison (numeric 1M, 1 thread)

Same CSV. The Rust/C++ programs only count / sum / group-sum; they are not SQL engines.

| Job | Blood | Rust kernel | C++ kernel | DuckDB |
|---|---:|---:|---:|---:|
| `count` | 15.04 ms | 90.65 ms | 102.67 ms | 135.88 ms |
| `sum` | 107.38 ms | 99.57 ms | 113.65 ms | 133.62 ms |
| `group_low` | 116.68 ms | 137.14 ms | 129.21 ms | 170.83 ms |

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
