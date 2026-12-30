#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$ROOT/peers/rust" "$ROOT/peers/cpp"
rustc -O -C target-cpu=native "$ROOT/peers/rust/kernel.rs" -o "$ROOT/peers/rust/bcsv-kernel"
g++ -O3 -march=native -std=c++17 "$ROOT/peers/cpp/kernel.cpp" -o "$ROOT/peers/cpp/bcsv-kernel"
echo "built peers"
