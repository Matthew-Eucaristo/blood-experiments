# blood-grep

`blood-grep` is a from-scratch `grep` written in [Blood](https://blood-lang.org) (`anomalyco/blood`). It is a Blood experiment: a small, readable search tool used to see how far a streaming byte-oriented implementation can go without borrowing an existing search engine.

It is not a replacement for GNU grep or ripgrep. Those tools are faster on ordinary scans, support more syntax, and are the right default for daily use. This repository records what the experiment implements, how it was checked, and where it is slower.

Part of [blood-experiments](../README.md). Full tables: [COMPARISON.md](COMPARISON.md).

The implementation streams input in 1 MiB chunks, searches bytes, and uses a literal engine plus a Thompson NFA and Pike VM for a common regex subset. It does not call libpcre, ripgrep internals, or another external search library.

## Quick start

Install the pinned Blood toolchain, 0.0.26. `package.blood` pins that version. From a newer Blood already on `PATH`, run `blood toolchain install 0.0.26` and prefix commands with `BLOOD_TOOLCHAIN=0.0.26`. The installer also accepts `--version 0.0.26`.

```sh
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.26
export PATH="$HOME/.blood/bin:$PATH"
blood --version
```

`blood --version` should report 0.0.26. Then, from this directory:

```sh
BLOOD_TOOLCHAIN=0.0.26 blood build --release -o blood-grep
```

Run a few searches:

```sh
printf 'alpha\nbeta\nAlpha\n' > sample.txt

./blood-grep -n alpha sample.txt
./blood-grep -F -i alpha sample.txt
./blood-grep -c nomatch sample.txt
./blood-grep -E '^[ab]' sample.txt
./blood-grep -r -n 'TODO' .
```

Exit codes match grep: `0` means a match, `1` means no match, and `2` means an error. `blood-grep --help` prints the usage line.

Run the tests:

```sh
BLOOD_TOOLCHAIN=0.0.26 blood test
python3 tests/diff_grep.py
```

`blood test` runs the Blood unit tests. `tests/diff_grep.py` compares `blood-grep` with GNU grep and writes `bench/correctness.csv`.

## Supported features

Usage:

```text
blood-grep [-FEivnclowqrhH] [-e PATTERN] [-m NUM] [-A NUM] [-B NUM] [-C NUM] PATTERN [FILE...]
```

| Area | Support |
|---|---|
| Syntax | BRE by default, ERE with `-E`, fixed strings with `-F` |
| Regex subset | literals, `.`, `[a-z]` / `[^a]`, POSIX classes such as `[[:digit:]]`, `^` `$`, `*` `+` `?` `{n,m}`, alternation, groups, `\w` `\d` `\s` `\b` |
| Flags | `-F -E -G -i -v -n -c -l -o -w -q -r -R -e -m -H -h -A -B -C` |
| Input | files, multiple files, stdin, recursive search |
| Output | grep-style exit codes, filenames, line numbers, counts, context separators |

`-i` is ASCII-only. Recursive search follows `grep -r`: hidden files are searched, and symlinks encountered during the walk are not followed.

## Architecture

1. **Streaming reader.** Input is read in 1 MiB chunks. Lines are found with a SIMD newline scan. The whole file is not buffered.
2. **Literal search.** Case-sensitive literals use `std.bytes.find`. ASCII case-insensitive literals scan for candidate first bytes, then compare.
3. **Regex.** Patterns compile to a Thompson NFA and run on a Pike VM, one line at a time. There is no DFA and no separate regex JIT.
4. **CLI.** Flags are parsed in `cli.blood`. Matching, context, counts, and recursive walking live in `engine.blood`.
5. **Recursive search.** A walk that collects at least 8 files, and is not using `-q`, searches files on a 4-thread pool and prints results in walk order. Quiet mode stays sequential so it can stop at the first match.

The release binary measured for the report is 637,344 bytes and links only to libc.

## Results

The published comparison uses GNU grep 3.11 and official ripgrep 16.0.0. Speedup is `baseline median / blood-grep median`. A value above 1 means blood-grep is faster. Headline geomeans use selective queries only. Dense-output cases and single-file `-l` are reported separately in [COMPARISON.md](COMPARISON.md).

| Tier | vs grep | vs rg | vs rg -j1 |
|---|---:|---:|---:|
| Startup | 1.12x | 1.89x | 1.97x |
| Light, 32 KiB | 1.06x | 1.75x | 1.74x |
| Medium, 25 MiB | 0.36x | 0.20x | 0.20x |
| Heavy, 768 MiB | 0.40x | 0.23x | 0.23x |
| Directory, 3,000 files | 0.56x | 0.51x | 0.72x |
| Linux subset, 486.6 MiB | 0.46x | 0.14x | 0.42x |

blood-grep wins startup and the light file, where process start dominates. It loses the medium, heavy, directory, and Linux-subset selective geomeans. The largest gaps are alternation and context. Peak RSS stays a few MiB because the reader streams. Default ripgrep RSS is much larger on the heavy file because ripgrep maps the input; the memory chart below uses `rg --no-mmap`.

![blood-grep vs GNU grep and ripgrep](bench/charts/hero_1600x900.png)

![Selective geomean speedup by tier](bench/charts/speedup_per_tier.png)

![Heavy per-query speedup](bench/charts/heavy_speedup.png)

![Rare-literal scaling](bench/charts/scaling.png)

![Heavy peak RSS without ripgrep mmap](bench/charts/memory_heavy.png)

Correctness for the published run: 15/15 Blood unit tests, 477/477 differential cases against GNU grep, and 68/68 benchmark workloads matching GNU grep and ripgrep.

## Limitations

- Not a drop-in replacement for GNU grep or ripgrep.
- No PCRE, backreferences, lookaround, or Unicode properties.
- No `-f` pattern files, color, or gitignore / glob filtering.
- No `-L`, `-z`, or mmap input.
- Matching is byte-oriented under `LC_ALL=C`. `-i` does not case-fold non-ASCII letters.
- GNU grep 3.11 treats `\d` and `\s` as literal `d` and `s`. blood-grep treats them as digit and space classes. `\w` and `\b` agree with GNU grep on the machine used for the report.
- Literal scans, context, and especially alternation are slower than GNU grep and ripgrep on medium and large inputs.
- Recursive parallelism uses a 4-thread pool. It does not match ripgrep's directory walker.

## Reproducing the benchmarks

The published numbers are in `bench/results.json` and the CSV files under `bench/`. Charts are rebuilt from those files:

```sh
python3 bench/plot.py
```

A full rerun needs Python 3, a C compiler, hyperfine, GNU grep, and the official ripgrep 16.0.0 binary. Generate the synthetic corpora, point the runner at the official `rg` and a source tree, then run:

```sh
python3 bench/gen_data.py
export BLOOD_GREP_RG=/path/to/rg
export BLOOD_GREP_CORPUS=bench/corpus/linux-src
python3 bench/run_bench.py
python3 bench/plot.py
```

`bench/gen_data.py` writes the light, medium, heavy, scaling, batch, and directory fixtures under `bench/data/`. The Linux subset is not stored in this repository. Assemble it outside the Blood package, because a kernel tree contains symlinks. The published subset used `arch`, `tools`, `Documentation`, `include`, `sound`, `fs`, `net`, `kernel`, `lib`, `mm`, `block`, `crypto`, `security`, `ipc`, `virt`, and `io_uring`.

The runner sets `LC_ALL=C`, passes `grep -a`, and runs ripgrep as `rg --no-config --no-unicode -uuu -N --no-heading --color never`. Timed commands write stdout through `bench/sink`, because GNU grep 3.11 can stop early when stdout is `/dev/null`. Absolute times will differ on another machine. The comparison method is the part to keep fixed.

See [COMPARISON.md](COMPARISON.md) for the full tables, charts, and methodology.
