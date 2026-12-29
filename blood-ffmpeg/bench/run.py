#!/usr/bin/env python3
"""Measure blood-ffmpeg against system FFmpeg. Writes results.json and chart.png."""
from __future__ import annotations

import json
import math
import os
import pathlib
import platform
import statistics
import struct
import subprocess
import time
import zlib
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORK = ROOT / "bench" / "work"
OUT_JSON = ROOT / "bench" / "results.json"
OUT_PNG = ROOT / "bench" / "chart.png"
BFFMPEG = ROOT / "bin" / "bffmpeg"
BFFPROBE = ROOT / "bin" / "bffprobe"


def sh(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)


def measure(cmd: list[str]) -> dict[str, float]:
    """Wall seconds and peak RSS KiB via wait4."""
    dn = os.open(os.devnull, os.O_RDWR)
    t0 = time.perf_counter()
    pid = os.fork()
    if pid == 0:
        os.dup2(dn, 1)
        os.dup2(dn, 2)
        os.execvp(cmd[0], cmd)
        os._exit(127)
    _, status, ru = os.wait4(pid, 0)
    dt = time.perf_counter() - t0
    os.close(dn)
    rc = os.waitstatus_to_exitcode(status)
    if rc != 0:
        raise RuntimeError(f"command failed rc={rc}: {cmd}")
    return {"wall_s": dt, "rss_kib": float(ru.ru_maxrss)}


def median_measure(cmd: list[str], repeats: int) -> dict[str, float]:
    measure(cmd)  # warmup
    walls = []
    rss = []
    for _ in range(repeats):
        m = measure(cmd)
        walls.append(m["wall_s"])
        rss.append(m["rss_kib"])
    return {
        "wall_s": statistics.median(walls),
        "rss_kib": statistics.median(rss),
        "wall_min_s": min(walls),
        "wall_max_s": max(walls),
        "repeats": repeats,
    }


def gen_inputs() -> dict[str, pathlib.Path]:
    WORK.mkdir(parents=True, exist_ok=True)
    specs = {
        "wav_s": ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=1", "-ac", "2", "-c:a", "pcm_s16le"],
        "wav_m": ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=8", "-ac", "2", "-c:a", "pcm_s16le"],
        "wav_l": ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=30", "-ac", "2", "-c:a", "pcm_s16le"],
        "png_s": ["-f", "lavfi", "-i", "testsrc=size=64x48:rate=1:duration=1", "-frames:v", "1"],
        "png_m": ["-f", "lavfi", "-i", "testsrc=size=640x480:rate=1:duration=1", "-frames:v", "1"],
        "png_l": ["-f", "lavfi", "-i", "testsrc=size=1280x720:rate=1:duration=1", "-frames:v", "1"],
        "y4m_s": ["-f", "lavfi", "-i", "testsrc=size=160x120:rate=25:duration=0.4", "-pix_fmt", "yuv420p"],
        "y4m_m": ["-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=1", "-pix_fmt", "yuv420p"],
        "y4m_l": ["-f", "lavfi", "-i", "testsrc=size=640x480:rate=25:duration=1", "-pix_fmt", "yuv420p"],
    }
    paths: dict[str, pathlib.Path] = {}
    for name, args in specs.items():
        ext = name.split("_")[0]
        dst = WORK / f"{name}.{ext}"
        sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args, str(dst)])
        paths[name] = dst
    for size in ("s", "m", "l"):
        flac = WORK / f"flac_{size}.flac"
        sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(paths[f"wav_{size}"]), "-c:a", "flac", str(flac)])
        paths[f"flac_{size}"] = flac
    return paths


def ffmpeg_base(threads: int | None) -> list[str]:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin"]
    if threads is not None:
        cmd += ["-threads", str(threads)]
    return cmd


def ops_for(paths: dict[str, pathlib.Path]) -> list[dict[str, Any]]:
    ops: list[dict[str, Any]] = []
    for size, label in (("s", "small"), ("m", "medium"), ("l", "large")):
        wav = paths[f"wav_{size}"]
        flac = paths[f"flac_{size}"]
        png = paths[f"png_{size}"]
        y4m = paths[f"y4m_{size}"]
        png_w = {"s": 32, "m": 320, "l": 640}[size]
        png_h = {"s": 24, "m": 240, "l": 360}[size]
        ops += [
            {
                "name": "probe_wav",
                "size": label,
                "input": wav,
                "blood": [str(BFFPROBE), str(wav)],
                "ffmpeg": ["ffprobe", "-hide_banner", "-loglevel", "error", "-show_streams", "-show_format", str(wav)],
                "ffmpeg1": ["ffprobe", "-hide_banner", "-loglevel", "error", "-show_streams", "-show_format", str(wav)],
            },
            {
                "name": "wav_copy",
                "size": label,
                "input": wav,
                "blood": [str(BFFMPEG), "-i", str(wav), str(WORK / f"out_wav_{size}.wav")],
                "ffmpeg": ffmpeg_base(None) + ["-i", str(wav), "-c:a", "pcm_s16le", str(WORK / f"ff_wav_{size}.wav")],
                "ffmpeg1": ffmpeg_base(1) + ["-i", str(wav), "-c:a", "pcm_s16le", str(WORK / f"ff1_wav_{size}.wav")],
            },
            {
                "name": "flac_decode",
                "size": label,
                "input": flac,
                "blood": [str(BFFMPEG), "-i", str(flac), str(WORK / f"out_flacdec_{size}.wav")],
                "ffmpeg": ffmpeg_base(None) + ["-i", str(flac), "-c:a", "pcm_s16le", str(WORK / f"ff_flacdec_{size}.wav")],
                "ffmpeg1": ffmpeg_base(1) + ["-i", str(flac), "-c:a", "pcm_s16le", str(WORK / f"ff1_flacdec_{size}.wav")],
            },
            {
                "name": "flac_encode",
                "size": label,
                "input": wav,
                "blood": [str(BFFMPEG), "-i", str(wav), str(WORK / f"out_flacenc_{size}.flac")],
                "ffmpeg": ffmpeg_base(None) + ["-i", str(wav), "-c:a", "flac", str(WORK / f"ff_flacenc_{size}.flac")],
                "ffmpeg1": ffmpeg_base(1) + ["-i", str(wav), "-c:a", "flac", str(WORK / f"ff1_flacenc_{size}.flac")],
            },
            {
                "name": "volume",
                "size": label,
                "input": wav,
                "blood": [str(BFFMPEG), "-i", str(wav), "-af", "volume=0.5", str(WORK / f"out_vol_{size}.wav")],
                "ffmpeg": ffmpeg_base(None) + ["-i", str(wav), "-af", "volume=0.5", str(WORK / f"ff_vol_{size}.wav")],
                "ffmpeg1": ffmpeg_base(1) + ["-i", str(wav), "-af", "volume=0.5", str(WORK / f"ff1_vol_{size}.wav")],
            },
            {
                "name": "resample",
                "size": label,
                "input": wav,
                "blood": [str(BFFMPEG), "-i", str(wav), "-af", "aresample=22050", str(WORK / f"out_rs_{size}.wav")],
                "ffmpeg": ffmpeg_base(None) + ["-i", str(wav), "-af", "aresample=22050", str(WORK / f"ff_rs_{size}.wav")],
                "ffmpeg1": ffmpeg_base(1) + ["-i", str(wav), "-af", "aresample=22050", str(WORK / f"ff1_rs_{size}.wav")],
            },
            {
                "name": "png_copy",
                "size": label,
                "input": png,
                "blood": [str(BFFMPEG), "-i", str(png), str(WORK / f"out_png_{size}.png")],
                "ffmpeg": ffmpeg_base(None) + ["-i", str(png), str(WORK / f"ff_png_{size}.png")],
                "ffmpeg1": ffmpeg_base(1) + ["-i", str(png), str(WORK / f"ff1_png_{size}.png")],
            },
            {
                "name": "scale",
                "size": label,
                "input": png,
                "blood": [str(BFFMPEG), "-i", str(png), "-vf", f"scale={png_w}:{png_h}", str(WORK / f"out_scale_{size}.png")],
                "ffmpeg": ffmpeg_base(None)
                + ["-i", str(png), "-vf", f"scale={png_w}:{png_h}:flags=bicubic", str(WORK / f"ff_scale_{size}.png")],
                "ffmpeg1": ffmpeg_base(1)
                + ["-i", str(png), "-vf", f"scale={png_w}:{png_h}:flags=bicubic", str(WORK / f"ff1_scale_{size}.png")],
            },
            {
                "name": "y4m_copy",
                "size": label,
                "input": y4m,
                "blood": [str(BFFMPEG), "-i", str(y4m), str(WORK / f"out_y4m_{size}.y4m")],
                "ffmpeg": ffmpeg_base(None) + ["-i", str(y4m), str(WORK / f"ff_y4m_{size}.y4m")],
                "ffmpeg1": ffmpeg_base(1) + ["-i", str(y4m), str(WORK / f"ff1_y4m_{size}.y4m")],
            },
        ]
    return ops


def file_size(path: pathlib.Path) -> int:
    return path.stat().st_size if path.exists() else 0


def loc_counts() -> dict[str, int]:
    src = 0
    tests = 0
    for p in ROOT.glob("*.blood"):
        n = len(p.read_text().splitlines())
        if p.name.endswith("_tests.blood"):
            tests += n
        else:
            src += n
    return {"blood_src": src, "blood_tests": tests, "blood_total": src + tests}


def timed_build() -> dict[str, float]:
    t0 = time.perf_counter()
    sh(["blood", "check"], cwd=str(ROOT))
    check_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    sh(["blood", "build", "bffmpeg.main", "-o", str(BFFMPEG)], cwd=str(ROOT))
    sh(["blood", "build", "bffprobe.main", "-o", str(BFFPROBE)], cwd=str(ROOT))
    build_s = time.perf_counter() - t0
    return {"check_s": check_s, "build_s": build_s}


def correctness(paths: dict[str, pathlib.Path]) -> dict[str, Any]:
    wav = paths["wav_s"]
    flac = paths["flac_s"]
    png = paths["png_s"]
    y4m = paths["y4m_s"]
    tmp = WORK / "corr"
    tmp.mkdir(exist_ok=True)

    def raw(src: pathlib.Path, args: list[str], dst: pathlib.Path) -> bytes:
        sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), *args, str(dst)])
        return dst.read_bytes()

    sh([str(BFFMPEG), "-i", str(wav), str(tmp / "copy.wav")])
    wav_exact = raw(wav, ["-f", "s16le"], tmp / "a.s16") == raw(tmp / "copy.wav", ["-f", "s16le"], tmp / "b.s16")

    sh([str(BFFMPEG), "-i", str(flac), "-f", "s16le", str(tmp / "flac.s16")])
    flac_exact = (tmp / "flac.s16").read_bytes() == raw(flac, ["-f", "s16le"], tmp / "ffflac.s16")

    sh([str(BFFMPEG), "-i", str(wav), str(tmp / "ours.flac")])
    enc_exact = raw(tmp / "ours.flac", ["-f", "s16le"], tmp / "ours.s16") == raw(wav, ["-f", "s16le"], tmp / "src.s16")

    sh([str(BFFMPEG), "-i", str(png), str(tmp / "copy.png")])
    png_exact = raw(png, ["-f", "rawvideo", "-pix_fmt", "rgb24"], tmp / "a.rgb") == raw(
        tmp / "copy.png", ["-f", "rawvideo", "-pix_fmt", "rgb24"], tmp / "b.rgb"
    )

    sh([str(BFFMPEG), "-i", str(y4m), "-f", "rawvideo", "-pix_fmt", "yuv420p", str(tmp / "out.yuv")])
    y4m_exact = (tmp / "out.yuv").read_bytes() == raw(y4m, ["-f", "rawvideo", "-pix_fmt", "yuv420p"], tmp / "ref.yuv")

    sh([str(BFFMPEG), "-i", str(png), "-vf", "scale=32:24", str(tmp / "scaled.png")])
    a = raw(png, ["-vf", "scale=32:24:flags=bicubic", "-f", "rawvideo", "-pix_fmt", "rgb24"], tmp / "ffs.rgb")
    b = raw(tmp / "scaled.png", ["-f", "rawvideo", "-pix_fmt", "rgb24"], tmp / "ours.rgb")
    sse = sum((x - y) ** 2 for x, y in zip(a, b))
    scale_psnr = 99.0 if sse == 0 else 10.0 * math.log10(255.0 * 255.0 / (sse / len(a)))

    probe = sh([str(BFFPROBE), str(wav)]).stdout
    probe_ok = all(s in probe for s in ("codec_name=pcm_s16le", "sample_rate=44100", "channels=2"))

    return {
        "wav_pcm_bitexact": wav_exact,
        "flac_decode_bitexact": flac_exact,
        "flac_encode_bitexact": enc_exact,
        "png_pixels_bitexact": png_exact,
        "y4m_bitexact": y4m_exact,
        "scale_psnr_db": round(scale_psnr, 3),
        "probe_wav_fields": probe_ok,
    }


def write_png(path: pathlib.Path, width: int, height: int, rgb: bytes) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + rgb[y * width * 3 : (y + 1) * width * 3] for y in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def draw_chart(results: list[dict[str, Any]], path: pathlib.Path) -> None:
    # Medium-size wall times, log10 scale grouped bars.
    medium = [r for r in results if r["size"] == "medium"]
    names = [r["name"] for r in medium]
    series = [
        ("blood", (46, 125, 90)),
        ("ffmpeg", (40, 90, 170)),
        ("ffmpeg1", (200, 120, 40)),
    ]
    W, H = 1100, 560
    img = bytearray([245, 246, 248] * W * H)

    def put(x: int, y: int, c: tuple[int, int, int]) -> None:
        if 0 <= x < W and 0 <= y < H:
            i = (y * W + x) * 3
            img[i : i + 3] = bytes(c)

    def fill(x0: int, y0: int, x1: int, y1: int, c: tuple[int, int, int]) -> None:
        for y in range(max(0, y0), min(H, y1)):
            for x in range(max(0, x0), min(W, x1)):
                put(x, y, c)

    def line(x0: int, y0: int, x1: int, y1: int, c: tuple[int, int, int]) -> None:
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        while True:
            put(x0, y0, c)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    # 5x7 digits/letters for labels.
    FONT = {
        " ": ["00000"] * 7,
        "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
        ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
        "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
        "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
        "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
        "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
        "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
        "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
        "6": ["01110", "10000", "11110", "10001", "10001", "10001", "01110"],
        "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
        "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
        "9": ["01110", "10001", "10001", "01111", "00001", "00001", "01110"],
        "a": ["00000", "00000", "01110", "00001", "01111", "10001", "01111"],
        "b": ["10000", "10000", "11110", "10001", "10001", "10001", "11110"],
        "c": ["00000", "00000", "01110", "10000", "10000", "10001", "01110"],
        "d": ["00001", "00001", "01111", "10001", "10001", "10001", "01111"],
        "e": ["00000", "00000", "01110", "10001", "11111", "10000", "01110"],
        "f": ["00110", "01000", "11100", "01000", "01000", "01000", "01000"],
        "g": ["00000", "01111", "10001", "10001", "01111", "00001", "01110"],
        "h": ["10000", "10000", "11110", "10001", "10001", "10001", "10001"],
        "i": ["00100", "00000", "01100", "00100", "00100", "00100", "01110"],
        "l": ["01100", "00100", "00100", "00100", "00100", "00100", "01110"],
        "m": ["00000", "00000", "11010", "10101", "10101", "10101", "10101"],
        "n": ["00000", "00000", "11110", "10001", "10001", "10001", "10001"],
        "o": ["00000", "00000", "01110", "10001", "10001", "10001", "01110"],
        "p": ["00000", "11110", "10001", "10001", "11110", "10000", "10000"],
        "r": ["00000", "00000", "10110", "11001", "10000", "10000", "10000"],
        "s": ["00000", "00000", "01111", "10000", "01110", "00001", "11110"],
        "t": ["01000", "01000", "11100", "01000", "01000", "01001", "00110"],
        "u": ["00000", "00000", "10001", "10001", "10001", "10011", "01101"],
        "v": ["00000", "00000", "10001", "10001", "10001", "01010", "00100"],
        "w": ["00000", "00000", "10001", "10001", "10101", "10101", "01010"],
        "y": ["00000", "10001", "10001", "01111", "00001", "10001", "01110"],
        "_": ["00000", "00000", "00000", "00000", "00000", "00000", "11111"],
        "x": ["00000", "00000", "10001", "01010", "00100", "01010", "10001"],
        "k": ["10000", "10010", "10100", "11000", "10100", "10010", "10001"],
    }

    def text(x: int, y: int, s: str, c: tuple[int, int, int], scale: int = 2) -> None:
        cx = x
        for ch in s.lower():
            glyph = FONT.get(ch, FONT[" "])
            for gy, row in enumerate(glyph):
                for gx, bit in enumerate(row):
                    if bit == "1":
                        fill(cx + gx * scale, y + gy * scale, cx + (gx + 1) * scale, y + (gy + 1) * scale, c)
            cx += 6 * scale

    text(24, 16, "blood-ffmpeg vs ffmpeg  medium inputs  wall time", (30, 30, 30), 2)
    text(24, 40, "log10 seconds   green bffmpeg   blue ffmpeg   orange ffmpeg threads 1", (70, 70, 70), 1)

    left, right, top, bottom = 70, 40, 80, 90
    plot_w = W - left - right
    plot_h = H - top - bottom
    fill(left, top, left + plot_w, top + plot_h, (255, 255, 255))
    line(left, top, left, top + plot_h, (80, 80, 80))
    line(left, top + plot_h, left + plot_w, top + plot_h, (80, 80, 80))

    vals = []
    for r in medium:
        vals += [r["blood"]["wall_s"], r["ffmpeg"]["wall_s"], r["ffmpeg1"]["wall_s"]]
    vmin = max(min(vals), 1e-4)
    vmax = max(vals) * 1.2
    log_min = math.log10(vmin)
    log_max = math.log10(vmax)

    def y_of(v: float) -> int:
        t = (math.log10(max(v, vmin)) - log_min) / (log_max - log_min)
        return int(top + plot_h - t * plot_h)

    # gridlines at powers of 10
    p = math.floor(log_min)
    while p <= math.ceil(log_max):
        yy = y_of(10**p)
        if top <= yy <= top + plot_h:
            line(left, yy, left + plot_w, yy, (220, 220, 220))
            text(8, yy - 6, f"{10**p:.3g}", (80, 80, 80), 1)
        p += 1

    n = len(medium)
    group_w = plot_w / n
    bar_w = max(4, int(group_w / 5))
    for i, r in enumerate(medium):
        gx = int(left + i * group_w + group_w * 0.15)
        for j, (key, color) in enumerate(series):
            v = r[key]["wall_s"]
            x0 = gx + j * (bar_w + 2)
            y0 = y_of(v)
            fill(x0, y0, x0 + bar_w, top + plot_h, color)
        label = r["name"].replace("_", "")
        text(int(left + i * group_w), top + plot_h + 12, label[:10], (40, 40, 40), 1)

    write_png(path, W, H, bytes(img))


def main() -> None:
    os.chdir(ROOT)
    WORK.mkdir(parents=True, exist_ok=True)
    build = timed_build()
    paths = gen_inputs()
    repeats_for = {"small": 5, "medium": 4, "large": 3}
    rows = []
    for op in ops_for(paths):
        rec: dict[str, Any] = {
            "name": op["name"],
            "size": op["size"],
            "input_bytes": file_size(op["input"]),
        }
        n = repeats_for[op["size"]]
        rec["blood"] = median_measure(op["blood"], n)
        rec["ffmpeg"] = median_measure(op["ffmpeg"], n)
        rec["ffmpeg1"] = median_measure(op["ffmpeg1"], n)
        rec["blood_over_ffmpeg"] = rec["blood"]["wall_s"] / rec["ffmpeg"]["wall_s"] if rec["ffmpeg"]["wall_s"] else None
        in_bytes = rec["input_bytes"] or 1
        rec["blood_mib_s"] = (in_bytes / (1024 * 1024)) / rec["blood"]["wall_s"]
        rec["ffmpeg_mib_s"] = (in_bytes / (1024 * 1024)) / rec["ffmpeg"]["wall_s"]
        rows.append(rec)
        print(
            f"{op['name']:12} {op['size']:6}  blood={rec['blood']['wall_s']:.4f}s  "
            f"ffmpeg={rec['ffmpeg']['wall_s']:.4f}s  ff1={rec['ffmpeg1']['wall_s']:.4f}s  "
            f"ratio={rec['blood_over_ffmpeg']:.2f}x"
        )

    payload = {
        "machine": {
            "platform": platform.platform(),
            "processor": platform.processor() or "unknown",
            "cpu_count": os.cpu_count(),
            "python": platform.python_version(),
        },
        "versions": {
            "blood": sh(["blood", "--version"]).stdout.strip(),
            "ffmpeg": sh(["ffmpeg", "-version"]).stdout.splitlines()[0],
        },
        "build": build,
        "sizes": {
            "bffmpeg_bytes": file_size(BFFMPEG),
            "bffprobe_bytes": file_size(BFFPROBE),
            "ffmpeg_bytes": file_size(pathlib.Path("/usr/bin/ffmpeg")),
            "ffprobe_bytes": file_size(pathlib.Path("/usr/bin/ffprobe")),
        },
        "loc": loc_counts(),
        "correctness": correctness(paths),
        "results": rows,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"wrote {OUT_JSON}")
    draw_chart(rows, OUT_PNG)
    print(f"wrote {OUT_PNG}")


if __name__ == "__main__":
    main()
