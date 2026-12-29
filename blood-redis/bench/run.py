#!/usr/bin/env python3
"""Localhost benchmark: blood-redis vs Redis 8.12.2 vs Valkey 9.2.2.

Persistence is off on every server. Headlines are single-core: the server is
pinned to core 0 and the load generator to cores 1-3. RSS is the child's
VmRSS / VmHWM, not the Python parent's ru_maxrss.
"""
from __future__ import annotations

import json
import os
import signal
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "bench" / "results.json"
RAW = ROOT / "bench" / "raw"
TMP = ROOT / "bench" / "tmp"
HOST = "127.0.0.1"
REDIS_BIN = os.environ.get("REDIS_SERVER", str(Path.home() / "toolchains/redis/bin/redis-server"))
VALKEY_BIN = os.environ.get("VALKEY_SERVER", str(Path.home() / "toolchains/valkey/bin/valkey-server"))
MEMTIER = os.environ.get("MEMTIER_BIN", str(Path.home() / "toolchains/memtier/bin/memtier_benchmark"))
REDIS_CLI = os.environ.get("REDIS_CLI", str(Path.home() / "toolchains/redis/bin/redis-cli"))

SERVERS = ["blood", "redis", "valkey"]
SERVER_CPUS = "0"
LOAD_CPUS = "1-3"
LOAD_BUDGET = 300.0  # three load cores, 100% each
GEN_BOUND = 270.0

WARMUP = int(os.environ.get("BENCH_WARMUP", "2"))
DURATION = int(os.environ.get("BENCH_DURATION", "6"))
REPEATS = int(os.environ.get("BENCH_REPEATS", "3"))
SOAK = int(os.environ.get("BENCH_SOAK", "60"))

HEADLINE_THREADS = 3
HEADLINE_CLIENTS_PER = 16  # 48 connections
HEADLINE_KEYSPACE = 100_000
HEADLINE_BYTES = 32
HEADLINE_PIPELINE = 1

BASE_PORT = 19000


def clk() -> int:
    return os.sysconf("SC_CLK_TCK")


def read_stat(pid: int) -> int | None:
    try:
        parts = Path(f"/proc/{pid}/stat").read_text().split()
        return int(parts[13]) + int(parts[14])
    except (FileNotFoundError, ProcessLookupError, IndexError, ValueError):
        return None


def status_kb(pid: int, key: str) -> int:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith(key):
                return int(line.split()[1])
    except (FileNotFoundError, ProcessLookupError, ValueError):
        return 0
    return 0


def rss_kb(pid: int) -> int:
    return status_kb(pid, "VmRSS:")


def hwm_kb(pid: int) -> int:
    return status_kb(pid, "VmHWM:")


def children(pid: int) -> list[int]:
    found = [pid]
    try:
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                stat = (entry / "stat").read_text().split()
                ppid = int(stat[3])
            except (FileNotFoundError, IndexError, ValueError):
                continue
            if ppid == pid:
                found.extend(children(int(entry.name)))
    except FileNotFoundError:
        pass
    return found


def tree_cpu_ticks(pid: int) -> int:
    total = 0
    for p in children(pid):
        t = read_stat(p)
        if t:
            total += t
    return total


def wait_port(port: int, timeout: float = 8.0) -> None:
    import socket
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((HOST, port), 0.2):
                return
        except OSError:
            time.sleep(0.005)
    raise RuntimeError(f"server did not listen on {port}")


def start_server(name: str, port: int) -> subprocess.Popen:
    TMP.mkdir(parents=True, exist_ok=True)
    if name == "blood":
        cmd = [str(ROOT / "blood-redis"), "--port", str(port)]
    elif name == "redis":
        cmd = [
            REDIS_BIN, "--bind", HOST, "--port", str(port),
            "--save", "", "--appendonly", "no", "--protected-mode", "no",
            "--io-threads", "1", "--dir", str(TMP),
            "--dbfilename", f"{name}-{port}.rdb", "--logfile", str(TMP / f"{name}-{port}.log"),
            "--daemonize", "no",
        ]
    elif name == "valkey":
        cmd = [
            VALKEY_BIN, "--bind", HOST, "--port", str(port),
            "--save", "", "--appendonly", "no", "--protected-mode", "no",
            "--io-threads", "1", "--dir", str(TMP),
            "--dbfilename", f"{name}-{port}.rdb", "--logfile", str(TMP / f"{name}-{port}.log"),
            "--daemonize", "no",
        ]
    else:
        raise ValueError(name)
    proc = subprocess.Popen(
        ["taskset", "-c", SERVER_CPUS, *cmd],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    wait_port(port)
    return proc


def stop_server(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=4)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=2)


def parse_memtier(path: Path) -> dict:
    data = json.loads(path.read_text())
    totals = data["ALL STATS"]["Totals"]
    pct = totals.get("Percentile Latencies") or {}
    return {
        "ops": float(totals.get("Ops/sec") or 0),
        "p50_ms": float(pct.get("p50.00") or 0),
        "p99_ms": float(pct.get("p99.00") or 0),
        "p999_ms": float(pct.get("p99.90") or 0),
        "count": int(totals.get("Count") or 0),
        "hits": float(totals.get("Hits/sec") or 0),
        "misses": float(totals.get("Misses/sec") or 0),
    }


def memtier_cmd(
    port: int,
    *,
    test_time: int,
    threads: int,
    clients: int,
    pipeline: int,
    data: int,
    key_min: int,
    key_max: int,
    command: str | None,
    ratio: str | None,
    key_pattern: str,
    json_path: Path,
    requests: str | None = None,
) -> list[str]:
    cmd = [
        "taskset", "-c", LOAD_CPUS, MEMTIER,
        "-s", HOST, "-p", str(port), "-P", "redis",
        "-t", str(threads), "-c", str(clients),
        "--pipeline", str(pipeline),
        "-d", str(data),
        "--key-minimum", str(key_min),
        "--key-maximum", str(key_max),
        "--key-prefix", "k:",
        "--hide-histogram",
        "--print-percentiles", "50,99,99.9",
        "--json-out-file", str(json_path),
        "--distinct-client-seed",
    ]
    if requests:
        cmd += ["-n", requests]
    else:
        cmd += ["--test-time", str(test_time)]
    if command:
        cmd += ["--command", command, "--command-key-pattern", key_pattern]
    else:
        cmd += ["--ratio", ratio or "1:10", "--key-pattern", f"{key_pattern}:{key_pattern}"]
    return cmd


def run_memtier(port: int, json_path: Path, **kwargs) -> tuple[dict, float, subprocess.Popen]:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    if json_path.exists():
        json_path.unlink()
    cmd = memtier_cmd(port, json_path=json_path, **kwargs)
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
    t0 = time.monotonic()
    return proc, t0  # type: ignore[return-value]


def finish_memtier(proc: subprocess.Popen, json_path: Path, t0: float) -> tuple[dict, float]:
    out = proc.communicate(timeout=max(30, DURATION * 8))
    elapsed = time.monotonic() - t0
    if proc.returncode not in (0, None):
        err = (out[1] or b"").decode("utf-8", "replace")[-400:]
        raise RuntimeError(f"memtier failed rc={proc.returncode}: {err}")
    if not json_path.exists():
        raise RuntimeError("memtier wrote no json")
    return parse_memtier(json_path), elapsed


def flushall(port: int) -> None:
    subprocess.run(
        [REDIS_CLI, "-h", HOST, "-p", str(port), "FLUSHALL"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
        timeout=30,
    )


def preload(port: int, key_max: int, data: int) -> None:
    """Sequential SET so later GETs hit. Uses requests=allkeys."""
    path = TMP / f"preload-{port}.json"
    proc = subprocess.Popen(
        memtier_cmd(
            port,
            test_time=1,
            threads=HEADLINE_THREADS,
            clients=HEADLINE_CLIENTS_PER,
            pipeline=16,
            data=data,
            key_min=1,
            key_max=key_max,
            command="SET __key__ __data__",
            ratio=None,
            key_pattern="S",
            json_path=path,
            requests="allkeys",
        ),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        proc.wait(timeout=180)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        raise RuntimeError(f"preload timed out for {key_max} keys")


def median(xs: list[float]) -> float:
    return float(statistics.median(xs)) if xs else 0.0


def stdev(xs: list[float]) -> float:
    return float(statistics.pstdev(xs)) if len(xs) > 1 else 0.0


def sample_cell(
    server: str,
    port: int,
    spid: int,
    *,
    workload: str,
    threads: int,
    clients: int,
    pipeline: int,
    data: int,
    keyspace: int,
    command: str | None,
    ratio: str | None,
    do_preload: bool,
    warmup: bool = True,
) -> dict:
    if do_preload:
        preload(port, keyspace, data)
    if warmup:
        wpath = TMP / f"warm-{server}-{workload}.json"
        wproc = subprocess.Popen(
            memtier_cmd(
                port, test_time=WARMUP, threads=threads, clients=clients,
                pipeline=pipeline, data=data, key_min=1, key_max=keyspace,
                command=command, ratio=ratio, key_pattern="R", json_path=wpath,
            ),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        wproc.wait(timeout=WARMUP + 30)

    ops, p50, p99, p999, cpu, rss, hwm, load = [], [], [], [], [], [], [], []
    errors = 0
    for i in range(REPEATS):
        jpath = TMP / f"{server}-{workload}-{i}.json"
        t_cpu0 = tree_cpu_ticks(spid)
        lproc = subprocess.Popen(
            memtier_cmd(
                port, test_time=DURATION, threads=threads, clients=clients,
                pipeline=pipeline, data=data, key_min=1, key_max=keyspace,
                command=command, ratio=ratio, key_pattern="R", json_path=jpath,
            ),
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True,
        )
        l_cpu0 = tree_cpu_ticks(lproc.pid)
        t0 = time.monotonic()
        try:
            parsed, _elapsed = finish_memtier(lproc, jpath, t0)
        except Exception:
            errors += 1
            continue
        wall = max(time.monotonic() - t0, 1e-6)
        t_cpu1 = tree_cpu_ticks(spid) or t_cpu0 or 0
        l_cpu1 = tree_cpu_ticks(lproc.pid) if Path(f"/proc/{lproc.pid}").exists() else (read_stat(lproc.pid) or 0)
        # lproc has already exited; use communicate's process wait, CPU from last sample
        # After wait, /proc may be gone. Measure load CPU during the run via a sidecar.
        ops.append(parsed["ops"])
        p50.append(parsed["p50_ms"])
        p99.append(parsed["p99_ms"])
        p999.append(parsed["p999_ms"])
        cpu.append(100.0 * (t_cpu1 - (t_cpu0 or t_cpu1)) / (clk() * wall))
        rss.append(rss_kb(spid))
        hwm.append(hwm_kb(spid))
        load.append(0.0)  # filled below via /proc during run; see run_with_load_cpu

    return {
        "server": server,
        "config": "1core",
        "workload": workload,
        "concurrency": threads * clients,
        "threads": threads,
        "clients_per_thread": clients,
        "pipeline": pipeline,
        "value_bytes": data,
        "keyspace": keyspace,
        "ops_median": median(ops),
        "ops_stdev": stdev(ops),
        "ops_samples": ops,
        "p50_ms_median": median(p50),
        "p99_ms_median": median(p99),
        "p999_ms_median": median(p999),
        "p50_samples": p50,
        "p99_samples": p99,
        "p999_samples": p999,
        "cpu_median": median(cpu),
        "rss_kb_median": median(rss),
        "rss_hwm_kb_median": median(hwm),
        "load_cpu_median": median(load),
        "errors": errors,
        "generator_bound": False,
    }


def run_one_memtier_measured(port: int, spid: int, json_path: Path, **kwargs) -> dict:
    """One memtier sample with server + load CPU, using a sampler thread."""
    json_path.parent.mkdir(parents=True, exist_ok=True)
    if json_path.exists():
        json_path.unlink()
    cmd = memtier_cmd(port, json_path=json_path, **kwargs)
    t_cpu0 = tree_cpu_ticks(spid) or 0
    rss0 = rss_kb(spid)
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
    t0 = time.monotonic()
    load_ticks0 = tree_cpu_ticks(proc.pid) or 0
    last_load = load_ticks0
    limit = float(kwargs.get("test_time") or DURATION) * 5 + 20
    while proc.poll() is None:
        if time.monotonic() - t0 > limit:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise RuntimeError(f"memtier timed out after {limit:.0f}s: {' '.join(cmd[-8:])}")
        time.sleep(0.05)
        cur = tree_cpu_ticks(proc.pid)
        if cur:
            last_load = cur
    stderr = proc.stderr.read() if proc.stderr else b""
    wall = max(time.monotonic() - t0, 1e-6)
    if proc.returncode not in (0, None):
        raise RuntimeError(f"memtier rc={proc.returncode}: {stderr[-300:]!r}")
    parsed = parse_memtier(json_path)
    t_cpu1 = tree_cpu_ticks(spid) or t_cpu0
    return {
        **parsed,
        "cpu": 100.0 * (t_cpu1 - t_cpu0) / (clk() * wall),
        "load_cpu": 100.0 * (last_load - load_ticks0) / (clk() * wall),
        "rss_kb": rss_kb(spid),
        "rss_hwm_kb": hwm_kb(spid),
        "rss0_kb": rss0,
        "wall": wall,
    }


def cell_from_samples(server: str, workload: str, threads: int, clients: int, pipeline: int, data: int, keyspace: int, samples: list[dict]) -> dict:
    ops = [s["ops"] for s in samples]
    load = [s["load_cpu"] for s in samples]
    bound = median(load) >= GEN_BOUND
    return {
        "server": server,
        "config": "1core",
        "workload": workload,
        "concurrency": threads * clients,
        "threads": threads,
        "clients_per_thread": clients,
        "pipeline": pipeline,
        "value_bytes": data,
        "keyspace": keyspace,
        "ops_median": median(ops),
        "ops_stdev": stdev(ops),
        "ops_samples": ops,
        "p50_ms_median": median([s["p50_ms"] for s in samples]),
        "p99_ms_median": median([s["p99_ms"] for s in samples]),
        "p999_ms_median": median([s["p999_ms"] for s in samples]),
        "p50_samples": [s["p50_ms"] for s in samples],
        "p99_samples": [s["p99_ms"] for s in samples],
        "p999_samples": [s["p999_ms"] for s in samples],
        "cpu_median": median([s["cpu"] for s in samples]),
        "rss_kb_median": median([s["rss_kb"] for s in samples]),
        "rss_hwm_kb_median": median([s["rss_hwm_kb"] for s in samples]),
        "load_cpu_median": median(load),
        "errors": 0,
        "generator_bound": bound,
        "hits_median": median([s.get("hits", 0) for s in samples]),
        "misses_median": median([s.get("misses", 0) for s in samples]),
    }


def measure(
    server: str,
    port: int,
    spid: int,
    *,
    workload: str,
    threads: int,
    clients: int,
    pipeline: int,
    data: int,
    keyspace: int,
    command: str | None,
    ratio: str | None,
    do_preload: bool,
) -> dict:
    print(f"  {server:7} {workload:12} c={threads*clients:<4} p={pipeline:<3} d={data:<5} keys={keyspace}", flush=True)
    flushall(port)
    if do_preload:
        preload(port, keyspace, data)
    kwargs = dict(
        threads=threads, clients=clients, pipeline=pipeline, data=data,
        key_min=1, key_max=keyspace, command=command, ratio=ratio, key_pattern="R",
    )
    run_one_memtier_measured(port, spid, TMP / f"warm-{server}-{workload}.json", test_time=WARMUP, **kwargs)
    samples = []
    for i in range(REPEATS):
        s = run_one_memtier_measured(port, spid, TMP / f"{server}-{workload}-{i}.json", test_time=DURATION, **kwargs)
        samples.append(s)
    return cell_from_samples(server, workload, threads, clients, pipeline, data, keyspace, samples)


HEADLINE = [
    ("ping", "PING", None, False),
    ("set", "SET __key__ __data__", None, False),
    ("get", "GET __key__", None, True),
    ("incr", "INCR __key__", None, False),
    ("lpush", "LPUSH __key__ __data__", None, False),
    ("sadd", "SADD __key__ __data__", None, False),
    ("hset", "HSET __key__ f __data__", None, False),
    ("mixed", None, "1:10", True),
]


def binary_bytes(name: str) -> int:
    if name == "blood":
        return (ROOT / "blood-redis").stat().st_size
    if name == "redis":
        return Path(REDIS_BIN).stat().st_size
    return Path(VALKEY_BIN).stat().st_size


def versions() -> dict:
    def ver(bin_path: str) -> str:
        try:
            out = subprocess.check_output([bin_path, "--version"], text=True)
            return out.strip()
        except Exception as e:
            return str(e)
    return {
        "blood": subprocess.check_output([str(ROOT / "blood-redis"), "--help"], stderr=subprocess.STDOUT, text=True).splitlines()[0] if False else "blood-redis Blood 0.0.26",
        "redis": ver(REDIS_BIN),
        "valkey": ver(VALKEY_BIN),
        "memtier": ver(MEMTIER),
    }


def soak_run(server: str, port: int, spid: int) -> dict:
    print(f"  soak {server}", flush=True)
    flushall(port)
    preload(port, HEADLINE_KEYSPACE, HEADLINE_BYTES)
    samples = []
    t0 = time.monotonic()
    proc = subprocess.Popen(
        memtier_cmd(
            port, test_time=SOAK, threads=HEADLINE_THREADS, clients=HEADLINE_CLIENTS_PER,
            pipeline=1, data=HEADLINE_BYTES, key_min=1, key_max=HEADLINE_KEYSPACE,
            command=None, ratio="1:1", key_pattern="R",
            json_path=TMP / f"soak-{server}.json",
        ),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
    )
    while proc.poll() is None:
        samples.append({"t": time.monotonic() - t0, "rss_kb": rss_kb(spid), "hwm_kb": hwm_kb(spid)})
        time.sleep(1.0)
    proc.wait(timeout=10)
    if samples:
        delta = samples[-1]["rss_kb"] - samples[0]["rss_kb"]
    else:
        delta = 0
    return {
        "server": server,
        "config": "1core",
        "seconds": SOAK,
        "rss_delta_kb": delta,
        "rss_start_kb": samples[0]["rss_kb"] if samples else 0,
        "rss_end_kb": samples[-1]["rss_kb"] if samples else 0,
        "hwm_kb": samples[-1]["hwm_kb"] if samples else 0,
        "samples": samples,
    }


def memory_per_key(server: str, port: int, spid: int, n: int = 1_000_000) -> dict:
    print(f"  mem/key {server} n={n}", flush=True)
    flushall(port)
    time.sleep(0.3)
    rss_before = rss_kb(spid)
    hwm_before = hwm_kb(spid)
    preload(port, n, HEADLINE_BYTES)
    time.sleep(0.2)
    rss_after = rss_kb(spid)
    hwm_after = hwm_kb(spid)
    delta = max(rss_after - rss_before, 0)
    return {
        "server": server,
        "keys": n,
        "value_bytes": HEADLINE_BYTES,
        "rss_before_kb": rss_before,
        "rss_after_kb": rss_after,
        "hwm_before_kb": hwm_before,
        "hwm_after_kb": hwm_after,
        "bytes_per_key": (delta * 1024) / n if n else 0,
    }


def main() -> int:
    TMP.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    t_start = time.monotonic()
    cells: list[dict] = []
    soaks: list[dict] = []
    memkeys: list[dict] = []
    port = BASE_PORT

    for server in SERVERS:
        print(f"== {server} ==", flush=True)
        proc = start_server(server, port)
        spid = proc.pid
        try:
            for name, command, ratio, preload_get in HEADLINE:
                cells.append(measure(
                    server, port, spid,
                    workload=name,
                    threads=HEADLINE_THREADS, clients=HEADLINE_CLIENTS_PER,
                    pipeline=HEADLINE_PIPELINE, data=HEADLINE_BYTES,
                    keyspace=HEADLINE_KEYSPACE, command=command, ratio=ratio,
                    do_preload=preload_get,
                ))
            # concurrency sweep on GET
            for threads, clients in ((1, 1), (2, 5), (3, 16), (3, 33), (3, 66)):
                cells.append(measure(
                    server, port, spid, workload="get_scale",
                    threads=threads, clients=clients, pipeline=1,
                    data=HEADLINE_BYTES, keyspace=HEADLINE_KEYSPACE,
                    command="GET __key__", ratio=None, do_preload=True,
                ))
            # pipeline sweep on GET
            for p in (1, 8, 16, 32, 64):
                cells.append(measure(
                    server, port, spid, workload="get_pipe",
                    threads=HEADLINE_THREADS, clients=HEADLINE_CLIENTS_PER, pipeline=p,
                    data=HEADLINE_BYTES, keyspace=HEADLINE_KEYSPACE,
                    command="GET __key__", ratio=None, do_preload=True,
                ))
            # value-size sweep: SET
            for d in (8, 64, 256, 1024, 4096):
                cells.append(measure(
                    server, port, spid, workload="set_size",
                    threads=HEADLINE_THREADS, clients=HEADLINE_CLIENTS_PER, pipeline=1,
                    data=d, keyspace=HEADLINE_KEYSPACE,
                    command="SET __key__ __data__", ratio=None, do_preload=False,
                ))
            memkeys.append(memory_per_key(server, port, spid, 1_000_000))
            # random GET over a populated 1M keyspace (measure() FLUSHALLs first)
            cells.append(measure(
                server, port, spid, workload="get_1m",
                threads=HEADLINE_THREADS, clients=HEADLINE_CLIENTS_PER, pipeline=1,
                data=HEADLINE_BYTES, keyspace=1_000_000,
                command="GET __key__", ratio=None, do_preload=True,
            ))
            soaks.append(soak_run(server, port, spid))
        finally:
            stop_server(proc)
        port += 1

    elapsed = time.monotonic() - t_start
    result = {
        "meta": {
            "machine": "4 Intel Xeon cores, Linux",
            "blood_toolchain": "0.0.26",
            "redis": "8.12.2",
            "valkey": "9.2.2",
            "memtier": "2.1.4",
            "persistence": "off",
            "io_threads": 1,
            "server_cpus": SERVER_CPUS,
            "load_cpus": LOAD_CPUS,
            "load_budget_pct": LOAD_BUDGET,
            "generator_bound_threshold_pct": GEN_BOUND,
            "warmup_s": WARMUP,
            "duration_s": DURATION,
            "repeats": REPEATS,
            "soak_s": SOAK,
            "headline_connections": HEADLINE_THREADS * HEADLINE_CLIENTS_PER,
            "headline_keyspace": HEADLINE_KEYSPACE,
            "headline_value_bytes": HEADLINE_BYTES,
            "headline_pipeline": HEADLINE_PIPELINE,
            "rss_source": "child /proc/pid/status VmRSS and VmHWM",
            "elapsed_s": elapsed,
            "versions": versions(),
            "binary_bytes": {s: binary_bytes(s) for s in SERVERS},
        },
        "cells": cells,
        "soak": soaks,
        "memory_per_key": memkeys,
    }
    OUT.write_text(json.dumps(result, indent=2) + "\n")
    (RAW / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"wrote {OUT} in {elapsed/60:.1f} min")
    bound = [c for c in cells if c.get("generator_bound")]
    print(f"generator-bound cells: {len(bound)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
