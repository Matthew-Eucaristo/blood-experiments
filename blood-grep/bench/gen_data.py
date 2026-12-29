#!/usr/bin/env python3
"""Deterministic benchmark corpora with mostly selective matches."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

# Ordinary line: no benchmark needle.
PLAIN = b"static int handle_request(struct ctx *c, int flags) { return flags; }\n"
# Dense-output token, present on every plain line's sibling dense line.
DENSE = b"common_payload handle_request flags=1 status=ok\n"


def line_for(n: int) -> bytes:
    # Residues are disjoint so a rarer token is not swallowed by a denser modulus.
    if n % 10000 == 0:
        return b"trace rare_token_ZX9 seen once in a long stretch of input\n"
    if n % 400 == 1:
        return b"config Needle_Beta loaded from the fallback table\n"
    if n % 250 == 2:
        return b"module widget initialized after probe\n"
    if n % 250 == 3:
        return b"module widgetry skipped because the name is longer\n"
    if n % 300 == 4:
        return b"worker err_404 retrying the upstream call\n"
    if n % 500 == 5:
        return b"note TODO: retry the bounded queue drain\n"
    if n % 700 == 6:
        return b"event alpha_hit recorded by the sampler\n"
    if n % 700 == 7:
        return b"event beta_hit recorded by the sampler\n"
    if n % 200 == 8:
        return b"lookup needle_alpha hit the secondary index\n"
    if n % 17 == 0:
        return DENSE
    return PLAIN


def write_lines(path: Path, nbytes: int):
    path.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    n = 0
    with path.open("wb") as f:
        while written < nbytes:
            n += 1
            chunk = line_for(n)
            remain = nbytes - written
            if len(chunk) > remain:
                f.write(chunk[:remain])
                written = nbytes
                break
            f.write(chunk)
            written += len(chunk)
    # Tiny files never reach the rare residue; keep one rare hit for those tiers.
    rare = b"trace rare_token_ZX9 seen once in a long stretch of input\n"
    data = path.read_bytes()
    if nbytes >= len(rare) and b"rare_token_ZX9" not in data:
        # Replace the last complete line so the rare hit exists without dropping the rest.
        body = data if data.endswith(b"\n") else data + b"\n"
        cut = body.rstrip(b"\n").rfind(b"\n")
        if cut < 0:
            body = rare
        else:
            body = body[: cut + 1] + rare
        path.write_bytes(body)


def write_tree(root: Path, nfiles: int, lines_per: int = 40):
    if root.exists():
        for p in sorted(root.rglob("*"), reverse=True):
            if p.is_file():
                p.unlink()
            elif p.is_dir():
                p.rmdir()
    root.mkdir(parents=True, exist_ok=True)
    for i in range(nfiles):
        d = root / f"d{i // 100:03d}"
        d.mkdir(exist_ok=True)
        p = d / f"f{i:05d}.txt"
        with p.open("wb") as f:
            for j in range(lines_per):
                n = i * lines_per + j + 1
                f.write(line_for(n))


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "empty.txt").write_bytes(b"")
    write_lines(DATA / "light.txt", 32 * 1024)
    write_lines(DATA / "medium.txt", 25 * 1024 * 1024)
    heavy = int(os.environ.get("BLOOD_GREP_HEAVY_BYTES", str(768 * 1024 * 1024)))
    write_lines(DATA / "heavy.txt", heavy)
    sizes = [1024, 16 * 1024, 256 * 1024, 4 * 1024 * 1024, 32 * 1024 * 1024, 256 * 1024 * 1024, heavy]
    for sz in sizes:
        write_lines(DATA / f"scale_{sz}.txt", sz)
    write_tree(DATA / "tree", 3000)
    small = DATA / "batch.txt"
    # One selective hit. A 40-line fixture that matches every line would only
    # measure process start plus dense output.
    lines = []
    for i in range(40):
        if i == 17:
            lines.append(b"hit rare_token_ZX9 in the batch fixture\n")
        else:
            lines.append(b"plain batch line without a search hit\n")
    small.write_bytes(b"".join(lines))
    print("generated", DATA)


if __name__ == "__main__":
    main()
