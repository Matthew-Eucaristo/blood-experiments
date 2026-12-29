#!/usr/bin/env bash
# CI-runnable test driver for blood-ffmpeg.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.blood/bin:${PATH}"
# package.blood pins 0.0.25; a newer default compiler will refuse the pin.
export BLOOD_TOOLCHAIN="${BLOOD_TOOLCHAIN:-0.0.25}"

need() { command -v "$1" >/dev/null || { echo "missing $1" >&2; exit 1; }; }
need blood
need ffmpeg
need python3

echo "== toolchain =="
blood --version
ffmpeg -version | head -1

echo "== fixtures =="
bash scripts/gen_fixtures.sh

echo "== build =="
mkdir -p bin
blood build --release bffmpeg.main -o bin/bffmpeg
blood build --release bffprobe.main -o bin/bffprobe

echo "== unit / property / golden =="
blood test
blood test --seeds 16

echo "== fuzz malformed parsers =="
blood test --fuzz 80 -k "malformed"

echo "== CLI golden checks =="
python3 scripts/cli_golden.py

echo "== malformed CLI must not crash =="
python3 scripts/cli_fuzz.py

echo "all tests passed"
