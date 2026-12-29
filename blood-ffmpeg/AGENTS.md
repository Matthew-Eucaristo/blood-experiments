# blood-ffmpeg

Blood package (`package.blood` + `.blood` files), toolchain 0.0.25. Lives in the [blood-experiments](../README.md) monorepo; build from this directory.

- Read `ARCHITECTURE.md` before changing pipeline stages.
- Inner loop: `BLOOD_TOOLCHAIN=0.0.25 blood test`. Finish with `blood check`, `blood lint`, and `blood build --release`. If the default compiler is newer, `blood toolchain install 0.0.25` then `BLOOD_TOOLCHAIN=0.0.25`. `blood build` without `--dev` is already a release build.
- Golden tests need fixtures: `bash scripts/gen_fixtures.sh`.
- Full CI: `bash scripts/test.sh`. Benches: `bash bench/run.sh`.
- Do not copy FFmpeg C sources. Codecs and containers are written from public specs.
- I/O belongs behind `needs { std.sys.Fs }` / `provide { std.sys.SystemFs }`.
- `std.os.args()[0]` is the first CLI argument, not the program name.
