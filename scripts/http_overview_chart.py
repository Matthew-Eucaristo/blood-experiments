#!/usr/bin/env python3
"""Build the blood-http overview chart from committed bench/raw JSON.

No benchmarks are rerun. Throughput ratio is blood_rps / peer_rps;
a value above 1 means Blood served more requests per second.

Headlines are single-core, 64 keep-alive connections (oha). nginx JSON,
echo, and CPU run in njs, so those three vs-nginx bars are not native
nginx comparisons.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "blood-http" / "bench" / "raw"
OUT = ROOT / "charts" / "http-throughput.png"

BG = "#0f1419"
PANEL = "#161d27"
FG = "#e7ecf3"
MUTED = "#9aa7b8"
GRID = "#2a3544"
PARITY = "#c0caf5"

PEER_COLORS = {
    "nginx": "#7fd962",
    "go": "#59c2ff",
    "node": "#ffd580",
    "rust": "#d4bfff",
}
PEERS = ["nginx", "go", "node", "rust"]
ROWS = [
    ("plaintext", "plaintext", True),
    ("json", "JSON*", False),
    ("echo", "echo*", False),
    ("static_small", "1 KiB static", True),
    ("static_large", "64 KiB static", True),
    ("cpu", "CPU*", False),
    ("churn", "churn", True),
]


def cell(rows: list[dict], server: str, workload: str, keepalive: bool) -> dict | None:
    for r in rows:
        if (
            r.get("server") == server
            and r.get("config") == "1core"
            and r.get("workload") == workload
            and r.get("concurrency") == 64
            and r.get("keepalive") is keepalive
        ):
            return r
    return None


def load_ratios() -> dict[str, dict[str, float]]:
    oha = json.loads((RAW / "results.json").read_text())
    out: dict[str, dict[str, float]] = {}
    for key, _label, keepalive in [
        ("plaintext", "", True),
        ("json", "", True),
        ("echo", "", True),
        ("static_small", "", True),
        ("static_large", "", True),
        ("cpu", "", True),
        ("churn", "", False),
    ]:
        wl = "plaintext" if key == "churn" else key
        blood = cell(oha, "blood", wl, keepalive)
        if not blood:
            continue
        brps = blood["rps_median"]
        out[key] = {}
        for peer in PEERS:
            p = cell(oha, peer, wl, keepalive)
            out[key][peer] = brps / p["rps_median"] if p and p["rps_median"] else 0.0
    return out


def main() -> None:
    ratios = load_ratios()
    print("blood-http throughput ratio (blood / peer, 1-core, 64 conn, >1 = Blood faster)")
    for key, label, _native in ROWS:
        parts = "  ".join(f"{peer}={ratios[key][peer]:.4f}" for peer in PEERS)
        print(f"  {label:14} {parts}")

    plt.rcParams.update(
        {
            "figure.facecolor": BG,
            "axes.facecolor": PANEL,
            "savefig.facecolor": BG,
            "text.color": FG,
            "axes.labelcolor": FG,
            "axes.edgecolor": GRID,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "axes.titlecolor": FG,
            "font.size": 11,
            "font.family": "DejaVu Sans",
        }
    )

    fig, ax = plt.subplots(figsize=(14.4, 7.6))
    labels = [label for _key, label, _native in ROWS]
    x = np.arange(len(ROWS))
    n = len(PEERS)
    width = 0.18
    offsets = (np.arange(n) - (n - 1) / 2) * width

    plotted_max = 1.0
    plotted_min = 1.0
    for i, peer in enumerate(PEERS):
        ys = [ratios[key][peer] for key, _label, _native in ROWS]
        plotted_max = max(plotted_max, max(ys))
        plotted_min = min(plotted_min, min(ys))
        bars = ax.bar(x + offsets[i], ys, width, color=PEER_COLORS[peer], label=f"vs {peer}", zorder=3)
        for bar, val in zip(bars, ys):
            # Stagger labels on log scale so near-equal bars (Go vs Node) stay readable.
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                val * (1.22 if i % 2 else 1.05),
                f"{val:.2f}×",
                ha="center",
                va="bottom",
                fontsize=7.5,
                color=FG,
            )

    ax.axhline(1.0, color=PARITY, linestyle="--", linewidth=1.2, zorder=2, label="parity (1.0×)")
    ax.set_yscale("log")
    ax.set_ylim(plotted_min / 1.45, plotted_max * 2.4)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Throughput ratio (blood req/s / peer req/s)")
    ax.set_title("blood-http throughput ratio  ·  single core, 64 connections")
    ax.grid(axis="y", color=GRID, which="both", zorder=0)
    ax.set_axisbelow(True)
    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, -0.12),
        ncol=5,
        frameon=False,
        labelcolor=FG,
        fontsize=10,
    )
    fig.text(
        0.5,
        0.015,
        "Source: blood-http/bench/raw/results.json  ·  no reruns  ·  log scale  ·  >1 means Blood served more requests/s.\n"
        "* JSON, echo, and CPU versus nginx run in njs, not native nginx. "
        "Native nginx comparisons are plaintext, static, and churn. "
        "blood-http omits Date and Server headers; peers do not.",
        color=MUTED,
        fontsize=8,
        ha="center",
        va="bottom",
    )
    fig.tight_layout(rect=(0, 0.09, 1, 1))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=140, bbox_inches="tight", pad_inches=0.28, facecolor=BG)
    plt.close(fig)
    print("wrote", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
