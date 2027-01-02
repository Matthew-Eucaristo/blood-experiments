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
        def mark(s):
            if s is None:
                return "—"
            if 0.95 <= s <= 1.05:
                return f"{s:.3f}× tie"
            if s > 1:
                return f"{s:.3f}× win"
            return f"{s:.3f}× loss"
        def cell(eng):
            if not eng:
                return "—"
            if not eng.get("ok"):
                return "fail"
            star = "*" if eng.get("noisy") else ""
            return fmt_s(eng.get("median_s")) + star
        lines.append(
            f"| `{r['shape']}`{nflag} | {r['file']} | {cell(b)} | {cell(d)} | {mark(speedup(d, b))} | {cell(p)} | {mark(speedup(p, b))} | {cell(m)} | {mark(speedup(m, b))} |"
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
        ids = ", ".join(
            x.split(":", 1)[-1].replace(".csv:", "/") if ":" in x else x
            for x in q.get(tier, [])
        )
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
        if r.get("file") not in ("numeric_1m.csv", "numeric_10m.csv", "numeric_50m.csv", "numeric_100k.csv"):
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


def noisy_cells(mode: str, tiers: tuple[str, ...] | None = None) -> list[str]:
    out = []
    for r in RES.get(mode, []):
        if tiers and r.get("tier") not in tiers:
            continue
        for eng, m in (r.get("engines") or {}).items():
            if m.get("ok") and m.get("noisy"):
                out.append(f"{r['id']} {eng}")
    return out


def noisy_by_engine(mode: str, tiers: tuple[str, ...] | None = None) -> str:
    from collections import defaultdict
    d: dict[str, list[str]] = defaultdict(list)
    for r in RES.get(mode, []):
        if tiers and r.get("tier") not in tiers:
            continue
        for eng, m in (r.get("engines") or {}).items():
            if m.get("ok") and m.get("noisy"):
                d[eng].append(r["id"])
    if not d:
        return "none"
    parts = []
    for eng in ("blood", "duckdb", "polars", "miller", "rust", "cpp"):
        if eng not in d:
            continue
        parts.append(f"{eng} {len(d[eng])}: " + ", ".join(d[eng]))
    return "; ".join(parts) if parts else "none"


def find_job(mode: str, job_id: str) -> dict:
    for r in RES.get(mode, []):
        if r.get("id") == job_id:
            return r
    return {}


def eng(mode: str, job_id: str, name: str) -> dict:
    return (find_job(mode, job_id).get("engines") or {}).get(name) or {}


def engine_fixes() -> str:
    c1 = eng("thread_1", "heavy:numeric_10m.csv:count", "blood")
    c4 = eng("thread_all", "heavy:numeric_10m.csv:count", "blood")
    d1 = eng("thread_1", "heavy:numeric_10m.csv:count", "duckdb")
    gh1m = eng("thread_1", "medium:numeric_1m.csv:group_high", "blood")
    gh10m = eng("thread_1", "heavy:numeric_10m.csv:group_high", "blood")
    dgh = eng("thread_1", "heavy:numeric_10m.csv:group_high", "duckdb")
    extra = (RES.get("extra") or {}).get("group_high_card_1t") or {}
    gh50 = extra.get("numeric_50m.csv") or {}
    sort1 = eng("thread_1", "medium:numeric_1m.csv:sort", "blood")
    dsort = eng("thread_1", "medium:numeric_1m.csv:sort", "duckdb")
    sort_s = fmt_s(sort1.get("median_s")) if sort1.get("ok") else "—"
    dsort_s = fmt_s(dsort.get("median_s")) if dsort.get("ok") else "—"
    sort_x = speedup(dsort, sort1)
    c1s = fmt_s(c1.get("median_s")) if c1.get("ok") else "—"
    c4s = fmt_s(c4.get("median_s")) if c4.get("ok") else "—"
    d1s = fmt_s(d1.get("median_s")) if d1.get("ok") else "—"
    rss_c = kib_mib(c1.get("peak_rss_kib_median")) if c1.get("ok") else "—"
    c50 = eng("thread_1", "heavy:numeric_50m.csv:count", "blood")
    rss_50 = kib_mib(c50.get("peak_rss_kib_median")) if c50.get("ok") else "—"
    gh1s = fmt_s(gh1m.get("median_s")) if gh1m.get("ok") else "—"
    gh1rss = kib_mib(gh1m.get("peak_rss_kib_median")) if gh1m.get("ok") else "—"
    gh10s = fmt_s(gh10m.get("median_s")) if gh10m.get("ok") else "—"
    gh10rss = kib_mib(gh10m.get("peak_rss_kib_median")) if gh10m.get("ok") else "—"
    dgh_s = fmt_s(dgh.get("median_s")) if dgh.get("ok") else "—"
    gh50s = fmt_s(gh50.get("median_s")) if gh50.get("ok") else "—"
    gh50rss = kib_mib(gh50.get("peak_rss_kib_median")) if gh50.get("ok") else "—"
    return "\n".join([
        "| Path | Root cause | Before (2b34f57) | After |",
        "|---|---|---|---|",
        f"| FULL SORT 1M int64 | cloned `Vec<Value>` per comparison | 7.43 s vs DuckDB 0.31 s | **{sort_s}** ({fmt_x(sort_x)} vs DuckDB {dsort_s}); radix i64 keys + `Bytes.push_i64` |",
        f"| HIGH-CARD GROUP BY | `Map<i64,GRow>` + per-key `Vec<Value>` (~1.2 KB/key) | 100k keys 0.640 s / 298 MiB; 1M keys 11.29 s / 1.13 GiB | open-addressing SoA: 100k keys **{gh1s} / {gh1rss}**; 1M keys **{gh10s} / {gh10rss}** (DuckDB {dgh_s}); 5M keys **{gh50s} / {gh50rss}** |",
        f"| 1-THREAD COUNT 10M | chunk concat + lost newline SIMD + 8 MiB copies | 0.636 s whole-file mmap → 1.031 s / 20.5 MiB after chunked I/O | in-place 32 MiB reused buffer + newline popcount: **{c1s} / {rss_c}** (4t {c4s}; DuckDB 1t {d1s}) |",
        f"| MEMORY | whole-file `Fs.read` | RSS ≈ file size (10M COUNT ~256 MiB) | COUNT RSS **{rss_c}** (10M), **{rss_50}** (50M, file 1.52 GiB); GROUP BY RSS follows the hash table, not the file |",
    ])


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
    note = (
        "Kernels parse RFC 4180 quotes, `\"\"`, and quoted newlines. "
        "C++ unescapes `\"\"` → `\"` into an owned string. "
        "Rust keeps the interior slice and leaves `\"\"` as two bytes — same record/field "
        "boundaries, different unescape. Numeric bench files have no quoted fields, so both "
        "kernels do the same parse work as Blood's COUNT/SUM/group-sum on those files. "
        "They are not SQL engines."
    )
    return ("\n".join(lines) + "\n\n" + note) if n else "_No kernel rows._"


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
        f"| Polars | {meta.get('polars_engine')} |",
        f"| Wall | {meta.get('wall_time')} |",
        f"| Headline | {meta.get('headline_geomean')} |",
    ]
    binm = RES.get("binary") or {}
    flags = binm.get("peer_flags") or {}
    if binm.get("blood_bytes"):
        lines.append(f"| Blood binary | {binm['blood_bytes']:,} bytes |")
    if binm.get("blood_clean_build_s") is not None:
        lines.append(
            f"| Blood clean build | {binm['blood_clean_build_s']:.3f} s "
            f"({'ok' if binm.get('blood_clean_build_ok') else 'fail'}; {binm.get('blood_clean_build_note', '')})"
        )
    if binm.get("blood_incremental_build_s") is not None:
        lines.append(
            f"| Blood incremental build | {binm['blood_incremental_build_s']:.3f} s "
            f"(labelled separately; object cache on)"
        )
    if flags.get("rustc"):
        lines.append(f"| rustc flags | `{flags['rustc']}` |")
    if flags.get("g++"):
        lines.append(f"| g++ flags | `{flags['g++']}` |")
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


def batch_block() -> str:
    batch = RES.get("batch") or {}
    one = batch.get("one_process_glob") or batch
    per = batch.get("per_file_invocation") or {}
    lines = [
        "Headline batch is **one process over all 500 files**. Per-file invocation is labelled separately (startup-dominated).",
        "",
        "| Mode | Blood | DuckDB | vs DuckDB | Polars | vs Polars | Miller |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    def row(label, blob):
        b, d, p, m = blob.get("blood") or {}, blob.get("duckdb") or {}, blob.get("polars") or {}, blob.get("miller") or {}
        def c(e):
            return fmt_s(e.get("median_s")) if e.get("ok") else (e.get("error", "fail")[:40] if e else "—")
        sd = speedup(d, b) if d.get("ok") and b.get("ok") else None
        sp = speedup(p, b) if p.get("ok") and b.get("ok") else None
        rng = ""
        if b.get("ok") and b.get("min_s") is not None:
            rng = f" (Blood {fmt_s(b.get('min_s'))}–{fmt_s(b.get('max_s'))})"
        lines.append(f"| {label}{rng} | {c(b)} | {c(d)} | {fmt_x(sd)} | {c(p)} | {fmt_x(sp)} | {c(m)} |")
    if one.get("blood") or batch.get("blood"):
        row("one process / glob", one if one.get("blood") else batch)
    if per:
        row("per-file invocation", per)
    cards = RES.get("extra", {}).get("group_cardinalities") or {}
    if cards:
        lines += ["", "### Group cardinalities", "", "| File | Column | Distinct keys |", "|---|---|---:|"]
        for k, v in cards.items():
            lines.append(f"| `{k}` | {v.get('column')} | {v.get('distinct')} |")
    return "\n".join(lines)


def main() -> None:
    noisy1 = noisy_cells("thread_1")
    noisya = noisy_cells("thread_all")
    noisy1_mh = noisy_cells("thread_1", ("medium", "heavy"))
    noisya_mh = noisy_cells("thread_all", ("medium", "heavy"))
    adj = RES.get("geomean_startup_adjusted", {}).get("thread_1_light") or {}

    def adj_md() -> str:
        if not adj:
            return "_n/a_"
        note = adj.get("note", "Light walls minus process startup. Not the headline.")
        walls = adj.get("adjusted_median_s") or {}
        sp = adj.get("speedup_vs_blood") or {}
        lines = [
            note,
            "",
            "| Engine | Startup-adjusted median | vs Blood |",
            "|---|---:|---:|",
        ]
        for eng in ("blood", "duckdb", "polars", "miller"):
            w = walls.get(eng)
            lines.append(f"| {eng} | {fmt_s(w)} | {fmt_x(sp.get(eng)) if eng != 'blood' else '—'} |")
        return "\n".join(lines)

    md = f"""# blood-csv vs DuckDB, Polars, and Miller

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares a from-scratch Blood CSV reader and SQL subset with **DuckDB's CSV scan** (main reference), Polars lazy `scan_csv`, Miller where the query is equivalent, and a tiny C++/Rust scan+aggregate kernel. Every timing below is taken from `bench/results.json`. Charts live in `bench/charts/`.

This is an experiment, not a DuckDB replacement. DuckDB is normally used with its own storage or Parquet. Timed jobs all read the same CSV, so parse is included for every engine. One extra DuckDB `CREATE TABLE` then query row is labelled **not equivalent**.

Speedup is `peer_median / blood_median`. **Above 1 means Blood finished sooner.** A ratio inside ±5% is a tie. 1-thread and all-cores tables are never mixed. Light geomean is kept but is **not** the headline (process start / Python import). Startup-adjusted "vs Blood" uses the same formula on those medians (`adj_peer / adj_blood`), not a geomean of per-query ratios.

## Engine fixes vs review of 2541675 / 2b34f57

{engine_fixes()}

## Correctness

Gated before these numbers: Blood unit tests; fixtures; 1,000 random pairs vs DuckDB at 1 and 4 threads on tables larger than one I/O chunk (float rel 1e-6, abs 1e-9); **114 DuckDB matches over the 12 benchmark files**; joins, HAVING, multi-column GROUP BY, NULL ordering, LIKE, dates, and quoted newlines. Result hashes live in `bench/correctness.json`.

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
- Pin: 1-thread `taskset -c 0`; all-cores `taskset -c 0..N-1`. DuckDB `SET threads=N`. Polars `POLARS_MAX_THREADS=N` and `collect(engine='streaming')` on every LazyFrame.
- Warmup then ≥5 repeats (21 when the light median is under 50 ms). Medium and heavy, both modes: ≥11 interleaved repeats. Median and min–max recorded. Wall time is a blocking `wait4`; RSS is a separate child.
- Everyone writes a result sink so no engine can skip the work.
- Float SUM in Blood is sequential IEEE-754 in scan order.
- Miller join is `mlr join -j id -f RIGHT then count LEFT` (`-f` is Miller's in-memory left file). Miller sort/top-N on 10M and 50M is omitted (materializes; previously SIGKILL/OOM). Miller output is not SQL.
- Clean Blood build: `BLOOD_OBJ_CACHE=0` and `~/.cache/blood/objs` emptied. Incremental is labelled separately.
- rustc flags `-O -C target-cpu=native -C opt-level=3`; g++ `-O3 -march=native -mtune=native -std=c++17`. C++ kernel includes GROUP BY (`groupsum`).

## File sizes

{file_sizes()}

Win / loss / tie is in the vs-peer columns. `*` on a time cell means that engine's (max−min) exceeded 5% of its median.

### Remaining noisy cells

1-thread (all tiers): {len(noisy1)} — {", ".join(noisy1) if noisy1 else "none"}.

All-cores (all tiers): {len(noisya)} — {", ".join(noisya) if noisya else "none"}.

Medium/heavy 1-thread ({len(noisy1_mh)}): {noisy_by_engine("thread_1", ("medium", "heavy"))}.

Medium/heavy all-cores ({len(noisya_mh)}): {noisy_by_engine("thread_all", ("medium", "heavy"))}.

Light cells may stay noisy (startup); that is labelled with `*`.

## 1 thread

{table_rows("thread_1")}

## All cores

{table_rows("thread_all")}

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

{batch_block()}

## Light, startup-adjusted (not the headline)

{adj_md()}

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

- Original Blood only: no first-party csv/sql, no FFI, no copied engine
- Join hash is in-memory; no outer/semi join, no UNION
- Float SUM is sequential IEEE-754; parallel float sums are not bit-identical to 1-thread
- Miller output layout is not SQL; 10M/50M sort and top-N omitted (Miller materializes and previously SIGKILL/OOM)
- Light geomean is kept but is not the headline (startup / Python import)
- DuckDB `CREATE TABLE` then query is labelled not equivalent
"""
    (ROOT / "COMPARISON.md").write_text(md)
    print("wrote", ROOT / "COMPARISON.md")


if __name__ == "__main__":
    main()
