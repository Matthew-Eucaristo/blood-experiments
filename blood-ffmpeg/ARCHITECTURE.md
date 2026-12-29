# Architecture

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

blood-ffmpeg is a small, layered media pipeline written in Blood. It follows the same stages as FFmpeg, with a much smaller format and codec set.

```
file bytes
  -> format.detect / probe          (libavformat analogue)
  -> demux + decode to frames       (libavcodec analogue)
  -> filter chain                   (libavfilter)
       video: swscale crop/scale/convert
       audio: swresample volume/remix/resample/format
  -> encode + mux                   (libavcodec + libavformat)
```

## Modules

| Module | Role |
|---|---|
| `avutil` | Shared types (`Frame`, `Packet`, formats), errors, CRC, PSNR |
| `bits` | MSB-first bit reader/writer used by FLAC |
| `pcm` | Integer/float PCM packing; internal samples are left-aligned `i32` |
| `wav` `y4m` `raw` | Uncompressed containers |
| `flac` | Native FLAC decode/encode from RFC 9639; encode uses fixed predictors, Rice, and stereo decorrelation |
| `png` | PNG decode/encode; zlib via `std.compress.deflate` |
| `isobmff` | MP4/MOV box probe and packet demux (no H.264/AAC decode) |
| `ogg` | Ogg page probe; Ogg FLAC STREAMINFO + granule duration |
| `swscale` | Pixel conversion (BT.601), crop, nearest/bilinear/bicubic scale |
| `swresample` | Sample format, channel mix, linear rate conversion, volume |
| `filter` | Comma-separated `-vf` / `-af` parser and apply |
| `format` | Detection, probe, decode-all, mux |
| `pipeline` | End-to-end transcode of one file held in memory |
| `bffmpeg_cli` `bffprobe_cli` | Command-line entry points |

## Blood idioms

- File I/O is an effect: `transcode_file` `needs { std.sys.Fs }`. Tests call the byte-oriented APIs, or `provide { std.sys.SystemFs }` when they read fixtures.
- Errors use `fails { avutil.Error }` and `?`. Malformed input returns an error; parsers are written not to trap.
- CLI `main` returns `u8` status. Arguments come from `std.os.args()`, where index 0 is the first user argument.
- Whole files are read into `Vec<u8>`. That keeps the first version simple and testable. It is also the main memory cost versus FFmpeg's streaming I/O.

## What this is not

H.264, AAC, Vorbis, Opus, muxing to MP4/Ogg, interlaced PNG, FLAC LPC encoding, polyphase resampling, SIMD, and hardware codecs are out of scope. MP4 and Ogg support is probe/demux only. WAV mux writes RF64 when a 32-bit RIFF size would overflow. The pipeline still holds the whole file in memory.
