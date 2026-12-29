#!/usr/bin/env python3
"""Differential CLI checks against system FFmpeg. Exit nonzero on mismatch."""
from __future__ import annotations

import array
import math
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
BFFMPEG = ROOT / "bin" / "bffmpeg"
BFFPROBE = ROOT / "bin" / "bffprobe"
TD = ROOT / "testdata"


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(cmd, check=check, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def ffmpeg_raw(src: pathlib.Path, args: list[str], dst: pathlib.Path) -> None:
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), *args, str(dst)])


def psnr_u8(a: bytes, b: bytes) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    sse = sum((x - y) ** 2 for x, y in zip(a, b))
    if sse == 0:
        return 99.0
    mse = sse / len(a)
    return 10.0 * math.log10(255.0 * 255.0 / mse)


def psnr_s16(a: bytes, b: bytes) -> float:
    aa = array.array("h")
    bb = array.array("h")
    aa.frombytes(a)
    bb.frombytes(b)
    n = min(len(aa), len(bb))
    if n == 0:
        return 0.0
    sse = sum((aa[i] - bb[i]) ** 2 for i in range(n))
    if sse == 0 and len(aa) == len(bb):
        return 99.0
    mse = sse / n
    return 10.0 * math.log10(32767.0 * 32767.0 / mse)


def maxdiff_s16(a: bytes, b: bytes) -> int:
    aa = array.array("h")
    bb = array.array("h")
    aa.frombytes(a)
    bb.frombytes(b)
    n = min(len(aa), len(bb))
    return max(abs(aa[i] - bb[i]) for i in range(n))


def fail(msg: str) -> None:
    print("FAIL:", msg, file=sys.stderr)
    sys.exit(1)


def main() -> None:
    if not BFFMPEG.exists() or not BFFPROBE.exists():
        fail("binaries missing; build first")
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)

        # Probe parity for core fields.
        probe = run([str(BFFPROBE), str(TD / "smoke.wav")]).stdout.decode()
        for needle in ("codec_name=pcm_s16le", "sample_rate=44100", "channels=2", "format_name=wav"):
            if needle not in probe:
                fail(f"wav probe missing {needle}")
        probe = run([str(BFFPROBE), str(TD / "smoke.flac")]).stdout.decode()
        for needle in ("codec_name=flac", "sample_rate=44100", "channels=2"):
            if needle not in probe:
                fail(f"flac probe missing {needle}")
        probe = run([str(BFFPROBE), str(TD / "smoke.png")]).stdout.decode()
        for needle in ("codec_name=png", "width=64", "height=48", "pix_fmt=rgb24"):
            if needle not in probe:
                fail(f"png probe missing {needle}")
        probe = run([str(BFFPROBE), str(TD / "smoke.mp4")]).stdout.decode()
        for needle in ("codec_name=h264", "codec_name=aac", "width=64", "height=48"):
            if needle not in probe:
                fail(f"mp4 probe missing {needle}")
        probe = run([str(BFFPROBE), str(TD / "smoke.ogg")]).stdout.decode()
        for needle in ("codec_name=flac", "sample_rate=44100", "channels=2", "format_name=ogg"):
            if needle not in probe:
                fail(f"ogg probe missing {needle}\n{probe}")

        # WAV copy PCM bit-exact.
        run([str(BFFMPEG), "-i", str(TD / "smoke.wav"), str(t / "copy.wav")])
        ffmpeg_raw(TD / "smoke.wav", ["-f", "s16le"], t / "src.s16")
        ffmpeg_raw(t / "copy.wav", ["-f", "s16le"], t / "copy.s16")
        if (t / "src.s16").read_bytes() != (t / "copy.s16").read_bytes():
            fail("wav copy pcm not bit-exact")

        # FLAC decode bit-exact vs FFmpeg.
        run([str(BFFMPEG), "-i", str(TD / "smoke.flac"), "-f", "s16le", str(t / "flac.s16")])
        if (t / "flac.s16").read_bytes() != (TD / "ref.s16").read_bytes():
            fail("flac decode not bit-exact vs ffmpeg")

        # Our FLAC encode decoded by FFmpeg is bit-exact.
        run([str(BFFMPEG), "-i", str(TD / "smoke.wav"), str(t / "ours.flac")])
        ffmpeg_raw(t / "ours.flac", ["-f", "s16le"], t / "ours.s16")
        if (t / "ours.s16").read_bytes() != (TD / "smoke.s16").read_bytes():
            fail("our flac encode is not lossless vs source pcm")

        # PNG pixels bit-exact.
        run([str(BFFMPEG), "-i", str(TD / "smoke.png"), str(t / "copy.png")])
        ffmpeg_raw(t / "copy.png", ["-f", "rawvideo", "-pix_fmt", "rgb24"], t / "copy.rgb")
        if (t / "copy.rgb").read_bytes() != (TD / "ref.rgb").read_bytes():
            fail("png copy pixels not bit-exact")

        # Y4M payload bit-exact.
        run([str(BFFMPEG), "-i", str(TD / "smoke.y4m"), "-f", "rawvideo", "-pix_fmt", "yuv420p", str(t / "out.yuv")])
        if (t / "out.yuv").read_bytes() != (TD / "y4m_ref.yuv").read_bytes():
            fail("y4m payload not bit-exact")

        # Volume: allow 1 LSB vs FFmpeg.
        run([str(BFFMPEG), "-i", str(TD / "smoke.wav"), "-af", "volume=0.5", str(t / "vol.wav")])
        ffmpeg_raw(TD / "smoke.wav", ["-af", "volume=0.5", "-f", "s16le"], t / "ffvol.s16")
        ffmpeg_raw(t / "vol.wav", ["-f", "s16le"], t / "ourvol.s16")
        md = maxdiff_s16((t / "ffvol.s16").read_bytes(), (t / "ourvol.s16").read_bytes())
        if md > 1:
            fail(f"volume maxdiff {md} > 1")

        # Scale: PSNR vs FFmpeg bicubic.
        run([str(BFFMPEG), "-i", str(TD / "smoke.png"), "-vf", "scale=32:24", str(t / "scaled.png")])
        ffmpeg_raw(TD / "smoke.png", ["-vf", "scale=32:24:flags=bicubic", "-f", "rawvideo", "-pix_fmt", "rgb24"], t / "ffscale.rgb")
        ffmpeg_raw(t / "scaled.png", ["-f", "rawvideo", "-pix_fmt", "rgb24"], t / "ourscale.rgb")
        p = psnr_u8((t / "ffscale.rgb").read_bytes(), (t / "ourscale.rgb").read_bytes())
        if p < 28.0:
            fail(f"scale psnr {p:.2f} < 28")
        print(f"scale psnr vs ffmpeg bicubic: {p:.2f} dB")

        # Linear resample: high PSNR, not bit-exact vs FFmpeg swr.
        run([str(BFFMPEG), "-i", str(TD / "smoke.wav"), "-af", "aresample=22050", str(t / "rs.wav")])
        ffmpeg_raw(TD / "smoke.wav", ["-af", "aresample=22050", "-f", "s16le"], t / "ffrs.s16")
        ffmpeg_raw(t / "rs.wav", ["-f", "s16le"], t / "ourrs.s16")
        rp = psnr_s16((t / "ffrs.s16").read_bytes(), (t / "ourrs.s16").read_bytes())
        if rp < 40.0:
            fail(f"resample psnr {rp:.2f} < 40")
        print(f"resample psnr vs ffmpeg: {rp:.2f} dB")

        # Crop + format chain.
        run([str(BFFMPEG), "-i", str(TD / "smoke.png"), "-vf", "crop=32:24:8:8,format=gray", str(t / "crop.png")])
        ffmpeg_raw(t / "crop.png", ["-f", "rawvideo", "-pix_fmt", "gray"], t / "crop.gray")
        if (t / "crop.gray").stat().st_size != 32 * 24:
            fail("crop/format size mismatch")

    print("cli golden checks passed")


if __name__ == "__main__":
    main()
