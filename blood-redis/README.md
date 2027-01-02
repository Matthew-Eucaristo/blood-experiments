# blood-redis

An experimental Redis-compatible in-memory key-value server written in [Blood](https://blood-lang.org) 0.0.30 (`anomalyco/blood`). v2 keeps the from-scratch RESP2 parser and epoll loop, and rebuilds the keyspace: packed hashes (Redis listpack-shaped) plus a compact open-addressing dict. It is still a measurement experiment against current Redis and Valkey, not a production database.

This is not a production database. It has no persistence, no replication, no cluster, no ACL, and it binds `127.0.0.1` by default. Redis and Valkey remain the tools for real data. The binaries compared in the campaign are the official servers with persistence turned off, not drop-in replacements either.

The RESP2 parser, command dispatcher, and in-memory store are implemented in this repository. The server uses Blood's `std.sys.Net` sockets and `std.sys.Poll` (epoll on Linux), the same shape as [blood-http](../blood-http/). It does not wrap Blood's `pkg/kv` or any Redis library.

Part of [blood-experiments](../README.md). Full tables: [COMPARISON.md](COMPARISON.md).

## Quick start

This project is pinned to **Blood 0.0.30**. From a newer Blood already on `PATH`, download the pin with `blood toolchain install 0.0.30`. The installer also accepts `--version 0.0.30`.

```sh
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.30
export PATH="$HOME/.blood/bin:$PATH"
blood --version    # expect 0.0.30
```

Build and talk to it with real `redis-cli`. A newer `blood` on PATH will refuse the 0.0.30 pin unless you set `BLOOD_TOOLCHAIN=0.0.30`. `blood build` without `--dev` is a release build; `--release` is spelled out to match the published binary.

```sh
BLOOD_TOOLCHAIN=0.0.30 blood build --release blood_redis.main -o ./blood-redis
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
- Hashes: `HSET`, `HGET`, `HGETALL`, `HDEL`, `HEXISTS`, `HLEN`, `HINCRBY`
- Server: `DBSIZE`, `FLUSHALL`, `FLUSHDB`

Not supported: persistence (RDB/AOF), replication, cluster, pub/sub, transactions (`MULTI`/`EXEC`), Lua, modules, ACL, RESP3 (`HELLO 3` returns `NOPROTO`), sorted sets, streams, bitmaps, HyperLogLog, `SCAN`/`KEYS`, multiple databases, TLS.

The command table is a subset. Unknown commands return Redis-style errors. Wrong-type operations return `WRONGTYPE`.

## Architecture

One epoll loop owns the listener, the connection map, and the store. Accepts are nonblocking. Each connection has an inbox and an outbox. Complete RESP commands are parsed from the inbox, applied to the store, and appended to the outbox. Partial writes switch the socket to writable interest. Pipelined commands stay in the inbox until they are consumed.

The process is **single-threaded**. That matches Redis and Valkey at their default I/O-thread count (one), which is how the headline campaign is run. There is no I/O-thread mode and no shared-nothing shard. `SO_REUSEPORT` workers would split the keyspace or need a lock; neither is implemented.

v1 stored every key as `Map<Vec<u8>, …>` with a boxed hash map per HSET key. That is why 100k one-field hashes used 125 MiB versus Redis 19 MiB. v2 uses one compact dict and a listpack-shaped encoding for small hashes:

```text
  Dict  (open addressing, load 0.75, incremental rehash)
  ┌───────────────┐     ┌──────────────────────────────────────────┐
  │ slots[u32]    │────►│ entries[]  32-byte header (Copy)         │
  │ 0 = empty     │     │   hash, heap off, dlen, cap, klen, flags │
  │ u32::MAX tomb │     └──────────────────┬───────────────────────┘
  └───────────────┘                        │
                     heap: [ key bytes | payload ]
                                           │
          ┌──────────────┬─────────────────┼──────────────┬─────────────┐
          ▼              ▼                 ▼              ▼             ▼
       FLAG_STR      FLAG_LIST         FLAG_SET     FLAG_HPACK     FLAG_HMAP
       value bytes   lists[idx]        sets[idx]    pack in heap   hmaps[idx]
       inline        VecDeque          Set          listpack-like  Map

  packed hash (≤128 fields, each field/value ≤64 bytes):
    [u16le count] [u8 flen][field][u8 vlen][value] …
    same-size HSET overwrites in place (memtier hot path)
    convert to FLAG_HMAP past Redis hash-max-listpack-entries 128
    / hash-max-listpack-value 64
```

Lists still use `std.VecDeque`. Sets and converted hashes use Blood `Set` / `Map`. The dict hash is FNV-1a and unseeded (not HashDoS-safe); Redis salts its dict. That is a documented gap, not a measured cause of the throughput numbers. `package.blood` declares `ffi: Ffi {}` because Blood 0.0.30's `std.os.from_raw` needs `std.os.Libc` on the socket path.

## Results

Measured on a 4-core Intel Xeon guest. **Headlines are single-core:** the server is pinned to core 0 and `memtier_benchmark` 2.1.4 to cores 1-3. Redis 8.12.2 and Valkey 9.2.2 are the official default builds (bundled jemalloc). Persistence is off; other runtime flags are defaults. Each cell starts a fresh process. Servers are interleaved per workload.

Throughput ratio is `blood median ops/s / peer median ops/s`. **A value above 1 means Blood served more operations per second.** A ratio inside **±5%** is a **tie**. A cell is **noisy** when the coefficient of variation of its five samples exceeds 5%. The summary card is the pipeline-1 GET / SET / mixed 100k-key case, not pipeline 64.

![Summary card](bench/charts/summary-card.png)

Single-core, 48 connections, pipeline 1, 32-byte values, median of 5 × 6 s samples:

| workload | blood | redis 8.12.2 | valkey 9.2.2 | vs redis | vs valkey |
|---|---:|---:|---:|---:|---:|
| PING | 169805 | 175920 | 171118 | 0.97× tie | 0.99× tie |
| SET | 147560 | 159359 | 154435 | 0.93× loss | 0.96× tie |
| GET | 153808 | 162084 | 157974 | 0.95× loss | 0.97× tie |
| INCR | 151760 | 162718 | 161097 | 0.93× loss | 0.94× loss |
| LPUSH | 154193 | 161825 | 159830 | 0.95× tie | 0.96× tie |
| SADD | 153330 | 169360 | 164666 | 0.91× loss | 0.93× loss |
| HSET | 144528 | 156097 | 149662 | 0.93× loss | 0.97× tie |
| mixed SET:GET 1:10 | 154489 | 161053 | 155132 | 0.96× tie | 1.00× tie |

Geometric mean across the eight workloads: **0.94× Redis**, **0.96× Valkey**. No headline cell was generator-bound or noisy. v1 was 0.90× / 0.91×; HSET RSS dropped from 125 MiB to 12 MiB (Redis 18 MiB). Pipeline 16, v1 vs v2, 1M-key GET, and hash-shape RSS are in [COMPARISON.md](COMPARISON.md).

![Single-core throughput](bench/charts/throughput-headline.png)

blood-redis is a minimal server. Redis and Valkey still run expiry, eviction metadata, and a much larger command table even with persistence off. Treat the table as a measurement of this experiment, not a claim that Blood is a faster Redis.

## Tests

```sh
BLOOD_TOOLCHAIN=0.0.30 blood test
BLOOD_TOOLCHAIN=0.0.30 blood build --release blood_redis.main -o ./blood-redis
python3 tests/run.py
```

The Blood suite has 46 unit tests (RESP parse/encode, packed-hash encoding, store, commands). `tests/run.py` has 16 socket tests: routes, pipelining, binary values, inline protocol, WRONGTYPE, concurrency, partial commands, abrupt disconnects, malformed and oversized input, HELLO/CONFIG, a differential suite against Redis 8.12.2, 1200 randomized command sequences on both servers, encoding-conversion boundaries (128/129 fields, 64/65-byte values, HGET/HDEL/HGETALL/HLEN/HEXISTS/HINCRBY on both encodings), and `redis-cli` / `redis-benchmark` compatibility.

## Limitations

- Experimental. No persistence, no replication, no TLS, no privilege drop.
- Single database, single thread, bind address fixed to `127.0.0.1`.
- `HELLO 3` is rejected. `COMMAND` returns an empty array.
- Expired keys are dropped lazily (and in small sweeps). `DBSIZE` can briefly count a key that has passed its deadline.
- `Map`/`Set` hashing is unseeded.
- Max bulk string is 64 MiB by default (`--max-bulk`).
- No multithreaded I/O mode; do not compare these numbers to Redis/Valkey `--io-threads N` with N>1.

## Reproducing the comparison

Needs Blood 0.0.30, Redis 8.12.2, Valkey 9.2.2, `memtier_benchmark` 2.1.4, `redis-cli`, and `taskset`.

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
