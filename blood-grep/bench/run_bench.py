#!/usr/bin/env python3
"""Fair benchmark: blood-grep vs GNU grep and official ripgrep."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BENCH = Path(__file__).resolve().parent
DATA = BENCH / "data"
BLOOD = ROOT / "blood-grep"
SINK = BENCH / "sink"
RG = os.environ.get("BLOOD_GREP_RG", "rg")
ENV = os.environ.copy()
ENV["LC_ALL"] = "C"
ENV["LANG"] = "C"

# Byte/ASCII semantics, same file set as grep -a / grep -r, grep-like output.
RG_BASE = [
    RG, "--no-config", "--no-unicode", "-uuu", "-N",
    "--no-heading", "--color", "never",
]


def which_versions():
    def ver(cmd):
        try:
            p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=ENV)
            return p.stdout.splitlines()[0]
        except Exception as e:
            return str(e)

    blood_ver = subprocess.run(["blood", "--version"], stdout=subprocess.PIPE, text=True).stdout.strip()
    rg_file = Path(RG)
    if not rg_file.exists():
        found = shutil.which(RG)
        if not found:
            raise SystemExit(f"rg missing: {RG}")
        rg_file = Path(found)
    rg_bytes = rg_file.read_bytes()
    return {
        "blood_grep": "0.1.0",
        "blood": blood_ver,
        "grep": ver(["grep", "--version"]),
        "rg": ver([str(rg_file), "--version"]),
        "rg_path": "rg",
        "rg_sha256": hashlib.sha256(rg_bytes).hexdigest(),
        "rg_release": "official BurntSushi/ripgrep 16.0.0 x86_64-unknown-linux-musl",
        "hyperfine": ver(["hyperfine", "--version"]),
        "python": platform.python_version(),
    }


def machine():
    cpu = ""
    with open("/proc/cpuinfo") as f:
        for line in f:
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    mem = ""
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemTotal"):
                mem = line.split()[1] + " kB"
                break
    avail = ""
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemAvailable"):
                avail = line.split()[1] + " kB"
                break
    return {
        "os": platform.platform(),
        "cpu": cpu,
        "nproc": os.cpu_count(),
        "mem_total": mem,
        "mem_available": avail,
        "hostname": "benchmark-host",
    }


def hyperfine(cmds: dict[str, str], warmup: int, runs: int, export: Path):
    export.parent.mkdir(parents=True, exist_ok=True)
    args = [
        "hyperfine",
        "--warmup", str(warmup),
        "--runs", str(runs),
        "--style", "none",
        "--export-json", str(export),
        "--ignore-failure",
        "--shell", "none",
    ]
    for name, cmd in cmds.items():
        args += ["--command-name", name, cmd]
    subprocess.run(args, check=True, env=ENV, stdout=subprocess.DEVNULL)
    data = json.loads(export.read_text())
    out = {}
    for r in data["results"]:
        out[r["command"]] = {
            "median_s": r["median"],
            "mean_s": r["mean"],
            "stddev_s": r["stddev"],
            "min_s": r["min"],
            "max_s": r["max"],
        }
    return out


def sh_quote(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def rg_flags(extra_grep, extra_rg):
    rg_extra = list(extra_rg)
    if "-c" in extra_grep and "--include-zero" not in rg_extra:
        rg_extra.append("--include-zero")
    return rg_extra


def tool_cmds(pattern: str, path: str, extra_grep=None, extra_rg=None, extra_blood=None, recursive=False):
    extra_grep = extra_grep or []
    extra_rg = extra_rg or []
    extra_blood = extra_blood or []
    g = ["grep", "-a", *extra_grep]
    b = [str(BLOOD), *extra_blood]
    rg_extra = rg_flags(extra_grep, extra_rg)
    r = [*RG_BASE, *rg_extra]
    r1 = [*RG_BASE, "-j1", *rg_extra]
    if recursive:
        g.append("-r")
        b.append("-r")

    def join(argv):
        return " ".join(sh_quote(x) for x in [str(SINK), *argv])

    return {
        "blood-grep": join([*b, pattern, path]),
        "grep": join([*g, pattern, path]),
        "rg": join([*r, pattern, path]),
        "rg-j1": join([*r1, pattern, path]),
    }


def Q(name, pattern, flags, *, dense=False, early_exit=False, ere=False):
    g = list(flags)
    b = list(flags)
    r = list(flags)
    if ere:
        g = ["-E", *g]
        b = ["-E", *b]
    return {
        "name": name,
        "pattern": pattern,
        "grep": g,
        "rg": r,
        "blood": b,
        "dense": dense,
        "early_exit": early_exit,
        "ere": ere,
    }


def file_queries():
    return [
        Q("rare_literal", "rare_token_ZX9", ["-F"]),
        Q("selective_literal", "needle_alpha", ["-F"]),
        Q("nomatch_literal", "NO_SUCH_TOKEN_QQQ", ["-F"]),
        Q("icase_literal", "needle_beta", ["-F", "-i"]),
        Q("word", "widget", ["-w"]),
        Q("simple_regex", r"err_[0-9]{3}", [], ere=True),
        Q("complex_regex", r"(TODO|FIXME): retry", [], ere=True),
        Q("alternation", r"alpha_hit|beta_hit", [], ere=True),
        Q("count", "needle_alpha", ["-c"]),
        Q("invert", "handle_request", ["-v"]),
        Q("context", "rare_token_ZX9", ["-F", "-C", "2"]),
        Q("files_with_matches", "needle_alpha", ["-l"], early_exit=True),
        Q("dense_literal", "handle_request", ["-F"], dense=True),
        Q("dense_regex", r"handle_[a-z]+", [], dense=True, ere=True),
    ]


def tree_queries():
    # Same selective patterns. -l on a tree still visits every file, so it is not
    # treated as the single-file early-exit case.
    qs = file_queries()
    for q in qs:
        if q["name"] == "files_with_matches":
            q["early_exit"] = False
    return qs


def repo_queries():
    return [
        Q("rare_literal", "do_sys_openat2", ["-F"]),
        Q("selective_literal", "EXPORT_SYMBOL_GPL", ["-F"]),
        Q("nomatch_literal", "NO_SUCH_TOKEN_QQQ", ["-F"]),
        Q("icase_literal", "VFS_READ", ["-F", "-i"]),
        Q("word", "printk", ["-w"]),
        Q("simple_regex", r"static int [a-z0-9_]+_init", [], ere=True),
        Q("complex_regex", r"(TODO|FIXME|XXX):", [], ere=True),
        Q("alternation", r"do_sys_openat2|vfs_read", [], ere=True),
        Q("count", "EXPORT_SYMBOL_GPL", ["-c"]),
        Q("context", "do_sys_openat2", ["-F", "-C", "2"]),
        Q("files_with_matches", "EXPORT_SYMBOL_GPL", ["-l"]),
        Q("dense_literal", "return", ["-F"], dense=True),
    ]


def geomean(xs):
    xs = [x for x in xs if x and x > 0]
    if not xs:
        return None
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def run_to_file(argv, dest: Path):
    with dest.open("wb") as out:
        p = subprocess.run(argv, stdout=out, stderr=subprocess.PIPE, env=ENV)
    return p.returncode


def sorted_digest(path: Path):
    lines = path.read_bytes().splitlines()
    lines.sort()
    h = hashlib.sha256()
    for line in lines:
        h.update(line)
        h.update(b"\n")
    return h.hexdigest(), len(lines)


def verify_same(query, path, recursive=False):
    g = ["grep", "-a", *query["grep"]]
    b = [str(BLOOD), *query["blood"]]
    r = [*RG_BASE, *rg_flags(query["grep"], query["rg"])]
    if recursive:
        g.append("-r")
        b.append("-r")
    tmp = BENCH / "eqtmp"
    tmp.mkdir(exist_ok=True)
    gp, bp, rp = tmp / "grep.out", tmp / "blood.out", tmp / "rg.out"
    gc = run_to_file([*g, query["pattern"], path], gp)
    bc = run_to_file([*b, query["pattern"], path], bp)
    rc = run_to_file([*r, query["pattern"], path], rp)
    gd, gl = sorted_digest(gp)
    bd, bl = sorted_digest(bp)
    rd, rl = sorted_digest(rp)
    return {
        "grep_blood_equal": gd == bd,
        "grep_rg_equal": gd == rd,
        "grep_exit": gc,
        "blood_exit": bc,
        "rg_exit": rc,
        "output_lines": gl,
        "blood_lines": bl,
        "rg_lines": rl,
    }


def match_count(query, path, recursive=False):
    """Selected-line count under the same match flags, ignoring output mode."""
    flags = [f for f in query["grep"] if f not in ("-c", "-l", "-C", "-A", "-B", "2")]
    # rebuild from query flags, dropping output-mode and context numeric args
    cleaned = []
    skip_next = False
    for f in query["grep"]:
        if skip_next:
            skip_next = False
            continue
        if f in ("-c", "-l"):
            continue
        if f in ("-C", "-A", "-B"):
            skip_next = True
            continue
        cleaned.append(f)
    argv = ["grep", "-a", *cleaned, "-c"]
    if recursive:
        argv.append("-r")
    argv += [query["pattern"], path]
    p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ENV)
    total = 0
    text = p.stdout.decode("utf-8", "replace")
    if recursive:
        for line in text.splitlines():
            if ":" in line:
                try:
                    total += int(line.rsplit(":", 1)[1])
                except ValueError:
                    pass
    else:
        try:
            total = int(text.strip() or "0")
        except ValueError:
            total = 0
    return total


def time_batch(cmd: list[str], n: int, parallel: int):
    t0 = time.perf_counter()
    if parallel <= 1:
        for _ in range(n):
            subprocess.run([str(SINK), *cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENV)
    else:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=parallel) as ex:
            list(ex.map(lambda _: subprocess.run([str(SINK), *cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENV), range(n)))
    return time.perf_counter() - t0


def rss_cpu(cmd: list[str]):
    p = subprocess.run(
        ["/usr/bin/time", "-f", "%e %U %S %M", str(SINK), *cmd],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env=ENV,
        text=True,
    )
    line = p.stderr.strip().splitlines()[-1]
    e, u, s, m = line.split()
    return {"elapsed_s": float(e), "user_s": float(u), "sys_s": float(s), "max_rss_kb": int(m)}


def median_resource(cmd, repeats=3):
    samples = [rss_cpu(cmd) for _ in range(repeats)]
    return {
        "elapsed_s": statistics.median(s["elapsed_s"] for s in samples),
        "user_s": statistics.median(s["user_s"] for s in samples),
        "sys_s": statistics.median(s["sys_s"] for s in samples),
        "max_rss_kb": int(statistics.median(s["max_rss_kb"] for s in samples)),
        "samples": samples,
    }


def binary_info():
    path = BLOOD
    size = path.stat().st_size
    loc = 0
    for p in ROOT.glob("*.blood"):
        if p.name.endswith("_tests.blood"):
            continue
        loc += sum(1 for _ in p.open())
    ldd = subprocess.run(["ldd", str(path)], stdout=subprocess.PIPE, text=True).stdout
    libs = []
    for ln in ldd.splitlines():
        name = ln.strip().split()[0] if ln.strip() else ""
        if name:
            libs.append(name)
    return {"bytes": size, "loc_blood": loc, "ldd": libs}


def ensure_sink():
    src = BENCH / "sink.c"
    if (not SINK.exists()) or SINK.stat().st_mtime < src.stat().st_mtime:
        subprocess.run(["cc", "-O2", "-o", str(SINK), str(src)], check=True)


def record_query(results, timing_rows, tier, query, path, recursive, warmup, runs, export):
    eq = verify_same(query, path, recursive=recursive)
    matches = match_count(query, path, recursive=recursive)
    eq.update({
        "tier": tier,
        "query": query["name"],
        "pattern": query["pattern"],
        "flags": query["grep"],
        "dense": query["dense"],
        "early_exit": query["early_exit"],
        "match_count": matches,
    })
    results["equivalence"].append(eq)
    if not (eq["grep_blood_equal"] and eq["grep_rg_equal"] and eq["grep_exit"] == eq["blood_exit"] == eq["rg_exit"]):
        print("EQUIV FAIL", tier, query["name"], eq, flush=True)
    cmds = tool_cmds(query["pattern"], path, query["grep"], query["rg"], query["blood"], recursive=recursive)
    recs = hyperfine(cmds, warmup=warmup, runs=runs, export=export)
    recs_out = {
        "pattern": query["pattern"],
        "flags": query["grep"],
        "dense": query["dense"],
        "early_exit": query["early_exit"],
        "match_count": matches,
        "output_lines": eq["output_lines"],
        "tools": recs,
    }
    for tool, recd in recs.items():
        timing_rows.append({
            "tier": tier,
            "query": query["name"],
            "tool": tool,
            "match_count": matches,
            "output_lines": eq["output_lines"],
            "dense": int(query["dense"]),
            "early_exit": int(query["early_exit"]),
            **recd,
        })
    print(
        f"{tier:10} {query['name']:20} matches={matches:<8} blood={recs['blood-grep']['median_s']*1000:.2f}ms "
        f"grep={recs['grep']['median_s']*1000:.2f}ms rg={recs['rg']['median_s']*1000:.2f}ms",
        flush=True,
    )
    return recs_out


def geom_for(table, predicate):
    out = {}
    for base in ("grep", "rg", "rg-j1"):
        speeds = []
        for rec in table.values():
            if not predicate(rec):
                continue
            speeds.append(rec["tools"][base]["median_s"] / rec["tools"]["blood-grep"]["median_s"])
        out[base] = geomean(speeds)
    return out


def main():
    ensure_sink()
    rg_path = Path(RG)
    if rg_path.is_absolute() or os.sep in RG:
        if not rg_path.exists():
            raise SystemExit(f"rg missing: {RG}")
    elif not shutil.which(RG):
        raise SystemExit("rg missing: set BLOOD_GREP_RG to the official ripgrep binary")
    if not (DATA / "medium.txt").exists():
        subprocess.run(["python3", str(BENCH / "gen_data.py")], check=True)

    results = {
        "machine": machine(),
        "versions": which_versions(),
        "binary": binary_info(),
        "methodology": {
            "timer": "hyperfine medians",
            "speedup": "baseline_median / blood_median; >1 means blood-grep faster",
            "env": "LC_ALL=C LANG=C",
            "rg": "official rg --no-config --no-unicode -uuu -N --no-heading --color never; -c uses --include-zero",
            "grep": "GNU grep -a",
            "output": "bench/sink binds stdout to an unlinked regular file",
            "shell": "none",
            "match_count": "selected lines from GNU grep -c under the same match flags; context and output-mode flags are stripped first",
            "runs": "startup 30, light 25, medium 15, heavy 7, directory 12, repo 7, scaling 12/6/3, batch 7 trials after 20 warmups",
        },
        "queries": {},
        "tiers": {},
        "startup": {},
        "scaling": [],
        "batch": [],
        "directory": {},
        "repo": {},
        "heavy_resources": {},
        "rg_sensitivity": [],
        "equivalence": [],
        "geomean_speedup": {},
        "query_catalog": {
            "file": file_queries(),
            "directory": tree_queries(),
            "repo": repo_queries(),
        },
    }
    timing_rows = []

    empty = str(DATA / "empty.txt")
    cmds = tool_cmds("nomatch", empty, ["-F"], ["-F"], ["-F"])
    st = hyperfine(cmds, warmup=5, runs=30, export=BENCH / "hf_startup.json")
    results["startup"] = {"startup": {"pattern": "nomatch", "flags": ["-F"], "dense": False, "early_exit": False, "match_count": 0, "output_lines": 0, "tools": st}}
    for tool, rec in st.items():
        timing_rows.append({"tier": "startup", "query": "startup", "tool": tool, "match_count": 0, "output_lines": 0, "dense": 0, "early_exit": 0, **rec})

    tiers = [
        ("light", str(DATA / "light.txt"), 5, 25),
        ("medium", str(DATA / "medium.txt"), 4, 15),
        ("heavy", str(DATA / "heavy.txt"), 2, 7),
    ]
    for tier, path, warmup, runs in tiers:
        results["tiers"][tier] = {}
        for query in file_queries():
            results["tiers"][tier][query["name"]] = record_query(
                results, timing_rows, tier, query, path, False, warmup, runs, BENCH / f"hf_{tier}_{query['name']}.json"
            )

    tree = str(DATA / "tree")
    results["directory"] = {}
    for query in tree_queries():
        results["directory"][query["name"]] = record_query(
            results, timing_rows, "directory", query, tree, True, 3, 12, BENCH / f"hf_dir_{query['name']}.json"
        )

    repo = Path(os.environ.get("BLOOD_GREP_CORPUS", str(BENCH / "corpus" / "linux-src")))
    if repo.exists():
        results["repo"] = {}
        try:
            results["repo_path"] = str(repo.resolve().relative_to(ROOT))
        except ValueError:
            results["repo_path"] = repo.name
        for query in repo_queries():
            results["repo"][query["name"]] = record_query(
                results, timing_rows, "repo", query, str(repo), True, 2, 7, BENCH / f"hf_repo_{query['name']}.json"
            )

    scale_files = sorted(DATA.glob("scale_*.txt"), key=lambda p: p.stat().st_size)
    for p in scale_files:
        sz = p.stat().st_size
        runs = 12 if sz < 10_000_000 else (6 if sz < 200_000_000 else 3)
        cmds = tool_cmds("rare_token_ZX9", str(p), ["-F"], ["-F"], ["-F"])
        recs = hyperfine(cmds, warmup=1, runs=runs, export=BENCH / f"hf_scale_{sz}.json")
        results["scaling"].append({"bytes": sz, "pattern": "rare_token_ZX9", "flags": ["-F"], "tools": recs})
        for tool, recd in recs.items():
            timing_rows.append({"tier": "scaling", "query": str(sz), "tool": tool, "match_count": "", "output_lines": "", "dense": 0, "early_exit": 0, **recd})
        print(f"scale      {sz:12} blood={recs['blood-grep']['median_s']*1000:.2f}ms", flush=True)

    batch_file = str(DATA / "batch.txt")
    for n in (500, 1000):
        for parallel in (1, 4):
            rec = {"n": n, "parallel": parallel, "trials": 7, "tools": {}}
            for tool, argv in {
                "blood-grep": [str(BLOOD), "-F", "rare_token_ZX9", batch_file],
                "grep": ["grep", "-a", "-F", "rare_token_ZX9", batch_file],
                "rg": [*RG_BASE, "-F", "rare_token_ZX9", batch_file],
                "rg-j1": [*RG_BASE, "-j1", "-F", "rare_token_ZX9", batch_file],
            }.items():
                # warmup
                time_batch(argv, 20, 1)
                samples = [time_batch(argv, n, parallel) for _ in range(7)]
                med = statistics.median(samples)
                rec["tools"][tool] = {
                    "median_s": med,
                    "mean_s": statistics.mean(samples),
                    "stdev_s": statistics.stdev(samples),
                    "min_s": min(samples),
                    "max_s": max(samples),
                    "invocations_per_s": n / med,
                    "samples_s": samples,
                }
            rec["pattern"] = "rare_token_ZX9"
            rec["flags"] = ["-F"]
            rec["match_count"] = 1
            results["batch"].append(rec)
            print(f"batch n={n} p={parallel} blood={rec['tools']['blood-grep']['median_s']:.3f}s", flush=True)

    heavy = str(DATA / "heavy.txt")
    resource_queries = [
        Q("rare_literal", "rare_token_ZX9", ["-F"]),
        Q("nomatch_literal", "NO_SUCH_TOKEN_QQQ", ["-F"]),
        Q("selective_regex", r"err_[0-9]{3}", [], ere=True),
        Q("dense_literal", "handle_request", ["-F"], dense=True),
    ]
    results["heavy_resources"] = {}
    for query in resource_queries:
        qname = query["name"]
        results["heavy_resources"][qname] = {}
        variants = {
            "blood-grep": [str(BLOOD), *query["blood"], query["pattern"], heavy],
            "grep": ["grep", "-a", *query["grep"], query["pattern"], heavy],
            "rg": [*RG_BASE, *query["rg"], query["pattern"], heavy],
            "rg-j1": [*RG_BASE, "-j1", *query["rg"], query["pattern"], heavy],
            "rg-no-mmap": [*RG_BASE, "--no-mmap", *query["rg"], query["pattern"], heavy],
            "rg-j1-no-mmap": [*RG_BASE, "-j1", "--no-mmap", *query["rg"], query["pattern"], heavy],
        }
        for tool, argv in variants.items():
            results["heavy_resources"][qname][tool] = median_resource(argv)
            print("resource", qname, tool, results["heavy_resources"][qname][tool]["max_rss_kb"], flush=True)

    # Sensitivity: --no-unicode and -uuu are required for grep semantics and the
    # same file set. Measure whether those flags change rg time on ASCII files.
    sensitivity_cases = [
        ("medium", str(DATA / "medium.txt"), "selective_literal", "needle_alpha", ["-F"]),
        ("medium", str(DATA / "medium.txt"), "nomatch_literal", "NO_SUCH_TOKEN_QQQ", ["-F"]),
        ("heavy", str(DATA / "heavy.txt"), "selective_literal", "needle_alpha", ["-F"]),
        ("heavy", str(DATA / "heavy.txt"), "nomatch_literal", "NO_SUCH_TOKEN_QQQ", ["-F"]),
    ]
    for tier, path, qname, pattern, flags in sensitivity_cases:
        variants = {
            "rg-fair": [*RG_BASE, *flags, pattern, path],
            "rg-unicode-uuu": [RG, "--no-config", "-uuu", "-N", "--no-heading", "--color", "never", *flags, pattern, path],
            "rg-default-flags": [RG, "--no-config", "-N", "--no-heading", "--color", "never", *flags, pattern, path],
        }
        cmds = {name: " ".join(sh_quote(x) for x in [str(SINK), *argv]) for name, argv in variants.items()}
        runs = 12 if tier == "medium" else 5
        recs = hyperfine(cmds, warmup=3, runs=runs, export=BENCH / f"hf_sens_{tier}_{qname}.json")
        results["rg_sensitivity"].append({"tier": tier, "query": qname, "pattern": pattern, "flags": flags, "tools": recs})
        print(
            f"sens {tier:6} {qname:18} fair={recs['rg-fair']['median_s']*1000:.2f}ms "
            f"unicode={recs['rg-unicode-uuu']['median_s']*1000:.2f}ms "
            f"default={recs['rg-default-flags']['median_s']*1000:.2f}ms",
            flush=True,
        )

    def add_geoms(name, table):
        results["geomean_speedup"][name] = {
            "all": geom_for(table, lambda rec: True),
            "selective": geom_for(table, lambda rec: (not rec["dense"]) and (not rec["early_exit"])),
            "dense": geom_for(table, lambda rec: rec["dense"]),
            "early_exit": geom_for(table, lambda rec: rec["early_exit"]),
        }

    add_geoms("startup", results["startup"])
    for tier, table in results["tiers"].items():
        add_geoms(tier, table)
    add_geoms("directory", results["directory"])
    if results["repo"]:
        add_geoms("repo", results["repo"])

    (BENCH / "results.json").write_text(json.dumps(results, indent=2))
    with (BENCH / "timing.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[
            "tier", "query", "tool", "median_s", "mean_s", "stddev_s", "min_s", "max_s",
            "match_count", "output_lines", "dense", "early_exit",
        ])
        w.writeheader()
        w.writerows(timing_rows)
    with (BENCH / "batch.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["n", "parallel", "tool", "median_s", "mean_s", "stdev_s", "min_s", "max_s", "invocations_per_s"])
        for rec in results["batch"]:
            for tool, v in rec["tools"].items():
                w.writerow([rec["n"], rec["parallel"], tool, v["median_s"], v["mean_s"], v["stdev_s"], v["min_s"], v["max_s"], v["invocations_per_s"]])
    with (BENCH / "scaling.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["bytes", "tool", "median_s"])
        for row in results["scaling"]:
            for tool, v in row["tools"].items():
                w.writerow([row["bytes"], tool, v["median_s"]])
    with (BENCH / "resources.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["query", "tool", "elapsed_s", "user_s", "sys_s", "max_rss_kb", "mmap"])
        for qname, tools in results["heavy_resources"].items():
            for tool, v in tools.items():
                mmap = "default-mmap" if tool in ("rg", "rg-j1") else ("no-mmap" if "no-mmap" in tool else "n/a")
                w.writerow([qname, tool, v["elapsed_s"], v["user_s"], v["sys_s"], v["max_rss_kb"], mmap])
    print("wrote results")


if __name__ == "__main__":
    main()
