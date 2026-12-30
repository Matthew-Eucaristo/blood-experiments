#!/usr/bin/env python3
"""Build the blood-redis overview chart from committed bench/results.json.

No benchmarks are rerun. Throughput ratio is blood_ops / peer_ops;
a value above 1 means Blood served more operations per second.

Headlines are single-core, 48 connections, pipeline 1, 100k random keys,
32-byte values (memtier). Persistence is off on Redis and Valkey.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "blood-redis" / "bench" / "results.json"
OUT = ROOT / "charts" / "redis-throughput.png"

BG = "#0f1419"
PANEL = "#161d27"
FG = "#e7ecf3"
MUTED = "#9aa7b8"
GRID = "#2a3544"
PARITY = "#c0caf5"

PEER_COLORS = {
    "redis": "#7fd962",
    "valkey": "#59c2ff",
}
PEERS = ["redis", "valkey"]
ROWS = [
    ("ping", "PING"),
    ("set", "SET"),
    ("get", "GET"),
    ("incr", "INCR"),
    ("lpush", "LPUSH"),
    ("sadd", "SADD"),
    ("hset", "HSET"),
    ("mixed", "mixed 1:10"),
]


def cell(rows: list[dict], server: str, workload: str) -> dict | None:
    for r in rows:
        if (
            r.get("server") == server
            and r.get("config") == "1core"
            and r.get("workload") == workload
            and r.get("pipeline") == 1
            and r.get("concurrency") in (48, r.get("concurrency"))
        ):
            # headline rows use workload name without _scale/_pipe
            if workload in ("ping", "set", "get", "incr", "lpush", "sadd", "hset", "mixed"):
                if r.get("keyspace") == 100000 or workload == "ping":
                    if r.get("value_bytes") == 32 or workload in ("ping", "incr"):
                        return r
    return None


def load_ratios() -> dict[str, dict[str, float]]:
    blob = json.loads(RAW.read_text())
    rows = blob["cells"] if isinstance(blob, dict) else blob
    out: dict[str, dict[str, float]] = {}
    for key, _label in ROWS:
        blood = None
        for r in rows:
            if (
                r.get("server") == "blood"
                and r.get("workload") == key
                and r.get("config") == "1core"
                and r.get("pipeline") == 1
                and r.get("concurrency") == 48
            ):
                blood = r
                break
        if not blood:
            continue
        bops = blood["ops_median"]
        out[key] = {}
        for peer in PEERS:
            p = None
            for r in rows:
                if (
                    r.get("server") == peer
                    and r.get("workload") == key
                    and r.get("config") == "1core"
                    and r.get("pipeline") == 1
                    and r.get("concurrency") == 48
                ):
                    p = r
                    break
            if p and p["ops_median"]:
                out[key][peer] = bops / p["ops_median"]
    return out


def main() -> None:
    ratios = load_ratios()
    labels = [lab for _k, lab in ROWS if _k in ratios]
    keys = [k for k, _lab in ROWS if k in ratios]
    fig, ax = plt.subplots(figsize=(11.2, 5.8))
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(PANEL)
    x = np.arange(len(labels))
    width = 0.36
    for i, peer in enumerate(PEERS):
        vals = [ratios[k].get(peer, 0) for k in keys]
        ax.bar(x + (i - 0.5) * width, vals, width, label=peer, color=PEER_COLORS[peer])
    ax.axhline(1.0, color=PARITY, linestyle="--", linewidth=1)
    ax.axhline(1.05, color=MUTED, linestyle=":", linewidth=0.8)
    ax.axhline(0.95, color=MUTED, linestyle=":", linewidth=0.8)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("blood ops/s  /  peer ops/s")
    ax.set_title("blood-redis throughput ratio, single core, 48 connections, pipeline 1  ·  dotted ±5% tie band")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", color=GRID, alpha=0.45)
    ax.tick_params(colors=FG)
    ax.yaxis.label.set_color(FG)
    ax.title.set_color(FG)
    ax.legend(frameon=False, labelcolor=FG)
    for spine in ax.spines.values():
        spine.set_color(GRID)
    fig.tight_layout()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=140, facecolor=fig.get_facecolor())
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
