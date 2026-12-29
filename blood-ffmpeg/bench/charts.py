#!/usr/bin/env python3
"""Render dark-friendly benchmark charts from bench/results.json."""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "bench" / "results.json").read_text())
OUT = ROOT / "bench" / "charts"
OUT.mkdir(parents=True, exist_ok=True)

BG = "#111418"
FG = "#E8EEF4"
MUTED = "#9AA7B5"
GRID = "#2A333D"
BLOOD = "#3DDC97"
FF = "#4C8DFF"
FF1 = "#F0A202"
LOSS = "#FF6B6B"
WIN = "#3DDC97"

plt.rcParams.update(
    {
        "figure.facecolor": BG,
        "axes.facecolor": BG,
        "savefig.facecolor": BG,
        "text.color": FG,
        "axes.labelcolor": FG,
        "xtick.color": FG,
        "ytick.color": FG,
        "axes.edgecolor": GRID,
        "axes.titleweight": "semibold",
        "font.size": 10,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
    }
)


def timing():
    return [r for r in DATA["timing"] if "blood_median_s" in r]


def primary(tier: str):
    return [r for r in timing() if r["tier"] == tier]


def save(fig, name: str) -> None:
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=140)
    plt.close(fig)


def chart_speedup(tier: str) -> None:
    rows = primary(tier)
    names = [r["name"] for r in rows]
    speedup = [r["ffmpeg_median_s"] / r["blood_median_s"] for r in rows]
    colors = [WIN if s >= 1 else LOSS for s in speedup]
    fig, ax = plt.subplots(figsize=(12, 6.2))
    y = np.arange(len(names))
    ax.barh(y, speedup, color=colors)
    ax.axvline(1.0, color=FG, linewidth=1, linestyle="--")
    ax.set_yticks(y)
    ax.set_yticklabels(names, fontsize=8)
    ax.set_xscale("log")
    ax.set_xlabel("speedup vs FFmpeg default  (FFmpeg time / blood-ffmpeg time)")
    ax.set_title(f"{tier}: speedup ratio  (>1 = blood-ffmpeg faster)")
    ax.invert_yaxis()
    save(fig, f"speedup_{tier}.png")


def chart_startup() -> None:
    st = DATA["startup"]["stats"]
    labels = list(st)
    vals = [st[k]["median_s"] * 1000 for k in labels]
    fig, ax = plt.subplots(figsize=(8.5, 4.8))
    colors = [BLOOD if "blood" in k or "bf" in k else FF for k in labels]
    ax.bar(labels, vals, color=colors)
    ax.set_ylabel("median wall time (ms)")
    ax.set_title("Process startup: version/help, 20 runs")
    ax.tick_params(axis="x", rotation=20)
    save(fig, "startup.png")


def chart_batch() -> None:
    b = DATA["batch"]
    labels = ["blood seq", "blood par", "ffmpeg seq", "ffmpeg par", "ffmpeg1 seq", "ffmpeg1 par"]
    keys = ["blood_seq", "blood_par", "ffmpeg_seq", "ffmpeg_par", "ffmpeg1_seq", "ffmpeg1_par"]
    vals = [b[k]["files_per_s"] for k in keys]
    colors = [BLOOD, BLOOD, FF, FF, FF1, FF1]
    fig, ax = plt.subplots(figsize=(9.5, 5))
    ax.bar(labels, vals, color=colors)
    ax.set_ylabel("files / second")
    ax.set_title("Batch: 500 short WAV copies, sequential vs parallel")
    ax.tick_params(axis="x", rotation=20)
    save(fig, "batch_throughput.png")


def chart_scaling() -> None:
    fig, ax = plt.subplots(figsize=(9.5, 5.4))
    for name, color in (("wav_copy", BLOOD), ("flac_encode", "#7C5CFF"), ("flac_decode", "#F0A202"), ("scale_bicubic", "#FF6B6B")):
        xs, ys, yf = [], [], []
        for tier in ("light", "medium", "heavy"):
            row = next((r for r in primary(tier) if r["name"] == name), None)
            if not row:
                continue
            xs.append(row["input_bytes"] / (1024 * 1024))
            ys.append(row["blood_median_s"])
            yf.append(row["ffmpeg_median_s"])
        if xs:
            ax.plot(xs, ys, marker="o", color=color, label=f"{name} blood")
            ax.plot(xs, yf, marker="x", linestyle="--", color=color, alpha=0.7, label=f"{name} ffmpeg")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("input size (MiB)")
    ax.set_ylabel("median wall time (s)")
    ax.set_title("Scaling with input size")
    ax.legend(fontsize=7, ncol=2, facecolor=BG, edgecolor=GRID, labelcolor=FG)
    save(fig, "scaling.png")


def chart_memory() -> None:
    rows = primary("heavy")
    names = [r["name"] for r in rows]
    b = [r["blood_rss_kib"] / 1024 for r in rows]
    f = [r["ffmpeg_rss_kib"] / 1024 for r in rows]
    x = np.arange(len(names))
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.bar(x - 0.18, b, 0.36, color=BLOOD, label="blood-ffmpeg")
    ax.bar(x + 0.18, f, 0.36, color=FF, label="ffmpeg")
    ax.set_xticks(x)
    ax.set_xticklabels(names, rotation=70, ha="right", fontsize=7)
    ax.set_ylabel("peak RSS (MiB)")
    ax.set_title("Heavy tier peak memory")
    ax.legend(facecolor=BG, edgecolor=GRID, labelcolor=FG)
    save(fig, "memory_heavy.png")


def chart_sizes() -> None:
    rows = [r for r in timing() if r["tier"] in ("light", "medium", "heavy") and r["name"] in ("flac_encode", "png_encode") and "blood_out_bytes" in r]
    labels = [f"{r['tier']}\n{r['name']}" for r in rows]
    b = [r["blood_out_bytes"] / 1024 for r in rows]
    f = [r["ffmpeg_out_bytes"] / 1024 for r in rows]
    x = np.arange(len(labels))
    fig, ax = plt.subplots(figsize=(10, 5.2))
    ax.bar(x - 0.18, b, 0.36, color=BLOOD, label="blood-ffmpeg")
    ax.bar(x + 0.18, f, 0.36, color=FF, label="ffmpeg")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8)
    ax.set_ylabel("output size (KiB)")
    ax.set_title("Compressed output size (smaller is better)")
    ax.legend(facecolor=BG, edgecolor=GRID, labelcolor=FG)
    save(fig, "output_size.png")


def chart_heatmap() -> None:
    corr = [c for c in DATA["correctness"] if c.get("tier") in ("light", "medium", "heavy") and not str(c.get("name", "")).startswith("content_")]
    names = []
    for r in corr:
        if r["name"] not in names:
            names.append(r["name"])
    tiers = ["light", "medium", "heavy"]
    mat = np.zeros((len(names), len(tiers)))
    for i, name in enumerate(names):
        for j, tier in enumerate(tiers):
            row = next((c for c in corr if c["name"] == name and c["tier"] == tier), None)
            if row is None:
                mat[i, j] = np.nan
            elif row.get("bitexact") is True or row.get("psnr") == 99.0 or row.get("maxdiff") == 0:
                mat[i, j] = 1.0
            elif row.get("ok"):
                mat[i, j] = 0.6
            else:
                mat[i, j] = 0.0
    fig, ax = plt.subplots(figsize=(6.8, 12))
    im = ax.imshow(mat, aspect="auto", cmap="RdYlGn", vmin=0, vmax=1)
    ax.set_xticks(range(len(tiers)))
    ax.set_xticklabels(tiers)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names, fontsize=7)
    ax.set_title("Correctness: 1 bit-exact, 0.6 pass with tolerance, 0 fail")
    fig.colorbar(im, ax=ax, fraction=0.046)
    save(fig, "correctness_heatmap.png")


def chart_times(tier: str) -> None:
    rows = primary(tier)
    names = [r["name"] for r in rows]
    x = np.arange(len(names))
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.bar(x - 0.25, [r["blood_median_s"] for r in rows], 0.25, color=BLOOD, label="blood")
    ax.bar(x, [r["ffmpeg_median_s"] for r in rows], 0.25, color=FF, label="ffmpeg")
    ax.bar(x + 0.25, [r["ffmpeg1_median_s"] for r in rows], 0.25, color=FF1, label="ffmpeg -threads 1")
    ax.set_yscale("log")
    ax.set_xticks(x)
    ax.set_xticklabels(names, rotation=70, ha="right", fontsize=7)
    ax.set_ylabel("median wall time (s, log)")
    ax.set_title(f"{tier}: median wall time")
    ax.legend(facecolor=BG, edgecolor=GRID, labelcolor=FG)
    save(fig, f"times_{tier}.png")


def chart_cpu() -> None:
    rows = primary("heavy")
    names = [r["name"] for r in rows]
    x = np.arange(len(names))
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.bar(x - 0.18, [r.get("blood_cpu_s") or 0 for r in rows], 0.36, color=BLOOD, label="blood-ffmpeg")
    ax.bar(x + 0.18, [r.get("ffmpeg_cpu_s") or 0 for r in rows], 0.36, color=FF, label="ffmpeg")
    ax.set_xticks(x)
    ax.set_xticklabels(names, rotation=70, ha="right", fontsize=7)
    ax.set_ylabel("CPU time (s, user+sys)")
    ax.set_title("Heavy tier CPU time from /usr/bin/time -v")
    ax.legend(facecolor=BG, edgecolor=GRID, labelcolor=FG)
    save(fig, "cpu_heavy.png")


def chart_extras() -> None:
    rows = [r for r in timing() if r["tier"] in ("heavy_extra", "heavy60")]
    if not rows:
        return
    names = [f"{r['tier']}:{r['name']}" for r in rows]
    speedup = [r["ffmpeg_median_s"] / r["blood_median_s"] for r in rows]
    colors = [WIN if s >= 1 else LOSS for s in speedup]
    fig, ax = plt.subplots(figsize=(11, 5.6))
    y = np.arange(len(names))
    ax.barh(y, speedup, color=colors)
    ax.axvline(1.0, color=FG, linewidth=1, linestyle="--")
    ax.set_yticks(y)
    ax.set_yticklabels(names, fontsize=8)
    ax.set_xscale("log")
    ax.set_xlabel("speedup vs FFmpeg default")
    ax.set_title("8K / 4K extras and 60-minute audio")
    ax.invert_yaxis()
    save(fig, "speedup_extras.png")


def chart_batch_both() -> None:
    fig, ax = plt.subplots(figsize=(10, 5.2))
    labels = []
    vals = []
    colors = []
    for batch_name, block in (("500", DATA.get("batch") or {}), ("1000", DATA.get("batch1000") or {})):
        for key, color in (
            ("blood_seq", BLOOD),
            ("blood_par", BLOOD),
            ("ffmpeg_seq", FF),
            ("ffmpeg_par", FF),
            ("ffmpeg1_seq", FF1),
            ("ffmpeg1_par", FF1),
        ):
            rec = block.get(key)
            if not isinstance(rec, dict):
                continue
            labels.append(f"{batch_name} {key.replace('_', ' ')}")
            vals.append(rec["files_per_s"])
            colors.append(color)
    ax.bar(labels, vals, color=colors)
    ax.set_ylabel("files / second (median)")
    ax.set_title("Batch throughput: 500 and 1000 short WAV copies")
    ax.tick_params(axis="x", rotation=55, labelsize=7)
    save(fig, "batch_throughput.png")


def hero(path: Path, w: int, h: int) -> None:
    fig = plt.figure(figsize=(w / 100.0, h / 100.0), dpi=100)
    fig.patch.set_facecolor(BG)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    ax.set_facecolor(BG)

    sx = w / 1600.0
    sy = h / 900.0
    title_size = 26 if w >= 1500 else 20
    ax.text(40 * sx, h - 48 * sy, "blood-ffmpeg vs FFmpeg 6.1.1", color=FG, fontsize=title_size, fontweight="bold")
    ax.text(40 * sx, h - 82 * sy, "Measured on 4-core Xeon  ·  Blood 0.0.25  ·  not a full FFmpeg replacement", color=MUTED, fontsize=11 if w >= 1500 else 9)

    def med(tier, name, key):
        row = next(r for r in primary(tier) if r["name"] == name)
        return row[key]

    cards = [
        ("WAV copy, 30 min", f"{med('heavy','wav_copy','blood_median_s'):.3f}s vs {med('heavy','wav_copy','ffmpeg_median_s'):.3f}s", "WIN: lossless, faster", BLOOD),
        ("FLAC decode, 30 min", f"{med('heavy','flac_decode','blood_median_s'):.3f}s vs {med('heavy','flac_decode','ffmpeg_median_s'):.3f}s", "LOSS on speed, bit-exact", LOSS),
        ("FLAC encode, 30 min", f"{med('heavy','flac_encode','blood_median_s'):.2f}s vs {med('heavy','flac_encode','ffmpeg_median_s'):.2f}s", "LOSS: slower and larger", LOSS),
        ("Startup", f"{DATA['startup']['stats']['blood_version']['median_s']*1000:.1f} ms vs {DATA['startup']['stats']['ffmpeg_version']['median_s']*1000:.1f} ms", "WIN: CLI process start", BLOOD),
    ]
    card_w = 360 * sx
    gap = 20 * sx
    left = 40 * sx
    card_y = h - 230 * sy
    card_h = 118 * sy
    for i, (title, value, note, color) in enumerate(cards):
        x = left + i * (card_w + gap)
        ax.add_patch(plt.Rectangle((x, card_y), card_w, card_h, facecolor="#1A2129", edgecolor=GRID, linewidth=1))
        ax.text(x + 14 * sx, card_y + card_h - 28 * sy, title, color=MUTED, fontsize=10 if w >= 1500 else 8)
        ax.text(x + 14 * sx, card_y + card_h - 62 * sy, value, color=color, fontsize=14 if w >= 1500 else 11, fontweight="bold")
        ax.text(x + 14 * sx, card_y + 16 * sy, note, color=FG, fontsize=10 if w >= 1500 else 8)

    headline = [
        "wav_copy",
        "wav_s16_to_f32",
        "flac_decode",
        "flac_encode",
        "png_decode",
        "png_encode",
        "y4m_copy",
        "scale_bicubic",
        "volume",
        "resample_44k_48k",
        "channel_mix_mono",
        "pixfmt_yuv420",
    ]
    rows = []
    for name in headline:
        row = next((r for r in primary("heavy") if r["name"] == name), None)
        if row:
            rows.append(row)
    ax2 = fig.add_axes([0.15 if w < 1500 else 0.08, 0.12, 0.47 if w < 1500 else 0.50, 0.46])
    ax2.set_facecolor(BG)
    names = [r["name"] for r in rows]
    sp = [r["ffmpeg_median_s"] / r["blood_median_s"] for r in rows]
    colors = [WIN if s >= 1 else LOSS for s in sp]
    ax2.barh(range(len(names)), sp, color=colors)
    ax2.axvline(1, color=FG, linestyle="--", linewidth=1)
    ax2.set_yticks(range(len(names)))
    ax2.set_yticklabels(names, fontsize=8 if w >= 1500 else 7, color=FG)
    ax2.set_xscale("log")
    ax2.invert_yaxis()
    ax2.set_xlabel("heavy speedup vs FFmpeg (>1 faster)", color=FG, fontsize=9)
    ax2.tick_params(colors=FG, labelsize=8)
    for spine in ax2.spines.values():
        spine.set_color(GRID)
    ax2.set_title("Selected heavy ops", color=FG, fontsize=12)

    corr = DATA["correctness"]
    n = len(corr)
    ok = sum(1 for c in corr if c.get("ok"))
    exact = sum(1 for c in corr if c.get("bitexact") is True)
    tx = 0.66 * w
    ax.text(tx, 430 * sy, "Correctness", color=FG, fontsize=15 if w >= 1500 else 12, fontweight="bold")
    ax.text(tx, 398 * sy, f"{ok}/{n} checks met criteria", color=BLOOD if ok == n else LOSS, fontsize=13 if w >= 1500 else 10)
    ax.text(tx, 372 * sy, f"{exact} bit-exact records", color=FG, fontsize=11 if w >= 1500 else 9)
    ax.text(tx, 336 * sy, "Scale/resample differ from FFmpeg.", color=MUTED, fontsize=10 if w >= 1500 else 8)
    ax.text(tx, 314 * sy, "5.1 downmix is not layout-matched.", color=MUTED, fontsize=10 if w >= 1500 else 8)
    ax.text(tx, 276 * sy, "FLAC encode is the main loss:", color=LOSS, fontsize=11 if w >= 1500 else 9)
    ax.text(tx, 254 * sy, "no LPC, scalar search.", color=LOSS, fontsize=11 if w >= 1500 else 9)
    rss = med("heavy", "wav_copy", "blood_rss_kib") / 1024.0
    ff_rss = med("heavy", "wav_copy", "ffmpeg_rss_kib") / 1024.0
    ax.text(tx, 214 * sy, f"WAV copy RSS {rss:.0f} MiB vs {ff_rss:.0f} MiB.", color=LOSS, fontsize=10 if w >= 1500 else 8)
    ax.text(tx, 192 * sy, "Whole-file I/O is the memory cost.", color=MUTED, fontsize=10 if w >= 1500 else 8)
    ax.text(tx, 154 * sy, "Wins are real on this subset,", color=FG, fontsize=11 if w >= 1500 else 9)
    ax.text(tx, 132 * sy, "not a claim of general parity.", color=FG, fontsize=11 if w >= 1500 else 9)
    ax.text(40 * sx, 28 * sy, "Source: bench/results.json   ·   charts in bench/charts/", color=MUTED, fontsize=9)

    fig.savefig(path, dpi=100)
    plt.close(fig)


def main() -> None:
    for tier in ("light", "medium", "heavy"):
        chart_speedup(tier)
        chart_times(tier)
    chart_startup()
    chart_batch_both()
    chart_scaling()
    chart_memory()
    chart_cpu()
    chart_sizes()
    chart_heatmap()
    chart_extras()
    hero(OUT / "hero_1600x900.png", 1600, 900)
    hero(OUT / "hero_1200x675.png", 1200, 675)
    # also copy hero to bench root for convenience
    print("wrote charts to", OUT)


if __name__ == "__main__":
    main()
