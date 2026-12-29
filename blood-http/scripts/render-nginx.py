#!/usr/bin/env python3
import argparse
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--workers", required=True)
p.add_argument("--port", required=True)
p.add_argument("--root", required=True)
p.add_argument("--out", required=True)
p.add_argument("--pid", required=True)
p.add_argument("--errorlog", required=True)
p.add_argument("--jspath", required=True)
args = p.parse_args()
src = Path(__file__).resolve().parents[1] / "peers/nginx/nginx.conf.in"
text = src.read_text()
repl = {
    "@WORKERS@": args.workers,
    "@PORT@": args.port,
    "@ROOT@": str(Path(args.root).resolve()),
    "@PID@": args.pid,
    "@ERRORLOG@": args.errorlog,
    "@JSPATH@": str(Path(args.jspath).resolve()),
}
for k, v in repl.items():
    text = text.replace(k, v)
Path(args.out).write_text(text)
