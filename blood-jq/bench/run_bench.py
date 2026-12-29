#!/usr/bin/env python3
"""Full hyperfine + GNU time benchmark campaign: blood-jq vs jq."""
from __future__ import annotations

import csv
import json
import os
import platform
import re
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = Path(__file__).resolve().parent
DATA = BENCH / "data"
BJ = ROOT / "blood-jq"
JQ = shutil.which("jq") or "jq"


def sh(cmd, **kw):
    return subprocess.run(cmd, check=True, text=True, capture_output=True, **kw)


def capture(cmd) -> str:
    p = subprocess.run(cmd, text=True, capture_output=True)
    return (p.stdout or p.stderr or "").strip()


def machine_specs() -> dict:
    cpu = ""
    cores = os.cpu_count() or 0
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        cpu = platform.processor()
    mem_kb = 0
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                mem_kb = int(line.split()[1])
                break
    except OSError:
        pass
    return {
        "cpu_model": cpu,
        "cores": cores,
        "ram_bytes": mem_kb * 1024,
        "ram_human": f"{mem_kb / 1024 / 1024:.1f} GiB",
        "kernel": platform.release(),
        "os": platform.platform(),
        "blood_version": capture(["blood", "--version"]),
        "jq_version": capture(["jq", "--version"]),
        "hyperfine_version": capture(["hyperfine", "--version"]),
        "python": platform.python_version(),
    }


def hyperfine(name: str, jq_cmd: str, bj_cmd: str, warmup: int, runs: int, export: Path) -> dict:
    export.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "hyperfine",
        "--warmup", str(warmup),
        "--min-runs", str(runs),
        "--style", "none",
        "--export-json", str(export),
        "-n", "jq", jq_cmd,
        "-n", "blood-jq", bj_cmd,
    ]
    subprocess.run(cmd, check=True)
    data = json.loads(export.read_text())
    out = {"name": name}
    for r in data["results"]:
        key = "jq" if r["command"] == "jq" else "blood"
        times = r["times"]
        times_sorted = sorted(times)
        median = r.get("median", times_sorted[len(times_sorted) // 2])
        out[f"{key}_median_s"] = median
        out[f"{key}_mean_s"] = r["mean"]
        out[f"{key}_stddev_s"] = r["stddev"]
        out[f"{key}_min_s"] = r["min"]
        out[f"{key}_max_s"] = r["max"]
    jq_m = out["jq_median_s"]
    bj_m = out["blood_median_s"]
    out["speedup"] = (jq_m / bj_m) if bj_m else None
    return out


def gnu_time(cmd: str) -> dict:
    p = subprocess.run(
        ["/usr/bin/time", "-v", "bash", "-lc", cmd],
        text=True,
        capture_output=True,
    )
    err = p.stderr
    def grab(label, cast=float):
        m = re.search(rf"{re.escape(label)}:\s*(.+)", err)
        if not m:
            return None
        val = m.group(1).strip()
        try:
            return cast(val)
        except Exception:
            return val
    rss_kb = grab("Maximum resident set size (kbytes)", int)
    user = grab("User time (seconds)", float)
    sys_t = grab("System time (seconds)", float)
    wall = grab("Elapsed (wall clock) time (h:mm:ss or m:ss)", str)
    return {
        "exit": p.returncode,
        "rss_kb": rss_kb,
        "rss_mib": (rss_kb / 1024.0) if rss_kb is not None else None,
        "user_s": user,
        "sys_s": sys_t,
        "cpu_s": (user or 0) + (sys_t or 0) if user is not None else None,
        "wall": wall,
        "stderr_tail": "\n".join(err.splitlines()[-8:]),
    }


def outputs_equal(jq_cmd: str, bj_cmd: str) -> bool:
    a = subprocess.run(jq_cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    b = subprocess.run(bj_cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return a.returncode == 0 and b.returncode == 0 and a.stdout == b.stdout


def q(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def main() -> None:
    if not (DATA / "manifest.json").exists():
        subprocess.run(["python3", str(BENCH / "gen_data.py")], check=True)
    specs = machine_specs()
    hf_dir = BENCH / "hyperfine"
    hf_dir.mkdir(exist_ok=True)
    timing_rows = []
    results = {
        "specs": specs,
        "binary": {},
        "startup": {},
        "light": [],
        "medium": [],
        "heavy": [],
        "batch": [],
        "scaling": [],
    }

    # binary / linkage
    def sanitize_ldd(text: str) -> str:
        lines = []
        for line in text.splitlines():
            line = re.sub(r"\s*\(0x[0-9a-fA-F]+\)", "", line).strip()
            if line:
                lines.append(line)
        return "\n".join(lines)

    results["binary"] = {
        "path": "blood-jq",
        "size_bytes": BJ.stat().st_size,
        "ldd": sanitize_ldd(capture(["ldd", str(BJ)])),
        "jq_size_bytes": Path(shutil.which("jq")).stat().st_size if shutil.which("jq") else None,
        "jq_ldd": sanitize_ldd(capture(["ldd", shutil.which("jq")])) if shutil.which("jq") else "",
    }

    def add_timing(tier, query, rec, extra=None):
        row = {
            "tier": tier,
            "query": query,
            "jq_median_s": rec.get("jq_median_s"),
            "blood_median_s": rec.get("blood_median_s"),
            "speedup": rec.get("speedup"),
            "jq_mean_s": rec.get("jq_mean_s"),
            "blood_mean_s": rec.get("blood_mean_s"),
        }
        if extra:
            row.update(extra)
        timing_rows.append(row)

    # Startup
    rec = hyperfine(
        "startup",
        "jq -n null",
        f"{BJ} -n null",
        warmup=3,
        runs=20,
        export=hf_dir / "startup.json",
    )
    results["startup"] = rec
    add_timing("startup", "-n null", rec)

    light_queries = [
        ("identity", ".", ["-c"], "light.json"),
        ("compact", ".", ["-c"], "light.json"),
        ("raw_field", ".[].name", ["-r"], "light.json"),
        ("map_select", "map(select(.ok))", ["-c"], "light.json"),
        ("reshape", "map({id, name, city: .nested.city})", ["-c"], "light.json"),
        ("sort_by", "sort_by(.score)", ["-c"], "light.json"),
        ("group_by_count", "group_by(.nested.city) | map({city: .[0].nested.city, n: length})", ["-c"], "light.json"),
        ("keys", "keys", ["-c"], "light.json"),
        ("recurse", "[..] | length", ["-c"], "light.json"),
        ("reduce_sum", "reduce .[].score as $x (0; . + $x)", ["-c"], "light.json"),
        ("sort_keys", ".", ["-cS"], "light.json"),
        ("ndjson_filter", "select(.ok) | .id", ["-c"], "light.ndjson"),
    ]
    medium_queries = [
        ("identity", ".", ["-c"], "medium.json"),
        ("compact", ".", ["-c"], "medium.json"),
        ("raw_field", ".[].name", ["-r"], "medium.json"),
        ("map_select", "map(select(.ok))", ["-c"], "medium.json"),
        ("reshape", "map({id, name, city: .nested.city})", ["-c"], "medium.json"),
        ("sort_by", "sort_by(.score)", ["-c"], "medium.json"),
        ("group_by_count", "group_by(.nested.city) | map({city: .[0].nested.city, n: length})", ["-c"], "medium.json"),
        ("keys", ".[0] | keys", ["-c"], "medium.json"),
        ("recurse", "[..] | length", ["-c"], "medium.json"),
        ("reduce_sum", "reduce .[].score as $x (0; . + $x)", ["-c"], "medium.json"),
        ("sort_keys", ".[0:20] | map(to_entries | from_entries)", ["-cS"], "medium.json"),
        ("ndjson_filter", "select(.ok) | .id", ["-c"], "medium.ndjson"),
    ]
    heavy_queries = [
        ("identity", ".", ["-c"], "heavy.json"),
        ("compact", ".", ["-c"], "heavy.json"),
        ("field_extract", ".[].id", ["-c"], "heavy.json"),
        ("select_filter", "map(select(.ok))", ["-c"], "heavy.json"),
        ("map_transform", "map({id, name, score})", ["-c"], "heavy.json"),
        ("sort_by", "sort_by(.score)", ["-c"], "heavy.json"),
        ("group_by", "group_by(.nested.city) | length", ["-c"], "heavy.json"),
        ("reduce_agg", "reduce .[].score as $x (0; . + $x)", ["-c"], "heavy.json"),
        ("recurse", "[..] | length", ["-c"], "heavy.json"),
        ("deep_nested", ".. | .leaf? // empty", ["-c"], "heavy_deep.json"),
        ("wide_object", "keys | length", ["-c"], "heavy_wide.json"),
        ("ndjson_filter", "select(.ok) | .id", ["-c"], "heavy.ndjson"),
    ]

    def run_tier(tier, queries, warmup, runs, measure_mem=False):
        bucket = []
        for name, filt, flags, fname in queries:
            path = DATA / fname
            flag_s = " ".join(flags)
            jq_cmd = f"jq {flag_s} {q(filt)} {q(str(path))} > /dev/null"
            bj_cmd = f"{BJ} {flag_s} {q(filt)} {q(str(path))} > /dev/null"
            rec = hyperfine(f"{tier}:{name}", jq_cmd, bj_cmd, warmup, runs, hf_dir / f"{tier}_{name}.json")
            rec["query"] = name
            rec["filter"] = filt
            rec["file"] = fname
            rec["bytes"] = path.stat().st_size
            rec["output_exact"] = outputs_equal(
                f"jq {flag_s} {q(filt)} {q(str(path))}",
                f"{BJ} {flag_s} {q(filt)} {q(str(path))}",
            )
            extra = {"output_exact": rec["output_exact"], "bytes": rec["bytes"]}
            if measure_mem:
                jq_t = gnu_time(jq_cmd)
                bj_t = gnu_time(bj_cmd)
                rec["jq_rss_mib"] = jq_t["rss_mib"]
                rec["blood_rss_mib"] = bj_t["rss_mib"]
                rec["jq_cpu_s"] = jq_t["cpu_s"]
                rec["blood_cpu_s"] = bj_t["cpu_s"]
                rec["jq_user_s"] = jq_t["user_s"]
                rec["jq_sys_s"] = jq_t["sys_s"]
                rec["blood_user_s"] = bj_t["user_s"]
                rec["blood_sys_s"] = bj_t["sys_s"]
                extra.update({
                    "jq_rss_mib": rec["jq_rss_mib"],
                    "blood_rss_mib": rec["blood_rss_mib"],
                    "jq_cpu_s": rec["jq_cpu_s"],
                    "blood_cpu_s": rec["blood_cpu_s"],
                })
            bucket.append(rec)
            add_timing(tier, name, rec, extra)
            print(f"{tier:8s} {name:16s} jq={rec['jq_median_s']:.4f}s bj={rec['blood_median_s']:.4f}s speedup={rec['speedup']:.3f} exact={rec['output_exact']}")
        return bucket

    results["light"] = run_tier("light", light_queries, warmup=2, runs=10)
    results["medium"] = run_tier("medium", medium_queries, warmup=1, runs=6)
    results["heavy"] = run_tier("heavy", heavy_queries, warmup=0, runs=3, measure_mem=True)

    # Batch
    batch_rows = []
    for n, folder in [(500, "batch500"), (1000, "batch1000")]:
        d = DATA / folder
        files = sorted(d.glob("*.json"))
        assert len(files) == n
        for mode, xargs_p in [("sequential", 1), ("parallel_j4", 4)]:
            for tool, binary in [("jq", "jq"), ("blood-jq", str(BJ))]:
                cmd = (
                    f"find {q(str(d))} -name '*.json' | sort | "
                    f"xargs -P{xargs_p} -n1 {binary} -c . > /dev/null"
                )
                # wall via hyperfine single command
                export = hf_dir / f"batch_{n}_{mode}_{tool}.json"
                subprocess.run(
                    [
                        "hyperfine", "--warmup", "0", "--min-runs", "3", "--style", "none",
                        "--export-json", str(export), cmd,
                    ],
                    check=True,
                )
                data = json.loads(export.read_text())["results"][0]
                times_sorted = sorted(data["times"])
                median = data.get("median", times_sorted[len(times_sorted) // 2])
                thr = n / median if median else None
                row = {
                    "files": n,
                    "mode": mode,
                    "tool": tool,
                    "median_s": median,
                    "files_per_s": thr,
                }
                batch_rows.append(row)
                print(f"batch {n} {mode:12s} {tool:8s} {median:.4f}s  {thr:.1f} files/s")
        # speedup sequential and parallel
    results["batch"] = batch_rows

    # Scaling
    scale_queries = [
        ("compact_copy", ".", ["-c"]),
        ("field_extract", ".[].id", ["-c"]),
        ("filter_map", "map(select(.ok) | {id, score})", ["-c"]),
    ]
    for label in ["1kb", "10kb", "100kb", "1mb", "10mb", "50mb", "100mb"]:
        path = DATA / f"scale_{label}.json"
        for qname, filt, flags in scale_queries:
            flag_s = " ".join(flags)
            jq_cmd = f"jq {flag_s} {q(filt)} {q(str(path))} > /dev/null"
            bj_cmd = f"{BJ} {flag_s} {q(filt)} {q(str(path))} > /dev/null"
            runs = 8 if path.stat().st_size < 5_000_000 else 3
            rec = hyperfine(
                f"scale:{label}:{qname}",
                jq_cmd, bj_cmd,
                warmup=1 if path.stat().st_size < 5_000_000 else 0,
                runs=runs,
                export=hf_dir / f"scale_{label}_{qname}.json",
            )
            rec["size_label"] = label
            rec["bytes"] = path.stat().st_size
            rec["query"] = qname
            rec["output_exact"] = outputs_equal(
                f"jq {flag_s} {q(filt)} {q(str(path))}",
                f"{BJ} {flag_s} {q(filt)} {q(str(path))}",
            )
            results["scaling"].append(rec)
            add_timing("scaling", f"{label}:{qname}", rec, {"bytes": rec["bytes"], "output_exact": rec["output_exact"]})
            print(f"scale {label:6s} {qname:14s} jq={rec['jq_median_s']:.4f}s bj={rec['blood_median_s']:.4f}s speedup={rec['speedup']:.3f}")

    # LOC
    blood_files = list(ROOT.glob("*.blood"))
    src_loc = 0
    test_loc = 0
    for p in blood_files:
        n = sum(1 for line in p.read_text().splitlines() if line.strip())
        if p.name.endswith("_tests.blood") or p.name == "unit_tests.blood":
            test_loc += n
        else:
            src_loc += n
    results["loc"] = {"blood_src": src_loc, "blood_tests": test_loc}

    # write outputs
    (BENCH / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    with (BENCH / "timing.csv").open("w", newline="", encoding="utf-8") as f:
        fields = sorted({k for row in timing_rows for k in row})
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(timing_rows)
    with (BENCH / "batch.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["files", "mode", "tool", "median_s", "files_per_s"])
        w.writeheader()
        w.writerows(batch_rows)
    print("wrote bench/results.json timing.csv batch.csv")


if __name__ == "__main__":
    main()
