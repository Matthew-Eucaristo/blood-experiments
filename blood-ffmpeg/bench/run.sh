#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.blood/bin:${PATH}"
export BLOOD_TOOLCHAIN="${BLOOD_TOOLCHAIN:-0.0.25}"
mkdir -p bin bench/charts
blood build --release bffmpeg.main -o bin/bffmpeg
blood build --release bffprobe.main -o bin/bffprobe
python3 bench/campaign.py
python3 bench/charts.py
python3 bench/report.py
