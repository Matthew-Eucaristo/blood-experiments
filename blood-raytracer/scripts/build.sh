#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export BLOOD_TOOLCHAIN="${BLOOD_TOOLCHAIN:-0.0.26}"
export PATH="/usr/local/go-1.27.5/bin:/usr/local/cargo/bin:${PATH}"
cd "$ROOT"
blood build --release -o blood-raytracer
make -C peers/cpp
( cd peers/rust && cargo build --release )
( cd peers/go && go build -o brt . )
echo "built blood-raytracer and peers"
