#!/usr/bin/env python3
"""Fair localhost benchmark harness for blood-http and peer servers."""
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
OUT = ROOT / "bench" / "raw"
TMP = ROOT / "bench" / "tmp"
HOST = "127.0.0.1"
NODE = os.environ.get("NODE_BIN", str(Path.home() / "toolchains/node/bin/node"))
NGINX = os.environ.get("NGINX_BIN", str(Path.home() / "toolchains/nginx/sbin/nginx"))
OHA = os.environ.get("OHA_BIN", "oha")

SERVERS = ["blood", "nginx", "go", "node", "rust"]
WORKLOADS = {
    "plaintext": {"path": "/plaintext", "method": "GET"},
    "json": {"path": "/json", "method": "GET"},
    "echo": {"path": "/echo", "method": "POST", "body": "hello world"},
    "static_small": {"path": "/static/small.txt", "method": "GET"},
    "static_large": {"path": "/static/large.bin", "method": "GET"},
    "cpu": {"path": "/cpu", "method": "GET"},
}
CONCURRENCIES = [1, 16, 64, 256, 1024]
# Four hardware threads. Multi-core gives the server two cores and the load
# generator two cores. A 3+1 split was measured separately and discarded:
# the generator saturated one core and capped every server near 114k req/s.
CONFIGS = {
    "1core": {"workers": 1, "server_cpus": "0", "load_cpus": "1-3"},
    "2core": {"workers": 2, "server_cpus": "0-1", "load_cpus": "2-3"},
}
WARMUP = os.environ.get("BENCH_WARMUP", "2s")
DURATION = os.environ.get("BENCH_DURATION", "4s")
REPEATS = int(os.environ.get("BENCH_REPEATS", "3"))
SOAK_SECONDS = int(os.environ.get("BENCH_SOAK", "60"))


def clk() -> int:
    return os.sysconf("SC_CLK_TCK")


def read_stat(pid: int) -> tuple[int, int] | None:
    try:
        parts = Path(f"/proc/{pid}/stat").read_text().split()
        return int(parts[13]) + int(parts[14]), int(parts[21])  # utime+stime, start unused
    except (FileNotFoundError, ProcessLookupError, IndexError, ValueError):
        return None


def rss_kb(pid: int) -> int:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except (FileNotFoundError, ProcessLookupError, ValueError):
        return 0
    return 0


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
        st = read_stat(p)
        if st:
            total += st[0]
    return total


def tree_rss_kb(pid: int) -> int:
    # Sum of each process VmRSS. For nginx this is master + worker and
    # double-counts pages shared between them.
    return sum(rss_kb(p) for p in children(pid))


def wait_port(port: int, timeout: float = 8.0) -> None:
    # 20 ms between connect attempts. That interval dominates the published
    # startup.json medians, so those times are not used as a ranking.
    import socket
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, port), 0.2):
                return
        except OSError:
            time.sleep(0.02)
    raise RuntimeError(f"server did not listen on {port}")


def start_server(name: str, port: int, workers: int, cpus: str) -> subprocess.Popen:
    TMP.mkdir(parents=True, exist_ok=True)
    if name == "blood":
        cmd = [str(ROOT / "blood-http"), "--port", str(port), "--workers", str(workers), "--root", str(ROOT / "public")]
    elif name == "go":
        cmd = [str(ROOT / "peers/go/peer-go"), "--port", str(port), "--workers", str(workers), "--root", str(ROOT / "public")]
    elif name == "node":
        cmd = [NODE, str(ROOT / "peers/node/server.js"), "--port", str(port), "--workers", str(workers), "--root", str(ROOT / "public")]
    elif name == "rust":
        cmd = [str(ROOT / "peers/rust/peer-rust"), "--port", str(port), "--workers", str(workers), "--root", str(ROOT / "public")]
    elif name == "nginx":
        conf = TMP / f"nginx-{port}.conf"
        subprocess.check_call([
            sys.executable, str(ROOT / "scripts/render-nginx.py"),
            "--workers", str(workers), "--port", str(port), "--root", str(ROOT / "public"),
            "--out", str(conf), "--pid", str(TMP / f"nginx-{port}.pid"),
            "--errorlog", str(TMP / f"nginx-{port}.log"),
            "--jspath", str(ROOT / "peers/nginx"),
        ])
        cmd = [NGINX, "-c", str(conf), "-p", str(TMP)]
    else:
        raise ValueError(name)
    wrapped = ["taskset", "-c", cpus, *cmd]
    env = os.environ.copy()
    if name == "blood":
        env["BLOOD_THREADS"] = str(workers)
    proc = subprocess.Popen(wrapped, cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, env=env)
    wait_port(port)
    return proc


def stop_server(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=2)


def cpu_count(spec: str) -> int:
    total = 0
    for part in spec.split(","):
        if "-" in part:
            start, end = part.split("-", 1)
            total += int(end) - int(start) + 1
        elif part:
            total += 1
    return max(total, 1)


def oha_cmd(port: int, workload: dict, conc: int, duration: str, load_cpus: str, keepalive: bool, fmt: str) -> list[str]:
    cmd = [
        "taskset", "-c", load_cpus, OHA,
        "--worker-threads", str(cpu_count(load_cpus)),
        "-c", str(conc), "-z", duration, "-w", "--no-tui",
        "--output-format", fmt, "-t", "10s",
        "--connect-timeout", "2s",
    ]
    if not keepalive:
        cmd.append("--disable-keepalive")
    if workload["method"] == "POST":
        cmd += ["-m", "POST", "-d", workload.get("body", ""), "-T", "application/octet-stream"]
    cmd.append(f"http://{HOST}:{port}{workload['path']}")
    return cmd


def run_oha(port: int, workload: dict, conc: int, duration: str, load_cpus: str, keepalive: bool) -> dict:
    raw = subprocess.check_output(oha_cmd(port, workload, conc, duration, load_cpus, keepalive, "json"), text=True)
    return json.loads(raw)


def summarize_run(oha: dict, cpu_pct: float, rss_kb: int, load_cpu_pct: float) -> dict:
    lat = oha.get("latencyPercentiles") or {}
    summary = oha.get("summary") or {}
    status = oha.get("statusCodeDistribution") or {}
    errors = oha.get("errorDistribution") or {}
    ok = int(status.get("200", 0))
    total = sum(int(v) for v in status.values()) + sum(int(v) for v in errors.values())
    return {
        "rps": summary.get("requestsPerSec"),
        "p50_ms": (lat.get("p50") or 0) * 1000,
        "p90_ms": (lat.get("p90") or 0) * 1000,
        "p99_ms": (lat.get("p99") or 0) * 1000,
        "p999_ms": (lat.get("p99.9") or 0) * 1000,
        "success_rate": summary.get("successRate"),
        "ok": ok,
        "total": total,
        "errors": errors,
        "status": status,
        "server_cpu_pct": cpu_pct,
        "server_rss_kb": rss_kb,
        "load_cpu_pct": load_cpu_pct,
    }


def measure_once(proc: subprocess.Popen, port: int, workload: dict, conc: int, load_cpus: str, keepalive: bool) -> dict:
    cmd = oha_cmd(port, workload, conc, DURATION, load_cpus, keepalive, "json")
    t0 = time.time()
    cpu0 = tree_cpu_ticks(proc.pid)
    load = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    load0 = tree_cpu_ticks(load.pid)
    load_last = load0
    while load.poll() is None:
        load_last = tree_cpu_ticks(load.pid)
        time.sleep(0.05)
    raw, _ = load.communicate()
    t1 = time.time()
    cpu1 = tree_cpu_ticks(proc.pid)
    rss = tree_rss_kb(proc.pid)
    dt = max(t1 - t0, 1e-6)
    cpu_pct = ((cpu1 - cpu0) / clk()) / dt * 100.0
    load_pct = ((load_last - load0) / clk()) / dt * 100.0
    oha = json.loads(raw)
    return summarize_run(oha, cpu_pct, rss, load_pct)


def median_metric(runs: list[dict], key: str) -> float:
    vals = [r[key] for r in runs if r.get(key) is not None]
    return float(statistics.median(vals)) if vals else 0.0


def stdev_metric(runs: list[dict], key: str) -> float:
    vals = [r[key] for r in runs if r.get(key) is not None]
    return float(statistics.pstdev(vals)) if len(vals) > 1 else 0.0


def startup_and_size() -> dict:
    info = {}
    binaries = {
        "blood": ROOT / "blood-http",
        "nginx": Path(NGINX),
        "go": ROOT / "peers/go/peer-go",
        "node": Path(NODE),
        "rust": ROOT / "peers/rust/peer-rust",
    }
    port = 18200
    for name, path in binaries.items():
        samples = []
        for i in range(5):
            t0 = time.perf_counter()
            proc = start_server(name, port, 1, "0")
            samples.append((time.perf_counter() - t0) * 1000)
            stop_server(proc)
            port += 1
        info[name] = {
            "startup_ms_median": statistics.median(samples),
            "startup_ms_samples": samples,
            "binary_bytes": path.stat().st_size if path.exists() else None,
            "binary_path": str(path.name),
        }
    return info


def soak(name: str, cfg_name: str, cfg: dict, port: int) -> dict:
    proc = start_server(name, port, cfg["workers"], cfg["server_cpus"])
    samples = []
    try:
        run_oha(port, WORKLOADS["plaintext"], 64, "2s", cfg["load_cpus"], True)
        t_end = time.time() + SOAK_SECONDS
        # background load
        load = subprocess.Popen([
            "taskset", "-c", cfg["load_cpus"], OHA,
            "--worker-threads", str(cpu_count(cfg["load_cpus"])),
            "-c", "64", "-z", f"{SOAK_SECONDS}s", "-w", "--no-tui", "--output-format", "quiet",
            f"http://{HOST}:{port}/plaintext",
        ])
        while time.time() < t_end:
            samples.append({"t": time.time(), "rss_kb": tree_rss_kb(proc.pid)})
            time.sleep(1)
        load.wait(timeout=15)
    finally:
        stop_server(proc)
    rss = [s["rss_kb"] for s in samples]
    return {
        "server": name,
        "config": cfg_name,
        "samples": samples,
        "rss_start_kb": rss[0] if rss else 0,
        "rss_end_kb": rss[-1] if rss else 0,
        "rss_max_kb": max(rss) if rss else 0,
        "rss_delta_kb": (rss[-1] - rss[0]) if rss else 0,
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    meta = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "warmup": WARMUP,
        "duration": DURATION,
        "repeats": REPEATS,
        "concurrency": CONCURRENCIES,
        "configs": CONFIGS,
        "nproc": os.cpu_count(),
        "note": "Servers pinned to the listed CPUs. Load generator pinned to the remaining CPUs. oha worker threads equal the load-generator CPU count; the default of 4 threads on a 2-CPU load pin inflated p99 to about 4 ms.",
    }
    (OUT / "meta.json").write_text(json.dumps(meta, indent=2))

    print("measuring startup and binary size", flush=True)
    startup = startup_and_size()
    (OUT / "startup.json").write_text(json.dumps(startup, indent=2))

    results = []
    port = 18300
    for cfg_name, cfg in CONFIGS.items():
        for server in SERVERS:
            print(f"== {server} {cfg_name} ==", flush=True)
            proc = start_server(server, port, cfg["workers"], cfg["server_cpus"])
            try:
                for wname, workload in WORKLOADS.items():
                    for conc in CONCURRENCIES:
                        run_oha(port, workload, conc, WARMUP, cfg["load_cpus"], True)
                        runs = []
                        for _ in range(REPEATS):
                            runs.append(measure_once(proc, port, workload, conc, cfg["load_cpus"], True))
                        cell = {
                            "server": server,
                            "config": cfg_name,
                            "workload": wname,
                            "concurrency": conc,
                            "keepalive": True,
                            "runs": runs,
                            "rps_median": median_metric(runs, "rps"),
                            "rps_stdev": stdev_metric(runs, "rps"),
                            "p50_ms_median": median_metric(runs, "p50_ms"),
                            "p90_ms_median": median_metric(runs, "p90_ms"),
                            "p99_ms_median": median_metric(runs, "p99_ms"),
                            "p999_ms_median": median_metric(runs, "p999_ms"),
                            "cpu_median": median_metric(runs, "server_cpu_pct"),
                            "load_cpu_median": median_metric(runs, "load_cpu_pct"),
                            "rss_median_kb": median_metric(runs, "server_rss_kb"),
                            "success_median": median_metric(runs, "success_rate"),
                        }
                        results.append(cell)
                        print(f"  {wname} c={conc} rps={cell['rps_median']:.0f} p99={cell['p99_ms_median']:.2f}ms", flush=True)
                # connection churn
                run_oha(port, WORKLOADS["plaintext"], 64, WARMUP, cfg["load_cpus"], False)
                runs = [measure_once(proc, port, WORKLOADS["plaintext"], 64, cfg["load_cpus"], False) for _ in range(REPEATS)]
                results.append({
                    "server": server,
                    "config": cfg_name,
                    "workload": "plaintext",
                    "concurrency": 64,
                    "keepalive": False,
                    "runs": runs,
                    "rps_median": median_metric(runs, "rps"),
                    "rps_stdev": stdev_metric(runs, "rps"),
                    "p50_ms_median": median_metric(runs, "p50_ms"),
                    "p90_ms_median": median_metric(runs, "p90_ms"),
                    "p99_ms_median": median_metric(runs, "p99_ms"),
                    "p999_ms_median": median_metric(runs, "p999_ms"),
                    "cpu_median": median_metric(runs, "server_cpu_pct"),
                    "load_cpu_median": median_metric(runs, "load_cpu_pct"),
                    "rss_median_kb": median_metric(runs, "server_rss_kb"),
                    "success_median": median_metric(runs, "success_rate"),
                })
            finally:
                stop_server(proc)
            port += 1
            (OUT / "results.json").write_text(json.dumps(results, indent=2))

    print("soak runs", flush=True)
    soaks = []
    port = 18400
    for cfg_name, cfg in CONFIGS.items():
        for server in SERVERS:
            print(f"soak {server} {cfg_name}", flush=True)
            soaks.append(soak(server, cfg_name, cfg, port))
            port += 1
            (OUT / "soak.json").write_text(json.dumps(soaks, indent=2))

    print("done", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
