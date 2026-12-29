# blood-experiments

A monorepo of independent [Blood](https://blood-lang.org) language experiments. There is no root `package.blood`. Each `blood-<name>/` directory is its own package and must be built from inside that directory.

## Adding a project

1. Place it at `blood-<name>/` with its own `package.blood`, README, COMPARISON, `.gitignore`, and (when measured) `bench/results.json`.
2. Pin `toolchain` in `package.blood` to the Blood version used for the published numbers.
3. Link back to the [root README](README.md) from the project README and COMPARISON.
4. Add a row to the overview tables in the root README.
5. Extend `scripts/overview_chart.py` and regenerate `charts/overview.png` from the committed JSON. Do not rerun benchmarks unless asked.

## Speedup

Always `baseline_median / blood_median`. A value above 1 means the Blood program finished sooner. Prefer like-with-like summaries: blood-ffmpeg geomeans without probe ops, blood-grep selective geomeans.

## Builds

A newer `blood` on PATH may refuse an older pin. Set `BLOOD_TOOLCHAIN` to the version in that project's `package.blood`. Do not add root-level ignore rules that match a project directory name (`blood-jq`, `blood-grep`, …).
