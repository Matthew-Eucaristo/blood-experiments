#!/usr/bin/env python3
"""Localhost benchmark: blood-redis vs Redis 8.12.2 vs Valkey 9.2.2.

Persistence is off; otherwise Redis and Valkey use their default builds
(bundled jemalloc) and default runtime flags. Headlines are single-core:
the server is pinned to core 0 and memtier to cores 1-3. Each cell starts
a fresh process. Servers are interleaved per workload so host drift is
shared. RSS is the child's VmRSS / VmHWM.
"""
from __future__ import annotations

import json
import math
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
REDIS_BENCH = os.environ.get("REDIS_BENCHMARK", str(Path.home() / "toolchains/redis/bin/redis-benchmark"))

SERVERS = ["blood", "redis", "valkey"]
SERVER_CPUS = "0"
LOAD_CPUS = "1-3"
LOAD_BUDGET = 300.0
GEN_BOUND = 270.0
TIE_BAND = 0.05

WARMUP = int(os.environ.get("BENCH_WARMUP", "2"))
DURATION = int(os.environ.get("BENCH_DURATION", "6"))
REPEATS = int(os.environ.get("BENCH_REPEATS", "5"))
SOAK = int(os.environ.get("BENCH_SOAK", "20"))

HEADLINE_THREADS = 3
HEADLINE_CLIENTS_PER = 16
HEADLINE_KEYSPACE = 100_000
COLLECTION_KEYSPACE = 256
HEADLINE_BYTES = 32
HEADLINE_PIPELINE = 1
PORT = 19000

# Equal work for growing collections (LPUSH/SADD). memtier -n is per client,
# so these totals are divided by connection count. ~400k ops at pipeline 1.
COLLECTION_TOTAL = {1: 400_000, 16: 3_000_000}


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


def cpu_ticks(pid: int) -> int:
    """Whole-process utime+stime (includes threads). Does not scan /proc."""
    return read_stat(pid) or 0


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
            "--dir", str(TMP), "--dbfilename", f"{name}-{port}.rdb",
            "--logfile", str(TMP / f"{name}-{port}.log"), "--daemonize", "no",
        ]
    elif name == "valkey":
        cmd = [
            VALKEY_BIN, "--bind", HOST, "--port", str(port),
            "--save", "", "--appendonly", "no", "--protected-mode", "no",
            "--dir", str(TMP), "--dbfilename", f"{name}-{port}.rdb",
            "--logfile", str(TMP / f"{name}-{port}.log"), "--daemonize", "no",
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
    time.sleep(0.05)


def _avg_ms(block: dict) -> float:
    # Totals.Average Latency is sometimes 0 or a placeholder 1.0 for
    # --command runs (HSET/PING/INCR). Accumulated/Count is the mean.
    count = float(block.get("Count") or 0)
    acc = float(block.get("Accumulated Latency") or 0)
    if count > 0 and acc > 0:
        return acc / count
    avg = float(block.get("Average Latency") or 0)
    if avg > 0:
        return avg
    return float(block.get("Latency") or 0)


def ops_from_series(stats: dict, totals: dict) -> float:
    """Mean ops/s of full seconds.

    memtier Totals Ops/sec is Count / Total_duration. When Total duration
    rounds to test_time+1 (7001 ms for --test-time 6), that figure is ~14%
    low even though only six seconds of work ran. Per-second Time-Serie
    buckets exclude the 48-connection drain second.
    """
    ts = totals.get("Time-Serie") or {}
    items = sorted(ts.items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0)
    counts = [int(b.get("Count") or 0) for _, b in items]
    if counts:
        # Drop the last bucket (drain / partial second) and any bucket under
        # half the peak. memtier Totals Ops/sec divides by a rounded duration
        # that is sometimes test_time+1.
        peak = max(counts)
        full = [c for c in counts[:-1] if peak and c >= peak * 0.5] or [c for c in counts if peak and c >= peak * 0.5]
        if full:
            return float(sum(full) / len(full))
    dur_ms = float((stats.get("Runtime") or {}).get("Total duration") or 0)
    count = float(totals.get("Count") or 0)
    if dur_ms > 0 and count > 0:
        return count / (dur_ms / 1000.0)
    return float(totals.get("Ops/sec") or 0)


def parse_memtier(path: Path) -> dict:
    data = json.loads(path.read_text())
    stats = data["ALL STATS"]
    totals = stats["Totals"]
    avg_ms = _avg_ms(totals)
    if avg_ms == 0:
        for key, b in stats.items():
            if key in ("Runtime", "Time-Serie") or not isinstance(b, dict):
                continue
            avg_ms = _avg_ms(b)
            if avg_ms > 0:
                break
    pct = totals.get("Percentile Latencies") or {}
    if not pct:
        for key, b in stats.items():
            if isinstance(b, dict) and b.get("Percentile Latencies"):
                pct = b["Percentile Latencies"]
                break
    return {
        "ops": ops_from_series(stats, totals),
        "ops_memtier": float(totals.get("Ops/sec") or 0),
        "avg_ms": avg_ms,
        "p50_ms": float(pct.get("p50.00") or 0),
        "p99_ms": float(pct.get("p99.00") or 0),
        "p999_ms": float(pct.get("p99.90") or 0),
        "count": int(totals.get("Count") or 0),
        "hits": float(totals.get("Hits/sec") or 0),
        "misses": float(totals.get("Misses/sec") or 0),
        "duration_ms": float((stats.get("Runtime") or {}).get("Total duration") or 0),
    }


def memtier_cmd(
    port: int,
    *,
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
    test_time: int | None = None,
    requests: int | str | None = None,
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
        cmd += ["-n", str(requests)]
    else:
        cmd += ["--test-time", str(test_time if test_time is not None else DURATION)]
    if command:
        cmd += ["--command", command, "--command-key-pattern", key_pattern]
    else:
        cmd += ["--ratio", ratio or "1:10", "--key-pattern", f"{key_pattern}:{key_pattern}"]
    return cmd


def run_one_memtier_measured(port: int, spid: int, json_path: Path, **kwargs) -> dict:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    if json_path.exists():
        json_path.unlink()
    cmd = memtier_cmd(port, json_path=json_path, **kwargs)
    t_cpu0 = cpu_ticks(spid)
    rss0 = rss_kb(spid)
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
    t0 = time.monotonic()
    load_ticks0 = cpu_ticks(proc.pid)
    last_load = load_ticks0
    limit = float(kwargs.get("test_time") or DURATION) * 8 + 40
    if kwargs.get("requests"):
        limit = 180
    while proc.poll() is None:
        if time.monotonic() - t0 > limit:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise RuntimeError(f"memtier timed out after {limit:.0f}s")
        time.sleep(0.4)
        cur = cpu_ticks(proc.pid)
        if cur:
            last_load = cur
    stderr = proc.stderr.read() if proc.stderr else b""
    wall = max(time.monotonic() - t0, 1e-6)
    if proc.returncode not in (0, None):
        raise RuntimeError(f"memtier rc={proc.returncode}: {stderr[-300:]!r}")
    parsed = parse_memtier(json_path)
    t_cpu1 = cpu_ticks(spid) or t_cpu0
    return {
        **parsed,
        "cpu": 100.0 * (t_cpu1 - t_cpu0) / (clk() * wall),
        "load_cpu": 100.0 * (last_load - load_ticks0) / (clk() * wall),
        "rss_kb": rss_kb(spid),
        "rss_hwm_kb": hwm_kb(spid),
        "rss0_kb": rss0,
        "wall": wall,
    }


def flushall(port: int) -> None:
    subprocess.run(
        [REDIS_CLI, "-h", HOST, "-p", str(port), "FLUSHALL"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=30,
    )


def dbsize(port: int) -> int:
    try:
        out = subprocess.check_output([REDIS_CLI, "-h", HOST, "-p", str(port), "DBSIZE"], timeout=10)
        return int(out.strip() or 0)
    except Exception:
        return -1


def preload(port: int, key_max: int, data: int) -> None:
    path = TMP / f"preload-{port}.json"
    proc = subprocess.Popen(
        memtier_cmd(
            port, threads=HEADLINE_THREADS, clients=HEADLINE_CLIENTS_PER,
            pipeline=16, data=data, key_min=1, key_max=key_max,
            command="SET __key__ __data__", ratio=None, key_pattern="S",
            json_path=path, requests="allkeys",
        ),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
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


def pstdev(xs: list[float]) -> float:
    return float(statistics.pstdev(xs)) if len(xs) > 1 else 0.0


def iqr(xs: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    s = sorted(xs)
    return float(statistics.quantiles(s, n=4, method="inclusive")[2] - statistics.quantiles(s, n=4, method="inclusive")[0]) if len(s) >= 4 else (s[-1] - s[0])


def cell_from_samples(
    server: str, workload: str, threads: int, clients: int, pipeline: int,
    data: int, keyspace: int, samples: list[dict], extra: dict | None = None,
) -> dict:
    ops = [s["ops"] for s in samples]
    load = [s["load_cpu"] for s in samples]
    avg = [s["avg_ms"] for s in samples]
    cpu = [s["cpu"] for s in samples]
    ops_m = median(ops)
    avg_m = median(avg)
    cpu_m = median(cpu)
    inflight = threads * clients * pipeline
    littles_ops = (inflight / (avg_m / 1000.0)) if avg_m > 0 else 0.0
    occupancy = (ops_m * (avg_m / 1000.0) / inflight) if inflight and avg_m else 0.0
    cpu_ns = (cpu_m / 100.0) / ops_m * 1e9 if ops_m else 0.0
    rel = ((max(ops) - min(ops)) / ops_m) if ops_m and ops else 0.0
    cv = (pstdev(ops) / ops_m) if ops_m else 0.0
    out = {
        "server": server,
        "config": "1core",
        "workload": workload,
        "concurrency": threads * clients,
        "threads": threads,
        "clients_per_thread": clients,
        "pipeline": pipeline,
        "value_bytes": data,
        "keyspace": keyspace,
        "ops_median": ops_m,
        "ops_stdev": pstdev(ops),
        "ops_min": min(ops) if ops else 0.0,
        "ops_max": max(ops) if ops else 0.0,
        "ops_iqr": iqr(ops),
        "ops_rel_range": rel,
        "ops_cv": cv,
        "ops_samples": ops,
        "avg_ms_median": avg_m,
        "p50_ms_median": median([s["p50_ms"] for s in samples]),
        "p99_ms_median": median([s["p99_ms"] for s in samples]),
        "p999_ms_median": median([s["p999_ms"] for s in samples]),
        "avg_samples": avg,
        "p50_samples": [s["p50_ms"] for s in samples],
        "p99_samples": [s["p99_ms"] for s in samples],
        "p999_samples": [s["p999_ms"] for s in samples],
        "cpu_median": cpu_m,
        "cpu_ns_per_op": cpu_ns,
        "rss_kb_median": median([s["rss_kb"] for s in samples]),
        "rss_hwm_kb_median": median([s["rss_hwm_kb"] for s in samples]),
        "load_cpu_median": median(load),
        "errors": 0,
        "generator_bound": median(load) >= GEN_BOUND,
        "noisy": cv > TIE_BAND,
        "littles_expected_ops": littles_ops,
        "littles_occupancy": occupancy,
        "hits_median": median([s.get("hits", 0) for s in samples]),
        "misses_median": median([s.get("misses", 0) for s in samples]),
    }
    if extra:
        out.update(extra)
    return out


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
    requests: int | None = None,
    flush_each: bool = False,
) -> dict:
    nconn = threads * clients
    print(
        f"  {server:7} {workload:12} c={nconn:<4} p={pipeline:<3} d={data:<5} keys={keyspace}"
        f"{' n='+str(requests) if requests else ''}",
        flush=True,
    )
    extra: dict = {}
    if do_preload:
        preload(port, keyspace, data)
        extra["dbsize_after_preload"] = dbsize(port)
    kwargs = dict(
        threads=threads, clients=clients, pipeline=pipeline, data=data,
        key_min=1, key_max=keyspace, command=command, ratio=ratio, key_pattern="R",
    )
    warm_kw = dict(kwargs)
    if requests:
        warm_kw["requests"] = max(requests // 8, 10_000)
    else:
        warm_kw["test_time"] = WARMUP
    run_one_memtier_measured(
        port, spid, TMP / f"warm-{server}-{workload}-c{nconn}-p{pipeline}.json", **warm_kw
    )
    samples = []
    for i in range(REPEATS):
        if flush_each:
            flushall(port)
        skw = dict(kwargs)
        if requests:
            skw["requests"] = requests
        else:
            skw["test_time"] = DURATION
        s = run_one_memtier_measured(
            port, spid,
            TMP / f"{server}-{workload}-c{nconn}-p{pipeline}-{i}.json",
            **skw,
        )
        samples.append(s)
    extra["dbsize_end"] = dbsize(port)
    return cell_from_samples(server, workload, threads, clients, pipeline, data, keyspace, samples, extra)


HEADLINE = [
    ("ping", "PING", None, False, HEADLINE_KEYSPACE, False),
    ("set", "SET __key__ __data__", None, False, HEADLINE_KEYSPACE, False),
    ("get", "GET __key__", None, True, HEADLINE_KEYSPACE, False),
    ("incr", "INCR __key__", None, False, HEADLINE_KEYSPACE, False),
    ("lpush", "LPUSH __key__ __data__", None, False, COLLECTION_KEYSPACE, True),
    ("sadd", "SADD __key__ __data__", None, False, COLLECTION_KEYSPACE, True),
    ("hset", "HSET __key__ f __data__", None, False, HEADLINE_KEYSPACE, False),
    ("mixed", None, "1:10", True, HEADLINE_KEYSPACE, False),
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
            return subprocess.check_output([bin_path, "--version"], text=True).strip()
        except Exception as e:
            return str(e)
    return {
        "blood": "blood-redis Blood 0.0.30",
        "redis": ver(REDIS_BIN),
        "valkey": ver(VALKEY_BIN),
        "memtier": ver(MEMTIER),
    }


def soak_run(server: str, port: int, spid: int) -> dict:
    print(f"  soak {server}", flush=True)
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
    proc.wait(timeout=15)
    delta = (samples[-1]["rss_kb"] - samples[0]["rss_kb"]) if samples else 0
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


def encode_resp(args: list[bytes]) -> bytes:
    parts = [f"*{len(args)}\r\n".encode()]
    for a in args:
        parts.append(f"${len(a)}\r\n".encode())
        parts.append(a)
        parts.append(b"\r\n")
    return b"".join(parts)


def drain_replies(sock, n: int, timeout: float = 120.0) -> None:
    import socket as _socket

    sock.settimeout(timeout)
    buf = b""
    got = 0
    while got < n:
        chunk = sock.recv(1 << 20)
        if not chunk:
            raise RuntimeError(f"server closed after {got}/{n} replies")
        buf += chunk
        while True:
            nl = buf.find(b"\r\n")
            if nl < 0:
                break
            kind = buf[:1]
            if kind in (b"+", b"-", b":"):
                buf = buf[nl + 2:]
                got += 1
            elif kind == b"$":
                size = int(buf[1:nl])
                end = nl + 2 + (0 if size < 0 else size + 2)
                if len(buf) < end:
                    break
                buf = buf[end:]
                got += 1
            elif kind == b"*":
                # replies from HSET/HGET are integers or bulks; skip arrays naively
                buf = buf[nl + 2:]
                got += 1
            else:
                buf = buf[nl + 2:]
                got += 1
            if got >= n:
                break


def fill_strings(port: int, nkeys: int, value_bytes: int) -> None:
    preload(port, nkeys, value_bytes)


def fill_hashes(port: int, nkeys: int, nfields: int, value: bytes) -> None:
    """Pipeline HSET batches. Keys match memtier prefix k:1..nkeys."""
    import socket

    sock = socket.create_connection((HOST, port), 30)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    pending = 0
    blob = bytearray()
    # One HSET per key when it stays small; otherwise 64-field chunks so
    # packed hashes (≤128) are created in one write instead of N grows.
    batch_fields = nfields if nfields <= 128 else 64
    try:
        for k in range(1, nkeys + 1):
            key = f"k:{k}".encode()
            f = 0
            while f < nfields:
                args = [b"HSET", key]
                end = min(f + batch_fields, nfields)
                while f < end:
                    args.append(f"f{f}".encode())
                    args.append(value)
                    f += 1
                blob.extend(encode_resp(args))
                pending += 1
                if len(blob) >= 1 << 20 or pending >= 64:
                    sock.sendall(blob)
                    drain_replies(sock, pending)
                    blob.clear()
                    pending = 0
        if pending:
            sock.sendall(blob)
            drain_replies(sock, pending)
    finally:
        sock.close()


def sample_rss(spid: int, n: int = 5) -> list[float]:
    xs = []
    for _ in range(n):
        xs.append(float(rss_kb(spid)))
        time.sleep(0.15)
    return xs


MEMORY_SHAPES = [
    # name, keys, fields (0 = strings), value bytes
    ("strings_1m", 1_000_000, 0, 32),
    ("hashes_1m_x5", 1_000_000, 5, 32),
    ("hashes_100k_x100", 100_000, 100, 32),
    ("hashes_10k_x1000", 10_000, 1000, 32),
]


def memory_shape_run(server: str, port: int, spid: int, shape: tuple) -> dict:
    name, nkeys, nfields, nbytes = shape
    print(f"  memory {server:7} {name} keys={nkeys} fields={nfields}", flush=True)
    val = b"x" * nbytes
    t0 = time.monotonic()
    if nfields == 0:
        fill_strings(port, nkeys, nbytes)
        get_cmd, set_cmd = "GET __key__", "SET __key__ __data__"
    else:
        fill_hashes(port, nkeys, nfields, val)
        get_cmd, set_cmd = "HGET __key__ f0", "HSET __key__ f0 __data__"
    fill_s = time.monotonic() - t0
    rss_samples = sample_rss(spid)
    rss_m = median(rss_samples)
    bytes_per_key = (rss_m * 1024.0 / nkeys) if nkeys else 0.0
    extra = {
        "shape": name,
        "keys": nkeys,
        "fields": nfields,
        "fill_s": fill_s,
        "dbsize": dbsize(port),
        "rss_kb_after_fill": rss_m,
        "rss_kb_samples": rss_samples,
        "bytes_per_key": bytes_per_key,
        "rss_hwm_kb_after_fill": float(hwm_kb(spid)),
    }
    get_cell = measure(
        server, port, spid,
        workload=f"mem_{name}_get", threads=HEADLINE_THREADS,
        clients=HEADLINE_CLIENTS_PER, pipeline=1, data=nbytes,
        keyspace=nkeys, command=get_cmd, ratio=None, do_preload=False,
    )
    set_cell = measure(
        server, port, spid,
        workload=f"mem_{name}_set", threads=HEADLINE_THREADS,
        clients=HEADLINE_CLIENTS_PER, pipeline=1, data=nbytes,
        keyspace=nkeys, command=set_cmd, ratio=None, do_preload=False,
    )
    extra["get"] = get_cell
    extra["set"] = set_cell
    extra["server"] = server
    extra["config"] = "1core"
    extra["workload"] = f"mem_{name}"
    extra["value_bytes"] = nbytes
    extra["rss_kb_median"] = rss_m
    extra["get_ops_median"] = get_cell["ops_median"]
    extra["set_ops_median"] = set_cell["ops_median"]
    extra["get_ops_cv"] = get_cell.get("ops_cv", 0)
    extra["set_ops_cv"] = set_cell.get("ops_cv", 0)
    extra["noisy"] = bool(get_cell.get("noisy") or set_cell.get("noisy"))
    return extra


def geomean(xs: list[float]) -> float:
    xs = [x for x in xs if x > 0]
    if not xs:
        return 0.0
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def run_diagnostics(port: int) -> dict:
    """Short probes: memtier thread count, redis-benchmark pipeline, CPU per op."""
    print("== diagnostics (redis, GET) ==", flush=True)
    out: dict = {}
    proc = start_server("redis", port)
    try:
        preload(port, HEADLINE_KEYSPACE, HEADLINE_BYTES)
        for label, threads, clients in (("memtier_t1_c48", 1, 48), ("memtier_t3_c16", 3, 16)):
            s = run_one_memtier_measured(
                port, proc.pid, TMP / f"diag-{label}.json",
                threads=threads, clients=clients, pipeline=1, data=HEADLINE_BYTES,
                key_min=1, key_max=HEADLINE_KEYSPACE, command="GET __key__",
                ratio=None, key_pattern="R", test_time=6,
            )
            inflight = threads * clients
            occ = (s["ops"] * (s["avg_ms"] / 1000.0) / inflight) if s["avg_ms"] else 0
            out[label] = {
                "ops": s["ops"], "avg_ms": s["avg_ms"], "p50_ms": s["p50_ms"],
                "cpu": s["cpu"], "load_cpu": s["load_cpu"],
                "cpu_ns_per_op": (s["cpu"] / 100.0) / s["ops"] * 1e9 if s["ops"] else 0,
                "littles_occupancy": occ,
            }
            print(f"  {label}: {s['ops']:.0f} ops/s avg {s['avg_ms']:.3f} ms cpu {s['cpu']:.0f}% load {s['load_cpu']:.0f}%", flush=True)
        for p, n in ((1, 400_000), (16, 2_000_000)):
            cmd = [
                "taskset", "-c", LOAD_CPUS, REDIS_BENCH,
                "-h", HOST, "-p", str(port), "-c", "48", "-n", str(n),
                "-d", "32", "-t", "get", "-P", str(p), "-q",
            ]
            t0 = time.monotonic()
            raw = subprocess.check_output(cmd, text=True, timeout=60)
            wall = time.monotonic() - t0
            # last non-empty line usually "GET: rps"
            lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
            out[f"redis_benchmark_P{p}"] = {"wall_s": wall, "output": lines[-3:], "n": n, "pipeline": p}
            print(f"  redis-benchmark -P {p}: {lines[-1] if lines else raw[:80]}", flush=True)
        for p in (1, 16, 64):
            s = run_one_memtier_measured(
                port, proc.pid, TMP / f"diag-pipe-{p}.json",
                threads=HEADLINE_THREADS, clients=HEADLINE_CLIENTS_PER, pipeline=p,
                data=HEADLINE_BYTES, key_min=1, key_max=HEADLINE_KEYSPACE,
                command="GET __key__", ratio=None, key_pattern="R", test_time=6,
            )
            inflight = 48 * p
            occ = (s["ops"] * (s["avg_ms"] / 1000.0) / inflight) if s["avg_ms"] else 0
            out[f"memtier_get_p{p}"] = {
                "ops": s["ops"], "avg_ms": s["avg_ms"], "cpu": s["cpu"],
                "load_cpu": s["load_cpu"],
                "cpu_ns_per_op": (s["cpu"] / 100.0) / s["ops"] * 1e9 if s["ops"] else 0,
                "littles_occupancy": occ,
            }
            print(
                f"  memtier GET p={p}: {s['ops']:.0f} ops/s avg {s['avg_ms']:.3f} ms "
                f"cpu {s['cpu']:.0f}% ns/op {out[f'memtier_get_p{p}']['cpu_ns_per_op']:.0f} occ {occ:.2f}",
                flush=True,
            )
    finally:
        stop_server(proc)
    return out


def with_server(server: str, fn):
    proc = start_server(server, PORT)
    try:
        return fn(proc)
    finally:
        stop_server(proc)


def pin_harness() -> None:
    """Keep the polling harness off the server core so it cannot preempt it."""
    try:
        os.sched_setaffinity(0, {3})
    except OSError:
        pass


def main() -> int:
    pin_harness()
    TMP.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    t_start = time.monotonic()
    cells: list[dict] = []
    soaks: list[dict] = []
    memory: list[dict] = []
    only = os.environ.get("BENCH_ONLY", "")
    diagnostics: dict = {}
    reuse = only == "memory" and OUT.exists()
    if reuse:
        prev = json.loads(OUT.read_text())
        cells = prev.get("cells") or []
        soaks = prev.get("soak") or []
        diagnostics = (prev.get("meta") or {}).get("diagnostics") or {}
        print(f"BENCH_ONLY=memory: reusing {len(cells)} throughput cells", flush=True)
    else:
        diagnostics = run_diagnostics(PORT)

    def dump_partial() -> None:
        partial = {"cells": cells, "soak": soaks, "memory": memory, "meta": {"partial": True}}
        (TMP / "partial.json").write_text(json.dumps(partial))

    def add(server: str, **kw) -> None:
        def _run(proc):
            return measure(server, PORT, proc.pid, **kw)
        cells.append(with_server(server, _run))
        dump_partial()

    # Headline pipeline 1, then pipeline 16 — servers interleaved inside each workload.
    for pipeline in (1, 16) if not reuse else ():
        for name, command, ratio, do_preload, keyspace, growing in HEADLINE:
            req = None
            if growing:
                total = COLLECTION_TOTAL.get(pipeline, 400_000)
                req = max(total // (HEADLINE_THREADS * HEADLINE_CLIENTS_PER), 1)
            for server in SERVERS:
                add(
                    server, workload=name, threads=HEADLINE_THREADS,
                    clients=HEADLINE_CLIENTS_PER, pipeline=pipeline, data=HEADLINE_BYTES,
                    keyspace=keyspace, command=command, ratio=ratio,
                    do_preload=do_preload, requests=req, flush_each=growing,
                )

    if not reuse:
        for threads, clients in ((1, 1), (3, 64)):
            for server in SERVERS:
                add(
                    server, workload="get_scale", threads=threads, clients=clients,
                    pipeline=1, data=HEADLINE_BYTES, keyspace=HEADLINE_KEYSPACE,
                    command="GET __key__", ratio=None, do_preload=True,
                )

        for p in (8, 32, 64):
            for server in SERVERS:
                add(
                    server, workload="get_pipe", threads=HEADLINE_THREADS,
                    clients=HEADLINE_CLIENTS_PER, pipeline=p, data=HEADLINE_BYTES,
                    keyspace=HEADLINE_KEYSPACE, command="GET __key__", ratio=None,
                    do_preload=True,
                )

        for server in SERVERS:
            add(
                server, workload="set_size", threads=HEADLINE_THREADS,
                clients=HEADLINE_CLIENTS_PER, pipeline=1, data=4096,
                keyspace=HEADLINE_KEYSPACE, command="SET __key__ __data__",
                ratio=None, do_preload=False,
            )

        for server in SERVERS:
            add(
                server, workload="get_1m", threads=HEADLINE_THREADS,
                clients=HEADLINE_CLIENTS_PER, pipeline=1, data=HEADLINE_BYTES,
                keyspace=1_000_000, command="GET __key__", ratio=None, do_preload=True,
            )

        for server in SERVERS:
            soaks.append(with_server(server, lambda proc, s=server: soak_run(s, PORT, proc.pid)))
            dump_partial()

    for shape in MEMORY_SHAPES:
        for server in SERVERS:
            memory.append(with_server(
                server,
                lambda proc, s=server, sh=shape: memory_shape_run(s, PORT, proc.pid, sh),
            ))
            dump_partial()

    def ratio_list(peer: str, pipeline: int) -> list[float]:
        xs = []
        for name, *_ in HEADLINE:
            b = next((c for c in cells if c["server"] == "blood" and c["workload"] == name and c["pipeline"] == pipeline), None)
            p = next((c for c in cells if c["server"] == peer and c["workload"] == name and c["pipeline"] == pipeline), None)
            if b and p and p["ops_median"]:
                xs.append(b["ops_median"] / p["ops_median"])
        return xs

    elapsed = time.monotonic() - t_start
    result = {
        "meta": {
            "machine": "4 Intel Xeon cores, Linux",
            "blood_toolchain": "0.0.30",
            "redis": "8.12.2",
            "valkey": "9.2.2",
            "memtier": "2.1.4",
            "persistence": "off",
            "allocator": "jemalloc-5.3.0 (Redis/Valkey default); Blood libc",
            "io_threads": "default (1)",
            "server_cpus": SERVER_CPUS,
            "load_cpus": LOAD_CPUS,
            "load_budget_pct": LOAD_BUDGET,
            "generator_bound_threshold_pct": GEN_BOUND,
            "tie_band": TIE_BAND,
            "warmup_s": WARMUP,
            "duration_s": DURATION,
            "repeats": REPEATS,
            "soak_s": SOAK,
            "headline_connections": HEADLINE_THREADS * HEADLINE_CLIENTS_PER,
            "headline_keyspace": HEADLINE_KEYSPACE,
            "collection_keyspace": COLLECTION_KEYSPACE,
            "headline_value_bytes": HEADLINE_BYTES,
            "headline_pipeline": HEADLINE_PIPELINE,
            "fresh_process_per_cell": True,
            "interleaved_servers": True,
            "rss_source": "child /proc/pid/status VmRSS and VmHWM",
            "littles_law": "ops * avg_latency_s / (connections * pipeline); uses memtier Average Latency, not p50",
            "elapsed_s": elapsed,
            "versions": versions(),
            "binary_bytes": {s: binary_bytes(s) for s in SERVERS},
            "geomean_p1_vs_redis": geomean(ratio_list("redis", 1)),
            "geomean_p1_vs_valkey": geomean(ratio_list("valkey", 1)),
            "geomean_p16_vs_redis": geomean(ratio_list("redis", 16)),
            "geomean_p16_vs_valkey": geomean(ratio_list("valkey", 16)),
            "diagnostics": diagnostics,
        },
        "cells": cells,
        "soak": soaks,
        "memory": memory,
    }
    text = json.dumps(result, indent=2) + "\n"
    OUT.write_text(text)
    (RAW / "results.json").write_text(text)
    print(f"wrote {OUT} in {elapsed/60:.1f} min")
    bound = [c for c in cells if c.get("generator_bound")]
    noisy = [c for c in cells if c.get("noisy")]
    print(f"generator-bound cells: {len(bound)}; noisy (>{TIE_BAND:.0%} CV): {len(noisy)}")
    print(
        f"geomean p1 vs redis {result['meta']['geomean_p1_vs_redis']:.3f} "
        f"valkey {result['meta']['geomean_p1_vs_valkey']:.3f}; "
        f"p16 vs redis {result['meta']['geomean_p16_vs_redis']:.3f} "
        f"valkey {result['meta']['geomean_p16_vs_valkey']:.3f}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
