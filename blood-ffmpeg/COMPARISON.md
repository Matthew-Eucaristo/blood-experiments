# blood-ffmpeg vs FFmpeg

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares the experimental `blood-ffmpeg` tools with system FFmpeg 6.1.1. Every timing, size, and correctness number below is taken from `bench/results.json`. The same rows are in `bench/timing.csv`, `bench/correctness.csv`, and `bench/batch.csv`. Charts live in `bench/charts/`.

## Summary

blood-ffmpeg is a small Blood rewrite of a few FFmpeg jobs. On this 4-core machine it starts faster and finishes short jobs sooner, mostly because FFmpeg pays about 37 ms of process startup. On a 30-minute file the picture changes: WAV copy is still faster and bit-exact, while FLAC encode, FLAC decode, Y4M copy, and several filters are slower. Peak memory grows with the input because the pipeline reads the whole file.

Heavy-tier WAV copy: 1.865 s versus 2.718 s (speedup 1.46). Heavy-tier FLAC encode: 42.60 s versus 3.62 s (speedup 0.09).

Startup: `bffmpeg -version` median 0.508 ms; `ffmpeg -version` median 36.819 ms.

Correctness: 183/183 checks met the harness criteria. 69 of those records are bit-exact payload matches. Scale, resample, volume, and 5.1 mix are compared with tolerances, not as identical samples.

![hero](bench/charts/hero_1600x900.png)

![hero 1200](bench/charts/hero_1200x675.png)

## How to read the numbers

| Term | Meaning |
|---|---|
| median s | Median wall-clock seconds from hyperfine, including process startup |
| speedup | `ffmpeg_median / blood_median`. Above 1 means blood-ffmpeg finished sooner |
| win / tie / loss | speedup ≥ 1.05 / between 0.95 and 1.05 / ≤ 0.95 |
| geometric mean | Geometric mean of per-operation speedups. A value above 1 means blood-ffmpeg is faster on a typical operation in that set |
| RSS | Peak resident set from one `/usr/bin/time -v` run, in KiB unless marked MiB |
| CPU s | User time plus system time from that same `time -v` run |
| not comparable | The two programs did different work, so the speed ratio is not a like-for-like result |

Probe speedups are large on small files because FFmpeg's startup dominates. They pull the all-operations geometric mean up. The geometric mean without probe operations is the better summary of codec and filter work.

`channel_mix_51_stereo` is omitted from the geometric means, the op counts, and the win/loss lists. blood-ffmpeg copies channels; FFmpeg applies a layout downmix. The per-operation tables still include the row, marked not comparable.

## Geometric means

Computed from the median speedups already stored in `bench/results.json`. No new measurements. `channel_mix_51_stereo` is excluded.

| Tier | ops | geomean all | geomean no probe |
|---|---:|---:|---:|
| light | 35 | 17.082 | 12.196 |
| medium | 35 | 2.035 | 1.221 |
| heavy | 35 | 0.978 | 0.717 |
| light_content | 22 | 16.037 | 16.037 |
| heavy_extra | 5 | 0.551 | 0.505 |
| heavy60 | 4 | 0.362 | 0.362 |

## Machine

| Item | Value |
|---|---|
| OS | Linux 6.12.120+ #1 SMP PREEMPT_DYNAMIC Wed Dec 23 00:59:52 UTC 2026 x86_64 |
| CPU | Intel(R) Xeon(R) Processor |
| Cores | 4 |
| RAM | MemTotal:       16387336 kB |
| Blood | blood 0.0.25 (store vintage #e480e909) |
| FFmpeg | ffmpeg version 6.1.1-3ubuntu5 Copyright (c) 2000-2023 the FFmpeg developers |
| hyperfine | hyperfine 1.18.0 |
| Python | 3.12.3 |

The hostname from the measurement VM is omitted. Kernel, CPU, memory, and tool versions are unchanged.

## Methodology

- Wall time: hyperfine, `--shell none`, 1 warmup, 10 runs on light and medium, 5 runs on heavy and 8K/4K extras, 3 runs on 60-minute audio. Tables use the median. Mean, stddev, min, and max are in `bench/timing.csv` and `bench/results.json`.
- Memory and CPU: one extra `/usr/bin/time -v` run per command. RSS is `Maximum resident set size` in KiB. CPU is user+sys. That timer reports 0.01 s resolution, so sub-10 ms jobs often show 0.00 s CPU.
- FFmpeg is measured twice: default, and `-threads 1`.
- Throughput is input MiB/s from the median wall time, plus samples/s for audio and megapixels/s for image ops that record a frame size. Throughput includes process startup.
- Primary timed inputs: music-like dual sine WAV, FFmpeg FLAC of that WAV, Mandelbrot PNG, testsrc2 Y4M, plus probe files.
- Varied content is generated at every tier: silence, sine, white noise, mono, u8/s24/s32/f32, 5.1 at the tier duration, gradients, testsrc, odd dimensions. Those files are correctness-checked at every tier and timed on the light tier.
- Light: 1 s audio, 320×240 PNG, 160×120×8 Y4M.
- Medium: 90 s audio, 1920×1080 PNG, 1280×720×24 Y4M.
- Heavy: 1800 s (30 min) audio, 3840×2160 PNG, 1920×1080×60 Y4M.
- Extras: 7680×4320 PNG (testsrc2; Mandelbrot at 8K ran out of memory in FFmpeg on this host), 3840×2160×24 Y4M, and 3600 s audio.
- Scale is timed at half size on every tier, plus quarter size, plus 2× on light and 0.75× on medium/heavy.
- Batch: 500 files with 1 warmup and 5 repeats, and 1000 files with 1 warmup and 3 repeats. Sequential and `parallel -j` with the host core count.
- SSIM is a global grayscale SSIM, not windowed SSIM.
- MP4 and MOV probe files are 1 s clips. Probe of those containers does not scale with the audio/image tier.
- Reproduce with `bash bench/run.sh`. That rebuilds the binaries, reruns the campaign, and regenerates charts and this file.

## Startup

| Command | median | mean | stddev | runs |
|---|---:|---:|---:|---:|
| blood_version | 0.508 ms | 0.517 ms | 0.039 ms | 20 |
| ffmpeg_version | 36.819 ms | 36.890 ms | 1.197 ms | 20 |
| bffprobe_help | 0.468 ms | 0.473 ms | 0.033 ms | 20 |
| ffprobe_version | 36.246 ms | 36.478 ms | 1.058 ms | 20 |

blood-ffmpeg is a small binary linked against libc, with almost no startup work. FFmpeg and ffprobe load a much larger codec and filter set before they print a version string. That gap explains most of the light-tier wins.

![startup](bench/charts/startup.png)

## Results by tier

Median wall seconds. Speedup > 1 means blood-ffmpeg finished sooner.

### light

Light jobs are dominated by process startup. Treat these speedups as launch-cost measurements, not codec throughput.

Geometric mean speedup: 17.082 across all 35 operations, 12.196 without probes. `channel_mix_51_stereo` is omitted from both means.

| Operation | blood s | ffmpeg s | ffmpeg -threads 1 s | speedup | blood CPU s | ffmpeg CPU s | blood RSS KiB | ffmpeg RSS KiB | blood MiB/s | ffmpeg MiB/s | blood samples/s | blood Mpix/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| wav_copy | 0.0018 | 0.0474 | 0.0459 | 25.77 | 0.00 | 0.04 | 3040 | 53140 | 91.50 | 3.55 | 47973147 |  |
| wav_s16_to_f32 | 0.0054 | 0.0473 | 0.0470 | 8.75 | 0.00 | 0.04 | 3820 | 53500 | 31.12 | 3.56 | 16318044 |  |
| wav_s16_to_s24 | 0.0022 | 0.0484 | 0.0481 | 21.65 | 0.00 | 0.04 | 3596 | 53404 | 75.35 | 3.48 | 39504036 |  |
| wav_s16_to_u8 | 0.0020 | 0.0488 | 0.0486 | 24.53 | 0.00 | 0.04 | 3316 | 53216 | 84.64 | 3.45 | 44375960 |  |
| wav_s16_to_s32 | 0.0023 | 0.0481 | 0.0473 | 20.50 | 0.00 | 0.04 | 3904 | 53228 | 71.79 | 3.50 | 37639125 |  |
| wav_u8_to_s16 | 0.0020 | 0.0396 | 0.0403 | 19.99 | 0.00 | 0.03 | 3264 | 53292 | 42.46 | 2.12 | 22260450 |  |
| wav_f32_to_s16 | 0.0026 | 0.0405 | 0.0405 | 15.81 | 0.00 | 0.04 | 3964 | 53380 | 131.24 | 8.30 | 68805834 |  |
| flac_decode | 0.0029 | 0.0413 | 0.0392 | 14.43 | 0.00 | 0.03 | 3036 | 53424 | 7.04 | 0.49 | 3690718 |  |
| flac_encode | 0.0244 | 0.0533 | 0.0536 | 2.19 | 0.02 | 0.05 | 3552 | 56536 | 6.91 | 3.16 | 3622866 |  |
| png_decode | 0.0030 | 0.0436 | 0.0421 | 14.47 | 0.00 | 0.03 | 3272 | 53540 | 24.22 | 1.67 |  | 25.51 |
| png_encode | 0.0053 | 0.0471 | 0.0466 | 8.94 | 0.00 | 0.03 | 4060 | 52620 | 41.73 | 4.67 |  | 14.59 |
| y4m_copy | 0.0020 | 0.0388 | 0.0367 | 19.85 | 0.00 | 0.05 | 3136 | 53052 | 112.48 | 5.67 |  |  |
| scale_bilinear | 0.0051 | 0.0484 | 0.0459 | 9.57 | 0.00 | 0.05 | 3648 | 55344 | 14.42 | 1.51 |  | 3.80 |
| scale_bilinear_quarter | 0.0033 | 0.0469 | 0.0454 | 14.13 | 0.00 | 0.04 | 3540 | 55464 | 21.98 | 1.56 |  | 1.45 |
| scale_bilinear_alt | 0.0342 | 0.0690 | 0.0692 | 2.02 | 0.02 | 0.06 | 6220 | 56412 | 2.13 | 1.06 |  | 8.99 |
| scale_bicubic | 0.0074 | 0.0512 | 0.0490 | 6.95 | 0.00 | 0.04 | 3552 | 55472 | 9.90 | 1.42 |  | 2.61 |
| scale_bicubic_quarter | 0.0038 | 0.0475 | 0.0476 | 12.45 | 0.00 | 0.04 | 3536 | 55444 | 19.11 | 1.54 |  | 1.26 |
| scale_bicubic_alt | 0.0739 | 0.0756 | 0.0710 | 1.02 | 0.06 | 0.07 | 6392 | 56656 | 0.99 | 0.97 |  | 4.16 |
| crop | 0.0038 | 0.0449 | 0.0449 | 11.97 | 0.00 | 0.03 | 3556 | 54552 | 19.42 | 1.62 |  | 5.11 |
| pixfmt_yuv420 | 0.0031 | 0.0478 | 0.0462 | 15.63 | 0.00 | 0.04 | 3544 | 55044 | 23.85 | 1.53 |  |  |
| pixfmt_gray | 0.0029 | 0.0468 | 0.0461 | 16.18 | 0.00 | 0.04 | 3648 | 54820 | 25.22 | 1.56 |  | 26.56 |
| pixfmt_rgba | 0.0033 | 0.0474 | 0.0468 | 14.52 | 0.00 | 0.04 | 3812 | 54812 | 22.35 | 1.54 |  | 23.54 |
| volume | 0.0028 | 0.0501 | 0.0476 | 17.95 | 0.00 | 0.03 | 3788 | 53396 | 60.35 | 3.36 | 31639753 |  |
| resample_44k_48k | 0.0030 | 0.0498 | 0.0505 | 16.60 | 0.00 | 0.04 | 3940 | 53480 | 56.09 | 3.38 | 29408540 |  |
| resample_48k_16k | 0.0022 | 0.0484 | 0.0475 | 21.87 | 0.00 | 0.04 | 3660 | 53396 | 82.79 | 3.79 | 43404152 |  |
| channel_mix_mono | 0.0019 | 0.0504 | 0.0489 | 26.87 | 0.00 | 0.03 | 3324 | 53604 | 89.79 | 3.34 | 47077133 |  |
| channel_mix_51_stereo | 0.0031 | 0.0540 | 0.0532 | 17.69 | 0.00 | 0.05 | 5452 | 53460 | 179.95 | 10.17 | 94344322 |  |
| chain_vf | 0.0039 | 0.0491 | 0.0467 | 12.49 | 0.00 | 0.04 | 3544 | 54956 | 18.55 | 1.48 |  |  |
| chain_af | 0.0031 | 0.0548 | 0.0497 | 17.77 | 0.00 | 0.04 | 3792 | 53604 | 54.63 | 3.07 | 28640494 |  |
| probe_wav | 0.0006 | 0.0474 | 0.0457 | 80.97 | 0.00 | 0.04 | 2152 | 52212 | 287.80 | 3.55 |  |  |
| probe_flac | 0.0005 | 0.0387 | 0.0395 | 79.99 | 0.00 | 0.02 | 1896 | 51964 | 41.64 | 0.52 |  |  |
| probe_png | 0.0013 | 0.0398 | 0.0387 | 29.88 | 0.00 | 0.03 | 2536 | 51936 | 54.80 | 1.83 |  |  |
| probe_y4m | 0.0006 | 0.0394 | 0.0362 | 62.25 | 0.00 | 0.03 | 2236 | 51800 | 347.77 | 5.59 |  |  |
| probe_mp4 | 0.0005 | 0.0421 | 0.0409 | 76.94 | 0.00 | 0.03 | 2088 | 55768 | 81.91 | 1.06 |  |  |
| probe_mov | 0.0005 | 0.0417 | 0.0398 | 76.65 | 0.00 | 0.02 | 2024 | 54360 | 65.06 | 0.85 |  |  |
| probe_ogg | 0.0005 | 0.0396 | 0.0403 | 74.72 | 0.00 | 0.03 | 1892 | 52312 | 23.54 | 0.32 |  |  |

![speedup light](bench/charts/speedup_light.png)

![times light](bench/charts/times_light.png)

#### light win / loss

| Operation | speedup | verdict |
|---|---:|---|
| scale_bicubic_alt | 1.02 | tie |
| scale_bilinear_alt | 2.02 | win |
| flac_encode | 2.19 | win |
| scale_bicubic | 6.95 | win |
| wav_s16_to_f32 | 8.75 | win |
| png_encode | 8.94 | win |
| scale_bilinear | 9.57 | win |
| crop | 11.97 | win |
| scale_bicubic_quarter | 12.45 | win |
| chain_vf | 12.49 | win |
| scale_bilinear_quarter | 14.13 | win |
| flac_decode | 14.43 | win |
| png_decode | 14.47 | win |
| pixfmt_rgba | 14.52 | win |
| pixfmt_yuv420 | 15.63 | win |
| wav_f32_to_s16 | 15.81 | win |
| pixfmt_gray | 16.18 | win |
| resample_44k_48k | 16.60 | win |
| channel_mix_51_stereo | 17.69 | not comparable |
| chain_af | 17.77 | win |
| volume | 17.95 | win |
| y4m_copy | 19.85 | win |
| wav_u8_to_s16 | 19.99 | win |
| wav_s16_to_s32 | 20.50 | win |
| wav_s16_to_s24 | 21.65 | win |
| resample_48k_16k | 21.87 | win |
| wav_s16_to_u8 | 24.53 | win |
| wav_copy | 25.77 | win |
| channel_mix_mono | 26.87 | win |
| probe_png | 29.88 | win |
| probe_y4m | 62.25 | win |
| probe_ogg | 74.72 | win |
| probe_mov | 76.65 | win |
| probe_mp4 | 76.94 | win |
| probe_flac | 79.99 | win |
| probe_wav | 80.97 | win |

### medium

Medium jobs are long enough that codec and filter cost start to show. FLAC encode is already the large loss.

Geometric mean speedup: 2.035 across all 35 operations, 1.221 without probes. `channel_mix_51_stereo` is omitted from both means.

| Operation | blood s | ffmpeg s | ffmpeg -threads 1 s | speedup | blood CPU s | ffmpeg CPU s | blood RSS KiB | ffmpeg RSS KiB | blood MiB/s | ffmpeg MiB/s | blood samples/s | blood Mpix/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| wav_copy | 0.0627 | 0.1925 | 0.1920 | 3.07 | 0.05 | 0.23 | 79808 | 53072 | 241.48 | 78.63 | 126604938 |  |
| wav_s16_to_f32 | 0.3947 | 0.2091 | 0.2057 | 0.53 | 0.39 | 0.22 | 141440 | 53692 | 38.36 | 72.42 | 20112280 |  |
| wav_s16_to_s24 | 0.1083 | 0.2018 | 0.2098 | 1.86 | 0.09 | 0.21 | 126156 | 53380 | 139.83 | 75.02 | 73311594 |  |
| wav_s16_to_u8 | 0.0792 | 0.1819 | 0.1714 | 2.30 | 0.07 | 0.21 | 87524 | 53084 | 191.08 | 83.22 | 100182759 |  |
| wav_s16_to_s32 | 0.1210 | 0.1821 | 0.1911 | 1.50 | 0.10 | 0.21 | 141632 | 53692 | 125.09 | 83.14 | 65581080 |  |
| wav_u8_to_s16 | 0.0690 | 0.1134 | 0.1153 | 1.64 | 0.06 | 0.13 | 87532 | 53432 | 109.74 | 66.73 | 57536683 |  |
| wav_f32_to_s16 | 0.1598 | 0.2837 | 0.2772 | 1.77 | 0.14 | 0.35 | 141644 | 53204 | 189.46 | 106.75 | 99331661 |  |
| flac_decode | 0.1608 | 0.0870 | 0.1182 | 0.54 | 0.15 | 0.12 | 80860 | 53712 | 6.92 | 12.79 | 3625580 |  |
| flac_encode | 2.1065 | 0.2674 | 0.2461 | 0.13 | 2.09 | 0.28 | 126016 | 57024 | 7.19 | 56.63 | 3768402 |  |
| png_decode | 0.0416 | 0.0898 | 0.0902 | 2.16 | 0.03 | 0.08 | 23512 | 65716 | 22.39 | 10.39 |  | 49.81 |
| png_encode | 0.0880 | 0.1232 | 0.1244 | 1.40 | 0.08 | 0.11 | 28608 | 61736 | 67.42 | 48.14 |  | 23.57 |
| y4m_copy | 0.1174 | 0.0922 | 0.0853 | 0.79 | 0.09 | 0.08 | 133196 | 61144 | 269.43 | 343.19 |  |  |
| scale_bilinear | 0.0856 | 0.1087 | 0.1055 | 1.27 | 0.08 | 0.11 | 29660 | 66124 | 10.89 | 8.58 |  | 6.06 |
| scale_bilinear_quarter | 0.0488 | 0.0907 | 0.0915 | 1.86 | 0.04 | 0.09 | 29760 | 63092 | 19.09 | 10.28 |  | 2.65 |
| scale_bilinear_alt | 0.1451 | 0.1437 | 0.1467 | 0.99 | 0.16 | 0.14 | 33104 | 70864 | 6.43 | 6.49 |  | 8.04 |
| scale_bicubic | 0.1605 | 0.1176 | 0.1152 | 0.73 | 0.15 | 0.11 | 29636 | 66564 | 5.81 | 7.93 |  | 3.23 |
| scale_bicubic_quarter | 0.0680 | 0.0999 | 0.0967 | 1.47 | 0.06 | 0.09 | 29636 | 64196 | 13.72 | 9.33 |  | 1.91 |
| scale_bicubic_alt | 0.3080 | 0.1533 | 0.1538 | 0.50 | 0.30 | 0.16 | 33100 | 71492 | 3.03 | 6.08 |  | 3.79 |
| crop | 0.0563 | 0.0858 | 0.0870 | 1.53 | 0.05 | 0.09 | 29636 | 62016 | 16.57 | 10.87 |  | 9.22 |
| pixfmt_yuv420 | 0.0554 | 0.1013 | 0.0944 | 1.83 | 0.04 | 0.09 | 32760 | 69164 | 16.83 | 9.20 |  |  |
| pixfmt_gray | 0.0432 | 0.0950 | 0.0913 | 2.20 | 0.04 | 0.08 | 29688 | 66100 | 21.58 | 9.82 |  | 47.99 |
| pixfmt_rgba | 0.0561 | 0.0980 | 0.0978 | 1.75 | 0.06 | 0.11 | 37732 | 73848 | 16.62 | 9.52 |  | 36.97 |
| volume | 0.1490 | 0.2033 | 0.1583 | 1.36 | 0.15 | 0.18 | 141760 | 54028 | 101.58 | 74.49 | 53257902 |  |
| resample_44k_48k | 0.1885 | 0.1821 | 0.1824 | 0.97 | 0.16 | 0.20 | 159840 | 53844 | 80.31 | 83.14 | 42107406 |  |
| resample_48k_16k | 0.1190 | 0.1737 | 0.1714 | 1.46 | 0.11 | 0.20 | 137040 | 53524 | 138.51 | 94.90 | 72617672 |  |
| channel_mix_mono | 0.0784 | 0.1436 | 0.1433 | 1.83 | 0.07 | 0.16 | 95184 | 53320 | 193.06 | 105.47 | 101219880 |  |
| channel_mix_51_stereo | 0.2402 | 0.4646 | 0.4632 | 1.93 | 0.22 | 0.61 | 288960 | 53668 | 205.85 | 106.41 | 107925203 |  |
| chain_vf | 0.0697 | 0.0857 | 0.0844 | 1.23 | 0.06 | 0.08 | 29672 | 62364 | 13.38 | 10.88 |  |  |
| chain_af | 0.1792 | 0.1653 | 0.1666 | 0.92 | 0.18 | 0.20 | 141640 | 53448 | 84.50 | 91.62 | 44304259 |  |
| probe_wav | 0.0069 | 0.0412 | 0.0416 | 6.00 | 0.01 | 0.03 | 17384 | 52340 | 2206.96 | 367.86 |  |  |
| probe_flac | 0.0011 | 0.0363 | 0.0361 | 34.22 | 0.00 | 0.03 | 3112 | 51780 | 1047.61 | 30.62 |  |  |
| probe_png | 0.0171 | 0.0526 | 0.0528 | 3.07 | 0.01 | 0.04 | 15976 | 56228 | 54.43 | 17.73 |  |  |
| probe_y4m | 0.0176 | 0.0360 | 0.0360 | 2.05 | 0.01 | 0.03 | 34408 | 52044 | 1802.04 | 878.68 |  |  |
| probe_mp4 | 0.0005 | 0.0406 | 0.0397 | 75.28 | 0.00 | 0.03 | 2024 | 55904 | 183.27 | 2.43 |  |  |
| probe_mov | 0.0005 | 0.0388 | 0.0389 | 76.03 | 0.00 | 0.03 | 2080 | 54800 | 175.12 | 2.30 |  |  |
| probe_ogg | 0.0011 | 0.0359 | 0.0349 | 31.89 | 0.00 | 0.03 | 3048 | 52384 | 988.52 | 31.00 |  |  |

![speedup medium](bench/charts/speedup_medium.png)

![times medium](bench/charts/times_medium.png)

#### medium win / loss

| Operation | speedup | verdict |
|---|---:|---|
| flac_encode | 0.13 | loss |
| scale_bicubic_alt | 0.50 | loss |
| wav_s16_to_f32 | 0.53 | loss |
| flac_decode | 0.54 | loss |
| scale_bicubic | 0.73 | loss |
| y4m_copy | 0.79 | loss |
| chain_af | 0.92 | loss |
| resample_44k_48k | 0.97 | tie |
| scale_bilinear_alt | 0.99 | tie |
| chain_vf | 1.23 | win |
| scale_bilinear | 1.27 | win |
| volume | 1.36 | win |
| png_encode | 1.40 | win |
| resample_48k_16k | 1.46 | win |
| scale_bicubic_quarter | 1.47 | win |
| wav_s16_to_s32 | 1.50 | win |
| crop | 1.53 | win |
| wav_u8_to_s16 | 1.64 | win |
| pixfmt_rgba | 1.75 | win |
| wav_f32_to_s16 | 1.77 | win |
| pixfmt_yuv420 | 1.83 | win |
| channel_mix_mono | 1.83 | win |
| scale_bilinear_quarter | 1.86 | win |
| wav_s16_to_s24 | 1.86 | win |
| channel_mix_51_stereo | 1.93 | not comparable |
| probe_y4m | 2.05 | win |
| png_decode | 2.16 | win |
| pixfmt_gray | 2.20 | win |
| wav_s16_to_u8 | 2.30 | win |
| probe_png | 3.07 | win |
| wav_copy | 3.07 | win |
| probe_wav | 6.00 | win |
| probe_ogg | 31.89 | win |
| probe_flac | 34.22 | win |
| probe_mp4 | 75.28 | win |
| probe_mov | 76.03 | win |

### heavy

Heavy jobs are the speed comparison that matters. Memory also separates the two programs: blood-ffmpeg holds the whole file.

Geometric mean speedup: 0.978 across all 35 operations, 0.717 without probes. `channel_mix_51_stereo` is omitted from both means.

| Operation | blood s | ffmpeg s | ffmpeg -threads 1 s | speedup | blood CPU s | ffmpeg CPU s | blood RSS KiB | ffmpeg RSS KiB | blood MiB/s | ffmpeg MiB/s | blood samples/s | blood Mpix/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| wav_copy | 1.8645 | 2.7176 | 2.6833 | 1.46 | 1.96 | 2.46 | 1242440 | 53424 | 162.41 | 111.43 | 85147049 |  |
| wav_s16_to_f32 | 9.1051 | 3.1235 | 3.2154 | 0.34 | 9.44 | 4.34 | 2172660 | 53588 | 33.26 | 96.95 | 17436348 |  |
| wav_s16_to_s24 | 2.9274 | 2.7335 | 2.7758 | 0.93 | 3.20 | 3.80 | 2017612 | 53876 | 103.44 | 110.78 | 54231987 |  |
| wav_s16_to_u8 | 2.0603 | 2.8804 | 2.5582 | 1.40 | 2.25 | 3.90 | 1707472 | 53672 | 146.98 | 105.13 | 77057576 |  |
| wav_s16_to_s32 | 3.7962 | 2.3989 | 2.1940 | 0.63 | 3.69 | 2.95 | 2172656 | 53848 | 79.77 | 126.23 | 41821061 |  |
| wav_u8_to_s16 | 2.1695 | 1.5076 | 1.4308 | 0.69 | 2.26 | 1.99 | 1397496 | 53256 | 69.79 | 100.43 | 36588525 |  |
| wav_f32_to_s16 | 4.1069 | 5.0649 | 3.7246 | 1.23 | 4.33 | 4.73 | 2792784 | 53532 | 147.47 | 119.57 | 77314465 |  |
| flac_decode | 4.1138 | 1.2058 | 1.6689 | 0.29 | 4.25 | 2.20 | 1575140 | 53952 | 5.37 | 18.33 | 2816842 |  |
| flac_encode | 42.6033 | 3.6238 | 3.7670 | 0.09 | 42.70 | 4.34 | 2172672 | 58104 | 7.11 | 83.56 | 3726471 |  |
| png_decode | 0.1790 | 0.2180 | 0.2149 | 1.22 | 0.18 | 0.21 | 86236 | 102156 | 19.33 | 15.88 |  | 46.34 |
| png_encode | 0.3422 | 0.3322 | 0.3327 | 0.97 | 0.33 | 0.32 | 103396 | 101968 | 69.35 | 71.44 |  | 24.24 |
| y4m_copy | 0.6248 | 0.2284 | 0.2313 | 0.37 | 0.81 | 0.22 | 764492 | 94596 | 284.85 | 779.10 |  |  |
| scale_bilinear | 0.3317 | 0.2654 | 0.2643 | 0.80 | 0.33 | 0.28 | 117104 | 95540 | 10.43 | 13.04 |  | 6.25 |
| scale_bilinear_quarter | 0.1972 | 0.2082 | 0.2119 | 1.06 | 0.18 | 0.21 | 110536 | 85740 | 17.55 | 16.62 |  | 2.63 |
| scale_bilinear_alt | 0.5469 | 0.3689 | 0.3712 | 0.67 | 0.54 | 0.39 | 124608 | 113308 | 6.33 | 9.38 |  | 8.53 |
| scale_bicubic | 0.5977 | 0.2948 | 0.2814 | 0.49 | 0.61 | 0.31 | 117196 | 96792 | 5.79 | 11.74 |  | 3.47 |
| scale_bicubic_quarter | 0.2833 | 0.2401 | 0.2262 | 0.85 | 0.25 | 0.24 | 110512 | 87288 | 12.22 | 14.41 |  | 1.83 |
| scale_bicubic_alt | 1.2119 | 0.4032 | 0.4074 | 0.33 | 1.19 | 0.44 | 124792 | 114708 | 2.86 | 8.58 |  | 3.85 |
| crop | 0.2314 | 0.2119 | 0.2135 | 0.92 | 0.22 | 0.21 | 117088 | 85580 | 14.95 | 16.34 |  | 8.96 |
| pixfmt_yuv420 | 0.1792 | 0.2200 | 0.2309 | 1.23 | 0.17 | 0.22 | 122740 | 107376 | 19.32 | 15.73 |  |  |
| pixfmt_gray | 0.1681 | 0.2077 | 0.2059 | 1.24 | 0.15 | 0.20 | 118608 | 98096 | 20.59 | 16.67 |  | 49.35 |
| pixfmt_rgba | 0.2220 | 0.2570 | 0.2498 | 1.16 | 0.25 | 0.28 | 142924 | 143356 | 15.59 | 13.47 |  | 37.37 |
| volume | 4.5126 | 2.6195 | 2.5753 | 0.58 | 4.84 | 3.59 | 2792756 | 53744 | 67.10 | 115.60 | 35181376 |  |
| resample_44k_48k | 5.2406 | 3.2776 | 3.4932 | 0.63 | 5.25 | 4.11 | 2929960 | 53768 | 57.78 | 92.39 | 30294463 |  |
| resample_48k_16k | 2.8504 | 3.6233 | 3.6006 | 1.27 | 3.17 | 4.65 | 2702020 | 54192 | 115.63 | 90.96 | 60622737 |  |
| channel_mix_mono | 2.0459 | 2.4522 | 2.8211 | 1.20 | 2.17 | 3.89 | 1862496 | 53812 | 148.01 | 123.49 | 77597717 |  |
| channel_mix_51_stereo | 5.9843 | 9.4360 | 9.2916 | 1.58 | 6.35 | 11.29 | 5739600 | 53532 | 165.23 | 104.79 | 86626826 |  |
| chain_vf | 0.2693 | 0.2022 | 0.2047 | 0.75 | 0.26 | 0.20 | 116652 | 84728 | 12.85 | 17.12 |  |  |
| chain_af | 5.5536 | 2.4469 | 2.4515 | 0.44 | 5.72 | 4.17 | 2792888 | 54012 | 54.53 | 123.75 | 28586896 |  |
| probe_wav | 0.1796 | 0.0446 | 0.0435 | 0.25 | 0.17 | 0.04 | 311852 | 52468 | 1685.93 | 6789.21 |  |  |
| probe_flac | 0.0131 | 0.0371 | 0.0368 | 2.82 | 0.01 | 0.03 | 24552 | 52096 | 1681.13 | 595.99 |  |  |
| probe_png | 0.0672 | 0.1016 | 0.1027 | 1.51 | 0.06 | 0.09 | 57572 | 79524 | 51.52 | 34.08 |  |  |
| probe_y4m | 0.1013 | 0.0384 | 0.0363 | 0.38 | 0.10 | 0.03 | 183984 | 51852 | 1757.03 | 4632.92 |  |  |
| probe_mp4 | 0.0005 | 0.0404 | 0.0399 | 74.63 | 0.00 | 0.03 | 2024 | 56004 | 182.56 | 2.45 |  |  |
| probe_mov | 0.0005 | 0.0373 | 0.0468 | 71.97 | 0.00 | 0.04 | 2024 | 54432 | 172.14 | 2.39 |  |  |
| probe_ogg | 0.0178 | 0.0427 | 0.0428 | 2.41 | 0.01 | 0.03 | 24680 | 52128 | 1251.50 | 520.31 |  |  |

![speedup heavy](bench/charts/speedup_heavy.png)

![times heavy](bench/charts/times_heavy.png)

#### heavy win / loss

| Operation | speedup | verdict |
|---|---:|---|
| flac_encode | 0.09 | loss |
| probe_wav | 0.25 | loss |
| flac_decode | 0.29 | loss |
| scale_bicubic_alt | 0.33 | loss |
| wav_s16_to_f32 | 0.34 | loss |
| y4m_copy | 0.37 | loss |
| probe_y4m | 0.38 | loss |
| chain_af | 0.44 | loss |
| scale_bicubic | 0.49 | loss |
| volume | 0.58 | loss |
| resample_44k_48k | 0.63 | loss |
| wav_s16_to_s32 | 0.63 | loss |
| scale_bilinear_alt | 0.67 | loss |
| wav_u8_to_s16 | 0.69 | loss |
| chain_vf | 0.75 | loss |
| scale_bilinear | 0.80 | loss |
| scale_bicubic_quarter | 0.85 | loss |
| crop | 0.92 | loss |
| wav_s16_to_s24 | 0.93 | loss |
| png_encode | 0.97 | tie |
| scale_bilinear_quarter | 1.06 | win |
| pixfmt_rgba | 1.16 | win |
| channel_mix_mono | 1.20 | win |
| png_decode | 1.22 | win |
| pixfmt_yuv420 | 1.23 | win |
| wav_f32_to_s16 | 1.23 | win |
| pixfmt_gray | 1.24 | win |
| resample_48k_16k | 1.27 | win |
| wav_s16_to_u8 | 1.40 | win |
| wav_copy | 1.46 | win |
| probe_png | 1.51 | win |
| channel_mix_51_stereo | 1.58 | not comparable |
| probe_ogg | 2.41 | win |
| probe_flac | 2.82 | win |
| probe_mov | 71.97 | win |
| probe_mp4 | 74.63 | win |

### Extra workloads

Light-tier content variants were timed. Medium and heavy content variants were correctness-checked only. 8K/4K extras and 60-minute audio are separate from the main heavy tier.

#### light_content

Geometric mean speedup: 16.037 across 22 operations, 16.037 without probes.

| Operation | blood s | ffmpeg s | ffmpeg -threads 1 s | speedup | blood CPU s | ffmpeg CPU s | blood RSS KiB | ffmpeg RSS KiB | blood MiB/s | ffmpeg MiB/s | blood samples/s | blood Mpix/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| content_wav_copy_silence | 0.0018 | 0.0504 | 0.0502 | 28.44 | 0.00 | 0.04 | 3032 | 53000 | 94.89 | 3.34 | 49750343 |  |
| content_flac_encode_silence | 0.0020 | 0.0538 | 0.0533 | 27.25 | 0.00 | 0.04 | 3540 | 56516 | 85.23 | 3.13 | 44685328 |  |
| content_volume_silence | 0.0026 | 0.0503 | 0.0549 | 19.03 | 0.00 | 0.04 | 3960 | 53472 | 63.62 | 3.34 | 33353360 |  |
| content_wav_copy_sine | 0.0016 | 0.0484 | 0.0474 | 30.07 | 0.00 | 0.04 | 3028 | 53028 | 104.59 | 3.48 | 54833210 |  |
| content_flac_encode_sine | 0.0244 | 0.0558 | 0.0536 | 2.29 | 0.02 | 0.04 | 3564 | 56700 | 6.91 | 3.01 | 3623437 |  |
| content_volume_sine | 0.0025 | 0.0490 | 0.0494 | 19.26 | 0.00 | 0.04 | 3960 | 53404 | 66.08 | 3.43 | 34643784 |  |
| content_wav_copy_noise | 0.0018 | 0.0487 | 0.0497 | 26.75 | 0.00 | 0.04 | 3144 | 53084 | 92.35 | 3.45 | 48415438 |  |
| content_flac_encode_noise | 0.0238 | 0.0517 | 0.0520 | 2.18 | 0.02 | 0.04 | 3536 | 56856 | 7.08 | 3.25 | 3713983 |  |
| content_volume_noise | 0.0028 | 0.0463 | 0.0445 | 16.37 | 0.00 | 0.04 | 3796 | 53556 | 59.51 | 3.64 | 31199129 |  |
| content_wav_copy_mono | 0.0014 | 0.0445 | 0.0439 | 32.80 | 0.00 | 0.03 | 2756 | 53348 | 62.05 | 1.89 | 32534462 |  |
| content_flac_encode_mono | 0.0039 | 0.0488 | 0.0496 | 12.39 | 0.00 | 0.04 | 2908 | 56628 | 21.38 | 1.73 | 11210211 |  |
| content_volume_mono | 0.0018 | 0.0480 | 0.0489 | 26.44 | 0.00 | 0.04 | 3012 | 53208 | 46.35 | 1.75 | 24302465 |  |
| content_wav_copy_u8 | 0.0015 | 0.0413 | 0.0405 | 28.40 | 0.00 | 0.04 | 2756 | 52960 | 57.84 | 2.04 | 30324026 |  |
| content_wav_copy_s24 | 0.0021 | 0.0436 | 0.0439 | 20.36 | 0.00 | 0.04 | 3704 | 53232 | 117.95 | 5.79 | 61837434 |  |
| content_wav_copy_s32 | 0.0024 | 0.0446 | 0.0429 | 18.76 | 0.00 | 0.03 | 3924 | 53048 | 141.49 | 7.54 | 74183367 |  |
| content_wav_copy_f32 | 0.0024 | 0.0434 | 0.0429 | 17.91 | 0.00 | 0.03 | 4084 | 53348 | 138.94 | 7.76 | 72846656 |  |
| content_png_decode_gradient | 0.0029 | 0.0448 | 0.0460 | 15.64 | 0.00 | 0.03 | 3400 | 55308 | 1.44 | 0.09 |  |  |
| content_scale_gradient | 0.0040 | 0.0466 | 0.0461 | 11.55 | 0.00 | 0.04 | 3536 | 55572 | 1.02 | 0.09 |  | 4.76 |
| content_png_decode_testsrc | 0.0025 | 0.0417 | 0.0443 | 16.86 | 0.00 | 0.04 | 3060 | 53964 | 3.40 | 0.20 |  |  |
| content_scale_testsrc | 0.0035 | 0.0451 | 0.0453 | 12.83 | 0.00 | 0.03 | 3388 | 55396 | 2.39 | 0.19 |  | 5.46 |
| content_png_decode_odd | 0.0023 | 0.0406 | 0.0397 | 17.38 | 0.00 | 0.03 | 3392 | 54068 | 1.12 | 0.06 |  |  |
| content_scale_odd | 0.0036 | 0.0443 | 0.0458 | 12.32 | 0.00 | 0.03 | 3548 | 55560 | 0.73 | 0.06 |  | 5.26 |

#### heavy_extra

Geometric mean speedup: 0.551 across 5 operations, 0.505 without probes.

| Operation | blood s | ffmpeg s | ffmpeg -threads 1 s | speedup | blood CPU s | ffmpeg CPU s | blood RSS KiB | ffmpeg RSS KiB | blood MiB/s | ffmpeg MiB/s | blood samples/s | blood Mpix/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| png_decode_8k | 0.8343 | 0.5419 | 0.5378 | 0.65 | 0.80 | 0.48 | 303312 | 247280 | 3.74 | 5.76 |  | 39.77 |
| png_encode_8k | 0.9482 | 0.5578 | 0.5604 | 0.59 | 0.92 | 0.54 | 394916 | 252260 | 100.11 | 170.16 |  | 34.99 |
| scale_bilinear_8k | 1.2190 | 0.5435 | 0.5383 | 0.45 | 1.30 | 0.65 | 421768 | 207824 | 2.56 | 5.74 |  | 6.80 |
| y4m_copy_4k | 1.2597 | 0.4817 | 0.4265 | 0.38 | 1.05 | 0.42 | 1205056 | 182700 | 226.06 | 591.20 |  |  |
| probe_png_8k | 0.2490 | 0.1948 | 0.1933 | 0.78 | 0.24 | 0.18 | 202668 | 151772 | 12.53 | 16.02 |  |  |

#### heavy60

Geometric mean speedup: 0.362 across 4 operations, 0.362 without probes.

| Operation | blood s | ffmpeg s | ffmpeg -threads 1 s | speedup | blood CPU s | ffmpeg CPU s | blood RSS KiB | ffmpeg RSS KiB | blood MiB/s | ffmpeg MiB/s | blood samples/s | blood Mpix/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| wav_copy | 3.4411 | 5.0319 | 4.7122 | 1.46 | 3.03 | 6.43 | 2482740 | 53424 | 175.99 | 120.36 | 92271834 |  |
| flac_decode | 8.7969 | 2.6808 | 3.5006 | 0.30 | 8.29 | 4.50 | 3148224 | 53976 | 5.02 | 16.49 | 2634345 |  |
| volume | 9.2255 | 4.1232 | 3.9687 | 0.45 | 8.85 | 5.24 | 5583436 | 53888 | 65.65 | 146.88 | 34417600 |  |
| flac_encode | 85.0443 | 7.3605 | 7.8070 | 0.09 | 84.76 | 8.80 | 4343104 | 58472 | 7.12 | 82.28 | 3733583 |  |

![extras](bench/charts/speedup_extras.png)

![scaling](bench/charts/scaling.png)

## Wins, losses, and causes

Heavy-tier wins (speedup ≥ 1.05): wav_copy, wav_s16_to_u8, wav_f32_to_s16, png_decode, scale_bilinear_quarter, pixfmt_yuv420, pixfmt_gray, pixfmt_rgba, resample_48k_16k, channel_mix_mono, probe_flac, probe_png, probe_mp4, probe_mov, probe_ogg.

Heavy-tier losses (speedup ≤ 0.95): wav_s16_to_f32, wav_s16_to_s24, wav_s16_to_s32, wav_u8_to_s16, flac_decode, flac_encode, y4m_copy, scale_bilinear, scale_bilinear_alt, scale_bicubic, scale_bicubic_quarter, scale_bicubic_alt, crop, volume, resample_44k_48k, chain_vf, chain_af, probe_wav, probe_y4m.

Heavy-tier ties: png_encode.

| Result | Cause |
|---|---|
| Light-tier wins on almost every operation | FFmpeg startup is about 37 ms; blood-ffmpeg startup is about 0.5 ms. The job itself is shorter than that gap. |
| Heavy WAV copy is faster and bit-exact | WAV copy still demuxes PCM into frames and remuxes, with no codec transform. That work is small next to FFmpeg's process start and general mux path. |
| Heavy WAV copy uses 1213 MiB RSS | The pipeline reads the whole file into memory. FFmpeg streams and stays near 52 MiB. |
| FLAC encode is the largest speed and size loss | Encode uses fixed predictors and scalar search. There is no LPC. Heavy output is 27524134 bytes versus 23175912 for FFmpeg. |
| FLAC decode is slower on medium and heavy files | The decoder is scalar Blood. libFLAC in FFmpeg is a mature C implementation. |
| Y4M copy and large WAV/Y4M probe lose as files grow | Whole-file I/O. A 2.80 GB Y4M copy used 12428744 KiB RSS in blood-ffmpeg versus 106452 KiB in FFmpeg. |
| Scale is often slower, and not bit-exact with FFmpeg | Scale is scalar and goes through RGB. FFmpeg uses a different kernel and SIMD. Heavy bicubic PSNR versus FFmpeg is 38.26 dB. Heavy crop finished in 0.231 s versus 0.212 s, with PSNR 99.00 dB and SSIM 1.0000 versus FFmpeg. |
| PNG decode wins on 4K and loses on 8K | 4K decode was 0.179 s versus 0.218 s. 8K decode was 0.834 s versus 0.542 s. 8K decode RSS was 303312 KiB versus 247280 KiB. |
| PNG encode is a heavy-tier tie and sometimes smaller | Heavy PNG output was 2934557 bytes versus 3629047. Filters differ; both round-trip bit-exact. |
| 48 kHz to 16 kHz resample wins; 44.1 kHz to 48 kHz loses on heavy | The resampler is linear interpolation, not libswresample. The two rate pairs are different amounts of work. |
| Sequential batch is much faster | Each FFmpeg process pays startup. 500 sequential copies: blood-ffmpeg 903.8 files/s, FFmpeg 22.9 files/s. |
| Parallel batch does not help blood-ffmpeg on tiny files | 500-file parallel blood-ffmpeg fell to 359.0 files/s. The per-file work is already under 2 ms, so `parallel` adds overhead. |
| 5.1 to stereo is not a win | Channel copy is cheaper than a layout downmix and produces different samples (PSNR 31.74 dB, maxdiff 1199). |

## Compression size

| Tier | Operation | blood bytes | ffmpeg bytes | source bytes | blood/ffmpeg |
|---|---|---:|---:|---:|---:|
| light | flac_encode | 15330 | 21122 | 176478 | 0.726 |
| light | png_encode | 66495 | 76457 | 230400 | 0.870 |
| medium | flac_encode | 1374837 | 1166123 | 15876078 | 1.179 |
| medium | png_encode | 944126 | 977546 | 6220800 | 0.966 |
| heavy | flac_encode | 27524134 | 23175912 | 317520078 | 1.188 |
| heavy | png_encode | 2934557 | 3629047 | 24883200 | 0.809 |
| heavy60 | flac_encode | 55040181 | 46348020 | 635040078 | 1.188 |

FLAC encode is lossless: FFmpeg decodes the blood-ffmpeg bitstream back to the source PCM. The file is larger than libFLAC at the default level once the input is longer than the light tier. PNG encode is also lossless and sometimes smaller because the filters differ.

![output size](bench/charts/output_size.png)

## Memory and CPU

Heavy peak RSS is the important memory row. blood-ffmpeg grows with the file. FFmpeg stays near 50–140 MiB on these jobs.

| Operation | blood MiB | ffmpeg MiB | blood CPU s | ffmpeg CPU s |
|---|---:|---:|---:|---:|
| wav_copy | 1213.3 | 52.2 | 1.96 | 2.46 |
| wav_s16_to_f32 | 2121.7 | 52.3 | 9.44 | 4.34 |
| wav_s16_to_s24 | 1970.3 | 52.6 | 3.20 | 3.80 |
| wav_s16_to_u8 | 1667.5 | 52.4 | 2.25 | 3.90 |
| wav_s16_to_s32 | 2121.7 | 52.6 | 3.69 | 2.95 |
| wav_u8_to_s16 | 1364.7 | 52.0 | 2.26 | 1.99 |
| wav_f32_to_s16 | 2727.3 | 52.3 | 4.33 | 4.73 |
| flac_decode | 1538.2 | 52.7 | 4.25 | 2.20 |
| flac_encode | 2121.8 | 56.7 | 42.70 | 4.34 |
| png_decode | 84.2 | 99.8 | 0.18 | 0.21 |
| png_encode | 101.0 | 99.6 | 0.33 | 0.32 |
| y4m_copy | 746.6 | 92.4 | 0.81 | 0.22 |
| scale_bilinear | 114.4 | 93.3 | 0.33 | 0.28 |
| scale_bilinear_quarter | 107.9 | 83.7 | 0.18 | 0.21 |
| scale_bilinear_alt | 121.7 | 110.7 | 0.54 | 0.39 |
| scale_bicubic | 114.4 | 94.5 | 0.61 | 0.31 |
| scale_bicubic_quarter | 107.9 | 85.2 | 0.25 | 0.24 |
| scale_bicubic_alt | 121.9 | 112.0 | 1.19 | 0.44 |
| crop | 114.3 | 83.6 | 0.22 | 0.21 |
| pixfmt_yuv420 | 119.9 | 104.9 | 0.17 | 0.22 |
| pixfmt_gray | 115.8 | 95.8 | 0.15 | 0.20 |
| pixfmt_rgba | 139.6 | 140.0 | 0.25 | 0.28 |
| volume | 2727.3 | 52.5 | 4.84 | 3.59 |
| resample_44k_48k | 2861.3 | 52.5 | 5.25 | 4.11 |
| resample_48k_16k | 2638.7 | 52.9 | 3.17 | 4.65 |
| channel_mix_mono | 1818.8 | 52.6 | 2.17 | 3.89 |
| channel_mix_51_stereo | 5605.1 | 52.3 | 6.35 | 11.29 |
| chain_vf | 113.9 | 82.7 | 0.26 | 0.20 |
| chain_af | 2727.4 | 52.7 | 5.72 | 4.17 |
| probe_wav | 304.5 | 51.2 | 0.17 | 0.04 |
| probe_flac | 24.0 | 50.9 | 0.01 | 0.03 |
| probe_png | 56.2 | 77.7 | 0.06 | 0.09 |
| probe_y4m | 179.7 | 50.6 | 0.10 | 0.03 |
| probe_mp4 | 2.0 | 54.7 | 0.00 | 0.03 |
| probe_mov | 2.0 | 53.2 | 0.00 | 0.04 |
| probe_ogg | 24.1 | 50.9 | 0.01 | 0.03 |

![memory](bench/charts/memory_heavy.png)

![cpu](bench/charts/cpu_heavy.png)

## Batch

### 500 files, 0.25 s stereo WAV copy

| Mode | files | jobs | runs | median s | mean s | stddev s | min s | max s | files/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| blood_seq | 500 | 1 | 5 | 0.553 | 0.550 | 0.008 | 0.536 | 0.558 | 903.8 |
| blood_par | 500 | 4 | 5 | 1.393 | 1.395 | 0.034 | 1.351 | 1.454 | 359.0 |
| ffmpeg_seq | 500 | 1 | 5 | 21.831 | 21.869 | 0.397 | 21.370 | 22.574 | 22.9 |
| ffmpeg_par | 500 | 4 | 5 | 6.437 | 6.481 | 0.130 | 6.381 | 6.736 | 77.7 |
| ffmpeg1_seq | 500 | 1 | 5 | 21.958 | 21.755 | 0.295 | 21.258 | 22.001 | 22.8 |
| ffmpeg1_par | 500 | 4 | 5 | 6.255 | 6.267 | 0.024 | 6.240 | 6.306 | 79.9 |

### 1000 files, 0.25 s stereo WAV copy

| Mode | files | jobs | runs | median s | mean s | stddev s | min s | max s | files/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| blood_seq | 1000 | 1 | 3 | 1.125 | 1.112 | 0.023 | 1.080 | 1.132 | 888.7 |
| blood_par | 1000 | 4 | 3 | 2.494 | 2.477 | 0.030 | 2.435 | 2.502 | 400.9 |
| ffmpeg_seq | 1000 | 1 | 3 | 42.282 | 42.070 | 0.935 | 40.833 | 43.095 | 23.7 |
| ffmpeg_par | 1000 | 4 | 3 | 12.580 | 12.836 | 0.440 | 12.473 | 13.455 | 79.5 |
| ffmpeg1_seq | 1000 | 1 | 3 | 42.649 | 43.071 | 1.446 | 41.549 | 45.015 | 23.4 |
| ffmpeg1_par | 1000 | 4 | 3 | 11.520 | 11.542 | 0.077 | 11.462 | 11.646 | 86.8 |

Sequential blood-ffmpeg is ahead because each FFmpeg process pays startup. Parallel FFmpeg improves. Parallel blood-ffmpeg got slower than its own sequential run on this 4-core host.

![batch](bench/charts/batch_throughput.png)

## Correctness

183/183 checks met the criteria written in `bench/campaign.py`. 69 records are bit-exact. A pass on scale, resample, volume, or 5.1 mix means the output stayed inside the stated tolerance. It does not mean the samples match FFmpeg.

| Tier | Operation | result | detail |
|---|---|---|---|
| light | wav_copy | pass | bit-exact |
| light | wav_s16_to_f32 | pass | maxdiff 0 |
| light | wav_s16_to_s24 | pass | maxdiff 0 |
| light | wav_s16_to_u8 | pass | maxdiff 0 |
| light | wav_s16_to_s32 | pass | maxdiff 0 |
| light | wav_u8_to_s16 | pass | maxdiff 0 |
| light | wav_f32_to_s16 | pass | maxdiff 0 |
| light | flac_decode | pass | bit-exact |
| light | flac_encode | pass | bit-exact |
| light | png_decode | pass | bit-exact |
| light | png_encode | pass | bit-exact |
| light | y4m_copy | pass | bit-exact |
| light | scale_bilinear | pass | psnr 35.73 dB, ssim 0.9987 |
| light | scale_bilinear_quarter | pass | psnr 26.90 dB, ssim 0.9924 |
| light | scale_bilinear_alt | pass | psnr 60.84 dB, ssim 1.0000 |
| light | scale_bicubic | pass | psnr 33.34 dB, ssim 0.9983 |
| light | scale_bicubic_quarter | pass | psnr 25.81 dB, ssim 0.9909 |
| light | scale_bicubic_alt | pass | psnr 52.51 dB, ssim 1.0000 |
| light | crop | pass | psnr 99.00 dB, ssim 1.0000 |
| light | pixfmt_yuv420 | pass | psnr 48.26 dB |
| light | pixfmt_gray | pass | psnr 51.74 dB |
| light | pixfmt_rgba | pass | psnr 99.00 dB |
| light | volume | pass | maxdiff 1 |
| light | resample_44k_48k | pass | psnr 92.81 dB |
| light | resample_48k_16k | pass | psnr 89.23 dB |
| light | channel_mix_mono | pass | maxdiff 0, psnr 99.00 dB |
| light | channel_mix_51_stereo | pass | maxdiff 1199, psnr 31.74 dB, layout not matched |
| light | chain_vf | pass | psnr 37.93 dB |
| light | chain_af | pass | psnr 87.86 dB |
| light | probe_wav | pass | probe_fields |
| light | probe_flac | pass | probe_fields |
| light | probe_png | pass | probe_fields |
| light | probe_y4m | pass | probe_fields |
| light | probe_mp4 | pass | probe_fields |
| light | probe_mov | pass | probe_fields |
| light | probe_ogg | pass | probe_fields |
| light | content_wav_copy_silence | pass | bit-exact |
| light | content_flac_encode_silence | pass | bit-exact |
| light | content_volume_silence | pass | maxdiff 0 |
| light | content_wav_copy_sine | pass | bit-exact |
| light | content_flac_encode_sine | pass | bit-exact |
| light | content_volume_sine | pass | maxdiff 1 |
| light | content_wav_copy_noise | pass | bit-exact |
| light | content_flac_encode_noise | pass | bit-exact |
| light | content_volume_noise | pass | maxdiff 1 |
| light | content_wav_copy_mono | pass | bit-exact |
| light | content_flac_encode_mono | pass | bit-exact |
| light | content_volume_mono | pass | maxdiff 1 |
| light | content_wav_copy_u8 | pass | bit-exact |
| light | content_wav_copy_s24 | pass | bit-exact |
| light | content_wav_copy_s32 | pass | bit-exact |
| light | content_wav_copy_f32 | pass | bit-exact |
| light | content_png_decode_gradient | pass | bit-exact |
| light | content_scale_gradient | pass | psnr 60.29 dB, ssim 1.0000 |
| light | content_png_decode_testsrc | pass | bit-exact |
| light | content_scale_testsrc | pass | psnr 33.20 dB, ssim 0.9966 |
| light | content_png_decode_odd | pass | bit-exact |
| light | content_scale_odd | pass | psnr 23.75 dB, ssim 0.9960 |
| medium | wav_copy | pass | bit-exact |
| medium | wav_s16_to_f32 | pass | maxdiff 0 |
| medium | wav_s16_to_s24 | pass | maxdiff 0 |
| medium | wav_s16_to_u8 | pass | maxdiff 0 |
| medium | wav_s16_to_s32 | pass | maxdiff 0 |
| medium | wav_u8_to_s16 | pass | maxdiff 0 |
| medium | wav_f32_to_s16 | pass | maxdiff 0 |
| medium | flac_decode | pass | bit-exact |
| medium | flac_encode | pass | bit-exact |
| medium | png_decode | pass | bit-exact |
| medium | png_encode | pass | bit-exact |
| medium | y4m_copy | pass | bit-exact |
| medium | scale_bilinear | pass | psnr 40.11 dB, ssim 0.9994 |
| medium | scale_bilinear_quarter | pass | psnr 31.30 dB, ssim 0.9974 |
| medium | scale_bilinear_alt | pass | psnr 39.55 dB, ssim 0.9995 |
| medium | scale_bicubic | pass | psnr 37.23 dB, ssim 0.9990 |
| medium | scale_bicubic_quarter | pass | psnr 29.96 dB, ssim 0.9964 |
| medium | scale_bicubic_alt | pass | psnr 37.14 dB, ssim 0.9992 |
| medium | crop | pass | psnr 99.00 dB, ssim 1.0000 |
| medium | pixfmt_yuv420 | pass | psnr 51.47 dB |
| medium | pixfmt_gray | pass | psnr 51.71 dB |
| medium | pixfmt_rgba | pass | psnr 99.00 dB |
| medium | volume | pass | maxdiff 1 |
| medium | resample_44k_48k | pass | psnr 92.82 dB |
| medium | resample_48k_16k | pass | psnr 92.25 dB |
| medium | channel_mix_mono | pass | maxdiff 0, psnr 99.00 dB |
| medium | channel_mix_51_stereo | pass | maxdiff 1199, psnr 31.74 dB, layout not matched |
| medium | chain_vf | pass | psnr 41.42 dB |
| medium | chain_af | pass | psnr 87.86 dB |
| medium | probe_wav | pass | probe_fields |
| medium | probe_flac | pass | probe_fields |
| medium | probe_png | pass | probe_fields |
| medium | probe_y4m | pass | probe_fields |
| medium | probe_mp4 | pass | probe_fields |
| medium | probe_mov | pass | probe_fields |
| medium | probe_ogg | pass | probe_fields |
| medium | content_wav_copy_silence | pass | bit-exact |
| medium | content_flac_encode_silence | pass | bit-exact |
| medium | content_volume_silence | pass | maxdiff 0 |
| medium | content_wav_copy_sine | pass | bit-exact |
| medium | content_flac_encode_sine | pass | bit-exact |
| medium | content_volume_sine | pass | maxdiff 1 |
| medium | content_wav_copy_noise | pass | bit-exact |
| medium | content_flac_encode_noise | pass | bit-exact |
| medium | content_volume_noise | pass | maxdiff 1 |
| medium | content_wav_copy_mono | pass | bit-exact |
| medium | content_flac_encode_mono | pass | bit-exact |
| medium | content_volume_mono | pass | maxdiff 1 |
| medium | content_wav_copy_u8 | pass | bit-exact |
| medium | content_wav_copy_s24 | pass | bit-exact |
| medium | content_wav_copy_s32 | pass | bit-exact |
| medium | content_wav_copy_f32 | pass | bit-exact |
| medium | content_png_decode_gradient | pass | bit-exact |
| medium | content_scale_gradient | pass | psnr 71.31 dB, ssim 1.0000 |
| medium | content_png_decode_testsrc | pass | bit-exact |
| medium | content_scale_testsrc | pass | psnr 39.43 dB, ssim 0.9994 |
| medium | content_png_decode_odd | pass | bit-exact |
| medium | content_scale_odd | pass | psnr 31.32 dB, ssim 0.9994 |
| heavy | wav_copy | pass | bit-exact |
| heavy | wav_s16_to_f32 | pass | maxdiff 0 |
| heavy | wav_s16_to_s24 | pass | maxdiff 0 |
| heavy | wav_s16_to_u8 | pass | maxdiff 0 |
| heavy | wav_s16_to_s32 | pass | maxdiff 0 |
| heavy | wav_u8_to_s16 | pass | maxdiff 0 |
| heavy | wav_f32_to_s16 | pass | maxdiff 0 |
| heavy | flac_decode | pass | bit-exact |
| heavy | flac_encode | pass | bit-exact |
| heavy | png_decode | pass | bit-exact |
| heavy | png_encode | pass | bit-exact |
| heavy | y4m_copy | pass | bit-exact |
| heavy | scale_bilinear | pass | psnr 41.18 dB, ssim 0.9995 |
| heavy | scale_bilinear_quarter | pass | psnr 32.59 dB, ssim 0.9980 |
| heavy | scale_bilinear_alt | pass | psnr 40.63 dB, ssim 0.9996 |
| heavy | scale_bicubic | pass | psnr 38.26 dB, ssim 0.9992 |
| heavy | scale_bicubic_quarter | pass | psnr 31.20 dB, ssim 0.9971 |
| heavy | scale_bicubic_alt | pass | psnr 38.16 dB, ssim 0.9993 |
| heavy | crop | pass | psnr 99.00 dB, ssim 1.0000 |
| heavy | pixfmt_yuv420 | pass | psnr 52.28 dB |
| heavy | pixfmt_gray | pass | psnr 51.70 dB |
| heavy | pixfmt_rgba | pass | psnr 99.00 dB |
| heavy | volume | pass | maxdiff 1 |
| heavy | resample_44k_48k | pass | psnr 92.83 dB |
| heavy | resample_48k_16k | pass | psnr 92.23 dB |
| heavy | channel_mix_mono | pass | maxdiff 0, psnr 99.00 dB |
| heavy | channel_mix_51_stereo | pass | maxdiff 1199, psnr 31.74 dB, layout not matched |
| heavy | chain_vf | pass | psnr 42.56 dB |
| heavy | chain_af | pass | psnr 87.89 dB |
| heavy | probe_wav | pass | probe_fields |
| heavy | probe_flac | pass | probe_fields |
| heavy | probe_png | pass | probe_fields |
| heavy | probe_y4m | pass | probe_fields |
| heavy | probe_mp4 | pass | probe_fields |
| heavy | probe_mov | pass | probe_fields |
| heavy | probe_ogg | pass | probe_fields |
| heavy | content_wav_copy_silence | pass | bit-exact |
| heavy | content_flac_encode_silence | pass | bit-exact |
| heavy | content_volume_silence | pass | maxdiff 0 |
| heavy | content_wav_copy_sine | pass | bit-exact |
| heavy | content_flac_encode_sine | pass | bit-exact |
| heavy | content_volume_sine | pass | maxdiff 1 |
| heavy | content_wav_copy_noise | pass | bit-exact |
| heavy | content_flac_encode_noise | pass | bit-exact |
| heavy | content_volume_noise | pass | maxdiff 1 |
| heavy | content_wav_copy_mono | pass | bit-exact |
| heavy | content_flac_encode_mono | pass | bit-exact |
| heavy | content_volume_mono | pass | maxdiff 1 |
| heavy | content_wav_copy_u8 | pass | bit-exact |
| heavy | content_wav_copy_s24 | pass | bit-exact |
| heavy | content_wav_copy_s32 | pass | bit-exact |
| heavy | content_wav_copy_f32 | pass | bit-exact |
| heavy | content_png_decode_gradient | pass | bit-exact |
| heavy | content_scale_gradient | pass | psnr 89.19 dB, ssim 1.0000 |
| heavy | content_png_decode_testsrc | pass | bit-exact |
| heavy | content_scale_testsrc | pass | psnr 39.70 dB, ssim 0.9996 |
| heavy | content_png_decode_odd | pass | bit-exact |
| heavy | content_scale_odd | pass | psnr 34.26 dB, ssim 0.9997 |
| heavy_extra | png_decode_8k | pass | bit-exact |
| heavy_extra | png_encode_8k | pass | bit-exact |
| heavy_extra | scale_bilinear_8k | pass | psnr 40.30 dB, ssim 0.9997 |
| heavy_extra | y4m_copy_4k | pass | bit-exact |
| heavy_extra | probe_png_8k | pass | probe_fields |
| heavy60 | wav_copy | pass | bit-exact |
| heavy60 | flac_decode | pass | bit-exact |
| heavy60 | volume | pass | maxdiff 1 |
| heavy60 | flac_encode | pass | bit-exact |

![heatmap](bench/charts/correctness_heatmap.png)

Green on the heatmap is bit-exact or a zero sample diff. Yellow passed a tolerance (PSNR or probe field match) and is not a claim of identical samples.

Scale PSNR is measured against FFmpeg's output. blood-ffmpeg bilinear matches a textbook pixel-center bilinear kernel; FFmpeg's downscale path is a different kernel, so a lower PSNR here is an algorithm gap, not a checksum failure.

## Edge cases, stress, malformed input

- 1200 s WAV (211680078 bytes) copy: rc 0, 1.127 s, bit-exact True.
- Small RF64 probe rc 0, copy rc 0.
- RF64 file of 4416000114 bytes: probe rc 0 in 9.554 s. A full transcode of that file was not timed; the reader holds the whole file.
- Large Y4M 2799365460 bytes: blood rc 0 in 13.790 s, RSS 12428744.0 KiB; ffmpeg rc 0 in 1.800 s, RSS 106452.0 KiB; bit-exact True.
- Repeat copy: 80 runs, fails 0, bit-exact True, wall 5.052 s.
- Concurrent probes ok: True in 0.019 s.
- Malformed CLI cases: 60, signal deaths 0.
- Classic RIFF cannot represent a >4 GiB payload. Mux writes RF64 when the payload would overflow a 32-bit RIFF size.
- FFmpeg writes 32-bit WAV as WAVE_FORMAT_EXTENSIBLE. The parser reads the subformat GUID so IEEE float is not treated as s32. That bug was found by this campaign and fixed before the published numbers.

## Coverage vs FFmpeg

| Feature | blood-ffmpeg | FFmpeg 6.1.1 |
|---|---|---|
| WAV PCM u8/s16/s24/s32/f32 | yes | yes |
| WAVE_FORMAT_EXTENSIBLE PCM/float | yes, subformat GUID | yes |
| RF64 read, and write when size needs it | yes | yes |
| Native FLAC decode/encode | yes, fixed predictors | yes, LPC |
| PNG 8-bit, no interlace | yes | yes |
| Y4M, raw PCM/rawvideo | yes | yes |
| MP4/MOV/Ogg probe | yes | yes |
| H.264/AAC/Vorbis/Opus decode | no | yes |
| scale bilinear/bicubic, crop, pixfmt | yes, scalar, via RGB | yes, SIMD |
| volume, linear resample, channel copy | yes | swr, layout-aware |
| streaming, threads, SIMD | no | yes |

## Limitations

- Whole-file I/O. Heavy RSS is the cost.
- No LPC, no SIMD. FLAC encode is the largest speed and size loss.
- Resample is linear interpolation, not libswresample.
- 5.1→stereo copies channels.
- Scale is not bit-exact with FFmpeg's scaler.
- Parallel batch does not help blood-ffmpeg on tiny files.
- 8K Mandelbrot generation failed in FFmpeg on this host; 8K measurements use testsrc2.
- 60-minute audio uses 3 timed runs, stated above.
- A 2.8 GB Y4M copy was bit-exact and used 12428744 KiB RSS in blood-ffmpeg versus 106452 KiB in FFmpeg.
- These numbers are from one 4-core Xeon machine. They are not a claim about other hardware.

## Reproducing the benchmarks

```sh
bash bench/run.sh
```

Needs Blood 0.0.25, FFmpeg/ffprobe, Python 3, hyperfine, GNU `time`, GNU `parallel`, and matplotlib. The script writes `bench/results.json`, the CSV files, `bench/charts/`, and this document.

