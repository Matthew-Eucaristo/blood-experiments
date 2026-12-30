# blood-chess vs C++, Rust, Stockfish, and Weiss

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares a from-scratch Blood UCI engine with idiomatic ports of the **same algorithm** (C++ and Rust) and with established engines (Stockfish 19, Weiss 2.0). Every timing, size, and match number below is taken from `bench/results.json`. Charts live in `bench/charts/`.

This is an experiment, not a replacement for Stockfish.

## Summary

On this 4-core Xeon guest, Blood's magic-bitboard perft sits **behind** the C++ and Rust ports of the same generator. The five-job geometric mean of `peer / Blood` wall time is **0.842 vs C++** and **0.900 vs Rust**. Above 1 would mean Blood finished sooner. Every same-algorithm perft cell is a loss (≥5% slower than the peer).

Stockfish 19 is an established-engine **reference**, not a same-algorithm comparison. On the two heavy perfts (startpos depth 6, Kiwipete depth 5) it is several times faster (0.25× and 0.19×). Light Stockfish perft cells are marked noisy.

Search: Blood, C++, and Rust visit **91,477 nodes** to depth 8 on startpos (identical kernel). C++ is faster on that kernel (speedup 0.74×, noisy); Rust is 0.88×. Stockfish reaches depth 8 in 3 ms with 2,712 nodes — a different tree. **Do not read NPS or time-to-depth versus Stockfish as a like-for-like win.**

Matches at 0.8s+0.08, 1 thread, Hash 16 MiB, colours reversed: Blood scored 15–0–1 vs Stockfish `UCI_Elo` 1320, 12–1–3 vs 1600, and 12–1–3 vs 1900. Error bars are huge (±215 to ±352 Elo) on 16-game samples. Blood lost **0–12** to Weiss 2.0 and **0–8** to full-strength Stockfish 19. Elo numbers are tied to Stockfish's `UCI_Elo` calibration and this time control, not FIDE or CCRL.

![hero](bench/charts/summary-card.png)

![perft ports](bench/charts/perft_speedup_ports.png)

## How to read the numbers

| Term | Meaning |
|---|---|
| median s | Median wall time of the process on a pinned core |
| speedup | `peer_median / blood_median`. Above 1 means Blood finished sooner |
| win / tie / loss | speedup ≥ 1.05 / 0.95 < speedup < 1.05 / ≤ 0.95 |
| bulk-count | At perft depth 1, return the legal-move count without walking into leaves. Blood, C++, and Rust do this. Stockfish 19 `go perft` also bulk-counts |
| NPS / depth | Not comparable across engines with different search and evaluation |
| RSS | Child `/proc/<pid>/status` `VmHWM` (KiB → MiB as KiB/1024). Not `wait4` `ru_maxrss` |
| Elo | Logistic difference from WDL at this TC. 95% bars. Not FIDE, not CCRL |

## Machine

| Item | Value |
|---|---|
| OS | Linux 6.12.120+ x86_64 |
| CPU | Intel(R) Xeon(R) Processor |
| Cores | 4 |
| RAM | MemTotal: 16387336 kB |
| Blood | blood 0.0.28 (#de7e0ab5, store vintage #b6a0044a) |
| C++ | g++ 13.3.0, `-O3 -DNDEBUG -std=c++17 -pthread -march=native` |
| Rust | rustc 1.83.0, `CARGO_INCREMENTAL=0 RUSTFLAGS=-C target-cpu=native cargo build --release` |
| Stockfish | Stockfish 19 linux x86-64-universal (official release) |
| Weiss | 2.0, `gcc -O3 -flto -march=native` (PGO skipped: `-Werror` in bundled pyrrhic) |
| fastchess | alpha 1.8.3 |
| Python | 3.12.3 + python-chess 1.11.2 |

clang++ is not used. Hostname omitted.

## Methodology

- Pin: `taskset -c 0`. One warmup, then 5 repeats (7 for noisy Stockfish perft cells and C++ search). Tables use the median. Min/max/IQR in `bench/results.json`.
- ±5% of the median is a tie. A cell is **noisy** if `(max−min)/median > 0.15`.
- Perft, search timing, and matches did not run in parallel. Matches used `concurrency=1`.
- Same magics (SplitMix64 seed `0xC0FFEE_F00D_BEEF`), same bulk-count, same eval and search kernel in Blood/C++/Rust. Node counts matched on every timed perft and on the depth-8 search kernel (91,477 nodes).
- Reproduce: `python3 tests/correctness.py --heavy` then `python3 bench/run.py`.

What would make this unfair: comparing Blood NPS to Stockfish NPS as a win, mixing perft wall time with match Elo on one chart, or running matches while timing. Those were avoided.

## Correctness gate

All of this passed before any speed claim:

| Check | Result |
|---|---|
| Wiki perft, six standard positions, including startpos d6 = 119,060,324 and Kiwipete d5 = 193,690,690 | exact |
| Special-rule EPD (19 positions, EP/castle/promo/pins) vs Stockfish 19 | exact |
| Same-algorithm C++/Rust perft node counts | identical |
| Stockfish divide, 50 random reachable positions depth 2 + 20 depth 3 | 0 mismatches |
| Blood unit tests (`blood test --release`) | 21 / 21 |
| Make/unmake, Zobrist, FEN round trip, mate-in-one, malformed UCI | pass |
| `stop` during search | pass |
| Illegal moves in 68 match games | 0 |

![perft times](bench/charts/perft_times.png)

## Perft wall time

Speedup > 1 means Blood finished sooner. All five same-algorithm jobs are losses versus C++ and versus Rust.

| Job | Nodes | Blood s | C++ s | Rust s | SF 19 s | vs C++ | vs Rust | vs SF |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| startpos d5 (light) | 4,865,609 | 0.377 | 0.309 | 0.340 | 0.439 * | 0.82× loss | 0.90× loss | 1.16× * |
| startpos d6 (medium) | 119,060,324 | 4.058 | 3.223 | 3.770 | 1.018 | 0.79× loss | 0.93× loss | 0.25× loss |
| Kiwipete d4 | 4,085,603 | 0.342 | 0.318 | 0.314 | 0.434 * | 0.93× loss | 0.92× loss | 1.27× * |
| pos3 d6 | 11,030,083 | 0.665 | 0.569 | 0.596 | 0.514 * | 0.86× loss | 0.90× loss | 0.77× * |
| Kiwipete d5 (heavy) | 193,690,690 | 6.648 | 5.425 | 5.697 | 1.237 | 0.82× loss | 0.86× loss | 0.19× loss |
| **geomean (5 jobs)** | | | | | | **0.842** | **0.900** | not used |

\* Stockfish light / Kiwipete d4 / pos3 d6 ranges exceed 15% of the median after extra warmup. Marked noisy. Not used as headlines.

![perft vs SF](bench/charts/perft_vs_stockfish.png)

![overview](../charts/chess.png)

## Search kernel

Startpos, Hash 16, depth 8, waited for `bestmove`. Blood/C++/Rust nodes are identical (91,477). Stockfish is a different program.

| Engine | median s | median nps | nodes | noisy |
|---|---:|---:|---:|---|
| Blood | 0.0383 | 2,472,351 | 91,477 | no |
| C++ | 0.0284 | 4,356,047 | 91,477 | yes (one slow outlier) |
| Rust | 0.0339 | 3,659,080 | 91,477 | no |
| Stockfish 19 | 0.0032 | 904,000 | 2,712 | no |

Same-algorithm TTD speedup: vs C++ **0.74×** (loss, noisy), vs Rust **0.88×** (loss). Stockfish TTD is not comparable.

![ttd](bench/charts/search_ttd.png)

![nps](bench/charts/search_nps.png)

![search ports](bench/charts/search_speedup_ports.png)

## Matches

Time control **0.8s + 0.08s**, 1 thread, Hash 16, `concurrency=1`, 12-line EPD book with colours reversed (`-repeat`). Elo is a logistic transform of WDL at this TC against Stockfish's `UCI_Elo` (1320–3190). **Not a FIDE rating. Not CCRL.**

| Opponent | Games | W–D–L | Elo vs opp | 95% | Crashes | Time forfeits |
|---|---:|---|---:|---:|---:|---:|
| Stockfish 19 `UCI_Elo` 1320 | 16 | 15–0–1 | +470 | ±352 | 0 | 0 |
| Stockfish 19 `UCI_Elo` 1600 | 16 | 12–1–3 | +221 | ±215 | 0 | 0 |
| Stockfish 19 `UCI_Elo` 1900 | 16 | 12–1–3 | +221 | ±215 | 0 | 0 |
| Weiss 2.0 | 12 | 0–0–12 | none (zero score) | — | 0 | 0 |
| Stockfish 19 full | 8 | 0–0–8 | none (zero score) | — | 0 | 0 |

1600 and 1900 landed on the same 12–1–3 by chance; the PGNs differ. Both 95% intervals include values near zero — 16 games cannot separate those two levels. The losses to Weiss and full Stockfish are the headline on strength: this engine is not in their class.

Illegal moves walking 68 games with python-chess: **0**.

![elo](bench/charts/match_elo.png)

![wdl](bench/charts/match_wdl.png)

Sample PGN: [bench/pgn/sample.pgn](bench/pgn/sample.pgn).

## Tactics, startup, RSS, size, build

20-position suite, 200 ms each, persistent UCI (not `quit` in the same stdin batch). Several `bm` lists are narrow opening moves, so Stockfish 19 at 200 ms is 14/20 rather than 20/20.

| | Blood | C++ | Rust | Stockfish 19 |
|---|---:|---:|---:|---:|
| Tactics 200 ms | 13/20 | — | — | 14/20 |
| UCI startup (median) | 209.2 ms | 175.2 ms | 196.9 ms | 416.3 ms |
| Peak RSS (VmHWM) | 6.57 MiB | 5.83 MiB | 4.38 MiB | 318 MiB |
| Binary | 534 KiB | 106 KiB | 537 KiB | (official binary) |
| Build | 0.024 s † | 2.12 s | 1.19 s ‡ | — |

† Package rebuild; Blood toolchain cache not deleted. Magic tables are found at process start, which dominates the ~200 ms UCI startup (not a 0.5 ms empty-main figure).
‡ `cargo clean` then `--release`; crates.io already downloaded.

RSS is child `/proc/<pid>/status` `VmHWM`, walking Blood's search fork so the parent-only figure is not used. Hash 16 is not fully populated at depth 6; these are touched pages, not the reserved 16 MiB mapping. Stockfish also loads NNUE.

![tactics](bench/charts/tactics.png)

![startup](bench/charts/startup.png)

![rss](bench/charts/rss.png)

![size](bench/charts/binary_size.png)

![build](bench/charts/build_time.png)

## Wins and losses (plain)

**Losses:** every same-algorithm perft vs C++ and vs Rust; both heavy perfts vs Stockfish; search kernel vs C++ and vs Rust; 0–12 Weiss; 0–8 full Stockfish; tactics not 20/20; startup slower than the C++ port because magics are found at init.

**Wins:** 15–0–1 vs Stockfish `UCI_Elo` 1320 at this TC (error bar still huge); smaller RSS than Stockfish; wiki/EPD/divide correctness.

**Noisy:** Stockfish startpos d5, Kiwipete d4, pos3 d6 perft; C++ depth-8 search wall time.

## Known gaps

- No NNUE, no SMP, no tablebases, no Chess960, no ponder.
- Evaluation is a short handwritten PST. Tactical misses at 200 ms are mostly that, plus a few poorly specified `bm` lines.
- Magic finding at startup (~200 ms) is paid on every process.
- Match samples are small. Elo error bars of ±200–350 Elo mean the 1600/1900 results are not a rating.
- Weiss was built without PGO (`-Werror` in bundled pyrrhic). Stockfish is the official universal binary, not a native-only compile of SF sources.

## Charts

Non-overlapping figures in `bench/charts/`: `summary-card.png`, `perft_times.png`, `perft_speedup_ports.png`, `perft_vs_stockfish.png`, `search_ttd.png`, `search_nps.png`, `search_speedup_ports.png`, `match_elo.png`, `match_wdl.png`, `tactics.png`, `startup.png`, `rss.png`, `binary_size.png`, `build_time.png`. Root overview: `../charts/chess.png` from `python3 scripts/chess_overview_chart.py` (committed JSON only).
