# blood-redis comparison

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares experimental `blood-redis` with Redis 8.12.2 and Valkey 9.2.2. The goal is equivalent work on localhost with persistence off, not a claim that any of these servers is production-ready. **Headline tables are single-core.** blood-redis is single-threaded; Redis and Valkey ran with `--io-threads 1`. There is no multithreaded blood-redis mode, so there is no I/O-thread comparison.

Every throughput, latency, CPU, and RSS figure below is taken from `bench/results.json`. Nothing was rerun for this write-up except the 1M-key GET cell, which was remeasured with a populated keyspace after the first pass flushed before GET (those earlier numbers were misses). The patched cell is the one in the JSON.

Throughput ratio is `blood median ops/s / peer median ops/s`. **A value above 1 means Blood served more operations per second.**

## What was measured

Machine: 4 Intel Xeon cores, one thread per core, Linux. Every server was pinned to core 0 with `taskset`. `memtier_benchmark` 2.1.4 was pinned to cores 1-3 (three threads).

Servers:

- blood-redis, Blood 0.0.26 release build (727456 bytes)
- Redis 8.12.2, official source, `MALLOC=libc`, `BUILD_TLS=no`, `--save "" --appendonly no --io-threads 1 --protected-mode no --bind 127.0.0.1`
- Valkey 9.2.2, official source, same persistence and I/O-thread flags

Workload generator: `memtier_benchmark` `--protocol redis`. Percentiles are memtier's HDR p50 / p99 / p99.9. Throughput is memtier `ALL STATS.Totals.Ops/sec`.

Headline settings, chosen as **representative**, not best-case:

| knob | value |
|---|---|
| server cores | 1 (core 0) |
| connections | 48 (3 threads × 16 clients) |
| pipeline | 1 |
| keyspace | 100,000 random keys (`k:1` .. `k:100000`) |
| value size | 32 bytes |
| persistence | off |
| warmup | 2 s, discarded |
| sample | 6 s |
| repeats | 3; tables report the median |
| `ops_stdev` | population standard deviation of those 3 samples |

GET and mixed SET:GET 1:10 preload the keyspace so GET hits. SET / INCR / LPUSH / SADD / HSET / PING do not depend on hits. LPUSH/SADD/HSET use the same 100k keyspace, so they are not the single-list / single-set best case.

Also measured, and **not** used as the summary-card ranking: a concurrency sweep on GET, a pipeline-depth sweep on GET, a SET value-size sweep, a 1M-key random GET after a 1M SET fill (hits), RSS with 1M 32-byte string keys on a fresh process, and a 60 s mixed SET:GET 1:1 soak.

RSS is the server child's `/proc/<pid>/status` `VmRSS` and `VmHWM`. It is not the Python harness `ru_maxrss`. Redis and Valkey are one process with I/O threads disabled, so there is no master/worker sum.

A cell is flagged **generator-bound** when memtier CPU is at least 270% of a 300% budget (three load cores). Those throughputs are lower bounds on server capacity. **None of the published cells were generator-bound.** Peak load-generator CPU on the headline table was 130%.

Startup until the port accepted is not a headline. The wait loop sleeps 5 ms; that is still a poll, and the Blood-http campaign taught us not to rank process start that way.

The campaign wall time was 37.2 minutes, plus a 3.4-minute remesure of the 1M-key GET cell.

## Methodology notes carried from earlier experiments

1. Baselines are current official stable releases (Redis 8.12.2, Valkey 9.2.2), not distro packages.
2. No compile-time comparison. Redis and Valkey are C; blood-redis is Blood. Binary size is reported as a fact, not a ranking of compilers.
3. Same-key `SET` with a deep pipeline is faster for every server and is not the summary card. Pipeline 64 on GET reached about 1.60M ops/s for blood and Redis; that cell is in the pipeline table, not the ranking.
4. Causes in the write-up are limited to what this campaign measured (ops/s, latency, CPU, RSS, generator CPU). Ownership copies in Blood and Redis dict implementation details are named only where they show up in a number, or as an architecture gap.
5. Win / tie / loss: a throughput **tie** when the median gap is no larger than the larger of the two `ops_stdev` values. A **win** or **loss** when the gap exceeds that spread.

## Throughput at 48 connections (headline: 1 core)

Median ops/s:

| workload | blood | redis | valkey | blood/redis | blood/valkey | vs redis | vs valkey | generator-bound |
|---|---:|---:|---:|---:|---:|---|---|---|
| PING | 172127 | 172554 | 171610 | 1.00× | 1.00× | tie | tie | no |
| SET | 147283 | 181958 | 155012 | 0.81× | 0.95× | loss | tie | no |
| GET | 156981 | 160368 | 158562 | 0.98× | 0.99× | tie | tie | no |
| INCR | 147412 | 157223 | 159060 | 0.94× | 0.93× | tie | tie | no |
| LPUSH | 136914 | 139930 | 141956 | 0.98× | 0.96× | tie | tie | no |
| SADD | 148764 | 155606 | 133290 | 0.96× | 1.12× | tie | win | no |
| HSET | 123098 | 164499 | 181437 | 0.75× | 0.68× | loss | loss | no |
| mixed SET:GET 1:10 | 155832 | 157767 | 191831 | 0.99× | 0.81× | tie | loss | no |

GET samples for blood were 190951, 137687, 156981 (`ops_stdev` 22018). Redis GET was 160368 (`ops_stdev` 19228). The 3387 ops/s gap is smaller than that spread, so GET versus Redis is a tie. SET versus Redis is a loss: 147283 vs 181958, gap 34675, `ops_stdev` 16174 / 13126. HSET versus Redis is a loss with tight blood samples (122497, 123533, 123098).

![Headline throughput](bench/charts/throughput-headline.png)

## Latency at 48 connections

Median milliseconds:

| workload | blood p50 / p99 / p99.9 | redis p50 / p99 / p99.9 | valkey p50 / p99 / p99.9 |
|---|---|---|---|
| PING | 0.263 / 0.535 / 1.055 | 0.263 / 0.567 / 1.223 | 0.271 / 0.535 / 1.191 |
| SET | 0.311 / 0.623 / 0.775 | 0.295 / 0.591 / 1.215 | 0.295 / 0.591 / 1.127 |
| GET | 0.295 / 0.591 / 0.719 | 0.287 / 0.583 / 1.255 | 0.287 / 0.575 / 1.127 |
| INCR | 0.319 / 0.639 / 0.815 | 0.287 / 0.583 / 1.199 | 0.287 / 0.575 / 1.223 |
| LPUSH | 0.335 / 0.679 / 0.855 | 0.327 / 0.655 / 1.215 | 0.327 / 0.663 / 1.231 |
| SADD | 0.367 / 0.727 / 0.863 | 0.295 / 0.591 / 1.175 | 0.295 / 0.591 / 1.247 |
| HSET | 0.383 / 0.751 / 0.903 | 0.311 / 0.775 / 1.487 | 0.303 / 0.607 / 1.223 |
| mixed SET:GET 1:10 | 0.295 / 0.599 / 0.695 | 0.287 / 0.583 / 1.215 | 0.287 / 0.583 / 1.071 |

p50 and p99 sit within about 0.15 ms of each other on every headline cell. blood-redis p99.9 is lower than Redis on GET (0.719 vs 1.255 ms) and on mixed (0.695 vs 1.215 ms). That is a measured tail, not a claimed cause.

![Headline latency](bench/charts/latency-headline.png)

## Concurrency, pipeline, value size, 1M keys

GET, pipeline 1, 100k keys, median ops/s:

| connections | blood | redis | valkey |
|---:|---:|---:|---:|
| 1 | 45538 | 42648 | 42588 |
| 10 | 149305 | 154300 | 162505 |
| 48 | 154156 | 161287 | 161747 |
| 99 | 155463 | 163791 | 164073 |
| 198 | 145451 | 154613 | 162159 |

![GET vs connections](bench/charts/concurrency-get.png)

GET, 48 connections, 100k keys, median ops/s:

| pipeline | blood | redis | valkey |
|---:|---:|---:|---:|
| 1 | 158041 | 135239 | 162173 |
| 8 | 774176 | 919992 | 783225 |
| 16 | 1121825 | 1227315 | 1118238 |
| 32 | 1562473 | 1535361 | 1349231 |
| 64 | 1595966 | 1597492 | 1305041 |

Pipeline 64 is the best-case GET cell for blood and Redis, both about 1.60M ops/s. It is **not** the summary-card ranking. Valkey dropped to 1.31M at depth 64.

![GET vs pipeline depth](bench/charts/pipeline-get.png)

SET, 48 connections, pipeline 1, 100k keys, median ops/s:

| value bytes | blood | redis | valkey |
|---:|---:|---:|---:|
| 8 | 150070 | 190859 | 167072 |
| 64 | 146366 | 152772 | 132197 |
| 256 | 141783 | 144778 | 177726 |
| 1024 | 138468 | 145238 | 171493 |
| 4096 | 102125 | 124963 | 123159 |

Valkey’s 64-byte cell (132197) sits below its 8-byte and 256-byte neighbours. The three samples for that cell are in `bench/results.json`; this write-up does not invent a cause.

![SET vs value size](bench/charts/valuesize-set.png)

Random GET after filling 1M 32-byte keys (hits), 48 connections, pipeline 1:

| | blood | redis | valkey |
|---|---:|---:|---:|
| ops/s | 129580 | 155589 | 158394 |
| blood / peer | — | 0.83× | 0.82× |
| p99 ms | 0.615 | 0.591 | 0.583 |
| RSS MiB | 159.0 | 103.1 | 86.9 |

This is a **loss** versus Redis: gap 26009, `ops_stdev` 10958 / 4385. Versus Valkey the gap is 28814 against `ops_stdev` 10958 / 23200, also a loss under the same rule. 100k-key GET was a tie; 1M-key GET is not.

![GET 100k vs 1M keys](bench/charts/keyspace-get.png)

## CPU, memory, size

Server CPU at headline settings was about 85% of one core on every workload and every server (Valkey’s 1M GET cell was 99.6%). The three servers were saturating the pinned core. HSET at the same ~85% CPU did 123098 ops/s on blood and 164499 on Redis: fewer operations at the same CPU is more time per command, which is what this campaign measured.

![Server CPU](bench/charts/cpu-headline.png)

RSS during the headline cells, child’s `VmRSS`:

| workload | blood MiB | redis MiB | valkey MiB |
|---|---:|---:|---:|
| PING | 2.9 | 7.8 | 7.9 |
| SET | 19.0 | 17.3 | 15.4 |
| GET | 19.1 | 17.4 | 15.5 |
| INCR | 22.3 | 17.6 | 16.9 |
| LPUSH | 215.0 | 91.1 | 88.9 |
| SADD | 154.9 | 119.6 | 117.1 |
| HSET | 167.1 | 117.1 | 117.1 |
| mixed SET:GET 1:10 | 154.4 | 117.1 | 117.1 |

PING is an empty store. SET/GET/INCR sit around 15–22 MiB for 100k 32-byte strings. LPUSH at 100k keys used 215 MiB on blood-redis versus 91 MiB on Redis. That RSS difference is measured; this write-up does not name a list encoding as the cause of a throughput gap, because LPUSH throughput was a tie.

![RSS](bench/charts/memory-headline.png)

Load-generator CPU stayed between 97% and 130% of a 300% budget on the headline table. No cell crossed the 270% flag.

![Load-generator CPU](bench/charts/load-cpu.png)

RSS on a **fresh process** after filling 1M 32-byte string keys, then GET:

| server | RSS MiB | RSS / key |
|---|---:|---:|
| blood | 159.0 | 167 B |
| redis | 103.1 | 108 B |
| valkey | 86.9 | 91 B |

`RSS / key` includes process overhead, so it is not a pure per-entry size. It is still comparable across the three fresh processes. A FLUSHALL-then-delta measurement is **not** comparable here: Redis and Valkey did not return the heap to the OS after `FLUSHALL`, so their delta was near zero. That delta is not in the chart.

![RSS after 1M keys](bench/charts/memory-per-key.png)

Binary size, as a fact:

| server | bytes |
|---:|---:|
| blood-redis | 727456 |
| redis-server 8.12.2 | 13687712 |
| valkey-server 9.2.2 | 13637920 |

Redis and Valkey are full servers. blood-redis is a subset. This is not a compiler comparison.

![Binary size](bench/charts/binary-size.png)

## Soak

60 s of mixed SET:GET 1:1 at 48 connections. RSS sampled once a second from the child's `VmRSS`.

| server | start KiB | end KiB | delta KiB |
|---|---:|---:|---:|
| blood | 212764 | 212764 | 0 |
| redis | 416928 | 416928 | 0 |
| valkey | 120540 | 120540 | 0 |

No RSS growth over the minute on any server. Absolute levels are **not** a ranking: the published soak ran on the same process after the 1M-key fill, and `FLUSHALL` did not shrink Redis/Valkey RSS. The harness now issues `FLUSHALL` before a soak; that change is not retroactive. The leak signal is the delta, which was zero.

![Soak RSS](bench/charts/soak-rss.png)

## Correctness

The Blood unit suite has 32 tests. `tests/run.py` has 13 socket tests, including a differential pass against Redis 8.12.2 on replies and error cases, 400 randomized command sequences, and malformed / oversized input. memtier cells in this campaign completed with 0 errors.

Gaps versus Redis: no persistence, no sorted sets, no RESP3, no `SCAN`/`KEYS`, no `MULTI`, database 0 only. `HELLO` replies advertise `version 0.1.0` rather than a Redis version string, so HELLO is not in the differential table.

## Wins and losses

On the eight headline cells versus Redis: **0 wins, 6 ties, 2 losses**. The losses are SET (0.81×) and HSET (0.75×). GET (0.98×), mixed (0.99×), PING, INCR, LPUSH, and SADD are ties under the spread rule.

Versus Valkey: **1 win, 5 ties, 2 losses**. The win is SADD (1.12×). The losses are HSET (0.68×) and mixed (0.81×).

The representative GET cell is a tie against both peers. The 1M-key GET is a loss against both (0.83× Redis, 0.82× Valkey). Pipeline 64 GET is a tie against Redis at about 1.60M ops/s; that is the best case, not the ranking.

blood-redis used more RSS on lists and hashes at 100k keys, and 159 MiB versus Redis 103 MiB with 1M 32-byte strings. All three servers sat near one core of CPU. None of the cells were generator-bound. There is no I/O-thread result to report.

## Raw files

- `bench/results.json`: published campaign (also copied under `bench/raw/`)
- `bench/charts/`: figures embedded above

## Reproduce

```sh
./scripts/build.sh
python3 tests/run.py
python3 bench/run.py
python3 bench/charts.py
```
