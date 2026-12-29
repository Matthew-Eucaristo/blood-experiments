# blood-ffmpeg

An experimental media toolkit written in [Blood](https://blood-lang.org). It ships two command-line programs, `bffmpeg` and `bffprobe`, that probe, decode, filter, encode, and mux a small set of formats.

The goal is to see how far a from-scratch Blood implementation can go on real containers and codecs, and to measure that work honestly against system FFmpeg. The formats, filters, and performance envelope are a subset. FFmpeg remains the tool for production media work.

Part of [blood-experiments](../README.md). Full tables: [COMPARISON.md](COMPARISON.md).

This project pins Blood **0.0.25**. Golden tests and the benchmark campaign also need a system `ffmpeg` / `ffprobe`.

## Quick start

Install Blood, then put it on `PATH`:

```sh
curl -fsSL https://blood-lang.org/install.sh | sh
export PATH="$HOME/.blood/bin:$PATH"
blood --version
```

`package.blood` pins toolchain `0.0.25`. If `blood --version` is newer, install that pin and select it:

```sh
blood toolchain install 0.0.25
```

Then prefix builds with `BLOOD_TOOLCHAIN=0.0.25`. The installer also accepts `sh install.sh --version 0.0.25`. `blood build` without `--dev` is a release build, which is how the published binaries were produced.

Build the two binaries from this directory:

```sh
mkdir -p bin
BLOOD_TOOLCHAIN=0.0.25 blood build --release bffmpeg.main -o bin/bffmpeg
BLOOD_TOOLCHAIN=0.0.25 blood build --release bffprobe.main -o bin/bffprobe
```

Generate the small smoke fixtures (needs FFmpeg), then probe and transcode:

```sh
bash scripts/gen_fixtures.sh

./bin/bffprobe testdata/smoke.wav
./bin/bffmpeg -i testdata/smoke.wav testdata/out.flac
./bin/bffmpeg -i testdata/smoke.wav -af volume=0.5,aresample=22050 testdata/out.wav
./bin/bffmpeg -i testdata/smoke.png -vf scale=32:24,format=rgb24 testdata/out.png
./bin/bffmpeg -i testdata/smoke.y4m -vf crop=32:24:0:0 testdata/out.y4m
```

Run the test suite:

```sh
bash scripts/test.sh
```

That script builds both binaries, generates fixtures, runs Blood unit, property, and golden tests, fuzzes malformed parsers, and checks CLI output against FFmpeg.

## Supported features

| Area | What works |
|---|---|
| WAV | PCM `u8` / `s16` / `s24` / `s32` / `f32`, WAVE_FORMAT_EXTENSIBLE, RF64 read and write when a 32-bit RIFF size would overflow |
| FLAC | Native decode and encode (fixed predictors, Rice coding, stereo decorrelation) |
| PNG | 8-bit, non-interlaced decode and encode |
| Y4M and raw | YUV4MPEG2, raw PCM (`s16le` and the other PCM formats), rawvideo |
| Probe only | MP4, MOV, Ogg (including Ogg FLAC STREAMINFO) |
| Video filters | `scale` (nearest / bilinear / bicubic), `crop`, `format` |
| Audio filters | `volume`, `aresample` (linear), `aformat`, channel remix by copy |

H.264, AAC, Vorbis, Opus, MP4/Ogg mux, interlaced PNG, FLAC LPC, polyphase resampling, SIMD, threads, and streaming I/O are outside this experiment.

## Architecture

The pipeline follows the same stages as FFmpeg, with a much smaller format set:

```
file bytes
  -> probe / demux
  -> decode to frames
  -> filter chain (-vf / -af)
  -> encode + mux
```

Sources are Blood modules at the package root: containers (`wav`, `flac`, `png`, `y4m`, `isobmff`, `ogg`), sample and pixel conversion (`pcm`, `swscale`, `swresample`), the filter parser, and the CLI entry points. File I/O sits behind `needs { std.sys.Fs }`. The first version reads each input into memory, which keeps the code small and is also the main memory cost versus FFmpeg.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the module map and Blood idioms.

## Results

The published campaign compared these tools with FFmpeg 6.1.1 on a 4-core Xeon machine. Speedup is `ffmpeg_median / blood_median`; a value above 1 means blood-ffmpeg finished sooner. Full tables, methodology, and every chart are in [COMPARISON.md](COMPARISON.md). Raw rows are in `bench/results.json`.

On short jobs, blood-ffmpeg is usually faster because FFmpeg spends about 37 ms starting up and `bffmpeg -version` takes 0.508 ms. On a 30-minute file the useful comparison is mixed:

| Heavy-tier job | blood-ffmpeg | FFmpeg 6.1.1 | Speedup |
|---|---:|---:|---:|
| WAV copy, 30 min | 1.865 s | 2.718 s | 1.46 |
| FLAC decode, 30 min | 4.114 s | 1.206 s | 0.29 |
| FLAC encode, 30 min | 42.60 s | 3.62 s | 0.09 |
| PNG decode, 3840×2160 | 0.179 s | 0.218 s | 1.22 |
| PNG encode, 3840×2160 | 0.342 s | 0.332 s | 0.97 |
| Process startup | 0.508 ms | 36.819 ms | 72.5 |

Geometric mean speedup, computed from those same medians. `channel_mix_51_stereo` is omitted: it copies channels while FFmpeg downmixes, so it is not a like-for-like op (35 ops per tier, 28 without probe).

| Tier | All operations | Without probe |
|---|---:|---:|
| Light (1 s / 320×240) | 17.082 | 12.196 |
| Medium (90 s / 1920×1080) | 2.035 | 1.221 |
| Heavy (30 min / 3840×2160) | 0.978 | 0.717 |

The heavy all-operations mean sits near 1 because probe of a small MP4 is about 74× faster. Without probes, heavy-tier codec and filter work is slower than FFmpeg. FLAC encode is the largest loss: no LPC, and the 30-minute output is 27524134 bytes versus 23175912 for FFmpeg. WAV copy is faster and bit-exact, and it uses 1213 MiB RSS versus 52 MiB because the whole file is held in memory.

Correctness: 183/183 harness checks passed. 69 of those records are bit-exact payload matches. Scale, resample, volume, and 5.1 mix are compared with tolerances. 5.1→stereo copies channels; it is a different operation from FFmpeg's layout downmix.

![hero](bench/charts/hero_1600x900.png)

![heavy speedup](bench/charts/speedup_heavy.png)

![heavy memory](bench/charts/memory_heavy.png)

![startup](bench/charts/startup.png)

![scaling](bench/charts/scaling.png)

## Limitations

- Whole-file I/O. Peak memory grows with the input. A 2.80 GB Y4M copy was bit-exact and used 12428744 KiB RSS versus 106452 KiB in FFmpeg.
- FLAC encode uses fixed predictors and scalar search. It is slower and, past the light tier, larger than libFLAC.
- Scale is scalar and goes through RGB. Output is close to FFmpeg, not bit-exact with FFmpeg's scaler.
- Resample is linear interpolation. 5.1→stereo copies channels.
- No H.264/AAC decode, no streaming, no SIMD, no threads.
- Parallel batch on tiny files did not beat sequential blood-ffmpeg on this 4-core host.
- Numbers are from one machine. They are a measurement of this experiment, not a general ranking.

## Reproducing the benchmarks

```sh
bash bench/run.sh
```

Needs Blood 0.0.25, FFmpeg/ffprobe, Python 3, hyperfine, GNU `time`, GNU `parallel`, and matplotlib. The script rebuilds the binaries, runs the campaign, and writes:

- `bench/results.json`
- `bench/timing.csv`, `bench/correctness.csv`, `bench/batch.csv`
- charts in `bench/charts/`
- [COMPARISON.md](COMPARISON.md)

The campaign generates its own inputs under `bench/work/` (gitignored). Light and medium tiers use 10 timed runs; heavy uses 5; 60-minute audio uses 3. See COMPARISON.md for the full method.
