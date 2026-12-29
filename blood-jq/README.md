# blood-jq

A from-scratch rewrite of the **core** of [`jq`](https://jqlang.github.io/jq/) in [Blood](https://blood-lang.org) (`anomalyco/blood`).

blood-jq parses JSON, evaluates a useful subset of the jq filter language, and prints results through a jq-like CLI. It exists to see how far a young systems language can go on a familiar, correctness-sensitive tool: an RFC 8259 parser and serializer, a jq lexer/parser/evaluator, and an honest benchmark against jq 1.7.

This is an experiment. It is not a jq replacement, and it does not claim parity with jq 1.7. Regex, modules, format strings, update assignment, `--stream`, and several builtins are unimplemented. Use jq for production work.

Part of [blood-experiments](../README.md). Full tables: [COMPARISON.md](COMPARISON.md).

## Quick start

This project is pinned to **Blood 0.0.25**. The measured results in [`COMPARISON.md`](COMPARISON.md) were taken with `blood 0.0.25 (store vintage #e480e909)`.

Install Blood 0.0.25, then put it on `PATH`. From a newer Blood already on `PATH`, download the pin with `blood toolchain install 0.0.25`. The installer also accepts `--version 0.0.25`.

```sh
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.25
export PATH="$HOME/.blood/bin:$PATH"
blood --version    # expect 0.0.25
```

Build, try a few filters, and run the unit tests from this directory. A newer `blood` on PATH will refuse the 0.0.25 pin unless you set `BLOOD_TOOLCHAIN=0.0.25`.

```sh
BLOOD_TOOLCHAIN=0.0.25 blood build --release -o blood-jq
BLOOD_TOOLCHAIN=0.0.25 blood test

echo '{"name":"dq","ok":true}' | ./blood-jq '.name'
echo '{"a":1,"b":2}' | ./blood-jq -c 'keys'
./blood-jq -n '1 + 2'
printf '%s\n' '{"id":1,"ok":true}' '{"id":2,"ok":false}' | ./blood-jq -c 'select(.ok) | .id'
```

The release binary links libc and the Blood runtime only. There is no FFI to libjq, yyjson, simdjson, or any other JSON library.

## CLI

```
blood-jq [options] <filter> [file...]
```

| Flag | Meaning |
| --- | --- |
| `-c` | Compact output |
| `-r` | Raw string output |
| `-R` | Raw string input (one JSON string per line) |
| `-s` | Slurp inputs into an array |
| `-S` | Sort object keys |
| `-n` | Use `null` as the single input |
| `-e` | Exit status from the last output (`1` if `false`/`null`, `4` if none) |
| `-f file` | Read the filter from a file |
| `--indent n` | Pretty-print indent (`0`–`7`, default `2`) |
| `--tab` | Indent with tabs |
| `--version` | Print `blood-jq-0.1.0` |

Inputs may be stdin or one or more files. Multiple JSON values in one stream (NDJSON or whitespace-separated) are accepted.

## Supported features

- Paths: `.`, `.foo`, `."foo"`, `.[0]`, `.[-1]`, `.[a:b]`, `.[]`, `?`, `..`
- Pipes, comma, parentheses, literals, `[...]`, `{a: .b, c, (.k): .v}`
- `+ - * / %`, comparisons, `and` / `or` / `not`, `//`
- `if` / `elif` / `else`, `try` / `catch`
- `expr as $x | ...`, `reduce`, `def name: ...;` and `def name(a; b): ...;`
- Builtins: `length`, `keys`, `keys_unsorted`, `values`, `has`, `in`, `contains`, `type`, `empty`, `not`, `select`, `map`, `map_values`, `sort`, `sort_by`, `group_by`, `unique`, `unique_by`, `reverse`, `flatten`, `add`, `min`, `max`, `min_by`, `max_by`, `first`, `last`, `nth`, `range`, `to_entries`, `from_entries`, `with_entries`, `del`, `tostring`, `tonumber`, `ascii_downcase`, `ascii_upcase`, `split`, `join`, `startswith`, `endswith`, `ltrimstr`, `rtrimstr`, `indices`, `any`, `all`

`with_entries` is implemented. Filters that use `|=` / `+=` inside it will not parse.

## Architecture

The implementation is pure Blood. Each file owns one layer:

| File | Role |
| --- | --- |
| `value.blood` | JSON/jq value tree: null, bool, number, string, array, object. Numbers keep an optional literal so identity reprint can match jq 1.7. |
| `json.blood` | RFC 8259 parser, including NDJSON / whitespace-separated streams. Nesting is rejected at the parser limit of 1,024. |
| `print.blood` | Pretty, compact, raw, and sorted-key serialization. |
| `lex.blood` | jq filter lexer. `.ident` and `."ident"` are distinct from a spaced `. ident`. |
| `parse.blood` | Recursive-descent parser for the implemented filter language. |
| `eval.blood` | Evaluator: paths, pipes, comma, `as`, `reduce`, and `def` with call-by-name arguments. |
| `builtins.blood` | The builtins listed above. |
| `main.blood` | CLI parsing, stdin/files, and exit codes. |
| `unit_tests.blood` | 22 Blood unit tests. |

On a query, blood-jq reads the whole input, builds an owned value tree, evaluates the filter, and prints every result. jq 1.7, by contrast, uses a compact C representation and can stream NDJSON. That difference dominates the large-input numbers below.

## Results

Speedup is `jq median wall time / blood-jq median wall time`. Greater than 1.0 means blood-jq is faster. Full tables, machine specs, and every chart are in [`COMPARISON.md`](COMPARISON.md).

![blood-jq vs jq 1.7 hero chart](bench/charts/hero_1600x900.png)

| Result | Number |
| --- | --- |
| Startup (`-n null`) | blood-jq **3.68×** faster (0.466 ms vs 1.715 ms) |
| Light queries (~6.5 KB JSON) | geometric mean **1.71×**; blood-jq faster on all 12 |
| Medium queries (~3.4 MB JSON) | geometric mean **0.21×**; jq faster on all 12 |
| Heavy queries | geometric mean **0.23×**; jq faster on all 12 |
| Batch, 1,000 small files, sequential | blood-jq **1,664 files/s** vs jq 547 files/s |
| Heavy peak RSS, median ratio | blood-jq uses **6.6×** jq's peak RSS |
| Differential correctness vs jq 1.7 | **200 / 200** bit-exact |

The heavy tier is mostly 65.6 MiB JSON and 76.6 MiB NDJSON. Two heavy inputs are much smaller: `deep_nested` is 1,232 bytes (about 1.2 KB) and `wide_object` is 2,937,781 bytes (about 2.9 MB). jq is still faster on those two.

blood-jq wins when process start dominates: `-n null`, ~10 KB documents, and one-process-per-file batches of tiny JSON. jq wins once the working set leaves that startup regime. blood-jq materializes a fully owned Blood tree, clones to satisfy ownership, and buffers entire files and NDJSON streams. On the 65.6 MiB identity run that is 8.083 s and 4,700 MiB (about 4.6 GiB) peak RSS, versus jq's 2.388 s and 733 MiB. NDJSON is the starkest memory gap: jq streams at 7.9 MiB RSS; blood-jq holds the parsed stream at 4,166 MiB (about 4.1 GiB).

![Startup overhead](bench/charts/startup.png)

![Light tier speedup](bench/charts/speedup_light.png)

![Scaling sweep](bench/charts/scaling.png)

![Heavy tier peak RSS](bench/charts/memory_heavy.png)

The scaling sweep crosses over between 10 KB and 100 KB: blood-jq is faster at 1 KB and 10 KB, and jq is faster from 100 KB upward.

## Limitations

Unimplemented relative to jq 1.7, among other gaps:

- Oniguruma regex: `test`, `match`, `capture`, `scan`, `sub`, `gsub`, `splits`
- `--stream` SAX mode
- Format strings: `@csv`, `@tsv`, `@html`, `@uri`, `@base64`, `@json`, `@sh`, `@text`
- Modules: `import`, `include`, `modulemeta`
- Update assignment: `=`, `|=`, `+=`, `-=`, `*=`, `/=`, `%=`, `//=`
- `foreach`, `label` / `break`, `while` / `until` / `recurse` / `repeat` / `limit`
- `paths`, `path`, `getpath`, `setpath`, `leaf_paths`, `walk`
- Math library, datetime, `env` / `$ENV`
- `--arg`, `--argjson`, `--slurpfile`, `--rawfile`, `--args`, `--jsonargs`
- Colored output, `--unbuffered`, `--seq`, `--binary`

Also:

- NDJSON is parsed as a fully buffered stream.
- Number reprint matches jq 1.7 on the tested literals and computed values. This is not a complete jq number implementation.
- Peak RSS on large documents is several times jq because values are owned Blood trees with pervasive cloning.
- Blood itself is early pre-alpha. This rewrite is a language experiment.

## Reproducing the benchmarks

The campaign needs `jq` 1.7, `hyperfine`, GNU `time`, Python 3, matplotlib, and numpy. Datasets are generated, not committed.

```sh
export PATH="$HOME/.blood/bin:$PATH"
BLOOD_TOOLCHAIN=0.0.25 blood build --release -o blood-jq
BLOOD_TOOLCHAIN=0.0.25 blood test
python3 bench/gen_data.py
python3 bench/diff_correctness.py
python3 bench/run_bench.py
python3 bench/plot_charts.py
```

`bench/gen_data.py` writes deterministic inputs under `bench/data/` (seed `20261228`). Those files, the `blood-jq` binary, and `bench/hyperfine/` JSON are gitignored. The committed raw results are:

- [`bench/results.json`](bench/results.json)
- [`bench/timing.csv`](bench/timing.csv)
- [`bench/batch.csv`](bench/batch.csv)
- [`bench/correctness.csv`](bench/correctness.csv)
- [`bench/correctness_summary.json`](bench/correctness_summary.json)
- [`bench/charts/`](bench/charts/)

Re-running the campaign on another machine will change the timings. The published numbers are the ones in `bench/results.json`.
