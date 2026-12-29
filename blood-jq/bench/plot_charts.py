#!/usr/bin/env python3
"""Publication-grade dark-theme charts for the blood-jq vs jq campaign."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyBboxPatch

BENCH = Path(__file__).resolve().parent
CHARTS = BENCH / "charts"
RESULTS = json.loads((BENCH / "results.json").read_text())
CORRECT = json.loads((BENCH / "correctness_summary.json").read_text()) if (BENCH / "correctness_summary.json").exists() else {}

BG = "#0d1117"
PANEL = "#161b22"
FG = "#e6edf3"
MUTED = "#8b949e"
JQ = "#f0a202"
BJ = "#58a6ff"
WIN = "#3fb950"
LOSS = "#f85149"
GRID = "#30363d"


def style():
    plt.rcParams.update({
        "figure.facecolor": BG,
        "axes.facecolor": PANEL,
        "savefig.facecolor": BG,
        "axes.edgecolor": GRID,
        "axes.labelcolor": FG,
        "xtick.color": FG,
        "ytick.color": FG,
        "text.color": FG,
        "axes.titlecolor": FG,
        "font.size": 11,
        "font.family": "DejaVu Sans",
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "axes.axisbelow": True,
    })


def save(fig, name: str, w=None, h=None):
    CHARTS.mkdir(parents=True, exist_ok=True)
    path = CHARTS / name
    fig.savefig(path, dpi=140, bbox_inches="tight", facecolor=BG)
    plt.close(fig)
    print("wrote", path.relative_to(BENCH.parent))


def speedup_chart(rows, title, fname):
    labels = [r["query"] for r in rows]
    speeds = [r["speedup"] for r in rows]
    colors = [WIN if s >= 1.0 else LOSS for s in speeds]
    fig, ax = plt.subplots(figsize=(12.5, 6.2))
    y = np.arange(len(labels))
    ax.barh(y, speeds, color=colors, height=0.72)
    ax.axvline(1.0, color=MUTED, linestyle="--", linewidth=1.2, label="parity (1.0×)")
    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.set_xlabel("Speedup  (jq median wall time / blood-jq median wall time)")
    ax.set_title(title)
    xmax = max(speeds + [1.0]) * 1.18
    ax.set_xlim(0, xmax)
    for i, s in enumerate(speeds):
        tag = "win" if s >= 1 else "loss"
        ax.text(s + xmax * 0.01, i, f"{s:.2f}×  {tag}", va="center", color=FG, fontsize=9)
    ax.legend(facecolor=PANEL, edgecolor=GRID, labelcolor=FG, loc="upper right")
    fig.tight_layout()
    save(fig, fname)


def times_chart(rows, title, fname):
    labels = [r["query"] for r in rows]
    jq = [r["jq_median_s"] * 1000 for r in rows]
    bj = [r["blood_median_s"] * 1000 for r in rows]
    x = np.arange(len(labels))
    w = 0.38
    fig, ax = plt.subplots(figsize=(13.2, 6.4))
    ax.bar(x - w / 2, jq, w, color=JQ, label="jq 1.7")
    ax.bar(x + w / 2, bj, w, color=BJ, label="blood-jq")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=28, ha="right")
    ax.set_ylabel("Median wall time (ms)")
    ax.set_title(title)
    ax.legend(facecolor=PANEL, edgecolor=GRID, labelcolor=FG, loc="upper center",
              bbox_to_anchor=(0.5, 1.14), ncol=2)
    fig.tight_layout()
    save(fig, fname)


def startup_chart():
    rec = RESULTS["startup"]
    fig, ax = plt.subplots(figsize=(8.2, 5.2))
    vals = [rec["jq_median_s"] * 1000, rec["blood_median_s"] * 1000]
    bars = ax.bar(["jq -n null", "blood-jq -n null"], vals, color=[JQ, BJ], width=0.55)
    ax.set_ylabel("Median wall time (ms)")
    ax.set_title("Startup overhead: jq -n null")
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v, f"{v:.2f} ms", ha="center", va="bottom", color=FG)
    fig.tight_layout()
    save(fig, "startup.png")


def batch_chart():
    rows = RESULTS["batch"]
    labels = []
    jq_v, bj_v = [], []
    keys = []
    for n in (500, 1000):
        for mode in ("sequential", "parallel_j4"):
            keys.append((n, mode))
            labels.append(f"{n} files\n{mode.replace('_', ' ')}")
    for n, mode in keys:
        jq = next(r for r in rows if r["files"] == n and r["mode"] == mode and r["tool"] == "jq")
        bj = next(r for r in rows if r["files"] == n and r["mode"] == mode and r["tool"] == "blood-jq")
        jq_v.append(jq["files_per_s"])
        bj_v.append(bj["files_per_s"])
    x = np.arange(len(labels))
    w = 0.38
    fig, ax = plt.subplots(figsize=(11.5, 6.0))
    ax.bar(x - w / 2, jq_v, w, color=JQ, label="jq")
    ax.bar(x + w / 2, bj_v, w, color=BJ, label="blood-jq")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Throughput (files / second)")
    ax.set_title("Batch throughput: 500 and 1,000 small JSON files")
    ax.legend(facecolor=PANEL, edgecolor=GRID, labelcolor=FG)
    fig.tight_layout()
    save(fig, "batch_throughput.png")


def scaling_chart():
    rows = RESULTS["scaling"]
    fig, ax = plt.subplots(figsize=(11.8, 6.4))
    queries = ["compact_copy", "field_extract", "filter_map"]
    markers = {"compact_copy": "o", "field_extract": "s", "filter_map": "D"}
    for qn in queries:
        pts = [r for r in rows if r["query"] == qn]
        xs = [r["bytes"] / (1024 * 1024) for r in pts]
        jq = [r["jq_median_s"] for r in pts]
        bj = [r["blood_median_s"] for r in pts]
        ax.plot(xs, jq, color=JQ, marker=markers[qn], linestyle="--", label=f"jq {qn}")
        ax.plot(xs, bj, color=BJ, marker=markers[qn], linestyle="-", label=f"blood-jq {qn}")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Input size (MiB, log scale)")
    ax.set_ylabel("Median wall time (seconds, log scale)")
    ax.set_title("Scaling sweep: startup vs throughput crossover")
    ax.legend(facecolor=PANEL, edgecolor=GRID, labelcolor=FG, fontsize=8, ncol=3,
              loc="upper center", bbox_to_anchor=(0.5, -0.16))
    fig.tight_layout()
    save(fig, "scaling.png")


def memory_chart():
    rows = RESULTS["heavy"]
    labels = [r["query"] for r in rows]
    jq = [r.get("jq_rss_mib") or 0 for r in rows]
    bj = [r.get("blood_rss_mib") or 0 for r in rows]
    x = np.arange(len(labels))
    w = 0.38
    fig, ax = plt.subplots(figsize=(13.2, 6.4))
    ax.bar(x - w / 2, jq, w, color=JQ, label="jq peak RSS")
    ax.bar(x + w / 2, bj, w, color=BJ, label="blood-jq peak RSS")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=28, ha="right")
    ax.set_ylabel("Peak RSS (MiB)")
    ax.set_title("Heavy tier peak resident memory")
    ax.legend(facecolor=PANEL, edgecolor=GRID, labelcolor=FG, loc="upper center",
              bbox_to_anchor=(0.5, 1.14), ncol=2)
    fig.tight_layout()
    save(fig, "memory_heavy.png")


def cpu_chart():
    # deep_nested wall time is a few milliseconds; GNU time CPU for that run
    # exceeds wall time and is not a reliable CPU measurement.
    rows = [r for r in RESULTS["heavy"] if r["query"] != "deep_nested"]
    labels = [r["query"] for r in rows]
    jq = [r.get("jq_cpu_s") or 0 for r in rows]
    bj = [r.get("blood_cpu_s") or 0 for r in rows]
    x = np.arange(len(labels))
    w = 0.38
    fig, ax = plt.subplots(figsize=(13.2, 6.4))
    ax.bar(x - w / 2, jq, w, color=JQ, label="jq user+sys")
    ax.bar(x + w / 2, bj, w, color=BJ, label="blood-jq user+sys")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=28, ha="right")
    ax.set_ylabel("CPU time (seconds)")
    ax.set_title("Heavy tier CPU time (user + system; deep_nested omitted)")
    ax.legend(facecolor=PANEL, edgecolor=GRID, labelcolor=FG, loc="upper center",
              bbox_to_anchor=(0.5, 1.14), ncol=2)
    fig.tight_layout()
    save(fig, "cpu_heavy.png")


def heatmap():
    import csv
    path = BENCH / "correctness.csv"
    rows = list(csv.DictReader(path.open()))
    kinds = ["identity", "filter", "cli", "stream", "fuzz_json", "fuzz_filter"]
    statuses_diff = ["bit_exact", "semantic", "both_error", "fail"]
    statuses_fuzz = ["accepted", "clean_error", "crash"]
    # two-panel heatmap-like matrix
    fig, axes = plt.subplots(1, 2, figsize=(12.8, 5.6))
    # left: differential
    mat = np.zeros((4, 4))
    diff_kinds = ["identity", "filter", "cli", "stream"]
    for r in rows:
        if r["kind"] in diff_kinds and r["status"] in statuses_diff:
            mat[statuses_diff.index(r["status"]), diff_kinds.index(r["kind"])] += 1
    ax = axes[0]
    im = ax.imshow(mat, cmap="YlGn", aspect="auto")
    ax.set_xticks(range(4))
    ax.set_xticklabels(diff_kinds)
    ax.set_yticks(range(4))
    ax.set_yticklabels(statuses_diff)
    ax.set_title("Differential vs jq")
    for i in range(4):
        for j in range(4):
            ax.text(j, i, int(mat[i, j]), ha="center", va="center",
                    color="#0d1117" if mat[i, j] >= 8 else FG, fontsize=12, fontweight="bold")
    # right: fuzz
    mat2 = np.zeros((3, 2))
    fuzz_kinds = ["fuzz_json", "fuzz_filter"]
    for r in rows:
        if r["kind"] in fuzz_kinds and r["status"] in statuses_fuzz:
            mat2[statuses_fuzz.index(r["status"]), fuzz_kinds.index(r["kind"])] += 1
    ax = axes[1]
    ax.imshow(mat2, cmap="YlOrRd", aspect="auto")
    ax.set_xticks(range(2))
    ax.set_xticklabels(["malformed JSON", "malformed filters"])
    ax.set_yticks(range(3))
    ax.set_yticklabels(statuses_fuzz)
    ax.set_title("Fuzz / robustness")
    for i in range(3):
        for j in range(2):
            ax.text(j, i, int(mat2[i, j]), ha="center", va="center",
                    color="#0d1117" if mat2[i, j] < 40 else FG, fontsize=12, fontweight="bold")
    fig.suptitle("Correctness and crash-freedom", color=FG, fontsize=14)
    fig.tight_layout()
    save(fig, "correctness_heatmap.png")


def geo_mean(vals):
    vals = [v for v in vals if v and v > 0]
    if not vals:
        return 0.0
    return float(np.exp(np.mean(np.log(vals))))


def hero(width, height, fname):
    fig = plt.figure(figsize=(width / 100.0, height / 100.0), dpi=100)
    fig.patch.set_facecolor(BG)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    ax.axis("off")
    ax.set_facecolor(BG)

    title_size = 26 if width >= 1500 else 20
    sub_size = 12 if width >= 1500 else 10
    title_y = height - 36
    subtitle_y = height - (78 if width >= 1500 else 70)
    ax.text(36, title_y, "blood-jq  vs  jq 1.7", fontsize=title_size, fontweight="bold", color=FG, va="top")
    ax.text(36, subtitle_y, "From-scratch jq core in Blood  ·  experiment, not a jq replacement", fontsize=sub_size, color=MUTED, va="top")

    # headline cards
    light = RESULTS["light"]
    medium = RESULTS["medium"]
    heavy = RESULTS["heavy"]
    startup = RESULTS["startup"]
    g_light = geo_mean([r["speedup"] for r in light])
    g_med = geo_mean([r["speedup"] for r in medium])
    g_heavy = geo_mean([r["speedup"] for r in heavy])
    rss_ratio = None
    rss_pairs = [(r.get("blood_rss_mib"), r.get("jq_rss_mib")) for r in heavy if r.get("blood_rss_mib") and r.get("jq_rss_mib")]
    if rss_pairs:
        rss_ratio = float(np.median([b / j for b, j in rss_pairs]))
    diff = CORRECT.get("differential", {})
    bit = diff.get("bit_exact", 0)
    total = CORRECT.get("differential_total", 0)
    fuzz_ok = CORRECT.get("fuzz_json", {}).get("crash", 1) == 0 and CORRECT.get("fuzz_filter", {}).get("crash", 1) == 0

    cards = [
        ("Startup", f"{startup['speedup']:.2f}×", "jq / blood-jq  (-n null)"),
        ("Light geo-mean", f"{g_light:.2f}×", "small JSON queries"),
        ("Medium geo-mean", f"{g_med:.2f}×", "~3.4 MB JSON / 4.5 MB NDJSON"),
        ("Heavy geo-mean", f"{g_heavy:.2f}×", "mostly 50–80 MB inputs"),
        ("Peak RSS", f"{rss_ratio:.1f}×" if rss_ratio else "n/a", "blood-jq / jq  (heavy median)"),
        ("Correctness", f"{bit}/{total}", "bit-exact matches vs jq"),
    ]
    card_w = (width - 72 - 5 * 12) / 6
    card_h = 96 if width >= 1500 else 82
    y0 = height - (228 if width >= 1500 else 196)
    for i, (title, value, sub) in enumerate(cards):
        x = 36 + i * (card_w + 12)
        color = WIN if (i < 4 and float(value[:-1]) >= 1) else (LOSS if i < 4 else BJ)
        if i == 4:
            color = LOSS
        if i == 5:
            color = WIN if bit == total and fuzz_ok else LOSS
        rect = FancyBboxPatch((x, y0), card_w, card_h, boxstyle="round,pad=0.4,rounding_size=8",
                              facecolor=PANEL, edgecolor=GRID, linewidth=1.2)
        ax.add_patch(rect)
        ax.text(x + 10, y0 + card_h - 16, title, fontsize=9 if width >= 1500 else 8, color=MUTED, va="top")
        ax.text(x + 10, y0 + card_h * 0.48, value, fontsize=20 if width >= 1500 else 16, fontweight="bold", color=color, va="center")
        ax.text(x + 10, y0 + 14, sub, fontsize=7.5 if width >= 1500 else 6.5, color=MUTED, va="center")

    # speedup bars for heavy queries
    left = 0.10 if width >= 1500 else 0.13
    ax2 = fig.add_axes([left, 0.12, 0.54 if width >= 1500 else 0.50, 0.50 if width >= 1500 else 0.48])
    ax2.set_facecolor(PANEL)
    labels = [r["query"] for r in heavy]
    speeds = [r["speedup"] for r in heavy]
    colors = [WIN if s >= 1 else LOSS for s in speeds]
    y = np.arange(len(labels))
    ax2.barh(y, speeds, color=colors, height=0.7)
    ax2.axvline(1.0, color=MUTED, linestyle="--", linewidth=1)
    ax2.set_yticks(y)
    ax2.set_yticklabels(labels, fontsize=8 if width >= 1500 else 7)
    ax2.invert_yaxis()
    ax2.set_xlabel("Heavy-tier speedup (jq / blood-jq)", fontsize=9)
    ax2.set_title("Heavy queries: jq faster on every case", loc="left", fontsize=11)
    ax2.tick_params(colors=FG, labelsize=8)
    for spine in ax2.spines.values():
        spine.set_color(GRID)
    xmax = max(speeds + [1]) * 1.22
    ax2.set_xlim(0, xmax)
    for i, s in enumerate(speeds):
        ax2.text(s + xmax * 0.015, i, f"{s:.2f}×", va="center", fontsize=7.5, color=FG)

    # right summary
    rx = width * 0.70
    ax.text(rx, height * 0.54, "Correctness", fontsize=13, fontweight="bold", color=FG)
    lines = [
        f"Differential cases: {total}",
        f"Bit-exact matches: {bit}",
        f"Semantic diffs: {diff.get('semantic', 0)}",
        f"Failures: {diff.get('fail', 0)}",
        f"Fuzz JSON: {CORRECT.get('fuzz_json', {}).get('n', 0)}  crashes {CORRECT.get('fuzz_json', {}).get('crash', 0)}",
        f"Fuzz filters: {CORRECT.get('fuzz_filter', {}).get('n', 0)}  crashes {CORRECT.get('fuzz_filter', {}).get('crash', 0)}",
        "",
        "Not full jq parity.",
        "No regex, modules, @csv, |=, --stream.",
    ]
    step = 20 if width >= 1500 else 16
    fsz = 10 if width >= 1500 else 8.5
    for i, line in enumerate(lines):
        ax.text(rx, height * 0.50 - i * step, line, fontsize=fsz, color=FG if line else MUTED)

    wins = sum(1 for r in heavy if r["speedup"] >= 1)
    losses = sum(1 for r in heavy if r["speedup"] < 1)
    ax.text(36, 18, f"Heavy: jq faster on all {losses} queries   ·   speedup = jq median / blood-jq median   ·   <1 means jq faster   ·   deep_nested is 1.2 KB, wide_object is 2.9 MB",
            fontsize=8.5 if width >= 1500 else 7, color=MUTED)
    fig.savefig(CHARTS / fname, dpi=100, facecolor=BG)
    plt.close(fig)
    print("wrote", (CHARTS / fname).relative_to(BENCH.parent))


def main():
    style()
    CHARTS.mkdir(parents=True, exist_ok=True)
    speedup_chart(RESULTS["light"], "Light tier speedup (jq / blood-jq)", "speedup_light.png")
    speedup_chart(RESULTS["medium"], "Medium tier speedup (jq / blood-jq)", "speedup_medium.png")
    speedup_chart(RESULTS["heavy"], "Heavy tier speedup (jq / blood-jq)", "speedup_heavy.png")
    times_chart(RESULTS["light"], "Light tier median wall time", "times_light.png")
    times_chart(RESULTS["medium"], "Medium tier median wall time", "times_medium.png")
    times_chart(RESULTS["heavy"], "Heavy tier median wall time", "times_heavy.png")
    startup_chart()
    batch_chart()
    scaling_chart()
    memory_chart()
    cpu_chart()
    heatmap()
    hero(1600, 900, "hero_1600x900.png")
    hero(1200, 675, "hero_1200x675.png")


if __name__ == "__main__":
    main()
