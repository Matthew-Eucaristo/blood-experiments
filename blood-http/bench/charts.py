#!/usr/bin/env python3
"""Render dark-theme benchmark charts from bench/raw."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "bench" / "raw"
CHARTS = ROOT / "bench" / "charts"

COLORS = {
    "blood": "#f07178",
    "nginx": "#7fd962",
    "go": "#59c2ff",
    "node": "#ffd580",
    "rust": "#d4bfff",
}
SERVERS = ["blood", "nginx", "go", "node", "rust"]
WORKLOADS = ["plaintext", "json", "echo", "static_small", "static_large", "cpu"]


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


def load() -> tuple[list[dict], dict, list[dict]]:
    oha = json.loads((RAW / "results.json").read_text())
    wrk = json.loads((RAW / "wrk-2core.json").read_text()) if (RAW / "wrk-2core.json").exists() else []
    # Single-core capacity used oha, which had spare load-generator CPU.
    # Two-core capacity uses wrk: oha topped out near 230k req/s on two load cores.
    results = [r for r in oha if r.get("config") == "1core"] + wrk
    startup = json.loads((RAW / "startup.json").read_text())
    soak = json.loads((RAW / "soak.json").read_text()) if (RAW / "soak.json").exists() else []
    return results, startup, soak


def cells(results, **kwargs):
    out = []
    for r in results:
        if all(r.get(k) == v for k, v in kwargs.items()):
            out.append(r)
    return out


def save(fig, name: str) -> None:
    CHARTS.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(CHARTS / name, dpi=140)
    plt.close(fig)


def grouped_bars(title: str, ylabel: str, labels: list[str], series: dict[str, list[float]], fname: str, ylim0: bool = True) -> None:
    fig, ax = plt.subplots(figsize=(11.2, 5.6))
    x = np.arange(len(labels))
    width = 0.15
    for i, server in enumerate(SERVERS):
        ax.bar(x + (i - 2) * width, series[server], width, label=server, color=COLORS[server])
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=15, ha="right")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    if ylim0:
        ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.35)
    ax.legend(frameon=False, ncol=5)
    save(fig, fname)


def throughput_charts(results: list[dict]) -> None:
    for cfg in ("1core", "2core"):
        series = {s: [] for s in SERVERS}
        for w in WORKLOADS:
            for s in SERVERS:
                hit = cells(results, server=s, config=cfg, workload=w, concurrency=64, keepalive=True)
                series[s].append(hit[0]["rps_median"] if hit else 0)
        grouped_bars(
            f"Throughput at 64 connections ({cfg}, {'oha' if cfg == '1core' else 'wrk'})",
            "requests / s (median)",
            WORKLOADS,
            series,
            f"throughput-{cfg}-c64.png",
        )


def latency_charts(results: list[dict]) -> None:
    for cfg in ("1core", "2core"):
        fig, axes = plt.subplots(2, 3, figsize=(12.4, 7.2), sharey=False)
        for ax, w in zip(axes.ravel(), WORKLOADS):
            labels = ["p50", "p90", "p99", "p99.9"] if cfg == "1core" else ["p50", "p90", "p99"]
            x = np.arange(len(labels))
            width = 0.15
            for i, s in enumerate(SERVERS):
                hit = cells(results, server=s, config=cfg, workload=w, concurrency=64, keepalive=True)
                vals = [0] * len(labels)
                if hit:
                    vals = [hit[0]["p50_ms_median"], hit[0]["p90_ms_median"], hit[0]["p99_ms_median"]]
                    if cfg == "1core":
                        vals.append(hit[0]["p999_ms_median"])
                ax.bar(x + (i - 2) * width, vals, width, color=COLORS[s], label=s)
            ax.set_title(w)
            ax.set_xticks(x)
            ax.set_xticklabels(labels)
            ax.set_ylim(bottom=0)
            ax.grid(axis="y", alpha=0.35)
        axes[0, 0].legend(frameon=False, fontsize=8)
        gen = "oha" if cfg == "1core" else "wrk"
        fig.suptitle(f"Latency percentiles at 64 connections ({cfg}, {gen}), milliseconds", color="#e6e6e6")
        save(fig, f"latency-{cfg}-c64.png")

        fig, ax = plt.subplots(figsize=(8.6, 4.8))
        labels = ["p50", "p90", "p99"] if cfg == "2core" else ["p50", "p90", "p99", "p99.9"]
        x = np.arange(len(labels))
        width = 0.18
        shown = [s for s in SERVERS if s != "nginx"]
        for i, s in enumerate(shown):
            hit = cells(results, server=s, config=cfg, workload="cpu", concurrency=64, keepalive=True)
            vals = [0] * len(labels)
            if hit:
                vals = [hit[0]["p50_ms_median"], hit[0]["p90_ms_median"], hit[0]["p99_ms_median"]]
                if cfg == "1core":
                    vals.append(hit[0]["p999_ms_median"])
            ax.bar(x + (i - 1.5) * width, vals, width, color=COLORS[s], label=s)
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_ylabel("milliseconds")
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=0.35)
        ax.legend(frameon=False, ncol=4)
        ax.set_title(f"CPU-handler latency without nginx njs ({cfg}, {gen})")
        save(fig, f"latency-cpu-without-nginx-{cfg}.png")


def scaling_charts(results: list[dict]) -> None:
    for cfg in ("1core", "2core"):
        fig, axes = plt.subplots(2, 3, figsize=(12.4, 7.2))
        for ax, w in zip(axes.ravel(), WORKLOADS):
            for s in SERVERS:
                xs, ys = [], []
                for c in (1, 16, 64, 256, 1024):
                    hit = cells(results, server=s, config=cfg, workload=w, concurrency=c, keepalive=True)
                    if hit:
                        xs.append(c)
                        ys.append(hit[0]["rps_median"])
                ax.plot(xs, ys, marker="o", color=COLORS[s], label=s)
            ax.set_xscale("log", base=2)
            ax.set_title(w)
            ax.set_xlabel("connections")
            ax.set_ylabel("req/s")
            ax.set_ylim(bottom=0)
            ax.grid(alpha=0.35)
        axes[0, 0].legend(frameon=False, fontsize=8)
        fig.suptitle(f"Concurrency scaling ({cfg}, {'oha' if cfg == '1core' else 'wrk'})", color="#e6e6e6")
        save(fig, f"scaling-{cfg}.png")


def resource_charts(results: list[dict], startup: dict) -> None:
    for metric, ylabel, fname in (
        ("cpu_median", "server CPU % (median)", "cpu-c64.png"),
        ("rss_median_kb", "peak RSS KiB (median)", "memory-c64.png"),
    ):
        fig, axes = plt.subplots(1, 2, figsize=(12.0, 5.2), sharey=False)
        for ax, cfg in zip(axes, ("1core", "2core")):
            series = {s: [] for s in SERVERS}
            for w in WORKLOADS:
                for s in SERVERS:
                    hit = cells(results, server=s, config=cfg, workload=w, concurrency=64, keepalive=True)
                    series[s].append(hit[0][metric] if hit else 0)
            x = np.arange(len(WORKLOADS))
            width = 0.15
            for i, s in enumerate(SERVERS):
                ax.bar(x + (i - 2) * width, series[s], width, label=s, color=COLORS[s])
            ax.set_xticks(x)
            ax.set_xticklabels(WORKLOADS, rotation=20, ha="right")
            ax.set_title(cfg)
            ax.set_ylim(bottom=0)
            ax.grid(axis="y", alpha=0.35)
        axes[0].set_ylabel(ylabel)
        axes[0].legend(frameon=False, ncol=5, loc="upper center", bbox_to_anchor=(1.05, 1.18))
        fig.suptitle(ylabel + " at 64 connections", color="#e6e6e6", y=1.02)
        save(fig, fname)
        if metric == "rss_median_kb":
            fig, axes = plt.subplots(1, 2, figsize=(12.0, 5.2), sharey=False)
            shown = [s for s in SERVERS if s != "node"]
            for ax, cfg in zip(axes, ("1core", "2core")):
                series = {s: [] for s in shown}
                for w in WORKLOADS:
                    for s in shown:
                        hit = cells(results, server=s, config=cfg, workload=w, concurrency=64, keepalive=True)
                        series[s].append(hit[0][metric] if hit else 0)
                x = np.arange(len(WORKLOADS))
                width = 0.18
                for i, s in enumerate(shown):
                    ax.bar(x + (i - 1.5) * width, series[s], width, label=s, color=COLORS[s])
                ax.set_xticks(x)
                ax.set_xticklabels(WORKLOADS, rotation=20, ha="right")
                ax.set_title(cfg)
                ax.set_ylim(bottom=0)
                ax.grid(axis="y", alpha=0.35)
            axes[0].set_ylabel(ylabel)
            axes[0].legend(frameon=False, ncol=4, loc="upper center", bbox_to_anchor=(1.05, 1.16))
            fig.suptitle("RSS without Node, so the smaller servers stay readable", color="#e6e6e6")
            save(fig, "memory-c64-without-node.png")

    # Startup times in startup.json are dominated by wait_port's 20 ms poll
    # interval and are not charted. Binary sizes from that file are still valid.
    names = SERVERS
    fig, ax = plt.subplots(figsize=(8.4, 4.8))
    vals = [startup[s]["binary_bytes"] / (1024 * 1024) for s in names]
    ax.bar(names, vals, color=[COLORS[s] for s in names])
    ax.set_ylabel("MiB")
    ax.set_title("Binary or runtime size")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.35)
    save(fig, "binary-size.png")

    fig, ax = plt.subplots(figsize=(8.4, 4.8))
    shown = [s for s in names if s != "node"]
    vals = [startup[s]["binary_bytes"] / (1024 * 1024) for s in shown]
    ax.bar(shown, vals, color=[COLORS[s] for s in shown])
    ax.set_ylabel("MiB")
    ax.set_title("Binary size without the Node runtime")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.35)
    save(fig, "binary-size-without-node.png")


def soak_charts(soak: list[dict]) -> None:
    if not soak:
        return
    def draw(servers: list[str], fname: str, title: str) -> None:
        fig, axes = plt.subplots(1, 2, figsize=(12.0, 5.0), sharey=False)
        for ax, cfg in zip(axes, ("1core", "2core")):
            for s in servers:
                hit = [x for x in soak if x["server"] == s and x["config"] == cfg]
                if not hit:
                    continue
                samples = hit[0]["samples"]
                if not samples:
                    continue
                t0 = samples[0]["t"]
                ax.plot([p["t"] - t0 for p in samples], [p["rss_kb"] / 1024 for p in samples], color=COLORS[s], label=s)
            ax.set_title(cfg)
            ax.set_xlabel("seconds")
            ax.set_ylabel("RSS MiB")
            ax.set_ylim(bottom=0)
            ax.grid(alpha=0.35)
        axes[0].legend(frameon=False)
        fig.suptitle(title, color="#e6e6e6")
        save(fig, fname)

    draw(SERVERS, "soak-rss.png", "Soak RSS over time, plaintext, 64 connections")
    draw([s for s in SERVERS if s != "node"], "soak-rss-without-node.png", "Soak RSS without Node, so the smaller servers stay readable")


def load_cpu_chart(results: list[dict]) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 5.0), sharey=False)
    for ax, cfg in zip(axes, ("1core", "2core")):
        vals = []
        for s in SERVERS:
            hit = cells(results, server=s, config=cfg, workload="plaintext", concurrency=64, keepalive=True)
            vals.append(hit[0].get("load_cpu_median", 0) if hit else 0)
        ax.bar(SERVERS, vals, color=[COLORS[s] for s in SERVERS])
        ax.set_title(cfg)
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=0.35)
        budget = 300 if cfg == "1core" else 200
        ax.axhline(budget, color="#9aa3b2", linestyle="--", linewidth=1)
        ax.set_ylim(0, budget * 1.18)
        ax.text(0.98, budget + budget * 0.04, f"budget {budget:.0f}%", color="#9aa3b2", fontsize=8, ha="right", va="bottom")
    axes[0].set_ylabel("load generator CPU % (100 = one core)")
    fig.suptitle("Load-generator CPU during plaintext, 64 connections (1core oha, 2core wrk)", color="#e6e6e6")
    save(fig, "load-cpu.png")


def churn_chart(results: list[dict]) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 5.0), sharey=False)
    for ax, cfg in zip(axes, ("1core", "2core")):
        keep = []
        churn = []
        for s in SERVERS:
            a = cells(results, server=s, config=cfg, workload="plaintext", concurrency=64, keepalive=True)
            b = cells(results, server=s, config=cfg, workload="plaintext", concurrency=64, keepalive=False)
            keep.append(a[0]["rps_median"] if a else 0)
            churn.append(b[0]["rps_median"] if b else 0)
        x = np.arange(len(SERVERS))
        ax.bar(x - 0.18, keep, 0.36, label="keep-alive", color="#59c2ff")
        ax.bar(x + 0.18, churn, 0.36, label="connection churn", color="#f07178")
        ax.set_xticks(x)
        ax.set_xticklabels(SERVERS)
        ax.set_title(cfg)
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=0.35)
    axes[0].set_ylabel("requests / s")
    axes[0].legend(frameon=False)
    fig.suptitle("Plaintext keep-alive vs connection churn, 64 connections", color="#e6e6e6")
    save(fig, "churn.png")


def correctness_chart() -> None:
    fig, ax = plt.subplots(figsize=(8.8, 4.6))
    labels = ["plaintext", "json", "echo", "cpu", "small", "large"]
    report = json.loads((RAW / "correctness.json").read_text())
    data = np.zeros((5, 6))
    for row in report:
        i = SERVERS.index(row["server"])
        j = labels.index(row["case"])
        data[i, j] = 1 if row["ok"] else 0
    ax.imshow(data, cmap="RdYlGn", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(6))
    ax.set_xticklabels(labels)
    ax.set_yticks(range(5))
    ax.set_yticklabels(SERVERS)
    for i in range(5):
        for j in range(6):
            ax.text(j, i, "match" if data[i, j] == 1 else "DIFF", ha="center", va="center", color="#102010", fontsize=9)
    ax.set_title("Response-body equivalence before benchmarking")
    save(fig, "correctness.png")


def summary_card(results: list[dict], _startup: dict) -> None:
    # Exact 1600x900; do not use bbox_inches="tight" (it would change the pixel size).
    from matplotlib.patches import Patch

    fig = plt.figure(figsize=(16, 9), dpi=100)
    fig.patch.set_facecolor("#111418")
    fig.text(0.04, 0.945, "blood-http", fontsize=32, color="#f07178", weight="bold")
    fig.text(
        0.04,
        0.900,
        "Experimental HTTP/1.1 server in Blood 0.0.26  ·  localhost  ·  1 server core  ·  64 keep-alive connections  ·  oha",
        fontsize=12,
        color="#c8cdd6",
    )

    handles = [Patch(facecolor=COLORS[s], label=s) for s in SERVERS]
    fig.legend(
        handles=handles,
        loc="upper right",
        bbox_to_anchor=(0.975, 0.975),
        ncol=5,
        frameon=False,
        fontsize=11,
        labelcolor="#e6e6e6",
        handlelength=1.1,
        columnspacing=1.3,
        borderaxespad=0,
    )

    workload_labels = ["plaintext", "JSON*", "echo*", "1 KiB static", "64 KiB static", "CPU*"]
    ax = fig.add_axes([0.055, 0.36, 0.55, 0.48])
    ax.set_facecolor("#171b21")
    series = {s: [] for s in SERVERS}
    for w in WORKLOADS:
        for s in SERVERS:
            hit = cells(results, server=s, config="1core", workload=w, concurrency=64, keepalive=True)
            series[s].append(hit[0]["rps_median"] if hit else 0)
    x = np.arange(len(workload_labels))
    width = 0.15
    for i, s in enumerate(SERVERS):
        ax.bar(x + (i - 2) * width, series[s], width, color=COLORS[s])
    ax.set_xticks(x)
    ax.set_xticklabels(workload_labels)
    ax.set_ylabel("requests / s (median)")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.35)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax2 = fig.add_axes([0.68, 0.36, 0.28, 0.48])
    ax2.set_facecolor("#171b21")
    conns = (1, 16, 64, 256, 1024)
    for s in SERVERS:
        xs, ys = [], []
        for c in conns:
            hit = cells(results, server=s, config="1core", workload="plaintext", concurrency=c, keepalive=True)
            if hit:
                xs.append(c)
                ys.append(hit[0]["rps_median"])
        ax2.plot(xs, ys, marker="o", color=COLORS[s])
    ax2.set_xscale("log", base=2)
    ax2.set_xticks(list(conns))
    ax2.set_xticklabels([str(c) for c in conns])
    ax2.set_title("Plaintext vs connections")
    ax2.set_xlabel("connections")
    ax2.set_ylabel("requests / s")
    ax2.set_ylim(bottom=0)
    ax2.grid(alpha=0.35)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    fig.text(
        0.04,
        0.285,
        "Wins, losses, tests  ·  single-core, 64 connections",
        fontsize=13,
        color="#e6e6e6",
        weight="semibold",
    )
    col1 = (
        "Throughput (keep-alive)\n"
        "22 wins / 2 losses of 24 cells\n"
        "Won plaintext, JSON, echo, CPU\n"
        "    vs nginx, Go, Node, and Rust\n"
        "Lost 1 KiB and 64 KiB static vs nginx"
    )
    col2 = (
        "Other scores\n"
        "nginx churn: 65,338 vs 62,072 req/s\n"
        "nginx plaintext p99: 0.51 vs 0.76 ms\n"
        "Tests: 23 Blood unit, 9 socket\n"
        "Bodies: 6/6 matched each peer"
    )
    col3 = (
        "Read this first\n"
        "* JSON, echo, CPU vs nginx run in njs\n"
        "Native nginx: plaintext, static, churn\n"
        "blood-http omits Date and Server\n"
        "Not production-ready  ·  127.0.0.1"
    )
    fig.text(0.04, 0.055, col1, fontsize=11.5, color="#e6e6e6", va="bottom", linespacing=1.45)
    fig.text(0.36, 0.055, col2, fontsize=11.5, color="#e6e6e6", va="bottom", linespacing=1.45)
    fig.text(0.68, 0.055, col3, fontsize=11.5, color="#c8cdd6", va="bottom", linespacing=1.45)

    CHARTS.mkdir(parents=True, exist_ok=True)
    fig.savefig(CHARTS / "summary-card.png", dpi=100, facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> None:
    style()
    results, startup, soak = load()
    throughput_charts(results)
    latency_charts(results)
    scaling_charts(results)
    resource_charts(results, startup)
    soak_charts(soak)
    load_cpu_chart(results)
    churn_chart(results)
    correctness_chart()
    summary_card(results, startup)
    print(f"wrote charts to {CHARTS}")


if __name__ == "__main__":
    main()
