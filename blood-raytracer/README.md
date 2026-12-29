# blood-raytracer

An experimental CPU path tracer written in [Blood](https://blood-lang.org) 0.0.26 (`anomalyco/blood`). It exists to see what heavy floating-point work looks like in a young systems language: rays, a BVH, materials, and a thread pool, measured against the same algorithm in C++, Rust, and Go.

This is not a production renderer. It has no GPU path, no MIS besides next-event estimation on Lambert quads, and no textures. The programs in `peers/` are the comparison set, not better products. Python is a bit-exact reference on tiny images only.

The tracer, BVH, materials, and scene loader are implemented in this repository. Rendering uses Blood's `std.tasks.PoolTasks` (0.0.26). It does not wrap `pkg/gpu`, `pkg/shader`, or `pkg/materials`.

Part of [blood-experiments](../README.md). Full tables: [COMPARISON.md](COMPARISON.md).

## Quick start

This project is pinned to **Blood 0.0.26**. From a newer Blood already on `PATH`, download the pin with `blood toolchain install 0.0.26`. The installer also accepts `--version 0.0.26`.

```sh
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.26
export PATH="$HOME/.blood/bin:$PATH"
blood --version    # expect 0.0.26
```

Build from this directory. A newer `blood` on PATH will refuse the 0.0.26 pin unless you set `BLOOD_TOOLCHAIN=0.0.26`. `blood build` without `--dev` is a release build; `--release` is spelled out to match the published binary.

```sh
BLOOD_TOOLCHAIN=0.0.26 blood build --release -o blood-raytracer
./blood-raytracer --scene scenes/three-spheres.brt --out /tmp/out.ppm --width 320 --height 180 --spp 16 --threads 4
```

Useful flags: `--scene`, `--out`, `--width`, `--height`, `--spp`, `--threads`, `--seed`, `--max-depth`, `--exposure`, `--dry`. `--help` prints the list. Stats go to stderr as `brt render_ns=… rays=…`.

Peers (same flags, same `.brt` files):

```sh
bash scripts/build.sh
python3 scripts/check_match.py --quick
BLOOD_TOOLCHAIN=0.0.26 blood test
```

## Supported features

- Unidirectional path tracing, `f64`
- Lambert, checker, metal (fuzz), glass (Schlick + Snell), emissive quads
- Next-event estimation on Lambert/checker toward quad lights
- Camera jitter (antialiasing) and thin-lens depth of field
- Midpoint-split BVH with padded AABBs so axis-aligned walls are hittable
- ACES fitted tone map and gamma 2.2
- Multithreaded tiles via `std.tasks.PoolTasks`; per-pixel RNG seeds, so 1 thread and 4 threads match
- Shared `.brt` scene files loaded by Blood, C++, Rust, Go, and Python

Not supported: textures, environment maps as NEE lights, spectral rendering, GPU, SIMD, or a material editor.

## Architecture

```
.brt scene
  -> tokenize / parse
  -> midpoint-split BVH
  -> per-pixel, per-sample camera ray (jitter + optional lens)
  -> path: BVH hit, NEE on diffuse, scatter (cosine / reflect / refract)
  -> ACES + gamma -> PPM
```

Sources sit at the package root: `vec`, `rng`, `geom`, `scene`, `trace`, `main`. The inner loop is scalar `f64`. Threads split rows; they do not share a RNG.

Four scenes, simple to showcase: `three-spheres.brt`, `cornell.brt`, `scatter.brt`, `studio.brt`.

## Results

Measured on a 4-core Intel Xeon guest. Speedup is `peer_median / blood_median` render time (I/O excluded). **A value above 1 means Blood finished sooner.** Raw rows: `bench/results.json`. Full tables: [COMPARISON.md](COMPARISON.md).

Four-scene geometric mean, 1 thread: **0.967× vs C++**, **0.992× vs Rust**, **3.24× vs Go**. Blood is a few percent around C++ and Rust on this kernel. Go is slower on the same work. Python was not used for these jobs.

| Scene | Blood | C++ | Rust | Go | vs C++ | vs Rust | vs Go |
|---|---:|---:|---:|---:|---:|---:|---:|
| three-spheres 640×360 spp=32 | 2.404 s | 2.164 s | 2.280 s | 6.483 s | 0.90× | 0.95× | 2.70× |
| cornell 400×400 spp=32 | 8.986 s | 9.097 s | 9.277 s | 31.299 s | 1.01× | 1.03× | 3.48× |
| scatter 640×360 spp=16 | 2.996 s | 2.726 s | 2.830 s | 9.188 s | 0.91× | 0.94× | 3.07× |
| studio 640×360 spp=16 | 15.690 s | 16.535 s | 16.425 s | 59.686 s | 1.05× | 1.05× | 3.80× |

Studio, 4 threads: Blood 2.261 s (3.89× vs 1 thread, 97% efficiency). C++ 2.385 s, Rust 2.358 s, Go 8.644 s. Scaling is similar in every language because the work is independent pixels.

Correctness: 13/13 Blood unit tests. Tiny images were bit-exact across Blood, C++, Rust, Go, and Python (max abs error 0, PSNR infinite). Ray counts and BVH node counts agreed. Blood 1-thread and 4-thread pixels matched.

![Summary card](bench/charts/summary-card.png)

![Studio](renders/studio.jpg)

![Three spheres](renders/three-spheres.jpg)

![Cornell-like box](renders/cornell.jpg)

![Scatter](renders/scatter.jpg)

![Scene speedup](bench/charts/speedup_scenes.png)

![Four-scene times](bench/charts/times_scenes.png)

![Parallel efficiency](bench/charts/threads_efficiency.png)

The committed JPEGs are higher spp than the timed jobs (studio 960×540 spp=256). They are for looking at, not for the clock.

## Limitations

- Not a production renderer and not a port of a book renderer.
- Indoor frames at the timed spp still show Monte Carlo noise. The showcase JPEGs use more samples.
- Sky is not an NEE light; outdoor Lambert relies on bounce and the sun quad.
- BVH is a midpoint split, not SAH. Scatter (~80 spheres) feels that.
- `blood lint` reports `large_copy_struct` on `Prim` / `Hit` / `Camera` / `BvhNode` and a `silent_catch` on BVH stack pop.

## Reproducing the benchmarks

Published numbers are in `bench/results.json`. Charts rebuild from that file:

```sh
python3 bench/plot.py
python3 ../scripts/raytracer_overview_chart.py
```

A full rerun needs Blood 0.0.26, g++ with libstdc++, Rustc/Cargo, Go, and Python 3 with matplotlib and Pillow. GNU `time` is not required; the runner uses `os.wait4`.

```sh
bash scripts/build.sh
BLOOD_TOOLCHAIN=0.0.26 blood test
python3 scripts/check_match.py
python3 bench/run.py
python3 bench/plot.py
```

Absolute times will move on another machine. The method is the part to keep fixed: same scene files, same RNG, same BVH, `f64`, render time excluding I/O, median of repeated runs after one warmup.

See [COMPARISON.md](COMPARISON.md) for the full tables, charts, and methodology.
