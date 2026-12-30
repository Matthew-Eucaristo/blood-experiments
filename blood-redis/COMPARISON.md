# blood-redis comparison

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares experimental `blood-redis` with Redis 8.12.2 and Valkey 9.2.2. The goal is equivalent work on localhost with persistence off. **Headline tables are single-core.** blood-redis is single-threaded. Redis and Valkey ran with their default I/O-thread setting (one). There is no multithreaded blood-redis mode.

Every figure below is taken from `bench/results.json`.

Throughput ratio is `blood median ops/s / peer median ops/s`. **A value above 1 means Blood served more operations per second.**

## What was measured

Machine: 4 Intel Xeon cores, one thread per core, Linux. The server is pinned to core 0. `memtier_benchmark` 2.1.4 is pinned to cores 1-3. The Python harness is pinned to core 3 so it does not sit on the server core.

Servers:

- blood-redis, Blood 0.0.26 release build (727456 bytes)
- Redis 8.12.2, official source, default allocator **jemalloc 5.3.0**, `--save "" --appendonly no --bind 127.0.0.1`
- Valkey 9.2.2, official source, default jemalloc, same persistence flags

Headline settings, chosen as **representative**, not best-case:

| knob | value |
|---|---|
| server cores | 1 (core 0) |
| connections | 48 (3 threads × 16 clients) |
| pipeline | 1 (a matching table uses 16) |
| keyspace | 100,000 random keys for strings; 256 keys for LPUSH/SADD |
| value size | 32 bytes |
| persistence | off |
| allocator (Redis/Valkey) | bundled jemalloc |
| warmup | 2 s, discarded |
| sample | 6 s × 5; tables report the median |
| range | min–max of those 5 samples |
| process | fresh server per cell; servers interleaved per workload |

GET and mixed SET:GET 1:10 preload the keyspace so GET hits. SET / INCR / HSET overwrite a 100k keyspace. LPUSH and SADD use a **fixed request count** (400k ops at pipeline 1, 3M at pipeline 16) on 256 keys, with `FLUSHALL` between samples, so each server stores the same number of list entries / set members.

Throughput is the mean of memtier's per-second `Time-Serie` counts after dropping the drain second. memtier's `Totals Ops/sec` is not used: that figure divides by a rounded duration that is sometimes `test_time + 1` second and then reads ~14% low. Percentiles are memtier HDR p50 / p99 / p99.9. Mean latency is memtier `Average Latency` (or accumulated latency / count when Totals reports 0).

Little's law uses the **mean**, not p50: `ops/s × mean_s ≈ connections × pipeline`. Headline pipeline-1 occupancy is 0.98–1.00. Pipeline-16 occupancy is 0.97–1.00.

A ratio inside **±5%** is a **tie**. If `(max − min) / median` on either side exceeds 5%, the cell is marked noisy and is not a clean win/loss. Six cells in this campaign are noisy: Valkey GET and INCR at pipeline 1; Blood SET, Blood LPUSH, and Redis LPUSH at pipeline 16; Blood GET at pipeline 32. RSS is the child's `VmRSS` / `VmHWM`.

A cell is **generator-bound** when memtier CPU is at least 270% of a 300% budget. None of the cells were.

## Ceiling: server or client?

At pipeline 1, GET is about 157k–167k ops/s on all three servers, with ~83% of the pinned core and ~5.0–5.3 µs of CPU per op. Little's occupancy is 1.00. Load-generator CPU is about 120% of 300%. That is **one-core server time**, not a saturated memtier.

A 1-connection GET is 46624 ops/s on blood-redis and 43747 on Redis (server CPU ~47–50%). A 1-thread memtier GET at 48 connections on Redis was 142k ops/s (84% of one load core). Three threads reached 163k. `redis-benchmark` GET `-c 48 -P 1` was 129k ops/s. So the ~160k pipeline-1 figure moves with the client; it is not a hard loopback cap. It is still close to one core of server work.

At pipeline 16, GET is 1.24–1.36M ops/s and CPU per op falls to ~610–670 ns. At pipeline 64, GET is 1.82–2.14M ops/s and ~390–460 ns/op, still ~83% of one core, occupancy 0.99. Pipeline depth amortizes per-command overhead. Load CPU stays around 100% of 300%. The 2M ops/s region is still server-side on this machine, with cheaper ops, not a 1.6M client wall.

## Throughput at 48 connections (headline: pipeline 1)

Median ops/s, min–max in `bench/results.json`:

| workload | blood | redis | valkey | vs redis | vs valkey |
|---|---:|---:|---:|---|---|
| PING | 171933 | 177109 | 174052 | 0.97× tie | 0.99× tie |
| SET | 144433 | 162801 | 159472 | 0.89× loss | 0.91× loss |
| GET | 156494 | 166642 | 163368 | 0.94× loss | 0.96× noisy |
| INCR | 140753 | 167056 | 164688 | 0.84× loss | 0.85× noisy |
| LPUSH | 152871 | 162019 | 160050 | 0.94× loss | 0.96× tie |
| SADD | 155518 | 171005 | 165542 | 0.91× loss | 0.94× loss |
| HSET | 121345 | 155464 | 155373 | 0.78× loss | 0.78× loss |
| mixed 1:10 | 150869 | 162371 | 162348 | 0.93× loss | 0.93× loss |

Blood GET samples 153040–158939 (3.8%). Redis GET 162968–167811 (2.9%). Valkey GET 156401–165842 (5.8%), which is why that vs-valkey cell is noisy. Geometric mean of the eight ratios: **0.90× Redis**, **0.91× Valkey**.

![Headline throughput](bench/charts/throughput-headline.png)

![Throughput ratio](bench/charts/throughput-ratio.png)

## Throughput at pipeline 16

Same 48 connections and workloads. Server CPU per op is in the right-hand columns (nanoseconds).

| workload | blood | redis | valkey | vs redis | vs valkey | blood ns/op | redis ns/op |
|---|---:|---:|---:|---|---|---:|---:|
| PING | 2085245 | 1794112 | 1606181 | 1.16× win | 1.30× win | 399 | 464 |
| SET | 1057208 | 1158008 | 1036221 | 0.91× noisy | 1.02× noisy | 788 | 719 |
| GET | 1312955 | 1358480 | 1241099 | 0.97× tie | 1.06× win | 634 | 613 |
| INCR | 952480 | 1297296 | 1256259 | 0.73× loss | 0.76× loss | 874 | 641 |
| LPUSH | 994883 | 1053336 | 1004712 | 0.94× noisy | 0.99× noisy | 753 | 839 |
| SADD | 1002568 | 1326184 | 1232688 | 0.76× loss | 0.81× loss | 919 | 532 |
| HSET | 527912 | 1130091 | 1031331 | 0.47× loss | 0.51× loss | 1578 | 737 |
| mixed 1:10 | 1272157 | 1310763 | 1201085 | 0.97× tie | 1.06× win | 655 | 635 |

Geometric mean: **0.84× Redis**, **0.91× Valkey**. HSET is the outlier: 527912 vs 1130091, with 1578 ns/op vs 737.

![Pipeline 16 throughput](bench/charts/throughput-pipeline16.png)

## Latency at pipeline 1

Mean / p50 / p99, milliseconds:

| workload | blood | redis | valkey |
|---|---|---|---|
| PING | 0.279 / 0.271 / 0.543 | 0.271 / 0.263 / 0.527 | 0.275 / 0.271 / 0.535 |
| SET | 0.331 / 0.327 / 0.647 | 0.294 / 0.287 / 0.567 | 0.300 / 0.295 / 0.583 |
| GET | 0.306 / 0.295 / 0.591 | 0.287 / 0.279 / 0.559 | 0.293 / 0.279 / 0.567 |
| INCR | 0.341 / 0.335 / 0.663 | 0.287 / 0.279 / 0.551 | 0.291 / 0.279 / 0.567 |
| LPUSH | 0.309 / 0.311 / 0.607 | 0.295 / 0.287 / 0.575 | 0.299 / 0.287 / 0.583 |
| SADD | 0.308 / 0.303 / 0.599 | 0.280 / 0.271 / 0.543 | 0.289 / 0.279 / 0.559 |
| HSET | 0.395 / 0.391 / 0.775 | 0.308 / 0.295 / 0.591 | 0.309 / 0.295 / 0.599 |
| mixed 1:10 | 0.317 / 0.311 / 0.615 | 0.295 / 0.287 / 0.575 | 0.295 / 0.287 / 0.567 |

![Headline latency](bench/charts/latency-headline.png)

## Concurrency, pipeline, value size, 1M keys

GET, pipeline 1, 100k keys:

| connections | blood | redis | valkey |
|---:|---:|---:|---:|
| 1 | 46624 | 43747 | 43498 |
| 48 | 156494 | 166642 | 163368 |
| 192 | 146245 | 163869 | 161897 |

![GET vs connections](bench/charts/concurrency-get.png)

GET, 48 connections:

| pipeline | blood | redis | valkey | blood ns/op |
|---:|---:|---:|---:|---:|
| 1 | 156494 | 166642 | 163368 | 5321 |
| 8 | 863513 | 907179 | 846947 | 964 |
| 16 | 1312955 | 1358480 | 1241099 | 634 |
| 32 | 1740672 | 1770309 | 1579195 | 478 |
| 64 | 2142464 | 2087829 | 1824373 | 389 |

![GET vs pipeline depth](bench/charts/pipeline-get.png)

SET, 48 connections, pipeline 1:

| value bytes | blood | redis | valkey |
|---:|---:|---:|---:|
| 32 | 144433 | 162801 | 159472 |
| 4096 | 116205 | 132216 | 127166 |

![SET vs value size](bench/charts/valuesize-set.png)

Random GET after filling 1M 32-byte keys (fresh process, hits):

| | blood | redis | valkey |
|---|---:|---:|---:|
| ops/s | 143622 | 156602 | 156358 |
| vs redis | — | 0.92× loss | 0.92× loss |
| range | 1.5% | 1.2% | 1.8% |
| RSS MiB | 159.0 | 86.1 | 82.2 |

![GET 100k vs 1M keys](bench/charts/keyspace-get.png)

## CPU, memory, size

Headline cells sit at about 83% of one core on every server. CPU per GET is 5321 ns on blood and 4997 ns on Redis. HSET is 6862 ns vs 5312 ns.

![Server CPU](bench/charts/cpu-headline.png)

![CPU per op, pipeline 1](bench/charts/cpu-ns-per-op.png)

![CPU per op, pipeline 16](bench/charts/cpu-ns-per-op-p16.png)

RSS during the headline cells, fresh process, child's `VmRSS`:

| workload | blood MiB | redis MiB | valkey MiB |
|---|---:|---:|---:|
| PING | 2.9 | 9.1 | 8.6 |
| SET | 19.0 | 17.0 | 15.4 |
| GET | 19.0 | 17.0 | 15.4 |
| INCR | 20.5 | 14.1 | 13.0 |
| LPUSH (256 keys, 400k ops) | 41.4 | 25.1 | 27.8 |
| SADD (256 keys, 400k ops) | 3.9 | 9.5 | 8.9 |
| HSET | 125.3 | 18.6 | 17.7 |
| mixed 1:10 | 19.0 | 17.1 | 15.4 |

HSET at 100k keys with one field each used 125 MiB on blood-redis versus 19 MiB on Redis. LPUSH at equal op count used 41 MiB versus 25 MiB.

![RSS](bench/charts/memory-headline.png)

![Load-generator CPU](bench/charts/load-cpu.png)

![RSS during 1M-key GET](bench/charts/memory-per-key.png)

Binary size:

| server | bytes |
|---:|---:|
| blood-redis | 727456 |
| redis-server 8.12.2 | 19725824 |
| valkey-server 9.2.2 | 19476176 |

Redis and Valkey are full servers. This is not a compiler comparison.

![Binary size](bench/charts/binary-size.png)

## Soak

20 s of mixed SET:GET 1:1 at 48 connections on a fresh process with a 100k-key preload:

| server | start KiB | end KiB | delta KiB |
|---|---:|---:|---:|
| blood | 19036 | 19484 | +448 |
| redis | 17656 | 17164 | −492 |
| valkey | 15736 | 15752 | +16 |

![Soak RSS](bench/charts/soak-rss.png)

## Correctness

The Blood unit suite has 32 tests. `tests/run.py` has 13 socket tests, including a differential pass against Redis 8.12.2, 400 randomized command sequences, and malformed / oversized input. memtier cells completed with 0 errors.

Gaps versus Redis: no persistence, no sorted sets, no RESP3, no `SCAN`/`KEYS`, no `MULTI`, database 0 only. `HELLO` is not in the differential table (the version string differs).

## Wins and losses

Pipeline 1 versus Redis, ±5% band: **0 wins, 1 tie (PING), 7 losses**. GET is 0.94×, outside the band, with a 3.8% blood range. HSET is 0.78×. The eight-workload geomean is 0.90×.

Versus Valkey: PING and LPUSH are ties. GET and INCR are noisy on the Valkey side. SET, SADD, HSET, and mixed are losses. Geomean 0.91×.

Pipeline 16 is a different picture on PING (1.16× Redis, 1.30× Valkey) and a tie on GET versus Redis (0.97×). INCR, SADD, and HSET remain losses. That PING result is not the summary-card ranking.

blood-redis used more RSS on hashes (125 MiB vs 19 MiB) and on equal-op LPUSH (41 vs 25 MiB). 1M string keys: 159 MiB vs Redis 86 MiB. All three servers sat near one core. None of the cells were generator-bound.

## Raw files

- `bench/results.json`: published campaign (also under `bench/raw/`)
- `bench/charts/`: figures embedded above

## Reproduce

```sh
./scripts/build.sh
python3 tests/run.py
python3 bench/run.py
python3 bench/charts.py
```
