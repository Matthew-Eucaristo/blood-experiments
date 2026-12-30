#!/usr/bin/env python3
"""Correctness gate for blood-chess vs published perft, Stockfish divide, and UCI."""
from __future__ import annotations

import argparse
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = Path(__file__).resolve().parent
SF = os.environ.get("STOCKFISH", "/tmp/tools/stockfish/stockfish")
BLOOD = os.environ.get("BLOOD_CHESS", str(ROOT / "blood-chess"))
CPP = os.environ.get("BLOOD_CHESS_CPP", str(ROOT / "peers/cpp/engine"))
RUST = os.environ.get("BLOOD_CHESS_RS", str(ROOT / "peers/rust/target/release/engine"))

WIKI_DEPTHS = {
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1": {1: 20, 2: 400, 3: 8902, 4: 197281, 5: 4865609, 6: 119060324},
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1": {1: 48, 2: 2039, 3: 97862, 4: 4085603, 5: 193690690},
    "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1": {1: 14, 2: 191, 3: 2812, 4: 43238, 5: 674624, 6: 11030083},
    "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1": {1: 6, 2: 264, 3: 9467, 4: 422333, 5: 15833292},
    "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8": {1: 44, 2: 1486, 3: 62379, 4: 2103487, 5: 89941194},
    "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10": {1: 46, 2: 2079, 3: 89890, 4: 3894594, 5: 164075551},
}

HEAVY = [
    ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", 6),
    ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", 5),
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", 6),
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", 5),
    ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", 5),
    ("r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10", 4),
]


class Engine:
    def __init__(self, path: str):
        self.path = path
        self.p = subprocess.Popen(
            [path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )

    def send(self, line: str) -> None:
        assert self.p.stdin is not None
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()

    def read_until(self, pred, timeout: float = 120.0) -> list[str]:
        assert self.p.stdout is not None
        lines: list[str] = []
        end = time.time() + timeout
        while time.time() < end:
            line = self.p.stdout.readline()
            if line == "":
                break
            line = line.rstrip("\n")
            lines.append(line)
            if pred(line):
                return lines
        raise TimeoutError("timeout waiting for engine: " + " | ".join(lines[-8:]))

    def uci(self) -> None:
        self.send("uci")
        self.read_until(lambda s: s == "uciok")
        self.send("isready")
        self.read_until(lambda s: s == "readyok")

    def perft(self, fen: str, depth: int, timeout: float = 300.0) -> tuple[int, dict[str, int]]:
        if fen.startswith("startpos") or fen == "start":
            self.send("position startpos")
        else:
            self.send(f"position fen {fen}")
        self.send(f"go perft {depth}")
        lines = self.read_until(lambda s: s.startswith("Nodes searched"), timeout=timeout)
        divide: dict[str, int] = {}
        total = 0
        for ln in lines:
            if ln.startswith("Nodes searched"):
                total = int(ln.split()[-1])
            elif ": " in ln and not ln.startswith("info"):
                mv, n = ln.split(":", 1)
                mv = mv.strip()
                if re.fullmatch(r"[a-h][1-8][a-h][1-8][nbrq]?", mv):
                    divide[mv] = int(n.strip().split()[0])
        return total, divide

    def bestmove(self, fen: str, go: str, timeout: float = 30.0) -> str:
        self.send(f"position fen {fen}")
        self.send(go)
        lines = self.read_until(lambda s: s.startswith("bestmove"), timeout=timeout)
        return lines[-1].split()[1]

    def eval_uci(self, fen: str | None = None, position: str | None = None) -> dict:
        if position:
            self.send(position)
        elif fen:
            if fen.startswith("startpos") or fen == "start":
                self.send("position startpos")
            else:
                self.send(f"position fen {fen}")
        self.send("eval")
        lines = self.read_until(lambda s: "info string eval" in s, timeout=10)
        out = {}
        for ln in lines:
            if "info string eval" not in ln:
                continue
            parts = ln.split()
            for i, p in enumerate(parts):
                if p in ("eval", "hash", "wmg", "weg", "bmg", "beg", "ph") and i + 1 < len(parts):
                    out[p] = parts[i + 1]
        return out

    def go(self, position: str, go: str, timeout: float = 120.0) -> dict:
        self.send(position)
        self.send(go)
        lines = self.read_until(lambda s: s.startswith("bestmove"), timeout=timeout)
        info: dict = {"bestmove": lines[-1].split()[1] if lines[-1].split() else ""}
        for ln in lines:
            if not ln.startswith("info"):
                continue
            parts = ln.split()
            if "nodes" in parts:
                info["nodes"] = int(parts[parts.index("nodes") + 1])
            if "score" in parts:
                i = parts.index("score")
                if i + 2 < len(parts):
                    info["score_unit"] = parts[i + 1]
                    info["score"] = parts[i + 2]
            if "depth" in parts:
                info["depth"] = int(parts[parts.index("depth") + 1])
        return info

    def close(self) -> None:
        try:
            self.send("quit")
        except Exception:
            pass
        try:
            self.p.wait(timeout=3)
        except Exception:
            self.p.kill()


def parse_epd(path: Path) -> list[tuple[str, dict[int, int]]]:
    rows = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split(";")]
        fen = parts[0]
        depths = {}
        for p in parts[1:]:
            m = re.match(r"D(\d+)\s+(\d+)", p)
            if m:
                depths[int(m.group(1))] = int(m.group(2))
        rows.append((fen, depths))
    return rows


def cli_perft(bin_path: str, fen: str, depth: int) -> int:
    cmd = [bin_path, "perft", str(depth)]
    if fen and not fen.startswith("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"):
        cmd.extend(fen.split())
    out = subprocess.check_output(cmd, text=True, timeout=300)
    return int(out.split()[0])


def check_wiki(blood: Engine, heavy: bool) -> list[dict]:
    results = []
    for fen, depths in WIKI_DEPTHS.items():
        for d, expect in sorted(depths.items()):
            if not heavy and d >= 6:
                continue
            if not heavy and d == 5 and expect > 20_000_000:
                continue
            got, _ = blood.perft(fen, d, timeout=600)
            ok = got == expect
            results.append({"fen": fen, "depth": d, "expected": expect, "got": got, "ok": ok})
            status = "PASS" if ok else "FAIL"
            print(f"  wiki d{d} {status} {got} (want {expect}) {fen[:24]}...")
            if not ok:
                raise SystemExit(f"wiki perft mismatch {fen} d{d}")
    return results


def check_special(blood: Engine) -> list[dict]:
    results = []
    for fen, depths in parse_epd(TESTS / "special.epd"):
        for d, expect in sorted(depths.items()):
            got, _ = blood.perft(fen, d, timeout=60)
            ok = got == expect
            results.append({"fen": fen, "depth": d, "expected": expect, "got": got, "ok": ok})
            if not ok:
                raise SystemExit(f"special perft mismatch {fen} d{d}: {got} != {expect}")
            print(f"  special d{d} PASS {got} {fen[:28]}...")
    return results


def check_ports_match(blood: Engine) -> list[dict]:
    results = []
    cases = [
        ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", 5),
        ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", 4),
        ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", 5),
    ]
    for fen, d in cases:
        b, _ = blood.perft(fen, d)
        c = cli_perft(CPP, fen, d)
        r = cli_perft(RUST, fen, d)
        ok = b == c == r
        results.append({"fen": fen, "depth": d, "blood": b, "cpp": c, "rust": r, "ok": ok})
        print(f"  ports d{d} blood={b} cpp={c} rust={r} {'PASS' if ok else 'FAIL'}")
        if not ok:
            raise SystemExit("port node counts differ")
    return results


def check_divide_sf(blood: Engine, npos: int, depth: int, seed: int) -> dict:
    import chess

    rng = random.Random(seed)
    sf = Engine(SF)
    sf.uci()
    mismatches = 0
    checked = 0
    for i in range(npos):
        board = chess.Board()
        plies = rng.randint(8, 28)
        for _ in range(plies):
            moves = list(board.legal_moves)
            if not moves:
                break
            board.push(rng.choice(moves))
        if board.is_game_over():
            continue
        fen = board.fen()
        btot, bdiv = blood.perft(fen, depth, timeout=60)
        stot, sdiv = sf.perft(fen, depth, timeout=60)
        checked += 1
        if btot != stot or bdiv != sdiv:
            mismatches += 1
            print(f"  DIVIDE FAIL ply~{plies} blood={btot} sf={stot} fen={fen}")
            print("  blood only", sorted(set(bdiv) - set(sdiv)))
            print("  sf only", sorted(set(sdiv) - set(bdiv)))
            for mv in sorted(set(bdiv) | set(sdiv)):
                if bdiv.get(mv) != sdiv.get(mv):
                    print(f"    {mv}: blood={bdiv.get(mv)} sf={sdiv.get(mv)}")
            sf.close()
            raise SystemExit("Stockfish divide mismatch")
        if (i + 1) % 10 == 0:
            print(f"  divide {i + 1}/{npos} ok")
    sf.close()
    print(f"  divide PASS {checked} positions depth {depth}")
    return {"positions": checked, "depth": depth, "mismatches": mismatches, "ok": mismatches == 0}


def check_malformed(blood: Engine) -> dict:
    blood.send("position fen not-a-fen")
    blood.send("isready")
    blood.read_until(lambda s: s == "readyok")
    blood.send("position startpos moves zzzz")
    blood.send("isready")
    blood.read_until(lambda s: s == "readyok")
    blood.send("go depth 1")
    blood.read_until(lambda s: s.startswith("bestmove"), timeout=10)
    print("  malformed UCI PASS (engine stayed alive)")
    return {"ok": True}


def check_tactics(blood: Engine, movetime: int) -> dict:
    cases = []
    for line in (TESTS / "tactics.epd").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if " bm " not in line:
            continue
        fen_part, rest = line.split(" bm ", 1)
        bms = rest.split(";")[0].strip().split()
        cases.append((fen_part.strip(), bms))
    solved = 0
    for fen, bms in cases:
        mv = blood.bestmove(fen, f"go movetime {movetime}", timeout=15)
        # UCI vs SAN: convert via python-chess
        import chess

        b = chess.Board(fen)
        ok = False
        try:
            um = chess.Move.from_uci(mv)
            san = b.san(um)
            ok = mv in [x.lower() for x in bms] or san in bms or um in [b.parse_san(x) for x in bms]
        except Exception:
            ok = False
        if ok:
            solved += 1
            print(f"  tactics PASS {mv} {fen[:20]}...")
        else:
            print(f"  tactics miss {mv} want {bms} {fen[:20]}...")
    print(f"  tactics {solved}/{len(cases)} at {movetime}ms")
    return {"solved": solved, "total": len(cases), "movetime_ms": movetime}


def check_hash_tt(blood: Engine) -> dict:
    blood.send("setoption name Hash value 1")
    blood.send("isready")
    lines = blood.read_until(lambda s: s == "readyok")
    n1 = 0
    for ln in lines:
        if "hash_entries" in ln:
            n1 = int(ln.split()[-1])
    blood.send("setoption name Hash value 16")
    blood.send("isready")
    lines = blood.read_until(lambda s: s == "readyok")
    n16 = 0
    for ln in lines:
        if "hash_entries" in ln:
            n16 = int(ln.split()[-1])
    ok_size = n1 == 65536 and n16 == 1048576
    blood.send("ucinewgame")
    blood.send("position startpos")
    blood.send("go depth 8")
    blood.read_until(lambda s: s.startswith("bestmove"), timeout=30)
    blood.send("position startpos")
    blood.send("go depth 8")
    lines = blood.read_until(lambda s: s.startswith("bestmove"), timeout=30)
    nodes2 = 0
    for ln in lines:
        if ln.startswith("info") and " nodes " in ln:
            parts = ln.split()
            if "nodes" in parts:
                nodes2 = int(parts[parts.index("nodes") + 1])
    blood.send("ucinewgame")
    blood.send("position startpos")
    blood.send("go depth 8")
    lines = blood.read_until(lambda s: s.startswith("bestmove"), timeout=30)
    nodes_clear = 0
    for ln in lines:
        if ln.startswith("info") and " nodes " in ln:
            parts = ln.split()
            if "nodes" in parts:
                nodes_clear = int(parts[parts.index("nodes") + 1])
    print(f"  hash entries 1MiB={n1} 16MiB={n16} persist_nodes={nodes2} after_clear={nodes_clear}")
    if not ok_size:
        print("  HASH SIZE FAIL")
    return {"ok": ok_size, "entries_1mb": n1, "entries_16mb": n16, "nodes_second": nodes2, "nodes_cleared": nodes_clear}


SEARCH_SUITE = Path(__file__).resolve().parent / "search_bench.epd"
KIWI_EVAL_FEN = "r3k2r/p1ppqpb1/Bn3nQ1/3pN3/4P3/2P5/P1PB1P1P/R3K2R b KQkq - 0 4"
KIWI_FEN = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"


def load_search_suite() -> list[tuple[str, str]]:
    rows = []
    for line in SEARCH_SUITE.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        fen = line.split(";")[0].strip()
        ident = "pos"
        m = re.search(r'id "([^"]+)"', line)
        if m:
            ident = m.group(1)
        rows.append((ident, fen))
    return rows


def check_eval_identity(engines: dict[str, Engine], n_random: int = 80) -> dict:
    import chess

    fens = [
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        KIWI_FEN,
        KIWI_EVAL_FEN,
        "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
    ]
    rng = random.Random(20261230)
    for _ in range(n_random):
        b = chess.Board()
        for _ply in range(rng.randint(4, 24)):
            moves = list(b.legal_moves)
            if not moves:
                break
            b.push(rng.choice(moves))
        if not b.is_game_over():
            fens.append(b.fen())
    mismatches = []
    for fen in fens:
        if not fen:
            continue
        got = {name: eng.eval_uci(fen) for name, eng in engines.items()}
        keys = ["eval", "hash"]
        ref = got["blood"]
        for name, row in got.items():
            for k in keys:
                if row.get(k) != ref.get(k):
                    mismatches.append({"fen": fen, "field": k, "blood": ref.get(k), name: row.get(k)})
        if got["blood"].get("eval") is None:
            mismatches.append({"fen": fen, "field": "eval", "error": "missing"})
    kiwi = engines["blood"].eval_uci(KIWI_EVAL_FEN)
    print(f"  eval identity {len(fens)} positions mismatches={len(mismatches)} kiwi_qg6={kiwi.get('eval')}")
    if mismatches:
        print("  first", mismatches[:3])
        raise SystemExit("eval identity mismatch")
    return {"ok": True, "positions": len(fens), "kiwi_qg6_eval": kiwi.get("eval")}


def check_search_nodes(engines: dict[str, Engine], depth: int, fens: list[tuple[str, str]] | None = None) -> dict:
    rows = fens or load_search_suite()
    timeout = 30.0 + depth * 20.0
    table = []
    for ident, fen in rows:
        got = {}
        for name, eng in engines.items():
            eng.send("ucinewgame")
            rec = eng.go(f"position fen {fen}", f"go depth {depth}", timeout=timeout)
            got[name] = rec.get("nodes")
        ok = len(set(got.values())) == 1 and None not in got.values()
        table.append({"id": ident, "depth": depth, "nodes": got, "ok": ok})
        status = "PASS" if ok else "FAIL"
        print(f"  search {ident} d{depth} {status} {got}")
        if not ok:
            raise SystemExit(f"search node mismatch {ident} d{depth} {got}")
    return {"ok": True, "depth": depth, "positions": table}


def check_game_history_draw(engines: dict[str, Engine]) -> dict:
    pos_rep = "position startpos moves g1f3 g8f6 f3g1 f6g8"
    pos_start = "position startpos"
    out = {}
    for name, eng in engines.items():
        eng.send("ucinewgame")
        rep = eng.go(pos_rep, "go depth 1", timeout=15)
        eng.send("ucinewgame")
        start = eng.go(pos_start, "go depth 1", timeout=15)
        ok = rep.get("score_unit") == "cp" and rep.get("score") == "0"
        not_draw = not (start.get("score_unit") == "cp" and start.get("score") == "0")
        out[name] = {"rep": rep, "start": start, "ok": ok and not_draw}
        print(f"  history {name} rep_score={rep.get('score_unit')} {rep.get('score')} start={start.get('score')} {'PASS' if out[name]['ok'] else 'FAIL'}")
        if not out[name]["ok"]:
            raise SystemExit(f"game-history draw missing in {name}: {rep} vs {start}")
    return {"ok": True, "engines": out}


def check_stop(blood: Engine) -> dict:
    blood.send("position startpos")
    blood.send("go infinite")
    time.sleep(0.15)
    blood.send("stop")
    blood.read_until(lambda s: s.startswith("bestmove"), timeout=5)
    print("  stop during search PASS")
    return {"ok": True}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--heavy", action="store_true")
    ap.add_argument("--divide", type=int, default=40)
    ap.add_argument("--divide-depth", type=int, default=2)
    args = ap.parse_args()
    if not Path(BLOOD).exists():
        sys.exit(f"missing {BLOOD}")
    blood = Engine(BLOOD)
    blood.uci()
    ports = {"blood": blood}
    for name, path in (("cpp", CPP), ("rust", RUST)):
        if Path(path).exists():
            e = Engine(path)
            e.uci()
            ports[name] = e
    out: dict = {"wiki": [], "special": [], "ports": [], "divide": {}, "malformed": {}, "tactics": {}, "stop": {}}
    print("== wiki perft ==")
    out["wiki"] = check_wiki(blood, args.heavy)
    print("== special EPD ==")
    out["special"] = check_special(blood)
    print("== same-algorithm ports ==")
    out["ports"] = check_ports_match(blood)
    print("== eval identity ==")
    out["eval"] = check_eval_identity(ports, n_random=80)
    print("== game-history draw ==")
    out["history"] = check_game_history_draw(ports)
    print("== search nodes kiwi d6 ==")
    out["search_kiwi"] = check_search_nodes(ports, 6, [("kiwi", KIWI_FEN)])
    if args.heavy:
        print("== search nodes suite d11 ==")
        out["search_d11"] = check_search_nodes(ports, 11)
    print("== Stockfish divide ==")
    out["divide"] = check_divide_sf(blood, args.divide, args.divide_depth, seed=20261230)
    print("== malformed UCI ==")
    out["malformed"] = check_malformed(blood)
    print("== stop ==")
    out["stop"] = check_stop(blood)
    print("== Hash / TT ==")
    out["hash"] = check_hash_tt(blood)
    blood.close()
    for name, e in ports.items():
        if name != "blood":
            e.close()
    wiki_ok = all(x["ok"] for x in out["wiki"])
    spec_ok = all(x["ok"] for x in out["special"])
    search_ok = out["search_kiwi"]["ok"] and out.get("search_d11", {"ok": True})["ok"]
    print(
        f"GATE wiki={wiki_ok} special={spec_ok} ports={all(x['ok'] for x in out['ports'])} "
        f"eval={out['eval']['ok']} history={out['history']['ok']} search={search_ok} "
        f"divide={out['divide']['ok']} hash={out['hash']['ok']}"
    )
    if not (
        wiki_ok
        and spec_ok
        and all(x["ok"] for x in out["ports"])
        and out["eval"]["ok"]
        and out["history"]["ok"]
        and search_ok
        and out["divide"]["ok"]
        and out["hash"]["ok"]
    ):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
