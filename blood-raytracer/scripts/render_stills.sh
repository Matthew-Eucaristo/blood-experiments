#!/usr/bin/env bash
# Higher-sample display stills. Not part of the timed campaign.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export BLOOD_TOOLCHAIN="${BLOOD_TOOLCHAIN:-0.0.26}"
export PATH="/usr/local/go-1.27.5/bin:/usr/local/cargo/bin:${PATH}"
BIN="$ROOT/blood-raytracer"
OUT=/tmp/brt-final
mkdir -p "$OUT"
# Showcase 1600×900, then the four scene stills.
"$BIN" --scene "$ROOT/scenes/studio.brt" --out "$OUT/studio-1600x900.ppm" --width 1600 --height 900 --spp 192 --threads 4
"$BIN" --scene "$ROOT/scenes/studio.brt" --out "$OUT/studio.ppm" --width 1280 --height 720 --spp 192 --threads 4
"$BIN" --scene "$ROOT/scenes/three-spheres.brt" --out "$OUT/three-spheres.ppm" --width 1280 --height 720 --spp 256 --threads 4
"$BIN" --scene "$ROOT/scenes/cornell.brt" --out "$OUT/cornell.ppm" --width 800 --height 800 --spp 256 --threads 4
"$BIN" --scene "$ROOT/scenes/scatter.brt" --out "$OUT/scatter.ppm" --width 1280 --height 720 --spp 192 --threads 4
python3 "$ROOT/scripts/denoise_stills.py"
