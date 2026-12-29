#!/usr/bin/env python3
"""Root overview chart for blood-raytracer. Peer wall-time, not mixed with CLI geomeans.

Speedup is peer_median / blood_median render time; >1 means Blood finished sooner.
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
DATA = json.loads((ROOT / "blood-raytracer" / "bench" / "results.json").read_text())
OUT = ROOT / "charts" / "raytracer.png"

BG = "#0f1419"
PANEL = "#161d27"
FG = "#e7ecf3"
MUTED = "#9aa7b8"
GRID = "#2a3544"
PARITY = "#c0caf5"
COLORS = {"cpp": "#7aa2f7", "rust": "#9ece6a", "go": "#e0af68"}
PEERS = ["cpp", "rust", "go"]
SCENES = [
    ("three-spheres.brt", "three-spheres"),
    ("cornell.brt", "cornell"),
    ("scatter.brt", "scatter"),
    ("studio.brt", "studio"),
]


def geomean(xs: list[float]) -> float:
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def cell(scene: str, lang: str) -> dict:
    for j in DATA["jobs"]:
        if j.get("group") == "scene" and j["scene"] == scene and j["lang"] == lang:
            return j
    raise SystemExit(f"missing {lang} {scene}")


def main() -> None:
    ratios = {peer: [] for peer in PEERS}
    labels = []
    for scene, label in SCENES:
        labels.append(label)
        b = cell(scene, "blood")["median_render_s"]
        for peer in PEERS:
            ratios[peer].append(cell(scene, peer)["median_render_s"] / b)

    print("blood-raytracer speedup (peer / Blood, 1 thread, >1 = Blood faster)")
    for i, label in enumerate(labels):
        parts = "  ".join(f"{p}={ratios[p][i]:.4f}" for p in PEERS)
        print(f"  {label:16} {parts}")
    for p in PEERS:
        print(f"  geomean vs {p:4} {geomean(ratios[p]):.4f}")

    plt.rcParams.update(
        {
            "figure.facecolor": BG,
            "axes.facecolor": PANEL,
            "savefig.facecolor": BG,
            "text.color": FG,
            "axes.labelcolor": FG,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "axes.edgecolor": GRID,
            "font.size": 11,
        }
    )
    fig, ax = plt.subplots(figsize=(11.2, 5.6))
    x = np.arange(len(labels))
    width = 0.24
    for i, peer in enumerate(PEERS):
        ax.bar(x + (i - 1) * width, ratios[peer], width, label=peer, color=COLORS[peer])
    ax.axhline(1.0, color=PARITY, linestyle="--", linewidth=1)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("peer / Blood  render time")
    ax.set_title("blood-raytracer  ·  same algorithm, 1 thread  ·  >1 Blood faster")
    ax.legend(frameon=False, ncol=3)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=140, bbox_inches="tight", pad_inches=0.28)
    plt.close(fig)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
