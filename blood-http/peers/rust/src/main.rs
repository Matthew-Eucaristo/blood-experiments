use axum::body::Bytes;
use axum::extract::{DefaultBodyLimit, Query};
use axum::http::{header, HeaderValue, Method, StatusCode, Uri};
use axum::response::Response;
use axum::routing::{get, post};
use axum::Router;
use serde::Serialize;
use std::collections::HashMap;
use std::env;
use std::net::SocketAddr;
use std::path::{Component, Path, PathBuf};

const PLAINTEXT: &str = "Hello, World!";
const CPU_ITERS: u64 = 25000;
const MAX_BODY: usize = 1 << 20;

#[derive(Serialize)]
struct JsonMsg {
    message: &'static str,
}

fn cpu_mix(iters: u64) -> u32 {
    let mut x: u32 = 1;
    for _ in 0..iters {
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
    }
    x
}

fn text(status: StatusCode, body: &'static str, head: bool) -> Response {
    let mut res = if head {
        Response::new(axum::body::Body::empty())
    } else {
        Response::new(axum::body::Body::from(body))
    };
    *res.status_mut() = status;
    res.headers_mut().insert(
        header::CONTENT_TYPE,
        HeaderValue::from_static("text/plain; charset=utf-8"),
    );
    res.headers_mut().insert(
        header::CONTENT_LENGTH,
        HeaderValue::from_str(&body.len().to_string()).unwrap(),
    );
    res
}

fn bytes(status: StatusCode, ctype: &'static str, body: Vec<u8>, head: bool) -> Response {
    let len = body.len();
    let mut res = if head {
        Response::new(axum::body::Body::empty())
    } else {
        Response::new(axum::body::Body::from(body))
    };
    *res.status_mut() = status;
    res.headers_mut()
        .insert(header::CONTENT_TYPE, HeaderValue::from_static(ctype));
    res.headers_mut().insert(
        header::CONTENT_LENGTH,
        HeaderValue::from_str(&len.to_string()).unwrap(),
    );
    res
}

fn arg(name: &str, fallback: &str) -> String {
    let mut args = env::args().skip(1);
    while let Some(a) = args.next() {
        if a == name {
            return args.next().unwrap_or_else(|| fallback.to_string());
        }
    }
    fallback.to_string()
}

fn safe_join(root: &Path, url_path: &str) -> Option<PathBuf> {
    let decoded = urlencoding_decode(url_path)?;
    if decoded.contains('\0') || decoded.contains('\\') {
        return None;
    }
    let mut out = root.to_path_buf();
    for part in decoded.split('/') {
        if part.is_empty() || part == "." {
            continue;
        }
        if part == ".." {
            return None;
        }
        out.push(part);
    }
    let canon_root = std::fs::canonicalize(root).ok()?;
    let canon = std::fs::canonicalize(&out).ok()?;
    if canon == canon_root || !canon.starts_with(&canon_root) {
        return None;
    }
    if canon.components().any(|c| matches!(c, Component::ParentDir)) {
        return None;
    }
    Some(canon)
}

fn urlencoding_decode(s: &str) -> Option<String> {
    let bytes = s.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%' {
            if i + 2 >= bytes.len() {
                return None;
            }
            let h = hex(bytes[i + 1])?;
            let l = hex(bytes[i + 2])?;
            let v = (h << 4) | l;
            if v == 0 {
                return None;
            }
            out.push(v);
            i += 3;
        } else {
            out.push(bytes[i]);
            i += 1;
        }
    }
    String::from_utf8(out).ok()
}

fn hex(b: u8) -> Option<u8> {
    match b {
        b'0'..=b'9' => Some(b - b'0'),
        b'a'..=b'f' => Some(b - b'a' + 10),
        b'A'..=b'F' => Some(b - b'A' + 10),
        _ => None,
    }
}

fn main() {
    let host = arg("--host", "127.0.0.1");
    let port: u16 = arg("--port", "8080").parse().unwrap_or(8080);
    let workers: usize = arg("--workers", "1").parse().unwrap_or(1).max(1);
    if workers == 1 {
        tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()
            .unwrap()
            .block_on(serve(host, port, workers));
    } else {
        tokio::runtime::Builder::new_multi_thread()
            .worker_threads(workers)
            .enable_all()
            .build()
            .unwrap()
            .block_on(serve(host, port, workers));
    }
}

async fn serve(host: String, port: u16, workers: usize) {
    let root = PathBuf::from(arg("--root", "public"));
    let root_static = root.clone();
    let root_static2 = root.clone();

    let app = Router::new()
        .route(
            "/healthz",
            get(|| async { text(StatusCode::OK, "ok\n", false) })
                .head(|| async { text(StatusCode::OK, "ok\n", true) }),
        )
        .route(
            "/plaintext",
            get(|| async { text(StatusCode::OK, PLAINTEXT, false) })
                .head(|| async { text(StatusCode::OK, PLAINTEXT, true) }),
        )
        .route(
            "/json",
            get(|| async {
                let body = serde_json::to_vec(&JsonMsg { message: PLAINTEXT }).unwrap();
                bytes(StatusCode::OK, "application/json", body, false)
            })
            .head(|| async {
                let body = serde_json::to_vec(&JsonMsg { message: PLAINTEXT }).unwrap();
                bytes(StatusCode::OK, "application/json", body, true)
            }),
        )
        .route(
            "/cpu",
            get(|Query(q): Query<HashMap<String, String>>| async move {
                let mut iters = CPU_ITERS;
                if let Some(n) = q.get("n") {
                    if let Ok(v) = n.parse::<u64>() {
                        iters = v;
                    }
                }
                if iters > 1_000_000 {
                    iters = 1_000_000;
                }
                let body = format!("{}\n", cpu_mix(iters));
                bytes(
                    StatusCode::OK,
                    "text/plain; charset=utf-8",
                    body.into_bytes(),
                    false,
                )
            })
            .head(|Query(q): Query<HashMap<String, String>>| async move {
                let mut iters = CPU_ITERS;
                if let Some(n) = q.get("n") {
                    if let Ok(v) = n.parse::<u64>() {
                        iters = v;
                    }
                }
                if iters > 1_000_000 {
                    iters = 1_000_000;
                }
                let body = format!("{}\n", cpu_mix(iters));
                bytes(
                    StatusCode::OK,
                    "text/plain; charset=utf-8",
                    body.into_bytes(),
                    true,
                )
            }),
        )
        .route(
            "/echo",
            post(|body: Bytes| async move {
                bytes(
                    StatusCode::OK,
                    "application/octet-stream",
                    body.to_vec(),
                    false,
                )
            }),
        )
        .route(
            "/static/{*path}",
            get({
                let root = root_static.clone();
                move |uri: Uri, method: Method| {
                    let root = root.clone();
                    async move { serve_static(&root, uri, method == Method::HEAD) }
                }
            })
            .head({
                let root = root_static2.clone();
                move |uri: Uri| {
                    let root = root.clone();
                    async move { serve_static(&root, uri, true) }
                }
            }),
        )
        .fallback(|| async { text(StatusCode::NOT_FOUND, "not found\n", false) })
        .layer(DefaultBodyLimit::max(MAX_BODY));

    let addr: SocketAddr = format!("{host}:{port}").parse().unwrap();
    eprintln!("peer-rust listening on {addr} workers={workers}");
    let listener = tokio::net::TcpListener::bind(addr).await.unwrap();
    axum::serve(listener, app).await.unwrap();
}

fn serve_static(root: &Path, uri: Uri, head: bool) -> Response {
    let path = uri.path();
    match safe_join(root, path) {
        Some(full) => match std::fs::read(&full) {
            Ok(data) => {
                let ctype = if full.extension().and_then(|s| s.to_str()) == Some("txt") {
                    "text/plain; charset=utf-8"
                } else {
                    "application/octet-stream"
                };
                bytes(StatusCode::OK, ctype, data, head)
            }
            Err(_) => text(StatusCode::NOT_FOUND, "not found\n", head),
        },
        None => text(StatusCode::NOT_FOUND, "not found\n", head),
    }
}
