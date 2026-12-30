#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export BLOOD_TOOLCHAIN="${BLOOD_TOOLCHAIN:-0.0.28}"
export BLOOD_CPU="${BLOOD_CPU:-native}"
blood build --release -o blood-chess
make -C peers/cpp CXX="${CXX:-g++}"
( cd peers/rust && CARGO_INCREMENTAL=0 RUSTFLAGS="-C target-cpu=native" cargo build --release )
echo "built blood-chess, peers/cpp/engine, peers/rust/target/release/engine"
