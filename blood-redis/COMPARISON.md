# blood-redis comparison

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares experimental `blood-redis` **v2** (Blood 0.0.30, packed hashes + compact dict) with Redis 8.12.2 and Valkey 9.2.2, and with **v1** (Blood 0.0.26, `Map` per hash). The goal is equivalent work on localhost with persistence off. **Headline tables are single-core.** blood-redis is single-threaded. Redis and Valkey ran with their default I/O-thread setting (one). There is no multithreaded blood-redis mode.

Every figure below is taken from `bench/results.json`. v1 numbers are from `bench/raw/v1-results.json`.

Throughput ratio is `blood median ops/s / peer median ops/s`. **A value above 1 means Blood served more operations per second.**

## What was measured

Machine: 4 Intel Xeon cores, one thread per core, Linux. The server is pinned to core 0. `memtier_benchmark` 2.1.4 is pinned to cores 1-3. The Python harness is pinned to core 3 so it does not sit on the server core.

Servers:

- blood-redis v2, Blood **0.0.30** release build (653728 bytes)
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
| spread | min–max and coefficient of variation of those 5 samples |
| process | fresh server per cell; servers interleaved per workload |

GET and mixed SET:GET 1:10 preload the keyspace so GET hits. SET / INCR / HSET overwrite a 100k keyspace. LPUSH and SADD use a **fixed request count** (400k ops at pipeline 1, 3M at pipeline 16) on 256 keys, with `FLUSHALL` between samples, so each server stores the same number of list entries / set members.

Throughput is the mean of memtier's per-second `Time-Serie` counts after dropping the drain second. memtier's `Totals Ops/sec` is not used: that figure divides by a rounded duration that is sometimes `test_time + 1` second and then reads ~14% low. Percentiles are memtier HDR p50 / p99 / p99.9. Mean latency is memtier `Average Latency` (or accumulated latency / count when Totals reports 0).

Little's law uses the **mean**, not p50: `ops/s × mean_s ≈ connections × pipeline`. Headline pipeline-1 occupancy is 0.98–1.00.

A ratio inside **±5%** is a **tie**. A cell is **noisy** when `stdev / median` (CV) of its five samples exceeds 5%. Two cells in this campaign are noisy: Blood LPUSH at pipeline 16 (CV 6.3%) and Valkey GET over 1M keys (CV 13.3%). RSS is the child's `VmRSS` / `VmHWM`.

A cell is **generator-bound** when memtier CPU is at least 270% of a 300% budget. None of the cells were.

The eight-workload throughput matrix, concurrency / pipeline / value-size sweeps, 1M-key GET, and soak ran in one 67-minute pass. Memory-shape RSS (1M strings, 1M×5 hashes, 100k×100, 10k×1000) was remeasured in a 20-minute follow-up after a bulk-HSET pack create so those fills allocate one heap blob per new hash. Throughput cells were not rerun.

## v1 vs v2

v1 stored hashes as `Map<Vec<u8>, Map<Vec<u8>, Vec<u8>>>`. v2 packs small hashes in the key heap and uses a 32-byte dict entry plus an arena. Same machine class, same Redis/Valkey pins, same memtier settings.

| | blood v1 | blood v2 | redis 8.12.2 |
|---|---:|---:|---:|
| geomean pipeline 1 vs Redis | 0.90× | **0.94×** | — |
| geomean pipeline 16 vs Redis | 0.84× | **0.99×** | — |
| HSET pipeline 1 ops/s | 121345 | **144528** | 156097 |
| HSET pipeline 16 ops/s | 527912 | **949037** | 1069533 |
| HSET RSS, 100k keys × 1 field (MiB) | 125.3 | **12.0** | 18.2 |
| GET 1M 32-byte strings ops/s | 143622 | 147914 | 157462 |
| GET 1M strings RSS (MiB) | 159.0 | **80.2** | 86.1 |

![v1 vs v2 throughput, pipeline 1](bench/charts/v1v2-throughput.png)

![v1 vs v2 throughput, pipeline 16](bench/charts/v1v2-throughput-p16.png)

![v1 vs v2 RSS](bench/charts/v1v2-memory.png)

HSET pipeline 16 went from 0.47× Redis to 0.89×. Packed-hash RSS on the headline cell is now **below** Redis. Losses that remain: SADD (0.91× / 0.81× at pipeline 1 / 16), INCR still a bit behind, equal-op LPUSH RSS (41 vs 25 MiB), and hashes that convert to a real table (see memory shapes).

## Ceiling: server or client?

At pipeline 1, GET is about 154k–162k ops/s on all three servers, with ~83% of the pinned core and ~5.1–5.4 µs of CPU per op. Little's occupancy is ~1.00. Load-generator CPU is about 120% of 300%. That is **one-core server time**, not a saturated memtier.

A 1-connection GET is 46140 ops/s on blood-redis and 42992 on Redis (server CPU ~47–50%). Three-thread memtier at 48 connections is the headline. `redis-benchmark` GET `-c 48 -P 1` on Redis was 126k ops/s. The ~160k pipeline-1 figure still moves with the client; it is not a hard loopback cap.

At pipeline 16, GET is 1.19–1.35M ops/s and CPU per op falls to ~620–700 ns. At pipeline 64, GET is 1.76–2.30M ops/s. Pipeline depth amortizes per-command overhead. Load CPU stays around 100% of 300%. The 2M ops/s region is still server-side on this machine.

## Throughput at 48 connections (headline: pipeline 1)

Median ops/s, min–max in `bench/results.json`:

| workload | blood | redis | valkey | vs redis | vs valkey |
|---|---:|---:|---:|---|---|
| PING | 169805 | 175920 | 171118 | 0.97× tie | 0.99× tie |
| SET | 147560 | 159359 | 154435 | 0.93× loss | 0.96× tie |
| GET | 153808 | 162084 | 157974 | 0.95× loss | 0.97× tie |
| INCR | 151760 | 162718 | 161097 | 0.93× loss | 0.94× loss |
| LPUSH | 154193 | 161825 | 159830 | 0.95× tie | 0.96× tie |
| SADD | 153330 | 169360 | 164666 | 0.91× loss | 0.93× loss |
| HSET | 144528 | 156097 | 149662 | 0.93× loss | 0.97× tie |
| mixed 1:10 | 154489 | 161053 | 155132 | 0.96× tie | 1.00× tie |

GET is 153808 / 162084 = 0.949, just outside the ±5% band, so it is a loss rather than a tie. No headline CV exceeded 2.4%. Geometric mean of the eight ratios: **0.94× Redis**, **0.96× Valkey**.

![Headline throughput](bench/charts/throughput-headline.png)

![Throughput ratio](bench/charts/throughput-ratio.png)

## Throughput at pipeline 16

Same 48 connections and workloads. Server CPU per op is in the right-hand columns (nanoseconds).

| workload | blood | redis | valkey | vs redis | vs valkey | blood ns/op | redis ns/op |
|---|---:|---:|---:|---|---|---:|---:|
| PING | 2131424 | 1767571 | 1544091 | 1.21× win | 1.38× win | 391 | 471 |
| SET | 1134741 | 1081099 | 984765 | 1.05× tie | 1.15× win | 734 | 770 |
| GET | 1351968 | 1294976 | 1189069 | 1.04× tie | 1.14× win | 616 | 643 |
| INCR | 1182795 | 1245813 | 1229789 | 0.95× loss | 0.96× tie | 704 | 668 |
| LPUSH | 969993 | 1018056 | 977776 | 0.95× noisy | 0.99× noisy | 721 | 902 |
| SADD | 1021864 | 1265984 | 1182208 | 0.81× loss | 0.86× loss | 892 | 585 |
| HSET | 949037 | 1069533 | 973291 | 0.89× loss | 0.98× tie | 877 | 777 |
| mixed 1:10 | 1323765 | 1255856 | 1160283 | 1.05× win | 1.14× win | 629 | 663 |

Geometric mean: **0.99× Redis**, **1.07× Valkey**. Blood LPUSH CV is 6.3% (819600–983441), so that cell is not a clean call. HSET is no longer the pipeline-16 outlier it was in v1 (0.47×); it is 0.89× Redis with 877 ns/op vs 777.

![Pipeline 16 throughput](bench/charts/throughput-pipeline16.png)

## Latency at pipeline 1

Mean / p50 / p99, milliseconds:

| workload | blood | redis | valkey |
|---|---|---|---|
| PING | 0.282 / 0.279 / 0.535 | 0.272 / 0.263 / 0.527 | 0.280 / 0.271 / 0.543 |
| SET | 0.325 / 0.319 / 0.631 | 0.301 / 0.295 / 0.583 | 0.310 / 0.303 / 0.599 |
| GET | 0.312 / 0.303 / 0.599 | 0.296 / 0.287 / 0.567 | 0.303 / 0.287 / 0.583 |
| INCR | 0.316 / 0.311 / 0.607 | 0.295 / 0.287 / 0.567 | 0.298 / 0.287 / 0.575 |
| LPUSH | 0.307 / 0.311 / 0.599 | 0.296 / 0.287 / 0.575 | 0.299 / 0.287 / 0.583 |
| SADD | 0.305 / 0.303 / 0.599 | 0.282 / 0.271 / 0.543 | 0.291 / 0.279 / 0.559 |
| HSET | 0.332 / 0.319 / 0.639 | 0.307 / 0.295 / 0.591 | 0.320 / 0.303 / 0.615 |
| mixed 1:10 | 0.310 / 0.303 / 0.599 | 0.298 / 0.287 / 0.575 | 0.309 / 0.287 / 0.591 |

![Headline latency](bench/charts/latency-headline.png)

## Concurrency, pipeline, value size, 1M keys

GET, pipeline 1, 100k keys:

| connections | blood | redis | valkey |
|---:|---:|---:|---:|
| 1 | 46140 | 42992 | 43410 |
| 48 | 153808 | 162084 | 157974 |
| 192 | 150438 | 162319 | 160906 |

![GET vs connections](bench/charts/concurrency-get.png)

GET, 48 connections:

| pipeline | blood | redis | valkey | blood ns/op |
|---:|---:|---:|---:|---:|
| 1 | 153808 | 162084 | 157974 | 5405 |
| 8 | 887807 | 871201 | 820244 | 938 |
| 16 | 1351968 | 1294976 | 1189069 | 616 |
| 32 | 1892304 | 1667968 | 1526320 | 440 |
| 64 | 2297824 | 1945899 | 1759008 | 362 |

![GET vs pipeline depth](bench/charts/pipeline-get.png)

SET, 48 connections, pipeline 1:

| value bytes | blood | redis | valkey |
|---:|---:|---:|---:|
| 32 | 147560 | 159359 | 154435 |
| 4096 | 119534 | 127731 | 123286 |

![SET vs value size](bench/charts/valuesize-set.png)

Random GET after filling 1M 32-byte keys (fresh process, hits):

| | blood | redis | valkey |
|---|---:|---:|---:|
| ops/s | 147914 | 157462 | 143898 |
| vs redis | — | 0.94× loss | 1.03× noisy |
| CV | 0.4% | 0.5% | 13.3% |
| RSS MiB | 80.2 | 86.1 | 81.9 |

Valkey 1M-key GET is noisy (105183–157133). Blood RSS for 1M strings is **below** Redis (v1 was 159 vs 86).

![GET 100k vs 1M keys](bench/charts/keyspace-get.png)

## CPU, memory, size

Headline cells sit at about 83% of one core on every server. CPU per GET is 5405 ns on blood and 5137 ns on Redis. HSET is 5761 ns vs 5335 ns.

![Server CPU](bench/charts/cpu-headline.png)

![CPU per op, pipeline 1](bench/charts/cpu-ns-per-op.png)

![CPU per op, pipeline 16](bench/charts/cpu-ns-per-op-p16.png)

RSS during the headline cells, fresh process, child's `VmRSS`:

| workload | blood MiB | redis MiB | valkey MiB |
|---|---:|---:|---:|
| PING | 2.9 | 9.1 | 8.3 |
| SET | 11.3 | 16.9 | 15.1 |
| GET | 11.3 | 17.1 | 15.1 |
| INCR | 9.7 | 14.0 | 12.9 |
| LPUSH (256 keys, 400k ops) | 41.5 | 25.4 | 27.6 |
| SADD (256 keys, 400k ops) | 3.9 | 9.6 | 8.7 |
| HSET | 12.0 | 18.2 | 17.5 |
| mixed 1:10 | 11.3 | 17.0 | 15.1 |

HSET at 100k keys with one field each used **12 MiB** on blood-redis versus 18 MiB on Redis (v1: 125 vs 19). LPUSH at equal op count is still 41 vs 25 MiB — lists are still `VecDeque` of boxed values.

![RSS](bench/charts/memory-headline.png)

![Load-generator CPU](bench/charts/load-cpu.png)

![RSS during 1M-key GET](bench/charts/memory-per-key.png)

Binary size:

| server | bytes |
|---:|---:|
| blood-redis | 653728 |
| redis-server 8.12.2 | 26240712 |
| valkey-server 9.2.2 | 23517112 |

Redis and Valkey are full servers. This is not a compiler comparison.

![Binary size](bench/charts/binary-size.png)

## Memory shapes (new in v2)

RSS after fill, then HGET/GET and HSET/SET overwrite at 48 connections, pipeline 1, 32-byte values. Bytes/key is `VmRSS / key count`. Medians of 5 RSS samples after fill; throughput medians of 5 × 6 s.

| shape | blood MiB | redis MiB | valkey MiB | blood B/key | redis B/key | blood get | redis get | blood set | redis set |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1M strings | 80.2 | 86.1 | 81.8 | 84 | 90 | 149714 | 147816 | 146062 | 149175 |
| 1M hashes × 5 fields (packed) | **224.4** | 275.6 | 274.9 | 235 | 289 | 135713 | 148663 | 137438 | 142425 |
| 100k hashes × 100 fields (packed) | **360.6** | 418.5 | 417.2 | 3781 | 4389 | 136853 | 151924 | 137788 | 147713 |
| 10k hashes × 1000 fields (table) | 1816.4 | 611.4 | 723.9 | 190466 | 64108 | 123706 | 140705 | 111808 | 132598 |

Packed hashes (≤128 fields, values 32 bytes) now use **less** RSS than Redis. Hashes past `hash-max-listpack-entries 128` convert to Blood `Map<Vec,Vec>` and use about **3.0×** Redis RSS. That is the remaining encoding gap: Redis ziplist/listpack conversion still lands in a tighter dict + SDS layout than our hashtable.

Valkey HSET overwrite on 100k × 100 had CV 7.5%; that one set cell is noisy. Other memory-shape CVs were ≤4.3%.

![RSS by key shape](bench/charts/memory-shapes.png)

![Bytes per key](bench/charts/memory-bytes-per-key.png)

![GET/HGET after fill](bench/charts/memory-get-throughput.png)

![SET/HSET overwrite after fill](bench/charts/memory-set-throughput.png)

## Soak

20 s of mixed SET:GET 1:1 at 48 connections on a fresh process with a 100k-key preload:

| server | start KiB | end KiB | delta KiB |
|---|---:|---:|---:|
| blood | 11152 | 11544 | +392 |
| redis | 17884 | 17388 | −496 |
| valkey | 15412 | 15424 | +12 |

![Soak RSS](bench/charts/soak-rss.png)

## Correctness

The Blood unit suite has 46 tests (RESP, packed-hash encoding, compact dict, commands including HINCRBY on both encodings). `tests/run.py` has 16 socket tests: a differential pass against Redis 8.12.2, 1200 randomized command sequences, encoding-conversion boundaries (128 vs 129 fields, 64 vs 65-byte values, HGET/HDEL/HGETALL/HLEN/HEXISTS/HINCRBY on both encodings), `redis-cli` (including `--pipe`), and `redis-benchmark` ping/set/get/incr/hset. memtier cells completed with 0 errors.

Gaps versus Redis: no persistence, no sorted sets, no RESP3, no `SCAN`/`KEYS`, no `MULTI`, database 0 only. `HELLO` is not in the differential table (the version string differs).

## Wins and losses

Pipeline 1 versus Redis, ±5% band: **0 wins, 3 ties (PING, LPUSH, mixed), 5 losses**. GET is 0.95×, just outside the band. HSET is 0.93× (v1: 0.78×). The eight-workload geomean is 0.94× (v1: 0.90×).

Versus Valkey: **0 wins, 6 ties, 2 losses** (INCR, SADD). Geomean 0.96× (v1: 0.91×).

Pipeline 16 versus Redis: PING 1.21× and mixed 1.05× are wins; SET and GET are ties; INCR, SADD, and HSET are losses; LPUSH is noisy. Geomean 0.99× (v1: 0.84×). Versus Valkey the geomean is 1.07×, driven by PING/SET/GET/mixed; SADD remains a loss.

Memory: v2 **beats** Redis RSS on 1M strings (80 vs 86 MiB), headline HSET (12 vs 18), 1M×5 packed hashes (224 vs 276), and 100k×100 packed hashes (361 vs 418). It **loses** on equal-op LPUSH (41 vs 25) and on 10k×1000 converted hashes (1816 vs 611). All three servers sat near one core. None of the headline cells were generator-bound.

## Raw files

- `bench/results.json`: published v2 campaign (also under `bench/raw/`)
- `bench/raw/v1-results.json`: published v1 campaign, used only for side-by-side charts
- `bench/charts/`: figures embedded above

## Reproduce

```sh
./scripts/build.sh
python3 tests/run.py
python3 bench/run.py
python3 bench/charts.py
```
