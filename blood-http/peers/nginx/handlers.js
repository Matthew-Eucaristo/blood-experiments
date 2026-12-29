const PLAINTEXT = "Hello, World!";
const CPU_ITERS = 25000;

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

function plaintext(r) {
    if (r.method !== "GET" && r.method !== "HEAD") {
        r.return(405, "method not allowed\n");
        return;
    }
    r.headersOut["Content-Type"] = "text/plain; charset=utf-8";
    r.return(200, r.method === "HEAD" ? "" : PLAINTEXT);
}

function json(r) {
    if (r.method !== "GET" && r.method !== "HEAD") {
        r.return(405, "method not allowed\n");
        return;
    }
    r.headersOut["Content-Type"] = "application/json";
    r.return(200, r.method === "HEAD" ? "" : JSON.stringify({ message: PLAINTEXT }));
}

function echo(r) {
    if (r.method !== "POST") {
        r.return(405, "method not allowed\n");
        return;
    }
    r.headersOut["Content-Type"] = "application/octet-stream";
    r.return(200, r.requestText || "");
}

function cpu(r) {
    if (r.method !== "GET" && r.method !== "HEAD") {
        r.return(405, "method not allowed\n");
        return;
    }
    let iters = CPU_ITERS;
    if (r.args.n) {
        const n = parseInt(r.args.n, 10);
        if (!isNaN(n) && n >= 0) iters = n;
    }
    if (iters > 1000000) iters = 1000000;
    r.headersOut["Content-Type"] = "text/plain; charset=utf-8";
    r.return(200, r.method === "HEAD" ? "" : String(cpuMix(iters)) + "\n");
}

function healthz(r) {
    r.headersOut["Content-Type"] = "text/plain; charset=utf-8";
    r.return(200, r.method === "HEAD" ? "" : "ok\n");
}

export default { plaintext, json, echo, cpu, healthz };
