#!/usr/bin/env bash
# Generate golden fixtures with the system FFmpeg. Safe to re-run.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
mkdir -p testdata

need() { command -v "$1" >/dev/null || { echo "missing $1" >&2; exit 1; }; }
need ffmpeg
need ffprobe

ffmpeg -y -hide_banner -loglevel error \
  -f lavfi -i "sine=frequency=440:sample_rate=44100:duration=0.2" \
  -ac 2 -c:a pcm_s16le testdata/smoke.wav
ffmpeg -y -hide_banner -loglevel error -i testdata/smoke.wav -f s16le testdata/smoke.s16
ffmpeg -y -hide_banner -loglevel error -i testdata/smoke.wav -c:a flac testdata/smoke.flac
ffmpeg -y -hide_banner -loglevel error -i testdata/smoke.flac -f s16le testdata/ref.s16
ffmpeg -y -hide_banner -loglevel error \
  -f lavfi -i "testsrc=size=64x48:rate=1:duration=1" \
  -frames:v 1 testdata/smoke.png
ffmpeg -y -hide_banner -loglevel error -i testdata/smoke.png -f rawvideo -pix_fmt rgb24 testdata/ref.rgb
ffmpeg -y -hide_banner -loglevel error \
  -f lavfi -i "testsrc=size=64x48:rate=25:duration=0.08" \
  -pix_fmt yuv420p testdata/smoke.y4m
ffmpeg -y -hide_banner -loglevel error -i testdata/smoke.y4m -f rawvideo -pix_fmt yuv420p testdata/y4m_ref.yuv
ffmpeg -y -hide_banner -loglevel error \
  -f lavfi -i "testsrc=size=64x48:rate=25:duration=0.12" \
  -f lavfi -i "sine=frequency=880:sample_rate=44100:duration=0.12" \
  -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest testdata/smoke.mp4
ffmpeg -y -hide_banner -loglevel error -i testdata/smoke.wav -c:a flac testdata/smoke.ogg

echo "fixtures written under testdata/"
