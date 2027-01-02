# Blood experiments

From-scratch rewrites of familiar systems tools in [Blood](https://blood-lang.org), measured honestly against the originals.

This repository is a notebook, not a product. Each folder is one experiment: implement a useful slice of a well-known tool in Blood, check it against the original, and publish the numbers. Blood is a young systems language — memory-safe, no garbage collector, typed effects — and the point of these projects is to find out what that feels like on real parsers, codecs, search, a tiny HTTP server, a tiny Redis-compatible store, a CPU path tracer, a UCI chess engine, and a CSV reader with a small SQL subset.

The originals remain the right tools. [FFmpeg](https://ffmpeg.org), [jq](https://jqlang.github.io/jq/), [GNU grep](https://www.gnu.org/software/grep/), [ripgrep](https://github.com/BurntSushi/ripgrep), [nginx](https://nginx.org), Go `net/http`, Node.js, hyper, [Redis](https://redis.io), [Valkey](https://valkey.io), [Stockfish](https://stockfishchess.org), and [DuckDB](https://duckdb.org) are faster on the workloads that matter, support more of their languages, and are what you should run in production. blood-raytracer is not a rewrite of a named product: it is a from-scratch tracer with C++, Rust, and Go ports of the same algorithm. blood-chess is the same idea for a UCI engine: same generator in C++ and Rust, Stockfish as an established-engine reference. blood-csv is a CSV scan plus a small SQL subset, not a DuckDB. The programs here are learning experiments. They are not replacements, drop-in clones, or claims that Blood is “done.”

More experiments will land the same way. One folder per project, its own Blood package, its own README and comparison.

Language: [blood-lang.org](https://blood-lang.org) · compiler: [anomalyco/blood](https://github.com/anomalyco/blood)

## Projects

| Project | What it is | Compared against | Blood | Docs |
|---|---|---|---|---|
| [blood-ffmpeg](blood-ffmpeg/) | Probe, decode, filter, encode, and mux a small set of audio/image formats (`bffmpeg`, `bffprobe`) | FFmpeg 6.1.1 | 0.0.25 | [README](blood-ffmpeg/README.md) · [COMPARISON](blood-ffmpeg/COMPARISON.md) |
| [blood-jq](blood-jq/) | JSON parser plus a useful subset of the jq filter language | jq 1.7 | 0.0.25 | [README](blood-jq/README.md) · [COMPARISON](blood-jq/COMPARISON.md) |
| [blood-grep](blood-grep/) | Streaming `grep`: literals, a common regex subset, recursive search | GNU grep 3.11 and ripgrep 16.0.0 | 0.0.26 | [README](blood-grep/README.md) · [COMPARISON](blood-grep/COMPARISON.md) |
| [blood-http](blood-http/) | Minimal HTTP/1.1 server: parser, keep-alive, a handful of routes | nginx 1.30.9, Go `net/http`, Node.js, Rust axum/hyper | 0.0.26 | [README](blood-http/README.md) · [COMPARISON](blood-http/COMPARISON.md) |
| [blood-redis](blood-redis/) | Experimental RESP2 in-memory key-value server | Redis 8.12.2 and Valkey 9.2.2 | 0.0.30 | [README](blood-redis/README.md) · [COMPARISON](blood-redis/COMPARISON.md) |
| [blood-raytracer](blood-raytracer/) | CPU path tracer: Lambert/metal/glass, NEE, BVH, DoF, threads | same algorithm in C++, Rust, Go (Python on tiny images) | 0.0.26 | [README](blood-raytracer/README.md) · [COMPARISON](blood-raytracer/COMPARISON.md) |
| [blood-chess](blood-chess/) | From-scratch UCI chess engine: magics, PVS, handwritten eval | same algorithm in C++ and Rust; Stockfish 19 and Weiss 2.0 as references | 0.0.28 | [README](blood-chess/README.md) · [COMPARISON](blood-chess/COMPARISON.md) |
| [blood-csv](blood-csv/) | From-scratch RFC 4180 CSV reader and a small SQL subset | DuckDB 2.0.1 CSV scan, Polars 2.2.0 `scan_csv`, Miller 6.13.0 | 0.0.28 | [README](blood-csv/README.md) · [COMPARISON](blood-csv/COMPARISON.md) |

Each project is a self-contained Blood package. There is no root `package.blood`.

## Results

Speedup for the CLI tools is `baseline median wall time / Blood median wall time`. **A value above 1 means the Blood program finished sooner.** Every figure below is taken from the committed `bench/results.json` of that project. Nothing was rerun for this overview. Ratios here use two decimal places; the project COMPARISON files keep the extra digits.

Like-with-like summaries:

- **blood-ffmpeg** — geometric mean of timed codec and filter operations, **probes and `channel_mix_51_stereo` excluded**. Probe of a tiny MP4 is ~75× faster and would inflate the mean. The 5.1 mix copies channels while FFmpeg downmixes, so it is not comparable. The no-probe geomean is the codec/filter number. See [blood-ffmpeg/COMPARISON.md](blood-ffmpeg/COMPARISON.md).
- **blood-jq** — geometric mean of the 12 queries in that tier. See [blood-jq/COMPARISON.md](blood-jq/COMPARISON.md).
- **blood-grep** — **selective** geometric means. Dense-output cases and single-file `-l` early-exit are reported separately in [blood-grep/COMPARISON.md](blood-grep/COMPARISON.md) and are not in these headlines.
- **blood-chess** — five-job same-algorithm perft geomean versus C++ and Rust ports of this generator. Stockfish is a reference, not that geomean. See [blood-chess/COMPARISON.md](blood-chess/COMPARISON.md). Chess is not on the CLI chart.
- **blood-csv** — geometric mean versus DuckDB 2.0.1 **CSV scan**, 1 thread, queries listed in [blood-csv/COMPARISON.md](blood-csv/COMPARISON.md). Light is startup-heavy. DuckDB is normally used with its own storage or Parquet; this is not that comparison.

Tiers are analogous job sizes (small / medium / large), not identical inputs. Campaigns ran on similar 4-core Xeon hosts with ~16 GiB RAM, but they are separate measurement runs with different hyperfine settings. Treat the table as a map of the experiments, not a single bake-off.

| Workload | blood-ffmpeg vs FFmpeg 6.1.1 | blood-jq vs jq 1.7 | blood-grep vs GNU grep 3.11 | blood-grep vs ripgrep 16.0.0 | blood-csv vs DuckDB 2.0.1 |
|---|---:|---:|---:|---:|---:|
| Startup | 72.45×† | 3.68× | 1.12× | 1.89× | 26.42×§ |
| Light | 12.20×‡ | 1.71× | 1.06× | 1.75× | 9.86× |
| Medium | 1.22×‡ | 0.21× | 0.36× | 0.20× | 1.65× |
| Heavy | 0.72×‡ | 0.23× | 0.40× | 0.23× | 1.00× |
| Directory (3,000 files) | — | — | 0.56× | 0.51× | — |
| Linux subset (486.6 MiB) | — | — | 0.46× | 0.14× | — |

† `bffmpeg -version` vs `ffmpeg -version` (0.508 ms vs 36.819 ms). This is process start, not a codec geomean, and it is omitted from the chart so the job means stay readable.

‡ Geometric mean **without probe operations and without `channel_mix_51_stereo`** (28 ops per tier). Including probes, still excluding 5.1: light 17.08×, medium 2.03×, heavy 0.98×.

§ `blood-csv --version` vs DuckDB `SELECT 1` (1.20 ms vs 31.57 ms). Light csv is a 30-query geomean still dominated by that start cost and is **not** the headline. Medium/heavy are the scan comparison. DuckDB CSV scan, not DuckDB-on-Parquet.

![Headline geometric-mean speedup across Blood CLI experiments](charts/overview.png)

Correctness on the implemented subset, from the same campaigns:

| Project | Checks |
|---|---|
| blood-ffmpeg | 183 / 183 harness checks. 69 records are bit-exact; scale, resample, volume, and 5.1 mix use tolerances. |
| blood-jq | 200 / 200 differential cases bit-exact vs jq 1.7; 22 / 22 Blood unit tests. |
| blood-grep | 15 / 15 Blood unit tests; 477 / 477 vs GNU grep; 68 / 68 timed workloads matched GNU grep and ripgrep. |
| blood-http | 23 / 23 Blood unit tests; 9 / 9 socket tests; 6 / 6 response bodies matched nginx, Go, Node, and Rust. |
| blood-redis | 46 / 46 Blood unit tests; 16 / 16 socket tests, including a differential pass against Redis 8.12.2, 1200 randomized command sequences, hash encoding-conversion boundaries, and redis-cli / redis-benchmark. |
| blood-raytracer | 13 / 13 Blood unit tests; 5 / 5 tiny images bit-exact vs C++, Rust, Go (and Python on three-spheres); ray counts agreed; 1-thread and 4-thread pixels matched. |
| blood-chess | 29 / 29 Blood unit tests; wiki perft (startpos d6 = 119,060,324; Kiwipete d5 = 193,690,690) exact; 19 special-rule EPDs vs Stockfish 19; C++/Rust perft and search (20×d11) node counts identical; 0 divide mismatches; Hash/TT persist+clear; 0 illegal moves in 840 match games at 5+0.05. |
| blood-csv | 33 / 33 Blood unit tests; 1,000 random queries vs DuckDB 2.0.1 at 1 and 4 threads on tables larger than one I/O chunk (rel 1e-6 / abs 1e-9 floats); 114 DuckDB matches over the 12 bench files; joins, HAVING, multi-column GROUP BY, NULL order, LIKE, dates, quoted newlines; Polars streaming and Miller sanity on timed COUNT/SUM/filter. Result hashes live in `blood-csv/bench/correctness.json`. |

The CLI chart is rebuilt from the committed JSON by `python3 scripts/overview_chart.py`. It does not launch hyperfine. blood-http and blood-redis are not on that chart: they are throughput comparisons, not CLI wall-time geomeans, and they do not share a chart with each other either. blood-raytracer is also off that chart: it is a same-algorithm language bake-off, not a rewrite of FFmpeg/jq/grep. blood-chess is off that chart too: perft wall time versus same-algorithm ports is a different metric from CLI geomeans, HTTP req/s, Redis ops/s, and raytracer render time. blood-csv **is** on the CLI chart: it is whole-process wall time versus DuckDB's CSV scan.

### blood-http (separate comparison)

Throughput ratio is `blood median req/s / peer median req/s`. **A value above 1 means Blood served more requests per second.** That is the inverse of the CLI speedup formula above. Headlines are **single core, 64 keep-alive connections** (`oha`). Several two-core cells were limited by the load generator and are not used here; see [blood-http/COMPARISON.md](blood-http/COMPARISON.md).

nginx's JSON, echo, and CPU routes run in **njs**. Only plaintext, static files, and connection-churn are native-nginx comparisons. blood-http is a minimal server: replies omit `Date` and `Server`, which the peers still send. nginx static files use `sendfile`; blood-http reads the file into memory.

| Workload | vs nginx | vs Go | vs Node | vs Rust |
|---|---:|---:|---:|---:|
| plaintext | 1.06× | 1.92× | 1.91× | 1.23× |
| JSON* | 1.56× | 2.02× | 1.92× | 1.24× |
| POST echo* | 1.39× | 1.98× | 2.14× | 1.22× |
| 1 KiB static | 0.97× | 1.91× | 2.40× | 1.53× |
| 64 KiB static | 0.66× | 2.33× | 1.88× | 1.07× |
| CPU loop* | 23.79× | 1.12× | 1.10× | 1.02× |
| churn (keep-alive off) | 0.95× | 1.77× | 2.31× | 1.44× |

\* vs nginx runs in njs, not native nginx.

![blood-http throughput ratio, single core, 64 connections](charts/http-throughput.png)

The HTTP chart is rebuilt from `blood-http/bench/raw/results.json` by `python3 scripts/http_overview_chart.py`. It does not launch `oha` or `wrk`.

### blood-redis (separate comparison)

Throughput ratio is `blood median ops/s / peer median ops/s`. **A value above 1 means Blood served more operations per second.** That is the same shape as blood-http and the inverse of the CLI speedup formula. Headlines are **single core, 48 connections, pipeline 1**, 32-byte values (`memtier_benchmark`). Persistence is off. Redis and Valkey are official default builds (bundled jemalloc). blood-redis is single-threaded; there is no I/O-thread mode to report. A ratio inside **±5%** is a tie. No headline cell was generator-bound. Geometric mean across the eight workloads: **0.94× Redis**, **0.96× Valkey** (v1 was 0.90× / 0.91×).

GET versus Redis is 0.95× (a loss, just outside the band). PING, LPUSH, and mixed are ties. SET, INCR, SADD, and HSET are losses. Versus Valkey, six of eight cells are ties; INCR and SADD are losses. The 1M-key GET cell is 0.94× Redis and is not this table. Packed-hash RSS now beats Redis on 1M×5 and 100k×100 hashes; 10k×1000 (past the listpack threshold) is still ~3× Redis.

| Workload | vs Redis 8.12.2 | vs Valkey 9.2.2 |
|---|---:|---:|
| PING | 0.97× tie | 0.99× tie |
| SET | 0.93× loss | 0.96× tie |
| GET | 0.95× loss | 0.97× tie |
| INCR | 0.93× loss | 0.94× loss |
| LPUSH | 0.95× tie | 0.96× tie |
| SADD | 0.91× loss | 0.93× loss |
| HSET | 0.93× loss | 0.97× tie |
| mixed SET:GET 1:10 | 0.96× tie | 1.00× tie |

![blood-redis throughput ratio, single core, 48 connections](charts/redis-throughput.png)

The Redis chart is rebuilt from `blood-redis/bench/results.json` by `python3 scripts/redis_overview_chart.py`. It does not launch `memtier_benchmark`.

### blood-raytracer (separate comparison)

Speedup is `peer_median / blood_median` render time, I/O excluded, same formula as the CLI tools. **A value above 1 means Blood finished sooner.** Headlines are **1 thread**. The four programs implement the same path tracer (shared `.brt` scenes, same RNG, same BVH, `f64`). Python is a bit-exact reference on a 64×36 image and is not in this table. See [blood-raytracer/COMPARISON.md](blood-raytracer/COMPARISON.md).

| Workload | vs C++ | vs Rust | vs Go |
|---|---:|---:|---:|
| three-spheres 640×360 spp=32 | 0.90× | 0.99× | 1.56× |
| cornell 400×400 spp=32 | 1.01× | 1.07× | 1.79× |
| scatter 640×360 spp=16 | 0.91× | 0.95× | 1.74× |
| studio 640×360 spp=16 | 1.06× | 1.08× | 2.26× |
| four-scene geomean | 0.97× | 1.02× | 1.82× |

![blood-raytracer speedup vs C++, Rust, and Go](charts/raytracer.png)

The raytracer chart is rebuilt from `blood-raytracer/bench/results.json` by `python3 scripts/raytracer_overview_chart.py`. It does not rerun the tracer.

### blood-chess (separate comparison)

Speedup is `peer_median / blood_median` perft wall time, same formula as the CLI tools and blood-raytracer. **A value above 1 means Blood finished sooner.** Headlines are the five same-algorithm perft jobs versus C++ and Rust ports of **this** generator (bulk-count at depth 1). Stockfish 19 is an established-engine reference, not a same-algorithm comparison. NPS and time-to-depth versus Stockfish are different programs. See [blood-chess/COMPARISON.md](blood-chess/COMPARISON.md).

| Workload | vs C++ | vs Rust |
|---|---:|---:|
| startpos d5 (4.87M) | 0.80× | 0.88× |
| startpos d6 (119M) | 0.83× | 0.88× |
| Kiwipete d4 (4.09M) | 0.97× | 0.86× |
| pos3 d6 (11.0M) | 0.98× | 0.89× |
| Kiwipete d5 (194M) | 0.95× | 0.87× |
| five-job geomean | 0.903× | 0.875× |

Startpos d5/d6 vs C++ and every cell vs Rust are losses (≥5% slower). Kiwipete d4, pos3 d6, and Kiwipete d5 vs C++ are ties **on this C++ binary**; C++ perft medians moved vs the previous campaign (geomean was 0.839) while Blood and Rust stayed about level. Timed window is persistent UCI (`go perft` only); magics are embedded. Stockfish 19 is several times faster on the two heavy jobs (0.16× and 0.13×) with a different generator. Search suite (20 positions, depth 11, identical node counts): 0.998× vs C++ (tie; was 0.944× before the ports' eval table was corrected), 0.917× vs Rust (loss).

Match Elo at 5+0.05, 1 thread, Hash 16, `8moves_v3` book is tied to Stockfish's `UCI_Elo` calibration at this time control, not FIDE or CCRL: 51.8% vs 2200 over 200 games (+12 ±49, a toss-up), 71.8% vs 1900, 37.3% vs 2500. Blood lost 0–40 to Weiss 2.0 and 0–40 to full Stockfish 19.

![blood-chess same-algorithm perft vs C++ and Rust](charts/chess.png)

The chess chart is rebuilt from `blood-chess/bench/results.json` by `python3 scripts/chess_overview_chart.py`. It does not rerun perft.

### Footnotes on methodology

1. **Speedup definition is not the same everywhere.** CLI tools, blood-raytracer, and blood-chess perft use `baseline / Blood` (or `peer / Blood`) wall time (>1 = Blood faster). blood-http uses `blood / peer` requests per second and blood-redis uses `blood / peer` operations per second (>1 = Blood faster). Do not read the HTTP, Redis, raytracer, or chess tables as if they were a geomean of the CLI chart.
2. **What goes into a CLI mean is not uniform:** ffmpeg drops probes and the non-comparable 5.1 mix, grep drops dense and single-file `-l`, jq averages all 12 queries in the tier (two heavy inputs are much smaller than 65 MiB), csv averages the listed queries in each size tier against DuckDB CSV scan (light is startup-heavy; Miller/Polars are in the project COMPARISON, not this table).
3. **Startup is cheap in Blood** because these binaries link libc and a small runtime. FFmpeg loads a large codec set before it prints a version string; that 37 ms gap is most of the light-tier ffmpeg story. blood-http's published `startup.json` times are dominated by a 20 ms `wait_port` poll and are not used as headlines.
4. **Wall times include process start** for the CLI tools. Light CLI tiers are launch-cost measurements. Heavy tiers are the throughput comparison. blood-chess perft and search time only `go` on a persistent UCI session; startup is a separate table.
5. **Memory models differ.** blood-ffmpeg and blood-jq read the whole input into owned Blood values. blood-grep streams 1 MiB chunks and stays at a few MiB RSS. blood-http's nginx RSS sums master and worker `VmRSS` and double-counts shared pages. Peak RSS is in each COMPARISON; it is not collapsed into the speedup chart.
6. **Fair flags for grep.** Timed ripgrep is `rg --no-config --no-unicode -uuu -N --no-heading --color never` under `LC_ALL=C`, so case-folding and the file set match GNU grep. Default rg with Unicode and gitignore is a different program.
7. **`channel_mix_51_stereo`** in blood-ffmpeg copies channels; FFmpeg downmixes. It is excluded from the ffmpeg geomeans and op counts, remains in the per-operation tables as not comparable, and is excluded from win/loss lists.
8. **HTTP peers do more work per request** than blood-http (Date/Server headers, a fuller stack, nginx `sendfile` on static). Generator-limited two-core cells are lower bounds on server capacity, not upper bounds.
9. **Redis and Valkey do more work per command** than blood-redis even with persistence off (expiry metadata, a much larger command table, eviction bookkeeping). blood-redis is a RESP2 subset on `127.0.0.1`. The 1M-key GET (0.94× Redis) is a hits cell on a populated store; it is not the 100k GET headline. Packed hashes beat Redis RSS; converted 1000-field hashes do not.
10. **blood-raytracer is a same-algorithm bake-off.** C++, Rust, and Go ports share the scene files, RNG, BVH, `f64`, and bounce limits. A 10% C++ lead on three-spheres is a compiler/codegen gap, not extra features. Go's 1.56–2.26× is the same work, bit-exact pixels. Python is omitted from the headlines. Peak RSS is child `VmHWM`; `wait4` `ru_maxrss` after fork from Python is the parent high-water mark and is not used.
11. **blood-chess is a same-algorithm perft bake-off plus an established-engine reference.** C++ and Rust ports share embedded magics, bulk-count, eval, and the search kernel. Timed perft/search is persistent UCI (`go` only); startup is separate. Stockfish 19 `go perft` is a different generator; NPS and depth versus Stockfish are not like-for-like. Match Elo uses Stockfish `UCI_Elo` at 5+0.05, not FIDE or CCRL. Peak RSS is child (and Blood search-fork) `VmHWM`.
12. **blood-csv is a CSV scan, not DuckDB.** Timed jobs all read the same RFC 4180 file so parse is in the number for everyone. DuckDB's usual path is its own storage or Parquet; a `CREATE TABLE` then COUNT row is labelled not equivalent. Explicit types for every engine. Peak RSS is child `VmHWM`. 1-thread and all-cores tables are never mixed. ±5% is a tie.
13. Absolute times will move on another machine. The ratios above are the published campaigns in this repo.

## What I learned so far

1. **Startup is Blood’s most reliable win on CLI tools.** blood-ffmpeg prints `-version` in 0.51 ms versus FFmpeg’s 36.82 ms; blood-jq’s `-n null` is 0.47 ms versus jq’s 1.71 ms; blood-grep’s empty scan is 0.76 ms versus 0.85 ms for GNU grep and 1.43 ms for ripgrep. That is a real advantage on tiny jobs and on one-process-per-file batches. It is not a codec, parser, or search win. blood-http’s published startup file is not in this list: a 20 ms poll interval ate the measurement.
2. **Once the working set leaves that regime, the originals pull away.** Heavy-tier no-probe ffmpeg is 0.72×. jq is 0.21–0.23× from a few megabytes up. grep/rg selective geomeans sit at 0.14–0.46× on medium, heavy, and the Linux subset. The crossovers are visible in each project’s scaling chart: jq between 10 KB and 100 KB, grep against GNU grep between 16 KiB and 256 KiB.
3. **I/O shape dominates memory.** Whole-file pipelines (ffmpeg, jq) grow with the input — 1,213 MiB (about 1.2 GiB) RSS to copy a 30-minute WAV, 4,700 MiB (about 4.6 GiB) to identity-print 65.6 MiB of JSON. Streaming grep stays around 3.3 MiB on a 768 MiB file, next to GNU grep’s 2.0 MiB. Blood can do either; the first version of a toolkit tends to pick the simple one.
4. **Ownership is visible in the numbers.** jq clones to satisfy Blood’s ownership rules and materializes heap strings, vecs, and maps. That is the heavy RSS and a chunk of the evaluator cost. grep never builds a document tree, and the RSS story changes.
5. **Correctness on a bounded subset can be excellent.** Bit-exact WAV/FLAC/PNG/Y4M copies, 200/200 jq cases, 477/477 grep cases, 6/6 HTTP bodies, 46/46 Blood redis unit tests plus a differential pass against Redis 8.12.2 (1200 random sequences, encoding-conversion boundaries), 33/33 csv unit tests plus 1,000 random queries vs DuckDB, and bit-exact path-tracer pixels across Blood, C++, Rust, Go, and Python. The failures that remain are algorithm gaps (linear resample vs libswresample, Pike VM vs a DFA, no LPC in FLAC, no `sendfile`, no Redis persistence or RESP3), not an inability to write the program.
6. **Parallelism is not free.** On sub-2 ms ffmpeg jobs, `parallel -j4` was slower than sequential blood-ffmpeg. grep’s 4-thread recursive pool helps, and still does not match ripgrep’s walker. Tiny work plus process or pool overhead is easy to misread as a language result.
7. **A minimal HTTP server is not the same work as nginx.** blood-http omits `Date` and `Server`, reads static files into memory, and implements a handful of routes. nginx JSON/echo/CPU in this campaign run in njs, so those wins are not native-C nginx. On the native routes, one-core plaintext is a small lead (1.06×) and static/churn are losses (0.66–0.97×). The interesting remaining work on that side is `sendfile`, real headers, and not saturating the load generator.
8. **Heavy scalar floating point is a different profile from parsers.** blood-raytracer's four-scene geomean is 0.97× vs C++ and 1.02× vs Rust, with 99% parallel efficiency at 4 threads. That is next to g++ `-O3` and `cargo --release` on one kernel, not a claim about codecs or grep. Go is 1.82× on the same bit-exact path after removing measured copies in the hit loop. The remaining work on that side is SIMD and a better BVH.
9. **A from-scratch Redis subset still loses the pipeline-1 geomean, but packed hashes fixed the v1 memory hole.** v2 is 0.94× Redis / 0.96× Valkey at pipeline 1 (v1: 0.90× / 0.91×). GET is 0.95× Redis, just outside the tie band. HSET is 0.93× (v1: 0.78×) and 12 MiB RSS versus Redis 18 MiB (v1: 125 vs 19). Pipeline 16 geomean is 0.99× Redis; PING is a win (1.21×) and is not the ranking. 1M strings are 80 MiB versus Redis 86. Packed 5- and 100-field hashes beat Redis RSS; 1000-field tables are still ~3×. Equal-op LPUSH is still 41 vs 25 MiB. None of the headline cells were generator-bound. That is a measurement of this experiment, not a claim that Blood is a faster Redis.
10. **The interesting remaining work is the unglamorous inner loop:** SIMD, a streaming JSON/NDJSON reader, LPC, a regex prefilter or DFA, layout-aware mixers, zero-copy static files. Blood already expresses the architecture. The originals spent years on those loops.
11. **A from-scratch UCI engine is slower than C++ and Rust ports of the same generator, and is not in Stockfish's class.** The five-job perft geomean is 0.903× vs C++ and 0.875× vs Rust (persistent UCI, embedded magics). The C++ geomean was 0.839 on the previous campaign; C++ perft medians moved while Blood and Rust stayed about level, so those three C++ ties depend on this build. At 5+0.05 Blood scored 51.8% vs Stockfish `UCI_Elo` 2200 over 200 games (+12 ±49, a toss-up) and lost 0–40 to full Stockfish 19 and 0–40 to Weiss 2.0. That is this experiment at this time control, not a FIDE rating and not a claim that Blood is a faster chess engine.
12. **A from-scratch CSV scan can beat DuckDB on COUNT of a cold process and still lose the heavy geomean.** 10M COUNT is 1.59× vs DuckDB 2.0.1 CSV scan; the 8-query heavy geomean is 0.66×. GROUP BY and full sort are the holes. Polars `scan_csv` on 10M is faster still (heavy geomean 0.35×). This is not DuckDB-on-Parquet and not a replacement.

## How to build

Install Blood and put it on `PATH`:

```sh
curl -fsSL https://blood-lang.org/install.sh | sh
export PATH="$HOME/.blood/bin:$PATH"
blood --version
```

Each project pins a toolchain in `package.blood` (`0.0.25` for ffmpeg and jq, `0.0.26` for grep, http, and raytracer, `0.0.28` for chess and csv, `0.0.30` for redis). A newer `blood` on PATH will refuse an older pin. Download the pinned compilers from that newer Blood, then select them per command:

```sh
blood toolchain install 0.0.25
blood toolchain install 0.0.26
blood toolchain install 0.0.28
blood toolchain install 0.0.30
```

The installer also accepts an exact version: `sh install.sh --version 0.0.25`. `BLOOD_TOOLCHAIN=X.Y.Z` then uses that toolchain from `~/.blood/toolchains/`.

Build from inside the project directory. These are separate packages. `blood build` without `--dev` is a release build; `--release` is spelled out here to match the published binaries.

```sh
# blood-ffmpeg (Blood 0.0.25; `blood build` defaults to release)
cd blood-ffmpeg
mkdir -p bin
BLOOD_TOOLCHAIN=0.0.25 blood build --release bffmpeg.main -o bin/bffmpeg
BLOOD_TOOLCHAIN=0.0.25 blood build --release bffprobe.main -o bin/bffprobe

# blood-jq (Blood 0.0.25)
cd ../blood-jq
BLOOD_TOOLCHAIN=0.0.25 blood build --release -o blood-jq
BLOOD_TOOLCHAIN=0.0.25 blood test

# blood-grep (Blood 0.0.26)
cd ../blood-grep
BLOOD_TOOLCHAIN=0.0.26 blood build --release -o blood-grep
BLOOD_TOOLCHAIN=0.0.26 blood test

# blood-http (Blood 0.0.26)
cd ../blood-http
BLOOD_TOOLCHAIN=0.0.26 blood build --release blood_http.main -o ./blood-http
BLOOD_TOOLCHAIN=0.0.26 blood test
python3 tests/run.py

# blood-redis (Blood 0.0.30)
cd ../blood-redis
BLOOD_TOOLCHAIN=0.0.30 blood build --release blood_redis.main -o ./blood-redis
BLOOD_TOOLCHAIN=0.0.30 blood test
python3 tests/run.py

# blood-raytracer (Blood 0.0.26)
cd ../blood-raytracer
BLOOD_TOOLCHAIN=0.0.26 blood build --release -o blood-raytracer
BLOOD_TOOLCHAIN=0.0.26 blood test
python3 scripts/check_match.py --quick

# blood-chess (Blood 0.0.28)
cd ../blood-chess
BLOOD_TOOLCHAIN=0.0.28 BLOOD_CPU=native blood build --release -o blood-chess
BLOOD_TOOLCHAIN=0.0.28 BLOOD_CPU=native blood test
python3 tests/correctness.py

# blood-csv (Blood 0.0.28)
cd ../blood-csv
BLOOD_TOOLCHAIN=0.0.28 BLOOD_CPU=native blood build --release -o blood-csv
BLOOD_TOOLCHAIN=0.0.28 blood test
python3 tests/diff_duckdb.py 1000
```

Smoke commands, fixture generation, and full benchmark campaigns live in each project README. Benchmarks need extra tools (hyperfine, GNU `time`, the original binary, or for HTTP: nginx/njs, Go, Node, Rust, `oha`, `wrk`, `taskset`; for Redis: Redis, Valkey, `memtier_benchmark`, `taskset`; for chess: Stockfish 19, Weiss, fastchess, `taskset`) and write large generated corpora that are gitignored.

To regenerate only the overview charts from the committed JSON:

```sh
python3 scripts/overview_chart.py
python3 scripts/http_overview_chart.py
python3 scripts/redis_overview_chart.py
python3 scripts/raytracer_overview_chart.py
python3 scripts/chess_overview_chart.py
```

## How the repo is organized

```
blood-experiments/
  README.md                      this page
  LICENSE                        MIT, Copyright 2026 Matthew Eucaristo
  AGENTS.md                      notes for adding the next experiment
  charts/overview.png            CLI wall-time chart, from committed JSON
  charts/http-throughput.png     blood-http throughput ratios, separate chart
  charts/redis-throughput.png    blood-redis throughput ratios, separate chart
  charts/raytracer.png           blood-raytracer peer wall-time, separate chart
  charts/chess.png               blood-chess same-algorithm perft, separate chart
  scripts/overview_chart.py
  scripts/http_overview_chart.py
  scripts/redis_overview_chart.py
  scripts/raytracer_overview_chart.py
  scripts/chess_overview_chart.py
  blood-ffmpeg/                  Blood 0.0.25 package
  blood-jq/                      Blood 0.0.25 package
  blood-grep/                    Blood 0.0.26 package
  blood-http/                    Blood 0.0.26 package
  blood-redis/                   Blood 0.0.30 package
  blood-raytracer/               Blood 0.0.26 package
  blood-chess/                   Blood 0.0.28 package
  blood-csv/                     Blood 0.0.28 package
```

Every experiment follows the same shape:

- `package.blood` and `*.blood` sources at the package root
- `README.md` — what it is, how to build, headline results
- `COMPARISON.md` — full tables, methodology, charts
- committed bench JSON — published measurements
- `bench/charts/` — per-project figures
- its own `.gitignore` for binaries, `.blood/`, and generated corpora

A new experiment is another `blood-<name>/` folder in this list and a row in the tables above. CLI wall-time tools also get a series in `scripts/overview_chart.py`. HTTP throughput stays on `scripts/http_overview_chart.py`. Redis-compatible ops/s stays on `scripts/redis_overview_chart.py`. Same-algorithm language bake-offs (blood-raytracer) stay on `scripts/raytracer_overview_chart.py`. Same-algorithm chess perft (blood-chess) stays on `scripts/chess_overview_chart.py`. Do not mix those metrics on one chart. Do not add a root Blood package; root-level ignore rules must not match a project directory name (`blood-jq`, `blood-grep`, `blood-http`, `blood-redis`, `blood-raytracer`, `blood-chess`, `blood-csv`, …).

## License

MIT. See [LICENSE](LICENSE). Copyright 2026 Matthew Eucaristo.

The original tools these experiments are measured against have their own licenses. Nothing here redistributes FFmpeg, jq, GNU grep, ripgrep, nginx, Go, Node.js, Rust, Redis, Valkey, Stockfish, Weiss, DuckDB, Polars, or Miller.
