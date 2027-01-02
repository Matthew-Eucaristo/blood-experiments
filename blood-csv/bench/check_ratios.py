#!/usr/bin/env python3
"""Check every derived ratio in results.json, COMPARISON.md, and READMEs.

Speedup is always peer_median / blood_median. Startup-adjusted vs Blood uses
that formula on the startup-adjusted medians, not a geomean of per-query ratios.
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

BENCH = Path(__file__).resolve().parent
ROOT = BENCH.parent
REPO = ROOT.parent
RESULTS = BENCH / "results.json"
CMP = ROOT / "COMPARISON.md"
README = ROOT / "README.md"
ROOT_README = REPO / "README.md"
REL = 1e-6
ABS = 1e-9


def close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=REL, abs_tol=ABS)


def geomean(vals: list[float]) -> float | None:
    xs = [v for v in vals if v and v > 0]
    if not xs:
        return None
    return math.exp(sum(math.log(v) for v in xs) / len(xs))


def parse_x(cell: str) -> float | None:
    cell = cell.strip()
    if cell in ("—", "-", "n/a", ""):
        return None
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*×", cell)
    if not m:
        return None
    return float(m.group(1))


def parse_s(cell: str) -> float | None:
    cell = cell.strip().rstrip("*")
    if cell in ("—", "-", "fail", ""):
        return None
    m = re.match(r"([0-9]+(?:\.[0-9]+)?)\s*(µs|ms|s)\b", cell)
    if not m:
        return None
    v = float(m.group(1))
    u = m.group(2)
    if u == "µs":
        return v * 1e-6
    if u == "ms":
        return v * 1e-3
    return v


def main() -> int:
    blob = json.loads(RESULTS.read_text())
    errors: list[str] = []

    def check(label: str, got, want):
        if got is None and want is None:
            return
        if got is None or want is None or not close(float(got), float(want)):
            errors.append(f"{label}: got {got} want {want}")

    for mode in ("thread_1", "thread_all"):
        by_tier: dict[str, dict[str, list[float]]] = {}
        for row in blob.get(mode) or []:
            engines = row.get("engines") or {}
            blood = engines.get("blood") or {}
            if not blood.get("ok"):
                continue
            b = blood["median_s"]
            if not b:
                continue
            for eng, m in engines.items():
                if not m.get("ok") or not m.get("median_s"):
                    continue
                want = m["median_s"] / b
                if "speedup_vs_blood" in m:
                    check(f"{mode} {row['id']} {eng} speedup_vs_blood", m["speedup_vs_blood"], want)
                if eng == "blood":
                    continue
                by_tier.setdefault(row["tier"], {}).setdefault(eng, []).append(want)
        stored = (blob.get("geomean") or {}).get(mode) or {}
        for tier, engmap in by_tier.items():
            for eng, xs in engmap.items():
                g = geomean(xs)
                got = (stored.get(tier) or {}).get(eng)
                check(f"geomean {mode} {tier} {eng}", got, g)

    adj = (blob.get("geomean_startup_adjusted") or {}).get("thread_1_light") or {}
    walls = adj.get("adjusted_median_s") or {}
    sp = adj.get("speedup_vs_blood") or {}
    blood_adj = walls.get("blood")
    if blood_adj:
        for eng, w in walls.items():
            if eng == "blood" or not w:
                continue
            check(f"startup-adjusted vs Blood {eng}", sp.get(eng), w / blood_adj)

    cmp_text = CMP.read_text() if CMP.exists() else ""
    readme = README.read_text() if README.exists() else ""
    root = ROOT_README.read_text() if ROOT_README.exists() else ""

    # COMPARISON 1-thread / all-cores job tables: vs DuckDB / Polars / Miller
    mode = None
    for line in cmp_text.splitlines():
        if line.startswith("## 1 thread"):
            mode = "thread_1"
            continue
        if line.startswith("## All cores"):
            mode = "thread_all"
            continue
        if line.startswith("## ") and mode:
            if not line.startswith("## 1 thread") and not line.startswith("## All cores"):
                if mode == "thread_all":
                    mode = None
        if not mode or not line.startswith("| `"):
            continue
        parts = [p.strip() for p in line.strip("|").split("|")]
        if len(parts) < 9:
            continue
        shape = parts[0].strip("` *")
        fname = parts[1]
        vs_d, vs_p, vs_m = parse_x(parts[4]), parse_x(parts[6]), parse_x(parts[8])
        row = next(
            (
                r
                for r in blob.get(mode) or []
                if r.get("shape") == shape and r.get("file") == fname
            ),
            None,
        )
        if row is None:
            errors.append(f"{CMP.name} {mode} missing results for {shape} {fname}")
            continue
        e = row.get("engines") or {}
        b = e.get("blood") or {}
        if not b.get("ok"):
            continue
        bm = b["median_s"]
        for label, cell, eng in (("DuckDB", vs_d, "duckdb"), ("Polars", vs_p, "polars"), ("Miller", vs_m, "miller")):
            m = e.get(eng) or {}
            if not m.get("ok"):
                continue
            want = m["median_s"] / bm
            if cell is None:
                errors.append(f"{CMP.name} {mode} {row['id']} vs {label} empty, want {want:.3f}")
                continue
            # tables print 3 decimals
            if abs(cell - want) > 0.002 and not close(cell, want):
                errors.append(
                    f"{CMP.name} {mode} {row['id']} vs {label}: md {cell} json {want:.6f}"
                )

    # COMPARISON geomean tables
    gmode = None
    for line in cmp_text.splitlines():
        if "### 1 thread" in line:
            gmode = "thread_1"
        elif "### All cores" in line:
            gmode = "thread_all"
        if not gmode or not line.startswith("| "):
            continue
        parts = [p.strip() for p in line.strip("|").split("|")]
        if len(parts) < 4 or parts[0] not in ("light", "medium", "heavy"):
            continue
        stored = ((blob.get("geomean") or {}).get(gmode) or {}).get(parts[0]) or {}
        for i, eng in enumerate(("duckdb", "polars", "miller"), start=1):
            cell = parse_x(parts[i])
            want = stored.get(eng)
            if cell is None or want is None:
                continue
            if abs(cell - want) > 0.005 and not close(cell, want):
                errors.append(
                    f"{CMP.name} geomean {gmode} {parts[0]} {eng}: md {cell} json {want:.6f}"
                )

    # Light startup-adjusted table
    in_adj = False
    for line in cmp_text.splitlines():
        if line.startswith("## Light, startup-adjusted"):
            in_adj = True
            continue
        if in_adj and line.startswith("## "):
            break
        if not in_adj or not line.startswith("| "):
            continue
        parts = [p.strip() for p in line.strip("|").split("|")]
        if len(parts) < 3 or parts[0] in ("Engine", "---"):
            continue
        eng = parts[0]
        if eng == "blood":
            continue
        cell = parse_x(parts[2])
        want = sp.get(eng)
        if cell is None or want is None:
            continue
        if abs(cell - want) > 0.005 and not close(cell, want):
            errors.append(f"{CMP.name} startup-adjusted {eng}: md {cell} json {want:.6f}")

    # Project README 1-thread geomean table
    g1 = (blob.get("geomean") or {}).get("thread_1") or {}
    for line in readme.splitlines():
        parts = [p.strip() for p in line.strip("|").split("|")]
        if len(parts) < 4:
            continue
        key = None
        low = parts[0].lower()
        if low.startswith("light"):
            key = "light"
        elif low.startswith("medium"):
            key = "medium"
        elif low.startswith("heavy"):
            key = "heavy"
        if not key:
            continue
        stored = g1.get(key) or {}
        for i, eng in enumerate(("duckdb", "polars", "miller"), start=1):
            cell = parse_x(parts[i])
            want = stored.get(eng)
            if cell is None or want is None:
                continue
            if abs(cell - round(want, 2)) > 0.015 and abs(cell - want) > 0.015:
                errors.append(f"README.md {key} {eng}: md {cell} json {want:.6f}")

    # Root README blood-csv vs DuckDB column
    gduck = {k: (g1.get(k) or {}).get("duckdb") for k in ("light", "medium", "heavy")}
    st = blob.get("startup") or {}
    if st.get("blood", {}).get("ok") and st.get("duckdb", {}).get("ok"):
        gduck["startup"] = st["duckdb"]["median_s"] / st["blood"]["median_s"]
    in_table = False
    for line in root.splitlines():
        if line.startswith("| Workload |") and "blood-csv vs DuckDB" in line:
            in_table = True
            continue
        if in_table and line.startswith("|") and "---" in line:
            continue
        if in_table and not line.startswith("|"):
            break
        if not in_table:
            continue
        parts = [p.strip() for p in line.strip("|").split("|")]
        if len(parts) < 5:
            continue
        key = parts[0].split()[0].lower()
        if key not in gduck or gduck[key] is None:
            continue
        cell = parse_x(parts[-1])
        want = gduck[key]
        if cell is None:
            continue
        if abs(cell - round(want, 2)) > 0.015 and abs(cell - want) > 0.015:
            errors.append(f"root README {key}: md {cell} json {want:.6f}")

    if errors:
        print(f"FAIL {len(errors)} ratio mismatches")
        for e in errors:
            print(" ", e)
        return 1
    print("ok: every derived ratio matches results.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
