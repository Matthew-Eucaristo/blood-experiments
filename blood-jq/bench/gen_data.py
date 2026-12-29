#!/usr/bin/env python3
"""Deterministic synthetic datasets for the blood-jq benchmark campaign."""
from __future__ import annotations

import argparse
import json
import os
import random
from pathlib import Path

SEED = 20261228
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def rec(rng: random.Random, i: int) -> dict:
    return {
        "id": i,
        "name": f"item-{i:07d}",
        "ok": bool(i % 3),
        "score": round(rng.random() * 1000, 3),
        "tags": [f"t{i % 7}", f"t{(i * 3) % 11}"],
        "nested": {"city": f"c{i % 50}", "n": i % 97, "flag": i % 2 == 0},
        "msg": f"event {i} payload " + ("x" * (8 + i % 24)),
    }


def write_array(path: Path, n: int, rng: random.Random) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        f.write("[")
        for i in range(n):
            if i:
                f.write(",")
            json.dump(rec(rng, i), f, separators=(",", ":"))
        f.write("]")


def write_ndjson(path: Path, n: int, rng: random.Random) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for i in range(n):
            json.dump(rec(rng, i), f, separators=(",", ":"))
            f.write("\n")


def grow_array(path: Path, target: int, rng: random.Random) -> None:
    n = 8
    while True:
        write_array(path, n, random.Random(SEED + n))
        sz = path.stat().st_size
        if sz >= target:
            return
        n = max(n + 1, int(n * target / max(sz, 1) * 1.02))


def grow_ndjson(path: Path, target: int) -> None:
    n = 8
    while True:
        write_ndjson(path, n, random.Random(SEED + 99 + n))
        sz = path.stat().st_size
        if sz >= target:
            return
        n = max(n + 1, int(n * target / max(sz, 1) * 1.02))


def write_deep(path: Path, depth: int) -> None:
    v: object = {"leaf": 1, "s": "deep"}
    for i in range(depth):
        v = {"d": i, "child": v, "arr": [i, i + 1]}
    path.write_text(json.dumps(v, separators=(",", ":")), encoding="utf-8")


def write_wide(path: Path, keys: int) -> None:
    obj = {f"k{i:05d}": {"v": i, "s": f"val-{i}"} for i in range(keys)}
    path.write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")


def write_batch(dirpath: Path, n: int) -> None:
    dirpath.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED + n)
    for i in range(n):
        p = dirpath / f"{i:05d}.json"
        p.write_text(json.dumps(rec(rng, i), separators=(",", ":")), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DATA))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)

    # Light: ~2 KB – 50 KB
    write_array(out / "light.json", 40, rng)
    write_ndjson(out / "light.ndjson", 80, rng)

    # Medium: ~2 MB – 10 MB
    grow_array(out / "medium.json", 3_000_000, rng)
    grow_ndjson(out / "medium.ndjson", 4_000_000)

    # Heavy: ~50 MB – 150 MB
    grow_array(out / "heavy.json", 60_000_000, rng)
    grow_ndjson(out / "heavy.ndjson", 70_000_000)
    write_deep(out / "heavy_deep.json", 40)  # jq 1.7 on the measured build rejects nesting past 127
    write_wide(out / "heavy_wide.json", 80_000)

    # Scaling sweep
    for label, target in [
        ("1kb", 1024),
        ("10kb", 10 * 1024),
        ("100kb", 100 * 1024),
        ("1mb", 1024 * 1024),
        ("10mb", 10 * 1024 * 1024),
        ("50mb", 50 * 1024 * 1024),
        ("100mb", 100 * 1024 * 1024),
    ]:
        grow_array(out / f"scale_{label}.json", target, rng)

    write_batch(out / "batch500", 500)
    write_batch(out / "batch1000", 1000)

    manifest = {}
    for p in sorted(out.rglob("*")):
        if p.is_file():
            manifest[str(p.relative_to(out))] = p.stat().st_size
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"wrote datasets under {out}")
    for k, v in manifest.items():
        if not k.startswith("batch"):
            print(f"  {k:24s} {v:12d}")
    print(f"  batch500 files: {sum(1 for _ in (out / 'batch500').glob('*.json'))}")
    print(f"  batch1000 files: {sum(1 for _ in (out / 'batch1000').glob('*.json'))}")


if __name__ == "__main__":
    main()
