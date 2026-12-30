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


def grouped_bars(title, ylabel, labels, series, fname, hline=None, log=False):
    fig, ax = plt.subplots(figsize=(11.2, 5.6))
    x = np.arange(len(labels))
    keys = [k for k in series if series[k]]
    width = 0.8 / max(len(keys), 1)
    for i, k in enumerate(keys):
        ax.bar(x + (i - (len(keys) - 1) / 2) * width, series[k], width, label=LABEL.get(k, k), color=COLORS.get(k, FG))
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=15, ha="right")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    if log:
        ax.set_yscale("log")
    if hline is not None:
        ax.axhline(hline, color=PARITY, linestyle="--", linewidth=1)
    ax.legend(loc="best", frameon=False, ncol=min(len(keys), 4))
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
    rows = RESULTS.get("search") or []
    if not rows:
        return
    labels, walls, nps = [], {"blood": [], "cpp": [], "rust": [], "stockfish": []}, {"blood": [], "cpp": [], "rust": [], "stockfish": []}
    by = {}
    for r in rows:
        by[r["engine"]] = r
    labels = ["startpos depth 8"]
    for e in walls:
        if e in by:
            walls[e] = [by[e]["wall_s"]["median"]]
            nps[e] = [by[e]["nps"]["median"] / 1e6]
    grouped_bars("Time to depth 8 (startpos)", "median seconds", labels, walls, "search_ttd.png")
    grouped_bars(
        "Nodes/second (not like-for-like vs Stockfish)",
        "million nps (median)",
        labels,
        nps,
        "search_nps.png",
    )
    same = {"cpp": [], "rust": []}
    if "blood" in by:
        b = by["blood"]["wall_s"]["median"]
        for e in same:
            if e in by and b:
                same[e] = [by[e]["wall_s"]["median"] / b]
        grouped_bars(
            "Same-algorithm search kernel speedup  (>1 Blood faster)",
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
    ax.set_title("Peak RSS during go depth 6 (child /proc status)")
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
    ax.set_title("Release build time (package rebuild)")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "build_time.png")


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
    ax.set_title(f"Tactical suite at {t.get('blood', t[next(iter(t))])['movetime_ms']} ms / position")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "tactics.png")


def match_charts() -> None:
    matches = RESULTS.get("matches") or []
    if not matches:
        return
    elo_names, elo, err = [], [], []
    names, w, d, l = [], [], [], []
    for m in matches:
        names.append(m.get("opponent") or m.get("name"))
        w.append(m.get("wins") or 0)
        d.append(m.get("draws") or 0)
        l.append(m.get("losses") or 0)
        ev = m.get("elo_diff")
        if ev is None:
            continue
        elo_names.append(m.get("opponent") or m.get("name"))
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
        ax.set_title("W / D / L")
        ax.legend(frameon=False)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        save(fig, "match_wdl.png")


def summary_card() -> None:
    fig = plt.figure(figsize=(16, 9), dpi=100)
    fig.patch.set_facecolor(BG)
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ax.set_facecolor(BG)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.06, 0.90, "blood-chess", fontsize=36, color=COLORS["blood"], weight="bold")
    ax.text(0.06, 0.83, "Blood 0.0.28  ·  from-scratch UCI engine  ·  experiment, not Stockfish", fontsize=14, color=MUTED)

    # same-alg geomean
    labs = []
    ratios_cpp, ratios_rs = [], []
    seen = []
    for j in perft_jobs():
        if j["label"] not in seen:
            seen.append(j["label"])
            labs.append(j["label"])
            b = job(j["label"], "blood")
            ratios_cpp.append(speedup(job(j["label"], "cpp"), b))
            ratios_rs.append(speedup(job(j["label"], "rust"), b))
    def geo(xs):
        xs = [x for x in xs if x > 0]
        return math.exp(sum(math.log(x) for x in xs) / len(xs)) if xs else float("nan")

    gcpp, grs = geo(ratios_cpp), geo(ratios_rs)
    ax.text(0.06, 0.72, "Same-algorithm perft geomean  ·  >1 Blood faster", fontsize=14, color=FG)
    ax.text(0.06, 0.60, f"{gcpp:.3f}×", fontsize=40, color=COLORS["cpp"], weight="bold")
    ax.text(0.06, 0.54, "vs C++ port", fontsize=14, color=MUTED)
    ax.text(0.38, 0.60, f"{grs:.3f}×", fontsize=40, color=COLORS["rust"], weight="bold")
    ax.text(0.38, 0.54, "vs Rust port", fontsize=14, color=MUTED)

    matches = RESULTS.get("matches") or []
    ax.text(0.06, 0.44, "Matches (Stockfish UCI_Elo, this TC only — not FIDE)", fontsize=14, color=FG)
    y = 0.37
    for m in matches[:5]:
        name = m.get("opponent") or m.get("name")
        elo = m.get("elo_diff")
        err = m.get("elo_err_95")
        wdl = f"{m.get('wins', '?')}-{m.get('draws', '?')}-{m.get('losses', '?')}"
        if elo is None:
            line = f"{name}: {wdl}"
        else:
            line = f"{name}: {elo:+.0f} ± {err:.0f}   {wdl}"
        ax.text(0.06, y, line, fontsize=15, color=FG if (elo or 0) >= 0 else LOSS)
        y -= 0.048
    ax.text(
        0.06,
        0.04,
        "Bulk-count leaves in Blood/C++/Rust. Pin + warmup + 5 reps. ±5% is a tie.\n"
        "NPS vs Stockfish is not a like-for-like comparison.",
        fontsize=12,
        color=MUTED,
        va="bottom",
        linespacing=1.45,
    )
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
