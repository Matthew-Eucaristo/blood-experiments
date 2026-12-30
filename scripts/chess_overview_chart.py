#!/usr/bin/env python3
"""Root overview chart for blood-chess. Same-algorithm perft wall-time, not mixed with CLI geomeans.

Speedup is peer_median / blood_median perft time; >1 means Blood finished sooner.
No benchmarks are rerun.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "blood-chess" / "bench" / "results.json").read_text())
OUT = ROOT / "charts" / "chess.png"

BG = "#0f1419"
PANEL = "#161d27"
FG = "#e7ecf3"
MUTED = "#9aa7b8"
GRID = "#2a3544"
PARITY = "#c0caf5"
COLORS = {"cpp": "#7aa2f7", "rust": "#9ece6a"}
PEERS = ["cpp", "rust"]


def geomean(xs: list[float]) -> float:
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def jobs():
    return [j for j in DATA["jobs"] if j.get("group") == "perft"]


def cell(label: str, engine: str) -> dict:
    for j in jobs():
        if j.get("label") == label and j.get("engine") == engine:
            return j
    raise SystemExit(f"missing {engine} {label}")


def main() -> None:
    labels = []
    seen = []
    for j in jobs():
        if j["label"] not in seen and j["engine"] == "blood":
            seen.append(j["label"])
            labels.append(j["label"])
    ratios = {peer: [] for peer in PEERS}
    print("blood-chess perft speedup (peer / Blood, >1 = Blood faster)")
    for lab in labels:
        b = cell(lab, "blood")["wall_s"]["median"]
        for peer in PEERS:
            p = cell(lab, peer)["wall_s"]["median"]
            ratios[peer].append(p / b)
        print(
            f"  {lab}: vs C++ {ratios['cpp'][-1]:.3f}×  vs Rust {ratios['rust'][-1]:.3f}×"
        )
    print("geomean", {p: geomean(ratios[p]) for p in PEERS})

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
            "legend.facecolor": PANEL,
            "legend.edgecolor": GRID,
            "legend.labelcolor": FG,
            "axes.grid": True,
            "grid.color": GRID,
            "grid.linewidth": 0.6,
        }
    )
    fig, ax = plt.subplots(figsize=(10.8, 6.0))
    x = np.arange(len(labels))
    width = 0.35
    ax.bar(x - width / 2, ratios["cpp"], width, label="C++", color=COLORS["cpp"])
    ax.bar(x + width / 2, ratios["rust"], width, label="Rust", color=COLORS["rust"])
    ax.axhline(1.0, color=PARITY, linestyle="--", linewidth=1)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=15, ha="right")
    ax.set_ylabel("peer / Blood  perft wall time")
    ax.set_title("blood-chess same-algorithm perft  ·  >1 Blood faster", pad=36)
    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.02),
        ncol=2,
        frameon=True,
        facecolor=PANEL,
        edgecolor=GRID,
        framealpha=1.0,
        borderaxespad=0,
    )
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=140, bbox_inches="tight", pad_inches=0.28)
    plt.close(fig)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
