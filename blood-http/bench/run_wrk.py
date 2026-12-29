#!/usr/bin/env python3
"""Two-core capacity sweep with wrk.

oha on two load-generator cores topped out near 230k req/s even after its
worker threads were matched to those cores. wrk reached higher throughput on
the same pins, so this sweep is the multi-core capacity measurement.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run as bench

ROOT = bench.ROOT
OUT = bench.OUT
TMP = bench.TMP
WRK = os.environ.get("WRK_BIN", "wrk")
WARMUP = os.environ.get("BENCH_WARMUP", "2s")
DURATION = os.environ.get("BENCH_DURATION", "4s")
REPEATS = int(os.environ.get("BENCH_REPEATS", "3"))
CFG_NAME = "2core"
CFG = bench.CONFIGS[CFG_NAME]


def lua_for(workload: dict, keepalive: bool) -> Path | None:
    if workload["method"] == "GET" and keepalive:
        return None
    TMP.mkdir(parents=True, exist_ok=True)
    path = TMP / ("wrk-post.lua" if workload["method"] == "POST" else "wrk-close.lua")
    lines = []
    if workload["method"] == "POST":
        lines += [
            'wrk.method = "POST"',
            f'wrk.body = "{workload.get("body", "")}"',
            'wrk.headers["Content-Type"] = "application/octet-stream"',
        ]
    if not keepalive:
        lines.append('wrk.headers["Connection"] = "close"')
    path.write_text("\n".join(lines) + "\n")
    return path


def parse_latency_ms(text: str, label: str) -> float:
    match = re.search(rf"^\s*{re.escape(label)}\s+([0-9.]+)(us|ms|s)\s*$", text, re.M)
    if not match:
        return 0.0
    value = float(match.group(1))
    unit = match.group(2)
    if unit == "us":
        return value / 1000.0
    if unit == "s":
        return value * 1000.0
    return value


def parse_wrk(text: str) -> dict:
    rps_match = re.search(r"Requests/sec:\s+([0-9.]+)", text)
    err_match = re.search(r"Socket errors:.*", text)
    non2xx = re.search(r"Non-2xx or 3xx responses:\s+([0-9]+)", text)
    requests = re.search(r"([0-9]+) requests in ", text)
    errors = 0
    if err_match:
        errors += sum(int(n) for n in re.findall(r"([0-9]+)", err_match.group(0).split(":", 1)[1]))
    if non2xx:
        errors += int(non2xx.group(1))
    total = int(requests.group(1)) if requests else 0
    return {
        "rps": float(rps_match.group(1)) if rps_match else 0.0,
        "p50_ms": parse_latency_ms(text, "50%"),
        "p90_ms": parse_latency_ms(text, "90%"),
        "p99_ms": parse_latency_ms(text, "99%"),
        "p999_ms": None,
        "errors": errors,
        "total": total,
        "success_rate": 1.0 if total and errors == 0 else (0.0 if total == 0 else max(0.0, 1.0 - errors / total)),
        "raw_tail": text[-400:],
    }


def wrk_cmd(port: int, workload: dict, conc: int, duration: str, keepalive: bool) -> list[str]:
    # wrk requires connections >= threads.
    threads = min(bench.cpu_count(CFG["load_cpus"]), conc)
    cmd = [
        "taskset", "-c", CFG["load_cpus"], WRK,
        "-t", str(threads), "-c", str(conc), "-d", duration, "--latency", "--timeout", "10s",
    ]
    script = lua_for(workload, keepalive)
    if script is not None:
        cmd += ["-s", str(script)]
    cmd.append(f"http://{bench.HOST}:{port}{workload['path']}")
    return cmd


def measure(proc: subprocess.Popen, port: int, workload: dict, conc: int, keepalive: bool) -> dict:
    cmd = wrk_cmd(port, workload, conc, DURATION, keepalive)
    t0 = time.time()
    cpu0 = bench.tree_cpu_ticks(proc.pid)
    load = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    load0 = bench.tree_cpu_ticks(load.pid)
    load_last = load0
    while load.poll() is None:
        load_last = bench.tree_cpu_ticks(load.pid)
        time.sleep(0.05)
    raw, _ = load.communicate()
    t1 = time.time()
    cpu1 = bench.tree_cpu_ticks(proc.pid)
    rss = bench.tree_rss_kb(proc.pid)
    dt = max(t1 - t0, 1e-6)
    parsed = parse_wrk(raw)
    parsed.update({
        "server_cpu_pct": ((cpu1 - cpu0) / bench.clk()) / dt * 100.0,
        "server_rss_kb": rss,
        "load_cpu_pct": ((load_last - load0) / bench.clk()) / dt * 100.0,
    })
    if load.returncode not in (0, None):
        parsed["success_rate"] = 0.0
        parsed["wrk_exit"] = load.returncode
    return parsed


def cell(server: str, workload: str, conc: int, keepalive: bool, runs: list[dict]) -> dict:
    return {
        "server": server,
        "config": CFG_NAME,
        "generator": "wrk",
        "workload": workload,
        "concurrency": conc,
        "keepalive": keepalive,
        "runs": runs,
        "rps_median": bench.median_metric(runs, "rps"),
        "rps_stdev": bench.stdev_metric(runs, "rps"),
        "p50_ms_median": bench.median_metric(runs, "p50_ms"),
        "p90_ms_median": bench.median_metric(runs, "p90_ms"),
        "p99_ms_median": bench.median_metric(runs, "p99_ms"),
        "p999_ms_median": None,
        "cpu_median": bench.median_metric(runs, "server_cpu_pct"),
        "load_cpu_median": bench.median_metric(runs, "load_cpu_pct"),
        "rss_median_kb": bench.median_metric(runs, "server_rss_kb"),
        "success_median": bench.median_metric(runs, "success_rate"),
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    port = 18700
    for server in bench.SERVERS:
        print(f"== wrk {server} {CFG_NAME} ==", flush=True)
        proc = bench.start_server(server, port, CFG["workers"], CFG["server_cpus"])
        try:
            for wname, workload in bench.WORKLOADS.items():
                for conc in bench.CONCURRENCIES:
                    subprocess.run(wrk_cmd(port, workload, conc, WARMUP, True), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                    runs = [measure(proc, port, workload, conc, True) for _ in range(REPEATS)]
                    row = cell(server, wname, conc, True, runs)
                    results.append(row)
                    print(f"  {wname} c={conc} rps={row['rps_median']:.0f} p99={row['p99_ms_median']:.2f}ms", flush=True)
            subprocess.run(wrk_cmd(port, bench.WORKLOADS["plaintext"], 64, WARMUP, False), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            runs = [measure(proc, port, bench.WORKLOADS["plaintext"], 64, False) for _ in range(REPEATS)]
            row = cell(server, "plaintext", 64, False, runs)
            results.append(row)
            print(f"  churn c=64 rps={row['rps_median']:.0f} p99={row['p99_ms_median']:.2f}ms", flush=True)
        finally:
            bench.stop_server(proc)
        port += 1
        (OUT / "wrk-2core.json").write_text(json.dumps(results, indent=2))
    meta = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "generator": "wrk",
        "config": CFG,
        "warmup": WARMUP,
        "duration": DURATION,
        "repeats": REPEATS,
        "note": "wrk reports latency through p99, not p99.9. Load threads equal the two load CPUs.",
    }
    (OUT / "wrk-2core-meta.json").write_text(json.dumps(meta, indent=2))
    print("done", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
