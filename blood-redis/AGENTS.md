# blood-redis

Blood package (`package.blood` + `.blood` files), toolchain 0.0.30. Lives in the [blood-experiments](../README.md) monorepo; build from this directory.

- Do not wrap Blood's `pkg/kv` or any Redis client/server library: this project implements RESP2 and the store itself.
- Inner loop: `BLOOD_TOOLCHAIN=0.0.30 blood test`. Finish with `blood check`, `blood lint`, and `blood build --release`. If the default compiler is newer, `blood toolchain install 0.0.30` then `BLOOD_TOOLCHAIN=0.0.30`. `blood build` without `--dev` is already a release build. `std.os.from_raw` on 0.0.30 needs `ffi: Ffi {}` in `package.blood` and `std.os.Libc` on the socket path.
- Socket / differential suite: `python3 tests/run.py` after a release binary exists at `./blood-redis`. Needs `redis-server` and `redis-cli` on `PATH` (or `REDIS_SERVER` / `REDIS_CLI`).
- Published numbers are in `bench/results.json`. Do not rerun the matrix unless asked. Charts: `python3 bench/charts.py`.
- Throughput ratio on this project is `blood_ops / peer_ops` (>1 = Blood faster). That is the inverse of the CLI wall-time speedup used by ffmpeg/jq/grep, and the same shape as blood-http.
