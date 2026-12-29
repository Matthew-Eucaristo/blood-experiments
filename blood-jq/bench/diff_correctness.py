#!/usr/bin/env python3
"""Differential correctness vs jq and crash-freedom fuzzing for blood-jq."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BJ = ROOT / "blood-jq"
OUT = Path(__file__).resolve().parent / "correctness.csv"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:16]


def run(cmd, inp: bytes, timeout=8):
    try:
        p = subprocess.run(
            cmd,
            input=inp,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
        return p.returncode, p.stdout, p.stderr, None
    except subprocess.TimeoutExpired as e:
        return 124, e.stdout or b"", e.stderr or b"", "timeout"
    except Exception as e:
        return 125, b"", str(e).encode(), "exception"


def parse_stream(data: bytes):
    text = data.decode("utf-8")
    dec = json.JSONDecoder()
    i = 0
    out = []
    n = len(text)
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        obj, j = dec.raw_decode(text, i)
        out.append(obj)
        i = j
    return out


def classify(jq, bj, flags) -> str:
    jq_rc, jq_out, _, jq_err = jq
    bj_rc, bj_out, _, bj_err = bj
    if bj_err == "timeout" or (isinstance(bj_rc, int) and bj_rc < 0):
        return "fail"
    if jq_out == bj_out and ((jq_rc == 0) == (bj_rc == 0)):
        return "bit_exact"
    if jq_rc == 0 and bj_rc == 0:
        raw = "-r" in flags or "-R" in flags
        if raw and jq_out.replace(b"\r\n", b"\n") == bj_out.replace(b"\r\n", b"\n"):
            return "bit_exact"
        try:
            if parse_stream(jq_out) == parse_stream(bj_out):
                return "semantic"
        except Exception:
            pass
        # raw strings from -r may not be JSON
        if jq_out.decode("utf-8", "replace").split() == bj_out.decode("utf-8", "replace").split():
            return "semantic"
    if jq_rc != 0 and bj_rc != 0:
        return "both_error"
    return "fail"


def cases():
    rows = []

    def add(kind, filt, inp, flags=None, note=""):
        rows.append((kind, flags or [], filt, inp, note))

    identities = [
        "null", "true", "false", "0", "-0", "1", "1.0", "1.00", "1e2", "1E+2", "1e-2",
        "0.01", "0.0000010", "1e-7", "1E-7", "1e20", "12345678901234567890", "-12.5e+3",
        '""', '"A"', '"\\u0041"', '"\\/"', '"\\n\\t"', '"\\uD83D\\uDE00"',
        "[]", "{}", "[1,2,3]", '{"a":1,"b":2}', '{"b":1,"a":2}', '{"a":1,"a":2}',
        "  [1]  ", '{"x":{"y":[null,true]}}', '"こんにちは"', '"\\u0000"', '"\\b\\f\\r"',
        '{"nested":{"a":[1,{"b":2}]}}', "[[],[{}]]", '{"k":null}',
    ]
    for inp in identities:
        add("identity", ".", inp)

    filters = [
        (".a", '{"a":1,"b":2}'),
        (".a.b.c", '{"a":{"b":{"c":1}}}'),
        ('.["a"]', '{"a":3}'),
        ('."foo bar"', '{"foo bar":1}'),
        (".[0]", "[10,20,30]"),
        (".[-1]", "[10,20,30]"),
        (".[1:3]", "[0,1,2,3,4]"),
        (".[-3:-1]", "[0,1,2,3,4]"),
        (".[:2]", "[1,2,3,4]"),
        (".[2:]", "[1,2,3,4]"),
        (".[]", "[1,2]"),
        (".[]", '{"a":1,"b":2}'),
        ("..", '{"a":[1,{"b":2}]}'),
        (".foo?", "1"),
        (".foo?", '{"foo":2}'),
        (".foo.bar?", '{"foo":null}'),
        ("[.[] | . + 1]", "[1,2]"),
        ("{a:.b, c}", '{"b":1,"c":2}'),
        ("{(.k): .v}", '{"k":"z","v":8}'),
        ("1,2,3", "null"),
        (". + .", "[1]"),
        (". + .", '{"a":1}'),
        (". + .", '"ab"'),
        (". * .", '{"a":1,"b":2}'),
        (". * .", '{"a":{"b":1},"c":2}'),
        (". - [2]", "[1,2,3,2]"),
        ("5 % 2", "null"),
        ("-5 % 2", "null"),
        ("5 % -2", "null"),
        ('"a" < "b"', "null"),
        ("[1] < [1,0]", "null"),
        ("null < false", "null"),
        ("true and false", "null"),
        ("false or true", "null"),
        ("false // 3", "null"),
        ("null // 3", "null"),
        ("0 // 3", "null"),
        ('if . then "y" else "n" end', "true"),
        ("if . > 1 then \"a\" elif . == 1 then \"b\" else \"c\" end", "1"),
        ('try .a catch "err"', "1"),
        ("try error catch .", "null"),
        ("try error catch .", "5"),
        ('try error catch .', '"x"'),
        (". as $x | $x", '{"a":1}'),
        (". as $x | $x + 1", "4"),
        ("reduce .[] as $x (0; . + $x)", "[1,2,3]"),
        ("reduce range(5) as $x (0; . + $x)", "null"),
        ("def inc: . + 1; inc", "5"),
        ("def add(a;b): a + b; add(1;2)", "null"),
        ("def f(g): g | g; f(.+1)", "3"),
        ("def mymap(f): [.[] | f]; mymap(.+1)", "[1,2,3]"),
        ("map(.+1)", "[1,2,3]"),
        ("map(select(. > 1))", "[1,2,3]"),
        ("map(. * 2) | add", "[1,2,3]"),
        ("select(.>1)", "2"),
        ("length", "[1,2,3]"),
        ("length", '"hello"'),
        ("length", '{"a":1}'),
        ("length", "null"),
        ("length", "-3.2"),
        ("keys", '{"b":1,"a":2}'),
        ("keys", "[9,8]"),
        ("keys_unsorted", '{"b":1,"a":2}'),
        ("values", '{"a":1,"b":null}'),
        ("values", "null"),
        ('has("a")', '{"a":1}'),
        ("has(1)", "[9,8]"),
        ('"a" | in({"a":1})', "null"),
        ('contains({a:1})', '{"a":1,"b":2}'),
        ('contains("ell")', '"hello"'),
        ("contains([2])", "[1,2,3]"),
        ("type", "[]"),
        ("type", '"x"'),
        ("empty", "null"),
        ("not", "false"),
        ("not", "null"),
        ("sort", "[3,1,2]"),
        ("sort_by(.a)", '[{"a":2},{"a":1}]'),
        ("sort_by(.)", "[3,1,2]"),
        ("group_by(.a)", '[{"a":1,"b":1},{"a":1,"b":2},{"a":2,"b":3}]'),
        ("group_by(.)", "[1,2,1]"),
        ("unique", "[3,1,2,1]"),
        ("unique_by(.a)", '[{"a":1},{"a":2},{"a":1}]'),
        ("reverse", "[1,2,3]"),
        ("flatten", "[[1],[2,[3]]]"),
        ("flatten(1)", "[[1],[2,[3]]]"),
        ("add", "[1,2,3]"),
        ("add", "[]"),
        ("add", '["a","b"]'),
        ("add", '{"a":1,"b":2}'),
        ("min", "[3,1,2]"),
        ("max", "[3,1,2]"),
        ("min_by(.a)", '[{"a":2},{"a":1}]'),
        ("max_by(.a)", '[{"a":2},{"a":1}]'),
        ("first", "[1,2,3]"),
        ("last", "[1,2,3]"),
        ("nth(1)", "[10,20,30]"),
        ("nth(9)", "[1,2]"),
        ("nth(0; .[])", "[10,20]"),
        ("range(3)", "null"),
        ("range(0;5)", "null"),
        ("range(0;10;2)", "null"),
        ("to_entries", '{"a":1,"b":2}'),
        ("from_entries", '[{"key":"a","value":1}]'),
        ("to_entries | from_entries", '{"z":1,"a":2}'),
        ("del(.a)", '{"a":1,"b":2}'),
        ("del(.a.b)", '{"a":{"b":1,"c":2}}'),
        ("del(.[1])", "[1,2,3]"),
        ("tostring", "1"),
        ("tostring", '{"a":1}'),
        ('tonumber', '"3"'),
        ('tonumber', '"3.5"'),
        ("ascii_downcase", '"Hi"'),
        ("ascii_upcase", '"Hi"'),
        ('split(",")', '"a,b,c"'),
        ('split("")', '"ab"'),
        ('join("-")', '["a","b"]'),
        ('join(",")', "[1,2,3]"),
        ('startswith("he")', '"hello"'),
        ('endswith("lo")', '"hello"'),
        ('ltrimstr("he")', '"hello"'),
        ('rtrimstr("lo")', '"hello"'),
        ('indices("l")', '"hello"'),
        ("indices([1])", "[1,1,2,1]"),
        ("any", "[false,true]"),
        ("all", "[true,true]"),
        ("any(. > 1)", "[0,1,2]"),
        ("all(. > 0)", "[1,2,3]"),
        ("map_values(.+1)", '{"a":1,"b":2}'),
        ("[.a, .b]", '{"a":1,"b":2}'),
        ("1+2", "null"),
        ("10/2", "null"),
        ("1/2", "null"),
        ("1e20+0", "null"),
        ("1e-5+0", "null"),
        ("1e-7+0", "null"),
        ("0.1+0.2", "null"),
        (".[] | select(. > 1)", "[1,2,3]"),
        ("first(.[] | select(.>1))", "[1,2,3]"),
        ("last(.[] | select(.>1))", "[1,2,3]"),
        ("[range(3)]", "null"),
        ("if . then 1 else 2 end", "false"),
        ("try empty catch 1", "null"),
        ('"hello" | length', "null"),
        ("[.[] | {id, name}]", '[{"id":1,"name":"a","x":9}]'),
        ("map(select(.ok) | .id)", '[{"id":1,"ok":true},{"id":2,"ok":false}]'),
    ]
    for filt, inp in filters:
        add("filter", filt, inp)

    flags = [
        (["-c"], ".", '{"a":1,"b":[2,3]}'),
        (["-r"], ".", '"hi"'),
        (["-S", "-c"], ".", '{"b":1,"a":2}'),
        (["-s", "-c"], ".", '{"a":1}\n{"a":2}\n'),
        (["-n", "-c"], "1+2", ""),
        (["-R", "-c"], ".", "x\ny\n"),
        (["--indent", "4"], ".", '{"a":1}'),
        (["--tab"], ".", '{"a":[1]}'),
        (["-c"], ".a", '{"a":1}\n{"a":2}\n'),
        (["-e"], ".", "null"),
        (["-e"], ".", "false"),
        (["-e"], ".", "1"),
        (["-cS"], "keys", '{"b":1,"a":2}'),
        (["-n"], "-5 % 2", ""),
    ]
    for fl, filt, inp in flags:
        add("cli", filt, inp, fl)

    # NDJSON / whitespace-separated
    add("stream", ".", '{"a":1} {"a":2}\n{"a":3}')
    add("stream", ".a", '{"a":1}\n{"a":2}\n')
    return rows


MALFORMED_JSON = [
    "", "{", "}", "[", "]", "{]", "[}", "[1,]", '{"a":}', '{"a":1,}',
    "{a:1}", "{'a':1}", '"unterminated', '"\\x"', '"\\u12"', '"\\uZZZZ"',
    '"\\uD83D"', '"\\uDE00"', "01", "1.", ".1", "+1", "1e", "1e+", "--1",
    "tru", "fals", "nul", "True", "NULL", "NaN", "Infinity", "-Infinity",
    "[1 2]", '{"a" 1}', '{"a":1 "b":2}', "{,}", "[,]", "undefined",
    '{"a":1} extra', "\x00", '"\n"', '"\\uD800\\uD800"', "1e999999999",
    "{", "[[[[[[[[[[", '{"a":', "[1,", '{"a":[}', "]", ":", ",",
    '"\\"', "\\", "/*x*/1", "#1", "1 2 3x", '{"a":1,}',
    "{'x':1}", "[true false]", "{true:1}", "\"\\uD83D\\u0041\"",
    "00", "-01", "1.2.3", "1e1.2", "+0", ".5", "0x10",
]


MALFORMED_FILTERS = [
    "", "|", ",", ".", "..|", ".[", ".]", "{", "}", "(", ")",
    "if", "if . then", "if . then .", "if . then . else", "try",
    "reduce", "reduce . as", "def", "def x", "def x:", "as $x",
    ". as", ". as x", "$", "$$", "1 +", "+ 1", "1 *", "==",
    "and", "or", "1 and", ".foo.", ".[", ".[1", ".[1:",
    "map(", "map)", "select", "def f(a b): .;", "def f(a;): .;",
    "{a}", "{a:}", "{:1}", "[1,]", "1 2", "then", "else", "end",
    "catch", "elif", "?;", "??", "|=", "+=", "@csv", "foo bar",
    ".[", ".[[", "]]", "{{", "}}", "((", "))", "|||", ",,,",
    "1 + + 2", "not not", "reduce .[] as $x (0)", "def f: ;",
]


def fuzz_inputs():
    jsons = list(MALFORMED_JSON)
    # pad to 60+
    extras = [
        '{"a": tru}', "[1,2,]", "{]", "\"\\u\"", "\"\\uD83D\\u\"",
        "1e-", "-", "+", ".", "{[]}", "[}", "nulll", "truee",
        '{"a":1', "[1", '"abc', "\\u0041", "{'a':1}",
    ]
    for e in extras:
        if e not in jsons:
            jsons.append(e)
    filters = list(MALFORMED_FILTERS)
    more_f = [
        "if . then . elif", "try . catch", "def f(a;b): a",
        ". as $x", "reduce . as $x (0; .)", "map(.", "select(.) |",
        "{(.):1}", "[.|]", "1 /", "1 %", ".[1:2:3]",
    ]
    for e in more_f:
        if e not in filters:
            filters.append(e)
    return jsons, filters


def signal_crash(rc: int) -> bool:
    if rc < 0:
        sig = -rc
        return sig in (signal.SIGSEGV, signal.SIGABRT, signal.SIGILL, signal.SIGFPE, signal.SIGBUS)
    # subprocess uses negative for signals; some wrappers use 128+sig
    if rc >= 128:
        sig = rc - 128
        return sig in (signal.SIGSEGV, signal.SIGABRT, signal.SIGILL, signal.SIGFPE, signal.SIGBUS)
    return False


def main() -> int:
    if not BJ.exists():
        print("blood-jq binary missing", file=sys.stderr)
        return 2
    rows_out = []
    counts = {"bit_exact": 0, "semantic": 0, "both_error": 0, "fail": 0}

    for i, (kind, flags, filt, inp, note) in enumerate(cases()):
        jq = run(["jq", *flags, filt], inp.encode() if isinstance(inp, str) else inp)
        bj = run([str(BJ), *flags, filt], inp.encode() if isinstance(inp, str) else inp)
        status = classify(jq, bj, flags)
        counts[status] = counts.get(status, 0) + 1
        rows_out.append({
            "id": f"diff-{i:04d}",
            "kind": kind,
            "flags": " ".join(flags),
            "filter": filt,
            "input": inp.replace("\n", "\\n")[:120],
            "jq_exit": jq[0],
            "bj_exit": bj[0],
            "status": status,
            "jq_sha": sha(jq[1]),
            "bj_sha": sha(bj[1]),
            "notes": note,
        })
        if status == "fail":
            print("FAIL", flags, filt, repr(inp)[:60])
            print("  jq", jq[0], jq[1][:160], jq[2][:120])
            print("  bj", bj[0], bj[1][:160], bj[2][:120])

    jsons, filters = fuzz_inputs()
    fuzz_json_ok = fuzz_json_crash = 0
    fuzz_f_ok = fuzz_f_crash = 0
    for i, src in enumerate(jsons):
        rc, out, err, extra = run([str(BJ), "-c", "."], src.encode("utf-8", "surrogatepass") if isinstance(src, str) else src)
        crash = signal_crash(rc) or extra == "timeout"
        if crash:
            fuzz_json_crash += 1
            status = "crash"
        else:
            fuzz_json_ok += 1
            status = "clean_error" if rc != 0 else "accepted"
        rows_out.append({
            "id": f"fuzz-json-{i:03d}",
            "kind": "fuzz_json",
            "flags": "-c",
            "filter": ".",
            "input": repr(src)[:120],
            "jq_exit": "",
            "bj_exit": rc,
            "status": status,
            "jq_sha": "",
            "bj_sha": sha(out),
            "notes": extra or "",
        })
    for i, filt in enumerate(filters):
        rc, out, err, extra = run([str(BJ), "-n", "-c", filt], b"")
        crash = signal_crash(rc) or extra == "timeout"
        if crash:
            fuzz_f_crash += 1
            status = "crash"
        else:
            fuzz_f_ok += 1
            status = "clean_error" if rc != 0 else "accepted"
        rows_out.append({
            "id": f"fuzz-filter-{i:03d}",
            "kind": "fuzz_filter",
            "flags": "-n -c",
            "filter": filt,
            "input": "",
            "jq_exit": "",
            "bj_exit": rc,
            "status": status,
            "jq_sha": "",
            "bj_sha": sha(out),
            "notes": extra or "",
        })

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows_out[0].keys()))
        w.writeheader()
        w.writerows(rows_out)

    summary = {
        "differential": counts,
        "differential_total": sum(counts.values()),
        "fuzz_json": {"n": len(jsons), "clean": fuzz_json_ok, "crash": fuzz_json_crash},
        "fuzz_filter": {"n": len(filters), "clean": fuzz_f_ok, "crash": fuzz_f_crash},
    }
    (Path(__file__).resolve().parent / "correctness_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    if counts.get("fail", 0) or fuzz_json_crash or fuzz_f_crash:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
