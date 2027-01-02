#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$ROOT/peers/rust" "$ROOT/peers/cpp"
# Current stable rustc + native CPU. Flags are recorded in results.json.
rustc -O -C target-cpu=native -C opt-level=3 "$ROOT/peers/rust/kernel.rs" -o "$ROOT/peers/rust/bcsv-kernel"
g++ -O3 -march=native -mtune=native -std=c++17 "$ROOT/peers/cpp/kernel.cpp" -o "$ROOT/peers/cpp/bcsv-kernel"
rustc --version
g++ --version | head -1
echo "built peers rustc='-O -C target-cpu=native -C opt-level=3' g++='-O3 -march=native -mtune=native -std=c++17'"
