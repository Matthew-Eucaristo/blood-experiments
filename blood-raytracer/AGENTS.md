This is a Blood package (`package.blood` + `.blood` files), toolchain 0.0.26. Lives in the [blood-experiments](../README.md) monorepo; build from this directory.

- Do not wrap `pkg/gpu`, `pkg/shader`, or `pkg/materials`: this project is a from-scratch CPU path tracer.
- Inner loop: `BLOOD_TOOLCHAIN=0.0.26 blood test`. Finish with `blood check`, `blood lint`, and `blood build --release`.
- Peers in `peers/` implement the same algorithm. Pixel dumps and ray counts are compared by `python3 scripts/check_match.py`.
- Published numbers are in `bench/results.json`. Charts: `python3 bench/plot.py`.
- Speedup is `peer_median / blood_median` wall time (>1 = Blood faster), same formula as the CLI experiments.
