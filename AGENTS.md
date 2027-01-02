# blood-experiments

A monorepo of independent [Blood](https://blood-lang.org) language experiments. There is no root `package.blood`. Each `blood-<name>/` directory is its own package and must be built from inside that directory.

## Adding a project

1. Place it at `blood-<name>/` with its own `package.blood`, README, COMPARISON, `.gitignore`, and (when measured) committed bench JSON.
2. Pin `toolchain` in `package.blood` to the Blood version used for the published numbers.
3. Link back to the [root README](README.md) from the project README and COMPARISON.
4. Drop the per-project LICENSE (root MIT covers it). Fold unique agent notes into that project's `AGENTS.md`; do not leave a second copyright file.
5. Add a row to the overview tables in the root README.
6. CLI wall-time experiments go in `scripts/overview_chart.py` / `charts/overview.png`. HTTP throughput is a different metric and belongs in `scripts/http_overview_chart.py` / `charts/http-throughput.png`. Redis-compatible ops/s belongs in `scripts/redis_overview_chart.py` / `charts/redis-throughput.png`. Same-algorithm language bake-offs (blood-raytracer) belong in `scripts/raytracer_overview_chart.py` / `charts/raytracer.png`. Same-algorithm chess perft (blood-chess) belongs in `scripts/chess_overview_chart.py` / `charts/chess.png`. Do not mix those metrics on one chart. Do not rerun benchmarks unless asked.

## Speedup

CLI tools, blood-raytracer, and blood-chess perft: `baseline_median / blood_median` (or `peer_median / blood_median`) wall time. A value above 1 means the Blood program finished sooner. Prefer like-with-like summaries: blood-ffmpeg geomeans without probe ops and without `channel_mix_51_stereo`, blood-grep selective geomeans, blood-raytracer four-scene geomean at 1 thread, blood-chess five-job perft geomean vs the C++ and Rust ports of the same generator, blood-csv geomean vs DuckDB CSV scan at 1 thread (not DuckDB-on-Parquet; never mix 1-thread and all-cores).

HTTP: `blood_rps / peer_rps`. A value above 1 means Blood served more requests per second. Headlines are single-core, 64 connections. nginx JSON / echo / CPU run in njs; only plaintext, static, and churn are native-nginx comparisons.

Redis-compatible: `blood_ops / peer_ops`. A value above 1 means Blood served more operations per second. Headlines are single-core, 48 connections, pipeline 1. Persistence off. Redis/Valkey default builds (bundled jemalloc). A ratio inside ±5% is a tie; say so when a cell's range exceeds that band. Do not mix with CLI wall time, HTTP req/s, raytracer wall time, or chess perft. Match Elo is not a wall-time speedup.

## Builds

A newer `blood` on PATH may refuse an older pin. Run `blood toolchain install X.Y.Z` (or `sh install.sh --version X.Y.Z`), then set `BLOOD_TOOLCHAIN` to the version in that project's `package.blood`. `blood build` without `--dev` is a release build; spell `--release` when matching a published binary. Do not add root-level ignore rules that match a project directory name (`blood-jq`, `blood-grep`, `blood-http`, `blood-redis`, `blood-raytracer`, `blood-chess`, `blood-csv`, …).
