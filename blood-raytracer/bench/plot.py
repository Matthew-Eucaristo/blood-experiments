#!/usr/bin/env python3
"""Dark-theme charts for blood-raytracer from bench/results.json."""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

BENCH = Path(__file__).resolve().parent
ROOT = BENCH.parent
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
    "go": "#e0af68",
    "python": "#bb9af7",
}
LANGS = ["blood", "cpp", "rust", "go"]
LABEL = {"blood": "Blood", "cpp": "C++", "rust": "Rust", "go": "Go", "python": "Python"}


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
            "axes.labelsize": 11,
            "legend.facecolor": PANEL,
            "legend.edgecolor": GRID,
            "legend.labelcolor": FG,
            "axes.grid": True,
            "grid.color": GRID,
            "grid.linewidth": 0.6,
            "axes.titleweight": "semibold",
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


def jobs(group: str | None = None, **kw) -> list[dict]:
    out = []
    for j in RESULTS["jobs"]:
        if group is not None and j.get("group") != group:
            continue
        if any(j.get(k) != v for k, v in kw.items()):
            continue
        out.append(j)
    return out


def grouped_bars(title, ylabel, labels, series, fname, hline=None, log=False):
    fig, ax = plt.subplots(figsize=(11.2, 5.6))
    x = np.arange(len(labels))
    langs = [k for k in series if k in COLORS]
    width = 0.8 / max(len(langs), 1)
    for i, lang in enumerate(langs):
        ax.bar(
            x + (i - (len(langs) - 1) / 2) * width,
            series[lang],
            width,
            label=LABEL[lang],
            color=COLORS[lang],
        )
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=12, ha="right")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    if log:
        ax.set_yscale("log")
    if hline is not None:
        ax.axhline(hline, color=PARITY, linestyle="--", linewidth=1)
    ax.legend(loc="upper right", frameon=False, ncol=min(len(langs), 4))
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, fname)


def scene_charts() -> None:
    order = ["three-spheres.brt", "cornell.brt", "scatter.brt", "studio.brt"]
    labels = ["three-spheres\n640×360 spp32", "cornell\n400×400 spp32", "scatter\n640×360 spp16", "studio\n640×360 spp16"]
    series_t = {lang: [] for lang in LANGS}
    series_r = {lang: [] for lang in LANGS}
    series_s = {lang: [] for lang in ["cpp", "rust", "go"]}
    series_rss = {lang: [] for lang in LANGS}
    for scene in order:
        for lang in LANGS:
            hit = jobs("scene", lang=lang, scene=scene)
            if not hit:
                series_t[lang].append(0)
                series_r[lang].append(0)
                series_rss[lang].append(0)
                continue
            series_t[lang].append(hit[0]["median_render_s"])
            series_r[lang].append(hit[0]["median_rays_per_s"] / 1e6)
            series_rss[lang].append(hit[0]["median_rss_kib"] / 1024.0)
        blood = jobs("scene", lang="blood", scene=scene)[0]["median_render_s"]
        for lang in ("cpp", "rust", "go"):
            p = jobs("scene", lang=lang, scene=scene)[0]["median_render_s"]
            series_s[lang].append(p / blood if blood else 0)
    grouped_bars("Render time by scene (1 thread, I/O excluded)", "median seconds", labels, series_t, "times_scenes.png")
    grouped_bars("Throughput by scene (1 thread)", "million rays / s", labels, series_r, "rays_scenes.png")
    grouped_bars(
        "Speedup vs Blood by scene  (>1 = Blood faster)",
        "peer / Blood  render time",
        labels,
        series_s,
        "speedup_scenes.png",
        hline=1.0,
    )
    grouped_bars("Peak RSS by scene (1 thread)", "median MiB", labels, series_rss, "rss_scenes.png")


def resolution_chart() -> None:
    sizes = [(160, 90), (320, 180), (640, 360), (960, 540)]
    fig, ax = plt.subplots(figsize=(10.4, 5.4))
    for lang in LANGS:
        xs, ys = [], []
        for w, h in sizes:
            hit = jobs("resolution", lang=lang, width=w, height=h)
            if hit:
                xs.append(w * h)
                ys.append(hit[0]["median_render_s"])
        ax.plot(xs, ys, marker="o", label=LABEL[lang], color=COLORS[lang])
    ax.set_xscale("log", base=2)
    ax.set_yscale("log")
    ax.set_xlabel("pixels")
    ax.set_ylabel("median render seconds")
    ax.set_title("Resolution sweep  ·  three-spheres  ·  spp=16  ·  1 thread")
    ax.legend(frameon=False)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "resolution_sweep.png")

    fig, ax = plt.subplots(figsize=(10.4, 5.4))
    for lang in LANGS:
        xs, ys = [], []
        for w, h in sizes:
            hit = jobs("resolution", lang=lang, width=w, height=h)
            if hit:
                xs.append(w * h)
                ys.append(hit[0]["median_rays_per_s"] / 1e6)
        ax.plot(xs, ys, marker="o", label=LABEL[lang], color=COLORS[lang])
    ax.set_xscale("log", base=2)
    ax.set_xlabel("pixels")
    ax.set_ylabel("million rays / s")
    ax.set_title("Ray rate vs resolution  ·  three-spheres  ·  spp=16")
    ax.legend(frameon=False)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "resolution_rays.png")


def spp_chart() -> None:
    spps = [4, 16, 64, 128]
    fig, ax = plt.subplots(figsize=(10.4, 5.4))
    for lang in LANGS:
        xs, ys = [], []
        for spp in spps:
            hit = jobs("spp", lang=lang, spp=spp)
            if hit:
                xs.append(spp)
                ys.append(hit[0]["median_render_s"])
        ax.plot(xs, ys, marker="o", label=LABEL[lang], color=COLORS[lang])
    ax.set_xscale("log", base=2)
    ax.set_yscale("log")
    ax.set_xlabel("samples per pixel")
    ax.set_ylabel("median render seconds")
    ax.set_title("SPP sweep  ·  three-spheres 320×180  ·  1 thread")
    ax.legend(frameon=False)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "spp_sweep.png")


def thread_charts() -> None:
    threads = [1, 2, 4]
    labels = ["1", "2", "4"]
    series_t = {lang: [] for lang in LANGS}
    series_e = {lang: [] for lang in LANGS}
    series_sp = {lang: [] for lang in LANGS}
    for th in threads:
        for lang in LANGS:
            hit = jobs("threads", lang=lang, threads=th)
            series_t[lang].append(hit[0]["median_render_s"] if hit else 0)
            series_e[lang].append(100.0 * (hit[0].get("parallel_efficiency") or 0) if hit else 0)
            t1 = jobs("threads", lang=lang, threads=1)[0]["median_render_s"]
            series_sp[lang].append(t1 / hit[0]["median_render_s"] if hit and hit[0]["median_render_s"] else 0)
    grouped_bars(
        "Studio 480×270 spp=16  ·  render time vs threads",
        "median seconds",
        labels,
        series_t,
        "threads_time.png",
    )
    grouped_bars(
        "Parallel scaling  ·  speedup vs 1 thread",
        "speedup",
        labels,
        series_sp,
        "threads_speedup.png",
        hline=None,
    )
    fig, ax = plt.subplots(figsize=(10.4, 5.4))
    x = np.arange(len(labels))
    width = 0.18
    for i, lang in enumerate(LANGS):
        ax.bar(x + (i - 1.5) * width, series_e[lang], width, label=LABEL[lang], color=COLORS[lang])
    ax.axhline(100, color=PARITY, linestyle="--", linewidth=1)
    ax.set_xticks(x)
    ax.set_xticklabels(["1 thread", "2 threads", "4 threads"])
    ax.set_ylabel("efficiency %  (speedup / N)")
    ax.set_title("Parallel efficiency  ·  studio 480×270 spp=16")
    ax.set_ylim(0, 120)
    ax.legend(frameon=False, ncol=4)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "threads_efficiency.png")


def binary_size() -> None:
    comp = RESULTS["compile"]
    langs = ["blood", "cpp", "rust", "go"]
    fig, ax = plt.subplots(figsize=(8.8, 5.0))
    sizes = [comp[l]["bytes"] / 1024.0 for l in langs]
    ax.bar([LABEL[l] for l in langs], sizes, color=[COLORS[l] for l in langs])
    ax.set_ylabel("KiB")
    ax.set_title("Release binary size (unstripped)")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "binary_size.png")


def python_chart() -> None:
    rows = jobs("python_small")
    if not rows:
        return
    labels, vals, cols = [], [], []
    for lang in ["blood", "cpp", "rust", "go", "python"]:
        hit = [r for r in rows if r["lang"] == lang]
        if not hit:
            continue
        labels.append(LABEL[lang])
        vals.append(hit[0]["median_render_s"])
        cols.append(COLORS[lang])
    fig, ax = plt.subplots(figsize=(8.8, 5.0))
    ax.bar(labels, vals, color=cols)
    ax.set_yscale("log")
    ax.set_ylabel("median render seconds")
    ax.set_title("Python vs compiled  ·  three-spheres 64×36 spp=2")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "python_small.png")


def cpu_chart() -> None:
    order = ["three-spheres.brt", "cornell.brt", "scatter.brt", "studio.brt"]
    labels = ["three-spheres", "cornell", "scatter", "studio"]
    series = {lang: [] for lang in LANGS}
    for scene in order:
        for lang in LANGS:
            hit = jobs("scene", lang=lang, scene=scene)
            series[lang].append(hit[0]["median_cpu_s"] if hit else 0)
    grouped_bars("CPU time (user+sys) by scene, 1 thread", "median CPU seconds", labels, series, "cpu_scenes.png")


def summary_card() -> None:
    """1600×900 card: four-scene geomeans and per-scene range. Exact pixel size."""
    fig = plt.figure(figsize=(16, 9), dpi=100)
    fig.patch.set_facecolor(BG)

    img_w, text_x = 0.52, 0.52
    render_path = ROOT / "renders" / "studio-1600x900.jpg"
    if not render_path.exists():
        render_path = ROOT / "renders" / "studio.jpg"
    if render_path.exists():
        img = np.array(Image.open(render_path).convert("RGB"))
        ax_img = fig.add_axes([0.0, 0.0, img_w, 1.0])
        ih, iw = img.shape[:2]
        crop_w = max(1, int(round(ih * (img_w * 16.0 / 9.0))))
        crop_w = min(crop_w, iw)
        x0 = max(0, (iw - crop_w) // 2)
        ax_img.imshow(img[:, x0 : x0 + crop_w], aspect="auto")
        ax_img.set_xlim(0, crop_w - 1)
        ax_img.set_ylim(ih - 1, 0)
        ax_img.axis("off")
        ax_img.set_clip_on(True)
    else:
        fig.text(0.08, 0.5, "renders/studio.jpg missing", color=LOSS, fontsize=18)

    ax_text = fig.add_axes([text_x, 0.0, 1.0 - text_x, 1.0])
    ax_text.set_facecolor(BG)
    ax_text.set_xlim(0, 1)
    ax_text.set_ylim(0, 1)
    ax_text.axis("off")

    scenes = ["three-spheres.brt", "cornell.brt", "scatter.brt", "studio.brt"]
    geos = {}
    ranges = {}
    for lang in ("cpp", "rust", "go"):
        ratios = []
        for scene in scenes:
            b = jobs("scene", lang="blood", scene=scene)
            p = jobs("scene", lang=lang, scene=scene)
            if not b or not p:
                continue
            ratios.append(p[0]["median_render_s"] / b[0]["median_render_s"])
        if not ratios:
            geos[lang] = 0.0
            ranges[lang] = (0.0, 0.0)
            continue
        geos[lang] = math.exp(sum(math.log(r) for r in ratios) / len(ratios))
        ranges[lang] = (min(ratios), max(ratios))

    ax_text.text(0.08, 0.91, "blood-raytracer", fontsize=30, color=COLORS["blood"], weight="bold", transform=ax_text.transAxes)
    ax_text.text(
        0.08,
        0.845,
        "Blood 0.0.26  ·  same algorithm in C++ / Rust / Go",
        fontsize=12,
        color=MUTED,
        transform=ax_text.transAxes,
    )
    ax_text.text(
        0.08,
        0.79,
        "Four-scene geometric mean  ·  1 thread  ·  >1 Blood faster",
        fontsize=13,
        color=FG,
        transform=ax_text.transAxes,
    )

    cards = [
        ("vs C++", geos.get("cpp", 0), ranges.get("cpp", (0, 0)), COLORS["cpp"]),
        ("vs Rust", geos.get("rust", 0), ranges.get("rust", (0, 0)), COLORS["rust"]),
        ("vs Go", geos.get("go", 0), ranges.get("go", (0, 0)), COLORS["go"]),
    ]
    y0 = 0.68
    for i, (title, geo, (lo, hi), col) in enumerate(cards):
        y = y0 - i * 0.155
        ax_text.text(0.08, y, title, fontsize=15, color=MUTED, transform=ax_text.transAxes)
        ax_text.text(0.08, y - 0.055, f"{geo:.3f}×", fontsize=34, color=col, weight="bold", transform=ax_text.transAxes)
        ax_text.text(0.55, y - 0.038, f"range {lo:.3f}–{hi:.3f}", fontsize=14, color=MUTED, transform=ax_text.transAxes)

    ax_text.text(
        0.08,
        0.07,
        "Speedup is peer median / Blood median render time.\n"
        "Win ≥ 1.05  ·  tie 0.95–1.05  ·  loss ≤ 0.95\n"
        "I/O excluded. Same RNG, BVH, f64, scenes. 4-core Xeon guest.",
        fontsize=12,
        color=MUTED,
        linespacing=1.45,
        va="bottom",
        transform=ax_text.transAxes,
    )
    CHARTS.mkdir(parents=True, exist_ok=True)
    fig.savefig(CHARTS / "summary-card.png", dpi=100, facecolor=BG)
    plt.close(fig)
    print("wrote", CHARTS / "summary-card.png")


def overview_mini() -> None:
    """Geomean speedup across the four 1-thread scene jobs."""
    peers = ["cpp", "rust", "go"]
    geos = {}
    for lang in peers:
        ratios = []
        for scene in ("three-spheres.brt", "cornell.brt", "scatter.brt", "studio.brt"):
            b = jobs("scene", lang="blood", scene=scene)[0]["median_render_s"]
            p = jobs("scene", lang=lang, scene=scene)[0]["median_render_s"]
            ratios.append(p / b)
        geos[lang] = math.exp(sum(math.log(r) for r in ratios) / len(ratios))
    fig, ax = plt.subplots(figsize=(8.4, 4.8))
    names = [LABEL[p] for p in peers]
    vals = [geos[p] for p in peers]
    ax.bar(names, vals, color=[COLORS[p] for p in peers])
    ax.axhline(1.0, color=PARITY, linestyle="--", linewidth=1)
    ax.set_ylabel("geomean  peer / Blood")
    ax.set_title("Four-scene geometric mean  ·  1 thread  ·  >1 Blood faster")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    save(fig, "geomean_scenes.png")


def main() -> None:
    style()
    scene_charts()
    resolution_chart()
    spp_chart()
    thread_charts()
    binary_size()
    python_chart()
    cpu_chart()
    overview_mini()
    summary_card()
    print("charts in", CHARTS)


if __name__ == "__main__":
    main()
