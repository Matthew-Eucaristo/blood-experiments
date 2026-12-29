# blood-http

An experimental HTTP/1.1 server written in [Blood](https://blood-lang.org) 0.0.26 (`anomalyco/blood`). It exists to see what a from-scratch, localhost server looks like in a young systems language: a parser, a keep-alive loop, and a handful of routes, measured against nginx, Go `net/http`, Node.js, and Rust axum/hyper.

This is not a production server. It has no TLS, no HTTP/2, no process supervisor, and it binds `127.0.0.1` by default. nginx, Go, Node, and hyper remain the tools for real traffic. The programs in `peers/` are the comparison set, not drop-in replacements either.

The parser, router, keep-alive loop, and response writer are implemented in this repository. The server uses Blood's `std.sys.Net` sockets, `std.sys.Poll` (epoll on Linux), and `std.tasks.PoolTasks` worker threads. It does not wrap Blood's `pkg/http` or any other HTTP library.

Part of [blood-experiments](../README.md). Full tables: [COMPARISON.md](COMPARISON.md).

## Quick start

This project is pinned to **Blood 0.0.26**. From a newer Blood already on `PATH`, download the pin with `blood toolchain install 0.0.26`. The installer also accepts `--version 0.0.26`.

```sh
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.26
export PATH="$HOME/.blood/bin:$PATH"
blood --version    # expect 0.0.26
```

Build and try a route from this directory. A newer `blood` on PATH will refuse the 0.0.26 pin unless you set `BLOOD_TOOLCHAIN=0.0.26`. `blood build` without `--dev` is a release build; `--release` is spelled out to match the published binary.

```sh
BLOOD_TOOLCHAIN=0.0.26 blood build --release blood_http.main -o ./blood-http
./blood-http --port 8080 --workers 1 --root public
curl -s http://127.0.0.1:8080/plaintext
```

```text
Hello, World!
```

Useful flags: `--port`, `--workers`, `--root`, `--idle-ms`, `--header-ms`, `--max-conns`. `--help` prints the list.

## Supported features

- HTTP/1.0 and HTTP/1.1 request parsing
- `GET`, `HEAD`, and `POST`
- Keep-alive, including pipelined requests on one connection
- `Content-Length` bodies up to 1 MiB
- Routes used by the benchmark: `/healthz`, `/plaintext`, `/json`, `/echo`, `/cpu`, `/static/...`
- JSON serialization for `/json`
- Static files with percent-decoding and rejection of `..`, encoded traversal, NUL, and backslash
- Limits: 8 KiB request line, 32 KiB headers, 100 headers, 1 MiB body, 8 MiB static file
- Idle timeout (30 s) and first-request header timeout (10 s)
- Connection cap per worker (default 4096)
- Graceful close on client disconnect
- `SO_REUSEPORT` when `--workers` is greater than 1

Not supported: TLS, HTTP/2, chunked transfer encoding, `Expect`, compression, or a production process supervisor. Chunked requests receive `501` and the connection closes.

Responses include status, `Content-Type`, `Content-Length`, and `Connection`. They do **not** send `Date` or `Server`. Go, Node, Rust, and nginx still do that work on every reply, so a throughput gap is not only language or runtime.

## Architecture

Each worker owns an epoll loop, a listener, and its connection map. A worker accepts nonblocking sockets, reads into a per-connection inbox, parses every complete request, and writes responses from an outbox. Partial writes switch the socket to writable interest. Pipelined requests stay in the inbox until the previous response is queued.

`--workers N` starts N threads. With more than one worker, each thread binds the same port with `SO_REUSEPORT`. The main thread watches `SIGINT` and `SIGTERM`, then asks workers to stop.

`/cpu` runs 25,000 iterations of xorshift32 and returns `1014504796`. A plain linear congruential generator was rejected for the benchmark because Blood and LLVM replaced that loop with a closed form.

## Results

Measured on a 4-core Intel Xeon guest. **Headlines are single-core:** the server is pinned to one core and `oha` to the other three. Two-core numbers exist in [COMPARISON.md](COMPARISON.md), but several of those cells were limited by the load generator, so they are not the ranking.

![Summary card](bench/charts/summary-card.png)

Single-core, 64 keep-alive connections, median requests/s:

| workload | blood | nginx | go | node | rust |
|---|---:|---:|---:|---:|---:|
| plaintext | 159180 | 150785 | 82889 | 83456 | 129106 |
| JSON | 159012 | 101845 | 78646 | 82656 | 128140 |
| POST echo | 148623 | 107040 | 74953 | 69428 | 121933 |
| 1 KiB static | 102690 | 105522 | 53748 | 42788 | 67316 |
| 64 KiB static | 45630 | 69256 | 19583 | 24242 | 42805 |
| CPU loop | 18390 | 773 | 16460 | 16692 | 17990 |

nginx's JSON, echo, and CPU routes run in **njs**. Only plaintext, static files, and connection-churn are native-nginx comparisons. Static files use nginx `alias` plus `sendfile`; blood-http reads each file into memory.

![Single-core throughput](bench/charts/throughput-1core-c64.png)

On one core at 64 connections, blood-http led plaintext throughput (159180 vs nginx 150785) while nginx kept a lower p99 (0.51 ms vs 0.76 ms). blood-http led JSON, POST echo, and the CPU route against this peer set. nginx led both static-file workloads and single-core connection churn (65338 vs 62072). The CPU gap versus nginx is an njs-interpreter result, not a native-C nginx handler.

blood-http is a minimal server. Peers still emit `Date` / `Server`, run a fuller HTTP stack, and — for nginx static — `sendfile`. Treat the table as a measurement of this experiment, not a claim that Blood is a faster web stack.

## Tests

```sh
BLOOD_TOOLCHAIN=0.0.26 blood test
BLOOD_TOOLCHAIN=0.0.26 blood build --release blood_http.main -o ./blood-http
python3 tests/run.py
```

The Blood suite has 23 unit tests. `tests/run.py` has 9 integration and robustness tests over real sockets: routes, keep-alive, pipelining, traversal, malformed requests, oversized headers, slow clients, abrupt disconnects, concurrency, and two workers.

## Limitations

- Experimental. No TLS, no privilege drop, no slow-client defenses beyond the timeouts above.
- Static files are read fully into memory. nginx uses `sendfile` for `/static/`.
- Header timeout applies only until the first request on a connection. Later idle connections use the idle timeout.
- The connection cap is per worker, not process-wide.
- `--host` is accepted in the help text, but the listener is always `127.0.0.1`.
- Benchmark windows are short: 2 s warmup, 4 s samples, 3 repeats, 60 s soak.

## Reproducing the comparison

Peer servers and the load generators need Go, Node, a Rust toolchain, nginx with njs, `oha`, `wrk`, and `taskset`.

```sh
./scripts/build.sh
python3 tests/run.py
python3 scripts/check-equivalence.py
python3 bench/run.py
python3 bench/run_wrk.py
python3 bench/charts.py
```

`scripts/reproduce.sh` runs that sequence. Environment variables `NODE_BIN`, `NGINX_BIN`, `OHA_BIN`, and `WRK_BIN` override tool paths. Benchmark defaults are `BENCH_WARMUP=2s`, `BENCH_DURATION=4s`, `BENCH_REPEATS=3`, and `BENCH_SOAK=60`.

Do not rerun the matrix to refresh the committed tables. The numbers in COMPARISON.md are the published campaign.

## License

MIT. See the root [LICENSE](../LICENSE). Copyright 2026 Matthew Eucaristo.
