#!/usr/bin/env python3
"""Dark-theme charts for blood-chess from bench/results.json."""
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
WIN = "#3ddc97"
LOSS = "#f07178"
COLORS = {
    "blood": "#f07178",
    "cpp": "#7aa2f7",
    "rust": "#9ece6a",
    "stockfish": "#e0af68",
    "weiss": "#bb9af7",
}
LABEL = {
    "blood": "Blood",
    "cpp": "C++",
    "rust": "Rust",
    "stockfish": "Stockfish 19",
    "weiss": "Weiss 2.0",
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
        }
    )


def save(fig, name: str, exact: bool = False) -> None:
    CHARTS.mkdir(parents=True, exist_ok=True)
    path = CHARTS / name
    if exact:
        fig.savefig(path, dpi=100)
    else:
        fig.savefig(path, dpi=140, bbox_inches="tight", pad_inches=0.28)
    plt.close(fig)
    print("wrote", path)


def perft_jobs():
    return [j for j in RESULTS["jobs"] if j.get("group") == "perft"]


def job(label: str, engine: str) -> dict:
    for j in perft_jobs():
        if j.get("label") == label and j.get("engine") == engine:
            return j
    raise KeyError(label, engine)


def speedup(peer: dict, blood: dict) -> float:
    b = blood["wall_s"]["median"]
    p = peer["wall_s"]["median"]
    return p / b if b else float("nan")


def legend_above(ax, ncol: int) -> None:
    """Put the legend above the axes so it cannot sit on bars or the 1.0 line."""
    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.02),
        ncol=max(ncol, 1),
        frameon=True,
        facecolor=PANEL,
        edgecolor=GRID,
        framealpha=1.0,
        borderaxespad=0,
        handlelength=1.8,
        columnspacing=1.4,
    )


def grouped_bars(title, ylabel, labels, series, fname, hline=None, log=False, legend_loc="above"):
    fig, ax = plt.subplots(figsize=(11.2, 6.0))
    x = np.arange(len(labels))
    keys = [k for k in series if series[k]]
    width = 0.8 / max(len(keys), 1)
    for i, k in enumerate(keys):
        ax.bar(x + (i - (len(keys) - 1) / 2) * width, series[k], width, label=LABEL.get(k, k), color=COLORS.get(k, FG))
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=15, ha="right")
    ax.set_ylabel(ylabel)
    ax.set_title(title, pad=36)
    if log:
        ax.set_yscale("log")
    if hline is not None:
        ax.axhline(hline, color=PARITY, linestyle="--", linewidth=1)
    if legend_loc == "above":
        legend_above(ax, min(len(keys), 4))
    else:
        ax.legend(loc=legend_loc, frameon=True, facecolor=PANEL, edgecolor=GRID, framealpha=1.0, ncol=min(len(keys), 4))
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, fname)


def perft_charts() -> None:
    labels_order = []
    seen = []
    for j in perft_jobs():
        if j["label"] not in seen:
            seen.append(j["label"])
            labels_order.append(j["label"])
    engines = ["blood", "cpp", "rust", "stockfish"]
    series_t = {e: [] for e in engines}
    series_same = {"cpp": [], "rust": []}
    series_sf = {"stockfish": []}
    nice = []
    for lab in labels_order:
        b = job(lab, "blood")
        nice.append(f"{lab}\nd{b['depth']}")
        for e in engines:
            series_t[e].append(job(lab, e)["wall_s"]["median"])
        for e in ("cpp", "rust"):
            series_same[e].append(speedup(job(lab, e), b))
        series_sf["stockfish"].append(speedup(job(lab, "stockfish"), b))
    grouped_bars("Perft wall time (pinned core, median of 5)", "seconds", nice, series_t, "perft_times.png", log=True)
    grouped_bars(
        "Same-algorithm perft speedup  (>1 = Blood faster)",
        "peer / Blood",
        nice,
        series_same,
        "perft_speedup_ports.png",
        hline=1.0,
    )
    grouped_bars(
        "Perft vs Stockfish 19  (reference, not same algorithm)",
        "SF / Blood wall time  (>1 Blood faster)",
        nice,
        series_sf,
        "perft_vs_stockfish.png",
        hline=1.0,
    )


def search_charts() -> None:
    by = RESULTS.get("search") or {}
    if not by or isinstance(by, list):
        return
    labels = [f"{by.get('blood', {}).get('n_positions', '?')} pos d{by.get('blood', {}).get('target_depth', '?')}"]
    walls = {e: [by[e]["total_wall_s"]["median"]] for e in ("blood", "cpp", "rust", "stockfish") if e in by}
    nps = {e: [by[e]["nps"]["median"] / 1e6] for e in ("blood", "cpp", "rust", "stockfish") if e in by}
    grouped_bars("Search suite total time (TT cleared each position)", "median seconds", labels, walls, "search_ttd.png")
    grouped_bars(
        "Search suite NPS (not like-for-like vs Stockfish)",
        "million nps (median)",
        labels,
        nps,
        "search_nps.png",
    )
    same = {"cpp": [], "rust": []}
    if "blood" in by:
        b = by["blood"]["total_wall_s"]["median"]
        for e in same:
            if e in by and b:
                same[e] = [by[e]["total_wall_s"]["median"] / b]
        grouped_bars(
            "Same-algorithm search suite speedup  (>1 Blood faster)",
            "peer / Blood",
            labels,
            same,
            "search_speedup_ports.png",
            hline=1.0,
        )


def startup_rss_size() -> None:
    st = RESULTS.get("startup") or {}
    labels = [LABEL[k] for k in ("blood", "cpp", "rust", "stockfish") if k in st]
    vals = [st[k]["median"] * 1000 for k in ("blood", "cpp", "rust", "stockfish") if k in st]
    cols = [COLORS[k] for k in ("blood", "cpp", "rust", "stockfish") if k in st]
    fig, ax = plt.subplots(figsize=(8.4, 4.8))
    ax.bar(labels, vals, color=cols)
    ax.set_ylabel("median ms")
    ax.set_title("UCI startup (uci + isready + quit)")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "startup.png")

    rss = RESULTS.get("rss") or {}
    labels, vals, cols = [], [], []
    for k in ("blood", "cpp", "rust", "stockfish"):
        if k in rss:
            labels.append(LABEL[k])
            vals.append(rss[k]["rss_kib"] / 1024.0)
            cols.append(COLORS[k])
    fig, ax = plt.subplots(figsize=(8.4, 4.8))
    ax.bar(labels, vals, color=cols)
    ax.set_ylabel("peak VmHWM MiB")
    ax.set_title("Peak RSS during go depth 8 (process-tree VmHWM)")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "rss.png")

    comp = RESULTS.get("compile") or {}
    labels, sizes, builds = [], [], []
    cols = []
    for k in ("blood", "cpp", "rust"):
        if k in comp:
            labels.append(LABEL[k])
            sizes.append(comp[k]["bytes"] / 1024.0)
            builds.append(comp[k]["seconds"])
            cols.append(COLORS[k])
    fig, ax = plt.subplots(figsize=(8.4, 4.8))
    ax.bar(labels, sizes, color=cols)
    ax.set_ylabel("KiB")
    ax.set_title("Release binary size")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "binary_size.png")
    fig, ax = plt.subplots(figsize=(8.4, 4.8))
    ax.bar(labels, builds, color=cols)
    ax.set_ylabel("seconds")
    ax.set_title("Clean release build (caches removed)")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "build_time.png")
    incr_labels, incr_vals, incr_cols = [], [], []
    for k in ("blood", "cpp", "rust"):
        key = f"{k}_incremental"
        if key in comp:
            incr_labels.append(LABEL[k])
            incr_vals.append(comp[key]["seconds"])
            incr_cols.append(COLORS[k])
    if incr_labels:
        fig, ax = plt.subplots(figsize=(8.4, 4.8))
        ax.bar(incr_labels, incr_vals, color=incr_cols)
        ax.set_ylabel("seconds")
        ax.set_title("Incremental rebuild (cache kept)")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        save(fig, "build_time_incremental.png")


def tactics_chart() -> None:
    t = RESULTS.get("tactics") or {}
    labels, vals, cols = [], [], []
    for k, col in (("blood", COLORS["blood"]), ("stockfish", COLORS["stockfish"])):
        if k in t:
            labels.append(LABEL[k])
            vals.append(100.0 * t[k]["rate"])
            cols.append(col)
    if not labels:
        return
    fig, ax = plt.subplots(figsize=(8.4, 4.8))
    ax.bar(labels, vals, color=cols)
    ax.set_ylim(0, 100)
    ax.set_ylabel("% solved")
    ax.set_title(f"WAC 300 at {t.get('blood', t[next(iter(t))])['movetime_ms']} ms / position")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "tactics.png")


def match_label(m: dict) -> str:
    phase = m.get("phase") or ""
    opp = m.get("opponent") or m.get("name")
    n = m.get("games") or 0
    tag = " scout" if phase == "scout" else ""
    return f"{opp}{tag} n={n}"


def match_charts() -> None:
    matches = RESULTS.get("matches") or []
    if not matches:
        return
    elo_names, elo, err = [], [], []
    names, w, d, l = [], [], [], []
    for m in matches:
        names.append(match_label(m))
        w.append(m.get("wins") or 0)
        d.append(m.get("draws") or 0)
        l.append(m.get("losses") or 0)
        ev = m.get("elo_diff")
        if ev is None:
            continue
        elo_names.append(match_label(m))
        elo.append(ev)
        err.append(m.get("elo_err_95") or 0)
    if elo_names:
        fig, ax = plt.subplots(figsize=(10.4, 5.4))
        y = np.arange(len(elo_names))
        cols = [WIN if e > 5 else LOSS if e < -5 else PARITY for e in elo]
        ax.barh(y, elo, xerr=err, color=cols, ecolor=MUTED, capsize=4)
        ax.set_yticks(y)
        ax.set_yticklabels(elo_names)
        ax.axvline(0, color=PARITY, linestyle="--")
        ax.set_xlabel("Elo difference vs opponent (fastchess, 95% bars)")
        ax.set_title("Match Elo at this time control  ·  not FIDE / CCRL")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        save(fig, "match_elo.png")
        fig, ax = plt.subplots(figsize=(10.4, 5.4))
        x = np.arange(len(names))
        ax.bar(x - 0.25, w, 0.25, label="W", color=WIN)
        ax.bar(x, d, 0.25, label="D", color=PARITY)
        ax.bar(x + 0.25, l, 0.25, label="L", color=LOSS)
        ax.set_xticks(x)
        ax.set_xticklabels(names, rotation=15, ha="right")
        ax.set_ylabel("games")
        ax.set_title("W / D / L", pad=36)
        legend_above(ax, 3)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        save(fig, "match_wdl.png")


def summary_card() -> None:
    fig = plt.figure(figsize=(16, 9), dpi=100)
    fig.patch.set_facecolor(BG)
    fig.suptitle("blood-chess  ·  Blood 0.0.28  ·  experiment, not Stockfish", color=FG, fontsize=16, x=0.04, ha="left", y=0.98)

    labs, rc, rr = [], [], []
    seen = []
    for j in perft_jobs():
        if j["label"] not in seen and j["engine"] == "blood":
            seen.append(j["label"])
            labs.append(j["label"])
            b = job(j["label"], "blood")
            rc.append(speedup(job(j["label"], "cpp"), b))
            rr.append(speedup(job(j["label"], "rust"), b))
    ax1 = fig.add_axes([0.06, 0.54, 0.40, 0.32])
    x = np.arange(len(labs))
    ax1.bar(x - 0.18, rc, 0.36, color=COLORS["cpp"], label="vs C++")
    ax1.bar(x + 0.18, rr, 0.36, color=COLORS["rust"], label="vs Rust")
    ax1.axhline(1.0, color=PARITY, linestyle="--", linewidth=1)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labs, rotation=20, ha="right", fontsize=8)
    ax1.set_ylabel("peer / Blood")
    ax1.set_title("Perft speedup  ·  >1 Blood faster", fontsize=12, pad=22)
    ax1.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.02),
        ncol=2,
        frameon=True,
        facecolor=PANEL,
        edgecolor=GRID,
        framealpha=1.0,
        fontsize=8,
        borderaxespad=0,
    )
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    search = RESULTS.get("search") or {}
    ax2 = fig.add_axes([0.54, 0.56, 0.40, 0.36])
    names, vals, cols = [], [], []
    if "blood" in search:
        bt = search["blood"]["total_wall_s"]["median"]
        for k, col in (("cpp", COLORS["cpp"]), ("rust", COLORS["rust"])):
            if k in search:
                names.append(LABEL[k])
                vals.append(search[k]["total_wall_s"]["median"] / bt if bt else 0)
                cols.append(col)
        ax2.bar(names, vals, color=cols)
        ax2.axhline(1.0, color=PARITY, linestyle="--", linewidth=1)
    ax2.set_ylabel("peer / Blood")
    ax2.set_title("Search suite speedup  ·  >1 Blood faster", fontsize=12)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    matches = [m for m in (RESULTS.get("matches") or []) if m.get("phase") != "scout"]
    if not matches:
        matches = RESULTS.get("matches") or []
    ax3 = fig.add_axes([0.16, 0.08, 0.80, 0.38])
    names, scores, err, ns = [], [], [], []
    for m in matches:
        n = m.get("games") or 0
        if n <= 0:
            continue
        names.append(match_label(m))
        sc = m.get("score")
        if sc is None:
            w, d, l = m.get("wins") or 0, m.get("draws") or 0, m.get("losses") or 0
            sc = (w + 0.5 * d) / n if n else 0
        scores.append(sc)
        ns.append(n)
        if 0 < sc < 1 and n:
            err.append(1.96 * math.sqrt(sc * (1.0 - sc) / n))
        else:
            err.append(0)
    y = np.arange(len(names))
    cols = [WIN if s > 0.55 else LOSS if s < 0.45 else PARITY for s in scores]
    ax3.barh(y, scores, xerr=err, color=cols, ecolor=MUTED, capsize=3)
    ax3.set_yticks(y)
    ax3.set_yticklabels(names)
    ax3.axvline(0.5, color=PARITY, linestyle="--")
    ax3.set_xlim(0, 1.18)
    for i, s in enumerate(scores):
        label = f"{s:.3f}  ({ns[i]} games)"
        if s == 0:
            label = f"0/{ns[i]}"
        ax3.text(min(max(s, 0.02) + 0.03 + (err[i] if i < len(err) else 0), 1.02), i, label, va="center", fontsize=8, color=FG)
    ax3.set_xlabel("score (W+½D)/N  ·  95% bars  ·  not FIDE")
    ax3.set_title("Match score by opponent (5+0.05, 8moves_v3)", fontsize=12)
    ax3.spines["top"].set_visible(False)
    ax3.spines["right"].set_visible(False)
    CHARTS.mkdir(parents=True, exist_ok=True)
    fig.savefig(CHARTS / "summary-card.png", dpi=100, facecolor=BG)
    plt.close(fig)
    print("wrote", CHARTS / "summary-card.png")


def main() -> None:
    style()
    perft_charts()
    search_charts()
    startup_rss_size()
    tactics_chart()
    match_charts()
    summary_card()
    print("charts in", CHARTS)


if __name__ == "__main__":
    main()
