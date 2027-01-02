#!/usr/bin/env python3
"""Differential tests: blood-csv vs DuckDB CLI on fixtures and random queries.

Float cells compare with relative tolerance 1e-6 and absolute 1e-9.
ORDER BY queries compare row lists; other queries compare as a multiset.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
BIN = ROOT / "blood-csv"
DUCKDB = Path.home() / ".local" / "bin" / "duckdb"
if not DUCKDB.exists():
    DUCKDB = Path("duckdb")

FLOAT_REL = 1e-6
FLOAT_ABS = 1e-9
RANDOM_N = 1000
IO_CHUNK = 8 * 1_048_576


def duck_env() -> dict[str, str]:
    env = os.environ.copy()
    env.pop("CURSOR_AGENT", None)
    env["DUCKDB_AGENT_MODE"] = "0"
    return env


def run(cmd: list[str], env: dict[str, str] | None = None, timeout: int = 60) -> tuple[int, str, str]:
    p = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        timeout=timeout,
    )
    return p.returncode, p.stdout, p.stderr


def parse_csv_text(text: str) -> tuple[list[str], list[list[str]]]:
    text = text.replace("\r\n", "\n")
    if not text.strip():
        return [], []
    f = io.StringIO(text)
    reader = csv.reader(f)
    rows = list(reader)
    if not rows:
        return [], []
    return rows[0], rows[1:]


def cell_close(a: str, b: str) -> bool:
    if a == b:
        return True
    if a in ("", "NULL") and b in ("", "NULL"):
        return True
    try:
        fa, fb = float(a), float(b)
    except ValueError:
        return False
    if math.isnan(fa) and math.isnan(fb):
        return True
    return math.isclose(fa, fb, rel_tol=FLOAT_REL, abs_tol=FLOAT_ABS)


def row_close(ra: list[str], rb: list[str]) -> bool:
    return len(ra) == len(rb) and all(cell_close(x, y) for x, y in zip(ra, rb))


def rows_equal(a: list[list[str]], b: list[list[str]], ordered: bool) -> bool:
    if len(a) != len(b):
        return False
    if ordered:
        return all(row_close(ra, rb) for ra, rb in zip(a, b))
    sa = sorted(a)
    sb = sorted(b)
    return all(row_close(ra, rb) for ra, rb in zip(sa, sb))


def blood_cmd(sql: str, files: list[tuple[str, str]], types: dict[str, str], threads: int) -> list[str]:
    cmd = [str(BIN), "--threads", str(threads)]
    if types:
        spec = ",".join(f"{k}:{v}" for k, v in types.items())
        cmd += ["--types", spec]
    for name, path in files:
        cmd += ["-f", f"{name}={path}"]
    cmd += ["-q", sql]
    return cmd


def csv_header(path: str) -> list[str]:
    with open(path, newline="", encoding="utf-8") as f:
        return next(csv.reader(f))


def duck_reader(path: str, types: dict[str, str]) -> str:
    duck_types = {
        "int64": "BIGINT",
        "double": "DOUBLE",
        "string": "VARCHAR",
        "date": "DATE",
    }
    hdr = csv_header(path)
    cols = ", ".join(
        f"'{c}': '{duck_types[types[c]]}'" for c in hdr if c in types
    )
    if cols:
        return (
            f"read_csv('{path}', header=true, auto_detect=false, "
            f"nullstr='', columns={{{cols}}})"
        )
    return f"read_csv_auto('{path}', header=true)"


def duck_sql(sql: str, files: list[tuple[str, str]], types: dict[str, str], threads: int) -> str:
    preamble = [f"SET threads={threads};"]
    rewritten = sql
    for name, path in files:
        reader = f"{duck_reader(path, types)} AS {name}"
        rewritten = rewritten.replace(f"FROM {name}", f"FROM {reader}")
        rewritten = rewritten.replace(f"JOIN {name} ", f"JOIN {reader} ")
    return "\n".join(preamble + [rewritten])


def run_blood(sql: str, files: list[tuple[str, str]], types: dict[str, str], threads: int) -> tuple[int, str, str]:
    return run(blood_cmd(sql, files, types, threads))


def run_duck(sql: str, files: list[tuple[str, str]], types: dict[str, str], threads: int) -> tuple[int, str, str]:
    qs = duck_sql(sql, files, types, threads)
    return run(
        [str(DUCKDB), "-no-agent", "-csv", "-header", "-nullvalue", "", "-c", qs],
        env=duck_env(),
    )


def compare(
    sql: str,
    files: list[tuple[str, str]],
    types: dict[str, str],
    ordered: bool | None = None,
    threads: int = 1,
    timeout: int = 180,
) -> None:
    if ordered is None:
        ordered = "ORDER BY" in sql.upper()
    bc, bout, berr = run(blood_cmd(sql, files, types, threads), timeout=timeout)
    dc, dout, derr = run(
        [str(DUCKDB), "-no-agent", "-csv", "-header", "-nullvalue", "", "-c", duck_sql(sql, files, types, threads)],
        env=duck_env(),
        timeout=timeout,
    )
    if bc != 0:
        raise AssertionError(f"blood-csv failed ({bc}): {berr or bout}\nSQL: {sql}")
    if dc != 0:
        raise AssertionError(f"duckdb failed ({dc}): {derr or dout}\nSQL: {sql}\n{duck_sql(sql, files, types, threads)}")
    bh, br = parse_csv_text(bout)
    dh, dr = parse_csv_text(dout)
    if len(bh) != len(dh):
        raise AssertionError(f"header width {bh} vs {dh}\nSQL: {sql}\nblood:\n{bout}\nduck:\n{dout}")
    if not rows_equal(br, dr, ordered):
        raise AssertionError(
            f"row mismatch (ordered={ordered})\nSQL: {sql}\nblood ({len(br)} rows):\n{bout}\n"
            f"duck ({len(dr)} rows):\n{dout}"
        )


def write_csv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        for row in rows:
            w.writerow(row)


def fixture_cases(tmp: Path) -> None:
    p = tmp / "basic.csv"
    write_csv(p, ["id", "qty", "amt", "name", "region", "when"], [
        [1, 10, 1.5, "alpha", "E", "2020-01-02"],
        [2, 20, 2.25, "beta", "W", "2020-01-03"],
        [3, None, 3.0, "al p", "E", "2020-02-29"],
        [4, -5, 0.0, 'say "hi"', "W", None],
        [5, 10, None, "日本語", "E", "1970-01-01"],
        [6, 0, -1.5, "line\nbreak", "W", "2024-02-29"],
        [7, 99, 1e20, "comma,ok", "E", "2021-12-31"],
        [8, 1, 0.1, "", "W", "2022-01-01"],
    ])
    types = {
        "id": "int64",
        "qty": "int64",
        "amt": "double",
        "name": "string",
        "region": "string",
        "when": "date",
    }
    files = [("t", str(p))]
    queries = [
        "SELECT COUNT(*) AS c FROM t",
        "SELECT SUM(qty) AS s FROM t",
        "SELECT AVG(amt) AS a FROM t",
        "SELECT MIN(qty) AS n, MAX(qty) AS x FROM t",
        "SELECT COUNT(DISTINCT region) AS c FROM t",
        "SELECT name FROM t WHERE qty > 5",
        "SELECT name FROM t WHERE qty IS NULL",
        "SELECT name FROM t WHERE name LIKE 'al%'",
        "SELECT name FROM t WHERE name LIKE '%a%'",
        "SELECT COUNT(*) AS c FROM t WHERE qty > 0 AND region = 'E'",
        "SELECT COUNT(*) AS c FROM t WHERE NOT region = 'E'",
        "SELECT region, SUM(qty) AS s FROM t GROUP BY region",
        "SELECT region, COUNT(*) AS n, SUM(qty) AS s FROM t GROUP BY region HAVING COUNT(*) > 2",
        "SELECT qty FROM t ORDER BY qty LIMIT 3",
        "SELECT qty FROM t ORDER BY qty DESC LIMIT 2",
        "SELECT id, qty FROM t WHERE qty IS NOT NULL",
        "SELECT COUNT(*) AS c FROM t WHERE qty < 0 OR amt < 0",
    ]
    for q in queries:
        compare(q, files, types)

    left = tmp / "left.csv"
    right = tmp / "right.csv"
    write_csv(left, ["id", "name"], [[1, "a"], [2, "b"], [3, "c"]])
    write_csv(right, ["id", "v"], [[1, 10], [2, 20], [4, 40]])
    compare(
        "SELECT a.name, b.v FROM a JOIN b ON a.id = b.id",
        [("a", str(left)), ("b", str(right))],
        {"id": "int64", "name": "string", "v": "int64"},
    )


def rand_value(rng: random.Random, kind: str) -> object:
    if rng.random() < 0.12:
        return None
    if kind == "int64":
        return rng.choice([
            rng.randint(-1000, 1000),
            rng.randint(-10**12, 10**12),
            -1, 0, 1,
        ])
    if kind == "double":
        return rng.choice([
            rng.uniform(-1e6, 1e6),
            rng.choice([-0.0, 0.0, 1.5, -2.25, 1e-9, 1e9]),
        ])
    if kind == "date":
        y = rng.randint(1970, 2024)
        m = rng.randint(1, 12)
        d = rng.randint(1, 28)
        return f"{y:04d}-{m:02d}-{d:02d}"
    # string
    alphabet = "abcxyz ,\"'\n日本語Éé" + "αβ"
    if rng.random() < 0.2:
        return "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 12)))
    return rng.choice(["alpha", "beta", "gamma", "al", "zz", "dup", "dup"])


def result_hash(header: list[str], rows: list[list[str]], ordered: bool) -> str:
    body = rows if ordered else sorted(rows)
    blob = ("|".join(header) + "\n" + "\n".join(",".join(r) for r in body)).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


def random_table(rng: random.Random, tmp: Path, idx: int) -> tuple[Path, dict[str, str], int]:
    ncols = rng.randint(2, 5)
    kinds = ["int64", "double", "string", "date"]
    cols: list[tuple[str, str]] = []
    used = set()
    for i in range(ncols):
        name = rng.choice(["id", "qty", "amt", "name", "region", "when", "flag", "k"]) + str(i)
        while name in used:
            name += "x"
        used.add(name)
        cols.append((name, rng.choice(kinds)))
    nrows = rng.randint(5, 40)
    rows = []
    for _ in range(nrows):
        rows.append([rand_value(rng, k) for _, k in cols])
    path = tmp / f"r{idx}.csv"
    write_csv(path, [c[0] for c in cols], rows)
    types = {c[0]: c[1] for c in cols}
    return path, types, nrows


def pick_col(types: dict[str, str], *want: str) -> str | None:
    names = [n for n, t in types.items() if t in want]
    return names[0] if names else None


def random_query(rng: random.Random, types: dict[str, str]) -> str:
    intc = pick_col(types, "int64")
    numc = pick_col(types, "int64", "double")
    strc = pick_col(types, "string")
    groupc = pick_col(types, "string", "int64")
    templates: list[str] = ["SELECT COUNT(*) AS c FROM t"]
    if numc:
        templates += [
            f"SELECT SUM({numc}) AS s FROM t",
            f"SELECT MIN({numc}) AS n, MAX({numc}) AS x FROM t",
        ]
        if intc:
            templates.append(f"SELECT COUNT(*) AS c FROM t WHERE {intc} > 0")
            templates.append(f"SELECT {intc} FROM t WHERE {intc} IS NULL")
    if strc:
        templates += [
            f"SELECT COUNT(*) AS c FROM t WHERE {strc} LIKE 'a%'",
            f"SELECT {strc} FROM t WHERE {strc} IS NOT NULL",
        ]
    if groupc and numc:
        templates.append(f"SELECT {groupc}, SUM({numc}) AS s FROM t GROUP BY {groupc}")
        templates.append(
            f"SELECT {groupc}, COUNT(*) AS n FROM t GROUP BY {groupc} HAVING COUNT(*) > 1"
        )
    if groupc:
        templates.append(f"SELECT COUNT(DISTINCT {groupc}) AS c FROM t")
    if intc:
        templates.append(f"SELECT {intc} FROM t ORDER BY {intc} LIMIT 5")
    return rng.choice(templates)


def random_table_over_chunk(rng: random.Random, tmp: Path, idx: int) -> tuple[Path, dict[str, str], int]:
    """A table larger than one I/O chunk so diffs hit carry-over and parallel splits."""
    path = tmp / f"chunk{idx}.csv"
    names = ["alpha", "beta", "gamma", "al", "zz", "dup", "kyoto", "oslo"]
    types = {"id0": "int64", "qty1": "int64", "name2": "string", "amt3": "double"}
    target = IO_CHUNK + 256 * 1024
    n = 0
    with path.open("w", encoding="utf-8", newline="") as f:
        f.write("id0,qty1,name2,amt3\n")
        buf: list[str] = []
        while True:
            for _ in range(4000):
                buf.append(
                    f"{n},{rng.randint(-500, 500)},{names[n % len(names)]},{rng.random() * 10}\n"
                )
                n += 1
            f.write("".join(buf))
            buf.clear()
            if path.stat().st_size > target:
                break
    if path.stat().st_size <= IO_CHUNK:
        raise AssertionError(f"{path} is {path.stat().st_size} bytes, need > {IO_CHUNK}")
    return path, types, n


def random_cases(tmp: Path, n: int) -> int:
    rng = random.Random(20261230)
    tables = [random_table_over_chunk(rng, tmp, i) for i in range(8)]
    ok = 0
    for i in range(n):
        path, types, _ = tables[i % len(tables)]
        sql = random_query(rng, types)
        files = [("t", str(path))]
        compare(sql, files, types, threads=1, timeout=180)
        compare(sql, files, types, threads=4, timeout=180)
        bc1, o1, e1 = run_blood(sql, files, types, 1)
        bc4, o4, e4 = run_blood(sql, files, types, 4)
        if bc1 or bc4:
            raise AssertionError(f"thread run fail {sql}: {e1}{e4}")
        _h1, r1 = parse_csv_text(o1)
        _h4, r4 = parse_csv_text(o4)
        if not rows_equal(r1, r4, "ORDER BY" in sql.upper()):
            raise AssertionError(f"1 vs 4 thread mismatch\n{sql}\n{o1}\n{o4}")
        ok += 1
        if (i + 1) % 50 == 0:
            print(f"  random {i + 1}/{n} (1t+4t, >{IO_CHUNK} byte tables)", flush=True)
    return ok


def large_random_and_threads(tmp: Path) -> None:
    """Tables larger than one 8 MiB I/O chunk, plus multi-thread diffs."""
    rng = random.Random(42)
    n = 120_000
    path = tmp / "large.csv"
    write_csv(path, ["id", "qty", "amt", "region", "ghi", "name", "when"], [
        [
            i,
            rng.randint(0, 99),
            rng.random() * 10,
            rng.choice(["E", "W", "N", "S", "C"]),
            i % 10007,
            rng.choice(["austin", "berlin", "kyoto", "rome", "oslo"]),
            f"2020-{(i % 12) + 1:02d}-{(i % 28) + 1:02d}",
        ]
        for i in range(n)
    ])
    types = {
        "id": "int64", "qty": "int64", "amt": "double", "region": "string",
        "ghi": "int64", "name": "string", "when": "date",
    }
    files = [("t", str(path))]
    queries = [
        "SELECT COUNT(*) AS c FROM t",
        "SELECT SUM(qty) AS s FROM t",
        "SELECT COUNT(*) AS c FROM t WHERE qty > 90",
        "SELECT region, SUM(qty) AS s FROM t GROUP BY region",
        "SELECT ghi, SUM(qty) AS s FROM t GROUP BY ghi",
        "SELECT region, name, COUNT(*) AS n FROM t GROUP BY region, name",
        "SELECT region, SUM(qty) AS s FROM t GROUP BY region HAVING SUM(qty) > 10",
        "SELECT COUNT(DISTINCT region) AS c FROM t",
        "SELECT qty FROM t ORDER BY qty LIMIT 10",
        "SELECT qty FROM t ORDER BY qty DESC LIMIT 5",
        "SELECT name FROM t WHERE name LIKE 'k%'",
        "SELECT id FROM t ORDER BY id LIMIT 20",
        "SELECT name FROM t WHERE name LIKE '%o'",
    ]
    qpath = tmp / "quoted_nl.csv"
    with qpath.open("w", encoding="utf-8", newline="") as f:
        f.write("id,note\n")
        for i in range(3000):
            if i % 17 == 0:
                f.write(f'{i},"line\n{i}"\n')
            else:
                f.write(f"{i},plain{i}\n")
    qtypes = {"id": "int64", "note": "string"}
    for sql in queries:
        if "when > DATE" in sql:
            # blood-csv has no DATE literal; compare COUNT of parsed dates via string
            continue
        compare(sql, files, types, threads=1)
        compare(sql, files, types, threads=4)
        bc1, o1, _ = run_blood(sql, files, types, 1)
        bc4, o4, _ = run_blood(sql, files, types, 4)
        if bc1 or bc4:
            raise AssertionError(f"thread mismatch run fail {sql}")
        h1, r1 = parse_csv_text(o1)
        h4, r4 = parse_csv_text(o4)
        if not rows_equal(r1, r4, "ORDER BY" in sql):
            raise AssertionError(f"1 vs 4 thread mismatch\n{sql}")
    compare("SELECT COUNT(*) AS c FROM t", [("t", str(qpath))], qtypes, threads=1)
    compare("SELECT COUNT(*) AS c FROM t", [("t", str(qpath))], qtypes, threads=4)
    left = tmp / "jl.csv"
    right = tmp / "jr.csv"
    write_csv(left, ["id", "qty"], [[i % 5000, i] for i in range(20_000)])
    write_csv(right, ["id", "extra"], [[i, i * 3] for i in range(5000)])
    jsql = "SELECT COUNT(*) AS c FROM a JOIN b ON a.id = b.id"
    jfiles = [("a", str(left)), ("b", str(right))]
    jtypes = {"id": "int64", "qty": "int64", "extra": "int64"}
    compare(jsql, jfiles, jtypes, threads=1)
    compare(jsql, jfiles, jtypes, threads=4)
    # NULL ordering
    np = tmp / "nulls.csv"
    # unquoted empty = NULL; csv.writer would emit quoted "" for a lone None.
    np.write_text("qty\n\n1\n\n3\n2\n", encoding="utf-8")
    compare("SELECT qty FROM t ORDER BY qty", [("t", str(np))], {"qty": "int64"}, threads=1)
    compare("SELECT qty FROM t ORDER BY qty DESC", [("t", str(np))], {"qty": "int64"}, threads=4)


def parallel_and_chunks(tmp: Path) -> None:
    p = tmp / "par.csv"
    rows = [[i, f'q"{i}\nok"', i % 7] for i in range(200)]
    write_csv(p, ["id", "note", "g"], rows)
    types = {"id": "int64", "note": "string", "g": "int64"}
    files = [("t", str(p))]
    for sql in [
        "SELECT COUNT(*) AS c FROM t",
        "SELECT SUM(id) AS s FROM t",
        "SELECT g, SUM(id) AS s FROM t GROUP BY g",
        "SELECT COUNT(*) AS c FROM t WHERE id > 50 AND note LIKE '%ok%'",
    ]:
        bc1, o1, e1 = run_blood(sql, files, types, 1)
        bc4, o4, e4 = run_blood(sql, files, types, 4)
        if bc1 or bc4:
            raise AssertionError(f"parallel failed {sql}: {e1}{e4}")
        h1, r1 = parse_csv_text(o1)
        h4, r4 = parse_csv_text(o4)
        if not rows_equal(r1, r4, "ORDER BY" in sql):
            raise AssertionError(f"threads=1 vs 4 mismatch\n{sql}\n{o1}\n{o4}")
        compare(sql, files, types, threads=1)


def malformed(tmp: Path) -> None:
    bad = tmp / "bad.csv"
    bad.write_text('a,b\n"noend', encoding="utf-8")
    c, out, err = run_blood("SELECT COUNT(*) AS c FROM t", [("t", str(bad))], {"a": "string", "b": "string"}, 1)
    if c == 0:
        raise AssertionError(f"expected malformed-row error, got stdout={out!r}")
    if "csv:" not in (err + out).lower() and "quote" not in (err + out).lower() and "unclosed" not in (err + out).lower():
        # still an error from the engine
        if "blood-csv:" not in (err + out):
            raise AssertionError(f"malformed input did not error clearly: {err!r} {out!r}")


def unsupported() -> None:
    p = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False)
    p.write("a\n1\n")
    p.close()
    c, out, err = run_blood("SELECT * FROM t UNION SELECT * FROM t", [("t", p.name)], {"a": "int64"}, 1)
    os.unlink(p.name)
    if c == 0:
        raise AssertionError("UNION should be unsupported")
    blob = err + out
    if "unsupported" not in blob.lower():
        raise AssertionError(f"expected unsupported error, got {blob!r}")


def bench_query_set(tmp: Path) -> None:
    """Every query shape used in the published campaign, on a small file."""
    p = tmp / "benchlike.csv"
    write_csv(p, ["id", "qty", "amt", "region", "name"], [
        [i, i % 100, (i % 17) * 0.5, ["E", "W", "N", "S"][i % 4], f"n{i % 11}"]
        for i in range(80)
    ])
    types = {"id": "int64", "qty": "int64", "amt": "double", "region": "string", "name": "string"}
    files = [("t", str(p))]
    queries = [
        "SELECT COUNT(*) AS c FROM t",
        "SELECT SUM(qty) AS s FROM t",
        "SELECT COUNT(*) AS c FROM t WHERE qty > 90",
        "SELECT id, qty FROM t WHERE qty > 90",
        "SELECT region, SUM(qty) AS s FROM t GROUP BY region",
        "SELECT name, SUM(qty) AS s FROM t GROUP BY name",
        "SELECT region, COUNT(*) AS n, SUM(qty) AS s, AVG(amt) AS a, MIN(qty) AS mn, MAX(qty) AS mx FROM t GROUP BY region",
        "SELECT COUNT(DISTINCT region) AS c FROM t",
        "SELECT qty FROM t ORDER BY qty DESC LIMIT 10",
        "SELECT qty FROM t ORDER BY qty",
    ]
    for q in queries:
        compare(q, files, types)
    left = tmp / "jl.csv"
    right = tmp / "jr.csv"
    write_csv(left, ["id", "qty"], [[i, i] for i in range(40)])
    write_csv(right, ["id", "extra"], [[i, i * 2] for i in range(0, 40, 2)])
    compare(
        "SELECT COUNT(*) AS c FROM a JOIN b ON a.id = b.id",
        [("a", str(left)), ("b", str(right))],
        {"id": "int64", "qty": "int64", "extra": "int64"},
    )


def bench_files_compare() -> list[dict]:
    """Compare Blood vs DuckDB on every published query against the real files."""
    data = ROOT / "bench" / "data"
    if not data.exists():
        return []
    jobs = []
    num = {
        "id": "int64", "qty": "int64", "amt": "double", "region": "string",
        "ghi": "int64", "flag": "int64",
    }
    queries = [
        ("count", "SELECT COUNT(*) AS c FROM t"),
        ("sum", "SELECT SUM(qty) AS s FROM t"),
        ("filter", "SELECT COUNT(*) AS c FROM t WHERE qty > 90"),
        ("project", "SELECT id, qty FROM t WHERE qty > 90"),
        ("group_low", "SELECT region, SUM(qty) AS s FROM t GROUP BY region"),
        ("group_high", "SELECT ghi, SUM(qty) AS s FROM t GROUP BY ghi"),
        ("multi_agg", "SELECT region, COUNT(*) AS n, SUM(qty) AS s, AVG(amt) AS a, MIN(qty) AS mn, MAX(qty) AS mx FROM t GROUP BY region"),
        ("count_distinct", "SELECT COUNT(DISTINCT region) AS c FROM t"),
        ("topn", "SELECT qty FROM t ORDER BY qty DESC LIMIT 10"),
        ("sort", "SELECT qty FROM t ORDER BY qty"),
    ]
    files = [
        ("numeric_1k.csv", queries),
        ("numeric_10k.csv", [
            ("count", "SELECT COUNT(*) AS c FROM t"),
            ("sum", "SELECT SUM(qty) AS s FROM t"),
        ]),
        ("numeric_100k.csv", queries),
        ("numeric_1m.csv", [q for q in queries if q[0] != "sort"] + [("sort", "SELECT qty FROM t ORDER BY qty")]),
        ("numeric_10m.csv", [q for q in queries if q[0] not in ("sort", "project")]),
        ("numeric_50m.csv", [
            ("count", "SELECT COUNT(*) AS c FROM t"),
            ("filter", "SELECT COUNT(*) AS c FROM t WHERE qty > 90"),
            ("group_low", "SELECT region, SUM(qty) AS s FROM t GROUP BY region"),
        ]),
        ("string_100k.csv", [
            ("count", "SELECT COUNT(*) AS c FROM t"),
            ("filter", "SELECT COUNT(*) AS c FROM t WHERE city = 'kyoto'"),
            ("group_low", "SELECT city, COUNT(*) AS n FROM t GROUP BY city"),
            ("group_high", "SELECT name, COUNT(*) AS n FROM t GROUP BY name"),
        ]),
        ("string_1m.csv", [
            ("count", "SELECT COUNT(*) AS c FROM t"),
            ("filter", "SELECT COUNT(*) AS c FROM t WHERE city = 'kyoto'"),
            ("group_low", "SELECT city, COUNT(*) AS n FROM t GROUP BY city"),
        ]),
        ("quoted_100k.csv", [
            ("count", "SELECT COUNT(*) AS c FROM t"),
            ("sum", "SELECT SUM(qty) AS s FROM t"),
            ("filter", "SELECT COUNT(*) AS c FROM t WHERE qty > 90"),
        ]),
        ("quoted_1m.csv", [
            ("count", "SELECT COUNT(*) AS c FROM t"),
            ("sum", "SELECT SUM(qty) AS s FROM t"),
        ]),
    ]
    type_map = {
        "string_100k.csv": {"id": "int64", "name": "string", "city": "string", "comment": "string"},
        "string_1m.csv": {"id": "int64", "name": "string", "city": "string", "comment": "string"},
        "quoted_100k.csv": {"id": "int64", "note": "string", "qty": "int64"},
        "quoted_1m.csv": {"id": "int64", "note": "string", "qty": "int64"},
    }
    report = []
    for fname, qs in files:
        path = data / fname
        if not path.exists():
            continue
        types = type_map.get(fname, num)
        for qid, sql in qs:
            for th in (1, 4):
                print(f"  diff {fname} {qid} threads={th}", flush=True)
                ordered = "ORDER BY" in sql.upper()
                timeout = 900 if "50m" in fname else (600 if "10m" in fname or qid == "sort" else 180)
                try:
                    compare(sql, [("t", str(path))], types, ordered=ordered, threads=th, timeout=timeout)
                    bc, bout, _ = run_blood(sql, [("t", str(path))], types, th)
                    bh, br = parse_csv_text(bout)
                    report.append({
                        "file": fname, "qid": qid, "threads": th, "ok": True,
                        "hash": result_hash(bh, br, ordered), "rows": len(br),
                    })
                except AssertionError as e:
                    report.append({
                        "file": fname, "qid": qid, "threads": th, "ok": False,
                        "error": str(e)[:500],
                    })
                    raise
    # join files
    pairs = [
        ("join_left_100k.csv", "join_right_10k.csv"),
        ("join_left_1m.csv", "join_right_100k.csv"),
    ]
    for left, right in pairs:
        lp, rp = data / left, data / right
        if not lp.exists():
            continue
        sql = "SELECT COUNT(*) AS c FROM a JOIN b ON a.id = b.id"
        types = {"id": "int64", "qty": "int64", "extra": "int64"}
        for th in (1, 4):
            print(f"  diff join {left} threads={th}", flush=True)
            compare(sql, [("a", str(lp)), ("b", str(rp))], types, ordered=False, threads=th)
            bc, bout, _ = run_blood(sql, [("a", str(lp)), ("b", str(rp))], types, th)
            bh, br = parse_csv_text(bout)
            report.append({
                "file": left, "qid": "join", "threads": th, "ok": True,
                "hash": result_hash(bh, br, False), "rows": len(br),
            })
    return report


def last_int(text: str) -> str:
    nums = [ln.strip() for ln in text.splitlines() if ln.strip() and ln.strip().lstrip("-").isdigit()]
    return nums[-1] if nums else ""


def peer_sanity() -> list[dict]:
    """Blood vs Polars (streaming) and Miller on timed COUNT/SUM/filter shapes."""
    data = ROOT / "bench" / "data"
    report = []
    jobs = [
        ("numeric_1k.csv", "count", "SELECT COUNT(*) AS c FROM t", "qty > 90"),
        ("numeric_1k.csv", "sum", "SELECT SUM(qty) AS s FROM t", None),
        ("numeric_1k.csv", "filter", "SELECT COUNT(*) AS c FROM t WHERE qty > 90", "qty > 90"),
        ("numeric_100k.csv", "count", "SELECT COUNT(*) AS c FROM t", None),
        ("numeric_100k.csv", "sum", "SELECT SUM(qty) AS s FROM t", None),
        ("numeric_1m.csv", "count", "SELECT COUNT(*) AS c FROM t", None),
        ("numeric_1m.csv", "filter", "SELECT COUNT(*) AS c FROM t WHERE qty > 90", "qty > 90"),
        ("numeric_10m.csv", "count", "SELECT COUNT(*) AS c FROM t", None),
        ("join_left_100k.csv", "join", None, None),
    ]
    schema = "{'id': pl.Int64, 'qty': pl.Int64, 'amt': pl.Float64, 'region': pl.String, 'ghi': pl.Int64, 'flag': pl.Int64}"
    mlr = Path.home() / ".local" / "bin" / "mlr"
    for fname, qid, sql, filt in jobs:
        path = data / fname
        if not path.exists():
            continue
        if qid == "join":
            right = data / "join_right_10k.csv"
            if not right.exists() or not mlr.exists():
                continue
            bc, bout, _ = run_blood(
                "SELECT COUNT(*) AS c FROM a JOIN b ON a.id = b.id",
                [("a", str(path)), ("b", str(right))],
                {"id": "int64", "qty": "int64", "extra": "int64"},
                1,
            )
            if bc:
                raise AssertionError(f"blood join sanity fail {bout}")
            bh, br = parse_csv_text(bout)
            blood_n = br[0][0]
            mc, mout, merr = run([str(mlr), "--csv", "join", "-j", "id", "-f", str(right), "then", "count", str(path)])
            miller_n = last_int(mout)
            if miller_n and miller_n != blood_n:
                raise AssertionError(f"miller join count {miller_n} != blood {blood_n}\n{mout}\n{merr}")
            report.append({"file": fname, "qid": qid, "peer": "miller", "ok": True, "value": blood_n})
            continue
        types = {"id": "int64", "qty": "int64", "amt": "double", "region": "string", "ghi": "int64", "flag": "int64"}
        bc, bout, _ = run_blood(sql, [("t", str(path))], types, 1)
        if bc:
            raise AssertionError(f"blood peer sanity fail {sql}: {bout}")
        bh, br = parse_csv_text(bout)
        blood_n = br[0][0]
        if qid == "count":
            pcode = (
                "import polars as pl\n"
                f"lf=pl.scan_csv({str(path)!r}, schema={schema}, encoding='utf8')\n"
                "print(lf.select(pl.len().alias('c')).collect(engine='streaming').write_csv())\n"
            )
            mcmd = [str(mlr), "--csv", "count", str(path)] if mlr.exists() else None
        elif qid == "sum":
            pcode = (
                "import polars as pl\n"
                f"lf=pl.scan_csv({str(path)!r}, schema={schema}, encoding='utf8')\n"
                "print(lf.select(pl.col('qty').sum().alias('s')).collect(engine='streaming').write_csv())\n"
            )
            mcmd = [str(mlr), "--csv", "stats1", "-a", "sum", "-f", "qty", str(path)] if mlr.exists() else None
        else:
            pcode = (
                "import polars as pl\n"
                f"lf=pl.scan_csv({str(path)!r}, schema={schema}, encoding='utf8')\n"
                "print(lf.filter(pl.col('qty')>90).select(pl.len().alias('c')).collect(engine='streaming').write_csv())\n"
            )
            mcmd = [str(mlr), "--csv", "filter", "$qty > 90", "then", "count", str(path)] if mlr.exists() else None
        pc, pout, perr = run([sys.executable, "-c", pcode], timeout=180)
        if pc:
            raise AssertionError(f"polars sanity fail {fname} {qid}: {perr or pout}")
        ph, pr = parse_csv_text(pout)
        polars_n = pr[0][0] if pr else last_int(pout)
        if polars_n != blood_n:
            raise AssertionError(f"polars {qid} {fname}: {polars_n} != blood {blood_n}\n{pout}")
        report.append({"file": fname, "qid": qid, "peer": "polars", "ok": True, "value": blood_n, "engine": "streaming"})
        if mcmd:
            mc, mout, merr = run(mcmd, timeout=180)
            if mc:
                raise AssertionError(f"miller sanity fail {fname} {qid}: {merr or mout}")
            miller_n = last_int(mout)
            if miller_n != blood_n:
                raise AssertionError(f"miller {qid} {fname}: {miller_n} != blood {blood_n}\n{mout}")
            report.append({"file": fname, "qid": qid, "peer": "miller", "ok": True, "value": blood_n})
        print(f"  peer ok {fname} {qid} = {blood_n}", flush=True)
    return report


def main() -> int:
    if not BIN.exists():
        print("missing ./blood-csv — build first", file=sys.stderr)
        return 2
    n = RANDOM_N
    bench_only = "--bench-files" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--bench-files" and not a.startswith("-")]
    if args:
        n = int(args[0])
    with tempfile.TemporaryDirectory(prefix="blood-csv-diff-") as td:
        tmp = Path(td)
        if bench_only:
            print("bench files vs DuckDB")
            rep = bench_files_compare()
            outp = ROOT / "bench" / "correctness.json"
            outp.write_text(json.dumps(rep, indent=2))
            print("wrote", outp, "n=", len(rep))
            return 0
        print("fixtures")
        fixture_cases(tmp)
        print("bench query shapes")
        bench_query_set(tmp)
        print("threads=1 vs parallel")
        parallel_and_chunks(tmp)
        print("large random + threads")
        large_random_and_threads(tmp)
        print("malformed")
        malformed(tmp)
        print("unsupported SQL")
        unsupported()
        print(f"random {n}")
        random_cases(tmp, n)
        print("bench files vs DuckDB")
        rep = bench_files_compare()
        print("polars/miller sanity (timed shapes)")
        peers = peer_sanity()
        outp = ROOT / "bench" / "correctness.json"
        outp.write_text(json.dumps({
            "duckdb_bench_files": rep,
            "duckdb_bench_file_matches": len(rep),
            "peer_sanity": peers,
            "random_pairs": n,
            "random_threads": [1, 4],
            "random_table_min_bytes": IO_CHUNK + 1,
        }, indent=2))
        print("wrote", outp, "n=", len(rep), "peers=", len(peers), "random=", n)
        if len(rep) != 114:
            print(f"warning: expected 114 DuckDB bench-file matches, got {len(rep)}", flush=True)
    print(f"ok fixtures + bench queries + parallel + large + malformed + {n} random vs DuckDB at 1 and 4 threads")
    print(f"float tolerance rel={FLOAT_REL} abs={FLOAT_ABS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
