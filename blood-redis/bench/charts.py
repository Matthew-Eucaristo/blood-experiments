#!/usr/bin/env python3
"""Render dark-theme blood-redis charts from bench/results.json."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "bench" / "results.json"
CHARTS = ROOT / "bench" / "charts"

COLORS = {
    "blood": "#f07178",
    "redis": "#7fd962",
    "valkey": "#59c2ff",
}
SERVERS = ["blood", "redis", "valkey"]
HEADLINE = ["ping", "set", "get", "incr", "lpush", "sadd", "hset", "mixed"]
HEADLINE_LABELS = ["PING", "SET", "GET", "INCR", "LPUSH", "SADD", "HSET", "mixed 1:10"]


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


def grouped(title, ylabel, labels, series, fname, rotation=15):
    fig, ax = plt.subplots(figsize=(11.4, 5.6))
    x = np.arange(len(labels))
    width = 0.24
    for i, server in enumerate(SERVERS):
        ax.bar(x + (i - 1) * width, series[server], width, label=server, color=COLORS[server])
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=rotation, ha="right")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.35)
    ax.legend(frameon=False, ncol=3)
    save(fig, fname)


def headline_throughput(data: dict) -> None:
    series = {s: [] for s in SERVERS}
    for w in HEADLINE:
        for s in SERVERS:
            hit = one(data, server=s, workload=w, pipeline=1)
            series[s].append((hit or {}).get("ops_median", 0))
    grouped(
        "Throughput, 1 server core, 48 connections, pipeline 1, 100k keys, 32-byte values",
        "ops / s (median of 3)",
        HEADLINE_LABELS,
        series,
        "throughput-headline.png",
    )


def headline_latency(data: dict) -> None:
    fig, axes = plt.subplots(2, 4, figsize=(13.2, 6.8), sharey=False)
    for ax, w, lab in zip(axes.ravel(), HEADLINE, HEADLINE_LABELS):
        labels = ["p50", "p99", "p99.9"]
        x = np.arange(3)
        width = 0.24
        for i, s in enumerate(SERVERS):
            hit = one(data, server=s, workload=w, pipeline=1)
            vals = [0, 0, 0]
            if hit:
                vals = [hit["p50_ms_median"], hit["p99_ms_median"], hit["p999_ms_median"]]
            ax.bar(x + (i - 1) * width, vals, width, color=COLORS[s], label=s)
        ax.set_title(lab)
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=0.35)
    axes[0, 0].legend(frameon=False, fontsize=8)
    fig.suptitle("Latency at headline settings, milliseconds", color="#e6e6e6")
    save(fig, "latency-headline.png")


def concurrency_chart(data: dict) -> None:
    fig, ax = plt.subplots(figsize=(10.4, 5.4))
    for s in SERVERS:
        rows = sorted(cells(data, server=s, workload="get_scale"), key=lambda r: r["concurrency"])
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
        rows = sorted(cells(data, server=s, workload="get_pipe"), key=lambda r: r["pipeline"])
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
        rows = sorted(cells(data, server=s, workload="set_size"), key=lambda r: r["value_bytes"])
        ax.plot([r["value_bytes"] for r in rows], [r["ops_median"] for r in rows], marker="o", color=COLORS[s], label=s)
    ax.set_xscale("log", base=2)
    ax.set_xlabel("SET value size (bytes)")
    ax.set_ylabel("ops / s")
    ax.set_title("SET value-size sweep, 1 server core, 48 connections, pipeline 1")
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
    series_cpu = {s: [] for s in SERVERS}
    series_rss = {s: [] for s in SERVERS}
    series_load = {s: [] for s in SERVERS}
    for w in HEADLINE:
        for s in SERVERS:
            hit = one(data, server=s, workload=w, pipeline=1)
            series_cpu[s].append((hit or {}).get("cpu_median", 0))
            series_rss[s].append((hit or {}).get("rss_kb_median", 0) / 1024)
            series_load[s].append((hit or {}).get("load_cpu_median", 0))
    grouped("Server CPU at headline settings (100 = one core)", "CPU %", HEADLINE_LABELS, series_cpu, "cpu-headline.png")
    grouped("Server RSS at headline settings", "RSS MiB", HEADLINE_LABELS, series_rss, "memory-headline.png")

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
    """Absolute RSS after filling 1M keys. FLUSHALL does not return the heap
    to the OS on Redis/Valkey, so RSS-delta / N is not a comparable per-key cost."""
    rows = data.get("memory_per_key") or []
    fig, ax = plt.subplots(figsize=(8.4, 5.0))
    names = [r["server"] for r in rows]
    vals = [r["rss_after_kb"] / 1024 for r in rows]
    ax.bar(names, vals, color=[COLORS.get(n, "#aaa") for n in names])
    ax.set_ylabel("RSS MiB")
    ax.set_title("RSS after filling 1M 32-byte string keys")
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
    ax.set_title("Soak RSS, mixed SET:GET 1:1, 48 connections, 60 s")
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


def fmt_ops(n: float) -> str:
    if n >= 1000:
        return f"{n:,.0f}"
    return f"{n:.1f}"


def summary_card(data: dict) -> None:
    from matplotlib.patches import Patch

    fig = plt.figure(figsize=(16, 9), dpi=100)
    fig.patch.set_facecolor("#111418")
    fig.text(0.04, 0.945, "blood-redis", fontsize=32, color="#f07178", weight="bold")
    fig.text(
        0.04,
        0.900,
        "Experimental RESP2 server in Blood 0.0.26  ·  127.0.0.1  ·  1 server core  ·  48 connections  ·  pipeline 1  ·  100k keys",
        fontsize=11,
        color="#c8cdd6",
    )
    handles = [Patch(facecolor=COLORS[s], label=s) for s in SERVERS]
    fig.legend(
        handles=handles, loc="upper right", bbox_to_anchor=(0.975, 0.975), ncol=3,
        frameon=False, fontsize=11, labelcolor="#e6e6e6", handlelength=1.1, columnspacing=1.3, borderaxespad=0,
    )

    ax = fig.add_axes([0.055, 0.36, 0.55, 0.48])
    ax.set_facecolor("#171b21")
    series = {s: [] for s in SERVERS}
    for w in HEADLINE:
        for s in SERVERS:
            hit = one(data, server=s, workload=w, pipeline=1)
            series[s].append((hit or {}).get("ops_median", 0))
    x = np.arange(len(HEADLINE_LABELS))
    width = 0.24
    for i, s in enumerate(SERVERS):
        ax.bar(x + (i - 1) * width, series[s], width, color=COLORS[s])
    ax.set_xticks(x)
    ax.set_xticklabels(HEADLINE_LABELS)
    ax.set_ylabel("ops / s (median)")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.35)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax2 = fig.add_axes([0.68, 0.36, 0.28, 0.48])
    ax2.set_facecolor("#171b21")
    for s in SERVERS:
        rows = sorted(cells(data, server=s, workload="get_scale"), key=lambda r: r["concurrency"])
        ax2.plot([r["concurrency"] for r in rows], [r["ops_median"] for r in rows], marker="o", color=COLORS[s])
    ax2.set_xscale("log", base=2)
    ax2.set_title("GET vs connections")
    ax2.set_xlabel("connections")
    ax2.set_ylabel("ops / s")
    ax2.set_ylim(bottom=0)
    ax2.grid(alpha=0.35)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    get_b = one(data, server="blood", workload="get", pipeline=1) or {}
    get_r = one(data, server="redis", workload="get", pipeline=1) or {}
    get_v = one(data, server="valkey", workload="get", pipeline=1) or {}
    set_b = one(data, server="blood", workload="set", pipeline=1) or {}
    set_r = one(data, server="redis", workload="set", pipeline=1) or {}
    mixed_b = one(data, server="blood", workload="mixed", pipeline=1) or {}
    mixed_r = one(data, server="redis", workload="mixed", pipeline=1) or {}

    def ratio(a, b):
        return (a / b) if b else 0

    col1 = (
        "Headline GET (representative)\n"
        f"blood {fmt_ops(get_b.get('ops_median', 0))} ops/s\n"
        f"redis {fmt_ops(get_r.get('ops_median', 0))}  ({ratio(get_b.get('ops_median', 0), get_r.get('ops_median', 1)):.2f}×)\n"
        f"valkey {fmt_ops(get_v.get('ops_median', 0))}  ({ratio(get_b.get('ops_median', 0), get_v.get('ops_median', 1)):.2f}×)\n"
        f"p99 blood {get_b.get('p99_ms_median', 0):.2f} ms  redis {get_r.get('p99_ms_median', 0):.2f} ms"
    )
    col2 = (
        "SET and mixed 1:10\n"
        f"SET blood/redis {ratio(set_b.get('ops_median', 0), set_r.get('ops_median', 1)):.2f}×\n"
        f"mixed blood/redis {ratio(mixed_b.get('ops_median', 0), mixed_r.get('ops_median', 1)):.2f}×\n"
        "100k random keys, 32-byte values\n"
        "Not the same-key or deep-pipeline case"
    )
    col3 = (
        "Read this first\n"
        "Single-threaded, localhost, persistence off\n"
        "Redis 8.12.2  ·  Valkey 9.2.2\n"
        "1M-key GET is 0.83× Redis, not this chart\n"
        "Experimental  ·  127.0.0.1  ·  subset of Redis"
    )
    fig.text(0.04, 0.285, "Wins, losses, caveats  ·  single-core, 48 connections, pipeline 1", fontsize=13, color="#e6e6e6", weight="semibold")
    fig.text(0.04, 0.055, col1, fontsize=11.5, color="#e6e6e6", va="bottom", linespacing=1.45)
    fig.text(0.36, 0.055, col2, fontsize=11.5, color="#e6e6e6", va="bottom", linespacing=1.45)
    fig.text(0.68, 0.055, col3, fontsize=11.5, color="#c8cdd6", va="bottom", linespacing=1.45)

    CHARTS.mkdir(parents=True, exist_ok=True)
    fig.savefig(CHARTS / "summary-card.png", dpi=100, facecolor=fig.get_facecolor())
    plt.close(fig)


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
    soak_chart(data)
    binary_size_chart(data)
    summary_card(data)
    print(f"wrote charts to {CHARTS}")


if __name__ == "__main__":
    main()
