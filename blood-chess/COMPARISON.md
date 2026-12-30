# blood-chess vs C++, Rust, Stockfish, and Weiss

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares a from-scratch Blood UCI engine with idiomatic ports of the **same algorithm** (C++ and Rust) and with established engines (Stockfish 19, Weiss 2.0). Every timing, size, and match number below is taken from `bench/results.json`. Charts live in `bench/charts/`.

This is an experiment, not a replacement for Stockfish.

## Summary

On this 4-core Xeon guest, Blood's magic-bitboard perft sits **behind** the C++ and Rust ports of the same generator. The five-job geometric mean of `peer / Blood` wall time is **0.839 vs C++** and **0.882 vs Rust**. Above 1 would mean Blood finished sooner. Every same-algorithm perft cell is a loss (≥5% slower than the peer).

Stockfish 19 is an established-engine **reference**, not a same-algorithm comparison. On the two heavy perfts it is several times faster (0.16× startpos d6, 0.13× Kiwipete d5). The Stockfish startpos-d5 cell is marked noisy.

Search (20 positions, depth 11, TT cleared each position): Blood 47.65 s median total, C++ 44.96 s (speedup **0.944×**, loss), Rust 44.51 s (**0.934×**, loss). Node counts match on startpos through depth 8; they do **not** match on every suite position (Kiwipete diverges from depth 6: 224,117 vs 224,114 with the same score and PV). C++ and Rust match each other. Stockfish is a different tree.

Matches at **5+0.05**, 1 thread, Hash 16, concurrency 3, `8moves_v3.pgn` (official-stockfish/books), colours reversed. Blood scored **52.5%** vs Stockfish `UCI_Elo` 2200 over 200 games (logistic **+17 ±51**). That is a toss-up at this calibration, **not a FIDE or CCRL rating**. 200 games vs 1900: 73.3% (+175 ±56). 200 games vs 2500: 28.0% (−164 ±58). **0–40** vs Weiss 2.0 and **0–40** vs full Stockfish 19. 840 games at this TC, 0 illegal moves.

![hero](bench/charts/summary-card.png)

![perft ports](bench/charts/perft_speedup_ports.png)

## How to read the numbers

| Term | Meaning |
|---|---|
| median s | Median of the timed window on a pinned core (`taskset -c 0`) |
| speedup | `peer_median / blood_median`. Above 1 means Blood finished sooner |
| win / tie / loss | speedup ≥ 1.05 / 0.95 < speedup < 1.05 / ≤ 0.95 |
| bulk-count | At perft depth 1, return the legal-move count without walking into leaves. Blood, C++, and Rust do this. Stockfish 19 `go perft` also bulk-counts |
| NPS / depth | Not comparable across engines with different search and evaluation |
| RSS | Process-tree `/proc/<pid>/status` `VmHWM` (KiB → MiB as KiB/1024). Not `wait4` `ru_maxrss` |
| Elo | Logistic difference from WDL at this TC. 95% bars. Not FIDE, not CCRL |
| timed window | Persistent UCI: start once, `readyok`, then time only `go perft` / `go depth` until completion. Startup is a separate table |

## Machine

| Item | Value |
|---|---|
| OS | Linux 6.12.120+ x86_64 |
| CPU | Intel(R) Xeon(R) Processor |
| Cores | 4 |
| RAM | MemTotal: 16387336 kB |
| Blood | blood 0.0.28 (#de7e0ab5, store vintage #b6a0044a), `BLOOD_CPU=native` (docs: default is x86-64-v3; `native` for this CPU) |
| C++ | g++ 13.3.0, `-O3 -DNDEBUG -std=c++17 -pthread -march=native`. clang++ 18 is present but missing libstdc++ headers in this image |
| Rust | rustc 1.101.0 (current stable), `CARGO_INCREMENTAL=0 RUSTFLAGS=-C target-cpu=native cargo build --release` |
| Stockfish | Stockfish 19 linux x86-64-universal (official release) |
| Weiss | 2.0, `gcc -O3 -flto -march=native` (PGO skipped: `-Werror` in bundled pyrrhic) |
| fastchess | alpha 1.8.3 |
| Python | 3.12.3 + python-chess 1.11.2 |

Hostname omitted. Targeting is native on all three same-algorithm programs. objdump of the release binaries: Blood 78 `popcnt` / 160 `tzcnt`; C++ 40 / 81; Rust 29 / 78.

## Methodology

- Pin: `taskset -c 0`. One warmup, then 5 interleaved repeats. Tables use the median. Min/max/IQR in `bench/results.json`.
- ±5% of the median is a tie. A cell is **noisy** if `(max−min)/median > 0.15`.
- Perft and search timing ran on a persistent UCI session. Matches used concurrency 3 on 4 cores with nothing else in the timing campaign.
- Magics are **embedded constants** (SplitMix64 seed `0xC0FFEE_F00D_BEEF`); attack tables are still filled at init from those magics. Same bulk-count. Eval includes material, PST, isolated/doubled/passed pawns, king shield + open file + queen tropism, bishop pair, and mobility, identically in the ports.
- TT lives in the UCI process: it persists between moves, `ucinewgame` clears it, `Hash` recreates it (1 MiB → 65536 entries, 16 MiB → 1048576). Timed searches send `ucinewgame` between positions.
- Reproduce: `BLOOD_TOOLCHAIN=0.0.28 BLOOD_CPU=native python3 tests/correctness.py --heavy` then `python3 bench/run.py`.

What would make this unfair: folding UCI startup into `go perft`, comparing Blood NPS to Stockfish NPS as a win, mixing perft wall time with match Elo on one chart, or quoting a FIDE rating from `UCI_Elo`. Those were avoided.

## Correctness gate

All of this passed after the magics/eval/TT changes, before publishing these numbers:

| Check | Result |
|---|---|
| Wiki perft, six standard positions, including startpos d6 = 119,060,324 and Kiwipete d5 = 193,690,690 | exact |
| Special-rule EPD (19 positions, EP/castle/promo/pins) vs Stockfish 19 | exact |
| Same-algorithm C++/Rust perft node counts | identical |
| Stockfish divide, 40 random reachable positions depth 2 + 20 depth 3 | 0 mismatches |
| Blood unit tests (`blood test --release`) | 22 / 22 |
| Make/unmake, Zobrist, FEN round trip, mate-in-one, malformed UCI | pass |
| `stop` during search | pass |
| Hash 1 MiB / 16 MiB entry counts; TT hit on a second search without `ucinewgame`; `ucinewgame` restores the full tree | pass |
| Illegal moves in 840 match games at 5+0.05 | 0 |

![perft times](bench/charts/perft_times.png)

## Perft wall time

Speedup > 1 means Blood finished sooner. Timed window is `go perft` only. All five same-algorithm jobs are losses versus C++ and versus Rust.

| Job | Nodes | Blood s | C++ s | Rust s | SF 19 s | vs C++ | vs Rust | vs SF |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| startpos d5 (light) | 4,865,609 | 0.155 | 0.125 | 0.135 | 0.024 * | 0.81× loss | 0.88× loss | 0.16× * |
| startpos d6 (medium) | 119,060,324 | 3.783 | 3.072 | 3.335 | 0.591 | 0.81× loss | 0.88× loss | 0.16× loss |
| Kiwipete d4 | 4,085,603 | 0.131 | 0.113 | 0.114 | 0.019 | 0.86× loss | 0.88× loss | 0.14× loss |
| pos3 d6 | 11,030,083 | 0.426 | 0.368 | 0.387 | 0.096 | 0.86× loss | 0.91× loss | 0.23× loss |
| Kiwipete d5 (heavy) | 193,690,690 | 6.203 | 5.268 * | 5.391 | 0.791 | 0.85× * | 0.87× loss | 0.13× loss |
| **geomean (5 jobs)** | | | | | | **0.839** | **0.882** | not used |

\* Stockfish startpos d5 and C++ Kiwipete d5 ranges exceed 15% of the median. Marked noisy. The C++ heavy cell is still a loss even at the fast end of its range.

![perft vs SF](bench/charts/perft_vs_stockfish.png)

![overview](../charts/chess.png)

## Search suite

20 varied positions (wiki perfts plus openings and two K+P endings), Hash 16, **depth 11**, `ucinewgame` between positions, persistent UCI. Blood total ~48 s, well above the 5 s floor. Stockfish is a different program.

| Engine | median total s | per-pos geomean s | median nps | nodes (last rep) | noisy |
|---|---:|---:|---:|---:|---|
| Blood | 47.65 | 0.729 | 3,848,643 | 183,378,450 | no |
| C++ | 44.96 | 0.688 | 4,068,570 | 182,921,146 | no |
| Rust | 44.51 | 0.699 | 4,109,285 | 182,921,146 | no |
| Stockfish 19 | 0.244 | 0.008 | 914,283 | 223,251 | no |

Same-algorithm total-time speedup: vs C++ **0.944×** (loss), vs Rust **0.934×** (loss). NPS/depth versus Stockfish are not comparable.

Node counts: C++ and Rust are identical on every position. Blood matches them on startpos (and several others) and is higher on 13/20 positions. The first split is Kiwipete at depth 6 (224,117 vs 224,114) with the same score and PV; Zobrist hashes of the roots match; the gap remains with TT stores disabled. This is a remaining same-algorithm gap, not a headline win.

![ttd](bench/charts/search_ttd.png)

![nps](bench/charts/search_nps.png)

![search ports](bench/charts/search_speedup_ports.png)

## Matches

Time control **5+0.05**, 1 thread, Hash 16, concurrency 3, recognised book `8moves_v3.pgn` from official-stockfish/books, colours reversed (`-repeat`). Elo is a logistic transform of WDL at this TC against Stockfish's `UCI_Elo`. **Not a FIDE rating. Not CCRL.** Do not read +17 Elo vs `UCI_Elo` 2200 as “Blood is 2217.”

Scout (40 games) then 200-game matches at 1900 / 2200 / 2500, plus 40 vs Weiss and 40 vs full Stockfish 19.

| Opponent | Games | W–D–L | Score | Elo vs opp | 95% | Phase |
|---|---:|---|---:|---:|---:|---|
| Stockfish 19 `UCI_Elo` 1900 | 40 | 26–1–13 | 0.662 | +117 | ±115 | scout |
| Stockfish 19 `UCI_Elo` 2200 | 40 | 22–2–16 | 0.575 | +53 | ±112 | scout |
| Stockfish 19 `UCI_Elo` 2500 | 40 | 8–5–27 | 0.263 | −179 | ±132 | scout |
| Stockfish 19 `UCI_Elo` 2800 | 40 | 1–4–35 | 0.075 | −436 | ±238 | scout |
| Stockfish 19 `UCI_Elo` 1900 | 200 | 142–9–49 | 0.733 | +175 | ±56 | close |
| Stockfish 19 `UCI_Elo` 2200 | 200 | 95–20–85 | 0.525 | +17 | ±51 | close |
| Stockfish 19 `UCI_Elo` 2500 | 200 | 43–26–131 | 0.280 | −164 | ±58 | close |
| Weiss 2.0 | 40 | 0–0–40 | 0.000 | none (zero score) | — | lopsided |
| Stockfish 19 full | 40 | 0–0–40 | 0.000 | none (zero score) | — | lopsided |

The 50% band at this TC sits next to Stockfish `UCI_Elo` **2200** (52.5%, +17 ±51). 1900 is a plus; 2500 is a minus. 2800, Weiss, and full Stockfish are losses. Zero crashes and zero illegal moves walking 840 games at 5+0.05.

![elo](bench/charts/match_elo.png)

![wdl](bench/charts/match_wdl.png)

Sample PGN: [bench/pgn/sample.pgn](bench/pgn/sample.pgn).

## Tactics, startup, RSS, size, build

WAC 300 (arasan `wacnew.epd`), 100 ms per position, persistent UCI. `python-chess` `set_epd` for `bm` / `am` opcodes.

| | Blood | C++ | Rust | Stockfish 19 |
|---|---:|---:|---:|---:|
| WAC 300 at 100 ms | 249/300 | — | — | 257/300 |
| UCI startup (median) | 3.53 ms | 16.78 ms | 3.11 ms | 421.4 ms |
| Peak RSS (tree VmHWM, `go depth 8`) | 5.84 MiB | 21.41 MiB | 4.27 MiB | 318 MiB |
| Binary | 530 KiB | 107 KiB | 574 KiB | (official binary) |
| Clean build | 0.251 s | 2.047 s | 1.159 s | — |
| Incremental rebuild | 0.038 s | 0.001 s | 0.014 s | — |

Clean builds: project `.blood` removed and `BLOOD_OBJ_CACHE=0` for Blood; `make clean` / `cargo clean` for the ports. The Blood toolchain store under `~/.blood` is not wiped. Incremental is a no-op rebuild with caches kept. First-campaign 0.024 s was an incremental figure and is not used here.

Startup is `uci` + `isready` + `quit` on a fresh process. Magics are constants, so Blood/C++/Rust no longer spend ~175–209 ms finding them. Stockfish still loads NNUE.

RSS is process-tree `VmHWM` during `go depth 8` Hash=16, including Blood's search fork. Hash 16 is not fully populated at that depth; these are touched pages. Stockfish also loads NNUE. C++ RSS is higher than the first campaign because Hash 16 is allocated up front.

![tactics](bench/charts/tactics.png)

![startup](bench/charts/startup.png)

![rss](bench/charts/rss.png)

![size](bench/charts/binary_size.png)

![build](bench/charts/build_time.png)

## Profile (Blood hot paths)

`blood profile --release --lines` needs Linux `perf`, which is not installed on this image. Static and alloc profiles:

- Before: `eval_side` LoopTrap overflow ×18 in the piece loop; `Board.make` traps; kiwi d5 persistent `go perft` median **6.248 s**.
- Changes (algorithm-identical in the ports where it matters): `@overflow(wrap)` on eval/make/unmake/movegen; `@inline(always)` on `pack_move`, `kind_is_*`, `MoveList.push`, attacks, `place`/`clear_sq`; hoist pawn bitboards in `eval_side`; stop-flag poll every 2048 nodes.
- After: `eval_side` overflow traps gone (bounds traps remain on table indexes); kiwi d5 median **6.163 s** (~1.4%, inside the noise band of some cells). Perft barely uses eval; the wrap is aimed at search. Alloc profile of `go perft 5`: 36 allocs / 19 MiB, almost all TT (16 MiB) and attack tables (2 MiB) at init — not the perft loop.

## Wins and losses (plain)

**Losses:** every same-algorithm perft vs C++ and vs Rust; both heavy perfts vs Stockfish; search suite vs C++ and vs Rust; 0–40 Weiss; 0–40 full Stockfish; 28% vs `UCI_Elo` 2500; 7.5% vs 2800; WAC 249/300; Blood search node counts not identical to the ports on 13/20 suite positions.

**Wins:** toss-up vs Stockfish `UCI_Elo` 2200 at 5+0.05 (52.5%, +17 ±51, 200 games); 73% vs 1900; UCI startup 3.5 ms after embedding magics (was ~209 ms); smaller RSS than Stockfish; wiki/EPD/divide/Hash correctness.

**Noisy:** Stockfish startpos d5 perft; C++ Kiwipete d5 perft.

**Ties:** none on the same-algorithm perft or search-suite speedups (all outside ±5%).

## Known gaps

- No NNUE, no SMP, no tablebases, no Chess960, no ponder.
- Search node counts are not identical Blood vs C++/Rust on every position (Kiwipete from depth 6). Scores and PVs still match on the probed lines. Hashes match. This is not claimed as a same-tree search kernel on the full suite.
- `blood profile --lines` was not collected (`perf` missing).
- Blood clean build 0.251 s still looks fast vs a cold LLVM; project caches were removed, the toolchain store was not.
- Weiss was built without PGO. Stockfish is the official universal binary, not a native-only compile of SF sources.
- clang++ 18 in this image cannot compile the C++ port (`algorithm` header missing); g++ 13.3.0 was used.

## What changed from the first published run

| Item | First run | This run | Why |
|---|---|---|---|
| Perft timing | whole process, including ~200 ms magic search | persistent UCI, `go perft` only | startup was dominating light jobs and Stockfish cells |
| Magics | found at init | embedded constants | startup; perft still fills attack tables from magics |
| Search | startpos depth 8, ~38 ms | 20 positions, depth 11, ~48 s Blood | 38 ms is too short; need ≥5 s and equal-node checks |
| Matches | 16 games, 12-line book, 0.8+0.08, ±215 Elo | 8moves_v3, 5+0.05, 200 games near 50%, conc 3 | 16 games said nothing |
| Tactics | 20 mixed positions | WAC 300 at 100 ms | previous suite had ambiguous `bm` |
| Build | 0.024 s cached | 0.251 s clean + 0.038 s incremental | cached rebuild is not a clean figure |
| Eval | PST + pawns/king/mobility | same plus bishop pair, king open file, queen tropism | brief asked for structure, king safety, mobility |
| TT | new table per `go` | persists in-game, `ucinewgame` clears, Hash resizes | required UCI behaviour |
| Summary card | empty-ish text | bar charts: perft, search, match scores with error bars | publishable figure |
| Compilers | rustc 1.83 | rustc 1.101, g++ 13.3, `BLOOD_CPU=native` | parity |

## Charts

Non-overlapping figures in `bench/charts/`: `summary-card.png`, `perft_times.png`, `perft_speedup_ports.png`, `perft_vs_stockfish.png`, `search_ttd.png`, `search_nps.png`, `search_speedup_ports.png`, `match_elo.png`, `match_wdl.png`, `tactics.png`, `startup.png`, `rss.png`, `binary_size.png`, `build_time.png`, `build_time_incremental.png`. Root overview: `../charts/chess.png` from `python3 scripts/chess_overview_chart.py` (committed JSON only).
