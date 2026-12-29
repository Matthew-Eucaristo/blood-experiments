# blood-http

Blood package (`package.blood` + `.blood` files), toolchain 0.0.26. Lives in the [blood-experiments](../README.md) monorepo; build from this directory.

- Do not wrap Blood's `pkg/http` server or parser: this project implements HTTP/1.1 itself.
- Inner loop: `BLOOD_TOOLCHAIN=0.0.26 blood test`. Finish with `blood check`, `blood lint`, and `blood build --release`. If the default compiler is newer, `blood toolchain install 0.0.26` then `BLOOD_TOOLCHAIN=0.0.26`. `blood build` without `--dev` is already a release build.
- Socket suite: `python3 tests/run.py` after a release binary exists at `./blood-http`.
- Published numbers are in `bench/raw/*.json`. Do not rerun the matrix unless asked. Charts: `python3 bench/charts.py`.
- Throughput ratio on this project is `blood_rps / peer_rps` (>1 = Blood faster). That is the inverse of the CLI wall-time speedup used by ffmpeg/jq/grep.
