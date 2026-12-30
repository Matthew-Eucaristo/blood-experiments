# blood-chess vs C++, Rust, Stockfish, and Weiss

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares a from-scratch Blood UCI engine with idiomatic ports of the **same algorithm** (C++ and Rust) and with established engines (Stockfish 19, Weiss 2.0). Every timing, size, and match number below is taken from `bench/results.json`. Charts live in `bench/charts/`.

This is an experiment, not a replacement for Stockfish.

## Summary

On this 4-core Xeon guest, Blood's magic-bitboard perft sits **behind** the C++ and Rust ports of the same generator. The five-job geometric mean of `peer / Blood` wall time is **0.903 vs C++** and **0.875 vs Rust**. Above 1 would mean Blood finished sooner. Versus C++ that geomean is still a loss; three of five cells are ties on **this** C++ binary (Kiwipete d4, pos3 d6, Kiwipete d5). Versus Rust every cell is a loss. The previous campaign's C++ geomean was **0.839**; C++ perft medians moved while Blood and Rust stayed about level (see Perft). Do not read 0.903 as a Blood speedup.

Stockfish 19 is an established-engine **reference**, not a same-algorithm comparison. On the two heavy perfts it is several times faster (0.16× startpos d6, 0.13× Kiwipete d5). No perft cell is noisy on this run.

Search (20 positions, depth 11, TT cleared each position): Blood 48.43 s median total, C++ 48.32 s (speedup **0.998×**, tie), Rust 44.42 s (**0.917×**, loss). Node counts are **identical** on all 20 positions (183,378,450). The previous campaign was **0.944× vs C++** on a tree that was not yet identical (ports had a wrong `PST_EG` queen square). Stockfish is a different tree.

Matches at **5+0.05**, 1 thread, Hash 16, concurrency 3, `8moves_v3.pgn` (official-stockfish/books), colours reversed. New PGNs only — not pooled with the previous engine. Blood scored **51.8%** vs Stockfish `UCI_Elo` 2200 over 200 games (logistic **+12 ±49**). That is a toss-up at this calibration, **not a FIDE or CCRL rating**. 200 games vs 1900: 71.8% (+162 ±54). 200 games vs 2500: 37.3% (−91 ±51). **0–40** vs Weiss 2.0 and **0–40** vs full Stockfish 19. 840 games at this TC, 0 illegal moves. The 50% band is still next to `UCI_Elo` 2200.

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

Hostname omitted. Targeting is native on all three same-algorithm programs. objdump of the release binaries: Blood 76 `popcnt` / 160 `tzcnt`; C++ 44 / 81; Rust 32 / 78.

## Methodology

- Pin: `taskset -c 0`. One warmup, then 5 interleaved repeats. Tables use the median. Min/max/IQR in `bench/results.json`.
- ±5% of the median is a tie. A cell is **noisy** if `(max−min)/median > 0.15`.
- Perft and search timing ran on a persistent UCI session. Matches used concurrency 3 on 4 cores with nothing else in the timing campaign.
- Magics are **embedded constants** (SplitMix64 seed `0xC0FFEE_F00D_BEEF`); attack tables are still filled at init from those magics. Same bulk-count. Eval includes material, PST, isolated/doubled/passed pawns, king shield + open file + queen tropism, bishop pair, and mobility, identically in the ports.
- TT lives in the UCI process: it persists between moves, `ucinewgame` clears it, `Hash` recreates it (1 MiB → 65536 entries, 16 MiB → 1048576). Timed searches send `ucinewgame` between positions.
- Reproduce: `BLOOD_TOOLCHAIN=0.0.28 BLOOD_CPU=native python3 tests/correctness.py --heavy` then `python3 bench/run.py`.

What would make this unfair: folding UCI startup into `go perft`, comparing Blood NPS to Stockfish NPS as a win, mixing perft wall time with match Elo on one chart, or quoting a FIDE rating from `UCI_Elo`. Those were avoided.

## Correctness gate

All of this passed after the PST/history/mate-TT fixes, before publishing these numbers:

| Check | Result |
|---|---|
| Wiki perft, six standard positions, including startpos d6 = 119,060,324 and Kiwipete d5 = 193,690,690 | exact |
| Special-rule EPD (19 positions, EP/castle/promo/pins) vs Stockfish 19 | exact |
| Same-algorithm C++/Rust perft node counts | identical |
| Stockfish divide, 40 random reachable positions depth 2 | 0 mismatches |
| Blood unit tests (`blood test --release`) | 29 / 29 |
| Eval identity, 84 positions (Blood = C++ = Rust), including the Qg6 PST_EG square | pass |
| Search node counts, 20-position suite at depth 11 | identical |
| Game-history 2-fold (1.Nf3 Nf6 2.Ng1 Ng8) scored `cp 0` at depth 1 in all three | pass |
| Mate TT store is the inverse of probe (`mate_to_tt`) | pass |
| Make/unmake, Zobrist, FEN round trip, mate-in-one, malformed UCI | pass |
| `stop` during search | pass |
| Hash 1 MiB / 16 MiB entry counts; TT hit on a second search without `ucinewgame`; `ucinewgame` restores the full tree | pass |
| Illegal moves in 840 match games at 5+0.05 (this engine version only) | 0 |

![perft times](bench/charts/perft_times.png)

## Perft wall time

Speedup > 1 means Blood finished sooner. Timed window is `go perft` only. Versus Rust every cell is a loss. Versus C++ two startpos jobs are losses and three are ties **on this C++ binary**.

C++ perft medians moved between the last two campaigns although the move generator did not change: Kiwipete d4 0.113 s → 0.129 s, pos3 d6 0.368 s → 0.424 s, Kiwipete d5 5.268 s → 5.938 s. Blood (0.131 / 0.426 / 6.203 then 0.133 / 0.432 / 6.241) and Rust (0.114 / 0.387 / 5.391 then 0.115 / 0.382 / 5.410) stayed about level. The three C++ ties and the **0.903** geomean therefore depend on this build; the previous campaign's geomean was **0.839**. Cause not asserted.

| Job | Nodes | Blood s | C++ s | Rust s | SF 19 s | vs C++ | vs Rust | vs SF |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| startpos d5 (light) | 4,865,609 | 0.155 | 0.123 | 0.136 | 0.024 | 0.80× loss | 0.88× loss | 0.16× loss |
| startpos d6 (medium) | 119,060,324 | 3.770 | 3.142 | 3.327 | 0.589 | 0.83× loss | 0.88× loss | 0.16× loss |
| Kiwipete d4 | 4,085,603 | 0.133 | 0.129 | 0.115 | 0.019 | 0.97× tie | 0.86× loss | 0.14× loss |
| pos3 d6 | 11,030,083 | 0.432 | 0.424 | 0.382 | 0.096 | 0.98× tie | 0.89× loss | 0.22× loss |
| Kiwipete d5 (heavy) | 193,690,690 | 6.241 | 5.938 | 5.410 | 0.783 | 0.95× tie | 0.87× loss | 0.13× loss |
| **geomean (5 jobs)** | | | | | | **0.903** | **0.875** | not used |

No cell has `(max−min)/median > 0.15`. Kiwipete d5 vs C++ is 0.951×, inside the ±5% tie band.

![perft vs SF](bench/charts/perft_vs_stockfish.png)

![overview](../charts/chess.png)

## Search suite

20 varied positions (wiki perfts plus openings and two K+P endings), Hash 16, **depth 11**, `ucinewgame` between positions, persistent UCI. Blood total ~48 s, well above the 5 s floor. Stockfish is a different program.

| Engine | median total s | per-pos geomean s | median nps | nodes (last rep) | noisy |
|---|---:|---:|---:|---:|---|
| Blood | 48.43 | 0.747 | 3,786,582 | 183,378,450 | no |
| C++ | 48.32 | 0.746 | 3,795,356 | 183,378,450 | no |
| Rust | 44.42 | 0.679 | 4,128,005 | 183,378,450 | no |
| Stockfish 19 | 0.243 | 0.008 | 920,432 | 223,251 | no |

Same-algorithm total-time speedup: vs C++ **0.998×** (tie), vs Rust **0.917×** (loss). The previous campaign was **0.944× vs C++** before the ports' `PST_EG` queen table was corrected. NPS/depth versus Stockfish are not comparable.

Node counts: Blood, C++, and Rust are identical on every suite position at depth 11 (regression in `tests/correctness.py --heavy`). The previous 3-node Kiwipete d6 split was a C++/Rust `PST_EG` queen transcription (`0` on relative squares 17 and 22 where Blood has `5`). Ports now match Blood.

![ttd](bench/charts/search_ttd.png)

![nps](bench/charts/search_nps.png)

![search ports](bench/charts/search_speedup_ports.png)

## Matches

Time control **5+0.05**, 1 thread, Hash 16, concurrency 3, recognised book `8moves_v3.pgn` from official-stockfish/books, colours reversed (`-repeat`). Elo is a logistic transform of WDL at this TC against Stockfish's `UCI_Elo`. **Not a FIDE rating. Not CCRL.** Do not read +12 Elo vs `UCI_Elo` 2200 as “Blood is 2212.”

Scout (40 games) then 200-game matches at 1900 / 2200 / 2500 (crossover still 2200), plus 40 vs Weiss and 40 vs full Stockfish 19. Score-bar 95% intervals on the summary card are binomial `1.96 √(s(1−s)/n)`.

| Opponent | Games | W–D–L | Score | Elo vs opp | 95% | Phase |
|---|---:|---|---:|---:|---:|---|
| Stockfish 19 `UCI_Elo` 1900 | 40 | 33–1–6 | 0.838 | +285 | ±149 | scout |
| Stockfish 19 `UCI_Elo` 2200 | 40 | 22–2–16 | 0.575 | +53 | ±112 | scout |
| Stockfish 19 `UCI_Elo` 2500 | 40 | 8–6–26 | 0.275 | −168 | ±131 | scout |
| Stockfish 19 `UCI_Elo` 2800 | 40 | 1–3–36 | 0.063 | −470 | ±256 | scout |
| Stockfish 19 `UCI_Elo` 1900 | 200 | 143–1–56 | 0.718 | +162 | ±54 | close |
| Stockfish 19 `UCI_Elo` 2200 | 200 | 99–9–92 | 0.518 | +12 | ±49 | close |
| Stockfish 19 `UCI_Elo` 2500 | 200 | 70–9–121 | 0.373 | −91 | ±51 | close |
| Weiss 2.0 | 40 | 0–0–40 | 0.000 | none (zero score) | — | lopsided |
| Stockfish 19 full | 40 | 0–0–40 | 0.000 | none (zero score) | — | lopsided |

The 50% band at this TC still sits next to Stockfish `UCI_Elo` **2200** (51.8%, +12 ±49). 1900 is a plus; 2500 is a minus. 2800, Weiss, and full Stockfish are losses. Zero crashes and zero illegal moves walking 840 games at 5+0.05. These PGNs are from this engine version only.

![elo](bench/charts/match_elo.png)

![wdl](bench/charts/match_wdl.png)

Sample PGN: [bench/pgn/sample.pgn](bench/pgn/sample.pgn).

## Tactics, startup, RSS, size, build

WAC 300 (arasan `wacnew.epd`), 100 ms per position, persistent UCI. `python-chess` `set_epd` for `bm` / `am` opcodes.

| | Blood | C++ | Rust | Stockfish 19 |
|---|---:|---:|---:|---:|
| WAC 300 at 100 ms | 249/300 | — | — | 262/300 |
| UCI startup (median) | 3.37 ms | 14.47 ms | 2.86 ms | 404.4 ms |
| Peak RSS (tree VmHWM, `go depth 8`) | 5.91 MiB | 21.45 MiB | 4.29 MiB | 318 MiB |
| Binary | 538 KiB | 112 KiB | 577 KiB | (official binary) |
| Clean build | 0.889 s | 2.114 s | 1.111 s | — |
| Incremental rebuild | 0.039 s | 0.001 s | 0.014 s | — |

Clean builds: project `.blood` removed and `BLOOD_OBJ_CACHE=0` for Blood; `make clean` / `cargo clean` for the ports. The Blood toolchain store under `~/.blood` is not wiped. Incremental is a no-op rebuild with caches kept. First-campaign 0.024 s was an incremental figure and is not used here. Blood clean 0.889 s (was 0.251 s) still excludes the toolchain store; treat it as this machine's LLVM cost, not a language claim.

Startup is `uci` + `isready` + `quit` on a fresh process. Magics are constants, so Blood/C++/Rust no longer spend ~175–209 ms finding them. Stockfish still loads NNUE.

RSS is process-tree `VmHWM` during `go depth 8` Hash=16, including Blood's search fork. Hash 16 is not fully populated at that depth; these are touched pages. Stockfish also loads NNUE. C++ RSS is higher than the first campaign because Hash 16 is allocated up front.

![tactics](bench/charts/tactics.png)

![startup](bench/charts/startup.png)

![rss](bench/charts/rss.png)

![size](bench/charts/binary_size.png)

![build](bench/charts/build_time.png)

## Profile (Blood hot paths)

`blood profile --release --lines` needs Linux `perf`, which is not installed on this image. Static and alloc profiles:

- Before (second campaign): `eval_side` LoopTrap overflow ×18 in the piece loop; `Board.make` traps; kiwi d5 persistent `go perft` median **6.248 s**.
- Changes (algorithm-identical in the ports where it matters): `@overflow(wrap)` on eval/make/unmake/movegen; `@inline(always)` on `pack_move`, `kind_is_*`, `MoveList.push`, attacks, `place`/`clear_sq`; hoist pawn bitboards in `eval_side`; stop-flag poll every 2048 nodes.
- After that wrap (still the second campaign): `eval_side` overflow traps gone (bounds traps remain on table indexes); kiwi d5 median **6.163 s** (~1.4%, inside the noise band of some cells). This run's published kiwi d5 is **6.241 s**. Perft barely uses eval; the wrap is aimed at search. Alloc profile of `go perft 5`: 36 allocs / 19 MiB, almost all TT (16 MiB) and attack tables (2 MiB) at init — not the perft loop.

## Wins and losses (plain)

**Losses:** startpos d5/d6 perft vs C++ and every same-algorithm perft vs Rust; both heavy perfts vs Stockfish; search suite vs Rust (0.917×); 0–40 Weiss; 0–40 full Stockfish; 37% vs `UCI_Elo` 2500; 6% vs 2800; WAC 249/300.

**Wins:** toss-up vs Stockfish `UCI_Elo` 2200 at 5+0.05 (51.8%, +12 ±49, 200 games); 72% vs 1900; UCI startup 3.4 ms after embedding magics (was ~209 ms); smaller RSS than Stockfish; wiki/EPD/divide/Hash/eval/search-tree correctness.

**Noisy:** none on this run.

**Ties:** Kiwipete d4, pos3 d6, and Kiwipete d5 perft vs C++ **on this C++ binary** (previous campaign: all five vs C++ were losses, geomean 0.839); search suite vs C++ (0.998×; was 0.944× before the ports' eval table was corrected).

## Known gaps

- No NNUE, no SMP, no tablebases, no Chess960, no ponder.
- Search uses 2-fold draws (including the current position), not FIDE 3-fold. Game-history hashes reset on irreversible moves; the 512-slot stack keeps the newest hashes and leaves 64 ply of search room.
- `blood profile --lines` was not collected (`perf` missing).
- Blood clean build 0.889 s still excludes the toolchain store under `~/.blood`.
- Weiss was built without PGO. Stockfish is the official universal binary, not a native-only compile of SF sources.
- clang++ 18 in this image cannot compile the C++ port (`algorithm` header missing); g++ 13.3.0 was used.

## What changed from the first published run

| Item | First run | This run | Why |
|---|---|---|---|
| Perft timing | whole process, including ~200 ms magic search | persistent UCI, `go perft` only | startup was dominating light jobs and Stockfish cells |
| Magics | found at init | embedded constants | startup; perft still fills attack tables from magics |
| Search | startpos depth 8, ~38 ms | 20 positions, depth 11, 48.43 s Blood | 38 ms is too short; need ≥5 s and equal-node checks |
| Matches | 16 games, 12-line book, 0.8+0.08, ±215 Elo | 8moves_v3, 5+0.05, 200 games near 50%, conc 3 | 16 games said nothing |
| Tactics | 20 mixed positions | WAC 300 at 100 ms | previous suite had ambiguous `bm` |
| Build | 0.024 s cached | **0.889 s** clean + 0.039 s incremental | cached rebuild is not a clean figure; 0.251 s was the second campaign |
| Eval | PST + pawns/king/mobility | same plus bishop pair, king open file, queen tropism | brief asked for structure, king safety, mobility |
| TT | new table per `go` | persists in-game, `ucinewgame` clears, Hash resizes | required UCI behaviour |
| Summary card | empty-ish text | bar charts: perft, search, match scores with binomial 95% bars | publishable figure |
| Compilers | rustc 1.83 | rustc 1.101, g++ 13.3, `BLOOD_CPU=native` | parity |
| Search tree | Blood extra nodes on 13/20 (PST_EG queen 0 vs 5) | identical 20×d11 | ports now match Blood |
| Game history | current position only | reversible UCI moves into search | 2-fold of a game position is a draw |
| Mate TT | probe adjusted, store raw | `mate_to_tt` inverse of `mate_score` | ply-correct mates from TT |

## Charts

Non-overlapping figures in `bench/charts/`: `summary-card.png`, `perft_times.png`, `perft_speedup_ports.png`, `perft_vs_stockfish.png`, `search_ttd.png`, `search_nps.png`, `search_speedup_ports.png`, `match_elo.png`, `match_wdl.png`, `tactics.png`, `startup.png`, `rss.png`, `binary_size.png`, `build_time.png`, `build_time_incremental.png`. Root overview: `../charts/chess.png` from `python3 scripts/chess_overview_chart.py` (committed JSON only).
