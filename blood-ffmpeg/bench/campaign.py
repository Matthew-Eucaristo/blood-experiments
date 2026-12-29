#!/usr/bin/env python3
"""Exhaustive blood-ffmpeg vs FFmpeg campaign. Writes JSON, CSVs, and correctness records."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "bench" / "work" / "campaign"
OUT = ROOT / "bench"
CHARTS = OUT / "charts"
BFFMPEG = ROOT / "bin" / "bffmpeg"
BFFPROBE = ROOT / "bin" / "bffprobe"
NPROC = os.cpu_count() or 1

# Heavy runs are fewer because 30 min audio / 4K frames make 10 repeats expensive.
TIERS = {
    "light": {
        "audio_s": 1.0,
        "png": (320, 240),
        "y4m": (160, 120, 8),
        "runs": 10,
        "warmup": 1,
    },
    "medium": {
        "audio_s": 90.0,
        "png": (1920, 1080),
        "y4m": (1280, 720, 24),
        "runs": 10,
        "warmup": 1,
    },
    "heavy": {
        "audio_s": 1800.0,
        "png": (3840, 2160),
        "y4m": (1920, 1080, 60),
        "runs": 5,
        "warmup": 1,
    },
}


def run(cmd: list[str], check: bool = True, timeout: int | None = None) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(cmd, check=check, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)


def sh_ok(cmd: list[str]) -> None:
    p = run(cmd, check=False)
    if p.returncode != 0:
        raise RuntimeError(f"failed {cmd}: {p.stderr.decode(errors='replace')[-400:]}")


def ffmpeg_gen(args: list[str], dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    sh_ok(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args, str(dst)])


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def psnr_bytes(a: bytes, b: bytes, peak: float = 255.0) -> float:
    n = min(len(a), len(b))
    if n == 0:
        return 0.0
    sse = 0.0
    for i in range(n):
        d = a[i] - b[i]
        sse += d * d
    if sse == 0 and len(a) == len(b):
        return 99.0
    mse = sse / n
    return 10.0 * math.log10((peak * peak) / mse)


def psnr_s16(a: bytes, b: bytes) -> float:
    import array

    aa = array.array("h")
    bb = array.array("h")
    aa.frombytes(a[: len(a) - (len(a) % 2)])
    bb.frombytes(b[: len(b) - (len(b) % 2)])
    n = min(len(aa), len(bb))
    if n == 0:
        return 0.0
    sse = sum((aa[i] - bb[i]) ** 2 for i in range(n))
    if sse == 0 and len(aa) == len(bb):
        return 99.0
    return 10.0 * math.log10((32767.0 * 32767.0) / (sse / n))


def maxdiff_s16(a: bytes, b: bytes) -> int:
    import array

    aa = array.array("h")
    bb = array.array("h")
    aa.frombytes(a[: len(a) - (len(a) % 2)])
    bb.frombytes(b[: len(b) - (len(b) % 2)])
    n = min(len(aa), len(bb))
    if n == 0:
        return 10**9
    return max(abs(aa[i] - bb[i]) for i in range(n))


def ssim_gray(a: bytes, b: bytes, w: int, h: int) -> float:
    """Mean SSIM on luma approximated from RGB24 or gray."""
    if w <= 0 or h <= 0 or len(a) < w * h or len(b) < w * h:
        return 0.0
    # Use every pixel as gray: if RGB, average channels.
    def gray(buf: bytes) -> list[float]:
        if len(buf) >= w * h * 3:
            out = []
            for i in range(w * h):
                out.append((buf[i * 3] + buf[i * 3 + 1] + buf[i * 3 + 2]) / 3.0)
            return out
        return [float(x) for x in buf[: w * h]]

    xa = gray(a)
    xb = gray(b)
    n = w * h
    mu_a = sum(xa) / n
    mu_b = sum(xb) / n
    var_a = sum((x - mu_a) ** 2 for x in xa) / n
    var_b = sum((x - mu_b) ** 2 for x in xb) / n
    cov = sum((xa[i] - mu_a) * (xb[i] - mu_b) for i in range(n)) / n
    c1 = (0.01 * 255) ** 2
    c2 = (0.03 * 255) ** 2
    return ((2 * mu_a * mu_b + c1) * (2 * cov + c2)) / ((mu_a**2 + mu_b**2 + c1) * (var_a + var_b + c2))


def parse_time_v(stderr: str) -> dict[str, float]:
    out = {"rss_kib": 0.0, "user_s": 0.0, "sys_s": 0.0, "wall_s": 0.0}
    for line in stderr.splitlines():
        if "Maximum resident set size" in line:
            out["rss_kib"] = float(line.split(":")[-1].strip())
        elif line.strip().startswith("User time"):
            out["user_s"] = float(line.split(":")[-1].strip())
        elif line.strip().startswith("System time"):
            out["sys_s"] = float(line.split(":")[-1].strip())
        elif "Elapsed (wall clock)" in line:
            raw = line.split("):")[-1].strip()
            parts = raw.split(":")
            if len(parts) == 3:
                out["wall_s"] = int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
            elif len(parts) == 2:
                out["wall_s"] = int(parts[0]) * 60 + float(parts[1])
            else:
                out["wall_s"] = float(parts[0])
    out["cpu_s"] = out["user_s"] + out["sys_s"]
    return out


def measure_time_v(cmd: list[str]) -> dict[str, float]:
    p = subprocess.run(["/usr/bin/time", "-v", *cmd], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    rec = parse_time_v(p.stderr.decode(errors="replace"))
    rec["rc"] = float(p.returncode)
    return rec


def hyperfine(cmds: dict[str, list[str]], runs: int, warmup: int, export: Path) -> dict[str, Any]:
    export.parent.mkdir(parents=True, exist_ok=True)
    args = [
        "hyperfine",
        "--warmup",
        str(warmup),
        "--runs",
        str(runs),
        "--export-json",
        str(export),
        "--style",
        "none",
        "--shell",
        "none",
    ]
    for name, cmd in cmds.items():
        args += ["--command-name", name, " ".join(shlex_quote(c) for c in cmd)]
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"hyperfine failed: {p.stderr[-500:]}\n{p.stdout[-500:]}")
    data = json.loads(export.read_text())
    stats = {}
    for row in data["results"]:
        times = row["times"]
        stats[row["command"]] = {
            "median_s": statistics.median(times),
            "mean_s": statistics.mean(times),
            "stddev_s": statistics.pstdev(times) if len(times) > 1 else 0.0,
            "min_s": min(times),
            "max_s": max(times),
            "runs": len(times),
            "times": times,
        }
    return stats


def shlex_quote(s: str) -> str:
    if not s:
        return "''"
    if all(c.isalnum() or c in "._/-:=" for c in s):
        return s
    return "'" + s.replace("'", "'\"'\"'") + "'"


def machine_specs() -> dict[str, Any]:
    cpu = ""
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            cpu = line.split(":", 1)[1].strip()
            break
    mem = Path("/proc/meminfo").read_text().splitlines()[0]
    u = os.uname()
    return {
        "platform": platform.platform(),
        # Drop the hostname; keep OS, kernel, and architecture.
        "uname": f"{u.sysname} {u.release} {u.version} {u.machine}",
        "cpu": cpu,
        "cores": NPROC,
        "meminfo": mem,
        "blood": run(["blood", "--version"]).stdout.decode().strip(),
        "ffmpeg": run(["ffmpeg", "-version"]).stdout.decode().splitlines()[0],
        "hyperfine": run(["hyperfine", "--version"]).stdout.decode().strip(),
        "python": platform.python_version(),
    }


def gen_tier(tier: str, spec: dict[str, Any]) -> dict[str, Path]:
    d = WORK / tier
    d.mkdir(parents=True, exist_ok=True)
    dur = spec["audio_s"]
    w, h = spec["png"]
    yw, yh, yn = spec["y4m"]
    paths: dict[str, Path] = {}

    def put(name: str, args: list[str], ext: str) -> Path:
        p = d / f"{name}.{ext}"
        stale = False
        if p.exists() and name == "surround":
            # Earlier campaigns capped 5.1 at 8 s. Rebuild if the file is short.
            probe = run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                check=False,
            )
            try:
                got = float(probe.stdout.decode().strip() or "0")
            except ValueError:
                got = 0.0
            stale = abs(got - dur) > 0.2
        if (not p.exists()) or stale:
            ffmpeg_gen(args, p)
        paths[name] = p
        return p

    # Varied audio content at 44.1 kHz stereo s16, plus format variants on the primary.
    put(
        "music",
        [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=220:sample_rate=44100:duration={dur}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=554:sample_rate=44100:duration={dur}",
            "-filter_complex",
            "[0][1]amix=inputs=2,volume=0.6",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
        ],
        "wav",
    )
    put("silence", ["-f", "lavfi", "-i", f"anullsrc=r=44100:cl=stereo", "-t", str(dur), "-c:a", "pcm_s16le"], "wav")
    put("sine", ["-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=44100:duration={dur}", "-ac", "2", "-c:a", "pcm_s16le"], "wav")
    put("noise", ["-f", "lavfi", "-i", f"anoisesrc=color=white:sample_rate=44100:duration={dur}", "-ac", "2", "-c:a", "pcm_s16le"], "wav")
    put("mono", ["-f", "lavfi", "-i", f"sine=frequency=330:sample_rate=44100:duration={dur}", "-ac", "1", "-c:a", "pcm_s16le"], "wav")
    put("sr48", ["-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={dur}", "-ac", "2", "-c:a", "pcm_s16le"], "wav")
    put("u8", ["-i", str(d / "music.wav"), "-c:a", "pcm_u8"], "wav")
    put("s24", ["-i", str(d / "music.wav"), "-c:a", "pcm_s24le"], "wav")
    put("s32", ["-i", str(d / "music.wav"), "-c:a", "pcm_s32le"], "wav")
    put("f32", ["-i", str(d / "music.wav"), "-c:a", "pcm_f32le"], "wav")
    put("surround", ["-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={dur}", "-ac", "6", "-c:a", "pcm_s16le"], "wav")
    put("flac", ["-i", str(d / "music.wav"), "-c:a", "flac"], "flac")
    put("ogg", ["-i", str(d / "music.wav"), "-c:a", "flac"], "ogg")
    put("rf64", ["-i", str(d / "music.wav"), "-c:a", "pcm_s16le", "-rf64", "always"], "wav")

    put("photo", ["-f", "lavfi", "-i", f"mandelbrot=size={w}x{h}:rate=1", "-frames:v", "1"], "png")
    put("gradient", ["-f", "lavfi", "-i", f"gradients=size={w}x{h}:rate=1", "-frames:v", "1"], "png")
    put("testsrc", ["-f", "lavfi", "-i", f"testsrc2=size={w}x{h}:rate=1", "-frames:v", "1"], "png")
    odd_w, odd_h = (w - 1, h - 1) if w > 2 and h > 2 else (w, h)
    put("odd", ["-f", "lavfi", "-i", f"testsrc=size={odd_w}x{odd_h}:rate=1", "-frames:v", "1"], "png")
    raw = d / "photo.rgb"
    if not raw.exists():
        sh_ok(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(d / "photo.png"), "-f", "rawvideo", "-pix_fmt", "rgb24", str(raw)])
    paths["photo_rgb"] = raw

    put("y4m", ["-f", "lavfi", "-i", f"testsrc2=size={yw}x{yh}:rate=25", "-frames:v", str(yn), "-pix_fmt", "yuv420p"], "y4m")
    put(
        "mp4",
        [
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={min(w, 640)}x{min(h, 360)}:rate=25:duration=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=880:sample_rate=44100:duration=1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
        ],
        "mp4",
    )
    put(
        "mov",
        [
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={min(w, 640)}x{min(h, 360)}:rate=25:duration=1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
        ],
        "mov",
    )
    return paths


def blood_ff(blood: list[str], ff: list[str], ff1: list[str] | None = None) -> dict[str, list[str]]:
    return {"blood": blood, "ffmpeg": ff, "ffmpeg1": ff1 if ff1 is not None else ff}


def ops_for(tier: str, spec: dict[str, Any], p: dict[str, Path]) -> list[dict[str, Any]]:
    d = WORK / tier / "out"
    d.mkdir(parents=True, exist_ok=True)
    w, h = spec["png"]
    half = (max(2, w // 2), max(2, h // 2))
    music = p["music"]
    ops: list[dict[str, Any]] = []

    def add(name: str, kind: str, inp: Path, cmds: dict[str, list[str]], out_blood: Path | None = None, extra: dict[str, Any] | None = None) -> None:
        rec = {"name": name, "kind": kind, "input": inp, "cmds": cmds, "out_blood": out_blood}
        if extra:
            rec.update(extra)
        ops.append(rec)

    add(
        "wav_copy",
        "audio",
        music,
        blood_ff(
            [str(BFFMPEG), "-i", str(music), str(d / "wav_copy.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(music), "-c:a", "pcm_s16le", str(d / "ff_wav_copy.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(music), "-c:a", "pcm_s16le", str(d / "ff1_wav_copy.wav")],
        ),
        d / "wav_copy.wav",
    )
    add(
        "wav_s16_to_f32",
        "audio",
        music,
        blood_ff(
            [str(BFFMPEG), "-i", str(music), "-sample_fmt", "flt", str(d / "wav_f32.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(music), "-c:a", "pcm_f32le", str(d / "ff_wav_f32.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(music), "-c:a", "pcm_f32le", str(d / "ff1_wav_f32.wav")],
        ),
        d / "wav_f32.wav",
    )
    add(
        "wav_s16_to_s24",
        "audio",
        music,
        blood_ff(
            [str(BFFMPEG), "-i", str(music), "-sample_fmt", "s24", str(d / "wav_s24.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(music), "-c:a", "pcm_s24le", str(d / "ff_wav_s24.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(music), "-c:a", "pcm_s24le", str(d / "ff1_wav_s24.wav")],
        ),
        d / "wav_s24.wav",
    )
    add(
        "wav_s16_to_u8",
        "audio",
        music,
        blood_ff(
            [str(BFFMPEG), "-i", str(music), "-sample_fmt", "u8", str(d / "wav_u8.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(music), "-c:a", "pcm_u8", str(d / "ff_wav_u8.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(music), "-c:a", "pcm_u8", str(d / "ff1_wav_u8.wav")],
        ),
        d / "wav_u8.wav",
    )
    add(
        "wav_s16_to_s32",
        "audio",
        music,
        blood_ff(
            [str(BFFMPEG), "-i", str(music), "-sample_fmt", "s32", str(d / "wav_s32.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(music), "-c:a", "pcm_s32le", str(d / "ff_wav_s32.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(music), "-c:a", "pcm_s32le", str(d / "ff1_wav_s32.wav")],
        ),
        d / "wav_s32.wav",
    )
    add(
        "wav_u8_to_s16",
        "audio",
        p["u8"],
        blood_ff(
            [str(BFFMPEG), "-i", str(p["u8"]), "-sample_fmt", "s16", str(d / "wav_u8_s16.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(p["u8"]), "-c:a", "pcm_s16le", str(d / "ff_wav_u8_s16.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(p["u8"]), "-c:a", "pcm_s16le", str(d / "ff1_wav_u8_s16.wav")],
        ),
        d / "wav_u8_s16.wav",
    )
    add(
        "wav_f32_to_s16",
        "audio",
        p["f32"],
        blood_ff(
            [str(BFFMPEG), "-i", str(p["f32"]), "-sample_fmt", "s16", str(d / "wav_f32_s16.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(p["f32"]), "-c:a", "pcm_s16le", str(d / "ff_wav_f32_s16.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(p["f32"]), "-c:a", "pcm_s16le", str(d / "ff1_wav_f32_s16.wav")],
        ),
        d / "wav_f32_s16.wav",
    )
    add(
        "flac_decode",
        "audio",
        p["flac"],
        blood_ff(
            [str(BFFMPEG), "-i", str(p["flac"]), str(d / "flac_dec.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(p["flac"]), "-c:a", "pcm_s16le", str(d / "ff_flac_dec.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(p["flac"]), "-c:a", "pcm_s16le", str(d / "ff1_flac_dec.wav")],
        ),
        d / "flac_dec.wav",
    )
    add(
        "flac_encode",
        "audio",
        music,
        blood_ff(
            [str(BFFMPEG), "-i", str(music), str(d / "flac_enc.flac")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(music), "-c:a", "flac", str(d / "ff_flac_enc.flac")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(music), "-c:a", "flac", "-threads", "1", str(d / "ff1_flac_enc.flac")],
        ),
        d / "flac_enc.flac",
    )
    add(
        "png_decode",
        "image",
        p["photo"],
        blood_ff(
            [str(BFFMPEG), "-i", str(p["photo"]), "-f", "rawvideo", "-pix_fmt", "rgb24", str(d / "png_dec.rgb")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(p["photo"]), "-f", "rawvideo", "-pix_fmt", "rgb24", str(d / "ff_png_dec.rgb")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(p["photo"]), "-f", "rawvideo", "-pix_fmt", "rgb24", str(d / "ff1_png_dec.rgb")],
        ),
        d / "png_dec.rgb",
        {"width": w, "height": h},
    )
    add(
        "png_encode",
        "image",
        p["photo_rgb"],
        blood_ff(
            [str(BFFMPEG), "-i", str(p["photo_rgb"]), "-in_s", f"{w}x{h}", "-in_pix_fmt", "rgb24", str(d / "png_enc.png")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-i", str(p["photo_rgb"]), str(d / "ff_png_enc.png")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-i", str(p["photo_rgb"]), str(d / "ff1_png_enc.png")],
        ),
        d / "png_enc.png",
        {"width": w, "height": h},
    )
    add(
        "y4m_copy",
        "video",
        p["y4m"],
        blood_ff(
            [str(BFFMPEG), "-i", str(p["y4m"]), str(d / "y4m_copy.y4m")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(p["y4m"]), str(d / "ff_y4m_copy.y4m")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(p["y4m"]), str(d / "ff1_y4m_copy.y4m")],
        ),
        d / "y4m_copy.y4m",
    )
    quarter = (max(2, w // 4), max(2, h // 4))
    up = (w * 2, h * 2) if tier == "light" else (max(2, int(w * 0.75)), max(2, int(h * 0.75)))
    scale_targets = [("half", half), ("quarter", quarter), ("alt", up)]
    for flag, ff_flag in (("bilinear", "bilinear"), ("bicubic", "bicubic")):
        for tname, (tw, th) in scale_targets:
            op_name = f"scale_{flag}" if tname == "half" else f"scale_{flag}_{tname}"
            add(
                op_name,
                "image",
                p["photo"],
                blood_ff(
                    [str(BFFMPEG), "-i", str(p["photo"]), "-vf", f"scale={tw}:{th}:flags={flag}", str(d / f"{op_name}.png")],
                    ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(p["photo"]), "-vf", f"scale={tw}:{th}:flags={ff_flag}", str(d / f"ff_{op_name}.png")],
                    ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(p["photo"]), "-vf", f"scale={tw}:{th}:flags={ff_flag}", str(d / f"ff1_{op_name}.png")],
                ),
                d / f"{op_name}.png",
                {"width": tw, "height": th},
            )
    cw, ch = max(2, w // 2), max(2, h // 2)
    add(
        "crop",
        "image",
        p["photo"],
        blood_ff(
            [str(BFFMPEG), "-i", str(p["photo"]), "-vf", f"crop={cw}:{ch}:0:0", str(d / "crop.png")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(p["photo"]), "-vf", f"crop={cw}:{ch}:0:0", str(d / "ff_crop.png")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(p["photo"]), "-vf", f"crop={cw}:{ch}:0:0", str(d / "ff_crop1.png")],
        ),
        d / "crop.png",
        {"width": cw, "height": ch},
    )
    add(
        "pixfmt_yuv420",
        "image",
        p["photo"],
        blood_ff(
            [str(BFFMPEG), "-i", str(p["photo"]), "-vf", "format=yuv420p", "-f", "rawvideo", str(d / "yuv420.yuv")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(p["photo"]), "-pix_fmt", "yuv420p", "-f", "rawvideo", str(d / "ff_yuv420.yuv")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(p["photo"]), "-pix_fmt", "yuv420p", "-f", "rawvideo", str(d / "ff1_yuv420.yuv")],
        ),
        d / "yuv420.yuv",
    )
    add(
        "pixfmt_gray",
        "image",
        p["photo"],
        blood_ff(
            [str(BFFMPEG), "-i", str(p["photo"]), "-vf", "format=gray", "-f", "rawvideo", str(d / "gray.raw")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(p["photo"]), "-pix_fmt", "gray", "-f", "rawvideo", str(d / "ff_gray.raw")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(p["photo"]), "-pix_fmt", "gray", "-f", "rawvideo", str(d / "ff1_gray.raw")],
        ),
        d / "gray.raw",
        {"width": w, "height": h},
    )
    add(
        "pixfmt_rgba",
        "image",
        p["photo"],
        blood_ff(
            [str(BFFMPEG), "-i", str(p["photo"]), "-vf", "format=rgba", "-f", "rawvideo", str(d / "rgba.raw")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(p["photo"]), "-pix_fmt", "rgba", "-f", "rawvideo", str(d / "ff_rgba.raw")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(p["photo"]), "-pix_fmt", "rgba", "-f", "rawvideo", str(d / "ff1_rgba.raw")],
        ),
        d / "rgba.raw",
        {"width": w, "height": h},
    )
    add(
        "volume",
        "audio",
        music,
        blood_ff(
            [str(BFFMPEG), "-i", str(music), "-af", "volume=0.5", str(d / "vol.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(music), "-af", "volume=0.5", str(d / "ff_vol.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(music), "-af", "volume=0.5", str(d / "ff1_vol.wav")],
        ),
        d / "vol.wav",
    )
    add(
        "resample_44k_48k",
        "audio",
        music,
        blood_ff(
            [str(BFFMPEG), "-i", str(music), "-af", "aresample=48000", str(d / "rs48.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(music), "-af", "aresample=48000", str(d / "ff_rs48.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(music), "-af", "aresample=48000", str(d / "ff1_rs48.wav")],
        ),
        d / "rs48.wav",
    )
    add(
        "resample_48k_16k",
        "audio",
        p["sr48"],
        blood_ff(
            [str(BFFMPEG), "-i", str(p["sr48"]), "-af", "aresample=16000", str(d / "rs16.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(p["sr48"]), "-af", "aresample=16000", str(d / "ff_rs16.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(p["sr48"]), "-af", "aresample=16000", str(d / "ff1_rs16.wav")],
        ),
        d / "rs16.wav",
    )
    add(
        "channel_mix_mono",
        "audio",
        music,
        blood_ff(
            [str(BFFMPEG), "-i", str(music), "-ac", "1", str(d / "mono.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(music), "-ac", "1", str(d / "ff_mono.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(music), "-ac", "1", str(d / "ff1_mono.wav")],
        ),
        d / "mono.wav",
    )
    add(
        "channel_mix_51_stereo",
        "audio",
        p["surround"],
        blood_ff(
            [str(BFFMPEG), "-i", str(p["surround"]), "-ac", "2", str(d / "51st.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(p["surround"]), "-ac", "2", str(d / "ff_51st.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(p["surround"]), "-ac", "2", str(d / "ff1_51st.wav")],
        ),
        d / "51st.wav",
    )
    add(
        "chain_vf",
        "image",
        p["photo"],
        blood_ff(
            [str(BFFMPEG), "-i", str(p["photo"]), "-vf", f"crop={cw}:{ch}:0:0,scale={max(2, cw // 2)}:{max(2, ch // 2)},format=rgb24", str(d / "chain.png")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(p["photo"]), "-vf", f"crop={cw}:{ch}:0:0,scale={max(2, cw // 2)}:{max(2, ch // 2)},format=rgb24", str(d / "ff_chain.png")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(p["photo"]), "-vf", f"crop={cw}:{ch}:0:0,scale={max(2, cw // 2)}:{max(2, ch // 2)},format=rgb24", str(d / "ff1_chain.png")],
        ),
        d / "chain.png",
    )
    add(
        "chain_af",
        "audio",
        music,
        blood_ff(
            [str(BFFMPEG), "-i", str(music), "-af", "volume=0.5,aresample=22050", str(d / "chain.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(music), "-af", "volume=0.5,aresample=22050", str(d / "ff_chain.wav")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(music), "-af", "volume=0.5,aresample=22050", str(d / "ff1_chain.wav")],
        ),
        d / "chain.wav",
    )

    probes = [
        ("probe_wav", p["music"]),
        ("probe_flac", p["flac"]),
        ("probe_png", p["photo"]),
        ("probe_y4m", p["y4m"]),
        ("probe_mp4", p["mp4"]),
        ("probe_mov", p["mov"]),
        ("probe_ogg", p["ogg"]),
    ]
    for name, inp in probes:
        add(
            name,
            "probe",
            inp,
            blood_ff(
                [str(BFFPROBE), str(inp)],
                ["ffprobe", "-hide_banner", "-loglevel", "error", "-show_streams", "-show_format", str(inp)],
                ["ffprobe", "-hide_banner", "-loglevel", "error", "-show_streams", "-show_format", str(inp)],
            ),
        )
    return ops


def decode_audio_s16(src: Path, dst: Path) -> bytes:
    sh_ok(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-f", "s16le", "-acodec", "pcm_s16le", str(dst)])
    return dst.read_bytes()


def decode_rgb(src: Path, dst: Path) -> bytes:
    sh_ok(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-f", "rawvideo", "-pix_fmt", "rgb24", str(dst)])
    return dst.read_bytes()


def check_op(tier: str, op: dict[str, Any]) -> dict[str, Any]:
    name = op["name"]
    d = WORK / tier / "corr"
    d.mkdir(parents=True, exist_ok=True)
    rec: dict[str, Any] = {"name": name, "tier": tier, "ok": False}
    try:
        for label, cmd in op["cmds"].items():
            p = run(cmd, check=False)
            if p.returncode != 0:
                rec["error"] = f"{label} rc={p.returncode} {p.stderr.decode(errors='replace')[-200:]}"
                return rec
        if name.startswith("probe_"):
            text = run(op["cmds"]["blood"]).stdout.decode()
            rec["probe_text"] = text.replace(str(ROOT) + "/", "")
            rec["ok"] = "[STREAM]" in text and "[FORMAT]" in text
            # field parity against ffprobe JSON
            jp = run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(op["input"])])
            info = json.loads(jp.stdout.decode() or "{}")
            streams = info.get("streams") or []
            if streams:
                st = streams[0]
                if "sample_rate" in st:
                    rec["ok"] = rec["ok"] and f"sample_rate={st['sample_rate']}" in text
                if "channels" in st:
                    rec["ok"] = rec["ok"] and f"channels={st['channels']}" in text
                if "width" in st:
                    rec["ok"] = rec["ok"] and f"width={st['width']}" in text
                if "height" in st:
                    rec["ok"] = rec["ok"] and f"height={st['height']}" in text
                if "sample_fmt" in st:
                    rec["ff_sample_fmt"] = st["sample_fmt"]
                    rec["ok"] = rec["ok"] and f"sample_fmt={st['sample_fmt']}" in text
                if "pix_fmt" in st and st.get("codec_type") == "video" and name in ("probe_png", "probe_y4m"):
                    rec["ff_pix_fmt"] = st["pix_fmt"]
            rec["metric"] = "probe_fields"
            return rec

        blood_out = op["out_blood"]
        ff_out = Path(op["cmds"]["ffmpeg"][-1])
        if name in ("wav_copy", "flac_decode", "y4m_copy"):
            if name == "y4m_copy":
                a = d / "a.yuv"
                b = d / "b.yuv"
                sh_ok(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(blood_out), "-f", "rawvideo", "-pix_fmt", "yuv420p", str(a)])
                sh_ok(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(op["input"]), "-f", "rawvideo", "-pix_fmt", "yuv420p", str(b)])
                rec["bitexact"] = a.read_bytes() == b.read_bytes()
            else:
                a = decode_audio_s16(blood_out, d / "a.s16")
                b = decode_audio_s16(op["input"] if name == "wav_copy" else op["input"], d / "b.s16")
                if name == "flac_decode":
                    b = decode_audio_s16(op["input"], d / "b.s16")
                rec["bitexact"] = a == b
            rec["ok"] = bool(rec.get("bitexact"))
            rec["metric"] = "bitexact"
            return rec
        if name == "flac_encode":
            a = decode_audio_s16(blood_out, d / "enc.s16")
            b = decode_audio_s16(op["input"], d / "src.s16")
            rec["bitexact"] = a == b
            rec["blood_bytes"] = blood_out.stat().st_size
            rec["ffmpeg_bytes"] = ff_out.stat().st_size
            rec["src_bytes"] = op["input"].stat().st_size
            rec["ok"] = rec["bitexact"]
            rec["metric"] = "bitexact+size"
            return rec
        if name == "png_decode":
            rec["bitexact"] = blood_out.read_bytes() == decode_rgb(op["input"], d / "ref.rgb")
            rec["ok"] = rec["bitexact"]
            rec["metric"] = "bitexact"
            return rec
        if name == "png_encode":
            a = decode_rgb(blood_out, d / "enc.rgb")
            rec["bitexact"] = a == op["input"].read_bytes()
            rec["blood_bytes"] = blood_out.stat().st_size
            rec["ffmpeg_bytes"] = ff_out.stat().st_size
            rec["ok"] = rec["bitexact"]
            rec["metric"] = "bitexact+size"
            return rec
        if name in ("wav_s16_to_f32", "wav_s16_to_s24", "wav_s16_to_u8", "wav_s16_to_s32", "wav_u8_to_s16", "wav_f32_to_s16"):
            a = decode_audio_s16(blood_out, d / "cvt.s16")
            b = decode_audio_s16(ff_out, d / "ffcvt.s16")
            rec["maxdiff"] = maxdiff_s16(a, b)
            rec["ok"] = rec["maxdiff"] <= 1
            rec["metric"] = "maxdiff"
            return rec
        if name == "volume":
            a = decode_audio_s16(blood_out, d / "vol.s16")
            b = decode_audio_s16(ff_out, d / "ffvol.s16")
            rec["maxdiff"] = maxdiff_s16(a, b)
            rec["ok"] = rec["maxdiff"] <= 2
            rec["metric"] = "maxdiff"
            return rec
        if name in ("resample_44k_48k", "resample_48k_16k", "chain_af"):
            a = decode_audio_s16(blood_out, d / "rs.s16")
            b = decode_audio_s16(ff_out, d / "ffrs.s16")
            rec["psnr"] = psnr_s16(a, b)
            rec["ok"] = rec["psnr"] >= 60.0
            rec["metric"] = "psnr"
            return rec
        if name in ("channel_mix_mono", "channel_mix_51_stereo"):
            a = decode_audio_s16(blood_out, d / "mix.s16")
            b = decode_audio_s16(ff_out, d / "ffmix.s16")
            rec["maxdiff"] = maxdiff_s16(a, b)
            rec["psnr"] = psnr_s16(a, b)
            rec["len_blood"] = len(a)
            rec["len_ffmpeg"] = len(b)
            if name == "channel_mix_mono":
                rec["ok"] = rec["maxdiff"] <= 1 and len(a) == len(b)
            else:
                # 5.1→stereo is a channel copy here, not FFmpeg's layout downmix.
                # Require matching output length and record the sample gap; do not call it a match.
                rec["ok"] = len(a) > 0 and len(a) == len(b)
                rec["layout_matched"] = rec["maxdiff"] <= 1
            rec["metric"] = "maxdiff+psnr"
            return rec
        if name.startswith("scale_") or name in ("crop", "chain_vf"):
            a = decode_rgb(blood_out, d / "img.rgb")
            b = decode_rgb(ff_out, d / "ffimg.rgb")
            rec["psnr"] = psnr_bytes(a, b)
            w = int(op.get("width") or 0)
            h = int(op.get("height") or 0)
            if w and h:
                rec["ssim"] = ssim_gray(a, b, w, h)
            rec["ok"] = rec["psnr"] >= 20.0
            rec["metric"] = "psnr+ssim"
            return rec
        if name in ("pixfmt_yuv420", "pixfmt_gray", "pixfmt_rgba"):
            a = blood_out.read_bytes()
            b = Path(op["cmds"]["ffmpeg"][-1]).read_bytes()
            rec["psnr"] = psnr_bytes(a, b)
            rec["ok"] = rec["psnr"] >= 25.0 and len(a) == len(b)
            rec["metric"] = "psnr"
            return rec
        rec["ok"] = True
        rec["metric"] = "ran"
        return rec
    except Exception as e:
        rec["error"] = str(e)
        rec["ok"] = False
        return rec


def throughput(kind: str, input_bytes: int, seconds: float, extra: dict[str, Any]) -> dict[str, float]:
    if seconds <= 0:
        return {}
    mb_s = (input_bytes / (1024 * 1024)) / seconds
    out = {"mb_s": mb_s}
    if kind == "audio":
        # stereo s16 44100 ~= 176400 bytes/s; use bytes as proxy plus samples if known
        out["samples_s"] = (input_bytes / 2) / seconds
    if kind == "image" and extra.get("width") and extra.get("height"):
        out["mpix_s"] = (extra["width"] * extra["height"] / 1_000_000) / seconds
    return out


def run_startup() -> dict[str, Any]:
    cmds = {
        "blood_version": [str(BFFMPEG), "-version"],
        "ffmpeg_version": ["ffmpeg", "-hide_banner", "-loglevel", "error", "-version"],
        "bffprobe_help": [str(BFFPROBE), "-h"],
        "ffprobe_version": ["ffprobe", "-hide_banner", "-loglevel", "error", "-version"],
    }
    export = WORK / "startup.json"
    stats = hyperfine(cmds, runs=20, warmup=2, export=export)
    mem = {k: measure_time_v(v) for k, v in cmds.items()}
    return {"stats": stats, "mem": mem}


def _batch_once(files: list[Path], builder, jobs: int, outd: Path, cmdfile: Path) -> float:
    if outd.exists():
        shutil.rmtree(outd)
    outd.mkdir()
    t0 = time.perf_counter()
    if jobs == 1:
        for inp in files:
            sh_ok(builder(inp, outd / inp.name))
    else:
        lines = []
        for inp in files:
            cmd = builder(inp, outd / inp.name)
            lines.append(" ".join(shlex_quote(c) for c in cmd))
        cmdfile.write_text("\n".join(lines) + "\n")
        sh_ok(["bash", "-lc", f"parallel -j {jobs} --halt now,fail=1 < {shlex_quote(str(cmdfile))}"])
    return time.perf_counter() - t0


def run_batch(n: int = 500, repeats: int = 5, warmup: int = 1) -> dict[str, Any]:
    bdir = WORK / f"batch{n}"
    src = bdir / "src"
    src.mkdir(parents=True, exist_ok=True)
    files = []
    for i in range(n):
        p = src / f"a{i:04d}.wav"
        if not p.exists():
            ffmpeg_gen(
                ["-f", "lavfi", "-i", f"sine=frequency={200 + (i % 40)}:sample_rate=44100:duration=0.25", "-ac", "2", "-c:a", "pcm_s16le"],
                p,
            )
        files.append(p)
    results: dict[str, Any] = {"files": n, "repeats": repeats, "warmup": warmup, "jobs_parallel": NPROC}
    builders = {
        "blood": lambda inp, out: [str(BFFMPEG), "-i", str(inp), str(out)],
        "ffmpeg": lambda inp, out: ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(inp), str(out)],
        "ffmpeg1": lambda inp, out: ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(inp), str(out)],
    }
    for tool, builder in builders.items():
        for mode, jobs in (("seq", 1), ("par", NPROC)):
            walls = []
            for i in range(warmup + repeats):
                wall = _batch_once(files, builder, jobs, bdir / f"{tool}_{mode}", bdir / f"{tool}_{mode}.cmds")
                if i >= warmup:
                    walls.append(wall)
            rec = {
                "files": n,
                "jobs": jobs,
                "runs": len(walls),
                "times": walls,
                "median_s": statistics.median(walls),
                "mean_s": statistics.mean(walls),
                "stddev_s": statistics.pstdev(walls) if len(walls) > 1 else 0.0,
                "min_s": min(walls),
                "max_s": max(walls),
                "wall_s": statistics.median(walls),
                "files_per_s": n / statistics.median(walls) if statistics.median(walls) else 0.0,
            }
            results[f"{tool}_{mode}"] = rec
            print(f"batch{n} {tool} {mode}: median {rec['median_s']:.3f}s  {rec['files_per_s']:.1f} files/s")
    # checksum one sequential blood output against the source of the first file
    sample_out = bdir / "blood_seq" / files[0].name
    if sample_out.exists():
        a = decode_audio_s16(files[0], bdir / "src0.s16")
        b = decode_audio_s16(sample_out, bdir / "out0.s16")
        results["blood_seq_bitexact_first"] = a == b
    return results


def time_and_check(tier: str, spec: dict[str, Any], op: dict[str, Any], corr_rows: list, timing_rows: list, mem_rows: list) -> None:
    print(f"correctness {tier} {op['name']}")
    try:
        corr = check_op(tier, op)
    except Exception as e:
        corr = {"name": op["name"], "tier": tier, "ok": False, "error": str(e)}
    corr_rows.append(corr)
    print("  ", "OK" if corr.get("ok") else "FAIL", corr.get("metric"), corr.get("psnr", corr.get("maxdiff", corr.get("bitexact", corr.get("error", "")))))

    print(f"time {tier} {op['name']} runs={spec['runs']}")
    export = WORK / "hf" / f"{tier}_{op['name']}.json"
    try:
        stats = hyperfine(op["cmds"], runs=spec["runs"], warmup=spec["warmup"], export=export)
        mem = {label: measure_time_v(cmd) for label, cmd in op["cmds"].items()}
    except Exception as e:
        print("  TIME FAIL", e)
        timing_rows.append({"tier": tier, "name": op["name"], "kind": op["kind"], "error": str(e)})
        return
    in_bytes = op["input"].stat().st_size
    row = {
        "tier": tier,
        "name": op["name"],
        "kind": op["kind"],
        "input_bytes": in_bytes,
        "runs": spec["runs"],
    }
    for label in ("blood", "ffmpeg", "ffmpeg1"):
        st = stats[label]
        row[f"{label}_median_s"] = st["median_s"]
        row[f"{label}_mean_s"] = st["mean_s"]
        row[f"{label}_stddev_s"] = st["stddev_s"]
        row[f"{label}_min_s"] = st["min_s"]
        row[f"{label}_max_s"] = st["max_s"]
        row[f"{label}_rss_kib"] = mem[label]["rss_kib"]
        row[f"{label}_cpu_s"] = mem[label]["cpu_s"]
        tp = throughput(op["kind"], in_bytes, st["median_s"], op)
        for k, v in tp.items():
            row[f"{label}_{k}"] = v
    if row["ffmpeg_median_s"]:
        row["speedup_vs_ffmpeg"] = row["ffmpeg_median_s"] / row["blood_median_s"]
        row["blood_over_ffmpeg"] = row["blood_median_s"] / row["ffmpeg_median_s"]
    if op["name"] in ("flac_encode", "png_encode") and op.get("out_blood") and Path(op["cmds"]["ffmpeg"][-1]).exists():
        row["blood_out_bytes"] = Path(op["out_blood"]).stat().st_size
        row["ffmpeg_out_bytes"] = Path(op["cmds"]["ffmpeg"][-1]).stat().st_size
    timing_rows.append(row)
    mem_rows.append({"tier": tier, "name": op["name"], **{f"{k}_rss_kib": mem[k]["rss_kib"] for k in mem}})
    print(
        f"  blood={row['blood_median_s']:.4f}s ffmpeg={row['ffmpeg_median_s']:.4f}s "
        f"ratio={row.get('blood_over_ffmpeg', 0):.2f} rss={row['blood_rss_kib']:.0f}/{row['ffmpeg_rss_kib']:.0f}"
    )


def content_matrix(tier: str, spec: dict[str, Any], paths: dict[str, Path], corr_rows: list, timing_rows: list, mem_rows: list) -> None:
    """Correctness on varied content. Light tier is also timed."""
    d = WORK / tier / "content_out"
    d.mkdir(parents=True, exist_ok=True)
    cases: list[dict[str, Any]] = []

    def add(name: str, kind: str, inp: Path, cmds: dict[str, list[str]], out_blood: Path | None = None, extra: dict[str, Any] | None = None) -> None:
        rec = {"name": name, "kind": kind, "input": inp, "cmds": cmds, "out_blood": out_blood}
        if extra:
            rec.update(extra)
        cases.append(rec)

    for src_name in ("silence", "sine", "noise", "mono"):
        inp = paths[src_name]
        add(
            f"content_wav_copy_{src_name}",
            "audio",
            inp,
            blood_ff(
                [str(BFFMPEG), "-i", str(inp), str(d / f"copy_{src_name}.wav")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(inp), "-c:a", "pcm_s16le", str(d / f"ff_copy_{src_name}.wav")],
            ),
            d / f"copy_{src_name}.wav",
        )
        add(
            f"content_flac_encode_{src_name}",
            "audio",
            inp,
            blood_ff(
                [str(BFFMPEG), "-i", str(inp), str(d / f"enc_{src_name}.flac")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(inp), "-c:a", "flac", str(d / f"ff_enc_{src_name}.flac")],
            ),
            d / f"enc_{src_name}.flac",
        )
        add(
            f"content_volume_{src_name}",
            "audio",
            inp,
            blood_ff(
                [str(BFFMPEG), "-i", str(inp), "-af", "volume=0.5", str(d / f"vol_{src_name}.wav")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(inp), "-af", "volume=0.5", str(d / f"ff_vol_{src_name}.wav")],
            ),
            d / f"vol_{src_name}.wav",
        )
    for fmt_name, codec in (("u8", "pcm_u8"), ("s24", "pcm_s24le"), ("s32", "pcm_s32le"), ("f32", "pcm_f32le")):
        inp = paths[fmt_name]
        add(
            f"content_wav_copy_{fmt_name}",
            "audio",
            inp,
            blood_ff(
                [str(BFFMPEG), "-i", str(inp), str(d / f"copy_{fmt_name}.wav")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(inp), "-c:a", codec, str(d / f"ff_copy_{fmt_name}.wav")],
            ),
            d / f"copy_{fmt_name}.wav",
        )
    w, h = spec["png"]
    for img_name in ("gradient", "testsrc", "odd"):
        inp = paths[img_name]
        add(
            f"content_png_decode_{img_name}",
            "image",
            inp,
            blood_ff(
                [str(BFFMPEG), "-i", str(inp), "-f", "rawvideo", "-pix_fmt", "rgb24", str(d / f"dec_{img_name}.rgb")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(inp), "-f", "rawvideo", "-pix_fmt", "rgb24", str(d / f"ff_dec_{img_name}.rgb")],
            ),
            d / f"dec_{img_name}.rgb",
        )
        iw, ih = (w - 1, h - 1) if img_name == "odd" else (w, h)
        add(
            f"content_scale_{img_name}",
            "image",
            inp,
            blood_ff(
                [str(BFFMPEG), "-i", str(inp), "-vf", f"scale={max(2, iw // 2)}:{max(2, ih // 2)}:flags=bilinear", str(d / f"sc_{img_name}.png")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(inp), "-vf", f"scale={max(2, iw // 2)}:{max(2, ih // 2)}:flags=bilinear", str(d / f"ff_sc_{img_name}.png")],
            ),
            d / f"sc_{img_name}.png",
            {"width": max(2, iw // 2), "height": max(2, ih // 2)},
        )

    timed = tier == "light"
    light_spec = {"runs": spec["runs"] if timed else 0, "warmup": spec["warmup"]}
    for op in cases:
        # Map content checks onto the same metrics as the primary ops.
        mapped = dict(op)
        if op["name"].startswith("content_wav_copy_"):
            mapped["name"] = "wav_copy"
        elif op["name"].startswith("content_flac_encode_"):
            mapped["name"] = "flac_encode"
        elif op["name"].startswith("content_volume_"):
            mapped["name"] = "volume"
        elif op["name"].startswith("content_png_decode_"):
            mapped["name"] = "png_decode"
        elif op["name"].startswith("content_scale_"):
            mapped["name"] = "scale_bilinear"
        print(f"content {tier} {op['name']}")
        try:
            corr = check_op(tier, mapped)
        except Exception as e:
            corr = {"ok": False, "error": str(e)}
        corr["name"] = op["name"]
        corr["tier"] = tier
        corr["content"] = True
        corr_rows.append(corr)
        print("  ", "OK" if corr.get("ok") else "FAIL", corr.get("metric"), corr.get("psnr", corr.get("maxdiff", corr.get("bitexact", corr.get("error", "")))))
        if timed:
            time_and_check(f"{tier}_content", light_spec, op, [], timing_rows, mem_rows)


def edge_cases() -> dict[str, Any]:
    d = WORK / "edge"
    d.mkdir(parents=True, exist_ok=True)
    rec: dict[str, Any] = {}
    # ~200 MB WAV
    big = d / "big.wav"
    if not big.exists():
        ffmpeg_gen(["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=1200", "-ac", "2", "-c:a", "pcm_s16le"], big)
    out = d / "big_copy.wav"
    t0 = time.perf_counter()
    p = run([str(BFFMPEG), "-i", str(big), str(out)], check=False)
    rec["big_wav_bytes"] = big.stat().st_size
    rec["big_wav_rc"] = p.returncode
    rec["big_wav_s"] = time.perf_counter() - t0
    if p.returncode == 0:
        a = decode_audio_s16(big, d / "big_a.s16")
        b = decode_audio_s16(out, d / "big_b.s16")
        rec["big_wav_bitexact"] = a == b
    # RF64
    rf = d / "rf64.wav"
    ffmpeg_gen(["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=1", "-ac", "2", "-c:a", "pcm_s16le", "-rf64", "always"], rf)
    rec["rf64_probe_rc"] = run([str(BFFPROBE), str(rf)], check=False).returncode
    rec["rf64_copy_rc"] = run([str(BFFMPEG), "-i", str(rf), str(d / "rf64_copy.wav")], check=False).returncode

    # >4 GB RF64 if disk allows. Blood loads the whole file; record success or the failure mode.
    huge = d / "huge.wav"
    rec["huge_attempted"] = True
    try:
        if not huge.exists():
            # 48000 Hz stereo s16 * 23000 s ~= 4.416 GB
            ffmpeg_gen(
                ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "23000", "-c:a", "pcm_s16le", "-rf64", "always"],
                huge,
            )
        rec["huge_bytes"] = huge.stat().st_size
        t0 = time.perf_counter()
        p = run([str(BFFPROBE), str(huge)], check=False, timeout=180)
        rec["huge_probe_rc"] = p.returncode
        rec["huge_probe_s"] = time.perf_counter() - t0
        rec["huge_probe_err"] = p.stderr.decode(errors="replace")[-300:]
        rec["huge_probe_out"] = p.stdout.decode(errors="replace").replace(str(ROOT) + "/", "")[:400]
    except Exception as e:
        rec["huge_error"] = str(e)

    # Large Y4M: several GB if disk allows. One timed copy, not a hyperfine loop.
    y4m = d / "large.y4m"
    rec["large_y4m_attempted"] = True
    try:
        if not y4m.exists():
            # 1920x1080 yuv420p, 900 frames ~= 2.8 GB
            ffmpeg_gen(
                ["-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=25", "-frames:v", "900", "-pix_fmt", "yuv420p"],
                y4m,
            )
        rec["large_y4m_bytes"] = y4m.stat().st_size
        out = d / "large_copy.y4m"
        mem = measure_time_v([str(BFFMPEG), "-i", str(y4m), str(out)])
        rec["large_y4m_blood_rc"] = int(mem["rc"])
        rec["large_y4m_blood_s"] = mem["wall_s"]
        rec["large_y4m_blood_rss_kib"] = mem["rss_kib"]
        rec["large_y4m_blood_cpu_s"] = mem["cpu_s"]
        ffmem = measure_time_v(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(y4m), str(d / "large_ff.y4m")])
        rec["large_y4m_ffmpeg_rc"] = int(ffmem["rc"])
        rec["large_y4m_ffmpeg_s"] = ffmem["wall_s"]
        rec["large_y4m_ffmpeg_rss_kib"] = ffmem["rss_kib"]
        if mem["rc"] == 0 and out.exists():
            a = d / "large_a.yuv"
            b = d / "large_b.yuv"
            sh_ok(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(out), "-f", "rawvideo", "-pix_fmt", "yuv420p", str(a)])
            sh_ok(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(y4m), "-f", "rawvideo", "-pix_fmt", "yuv420p", str(b)])
            rec["large_y4m_bitexact"] = sha256(a) == sha256(b)
    except Exception as e:
        rec["large_y4m_error"] = str(e)
    return rec


def gen_8k_png(dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        return
    # Mandelbrot at 8K OOM'd on this host. testsrc2 is the photographic-like stand-in that fits.
    ffmpeg_gen(["-f", "lavfi", "-i", "testsrc2=size=7680x4320:rate=1", "-frames:v", "1"], dst)


def heavy_extras(corr_rows: list, timing_rows: list, mem_rows: list) -> dict[str, Any]:
    d = WORK / "heavy_extra"
    d.mkdir(parents=True, exist_ok=True)
    out = d / "out"
    out.mkdir(exist_ok=True)
    png8 = d / "photo8k.png"
    gen_8k_png(png8)
    raw8 = d / "photo8k.rgb"
    if not raw8.exists():
        sh_ok(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(png8), "-f", "rawvideo", "-pix_fmt", "rgb24", str(raw8)])
    y4k = d / "y4m4k.y4m"
    if not y4k.exists():
        ffmpeg_gen(["-f", "lavfi", "-i", "testsrc2=size=3840x2160:rate=25", "-frames:v", "24", "-pix_fmt", "yuv420p"], y4k)
    spec = {"runs": 5, "warmup": 1}
    ops = []

    def add(name, kind, inp, cmds, out_blood=None, extra=None):
        rec = {"name": name, "kind": kind, "input": inp, "cmds": cmds, "out_blood": out_blood}
        if extra:
            rec.update(extra)
        ops.append(rec)

    add(
        "png_decode_8k",
        "image",
        png8,
        blood_ff(
            [str(BFFMPEG), "-i", str(png8), "-f", "rawvideo", "-pix_fmt", "rgb24", str(out / "png8.rgb")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(png8), "-f", "rawvideo", "-pix_fmt", "rgb24", str(out / "ff_png8.rgb")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(png8), "-f", "rawvideo", "-pix_fmt", "rgb24", str(out / "ff1_png8.rgb")],
        ),
        out / "png8.rgb",
        {"width": 7680, "height": 4320},
    )
    add(
        "png_encode_8k",
        "image",
        raw8,
        blood_ff(
            [str(BFFMPEG), "-i", str(raw8), "-in_s", "7680x4320", "-in_pix_fmt", "rgb24", str(out / "png8enc.png")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "7680x4320", "-i", str(raw8), str(out / "ff_png8enc.png")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "7680x4320", "-i", str(raw8), str(out / "ff1_png8enc.png")],
        ),
        out / "png8enc.png",
        {"width": 7680, "height": 4320},
    )
    add(
        "scale_bilinear_8k",
        "image",
        png8,
        blood_ff(
            [str(BFFMPEG), "-i", str(png8), "-vf", "scale=3840:2160:flags=bilinear", str(out / "sc8.png")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(png8), "-vf", "scale=3840:2160:flags=bilinear", str(out / "ff_sc8.png")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(png8), "-vf", "scale=3840:2160:flags=bilinear", str(out / "ff1_sc8.png")],
        ),
        out / "sc8.png",
        {"width": 3840, "height": 2160},
    )
    add(
        "y4m_copy_4k",
        "video",
        y4k,
        blood_ff(
            [str(BFFMPEG), "-i", str(y4k), str(out / "y4k.y4m")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(y4k), str(out / "ff_y4k.y4m")],
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(y4k), str(out / "ff1_y4k.y4m")],
        ),
        out / "y4k.y4m",
    )
    add(
        "probe_png_8k",
        "probe",
        png8,
        blood_ff(
            [str(BFFPROBE), str(png8)],
            ["ffprobe", "-hide_banner", "-loglevel", "error", "-show_streams", "-show_format", str(png8)],
        ),
    )
    # Reuse primary checkers by aliasing names the checker understands.
    alias = {
        "png_decode_8k": "png_decode",
        "png_encode_8k": "png_encode",
        "scale_bilinear_8k": "scale_bilinear",
        "y4m_copy_4k": "y4m_copy",
        "probe_png_8k": "probe_png",
    }
    for op in ops:
        mapped = dict(op)
        mapped["name"] = alias[op["name"]]
        print(f"heavy_extra {op['name']}")
        try:
            corr = check_op("heavy_extra", mapped)
        except Exception as e:
            corr = {"ok": False, "error": str(e)}
        corr["name"] = op["name"]
        corr["tier"] = "heavy_extra"
        corr_rows.append(corr)
        time_and_check("heavy_extra", spec, op, [], timing_rows, mem_rows)
        # restore display name on the timing row just written
        if timing_rows and timing_rows[-1].get("name") == op["name"]:
            pass
    return {
        "png8_bytes": png8.stat().st_size,
        "y4m4k_bytes": y4k.stat().st_size,
        "runs": 5,
    }


def long_audio(corr_rows: list, timing_rows: list, mem_rows: list) -> dict[str, Any]:
    d = WORK / "heavy60"
    d.mkdir(parents=True, exist_ok=True)
    wav = d / "music.wav"
    if not wav.exists():
        ffmpeg_gen(
            [
                "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100:duration=3600",
                "-f", "lavfi", "-i", "sine=frequency=554:sample_rate=44100:duration=3600",
                "-filter_complex", "[0][1]amix=inputs=2,volume=0.6",
                "-ac", "2", "-c:a", "pcm_s16le",
            ],
            wav,
        )
    flac = d / "music.flac"
    if not flac.exists():
        ffmpeg_gen(["-i", str(wav), "-c:a", "flac"], flac)
    out = d / "out"
    out.mkdir(exist_ok=True)
    spec = {"runs": 3, "warmup": 1}
    ops = [
        {
            "name": "wav_copy",
            "kind": "audio",
            "input": wav,
            "cmds": blood_ff(
                [str(BFFMPEG), "-i", str(wav), str(out / "copy.wav")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(wav), "-c:a", "pcm_s16le", str(out / "ff_copy.wav")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(wav), "-c:a", "pcm_s16le", str(out / "ff1_copy.wav")],
            ),
            "out_blood": out / "copy.wav",
        },
        {
            "name": "flac_decode",
            "kind": "audio",
            "input": flac,
            "cmds": blood_ff(
                [str(BFFMPEG), "-i", str(flac), str(out / "dec.wav")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(flac), "-c:a", "pcm_s16le", str(out / "ff_dec.wav")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(flac), "-c:a", "pcm_s16le", str(out / "ff1_dec.wav")],
            ),
            "out_blood": out / "dec.wav",
        },
        {
            "name": "volume",
            "kind": "audio",
            "input": wav,
            "cmds": blood_ff(
                [str(BFFMPEG), "-i", str(wav), "-af", "volume=0.5", str(out / "vol.wav")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(wav), "-af", "volume=0.5", str(out / "ff_vol.wav")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(wav), "-af", "volume=0.5", str(out / "ff1_vol.wav")],
            ),
            "out_blood": out / "vol.wav",
        },
        {
            "name": "flac_encode",
            "kind": "audio",
            "input": wav,
            "cmds": blood_ff(
                [str(BFFMPEG), "-i", str(wav), str(out / "enc.flac")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(wav), "-c:a", "flac", str(out / "ff_enc.flac")],
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1", "-i", str(wav), "-c:a", "flac", "-threads", "1", str(out / "ff1_enc.flac")],
            ),
            "out_blood": out / "enc.flac",
        },
    ]
    for op in ops:
        time_and_check("heavy60", spec, op, corr_rows, timing_rows, mem_rows)
    return {"audio_s": 3600, "wav_bytes": wav.stat().st_size, "runs": 3}


def stress_and_malformed() -> dict[str, Any]:
    d = WORK / "stress"
    d.mkdir(parents=True, exist_ok=True)
    rec: dict[str, Any] = {}
    src = WORK / "medium" / "music.wav"
    fails = 0
    t0 = time.perf_counter()
    for i in range(80):
        p = run([str(BFFMPEG), "-i", str(src), str(d / "loop.wav")], check=False)
        if p.returncode != 0:
            fails += 1
    rec["repeat_copy_n"] = 80
    rec["repeat_copy_fails"] = fails
    rec["repeat_copy_s"] = time.perf_counter() - t0
    if (d / "loop.wav").exists():
        a = decode_audio_s16(src, d / "a.s16")
        b = decode_audio_s16(d / "loop.wav", d / "b.s16")
        rec["repeat_copy_bitexact"] = a == b

    # Concurrent probes
    probes = []
    t0 = time.perf_counter()
    for path in (
        WORK / "light" / "music.wav",
        WORK / "light" / "flac.flac",
        WORK / "light" / "photo.png",
        WORK / "light" / "y4m.y4m",
        WORK / "medium" / "music.wav",
        WORK / "medium" / "photo.png",
    ):
        probes.append(subprocess.Popen([str(BFFPROBE), str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    rcs = [p.wait() for p in probes]
    rec["concurrent_probe_rcs"] = rcs
    rec["concurrent_probe_s"] = time.perf_counter() - t0
    rec["concurrent_probe_ok"] = all(rc == 0 for rc in rcs)

    malformed = []
    seeds = [
        WORK / "light" / "music.wav",
        WORK / "light" / "flac.flac",
        WORK / "light" / "photo.png",
        WORK / "light" / "y4m.y4m",
        WORK / "light" / "mp4.mp4",
        WORK / "light" / "ogg.ogg",
    ]
    crashes = 0
    cases = 0
    for srcp in seeds:
        if not srcp.exists():
            continue
        blob = srcp.read_bytes()
        variants = [b"", blob[:8], blob[: max(1, len(blob) // 3)], blob[:-1] if blob else b"", blob + b"\x00\xff" * 16]
        for i, var in enumerate(variants):
            bad = d / f"bad_{srcp.stem}_{i}{srcp.suffix}"
            bad.write_bytes(var)
            for tool in (BFFPROBE, BFFMPEG):
                cmd = [str(tool), str(bad)] if tool == BFFPROBE else [str(tool), "-i", str(bad), str(d / "mal_out.bin")]
                p = run(cmd, check=False)
                cases += 1
                if p.returncode < 0 or p.returncode >= 128:
                    crashes += 1
                    malformed.append({"file": bad.name, "tool": tool.name, "rc": p.returncode})
    rec["malformed_cases"] = cases
    rec["malformed_crashes"] = crashes
    rec["malformed_crash_rows"] = malformed
    return rec


def write_csv(rows: list[dict[str, Any]], path: Path) -> None:
    if not rows:
        return
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in keys})


def main() -> None:
    os.chdir(ROOT)
    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    if not BFFMPEG.exists() or not BFFPROBE.exists():
        raise SystemExit("build bin/bffmpeg and bin/bffprobe first")

    specs = machine_specs()
    print("machine", specs["cpu"], "cores", specs["cores"])
    startup = run_startup()
    print("startup done")

    timing_rows: list[dict[str, Any]] = []
    corr_rows: list[dict[str, Any]] = []
    mem_rows: list[dict[str, Any]] = []
    tier_inputs: dict[str, Any] = {}

    for tier, spec in TIERS.items():
        print(f"== generate {tier} ==")
        paths = gen_tier(tier, spec)
        tier_inputs[tier] = {k: {"path": str(v.relative_to(ROOT)), "bytes": v.stat().st_size} for k, v in paths.items()}
        ops = ops_for(tier, spec, paths)
        for op in ops:
            time_and_check(tier, spec, op, corr_rows, timing_rows, mem_rows)
        print(f"== content {tier} ==")
        content_matrix(tier, spec, paths, corr_rows, timing_rows, mem_rows)

    print("== heavy extras 8K / 4K ==")
    extras = heavy_extras(corr_rows, timing_rows, mem_rows)
    print("== 60 min audio ==")
    heavy60 = long_audio(corr_rows, timing_rows, mem_rows)
    print("== batch 500 ==")
    batch500 = run_batch(500, repeats=5, warmup=1)
    print("== batch 1000 ==")
    batch1000 = run_batch(1000, repeats=3, warmup=1)
    print("== stress / malformed ==")
    stress = stress_and_malformed()
    print("== edge ==")
    edge = edge_cases()

    payload = {
        "machine": specs,
        "tiers": TIERS,
        "startup": startup,
        "inputs": tier_inputs,
        "timing": timing_rows,
        "correctness": corr_rows,
        "memory": mem_rows,
        "batch": batch500,
        "batch1000": batch1000,
        "heavy_extra": extras,
        "heavy60": heavy60,
        "stress": stress,
        "edge": edge,
        "notes": {
            "heavy_runs": 5,
            "heavy60_runs": 3,
            "batch500_repeats": 5,
            "batch1000_repeats": 3,
            "cpu_resolution": "/usr/bin/time -v reports CPU time to 0.01 s; sub-10 ms jobs often show 0.00",
            "ssim": "global grayscale SSIM, not windowed SSIM",
            "content_timing": "varied-content hyperfine runs are light-tier only; medium and heavy content is correctness-only",
        },
    }
    (OUT / "results.json").write_text(json.dumps(payload, indent=2) + "\n")
    write_csv(timing_rows, OUT / "timing.csv")
    write_csv(corr_rows, OUT / "correctness.csv")
    batch_rows = []
    for label, block in (("500", batch500), ("1000", batch1000)):
        for k, v in block.items():
            if isinstance(v, dict) and "median_s" in v:
                batch_rows.append({"batch": label, "tool_mode": k, **{kk: vv for kk, vv in v.items() if kk != "times"}})
    write_csv(batch_rows, OUT / "batch.csv")
    print("wrote", OUT / "results.json")


if __name__ == "__main__":
    main()
