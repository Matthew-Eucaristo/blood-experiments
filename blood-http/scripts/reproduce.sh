#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.blood/bin:${HOME}/toolchains/go/bin:${HOME}/toolchains/node/bin:${PATH}"

./scripts/build.sh
python3 tests/run.py
python3 scripts/check-equivalence.py
python3 bench/run.py
python3 bench/run_wrk.py
python3 bench/charts.py
echo "reproduction complete"
