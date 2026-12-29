# blood-http comparison

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares experimental `blood-http` with nginx, Go `net/http`, Node.js, and Rust axum/hyper. The goal is equivalent work on localhost, not a claim that any of these servers is production-ready. **Headline tables are single-core.** Two-core numbers are included for completeness; several of those cells were limited by the load generator.

Every throughput, latency, CPU, and RSS figure below is taken from `bench/raw/results.json` (single-core `oha`) and `bench/raw/wrk-2core.json` (two-core `wrk`). Nothing was rerun for this write-up.

## What was measured

Machine: 4 Intel Xeon cores, one thread per core, Linux. Every server and the load generator were pinned with `taskset`.

| config | server CPUs | workers | load CPUs | generator |
|---|---|---:|---|---|
| 1 core | 0 | 1 | 1-3 | oha 1.17.0, 3 worker threads |
| 2 cores | 0-1 | 2 | 2-3 | wrk, 2 threads when the connection count allows it |

Servers:

- blood-http, Blood 0.0.26 release build
- nginx 1.30.9 built from the official release with njs 1.0.3, `-O2`, `sendfile on`, access log off
- Go 1.27.5 `net/http`, `GOMAXPROCS` equal to the worker count
- Node.js 26.15.1, cluster workers equal to the worker count
- Rust 1.101, axum 0.8 / hyper, release build, Tokio worker threads equal to the worker count

Workloads, all returning the same body on every server:

| name | request | body |
|---|---|---|
| plaintext | `GET /plaintext` | `Hello, World!` |
| json | `GET /json` | `{"message":"Hello, World!"}` from a real serializer |
| echo | `POST /echo` with `hello world` | `hello world` |
| static_small | `GET /static/small.txt` | 1024 bytes of `S` |
| static_large | `GET /static/large.bin` | 65536 bytes, `i % 256` |
| cpu | `GET /cpu` | `1014504796\n` after 25000 xorshift32 steps |

nginx serves `/plaintext` with a native `return` and `/static/` with `alias` plus `sendfile`. `/json`, `/echo`, `/cpu`, and `/healthz` run in **njs**. The other servers implement those routes in process. That split is realistic for how people actually configure nginx, and it is also why nginx wins static files and loses the CPU route. **Only plaintext, static files, and connection-churn are native-nginx comparisons.** JSON, echo, and CPU versus nginx are njs versus a compiled handler.

blood-http is a minimal server. Its replies are status, `Content-Type`, `Content-Length`, and `Connection`. They omit `Date` and `Server`. Go `net/http`, Node's `http`, axum/hyper, and nginx still emit those headers (nginx with `server_tokens off` still sends `Server`). Peers also run a fuller HTTP stack. A requests/s gap is not only language or runtime.

Each cell warms up for 2 s, then takes 3 samples of 4 s. Tables report the median. `rps_stdev` in the raw JSON is the population standard deviation of those 3 samples. Concurrency is 1, 16, 64, 256, and 1024, plus one keep-alive-off plaintext run at 64 connections. The soak holds 64 plaintext connections for 60 s and samples RSS once a second.

`scripts/check-equivalence.py` compared response **bodies** before the runs. All 5 servers matched all 6 bodies. Header sets were not required to match.

## Methodology audit

Three problems showed up before the numbers below were frozen.

1. A 3-core server / 1-core load split saturated the generator. Every fast server landed near 114k requests/s and p99 near 12 ms, below the same server's 1-core result. That split is not used for the headline tables.
2. The first CPU handler used a 32-bit LCG. Blood and LLVM replaced the loop with the closed form, so the route mostly measured HTTP overhead. The published CPU route uses xorshift32. Isolated timings of 25000 iterations were about 47 µs in Blood, Rust, Go, and Node.
3. oha's default of 4 worker threads, pinned onto 2 load cores, pushed plaintext p99 to about 4.18 ms. Matching threads to the load CPUs brought p99 back under 0.5 ms, but oha still topped out near 230k requests/s on two cores. wrk reached about 310k on the same pins. Two-core numbers therefore come from wrk. wrk reports latency through p99, not p99.9. Single-core p99.9 comes from oha.

On the two-core plaintext and churn runs, wrk itself used about 194% CPU against a 200% budget. Those cells are close to the generator ceiling. nginx's two-core 64 KiB static run also used 193.8% load CPU, so that nginx figure may be understated. **Generator-limited throughputs are lower bounds on server capacity**, not upper bounds: the servers may have been able to do more if the generator had spare CPU. Single-core plaintext load CPU stayed between 92% and 165% of a 300% budget, which is why the headlines use one core.

Startup until the port accepted was measured with `wait_port`, which sleeps 20 ms between connect attempts. The published `bench/raw/startup.json` medians therefore cluster on that poll interval (blood 20.8 ms, with one of five samples at 3.0 ms; Go and Rust 20.5 ms). Those times are not a ranking of process start and are not used as headlines. Binary sizes in the same file are still valid.

nginx RSS is the sum of master and worker `VmRSS`. That double-counts pages shared between those processes (the nginx binary, libc, and mapped files). Treat nginx RSS as an overestimate of unique resident memory, not as a like-with-like comparison against the single-process peers.

![Load generator CPU](bench/charts/load-cpu.png)

## Throughput at 64 connections (headline: 1 core)

Single core, oha, median requests/s:

| workload | blood | nginx | go | node | rust |
|---|---:|---:|---:|---:|---:|
| plaintext | 159180 | 150785 | 82889 | 83456 | 129106 |
| json | 159012 | 101845 | 78646 | 82656 | 128140 |
| echo | 148623 | 107040 | 74953 | 69428 | 121933 |
| static_small | 102690 | 105522 | 53748 | 42788 | 67316 |
| static_large | 45630 | 69256 | 19583 | 24242 | 42805 |
| cpu | 18390 | 773 | 16460 | 16692 | 17990 |

![Single-core throughput](bench/charts/throughput-1core-c64.png)

Single-core plaintext sample spread was 969 requests/s for blood and 406 for nginx. The 8395 requests/s gap is larger than that spread.

Two cores, wrk, median requests/s — secondary, several cells generator-limited:

| workload | blood | nginx | go | node | rust |
|---|---:|---:|---:|---:|---:|
| plaintext | 308393 | 314476 | 149951 | 161365 | 218925 |
| json | 311620 | 204864 | 139555 | 162262 | 211877 |
| echo | 306217 | 212612 | 130599 | 141941 | 200900 |
| static_small | 186135 | 204179 | 90772 | 84910 | 108428 |
| static_large | 84532 | 123126 | 24515 | 49020 | 71103 |
| cpu | 36699 | 1525 | 32621 | 32861 | 34982 |

![Two-core throughput](bench/charts/throughput-2core-c64.png)

Two-core plaintext spread was 1716 for blood and 1621 for nginx. The 6083 requests/s gap is larger than that spread, and both generators were near their CPU budget, so this is not a clean ranking of spare server capacity.

## Latency at 64 connections

Single-core oha p99, milliseconds:

| workload | blood | nginx | go | node | rust |
|---|---:|---:|---:|---:|---:|
| plaintext | 0.76 | 0.51 | 1.68 | 0.98 | 0.68 |
| json | 0.77 | 0.66 | 1.94 | 1.17 | 0.68 |
| echo | 0.82 | 0.65 | 2.10 | 1.53 | 0.85 |
| static_small | 1.16 | 0.67 | 2.70 | 2.43 | 1.06 |
| static_large | 2.75 | 1.02 | 33.89 | 5.73 | 1.67 |
| cpu | 3.62 | 83.75 | 7.77 | 4.19 | 3.74 |

Single-core plaintext p99.9 was 1.12 ms for blood and 1.33 ms for nginx. Go's 64 KiB static p99.9 was 99.39 ms.

![Single-core latency](bench/charts/latency-1core-c64.png)

![Single-core CPU latency without nginx](bench/charts/latency-cpu-without-nginx-1core.png)

Two-core wrk p99, milliseconds:

| workload | blood | nginx | go | node | rust |
|---|---:|---:|---:|---:|---:|
| plaintext | 0.32 | 0.25 | 1.46 | 0.83 | 0.49 |
| json | 0.31 | 0.44 | 1.91 | 0.79 | 0.49 |
| echo | 0.40 | 0.53 | 1.93 | 0.89 | 0.54 |
| static_small | 0.73 | 0.45 | 2.59 | 1.49 | 0.91 |
| static_large | 1.60 | 0.72 | 12.16 | 6.39 | 1.39 |
| cpu | 3.46 | 49.83 | 5.43 | 2.26 | 2.76 |

![Two-core latency](bench/charts/latency-2core-c64.png)

The combined latency charts use independent axes per workload. nginx's CPU latency and Go's large-file tail otherwise flatten every other bar. The CPU chart without nginx is there so the other four servers can be compared.

## Concurrency

![Single-core scaling](bench/charts/scaling-1core.png)

![Two-core scaling](bench/charts/scaling-2core.png)

Single-core plaintext peaked at 166798 requests/s for blood at 256 connections and 155473 for nginx at 256 connections. At 1024 connections blood fell to 137669 and nginx to 142965.

Two-core wrk plaintext at 1024 connections was 309456 for blood and 302582 for nginx. Node stayed error-free at 1024 connections, but p99 rose to 436.65 ms.

## Keep-alive off

Plaintext, 64 connections, new connection per request (native nginx on this route):

| config | blood | nginx | go | node | rust |
|---|---:|---:|---:|---:|---:|
| 1 core, oha | 62072 | 65338 | 35127 | 26855 | 43130 |
| 2 cores, wrk | 64003 | 62830 | 54675 | 19047 | 48638 |

![Keep-alive versus churn](bench/charts/churn.png)

On one core nginx led churn, 65338 vs 62072. On two cores both blood and nginx used about 194% load CPU, so 64003 vs 62830 is not a clean server ranking — those throughputs are lower bounds on what the servers could do. Node's two-core churn result, 19047, was not generator-bound: load CPU was 89%.

## CPU, memory, size

At 64 connections the servers were usually close to their CPU budget: about 94-99% on one core. On two cores most cells were about 190-199%, with Go's 64 KiB static cell at 173.8%.

![Server CPU](bench/charts/cpu-c64.png)

RSS during the 64-connection cells, excluding Node so the smaller processes are visible:

![RSS without Node](bench/charts/memory-c64-without-node.png)

![RSS including Node](bench/charts/memory-c64.png)

blood-http plaintext RSS was 3252 KiB on one core. nginx was 20736 KiB, Go 14108 KiB, Rust 4832 KiB, Node 111816 KiB. nginx's figure is the sum of master and worker `VmRSS` and therefore double-counts shared pages. Node's RSS also rose across later workloads on the same process, reaching 246412 KiB during the single-core 64 KiB static cell.

Binary or runtime size from the published campaign:

| server | bytes measured |
|---|---:|
| blood | 698784 |
| nginx | 7796464 |
| go | 9888037 |
| node | 153670584 |
| rust | 2035144 |

The Node size is the `node` runtime, not the script.

![Binary size](bench/charts/binary-size.png)

![Binary size without Node](bench/charts/binary-size-without-node.png)

## Soak

60 s of plaintext at 64 connections. RSS change from the first sample to the last:

| server | 1 core delta KiB | 2 core delta KiB |
|---|---:|---:|
| blood | +380 | +296 |
| nginx | 0 | 0 |
| go | +124 | +32 |
| node | +86712 | +148556 |
| rust | +304 | +268 |

![Soak RSS](bench/charts/soak-rss.png)

![Soak RSS without Node](bench/charts/soak-rss-without-node.png)

blood, nginx, Go, and Rust stayed nearly flat. Node RSS climbed through most of the minute and flattened only in the last few seconds: 160.0 MiB at the end of the single-core soak, 351.8 MiB at the end of the two-core soak. A forced-GC check of the Node peer kept heap used near 6 MiB, so this looks like heap growth that the runtime did not return during the soak window, not a byte-per-request leak in the handler. The soak is too short to call Node's RSS stable.

## Correctness

![Response equivalence](bench/charts/correctness.png)

oha and wrk runs used for the tables completed with success rate 1.0. The Blood unit suite has 23 tests. The socket suite has 9 tests.

## Wins and losses

blood-http won single-core plaintext throughput, JSON, POST echo, and the CPU route against this peer set. It also had the smallest measured RSS on the plaintext cell (with the nginx RSS caveat above) and a binary smaller than nginx, Go, and the Node runtime.

At 64 keep-alive connections on one core that is 22 wins and 2 losses out of 24 throughput cells versus the four peers. The two losses are both static-file workloads versus nginx.

nginx won single-core plaintext p99, both static-file workloads, and single-core connection churn. `sendfile` is the likely reason for the 64 KiB static gap: 69256 vs 45630 requests/s on one core. nginx also won two-core plaintext throughput, 314476 vs 308393, with a lower p99, 0.25 ms vs 0.32 ms, on a generator-limited run.

Rust was the closest peer on single-core plaintext latency and CPU throughput. Go and Node trailed the compiled servers on plaintext throughput and used more CPU time per request. Go's large-file tail latency was the worst in the set.

The CPU result is not a general "Blood is faster than Rust" claim. After the xorshift change, one-core CPU throughput was 18390 for blood and 17990 for Rust. nginx is slow on that route because njs interprets the loop.

Two-core JSON and echo wins for blood-http happened while wrk was near its CPU budget, load CPU 195.0% and 193.3%. Those figures are lower bounds on server capacity: the generator was already using almost all of its two cores, so the servers may have been able to serve more.

## Raw files

- `bench/raw/results.json`: oha matrix, including the oha two-core sweep kept for the generator audit
- `bench/raw/wrk-2core.json`: two-core wrk matrix used in the two-core tables
- `bench/raw/soak.json`, `bench/raw/startup.json`, `bench/raw/correctness.json`, `bench/raw/meta.json`
- `bench/charts/`: figures embedded above

`startup.json` still records the 20 ms-poll times and the binary sizes. The times are not quoted as a ranking.

## Reproduce

```sh
./scripts/build.sh
python3 scripts/check-equivalence.py
python3 bench/run.py
python3 bench/run_wrk.py
python3 bench/charts.py
```
