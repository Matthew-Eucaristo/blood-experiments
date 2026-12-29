#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.blood/bin:${HOME}/toolchains/go/bin:${HOME}/toolchains/node/bin:${PATH}"
export BLOOD_TOOLCHAIN="${BLOOD_TOOLCHAIN:-0.0.26}"

blood build blood_http.main --release -o ./blood-http

(cd peers/go && go build -o peer-go .)

(cd peers/rust && cargo build --release)
cp peers/rust/target/release/peer-rust peers/rust/peer-rust

echo "built blood-http, peer-go, peer-rust"
