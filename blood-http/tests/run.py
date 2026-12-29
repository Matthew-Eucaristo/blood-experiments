#!/usr/bin/env python3
"""Integration and robustness tests for blood-http."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "blood-http"
HOST = "127.0.0.1"
PORT = 18090


class Failure(Exception):
    pass


def wait_port(port: int, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, port), 0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise Failure(f"server did not listen on {port}")


def recv_http(sock: socket.socket, timeout: float = 2.0) -> bytes:
    sock.settimeout(timeout)
    data = b""
    while True:
        try:
            chunk = sock.recv(65536)
        except socket.timeout:
            break
        if not chunk:
            break
        data += chunk
        if b"\r\n\r\n" in data:
            head, body = data.split(b"\r\n\r\n", 1)
            length = None
            close = False
            for line in head.split(b"\r\n"):
                low = line.lower()
                if low.startswith(b"content-length:"):
                    length = int(line.split(b":", 1)[1])
                if low.startswith(b"connection:") and b"close" in low:
                    close = True
            if length is not None and len(body) >= length:
                if close:
                    continue
                return data
    return data


def request(raw: bytes, port: int = PORT, timeout: float = 2.0) -> bytes:
    with socket.create_connection((HOST, port), timeout) as s:
        s.sendall(raw)
        return recv_http(s, timeout)


def expect(cond: bool, msg: str) -> None:
    if not cond:
        raise Failure(msg)


def start_server(port: int, workers: int = 1) -> subprocess.Popen:
    proc = subprocess.Popen(
        [str(BIN), "--port", str(port), "--workers", str(workers), "--root", str(ROOT / "public"),
         "--idle-ms", "1500", "--header-ms", "800"],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    wait_port(port)
    return proc


def stop_server(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2)


def test_routes() -> None:
    r = request(b"GET /plaintext HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    expect(b"200 OK" in r and r.endswith(b"Hello, World!"), f"plaintext: {r!r}")
    r = request(b"GET /json HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    expect(b'{"message":"Hello, World!"}' in r, f"json: {r!r}")
    r = request(b"HEAD /plaintext HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    expect(b"Content-Length: 13" in r and not r.endswith(b"Hello, World!"), f"head: {r!r}")
    r = request(b"POST /echo HTTP/1.1\r\nHost: x\r\nContent-Length: 4\r\nConnection: close\r\n\r\nabcd")
    expect(r.endswith(b"abcd"), f"echo: {r!r}")
    r = request(b"GET /cpu HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    expect(r.endswith(b"1014504796\n"), f"cpu: {r!r}")
    r = request(b"GET /static/small.txt HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    expect(b"200 OK" in r and r.endswith(b"S" * 1024), "small static")
    r = request(b"GET /static/large.bin HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    expect(b"200 OK" in r and len(r.split(b"\r\n\r\n", 1)[1]) == 65536, "large static")
    r = request(b"GET /missing HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    expect(b"404" in r, "404")
    r = request(b"PUT /plaintext HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    expect(b"405" in r, "405")


def test_keepalive_and_pipeline() -> None:
    with socket.create_connection((HOST, PORT), 2) as s:
        s.sendall(b"GET /plaintext HTTP/1.1\r\nHost: x\r\n\r\n")
        first = recv_http(s)
        expect(b"keep-alive" in first and first.endswith(b"Hello, World!"), f"keepalive first: {first!r}")
        s.sendall(b"GET /json HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        second = recv_http(s)
        expect(b'{"message":"Hello, World!"}' in second, f"keepalive second: {second!r}")
    with socket.create_connection((HOST, PORT), 2) as s:
        s.sendall(
            b"GET /plaintext HTTP/1.1\r\nHost: x\r\n\r\n"
            b"GET /json HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n"
        )
        data = b""
        s.settimeout(2)
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
        expect(data.count(b"HTTP/1.1 200") == 2, f"pipeline: {data!r}")


def test_traversal() -> None:
    for path in [b"/static/../LICENSE", b"/static/%2e%2e/LICENSE", b"/static/..%2fLICENSE"]:
        r = request(b"GET " + path + b" HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        expect(b"404" in r, f"traversal {path!r}: {r!r}")
        expect(b"MIT License" not in r, "traversal leaked file")


def test_malformed() -> None:
    cases = [
        b"GET / HTTP/1.1\r\n\r\n",
        b"GET / HTTP/1.1\nHost: x\n\n",
        b"NOT A REQUEST\r\n\r\n",
        b"GET / HTTP/2.0\r\nHost: x\r\n\r\n",
        b"POST /echo HTTP/1.1\r\nHost: x\r\n\r\n",
        b"POST /echo HTTP/1.1\r\nHost: x\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n",
        b"GET / HTTP/1.1\r\nHost: x\r\nX-Bad\r\n\r\n",
        b"GET http://example/ HTTP/1.1\r\nHost: x\r\n\r\n",
    ]
    for raw in cases:
        r = request(raw)
        expect(r.startswith(b"HTTP/1.1 "), f"malformed produced no response: {raw!r} -> {r!r}")
        expect(b" 200 " not in r.split(b"\r\n", 1)[0], f"malformed accepted: {raw!r} -> {r!r}")
    # server still alive
    r = request(b"GET /healthz HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    expect(b"200 OK" in r, "server died after malformed requests")


def test_oversized_headers() -> None:
    raw = b"GET /plaintext HTTP/1.1\r\nHost: x\r\nX-Long: " + (b"a" * 40000) + b"\r\n\r\n"
    r = request(raw, timeout=3)
    expect(b"431" in r or b"400" in r, f"oversized headers: {r[:80]!r}")
    r = request(b"GET /healthz HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    expect(b"200 OK" in r, "server died after oversized headers")


def test_partial_and_slow() -> None:
    with socket.create_connection((HOST, PORT), 2) as s:
        s.sendall(b"GET /plaintext HTTP/1.1\r\nHost: ")
        time.sleep(0.2)
        s.sendall(b"x\r\nConnection: close\r\n\r\n")
        r = recv_http(s)
        expect(r.endswith(b"Hello, World!"), f"partial: {r!r}")
    # slowloris-style: headers never finish; server must time out and stay alive
    s = socket.create_connection((HOST, PORT), 2)
    s.sendall(b"GET /plaintext HTTP/1.1\r\n")
    time.sleep(1.2)
    try:
        s.sendall(b"Host: x\r\n\r\n")
        leftover = recv_http(s, timeout=0.5)
    except OSError:
        leftover = b""
    s.close()
    r = request(b"GET /healthz HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    expect(b"200 OK" in r, f"server died after slow client leftover={leftover!r}")


def test_abrupt_disconnect() -> None:
    for _ in range(20):
        s = socket.create_connection((HOST, PORT), 2)
        s.sendall(b"GET /plaintext HTTP/1.1\r\nHost: x\r\n")
        s.close()
    r = request(b"GET /healthz HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    expect(b"200 OK" in r, "server died after abrupt disconnects")


def test_concurrent() -> None:
    socks = []
    try:
        for _ in range(32):
            s = socket.create_connection((HOST, PORT), 2)
            s.sendall(b"GET /plaintext HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
            socks.append(s)
        for s in socks:
            r = recv_http(s)
            expect(r.endswith(b"Hello, World!"), f"concurrent: {r!r}")
    finally:
        for s in socks:
            s.close()


def test_workers() -> None:
    port = PORT + 1
    proc = start_server(port, workers=2)
    try:
        r = request(b"GET /plaintext HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n", port=port)
        expect(r.endswith(b"Hello, World!"), f"workers=2: {r!r}")
    finally:
        stop_server(proc)


def main() -> int:
    if not BIN.exists():
        print("missing blood-http binary; run scripts/build.sh", file=sys.stderr)
        return 2
    proc = start_server(PORT, workers=1)
    tests = [
        test_routes,
        test_keepalive_and_pipeline,
        test_traversal,
        test_malformed,
        test_oversized_headers,
        test_partial_and_slow,
        test_abrupt_disconnect,
        test_concurrent,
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
        try:
            test_workers()
            print("ok  test_workers")
        except Exception as e:
            failed += 1
            print(f"FAIL test_workers: {e}")
    finally:
        stop_server(proc)
    print(f"{len(tests)+1 - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
