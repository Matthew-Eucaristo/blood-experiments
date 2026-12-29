#!/usr/bin/env node
"use strict";

const cluster = require("cluster");
const fs = require("fs");
const http = require("http");
const path = require("path");
const os = require("os");

const PLAINTEXT = "Hello, World!";
const CPU_ITERS = 25000;
const MAX_BODY = 1 << 20;

function arg(name, fallback) {
  const i = process.argv.indexOf(name);
  if (i >= 0 && i + 1 < process.argv.length) return process.argv[i + 1];
  return fallback;
}

const host = arg("--host", "127.0.0.1");
const port = Number(arg("--port", "8080"));
const workers = Math.max(1, Number(arg("--workers", "1")));
const root = path.resolve(arg("--root", "public"));

function cpuMix(iters) {
  let x = 1 >>> 0;
  for (let i = 0; i < iters; i++) {
    x ^= x << 13;
    x ^= x >>> 17;
    x ^= x << 5;
    x >>>= 0;
  }
  return x >>> 0;
}

function send(res, status, type, body, head) {
  const buf = Buffer.isBuffer(body) ? body : Buffer.from(body);
  res.writeHead(status, {
    "Content-Type": type,
    "Content-Length": buf.length,
  });
  res.end(head ? undefined : buf);
}

function safeJoin(urlPath) {
  let decoded;
  try {
    decoded = decodeURIComponent(urlPath);
  } catch {
    return null;
  }
  if (decoded.includes("\0") || decoded.includes("\\")) return null;
  const parts = decoded.split("/").filter((p) => p && p !== ".");
  if (parts.some((p) => p === "..")) return null;
  const full = path.resolve(root, ...parts);
  if (full !== root && !full.startsWith(root + path.sep)) return null;
  return full;
}

function handler(req, res) {
  const url = new URL(req.url, "http://127.0.0.1");
  const head = req.method === "HEAD";
  if (url.pathname === "/healthz") {
    if (req.method !== "GET" && req.method !== "HEAD") return send(res, 405, "text/plain; charset=utf-8", "method not allowed\n", false);
    return send(res, 200, "text/plain; charset=utf-8", "ok\n", head);
  }
  if (url.pathname === "/plaintext") {
    if (req.method !== "GET" && req.method !== "HEAD") return send(res, 405, "text/plain; charset=utf-8", "method not allowed\n", false);
    return send(res, 200, "text/plain; charset=utf-8", PLAINTEXT, head);
  }
  if (url.pathname === "/json") {
    if (req.method !== "GET" && req.method !== "HEAD") return send(res, 405, "text/plain; charset=utf-8", "method not allowed\n", false);
    return send(res, 200, "application/json", JSON.stringify({ message: PLAINTEXT }), head);
  }
  if (url.pathname === "/cpu") {
    if (req.method !== "GET" && req.method !== "HEAD") return send(res, 405, "text/plain; charset=utf-8", "method not allowed\n", false);
    let iters = CPU_ITERS;
    if (url.searchParams.has("n")) {
      const n = Number(url.searchParams.get("n"));
      if (Number.isFinite(n) && n >= 0) iters = n;
    }
    if (iters > 1000000) iters = 1000000;
    return send(res, 200, "text/plain; charset=utf-8", String(cpuMix(iters)) + "\n", head);
  }
  if (url.pathname === "/echo") {
    if (req.method !== "POST") return send(res, 405, "text/plain; charset=utf-8", "method not allowed\n", false);
    const chunks = [];
    let size = 0;
    req.on("data", (c) => {
      size += c.length;
      if (size > MAX_BODY) {
        send(res, 413, "text/plain; charset=utf-8", "Payload Too Large\n", false);
        req.destroy();
        return;
      }
      chunks.push(c);
    });
    req.on("end", () => {
      if (res.headersSent) return;
      send(res, 200, "application/octet-stream", Buffer.concat(chunks), false);
    });
    return;
  }
  if (url.pathname.startsWith("/static/")) {
    if (req.method !== "GET" && req.method !== "HEAD") return send(res, 405, "text/plain; charset=utf-8", "method not allowed\n", false);
    const full = safeJoin(url.pathname);
    if (!full) return send(res, 404, "text/plain; charset=utf-8", "not found\n", head);
    fs.readFile(full, (err, data) => {
      if (err) return send(res, 404, "text/plain; charset=utf-8", "not found\n", head);
      const type = full.endsWith(".txt") ? "text/plain; charset=utf-8" : "application/octet-stream";
      send(res, 200, type, data, head);
    });
    return;
  }
  send(res, 404, "text/plain; charset=utf-8", "not found\n", head);
}

if (cluster.isPrimary && workers > 1) {
  for (let i = 0; i < workers; i++) cluster.fork();
  cluster.on("exit", () => cluster.fork());
  process.stderr.write(`peer-node listening on ${host}:${port} workers=${workers}\n`);
} else {
  http.createServer(handler).listen(port, host, () => {
    if (workers === 1) process.stderr.write(`peer-node listening on ${host}:${port} workers=1\n`);
  });
}
