#!/usr/bin/env python3
"""Dark benchmark charts for blood-grep."""
from __future__ import annotations

import csv
import json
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
COLORS = {
    "blood-grep": "#f07178",
    "grep": "#7aa2f7",
    "rg": "#9ece6a",
    "rg-j1": "#e0af68",
    "rg-no-mmap": "#bb9af7",
    "rg-j1-no-mmap": "#7dcfff",
}
ORDER = ["blood-grep", "grep", "rg", "rg-j1"]


def style():
    plt.rcParams.update({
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
        "axes.titlesize": 14,
        "axes.labelsize": 11,
        "legend.facecolor": PANEL,
        "legend.edgecolor": GRID,
        "legend.labelcolor": FG,
    })


def legend_above(ax, ncol: int):
    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.02),
        ncol=ncol,
        frameon=False,
        borderaxespad=0.2,
    )


def save(fig, name: str, exact: bool = False):
    CHARTS.mkdir(parents=True, exist_ok=True)
    path = CHARTS / name
    if exact:
        fig.savefig(path, dpi=100)
    else:
        fig.savefig(path, dpi=140, bbox_inches="tight", pad_inches=0.28)
    plt.close(fig)
    print("wrote", path)


def tier_table(name: str):
    if name == "startup":
        return RESULTS["startup"]
    if name in RESULTS.get("tiers", {}):
        return RESULTS["tiers"][name]
    return RESULTS.get(name) or {}


def selective_tables():
    tables = []
    for name in ["light", "medium", "heavy", "directory", "repo"]:
        table = tier_table(name)
        if table:
            tables.append((name, table))
    return tables


def win_loss_counts():
    wins = {b: 0 for b in ("grep", "rg", "rg-j1")}
    losses = {b: 0 for b in ("grep", "rg", "rg-j1")}
    ties = {b: 0 for b in ("grep", "rg", "rg-j1")}
    total = 0
    for _, table in selective_tables():
        for rec in table.values():
            if rec.get("dense") or rec.get("early_exit"):
                continue
            total += 1
            blood = rec["tools"]["blood-grep"]["median_s"]
            for base in wins:
                speed = rec["tools"][base]["median_s"] / blood
                if speed > 1.02:
                    wins[base] += 1
                elif speed < 0.98:
                    losses[base] += 1
                else:
                    ties[base] += 1
    return total, wins, losses, ties


def chart_hero():
    g = RESULTS["geomean_speedup"]
    corr = list(csv.DictReader((BENCH / "correctness.csv").open()))
    passed = sum(1 for r in corr if r["status"] == "pass")
    eq = RESULTS.get("equivalence") or []
    eq_ok = sum(
        1
        for e in eq
        if e.get("grep_blood_equal") and e.get("grep_rg_equal") and e.get("grep_exit") == e.get("blood_exit") == e.get("rg_exit")
    )
    fig = plt.figure(figsize=(16, 9))
    fig.patch.set_facecolor(BG)
    fig.text(0.035, 0.935, "blood-grep vs GNU grep and ripgrep", fontsize=28, color=FG, fontweight="bold")
    fig.text(
        0.035,
        0.888,
        "Official ripgrep 16.0.0   ·   LC_ALL=C and rg --no-unicode   ·   selective geomeans",
        fontsize=12,
        color=MUTED,
    )

    tiers = [t for t in ["startup", "light", "medium", "heavy", "directory", "repo"] if t in g]
    ax = fig.add_axes([0.045, 0.40, 0.56, 0.44])
    ax.set_facecolor(PANEL)
    x = np.arange(len(tiers))
    width = 0.24
    ymax = max(g[t]["selective"][b] for t in tiers for b in ("grep", "rg", "rg-j1"))
    for i, base in enumerate(["grep", "rg", "rg-j1"]):
        vals = [g[t]["selective"][base] for t in tiers]
        bars = ax.bar(x + (i - 1) * width, vals, width, label=f"vs {base}", color=COLORS[base], zorder=3)
        for bar, v in zip(bars, vals):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                v + ymax * 0.03,
                f"{v:.2f}",
                ha="center",
                va="bottom",
                fontsize=8,
                color=FG,
            )
    ax.axhline(1.0, color="#c0caf5", linestyle="--", linewidth=1.1)
    ax.set_xticks(x)
    ax.set_xticklabels(tiers)
    ax.set_ylabel("Speedup vs blood-grep")
    ax.set_ylim(0, ymax * 1.42)
    ax.legend(loc="upper right", fontsize=9, framealpha=0.95)
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    ax.set_title("Selective queries, dense and single-file -l excluded", loc="left", fontsize=12)

    # Right panel: headline geomeans, one line per tier.
    fig.text(0.64, 0.82, "Headline geomean", fontsize=14, color=FG, fontweight="bold")
    fig.text(0.64, 0.785, f"{'tier':<12}{'vs grep':>8}{'vs rg':>8}{'vs rg -j1':>10}", fontsize=10, color=MUTED, family="monospace")
    y = 0.745
    for t in tiers:
        sg = g[t]["selective"]
        fig.text(
            0.64,
            y,
            f"{t:<12}{sg['grep']:>7.2f}x{sg['rg']:>7.2f}x{sg['rg-j1']:>9.2f}x",
            fontsize=12,
            color=FG,
            family="monospace",
        )
        y -= 0.038

    total, wins, losses, ties = win_loss_counts()
    fig.text(0.64, 0.48, "Selective query wins / losses", fontsize=14, color=FG, fontweight="bold")
    fig.text(0.64, 0.445, f"{total} selective queries across light, medium, heavy, directory, repo", fontsize=10, color=MUTED)
    y = 0.405
    for base, label in (("grep", "vs grep"), ("rg", "vs rg"), ("rg-j1", "vs rg -j1")):
        fig.text(
            0.64,
            y,
            f"{label}:  {wins[base]} wins,  {losses[base]} losses,  {ties[base]} within 2%",
            fontsize=12,
            color=FG,
        )
        y -= 0.038

    fig.text(0.035, 0.30, "Correctness", fontsize=14, color=FG, fontweight="bold")
    fig.text(0.035, 0.255, f"{passed}/{len(corr)} differential cases passed vs GNU grep.  Blood unit tests: 15/15.", fontsize=12, color=FG)
    fig.text(0.035, 0.215, f"Benchmark equivalence: {eq_ok}/{len(eq)} workloads matched GNU grep and official rg on sorted stdout and exit code.", fontsize=12, color=FG)
    fig.text(0.035, 0.165, "Speedup = baseline median / blood-grep median. Above 1 means blood-grep is faster.", fontsize=11, color=MUTED)
    fig.text(0.035, 0.125, "Dense-output cases and single-file -l are excluded from these headline geomeans and reported separately.", fontsize=11, color=MUTED)
    fig.text(0.035, 0.085, "Stdout goes to a regular-file sink. GNU grep 3.11 stops early if stdout is /dev/null.", fontsize=11, color=MUTED)
    fig.text(0.035, 0.045, "rg default mmap RSS is not a heap comparison. See the memory chart for rg --no-mmap.", fontsize=11, color=MUTED)
    save(fig, "hero_1600x900.png", exact=True)


def query_labels(table):
    labels = []
    for name, rec in table.items():
        tag = name
        if rec.get("dense"):
            tag += "\n(dense)"
        elif rec.get("early_exit"):
            tag += "\n(early exit)"
        labels.append(tag)
    return labels


def chart_tier_speedup(tier: str):
    table = tier_table(tier)
    if not table:
        return
    queries = list(table.keys())
    fig, ax = plt.subplots(figsize=(14.2, 6.6))
    x = np.arange(len(queries))
    width = 0.24
    for i, base in enumerate(["grep", "rg", "rg-j1"]):
        vals = [table[q]["tools"][base]["median_s"] / table[q]["tools"]["blood-grep"]["median_s"] for q in queries]
        ax.bar(x + (i - 1) * width, vals, width, label=f"vs {base}", color=COLORS[base], zorder=3)
    ax.axhline(1.0, color="#c0caf5", linestyle="--", linewidth=1.1)
    ax.set_xticks(x)
    ax.set_xticklabels(query_labels(table), rotation=28, ha="right")
    ax.set_ylabel("Speedup")
    ax.set_title(f"{tier}: per-query speedup", pad=28)
    legend_above(ax, ncol=3)
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    save(fig, f"{tier}_speedup.png")


def chart_tier_times(tier: str):
    table = tier_table(tier)
    if not table:
        return
    queries = list(table.keys())
    fig, ax = plt.subplots(figsize=(14.2, 6.6))
    x = np.arange(len(queries))
    width = 0.18
    for i, tool in enumerate(ORDER):
        vals = [table[q]["tools"][tool]["median_s"] * 1000 for q in queries]
        ax.bar(x + (i - 1.5) * width, vals, width, label=tool, color=COLORS[tool], zorder=3)
    ax.set_xticks(x)
    ax.set_xticklabels(query_labels(table), rotation=28, ha="right")
    ax.set_ylabel("Median time (ms)")
    ax.set_title(f"{tier}: per-query time", pad=28)
    ax.set_yscale("log")
    legend_above(ax, ncol=4)
    ax.grid(axis="y", color=GRID, which="both")
    ax.set_axisbelow(True)
    save(fig, f"{tier}_times.png")


def chart_speedup_tiers():
    g = RESULTS["geomean_speedup"]
    tiers = [t for t in ["startup", "light", "medium", "heavy", "directory", "repo"] if t in g]
    fig, ax = plt.subplots(figsize=(12, 6.5))
    x = np.arange(len(tiers))
    width = 0.24
    for i, base in enumerate(["grep", "rg", "rg-j1"]):
        vals = [g[t]["selective"][base] for t in tiers]
        ax.bar(x + (i - 1) * width, vals, width, label=f"vs {base}", color=COLORS[base], zorder=3)
    ax.axhline(1.0, color="#c0caf5", linestyle="--", linewidth=1.1)
    ax.set_xticks(x)
    ax.set_xticklabels(tiers)
    ax.set_ylabel("Selective geometric-mean speedup")
    ax.set_title("Per-tier selective geomean speedup", pad=28)
    legend_above(ax, ncol=3)
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    save(fig, "speedup_per_tier.png")


def chart_times_tiers():
    tiers = []
    series = {t: [] for t in ORDER}
    for name in ["startup", "light", "medium", "heavy", "directory", "repo"]:
        table = tier_table(name)
        if not table:
            continue
        tiers.append(name)
        for tool in ORDER:
            vals = [
                rec["tools"][tool]["median_s"] * 1000
                for rec in table.values()
                if not rec.get("dense") and not rec.get("early_exit")
            ]
            series[tool].append(float(np.median(vals)))
    fig, ax = plt.subplots(figsize=(12, 6.5))
    x = np.arange(len(tiers))
    width = 0.18
    for i, tool in enumerate(ORDER):
        ax.bar(x + (i - 1.5) * width, series[tool], width, label=tool, color=COLORS[tool], zorder=3)
    ax.set_xticks(x)
    ax.set_xticklabels(tiers)
    ax.set_ylabel("Median of selective query medians (ms)")
    ax.set_title("Typical selective query time per tier", pad=28)
    ax.set_yscale("log")
    legend_above(ax, ncol=4)
    ax.grid(axis="y", color=GRID, which="both")
    ax.set_axisbelow(True)
    save(fig, "times_per_tier.png")


def chart_startup():
    st = RESULTS["startup"]["startup"]["tools"]
    fig, ax = plt.subplots(figsize=(9, 5.5))
    vals = [st[t]["median_s"] * 1000 for t in ORDER]
    bars = ax.bar(ORDER, vals, color=[COLORS[t] for t in ORDER], zorder=3)
    for bar, v in zip(bars, vals):
        ax.text(bar.get_x() + bar.get_width() / 2, v, f"{v:.2f} ms", ha="center", va="bottom", color=FG)
    ax.set_ylabel("Median time (ms)")
    ax.set_title("Startup: search empty file, no match")
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    ax.set_ylim(0, max(vals) * 1.2)
    save(fig, "startup.png")


def chart_batch():
    rows = list(csv.DictReader((BENCH / "batch.csv").open()))
    labels, keys = [], []
    for n in ("500", "1000"):
        for p in ("1", "4"):
            keys.append((n, p))
            labels.append(f"{n}x  p={p}")
    fig, ax = plt.subplots(figsize=(11, 6))
    x = np.arange(len(labels))
    width = 0.18
    for i, tool in enumerate(ORDER):
        vals = []
        for n, p in keys:
            rec = next(r for r in rows if r["n"] == n and r["parallel"] == p and r["tool"] == tool)
            vals.append(float(rec["invocations_per_s"]))
        ax.bar(x + (i - 1.5) * width, vals, width, label=tool, color=COLORS[tool], zorder=3)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Invocations / second")
    ax.set_title("Batch throughput, selective literal, median of 7 trials", pad=28)
    legend_above(ax, ncol=4)
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    save(fig, "batch_throughput.png")


def chart_scaling():
    rows = list(csv.DictReader((BENCH / "scaling.csv").open()))
    fig, ax = plt.subplots(figsize=(11, 6.2))
    for tool in ORDER:
        pts = sorted(((int(r["bytes"]), float(r["median_s"])) for r in rows if r["tool"] == tool), key=lambda x: x[0])
        ax.plot([p[0] / (1024 * 1024) for p in pts], [p[1] * 1000 for p in pts], marker="o", label=tool, color=COLORS[tool], linewidth=2)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Input size (MiB)")
    ax.set_ylabel("Median time (ms)")
    ax.set_title("Scaling sweep: rare literal", pad=28)
    legend_above(ax, ncol=4)
    ax.grid(color=GRID, which="both")
    ax.set_axisbelow(True)
    save(fig, "scaling.png")


def chart_memory():
    rows = list(csv.DictReader((BENCH / "resources.csv").open()))
    queries = []
    for r in rows:
        if r["query"] not in queries:
            queries.append(r["query"])
    tools = [("blood-grep", "blood-grep"), ("grep", "grep"), ("rg-no-mmap", "rg --no-mmap")]
    fig, ax = plt.subplots(figsize=(12, 6.4))
    x = np.arange(len(queries))
    width = 0.24
    ymax = 0.0
    for i, (tool, label) in enumerate(tools):
        vals = []
        for q in queries:
            rec = next(r for r in rows if r["query"] == q and r["tool"] == tool)
            vals.append(int(rec["max_rss_kb"]) / 1024)
        ymax = max(ymax, max(vals))
        bars = ax.bar(x + (i - 1) * width, vals, width, label=label, color=COLORS[tool], zorder=3)
        for bar, v in zip(bars, vals):
            ax.text(bar.get_x() + bar.get_width() / 2, v + 0.08, f"{v:.1f}", ha="center", va="bottom", fontsize=8, color=FG)
    ax.set_xticks(x)
    ax.set_xticklabels(queries, rotation=15, ha="right")
    ax.set_ylabel("Peak RSS (MiB)")
    ax.set_ylim(0, ymax * 1.28)
    ax.set_title("Heavy peak RSS: blood-grep, GNU grep, and rg --no-mmap", pad=28)
    legend_above(ax, ncol=3)
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    fig.text(
        0.5,
        0.01,
        "Default rg maps the 768 MiB input, so its peak RSS is about 772 MiB. That figure is the mapped file, not heap use.",
        ha="center",
        color=MUTED,
        fontsize=9,
    )
    fig.tight_layout(rect=(0, 0.04, 1, 0.96))
    save(fig, "memory_heavy.png")


def chart_cpu():
    rows = list(csv.DictReader((BENCH / "resources.csv").open()))
    queries = []
    for r in rows:
        if r["query"] not in queries:
            queries.append(r["query"])
    tools = ["blood-grep", "grep", "rg", "rg-no-mmap"]
    fig, ax = plt.subplots(figsize=(12, 6.2))
    x = np.arange(len(queries))
    width = 0.18
    for i, tool in enumerate(tools):
        vals = []
        for q in queries:
            rec = next(r for r in rows if r["query"] == q and r["tool"] == tool)
            vals.append(float(rec["user_s"]) + float(rec["sys_s"]))
        ax.bar(x + (i - 1.5) * width, vals, width, label=tool, color=COLORS[tool], zorder=3)
    ax.set_xticks(x)
    ax.set_xticklabels(queries, rotation=15, ha="right")
    ax.set_ylabel("CPU time (s)")
    ax.set_title("Heavy CPU time across selective and dense queries", pad=28)
    legend_above(ax, ncol=4)
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    save(fig, "cpu_heavy.png")


def chart_heatmap():
    rows = list(csv.DictReader((BENCH / "correctness.csv").open()))
    cats = []
    for r in rows:
        if r["category"] not in cats:
            cats.append(r["category"])
    rates, counts = [], []
    for c in cats:
        sub = [r for r in rows if r["category"] == c]
        passed = sum(1 for r in sub if r["status"] == "pass")
        rates.append(passed / len(sub))
        counts.append((passed, len(sub)))
    fig, ax = plt.subplots(figsize=(10, 9.2))
    data = np.array(rates).reshape(-1, 1)
    im = ax.imshow(data, cmap="RdYlGn", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks([0])
    ax.set_xticklabels(["pass rate"])
    ax.set_yticks(range(len(cats)))
    ax.set_yticklabels(cats)
    for i, (p, n) in enumerate(counts):
        ax.text(0, i, f"{p}/{n}", ha="center", va="center", color="#0f1419", fontsize=9, fontweight="bold")
    ax.set_title("Differential correctness vs GNU grep, by category")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    save(fig, "correctness_heatmap.png")


def main():
    style()
    chart_hero()
    chart_speedup_tiers()
    chart_times_tiers()
    for tier in ["light", "medium", "heavy", "directory", "repo"]:
        chart_tier_speedup(tier)
        chart_tier_times(tier)
    chart_startup()
    chart_batch()
    chart_scaling()
    chart_memory()
    chart_cpu()
    chart_heatmap()


if __name__ == "__main__":
    main()
