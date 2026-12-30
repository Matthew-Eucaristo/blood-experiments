#!/usr/bin/env python3
"""Differential tests: blood-csv vs DuckDB CLI on fixtures and random queries.

Float cells compare with relative tolerance 1e-6 and absolute 1e-9.
ORDER BY queries compare row lists; other queries compare as a multiset.
"""
from __future__ import annotations

import csv
import io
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
    used = [False] * len(b)
    for ra in a:
        hit = False
        for i, rb in enumerate(b):
            if used[i]:
                continue
            if row_close(ra, rb):
                used[i] = True
                hit = True
                break
        if not hit:
            return False
    return True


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
) -> None:
    if ordered is None:
        ordered = "ORDER BY" in sql.upper()
    bc, bout, berr = run_blood(sql, files, types, threads)
    dc, dout, derr = run_duck(sql, files, types, threads)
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


def random_cases(tmp: Path, n: int) -> int:
    rng = random.Random(20261230)
    ok = 0
    for i in range(n):
        path, types, _ = random_table(rng, tmp, i)
        sql = random_query(rng, types)
        compare(sql, [("t", str(path))], types)
        ok += 1
        if (i + 1) % 100 == 0:
            print(f"  random {i + 1}/{n}", flush=True)
    return ok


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


def main() -> int:
    if not BIN.exists():
        print("missing ./blood-csv — build first", file=sys.stderr)
        return 2
    n = RANDOM_N
    if len(sys.argv) > 1:
        n = int(sys.argv[1])
    with tempfile.TemporaryDirectory(prefix="blood-csv-diff-") as td:
        tmp = Path(td)
        print("fixtures")
        fixture_cases(tmp)
        print("bench query shapes")
        bench_query_set(tmp)
        print("threads=1 vs parallel")
        parallel_and_chunks(tmp)
        print("malformed")
        malformed(tmp)
        print("unsupported SQL")
        unsupported()
        print(f"random {n}")
        random_cases(tmp, n)
    print(f"ok fixtures + bench queries + parallel + malformed + {n} random vs DuckDB")
    print(f"float tolerance rel={FLOAT_REL} abs={FLOAT_ABS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
