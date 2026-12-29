#!/usr/bin/env python3
"""Start each server and assert equivalent benchmark responses."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
NODE = os.environ.get("NODE_BIN", str(Path.home() / "toolchains/node/bin/node"))
NGINX = os.environ.get("NGINX_BIN", str(Path.home() / "toolchains/nginx/sbin/nginx"))


def wait_port(port: int, timeout: float = 6.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, port), 0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f"port {port} did not open")


def fetch(port: int, raw: bytes) -> bytes:
    with socket.create_connection((HOST, port), 2) as s:
        s.sendall(raw)
        s.settimeout(2)
        data = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
            if b"\r\n\r\n" in data:
                head, body = data.split(b"\r\n\r\n", 1)
                for line in head.split(b"\r\n"):
                    if line.lower().startswith(b"content-length:"):
                        n = int(line.split(b":", 1)[1])
                        if len(body) >= n:
                            return data
        return data


def body_of(resp: bytes) -> bytes:
    return resp.split(b"\r\n\r\n", 1)[1]


def start(name: str, port: int) -> subprocess.Popen:
    env = os.environ.copy()
    if name == "blood":
        cmd = [str(ROOT / "blood-http"), "--port", str(port), "--workers", "1", "--root", str(ROOT / "public")]
    elif name == "go":
        cmd = [str(ROOT / "peers/go/peer-go"), "--port", str(port), "--workers", "1", "--root", str(ROOT / "public")]
    elif name == "node":
        cmd = [NODE, str(ROOT / "peers/node/server.js"), "--port", str(port), "--workers", "1", "--root", str(ROOT / "public")]
    elif name == "rust":
        cmd = [str(ROOT / "peers/rust/peer-rust"), "--port", str(port), "--workers", "1", "--root", str(ROOT / "public")]
    elif name == "nginx":
        conf = ROOT / "bench/tmp" / f"nginx-{port}.conf"
        conf.parent.mkdir(parents=True, exist_ok=True)
        subprocess.check_call([
            sys.executable, str(ROOT / "scripts/render-nginx.py"),
            "--workers", "1", "--port", str(port), "--root", str(ROOT / "public"),
            "--out", str(conf), "--pid", str(ROOT / "bench/tmp" / f"nginx-{port}.pid"),
            "--errorlog", str(ROOT / "bench/tmp" / f"nginx-{port}.log"),
            "--jspath", str(ROOT / "peers/nginx"),
        ])
        cmd = [NGINX, "-c", str(conf), "-p", str(ROOT / "bench/tmp")]
    else:
        raise ValueError(name)
    proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_port(port)
    return proc


def stop(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2)


CASES = [
    ("plaintext", b"GET /plaintext HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n", b"Hello, World!"),
    ("json", b"GET /json HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n", b'{"message":"Hello, World!"}'),
    ("echo", b"POST /echo HTTP/1.1\r\nHost: x\r\nContent-Length: 11\r\nConnection: close\r\n\r\nhello world", b"hello world"),
    ("cpu", b"GET /cpu HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n", b"1014504796\n"),
    ("small", b"GET /static/small.txt HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n", b"S" * 1024),
    ("large", b"GET /static/large.bin HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n", bytes([i % 256 for i in range(65536)])),
]


def main() -> int:
    servers = ["blood", "nginx", "go", "node", "rust"]
    failed = 0
    port = 18100
    report = []
    for name in servers:
        proc = start(name, port)
        try:
            for label, raw, want in CASES:
                got = body_of(fetch(port, raw))
                ok = got == want
                report.append({"server": name, "case": label, "ok": ok})
                if not ok:
                    failed += 1
                    print(f"FAIL {name} {label}: got {got[:80]!r} want {want[:80]!r}")
                else:
                    print(f"ok   {name} {label}")
        finally:
            stop(proc)
        port += 1
    out = ROOT / "bench" / "raw"
    out.mkdir(parents=True, exist_ok=True)
    (out / "correctness.json").write_text(__import__("json").dumps(report, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
