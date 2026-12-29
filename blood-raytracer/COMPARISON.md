# blood-raytracer vs C++, Rust, and Go

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares the Blood path tracer with idiomatic ports of the **same algorithm**. Every timing, size, and correctness number below is taken from `bench/results.json`. Charts live in `bench/charts/`. The committed JPEGs under `renders/` are higher-sample stills, not the timed jobs.

## Summary

On this 4-core Xeon guest, Blood's scalar `f64` path tracer sits next to C++ and Rust. The four-scene geometric mean of `peer / Blood` render time is **0.967 vs C++**, **0.992 vs Rust**, and **3.24 vs Go**. Above 1 means Blood finished sooner.

C++ wins the outdoor jobs (three-spheres 0.900×, scatter 0.910×). Blood wins the showcase studio job by a small margin (1.054× vs C++, 1.047× vs Rust) and is a tie on Cornell. Go is slower on every scene. Python is a correctness reference on a 64×36 image only; it is 139× slower than Blood there and was not used for the scene campaign.

This is not evidence that Blood is “as fast as C++” in general. The kernel is one path tracer, no SIMD, no textures, no SAH. The interesting result is that the gap to g++ `-O3` and `cargo build --release` is a few percent, while parsers in this repo were not.

![hero](bench/charts/summary-card.png)

![speedup](bench/charts/speedup_scenes.png)

## How to read the numbers

| Term | Meaning |
|---|---|
| median s | Median `render_ns / 1e9` from the program. Scene load and PPM write sit outside that timer. `--dry` so the process does not write an image |
| speedup | `peer_median / blood_median`. Above 1 means Blood finished sooner |
| win / tie / loss | speedup ≥ 1.05 / between 0.95 and 1.05 / ≤ 0.95 |
| geometric mean | Geometric mean of the four 1-thread scene speedups |
| RSS | Peak resident set from `wait4` / `rusage.ru_maxrss`, KiB on Linux |
| CPU s | User + system from that same `wait4` |
| rays/s | `rays / render_s` from the program's counters |
| efficiency | `(T1 / TN) / N` on the studio thread sweep |

GNU `/usr/bin/time` was not available on the measurement VM. The runner used `os.wait4` on the child.

## Machine

| Item | Value |
|---|---|
| OS | Linux 6.12.120+ x86_64 |
| CPU | Intel(R) Xeon(R) Processor |
| Cores | 4 |
| RAM | MemTotal: 16387336 kB |
| Blood | blood 0.0.26 (#9278c48e, store vintage #33f2e756) |
| C++ | g++ 13.3.0, `-O3 -DNDEBUG -std=c++17 -pthread` |
| Rust | rustc 1.83.0, `cargo build --release` (LTO off, default codegen units) |
| Go | go 1.22.2 |
| Python | 3.12.3 |
| Campaign wall | 1601.6 s (26.7 min), including compile |

The hostname is omitted. Kernel, CPU, memory, and tool versions are as recorded.

## Methodology

- Primary timer: `std.perf.now_ns` (and the same clock in each peer) around `render()` only.
- Wall, RSS, CPU: `os.wait4` on the child process.
- One warmup, then 5 repeats on the smaller jobs and 3 on studio / 4-thread cells. Tables use the median. Mean, stdev, min, max, IQR are in `bench/results.json`.
- Languages timed for scenes: Blood, C++, Rust, Go. Python only on 64×36 spp=2.
- Shared `.brt` files, identical RNG (SplitMix64 scene seed, xorshift64* stream, per-pixel seeds), identical midpoint-split BVH, AABB pad `1e-4`, `f64`, scene `max_depth`, NEE on Lambert/checker toward quad lights, ACES + gamma 2.2.
- No hand SIMD, no LTO-only-on-one-side, no different bounce caps.
- Threads 1, 2, 4. Pixel seeds do not depend on the thread count.
- Reproduce with `python3 bench/run.py` after `bash scripts/build.sh`.

What would make this unfair: vectorizing C++ only, giving Go a different BVH, or timing wall clock that includes writing a large PPM. Those were avoided.

## Geometric means

1-thread scene jobs only (four rows).

| Peer | geomean peer/Blood |
|---|---:|
| C++ | 0.967 |
| Rust | 0.992 |
| Go | 3.235 |

## Scenes, 1 thread

Median render seconds. Speedup > 1 means Blood finished sooner.

| Scene | Blood s | C++ s | Rust s | Go s | vs C++ | vs Rust | vs Go | Blood M rays/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| three-spheres 640×360 spp=32 | 2.4043 | 2.1642 | 2.2801 | 6.4825 | 0.900 | 0.948 | 2.696 | 9.32 |
| cornell 400×400 spp=32 | 8.9857 | 9.0972 | 9.2765 | 31.2990 | 1.012 | 1.032 | 3.483 | 6.22 |
| scatter 640×360 spp=16 | 2.9960 | 2.7263 | 2.8298 | 9.1881 | 0.910 | 0.945 | 3.067 | 3.77 |
| studio 640×360 spp=16 | 15.6897 | 16.5352 | 16.4248 | 59.6856 | 1.054 | 1.047 | 3.804 | 3.87 |

Studio Blood spread (n=3): median 15.690 s, min 15.566, max 15.745, stdev 0.092. C++ median 16.535 s sits outside that range. Three-spheres Blood (n=5): median 2.404 s, min 2.360, max 2.420, stdev 0.025. C++ median 2.164 s is also outside that range, the other way.

### Win / tie / loss (1.05 / 0.95)

| Peer | win | tie | loss |
|---|---:|---:|---:|
| C++ | 1 (studio) | 1 (cornell) | 2 (three-spheres, scatter) |
| Rust | 0 | 2 (cornell, studio) | 2 (three-spheres, scatter) |
| Go | 4 | 0 | 0 |

![times](bench/charts/times_scenes.png)

![rays](bench/charts/rays_scenes.png)

![geomean](bench/charts/geomean_scenes.png)

## CPU and RSS

1-thread scene jobs. CPU is user+sys from `wait4`. On one thread it tracks render time, which is what you want for a compute kernel.

| Scene | Blood CPU s | C++ | Rust | Go | Blood RSS KiB | C++ | Rust | Go |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| three-spheres | 2.406 | 2.167 | 2.282 | 6.495 | 11136 | 11136 | 11136 | 11144 |
| cornell | 8.986 | 9.100 | 9.276 | 31.336 | 11148 | 11152 | 11152 | 11160 |
| scatter | 2.998 | 2.729 | 2.832 | 9.204 | 11164 | 11164 | 11172 | 11180 |
| studio | 15.691 | 16.536 | 16.424 | 59.750 | 11184 | 11184 | 11184 | 11196 |

Peak RSS is about 11 MiB for every compiled language. The framebuffer for 640×360 is under 1 MiB. This job does not distinguish allocators. Python on the tiny image was 15300 KiB.

![rss](bench/charts/rss_scenes.png)

![cpu](bench/charts/cpu_scenes.png)

## Resolution sweep

three-spheres, spp=16, 1 thread. Render time scales with pixel count. Ray rate stays near 9.2–9.3 M rays/s for Blood across 160×90 to 960×540.

| Size | Blood s | C++ s | Rust s | Go s | vs C++ | Blood M rays/s |
|---|---:|---:|---:|---:|---:|---:|
| 160×90 | 0.0764 | 0.0697 | 0.0728 | 0.2043 | 0.911 | 9.16 |
| 320×180 | 0.3010 | 0.2748 | 0.2883 | 0.8155 | 0.913 | 9.31 |
| 640×360 | 1.2107 | 1.0907 | 1.1598 | 3.3539 | 0.901 | 9.25 |
| 960×540 | 2.7147 | 2.4545 | 2.5780 | 7.3205 | 0.904 | 9.28 |

![resolution](bench/charts/resolution_sweep.png)

![resolution rays](bench/charts/resolution_rays.png)

## SPP sweep

three-spheres 320×180, 1 thread. Time scales with samples. The spp=4 cell is short enough that process noise is more visible; spp=64 and 128 are the cleaner throughput comparison.

| spp | Blood s | C++ s | Rust s | Go s | vs C++ |
|---|---:|---:|---:|---:|---:|
| 4 | 0.0839 | 0.0743 | 0.0778 | 0.2141 | 0.885 |
| 16 | 0.3029 | 0.2785 | 0.2914 | 0.8148 | 0.920 |
| 64 | 1.2120 | 1.0727 | 1.1255 | 3.2694 | 0.885 |
| 128 | 2.4106 | 2.1571 | 2.3279 | 6.4177 | 0.895 |

![spp](bench/charts/spp_sweep.png)

## Threads

studio 480×270 spp=16.

| Threads | Blood s | C++ s | Rust s | Go s | Blood speedup vs 1 | Blood efficiency |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 8.795 | 9.335 | 9.178 | 33.759 | 1.00× | 100% |
| 2 | 4.479 | 4.693 | 4.763 | 16.936 | 1.96× | 98.2% |
| 4 | 2.261 | 2.385 | 2.358 | 8.644 | 3.89× | 97.3% |

4-thread efficiency: C++ 97.9%, Rust 97.3%, Go 97.6%. The pool is not the story. Independent pixels scale on this 4-core guest in every language.

![threads time](bench/charts/threads_time.png)

![threads speedup](bench/charts/threads_speedup.png)

![threads efficiency](bench/charts/threads_efficiency.png)

## Python (tiny only)

three-spheres 64×36 spp=2, 1 thread. This cell is 1.7–1.9 ms in the compiled languages, so the Blood/C++/Rust ranking here is noise. Python is not.

| Lang | median s | vs Blood | RSS KiB |
|---|---:|---:|---:|
| Blood | 0.00194 | 1.00 | 11360 |
| C++ | 0.00171 | 0.88 | 11368 |
| Rust | 0.00180 | 0.93 | 11368 |
| Go | 0.00471 | 2.43 | 11368 |
| Python | 0.26887 | 138.6 | 15300 |

Python is in the repo to check the algorithm, not to race it.

![python](bench/charts/python_small.png)

## Compile time and binary size

Warm toolchains, clean package rebuild: `rm -rf .blood` then `blood build --release`; `make clean && make`; `cargo clean && cargo build --release` (crates already downloaded); `go build`. These are not from-zero compiler bootstraps. Blood's 25 ms is the package. g++ `-O3` on one 750-line file is 2.0 s. Different compilers, different work. The numbers are still the rebuild cost of this experiment.

| Lang | rebuild s | unstripped bytes | notes |
|---|---:|---:|---|
| Blood | 0.025 | 649632 | incremental 0.023 s |
| C++ | 1.962 | 102376 | smallest binary |
| Rust | 0.570 | 547760 | this crate after `cargo clean` |
| Go | 0.099 | 2231357 | typical unstripped Go |
| Python | — | 20859 | source, interpreted |

![compile](bench/charts/compile_time.png)

![size](bench/charts/binary_size.png)

## Correctness

| Check | Result |
|---|---|
| Blood unit tests (`vec`, `geom`, `bvh`) | 13 / 13 |
| tiny three-spheres 64×36 spp=2 | Blood = C++ = Rust = Go = Python, max err 0, rays 14068 |
| tiny cornell 48×48 spp=2 | Blood = C++ = Rust = Go, rays 49981 |
| tiny studio 48×27 spp=1 | Blood = C++ = Rust = Go, rays 21088 |
| tiny scatter 48×27 spp=1 | Blood = C++ = Rust = Go, rays 3875 |
| Blood 1 thread vs 4 threads, 48×27 spp=2 | max err 0, rays 7851 |

PSNR is infinite on those dumps. BVH node counts matched. That is the claim: the ports implement the same path, not “the pictures look similar.”

`python3 scripts/check_match.py` reruns these cases.

## Causes

**Blood ≈ C++ ≈ Rust.** The inner loop is scalar `f64` hits, a small BVH, and a short material switch. Blood 0.0.26 compiles that to a native binary. g++ `-O3` still wins the simpler outdoor jobs by about 10%. Blood is a few percent ahead on the NEE-heavy indoor jobs. Those indoor edges are small. They are in the data. They are not a reason to rewrite production renderers.

**Go is slower.** Same BVH, same RNG, bit-exact pixels, about 2.7–3.8× the Blood time. The port is ordinary Go: structs, no interfaces in the hit path, `sync.WaitGroup` for threads. Go still pays bounds checks, less inlining of the leaf math, and a runtime that is not aimed at this kernel. RSS does not show a GC blow-up; the gap is time in the ray loop.

**Python is slower because it is Python.** Heap `Vec3` objects on every op. Useful as a fifth bit-exact dump. Not a peer for the campaign.

**NEE, not language, is why indoor frames are usable.** Naive hemisphere sampling on Cornell and studio left the walls noisy. Quad-light next-event estimation is in every port. Remaining grain on the committed JPEGs is sample count.

**BVH is midpoint, not SAH.** Scatter's ray rate (~3.8 M rays/s Blood) is lower than three-spheres (~9.3 M) because there are ~80 spheres and a worse tree, not because Blood forgot how to multiply.

**Threads scale.** 97% efficiency at 4 cores in every language. `PoolTasks` is not the bottleneck on this guest.

## What this does not show

- SIMD, GPU, or a serious production BVH
- Blood vs Embree / PBRT / Cycles
- A claim about parsers, HTTP, or codecs (those are other folders)
- That 25 ms Blood rebuilds make g++ obsolete

## Renders

Timed jobs used the spp in the tables. The JPEGs used more samples on 4 threads: studio 960×540 spp=256, three-spheres 960×540 spp=192, cornell 720×720 spp=192, scatter 960×540 spp=160.

![studio](renders/studio.jpg)

![three-spheres](renders/three-spheres.jpg)

![cornell](renders/cornell.jpg)

![scatter](renders/scatter.jpg)
