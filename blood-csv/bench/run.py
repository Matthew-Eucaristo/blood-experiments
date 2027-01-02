#!/usr/bin/env python3
"""Benchmark campaign: blood-csv vs DuckDB, Polars, Miller, and a small Rust/C++ kernel.

Everyone reads the same CSV. Wall time is whole-process. Peak RSS is the child's
/proc/pid/status VmHWM (not wait4 ru_maxrss). 1-thread and all-cores are separate.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = Path(__file__).resolve().parent
DATA = BENCH / "data"
SINK = BENCH / "sink"
BIN = ROOT / "blood-csv"
DUCKDB = Path.home() / ".local" / "bin" / "duckdb"
MLR = Path.home() / ".local" / "bin" / "mlr"
RUST = ROOT / "peers" / "rust" / "bcsv-kernel"
CPP = ROOT / "peers" / "cpp" / "bcsv-kernel"
NPROC = os.cpu_count() or 4
RESULTS = BENCH / "results.json"

TYPES_NUM = "id:int64,qty:int64,amt:double,region:string,ghi:int64,flag:int64"
TYPES_STR = "id:int64,name:string,city:string,comment:string"
TYPES_QUOT = "id:int64,note:string,qty:int64"
TYPES_JL = "id:int64,qty:int64"
TYPES_JR = "id:int64,extra:int64"

DUCK_NUM = {
    "id": "BIGINT",
    "qty": "BIGINT",
    "amt": "DOUBLE",
    "region": "VARCHAR",
    "ghi": "BIGINT",
    "flag": "BIGINT",
}
DUCK_STR = {"id": "BIGINT", "name": "VARCHAR", "city": "VARCHAR", "comment": "VARCHAR"}
DUCK_QUOT = {"id": "BIGINT", "note": "VARCHAR", "qty": "BIGINT"}
DUCK_JL = {"id": "BIGINT", "qty": "BIGINT"}
DUCK_JR = {"id": "BIGINT", "extra": "BIGINT"}
POLARS_NUM = '{"id": pl.Int64, "qty": pl.Int64, "amt": pl.Float64, "region": pl.String, "ghi": pl.Int64, "flag": pl.Int64}'
POLARS_STR = '{"id": pl.Int64, "name": pl.String, "city": pl.String, "comment": pl.String}'
POLARS_QUOT = '{"id": pl.Int64, "note": pl.String, "qty": pl.Int64}'
POLARS_JL = '{"id": pl.Int64, "qty": pl.Int64}'
POLARS_JR = '{"id": pl.Int64, "extra": pl.Int64}'


def duck_env() -> dict[str, str]:
    env = os.environ.copy()
    env.pop("CURSOR_AGENT", None)
    env["DUCKDB_AGENT_MODE"] = "0"
    return env


def read_csv_sql(path: str, cols: dict[str, str]) -> str:
    inner = ", ".join(f"'{k}': '{v}'" for k, v in cols.items())
    return f"read_csv('{path}', header=true, auto_detect=false, columns={{{inner}}})"


def peak_rss_kib(pid: int) -> int:
    try:
        txt = Path(f"/proc/{pid}/status").read_text()
    except FileNotFoundError:
        return 0
    for line in txt.splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1])
    return 0


def run_child_wall(cmd: list[str], env: dict[str, str] | None, pin: str | None) -> dict:
    """Wall time via blocking wait4 (no 1 ms poll). RSS is sampled in run_child_rss."""
    full = cmd
    if pin:
        full = ["taskset", "-c", pin, *cmd]
    t0 = time.perf_counter()
    sink_f = SINK.open("wb")
    p = subprocess.Popen(
        full,
        stdout=sink_f,
        stderr=subprocess.PIPE,
        env=env,
    )
    cpu = 0.0
    try:
        wpid, status, ru = os.wait4(p.pid, 0)
        cpu = float(ru.ru_utime + ru.ru_stime)
        rc = os.waitstatus_to_exitcode(status)
    except ChildProcessError:
        rc = p.wait()
    wall = time.perf_counter() - t0
    sink_f.close()
    err = p.stderr.read().decode("utf-8", "replace") if p.stderr else ""
    sink_bytes = SINK.stat().st_size if SINK.exists() else 0
    return {
        "rc": rc,
        "wall_s": wall,
        "cpu_s": cpu,
        "peak_rss_kib": 0,
        "stderr": err[-4000:],
        "sink_bytes": sink_bytes,
        "cmd": [str(x) for x in full],
    }


def run_child_rss(cmd: list[str], env: dict[str, str] | None, pin: str | None) -> dict:
    """Separate RSS run: poll VmHWM. Wall from this run is discarded."""
    full = cmd
    if pin:
        full = ["taskset", "-c", pin, *cmd]
    sink_f = SINK.open("wb")
    p = subprocess.Popen(
        full,
        stdout=sink_f,
        stderr=subprocess.PIPE,
        env=env,
    )
    peak = 0
    rc = 1
    while True:
        peak = max(peak, peak_rss_kib(p.pid))
        try:
            wpid, status, ru = os.wait4(p.pid, os.WNOHANG)
        except ChildProcessError:
            rc = p.wait()
            break
        if wpid != 0:
            rc = os.waitstatus_to_exitcode(status)
            break
        time.sleep(0.002)
    sink_f.close()
    err = p.stderr.read().decode("utf-8", "replace") if p.stderr else ""
    return {
        "rc": rc,
        "peak_rss_kib": peak,
        "stderr": err[-4000:],
        "cmd": [str(x) for x in full],
    }


def summarize_samples(samples: list[dict], cmd: list[str], env: dict[str, str] | None, pin: str | None) -> dict:
    walls = [s["wall_s"] for s in samples]
    median = statistics.median(walls)
    rss_run = run_child_rss(cmd, env, pin)
    rss = rss_run["peak_rss_kib"] if rss_run["rc"] == 0 else 0
    cpus = [s["cpu_s"] for s in samples]
    span = max(walls) - min(walls)
    return {
        "ok": True,
        "median_s": median,
        "min_s": min(walls),
        "max_s": max(walls),
        "cpu_s_median": statistics.median(cpus),
        "reps": len(samples),
        "peak_rss_kib_median": rss,
        "peak_rss_kib_max": rss,
        "sink_bytes": samples[-1]["sink_bytes"],
        "noisy": (span > 0.05 * median) if median > 0 else False,
        "samples_s": walls,
        "rss_separate": True,
        "wall_blocking_wait4": True,
        "interleaved": False,
    }


def measure(cmd: list[str], env: dict[str, str] | None, pin: str | None, reps: int, warmup: int) -> dict:
    samples = []
    last = None
    for i in range(warmup):
        last = run_child_wall(cmd, env, pin)
        if last["rc"] != 0:
            return {"ok": False, "error": last["stderr"] or f"rc={last['rc']}", "cmd": cmd}
    for i in range(reps):
        last = run_child_wall(cmd, env, pin)
        if last["rc"] != 0:
            return {"ok": False, "error": last["stderr"] or f"rc={last['rc']}", "cmd": cmd, "wall_s": last["wall_s"]}
        samples.append(last)
    walls = [s["wall_s"] for s in samples]
    median = statistics.median(walls)
    if median < 0.05 and len(samples) < 21:
        extra = 21 - len(samples)
        for i in range(extra):
            last = run_child_wall(cmd, env, pin)
            if last["rc"] != 0:
                break
            samples.append(last)
    return summarize_samples(samples, cmd, env, pin)


def measure_interleaved(
    cmds: dict[str, tuple[list[str], dict | None]],
    engines: list[str],
    pin: str | None,
    reps: int,
    warmup: int,
) -> dict[str, dict]:
    """Round-robin engines each repeat so one engine does not hog the machine."""
    samples: dict[str, list[dict]] = {e: [] for e in engines}
    failed: dict[str, dict] = {}
    for e in engines:
        cmd, env = cmds[e]
        for _ in range(warmup):
            last = run_child_wall(cmd, env, pin)
            if last["rc"] != 0:
                failed[e] = {"ok": False, "error": last["stderr"] or f"rc={last['rc']}", "cmd": cmd}
                break
    for _ in range(reps):
        for e in engines:
            if e in failed:
                continue
            cmd, env = cmds[e]
            last = run_child_wall(cmd, env, pin)
            if last["rc"] != 0:
                failed[e] = {
                    "ok": False,
                    "error": last["stderr"] or f"rc={last['rc']}",
                    "cmd": cmd,
                    "wall_s": last["wall_s"],
                }
                continue
            samples[e].append(last)
    out: dict[str, dict] = {}
    for e in engines:
        if e in failed:
            out[e] = failed[e]
            continue
        if not samples[e]:
            out[e] = {"ok": False, "error": "no samples", "cmd": cmds[e][0]}
            continue
        m = summarize_samples(samples[e], cmds[e][0], cmds[e][1], pin)
        m["interleaved"] = True
        out[e] = m
    return out


def warm_file(path: Path) -> None:
    if path.is_dir():
        for p in sorted(path.glob("*.csv")):
            with p.open("rb") as f:
                while f.read(8 * 1024 * 1024):
                    pass
        return
    with path.open("rb") as f:
        while f.read(8 * 1024 * 1024):
            pass


def blood(sql: str, files: list[tuple[str, str]], types: str, threads: int) -> list[str]:
    cmd = [str(BIN), "--threads", str(threads), "--types", types]
    for n, p in files:
        cmd += ["-f", f"{n}={p}"]
    cmd += ["-q", sql]
    return cmd


def duck(sql: str, threads: int) -> list[str]:
    body = f"SET threads={threads};\n{sql}"
    return [str(DUCKDB), "-no-agent", "-csv", "-header", "-nullvalue", "", "-c", body]


def polars_cmd(code: str, threads: int) -> tuple[list[str], dict[str, str]]:
    env = os.environ.copy()
    env["POLARS_MAX_THREADS"] = str(threads)
    py = (
        "import os, polars as pl\n"
        f"{code}\n"
    )
    return [sys.executable, "-c", py], env


def miller(args: list[str]) -> list[str]:
    return [str(MLR), *args]


QUERIES_NUM = [
    ("count", "SELECT COUNT(*) AS c FROM t", "count"),
    ("sum", "SELECT SUM(qty) AS s FROM t", "sum"),
    ("filter", "SELECT COUNT(*) AS c FROM t WHERE qty > 90", "filter"),
    ("project", "SELECT id, qty FROM t WHERE qty > 90", "project"),
    ("group_low", "SELECT region, SUM(qty) AS s FROM t GROUP BY region", "group_low"),
    ("group_high", "SELECT ghi, SUM(qty) AS s FROM t GROUP BY ghi", "group_high"),
    ("multi_agg", "SELECT region, COUNT(*) AS n, SUM(qty) AS s, AVG(amt) AS a, MIN(qty) AS mn, MAX(qty) AS mx FROM t GROUP BY region", "multi_agg"),
    ("count_distinct", "SELECT COUNT(DISTINCT region) AS c FROM t", "count_distinct"),
    ("topn", "SELECT qty FROM t ORDER BY qty DESC LIMIT 10", "topn"),
    ("sort", "SELECT qty FROM t ORDER BY qty", "sort"),
]


def jobs_for() -> list[dict]:
    jobs = []

    def add(tier, file_name, types, duck_cols, polars_schema, queries, extra=None):
        path = DATA / file_name
        if not path.exists():
            return
        for qid, sql, shape in queries:
            jobs.append({
                "tier": tier,
                "id": f"{tier}:{file_name}:{qid}",
                "file": file_name,
                "path": str(path),
                "bytes": path.stat().st_size,
                "rows": None,
                "sql": sql,
                "shape": shape,
                "types": types,
                "duck_cols": duck_cols,
                "polars_schema": polars_schema,
                "extra": extra or {},
            })

    light_q = QUERIES_NUM
    add("light", "numeric_1k.csv", TYPES_NUM, DUCK_NUM, POLARS_NUM, light_q)
    add("light", "numeric_10k.csv", TYPES_NUM, DUCK_NUM, POLARS_NUM, [("count", "SELECT COUNT(*) AS c FROM t", "count"), ("sum", "SELECT SUM(qty) AS s FROM t", "sum")])
    add("light", "numeric_100k.csv", TYPES_NUM, DUCK_NUM, POLARS_NUM, light_q)
    add("light", "string_100k.csv", TYPES_STR, DUCK_STR, POLARS_STR, [
        ("count", "SELECT COUNT(*) AS c FROM t", "count"),
        ("filter", "SELECT COUNT(*) AS c FROM t WHERE city = 'kyoto'", "filter"),
        ("group_low", "SELECT city, COUNT(*) AS n FROM t GROUP BY city", "group_low"),
        ("group_high", "SELECT name, COUNT(*) AS n FROM t GROUP BY name", "group_high"),
    ])
    add("light", "quoted_100k.csv", TYPES_QUOT, DUCK_QUOT, POLARS_QUOT, [
        ("count", "SELECT COUNT(*) AS c FROM t", "count"),
        ("sum", "SELECT SUM(qty) AS s FROM t", "sum"),
        ("filter", "SELECT COUNT(*) AS c FROM t WHERE qty > 90", "filter"),
    ])
    med_q = [q for q in QUERIES_NUM if q[0] != "sort"] + [("sort", "SELECT qty FROM t ORDER BY qty", "sort")]
    add("medium", "numeric_1m.csv", TYPES_NUM, DUCK_NUM, POLARS_NUM, med_q)
    add("medium", "string_1m.csv", TYPES_STR, DUCK_STR, POLARS_STR, [
        ("count", "SELECT COUNT(*) AS c FROM t", "count"),
        ("filter", "SELECT COUNT(*) AS c FROM t WHERE city = 'kyoto'", "filter"),
        ("group_low", "SELECT city, COUNT(*) AS n FROM t GROUP BY city", "group_low"),
    ])
    add("medium", "quoted_1m.csv", TYPES_QUOT, DUCK_QUOT, POLARS_QUOT, [
        ("count", "SELECT COUNT(*) AS c FROM t", "count"),
        ("sum", "SELECT SUM(qty) AS s FROM t", "sum"),
    ])
    heavy_q = [q for q in QUERIES_NUM if q[0] not in ("sort", "project")]
    add("heavy", "numeric_10m.csv", TYPES_NUM, DUCK_NUM, POLARS_NUM, heavy_q)
    if (DATA / "numeric_50m.csv").exists():
        add("heavy", "numeric_50m.csv", TYPES_NUM, DUCK_NUM, POLARS_NUM, [
            ("count", "SELECT COUNT(*) AS c FROM t", "count"),
            ("filter", "SELECT COUNT(*) AS c FROM t WHERE qty > 90", "filter"),
            ("group_low", "SELECT region, SUM(qty) AS s FROM t GROUP BY region", "group_low"),
        ])
    return jobs


def join_jobs() -> list[dict]:
    out = []
    pairs = [
        ("light", "join_left_100k.csv", "join_right_10k.csv"),
        ("medium", "join_left_1m.csv", "join_right_100k.csv"),
    ]
    for tier, left, right in pairs:
        lp, rp = DATA / left, DATA / right
        if not lp.exists():
            continue
        out.append({
            "tier": tier,
            "id": f"{tier}:join:count",
            "file": left,
            "path": str(lp),
            "right": str(rp),
            "bytes": lp.stat().st_size + rp.stat().st_size,
            "sql": "SELECT COUNT(*) AS c FROM a JOIN b ON a.id = b.id",
            "shape": "join",
            "types": TYPES_JL,
            "types_right": TYPES_JR,
            "duck_cols": DUCK_JL,
            "duck_cols_right": DUCK_JR,
            "polars_schema": POLARS_JL,
            "polars_schema_right": POLARS_JR,
            "join": True,
        })
    return out


def engine_cmds(job: dict, threads: int) -> dict[str, tuple[list[str], dict | None]]:
    path = job["path"]
    sql = job["sql"]
    out: dict[str, tuple[list[str], dict | None]] = {}
    if job.get("join"):
        right = job["right"]
        types = job["types"] + "," + job["types_right"]
        out["blood"] = (blood(sql, [("a", path), ("b", right)], types, threads), None)
        a = read_csv_sql(path, job["duck_cols"])
        b = read_csv_sql(right, job["duck_cols_right"])
        dsql = sql.replace("FROM a", f"FROM {a} AS a").replace("JOIN b", f"JOIN {b} AS b")
        out["duckdb"] = (duck(dsql, threads), duck_env())
        code = (
            f"a=pl.scan_csv({path!r}, schema={job['polars_schema']}, encoding='utf8')\n"
            f"b=pl.scan_csv({right!r}, schema={job['polars_schema_right']}, encoding='utf8')\n"
            "print(a.join(b, on='id', how='inner').select(pl.len().alias('c')).collect(engine='streaming'))\n"
        )
        cmd, env = polars_cmd(code, threads)
        out["polars"] = (cmd, env)
        # miller: -f is the left (in-memory) file; trailing path is streamed. `then` must
        # precede the streamed file. Output layout is not SQL.
        out["miller"] = (miller(["--csv", "join", "-j", "id", "-f", right, "then", "count", path]), None)
        return out

    types = job["types"]
    alias_sql = sql  # FROM t
    out["blood"] = (blood(alias_sql, [("t", path)], types, threads), None)
    reader = read_csv_sql(path, job["duck_cols"])
    dsql = alias_sql.replace("FROM t", f"FROM {reader}")
    out["duckdb"] = (duck(dsql, threads), duck_env())
    schema = job["polars_schema"]
    shape = job["shape"]
    scan = f"lf=pl.scan_csv({path!r}, schema={schema}, encoding='utf8')\n"
    coll = ".collect(engine='streaming')"
    if shape == "count":
        pcode = scan + f"print(lf.select(pl.len().alias('c')){coll})\n"
    elif shape == "sum":
        pcode = scan + f"print(lf.select(pl.col('qty').sum().alias('s')){coll})\n"
    elif shape == "filter" and "qty > 90" in sql:
        pcode = scan + f"print(lf.filter(pl.col('qty')>90).select(pl.len().alias('c')){coll})\n"
    elif shape == "filter" and "city" in sql:
        pcode = scan + f"print(lf.filter(pl.col('city')=='kyoto').select(pl.len().alias('c')){coll})\n"
    elif shape == "project":
        pcode = scan + f"print(lf.filter(pl.col('qty')>90).select('id','qty'){coll})\n"
    elif shape == "group_low" and "region" in sql and "SUM" in sql:
        pcode = scan + f"print(lf.group_by('region').agg(pl.col('qty').sum().alias('s')){coll})\n"
    elif shape == "group_low" and "city" in sql:
        pcode = scan + f"print(lf.group_by('city').agg(pl.len().alias('n')){coll})\n"
    elif shape == "group_high" and "ghi" in sql:
        pcode = scan + f"print(lf.group_by('ghi').agg(pl.col('qty').sum().alias('s')){coll})\n"
    elif shape == "group_high" and "name" in sql:
        pcode = scan + f"print(lf.group_by('name').agg(pl.len().alias('n')){coll})\n"
    elif shape == "multi_agg":
        pcode = scan + (
            "print(lf.group_by('region').agg("
            "pl.len().alias('n'), pl.col('qty').sum().alias('s'), pl.col('amt').mean().alias('a'),"
            f"pl.col('qty').min().alias('mn'), pl.col('qty').max().alias('mx')){coll})\n"
        )
    elif shape == "count_distinct":
        pcode = scan + f"print(lf.select(pl.col('region').n_unique().alias('c')){coll})\n"
    elif shape == "topn":
        pcode = scan + f"print(lf.select('qty').sort('qty', descending=True).head(10){coll})\n"
    elif shape == "sort":
        pcode = scan + f"print(lf.select('qty').sort('qty'){coll})\n"
    else:
        pcode = scan + f"print(lf.select(pl.len()){coll})\n"
    cmd, env = polars_cmd(pcode, threads)
    out["polars"] = (cmd, env)

    if shape == "count":
        out["miller"] = (miller(["--csv", "count", path]), None)
    elif shape == "sum":
        out["miller"] = (miller(["--csv", "stats1", "-a", "sum", "-f", "qty", path]), None)
    elif shape == "filter" and "qty > 90" in sql:
        out["miller"] = (miller(["--csv", "filter", "$qty > 90", "then", "count", path]), None)
    elif shape == "project":
        out["miller"] = (miller(["--csv", "filter", "$qty > 90", "then", "cut", "-f", "id,qty", path]), None)
    elif shape == "group_low" and "region" in sql:
        out["miller"] = (miller(["--csv", "stats1", "-a", "sum", "-f", "qty", "-g", "region", path]), None)
    elif shape == "group_low" and "city" in sql:
        out["miller"] = (miller(["--csv", "count", "-g", "city", path]), None)
    elif shape == "topn":
        # Miller materializes the file for sort; 10M was SIGKILL (OOM) in the first campaign.
        if "10m" not in Path(path).name and "50m" not in Path(path).name:
            out["miller"] = (miller(["--csv", "sort", "-nr", "qty", "then", "head", "-n", "10", path]), None)
    elif shape == "sort":
        if "10m" not in Path(path).name and "50m" not in Path(path).name:
            out["miller"] = (miller(["--csv", "sort", "-n", "qty", path]), None)
    elif shape == "filter" and "city" in sql:
        out["miller"] = (miller(["--csv", "filter", "$city == \"kyoto\"", "then", "count", path]), None)

    if RUST.exists() and shape in ("count", "sum", "group_low") and "numeric" in Path(path).name:
        if shape == "count":
            out["rust"] = ([str(RUST), "count", path], None)
        elif shape == "sum":
            out["rust"] = ([str(RUST), "sum", path, "1"], None)
        elif shape == "group_low" and "region" in sql:
            out["rust"] = ([str(RUST), "groupsum", path, "3", "1"], None)
    if CPP.exists() and shape in ("count", "sum", "group_low") and "numeric" in Path(path).name:
        if shape == "count":
            out["cpp"] = ([str(CPP), "count", path], None)
        elif shape == "sum":
            out["cpp"] = ([str(CPP), "sum", path, "1"], None)
        elif shape == "group_low" and "region" in sql:
            out["cpp"] = ([str(CPP), "groupsum", path, "3", "1"], None)
    return out


def cpuinfo() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def versions() -> dict:
    def v(cmd):
        try:
            p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=20)
            lines = [ln.strip() for ln in (p.stdout or "").splitlines() if ln.strip()]
            # DuckDB pretty tables: last non-border line.
            for ln in reversed(lines):
                if ln[:1] not in "┌┐└┘│├┤┬┴┼─" and not ln.startswith("─"):
                    return ln[:200]
            return (lines[0] if lines else "")[:200]
        except Exception as e:
            return str(e)

    polars_v = v([sys.executable, "-c", "import polars as pl; print(pl.__version__)"])
    return {
        "blood": v([str(BIN), "--version"]) if BIN.exists() else None,
        "duckdb": v([str(DUCKDB), "-no-agent", "-csv", "-noheader", "-c", "SELECT version();"]),
        "polars": polars_v,
        "miller": v([str(MLR), "--version"]),
        "rustc": v(["rustc", "--version"]),
        "gxx": (lambda: (subprocess.run(["g++", "--version"], stdout=subprocess.PIPE, text=True).stdout or "").splitlines()[0][:200])(),
        "python": sys.version.split()[0],
    }


def pin_for(threads: int) -> str:
    if threads == 1:
        return "0"
    return ",".join(str(i) for i in range(NPROC))


def reps_for(job: dict) -> tuple[int, int]:
    b = job.get("bytes") or 0
    if b < 200_000:
        reps, warm = 15, 3
    elif b < 5_000_000:
        reps, warm = 11, 2
    elif b < 80_000_000:
        reps, warm = 7, 1
    else:
        reps, warm = 5, 1
    if job.get("tier") in ("medium", "heavy"):
        reps = max(reps, 11)
        warm = max(warm, 1)
    return reps, warm


def attach_speedups(result: dict) -> None:
    blood = result["engines"].get("blood") or {}
    bmed = blood.get("median_s") if blood.get("ok") else None
    if not bmed:
        return
    for eng, m in result["engines"].items():
        if m.get("ok") and m.get("median_s"):
            m["speedup_vs_blood"] = m["median_s"] / bmed


def run_mode(mode: str, threads: int, job_list: list[dict], skip_ids: set[str] | None = None):
    pin = pin_for(threads)
    engines_cycle = ["blood", "duckdb", "polars", "miller", "rust", "cpp"]
    warmed = set()
    for job in job_list:
        if skip_ids and job["id"] in skip_ids:
            print(f"  skip {mode} {job['id']} (resume)", flush=True)
            continue
        key = job["path"]
        if key not in warmed:
            print(f"  warm cache {job['file']}", flush=True)
            warm_file(Path(job["path"]))
            if job.get("right"):
                warm_file(Path(job["right"]))
            warmed.add(key)
        cmds = engine_cmds(job, threads)
        reps, warm = reps_for(job)
        result = {
            "id": job["id"],
            "tier": job["tier"],
            "file": job["file"],
            "bytes": job["bytes"],
            "shape": job["shape"],
            "sql": job["sql"],
            "threads": threads,
            "mode": mode,
            "engines": {},
        }
        engines = [e for e in engines_cycle if e in cmds]
        interleaved = job.get("tier") in ("medium", "heavy")
        if interleaved:
            print(f"  {mode} {job['id']} interleaved n={reps} engines={engines}", flush=True)
            result["engines"] = measure_interleaved(cmds, engines, pin, reps, warm)
            for eng, m in result["engines"].items():
                if not m.get("ok"):
                    print(f"    FAIL {eng}: {m.get('error', '')[:300]}", flush=True)
        else:
            for eng in engines:
                cmd, env = cmds[eng]
                print(f"  {mode} {job['id']} {eng}", flush=True)
                m = measure(cmd, env, pin, reps, warm)
                result["engines"][eng] = m
                if not m.get("ok"):
                    print(f"    FAIL {eng}: {m.get('error', '')[:300]}", flush=True)
        attach_speedups(result)
        yield result


def startup_bench() -> dict:
    pin = "0"
    out = {}
    for name, cmd, env in [
        ("blood", [str(BIN), "--version"], None),
        ("duckdb", [str(DUCKDB), "-no-agent", "-c", "SELECT 1;"], duck_env()),
        ("polars", [sys.executable, "-c", "import polars as pl; print(pl.__version__)"], {**os.environ, "POLARS_MAX_THREADS": "1"}),
        ("miller", [str(MLR), "--version"], None),
    ]:
        out[name] = measure(cmd, env, pin, 15, 3)
    return out


def autodectect_and_load(threads: int) -> dict:
    path = DATA / "numeric_100k.csv"
    if not path.exists():
        return {}
    warm_file(path)
    pin = pin_for(threads)
    blood_auto = measure(
        [str(BIN), "--threads", str(threads), "-f", f"t={path}", "-q", "SELECT COUNT(*) AS c FROM t"],
        None, pin, 7, 1,
    )
    blood_typed = measure(
        blood("SELECT COUNT(*) AS c FROM t", [("t", str(path))], TYPES_NUM, threads),
        None, pin, 7, 1,
    )
    reader = read_csv_sql(str(path), DUCK_NUM)
    duck_scan = measure(duck(f"SELECT COUNT(*) AS c FROM {reader}", threads), duck_env(), pin, 7, 1)
    duck_load_sql = (
        f"CREATE TABLE t AS SELECT * FROM {reader}; SELECT COUNT(*) AS c FROM t;"
    )
    duck_load = measure(duck(duck_load_sql, threads), duck_env(), pin, 5, 1)
    return {
        "note": "DuckDB CREATE TABLE then COUNT is not equivalent: parse is amortized. Auto-detect is a separate measurement.",
        "blood_autodetect_100k_count": blood_auto,
        "blood_typed_100k_count": blood_typed,
        "duckdb_typed_scan_100k_count": duck_scan,
        "duckdb_table_load_then_count_100k": duck_load,
        "equivalent": False,
    }


def batch_bench(threads: int) -> dict:
    d = DATA / "batch"
    if not d.exists():
        return {}
    files = sorted(d.glob("*.csv"))
    pin = pin_for(threads)
    glob = str(d / "*.csv")
    types = "id:int64,qty:int64"
    duck_glob = (
        f"SELECT COUNT(*) AS c FROM read_csv('{glob}', header=true, auto_detect=false, "
        f"columns={{'id': 'BIGINT', 'qty': 'BIGINT'}})"
    )
    polars_code = (
        f"import polars as pl\n"
        f"print(pl.scan_csv({glob!r}, schema={{'id': pl.Int64, 'qty': pl.Int64}}, encoding='utf8')"
        f".select(pl.len().alias('c')).collect(engine='streaming'))\n"
    )
    miller_glob = miller(["--csv", "cat", "then", "count", *map(str, files)])
    one = {
        "blood": measure(blood("SELECT COUNT(*) AS c FROM t", [("t", str(d))], types, threads), None, pin, 5, 1),
        "duckdb": measure(duck(duck_glob, threads), duck_env(), pin, 5, 1),
        "polars": measure([sys.executable, "-c", polars_code], {**os.environ, "POLARS_MAX_THREADS": str(threads)}, pin, 5, 1),
        "miller": measure(miller_glob, None, pin, 5, 1),
    }

    def run_per_file(make_cmd, n=5):
        samples = []
        for _ in range(n):
            t0 = time.perf_counter()
            for p in files:
                cmd = make_cmd(p)
                r = run_child_wall(cmd[0], cmd[1], pin)
                if r["rc"] != 0:
                    return {"ok": False, "error": r["stderr"][:400], "reps": len(samples)}
            samples.append(time.perf_counter() - t0)
        return {
            "ok": True,
            "median_s": statistics.median(samples),
            "min_s": min(samples),
            "max_s": max(samples),
            "reps": n,
            "noisy": (max(samples) - min(samples)) > 0.05 * statistics.median(samples),
            "nfiles": len(files),
        }

    per_file = {
        "blood": run_per_file(lambda p: (blood("SELECT COUNT(*) AS c FROM t", [("t", str(p))], types, threads), None)),
        "duckdb": run_per_file(lambda p: (duck(f"SELECT COUNT(*) AS c FROM {read_csv_sql(str(p), {'id':'BIGINT','qty':'BIGINT'})}", threads), duck_env())),
        "polars": run_per_file(lambda p: polars_cmd(
            f"print(pl.scan_csv({str(p)!r}, schema={{'id': pl.Int64, 'qty': pl.Int64}}).select(pl.len().alias('c')).collect(engine='streaming'))",
            threads,
        )),
    }
    return {
        "nfiles": len(files),
        "rows_per_file": 200,
        "one_process_glob": one,
        "per_file_invocation": per_file,
        "note": "Headline batch is one process over all 500 files. per_file_invocation is startup-dominated and labelled separately.",
    }


def binary_meta() -> dict:
    out = {"blood_bytes": BIN.stat().st_size if BIN.exists() else None}
    env = {
        **os.environ,
        "PATH": str(Path.home() / ".blood" / "bin") + ":" + os.environ.get("PATH", ""),
        "BLOOD_TOOLCHAIN": "0.0.28",
        "BLOOD_CPU": "native",
    }
    cache = Path.home() / ".cache" / "blood" / "objs"
    ws = Path.home() / ".cache" / "blood" / "v1" / "ws"
    if cache.exists():
        shutil.rmtree(cache)
    cache.mkdir(parents=True, exist_ok=True)
    if ws.exists():
        shutil.rmtree(ws)
    env_clean = {**env, "BLOOD_OBJ_CACHE": "0"}
    t0 = time.perf_counter()
    p = subprocess.run(
        ["blood", "build", "--release", "-o", "/tmp/blood-csv-rebuild"],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env_clean,
    )
    out["blood_clean_build_s"] = time.perf_counter() - t0
    out["blood_clean_build_ok"] = p.returncode == 0
    out["blood_clean_build_note"] = (
        "BLOOD_OBJ_CACHE=0; ~/.cache/blood/objs and ~/.cache/blood/v1/ws emptied. "
        "Incremental is a later default-cache release build (labelled separately)."
    )
    # Default object cache on: seed, then time a second release build.
    env_cache = {k: v for k, v in env.items() if k != "BLOOD_OBJ_CACHE"}
    subprocess.run(
        ["blood", "build", "--release", "-o", "/tmp/blood-csv-rebuild-seed"],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env_cache,
    )
    t1 = time.perf_counter()
    p2 = subprocess.run(
        ["blood", "build", "--release", "-o", "/tmp/blood-csv-rebuild-inc"],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env_cache,
    )
    out["blood_incremental_build_s"] = time.perf_counter() - t1
    out["blood_incremental_build_ok"] = p2.returncode == 0
    if p2.returncode != 0:
        out["blood_incremental_stderr"] = (p2.stdout or "")[-500:]
    if RUST.exists():
        out["rust_bytes"] = RUST.stat().st_size
    if CPP.exists():
        out["cpp_bytes"] = CPP.stat().st_size
    out["peer_flags"] = {
        "rustc": "-O -C target-cpu=native -C opt-level=3",
        "g++": "-O3 -march=native -mtune=native -std=c++17",
    }
    return out


def geomean(vals: list[float]) -> float | None:
    import math
    xs = [v for v in vals if v and v > 0]
    if not xs:
        return None
    return math.exp(sum(math.log(v) for v in xs) / len(xs))


def group_cardinalities() -> dict:
    out = {}
    duck = str(DUCKDB)
    for name, col in [("numeric_1m.csv", "ghi"), ("numeric_10m.csv", "ghi"), ("numeric_50m.csv", "ghi"),
                      ("string_100k.csv", "name"), ("string_1m.csv", "name")]:
        path = DATA / name
        if not path.exists():
            continue
        sql = f"SELECT COUNT(DISTINCT {col}) FROM read_csv_auto('{path}', header=true);"
        p = subprocess.run(
            [duck, "-no-agent", "-csv", "-noheader", "-c", sql],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=duck_env(), timeout=120,
        )
        val = (p.stdout or "").strip().splitlines()
        out[name] = {"column": col, "distinct": int(val[-1]) if val and val[-1].isdigit() else val, "rc": p.returncode}
    return out


def attach_geomeans_startup_adjusted(blob: dict) -> None:
    start = blob.get("startup") or {}
    adj: dict[str, list[float]] = {}
    included: list[str] = []
    rows = blob.get("thread_1") or []
    for row in rows:
        if row.get("tier") != "light":
            continue
        if not row["engines"].get("blood", {}).get("ok"):
            continue
        included.append(row["id"])
        for eng, m in row["engines"].items():
            if not m.get("ok"):
                continue
            su = (start.get(eng) or {}).get("median_s") or 0
            wall = m["median_s"]
            adj_wall = max(0.0, wall - su)
            adj.setdefault(eng, []).append(adj_wall)
    med = {eng: statistics.median(vs) if vs else None for eng, vs in adj.items()}
    blood_med = med.get("blood") or 0
    speeds: dict[str, float] = {}
    if blood_med > 0:
        for eng, m in med.items():
            if eng == "blood" or not m:
                continue
            speeds[eng] = m / blood_med
    blob.setdefault("geomean_startup_adjusted", {})["thread_1_light"] = {
        "note": (
            "max(0, median_wall - process_startup). vs Blood is that engine's "
            "startup-adjusted median divided by Blood's, the same peer/Blood "
            "formula as the rest of this note. Not the headline. Light jobs "
            "are import/startup dominated."
        ),
        "adjusted_median_s": med,
        "speedup_vs_blood": speeds,
        "queries": included,
    }


def attach_geomeans(blob: dict) -> None:
    for mode in ("thread_1", "thread_all"):
        rows = blob.get(mode) or []
        by_tier: dict[str, dict[str, list[float]]] = {}
        included: dict[str, list[str]] = {}
        for row in rows:
            if not row["engines"].get("blood", {}).get("ok"):
                continue
            b = row["engines"]["blood"]["median_s"]
            tier = row["tier"]
            included.setdefault(tier, []).append(row["id"])
            for eng, m in row["engines"].items():
                if eng == "blood" or not m.get("ok"):
                    continue
                by_tier.setdefault(tier, {}).setdefault(eng, []).append(m["median_s"] / b)
        blob.setdefault("geomean", {})[mode] = {
            tier: {eng: geomean(vs) for eng, vs in d.items()} for tier, d in by_tier.items()
        }
        blob.setdefault("geomean_queries", {})[mode] = included


def group_high_card_bench() -> dict:
    """1-thread GROUP BY ghi at 100k / 1M / 5M keys (numeric_1m / 10m / 50m)."""
    sql = "SELECT ghi, SUM(qty) AS s FROM t GROUP BY ghi"
    out = {}
    pin = "0"
    for fname, keys in (("numeric_1m.csv", 100_000), ("numeric_10m.csv", 1_000_000), ("numeric_50m.csv", 5_000_000)):
        path = DATA / fname
        if not path.exists():
            continue
        warm_file(path)
        print(f"  extra group_high {fname} ~{keys} keys", flush=True)
        cmd = blood(sql, [("t", str(path))], TYPES_NUM, 1)
        m = measure(cmd, None, pin, 5, 1)
        m["file"] = fname
        m["keys"] = keys
        out[fname] = m
    return out


def main() -> int:
    SINK.parent.mkdir(parents=True, exist_ok=True)
    if not BIN.exists():
        print("build blood-csv first", file=sys.stderr)
        return 2
    job_list = jobs_for() + join_jobs()
    resume = "--resume" in sys.argv or os.environ.get("BLOOD_CSV_RESUME") == "1"
    blob = None
    skip1: set[str] = set()
    skipa: set[str] = set()
    if resume and RESULTS.exists():
        try:
            blob = json.loads(RESULTS.read_text())
            skip1 = {r["id"] for r in blob.get("thread_1") or [] if r.get("engines")}
            skipa = {r["id"] for r in blob.get("thread_all") or [] if r.get("engines")}
            print(f"resume: skip {len(skip1)} thread_1, {len(skipa)} thread_all", flush=True)
        except json.JSONDecodeError:
            blob = None
    if blob is None:
        blob = {
            "meta": {
                "cpu": cpuinfo(),
                "nproc": NPROC,
                "platform": platform.platform(),
                "blood_cpu": "native",
                "blood_toolchain": "0.0.28",
                "page_cache": "warm (files read through once before each file's first timed job)",
                "pin": "taskset -c 0 for 1-thread; taskset -c 0..N-1 for all-cores",
                "rss": "child /proc/pid/status VmHWM, not wait4 ru_maxrss",
                "speedup": "peer_median / blood_median; >1 means Blood finished sooner",
                "tie": "ratio inside 0.95..1.05 is a tie",
                "duckdb_note": "DuckDB is normally used with its own storage or Parquet. Timed jobs are CSV scans so parse is included.",
                "float_sum": "Blood SUM(double) is sequential IEEE-754 addition in scan order.",
                "polars_engine": "collect(engine='streaming') on every LazyFrame; POLARS_MAX_THREADS set to the job's thread count",
                "wall_time": "blocking wait4; RSS sampled in a separate child",
                "headline_geomean": "medium and heavy 1-thread vs DuckDB; light is startup-dominated and is not the headline",
                "medium_heavy_reps": "≥11 interleaved for medium and heavy, both modes",
                "versions": versions(),
            },
            "startup": startup_bench(),
            "thread_1": [],
            "thread_all": [],
            "extra": {},
            "batch": {},
            "binary": {},
        }
    print("=== 1 thread ===", flush=True)
    for row in run_mode("thread_1", 1, job_list, skip1):
        blob["thread_1"].append(row)
        RESULTS.write_text(json.dumps(blob, indent=2))
    print("=== all cores ===", flush=True)
    for row in run_mode("thread_all", NPROC, job_list, skipa):
        blob["thread_all"].append(row)
        RESULTS.write_text(json.dumps(blob, indent=2))
    print("=== extras ===", flush=True)
    blob.setdefault("extra", {})
    blob["extra"]["autodetect_and_duckdb_load"] = autodectect_and_load(1)
    blob["extra"]["group_cardinalities"] = group_cardinalities()
    blob["extra"]["group_high_card_1t"] = group_high_card_bench()
    blob["batch"] = batch_bench(1)
    blob["binary"] = binary_meta()
    attach_geomeans(blob)
    attach_geomeans_startup_adjusted(blob)
    RESULTS.write_text(json.dumps(blob, indent=2))
    print("wrote", RESULTS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
