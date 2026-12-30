# blood-chess

An experimental [UCI](https://backscattering.de/chess/uci/) chess engine written from scratch in [Blood](https://blood-lang.org) 0.0.28 (`anomalyco/blood`). It exists to see what a bitboard engine, a magic move generator, and a small alpha-beta search look like in a young systems language, measured honestly against a C++ port and a Rust port of the **same algorithm**, and against Stockfish as an established-engine reference.

This is not a replacement for Stockfish. It has no neural network, no tablebases, no SMP search, and a handwritten evaluation. The programs in `peers/` implement the same generator, magics, perft, eval, and search kernel. Stockfish is stronger and more complete; treat NPS and search depth versus Stockfish as different programs doing different work.

Part of [blood-experiments](../README.md). Full tables: [COMPARISON.md](COMPARISON.md).

## Quick start

This project is pinned to **Blood 0.0.28**. From a newer Blood already on `PATH`, download the pin with `blood toolchain install 0.0.28`.

```sh
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.28
export PATH="$HOME/.blood/bin:$PATH"
blood --version    # expect 0.0.28
```

Build from this directory. A newer `blood` on PATH will refuse the 0.0.28 pin unless you set `BLOOD_TOOLCHAIN=0.0.28`. `blood build` without `--dev` is a release build; `--release` is spelled out to match the published binary.

```sh
BLOOD_TOOLCHAIN=0.0.28 BLOOD_CPU=native blood build --release -o blood-chess
BLOOD_TOOLCHAIN=0.0.28 BLOOD_CPU=native blood test
echo -e 'uci\nposition startpos\ngo depth 8\nquit' | ./blood-chess
```

UCI: `position`, `go` (`depth`, `nodes`, `movetime`, `wtime`/`btime`/`inc`, `perft`), `stop` (works during search), `Hash`, `ucinewgame`, `isready`, `quit`, plus a deterministic `bench` command.

Peers (same algorithm):

```sh
bash scripts/build.sh
python3 tests/correctness.py --heavy
```

## What it implements

- Bitboards, magic sliding attacks (embedded constants; SplitMix64 seed `0xC0FFEE_F00D_BEEF`)
- Castling, en passant, promotion, 50-move, repetition, insufficient material
- Search: iterative deepening, PVS, quiescence, TT, MVV-LVA / killers / history, null move, LMR, time management
- Handwritten eval: material, PST, isolated/doubled/passed pawns, king shield, mobility
- Single-threaded search (`stop` is handled on a forked search task)

Not implemented: NNUE, Syzygy, ponder, Chess960, multi-PV, or a book.

## Correctness

The speed claims in [COMPARISON.md](COMPARISON.md) are gated on this:

- Blood unit tests (`blood test --release`): 22 / 22
- Published [chessprogramming wiki perft](https://www.chessprogramming.org/Perft_Results) counts for the six standard positions, including startpos depth 6 (119,060,324) and Kiwipete depth 5 (193,690,690)
- A 19-position special-rule EPD (EP, castling, promotion, pins) matching Stockfish 19 `go perft`
- Differential perft divide against Stockfish on random reachable positions
- Make/unmake and Zobrist tests, FEN round trips, mate-in-one, malformed UCI/FEN, Hash/TT persist+clear
- No illegal move in 840 match games at 5+0.05 (`python-chess` walk of the PGNs)

Blood, C++, and Rust **bulk-count** depth-1 leaves (return the legal-move count without walking into them). Stockfish 19 `go perft` also bulk-counts. Perft node counts match across the three same-algorithm programs. Search node counts match C++ and Rust to each other; Blood matches them on startpos and diverges on some suite positions (see COMPARISON).

## Results

Measured on a 4-core Intel Xeon guest. Perft and search timings use a **persistent UCI** session: start once, wait for `readyok`, then time only `go perft` / `go depth`. Startup is a separate table. Speedup is `peer_median / blood_median`. **A value above 1 means Blood finished sooner.** A ratio inside ±5% is a tie. NPS versus Stockfish is **not** a like-for-like comparison. Match Elo is a logistic transform of WDL at **5+0.05** against Stockfish's `UCI_Elo` — not FIDE or CCRL.

| | vs C++ | vs Rust |
|---|---:|---:|
| Same-algorithm perft geomean (5 jobs) | 0.839× | 0.882× |
| Search suite (20 pos, depth 11) | 0.944× | 0.934× |

Every same-algorithm perft cell is a loss. Both search-suite speedups are losses. Heavy startpos d6 vs Stockfish 19 is 0.16× (different generator; not a headline).

Matches at 5+0.05, 1 thread, Hash 16, `8moves_v3` book, concurrency 3: 95–20–85 vs Stockfish `UCI_Elo` 2200 over **200** games (52.5%, **+17 ±51**, a toss-up), 142–9–49 vs 1900, 43–26–131 vs 2500, **0–40** vs Weiss 2.0, **0–40** vs full Stockfish 19. Zero illegal moves in 840 games at this TC. Do not quote a FIDE rating.

Tactics: WAC 300 at 100 ms, 249/300 Blood, 257/300 Stockfish 19. UCI startup 3.53 ms Blood (embedded magics; was ~209 ms). Peak RSS during `go depth 8` (tree `VmHWM`): Blood 5.84 MiB, C++ 21.41 MiB, Rust 4.27 MiB, Stockfish 318 MiB. Clean builds: Blood 0.251 s, C++ 2.047 s, Rust 1.159 s; incremental labeled separately.

Raw rows: `bench/results.json`. Charts: `bench/charts/`. Full tables: [COMPARISON.md](COMPARISON.md). Losses are listed there, not only wins.

![summary](bench/charts/summary-card.png)

## Architecture

```
UCI stdin
  -> FEN / startpos / moves
  -> magic bitboard legal movegen
  -> perft  |  iterative deepening PVS + qsearch
  -> bestmove
```

Sources at the package root: `types`, `tables`, `board`, `movegen`, `eval`, `tt`, `search`, `uci`, `main`. Magics are embedded constants; attack tables and Zobrist fill at process start. The transposition table lives in the UCI process (persists between moves, `ucinewgame` clears, `Hash` resizes).

## Reproduce

```sh
BLOOD_TOOLCHAIN=0.0.28 BLOOD_CPU=native blood test --release
python3 tests/correctness.py --heavy
# Stockfish 19, Weiss 2.0, fastchess on PATH or via env STOCKFISH / WEISS / FASTCHESS
python3 bench/run.py
python3 bench/plot.py
```

Do not rerun the published campaign unless asked. Overview chart: `python3 ../scripts/chess_overview_chart.py` from this repo's root (reads committed JSON only).
