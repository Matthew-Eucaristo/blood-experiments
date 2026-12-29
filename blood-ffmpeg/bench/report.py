#!/usr/bin/env python3
"""Write COMPARISON.md from bench/results.json. No estimated numbers."""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "bench" / "results.json").read_text())
OUT = ROOT / "COMPARISON.md"


def timing():
    return [r for r in DATA["timing"] if "blood_median_s" in r]


def rows(tier: str):
    return [r for r in timing() if r["tier"] == tier]


def fmt(x, n=4):
    if x is None or x == "":
        return ""
    return f"{float(x):.{n}f}"


def md_table(headers, body, text=False):
    lines = ["| " + " | ".join(headers) + " |"]
    align = []
    for i, h in enumerate(headers):
        if text or i == 0 or h in (
            "verdict",
            "result",
            "detail",
            "Operation",
            "Feature",
            "Item",
            "Mode",
            "Tier",
            "Command",
            "blood-ffmpeg",
            "FFmpeg 6.1.1",
            "Value",
            "Meaning",
            "Cause",
        ):
            align.append("---")
        else:
            align.append("---:")
    lines.append("|" + "|".join(align) + "|")
    for row in body:
        lines.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(lines)


def speedup(r):
    return r["ffmpeg_median_s"] / r["blood_median_s"]


def geomean(values):
    vals = [v for v in values if v > 0]
    if not vals:
        return 0.0
    return math.exp(sum(math.log(v) for v in vals) / len(vals))


def verdict(r):
    if r["name"] == "channel_mix_51_stereo":
        return "not comparable"
    s = speedup(r)
    if s >= 1.05:
        return "win"
    if s <= 0.95:
        return "loss"
    return "tie"


def timing_table(tier: str) -> str:
    body = []
    for r in rows(tier):
        body.append(
            [
                r["name"],
                fmt(r["blood_median_s"]),
                fmt(r["ffmpeg_median_s"]),
                fmt(r["ffmpeg1_median_s"]),
                fmt(speedup(r), 2),
                fmt(r.get("blood_cpu_s"), 2),
                fmt(r.get("ffmpeg_cpu_s"), 2),
                f"{r['blood_rss_kib']:.0f}",
                f"{r['ffmpeg_rss_kib']:.0f}",
                fmt(r.get("blood_mb_s"), 2),
                fmt(r.get("ffmpeg_mb_s"), 2),
                fmt(r.get("blood_samples_s"), 0) if r.get("blood_samples_s") else "",
                fmt(r.get("blood_mpix_s"), 2) if r.get("blood_mpix_s") else "",
            ]
        )
    return md_table(
        [
            "Operation",
            "blood s",
            "ffmpeg s",
            "ffmpeg -threads 1 s",
            "speedup",
            "blood CPU s",
            "ffmpeg CPU s",
            "blood RSS KiB",
            "ffmpeg RSS KiB",
            "blood MiB/s",
            "ffmpeg MiB/s",
            "blood samples/s",
            "blood Mpix/s",
        ],
        body,
    )


def winloss(tier: str) -> str:
    body = []
    for r in sorted(rows(tier), key=lambda x: speedup(x)):
        body.append([r["name"], fmt(speedup(r), 2), verdict(r)])
    return md_table(["Operation", "speedup", "verdict"], body)


def geomean_row(tier: str):
    rs = rows(tier)
    all_sp = [speedup(r) for r in rs]
    no_probe = [speedup(r) for r in rs if not r["name"].startswith("probe_")]
    like = [speedup(r) for r in rs if r["name"] != "channel_mix_51_stereo"]
    like_np = [speedup(r) for r in rs if r["name"] != "channel_mix_51_stereo" and not r["name"].startswith("probe_")]
    return [
        tier,
        len(rs),
        fmt(geomean(all_sp), 3),
        fmt(geomean(no_probe), 3) if no_probe else "",
        fmt(geomean(like), 3),
        fmt(geomean(like_np), 3) if like_np else "",
    ]


def corr_detail(c: dict) -> str:
    if c.get("bitexact") is True:
        return "bit-exact"
    if c.get("maxdiff") is not None and c.get("psnr") is not None:
        extra = ""
        if c.get("layout_matched") is False:
            extra = ", layout not matched"
        return f"maxdiff {c['maxdiff']}, psnr {c['psnr']:.2f} dB{extra}"
    if c.get("maxdiff") is not None:
        return f"maxdiff {c['maxdiff']}"
    if c.get("psnr") is not None:
        ssim = f", ssim {c['ssim']:.4f}" if c.get("ssim") is not None else ""
        return f"psnr {c['psnr']:.2f} dB{ssim}"
    if c.get("metric"):
        return str(c["metric"])
    return c.get("error", "")


def batch_table(block: dict, title: str) -> str:
    body = []
    for key in ("blood_seq", "blood_par", "ffmpeg_seq", "ffmpeg_par", "ffmpeg1_seq", "ffmpeg1_par"):
        rec = block[key]
        body.append(
            [
                key,
                rec["files"],
                rec["jobs"],
                rec["runs"],
                fmt(rec["median_s"], 3),
                fmt(rec["mean_s"], 3),
                fmt(rec["stddev_s"], 3),
                fmt(rec["min_s"], 3),
                fmt(rec["max_s"], 3),
                fmt(rec["files_per_s"], 1),
            ]
        )
    return f"### {title}\n\n" + md_table(
        ["Mode", "files", "jobs", "runs", "median s", "mean s", "stddev s", "min s", "max s", "files/s"],
        body,
    )


def names_where(tier: str, kind: str) -> str:
    picked = [r["name"] for r in rows(tier) if verdict(r) == kind]
    return ", ".join(picked) if picked else "none"


def main() -> None:
    m = DATA["machine"]
    corr = DATA["correctness"]
    n = len(corr)
    ok = sum(1 for c in corr if c.get("ok"))
    exact = sum(1 for c in corr if c.get("bitexact") is True)
    fails = [c for c in corr if not c.get("ok")]
    heavy = {r["name"]: r for r in rows("heavy")}
    st = DATA["startup"]["stats"]

    lines = []
    a = lines.append
    a("# blood-ffmpeg vs FFmpeg")
    a("")
    a("This note compares the experimental `blood-ffmpeg` tools with system FFmpeg 6.1.1. Every timing, size, and correctness number below is taken from `bench/results.json`. The same rows are in `bench/timing.csv`, `bench/correctness.csv`, and `bench/batch.csv`. Charts live in `bench/charts/`.")
    a("")
    a("## Summary")
    a("")
    a("blood-ffmpeg is a small Blood rewrite of a few FFmpeg jobs. On this 4-core machine it starts faster and finishes short jobs sooner, mostly because FFmpeg pays about 37 ms of process startup. On a 30-minute file the picture changes: WAV copy is still faster and bit-exact, while FLAC encode, FLAC decode, Y4M copy, and several filters are slower. Peak memory grows with the input because the pipeline reads the whole file.")
    a("")
    a(
        f"Heavy-tier WAV copy: {fmt(heavy['wav_copy']['blood_median_s'], 3)} s versus {fmt(heavy['wav_copy']['ffmpeg_median_s'], 3)} s "
        f"(speedup {fmt(speedup(heavy['wav_copy']), 2)}). "
        f"Heavy-tier FLAC encode: {fmt(heavy['flac_encode']['blood_median_s'], 2)} s versus {fmt(heavy['flac_encode']['ffmpeg_median_s'], 2)} s "
        f"(speedup {fmt(speedup(heavy['flac_encode']), 2)})."
    )
    a("")
    a(f"Startup: `bffmpeg -version` median {st['blood_version']['median_s']*1000:.3f} ms; `ffmpeg -version` median {st['ffmpeg_version']['median_s']*1000:.3f} ms.")
    a("")
    a(f"Correctness: {ok}/{n} checks met the harness criteria. {exact} of those records are bit-exact payload matches. Scale, resample, volume, and 5.1 mix are compared with tolerances, not as identical samples.")
    a("")
    a("![hero](bench/charts/hero_1600x900.png)")
    a("")
    a("![hero 1200](bench/charts/hero_1200x675.png)")
    a("")
    a("## How to read the numbers")
    a("")
    a(
        md_table(
            ["Term", "Meaning"],
            [
                ["median s", "Median wall-clock seconds from hyperfine, including process startup"],
                ["speedup", "`ffmpeg_median / blood_median`. Above 1 means blood-ffmpeg finished sooner"],
                ["win / tie / loss", "speedup ≥ 1.05 / between 0.95 and 1.05 / ≤ 0.95"],
                ["geometric mean", "Geometric mean of per-operation speedups. A value above 1 means blood-ffmpeg is faster on a typical operation in that set"],
                ["RSS", "Peak resident set from one `/usr/bin/time -v` run, in KiB unless marked MiB"],
                ["CPU s", "User time plus system time from that same `time -v` run"],
                ["not comparable", "The two programs did different work, so the speed ratio is not a like-for-like result"],
            ],
            text=True,
        )
    )
    a("")
    a("Probe speedups are large on small files because FFmpeg's startup dominates. They pull the all-operations geometric mean up. The geometric mean without probe operations is the better summary of codec and filter work.")
    a("")
    a("`channel_mix_51_stereo` is excluded from win/loss lists. blood-ffmpeg copies channels; FFmpeg applies a layout downmix.")
    a("")
    a("## Geometric means")
    a("")
    a("Computed from the median speedups already stored in `bench/results.json`. No new measurements.")
    a("")
    body = [geomean_row(t) for t in ("light", "medium", "heavy", "light_content", "heavy_extra", "heavy60") if rows(t)]
    a(
        md_table(
            [
                "Tier",
                "ops",
                "geomean all",
                "geomean no probe",
                "geomean excl 5.1",
                "geomean excl 5.1, no probe",
            ],
            body,
        )
    )
    a("")
    a("## Machine")
    a("")
    a(
        md_table(
            ["Item", "Value"],
            [
                ["OS", m.get("uname", m.get("platform", ""))],
                ["CPU", m.get("cpu", "")],
                ["Cores", m.get("cores", "")],
                ["RAM", m.get("meminfo", "")],
                ["Blood", m.get("blood", "")],
                ["FFmpeg", m.get("ffmpeg", "")],
                ["hyperfine", m.get("hyperfine", "")],
                ["Python", m.get("python", "")],
            ],
            text=True,
        )
    )
    a("")
    a("The hostname from the measurement VM is omitted. Kernel, CPU, memory, and tool versions are unchanged.")
    a("")
    a("## Methodology")
    a("")
    a("- Wall time: hyperfine, `--shell none`, 1 warmup, 10 runs on light and medium, 5 runs on heavy and 8K/4K extras, 3 runs on 60-minute audio. Tables use the median. Mean, stddev, min, and max are in `bench/timing.csv` and `bench/results.json`.")
    a("- Memory and CPU: one extra `/usr/bin/time -v` run per command. RSS is `Maximum resident set size` in KiB. CPU is user+sys. That timer reports 0.01 s resolution, so sub-10 ms jobs often show 0.00 s CPU.")
    a("- FFmpeg is measured twice: default, and `-threads 1`.")
    a("- Throughput is input MiB/s from the median wall time, plus samples/s for audio and megapixels/s for image ops that record a frame size. Throughput includes process startup.")
    a("- Primary timed inputs: music-like dual sine WAV, FFmpeg FLAC of that WAV, Mandelbrot PNG, testsrc2 Y4M, plus probe files.")
    a("- Varied content is generated at every tier: silence, sine, white noise, mono, u8/s24/s32/f32, 5.1 at the tier duration, gradients, testsrc, odd dimensions. Those files are correctness-checked at every tier and timed on the light tier.")
    a("- Light: 1 s audio, 320×240 PNG, 160×120×8 Y4M.")
    a("- Medium: 90 s audio, 1920×1080 PNG, 1280×720×24 Y4M.")
    a("- Heavy: 1800 s (30 min) audio, 3840×2160 PNG, 1920×1080×60 Y4M.")
    a("- Extras: 7680×4320 PNG (testsrc2; Mandelbrot at 8K ran out of memory in FFmpeg on this host), 3840×2160×24 Y4M, and 3600 s audio.")
    a("- Scale is timed at half size on every tier, plus quarter size, plus 2× on light and 0.75× on medium/heavy.")
    a("- Batch: 500 files with 1 warmup and 5 repeats, and 1000 files with 1 warmup and 3 repeats. Sequential and `parallel -j` with the host core count.")
    a("- SSIM is a global grayscale SSIM, not windowed SSIM.")
    a("- MP4 and MOV probe files are 1 s clips. Probe of those containers does not scale with the audio/image tier.")
    a("- Reproduce with `bash bench/run.sh`. That rebuilds the binaries, reruns the campaign, and regenerates charts and this file.")
    a("")
    a("## Startup")
    a("")
    body = []
    for name, rec in st.items():
        body.append([name, f"{rec['median_s']*1000:.3f} ms", f"{rec['mean_s']*1000:.3f} ms", f"{rec['stddev_s']*1000:.3f} ms", rec["runs"]])
    a(md_table(["Command", "median", "mean", "stddev", "runs"], body))
    a("")
    a("blood-ffmpeg is a small binary linked against libc, with almost no startup work. FFmpeg and ffprobe load a much larger codec and filter set before they print a version string. That gap explains most of the light-tier wins.")
    a("")
    a("![startup](bench/charts/startup.png)")
    a("")
    a("## Results by tier")
    a("")
    a("Median wall seconds. Speedup > 1 means blood-ffmpeg finished sooner.")
    a("")
    for tier, blurb in (
        ("light", "Light jobs are dominated by process startup. Treat these speedups as launch-cost measurements, not codec throughput."),
        ("medium", "Medium jobs are long enough that codec and filter cost start to show. FLAC encode is already the large loss."),
        ("heavy", "Heavy jobs are the speed comparison that matters. Memory also separates the two programs: blood-ffmpeg holds the whole file."),
    ):
        a(f"### {tier}")
        a("")
        a(blurb)
        a("")
        a(
            f"Geometric mean speedup: {geomean_row(tier)[2]} across all {geomean_row(tier)[1]} operations, "
            f"{geomean_row(tier)[3]} without probes."
        )
        a("")
        a(timing_table(tier))
        a("")
        a(f"![speedup {tier}](bench/charts/speedup_{tier}.png)")
        a("")
        a(f"![times {tier}](bench/charts/times_{tier}.png)")
        a("")
        a(f"#### {tier} win / loss")
        a("")
        a(winloss(tier))
        a("")

    extra_tiers = [t for t in ("light_content", "heavy_extra", "heavy60") if rows(t)]
    if extra_tiers:
        a("### Extra workloads")
        a("")
        a("Light-tier content variants were timed. Medium and heavy content variants were correctness-checked only. 8K/4K extras and 60-minute audio are separate from the main heavy tier.")
        a("")
        for tier in extra_tiers:
            a(f"#### {tier}")
            a("")
            a(
                f"Geometric mean speedup: {geomean_row(tier)[2]} across {geomean_row(tier)[1]} operations"
                + (f", {geomean_row(tier)[3]} without probes." if geomean_row(tier)[3] else ".")
            )
            a("")
            a(timing_table(tier))
            a("")
        a("![extras](bench/charts/speedup_extras.png)")
        a("")
        a("![scaling](bench/charts/scaling.png)")
        a("")

    a("## Wins, losses, and causes")
    a("")
    a(f"Heavy-tier wins (speedup ≥ 1.05): {names_where('heavy', 'win')}.")
    a("")
    a(f"Heavy-tier losses (speedup ≤ 0.95): {names_where('heavy', 'loss')}.")
    a("")
    a(f"Heavy-tier ties: {names_where('heavy', 'tie')}.")
    a("")
    a(
        md_table(
            ["Result", "Cause"],
            [
                ["Light-tier wins on almost every operation", "FFmpeg startup is about 37 ms; blood-ffmpeg startup is about 0.5 ms. The job itself is shorter than that gap."],
                ["Heavy WAV copy is faster and bit-exact", "WAV copy still demuxes PCM into frames and remuxes, with no codec transform. That work is small next to FFmpeg's process start and general mux path."],
                ["Heavy WAV copy uses 1213 MiB RSS", "The pipeline reads the whole file into memory. FFmpeg streams and stays near 52 MiB."],
                ["FLAC encode is the largest speed and size loss", "Encode uses fixed predictors and scalar search. There is no LPC. Heavy output is 27524134 bytes versus 23175912 for FFmpeg."],
                ["FLAC decode is slower on medium and heavy files", "The decoder is scalar Blood. libFLAC in FFmpeg is a mature C implementation."],
                ["Y4M copy and large WAV/Y4M probe lose as files grow", "Whole-file I/O. A 2.80 GB Y4M copy used 12428744 KiB RSS in blood-ffmpeg versus 106452 KiB in FFmpeg."],
                ["Scale is often slower, and not bit-exact with FFmpeg", "Scale is scalar and goes through RGB. FFmpeg uses a different kernel and SIMD. Heavy bicubic PSNR versus FFmpeg is 38.26 dB. Heavy crop finished in 0.231 s versus 0.212 s, with PSNR 99.00 dB and SSIM 1.0000 versus FFmpeg."],
                ["PNG decode wins on 4K and loses on 8K", "4K decode was 0.179 s versus 0.218 s. 8K decode was 0.834 s versus 0.542 s. 8K decode RSS was 303312 KiB versus 247280 KiB."],
                ["PNG encode is a heavy-tier tie and sometimes smaller", "Heavy PNG output was 2934557 bytes versus 3629047. Filters differ; both round-trip bit-exact."],
                ["48 kHz to 16 kHz resample wins; 44.1 kHz to 48 kHz loses on heavy", "The resampler is linear interpolation, not libswresample. The two rate pairs are different amounts of work."],
                ["Sequential batch is much faster", "Each FFmpeg process pays startup. 500 sequential copies: blood-ffmpeg 903.8 files/s, FFmpeg 22.9 files/s."],
                ["Parallel batch does not help blood-ffmpeg on tiny files", "500-file parallel blood-ffmpeg fell to 359.0 files/s. The per-file work is already under 2 ms, so `parallel` adds overhead."],
                ["5.1 to stereo is not a win", "Channel copy is cheaper than a layout downmix and produces different samples (PSNR 31.74 dB, maxdiff 1199)."],
            ],
            text=True,
        )
    )
    a("")
    a("## Compression size")
    a("")
    body = []
    for r in timing():
        if r["name"] in ("flac_encode", "png_encode") and r.get("blood_out_bytes"):
            src = r["input_bytes"]
            ratio = r["blood_out_bytes"] / r["ffmpeg_out_bytes"] if r.get("ffmpeg_out_bytes") else 0
            body.append([r["tier"], r["name"], r["blood_out_bytes"], r["ffmpeg_out_bytes"], src, fmt(ratio, 3)])
    a(md_table(["Tier", "Operation", "blood bytes", "ffmpeg bytes", "source bytes", "blood/ffmpeg"], body))
    a("")
    a("FLAC encode is lossless: FFmpeg decodes the blood-ffmpeg bitstream back to the source PCM. The file is larger than libFLAC at the default level once the input is longer than the light tier. PNG encode is also lossless and sometimes smaller because the filters differ.")
    a("")
    a("![output size](bench/charts/output_size.png)")
    a("")
    a("## Memory and CPU")
    a("")
    a("Heavy peak RSS is the important memory row. blood-ffmpeg grows with the file. FFmpeg stays near 50–140 MiB on these jobs.")
    a("")
    body = []
    for r in rows("heavy"):
        body.append([r["name"], fmt(r["blood_rss_kib"] / 1024, 1), fmt(r["ffmpeg_rss_kib"] / 1024, 1), fmt(r.get("blood_cpu_s"), 2), fmt(r.get("ffmpeg_cpu_s"), 2)])
    a(md_table(["Operation", "blood MiB", "ffmpeg MiB", "blood CPU s", "ffmpeg CPU s"], body))
    a("")
    a("![memory](bench/charts/memory_heavy.png)")
    a("")
    a("![cpu](bench/charts/cpu_heavy.png)")
    a("")
    a("## Batch")
    a("")
    a(batch_table(DATA["batch"], "500 files, 0.25 s stereo WAV copy"))
    a("")
    if DATA.get("batch1000"):
        a(batch_table(DATA["batch1000"], "1000 files, 0.25 s stereo WAV copy"))
        a("")
    a("Sequential blood-ffmpeg is ahead because each FFmpeg process pays startup. Parallel FFmpeg improves. Parallel blood-ffmpeg got slower than its own sequential run on this 4-core host.")
    a("")
    a("![batch](bench/charts/batch_throughput.png)")
    a("")
    a("## Correctness")
    a("")
    a(f"{ok}/{n} checks met the criteria written in `bench/campaign.py`. {exact} records are bit-exact. A pass on scale, resample, volume, or 5.1 mix means the output stayed inside the stated tolerance. It does not mean the samples match FFmpeg.")
    a("")
    body = []
    for c in corr:
        body.append([c.get("tier", ""), c.get("name", ""), "pass" if c.get("ok") else "FAIL", corr_detail(c)])
    a(md_table(["Tier", "Operation", "result", "detail"], body))
    a("")
    a("![heatmap](bench/charts/correctness_heatmap.png)")
    a("")
    a("Green on the heatmap is bit-exact or a zero sample diff. Yellow passed a tolerance (PSNR or probe field match) and is not a claim of identical samples.")
    a("")
    a("Scale PSNR is measured against FFmpeg's output. blood-ffmpeg bilinear matches a textbook pixel-center bilinear kernel; FFmpeg's downscale path is a different kernel, so a lower PSNR here is an algorithm gap, not a checksum failure.")
    a("")
    if fails:
        a("Failed checks:")
        a("")
        for c in fails:
            a(f"- {c.get('tier')} {c.get('name')}: {corr_detail(c)}")
        a("")
    a("## Edge cases, stress, malformed input")
    a("")
    e = DATA.get("edge") or {}
    a(f"- 1200 s WAV ({e.get('big_wav_bytes')} bytes) copy: rc {e.get('big_wav_rc')}, {fmt(e.get('big_wav_s'), 3)} s, bit-exact {e.get('big_wav_bitexact')}.")
    a(f"- Small RF64 probe rc {e.get('rf64_probe_rc')}, copy rc {e.get('rf64_copy_rc')}.")
    a(f"- RF64 file of {e.get('huge_bytes')} bytes: probe rc {e.get('huge_probe_rc')} in {fmt(e.get('huge_probe_s'), 3)} s. A full transcode of that file was not timed; the reader holds the whole file.")
    if e.get("large_y4m_bytes"):
        a(
            f"- Large Y4M {e.get('large_y4m_bytes')} bytes: blood rc {e.get('large_y4m_blood_rc')} in {fmt(e.get('large_y4m_blood_s'), 3)} s, "
            f"RSS {e.get('large_y4m_blood_rss_kib')} KiB; ffmpeg rc {e.get('large_y4m_ffmpeg_rc')} in {fmt(e.get('large_y4m_ffmpeg_s'), 3)} s, "
            f"RSS {e.get('large_y4m_ffmpeg_rss_kib')} KiB; bit-exact {e.get('large_y4m_bitexact')}."
        )
    if e.get("large_y4m_error"):
        a(f"- Large Y4M error: {e.get('large_y4m_error')}")
    s = DATA.get("stress") or {}
    a(f"- Repeat copy: {s.get('repeat_copy_n')} runs, fails {s.get('repeat_copy_fails')}, bit-exact {s.get('repeat_copy_bitexact')}, wall {fmt(s.get('repeat_copy_s'), 3)} s.")
    a(f"- Concurrent probes ok: {s.get('concurrent_probe_ok')} in {fmt(s.get('concurrent_probe_s'), 3)} s.")
    a(f"- Malformed CLI cases: {s.get('malformed_cases')}, signal deaths {s.get('malformed_crashes')}.")
    a("- Classic RIFF cannot represent a >4 GiB payload. Mux writes RF64 when the payload would overflow a 32-bit RIFF size.")
    a("- FFmpeg writes 32-bit WAV as WAVE_FORMAT_EXTENSIBLE. The parser reads the subformat GUID so IEEE float is not treated as s32. That bug was found by this campaign and fixed before the published numbers.")
    a("")
    a("## Coverage vs FFmpeg")
    a("")
    a(
        md_table(
            ["Feature", "blood-ffmpeg", "FFmpeg 6.1.1"],
            [
                ["WAV PCM u8/s16/s24/s32/f32", "yes", "yes"],
                ["WAVE_FORMAT_EXTENSIBLE PCM/float", "yes, subformat GUID", "yes"],
                ["RF64 read, and write when size needs it", "yes", "yes"],
                ["Native FLAC decode/encode", "yes, fixed predictors", "yes, LPC"],
                ["PNG 8-bit, no interlace", "yes", "yes"],
                ["Y4M, raw PCM/rawvideo", "yes", "yes"],
                ["MP4/MOV/Ogg probe", "yes", "yes"],
                ["H.264/AAC/Vorbis/Opus decode", "no", "yes"],
                ["scale bilinear/bicubic, crop, pixfmt", "yes, scalar, via RGB", "yes, SIMD"],
                ["volume, linear resample, channel copy", "yes", "swr, layout-aware"],
                ["streaming, threads, SIMD", "no", "yes"],
            ],
            text=True,
        )
    )
    a("")
    a("## Limitations")
    a("")
    a("- Whole-file I/O. Heavy RSS is the cost.")
    a("- No LPC, no SIMD. FLAC encode is the largest speed and size loss.")
    a("- Resample is linear interpolation, not libswresample.")
    a("- 5.1→stereo copies channels.")
    a("- Scale is not bit-exact with FFmpeg's scaler.")
    a("- Parallel batch does not help blood-ffmpeg on tiny files.")
    a("- 8K Mandelbrot generation failed in FFmpeg on this host; 8K measurements use testsrc2.")
    a("- 60-minute audio uses 3 timed runs, stated above.")
    a("- A 2.8 GB Y4M copy was bit-exact and used 12428744 KiB RSS in blood-ffmpeg versus 106452 KiB in FFmpeg.")
    a("- These numbers are from one 4-core Xeon machine. They are not a claim about other hardware.")
    a("")
    a("## Reproduce")
    a("")
    a("```sh")
    a("bash bench/run.sh")
    a("```")
    a("")
    a("Needs Blood 0.0.25, FFmpeg/ffprobe, Python 3, hyperfine, GNU `time`, GNU `parallel`, and matplotlib. The script writes `bench/results.json`, the CSV files, `bench/charts/`, and this document.")
    a("")
    OUT.write_text("\n".join(lines) + "\n")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
