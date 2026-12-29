# blood-jq

Blood package (`package.blood` + `.blood` files), toolchain 0.0.25. Lives in the [blood-experiments](../README.md) monorepo; build from this directory.

- Inner loop: `BLOOD_TOOLCHAIN=0.0.25 blood test`.
- Build: `BLOOD_TOOLCHAIN=0.0.25 blood build --release -o blood-jq`.
- Benches: `python3 bench/gen_data.py`, `python3 bench/run_bench.py`, `python3 bench/plot_charts.py`.
- Do not FFI to libjq or another JSON library.
