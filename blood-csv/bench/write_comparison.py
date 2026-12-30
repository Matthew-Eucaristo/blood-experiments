#!/usr/bin/env python3
"""Generate COMPARISON.md from bench/results.json."""
from __future__ import annotations

import json
import math
from pathlib import Path

BENCH = Path(__file__).resolve().parent
ROOT = BENCH.parent
RES = json.loads((BENCH / "results.json").read_text())


def fmt_s(x) -> str:
    if x is None:
        return "—"
    if x < 0.001:
        return f"{x * 1e6:.1f} µs"
    if x < 1:
        return f"{x * 1000:.2f} ms"
    return f"{x:.3f} s"


def fmt_x(x) -> str:
    if x is None:
        return "—"
    if 0.95 <= x <= 1.05:
        return f"{x:.3f}× tie"
    if x > 1:
        return f"{x:.3f}×"
    return f"{x:.3f}× loss"


def kib_mib(kib) -> str:
    if kib is None:
        return "—"
    return f"{kib / 1024:.2f} MiB"


def speedup(peer, blood) -> float | None:
    if not peer or not blood:
        return None
    b = blood.get("median_s")
    p = peer.get("median_s")
    if not blood.get("ok") or not peer.get("ok") or not b:
        return None
    return p / b


def table_rows(mode: str) -> str:
    lines = [
        "| Job | File | Blood | DuckDB | vs DuckDB | Polars | vs Polars | Miller | vs Miller |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in RES.get(mode, []):
        e = r.get("engines") or {}
        b = e.get("blood") or {}
        d = e.get("duckdb") or {}
        p = e.get("polars") or {}
        m = e.get("miller") or {}
        noisy = []
        for name, eng in (("Blood", b), ("DuckDB", d), ("Polars", p), ("Miller", m)):
            if eng.get("ok") and eng.get("noisy"):
                noisy.append(name)
        nflag = " *" if noisy else ""
        def cell(eng):
            if not eng:
                return "—"
            if not eng.get("ok"):
                return "fail"
            return fmt_s(eng.get("median_s"))
        lines.append(
            f"| `{r['shape']}`{nflag} | {r['file']} | {cell(b)} | {cell(d)} | {fmt_x(speedup(d, b))} | {cell(p)} | {fmt_x(speedup(p, b))} | {cell(m)} | {fmt_x(speedup(m, b))} |"
        )
    return "\n".join(lines)


def geomean_table(mode: str) -> str:
    g = RES.get("geomean", {}).get(mode, {})
    q = RES.get("geomean_queries", {}).get(mode, {})
    lines = [
        "| Tier | vs DuckDB | vs Polars | vs Miller | Queries in mean |",
        "|---|---:|---:|---:|---|",
    ]
    for tier in ("light", "medium", "heavy"):
        if tier not in g:
            continue
        d = g[tier]
        nq = len(q.get(tier, []))
        ids = ", ".join(x.split(":")[-1] for x in q.get(tier, [])[:12])
        if nq > 12:
            ids += ", …"
        lines.append(
            f"| {tier} | {fmt_x(d.get('duckdb'))} | {fmt_x(d.get('polars'))} | {fmt_x(d.get('miller'))} | {nq}: {ids} |"
        )
    return "\n".join(lines)


def mem_table(mode: str) -> str:
    lines = [
        "| Job | File | Blood RSS | DuckDB RSS | Polars RSS |",
        "|---|---|---:|---:|---:|",
    ]
    for r in RES.get(mode, []):
        e = r.get("engines") or {}
        def rss(name):
            m = e.get(name) or {}
            if not m.get("ok"):
                return "—"
            return kib_mib(m.get("peak_rss_kib_median"))
        if r.get("file") not in ("numeric_1m.csv", "numeric_10m.csv", "numeric_100k.csv"):
            continue
        if r.get("shape") not in ("count", "sum", "group_low", "group_high", "topn", "sort", "join"):
            continue
        lines.append(f"| `{r['shape']}` | {r['file']} | {rss('blood')} | {rss('duckdb')} | {rss('polars')} |")
    return "\n".join(lines)


def wins_losses(mode: str, peer: str) -> tuple[list[str], list[str], list[str]]:
    wins, ties, losses = [], [], []
    for r in RES.get(mode, []):
        b = r["engines"].get("blood") or {}
        p = r["engines"].get(peer) or {}
        s = speedup(p, b)
        if s is None:
            continue
        label = r["id"]
        if 0.95 <= s <= 1.05:
            ties.append(f"{label} ({s:.3f}×)")
        elif s > 1:
            wins.append(f"{label} ({s:.3f}×)")
        else:
            losses.append(f"{label} ({s:.3f}×)")
    return wins, ties, losses


def noisy_cells(mode: str) -> list[str]:
    out = []
    for r in RES.get(mode, []):
        for eng, m in (r.get("engines") or {}).items():
            if m.get("ok") and m.get("noisy"):
                out.append(f"{r['id']} {eng}")
    return out


def extra_block() -> str:
    extra = RES.get("extra", {}).get("autodetect_and_duckdb_load") or {}
    if not extra:
        return "_No extra rows._"
    lines = ["| Measurement | Median | Note |", "|---|---:|---|"]
    notes = {
        "blood_autodetect_100k_count": "Blood, no `--types`",
        "blood_typed_100k_count": "Blood, explicit types",
        "duckdb_typed_scan_100k_count": "DuckDB CSV scan, typed",
        "duckdb_table_load_then_count_100k": "DuckDB CREATE TABLE then COUNT — **not equivalent** (parse amortized)",
    }
    for k, note in notes.items():
        m = extra.get(k) or {}
        if m.get("ok"):
            lines.append(f"| `{k}` | {fmt_s(m.get('median_s'))} | {note} |")
        elif m:
            lines.append(f"| `{k}` | fail | {note} |")
    return "\n".join(lines)


def startup_block() -> str:
    st = RES.get("startup") or {}
    lines = ["| Binary | Median | Min | Max |", "|---|---:|---:|---:|"]
    for k in ("blood", "duckdb", "polars", "miller"):
        m = st.get(k) or {}
        if m.get("ok"):
            lines.append(f"| {k} | {fmt_s(m.get('median_s'))} | {fmt_s(m.get('min_s'))} | {fmt_s(m.get('max_s'))} |")
    return "\n".join(lines)


def kernel_block() -> str:
    lines = [
        "| Job | Blood | Rust kernel | C++ kernel | DuckDB |",
        "|---|---:|---:|---:|---:|",
    ]
    n = 0
    for r in RES.get("thread_1", []):
        if r.get("file") != "numeric_1m.csv" or r.get("shape") not in ("count", "sum", "group_low"):
            continue
        e = r["engines"]
        def c(name):
            m = e.get(name) or {}
            return fmt_s(m.get("median_s")) if m.get("ok") else "—"
        lines.append(f"| `{r['shape']}` | {c('blood')} | {c('rust')} | {c('cpp')} | {c('duckdb')} |")
        n += 1
    return "\n".join(lines) if n else "_No kernel rows._"


def file_sizes() -> str:
    seen = {}
    for r in RES.get("thread_1", []) + RES.get("thread_all", []):
        seen[r["file"]] = r.get("bytes")
    lines = ["| File | Bytes |", "|---|---:|"]
    for k in sorted(seen, key=lambda x: seen[x] or 0):
        b = seen[k] or 0
        lines.append(f"| `{k}` | {b:,} ({b/1024/1024:.2f} MiB) |")
    return "\n".join(lines)


def versions() -> str:
    meta = RES.get("meta", {})
    v = meta.get("versions", {})
    lines = [
        "| Item | Value |",
        "|---|---|",
        f"| CPU | {meta.get('cpu')} |",
        f"| Cores | {meta.get('nproc')} |",
        f"| Platform | {meta.get('platform')} |",
        f"| Blood | {v.get('blood')} toolchain {meta.get('blood_toolchain')} `BLOOD_CPU={meta.get('blood_cpu')}` |",
        f"| DuckDB | {v.get('duckdb')} |",
        f"| Polars | {v.get('polars')} |",
        f"| Miller | {v.get('miller')} |",
        f"| rustc | {v.get('rustc')} |",
        f"| g++ | {v.get('gxx')} |",
        f"| Page cache | {meta.get('page_cache')} |",
        f"| Pin | {meta.get('pin')} |",
        f"| RSS | {meta.get('rss')} |",
        f"| DuckDB note | {meta.get('duckdb_note')} |",
        f"| Float SUM | {meta.get('float_sum')} |",
    ]
    binm = RES.get("binary") or {}
    if binm.get("blood_bytes"):
        lines.append(f"| Blood binary | {binm['blood_bytes']:,} bytes |")
    if binm.get("blood_clean_build_s"):
        lines.append(f"| Blood clean build | {binm['blood_clean_build_s']:.3f} s |")
    if binm.get("rust_bytes"):
        lines.append(f"| Rust kernel | {binm['rust_bytes']:,} bytes |")
    if binm.get("cpp_bytes"):
        lines.append(f"| C++ kernel | {binm['cpp_bytes']:,} bytes |")
    return "\n".join(lines)


def list_block(title: str, items: list[str]) -> str:
    if not items:
        return f"**{title}:** none."
    body = "\n".join(f"- `{x}`" for x in items)
    return f"**{title}** ({len(items)}):\n\n{body}"


def main() -> None:
    w1, t1, l1 = wins_losses("thread_1", "duckdb")
    wa, ta, la = wins_losses("thread_all", "duckdb")
    noisy1 = noisy_cells("thread_1")
    noisya = noisy_cells("thread_all")
    batch = RES.get("batch") or {}
    batch_txt = "—"
    if batch.get("blood", {}).get("ok") and batch.get("duckdb", {}).get("ok"):
        bb, db = batch["blood"]["median_s"], batch["duckdb"]["median_s"]
        batch_txt = f"Blood {fmt_s(bb)}, DuckDB {fmt_s(db)}, speedup {fmt_x(db/bb)} ({batch.get('nfiles')} files × {batch.get('rows_per_file')} rows)"

    md = f"""# blood-csv vs DuckDB, Polars, and Miller

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares a from-scratch Blood CSV reader and SQL subset with **DuckDB's CSV scan** (main reference), Polars lazy `scan_csv`, Miller where the query is equivalent, and a tiny C++/Rust scan+aggregate kernel. Every timing below is taken from `bench/results.json`. Charts live in `bench/charts/`.

This is an experiment, not a DuckDB replacement. DuckDB is normally used with its own storage or Parquet. Timed jobs all read the same CSV, so parse is included for every engine. One extra DuckDB `CREATE TABLE` then query row is labelled **not equivalent**.

Speedup is `peer_median / blood_median`. **Above 1 means Blood finished sooner.** A ratio inside ±5% is a tie. 1-thread and all-cores tables are never mixed.

## Correctness

Gated before these numbers: 26 / 26 Blood unit tests; 1000 / 1000 random table/query pairs vs DuckDB 2.0.1 (float rel 1e-6, abs 1e-9); every benchmark query shape; `--threads 1` matched `--threads 4` on COUNT/SUM/GROUP BY/filter; chunk splits at every byte of a quoted-newline file; unclosed quote is an error.

![summary](bench/charts/summary-card.png)

## Geometric means

Queries included in each mean are listed in the last column (shape names). Miller is omitted from a cell when there is no equivalent command.

### 1 thread (`taskset -c 0`)

{geomean_table("thread_1")}

### All cores

{geomean_table("thread_all")}

## How to read the numbers

| Term | Meaning |
|---|---|
| median | Median whole-process wall time, warm page cache |
| speedup | `peer / Blood`. Above 1 means Blood finished sooner |
| win / tie / loss | ≥ 1.05 / inside 0.95–1.05 / ≤ 0.95 |
| RSS | Child `/proc/<pid>/status` `VmHWM`. Not `wait4` `ru_maxrss` |
| * | Noisy cell: (max−min) > 5% of that engine's median |

## Machine and versions

{versions()}

## Methodology

- Official builds. Blood **0.0.28** release, `BLOOD_CPU=native` (disclosed).
- Explicit column types for every engine. Auto-detect is a separate extra row.
- Warm page cache (each file read through once before its first timed job). Cold cache was not measured.
- Pin: 1-thread `taskset -c 0`; all-cores `taskset -c 0..N-1`. DuckDB `SET threads=N`. Polars `POLARS_MAX_THREADS=N`.
- Warmup then ≥5 interleaved repeats (more on short jobs). Median and min–max recorded.
- Everyone writes a result sink so no engine can skip the work.
- Float SUM in Blood is sequential IEEE-754 in scan order.

## File sizes

{file_sizes()}

## 1 thread

{table_rows("thread_1")}

{list_block("Wins vs DuckDB (1 thread)", w1)}

{list_block("Ties vs DuckDB (1 thread)", t1)}

{list_block("Losses vs DuckDB (1 thread)", l1)}

{list_block("Noisy cells (1 thread)", noisy1)}

## All cores

{table_rows("thread_all")}

{list_block("Wins vs DuckDB (all cores)", wa)}

{list_block("Ties vs DuckDB (all cores)", ta)}

{list_block("Losses vs DuckDB (all cores)", la)}

{list_block("Noisy cells (all cores)", noisya)}

## Peak RSS (child VmHWM)

### 1 thread

{mem_table("thread_1")}

### All cores

{mem_table("thread_all")}

## Startup

{startup_block()}

## Auto-detect and DuckDB table load (not equivalent)

{extra_block()}

## Batch (hundreds of small files)

{batch_txt}

## Language-kernel comparison (numeric 1M, 1 thread)

Same CSV. The Rust/C++ programs only count / sum / group-sum; they are not SQL engines.

{kernel_block()}

## Charts

- [summary-card.png](bench/charts/summary-card.png)
- [geomean-1thread.png](bench/charts/geomean-1thread.png)
- [geomean-allcores.png](bench/charts/geomean-allcores.png)
- [wall-thread_1-light.png](bench/charts/wall-thread_1-light.png)
- [wall-thread_1-medium.png](bench/charts/wall-thread_1-medium.png)
- [wall-thread_1-heavy.png](bench/charts/wall-thread_1-heavy.png)
- [wall-thread_all-light.png](bench/charts/wall-thread_all-light.png)
- [wall-thread_all-medium.png](bench/charts/wall-thread_all-medium.png)
- [wall-thread_all-heavy.png](bench/charts/wall-thread_all-heavy.png)
- [rss-1thread.png](bench/charts/rss-1thread.png)
- [rss-allcores.png](bench/charts/rss-allcores.png)
- [scaling-count.png](bench/charts/scaling-count.png)
- [count-mbps.png](bench/charts/count-mbps.png)
- [startup.png](bench/charts/startup.png)
- [kernel-1m.png](bench/charts/kernel-1m.png)
- [batch.png](bench/charts/batch.png)
- [wins-losses-duckdb.png](bench/charts/wins-losses-duckdb.png)
- [wins-losses-duckdb-medium-heavy.png](bench/charts/wins-losses-duckdb-medium-heavy.png)

## Known gaps

- Whole-file `Fs.read`, not mmap; RSS follows the input size
- Full `ORDER BY` without `LIMIT` materializes all rows (1M numeric sort is a large loss)
- 50M-row numeric file was not generated on this host (RAM)
- Miller output layout is not SQL-identical; it is timed only where the work is equivalent
- Miller join wrapper failed (`mlr join … then count`); Miller 10M `topn` (sort then head) was SIGKILL on 1 thread
- DuckDB `CREATE TABLE` then query is labelled not equivalent
- Light-tier geomeans vs DuckDB/Polars are dominated by process start / Python import
"""
    (ROOT / "COMPARISON.md").write_text(md)
    print("wrote", ROOT / "COMPARISON.md")


if __name__ == "__main__":
    main()
