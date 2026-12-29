#!/usr/bin/env python3
"""Differential correctness suite: blood-grep vs GNU grep."""
from __future__ import annotations

import csv
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLOOD = ROOT / "blood-grep"
OUT_CSV = ROOT / "bench" / "correctness.csv"

ENV = os.environ.copy()
ENV["LC_ALL"] = "C"
ENV["LANG"] = "C"


def run(cmd, stdin: bytes | None = None, timeout: float = 8.0):
    try:
        p = subprocess.run(
            cmd,
            input=stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            env=ENV,
        )
        return p.returncode, p.stdout, p.stderr, False
    except subprocess.TimeoutExpired:
        return 124, b"", b"timeout", True


def write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def cases(tmpdir: Path):
    rng = random.Random(20261229)
    files = {}

    def add(name: str, data: bytes):
        p = tmpdir / name
        write(p, data)
        files[name] = p
        return str(p)

    a = add("a.txt", b"alpha\nbeta\nAlpha\nfoo bar\nfoo\nxyzzy\n")
    b = add("b.txt", b"zzz\nnothing\n")
    empty = add("empty.txt", b"")
    nonew = add("nonew.txt", b"no newline here")
    crlf = add("crlf.txt", b"alpha\r\nbeta\r\nfoo\r\n")
    utf = add("utf8.txt", "café\nnaïve\n東京\nalpha\n".encode())
    long = add("long.txt", (b"x" * 100_000) + b"NEEDLE" + (b"y" * 100_000) + b"\nshort NEEDLE\n")
    overlap = add("overlap.txt", b"aaaaaa\nababab\nana\n")
    ctx = add("ctx.txt", b"\n".join([f"L{i}".encode() + (b" HIT" if i in (3, 4, 8, 15) else b"") for i in range(1, 21)]) + b"\n")
    words = add("words.txt", b"cat scatter catalog cat.\nCat\n")
    reps = add("reps.txt", b"abcabcabc\naaa\nbbb\n")
    binaryish = add("textnul_avoid.txt", b"hello\nworld\n")
    many = []
    for i in range(40):
        many.append(add(f"m{i:02d}.txt", f"file{i} alpha\nline\n".encode() if i % 3 == 0 else f"file{i}\n".encode()))

    # chunk boundary: > 1 MiB with matches around 1MiB and a line spanning the boundary
    chunk = 1_048_576
    blob = bytearray(b"a" * (chunk - 10))
    blob += b"BOUNDARYMATCH\n"
    blob += b"b" * 50
    blob += b"SPAN" + b"c" * (chunk) + b"ENDSPAN\n"
    blob += b"tail NEEDLE\n"
    big = add("chunk.bin.txt", bytes(blob))

    tree = tmpdir / "tree"
    (tree / "d1" / "d2").mkdir(parents=True)
    write(tree / "top.txt", b"alpha top\n")
    write(tree / "d1" / "one.txt", b"beta\nalpha one\n")
    write(tree / "d1" / "d2" / "two.txt", b"nope\n")
    write(tree / "d1" / "plain.txt", b"no match here\n")

    suite = []

    def case(cid, category, gargs, bargs=None, stdin=None, files_for_sort=False):
        suite.append({
            "id": cid,
            "category": category,
            "gargs": gargs,
            "bargs": bargs if bargs is not None else gargs,
            "stdin": stdin,
            "sort": files_for_sort or category == "recursive",
        })

    # basic / flags
    basics = [
        (["alpha", a], "basic"),
        (["-F", "alpha", a], "basic"),
        (["-i", "alpha", a], "icase"),
        (["-v", "alpha", a], "invert"),
        (["-n", "alpha", a], "number"),
        (["-c", "a", a], "count"),
        (["-c", "nomatch", a], "count"),
        (["-l", "alpha", a, b], "files"),
        (["-l", "a", a], "files"),
        (["-l", "nomatch", a, b], "files"),
        (["-l", "-c", "alpha", a], "files"),
        (["-o", "a.", a], "only"),  # BRE: a. is a + any? in BRE . is special. a. matches al, etc.
        (["-o", "-E", "a.", a], "only"),
        (["-w", "foo", a], "word"),
        (["-w", "foo", words], "word"),
        (["-n", "-w", "cat", words], "word"),
        (["-q", "alpha", a], "quiet"),
        (["-q", "nomatch", a], "quiet"),
        (["-H", "alpha", a], "filename"),
        (["-h", "alpha", a, b], "filename"),
        (["-nH", "beta", a, b], "filename"),
        (["-e", "alpha", "-e", "beta", a], "multi-pattern"),
        (["-F", "-e", "foo", "-e", "xyzzy", a], "multi-pattern"),
        (["-m", "1", "a", a], "max"),
        (["-m", "2", "-n", "a", a], "max"),
        (["-A", "1", "HIT", ctx], "context"),
        (["-B", "1", "HIT", ctx], "context"),
        (["-C", "1", "HIT", ctx], "context"),
        (["-C", "2", "-n", "HIT", ctx], "context"),
        (["-A", "2", "-B", "1", "HIT", ctx], "context"),
        (["-v", "-c", "alpha", a], "invert"),
        (["-i", "-n", "ALPHA", a], "icase"),
        (["-i", "-w", "CAT", words], "icase"),
        (["-i", "-o", "alpha", a], "icase"),
        (["-F", "-i", "ALPHA", a], "icase"),
        (["alpha", nonew], "nonewline"),
        (["here", nonew], "nonewline"),
        (["alpha", empty], "empty"),
        (["-c", "x", empty], "empty"),
        (["alpha", crlf], "crlf"),
        (["-n", "beta", crlf], "crlf"),
        (["café", utf], "utf8"),
        (["東京", utf], "utf8"),
        (["NEEDLE", long], "longline"),
        (["-n", "NEEDLE", long], "longline"),
        (["-o", "NEEDLE", long], "longline"),
        (["aaa", overlap], "overlap"),
        (["-o", "aa", overlap], "overlap"),
        (["-o", "-E", "a+", overlap], "overlap"),
        (["abc", reps], "repeat"),
        (["-o", "abc", reps], "repeat"),
        (["BOUNDARYMATCH", big], "chunk"),
        (["NEEDLE", big], "chunk"),
        (["SPAN", big], "chunk"),
        (["ENDSPAN", big], "chunk"),
        (["-n", "BOUNDARYMATCH", big], "chunk"),
        (["-r", "alpha", str(tree)], "recursive"),
        (["-r", "-n", "alpha", str(tree)], "recursive"),
        (["-r", "-l", "alpha", str(tree)], "recursive"),
        (["-r", "-c", "alpha", str(tree)], "recursive"),
        (["-r", "-C", "1", "alpha", str(tree)], "recursive"),
        (["-C", "1", "HIT", ctx, a], "context"),
        (["-A", "1", "alpha", a, b], "context"),
        (["alpha", a, b, nonew], "multi"),
        (["-c", "a", a, b], "multi"),
        (["-n", "alpha", a, b], "multi"),
    ]
    for i, (args, cat) in enumerate(basics):
        # GNU grep -o a. without -E is BRE and . is special; blood-grep default BRE too
        case(f"basic-{i:03d}", cat, args)

    # regex ERE battery
    ere_pats = [
        "alpha", "a.pha", "^alpha", "foo$", "al+pha", "al?pha", "al*pha",
        "[a-c]+", "[^a]", "foo|xyzzy", "(foo|bar)", "(ab)+", "a{2,3}",
        "\\w+", "[0-9]+", "[[:space:]]", "\\bfoo\\b", "\\bcat\\b", "^$",
        "x*", "a|ab", "colou?r", "[A-Za-z]+", "[0-9]{1,3}",
        "foo.*bar", "^foo bar$", "(a|b)*c", "[[:digit:]]+",
        "a.c", ".*NEEDLE.*", "Alpha|alpha",
    ]
    ere_files = [a, words, overlap, reps, utf, ctx]
    n = 0
    for pat in ere_pats:
        for f in ere_files:
            case(f"ere-{n:03d}", "regex", ["-E", pat, f])
            n += 1
            if n % 3 == 0:
                case(f"ere-n-{n:03d}", "regex", ["-E", "-n", pat, f])
            if n % 5 == 0:
                case(f"ere-o-{n:03d}", "regex", ["-E", "-o", pat, f])
            if n % 7 == 0:
                case(f"ere-i-{n:03d}", "regex", ["-E", "-i", pat, f])

    # BRE battery
    bre_pats = ["alpha", "a.pha", "^foo", "foo$", "al*pha", "ab\\+c", "foo\\|bar", "[abc]", "\\w\\w*"]
    for i, pat in enumerate(bre_pats):
        case(f"bre-{i:03d}", "bre", [pat, a])
        case(f"bre-w-{i:03d}", "bre", [pat, words])

    # stdin cases
    stdin_payloads = [
        b"aa\nbb\ncc\n",
        b"no newline",
        b"",
        b"alpha\r\nbeta\r\n",
        "café\n".encode(),
        b"x" * 5000 + b"\nNEEDLE\n",
    ]
    for i, payload in enumerate(stdin_payloads):
        case(f"stdin-{i:03d}", "stdin", ["a"], stdin=payload)
        case(f"stdin-n-{i:03d}", "stdin", ["-n", "NEEDLE"], stdin=payload)
        case(f"stdin-c-{i:03d}", "stdin", ["-c", "a"], stdin=payload)
        case(f"stdin-v-{i:03d}", "stdin", ["-v", "a"], stdin=payload)

    # generated random line files
    for i in range(40):
        lines = []
        for _ in range(rng.randint(0, 30)):
            k = rng.randint(0, 20)
            alphabet = b"abcXYZ012 _-"
            lines.append(bytes(rng.choice(alphabet) for _ in range(k)))
        data = b"\n".join(lines) + (b"\n" if rng.random() < 0.8 else b"")
        p = add(f"rnd{i:02d}.txt", data)
        pat = rng.choice(["a", "ab", "X", "[ab]+", "\\w+", "^a", "c$"])
        flags = rng.choice([[], ["-n"], ["-c"], ["-i"], ["-v"], ["-o"], ["-E"]])
        args = flags + [pat, p]
        # if -E not present and pat has +, use -E for both to stay defined; GNU BRE treats + as literal
        case(f"rnd-{i:03d}", "random", args)

    # many files
    case("many-l", "multi", ["-l", "alpha"] + many, files_for_sort=True)
    case("many-l-repeat", "multi", ["-l", "line"] + many, files_for_sort=True)
    case("many-c", "multi", ["-c", "alpha"] + many, files_for_sort=True)
    case("many-n", "multi", ["-n", "alpha"] + many)

    # invert + context
    case("inv-ctx", "context", ["-v", "-C", "1", "HIT", ctx])
    case("only-n", "only", ["-n", "-o", "-E", "L[0-9]+", ctx])

    # missing file
    case("missing", "error", ["alpha", str(tmpdir / "does-not-exist")])

    # directory without -r
    case("isdir", "error", ["alpha", str(tree)])

    return suite


def normalize(out: bytes, sort: bool) -> bytes:
    if not sort:
        return out
    lines = out.splitlines()
    lines.sort()
    return b"\n".join(lines) + (b"\n" if out.endswith(b"\n") and lines else b"")


def main():
    if not BLOOD.exists():
        print("blood-grep binary missing", file=sys.stderr)
        return 2
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="blood-grep-diff-"))
    rows = []
    passed = failed = 0
    hangs = crashes = 0
    try:
        suite = cases(tmp)
        for c in suite:
            gcmd = ["grep", "--binary-files=text", *c["gargs"]]
            bcmd = [str(BLOOD), *c["bargs"]]
            gc, go, ge, gt = run(gcmd, c["stdin"])
            bc, bo, be, bt = run(bcmd, c["stdin"])
            if gt or bt:
                hangs += 1
            if bc < 0 or gc < 0:
                crashes += 1
            gnorm = normalize(go, c["sort"])
            bnorm = normalize(bo, c["sort"])
            # compare exit + stdout; ignore stderr text differences except exit 2
            ok = (gc == bc) and (gnorm == bnorm) and not gt and not bt and bc >= 0
            if ok:
                passed += 1
                status = "pass"
            else:
                failed += 1
                status = "fail"
            rows.append({
                "id": c["id"],
                "category": c["category"],
                "status": status,
                "grep_exit": gc,
                "blood_exit": bc,
                "grep_bytes": len(go),
                "blood_bytes": len(bo),
                "timeout": int(gt or bt),
            })
            if not ok:
                print(f"FAIL {c['id']} cat={c['category']} gexit={gc} bexit={bc}")
                print("  gargs", c["gargs"])
                print("  bargs", c["bargs"])
                if gnorm != bnorm:
                    print("  grep stdout:", go[:400])
                    print("  blood stdout:", bo[:400])
                if ge or be:
                    print("  grep stderr:", ge[:200])
                    print("  blood stderr:", be[:200])
        # robustness
        robust = robustness(tmp)
        for r in robust:
            rows.append(r)
            if r["status"] == "pass":
                passed += 1
            else:
                failed += 1
                print("FAIL", r["id"], r)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"correctness {passed} passed, {failed} failed, hangs={hangs}, crashes={crashes}, total={passed+failed}")
    return 0 if failed == 0 else 1


def robustness(tmp: Path):
    rows = []
    sample = tmp / "rob.txt"
    sample.write_bytes(b"aaaaaaaaaaaaaaaaaaaa\nhello world\n")
    patterns = [
        ("mal-paren", "("),
        ("mal-class", "[abc"),
        ("mal-brace", "-E a{2"),
        ("mal-escape", "\\"),
        ("mal-quant", "-E *"),
        ("huge-repeat", "-E a{5000}"),
        ("path-star", "-E (a*)*b"),
        ("path-nest", "-E (a+)+b"),
        ("long-pat", "a" * 10000),
        ("alt-many", "-E " + "|".join(["zz"] * 50)),
    ]
    for cid, spec in patterns:
        args = spec.split(" ") if not spec.startswith("a" * 20) else [spec]
        if cid == "long-pat":
            args = [spec]
        if cid == "mal-brace":
            args = ["-E", "a{2"]
        if cid == "huge-repeat":
            args = ["-E", "a{5000}"]
        if cid == "path-star":
            args = ["-E", "(a*)*b"]
        if cid == "path-nest":
            args = ["-E", "(a+)+b"]
        if cid == "alt-many":
            args = ["-E", "|".join(["zz"] * 50)]
        gcmd = ["grep", *args, str(sample)]
        bcmd = [str(BLOOD), *args, str(sample)]
        gc, go, ge, gt = run(gcmd, timeout=5)
        bc, bo, be, bt = run(bcmd, timeout=5)
        # must not hang or crash; exit 0/1/2 only
        ok = (not bt) and bc in (0, 1, 2) and bc >= 0
        # malformed should be exit 2 for both when GNU rejects
        if cid.startswith("mal-") and gc == 2:
            ok = ok and bc == 2
        rows.append({
            "id": cid,
            "category": "robustness",
            "status": "pass" if ok else "fail",
            "grep_exit": gc,
            "blood_exit": bc,
            "grep_bytes": len(go),
            "blood_bytes": len(bo),
            "timeout": int(bt),
        })
    return rows


if __name__ == "__main__":
    sys.exit(main())
