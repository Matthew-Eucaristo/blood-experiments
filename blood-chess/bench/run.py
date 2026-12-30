#!/usr/bin/env python3
"""Timing, RSS, matches, and tactics campaign for blood-chess.

Speedup is peer_median / blood_median wall time (>1 = Blood faster).
NPS vs Stockfish is not a like-with-like comparison.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = Path(__file__).resolve().parent
TMP = BENCH / "tmp"
PGN = BENCH / "pgn"
SF = os.environ.get("STOCKFISH", "/tmp/tools/stockfish/stockfish")
WEISS = os.environ.get("WEISS", "/tmp/tools/weiss/src/weiss")
FASTCHESS = os.environ.get("FASTCHESS", "/tmp/tools/fastchess-linux-x86-64/fastchess")
BLOOD = ROOT / "blood-chess"
CPP = ROOT / "peers/cpp/engine"
RUST = ROOT / "peers/rust/target/release/engine"
CORE = os.environ.get("PIN_CORE", "0")

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
KIWI = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"
POS3 = "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1"


def run(cmd, **kw):
    return subprocess.run(cmd, text=True, capture_output=True, **kw)


def median(xs: list[float]) -> float:
    return statistics.median(xs) if xs else float("nan")


def summarize(xs: list[float]) -> dict:
    if not xs:
        return {"n": 0}
    s = sorted(xs)
    n = len(s)
    q1 = s[n // 4]
    q3 = s[(3 * n) // 4]
    return {
        "n": n,
        "median": median(s),
        "mean": statistics.mean(s),
        "stdev": statistics.pstdev(s) if n > 1 else 0.0,
        "min": s[0],
        "max": s[-1],
        "q1": q1,
        "q3": q3,
        "iqr": q3 - q1,
        "samples": s,
    }


def noisy(stats: dict) -> bool:
    med = stats.get("median") or 0
    if med <= 0:
        return True
    return (stats["max"] - stats["min"]) / med > 0.15


def machine() -> dict:
    cpu = run(["bash", "-lc", "lscpu | sed -n 's/Model name:[ ]*//p'"]).stdout.strip()
    mem = Path("/proc/meminfo").read_text().splitlines()[0]
    return {
        "os": run(["uname", "-srm"]).stdout.strip(),
        "kernel": run(["uname", "-r"]).stdout.strip(),
        "cpu": cpu,
        "cores": os.cpu_count(),
        "ram": mem.split(":")[1].strip(),
        "python": sys.version.split()[0],
        "hostname_omitted": True,
    }


def tool_ver() -> dict:
    def first(cmd):
        r = run(cmd)
        return (r.stdout or r.stderr).splitlines()[0] if (r.stdout or r.stderr) else ""

    sf = run([SF], input="uci\nquit\n")
    name = next((ln for ln in sf.stdout.splitlines() if ln.startswith("id name")), "Stockfish")
    return {
        "blood": first(["blood", "--version"]),
        "g++": first(["g++", "--version"]),
        "rustc": first(["rustc", "--version"]),
        "stockfish": name,
        "weiss": "Weiss 2.0 (built -O3 -flto -march=native, PGO skipped)",
        "fastchess": first([FASTCHESS, "-version"]) or first([FASTCHESS, "--version"]),
        "python": sys.version.split()[0],
    }


def timed_build(name: str, cwd: Path, cmd: list[str], binary: Path) -> dict:
    t0 = time.perf_counter()
    r = run(cmd, cwd=cwd, timeout=180)
    dt = time.perf_counter() - t0
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit(f"build failed: {name}")
    return {
        "seconds": dt,
        "binary": str(binary),
        "bytes": binary.stat().st_size if binary.exists() else 0,
        "cmd": " ".join(cmd),
    }


def pin(cmd: list[str]) -> list[str]:
    return ["taskset", "-c", CORE, *cmd]


def perft_once(kind: str, fen: str, depth: int) -> tuple[float, int]:
    t0 = time.perf_counter()
    if kind == "stockfish":
        pos = "position startpos" if fen == START else f"position fen {fen}"
        r = run(pin([SF]), input=f"{pos}\ngo perft {depth}\nquit\n", timeout=300)
        dt = time.perf_counter() - t0
        n = int(next(ln for ln in r.stdout.splitlines() if "Nodes searched" in ln).split()[-1])
        return dt, n
    if kind == "blood":
        pos = "position startpos" if fen == START else f"position fen {fen}"
        r = run(pin([str(BLOOD)]), input=f"{pos}\ngo perft {depth}\nquit\n", timeout=300)
        dt = time.perf_counter() - t0
        n = int(next(ln for ln in r.stdout.splitlines() if "Nodes searched" in ln).split()[-1])
        return dt, n
    bin_path = str(CPP if kind == "cpp" else RUST)
    cmd = pin([bin_path, "perft", str(depth)])
    if fen != START:
        cmd.extend(fen.split())
    r = run(cmd, timeout=300)
    dt = time.perf_counter() - t0
    n = int(r.stdout.split()[0])
    return dt, n


def repeat_job(kind: str, fen: str, depth: int, warmup: int, reps: int) -> dict:
    for _ in range(warmup):
        perft_once(kind, fen, depth)
    times = []
    nodes = None
    for _ in range(reps):
        dt, n = perft_once(kind, fen, depth)
        times.append(dt)
        nodes = n
    st = summarize(times)
    return {
        "engine": kind,
        "fen": fen,
        "depth": depth,
        "nodes": nodes,
        "bulk_leaf_count": kind != "stockfish" or True,
        "warmup": warmup,
        "repeats": reps,
        "wall_s": st,
        "noisy": noisy(st),
        "pinned_core": CORE,
    }


def search_once(kind: str, fen: str, depth: int) -> dict:
    path = {"blood": str(BLOOD), "cpp": str(CPP), "rust": str(RUST), "stockfish": SF}[kind]
    pos = "position startpos" if fen == START else f"position fen {fen}"
    extra = ["setoption name Hash value 16"]
    if kind == "stockfish":
        extra.append("setoption name Threads value 1")
    p = subprocess.Popen(
        pin([path]),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        bufsize=1,
    )
    assert p.stdin and p.stdout

    def send(s: str) -> None:
        p.stdin.write(s + "\n")
        p.stdin.flush()

    send("uci")
    while True:
        ln = p.stdout.readline()
        if not ln or ln.strip() == "uciok":
            break
    for e in extra:
        send(e)
    send("isready")
    while True:
        ln = p.stdout.readline()
        if not ln or ln.strip() == "readyok":
            break
    send(pos)
    t0 = time.perf_counter()
    send(f"go depth {depth}")
    infos = []
    bm = ""
    end = time.time() + 120
    while time.time() < end:
        ln = p.stdout.readline()
        if not ln:
            break
        s = ln.strip()
        if s.startswith("info depth"):
            infos.append(s)
        if s.startswith("bestmove"):
            bm = s
            break
    dt = time.perf_counter() - t0
    send("quit")
    try:
        p.wait(timeout=3)
    except Exception:
        p.kill()
    nps = nodes = reached = 0
    for ln in infos:
        m = re.search(r"depth (\d+)", ln)
        if m:
            reached = int(m.group(1))
        m = re.search(r"nodes (\d+)", ln)
        if m:
            nodes = int(m.group(1))
        m = re.search(r"nps (\d+)", ln)
        if m:
            nps = int(m.group(1))
    return {"wall_s": dt, "nps": nps, "nodes": nodes, "depth": reached, "bestmove": bm}


def repeat_search(kind: str, fen: str, depth: int, warmup: int, reps: int) -> dict:
    for _ in range(warmup):
        search_once(kind, fen, depth)
    walls, nps, nodes = [], [], []
    last = {}
    for _ in range(reps):
        last = search_once(kind, fen, depth)
        walls.append(last["wall_s"])
        nps.append(float(last["nps"]))
        nodes.append(float(last["nodes"]))
    wst, nst = summarize(walls), summarize(nps)
    return {
        "engine": kind,
        "fen": fen,
        "target_depth": depth,
        "reached_depth": last.get("depth"),
        "nodes_median": median(nodes),
        "wall_s": wst,
        "nps": nst,
        "noisy": noisy(wst) or noisy(nst),
        "note": "NPS and depth are not comparable across engines with different search/eval"
        if kind == "stockfish"
        else "same-algorithm search kernel as Blood",
    }


def child_rss_kib(pid: int) -> int:
    try:
        for ln in Path(f"/proc/{pid}/status").read_text().splitlines():
            if ln.startswith("VmHWM:"):
                return int(ln.split()[1])
    except FileNotFoundError:
        return 0
    return 0


def peak_rss(cmd: list[str], stdin: str, timeout: float = 30.0) -> dict:
    t0 = time.perf_counter()
    p = subprocess.Popen(pin(cmd), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    peak = 0
    assert p.stdin is not None
    p.stdin.write(stdin)
    p.stdin.close()
    end = time.time() + timeout
    while p.poll() is None and time.time() < end:
        peak = max(peak, child_rss_kib(p.pid))
        time.sleep(0.002)
    try:
        out, _ = p.communicate(timeout=2)
    except Exception:
        p.kill()
        out = ""
    peak = max(peak, child_rss_kib(p.pid) if p.pid else 0)
    return {"wall_s": time.perf_counter() - t0, "rss_kib": peak, "stdout_tail": (out or "")[-200:]}


def startup_once(path: str) -> float:
    t0 = time.perf_counter()
    run(pin([path]), input="uci\nisready\nquit\n", timeout=10)
    return time.perf_counter() - t0


def parse_fastchess(text: str) -> dict:
    # Results of blood-chess vs sf1320 (...):
    # Games: 16, Wins: 10, Losses: 4, Draws: 2
    # Elo: 123.4 +/- 45.6
    m = re.search(r"Results of (\S+) vs (\S+)", text)
    g = re.search(r"Games:\s+(\d+),\s+Wins:\s+(\d+),\s+Losses:\s+(\d+),\s+Draws:\s+(\d+)", text)
    elo_m = re.search(r"Elo:\s+([+-]?\d+(?:\.\d+)?|inf|-inf)\s+\+/-\s+([+-]?\d+(?:\.\d+)?|-nan|nan)", text, re.I)
    llr = re.search(r"Ptnml\(0-2\):\s+\[([^\]]+)\]", text)
    crashes = len(re.findall(r"disconnect|crash|stall|illegal move", text, re.I))
    forfeits = len(re.findall(r"timeout|time forfeit|loses on time", text, re.I))
    out = {"raw_tail": text[-2500:]}
    if m:
        out["engine"] = m.group(1)
        out["opponent"] = m.group(2).split()[0]
    if g:
        out.update(
            {
                "games": int(g.group(1)),
                "wins": int(g.group(2)),
                "losses": int(g.group(3)),
                "draws": int(g.group(4)),
            }
        )
        w, l, d, n = out["wins"], out["losses"], out["draws"], out["games"]
        if n:
            score = (w + 0.5 * d) / n
            out["score"] = score
            if 0 < score < 1:
                elo = 400.0 * math.log10(score / (1.0 - score))
                # 95% interval from binomial-ish score variance
                var = (score * (1 - score) + d * 0.25 / n) / n
                se = (400.0 / math.log(10)) * (var ** 0.5) / (score * (1 - score))
                out["elo_diff"] = elo
                out["elo_err_95"] = 1.96 * se
                out["elo_source"] = "logistic from WDL (fastchess inf/nan when score is 0 or 1)"
            else:
                out["elo_diff"] = None
                out["elo_err_95"] = None
                out["elo_note"] = "no finite Elo: perfect or zero score in this sample"
    if elo_m:
        try:
            ev = float(elo_m.group(1))
            er = float(elo_m.group(2))
            if math.isfinite(ev) and math.isfinite(er):
                out["fastchess_elo"] = ev
                out["fastchess_elo_err"] = er
        except ValueError:
            pass
    if llr:
        out["ptnml"] = llr.group(1)
    out["crashes"] = crashes
    out["time_forfeits"] = forfeits
    return out


def play_match(name: str, opp_cmd: list[str], opp_name: str, rounds: int, tc: str, pgn_name: str, extra_opp: list[str] | None = None) -> dict:
    TMP.mkdir(exist_ok=True)
    PGN.mkdir(exist_ok=True)
    pgn = PGN / pgn_name
    cmd = [
        FASTCHESS,
        "-engine",
        f"cmd={BLOOD}",
        "name=blood-chess",
        "option.Hash=16",
        "-engine",
        *opp_cmd,
        f"name={opp_name}",
        "option.Hash=16",
        "option.Threads=1",
        *(extra_opp or []),
        "-each",
        f"tc={tc}",
        "option.Hash=16",
        "-rounds",
        str(rounds),
        "-repeat",
        "-concurrency",
        "1",
        "-openings",
        f"file={ROOT / 'tests/openings.epd'}",
        "format=epd",
        "order=sequential",
        "-pgnout",
        f"file={pgn}",
        "notation=san",
        "-recover",
        "-resign",
        "movecount=3",
        "score=800",
        "-draw",
        "movenumber=40",
        "movecount=8",
        "score=10",
    ]
    print("  fastchess", name, "rounds", rounds)
    r = run(cmd, timeout=1800)
    log = (r.stdout or "") + "\n" + (r.stderr or "")
    (TMP / f"{pgn_name}.log").write_text(log)
    parsed = parse_fastchess(log)
    parsed.update({"name": name, "tc": tc, "rounds": rounds, "pgn": str(pgn), "returncode": r.returncode})
    print("   ", parsed.get("wins"), parsed.get("draws"), parsed.get("losses"), "elo", parsed.get("elo_diff"))
    return parsed


def illegal_in_pgn(paths: list[Path]) -> dict:
    import chess.pgn

    games = 0
    illegal = 0
    for path in paths:
        if not path.exists():
            continue
        with path.open() as f:
            while True:
                g = chess.pgn.read_game(f)
                if g is None:
                    break
                games += 1
                board = g.board()
                for mv in g.mainline_moves():
                    if mv not in board.legal_moves:
                        illegal += 1
                        break
                    board.push(mv)
    return {"games": games, "illegal_move_games": illegal, "ok": illegal == 0}


def tactics_rate(path: str, movetime: int) -> dict:
    import chess

    cases = []
    for line in (ROOT / "tests/tactics.epd").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or " bm " not in line:
            continue
        fen, rest = line.split(" bm ", 1)
        bms = rest.split(";")[0].strip().split()
        cases.append((fen.strip(), bms))
    p = subprocess.Popen(
        pin([path]),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        bufsize=1,
    )
    assert p.stdin and p.stdout

    def send(s: str) -> None:
        p.stdin.write(s + "\n")
        p.stdin.flush()

    def until(prefix: str, timeout: float = 20.0) -> str:
        end = time.time() + timeout
        last = ""
        while time.time() < end:
            line = p.stdout.readline()
            if not line:
                break
            last = line.strip()
            if last.startswith(prefix) or last == prefix:
                return last
        return last

    send("uci")
    until("uciok")
    send("isready")
    until("readyok")
    solved = 0
    details = []
    for fen, bms in cases:
        send(f"position fen {fen}")
        send(f"go movetime {movetime}")
        bm_line = until("bestmove", timeout=15)
        bm = bm_line.split()[1] if bm_line.startswith("bestmove") else "0000"
        b = chess.Board(fen)
        ok = False
        try:
            um = chess.Move.from_uci(bm)
            san = b.san(um)
            parsed = []
            for x in bms:
                try:
                    parsed.append(b.parse_san(x))
                except Exception:
                    pass
            ok = um in parsed or san in bms
        except Exception:
            ok = False
        if ok:
            solved += 1
        details.append({"fen": fen, "bm": bms, "got": bm, "ok": ok})
    send("quit")
    try:
        p.wait(timeout=3)
    except Exception:
        p.kill()
    return {"solved": solved, "total": len(cases), "movetime_ms": movetime, "rate": solved / max(1, len(cases)), "cases": details}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-matches", action="store_true")
    ap.add_argument("--only-matches", action="store_true")
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    TMP.mkdir(exist_ok=True)
    PGN.mkdir(exist_ok=True)
    warmup, reps = (1, 3) if args.quick else (1, 5)

    if args.only_matches:
        prev = json.loads((BENCH / "results.json").read_text()) if (BENCH / "results.json").exists() else {}
        print("== tactics (persistent UCI) ==")
        prev["tactics"] = {
            "blood": tactics_rate(str(BLOOD), 200),
            "stockfish": tactics_rate(SF, 200),
        }
        print("  blood", prev["tactics"]["blood"]["solved"], "/", prev["tactics"]["blood"]["total"])
        print("  sf", prev["tactics"]["stockfish"]["solved"], "/", prev["tactics"]["stockfish"]["total"])
        print("== matches ==")
        tc = "0.8+0.08"
        prev["match_time_control"] = tc
        prev["match_note"] = (
            "Elo is the fastchess logistic difference versus this opponent at this time control. "
            "Stockfish UCI_Elo uses Stockfish's own calibration, not FIDE or CCRL."
        )
        prev["matches"] = [
            play_match("vs_sf1320", [f"cmd={SF}"], "sf1320", 8, tc, "vs_sf1320.pgn", ["option.UCI_LimitStrength=true", "option.UCI_Elo=1320"]),
            play_match("vs_sf1600", [f"cmd={SF}"], "sf1600", 8, tc, "vs_sf1600.pgn", ["option.UCI_LimitStrength=true", "option.UCI_Elo=1600"]),
            play_match("vs_sf1900", [f"cmd={SF}"], "sf1900", 8, tc, "vs_sf1900.pgn", ["option.UCI_LimitStrength=true", "option.UCI_Elo=1900"]),
            play_match("vs_weiss", [f"cmd={WEISS}"], "weiss", 6, tc, "vs_weiss.pgn"),
            play_match("vs_sf_full", [f"cmd={SF}"], "sf19", 4, tc, "vs_sf_full.pgn"),
        ]
        pgns = list(PGN.glob("*.pgn"))
        prev["illegal_moves"] = illegal_in_pgn(pgns)
        sample = PGN / "sample.pgn"
        if pgns:
            sample.write_text(pgns[0].read_text()[:12000])
        (BENCH / "results.json").write_text(json.dumps(prev, indent=2) + "\n")
        print("wrote", BENCH / "results.json")
        return 0

    print("== builds ==")
    compiles = {}
    compiles["blood"] = timed_build(
        "blood",
        ROOT,
        ["env", "BLOOD_TOOLCHAIN=0.0.28", "blood", "build", "--release", "-o", "blood-chess"],
        BLOOD,
    )
    compiles["cpp"] = timed_build("cpp", ROOT / "peers/cpp", ["make", "-B"], CPP)
    compiles["rust"] = timed_build(
        "rust",
        ROOT / "peers/rust",
        ["env", "CARGO_INCREMENTAL=0", "RUSTFLAGS=-C target-cpu=native", "cargo", "build", "--release"],
        RUST,
    )

    results = {
        "experiment": "blood-chess",
        "blood": "0.0.28",
        "algorithm": "from-scratch UCI chess engine: magic bitboards, legal movegen, handwritten eval, single-thread PVS",
        "speedup_definition": "peer_median_wall_s / blood_median_wall_s for perft/search wall time; >1 means Blood finished sooner. Match Elo is blood minus opponent.",
        "bulk_leaf_count": "Blood, C++, and Rust bulk-count depth-1 leaves (return legal move count without walking into them). Stockfish 19 `go perft` also bulk-counts; it is an established-engine reference, not a same-algorithm port.",
        "nps_caveat": "Nodes/second and time-to-depth are not comparable across engines with different search and evaluation. Do not read Blood NPS vs Stockfish as a like-for-like win.",
        "tie_band": "speedup inside 0.95–1.05 is a tie",
        "machine": machine(),
        "tools": tool_ver(),
        "compile": compiles,
        "jobs": [],
        "search": [],
        "startup": {},
        "rss": {},
        "tactics": {},
        "matches": [],
        "illegal_moves": {},
    }

    print("== perft ==")
    jobs = [
        ("light", START, 5),
        ("medium", START, 6),
        ("medium-kiwi", KIWI, 4),
        ("heavy-pos3", POS3, 6),
        ("heavy-kiwi", KIWI, 5) if not args.quick else ("heavy-kiwi", KIWI, 4),
    ]
    engines = ["blood", "cpp", "rust", "stockfish"]
    for label, fen, depth in jobs:
        for eng in engines:
            print(f"  {label} {eng} d{depth}")
            j = repeat_job(eng, fen, depth, warmup, reps)
            j["group"] = "perft"
            j["label"] = label
            results["jobs"].append(j)

    print("== search kernel ==")
    for eng in ["blood", "cpp", "rust", "stockfish"]:
        print("  search", eng, "d8")
        results["search"].append(repeat_search(eng, START, 8 if not args.quick else 6, warmup, reps))

    print("== startup / rss / tactics ==")
    starts = {}
    for name, path in [("blood", str(BLOOD)), ("cpp", str(CPP)), ("rust", str(RUST)), ("stockfish", SF)]:
        xs = [startup_once(path) for _ in range(reps + 1)][1:]
        starts[name] = summarize(xs)
        rss = peak_rss(
            [path],
            "uci\nsetoption name Hash value 16\nposition startpos\ngo depth 6\nquit\n",
            timeout=30,
        )
        results["rss"][name] = rss
        print(f"  {name} startup {starts[name]['median']*1000:.2f} ms rss {rss['rss_kib']} KiB")
    results["startup"] = starts
    results["tactics"] = {
        "blood": tactics_rate(str(BLOOD), 200),
        "stockfish": tactics_rate(SF, 200),
    }

    if not args.skip_matches:
        print("== matches (not concurrent with timing; concurrency=1) ==")
        tc = "0.8+0.08"
        results["match_time_control"] = tc
        results["match_note"] = (
            "Elo is the fastchess logistic difference versus this opponent at this time control. "
            "Stockfish UCI_Elo uses Stockfish's own calibration, not FIDE or CCRL."
        )
        results["matches"].append(
            play_match("vs_sf1320", [f"cmd={SF}"], "sf1320", 8, tc, "vs_sf1320.pgn", ["option.UCI_LimitStrength=true", "option.UCI_Elo=1320"])
        )
        results["matches"].append(
            play_match("vs_sf1600", [f"cmd={SF}"], "sf1600", 8, tc, "vs_sf1600.pgn", ["option.UCI_LimitStrength=true", "option.UCI_Elo=1600"])
        )
        results["matches"].append(
            play_match("vs_sf1900", [f"cmd={SF}"], "sf1900", 8, tc, "vs_sf1900.pgn", ["option.UCI_LimitStrength=true", "option.UCI_Elo=1900"])
        )
        results["matches"].append(play_match("vs_weiss", [f"cmd={WEISS}"], "weiss", 6, tc, "vs_weiss.pgn"))
        results["matches"].append(play_match("vs_sf_full", [f"cmd={SF}"], "sf19", 4, tc, "vs_sf_full.pgn"))
        pgns = list(PGN.glob("*.pgn"))
        results["illegal_moves"] = illegal_in_pgn(pgns)
        sample = PGN / "sample.pgn"
        if pgns:
            sample.write_text(pgns[0].read_text()[:8000])

    (BENCH / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print("wrote", BENCH / "results.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
