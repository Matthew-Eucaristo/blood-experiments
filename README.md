# Blood experiments

From-scratch rewrites of familiar systems tools in [Blood](https://blood-lang.org), measured honestly against the originals.

This repository is a notebook, not a product. Each folder is one experiment: implement a useful slice of a well-known tool in Blood, check it against the original, and publish the numbers. Blood is a young systems language — memory-safe, no garbage collector, typed effects — and the point of these projects is to find out what that feels like on real parsers, codecs, and search.

The originals remain the right tools. [FFmpeg](https://ffmpeg.org), [jq](https://jqlang.github.io/jq/), [GNU grep](https://www.gnu.org/software/grep/), and [ripgrep](https://github.com/BurntSushi/ripgrep) are faster on the workloads that matter, support more of their languages, and are what you should run in production. The programs here are learning experiments. They are not replacements, drop-in clones, or claims that Blood is “done.”

More experiments will land the same way (an HTTP server next). One folder per project, its own Blood package, its own README and comparison.

Language: [blood-lang.org](https://blood-lang.org) · compiler: [anomalyco/blood](https://github.com/anomalyco/blood)

## Projects

| Project | What it is | Compared against | Blood | Docs |
|---|---|---|---|---|
| [blood-ffmpeg](blood-ffmpeg/) | Probe, decode, filter, encode, and mux a small set of audio/image formats (`bffmpeg`, `bffprobe`) | FFmpeg 6.1.1 | 0.0.25 | [README](blood-ffmpeg/README.md) · [COMPARISON](blood-ffmpeg/COMPARISON.md) |
| [blood-jq](blood-jq/) | JSON parser plus a useful subset of the jq filter language | jq 1.7 | 0.0.25 | [README](blood-jq/README.md) · [COMPARISON](blood-jq/COMPARISON.md) |
| [blood-grep](blood-grep/) | Streaming `grep`: literals, a common regex subset, recursive search | GNU grep 3.11 and ripgrep 16.0.0 | 0.0.26 | [README](blood-grep/README.md) · [COMPARISON](blood-grep/COMPARISON.md) |

Each project is a self-contained Blood package. There is no root `package.blood`.

## Results

Speedup is `baseline median wall time / Blood median wall time`. **A value above 1 means the Blood program finished sooner.** Every figure below is taken from the committed `bench/results.json` of that project. Nothing was rerun for this overview. Ratios here use two decimal places; the project COMPARISON files keep the extra digits.

Like-with-like summaries:

- **blood-ffmpeg** — geometric mean of timed codec and filter operations, **probes and `channel_mix_51_stereo` excluded**. Probe of a tiny MP4 is ~75× faster and would inflate the mean. The 5.1 mix copies channels while FFmpeg downmixes, so it is not comparable. The no-probe geomean is the codec/filter number. See [blood-ffmpeg/COMPARISON.md](blood-ffmpeg/COMPARISON.md).
- **blood-jq** — geometric mean of the 12 queries in that tier. See [blood-jq/COMPARISON.md](blood-jq/COMPARISON.md).
- **blood-grep** — **selective** geometric means. Dense-output cases and single-file `-l` early-exit are reported separately in [blood-grep/COMPARISON.md](blood-grep/COMPARISON.md) and are not in these headlines.

Tiers are analogous job sizes (small / medium / large), not identical inputs. Campaigns ran on similar 4-core Xeon hosts with ~16 GiB RAM, but they are separate measurement runs with different hyperfine settings. Treat the table as a map of the experiments, not a single bake-off.

| Workload | blood-ffmpeg vs FFmpeg 6.1.1 | blood-jq vs jq 1.7 | blood-grep vs GNU grep 3.11 | blood-grep vs ripgrep 16.0.0 |
|---|---:|---:|---:|---:|
| Startup | 72.45×† | 3.68× | 1.12× | 1.89× |
| Light | 12.20×‡ | 1.71× | 1.06× | 1.75× |
| Medium | 1.22×‡ | 0.21× | 0.36× | 0.20× |
| Heavy | 0.72×‡ | 0.23× | 0.40× | 0.23× |
| Directory (3,000 files) | — | — | 0.56× | 0.51× |
| Linux subset (486.6 MiB) | — | — | 0.46× | 0.14× |

† `bffmpeg -version` vs `ffmpeg -version` (0.508 ms vs 36.819 ms). This is process start, not a codec geomean, and it is omitted from the chart so the job means stay readable.

‡ Geometric mean **without probe operations and without `channel_mix_51_stereo`** (28 ops per tier). Including probes, still excluding 5.1: light 17.08×, medium 2.03×, heavy 0.98×.

![Headline geometric-mean speedup across Blood experiments](charts/overview.png)

Correctness on the implemented subset, from the same campaigns:

| Project | Checks |
|---|---|
| blood-ffmpeg | 183 / 183 harness checks. 69 records are bit-exact; scale, resample, volume, and 5.1 mix use tolerances. |
| blood-jq | 200 / 200 differential cases bit-exact vs jq 1.7; 22 / 22 Blood unit tests. |
| blood-grep | 15 / 15 Blood unit tests; 477 / 477 vs GNU grep; 68 / 68 timed workloads matched GNU grep and ripgrep. |

The chart is rebuilt from the committed JSON by `python3 scripts/overview_chart.py`. It does not launch hyperfine.

### Footnotes on methodology

1. **Speedup definition is the same everywhere** (`baseline / Blood`, >1 = Blood faster). What goes *into* the mean is not: ffmpeg drops probes and the non-comparable 5.1 mix, grep drops dense and single-file `-l`, jq averages all 12 queries in the tier (two heavy inputs are much smaller than 65 MiB).
2. **Startup is cheap in Blood** because these binaries link libc and a small runtime. FFmpeg loads a large codec set before it prints a version string; that 37 ms gap is most of the light-tier ffmpeg story.
3. **Wall times include process start.** Light tiers are launch-cost measurements. Heavy tiers are the throughput comparison.
4. **Memory models differ.** blood-ffmpeg and blood-jq read the whole input into owned Blood values. blood-grep streams 1 MiB chunks and stays at a few MiB RSS. Peak RSS is in each COMPARISON; it is not collapsed into the speedup chart.
5. **Fair flags for grep.** Timed ripgrep is `rg --no-config --no-unicode -uuu -N --no-heading --color never` under `LC_ALL=C`, so case-folding and the file set match GNU grep. Default rg with Unicode and gitignore is a different program.
6. **`channel_mix_51_stereo`** in blood-ffmpeg copies channels; FFmpeg downmixes. It is excluded from the ffmpeg geomeans and op counts, remains in the per-operation tables as not comparable, and is excluded from win/loss lists.
7. Absolute times will move on another machine. The ratios above are the published campaigns in this repo.

## What I learned so far

1. **Startup is Blood’s most reliable win.** blood-ffmpeg prints `-version` in 0.51 ms versus FFmpeg’s 36.82 ms; blood-jq’s `-n null` is 0.47 ms versus jq’s 1.71 ms; blood-grep’s empty scan is 0.76 ms versus 0.85 ms for GNU grep and 1.43 ms for ripgrep. That is a real advantage on tiny jobs and on one-process-per-file batches. It is not a codec, parser, or search win.
2. **Once the working set leaves that regime, the originals pull away.** Heavy-tier no-probe ffmpeg is 0.72×. jq is 0.21–0.23× from a few megabytes up. grep/rg selective geomeans sit at 0.14–0.46× on medium, heavy, and the Linux subset. The crossovers are visible in each project’s scaling chart: jq between 10 KB and 100 KB, grep against GNU grep between 16 KiB and 256 KiB.
3. **I/O shape dominates memory.** Whole-file pipelines (ffmpeg, jq) grow with the input — 1,213 MiB (about 1.2 GiB) RSS to copy a 30-minute WAV, 4,700 MiB (about 4.6 GiB) to identity-print 65.6 MiB of JSON. Streaming grep stays around 3.3 MiB on a 768 MiB file, next to GNU grep’s 2.0 MiB. Blood can do either; the first version of a toolkit tends to pick the simple one.
4. **Ownership is visible in the numbers.** jq clones to satisfy Blood’s ownership rules and materializes heap strings, vecs, and maps. That is the heavy RSS and a chunk of the evaluator cost. grep never builds a document tree, and the RSS story changes.
5. **Correctness on a bounded subset can be excellent.** Bit-exact WAV/FLAC/PNG/Y4M copies, 200/200 jq cases, 477/477 grep cases. The failures that remain are algorithm gaps (linear resample vs libswresample, Pike VM vs a DFA, no LPC in FLAC), not an inability to write the program.
6. **Parallelism is not free.** On sub-2 ms ffmpeg jobs, `parallel -j4` was slower than sequential blood-ffmpeg. grep’s 4-thread recursive pool helps, and still does not match ripgrep’s walker. Tiny work plus process or pool overhead is easy to misread as a language result.
7. **The interesting remaining work is the unglamorous inner loop:** SIMD, a streaming JSON/NDJSON reader, LPC, a regex prefilter or DFA, layout-aware mixers. Blood already expresses the architecture. The originals spent years on those loops.

## How to build

Install Blood and put it on `PATH`:

```sh
curl -fsSL https://blood-lang.org/install.sh | sh
export PATH="$HOME/.blood/bin:$PATH"
blood --version
```

Each project pins a toolchain in `package.blood` (`0.0.25` for ffmpeg and jq, `0.0.26` for grep). A newer `blood` on PATH will refuse an older pin. Download the pinned compilers from that newer Blood, then select them per command:

```sh
blood toolchain install 0.0.25
blood toolchain install 0.0.26
```

The installer also accepts an exact version: `sh install.sh --version 0.0.25`. `BLOOD_TOOLCHAIN=X.Y.Z` then uses that toolchain from `~/.blood/toolchains/`.

Build from inside the project directory. These are separate packages. `blood build` without `--dev` is a release build; `--release` is spelled out here to match the published binaries.

```sh
# blood-ffmpeg (Blood 0.0.25; `blood build` defaults to release)
cd blood-ffmpeg
mkdir -p bin
BLOOD_TOOLCHAIN=0.0.25 blood build --release bffmpeg.main -o bin/bffmpeg
BLOOD_TOOLCHAIN=0.0.25 blood build --release bffprobe.main -o bin/bffprobe

# blood-jq (Blood 0.0.25)
cd ../blood-jq
BLOOD_TOOLCHAIN=0.0.25 blood build --release -o blood-jq
BLOOD_TOOLCHAIN=0.0.25 blood test

# blood-grep (Blood 0.0.26)
cd ../blood-grep
BLOOD_TOOLCHAIN=0.0.26 blood build --release -o blood-grep
BLOOD_TOOLCHAIN=0.0.26 blood test
```

Smoke commands, fixture generation, and full benchmark campaigns live in each project README. Benchmarks need extra tools (hyperfine, GNU `time`, the original binary) and write large generated corpora that are gitignored.

To regenerate only the overview chart from the committed JSON:

```sh
python3 scripts/overview_chart.py
```

## How the repo is organized

```
blood-experiments/
  README.md                 this page
  LICENSE                   MIT, Copyright 2026 Matthew Eucaristo
  AGENTS.md                 notes for adding the next experiment
  charts/overview.png       cross-project chart, built from committed JSON
  scripts/overview_chart.py
  blood-ffmpeg/             Blood 0.0.25 package
  blood-jq/                 Blood 0.0.25 package
  blood-grep/               Blood 0.0.26 package
```

Every experiment follows the same shape:

- `package.blood` and `*.blood` sources at the package root
- `README.md` — what it is, how to build, headline results
- `COMPARISON.md` — full tables, methodology, charts
- `bench/results.json` plus CSV — published measurements
- `bench/charts/` — per-project figures
- its own `.gitignore` for binaries, `.blood/`, and generated corpora

A new experiment is another `blood-<name>/` folder in this list, a row in the tables above, and (once it has results) another series in `scripts/overview_chart.py`. Do not add a root Blood package; root-level ignore rules must not match a project directory name.

## License

MIT. See [LICENSE](LICENSE). Copyright 2026 Matthew Eucaristo.

The original tools these experiments are measured against have their own licenses. Nothing here redistributes FFmpeg, jq, GNU grep, or ripgrep.
