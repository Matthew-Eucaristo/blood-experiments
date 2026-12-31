#!/usr/bin/env python3
"""Deterministic CSV generator. Data is not committed; rerun with the same seeds."""
from __future__ import annotations

import argparse
import csv
import os
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

REGIONS_LOW = ["E", "W", "N", "S", "C", "NE", "NW", "SE", "SW", "MX"]
CITIES = ["austin", "berlin", "cairo", "dakar", "oslo", "kyoto", "lima", "rome"]


def write_numeric(path: Path, n: int, seed: int) -> None:
    rng = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "qty", "amt", "region", "ghi", "flag"])
        for i in range(n):
            qty = rng.randint(0, 99)
            amt = rng.randint(-10000, 10000) / 100.0
            region = REGIONS_LOW[rng.randrange(len(REGIONS_LOW))]
            # GROUP BY high: ≥100k distinct keys at 1M rows, more at 10M.
            card = max(100_000, n // 10)
            ghi = i % card
            flag = 1 if rng.random() < 0.3 else 0
            w.writerow([i, qty, f"{amt:.2f}", region, ghi, flag])


def write_string(path: Path, n: int, seed: int) -> None:
    rng = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "name", "city", "comment"])
        for i in range(n):
            name = f"user{rng.randint(0, 5000)}"
            city = CITIES[rng.randrange(len(CITIES))]
            comment = rng.choice(["ok", "pending", "done", "n/a", "日本語", "café"])
            w.writerow([i, name, city, comment])


def write_quoted(path: Path, n: int, seed: int) -> None:
    rng = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
        w.writerow(["id", "note", "qty"])
        for i in range(n):
            kind = rng.randrange(5)
            if kind == 0:
                note = f"hello, {i}"
            elif kind == 1:
                note = f'say "hi" {i}'
            elif kind == 2:
                note = f"line\n{i}"
            elif kind == 3:
                note = ""
            else:
                note = f"plain{i % 50}"
            w.writerow([i, note, rng.randint(0, 99)])


def write_join(left: Path, right: Path, nleft: int, nright: int, seed: int) -> None:
    rng = random.Random(seed)
    left.parent.mkdir(parents=True, exist_ok=True)
    with left.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "qty"])
        for i in range(nleft):
            w.writerow([i % nright if nright else i, rng.randint(0, 99)])
    with right.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "extra"])
        for i in range(nright):
            w.writerow([i, i * 3])


def write_batch(dir_path: Path, nfiles: int, nrows: int, seed: int) -> None:
    rng = random.Random(seed)
    dir_path.mkdir(parents=True, exist_ok=True)
    for i in range(nfiles):
        p = dir_path / f"{i:04d}.csv"
        with p.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["id", "qty"])
            for j in range(nrows):
                w.writerow([j, rng.randint(0, 99)])


def size_of(path: Path) -> int:
    if path.is_dir():
        return sum(p.stat().st_size for p in path.glob("*.csv"))
    return path.stat().st_size


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--heavy-50m", action="store_true", help="also write numeric_50m.csv")
    args = ap.parse_args()
    DATA.mkdir(parents=True, exist_ok=True)
    jobs = [
        ("numeric_1k.csv", lambda: write_numeric(DATA / "numeric_1k.csv", 1_000, 1)),
        ("numeric_10k.csv", lambda: write_numeric(DATA / "numeric_10k.csv", 10_000, 2)),
        ("numeric_100k.csv", lambda: write_numeric(DATA / "numeric_100k.csv", 100_000, 3)),
        ("numeric_1m.csv", lambda: write_numeric(DATA / "numeric_1m.csv", 1_000_000, 4)),
        ("numeric_10m.csv", lambda: write_numeric(DATA / "numeric_10m.csv", 10_000_000, 5)),
        ("string_100k.csv", lambda: write_string(DATA / "string_100k.csv", 100_000, 6)),
        ("string_1m.csv", lambda: write_string(DATA / "string_1m.csv", 1_000_000, 7)),
        ("quoted_100k.csv", lambda: write_quoted(DATA / "quoted_100k.csv", 100_000, 8)),
        ("quoted_1m.csv", lambda: write_quoted(DATA / "quoted_1m.csv", 1_000_000, 9)),
        ("join_left_100k.csv", lambda: write_join(DATA / "join_left_100k.csv", DATA / "join_right_10k.csv", 100_000, 10_000, 10)),
        ("join_left_1m.csv", lambda: write_join(DATA / "join_left_1m.csv", DATA / "join_right_100k.csv", 1_000_000, 100_000, 11)),
        ("batch", lambda: write_batch(DATA / "batch", 500, 200, 12)),
    ]
    if args.heavy_50m:
        jobs.append(("numeric_50m.csv", lambda: write_numeric(DATA / "numeric_50m.csv", 50_000_000, 13)))
    for name, fn in jobs:
        dest = DATA / name
        if dest.exists() or (name.startswith("join_left") and dest.exists()):
            print(f"exists {name} {size_of(dest)} bytes")
            continue
        print(f"writing {name} ...", flush=True)
        fn()
        print(f"  {size_of(dest)} bytes")
    print("done")


if __name__ == "__main__":
    main()
