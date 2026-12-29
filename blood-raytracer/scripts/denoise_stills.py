#!/usr/bin/env python3
"""Display-only denoise for committed stills. Not used in timings.

A 5×5 bilateral filter in byte RGB. Disclosed in README/COMPARISON.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def load_ppm(path: Path) -> np.ndarray:
    data = path.read_bytes()
    if not data.startswith(b"P6"):
        raise SystemExit(f"{path}: not P6")
    i = 2
    while True:
        while i < len(data) and data[i] in b" \t\r\n":
            i += 1
        if i < len(data) and data[i] == ord("#"):
            while i < len(data) and data[i] not in b"\n":
                i += 1
            continue
        break
    header = data[i:].split(None, 3)
    w, h = int(header[0]), int(header[1])
    payload = header[3]
    rgb = np.frombuffer(payload[: w * h * 3], dtype=np.uint8).reshape(h, w, 3)
    return rgb.copy()


def bilateral5(img: np.ndarray, spatial: float = 1.4, range_s: float = 26.0) -> np.ndarray:
    src = img.astype(np.float32)
    r = 2
    pad = np.pad(src, ((r, r), (r, r), (0, 0)), mode="edge")
    win = sliding_window_view(pad, (5, 5, 3)).reshape(src.shape[0], src.shape[1], 5, 5, 3)
    yy, xx = np.mgrid[-r : r + 1, -r : r + 1]
    g_s = np.exp(-(xx * xx + yy * yy) / (2 * spatial * spatial)).astype(np.float32)
    center = src[:, :, None, None, :]
    diff = win - center
    wr = np.exp(-(diff * diff).sum(axis=-1) / (2 * range_s * range_s))
    wgt = g_s[None, None, :, :] * wr
    s = wgt.sum(axis=(2, 3), keepdims=True)
    out = (win * wgt[..., None]).sum(axis=(2, 3)) / np.maximum(s[..., 0], 1e-6)
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def save_jpeg(rgb: np.ndarray, path: Path, quality: int = 92) -> None:
    Image.fromarray(rgb, "RGB").save(path, quality=quality, optimize=True, progressive=True)
    print(f"wrote {path} {path.stat().st_size} bytes {rgb.shape[1]}x{rgb.shape[0]}")


def main() -> None:
    src = Path("/tmp/brt-final")
    dst = ROOT / "renders"
    dst.mkdir(exist_ok=True)
    jobs = [
        "studio-1600x900.ppm",
        "studio.ppm",
        "three-spheres.ppm",
        "cornell.ppm",
        "scatter.ppm",
    ]
    for ppm_name in jobs:
        p = src / ppm_name
        if not p.exists():
            print("skip missing", p)
            continue
        rgb = bilateral5(load_ppm(p))
        save_jpeg(rgb, dst / ppm_name.replace(".ppm", ".jpg"))


if __name__ == "__main__":
    main()
