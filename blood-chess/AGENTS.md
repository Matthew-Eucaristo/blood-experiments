This is a Blood package (`package.blood` + `.blood` files), toolchain 0.0.28. Lives in the [blood-experiments](../README.md) monorepo; build from this directory.

- From-scratch UCI chess engine: bitboards, magic sliding attacks, handwritten eval, single-thread search. No FFI, no neural net, no code copied from other engines.
- Inner loop: `BLOOD_TOOLCHAIN=0.0.28 blood test`. Finish with `blood check`, `blood lint`, and `blood build --release`.
- Peers in `peers/cpp` and `peers/rust` implement the **same** move generator, magics (SplitMix64 seed `0xC0FFEE_F00D_BEEF`), perft (bulk-count at depth 1), eval, and search kernel.
- Stockfish is an established-engine reference, not a same-algorithm comparison. NPS and depth vs Stockfish are not like-for-like.
- Correctness: `python3 tests/correctness.py --heavy`. Published numbers: `bench/results.json`. Charts: `python3 bench/plot.py`.
- Speedup is `peer_median / blood_median` wall time (>1 = Blood faster). Match Elo is Blood minus opponent at this time control and Stockfish's UCI_Elo calibration, not FIDE or CCRL.
- Perft, search timing, and matches are different metrics. Do not mix them on one chart. Do not rerun the campaign unless asked.
