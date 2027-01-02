#!/usr/bin/env python3
"""Build the cross-project overview chart from committed bench/results.json files.

No benchmarks are rerun. Speedup is always baseline_median / blood_median;
a value above 1 means the Blood program finished sooner.

Like-with-like:
  blood-ffmpeg  geometric mean of timed ops that are not probe_* and not
                channel_mix_51_stereo (that mix is a different operation)
  blood-jq      geometric mean of the 12 queries in each of light/medium/heavy
  blood-grep    selective geometric means from results.json (dense and
                single-file -l early-exit cases are excluded there)
  blood-csv     geometric mean vs DuckDB CSV scan, queries listed in
                blood-csv/COMPARISON.md (1 thread). Light is startup-heavy.

CLI wall-time experiments only. blood-http uses a different metric
(throughput ratio blood/peer) and is plotted by scripts/http_overview_chart.py.
blood-redis uses ops/s (blood/peer) and is plotted by scripts/redis_overview_chart.py.
blood-raytracer is a same-algorithm language bake-off and is plotted by
scripts/raytracer_overview_chart.py.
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
OUT = ROOT / "charts" / "overview.png"

BG = "#0f1419"
PANEL = "#161d27"
FG = "#e7ecf3"
MUTED = "#9aa7b8"
GRID = "#2a3544"
PARITY = "#c0caf5"

FF_COLOR = "#3ddc97"
JQ_COLOR = "#58a6ff"
GREP_COLOR = "#f07178"
RG_COLOR = "#9ece6a"
CSV_COLOR = "#e0af68"


def geomean(values: list[float]) -> float:
    vals = [v for v in values if v > 0]
    return math.exp(sum(math.log(v) for v in vals) / len(vals))


def load_ffmpeg() -> dict[str, float]:
    data = json.loads((ROOT / "blood-ffmpeg" / "bench" / "results.json").read_text())
    timing = [r for r in data["timing"] if "blood_median_s" in r]
    out: dict[str, float] = {}
    for tier in ("light", "medium", "heavy"):
        rows = [
            r
            for r in timing
            if r["tier"] == tier
            and not r["name"].startswith("probe_")
            and r["name"] != "channel_mix_51_stereo"
        ]
        out[tier] = geomean([r["ffmpeg_median_s"] / r["blood_median_s"] for r in rows])
    st = data["startup"]["stats"]
    out["startup"] = st["ffmpeg_version"]["median_s"] / st["blood_version"]["median_s"]
    return out


def load_jq() -> dict[str, float]:
    data = json.loads((ROOT / "blood-jq" / "bench" / "results.json").read_text())
    out = {"startup": data["startup"]["speedup"]}
    for tier in ("light", "medium", "heavy"):
        out[tier] = geomean([r["speedup"] for r in data[tier]])
    return out


def load_grep() -> dict[str, dict[str, float]]:
    data = json.loads((ROOT / "blood-grep" / "bench" / "results.json").read_text())
    g = data["geomean_speedup"]
    out: dict[str, dict[str, float]] = {}
    for tier in ("startup", "light", "medium", "heavy", "directory", "repo"):
        sel = g[tier]["selective"]
        out[tier] = {"grep": sel["grep"], "rg": sel["rg"]}
    return out


def load_csv() -> dict[str, float]:
    data = json.loads((ROOT / "blood-csv" / "bench" / "results.json").read_text())
    g = data["geomean"]["thread_1"]
    st = data["startup"]
    out = {
        "light": g["light"]["duckdb"],
        "medium": g["medium"]["duckdb"],
        "heavy": g["heavy"]["duckdb"],
    }
    b = st["blood"]["median_s"]
    d = st["duckdb"]["median_s"]
    out["startup"] = d / b
    return out


def main() -> None:
    ff = load_ffmpeg()
    jq = load_jq()
    gr = load_grep()
    csv = load_csv()

    # Chart categories. blood-ffmpeg startup is a -version measurement, not a
    # no-probe job geomean, so it is listed in the README table and omitted here.
    categories = [
        ("startup", "Startup"),
        ("light", "Light"),
        ("medium", "Medium"),
        ("heavy", "Heavy"),
        ("directory", "Directory"),
        ("repo", "Linux subset"),
    ]

    series = [
        (
            "blood-ffmpeg vs FFmpeg 6.1.1 (no probe, excl. 5.1 mix)",
            FF_COLOR,
            {
                "light": ff["light"],
                "medium": ff["medium"],
                "heavy": ff["heavy"],
            },
        ),
        (
            "blood-jq vs jq 1.7 (12-query geomean)",
            JQ_COLOR,
            {
                "startup": jq["startup"],
                "light": jq["light"],
                "medium": jq["medium"],
                "heavy": jq["heavy"],
            },
        ),
        (
            "blood-grep vs GNU grep 3.11 (selective)",
            GREP_COLOR,
            {key: gr[key]["grep"] for key, _ in categories},
        ),
        (
            "blood-grep vs ripgrep 16.0.0 (selective)",
            RG_COLOR,
            {key: gr[key]["rg"] for key, _ in categories},
        ),
        (
            "blood-csv vs DuckDB 2.0.1 CSV scan (1 thread)",
            CSV_COLOR,
            {
                "startup": csv["startup"],
                "light": csv["light"],
                "medium": csv["medium"],
                "heavy": csv["heavy"],
            },
        ),
    ]

    print("headline speedups ( >1 = Blood faster )")
    print(f"  ffmpeg no-probe excl 5.1  light={ff['light']:.6f} medium={ff['medium']:.6f} heavy={ff['heavy']:.6f}")
    print(f"  ffmpeg -version  {ff['startup']:.6f}  (table only; not plotted)")
    print(f"  jq               startup={jq['startup']:.6f} light={jq['light']:.6f} medium={jq['medium']:.6f} heavy={jq['heavy']:.6f}")
    print(f"  csv vs DuckDB    startup={csv['startup']:.6f} light={csv['light']:.6f} medium={csv['medium']:.6f} heavy={csv['heavy']:.6f}")
    for tier, _ in categories:
        print(f"  grep selective {tier:10} vs grep={gr[tier]['grep']:.6f} vs rg={gr[tier]['rg']:.6f}")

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

    fig, ax = plt.subplots(figsize=(14.4, 8.4))
    x = np.arange(len(categories))
    n = len(series)
    width = 0.15
    offsets = (np.arange(n) - (n - 1) / 2) * width

    plotted_max = 1.0
    plotted_min = 1.0
    for i, (label, color, values) in enumerate(series):
        xs, ys = [], []
        for j, (key, _) in enumerate(categories):
            if key in values:
                xs.append(x[j] + offsets[i])
                ys.append(values[key])
        plotted_max = max(plotted_max, max(ys))
        plotted_min = min(plotted_min, min(ys))
        bars = ax.bar(xs, ys, width, color=color, label=label, zorder=3)
        for bar, val in zip(bars, ys):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                val,
                f"{val:.2f}×",
                ha="center",
                va="bottom",
                fontsize=8,
                color=FG,
                rotation=0,
            )

    ax.axhline(1.0, color=PARITY, linestyle="--", linewidth=1.2, zorder=2, label="parity (1.0×)")
    ax.set_yscale("log")
    ax.set_ylim(plotted_min / 1.6, plotted_max * 2.15)
    ax.set_xticks(x)
    ax.set_xticklabels([label for _, label in categories])
    ax.set_ylabel("Speedup (baseline median / Blood median)")
    ax.set_title("Headline geometric-mean speedup across Blood CLI experiments")
    ax.grid(axis="y", color=GRID, which="both", zorder=0)
    ax.set_axisbelow(True)
    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, -0.11),
        ncol=3,
        frameon=False,
        labelcolor=FG,
        fontsize=10,
    )
    fig.text(
        0.5,
        0.015,
        "Source: each project's bench/results.json · no reruns · log scale · >1 means Blood finished sooner.\n"
        "ffmpeg: geomean of codec/filter ops; probes and channel_mix_51_stereo excluded. "
        "jq: geomean of 12 queries. grep: selective geomeans (dense and single-file -l excluded). "
        "csv: geomean vs DuckDB CSV scan, 1 thread; light is startup-heavy. "
        "Tiers are analogous job sizes, not identical inputs. "
        "ffmpeg -version startup (72.45×) is in the README table, not this chart.",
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
