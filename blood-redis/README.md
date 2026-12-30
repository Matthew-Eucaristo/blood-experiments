# blood-redis

An experimental Redis-compatible in-memory key-value server written in [Blood](https://blood-lang.org) 0.0.26 (`anomalyco/blood`). It exists to see what a from-scratch RESP2 server looks like in a young systems language: a parser, an epoll loop, and a small store, measured against current Redis and Valkey.

This is not a production database. It has no persistence, no replication, no cluster, no ACL, and it binds `127.0.0.1` by default. Redis and Valkey remain the tools for real data. The binaries compared in the campaign are the official servers with persistence turned off, not drop-in replacements either.

The RESP2 parser, command dispatcher, and in-memory store are implemented in this repository. The server uses Blood's `std.sys.Net` sockets and `std.sys.Poll` (epoll on Linux), the same shape as [blood-http](../blood-http/). It does not wrap Blood's `pkg/kv` or any Redis library.

Part of [blood-experiments](../README.md). Full tables: [COMPARISON.md](COMPARISON.md).

## Quick start

This project is pinned to **Blood 0.0.26**. From a newer Blood already on `PATH`, download the pin with `blood toolchain install 0.0.26`. The installer also accepts `--version 0.0.26`.

```sh
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.26
export PATH="$HOME/.blood/bin:$PATH"
blood --version    # expect 0.0.26
```

Build and talk to it with real `redis-cli`. A newer `blood` on PATH will refuse the 0.0.26 pin unless you set `BLOOD_TOOLCHAIN=0.0.26`. `blood build` without `--dev` is a release build; `--release` is spelled out to match the published binary.

```sh
BLOOD_TOOLCHAIN=0.0.26 blood build --release blood_redis.main -o ./blood-redis
./blood-redis --port 6379
```

```sh
redis-cli -p 6379 PING
redis-cli -p 6379 SET greeting "hello"
redis-cli -p 6379 GET greeting
```

```text
PONG
OK
hello
```

Useful flags: `--port`, `--idle-ms` (0 disables), `--max-conns`, `--max-bulk`. `--help` prints the list. `--host` is accepted in the help text; the listener is always `127.0.0.1`.

## Supported features

RESP2, pipelining, and binary-safe keys and values. Commands:

- Connection / handshake: `PING`, `ECHO`, `HELLO` (proto 2 only), `QUIT`, `AUTH` (always OK; no password), `SELECT` (database 0 only), `CLIENT` (`SETINFO` / `SETNAME` / `GETNAME` / `ID` / `REPLY`), `COMMAND` (empty list), `CONFIG GET` (`save`, `appendonly`), `INFO`, `ROLE`, `TIME`, `READONLY`, `READWRITE`
- Strings: `GET`, `SET` (`EX` / `PX` / `NX` / `XX`), `SETEX`, `PSETEX`, `SETNX`, `MGET`, `MSET`, `INCR`, `DECR`, `INCRBY`, `DECRBY`, `STRLEN`, `DEL` / `UNLINK`, `EXISTS`, `TYPE`
- Expiry: `EXPIRE`, `PEXPIRE`, `TTL`, `PTTL`, `PERSIST` (lazy expiry on access plus a small periodic sweep)
- Lists: `LPUSH`, `RPUSH`, `LPOP`, `RPOP` (optional count), `LRANGE`, `LLEN`
- Sets: `SADD`, `SMEMBERS`, `SISMEMBER`, `SCARD`, `SREM`
- Hashes: `HSET`, `HGET`, `HGETALL`, `HDEL`, `HEXISTS`, `HLEN`
- Server: `DBSIZE`, `FLUSHALL`, `FLUSHDB`

Not supported: persistence (RDB/AOF), replication, cluster, pub/sub, transactions (`MULTI`/`EXEC`), Lua, modules, ACL, RESP3 (`HELLO 3` returns `NOPROTO`), sorted sets, streams, bitmaps, HyperLogLog, `SCAN`/`KEYS`, multiple databases, TLS.

The command table is a subset. Unknown commands return Redis-style errors. Wrong-type operations return `WRONGTYPE`.

## Architecture

One epoll loop owns the listener, the connection map, and the store. Accepts are nonblocking. Each connection has an inbox and an outbox. Complete RESP commands are parsed from the inbox, applied to the store, and appended to the outbox. Partial writes switch the socket to writable interest. Pipelined commands stay in the inbox until they are consumed.

The process is **single-threaded**. That matches Redis and Valkey at their default I/O-thread count (one), which is how the headline campaign is run. There is no I/O-thread mode and no shared-nothing shard. `SO_REUSEPORT` workers would split the keyspace or need a lock; neither is implemented.

Lists use `std.VecDeque`. Sets and hashes use Blood `Set` / `Map`. Keys are `Vec<u8>`. Blood's default `Map` is unseeded (not HashDoS-safe); Redis salts its dict. That is a documented gap, not a measured cause of the throughput numbers.

## Results

Measured on a 4-core Intel Xeon guest. **Headlines are single-core:** the server is pinned to core 0 and `memtier_benchmark` 2.1.4 to cores 1-3. Redis 8.12.2 and Valkey 9.2.2 are the official default builds (bundled jemalloc). Persistence is off; other runtime flags are defaults. Each cell starts a fresh process. Servers are interleaved per workload.

Throughput ratio is `blood median ops/s / peer median ops/s`. **A value above 1 means Blood served more operations per second.** A ratio inside **±5%** is a **tie**. If a cell's min–max range exceeds 5% of its median, that is called out as noise rather than a clean call. The summary card is the pipeline-1 GET / SET / mixed 100k-key case, not pipeline 64.

![Summary card](bench/charts/summary-card.png)

Single-core, 48 connections, pipeline 1, 32-byte values, median of 5 × 6 s samples:

| workload | blood | redis 8.12.2 | valkey 9.2.2 | vs redis | vs valkey |
|---|---:|---:|---:|---:|---:|
| PING | 171933 | 177109 | 174052 | 0.97× tie | 0.99× tie |
| SET | 144433 | 162801 | 159472 | 0.89× loss | 0.91× loss |
| GET | 156494 | 166642 | 163368 | 0.94× loss | 0.96× * |
| INCR | 140753 | 167056 | 164688 | 0.84× loss | 0.85× * |
| LPUSH | 152871 | 162019 | 160050 | 0.94× loss | 0.96× tie |
| SADD | 155518 | 171005 | 165542 | 0.91× loss | 0.94× loss |
| HSET | 121345 | 155464 | 155373 | 0.78× loss | 0.78× loss |
| mixed SET:GET 1:10 | 150869 | 162371 | 162348 | 0.93× loss | 0.93× loss |

\* Valkey GET and INCR ranges exceed the 5% noise band; those two vs-valkey cells are not a clean call. Geometric mean across the eight workloads: **0.90× Redis**, **0.91× Valkey**. No cell was generator-bound. Pipeline 16, 1M-key GET, CPU per op, and RSS are in [COMPARISON.md](COMPARISON.md).

![Single-core throughput](bench/charts/throughput-headline.png)

blood-redis is a minimal server. Redis and Valkey still run expiry, eviction metadata, and a much larger command table even with persistence off. Treat the table as a measurement of this experiment, not a claim that Blood is a faster Redis.

## Tests

```sh
BLOOD_TOOLCHAIN=0.0.26 blood test
BLOOD_TOOLCHAIN=0.0.26 blood build --release blood_redis.main -o ./blood-redis
python3 tests/run.py
```

The Blood suite has 32 unit tests (RESP parse/encode, store, commands). `tests/run.py` has 13 socket tests: routes, pipelining, binary values, inline protocol, WRONGTYPE, concurrency, partial commands, abrupt disconnects, malformed and oversized input, HELLO/CONFIG, a differential suite against Redis 8.12.2, and 400 randomized command sequences on both servers.

## Limitations

- Experimental. No persistence, no replication, no TLS, no privilege drop.
- Single database, single thread, bind address fixed to `127.0.0.1`.
- `HELLO 3` is rejected. `COMMAND` returns an empty array.
- Expired keys are dropped lazily (and in small sweeps). `DBSIZE` can briefly count a key that has passed its deadline.
- `Map`/`Set` hashing is unseeded.
- Max bulk string is 64 MiB by default (`--max-bulk`).
- No multithreaded I/O mode; do not compare these numbers to Redis/Valkey `--io-threads N` with N>1.

## Reproducing the comparison

Needs Blood 0.0.26, Redis 8.12.2, Valkey 9.2.2, `memtier_benchmark` 2.1.4, `redis-cli`, and `taskset`.

```sh
./scripts/build.sh
python3 tests/run.py
python3 bench/run.py
python3 bench/charts.py
```

Environment variables `REDIS_SERVER`, `VALKEY_SERVER`, `MEMTIER_BIN`, and `REDIS_CLI` override tool paths. Benchmark defaults are `BENCH_WARMUP=2`, `BENCH_DURATION=6`, `BENCH_REPEATS=5`, and `BENCH_SOAK=20`.

Do not rerun the matrix to refresh the committed tables. The numbers in COMPARISON.md are the published campaign.

## License

MIT. See the root [LICENSE](../LICENSE). Copyright 2026 Matthew Eucaristo.
