#!/usr/bin/env python3
"""Render dark-theme blood-redis charts from bench/results.json."""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "bench" / "results.json"
V1_RAW = ROOT / "bench" / "raw" / "v1-results.json"
CHARTS = ROOT / "bench" / "charts"

COLORS = {
    "blood": "#f07178",
    "redis": "#7fd962",
    "valkey": "#59c2ff",
}
SERVERS = ["blood", "redis", "valkey"]
HEADLINE = ["ping", "set", "get", "incr", "lpush", "sadd", "hset", "mixed"]
HEADLINE_LABELS = ["PING", "SET", "GET", "INCR", "LPUSH", "SADD", "HSET", "mixed 1:10"]
TIE_BAND = 0.05


def style() -> None:
    plt.rcParams.update({
        "figure.facecolor": "#111418",
        "axes.facecolor": "#171b21",
        "savefig.facecolor": "#111418",
        "axes.edgecolor": "#3a4250",
        "axes.labelcolor": "#e6e6e6",
        "xtick.color": "#c8cdd6",
        "ytick.color": "#c8cdd6",
        "text.color": "#e6e6e6",
        "grid.color": "#2a313c",
        "axes.titleweight": "semibold",
        "font.size": 10,
        "axes.titlesize": 12,
    })


def load() -> dict:
    return json.loads(RAW.read_text())


def cells(data: dict, **kwargs) -> list[dict]:
    out = []
    for r in data["cells"]:
        if all(r.get(k) == v for k, v in kwargs.items()):
            out.append(r)
    return out


def one(data: dict, **kwargs) -> dict | None:
    hit = cells(data, **kwargs)
    return hit[0] if hit else None


def save(fig, name: str) -> None:
    CHARTS.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(CHARTS / name, dpi=140)
    plt.close(fig)


def grouped(title, ylabel, labels, series, fname, rotation=15, yerr=None):
    fig, ax = plt.subplots(figsize=(11.4, 5.6))
    x = np.arange(len(labels))
    width = 0.24
    for i, server in enumerate(SERVERS):
        err = yerr[server] if yerr else None
        ax.bar(
            x + (i - 1) * width, series[server], width, label=server,
            color=COLORS[server], yerr=err, capsize=2, ecolor="#9aa3b2",
        )
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=rotation, ha="right")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.35)
    ax.legend(frameon=False, ncol=3)
    save(fig, fname)


def err_from(hit: dict | None) -> tuple[float, float]:
    if not hit:
        return (0.0, 0.0)
    med = hit.get("ops_median", 0)
    lo = hit.get("ops_min", med)
    hi = hit.get("ops_max", med)
    return (max(med - lo, 0), max(hi - med, 0))


def headline_series(data: dict, pipeline: int, key: str) -> dict:
    series = {s: [] for s in SERVERS}
    for w in HEADLINE:
        for s in SERVERS:
            hit = one(data, server=s, workload=w, pipeline=pipeline)
            series[s].append((hit or {}).get(key, 0) or 0)
    return series


def headline_throughput(data: dict) -> None:
    series = headline_series(data, 1, "ops_median")
    yerr = {s: [[], []] for s in SERVERS}
    for w in HEADLINE:
        for s in SERVERS:
            lo, hi = err_from(one(data, server=s, workload=w, pipeline=1))
            yerr[s][0].append(lo)
            yerr[s][1].append(hi)
    grouped(
        "Throughput, 1 server core, 48 connections, pipeline 1  ·  median of 5, whiskers min–max",
        "ops / s (median)",
        HEADLINE_LABELS,
        series,
        "throughput-headline.png",
        yerr=yerr,
    )
    series16 = headline_series(data, 16, "ops_median")
    yerr16 = {s: [[], []] for s in SERVERS}
    for w in HEADLINE:
        for s in SERVERS:
            lo, hi = err_from(one(data, server=s, workload=w, pipeline=16))
            yerr16[s][0].append(lo)
            yerr16[s][1].append(hi)
    grouped(
        "Throughput, 1 server core, 48 connections, pipeline 16  ·  median of 5, whiskers min–max",
        "ops / s (median)",
        HEADLINE_LABELS,
        series16,
        "throughput-pipeline16.png",
        yerr=yerr16,
    )


def headline_latency(data: dict) -> None:
    fig, axes = plt.subplots(2, 4, figsize=(13.2, 6.8), sharey=False)
    for ax, w, lab in zip(axes.ravel(), HEADLINE, HEADLINE_LABELS):
        labels = ["mean", "p50", "p99"]
        x = np.arange(3)
        width = 0.24
        for i, s in enumerate(SERVERS):
            hit = one(data, server=s, workload=w, pipeline=1)
            vals = [0, 0, 0]
            if hit:
                vals = [hit.get("avg_ms_median") or 0, hit["p50_ms_median"], hit["p99_ms_median"]]
            ax.bar(x + (i - 1) * width, vals, width, color=COLORS[s], label=s)
        ax.set_title(lab)
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=0.35)
    axes[0, 0].legend(frameon=False, fontsize=8)
    fig.suptitle("Latency at headline settings, milliseconds (mean = memtier Average Latency)", color="#e6e6e6")
    save(fig, "latency-headline.png")


def concurrency_chart(data: dict) -> None:
    fig, ax = plt.subplots(figsize=(10.4, 5.4))
    for s in SERVERS:
        rows = cells(data, server=s, workload="get_scale")
        extra = one(data, server=s, workload="get", pipeline=1)
        if extra:
            rows = rows + [extra]
        rows = sorted(rows, key=lambda r: r["concurrency"])
        ax.plot([r["concurrency"] for r in rows], [r["ops_median"] for r in rows], marker="o", color=COLORS[s], label=s)
    ax.set_xscale("log", base=2)
    ax.set_xlabel("connections")
    ax.set_ylabel("ops / s")
    ax.set_title("GET concurrency sweep, 1 server core, pipeline 1, 100k keys")
    ax.set_ylim(bottom=0)
    ax.grid(alpha=0.35)
    ax.legend(frameon=False)
    save(fig, "concurrency-get.png")


def pipeline_chart(data: dict) -> None:
    fig, ax = plt.subplots(figsize=(10.4, 5.4))
    for s in SERVERS:
        rows = []
        g1 = one(data, server=s, workload="get", pipeline=1)
        g16 = one(data, server=s, workload="get", pipeline=16)
        if g1:
            rows.append(g1)
        rows.extend(cells(data, server=s, workload="get_pipe"))
        if g16:
            rows.append(g16)
        # unique by pipeline
        by_p = {}
        for r in rows:
            by_p[r["pipeline"]] = r
        rows = [by_p[p] for p in sorted(by_p)]
        ax.plot([r["pipeline"] for r in rows], [r["ops_median"] for r in rows], marker="o", color=COLORS[s], label=s)
    ax.set_xscale("log", base=2)
    ax.set_xlabel("pipeline depth")
    ax.set_ylabel("ops / s")
    ax.set_title("GET pipeline sweep, 1 server core, 48 connections, 100k keys")
    ax.set_ylim(bottom=0)
    ax.grid(alpha=0.35)
    ax.legend(frameon=False)
    save(fig, "pipeline-get.png")


def valuesize_chart(data: dict) -> None:
    fig, ax = plt.subplots(figsize=(10.4, 5.4))
    for s in SERVERS:
        rows = []
        a = one(data, server=s, workload="set", pipeline=1)
        b = one(data, server=s, workload="set_size")
        if a:
            rows.append(a)
        if b:
            rows.append(b)
        rows = sorted(rows, key=lambda r: r["value_bytes"])
        ax.plot([r["value_bytes"] for r in rows], [r["ops_median"] for r in rows], marker="o", color=COLORS[s], label=s)
    ax.set_xscale("log", base=2)
    ax.set_xlabel("SET value size (bytes)")
    ax.set_ylabel("ops / s")
    ax.set_title("SET value-size, 1 server core, 48 connections, pipeline 1")
    ax.set_ylim(bottom=0)
    ax.grid(alpha=0.35)
    ax.legend(frameon=False)
    save(fig, "valuesize-set.png")


def large_keyspace(data: dict) -> None:
    series = {s: [] for s in SERVERS}
    labels = ["GET 100k keys", "GET 1M keys"]
    for s in SERVERS:
        a = one(data, server=s, workload="get", pipeline=1)
        b = one(data, server=s, workload="get_1m")
        series[s] = [(a or {}).get("ops_median", 0), (b or {}).get("ops_median", 0)]
    grouped("Random GET, 100k vs 1M keyspace, 48 connections, pipeline 1", "ops / s", labels, series, "keyspace-get.png", rotation=0)


def resource_charts(data: dict) -> None:
    series_cpu = headline_series(data, 1, "cpu_median")
    series_ns = headline_series(data, 1, "cpu_ns_per_op")
    series_rss = {s: [] for s in SERVERS}
    series_load = headline_series(data, 1, "load_cpu_median")
    for w in HEADLINE:
        for s in SERVERS:
            hit = one(data, server=s, workload=w, pipeline=1)
            series_rss[s].append(((hit or {}).get("rss_kb_median") or 0) / 1024)
    grouped("Server CPU at headline settings (100 = one core)", "CPU %", HEADLINE_LABELS, series_cpu, "cpu-headline.png")
    grouped("Server CPU per operation at pipeline 1", "CPU ns / op", HEADLINE_LABELS, series_ns, "cpu-ns-per-op.png")
    grouped("Server RSS at headline settings (fresh process per cell)", "RSS MiB", HEADLINE_LABELS, series_rss, "memory-headline.png")

    series_ns16 = headline_series(data, 16, "cpu_ns_per_op")
    grouped("Server CPU per operation at pipeline 16", "CPU ns / op", HEADLINE_LABELS, series_ns16, "cpu-ns-per-op-p16.png")

    fig, ax = plt.subplots(figsize=(11.4, 5.4))
    x = np.arange(len(HEADLINE_LABELS))
    width = 0.24
    for i, s in enumerate(SERVERS):
        ax.bar(x + (i - 1) * width, series_load[s], width, label=s, color=COLORS[s])
    ax.axhline(300, color="#9aa3b2", linestyle="--", linewidth=1)
    ax.axhline(270, color="#f0c674", linestyle=":", linewidth=1)
    ax.text(len(HEADLINE_LABELS) - 0.5, 305, "budget 300%", color="#9aa3b2", fontsize=8, ha="right")
    ax.text(len(HEADLINE_LABELS) - 0.5, 275, "bound flag 270%", color="#f0c674", fontsize=8, ha="right")
    ax.set_xticks(x)
    ax.set_xticklabels(HEADLINE_LABELS, rotation=15, ha="right")
    ax.set_ylabel("load generator CPU %")
    ax.set_title("Load-generator CPU at headline settings")
    ax.set_ylim(0, 360)
    ax.grid(axis="y", alpha=0.35)
    ax.legend(frameon=False, ncol=3)
    save(fig, "load-cpu.png")


def memory_per_key_chart(data: dict) -> None:
    fig, ax = plt.subplots(figsize=(8.4, 5.0))
    names, vals = [], []
    for s in SERVERS:
        hit = one(data, server=s, workload="get_1m")
        names.append(s)
        vals.append(((hit or {}).get("rss_kb_median") or 0) / 1024)
    ax.bar(names, vals, color=[COLORS.get(n, "#aaa") for n in names])
    ax.set_ylabel("RSS MiB")
    ax.set_title("RSS during GET over 1M 32-byte keys (fresh process)")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.35)
    save(fig, "memory-per-key.png")


def soak_chart(data: dict) -> None:
    fig, ax = plt.subplots(figsize=(10.4, 5.2))
    for row in data.get("soak") or []:
        samples = row.get("samples") or []
        if not samples:
            continue
        t0 = samples[0]["t"]
        ax.plot([p["t"] - t0 for p in samples], [p["rss_kb"] / 1024 for p in samples], color=COLORS[row["server"]], label=row["server"])
    ax.set_xlabel("seconds")
    ax.set_ylabel("RSS MiB")
    ax.set_title("Soak RSS, mixed SET:GET 1:1, 48 connections (fresh process)")
    ax.set_ylim(bottom=0)
    ax.grid(alpha=0.35)
    ax.legend(frameon=False)
    save(fig, "soak-rss.png")


def binary_size_chart(data: dict) -> None:
    sizes = data["meta"]["binary_bytes"]
    fig, ax = plt.subplots(figsize=(8.0, 4.8))
    names = SERVERS
    vals = [sizes[s] / (1024 * 1024) for s in names]
    ax.bar(names, vals, color=[COLORS[s] for s in names])
    ax.set_ylabel("MiB")
    ax.set_title("Server binary size")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.35)
    save(fig, "binary-size.png")


def ratio_chart(data: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12.4, 5.2), sharey=True)
    for ax, pipe, title in ((axes[0], 1, "pipeline 1"), (axes[1], 16, "pipeline 16")):
        x = np.arange(len(HEADLINE_LABELS))
        width = 0.36
        for i, peer in enumerate(("redis", "valkey")):
            vals = []
            for w in HEADLINE:
                b = one(data, server="blood", workload=w, pipeline=pipe)
                p = one(data, server=peer, workload=w, pipeline=pipe)
                vals.append((b["ops_median"] / p["ops_median"]) if b and p and p["ops_median"] else 0)
            ax.bar(x + (i - 0.5) * width, vals, width, label=peer, color=COLORS[peer])
        ax.axhline(1.0, color="#c0caf5", linestyle="--", linewidth=1)
        ax.axhline(1 + TIE_BAND, color="#9aa3b2", linestyle=":", linewidth=0.8)
        ax.axhline(1 - TIE_BAND, color="#9aa3b2", linestyle=":", linewidth=0.8)
        ax.set_xticks(x)
        ax.set_xticklabels(HEADLINE_LABELS, rotation=20, ha="right")
        ax.set_title(title)
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=0.35)
        ax.legend(frameon=False)
    axes[0].set_ylabel("blood ops/s  /  peer ops/s")
    fig.suptitle("Throughput ratio  ·  dotted lines = ±5% tie band", color="#e6e6e6")
    save(fig, "throughput-ratio.png")


def fmt_ops(n: float) -> str:
    if n >= 1000:
        return f"{n:,.0f}"
    return f"{n:.1f}"


def geomean(xs: list[float]) -> float:
    xs = [x for x in xs if x > 0]
    if not xs:
        return 0.0
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def summary_card(data: dict) -> None:
    from matplotlib.patches import Patch

    fig = plt.figure(figsize=(16, 9), dpi=100)
    fig.patch.set_facecolor("#111418")
    fig.text(0.04, 0.945, "blood-redis", fontsize=32, color="#f07178", weight="bold")
    fig.text(
        0.04,
        0.900,
        "Experimental RESP2 server in Blood 0.0.30  ·  127.0.0.1  ·  1 server core  ·  48 connections  ·  pipeline 1  ·  100k keys",
        fontsize=11,
        color="#c8cdd6",
    )
    handles = [Patch(facecolor=COLORS[s], label=s) for s in SERVERS]
    fig.legend(
        handles=handles, loc="upper right", bbox_to_anchor=(0.975, 0.975), ncol=3,
        frameon=False, fontsize=11, labelcolor="#e6e6e6", handlelength=1.1, columnspacing=1.3, borderaxespad=0,
    )

    ax = fig.add_axes([0.055, 0.38, 0.55, 0.46])
    ax.set_facecolor("#171b21")
    series = headline_series(data, 1, "ops_median")
    x = np.arange(len(HEADLINE_LABELS))
    width = 0.24
    for i, s in enumerate(SERVERS):
        yerr = [[], []]
        for w in HEADLINE:
            lo, hi = err_from(one(data, server=s, workload=w, pipeline=1))
            yerr[0].append(lo)
            yerr[1].append(hi)
        ax.bar(x + (i - 1) * width, series[s], width, color=COLORS[s], yerr=yerr, capsize=2, ecolor="#9aa3b2")
    ax.set_xticks(x)
    ax.set_xticklabels(HEADLINE_LABELS)
    ax.set_ylabel("ops / s (median of 5)")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.35)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax2 = fig.add_axes([0.68, 0.38, 0.28, 0.46])
    ax2.set_facecolor("#171b21")
    for s in SERVERS:
        by_p = {}
        g1 = one(data, server=s, workload="get", pipeline=1)
        g16 = one(data, server=s, workload="get", pipeline=16)
        if g1:
            by_p[1] = g1
        if g16:
            by_p[16] = g16
        for r in cells(data, server=s, workload="get_pipe"):
            by_p[r["pipeline"]] = r
        rows = [by_p[p] for p in sorted(by_p)]
        ax2.plot([r["pipeline"] for r in rows], [r["ops_median"] for r in rows], marker="o", color=COLORS[s])
    ax2.set_xscale("log", base=2)
    ax2.set_title("GET vs pipeline")
    ax2.set_xlabel("pipeline depth")
    ax2.set_ylabel("ops / s")
    ax2.set_ylim(bottom=0)
    ax2.grid(alpha=0.35)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    get_b = one(data, server="blood", workload="get", pipeline=1) or {}
    get_r = one(data, server="redis", workload="get", pipeline=1) or {}
    get_v = one(data, server="valkey", workload="get", pipeline=1) or {}
    meta = data.get("meta") or {}
    g1r = meta.get("geomean_p1_vs_redis") or 0
    g1v = meta.get("geomean_p1_vs_valkey") or 0
    g16r = meta.get("geomean_p16_vs_redis") or 0

    def ratio(a, b):
        return (a / b) if b else 0

    get_lo = get_b.get("ops_min", 0)
    get_hi = get_b.get("ops_max", 0)
    col1 = (
        "Headline GET (representative)\n"
        f"blood {fmt_ops(get_b.get('ops_median', 0))} ops/s\n"
        f"range {fmt_ops(get_lo)}–{fmt_ops(get_hi)}\n"
        f"redis {fmt_ops(get_r.get('ops_median', 0))}  ({ratio(get_b.get('ops_median', 0), get_r.get('ops_median', 1)):.2f}×)\n"
        f"valkey {fmt_ops(get_v.get('ops_median', 0))}  ({ratio(get_b.get('ops_median', 0), get_v.get('ops_median', 1)):.2f}×)"
    )
    col2 = (
        "Geomean across 8 workloads\n"
        f"pipeline 1 vs redis {g1r:.2f}×  vs valkey {g1v:.2f}×\n"
        f"pipeline 16 vs redis {g16r:.2f}×\n"
        "Tie band ±5%  ·  32-byte values\n"
        "Not the same-key or pipeline-64 case"
    )
    hset_b = one(data, server="blood", workload="hset", pipeline=1) or {}
    hset_r = one(data, server="redis", workload="hset", pipeline=1) or {}
    mem = {m.get("shape"): m for m in (data.get("memory") or []) if m.get("server") == "blood"}
    h5 = mem.get("hashes_1m_x5") or {}
    s1m = mem.get("strings_1m") or {}
    col3 = (
        "Read this first\n"
        "Single-threaded, localhost, persistence off\n"
        "Redis 8.12.2  ·  Valkey 9.2.2  ·  jemalloc\n"
        f"HSET {fmt_ops(hset_b.get('ops_median', 0))} vs redis {fmt_ops(hset_r.get('ops_median', 0))}\n"
        f"RSS 1M strings {((s1m.get('rss_kb_median') or 0)/1024):.0f} MiB  ·  1M×5 hashes {((h5.get('rss_kb_median') or 0)/1024):.0f} MiB"
    )
    fig.text(0.04, 0.305, "Wins, losses, caveats  ·  single-core, 48 connections, pipeline 1", fontsize=13, color="#e6e6e6", weight="semibold")
    fig.text(0.04, 0.055, col1, fontsize=11.5, color="#e6e6e6", va="bottom", linespacing=1.45)
    fig.text(0.36, 0.055, col2, fontsize=11.5, color="#e6e6e6", va="bottom", linespacing=1.45)
    fig.text(0.68, 0.055, col3, fontsize=11.5, color="#c8cdd6", va="bottom", linespacing=1.45)

    CHARTS.mkdir(parents=True, exist_ok=True)
    fig.savefig(CHARTS / "summary-card.png", dpi=100, facecolor=fig.get_facecolor())
    plt.close(fig)


def memory_shapes_chart(data: dict) -> None:
    rows = data.get("memory") or []
    if not rows:
        return
    order = ["strings_1m", "hashes_1m_x5", "hashes_100k_x100", "hashes_10k_x1000"]
    labels = ["1M strings", "1M hashes ×5", "100k hashes ×100", "10k hashes ×1000"]
    series = {s: [] for s in SERVERS}
    for shape in order:
        for s in SERVERS:
            hit = next((r for r in rows if r.get("server") == s and r.get("shape") == shape), None)
            series[s].append(((hit or {}).get("rss_kb_median") or 0) / 1024)
    grouped(
        "RSS after fill  ·  32-byte values  ·  fresh process  ·  child's VmRSS",
        "RSS MiB",
        labels,
        series,
        "memory-shapes.png",
        rotation=12,
    )
    series_b = {s: [] for s in SERVERS}
    for shape in order:
        for s in SERVERS:
            hit = next((r for r in rows if r.get("server") == s and r.get("shape") == shape), None)
            series_b[s].append((hit or {}).get("bytes_per_key") or 0)
    grouped(
        "Bytes per key (RSS / key count) after fill",
        "bytes / key",
        labels,
        series_b,
        "memory-bytes-per-key.png",
        rotation=12,
    )
    series_get = {s: [] for s in SERVERS}
    series_set = {s: [] for s in SERVERS}
    for shape in order:
        for s in SERVERS:
            hit = next((r for r in rows if r.get("server") == s and r.get("shape") == shape), None)
            series_get[s].append((hit or {}).get("get_ops_median") or 0)
            series_set[s].append((hit or {}).get("set_ops_median") or 0)
    grouped(
        "HGET / GET after fill, 48 connections, pipeline 1",
        "ops / s",
        labels,
        series_get,
        "memory-get-throughput.png",
        rotation=12,
    )
    grouped(
        "HSET / SET overwrite after fill, 48 connections, pipeline 1",
        "ops / s",
        labels,
        series_set,
        "memory-set-throughput.png",
        rotation=12,
    )


def v1v2_charts(data: dict) -> None:
    if not V1_RAW.exists():
        return
    v1 = json.loads(V1_RAW.read_text())
    labels = HEADLINE_LABELS
    v1_ops = []
    v2_ops = []
    redis_ops = []
    for w in HEADLINE:
        a = one(v1, server="blood", workload=w, pipeline=1)
        b = one(data, server="blood", workload=w, pipeline=1)
        r = one(data, server="redis", workload=w, pipeline=1)
        v1_ops.append((a or {}).get("ops_median") or 0)
        v2_ops.append((b or {}).get("ops_median") or 0)
        redis_ops.append((r or {}).get("ops_median") or 0)
    fig, ax = plt.subplots(figsize=(11.4, 5.6))
    x = np.arange(len(labels))
    width = 0.24
    ax.bar(x - width, v1_ops, width, label="blood v1 (0.0.26)", color="#8a5a5e")
    ax.bar(x, v2_ops, width, label="blood v2 (0.0.30)", color=COLORS["blood"])
    ax.bar(x + width, redis_ops, width, label="redis 8.12.2", color=COLORS["redis"])
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=15, ha="right")
    ax.set_ylabel("ops / s (median)")
    ax.set_title("v1 vs v2 vs Redis  ·  1 core, 48 connections, pipeline 1")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.35)
    ax.legend(frameon=False)
    save(fig, "v1v2-throughput.png")

    v1_ops16 = []
    v2_ops16 = []
    redis_ops16 = []
    for w in HEADLINE:
        a = one(v1, server="blood", workload=w, pipeline=16)
        b = one(data, server="blood", workload=w, pipeline=16)
        r = one(data, server="redis", workload=w, pipeline=16)
        v1_ops16.append((a or {}).get("ops_median") or 0)
        v2_ops16.append((b or {}).get("ops_median") or 0)
        redis_ops16.append((r or {}).get("ops_median") or 0)
    fig, ax = plt.subplots(figsize=(11.4, 5.6))
    x = np.arange(len(labels))
    ax.bar(x - width, v1_ops16, width, label="blood v1 (0.0.26)", color="#8a5a5e")
    ax.bar(x, v2_ops16, width, label="blood v2 (0.0.30)", color=COLORS["blood"])
    ax.bar(x + width, redis_ops16, width, label="redis 8.12.2", color=COLORS["redis"])
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=15, ha="right")
    ax.set_ylabel("ops / s (median)")
    ax.set_title("v1 vs v2 vs Redis  ·  pipeline 16")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.35)
    ax.legend(frameon=False)
    save(fig, "v1v2-throughput-p16.png")

    # Memory: HSET headline RSS and 1M-key GET RSS from v1 cells vs v2.
    fig, ax = plt.subplots(figsize=(9.6, 5.2))
    mem_labels = ["HSET 100k×1 field", "GET 1M strings"]
    v1_m, v2_m, r_m = [], [], []
    v1_hset = one(v1, server="blood", workload="hset", pipeline=1)
    v2_hset = one(data, server="blood", workload="hset", pipeline=1)
    r_hset = one(data, server="redis", workload="hset", pipeline=1)
    v1_1m = one(v1, server="blood", workload="get_1m")
    v2_1m = one(data, server="blood", workload="get_1m")
    r_1m = one(data, server="redis", workload="get_1m")
    v1_m = [((v1_hset or {}).get("rss_kb_median") or 0) / 1024, ((v1_1m or {}).get("rss_kb_median") or 0) / 1024]
    v2_m = [((v2_hset or {}).get("rss_kb_median") or 0) / 1024, ((v2_1m or {}).get("rss_kb_median") or 0) / 1024]
    r_m = [((r_hset or {}).get("rss_kb_median") or 0) / 1024, ((r_1m or {}).get("rss_kb_median") or 0) / 1024]
    x = np.arange(len(mem_labels))
    ax.bar(x - width, v1_m, width, label="blood v1", color="#8a5a5e")
    ax.bar(x, v2_m, width, label="blood v2", color=COLORS["blood"])
    ax.bar(x + width, r_m, width, label="redis", color=COLORS["redis"])
    ax.set_xticks(x)
    ax.set_xticklabels(mem_labels)
    ax.set_ylabel("RSS MiB")
    ax.set_title("v1 vs v2 RSS  ·  headline HSET and 1M string keys")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.35)
    ax.legend(frameon=False)
    save(fig, "v1v2-memory.png")


def main() -> None:
    style()
    data = load()
    headline_throughput(data)
    headline_latency(data)
    concurrency_chart(data)
    pipeline_chart(data)
    valuesize_chart(data)
    large_keyspace(data)
    resource_charts(data)
    memory_per_key_chart(data)
    memory_shapes_chart(data)
    v1v2_charts(data)
    soak_chart(data)
    binary_size_chart(data)
    ratio_chart(data)
    summary_card(data)
    print(f"wrote charts to {CHARTS}")


if __name__ == "__main__":
    main()
