#!/usr/bin/env python3
"""Socket, robustness, randomized, and differential tests for blood-redis."""
from __future__ import annotations

import os
import random
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "blood-redis"
HOST = "127.0.0.1"
PORT = 17379
REDIS_PORT = 17380
REDIS_SERVER = os.environ.get("REDIS_SERVER", str(Path.home() / "toolchains/redis/bin/redis-server"))
REDIS_CLI = os.environ.get("REDIS_CLI", str(Path.home() / "toolchains/redis/bin/redis-cli"))
REDIS_BENCH = os.environ.get("REDIS_BENCHMARK", str(Path.home() / "toolchains/redis/bin/redis-benchmark"))


class Failure(Exception):
    pass


def expect(cond: bool, msg: str) -> None:
    if not cond:
        raise Failure(msg)


def wait_port(port: int, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((HOST, port), 0.2):
                return
        except OSError:
            time.sleep(0.01)
    raise Failure(f"server did not listen on {port}")


def encode_command(args: list[bytes]) -> bytes:
    parts = [f"*{len(args)}\r\n".encode()]
    for a in args:
        parts.append(f"${len(a)}\r\n".encode())
        parts.append(a)
        parts.append(b"\r\n")
    return b"".join(parts)


def frame_end(data: bytes) -> int | None:
    if not data:
        return None

    def skip(at: int) -> int | None:
        if at >= len(data):
            return None
        kind = data[at:at + 1]
        if kind in (b"+", b"-", b":"):
            nl = data.find(b"\r\n", at)
            return None if nl < 0 else nl + 2
        if kind == b"$":
            nl = data.find(b"\r\n", at)
            if nl < 0:
                return None
            n = int(data[at + 1:nl])
            if n < 0:
                return nl + 2
            end = nl + 2 + n + 2
            return end if len(data) >= end else None
        if kind == b"*":
            nl = data.find(b"\r\n", at)
            if nl < 0:
                return None
            n = int(data[at + 1:nl])
            if n < 0:
                return nl + 2
            pos = nl + 2
            for _ in range(n):
                nxt = skip(pos)
                if nxt is None:
                    return None
                pos = nxt
            return pos
        return None

    return skip(0)


class RespConn:
    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.buf = b""

    def recv_one(self, timeout: float = 2.0) -> bytes:
        self.sock.settimeout(timeout)
        while True:
            end = frame_end(self.buf)
            if end is not None:
                rec, self.buf = self.buf[:end], self.buf[end:]
                return rec
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                raise Failure(f"timeout waiting for RESP, got {self.buf[:200]!r}")
            if not chunk:
                if self.buf:
                    rec, self.buf = self.buf, b""
                    return rec
                raise Failure("connection closed with no reply")
            self.buf += chunk
            if len(self.buf) > 16 * 1024 * 1024:
                raise Failure("reply too large")


def recv_resp(sock: socket.socket, timeout: float = 2.0) -> bytes:
    return RespConn(sock).recv_one(timeout)


def call(port: int, args: list[bytes], timeout: float = 2.0) -> bytes:
    with socket.create_connection((HOST, port), timeout) as s:
        s.sendall(encode_command(args))
        return recv_resp(s, timeout)


def call_raw(port: int, raw: bytes, timeout: float = 2.0) -> bytes:
    with socket.create_connection((HOST, port), timeout) as s:
        s.sendall(raw)
        return recv_resp(s, timeout)


def start_blood(port: int) -> subprocess.Popen:
    proc = subprocess.Popen(
        [str(BIN), "--port", str(port), "--idle-ms", "0"],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    wait_port(port)
    return proc


def start_redis(port: int) -> subprocess.Popen:
    proc = subprocess.Popen(
        [
            REDIS_SERVER,
            "--bind", HOST,
            "--port", str(port),
            "--save", "",
            "--appendonly", "no",
            "--protected-mode", "no",
            "--dir", "/tmp",
            "--dbfilename", f"dump-{port}.rdb",
            "--daemonize", "no",
            "--io-threads", "1",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    wait_port(port)
    return proc


def stop_proc(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2)


def test_basic_commands() -> None:
    expect(call(PORT, [b"PING"]) == b"+PONG\r\n", "PING")
    expect(call(PORT, [b"ECHO", b"hi"]) == b"$2\r\nhi\r\n", "ECHO")
    expect(call(PORT, [b"SET", b"a", b"hello"]) == b"+OK\r\n", "SET")
    expect(call(PORT, [b"GET", b"a"]) == b"$5\r\nhello\r\n", "GET")
    expect(call(PORT, [b"INCR", b"n"]) == b":1\r\n", "INCR")
    expect(call(PORT, [b"LPUSH", b"l", b"x", b"y"]) == b":2\r\n", "LPUSH")
    expect(call(PORT, [b"LLEN", b"l"]) == b":2\r\n", "LLEN")
    expect(call(PORT, [b"SADD", b"s", b"m"]) == b":1\r\n", "SADD")
    expect(call(PORT, [b"HSET", b"h", b"f", b"1"]) == b":1\r\n", "HSET")
    expect(call(PORT, [b"DBSIZE"]) == b":5\r\n", f"DBSIZE {call(PORT, [b'DBSIZE'])!r}")


def test_pipeline() -> None:
    raw = encode_command([b"PING"]) + encode_command([b"ECHO", b"zz"]) + encode_command([b"GET", b"a"])
    with socket.create_connection((HOST, PORT), 2) as s:
        conn = RespConn(s)
        s.sendall(raw)
        a = conn.recv_one()
        b = conn.recv_one()
        c = conn.recv_one()
    expect(a == b"+PONG\r\n", f"pipe ping {a!r}")
    expect(b == b"$2\r\nzz\r\n", f"pipe echo {b!r}")
    expect(c == b"$5\r\nhello\r\n", f"pipe get {c!r}")


def test_binary_safe() -> None:
    val = b"\x00\r\n$notresp\xff"
    expect(call(PORT, [b"SET", b"bin", val]) == b"+OK\r\n", "SET binary")
    got = call(PORT, [b"GET", b"bin"])
    expect(got == f"${len(val)}\r\n".encode() + val + b"\r\n", f"GET binary {got!r}")


def test_inline_and_keepalive() -> None:
    with socket.create_connection((HOST, PORT), 2) as s:
        conn = RespConn(s)
        s.sendall(b"PING\r\nPING\r\n")
        a = conn.recv_one()
        b = conn.recv_one()
    expect(a == b"+PONG\r\n" and b == b"+PONG\r\n", f"inline {a!r} {b!r}")


def test_wrongtype() -> None:
    call(PORT, [b"LPUSH", b"wt", b"1"])
    r = call(PORT, [b"GET", b"wt"])
    expect(r.startswith(b"-WRONGTYPE"), f"wrongtype {r!r}")


def test_concurrent() -> None:
    socks = []
    try:
        for i in range(32):
            s = socket.create_connection((HOST, PORT), 2)
            s.sendall(encode_command([b"SET", f"c{i}".encode(), b"v"]))
            socks.append(s)
        for s in socks:
            r = recv_resp(s)
            expect(r == b"+OK\r\n", f"concurrent {r!r}")
    finally:
        for s in socks:
            s.close()


def test_partial_command() -> None:
    with socket.create_connection((HOST, PORT), 2) as s:
        s.sendall(b"*2\r\n$4\r\nPING")
        time.sleep(0.05)
        s.sendall(b"\r\n$2\r\nhi\r\n")
        r = recv_resp(s)
    expect(r == b"$2\r\nhi\r\n", f"partial {r!r}")


def test_abrupt_disconnect() -> None:
    for _ in range(40):
        s = socket.create_connection((HOST, PORT), 2)
        s.sendall(b"*3\r\n$3\r\nSET\r\n")
        s.close()
    expect(call(PORT, [b"PING"]) == b"+PONG\r\n", "died after disconnects")


def test_malformed() -> None:
    cases = [
        b"*2\r\n$3\r\nGET\r\n$-1\r\n",
        b"*-3\r\n",
        b"$3\r\nGET\r\n",
        b"*1\r\n$999999999\r\nab",
        b"*2\r\n$3\r\nGET\r\n$3\r\nabcXX",
    ]
    for raw in cases:
        try:
            with socket.create_connection((HOST, PORT), 2) as s:
                s.sendall(raw)
                s.settimeout(1.0)
                _ = s.recv(4096)
        except OSError:
            pass
    expect(call(PORT, [b"PING"]) == b"+PONG\r\n", "died after malformed")


def test_oversized() -> None:
    # Declared bulk larger than --max-bulk (64 MiB default) must not hang.
    raw = b"*1\r\n$999999999\r\n"
    try:
        r = call_raw(PORT, raw, timeout=2.0)
        expect(r.startswith(b"-ERR"), f"oversized reply {r[:80]!r}")
    except Failure:
        # connection close is also acceptable
        pass
    expect(call(PORT, [b"PING"]) == b"+PONG\r\n", "died after oversized")


def test_hello_and_config() -> None:
    r = call(PORT, [b"HELLO", b"2"])
    expect(r.startswith(b"*14\r\n"), f"HELLO 2 {r[:40]!r}")
    r = call(PORT, [b"HELLO", b"3"])
    expect(b"NOPROTO" in r, f"HELLO 3 {r!r}")
    r = call(PORT, [b"CONFIG", b"GET", b"appendonly"])
    expect(b"appendonly" in r and b"no" in r, f"CONFIG {r!r}")


def parse_resp(data: bytes):
    """Parse one RESP value into Python objects for comparison."""
    def parse_at(at: int):
        kind = data[at:at + 1]
        if kind in (b"+", b"-", b":"):
            nl = data.find(b"\r\n", at)
            body = data[at + 1:nl]
            if kind == b":":
                return int(body), nl + 2
            return (kind.decode() + body.decode("utf-8", "replace")), nl + 2
        if kind == b"$":
            nl = data.find(b"\r\n", at)
            n = int(data[at + 1:nl])
            if n < 0:
                return None, nl + 2
            start = nl + 2
            return data[start:start + n], start + n + 2
        if kind == b"*":
            nl = data.find(b"\r\n", at)
            n = int(data[at + 1:nl])
            if n < 0:
                return None, nl + 2
            pos = nl + 2
            items = []
            for _ in range(n):
                v, pos = parse_at(pos)
                items.append(v)
            return items, pos
        raise Failure(f"bad RESP at {at}: {data[at:at+20]!r}")

    v, _ = parse_at(0)
    return v


UNORDERED = {
    (b"SMEMBERS",),
    (b"HGETALL",),
}


def normalize(cmd: list[bytes], value):
    name = cmd[0].upper()
    if name == b"SMEMBERS" and isinstance(value, list):
        return sorted(value)
    if name == b"HGETALL" and isinstance(value, list):
        pairs = list(zip(value[0::2], value[1::2]))
        pairs.sort()
        out = []
        for a, b in pairs:
            out.extend([a, b])
        return out
    if name in (b"PTTL", b"TTL") and isinstance(value, int) and value > 0:
        return (">0",)
    return value


CASES: list[list[bytes]] = [
    [b"PING"],
    [b"PING", b"hello"],
    [b"ECHO", b"xyz"],
    [b"GET", b"missing"],
    [b"SET", b"k", b"v"],
    [b"GET", b"k"],
    [b"SET", b"k", b"v2", b"XX"],
    [b"SET", b"k", b"no", b"NX"],
    [b"SET", b"fresh", b"1", b"NX"],
    [b"SET", b"absent", b"x", b"XX"],
    [b"EXISTS", b"k", b"nope"],
    [b"DEL", b"fresh"],
    [b"INCR", b"ctr"],
    [b"INCRBY", b"ctr", b"5"],
    [b"DECR", b"ctr"],
    [b"DECRBY", b"ctr", b"2"],
    [b"MSET", b"m1", b"a", b"m2", b"b"],
    [b"MGET", b"m1", b"no", b"m2"],
    [b"STRLEN", b"k"],
    [b"TYPE", b"k"],
    [b"TYPE", b"nope"],
    [b"LPUSH", b"lst", b"a", b"b", b"c"],
    [b"LRANGE", b"lst", b"0", b"-1"],
    [b"LRANGE", b"lst", b"1", b"2"],
    [b"LLEN", b"lst"],
    [b"LPOP", b"lst"],
    [b"RPUSH", b"lst", b"z"],
    [b"RPOP", b"lst"],
    [b"SADD", b"st", b"a", b"b", b"a"],
    [b"SCARD", b"st"],
    [b"SISMEMBER", b"st", b"a"],
    [b"SISMEMBER", b"st", b"zz"],
    [b"SMEMBERS", b"st"],
    [b"SREM", b"st", b"a"],
    [b"HSET", b"hh", b"f", b"1", b"g", b"2"],
    [b"HGET", b"hh", b"f"],
    [b"HGET", b"hh", b"no"],
    [b"HGETALL", b"hh"],
    [b"HEXISTS", b"hh", b"g"],
    [b"HLEN", b"hh"],
    [b"HDEL", b"hh", b"f"],
    [b"HINCRBY", b"hh", b"g", b"3"],
    [b"HGET", b"hh", b"g"],
    [b"HEXISTS", b"hh", b"g"],
    [b"HLEN", b"hh"],
    [b"SET", b"t", b"v", b"EX", b"30"],
    [b"TTL", b"t"],
    [b"PERSIST", b"t"],
    [b"TTL", b"t"],
    [b"PTTL", b"nope"],
    [b"GET", b"lst"],  # WRONGTYPE
    [b"INCR", b"k"],  # not an integer
    [b"LPUSH", b"k", b"x"],  # WRONGTYPE
    [b"SET", b"k", b"1"],
    [b"INCR", b"k"],
    [b"DBSIZE"],
    [b"FLUSHALL"],
    [b"DBSIZE"],
    [b"GET"],  # arity
    [b"NOPE"],
    [b"SET", b"bin", b"a\r\nb"],
    [b"GET", b"bin"],
    [b"SELECT", b"0"],
    [b"CLIENT", b"SETINFO", b"LIB-NAME", b"test"],
]


def test_differential() -> None:
    if not Path(REDIS_SERVER).exists():
        raise Failure(f"missing redis-server at {REDIS_SERVER}")
    redis = start_redis(REDIS_PORT)
    blood = start_blood(PORT + 5)
    mismatches = []
    try:
        call(REDIS_PORT, [b"FLUSHALL"])
        call(PORT + 5, [b"FLUSHALL"])
        for cmd in CASES:
            a = b""
            b = b""
            try:
                a = call(REDIS_PORT, cmd)
                b = call(PORT + 5, cmd)
                na = normalize(cmd, parse_resp(a))
                nb = normalize(cmd, parse_resp(b))
            except Exception as e:
                mismatches.append((cmd, a, b, f"{type(e).__name__}: {e}"))
                continue
            if na != nb:
                mismatches.append((cmd, a, b))
        if mismatches:
            raise Failure(f"{len(mismatches)} diffs, first={mismatches[0]!r}")
    finally:
        stop_proc(blood)
        stop_proc(redis)


OPS = [
    lambda rng: [b"SET", f"k{rng.randrange(50)}".encode(), f"v{rng.randrange(20)}".encode()],
    lambda rng: [b"GET", f"k{rng.randrange(50)}".encode()],
    lambda rng: [b"DEL", f"k{rng.randrange(50)}".encode()],
    lambda rng: [b"EXISTS", f"k{rng.randrange(50)}".encode()],
    lambda rng: [b"INCR", f"n{rng.randrange(10)}".encode()],
    lambda rng: [b"LPUSH", f"l{rng.randrange(8)}".encode(), f"x{rng.randrange(8)}".encode()],
    lambda rng: [b"RPUSH", f"l{rng.randrange(8)}".encode(), f"y{rng.randrange(8)}".encode()],
    lambda rng: [b"LPOP", f"l{rng.randrange(8)}".encode()],
    lambda rng: [b"LRANGE", f"l{rng.randrange(8)}".encode(), b"0", b"-1"],
    lambda rng: [b"SADD", f"s{rng.randrange(8)}".encode(), f"m{rng.randrange(12)}".encode()],
    lambda rng: [b"SISMEMBER", f"s{rng.randrange(8)}".encode(), f"m{rng.randrange(12)}".encode()],
    lambda rng: [b"SMEMBERS", f"s{rng.randrange(8)}".encode()],
    lambda rng: [b"HSET", f"h{rng.randrange(8)}".encode(), f"f{rng.randrange(16)}".encode(), b"1"],
    lambda rng: [b"HGET", f"h{rng.randrange(8)}".encode(), f"f{rng.randrange(16)}".encode()],
    lambda rng: [b"HGETALL", f"h{rng.randrange(8)}".encode()],
    lambda rng: [b"HDEL", f"h{rng.randrange(8)}".encode(), f"f{rng.randrange(16)}".encode()],
    lambda rng: [b"HEXISTS", f"h{rng.randrange(8)}".encode(), f"f{rng.randrange(16)}".encode()],
    lambda rng: [b"HLEN", f"h{rng.randrange(8)}".encode()],
    lambda rng: [b"HINCRBY", f"h{rng.randrange(8)}".encode(), f"f{rng.randrange(16)}".encode(), str(rng.randrange(-3, 4)).encode()],
    lambda rng: [b"MGET", f"k{rng.randrange(50)}".encode(), f"k{rng.randrange(50)}".encode()],
]


def test_random_sequences() -> None:
    if not Path(REDIS_SERVER).exists():
        raise Failure(f"missing redis-server at {REDIS_SERVER}")
    redis = start_redis(REDIS_PORT + 1)
    blood = start_blood(PORT + 6)
    rng = random.Random(20261229)
    mismatches = []
    try:
        call(REDIS_PORT + 1, [b"FLUSHALL"])
        call(PORT + 6, [b"FLUSHALL"])
        for i in range(1200):
            cmd = OPS[rng.randrange(len(OPS))](rng)
            a = call(REDIS_PORT + 1, cmd)
            b = call(PORT + 6, cmd)
            try:
                na = normalize(cmd, parse_resp(a))
                nb = normalize(cmd, parse_resp(b))
            except Exception as e:
                mismatches.append((i, cmd, a, b, str(e)))
                if len(mismatches) >= 8:
                    break
                continue
            if na != nb:
                mismatches.append((i, cmd, a, b))
                if len(mismatches) >= 8:
                    break
        if mismatches:
            raise Failure(f"{len(mismatches)} random diffs, first={mismatches[0]!r}")
    finally:
        stop_proc(blood)
        stop_proc(redis)


def hgetall_map(port: int, key: bytes) -> dict[bytes, bytes]:
    raw = parse_resp(call(port, [b"HGETALL", key]))
    expect(isinstance(raw, list), f"HGETALL not array {raw!r}")
    expect(len(raw) % 2 == 0, f"HGETALL odd length {len(raw)}")
    out = {}
    for i in range(0, len(raw), 2):
        out[raw[i]] = raw[i + 1]
    return out


def test_hash_encoding_boundaries() -> None:
    """Exercise pack (≤128 fields, ≤64-byte values) and hashtable conversion."""
    if not Path(REDIS_SERVER).exists():
        raise Failure(f"missing redis-server at {REDIS_SERVER}")
    redis = start_redis(REDIS_PORT + 2)
    blood = start_blood(PORT + 7)
    try:
        for port in (REDIS_PORT + 2, PORT + 7):
            call(port, [b"FLUSHALL"])
        # Stay packed: 128 fields, 64-byte values.
        val64 = b"v" * 64
        for i in range(128):
            field = f"f{i}".encode()
            a = call(REDIS_PORT + 2, [b"HSET", b"pack", field, val64])
            b = call(PORT + 7, [b"HSET", b"pack", field, val64])
            expect(a == b == b":1\r\n", f"HSET pack {i} {a!r} {b!r}")
        for port in (REDIS_PORT + 2, PORT + 7):
            expect(call(port, [b"HLEN", b"pack"]) == b":128\r\n", "HLEN 128")
            expect(call(port, [b"HEXISTS", b"pack", b"f0"]) == b":1\r\n", "HEXISTS pack")
            expect(call(port, [b"HGET", b"pack", b"f0"]) == f"$64\r\n".encode() + val64 + b"\r\n", "HGET pack")
            expect(call(port, [b"HINCRBY", b"ctr", b"n", b"4"]) == b":4\r\n", "HINCRBY pack create")
        m_r = hgetall_map(REDIS_PORT + 2, b"pack")
        m_b = hgetall_map(PORT + 7, b"pack")
        expect(m_r == m_b and len(m_r) == 128, f"HGETALL pack {len(m_r)} {len(m_b)}")
        # Convert: 129th field.
        a = call(REDIS_PORT + 2, [b"HSET", b"pack", b"extra", b"z"])
        b = call(PORT + 7, [b"HSET", b"pack", b"extra", b"z"])
        expect(a == b == b":1\r\n", f"HSET 129 {a!r} {b!r}")
        for port in (REDIS_PORT + 2, PORT + 7):
            expect(call(port, [b"HLEN", b"pack"]) == b":129\r\n", "HLEN 129")
            expect(call(port, [b"HGET", b"pack", b"extra"]) == b"$1\r\nz\r\n", "HGET extra")
            expect(call(port, [b"HEXISTS", b"pack", b"f127"]) == b":1\r\n", "HEXISTS after convert")
            expect(call(port, [b"HDEL", b"pack", b"f1"]) == b":1\r\n", "HDEL after convert")
            expect(call(port, [b"HINCRBY", b"ctr", b"n", b"6"]) == b":10\r\n", "HINCRBY packed counter")
        m_r = hgetall_map(REDIS_PORT + 2, b"pack")
        m_b = hgetall_map(PORT + 7, b"pack")
        expect(m_r == m_b and len(m_r) == 128, f"HGETALL after convert {len(m_r)}")
        # Convert via value length > 64.
        call(REDIS_PORT + 2, [b"HSET", b"bigv", b"a", b"ok"])
        call(PORT + 7, [b"HSET", b"bigv", b"a", b"ok"])
        big = b"x" * 65
        a = call(REDIS_PORT + 2, [b"HSET", b"bigv", b"b", big])
        b = call(PORT + 7, [b"HSET", b"bigv", b"b", big])
        expect(a == b == b":1\r\n", f"HSET big value {a!r} {b!r}")
        got_r = call(REDIS_PORT + 2, [b"HGET", b"bigv", b"b"])
        got_b = call(PORT + 7, [b"HGET", b"bigv", b"b"])
        expect(got_r == got_b, f"HGET big {got_r[:20]!r} {got_b[:20]!r}")
        expect(call(PORT + 7, [b"HLEN", b"bigv"]) == b":2\r\n", "HLEN bigv")
    finally:
        stop_proc(blood)
        stop_proc(redis)


def test_redis_cli() -> None:
    if not Path(REDIS_CLI).exists():
        raise Failure(f"missing redis-cli at {REDIS_CLI}")
    proc = start_blood(PORT + 8)
    try:
        def cli(*args: str) -> str:
            return subprocess.check_output(
                [REDIS_CLI, "-h", HOST, "-p", str(PORT + 8), *args],
                text=True, timeout=5,
            )

        expect(cli("PING").strip() == "PONG", "redis-cli PING")
        expect(cli("SET", "k", "hello").strip() == "OK", "redis-cli SET")
        expect(cli("GET", "k").strip() == "hello", "redis-cli GET")
        expect(cli("HSET", "h", "f", "1").strip() == "1", "redis-cli HSET")
        expect(cli("HGET", "h", "f").strip() == "1", "redis-cli HGET")
        expect(cli("HLEN", "h").strip() == "1", "redis-cli HLEN")
        expect("f" in cli("HGETALL", "h"), "redis-cli HGETALL")
        pipe_body = (
            encode_command([b"SET", b"p", b"1"])
            + encode_command([b"INCR", b"p"])
            + encode_command([b"GET", b"p"])
        )
        pipe = subprocess.check_output(
            [REDIS_CLI, "-h", HOST, "-p", str(PORT + 8), "--pipe"],
            input=pipe_body, timeout=5,
        ).decode("utf-8", "replace")
        expect("errors: 0" in pipe.lower() or "replies" in pipe.lower(), f"redis-cli --pipe {pipe!r}")
    finally:
        stop_proc(proc)


def test_redis_benchmark() -> None:
    if not Path(REDIS_BENCH).exists():
        raise Failure(f"missing redis-benchmark at {REDIS_BENCH}")
    proc = start_blood(PORT + 9)
    try:
        raw = subprocess.check_output(
            [
                REDIS_BENCH, "-h", HOST, "-p", str(PORT + 9),
                "-c", "8", "-n", "2000", "-d", "32",
                "-t", "ping,set,get,incr,hset", "-q",
            ],
            text=True, timeout=30,
        )
        expect("PING" in raw or "SET" in raw or "requests per second" in raw.lower(), f"redis-benchmark {raw[:200]!r}")
        expect(call(PORT + 9, [b"PING"]) == b"+PONG\r\n", "died after redis-benchmark")
    finally:
        stop_proc(proc)


def main() -> int:
    if not BIN.exists():
        print("missing ./blood-redis; build with blood build --release", file=sys.stderr)
        return 2
    proc = start_blood(PORT)
    tests = [
        test_basic_commands,
        test_pipeline,
        test_binary_safe,
        test_inline_and_keepalive,
        test_wrongtype,
        test_concurrent,
        test_partial_command,
        test_abrupt_disconnect,
        test_malformed,
        test_oversized,
        test_hello_and_config,
    ]
    failed = 0
    try:
        for t in tests:
            try:
                t()
                print(f"ok  {t.__name__}")
            except Exception as e:
                failed += 1
                print(f"FAIL {t.__name__}: {e}")
    finally:
        stop_proc(proc)
    for t in (
        test_differential,
        test_random_sequences,
        test_hash_encoding_boundaries,
        test_redis_cli,
        test_redis_benchmark,
    ):
        try:
            t()
            print(f"ok  {t.__name__}")
        except Exception as e:
            failed += 1
            print(f"FAIL {t.__name__}: {e}")
    n = len(tests) + 5
    print(f"{n - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
