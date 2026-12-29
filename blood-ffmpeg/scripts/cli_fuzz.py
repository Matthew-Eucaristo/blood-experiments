#!/usr/bin/env python3
"""Feed truncated and random files to the CLIs. A signal death is a failure."""
from __future__ import annotations

import os
import pathlib
import random
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
BFFMPEG = ROOT / "bin" / "bffmpeg"
BFFPROBE = ROOT / "bin" / "bffprobe"
TD = ROOT / "testdata"


def crashed(rc: int) -> bool:
    return rc < 0 or rc >= 128


def run(cmd: list[str]) -> int:
    p = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return p.returncode


def main() -> None:
    rng = random.Random(0xB100D)
    seeds = []
    for name in ("smoke.wav", "smoke.flac", "smoke.png", "smoke.y4m", "smoke.mp4", "smoke.ogg"):
        path = TD / name
        if path.exists():
            seeds.append(path.read_bytes())
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        cases = 0
        for i in range(200):
            blob: bytes
            if seeds and i % 2 == 0:
                src = seeds[i % len(seeds)]
                cut = rng.randrange(0, len(src) + 1)
                blob = bytearray(src[:cut])
                if blob and rng.random() < 0.5:
                    blob[rng.randrange(len(blob))] ^= rng.randrange(1, 256)
                blob = bytes(blob)
            else:
                blob = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 256)))
            inp = t / f"in{i}.bin"
            out = t / f"out{i}.bin"
            inp.write_bytes(blob)
            rc = run([str(BFFPROBE), str(inp)])
            if crashed(rc):
                print(f"bffprobe crashed rc={rc} case={i}", file=sys.stderr)
                sys.exit(1)
            rc = run([str(BFFMPEG), "-i", str(inp), str(out)])
            if crashed(rc):
                print(f"bffmpeg crashed rc={rc} case={i}", file=sys.stderr)
                sys.exit(1)
            cases += 1
    print(f"cli fuzz survived {cases} cases")


if __name__ == "__main__":
    main()
