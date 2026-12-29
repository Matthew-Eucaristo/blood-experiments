# blood-raytracer vs C++, Rust, and Go

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This note compares the Blood path tracer with idiomatic ports of the **same algorithm**. Every timing, size, and correctness number below is taken from `bench/results.json`. Charts live in `bench/charts/`. The committed JPEGs under `renders/` are higher-sample stills with a display-only denoise; they are not the timed jobs.

## Summary

On this 4-core Xeon guest, Blood's scalar `f64` path tracer sits next to C++ and Rust. The four-scene geometric mean of `peer / Blood` render time is **0.970 vs C++**, **1.020 vs Rust**, and **1.819 vs Go**. Above 1 means Blood finished sooner.

Win / tie / loss uses speedup ≥ 1.05 / (0.95, 1.05) / ≤ 0.95. C++: win on studio (1.064×), tie on cornell (1.007×), loss on three-spheres (0.903×) and scatter (0.914×). Rust: wins on cornell (1.065×) and studio (1.078×), ties on three-spheres (0.989×) and scatter (0.954×). Go: win on every scene (1.556×–2.258×).

Python is a correctness reference on a 64×36 image only; it is 140× slower than Blood there and was not used for the scene campaign.

This is not evidence that Blood is as fast as C++ in general. The kernel is one path tracer, no SIMD, no textures, no SAH. The gap to g++ `-O3` and `cargo build --release` on this kernel is a few percent.

![hero](bench/charts/summary-card.png)

![speedup](bench/charts/speedup_scenes.png)

## How to read the numbers

| Term | Meaning |
|---|---|
| median s | Median `render_ns / 1e9` from the program. Scene load and PPM write sit outside that timer. `--dry` so the process does not write an image |
| speedup | `peer_median / blood_median`. Above 1 means Blood finished sooner |
| win / tie / loss | speedup ≥ 1.05 / 0.95 < speedup < 1.05 / ≤ 0.95 |
| geometric mean | Geometric mean of the four 1-thread scene speedups |
| RSS | Child `/proc/self/status` `VmHWM` printed as `rss_kib=` after render. Not `wait4` `ru_maxrss` |
| CPU s | User + system from `wait4` |
| rays/s | `rays / render_s` from the program's counters |
| efficiency | `(T1 / TN) / N` on the studio thread sweep |

Linux `ru_maxrss` is not reset by `exec` after `fork` from Python, so every language inherited the parent's ~11 MiB high-water mark in an earlier campaign. The programs now report their own `VmHWM`.

## Machine

| Item | Value |
|---|---|
| OS | Linux 6.12.120+ x86_64 |
| CPU | Intel(R) Xeon(R) Processor |
| Cores | 4 |
| RAM | MemTotal: 16387336 kB |
| Blood | blood 0.0.26 (#9278c48e, store vintage #33f2e756) |
| C++ | g++ 13.3.0, `-O3 -DNDEBUG -std=c++17 -pthread` |
| Rust | rustc 1.101.0, `CARGO_INCREMENTAL=0 cargo build --release` (LTO off, default codegen units) |
| Go | go 1.27.5 |
| Python | 3.12.3 |
| Campaign wall | 1089.6 s (18.2 min), including compile |

clang++ 18.1 is on the image but cannot link `libstdc++` here, so C++ timings use g++ 13.3. rustc 1.101.0 and Go 1.27.5 are the current stable toolchains used for this run. The hostname is omitted.

## Methodology

- Primary timer: `std.perf.now_ns` (and the same clock in each peer) around `render()` only.
- Wall and CPU: `os.wait4` on the child process. RSS: child `VmHWM`.
- One warmup, then 3 repeats. Tables use the median. Mean, stdev, min, max, IQR are in `bench/results.json`.
- Languages timed for scenes: Blood, C++, Rust, Go. Python only on 64×36 spp=2.
- Shared `.brt` files, identical RNG (SplitMix64 scene seed, xorshift64* stream, per-pixel seeds), identical midpoint-split BVH, AABB pad `1e-4`, `f64`, scene `max_depth`, NEE on Lambert/checker toward quad lights, ACES + gamma 2.2.
- No hand SIMD, no LTO-only-on-one-side, no different bounce caps.
- Threads 1, 2, 4. Pixel seeds do not depend on the thread count.
- Reproduce with `python3 bench/run.py` after `bash scripts/build.sh`.

What would make this unfair: vectorizing C++ only, giving Go a different BVH, or timing wall clock that includes writing a large PPM. Those were avoided.

## Geometric means

1-thread scene jobs only (four rows).

| Peer | geomean peer/Blood | per-scene range |
|---|---:|---:|
| C++ | 0.970 | 0.903–1.064 |
| Rust | 1.020 | 0.954–1.078 |
| Go | 1.819 | 1.556–2.258 |

## Scenes, 1 thread

Median render seconds. Speedup > 1 means Blood finished sooner.

| Scene | Blood s | C++ s | Rust s | Go s | vs C++ | vs Rust | vs Go | Blood M rays/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| three-spheres 640×360 spp=32 | 2.3942 | 2.1615 | 2.3676 | 3.7254 | 0.903 | 0.989 | 1.556 | 9.36 |
| cornell 400×400 spp=32 | 8.8727 | 8.9384 | 9.4530 | 15.8988 | 1.007 | 1.065 | 1.792 | 6.34 |
| scatter 640×360 spp=16 | 2.9812 | 2.7249 | 2.8453 | 5.1805 | 0.914 | 0.954 | 1.738 | 3.79 |
| studio 640×360 spp=16 | 15.3909 | 16.3730 | 16.5873 | 34.7452 | 1.064 | 1.078 | 2.258 | 3.95 |

Studio Blood spread (n=3): median 15.391 s, min 15.384, max 15.408, stdev 0.012. C++ median 16.373 s sits outside that range. Three-spheres Blood (n=3): median 2.394 s, min 2.287, max 2.621, stdev 0.171. C++ median 2.162 s is also outside that range, the other way.

### Win / tie / loss (≥ 1.05 / 0.95 < x < 1.05 / ≤ 0.95)

| Peer | win | tie | loss |
|---|---:|---:|---:|
| C++ | 1 (studio) | 1 (cornell) | 2 (three-spheres, scatter) |
| Rust | 2 (cornell, studio) | 2 (three-spheres, scatter) | 0 |
| Go | 4 | 0 | 0 |

![times](bench/charts/times_scenes.png)

![rays](bench/charts/rays_scenes.png)

![geomean](bench/charts/geomean_scenes.png)

## CPU and RSS

1-thread scene jobs. CPU is user+sys from `wait4`. On one thread it tracks render time, which is what you want for a compute kernel. RSS is child `VmHWM`.

| Scene | Blood CPU s | C++ | Rust | Go | Blood RSS KiB | C++ | Rust | Go |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| three-spheres | 2.394 | 2.164 | 2.370 | 3.735 | 2920 | 4716 | 3408 | 3420 |
| cornell | 8.873 | 8.941 | 9.454 | 15.920 | 2716 | 4508 | 3240 | 3196 |
| scatter | 2.984 | 2.728 | 2.847 | 5.194 | 2960 | 4788 | 3504 | 3512 |
| studio | 15.392 | 16.374 | 16.589 | 34.804 | 2928 | 4804 | 3468 | 3384 |

The languages no longer report the same ~11 MiB. Blood stays around 2.7–3.0 MiB; C++ around 4.5–4.8 MiB (libstdc++ / process overhead); Rust and Go around 3.2–3.5 MiB. The 640×360 framebuffer is under 1 MiB. Python on the tiny image was 15272 KiB.

![rss](bench/charts/rss_scenes.png)

![cpu](bench/charts/cpu_scenes.png)

## Resolution sweep

three-spheres, spp=16, 1 thread. Render time scales with pixel count. Blood ray rate stays near 9.3–9.7 M rays/s from 160×90 to 960×540.

| Size | Blood s | C++ s | Rust s | Go s | vs C++ | Blood M rays/s |
|---|---:|---:|---:|---:|---:|---:|
| 160×90 | 0.0750 | 0.0706 | 0.0770 | 0.1204 | 0.942 | 9.34 |
| 320×180 | 0.2937 | 0.2753 | 0.3188 | 0.4740 | 0.937 | 9.54 |
| 640×360 | 1.1568 | 1.0944 | 1.1912 | 1.8949 | 0.946 | 9.68 |
| 960×540 | 2.6070 | 2.5150 | 2.6974 | 4.2557 | 0.965 | 9.67 |

![resolution](bench/charts/resolution_sweep.png)

![resolution rays](bench/charts/resolution_rays.png)

## SPP sweep

three-spheres 320×180, 1 thread. Time scales with samples. The spp=4 cell is short enough that process noise is more visible; spp=64 and 128 are the cleaner throughput comparison.

| spp | Blood s | C++ s | Rust s | Go s | vs C++ |
|---|---:|---:|---:|---:|---:|
| 4 | 0.0833 | 0.0775 | 0.0816 | 0.1340 | 0.930 |
| 16 | 0.2996 | 0.2805 | 0.3116 | 0.4758 | 0.936 |
| 64 | 1.1350 | 1.0706 | 1.1696 | 1.8469 | 0.943 |
| 128 | 2.3120 | 2.1821 | 2.3314 | 3.6830 | 0.944 |

![spp](bench/charts/spp_sweep.png)

## Threads

studio 480×270 spp=16.

| Threads | Blood s | C++ s | Rust s | Go s | Blood speedup vs 1 | Blood efficiency |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 8.753 | 9.293 | 9.363 | 19.476 | 1.00× | 100% |
| 2 | 4.382 | 4.653 | 4.719 | 9.899 | 2.00× | 99.9% |
| 4 | 2.212 | 2.361 | 2.425 | 4.994 | 3.96× | 98.9% |

4-thread efficiency: C++ 98.4%, Rust 96.5%, Go 97.5%. Independent pixels scale on this 4-core guest in every language.

![threads time](bench/charts/threads_time.png)

![threads speedup](bench/charts/threads_speedup.png)

![threads efficiency](bench/charts/threads_efficiency.png)

## Python (tiny only)

three-spheres 64×36 spp=2, 1 thread. This cell is 1.8–3.0 ms in the compiled languages, so the Blood/C++/Rust ranking here is noise. Python is not.

| Lang | median s | vs Blood | RSS KiB |
|---|---:|---:|---:|
| Blood | 0.00185 | 1.00 | 2248 |
| C++ | 0.00175 | 0.95 | 4048 |
| Rust | 0.00187 | 1.01 | 2816 |
| Go | 0.00302 | 1.63 | 2620 |
| Python | 0.25865 | 139.8 | 15272 |

Python is in the repo to check the algorithm, not to race it.

![python](bench/charts/python_small.png)

## Compile time and binary size

Clean package rebuilds, warm toolchains: `rm -rf .blood` then `blood build --release`; `make clean && make`; `CARGO_INCREMENTAL=0 cargo clean && cargo build --release` (crates already downloaded); `GOCACHE` pointed at an empty directory then `go build`. These are not from-zero compiler bootstraps. Blood's 34 ms is the package with `~/.cache/blood` still populated (std is not recompiled). Go with a fresh `GOCACHE` is 4.03 s; a warm Go cache was 99 ms in an earlier run and is not used here. g++ `-O3` on one ~750-line file is 1.98 s.

| Lang | rebuild s | unstripped bytes | notes |
|---|---:|---:|---|
| Blood | 0.034 | 661920 | package only; toolchain cache kept |
| C++ | 1.977 | 106880 | smallest binary |
| Rust | 0.595 | 591656 | this crate after `cargo clean`, incremental off |
| Go | 4.028 | 3035935 | empty GOCACHE; GOROOT stdlib still precompiled |
| Python | — | 21156 | source, interpreted |

![compile](bench/charts/compile_time.png)

![size](bench/charts/binary_size.png)

## Correctness

| Check | Result |
|---|---|
| Blood unit tests (`vec`, `geom`, `bvh`) | 13 / 13 |
| tiny three-spheres 64×36 spp=2 | Blood = C++ = Rust = Go = Python, max err 0, rays 14068 |
| tiny cornell 48×48 spp=2 | Blood = C++ = Rust = Go, rays 50414 |
| tiny studio 48×27 spp=1 | Blood = C++ = Rust = Go, rays 21088 |
| tiny scatter 48×27 spp=1 | Blood = C++ = Rust = Go, rays 3875 |
| Blood 1 thread vs 4 threads, 48×27 spp=2 | max err 0, rays 7851 |

PSNR is infinite on those dumps. BVH node counts matched. That is the claim: the ports implement the same path, not that the pictures look similar.

`python3 scripts/check_match.py` reruns these cases.

## Causes

Only costs that were measured on this machine.

**Blood ≈ C++ ≈ Rust.** The inner loop is scalar `f64` hits, a small BVH, and a short material switch. Blood 0.0.26 compiles that to a native binary. g++ `-O3` still wins the simpler outdoor jobs by about 9–10%. Blood is ahead on the NEE-heavy indoor jobs by 0.7% (cornell, a tie) to 6.4% (studio, a win). Those indoor edges are small. They are in the data.

Blood's BVH walk previously allocated a `Vec` stack on every ray. Replacing that with a `[u64; 64]` like the other ports is the Blood-side sanity fix in this revision. C++ already passed `Prim` by `const` reference. An experimental C++ AABB helper that took `tmin`/`tmax` by reference slowed studio from ~16 s back to ~22 s on a 640×360 spp=16 probe; that helper was reverted before the published campaign. Rust's AABB test no longer builds a 3-element array per axis.

**Go is slower, not 3–4×.** Same BVH, same RNG, bit-exact pixels. On 320×180 three-spheres spp=16, copying `prim` by value in `sphereHit`/`primHit` was 725 ms; taking `*prim` was 522 ms. Passing `*ray`, using `math.Sincos`, and hoisting slice locals then measured 476 ms. The published four-scene geomean is 1.819× vs Blood (range 1.556–2.258).

After those changes, `go tool pprof` on the same 320×180 spp=32 job still spent its time in `primHit` (25% flat / 50% cum), `sphereHit` (16%), `bvhHit` (10%), and `aabbHit` (9%). `go build -gcflags=all=-B` (bounds checks off, diagnostic only, not shipped) was 471 ms vs 491 ms for the default binary on 320×180 spp=16, about 4%. `go build -gcflags=-m=2` showed no heap escape in `sphereHit`, `primHit`, `aabbHit`, `bvhHit`, or `tracePath`; heap is scene load, the framebuffer, and `sync.WaitGroup`. `sphereHit` / `aabbHit` / `bvhHit` do not inline (compiler cost budget). The remaining gap is time in that scalar hit loop, not a per-ray allocator.

**Python is slower because it is Python.** Heap `Vec3` objects on every op. Useful as a fifth bit-exact dump. Not a peer for the campaign.

**NEE, not language, is why indoor frames are usable.** Quad-light next-event estimation is in every port. Remaining grain on the committed JPEGs is sample count plus a display-only bilateral filter.

**BVH is midpoint, not SAH.** Scatter's ray rate (~3.8 M rays/s Blood) is lower than three-spheres (~9.4 M) because there are ~80 spheres and a worse tree.

**Threads scale.** 96.5–98.9% efficiency at 4 cores in every language.

## What this does not show

- SIMD, GPU, or a production BVH
- Blood vs Embree / PBRT / Cycles
- A claim about parsers, HTTP, or codecs (those are other folders)
- That a 34 ms Blood package rebuild makes g++ obsolete

## Renders

Timed jobs used the spp in the tables. The JPEGs used more samples on 4 threads, then a 5×5 bilateral filter in `scripts/denoise_stills.py`. That filter is display-only: it is not in any renderer and is not used in timings.

| Still | Resolution | spp | notes |
|---|---|---:|---|
| `renders/studio-1600x900.jpg` | 1600×900 | 192 | showcase |
| `renders/studio.jpg` | 1280×720 | 192 | |
| `renders/three-spheres.jpg` | 1280×720 | 256 | |
| `renders/cornell.jpg` | 800×800 | 256 | camera pulled back; spheres do not intersect |
| `renders/scatter.jpg` | 1280×720 | 192 | |

![studio 1600×900](renders/studio-1600x900.jpg)

![studio](renders/studio.jpg)

![three-spheres](renders/three-spheres.jpg)

![cornell](renders/cornell.jpg)

![scatter](renders/scatter.jpg)
