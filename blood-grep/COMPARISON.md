# blood-grep comparison

Part of [blood-experiments](../README.md). Project README: [README.md](README.md).

This report compares `blood-grep` with GNU grep 3.11 and official ripgrep 16.0.0. `blood-grep` is an experiment, not a replacement for either tool. The numbers below are the published results.

## Summary

Speedup is `baseline median / blood-grep median`. A value above 1 means blood-grep is faster. Headline geomeans use selective queries only. Dense-output cases and single-file `-l` early-exit cases are reported separately.

| Tier | vs grep | vs rg | vs rg -j1 |
|---|---:|---:|---:|
| Startup | 1.12x | 1.89x | 1.97x |
| Light, 32 KiB | 1.06x | 1.75x | 1.74x |
| Medium, 25 MiB | 0.36x | 0.20x | 0.20x |
| Heavy, 768 MiB | 0.40x | 0.23x | 0.23x |
| Directory tree, 3,000 files | 0.56x | 0.51x | 0.72x |
| Linux kernel subset, 486.6 MiB | 0.46x | 0.14x | 0.42x |

Across 56 selective queries in the light, medium, heavy, directory, and repo tiers, blood-grep wins 13 and loses 43 against GNU grep, wins 10 and loses 45 against default rg, and wins 11 and loses 44 against `rg -j1`. One light alternation result is within 2% of both rg baselines.

blood-grep wins startup and light files, where process start dominates. It loses the medium, heavy, directory, and repo selective geomeans. The largest losses are alternation and context. On the labeled dense literal, blood-grep is close to GNU grep on medium and heavy files and faster than ripgrep there. On the Linux subset, default rg is the fastest tool on every selective query.

![blood-grep vs GNU grep and ripgrep](bench/charts/hero_1600x900.png)

Correctness for this run: 15/15 Blood unit tests, 477/477 differential cases against GNU grep, and 68/68 benchmark workloads with the same sorted stdout and exit code for GNU grep, blood-grep, and ripgrep.

## How to read the numbers

- Times are hyperfine medians in milliseconds unless a table says otherwise.
- Speedup above 1 means blood-grep finished sooner than the baseline. Speedup 0.50x means the baseline took half as long.
- A selective query matches a small fraction of the input. A dense query is labeled and matches nearly every line of a synthetic file, or is the high-output `return` case on the Linux subset.
- Single-file `-l` can stop after the first match. Those early-exit cases are excluded from the medium and heavy selective geomeans. Directory and repo `-l` still walk every file, so they stay in the selective geomeans.
- Match count is the number of selected lines from GNU grep `-c` under the same match flags. Context and output-mode flags are stripped first. Output lines are the lines actually printed, so `-c` on one file prints 1 line, and `-c -r` prints one line per file.
- Default `rg` and `rg -j1` are both reported. Default rg may use threads on a directory walk. `rg -j1` is the single-thread baseline.
- Peak RSS for default rg includes the mapped input file. The memory comparison uses `rg --no-mmap`.

![Per-tier selective geomean speedup](bench/charts/speedup_per_tier.png)

![Typical selective query time per tier](bench/charts/times_per_tier.png)

## Methodology

Machine: 4-core Intel Xeon, 16 GiB RAM. About 15 GiB was available during the run.

Tools:

- blood-grep 0.1.0, Blood 0.0.26, release build, 637,344 byte binary, linked only to libc
- GNU grep 3.11
- official ripgrep 16.0.0 (`x86_64-unknown-linux-musl`, rev 669cb4c755)
- ripgrep tarball SHA-256 `54268ab4643c00a290a29b0086066d64b3f56236dd805ec64629a86f9bd29fd0`, matching the GitHub release checksum
- extracted `rg` binary SHA-256 `a60f4ad2206cb0234c077d9789231fd8a0f9895ff2e2dbbb3d2c944dc14b2613`
- hyperfine 1.18.0

Fair setup:

- `LC_ALL=C` and `LANG=C` for every tool
- GNU grep: `grep -a`
- ripgrep: `rg --no-config --no-unicode -uuu -N --no-heading --color never`
- ripgrep counts use `--include-zero`, because GNU grep `-c` prints zero counts and default `rg -c` does not
- `-E` is passed to GNU grep and blood-grep only. For rg, `-E` means encoding, so ERE queries are passed as ordinary rg patterns
- Recursive blood-grep and `grep -r` search hidden files and do not follow symlinks. `rg -uuu` is required for the same file set: default rg searched 57,581 of the 57,965 regular files in the Linux subset
- Recursive stdout order differs across tools, so equivalence sorts lines. Timings discard stdout and do not depend on order

Unicode probe on `café` / `CAFÉ`: `grep -i` under `LC_ALL=C`, blood-grep `-i`, and `rg --no-unicode -i` match only `café`. Default rg `-i` also matches `CAFÉ`. The timed rg commands therefore use `--no-unicode`.

Flag sensitivity on the ASCII medium and heavy files, median ms:

| Tier | Query | fair rg | rg Unicode + `-uuu` | rg without `--no-unicode` or `-uuu` |
|---|---|---:|---:|---:|
| medium | selective literal | 4.87 | 4.69 | 5.97 |
| medium | no match | 5.32 | 5.30 | 5.58 |
| heavy | selective literal | 184.90 | 167.62 | 178.90 |
| heavy | no match | 185.41 | 195.90 | 175.49 |

`--no-unicode` is required for the same case semantics. On these ASCII files it is not a consistent handicap: heavy no-match Unicode rg was slower than fair rg, and heavy selective Unicode rg was faster. The published timings keep the fair flags.

Stdout sink: GNU grep 3.11 stops after the first match if stdout is `/dev/null`, including `-c` and `-l`. Every timed invocation runs under `bench/sink`, which binds stdout to an unlinked regular file.

Hyperfine used `--shell none`. Run counts: startup 30, light 25, medium 15, heavy 7, directory 12, repo 7, scaling 12/6/3 by size. Batch numbers are the median of 7 trials after 20 warmup invocations.

Medium `simple_regex` blood-grep times ranged from 15.82 ms to 25.28 ms. The median 17.19 ms is still faster than grep at 21.31 ms. Light `rare_literal` rg has one 6.28 ms outlier. The median stays 1.46 ms.

## Corpora and queries

Synthetic files use disjoint residues so a rare token is not swallowed by a denser pattern. Ordinary lines are `static int handle_request(...)`. The dense token `handle_request` appears on nearly every line and is used only by the labeled dense cases and by invert, which selects the complementary lines.

| Corpus | Size | Lines | Files |
|---|---:|---:|---:|
| light | 32 KiB | 482 | 1 |
| medium | 25 MiB | 384,868 | 1 |
| heavy | 768 MiB | 11,823,097 | 1 |
| directory tree | 8.2 MB | 120,000 | 3,000 |
| Linux subset | 486.6 MiB file bytes, 638 MB on disk | 17,482,301 | 57,965 regular files, 90 symlinks |

The Linux subset was assembled from `arch`, `tools`, `Documentation`, `include`, `sound`, `fs`, `net`, `kernel`, `lib`, `mm`, `block`, `crypto`, `security`, `ipc`, `virt`, and `io_uring`. It lives outside the Blood package because the tree contains symlinks. Repo invert was omitted: `-v return` would print most of the 17.5 million lines.

### Synthetic file and directory queries

| Query | Pattern | Flags | Class | Light matches | Medium matches | Heavy matches | Directory matches |
|---|---|---|---|---:|---:|---:|---:|
| rare_literal | `rare_token_ZX9` | `-F` | selective | 1 | 38 | 1,182 | 12 |
| selective_literal | `needle_alpha` | `-F` | selective | 3 | 1,925 | 59,116 | 600 |
| nomatch_literal | `NO_SUCH_TOKEN_QQQ` | `-F` | selective | 0 | 0 | 0 | 0 |
| icase_literal | `needle_beta` | `-F -i` | selective | 2 | 963 | 29,558 | 300 |
| word | `widget` | `-w` | selective | 2 | 1,540 | 47,293 | 480 |
| simple_regex | `err_[0-9]{3}` | `-E` | selective | 2 | 1,283 | 39,411 | 400 |
| complex_regex | `(TODO\|FIXME): retry` | `-E` | selective | 1 | 770 | 23,647 | 240 |
| alternation | `alpha_hit\|beta_hit` | `-E` | selective | 2 | 1,100 | 33,782 | 344 |
| count | `needle_alpha` | `-c` | selective | 3 | 1,925 | 59,116 | 600 |
| invert | `handle_request` | `-v` | selective | 15 | 9,159 | 281,282 | 2,856 |
| context | `rare_token_ZX9` | `-F -C 2` | selective | 1 | 38 | 1,182 | 12 |
| files_with_matches | `needle_alpha` | `-l` | early-exit on one file; selective on the tree | 3 | 1,925 | 59,116 | 600 |
| dense_literal | `handle_request` | `-F` | dense | 467 | 375,709 | 11,541,815 | 117,144 |
| dense_regex | `handle_[a-z]+` | `-E` | dense | 467 | 375,709 | 11,541,815 | 117,144 |

Dense matches are 467/482 lines on light, 375,709/384,868 on medium, 11,541,815/11,823,097 on heavy, and 117,144/120,000 on the directory tree. Medium `needle_alpha` matches 0.50% of lines. Heavy invert prints 281,282 lines, 2.4% of the file.

`-w widget` does not match `widgetry`. `-i needle_beta` matches `Needle_Beta`.

### Linux subset queries

| Query | Pattern | Flags | Class | Matches | Output lines |
|---|---|---|---|---:|---:|
| rare_literal | `do_sys_openat2` | `-F` | selective | 4 | 4 |
| selective_literal | `EXPORT_SYMBOL_GPL` | `-F` | selective | 7,975 | 7,975 |
| nomatch_literal | `NO_SUCH_TOKEN_QQQ` | `-F` | selective | 0 | 0 |
| icase_literal | `VFS_READ` | `-F -i` | selective | 246 | 246 |
| word | `printk` | `-w` | selective | 6,898 | 6,898 |
| simple_regex | `static int [a-z0-9_]+_init` | `-E` | selective | 6,294 | 6,294 |
| complex_regex | `(TODO\|FIXME\|XXX):` | `-E` | selective | 2,700 | 2,700 |
| alternation | `do_sys_openat2\|vfs_read` | `-E` | selective | 250 | 250 |
| count | `EXPORT_SYMBOL_GPL` | `-c` | selective | 7,975 | 57,965 |
| context | `do_sys_openat2` | `-F -C 2` | selective | 4 | 23 |
| files_with_matches | `EXPORT_SYMBOL_GPL` | `-l` | selective | 7,975 | 1,580 |
| dense_literal | `return` | `-F` | dense | 507,962 | 507,962 |

Repo `return` matches 507,962 of 17,482,301 lines, about 2.9%. It is labeled dense because it is the high-output repo case, and it is excluded from the selective geomean. It is not a near-every-line match.

## Geomeans

| Tier | Class | vs grep | vs rg | vs rg -j1 |
|---|---|---:|---:|---:|
| startup | selective | 1.12x | 1.89x | 1.97x |
| light | selective | 1.06x | 1.75x | 1.74x |
| light | all | 1.04x | 1.72x | 1.71x |
| light | dense | 0.94x | 1.53x | 1.54x |
| light | early-exit | 1.09x | 1.79x | 1.76x |
| medium | selective | 0.36x | 0.20x | 0.20x |
| medium | all | 0.39x | 0.26x | 0.27x |
| medium | dense | 0.41x | 0.66x | 0.64x |
| medium | early-exit | 0.72x | 1.08x | 1.14x |
| heavy | selective | 0.40x | 0.23x | 0.23x |
| heavy | all | 0.42x | 0.29x | 0.29x |
| heavy | dense | 0.41x | 0.61x | 0.62x |
| heavy | early-exit | 0.64x | 1.06x | 0.97x |
| directory | selective | 0.56x | 0.51x | 0.72x |
| directory | all | 0.58x | 0.55x | 0.79x |
| directory | dense | 0.71x | 0.90x | 1.35x |
| repo | selective | 0.46x | 0.14x | 0.42x |
| repo | all | 0.49x | 0.15x | 0.44x |
| repo | dense | 1.05x | 0.27x | 0.82x |

Including dense cases raises the medium and heavy geomeans against rg, because dense literal output is one of the few places blood-grep beats rg. The selective geomean is the headline for that reason.

## Wins, losses, and causes

**Wins.** Startup is 0.76 ms versus 0.85 ms for grep and 1.43 ms for rg. Light files are dominated by process start, so blood-grep is faster than grep on 10 of 11 selective light queries. The light exception is alternation: 1.50 ms versus 0.96 ms for grep, a tie with default rg, and 1.01x versus `rg -j1`. Batch throughput follows the same startup advantage on this small fixture. On medium and heavy dense literals, writing the result dominates: heavy dense literal is 1,109 ms for blood-grep, 1,163 ms for grep, and 1,702 ms for rg. Medium `simple_regex` and heavy `word` and `simple_regex` also beat GNU grep. Peak RSS stays a few MiB because the reader streams.

**Losses.** Rare and no-match scans still walk the file line by line. Heavy no-match: blood-grep 701 ms, grep 308 ms, rg 177 ms. Context on a rare literal is worse: heavy context is 1,142 ms versus 145 ms for grep, because context bookkeeping copies surrounding lines.

Alternation is the largest gap. Heavy `alpha_hit|beta_hit` takes 16.84 s for blood-grep, 0.75 s for grep, and 0.23 s for rg. Medium alternation is 551 ms versus 23 ms and 6.3 ms. The Pike VM has no literal prefilter across alternatives and no DFA. Dense regex `handle_[a-z]+` has the same shape: heavy dense regex is 8.43 s versus 1.37 s for grep and 2.06 s for rg.

**Directory and repo.** On 3,000 small files, selective geomeans are 0.56x grep, 0.51x rg, and 0.72x `rg -j1`. blood-grep loses every selective directory query against grep and default rg. Against `rg -j1`, `count` is the only selective win, 16.03 ms versus 24.43 ms. Directory `nomatch_literal` is 0.63x versus `rg -j1`. On the dense directory literal, blood-grep loses to grep (0.81x) and beats default rg (1.10x) and `rg -j1` (1.58x).

On the 486.6 MiB Linux subset, selective geomeans are 0.46x grep, 0.14x rg, and 0.42x `rg -j1`. Default rg finishes the selective search queries in 109–142 ms, and the recursive count in 215 ms. blood-grep takes 625–782 ms on the literal and simple-regex queries, and 5.54 s on `(TODO|FIXME|XXX):`. The dense `return` query beats grep at 1.05x and still loses to rg at 0.27x and to `rg -j1` at 0.82x.

**Scaling.** Rare-literal times cross over against grep between 16 KiB and 256 KiB. At 1 KiB and 16 KiB blood-grep is slightly faster. From 4 MiB upward it stays about 0.15–0.30x grep.

The implementation streams 1 MiB chunks, searches bytes, and uses Two-Way search for case-sensitive literals. Regex runs a Pike VM on each line. That design keeps memory flat. It does not match the scan and regex throughput of GNU grep or ripgrep.

## Per-query results

Times are hyperfine medians in milliseconds.

### Startup

| Query | Pattern | Flags | Class | Matches | Output lines | blood-grep ms | grep ms | rg ms | rg -j1 ms | vs grep | vs rg | vs rg -j1 |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| startup | `nomatch` | `-F` | selective | 0 | 0 | 0.76 | 0.85 | 1.43 | 1.49 | 1.12x | 1.89x | 1.97x |

![Startup time](bench/charts/startup.png)

### Light

| Query | Pattern | Flags | Class | Matches | Output lines | blood-grep ms | grep ms | rg ms | rg -j1 ms | vs grep | vs rg | vs rg -j1 |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rare_literal | `rare_token_ZX9` | `-F` | selective | 1 | 1 | 0.82 | 0.87 | 1.46 | 1.43 | 1.06x | 1.78x | 1.75x |
| selective_literal | `needle_alpha` | `-F` | selective | 3 | 3 | 0.80 | 0.87 | 1.44 | 1.43 | 1.08x | 1.80x | 1.78x |
| nomatch_literal | `NO_SUCH_TOKEN_QQQ` | `-F` | selective | 0 | 0 | 0.81 | 0.86 | 1.42 | 1.40 | 1.06x | 1.76x | 1.74x |
| icase_literal | `needle_beta` | `-F -i` | selective | 2 | 2 | 0.83 | 0.90 | 1.70 | 1.73 | 1.09x | 2.05x | 2.08x |
| word | `widget` | `-w` | selective | 2 | 2 | 0.81 | 0.96 | 1.54 | 1.52 | 1.19x | 1.90x | 1.89x |
| simple_regex | `err_[0-9]{3}` | `-E` | selective | 2 | 2 | 0.83 | 0.96 | 1.59 | 1.57 | 1.16x | 1.92x | 1.89x |
| complex_regex | `(TODO\|FIXME): retry` | `-E` | selective | 1 | 1 | 0.83 | 0.94 | 1.70 | 1.67 | 1.13x | 2.04x | 2.00x |
| alternation | `alpha_hit\|beta_hit` | `-E` | selective | 2 | 2 | 1.50 | 0.96 | 1.50 | 1.51 | 0.64x | 1.00x | 1.01x |
| count | `needle_alpha` | `-c` | selective | 3 | 1 | 0.82 | 0.92 | 1.49 | 1.44 | 1.12x | 1.82x | 1.76x |
| invert | `handle_request` | `-v` | selective | 15 | 15 | 0.82 | 0.95 | 1.48 | 1.52 | 1.16x | 1.81x | 1.85x |
| context | `rare_token_ZX9` | `-F -C 2` | selective | 1 | 3 | 0.90 | 0.98 | 1.49 | 1.48 | 1.09x | 1.66x | 1.64x |
| files_with_matches | `needle_alpha` | `-l` | early-exit | 3 | 1 | 0.82 | 0.90 | 1.47 | 1.44 | 1.09x | 1.79x | 1.76x |
| dense_literal | `handle_request` | `-F` | dense | 467 | 467 | 0.89 | 0.95 | 1.53 | 1.52 | 1.06x | 1.70x | 1.70x |
| dense_regex | `handle_[a-z]+` | `-E` | dense | 467 | 467 | 1.18 | 0.98 | 1.62 | 1.64 | 0.83x | 1.37x | 1.39x |

![Light per-query speedup](bench/charts/light_speedup.png)

![Light per-query time](bench/charts/light_times.png)

### Medium

| Query | Pattern | Flags | Class | Matches | Output lines | blood-grep ms | grep ms | rg ms | rg -j1 ms | vs grep | vs rg | vs rg -j1 |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rare_literal | `rare_token_ZX9` | `-F` | selective | 38 | 38 | 21.30 | 3.32 | 4.31 | 4.38 | 0.16x | 0.20x | 0.21x |
| selective_literal | `needle_alpha` | `-F` | selective | 1925 | 1925 | 21.59 | 12.66 | 4.59 | 4.50 | 0.59x | 0.21x | 0.21x |
| nomatch_literal | `NO_SUCH_TOKEN_QQQ` | `-F` | selective | 0 | 0 | 21.06 | 8.43 | 4.45 | 4.38 | 0.40x | 0.21x | 0.21x |
| icase_literal | `needle_beta` | `-F -i` | selective | 963 | 963 | 28.22 | 16.86 | 7.67 | 8.37 | 0.60x | 0.27x | 0.30x |
| word | `widget` | `-w` | selective | 1540 | 1540 | 22.05 | 20.57 | 4.99 | 4.87 | 0.93x | 0.23x | 0.22x |
| simple_regex | `err_[0-9]{3}` | `-E` | selective | 1283 | 1283 | 17.19 | 21.31 | 4.70 | 4.69 | 1.24x | 0.27x | 0.27x |
| complex_regex | `(TODO\|FIXME): retry` | `-E` | selective | 770 | 770 | 18.48 | 5.13 | 7.17 | 6.32 | 0.28x | 0.39x | 0.34x |
| alternation | `alpha_hit\|beta_hit` | `-E` | selective | 1100 | 1100 | 551.45 | 23.29 | 6.33 | 6.31 | 0.04x | 0.01x | 0.01x |
| count | `needle_alpha` | `-c` | selective | 1925 | 1 | 22.18 | 13.67 | 4.78 | 5.49 | 0.62x | 0.22x | 0.25x |
| invert | `handle_request` | `-v` | selective | 9159 | 9159 | 17.98 | 13.68 | 14.61 | 15.28 | 0.76x | 0.81x | 0.85x |
| context | `rare_token_ZX9` | `-F -C 2` | selective | 38 | 227 | 37.29 | 4.09 | 5.48 | 5.34 | 0.11x | 0.15x | 0.14x |
| files_with_matches | `needle_alpha` | `-l` | early-exit | 1925 | 1 | 1.44 | 1.04 | 1.56 | 1.65 | 0.72x | 1.08x | 1.14x |
| dense_literal | `handle_request` | `-F` | dense | 375709 | 375709 | 35.41 | 35.66 | 59.57 | 56.48 | 1.01x | 1.68x | 1.60x |
| dense_regex | `handle_[a-z]+` | `-E` | dense | 375709 | 375709 | 279.97 | 47.29 | 72.01 | 71.16 | 0.17x | 0.26x | 0.25x |

![Medium per-query speedup](bench/charts/medium_speedup.png)

![Medium per-query time](bench/charts/medium_times.png)

### Heavy

| Query | Pattern | Flags | Class | Matches | Output lines | blood-grep ms | grep ms | rg ms | rg -j1 ms | vs grep | vs rg | vs rg -j1 |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rare_literal | `rare_token_ZX9` | `-F` | selective | 1182 | 1182 | 679.77 | 152.88 | 192.49 | 180.65 | 0.22x | 0.28x | 0.27x |
| selective_literal | `needle_alpha` | `-F` | selective | 59116 | 59116 | 704.59 | 439.07 | 182.30 | 182.07 | 0.62x | 0.26x | 0.26x |
| nomatch_literal | `NO_SUCH_TOKEN_QQQ` | `-F` | selective | 0 | 0 | 700.55 | 308.05 | 177.03 | 173.62 | 0.44x | 0.25x | 0.25x |
| icase_literal | `needle_beta` | `-F -i` | selective | 29558 | 29558 | 890.54 | 460.63 | 224.44 | 224.73 | 0.52x | 0.25x | 0.25x |
| word | `widget` | `-w` | selective | 47293 | 47293 | 495.48 | 629.03 | 182.87 | 186.39 | 1.27x | 0.37x | 0.38x |
| simple_regex | `err_[0-9]{3}` | `-E` | selective | 39411 | 39411 | 488.56 | 706.45 | 182.52 | 178.70 | 1.45x | 0.37x | 0.37x |
| complex_regex | `(TODO\|FIXME): retry` | `-E` | selective | 23647 | 23647 | 586.30 | 187.07 | 221.04 | 220.13 | 0.32x | 0.38x | 0.38x |
| alternation | `alpha_hit\|beta_hit` | `-E` | selective | 33782 | 33782 | 16839.80 | 748.91 | 232.36 | 231.62 | 0.04x | 0.01x | 0.01x |
| count | `needle_alpha` | `-c` | selective | 59116 | 1 | 711.37 | 432.91 | 190.61 | 178.04 | 0.61x | 0.27x | 0.25x |
| invert | `handle_request` | `-v` | selective | 281282 | 281282 | 578.24 | 427.17 | 397.70 | 400.05 | 0.74x | 0.69x | 0.69x |
| context | `rare_token_ZX9` | `-F -C 2` | selective | 1182 | 7091 | 1141.52 | 145.02 | 172.35 | 170.48 | 0.13x | 0.15x | 0.15x |
| files_with_matches | `needle_alpha` | `-l` | early-exit | 59116 | 1 | 1.58 | 1.00 | 1.67 | 1.52 | 0.64x | 1.06x | 0.97x |
| dense_literal | `handle_request` | `-F` | dense | 11541815 | 11541815 | 1109.48 | 1162.92 | 1701.82 | 1730.03 | 1.05x | 1.53x | 1.56x |
| dense_regex | `handle_[a-z]+` | `-E` | dense | 11541815 | 11541815 | 8425.38 | 1374.63 | 2059.53 | 2072.91 | 0.16x | 0.24x | 0.25x |

![Heavy per-query speedup](bench/charts/heavy_speedup.png)

![Heavy per-query time](bench/charts/heavy_times.png)

### Directory tree

| Query | Pattern | Flags | Class | Matches | Output lines | blood-grep ms | grep ms | rg ms | rg -j1 ms | vs grep | vs rg | vs rg -j1 |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rare_literal | `rare_token_ZX9` | `-F` | selective | 12 | 12 | 18.05 | 7.06 | 8.65 | 10.95 | 0.39x | 0.48x | 0.61x |
| selective_literal | `needle_alpha` | `-F` | selective | 600 | 600 | 16.69 | 10.98 | 8.64 | 12.20 | 0.66x | 0.52x | 0.73x |
| nomatch_literal | `NO_SUCH_TOKEN_QQQ` | `-F` | selective | 0 | 0 | 16.90 | 9.69 | 8.92 | 10.72 | 0.57x | 0.53x | 0.63x |
| icase_literal | `needle_beta` | `-F -i` | selective | 300 | 300 | 16.61 | 10.22 | 8.94 | 11.96 | 0.62x | 0.54x | 0.72x |
| word | `widget` | `-w` | selective | 480 | 480 | 15.73 | 13.23 | 8.80 | 12.27 | 0.84x | 0.56x | 0.78x |
| simple_regex | `err_[0-9]{3}` | `-E` | selective | 400 | 400 | 16.19 | 12.59 | 8.62 | 12.37 | 0.78x | 0.53x | 0.76x |
| complex_regex | `(TODO\|FIXME): retry` | `-E` | selective | 240 | 240 | 16.75 | 8.92 | 8.93 | 12.73 | 0.53x | 0.53x | 0.76x |
| alternation | `alpha_hit\|beta_hit` | `-E` | selective | 344 | 344 | 56.31 | 14.33 | 8.92 | 12.80 | 0.25x | 0.16x | 0.23x |
| count | `needle_alpha` | `-c` | selective | 600 | 3000 | 16.03 | 10.09 | 15.66 | 24.43 | 0.63x | 0.98x | 1.52x |
| invert | `handle_request` | `-v` | selective | 2856 | 2856 | 16.77 | 11.40 | 9.83 | 15.45 | 0.68x | 0.59x | 0.92x |
| context | `rare_token_ZX9` | `-F -C 2` | selective | 12 | 47 | 17.05 | 8.23 | 8.60 | 13.08 | 0.48x | 0.50x | 0.77x |
| files_with_matches | `needle_alpha` | `-l` | selective | 600 | 600 | 16.64 | 9.22 | 9.60 | 14.56 | 0.55x | 0.58x | 0.88x |
| dense_literal | `handle_request` | `-F` | dense | 117144 | 117144 | 27.08 | 22.03 | 29.79 | 42.73 | 0.81x | 1.10x | 1.58x |
| dense_regex | `handle_[a-z]+` | `-E` | dense | 117144 | 117144 | 43.99 | 27.60 | 32.39 | 50.52 | 0.63x | 0.74x | 1.15x |

![Directory per-query speedup](bench/charts/directory_speedup.png)

![Directory per-query time](bench/charts/directory_times.png)

### Linux kernel subset

| Query | Pattern | Flags | Class | Matches | Output lines | blood-grep ms | grep ms | rg ms | rg -j1 ms | vs grep | vs rg | vs rg -j1 |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rare_literal | `do_sys_openat2` | `-F` | selective | 4 | 4 | 663.31 | 366.11 | 129.46 | 382.10 | 0.55x | 0.20x | 0.58x |
| selective_literal | `EXPORT_SYMBOL_GPL` | `-F` | selective | 7975 | 7975 | 701.94 | 397.11 | 135.44 | 381.19 | 0.57x | 0.19x | 0.54x |
| nomatch_literal | `NO_SUCH_TOKEN_QQQ` | `-F` | selective | 0 | 0 | 625.42 | 380.85 | 140.76 | 398.14 | 0.61x | 0.23x | 0.64x |
| icase_literal | `VFS_READ` | `-F -i` | selective | 246 | 246 | 709.24 | 619.13 | 137.51 | 438.91 | 0.87x | 0.19x | 0.62x |
| word | `printk` | `-w` | selective | 6898 | 6898 | 683.59 | 419.68 | 131.01 | 391.78 | 0.61x | 0.19x | 0.57x |
| simple_regex | `static int [a-z0-9_]+_init` | `-E` | selective | 6294 | 6294 | 781.57 | 598.69 | 138.03 | 387.40 | 0.77x | 0.18x | 0.50x |
| complex_regex | `(TODO\|FIXME\|XXX):` | `-E` | selective | 2700 | 2700 | 5540.47 | 442.73 | 141.57 | 448.45 | 0.08x | 0.03x | 0.08x |
| alternation | `do_sys_openat2\|vfs_read` | `-E` | selective | 250 | 250 | 4082.51 | 895.69 | 141.30 | 426.41 | 0.22x | 0.03x | 0.10x |
| count | `EXPORT_SYMBOL_GPL` | `-c` | selective | 7975 | 57965 | 667.62 | 403.43 | 214.64 | 643.92 | 0.60x | 0.32x | 0.96x |
| context | `do_sys_openat2` | `-F -C 2` | selective | 4 | 23 | 988.16 | 351.05 | 117.26 | 384.51 | 0.36x | 0.12x | 0.39x |
| files_with_matches | `EXPORT_SYMBOL_GPL` | `-l` | selective | 7975 | 1580 | 575.27 | 370.55 | 109.50 | 366.94 | 0.64x | 0.19x | 0.64x |
| dense_literal | `return` | `-F` | dense | 507962 | 507962 | 631.94 | 663.54 | 171.19 | 520.24 | 1.05x | 0.27x | 0.82x |

![Linux subset per-query speedup](bench/charts/repo_speedup.png)

![Linux subset per-query time](bench/charts/repo_times.png)

## Scaling, batch, and resources

Rare literal `rare_token_ZX9`, median ms:

| Bytes | blood-grep | grep | rg | rg -j1 | vs grep | vs rg |
|---:|---:|---:|---:|---:|---:|---:|
| 1,081 | 0.83 | 0.88 | 1.50 | 1.44 | 1.06x | 1.81x |
| 16,379 | 0.79 | 0.84 | 1.43 | 1.41 | 1.06x | 1.80x |
| 262,198 | 1.10 | 0.90 | 1.46 | 1.48 | 0.82x | 1.33x |
| 4,194,304 | 4.44 | 1.32 | 1.88 | 1.87 | 0.30x | 0.42x |
| 33,554,432 | 28.91 | 4.21 | 5.32 | 5.11 | 0.15x | 0.18x |
| 268,435,456 | 227.80 | 45.65 | 52.70 | 52.36 | 0.20x | 0.23x |
| 805,306,368 | 669.90 | 131.04 | 159.73 | 155.54 | 0.20x | 0.24x |

![Rare-literal scaling](bench/charts/scaling.png)

Batch fixture: 40 lines, one `rare_token_ZX9` hit, `grep -F`. Invocations per second, median of 7 trials:

| n | parallel | blood-grep | grep | rg | rg -j1 | blood-grep stdev s | grep stdev s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 500 | 1 | 1262 | 1077 | 594 | 632 | 0.007 | 0.019 |
| 500 | 4 | 2937 | 2761 | 2051 | 2064 | 0.005 | 0.008 |
| 1000 | 1 | 1119 | 1043 | 603 | 651 | 0.052 | 0.022 |
| 1000 | 4 | 2961 | 2846 | 2115 | 2042 | 0.002 | 0.003 |

Sequential blood-grep is 1,262 invocations/s at 500 and 1,119 at 1,000. The 1,000-run trials are a bit slower per invocation, and the coefficient of variation stays under 6%. Parallel rates agree more closely: 2,937/s at 500 and 2,961/s at 1,000. blood-grep stays ahead of grep and rg in every batch cell.

![Batch throughput](bench/charts/batch_throughput.png)

Heavy resources, median of 3 `/usr/bin/time` runs. Default rg RSS includes the mmap of the 768 MiB file. `rg --no-mmap` is the heap comparison.

| Query | Tool | elapsed s | user s | sys s | CPU s | peak RSS | mmap |
|---|---|---:|---:|---:|---:|---:|---|
| rare_literal | blood-grep | 0.70 | 0.54 | 0.15 | 0.69 | 3.3 MiB | n/a |
| rare_literal | grep | 0.13 | 0.00 | 0.12 | 0.12 | 2.0 MiB | n/a |
| rare_literal | rg | 0.16 | 0.12 | 0.03 | 0.15 | 771.9 MiB | default mmap |
| rare_literal | rg -j1 | 0.17 | 0.13 | 0.03 | 0.16 | 771.9 MiB | default mmap |
| rare_literal | rg --no-mmap | 0.18 | 0.03 | 0.13 | 0.16 | 4.2 MiB | no-mmap |
| rare_literal | rg -j1 --no-mmap | 0.18 | 0.03 | 0.14 | 0.17 | 4.2 MiB | no-mmap |
| nomatch_literal | blood-grep | 0.67 | 0.54 | 0.12 | 0.66 | 3.1 MiB | n/a |
| nomatch_literal | grep | 0.30 | 0.19 | 0.10 | 0.29 | 2.0 MiB | n/a |
| nomatch_literal | rg | 0.17 | 0.13 | 0.03 | 0.16 | 771.9 MiB | default mmap |
| nomatch_literal | rg --no-mmap | 0.16 | 0.04 | 0.12 | 0.16 | 4.2 MiB | no-mmap |
| selective_regex | blood-grep | 0.49 | 0.34 | 0.13 | 0.47 | 3.2 MiB | n/a |
| selective_regex | grep | 0.69 | 0.56 | 0.12 | 0.68 | 2.1 MiB | n/a |
| selective_regex | rg | 0.18 | 0.14 | 0.04 | 0.18 | 772.2 MiB | default mmap |
| selective_regex | rg --no-mmap | 0.18 | 0.05 | 0.12 | 0.17 | 4.3 MiB | no-mmap |
| dense_literal | blood-grep | 1.09 | 0.60 | 0.49 | 1.09 | 3.3 MiB | n/a |
| dense_literal | grep | 1.13 | 0.57 | 0.56 | 1.13 | 2.0 MiB | n/a |
| dense_literal | rg | 1.66 | 1.12 | 0.54 | 1.66 | 771.9 MiB | default mmap |
| dense_literal | rg --no-mmap | 1.65 | 1.05 | 0.60 | 1.65 | 4.2 MiB | no-mmap |

On the rare heavy scan, blood-grep uses 0.69 s of CPU, grep 0.12 s, and rg 0.15 s. On the dense literal, CPU time is 1.09 s, 1.13 s, and 1.66 s. The 772 MiB rg RSS is the mapped input, not a 772 MiB heap. With `--no-mmap`, rg peak RSS is 4.2 MiB, close to blood-grep at 3.3 MiB and grep at 2.0 MiB.

![Heavy peak RSS without ripgrep mmap](bench/charts/memory_heavy.png)

![Heavy CPU time](bench/charts/cpu_heavy.png)

## Correctness

- Blood unit tests: 15 passed.
- Differential suite vs GNU grep: **477 passed, 0 failed**, 0 hangs, 0 crashes. Categories include CRLF, missing trailing newline, empty files, long lines, matches across the 1 MiB chunk boundary, overlapping `-o` matches, UTF-8, context, recursion, stdin, and random files.
- Robustness: malformed patterns exit 2 when GNU grep rejects them. Huge repeats, nested quantifiers, and 10 KiB literals finish inside the timeout with exit 0, 1, or 2.
- Every benchmarked query was checked before timing. All 68 workloads produced the same sorted stdout and the same exit code for GNU grep, blood-grep, and ripgrep.

![Differential correctness by category](bench/charts/correctness_heatmap.png)

Bugs fixed while building the tool, and still covered by the suite:

- `-c` computed matches but printed nothing.
- `-A`/`-B`/`-C` omitted `--` between groups, and later omitted `--` between files.
- `-o` printed empty matches. GNU grep skips them.
- `-F -i` overflowed when the haystack was shorter than the needle.
- `-l` printed the filename once per matching line.
- `-l -c` printed both the filename and the count. GNU grep lets `-l` win.
- Recursive parallel workers recompiled the pattern per file and could flush partial stdout from worker threads.

Supported regex: literals, `.`, `[a-z]` / `[^a]` and POSIX classes such as `[[:digit:]]`, `^` `$`, `*` `+` `?` `{n,m}`, alternation, groups, and `\w \d \s \b`.

Not supported: PCRE, backreferences, lookaround, Unicode properties, `-f`, color, gitignore filtering, `-L`, `-z`, mmap input, and Unicode case folding.

## Reproducing the benchmarks

```sh
python3 bench/gen_data.py
export BLOOD_GREP_RG=/path/to/official/rg
export BLOOD_GREP_CORPUS=bench/corpus/linux-src
python3 bench/run_bench.py
python3 bench/plot.py
```

Raw results are in `bench/results.json`, `bench/timing.csv`, `bench/batch.csv`, `bench/scaling.csv`, `bench/resources.csv`, and `bench/correctness.csv`.

## Note on the benchmark history

An earlier pass used a vendor ripgrep build, left rg in Unicode mode, timed several queries that matched nearly every line, and used a 4.9 MiB source tree. Those choices were replaced before the numbers in this report were collected. The published comparison uses official ripgrep 16.0.0, `LC_ALL=C` with `rg --no-unicode`, mostly selective queries, and a 486.6 MiB Linux subset. The earlier headline geomeans mixed dense queries into the tier totals, so they are not comparable one-for-one with the selective headlines above.
