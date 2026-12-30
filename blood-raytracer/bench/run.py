#!/usr/bin/env python3
"""Benchmark campaign for blood-raytracer and language peers.

Primary timed quantity is render_ns from the program (scene load and PPM
write sit outside that timer). Wall time and CPU come from os.wait4.
Peak RSS is the child's /proc/self/status VmHWM (rss_kib= on stderr).
Linux ru_maxrss after fork+exec still reports the Python parent's HWM,
so wait4 RSS is not used. GNU time is not required.
"""
from __future__ import annotations

import json
import math
import os
import platform
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = Path(__file__).resolve().parent
SCENES = ROOT / "scenes"
OUT = BENCH / "out"
RESULTS = BENCH / "results.json"

STATS_RE = re.compile(
    r"brt render_ns=(?P<ns>\d+) rays=(?P<rays>\d+) width=(?P<w>\d+) "
    r"height=(?P<h>\d+) spp=(?P<spp>\d+) threads=(?P<th>\d+) "
    r"prims=(?P<prims>\d+) nodes=(?P<nodes>\d+)(?: rss_kib=(?P<rss>\d+))?"
)

ENV = os.environ.copy()
ENV["BLOOD_TOOLCHAIN"] = "0.0.26"
ENV["CARGO_TERM_COLOR"] = "never"
# Prefer current stable Go / rustc when installed beside the image defaults.
_extra_path = "/usr/local/go-1.27.5/bin:/usr/local/cargo/bin"
ENV["PATH"] = _extra_path + ":" + ENV.get("PATH", "")

BINS = {
    "blood": [str(ROOT / "blood-raytracer")],
    "cpp": [str(ROOT / "peers" / "cpp" / "brt")],
    "rust": [str(ROOT / "peers" / "rust" / "target" / "release" / "brt")],
    "go": [str(ROOT / "peers" / "go" / "brt")],
    "python": [sys.executable, str(ROOT / "peers" / "python" / "brt.py")],
}

COMPILED = ["blood", "cpp", "rust", "go"]


def median(xs: list[float]) -> float:
    return float(statistics.median(xs))


def spread(xs: list[float]) -> dict:
    if not xs:
        return {"n": 0}
    s = sorted(xs)
    n = len(s)
    q1 = float(statistics.median(s[: n // 2])) if n >= 4 else s[0]
    q3 = float(statistics.median(s[(n + 1) // 2 :])) if n >= 4 else s[-1]
    return {
        "n": n,
        "median": median(s),
        "mean": float(statistics.fmean(s)),
        "stdev": float(statistics.stdev(s)) if n > 1 else 0.0,
        "min": float(s[0]),
        "max": float(s[-1]),
        "q1": q1,
        "q3": q3,
        "iqr": q3 - q1,
    }


def machine() -> dict:
    cpu = ""
    cores = 0
    with open("/proc/cpuinfo") as f:
        for line in f:
            if line.startswith("model name") and not cpu:
                cpu = line.split(":", 1)[1].strip()
            if line.startswith("processor"):
                cores += 1
    mem = ""
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemTotal"):
                mem = line.split(":", 1)[1].strip()
                break
    uname = os.uname()
    return {
        "os": f"{uname.sysname} {uname.release} {uname.machine}",
        "kernel": uname.release,
        "cpu": cpu,
        "cores": cores,
        "ram": mem,
        "python": platform.python_version(),
        "hostname_omitted": True,
    }


def tool_versions() -> dict:
    def out(cmd: list[str]) -> str:
        p = subprocess.run(cmd, capture_output=True, text=True, env=ENV)
        text = (p.stdout or p.stderr).strip().splitlines()
        return text[0] if text else ""

    return {
        "blood": out(["blood", "--version"]),
        "g++": out(["g++", "--version"]),
        "rustc": out(["rustc", "--version"]),
        "cargo": out(["cargo", "--version"]),
        "go": out(["go", "version"]),
        "python": platform.python_version(),
    }


def time_cmd(cmd: list[str], cwd: Path | None = None) -> tuple[float, str, str, int]:
    t0 = time.perf_counter()
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=ENV)
    dt = time.perf_counter() - t0
    if p.returncode != 0:
        raise SystemExit(f"build failed ({p.returncode}): {' '.join(cmd)}\n{p.stderr}")
    return dt, p.stdout, p.stderr, p.returncode


def measure_compile() -> dict:
    print("== compile times (clean rebuilds) ==", flush=True)
    rows = {}

    blood_dir = ROOT
    subprocess.run(["rm", "-rf", str(blood_dir / ".blood")], check=False)
    t, _, _, _ = time_cmd(
        ["blood", "build", "--release", "-o", "blood-raytracer"],
        cwd=blood_dir,
    )
    rows["blood"] = {
        "seconds": t,
        "binary": str(ROOT / "blood-raytracer"),
        "bytes": (ROOT / "blood-raytracer").stat().st_size,
        "cmd": "rm -rf .blood && BLOOD_TOOLCHAIN=0.0.26 blood build --release -o blood-raytracer",
        "note": "package rebuild; toolchain cache in ~/.cache/blood is not deleted (std is not recompiled)",
    }
    print(f"  blood {t:.3f}s  {(ROOT / 'blood-raytracer').stat().st_size} bytes", flush=True)

    cpp_dir = ROOT / "peers" / "cpp"
    subprocess.run(["make", "clean"], cwd=cpp_dir, env=ENV, capture_output=True)
    t, _, _, _ = time_cmd(["make"], cwd=cpp_dir)
    rows["cpp"] = {
        "seconds": t,
        "binary": str(cpp_dir / "brt"),
        "bytes": (cpp_dir / "brt").stat().st_size,
        "cmd": "g++ -O3 -DNDEBUG -std=c++17 -pthread -o brt brt.cpp",
    }
    print(f"  cpp   {t:.3f}s  {(cpp_dir / 'brt').stat().st_size} bytes", flush=True)

    rust_dir = ROOT / "peers" / "rust"
    subprocess.run(["cargo", "clean"], cwd=rust_dir, env=ENV, capture_output=True)
    env_rs = ENV.copy()
    env_rs["CARGO_INCREMENTAL"] = "0"
    t0 = time.perf_counter()
    p = subprocess.run(
        ["cargo", "build", "--release"],
        cwd=rust_dir,
        capture_output=True,
        text=True,
        env=env_rs,
    )
    t = time.perf_counter() - t0
    if p.returncode != 0:
        raise SystemExit(f"cargo build failed\n{p.stderr}")
    rust_bin = rust_dir / "target" / "release" / "brt"
    rows["rust"] = {
        "seconds": t,
        "binary": str(rust_bin),
        "bytes": rust_bin.stat().st_size,
        "cmd": "CARGO_INCREMENTAL=0 cargo clean && cargo build --release",
        "note": "crates.io deps already downloaded; incremental compilation off",
    }
    print(f"  rust  {t:.3f}s  {rust_bin.stat().st_size} bytes", flush=True)

    go_dir = ROOT / "peers" / "go"
    (go_dir / "brt").unlink(missing_ok=True)
    gocache = BENCH / "tmp" / "gocache"
    subprocess.run(["rm", "-rf", str(gocache)], check=False)
    gocache.mkdir(parents=True, exist_ok=True)
    env_go = ENV.copy()
    env_go["GOCACHE"] = str(gocache)
    t0 = time.perf_counter()
    p = subprocess.run(["go", "build", "-o", "brt", "."], cwd=go_dir, capture_output=True, text=True, env=env_go)
    t = time.perf_counter() - t0
    if p.returncode != 0:
        raise SystemExit(f"go build failed\n{p.stderr}")
    rows["go"] = {
        "seconds": t,
        "binary": str(go_dir / "brt"),
        "bytes": (go_dir / "brt").stat().st_size,
        "cmd": "GOCACHE=<empty> go build -o brt .",
        "note": "fresh GOCACHE; stdlib in GOROOT is still precompiled",
    }
    print(f"  go    {t:.3f}s  {(go_dir / 'brt').stat().st_size} bytes", flush=True)

    py = ROOT / "peers" / "python" / "brt.py"
    rows["python"] = {
        "seconds": None,
        "binary": str(py),
        "bytes": py.stat().st_size,
        "cmd": "python3 peers/python/brt.py (interpreted)",
        "note": "no compile step; timed as a process start of CPython",
    }
    return rows


def run_wait4(cmd: list[str]) -> dict:
    rfd, wfd = os.pipe()
    t0 = time.perf_counter()
    pid = os.fork()
    if pid == 0:
        os.close(rfd)
        os.dup2(wfd, 2)
        os.close(wfd)
        os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        os.environ["BLOOD_TOOLCHAIN"] = "0.0.26"
        try:
            os.execvp(cmd[0], cmd)
        except OSError:
            os._exit(127)
    os.close(wfd)
    _, status, ru = os.wait4(pid, 0)
    wall = time.perf_counter() - t0
    chunks = []
    while True:
        buf = os.read(rfd, 4096)
        if not buf:
            break
        chunks.append(buf)
    os.close(rfd)
    stderr = b"".join(chunks).decode("utf-8", "replace")
    code = os.waitstatus_to_exitcode(status)
    if code != 0:
        raise SystemExit(f"command failed ({code}): {' '.join(cmd)}\n{stderr}")
    m = STATS_RE.search(stderr)
    if not m:
        raise SystemExit(f"missing stats: {' '.join(cmd)}\n{stderr}")
    render_ns = int(m.group("ns"))
    rays = int(m.group("rays"))
    render_s = render_ns / 1e9
    return {
        "wall_s": wall,
        "render_s": render_s,
        "render_ns": render_ns,
        "rays": rays,
        "rays_per_s": rays / render_s if render_s > 0 else 0.0,
        "rss_kib": int(m.group("rss")) if m.group("rss") else 0,
        "cpu_user_s": float(ru.ru_utime),
        "cpu_sys_s": float(ru.ru_stime),
        "cpu_s": float(ru.ru_utime) + float(ru.ru_stime),
        "stderr": stderr.strip(),
        "width": int(m.group("w")),
        "height": int(m.group("h")),
        "spp": int(m.group("spp")),
        "threads": int(m.group("th")),
        "prims": int(m.group("prims")),
        "nodes": int(m.group("nodes")),
    }


def cmd_for(lang: str, scene: Path, width: int, height: int, spp: int, threads: int) -> list[str]:
    return BINS[lang] + [
        "--scene",
        str(scene),
        "--width",
        str(width),
        "--height",
        str(height),
        "--spp",
        str(spp),
        "--threads",
        str(threads),
        "--seed",
        "1",
        "--dry",
    ]


def measure_job(
    lang: str,
    scene: Path,
    width: int,
    height: int,
    spp: int,
    threads: int,
    warmup: int,
    repeats: int,
) -> dict:
    cmd = cmd_for(lang, scene, width, height, spp, threads)
    for _ in range(warmup):
        run_wait4(cmd)
    runs = [run_wait4(cmd) for _ in range(repeats)]
    render = [r["render_s"] for r in runs]
    wall = [r["wall_s"] for r in runs]
    rays_s = [r["rays_per_s"] for r in runs]
    rss = [r["rss_kib"] for r in runs]
    cpu = [r["cpu_s"] for r in runs]
    rays = {r["rays"] for r in runs}
    if len(rays) != 1:
        raise SystemExit(f"ray count drifted for {lang} {scene.name}: {rays}")
    med_render = median(render)
    return {
        "lang": lang,
        "scene": scene.name,
        "width": width,
        "height": height,
        "spp": spp,
        "threads": threads,
        "warmup": warmup,
        "repeats": repeats,
        "rays": next(iter(rays)),
        "render_s": spread(render),
        "wall_s": spread(wall),
        "rays_per_s": spread(rays_s),
        "rss_kib": spread(rss),
        "cpu_s": spread(cpu),
        "runs": [
            {
                "render_s": r["render_s"],
                "wall_s": r["wall_s"],
                "rays_per_s": r["rays_per_s"],
                "rss_kib": r["rss_kib"],
                "cpu_s": r["cpu_s"],
            }
            for r in runs
        ],
        "speedup_placeholder": None,
        "median_render_s": med_render,
        "median_rays_per_s": median(rays_s),
        "median_rss_kib": median(rss),
        "median_cpu_s": median(cpu),
        "median_wall_s": median(wall),
    }


def print_job(row: dict) -> None:
    print(
        f"  {row['lang']:7} {row['scene']:18} {row['width']}x{row['height']} "
        f"spp={row['spp']:<4} t={row['threads']}  "
        f"render={row['median_render_s']:.4f}s  "
        f"rays/s={row['median_rays_per_s']:.0f}  "
        f"rss={row['median_rss_kib']:.0f} KiB",
        flush=True,
    )


def attach_speedups(rows: list[dict]) -> None:
    by_key: dict[tuple, dict] = {}
    for r in rows:
        key = (r["scene"], r["width"], r["height"], r["spp"], r["threads"])
        by_key.setdefault(key, {})[r["lang"]] = r
    for group in by_key.values():
        blood = group.get("blood")
        if not blood:
            continue
        b = blood["median_render_s"]
        for lang, row in group.items():
            if lang == "blood":
                row["speedup_vs_blood"] = 1.0
            else:
                # peer_median / blood_median; >1 means Blood finished sooner
                row["speedup_vs_blood"] = row["median_render_s"] / b if b > 0 else None
            if lang != "blood":
                blood.setdefault("speedup_vs", {})[lang] = (
                    row["median_render_s"] / b if b > 0 else None
                )


def run_suite() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    compile_info = measure_compile()

    jobs: list[dict] = []

    scene_specs = [
        ("three-spheres.brt", 640, 360, 32, 1, 1, 3),
        ("cornell.brt", 400, 400, 32, 1, 1, 3),
        ("scatter.brt", 640, 360, 16, 1, 1, 3),
        ("studio.brt", 640, 360, 16, 1, 1, 3),
    ]
    print("== scenes (1 thread) ==", flush=True)
    for scene, w, h, spp, th, warm, reps in scene_specs:
        for lang in COMPILED:
            row = measure_job(lang, SCENES / scene, w, h, spp, th, warm, reps)
            row["group"] = "scene"
            jobs.append(row)
            print_job(row)

    print("== resolution sweep (three-spheres spp=16 t=1) ==", flush=True)
    for w, h in ((160, 90), (320, 180), (640, 360), (960, 540)):
        reps = 3
        for lang in COMPILED:
            row = measure_job(lang, SCENES / "three-spheres.brt", w, h, 16, 1, 1, reps)
            row["group"] = "resolution"
            jobs.append(row)
            print_job(row)

    print("== spp sweep (three-spheres 320x180 t=1) ==", flush=True)
    for spp in (4, 16, 64, 128):
        reps = 3
        for lang in COMPILED:
            row = measure_job(lang, SCENES / "three-spheres.brt", 320, 180, spp, 1, 1, reps)
            row["group"] = "spp"
            jobs.append(row)
            print_job(row)

    print("== threads (studio 480x270 spp=16) ==", flush=True)
    for th in (1, 2, 4):
        for lang in COMPILED:
            row = measure_job(lang, SCENES / "studio.brt", 480, 270, 16, th, 1, 3)
            row["group"] = "threads"
            jobs.append(row)
            print_job(row)

    print("== python small only (three-spheres 64x36 spp=2 t=1) ==", flush=True)
    row = measure_job("python", SCENES / "three-spheres.brt", 64, 36, 2, 1, 1, 3)
    row["group"] = "python_small"
    jobs.append(row)
    print_job(row)
    for lang in COMPILED:
        ref = measure_job(lang, SCENES / "three-spheres.brt", 64, 36, 2, 1, 1, 3)
        ref["group"] = "python_small"
        jobs.append(ref)
        print_job(ref)

    attach_speedups(jobs)

    scaling = []
    for lang in COMPILED:
        ones = [
            j
            for j in jobs
            if j["group"] == "threads" and j["lang"] == lang and j["threads"] == 1
        ]
        if not ones:
            continue
        t1 = ones[0]["median_render_s"]
        for j in jobs:
            if j["group"] != "threads" or j["lang"] != lang:
                continue
            n = j["threads"]
            j["parallel_efficiency"] = (t1 / j["median_render_s"]) / n if j["median_render_s"] else None
            scaling.append(
                {
                    "lang": lang,
                    "threads": n,
                    "median_render_s": j["median_render_s"],
                    "speedup_vs_1": t1 / j["median_render_s"] if j["median_render_s"] else None,
                    "efficiency": j["parallel_efficiency"],
                }
            )

    return {
        "experiment": "blood-raytracer",
        "blood": "0.0.26",
        "algorithm": "unidirectional path tracer, NEE on Lambert/checker toward quad lights, midpoint-split BVH, f64, xorshift64* RNG, ACES+gamma 2.2",
        "speedup_definition": "peer_median_render_s / blood_median_render_s; >1 means Blood finished sooner",
        "timer": "render_ns from the program (excludes scene load and PPM write); wall/CPU from wait4; RSS is child VmHWM (rss_kib=)",
        "machine": machine(),
        "tools": tool_versions(),
        "compile": compile_info,
        "jobs": jobs,
        "scaling": scaling,
    }


def main() -> int:
    t0 = time.perf_counter()
    data = run_suite()
    data["campaign_wall_s"] = time.perf_counter() - t0
    RESULTS.write_text(json.dumps(data, indent=2) + "\n")
    print(f"wrote {RESULTS}  campaign_wall={data['campaign_wall_s']:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
