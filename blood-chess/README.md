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
BLOOD_TOOLCHAIN=0.0.28 blood build --release -o blood-chess
BLOOD_TOOLCHAIN=0.0.28 blood test
echo -e 'uci\nposition startpos\ngo depth 8\nquit' | ./blood-chess
```

UCI: `position`, `go` (`depth`, `nodes`, `movetime`, `wtime`/`btime`/`inc`, `perft`), `stop` (works during search), `Hash`, `ucinewgame`, `isready`, `quit`, plus a deterministic `bench` command.

Peers (same algorithm):

```sh
bash scripts/build.sh
python3 tests/correctness.py --heavy
```

## What it implements

- Bitboards, magic sliding attacks (found at init with SplitMix64 seed `0xC0FFEE_F00D_BEEF`)
- Castling, en passant, promotion, 50-move, repetition, insufficient material
- Search: iterative deepening, PVS, quiescence, TT, MVV-LVA / killers / history, null move, LMR, time management
- Handwritten eval: material, PST, isolated/doubled/passed pawns, king shield, mobility
- Single-threaded search (`stop` is handled on a forked search task)

Not implemented: NNUE, Syzygy, ponder, Chess960, multi-PV, or a book.

## Correctness

The speed claims in [COMPARISON.md](COMPARISON.md) are gated on this:

- Published [chessprogramming wiki perft](https://www.chessprogramming.org/Perft_Results) counts for the six standard positions, including startpos depth 6 (119,060,324) and Kiwipete depth 5 (193,690,690)
- A 19-position special-rule EPD (EP, castling, promotion, pins) matching Stockfish 19 `go perft`
- Differential perft divide against Stockfish on random reachable positions
- Make/unmake and Zobrist tests, FEN round trips, mate-in-one, malformed UCI/FEN
- No illegal move in the recorded match games (`python-chess` walk of the PGNs)

Blood, C++, and Rust **bulk-count** depth-1 leaves (return the legal-move count without walking into them). Stockfish 19 `go perft` also bulk-counts. Node counts match across the three same-algorithm programs.

## Results

Measured on a 4-core Intel Xeon guest. For perft and search wall time, speedup is `peer_median / blood_median`. **A value above 1 means Blood finished sooner.** A ratio inside ±5% is a tie. NPS versus Stockfish is **not** a like-for-like comparison. Match Elo is the fastchess difference at this time control against Stockfish's `UCI_Elo` calibration — not FIDE or CCRL.

| | vs C++ | vs Rust |
|---|---:|---:|
| Same-algorithm perft geomean (5 jobs) | 0.842× | 0.900× |

Every same-algorithm perft cell is a loss. Heavy startpos d6 vs Stockfish 19 is 0.25× (different generator; not a headline). Search kernel to depth 8: 91,477 nodes in Blood/C++/Rust; Blood is slower (0.74× vs C++, noisy; 0.88× vs Rust).

Matches at 0.8s+0.08, 1 thread, Hash 16: 15–0–1 vs Stockfish `UCI_Elo` 1320 (+470 ±352), 12–1–3 vs 1600 and vs 1900 (+221 ±215, 16 games, bars overlap), **0–12** vs Weiss 2.0, **0–8** vs full Stockfish 19. Zero crashes, zero time forfeits, zero illegal moves in 68 games. Error bars of ±200–350 Elo mean this is not a rating.

Tactics 200 ms: 13/20 Blood, 14/20 Stockfish 19. UCI startup ~209 ms (magic init). Peak RSS during `go depth 6` (tree `VmHWM`): Blood 6.57 MiB, C++ 5.83 MiB, Rust 4.38 MiB, Stockfish 318 MiB.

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

Sources at the package root: `types`, `tables`, `board`, `movegen`, `eval`, `tt`, `search`, `uci`, `main`. Magics and Zobrist are built once at process start.

## Reproduce

```sh
BLOOD_TOOLCHAIN=0.0.28 blood test --release
python3 tests/correctness.py --heavy
# Stockfish 19, Weiss 2.0, fastchess on PATH or via env STOCKFISH / WEISS / FASTCHESS
python3 bench/run.py
python3 bench/plot.py
```

Do not rerun the published campaign unless asked. Overview chart: `python3 ../scripts/chess_overview_chart.py` from this repo's root (reads committed JSON only).
