package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
)

const (
	plaintext = "Hello, World!"
	cpuIters  = 25000
	maxBody   = 1 << 20
)

type jsonMsg struct {
	Message string `json:"message"`
}

func cpuMix(iters uint64) uint32 {
	x := uint32(1)
	for i := uint64(0); i < iters; i++ {
		x ^= x << 13
		x ^= x >> 17
		x ^= x << 5
	}
	return x
}

func writeText(w http.ResponseWriter, status int, body string, head bool) {
	w.Header().Set("Content-Type", "text/plain; charset=utf-8")
	w.Header().Set("Content-Length", strconv.Itoa(len(body)))
	w.WriteHeader(status)
	if !head {
		_, _ = io.WriteString(w, body)
	}
}

func safeJoin(root, urlPath string) (string, bool) {
	if strings.Contains(urlPath, "\\") || strings.Contains(urlPath, "\x00") {
		return "", false
	}
	clean := filepath.Clean("/" + urlPath)
	if strings.Contains(clean, "..") {
		return "", false
	}
	full := filepath.Join(root, clean)
	rel, err := filepath.Rel(root, full)
	if err != nil || strings.HasPrefix(rel, "..") {
		return "", false
	}
	return full, true
}

func main() {
	host := flag.String("host", "127.0.0.1", "bind host")
	port := flag.Int("port", 8080, "bind port")
	workers := flag.Int("workers", 1, "GOMAXPROCS")
	root := flag.String("root", "public", "static root")
	flag.Parse()
	runtime.GOMAXPROCS(*workers)

	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			writeText(w, 405, "method not allowed\n", false)
			return
		}
		writeText(w, 200, "ok\n", r.Method == http.MethodHead)
	})
	mux.HandleFunc("/plaintext", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			writeText(w, 405, "method not allowed\n", false)
			return
		}
		writeText(w, 200, plaintext, r.Method == http.MethodHead)
	})
	mux.HandleFunc("/json", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			writeText(w, 405, "method not allowed\n", false)
			return
		}
		body, _ := json.Marshal(jsonMsg{Message: plaintext})
		w.Header().Set("Content-Type", "application/json")
		w.Header().Set("Content-Length", strconv.Itoa(len(body)))
		w.WriteHeader(200)
		if r.Method != http.MethodHead {
			_, _ = w.Write(body)
		}
	})
	mux.HandleFunc("/echo", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			writeText(w, 405, "method not allowed\n", false)
			return
		}
		r.Body = http.MaxBytesReader(w, r.Body, maxBody)
		body, err := io.ReadAll(r.Body)
		if err != nil {
			writeText(w, 413, "Payload Too Large\n", false)
			return
		}
		w.Header().Set("Content-Type", "application/octet-stream")
		w.Header().Set("Content-Length", strconv.Itoa(len(body)))
		w.WriteHeader(200)
		_, _ = w.Write(body)
	})
	mux.HandleFunc("/cpu", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			writeText(w, 405, "method not allowed\n", false)
			return
		}
		iters := uint64(cpuIters)
		if q := r.URL.Query().Get("n"); q != "" {
			if n, err := strconv.ParseUint(q, 10, 64); err == nil {
				iters = n
			}
		}
		if iters > 1000000 {
			iters = 1000000
		}
		writeText(w, 200, fmt.Sprintf("%d\n", cpuMix(iters)), r.Method == http.MethodHead)
	})
	mux.HandleFunc("/static/", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			writeText(w, 405, "method not allowed\n", false)
			return
		}
		full, ok := safeJoin(*root, r.URL.Path)
		if !ok {
			writeText(w, 404, "not found\n", r.Method == http.MethodHead)
			return
		}
		data, err := os.ReadFile(full)
		if err != nil {
			writeText(w, 404, "not found\n", r.Method == http.MethodHead)
			return
		}
		ctype := "application/octet-stream"
		if strings.HasSuffix(full, ".txt") {
			ctype = "text/plain; charset=utf-8"
		}
		w.Header().Set("Content-Type", ctype)
		w.Header().Set("Content-Length", strconv.Itoa(len(data)))
		w.WriteHeader(200)
		if r.Method != http.MethodHead {
			_, _ = w.Write(data)
		}
	})
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		writeText(w, 404, "not found\n", r.Method == http.MethodHead)
	})

	addr := fmt.Sprintf("%s:%d", *host, *port)
	fmt.Fprintf(os.Stderr, "peer-go listening on %s workers=%d\n", addr, *workers)
	srv := &http.Server{Addr: addr, Handler: mux}
	if err := srv.ListenAndServe(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
