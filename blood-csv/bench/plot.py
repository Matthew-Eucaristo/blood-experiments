#!/usr/bin/env python3
"""Charts for blood-csv from bench/results.json. Legends sit below the axes."""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

BENCH = Path(__file__).resolve().parent
CHARTS = BENCH / "charts"
RESULTS = json.loads((BENCH / "results.json").read_text())

BG = "#0f1419"
PANEL = "#161d27"
FG = "#e7ecf3"
MUTED = "#9aa7b8"
GRID = "#2a3544"
PARITY = "#c0caf5"
COLORS = {
    "blood": "#f07178",
    "duckdb": "#7aa2f7",
    "polars": "#9ece6a",
    "miller": "#e0af68",
    "rust": "#bb9af7",
    "cpp": "#7dcfff",
}
LABEL = {
    "blood": "Blood",
    "duckdb": "DuckDB",
    "polars": "Polars",
    "miller": "Miller",
    "rust": "Rust kernel",
    "cpp": "C++ kernel",
}


def style() -> None:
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
            "axes.titlesize": 13,
            "legend.facecolor": PANEL,
            "legend.edgecolor": GRID,
            "legend.labelcolor": FG,
            "axes.grid": True,
            "grid.color": GRID,
            "grid.linewidth": 0.6,
            "font.family": "DejaVu Sans",
        }
    )


def save(fig, name: str) -> None:
    CHARTS.mkdir(parents=True, exist_ok=True)
    path = CHARTS / name
    fig.savefig(path, dpi=140, bbox_inches="tight", pad_inches=0.28)
    plt.close(fig)
    print("wrote", path)


def geomean(vals: list[float]) -> float:
    xs = [v for v in vals if v and v > 0]
    return math.exp(sum(math.log(v) for v in xs) / len(xs))


def legend_below(ax, ncol: int = 3) -> None:
    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, -0.16),
        ncol=ncol,
        frameon=False,
        fontsize=9,
    )


def bar_labels(ax, bars, vals, fmt="{:.2f}×", off_parity: bool = False) -> None:
    """Place labels above bars. off_parity=True keeps speedup labels off the 1.0 line."""
    for bar, val in zip(bars, vals):
        if not val:
            continue
        y = bar.get_height()
        va = "bottom"
        if off_parity and 0.72 <= val <= 1.35:
            y = 2.15
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            y,
            fmt.format(val),
            ha="center",
            va=va,
            fontsize=8,
            color=FG,
        )


def summary_card() -> None:
    g1 = RESULTS.get("geomean", {}).get("thread_1", {})
    ga = RESULTS.get("geomean", {}).get("thread_all", {})
    peers = ["duckdb", "polars", "miller"]
    style()
    fig, axes = plt.subplots(1, 2, figsize=(13.2, 6.5), sharey=True)
    plotted_max = 1.0
    for ax, tier in zip(axes, ("medium", "heavy")):
        modes = [("1 thread", g1), ("all cores", ga)]
        x = np.arange(len(modes))
        width = 0.22
        offsets = (np.arange(len(peers)) - (len(peers) - 1) / 2) * width
        for i, peer in enumerate(peers):
            ys = [g.get(tier, {}).get(peer) or 0 for _, g in modes]
            plotted_max = max(plotted_max, max(ys) if ys else 1)
            bars = ax.bar(x + offsets[i], ys, width, color=COLORS[peer], label=f"vs {LABEL[peer]}", zorder=3)
            bar_labels(ax, bars, ys, off_parity=True)
        ax.axhline(1.0, color=PARITY, linestyle="--", linewidth=1.2, zorder=2)
        ax.set_xticks(x)
        ax.set_xticklabels([m[0] for m in modes])
        ax.set_title(tier.capitalize())
        ax.set_yscale("log")
        ax.set_ylabel("Speedup (peer / Blood)" if ax is axes[0] else "")
    axes[0].legend(loc="upper center", bbox_to_anchor=(1.05, -0.16), ncol=3, frameon=False, fontsize=9)
    fig.suptitle("blood-csv vs DuckDB / Polars / Miller — medium and heavy, 1-thread vs all-cores")
    fig.text(
        0.5,
        0.01,
        "Light is omitted: it is process-startup dominated and is not the headline. "
        ">1 means Blood finished sooner. Labels sit off the parity line. Source: bench/results.json.",
        color=MUTED,
        fontsize=8,
        ha="center",
    )
    fig.tight_layout(rect=(0, 0.10, 1, 0.94))
    save(fig, "summary-card.png")


def geomean_chart(mode: str, title: str, fname: str) -> None:
    g = RESULTS.get("geomean", {}).get(mode, {})
    peers = ["duckdb", "polars", "miller"]
    tiers = [t for t in ("light", "medium", "heavy") if t in g]
    if not tiers:
        return
    style()
    fig, ax = plt.subplots(figsize=(11.2, 6.2))
    x = np.arange(len(tiers))
    width = 0.22
    offsets = (np.arange(len(peers)) - (len(peers) - 1) / 2) * width
    ymax = 1.0
    for i, peer in enumerate(peers):
        ys = [g.get(t, {}).get(peer) or 0 for t in tiers]
        ymax = max(ymax, max(ys) if ys else 1)
        bars = ax.bar(x + offsets[i], ys, width, color=COLORS[peer], label=LABEL[peer], zorder=3)
        bar_labels(ax, bars, ys, off_parity=True)
    ax.axhline(1.0, color=PARITY, linestyle="--", linewidth=1.2, zorder=2, label="parity")
    ax.set_xticks(x)
    ax.set_xticklabels([t.capitalize() for t in tiers])
    ax.set_ylabel("Speedup vs Blood")
    ax.set_title(title)
    ax.set_yscale("log")
    ax.set_ylim(0.2, ymax * 1.8)
    legend_below(ax)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    save(fig, fname)


def per_query(mode: str, tier: str, fname: str) -> None:
    rows = [r for r in RESULTS.get(mode, []) if r.get("tier") == tier and r["engines"].get("blood", {}).get("ok")]
    if not rows:
        return
    labels = []
    data: dict[str, list[float]] = {k: [] for k in ("blood", "duckdb", "polars", "miller")}
    for r in rows:
        labels.append(f"{r['shape']}\n{r['file'].replace('.csv','')[:12]}")
        b = r["engines"]["blood"]["median_s"]
        for eng in data:
            m = r["engines"].get(eng)
            data[eng].append(m["median_s"] if m and m.get("ok") else float("nan"))
    style()
    fig, ax = plt.subplots(figsize=(max(12, 0.55 * len(labels) + 4), 6.6))
    x = np.arange(len(labels))
    width = 0.18
    engines = [e for e in ("blood", "duckdb", "polars", "miller") if any(not math.isnan(v) for v in data[e])]
    offsets = (np.arange(len(engines)) - (len(engines) - 1) / 2) * width
    ymax = 0.001
    for i, eng in enumerate(engines):
        ys = data[eng]
        ymax = max(ymax, max(v for v in ys if not math.isnan(v)))
        ax.bar(x + offsets[i], [0 if math.isnan(v) else v for v in ys], width, color=COLORS[eng], label=LABEL[eng], zorder=3)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=7, rotation=40, ha="right")
    ax.set_ylabel("Median wall time (s)")
    ax.set_title(f"Wall time by query — {mode.replace('_', ' ')}, {tier}")
    if ymax / max(1e-6, min(v for vs in data.values() for v in vs if not math.isnan(v) and v > 0)) > 30:
        ax.set_yscale("log")
        ax.set_ylim(bottom=max(1e-4, ymax / 5000))
    else:
        ax.set_ylim(0, ymax * 1.2)
    legend_below(ax)
    fig.tight_layout(rect=(0, 0.12, 1, 1))
    save(fig, fname)


def memory_chart(mode: str, fname: str) -> None:
    rows = [r for r in RESULTS.get(mode, []) if r["engines"].get("blood", {}).get("ok")]
    if not rows:
        return
    # pick one representative per shape on the largest numeric file in this mode
    by_shape = {}
    for r in rows:
        if "numeric_10m" in r.get("file", "") or (
            "numeric_10m" not in "".join(x.get("file", "") for x in rows) and "numeric_1m" in r.get("file", "")
        ):
            by_shape[r["shape"]] = r
    if not by_shape:
        by_shape = {r["id"]: r for r in rows[:12]}
    labels = list(by_shape.keys())
    style()
    fig, ax = plt.subplots(figsize=(max(11, 0.7 * len(labels) + 4), 6.2))
    x = np.arange(len(labels))
    engines = ["blood", "duckdb", "polars", "miller"]
    width = 0.18
    offsets = (np.arange(len(engines)) - (len(engines) - 1) / 2) * width
    ymax = 1
    for i, eng in enumerate(engines):
        ys = []
        for lab in labels:
            m = by_shape[lab]["engines"].get(eng)
            kib = m.get("peak_rss_kib_median") if m and m.get("ok") else 0
            ys.append((kib or 0) / 1024.0)
        ymax = max(ymax, max(ys) if ys else 1)
        ax.bar(x + offsets[i], ys, width, color=COLORS[eng], label=LABEL[eng], zorder=3)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8)
    ax.set_ylabel("Peak RSS (MiB), child VmHWM")
    ax.set_title(f"Peak RSS — {mode.replace('_', ' ')}")
    ax.set_ylim(0, ymax * 1.2)
    legend_below(ax)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    save(fig, fname)


def scaling_count() -> None:
    rows = [
        r
        for r in RESULTS.get("thread_1", [])
        if r.get("shape") == "count" and r.get("file", "").startswith("numeric_") and r["engines"].get("blood", {}).get("ok")
    ]
    if not rows:
        return
    order = ["numeric_1k.csv", "numeric_10k.csv", "numeric_100k.csv", "numeric_1m.csv", "numeric_10m.csv", "numeric_50m.csv"]
    rows = sorted(rows, key=lambda r: order.index(r["file"]) if r["file"] in order else 99)
    labels = [r["file"].replace("numeric_", "").replace(".csv", "") for r in rows]
    style()
    fig, ax = plt.subplots(figsize=(10.4, 6.0))
    x = np.arange(len(rows))
    for eng in ("blood", "duckdb", "polars", "miller"):
        ys = []
        xs = []
        for i, r in enumerate(rows):
            m = r["engines"].get(eng)
            if m and m.get("ok"):
                xs.append(i)
                ys.append(m["median_s"])
        if ys:
            ax.plot(xs, ys, marker="o", color=COLORS[eng], label=LABEL[eng], zorder=3)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Median wall time (s)")
    ax.set_title("COUNT(*) scaling on numeric CSV, 1 thread")
    ax.set_yscale("log")
    legend_below(ax)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    save(fig, "scaling-count.png")


def startup_chart() -> None:
    st = RESULTS.get("startup") or {}
    names, ys = [], []
    for k in ("blood", "duckdb", "polars", "miller"):
        m = st.get(k)
        if m and m.get("ok"):
            names.append(LABEL[k])
            ys.append(m["median_s"] * 1000)
    if not names:
        return
    style()
    fig, ax = plt.subplots(figsize=(8.4, 5.2))
    bars = ax.bar(names, ys, color=[COLORS[k] for k in ("blood", "duckdb", "polars", "miller") if st.get(k, {}).get("ok")], zorder=3)
    bar_labels(ax, bars, ys, "{:.2f} ms")
    ax.set_ylabel("Median wall time (ms)")
    ax.set_title("Process startup (--version / import / SELECT 1)")
    ax.set_ylim(0, max(ys) * 1.25)
    fig.tight_layout()
    save(fig, "startup.png")


def mbps_chart() -> None:
    rows = [
        r
        for r in RESULTS.get("thread_1", [])
        if r.get("shape") == "count" and r["engines"].get("blood", {}).get("ok") and r.get("bytes")
    ]
    if not rows:
        return
    labels = [r["file"].replace(".csv", "") for r in rows]
    style()
    fig, ax = plt.subplots(figsize=(max(10, 0.5 * len(labels) + 4), 6.0))
    x = np.arange(len(rows))
    width = 0.2
    engines = ["blood", "duckdb", "polars"]
    offsets = (np.arange(len(engines)) - (len(engines) - 1) / 2) * width
    ymax = 1
    for i, eng in enumerate(engines):
        ys = []
        for r in rows:
            m = r["engines"].get(eng)
            if m and m.get("ok") and m["median_s"] > 0:
                ys.append((r["bytes"] / (1024 * 1024)) / m["median_s"])
            else:
                ys.append(0)
        ymax = max(ymax, max(ys) if ys else 1)
        ax.bar(x + offsets[i], ys, width, color=COLORS[eng], label=LABEL[eng], zorder=3)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8, rotation=20, ha="right")
    ax.set_ylabel("MiB/s (file bytes / wall)")
    ax.set_title("COUNT(*) throughput, 1 thread, warm cache")
    ax.set_ylim(0, ymax * 1.2)
    legend_below(ax)
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    save(fig, "count-mbps.png")


def kernel_chart() -> None:
    rows = [
        r
        for r in RESULTS.get("thread_1", [])
        if r.get("file") == "numeric_1m.csv" and r.get("shape") in ("count", "sum", "group_low")
    ]
    if not rows:
        return
    labels = [r["shape"] for r in rows]
    style()
    fig, ax = plt.subplots(figsize=(9.6, 5.8))
    x = np.arange(len(rows))
    engines = ["blood", "rust", "cpp", "duckdb"]
    width = 0.18
    offsets = (np.arange(len(engines)) - (len(engines) - 1) / 2) * width
    ymax = 0.001
    for i, eng in enumerate(engines):
        ys = []
        for r in rows:
            m = r["engines"].get(eng)
            ys.append(m["median_s"] if m and m.get("ok") else 0)
        ymax = max(ymax, max(ys) if ys else 0)
        ax.bar(x + offsets[i], ys, width, color=COLORS[eng], label=LABEL[eng], zorder=3)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Median wall time (s)")
    ax.set_title("Same-file scan kernel vs SQL engines — numeric 1M, 1 thread")
    ax.set_ylim(0, ymax * 1.25 + 0.01)
    legend_below(ax)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    save(fig, "kernel-1m.png")


def batch_chart() -> None:
    b = RESULTS.get("batch") or {}
    one = b.get("one_process_glob") or b
    if not one.get("blood"):
        return
    names, ys, cols = [], [], []
    for k in ("blood", "duckdb", "polars", "miller"):
        m = one.get(k)
        if m and m.get("ok"):
            names.append(LABEL[k])
            ys.append(m["median_s"])
            cols.append(COLORS[k])
    if not names:
        return
    style()
    fig, ax = plt.subplots(figsize=(8.8, 5.2))
    bars = ax.bar(names, ys, color=cols, zorder=3)
    bar_labels(ax, bars, ys, "{:.3f} s")
    ax.set_ylabel("Wall time (s)")
    n = b.get("nfiles", "?")
    ax.set_title(f"Batch one-process glob: {n} small files, COUNT(*), 1 thread")
    ax.set_ylim(0, max(ys) * 1.25)
    fig.tight_layout()
    save(fig, "batch.png")


def wins_losses(mode: str = "thread_1", tiers: tuple[str, ...] | None = None, fname: str = "wins-losses-duckdb.png", title: str = "Wins / ties / losses versus DuckDB CSV scan, 1 thread") -> None:
    rows = RESULTS.get(mode, [])
    wins, losses, ties = [], [], []
    for r in rows:
        if tiers and r.get("tier") not in tiers:
            continue
        b = r["engines"].get("blood", {})
        d = r["engines"].get("duckdb", {})
        if not (b.get("ok") and d.get("ok")):
            continue
        ratio = d["median_s"] / b["median_s"]
        label = r["id"]
        if 0.95 <= ratio <= 1.05:
            ties.append((label, ratio))
        elif ratio > 1:
            wins.append((label, ratio))
        else:
            losses.append((label, ratio))
    style()
    fig, ax = plt.subplots(figsize=(10.4, 5.4))
    cats = ["Wins vs DuckDB\n(>1.05×)", "Ties\n(±5%)", "Losses vs DuckDB\n(<0.95×)"]
    ys = [len(wins), len(ties), len(losses)]
    bars = ax.bar(cats, ys, color=["#3ddc97", PARITY, "#f07178"], zorder=3)
    bar_labels(ax, bars, ys, "{:.0f}")
    ax.set_ylabel("Query cells (1 thread)")
    ax.set_title(title)
    fig.text(
        0.5,
        0.01,
        "Most wins are light files where DuckDB process start dominates. Medium/heavy losses are listed in COMPARISON.md.",
        color=MUTED,
        fontsize=8,
        ha="center",
    )
    ax.set_ylim(0, max(ys + [1]) * 1.25)
    fig.tight_layout()
    save(fig, fname)


def main() -> None:
    summary_card()
    geomean_chart("thread_1", "Geometric-mean speedup, 1 thread, warm cache", "geomean-1thread.png")
    geomean_chart("thread_all", "Geometric-mean speedup, all cores, warm cache", "geomean-allcores.png")
    for mode in ("thread_1", "thread_all"):
        for tier in ("light", "medium", "heavy"):
            per_query(mode, tier, f"wall-{mode}-{tier}.png")
    memory_chart("thread_1", "rss-1thread.png")
    memory_chart("thread_all", "rss-allcores.png")
    scaling_count()
    startup_chart()
    mbps_chart()
    kernel_chart()
    batch_chart()
    wins_losses()
    wins_losses(
        "thread_1",
        ("medium", "heavy"),
        "wins-losses-duckdb-medium-heavy.png",
        "Wins / ties / losses vs DuckDB, 1 thread, medium+heavy only",
    )
    print("charts in", CHARTS)


if __name__ == "__main__":
    main()
