#!/usr/bin/env python3
"""Timing, RSS, matches, and tactics campaign for blood-chess.

Perft and search times are measured on a persistent UCI session: start the
engine once, wait for readyok, then time only from sending `go` until it
completes. Startup (uci/isready) is reported separately.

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
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = Path(__file__).resolve().parent
TMP = BENCH / "tmp"
PGN = BENCH / "pgn"
BOOK = BENCH / "book" / "8moves_v3.pgn"
BOOK_URL = "https://github.com/official-stockfish/books/raw/master/8moves_v3.pgn.zip"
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
SEARCH_DEPTH = 11
WAC_MOVETIME_MS = 100
MATCH_TC = "5+0.05"
BOOK_FILE = BOOK


def run(cmd, **kw):
    return subprocess.run(cmd, text=True, capture_output=True, **kw)


def median(xs: list[float]) -> float:
    return statistics.median(xs) if xs else float("nan")


def geomean(xs: list[float]) -> float:
    xs = [x for x in xs if x > 0]
    return math.exp(sum(math.log(x) for x in xs) / len(xs)) if xs else float("nan")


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
        "clang++": first(["clang++", "--version"]),
        "cxx_used": "g++ (clang++ 18 present but missing libstdc++ headers in this image)",
        "rustc": first(["rustc", "--version"]),
        "stockfish": name,
        "weiss": "Weiss 2.0 (built -O3 -flto -march=native, PGO skipped)",
        "fastchess": first([FASTCHESS, "-version"]) or first([FASTCHESS, "--version"]),
        "python": sys.version.split()[0],
        "blood_cpu": os.environ.get("BLOOD_CPU", "native"),
    }


def pin(cmd: list[str]) -> list[str]:
    return ["taskset", "-c", CORE, *cmd]


def ensure_book() -> Path:
    BOOK.parent.mkdir(parents=True, exist_ok=True)
    if BOOK.exists() and BOOK.stat().st_size > 1_000_000:
        return BOOK
    z = BOOK.parent / "8moves_v3.pgn.zip"
    print("  downloading 8moves_v3.pgn from official-stockfish/books")
    r = run(["curl", "-fL", "--retry", "3", "-o", str(z), BOOK_URL], timeout=120)
    if r.returncode != 0:
        raise SystemExit("failed to download opening book")
    run(["unzip", "-o", str(z), "-d", str(BOOK.parent)], timeout=30)
    if not BOOK.exists():
        raise SystemExit("book zip did not contain 8moves_v3.pgn")
    return BOOK


class PersistentUCI:
    """One engine process. Time only the go ... completion window."""

    def __init__(self, path: str, hash_mb: int = 16, threads: int = 1):
        self.path = path
        self.p = subprocess.Popen(
            pin([path]),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        assert self.p.stdin and self.p.stdout
        self.send("uci")
        self.until(lambda s: s == "uciok", 30)
        self.send(f"setoption name Hash value {hash_mb}")
        self.send(f"setoption name Threads value {threads}")
        self.send("isready")
        self.until(lambda s: s == "readyok", 30)

    def send(self, line: str) -> None:
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()

    def until(self, pred, timeout: float) -> list[str]:
        lines: list[str] = []
        end = time.time() + timeout
        while time.time() < end:
            ln = self.p.stdout.readline()
            if not ln:
                raise TimeoutError(f"{self.path}: stdout closed; last={lines[-6:]}")
            s = ln.rstrip("\n")
            lines.append(s)
            if pred(s):
                return lines
        raise TimeoutError(f"{self.path}: timeout; last={lines[-6:]}")

    def position(self, fen: str) -> None:
        if fen == START:
            self.send("position startpos")
        else:
            self.send(f"position fen {fen}")

    def perft(self, fen: str, depth: int, timeout: float = 300.0) -> tuple[float, int]:
        self.position(fen)
        t0 = time.perf_counter()
        self.send(f"go perft {depth}")
        lines = self.until(lambda s: "Nodes searched" in s, timeout)
        dt = time.perf_counter() - t0
        n = int(next(ln for ln in lines if "Nodes searched" in ln).split()[-1])
        return dt, n

    def search(self, fen: str, depth: int, timeout: float = 120.0, clear_tt: bool = True) -> dict:
        if clear_tt:
            self.send("ucinewgame")
            self.send("isready")
            self.until(lambda s: s == "readyok", 30)
        self.position(fen)
        t0 = time.perf_counter()
        self.send(f"go depth {depth}")
        lines = self.until(lambda s: s.startswith("bestmove"), timeout)
        dt = time.perf_counter() - t0
        nodes = nps = reached = 0
        bm = lines[-1] if lines else ""
        for ln in lines:
            m = re.search(r"depth (\d+)", ln)
            if m and ln.startswith("info"):
                reached = int(m.group(1))
            m = re.search(r"nodes (\d+)", ln)
            if m:
                nodes = int(m.group(1))
            m = re.search(r"nps (\d+)", ln)
            if m:
                nps = int(m.group(1))
        return {"wall_s": dt, "nodes": nodes, "nps": nps, "depth": reached, "bestmove": bm}

    def close(self) -> None:
        try:
            self.send("quit")
            self.p.wait(timeout=3)
        except Exception:
            self.p.kill()


def load_search_fens() -> list[tuple[str, str]]:
    import chess

    rows = []
    for line in (ROOT / "tests/search_bench.epd").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        fen = line.split(";")[0].strip()
        ident = "pos"
        m = re.search(r'id "([^"]+)"', line)
        if m:
            ident = m.group(1)
        b = chess.Board(fen)
        if not b.is_valid():
            raise SystemExit(f"illegal search_bench fen {ident}: {fen} status={b.status()}")
        rows.append((ident, fen))
    return rows


def descendants(pid: int) -> list[int]:
    out = []
    try:
        for tid in Path(f"/proc/{pid}/task").iterdir():
            c = tid / "children"
            if c.exists():
                for x in c.read_text().split():
                    k = int(x)
                    out.append(k)
                    out.extend(descendants(k))
    except FileNotFoundError:
        pass
    return out


def vm(pid: int, key: str = "VmHWM") -> int:
    try:
        for ln in Path(f"/proc/{pid}/status").read_text().splitlines():
            if ln.startswith(key + ":"):
                return int(ln.split()[1])
    except FileNotFoundError:
        return 0
    return 0


def peak_rss_search(path: str) -> dict:
    p = subprocess.Popen(
        pin([path]),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        bufsize=1,
    )
    assert p.stdin and p.stdout
    done = {"bm": False}

    def reader():
        while True:
            line = p.stdout.readline()
            if not line:
                break
            if line.startswith("bestmove"):
                done["bm"] = True
                break

    th = threading.Thread(target=reader, daemon=True)
    th.start()
    p.stdin.write("uci\nsetoption name Hash value 16\nsetoption name Threads value 1\nisready\nposition startpos\ngo depth 8\n")
    p.stdin.flush()
    peak = 0
    end = time.time() + 30
    while time.time() < end and not done["bm"] and p.poll() is None:
        pids = [p.pid] + descendants(p.pid)
        hwms = [vm(x) for x in pids]
        peak = max(peak, max(hwms) if hwms else 0)
        time.sleep(0.002)
    try:
        p.stdin.write("quit\n")
        p.stdin.flush()
        p.wait(timeout=3)
    except Exception:
        p.kill()
    return {"rss_kib": peak, "waited_bestmove": done["bm"], "note": "max VmHWM in process tree during go depth 8 Hash=16"}


def timed_build(name: str, cwd: Path, cmd: list[str], binary: Path, env: dict | None = None) -> dict:
    t0 = time.perf_counter()
    r = run(cmd, cwd=cwd, timeout=300, env={**os.environ, **(env or {})})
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


def startup_once(path: str) -> float:
    t0 = time.perf_counter()
    run(pin([path]), input="uci\nisready\nquit\n", timeout=10)
    return time.perf_counter() - t0


def parse_fastchess(text: str) -> dict:
    m = None
    for m in re.finditer(r"Results of (\S+) vs (\S+)", text):
        pass
    g = None
    for g in re.finditer(r"Games:\s+(\d+),\s+Wins:\s+(\d+),\s+Losses:\s+(\d+),\s+Draws:\s+(\d+)", text):
        pass
    elo_m = None
    for elo_m in re.finditer(r"Elo:\s+([+-]?\d+(?:\.\d+)?|inf|-inf)\s+\+/-\s+([+-]?\d+(?:\.\d+)?|-nan|nan)", text, re.I):
        pass
    llr = None
    for llr in re.finditer(r"Ptnml\(0-2\):\s+\[([^\]]+)\]", text):
        pass
    crashes = len(re.findall(r"disconnect|crash|stall|illegal move", text, re.I))
    forfeits = len(re.findall(r"timeout|time forfeit|loses on time", text, re.I))
    out = {"raw_tail": text[-2500:]}
    if m:
        out["engine"] = m.group(1)
        out["opponent"] = m.group(2).split()[0]
    if g:
        out.update({"games": int(g.group(1)), "wins": int(g.group(2)), "losses": int(g.group(3)), "draws": int(g.group(4))})
        w, l, d, n = out["wins"], out["losses"], out["draws"], out["games"]
        if n:
            score = (w + 0.5 * d) / n
            out["score"] = score
            if 0 < score < 1:
                elo = 400.0 * math.log10(score / (1.0 - score))
                var = (score * (1 - score) + d * 0.25 / n) / n
                se = (400.0 / math.log(10)) * (var ** 0.5) / (score * (1 - score))
                out["elo_diff"] = elo
                out["elo_err_95"] = 1.96 * se
                out["elo_source"] = "logistic from WDL at this TC; Stockfish UCI_Elo calibration, not FIDE/CCRL"
            else:
                out["elo_diff"] = None
                out["elo_err_95"] = None
                out["elo_note"] = "no finite Elo: perfect or zero score in this sample"
    if elo_m:
        try:
            ev, er = float(elo_m.group(1)), float(elo_m.group(2))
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


def play_match(name: str, opp_cmd: list[str], opp_name: str, rounds: int, tc: str, pgn_name: str, extra_opp: list[str] | None = None, concurrency: int = 3) -> dict:
    TMP.mkdir(exist_ok=True)
    PGN.mkdir(exist_ok=True)
    pgn = PGN / pgn_name
    book = ensure_book()
    cmd = [
        FASTCHESS,
        "-engine", f"cmd={BLOOD}", "name=blood-chess", "option.Hash=16",
        "-engine", *opp_cmd, f"name={opp_name}", "option.Hash=16", "option.Threads=1",
        *(extra_opp or []),
        "-each", f"tc={tc}", "option.Hash=16",
        "-rounds", str(rounds),
        "-repeat",
        "-concurrency", str(concurrency),
        "-openings", f"file={book}", "format=pgn", "order=random",
        "-pgnout", f"file={pgn}", "notation=san",
        "-recover",
        "-resign", "movecount=3", "score=800",
        "-draw", "movenumber=40", "movecount=8", "score=10",
    ]
    print("  fastchess", name, "rounds", rounds, "conc", concurrency, "tc", tc)
    r = run(cmd, timeout=max(3600, rounds * 40))
    log = (r.stdout or "") + "\n" + (r.stderr or "")
    (TMP / f"{pgn_name}.log").write_text(log)
    parsed = parse_fastchess(log)
    pgn_wdl = illegal_in_pgn([pgn])
    # Prefer PGN walk for WDL: fastchess prints rolling Results lines.
    import chess.pgn as _pgn

    wins = losses = draws = 0
    if pgn.exists():
        with pgn.open() as f:
            while True:
                g = _pgn.read_game(f)
                if g is None:
                    break
                w = (g.headers.get("White") or "")
                res = g.headers.get("Result") or "*"
                blood_white = "blood" in w.lower()
                if res == "1-0":
                    if blood_white:
                        wins += 1
                    else:
                        losses += 1
                elif res == "0-1":
                    if blood_white:
                        losses += 1
                    else:
                        wins += 1
                elif res == "1/2-1/2":
                    draws += 1
        n = wins + losses + draws
        if n:
            parsed.update({"games": n, "wins": wins, "losses": losses, "draws": draws})
            score = (wins + 0.5 * draws) / n
            parsed["score"] = score
            if 0 < score < 1:
                elo = 400.0 * math.log10(score / (1.0 - score))
                var = (score * (1 - score) + draws * 0.25 / n) / n
                se = (400.0 / math.log(10)) * (var ** 0.5) / (score * (1 - score))
                parsed["elo_diff"] = elo
                parsed["elo_err_95"] = 1.96 * se
                parsed["elo_source"] = "logistic from PGN WDL at this TC; Stockfish UCI_Elo calibration, not FIDE/CCRL"
            parsed["wdl_source"] = "pgn"
    parsed.update({"name": name, "tc": tc, "rounds": rounds, "concurrency": concurrency, "pgn": str(pgn), "returncode": r.returncode, "book": "8moves_v3.pgn (official-stockfish/books)", "pgn_walk": pgn_wdl})
    print("   ", parsed.get("wins"), parsed.get("draws"), parsed.get("losses"), "elo", parsed.get("elo_diff"), "±", parsed.get("elo_err_95"), "games", parsed.get("games"))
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


def tactics_wac(path: str, movetime: int) -> dict:
    import chess

    cases = []
    for line in (ROOT / "tests/wac.epd").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        board = chess.Board()
        try:
            ops = board.set_epd(line)
        except Exception:
            continue
        bms = ops.get("bm") or []
        if not bms:
            continue
        cases.append((board.fen(), [board.san(m) if hasattr(m, "from_square") else str(m) for m in bms], bms))
    eng = PersistentUCI(path)
    solved = 0
    details = []
    for fen, bm_san, bm_moves in cases:
        eng.position(fen)
        t0 = time.perf_counter()
        eng.send(f"go movetime {movetime}")
        lines = eng.until(lambda s: s.startswith("bestmove"), timeout=max(5, movetime / 1000 + 5))
        bm_line = lines[-1]
        bm = bm_line.split()[1] if bm_line.startswith("bestmove") else "0000"
        b = chess.Board(fen)
        ok = False
        try:
            um = chess.Move.from_uci(bm)
            san = b.san(um)
            ok = um in bm_moves or san in bm_san
        except Exception:
            ok = False
        if ok:
            solved += 1
        if not ok:
            details.append({"fen": fen, "bm": bm_san, "got": bm, "ok": False})
        _ = t0
    eng.close()
    return {"solved": solved, "total": len(cases), "movetime_ms": movetime, "rate": solved / max(1, len(cases)), "suite": "WAC 300 (arasan wacnew.epd)", "misses": details[:40]}


def disasm_counts(binary: Path) -> dict:
    r = run(["bash", "-lc", f"objdump -d {binary} | grep -c popcnt; objdump -d {binary} | grep -c tzcnt"], timeout=30)
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip().isdigit()]
    return {"popcnt": int(lines[0]) if lines else 0, "tzcnt": int(lines[1]) if len(lines) > 1 else 0}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-matches", action="store_true")
    ap.add_argument("--skip-builds", action="store_true")
    ap.add_argument("--skip-perft", action="store_true")
    ap.add_argument("--only-matches", action="store_true")
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    TMP.mkdir(exist_ok=True)
    PGN.mkdir(exist_ok=True)
    warmup, reps = (1, 3) if args.quick else (1, 5)
    search_depth = 8 if args.quick else SEARCH_DEPTH

    if args.only_matches:
        prev = json.loads((BENCH / "results.json").read_text()) if (BENCH / "results.json").exists() else {}
        return run_matches(prev, args.quick)

    prev = json.loads((BENCH / "results.json").read_text()) if (BENCH / "results.json").exists() else {}
    compiles = {}
    if args.skip_builds and prev.get("compile"):
        compiles = prev["compile"]
        print("== reuse compile times ==")
    else:
        print("== clean builds ==")
        env_blood = {**os.environ, "BLOOD_TOOLCHAIN": "0.0.28", "BLOOD_CPU": "native", "BLOOD_OBJ_CACHE": "0"}
        shutil.rmtree(ROOT / ".blood", ignore_errors=True)
        if (ROOT / "blood-chess").exists():
            (ROOT / "blood-chess").unlink()
        compiles["blood_clean"] = timed_build(
            "blood-clean", ROOT,
            ["blood", "build", "--release", "-o", "blood-chess"],
            BLOOD, env=env_blood,
        )
        compiles["blood_incremental"] = timed_build(
            "blood-incr", ROOT,
            ["blood", "build", "--release", "-o", "blood-chess"],
            BLOOD, env={**os.environ, "BLOOD_TOOLCHAIN": "0.0.28", "BLOOD_CPU": "native"},
        )
        run(["make", "clean"], cwd=ROOT / "peers/cpp")
        compiles["cpp_clean"] = timed_build("cpp-clean", ROOT / "peers/cpp", ["make", "-B", "CXX=g++"], CPP)
        compiles["cpp_incremental"] = timed_build("cpp-incr", ROOT / "peers/cpp", ["make"], CPP)
        run(["cargo", "clean"], cwd=ROOT / "peers/rust")
        rust_env = {**os.environ, "CARGO_INCREMENTAL": "0", "RUSTFLAGS": "-C target-cpu=native"}
        compiles["rust_clean"] = timed_build(
            "rust-clean", ROOT / "peers/rust",
            ["cargo", "build", "--release"], RUST, env=rust_env,
        )
        compiles["rust_incremental"] = timed_build(
            "rust-incr", ROOT / "peers/rust",
            ["cargo", "build", "--release"], RUST, env=rust_env,
        )
        compiles["blood"] = {**compiles["blood_clean"], "note": "clean: BLOOD_OBJ_CACHE=0 and .blood removed; BLOOD_CPU=native"}
        compiles["cpp"] = {**compiles["cpp_clean"], "note": "g++ -O3 -march=native; clang++ 18 lacks libstdc++ headers here"}
        compiles["rust"] = {**compiles["rust_clean"], "note": "rustc stable, RUSTFLAGS=-C target-cpu=native, cargo clean"}
        for k in ("blood_clean", "blood_incremental", "cpp_clean", "cpp_incremental", "rust_clean", "rust_incremental"):
            print(f"  {k}: {compiles[k]['seconds']:.3f}s  {compiles[k]['bytes']} bytes")

    engines = {
        "blood": str(BLOOD),
        "cpp": str(CPP),
        "rust": str(RUST),
        "stockfish": SF,
    }

    results = {
        "experiment": "blood-chess",
        "blood": "0.0.28",
        "algorithm": "from-scratch UCI chess engine: magic bitboards, legal movegen, handwritten eval, single-thread PVS",
        "speedup_definition": "peer_median_wall_s / blood_median_wall_s for perft/search wall time; >1 means Blood finished sooner.",
        "timing_method": "persistent UCI: start once, readyok, then time only go perft / go depth until completion. Startup reported separately.",
        "bulk_leaf_count": "Blood, C++, and Rust bulk-count depth-1 leaves. Stockfish 19 go perft also bulk-counts; it is a reference, not a same-algorithm port.",
        "nps_caveat": "Nodes/second and depth are not comparable across engines with different search and evaluation.",
        "tie_band": "speedup inside 0.95–1.05 is a tie",
        "machine": machine(),
        "tools": tool_ver(),
        "compile": compiles,
        "disasm": {k: disasm_counts(Path(p)) for k, p in [("blood", BLOOD), ("cpp", CPP), ("rust", RUST)]},
        "jobs": [],
        "search": {},
        "startup": {},
        "rss": {},
        "tactics": {},
        "matches": [],
        "illegal_moves": {},
        "profile": {},
    }
    (BENCH / "results.json").write_text(json.dumps(results, indent=2) + "\n")

    sessions = {k: PersistentUCI(p) for k, p in engines.items()}
    print("== perft (persistent UCI, go-only) ==")
    jobs = [
        ("light", START, 5),
        ("medium", START, 6),
        ("medium-kiwi", KIWI, 4),
        ("heavy-pos3", POS3, 6),
        ("heavy-kiwi", KIWI, 5 if not args.quick else 4),
    ]
    if args.skip_perft and prev.get("jobs"):
        results["jobs"] = prev["jobs"]
        print("  reused", len(results["jobs"]), "perft jobs")
        jobs = []
    for label, fen, depth in jobs:
        samples = {k: [] for k in engines}
        nodes = {k: None for k in engines}
        for k, sess in sessions.items():
            sess.perft(fen, depth)
        for _rep in range(reps):
            for k, sess in sessions.items():
                dt, n = sess.perft(fen, depth)
                samples[k].append(dt)
                nodes[k] = n
                print(f"  {label} {k} d{depth} {dt:.4f}s n={n}")
        for k in engines:
            st = summarize(samples[k])
            extra = reps
            while noisy(st) and extra < 8 and k == "stockfish":
                dt, n = sessions[k].perft(fen, depth)
                samples[k].append(dt)
                st = summarize(samples[k])
                extra += 1
            results["jobs"].append({
                "engine": k,
                "fen": fen,
                "depth": depth,
                "nodes": nodes[k],
                "bulk_leaf_count": True,
                "warmup": warmup,
                "repeats": len(samples[k]),
                "wall_s": st,
                "noisy": noisy(st),
                "pinned_core": CORE,
                "group": "perft",
                "label": label,
                "timed": "go perft only (persistent UCI)",
            })
        same = {engines_k: nodes[engines_k] for engines_k in ("blood", "cpp", "rust")}
        if len(set(same.values())) != 1:
            print("  NODE MISMATCH", same)
    (BENCH / "results.json").write_text(json.dumps(results, indent=2) + "\n")

    print("== search suite ==")
    fens = load_search_fens()
    if args.quick:
        fens = fens[:6]
        search_depth = 8
    suite = {k: {"positions": [], "total_s": [], "total_nodes": []} for k in engines}
    for k, sess in sessions.items():
        for ident, fen in fens:
            sess.search(fen, search_depth, clear_tt=True)
    for _rep in range(reps):
        for k, sess in sessions.items():
            tot_t = tot_n = 0.0
            pos_times = []
            pos_nodes = []
            for ident, fen in fens:
                rec = sess.search(fen, search_depth, clear_tt=True)
                tot_t += rec["wall_s"]
                tot_n += rec["nodes"]
                pos_times.append(rec["wall_s"])
                pos_nodes.append(rec["nodes"])
            suite[k]["total_s"].append(tot_t)
            suite[k]["total_nodes"].append(tot_n)
            suite[k]["positions"] = [{"id": ident, "fen": fen, "nodes": n, "wall_s": t} for (ident, fen), n, t in zip(fens, pos_nodes, pos_times)]
            print(f"  search {k} d{search_depth} total {tot_t:.3f}s nodes {int(tot_n)}")
    for k in sessions:
        sessions[k].close()

    blood_nodes = [p["nodes"] for p in suite["blood"]["positions"]]
    for peer in ("cpp", "rust"):
        peer_nodes = [p["nodes"] for p in suite[peer]["positions"]]
        if blood_nodes != peer_nodes:
            print("  SEARCH NODE MISMATCH vs", peer, list(zip(blood_nodes, peer_nodes))[:5])
        else:
            print("  search nodes identical vs", peer)

    search_out = {}
    for k in engines:
        tot = summarize(suite[k]["total_s"])
        nodes_med = median(suite[k]["total_nodes"])
        nps_samples = [n / t if t else 0 for n, t in zip(suite[k]["total_nodes"], suite[k]["total_s"])]
        pos_geo = geomean([p["wall_s"] for p in suite[k]["positions"]])
        search_out[k] = {
            "target_depth": search_depth,
            "n_positions": len(fens),
            "total_wall_s": tot,
            "total_nodes_median": nodes_med,
            "nps": summarize(nps_samples),
            "per_position_geomean_s": pos_geo,
            "positions": suite[k]["positions"],
            "noisy": noisy(tot),
            "note": "NPS/depth not like-for-like vs Stockfish" if k == "stockfish" else "same-algorithm search kernel; TT cleared with ucinewgame between positions",
        }
    results["search"] = search_out

    print("== startup / rss / tactics ==")
    starts = {}
    for name, path in engines.items():
        xs = [startup_once(path) for _ in range(reps + 1)][1:]
        starts[name] = summarize(xs)
        rss = peak_rss_search(path)
        results["rss"][name] = rss
        print(f"  {name} startup {starts[name]['median']*1000:.2f} ms rss {rss['rss_kib']} KiB")
    results["startup"] = starts
    print("== WAC tactics ==")
    results["tactics"] = {
        "blood": tactics_wac(str(BLOOD), 50 if args.quick else WAC_MOVETIME_MS),
        "stockfish": tactics_wac(SF, 50 if args.quick else WAC_MOVETIME_MS),
    }
    print("  blood", results["tactics"]["blood"]["solved"], "/", results["tactics"]["blood"]["total"])
    print("  sf", results["tactics"]["stockfish"]["solved"], "/", results["tactics"]["stockfish"]["total"])

    (BENCH / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    if not args.skip_matches:
        run_matches(results, args.quick)
    else:
        print("skipped matches")
    (BENCH / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print("wrote", BENCH / "results.json")
    return 0


def run_matches(results: dict, quick: bool) -> int:
    print("== matches ==")
    tc = "1+0.01" if quick else MATCH_TC
    results["match_time_control"] = tc
    results["match_note"] = (
        "Elo is a logistic transform of WDL at this time control against Stockfish's UCI_Elo. "
        "Not FIDE. Not CCRL. Book is 8moves_v3.pgn from official-stockfish/books, colours reversed."
    )
    conc = 3
    for old in PGN.glob("vs_*.pgn"):
        old.unlink()
    scout_rounds = 8 if quick else 20  # 16 / 40 games
    close_rounds = 15 if quick else 100  # 30 / 200 games
    lopsided_rounds = 8 if quick else 20  # 16 / 40 games
    results["matches"] = []
    scout_levels = [1900, 2200, 2500, 2800] if not quick else [1900, 2200]
    scout = []
    for elo in scout_levels:
        m = play_match(
            f"vs_sf{elo}_scout", [f"cmd={SF}"], f"sf{elo}", scout_rounds, tc, f"vs_sf{elo}_scout.pgn",
            ["option.UCI_LimitStrength=true", f"option.UCI_Elo={elo}"], conc,
        )
        m["phase"] = "scout"
        scout.append(m)
        results["matches"].append(m)
    ranked = sorted(scout, key=lambda x: abs((x.get("score") or 0.0) - 0.5))
    center = 2200
    if ranked:
        mm = re.search(r"(\d+)", ranked[0].get("opponent") or "")
        if mm:
            center = int(mm.group(1))
    grid = [1600, 1900, 2200, 2500, 2800]
    if center not in grid:
        center = min(grid, key=lambda e: abs(e - center))
    if center <= 1900:
        close = [1600, 1900, 2200]
    elif center >= 2500:
        close = [2200, 2500, 2800]
    else:
        close = [1900, 2200, 2500]
    if quick:
        close = close[:2]
    print("  close 200-game levels", close, "center", center)
    for elo in close:
        m = play_match(
            f"vs_sf{elo}", [f"cmd={SF}"], f"sf{elo}", close_rounds, tc, f"vs_sf{elo}.pgn",
            ["option.UCI_LimitStrength=true", f"option.UCI_Elo={elo}"], conc,
        )
        m["phase"] = "close"
        results["matches"].append(m)
    results["matches"].append(play_match("vs_weiss", [f"cmd={WEISS}"], "weiss", lopsided_rounds, tc, "vs_weiss.pgn", None, conc) | {"phase": "lopsided"})
    results["matches"].append(play_match("vs_sf_full", [f"cmd={SF}"], "sf19", lopsided_rounds, tc, "vs_sf_full.pgn", None, conc) | {"phase": "lopsided"})
    pgns = [p for p in PGN.glob("*.pgn") if p.name != "sample.pgn"]
    results["illegal_moves"] = illegal_in_pgn(pgns)
    sample = PGN / "sample.pgn"
    if pgns:
        sample.write_text(pgns[0].read_text()[:12000])
    (BENCH / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print("illegal", results["illegal_moves"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
