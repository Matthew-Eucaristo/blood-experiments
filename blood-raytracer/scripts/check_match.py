#!/usr/bin/env python3
"""Compare PPM dumps and ray counts across language peers."""
from __future__ import annotations

import argparse
import math
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENES = ROOT / "scenes"

BIN = {
    "blood": [str(ROOT / "blood-raytracer")],
    "cpp": [str(ROOT / "peers" / "cpp" / "brt")],
    "rust": [str(ROOT / "peers" / "rust" / "target" / "release" / "brt")],
    "go": [str(ROOT / "peers" / "go" / "brt")],
    "python": [sys.executable, str(ROOT / "peers" / "python" / "brt.py")],
}

STATS_RE = re.compile(
    r"brt render_ns=(?P<ns>\d+) rays=(?P<rays>\d+) width=(?P<w>\d+) "
    r"height=(?P<h>\d+) spp=(?P<spp>\d+) threads=(?P<th>\d+) "
    r"prims=(?P<prims>\d+) nodes=(?P<nodes>\d+)(?: rss_kib=(?P<rss>\d+))?"
)


def load_ppm(path: Path) -> tuple[int, int, bytes]:
    data = path.read_bytes()
    if not data.startswith(b"P6"):
        raise SystemExit(f"{path}: not a P6 PPM")
    i = 2
    while True:
        while i < len(data) and data[i] in b" \t\r\n":
            i += 1
        if i < len(data) and data[i] == ord("#"):
            while i < len(data) and data[i] not in b"\n":
                i += 1
            continue
        break
    m = re.match(rb"(\d+)\s+(\d+)\s+(\d+)\s", data[i:])
    if not m:
        raise SystemExit(f"{path}: bad PPM header")
    w, h, maxv = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if maxv != 255:
        raise SystemExit(f"{path}: expected maxval 255")
    rgb = data[i + m.end() :]
    expect = w * h * 3
    if len(rgb) != expect:
        raise SystemExit(f"{path}: payload {len(rgb)} != {expect}")
    return w, h, rgb


def psnr(a: bytes, b: bytes) -> tuple[float, int, float]:
    if len(a) != len(b):
        raise SystemExit("PPM size mismatch")
    n = len(a)
    sse = 0.0
    max_err = 0
    for i in range(n):
        d = abs(a[i] - b[i])
        if d > max_err:
            max_err = d
        sse += d * d
    mse = sse / n
    mean = math.sqrt(sse / n) if n else 0.0
    if mse == 0:
        return float("inf"), max_err, 0.0
    return 10.0 * math.log10((255.0 * 255.0) / mse), max_err, mean


def run_one(lang: str, scene: Path, out: Path, width: int, height: int, spp: int, threads: int) -> dict:
    cmd = BIN[lang] + [
        "--scene",
        str(scene),
        "--out",
        str(out),
        "--width",
        str(width),
        "--height",
        str(height),
        "--spp",
        str(spp),
        "--threads",
        str(threads),
        "--seed",
        "1",
    ]
    env = os.environ.copy()
    env["BLOOD_TOOLCHAIN"] = "0.0.26"
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if proc.returncode != 0:
        raise SystemExit(f"{lang} failed ({proc.returncode}): {proc.stderr}")
    m = STATS_RE.search(proc.stderr)
    if not m:
        raise SystemExit(f"{lang}: missing stats line\n{proc.stderr}")
    w, h, rgb = load_ppm(out)
    return {
        "lang": lang,
        "rays": int(m.group("rays")),
        "render_ns": int(m.group("ns")),
        "width": w,
        "height": h,
        "spp": int(m.group("spp")),
        "threads": int(m.group("th")),
        "prims": int(m.group("prims")),
        "nodes": int(m.group("nodes")),
        "rgb": rgb,
        "stderr": proc.stderr.strip(),
    }


def compare_pair(ref: dict, other: dict) -> dict:
    ps, mx, mae = psnr(ref["rgb"], other["rgb"])
    return {
        "ref": ref["lang"],
        "other": other["lang"],
        "psnr_db": ps,
        "max_abs_err": mx,
        "rmse": mae,
        "exact": mx == 0,
        "rays_ref": ref["rays"],
        "rays_other": other["rays"],
        "rays_match": ref["rays"] == other["rays"],
        "nodes_match": ref["nodes"] == other["nodes"],
    }


def case(name: str, scene: str, width: int, height: int, spp: int, langs: list[str], threads: int = 1) -> dict:
    outdir = ROOT / "bench" / "out" / "match"
    outdir.mkdir(parents=True, exist_ok=True)
    scene_path = SCENES / scene
    dumps = {}
    for lang in langs:
        dumps[lang] = run_one(
            lang,
            scene_path,
            outdir / f"{name}-{lang}.ppm",
            width,
            height,
            spp,
            threads,
        )
        print(
            f"  {lang:7} rays={dumps[lang]['rays']} nodes={dumps[lang]['nodes']} "
            f"ns={dumps[lang]['render_ns']}",
            flush=True,
        )
    ref = dumps["blood"] if "blood" in dumps else dumps[langs[0]]
    pairs = []
    ok = True
    for lang in langs:
        if lang == ref["lang"]:
            continue
        row = compare_pair(ref, dumps[lang])
        pairs.append(row)
        status = "EXACT" if row["exact"] and row["rays_match"] else "DIFF"
        if not (row["exact"] and row["rays_match"]):
            ok = False
        psnr_s = "inf" if math.isinf(row["psnr_db"]) else f"{row['psnr_db']:.2f}"
        print(
            f"    vs {lang:7} {status} max_err={row['max_abs_err']} "
            f"psnr={psnr_s} rays_match={row['rays_match']}",
            flush=True,
        )
    return {
        "name": name,
        "scene": scene,
        "width": width,
        "height": height,
        "spp": spp,
        "threads": threads,
        "ok": ok,
        "pairs": [{k: v for k, v in p.items()} for p in pairs],
        "rays": {k: v["rays"] for k, v in dumps.items()},
        "nodes": {k: v["nodes"] for k, v in dumps.items()},
    }


def thread_invariance() -> dict:
    print("thread invariance (blood 1 vs 4, three-spheres 48x27 spp=2)", flush=True)
    scene = SCENES / "three-spheres.brt"
    outdir = ROOT / "bench" / "out" / "match"
    outdir.mkdir(parents=True, exist_ok=True)
    a = run_one("blood", scene, outdir / "thr1.ppm", 48, 27, 2, 1)
    b = run_one("blood", scene, outdir / "thr4.ppm", 48, 27, 2, 4)
    ps, mx, mae = psnr(a["rgb"], b["rgb"])
    ok = mx == 0 and a["rays"] == b["rays"]
    print(
        f"  max_err={mx} rays {a['rays']} vs {b['rays']} ok={ok}",
        flush=True,
    )
    return {
        "name": "blood_threads_1_vs_4",
        "ok": ok,
        "max_abs_err": mx,
        "psnr_db": ps,
        "rmse": mae,
        "rays_1": a["rays"],
        "rays_4": b["rays"],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true", help="tiny cases only")
    args = parser.parse_args()
    cases = [
        case(
            "tiny-three",
            "three-spheres.brt",
            64,
            36,
            2,
            ["blood", "cpp", "rust", "go", "python"],
        ),
        case("tiny-cornell", "cornell.brt", 48, 48, 2, ["blood", "cpp", "rust", "go"]),
    ]
    if not args.quick:
        cases.append(case("tiny-studio", "studio.brt", 48, 27, 1, ["blood", "cpp", "rust", "go"]))
        cases.append(case("tiny-scatter", "scatter.brt", 48, 27, 1, ["blood", "cpp", "rust", "go"]))
    thr = thread_invariance()
    cases.append(thr)
    failed = [c for c in cases if not c.get("ok", False)]
    print()
    if failed:
        print(f"FAIL {len(failed)}/{len(cases)} cases")
        return 1
    print(f"PASS {len(cases)}/{len(cases)} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
