# Metal Shading Language from the WGSL, through naga as a library

**Status:** Accepted 2026-12-17 by the owner's merge of [PR #123](https://github.com/HogJonny-AMZN/HogNoise/pull/123) (`0936824`, 23:09 UTC), MS1 to MS12 as recommended. Proposed the same day. Its spec: [2026-12-17-metal-shaders](../superpowers/specs/2026-12-17-metal-shaders.md). The owner chose its shape in the session (2026-12-17): option A, *"go with the Rust
emitter for Metal"*, and, asked whether the shader move comes with Metal, *"Defer the move (Recommended)"*. The
decisions below (MS1 to MS12) were the author's recommendations, accepted as written by the lock.
**Board:** [`2026-12-11-metal-shaders`](../plan/board/2026-12-11-metal-shaders.md)

## Why

The GPU fast track ([its design](2026-11-01-gpu-fast-track.md)) shipped naga's HLSL, GLSL and SPIR-V. Metal was its
stretch, and it stopped on 2026-11-15 ([the emitted languages spec](../superpowers/specs/2026-11-15-emitted-languages.md)):
naga's command line writes Metal that no host can bind. Every resource comes out as `[[user(fake0)]]` (31 of them),
and each kernel takes an extra `_mslBufferSizes` argument for `arrayLength`, with no slot. The binding map gives every
resource and that argument a buffer slot, and it exists only in naga's library (`naga::back::msl::Options::per_entry_point_map`), so the fix needs Rust. CI has had Rust since
[the Rust port](2026-12-11-rust-port.md), and naga 30's command line still has no binding option. Metal is the last of
the north star's four shader languages. The owner pulled it forward on 2026-12-11 (*"pull forward C, C#, Metal and
OSL"*).

## What the owner chose (2026-12-17)

| Option | Verdict |
| --- | --- |
| **A. A small Rust emitter over naga's library, with the binding map** | **Chosen** |
| B. A Python rewrite of what naga's command line writes | Not chosen: it patches generated text, and it breaks when naga changes its output |
| C. No `.metal` file: wgpu already runs the WGSL on Metal at run time | Not chosen |
| **The shader move (the layout ADR's L2), with Metal** | **Deferred** to the Rust GPU host, by [a new ADR](../decisions/ADR-2026-12-17-the-shader-move-waits-for-the-rust-gpu-host.md) |

The move was deferred because nothing in Metal needs it: the emitter, Apple's compiler and the Metal host each read
the shaders through `hog_noise.shaders`, as the HLSL host does. It also has a cost the ADR did not see. The package
builds with `uv_build`, which cannot copy files from outside the package into the wheel, and LargeWorlds builds
HogNoise from the package folder at a pinned git commit.

## What it is

**The MSL emitter.** This is a Rust binary crate, `hog-noise-msl`, at `packages/rust/hog-noise-msl/`, where
[the Rust standard](../standards/rust.md) puts every member of the workspace. It is `publish = false`, and it is a
tool, not a port. It reads a WGSL file and writes one `.metal` file through
naga's library, with a binding map. `make shaders` (`hog_noise_tools.emit_shaders`) runs it as one more job beside the
pinned naga command line, and writes `noise.metal` into `hog_noise/shaders/` with the other emitted shaders. The
manifest records the file, its command and its hash.

**Apple's compiler in CI.** `hog-noise-compile-shaders metal` compiles `noise.metal` with Apple's `metal` and
`metallib`. The shaders workflow runs it on a macOS runner.

**The Metal host.** This is a host harness in Objective-C++, `apps/hog-noise-tools/hosts/metal/`. It speaks the
frames of `frames.h` over standard input, like the HLSL host. `hog_noise_tools.hosts.metal` compiles the hashed source
to a `metallib` and sends it down. The harness runs the five entry points on the macOS runner's Apple Paravirtual
device, against the hog set, within `vectors/tolerance/wgpu.json`. It is written from the shaders' README alone, as
the other hosts were.

## Decisions

| # | Decision | Why | Alternative |
| --- | --- | --- | --- |
| MS1 | The emitter's naga is the `naga` crate pinned exactly to the version in `naga-version.txt` (now `=29.0.2`, with `wgsl-in` and `msl-out`). `hog-noise-msl --version` prints that version, and `emit_shaders` refuses a mismatch with nothing written, as it does for the command line. | One naga writes every emitted shader, so a WGSL feature cannot pass one backend's front end and fail another's. The pin already has a refusal and a test pattern | Its own pin: two naga versions to keep in step |
| MS2 | The crate is a member of the root workspace, with one `Cargo.lock` and the pinned toolchain. It joins `CRATES` in `tests/test_rust_crate.py`, with its README, `LICENSE` and `NOTICE` and the shared lint table, so its tests, `fmt` and `clippy` run where the other crates' already do (the tests stage and CI's `check` job). Its printing to stdout and stderr gets the lint's `expect` with a reason | Nothing new to pin | A workspace of its own: a second lock file, and a second place for the toolchain to drift |
| MS3 | `emit_shaders` runs the emitter as `cargo run --locked --release -q -p hog-noise-msl -- <wgsl> <out>` from the root. `HOG_NOISE_MSL` names a built binary instead. A missing `cargo` refuses with nothing written, and says how to get Rust | Anyone running `make shaders` already has cargo: the pinned naga command line is installed with it | A prebuilt binary in the repository: a binary nobody can review |
| MS4 | The binding map gives every entry point `[[buffer(n)]]` for every WGSL binding `n` in group 0 (0 to 6; an entry point that does not read one ignores it). The sizes buffer that `arrayLength` reads is `[[buffer(7)]]`, the first slot after the last binding. `fake_missing_bindings` is `false`, but naga then *omits* an entry point it cannot bind and still returns success: so the emitter checks `TranslationInfo.entry_point_names` and exits non-zero, naming the entry point and the binding, on any error or when an entry point is missing. Validation uses the command line's capabilities (`msl::supported_capabilities()`), and every other option is naga's default, as the command line has it. The language version is MSL 2.1, which naga accepts (the author's call: every Mac that runs a supported macOS has it; the builder lowers it only with a reason) | A buffer slot equal to the binding number is the rule a host can follow from the README without a table | A table of slots chosen by hand: one more thing to keep in step |
| MS5 | The manifest gains, per binding, `"msl": {"buffer": n}`. It also gains a top-level `"msl": {"sizes_buffer": {"buffer": 7, "fields": [...]}, "lang_version": "2.1", "entry_points": {...}}`. `fields` names the sizes buffer's `uint` entries in order, one per runtime-sized binding (now `size2` to `size5`, for `XS`, `YS`, `ZS` and `OUT`, in every kernel, `sample_grid` included), and `entry_points` gives each WGSL entry point's function name as written in `noise.metal`. The README's Metal section says the same. Each is read from the emitted file, as the HLSL registers and GLSL blocks are, and the emit refuses when one is missing (ledger P-13) | A naga rename shows in the manifest's diff before it reaches a host | Values written from the emitter's options: they would pass even when naga ignored them |
| MS6 | `hog_noise.shaders.LANGUAGES` gains `"metal"`, and `file_name("metal")` is `noise.metal` (whole, every entry point, like HLSL). Nothing else in the Python package's code changes; `test_shaders.py`'s unknown-language test, which uses `"metal"` as its example, takes another name and the new list | Additive. No Python API, `NoiseParams` or kernel argument changes (LargeWorlds' ADR-016) | None |
| MS7 | `compile_shaders` gains `metal`: `xcrun -sdk macosx metal -std=macos-metal2.1 -c` to `.air`, then `xcrun -sdk macosx metallib` to `.metallib`. The shaders workflow gains a `metal` job on `macos-latest`, where a missing compiler fails and does not skip. If the runner's Xcode ships the Metal toolchain as a separate component, the job downloads it (`xcodebuild -downloadComponent MetalToolchain`) | The compiler Apple ships is the one that matters, as FXC and DXC are for HLSL | `newLibraryWithSource` at run time only: it proves the runtime compiler and not the tool a developer uses |
| MS8 | The host compiles offline and sends bytes. `hosts/metal.py` hashes `noise.metal` against the manifest, compiles it with MS7's commands, and sends the `metallib`, which the harness loads with `newLibraryWithData`. `frames.h` carries five named programs, one per entry point: the host sends the one `metallib` as each of the five, and the harness takes each entry point's function from it by name, so the frames do not change (the author's call). The harness reads no file. `build.sh` builds it with `clang++ -fobjc-arc -framework Metal -framework Foundation`, by hand or by CI, never by the Python module | The same shape as the HLSL host: a persistent harness and one request per dispatch | Compiling in the harness: a second compile path the shaders workflow does not prove |
| MS9 | The host is named `metal`. Its target line is the device's name, then `Metal`. The hosts workflow gains a `metal` job on `macos-latest` with `HOG_NOISE_REQUIRE_HOST: metal` and `HOG_NOISE_HOST_TARGET: Apple Paravirtual device`, so it fails, not skips, when the host is missing or runs anywhere else. The tests workflow's macOS leg skips the host, as the other legs skip the HLSL and Vulkan hosts | It is held to the same proof as the hosts before it | Running it in the tests workflow's macOS leg: that leg tests the library, not the harnesses |
| MS10 | `hog-noise-msl --version` prints a version constant in the crate, and a crate test holds that constant equal to `Cargo.lock`'s `naga` version, so the pin cannot drift unseen (naga exposes no version constant of its own). The author's call | MS1's refusal needs a version the binary can print | A build script reading `Cargo.lock`: more code for the same check |
| MS11 | CI's `check` job gains a cargo cache (`~/.cargo/registry` and `target/`, keyed on `Cargo.lock` and `rust-toolchain.toml`), and so does the shaders workflow's `regenerate` job. A cold naga build takes about 45 s here, and the `check` job builds the workspace three times on each of its two legs (clippy, `test`, `test --release`). The author's call | Without it, every run pays several cold naga builds | No cache: the slower runs, accepted |
| MS12 | Two increments, each its own pull request, in order. First the emitter, `noise.metal`, the manifest, Apple's compiler in CI and the README's Metal section. Then the Metal host | Each is reviewable alone, and the second needs the first's README | One pull request: larger than this project's reviews have been |

## How it is proven

- **The emit.** The shaders workflow's `regenerate` job runs `make shaders` with Rust and the pinned naga, and fails
  on any difference, `noise.metal` included. The job gains the pinned toolchain.
- **No placeholders, no clashes.** A test reads the shipped `noise.metal`. It finds no `[[user(` attribute, finds
  each binding's `[[buffer(n)]]` where the manifest says and the sizes buffer at `[[buffer(7)]]`, and finds no buffer
  slot used twice in any kernel's signature.
- **The emitter's refusals.** Each is a test in `test_emit_shaders.py`, seen to fail first:
  - `hog-noise-msl` reports a naga other than the pin;
  - `cargo` is missing and `HOG_NOISE_MSL` is unset;
  - the emitter exits non-zero;
  - the emitted file is empty;
  - a binding or an entry point is missing from the emitted file.

  In each case nothing is written.
- **The crate's own tests.** A small WGSL with two bindings and `arrayLength` comes out with `[[buffer(0)]]`,
  `[[buffer(1)]]` and the sizes buffer at the next slot. A WGSL whose entry point reads a binding outside group 0
  makes the binary exit non-zero, naming the entry point and the binding, even though naga's call returns success.
- **Apple's compiler.** The `metal` job compiles `noise.metal` and links a `metallib` on the macOS runner.
- **The run.** The hosts workflow's `metal` job runs all five entry points on the Apple Paravirtual device. The hog set
  must pass within `vectors/tolerance/wgpu.json`, under the same tests and controls as every host
  (`apps/hog-noise-tools/tests/hosts/test_hosts.py`). It and Apple's compiler run only on the macOS runner: nothing
  on a Windows or Linux machine can run them.
- **The drift tests.** `test_shaders.py` holds `noise.metal` to its manifest hash, as it holds the others.

## Risks

- **The Metal toolchain on the runner.** Newer Xcode releases ship the Metal compiler as a separate download. MS7's
  job installs it when it is missing. The first run settles it, and the plan's first task checks the runner image.
- **The paravirtual device.** wgpu already runs naga's Metal on it (the tests workflow's macOS leg), so a kernel naga
  writes is known to run there. A host's own fault is not, and the hosts workflow's job is its proof.
- **Nobody here has a Mac.** Every Metal step runs only on the macOS runner, so each fault costs a CI round trip. The
  harness is kept as small as the HLSL host's.
- **Build time.** A cold naga build takes about 45 s here, and the `check` job builds the workspace three times on
  each leg. There is no cargo cache in CI today; MS11 adds one.

## Out of scope

- The shader move (deferred by [the new ADR](../decisions/ADR-2026-12-17-the-shader-move-waits-for-the-rust-gpu-host.md)).
- Writing HLSL, GLSL and SPIR-V through the Rust emitter as well, in place of naga's command line. It would remove one
  of the two pinned tools. It is not needed for Metal, and it would change three shipped files' bytes.
- Argument buffers, iOS, and Apple silicon hardware beyond the runner's paravirtual device.
- A Metal rung in Python: on Apple hardware the wgpu rung already runs the WGSL.

## Terms introduced

- **MSL emitter**: `hog-noise-msl`, the Rust binary in `packages/rust/hog-noise-msl/` that writes `noise.metal` from
  `noise.wgsl` through naga's library, with the binding map of MS4.
- **Sizes buffer**: the Metal buffer, at `[[buffer(7)]]`, that holds the byte length of each runtime-sized binding for
  `arrayLength`; a Metal host fills it before each dispatch.

Both go in [the glossary](../glossary.md) in this design's pull request. The rows *Emitted shader* and *Host harness*
gain Metal and the `metal` host there too.

## Downstream

LargeWorlds reads the shaders through `hog_noise.shaders`. `LANGUAGES` gains `"metal"`, and the manifest gains keys.
Both are additive, and nothing LargeWorlds pins moves. The sync session is told when `noise.metal` lands.
