# Spec: Metal Shading Language from the WGSL, through naga's library

**Status:** Accepted 2026-12-18 by the owner's merge of
[PR #124](https://github.com/HogJonny-AMZN/HogNoise/pull/124) (`4fe2522`, 02:18 UTC), S1 to S11 as written. Proposed
2026-12-17. Increment 1's plan: [2026-12-18-metal-increment-1](../plans/2026-12-18-metal-increment-1.md). Written from [the Metal design](../../design/2026-12-17-metal-shaders.md), Accepted
2026-12-17 by the owner's merge of [PR #123](https://github.com/HogJonny-AMZN/HogNoise/pull/123) (`0936824`, 23:09
UTC) with MS1 to MS12, and from
[ADR-2026-12-17](../../decisions/ADR-2026-12-17-the-shader-move-waits-for-the-rust-gpu-host.md), accepted by the same
merge.
**Board:** [`2026-12-11-metal-shaders`](../../plan/board/2026-12-11-metal-shaders.md)

This page says what gets built, exactly enough that each plan is a list of tasks and a reviewer can check the result
against it. The design says why. There are two increments, each its own pull request and its own plan:

1. **The emitter** (S1 to S7): `hog-noise-msl`, `noise.metal` and its manifest rows, `hog_noise.shaders`, Apple's
   compiler in CI, the README and the cargo cache.
2. **The Metal host** (S8 to S11): the Objective-C++ harness, its Python module and its tests, and the hosts
   workflow's job.

## Facts this rests on

Read from the code at `0936824` (origin/main after [PR #123](https://github.com/HogJonny-AMZN/HogNoise/pull/123)):

- **The emitter** is `apps/hog-noise-tools/src/hog_noise_tools/emit_shaders.py`.
  - `emit(naga, dest=DEST, pin=None)` checks naga, then calls `build(naga, pin, folder)` in a temporary folder beside
    `dest`, then `install`. The manifest goes last, and nothing is written on a refusal (`EmitError`).
  - `jobs()` lists each file and its naga arguments. `check_naga` refuses a naga whose `--version`'s last word is not
    the pin.
  - `bindings(build, declared)` reads each binding's HLSL register and GLSL blocks from the emitted text, and refuses
    a missing one.
  - The tests (`apps/hog-noise-tools/tests/test_emit_shaders.py`) drive it with a fake naga script, `fake_naga` (35).
- **The pin.** `apps/hog-noise-tools/naga-version.txt` is `29.0.2`, the version of naga-cli's own `naga` dependency.
  The `naga` 29.0.2 crate's MSL back end (`src/back/msl/mod.rs`) has `Options.lang_version`, `per_entry_point_map`
  (`EntryPointResources { resources, sizes_buffer, .. }`, `BindTarget { buffer, .. }`) and `fake_missing_bindings`.
  - With `fake_missing_bindings` off, `write_string` returns `Ok` but leaves out an entry point it cannot bind. It
    records `Err(MissingBindTarget(..))` in `TranslationInfo.entry_point_names` (`writer.rs` 6959 to 7027).
- **The WGSL** (`packages/python/hog-noise/src/hog_noise/wgsl/noise.wgsl` 43 to 49) declares seven bindings, all in
  group 0:
  - `P: Params`, uniform (0);
  - `T`, `XS`, `YS` and `ZS`, read-only storage (1 to 4);
  - `OUT`, read-write storage (5);
  - `G: Grid`, uniform (6).

  `OUT` is bounded by `arrayLength` (1950 and on).
- **A trial** through naga 29.0.2 with the design's map (the design's builder check, 2026-12-17) wrote the following:
  - `// language: metal2.1` as the first line;
  - `struct _mslBufferSizes { uint size2; uint size3; uint size4; uint size5; };`;
  - per binding, `<type> <name> [[buffer(n)]]`, such as `device type_4 const& XS [[buffer(2)]]`;
  - in every kernel, `constant _mslBufferSizes& _buffer_sizes [[buffer(7)]]`;
  - `kernel void <entry point>(`, with each WGSL name unchanged.
- **`hog_noise.shaders`** (`packages/python/hog-noise/src/hog_noise/shaders/__init__.py`):
  - `LANGUAGES = ("wgsl", "hlsl", "glsl", "spirv")` (25);
  - `_WHOLE` maps the whole-module languages to their file names (32).
  - `packages/python/hog-noise/tests/test_shaders.py`:
    - `test_an_unknown_language_names_the_known_ones` (40) uses `"metal"` as its unknown language and matches
      `wgsl, hlsl, glsl, spirv`;
    - `test_the_bindings_name_each_languages_slot` (93) checks each language's slot per binding.
- **The compile gate** is `apps/hog-noise-tools/src/hog_noise_tools/compile_shaders.py`:
  - `NEEDS` maps a language to its tools, and `find` looks on PATH (and in the Windows SDK for fxc and dxc).
  - `commands(language, tool, out)` lists the calls, which run in order.
  - It exits 0 when every call compiles, 1 when one fails, and 2 when a tool is missing.
  - Each tool's version is logged from `<tool> --version`.
- **The hosts.** `hog_noise_tools.hosts`:
  - `HOSTS` maps a host's name to the function that opens it. `BINDING_KINDS` lists the seven bindings in order.
    `workgroups(n)` is the README's dispatch.
  - `hosts/harness.py`'s `Harness(name, command, programs, tables)` speaks `apps/hog-noise-tools/hosts/frames.h`.
    `built(exe, sources, build)` refuses a missing or stale harness as unavailable, naming the build script.
  - `frames.h`'s init frame carries exactly five `(name, program)` pairs (`kEntryPoints`).
  - `hosts/vulkan.py` sends one module five times, once per entry point (`[spirv] * len(shaders.ENTRY_POINTS)`). It
    is the shape the Metal host copies.
  - `apps/hog-noise-tools/tests/hosts/test_hosts.py` runs every host in `HOSTS` (27) against the hog set within
    `vectors/tolerance/wgpu.json`.
- **The Rust gate.** `tests/test_rust_crate.py` runs `cargo fmt --check`, `clippy --all-targets -D warnings`, `test`
  and `test --release` from the root, on the whole workspace.
  - `CRATES = ("hog-noise", "hog-noise-c")` holds each crate's README, its `LICENSE` and `NOTICE` (byte for byte),
    `publish = false`, and its lint table (`LINT_TABLES`).
  - `Docs/standards/rust.md` asks for the following:
    - a crate under `packages/rust/<name>/`;
    - logic in functions the tests can call, with `main` that parses and dispatches;
    - `#![forbid(unsafe_code)]`;
    - every runtime dependency decided in a design: naga's is the design's MS1.
- **CI.**
  - `.github/workflows/ci.yml`'s `check` job installs the pinned toolchain (`rustup toolchain install`). It runs
    the tests with `HOG_NOISE_REQUIRE_CARGO=1` and caches no cargo files.
  - `.github/workflows/shaders.yml`'s `regenerate` job caches only `~/.naga`, the naga-cli install.
  - `.github/workflows/hosts.yml`'s `spirv-vulkan` job is the model for a host job: build the harness, then
    `pytest apps/hog-noise-tools/tests/hosts -rA -n 0` with `HOG_NOISE_REQUIRE_HOST` and `HOG_NOISE_HOST_TARGET`.

## What gets built

### The files

| File | Increment | Change |
| --- | --- | --- |
| `packages/rust/hog-noise-msl/` (`Cargo.toml`, `src/lib.rs`, `src/main.rs`, `tests/`, `README.md`, `LICENSE`, `NOTICE`) | 1 | New (S1, S2) |
| `Cargo.toml` (root) and `Cargo.lock` | 1 | The member, and naga's lock entries |
| `apps/hog-noise-tools/src/hog_noise_tools/emit_shaders.py` and its tests | 1 | S3 |
| `packages/python/hog-noise/src/hog_noise/shaders/__init__.py`, `test_shaders.py` | 1 | S4 |
| `packages/python/hog-noise/src/hog_noise/shaders/noise.metal`, `manifest.json` | 1 | Emitted by `make shaders` |
| `apps/hog-noise-tools/src/hog_noise_tools/compile_shaders.py` and its tests | 1 | S5 |
| `packages/python/hog-noise/src/hog_noise/shaders/README.md` | 1 and 2 | S6, S11 |
| `.github/workflows/shaders.yml`, `ci.yml` | 1 | S5, S7 |
| `tests/test_rust_crate.py`, `Docs/standards/rust.md` | 1 | S7 |
| `apps/hog-noise-tools/hosts/metal/` (`metal_host.mm`, `build.sh`), `.gitignore` | 2 | S8 |
| `apps/hog-noise-tools/src/hog_noise_tools/hosts/metal.py`, `hosts/__init__.py` | 2 | S9 |
| `apps/hog-noise-tools/tests/hosts/test_metal.py` | 2 | S10 |
| `.github/workflows/hosts.yml` | 2 | S10 |

### S1. The crate `hog-noise-msl`

`packages/rust/hog-noise-msl/Cargo.toml`:

- `name = "hog-noise-msl"`, `version = "0.1.0"`, `edition = "2024"`, `license = "MIT"`, `publish = false`.
- Its description: "Writes noise.wgsl as Metal Shading Language with a binding map, through naga's library".
- One runtime dependency:
  `naga = { version = "=29.0.2", default-features = false, features = ["wgsl-in", "msl-out"] }`.
- Its lint table is `hog-noise`'s.
- `lib.rs` and `main.rs` both carry `#![forbid(unsafe_code)]`.

**`src/lib.rs`**, the logic:

- `pub const NAGA_VERSION: &str = "29.0.2";`
- `pub const LANG_VERSION: (u8, u8) = (2, 1);`
- `pub fn translate(wgsl: &str) -> Result<String, Refusal>`. It does these steps in order, stopping at the first
  refusal:
  1. Parse with `naga::front::wgsl::parse_str`. A parse error gives `Refusal::Parse(message)`, with naga's message
     emitted against the source.
  2. Validate with `Validator::new(ValidationFlags::all(), msl::supported_capabilities())`. An error gives
     `Refusal::Invalid(message)`.
  3. Read the module's global variables in declaration order (`module.global_variables.iter()`), and stop at the
     first refusal:
     - **The group check.** A variable with a binding outside group 0 gives `Refusal::Group { name, group, binding }`,
       whether or not an entry point reads it. A variable with no name is named by its handle's index.
     - **The slot check.** A binding past 30 gives `Refusal::Slot { name, slot }`, since Metal has buffer slots 0 to
       30. The binding is converted to the `u8` slot with `u8::try_from`, so the refusal is the conversion's error
       path, with no `unwrap`.
     - **The sizes order.** naga names each sizes field `size<i>`, where `i` is the global's index in the module, not
       its binding. Each runtime-sized global, an `array` with no fixed length, must have an index equal to its
       binding. Otherwise the result is `Refusal::SizesOrder { name, index, binding }`. So `size<n>` always holds
       binding `n`'s length, and the README and the manifest can say so.

     Then, **the sizes slot** is the highest group-0 binding in the module plus 1, the same in every entry point. If
     it is past 30, the result is `Refusal::Slot { name: "the sizes buffer", slot }`.
  4. Build `Options`:
     - `lang_version: LANG_VERSION`;
     - `fake_missing_bindings: false`. The group check makes this a second guard, so no test can tell it from `true`.
       It stays `false` so that a binding the checks miss is refused (step 6) and not written as a placeholder;
     - for each entry point, `EntryPointResources`, with every group-0 binding `n` mapped to
       `BindTarget { buffer: Some(n), ..Default::default() }` and `sizes_buffer: Some(the sizes slot)`;
     - every other field at `Default::default()`.

     `PipelineOptions` is also its default.
  5. `naga::back::msl::write_string`. An `Err` gives `Refusal::Write(message)`.
  6. Check the `TranslationInfo`:
     - every element of `entry_point_names` must be `Ok`, or the result is
       `Refusal::EntryPoint { name, message }`, naming the first failing entry point and its error;
     - its length must equal the module's entry point count, or the result is
       `Refusal::Count { expected, written }`. naga 29.0.2 always records one entry per entry point
       (`writer.rs` 7026 and 7030), so only `check_translation` (S2.5) reaches this; it guards a later naga.
  7. Return the text.
- `Refusal` is an enum, and implements `std::error::Error`. Its `Display` starts with one line that names the refusal
  and what it names. `Parse` and `Invalid` follow that line with naga's own report, from `emit_to_string` against the
  source, which can run to several lines.

**`src/main.rs`** parses and dispatches. Usage is `hog-noise-msl <input.wgsl> <output.metal>`, or
`hog-noise-msl --version`.

- `--version` prints `hog-noise-msl <CARGO_PKG_VERSION> naga <NAGA_VERSION>`, so its last word is the pin, as
  `check_naga` reads naga-cli's. It exits 0.
- Wrong arguments print the usage to stderr and exit 2.
- Otherwise it reads the input as UTF-8 and calls `translate`.
  - On success, it writes the output whole and exits 0.
  - On a refusal, or on an input it cannot read, it prints `hog-noise-msl: <message>` to stderr, writes nothing, and
    exits 1.
- The output is written only after `translate` returns, so a refusal never leaves a partial file. A write failure
  exits 1, naming the path.
- `print_stdout` and `print_stderr` are allowed only on `main`'s two printing functions, each with an `#[expect]`
  that gives its reason: they are the binary's output.

### S2. The crate's tests (`packages/rust/hog-noise-msl/tests/`)

Each is seen to fail before the code that passes it.

1. **Two bindings and `arrayLength`.** A small WGSL with a uniform at binding 0, a read-write `array<f32>` at
   binding 1 and `arrayLength` on it comes out as follows:
   - `[[buffer(0)]]` and `[[buffer(1)]]` on the two;
   - `_buffer_sizes [[buffer(2)]]`;
   - no `[[user(`;
   - a first line of `// language: metal2.1`.
2. **A group-1 binding** that an entry point reads gives `Refusal::Group`, naming it. So does one that no entry
   point reads.
3. **Binding 31** gives `Refusal::Slot`, naming it. Binding 30 gives `Refusal::Slot` naming the sizes buffer, since its
   sizes slot would be 31. A runtime-sized array declared second but bound at 0 gives `Refusal::SizesOrder`.
4. **A parse error** gives `Refusal::Parse`, and an invalid module (a type error) gives `Refusal::Invalid`.
5. **The omission check.** It is tested through a function `check_translation(entry_points: usize, names:
   &[Result<String, E>])`, which `translate` calls, so that both refusals are reachable without a WGSL naga would
   omit. An `Err` gives `Refusal::EntryPoint`, and a short list gives `Refusal::Count`.
6. **Seven bindings in the shipped shader's shape.** An inline WGSL declares globals in the same order and of the
   same kinds as `noise.wgsl`: uniforms at 0 and 6, read-only arrays at 1 to 4 and a read-write array at 5. It has
   two entry points, one reading every binding and one reading 0, 1, 5 and 6. It comes out as follows:
   - every kernel's `[[buffer(n)]]` slots are distinct;
   - `_buffer_sizes` is at `[[buffer(7)]]` in both.

   `noise.wgsl` itself is not read: [rust.md](../../standards/rust.md) says a crate never reaches into another
   member's files. The shipped `noise.metal` is held to the same in Python (S4).
7. **The pin.** `NAGA_VERSION` equals the `naga` package's version in the workspace's `Cargo.lock`, which is read from
   `CARGO_MANIFEST_DIR/../../../Cargo.lock` as text. The parse is by hand, with no TOML dependency: the line
   `version = "…"` that follows `name = "naga"` inside a `[[package]]` block. The tie from `Cargo.lock` to
   `naga-version.txt` is a Python test (S7).
8. **The binary**, run with `std::process::Command` on `env!("CARGO_BIN_EXE_hog-noise-msl")`, with no new dev-dependency.
   - `--version`'s last word is `NAGA_VERSION`.
   - No arguments exits 2.
   - A refusal exits 1, with stderr starting `hog-noise-msl: `, and the output path not created.

### S3. `emit_shaders` runs the emitter

In `hog_noise_tools.emit_shaders`:

- `MSL_ENV = "HOG_NOISE_MSL"`.
- `default_msl()` returns `[os.environ[MSL_ENV]]` if set, else
  `["cargo", "run", "--locked", "--release", "-q", "-p", "hog-noise-msl", "--"]`.
- `check_msl(msl, pin)` mirrors `check_naga`. It runs `[*msl, "--version"]` with `cwd=REPO_ROOT`, and refuses with
  `EmitError` in each of these cases:
  - it cannot start; the message names the command and says to install Rust (`rustup`) or set `HOG_NOISE_MSL`;
  - it exits non-zero; the message carries its stderr's first 400 characters;
  - it prints no version;
  - its last word is not the pin; the message names both versions.

  Its call uses `BUILD_TIMEOUT = 1800`, not `TIMEOUT`, because a cold `cargo run --release` builds naga first.
- `emit(naga, dest=DEST, pin=None, msl=None)`: `msl=None` means `default_msl()`. naga is checked first, then the
  MSL emitter, and both are checked before
  anything is built.
- `build(naga, pin, folder, msl)` runs naga's jobs as now. It then runs `[*msl, str(WGSL), str(folder /
  "noise.metal")]` with `cwd=REPO_ROOT` and `BUILD_TIMEOUT`.
  - A non-zero exit, an empty output or a missing output is an `EmitError`, as for naga.
  - The file is made LF and hashed as text.
  - Its manifest `command` is `hog-noise-msl noise.wgsl noise.metal`.
- `expected_files()` includes `noise.metal`.
- **The manifest's Metal rows**, read from the emitted `noise.metal` by `msl_bindings(text, declared)` and
  `msl_facts(text)`. Each refuses with `EmitError` on what it cannot find, so nothing is written (ledger P-13):
  - **Per binding**, `"msl": {"buffer": n}`, read from every `\b<name>\s*\[\[buffer\((\d+)\)\]\]`. A binding found
    in no kernel is refused, and so is one found at two different slots.
  - **`"msl"` at the top**, `{"lang_version", "sizes_buffer": {"buffer", "fields"}, "entry_points"}`. It sits beside
    `"naga"`; the manifest is written with `sort_keys`, so its place follows. The manifest's `"naga"` stays the pin
    both tools are built from, and no separate `hog-noise-msl` version is recorded. The block's parts:
    - `lang_version` comes from the first line, `// language: metal<major>.<minor>`;
    - `fields` come from the `uint` members of `struct _mslBufferSizes`, in order, each as
      `{"field": "size<n>", "binding": n}`, with `n` read from the field's name. S1's sizes-order check makes `n`
      the binding;
    - `buffer` comes from `_buffer_sizes [[buffer(k)]]`, which must be the same `k` in every kernel;
    - `entry_points` maps each of `shaders.ENTRY_POINTS` to its `kernel void <name>(` function, which must exist.
  - **No clashes.** A kernel's parameter list runs from `kernel void <name>(` to the first `) {` after it. Within it,
    every `[[buffer(n)]]` must be distinct. A clash is refused, naming the kernel and the slot.
- `main` is unchanged: a refusal prints `emit-shaders: refused, nothing written: <reason>`.
- **Tests** in `test_emit_shaders.py`, each seen to fail first, with a fake MSL emitter script beside `fake_naga`. It
  prints a version, or writes a `noise.metal` holding the trial's shape for the fake WGSL bindings. It writes CRLF,
  as `FAKE` does, so that test 12 proves the conversion to LF. These are the tests:
  1. A wrong version refuses, and nothing is written.
  2. A version line with no version refuses.
  3. A missing emitter (a command that cannot start) refuses, and the message names `rustup` and `HOG_NOISE_MSL`.
  4. A non-zero exit refuses.
  5. An empty `noise.metal` refuses.
  6. A binding missing from `noise.metal` refuses.
  7. An entry point missing from `noise.metal` refuses.
  8. Two slots for one binding refuse.
  9. A clash inside one kernel refuses.
  10. Two different sizes slots refuse.
  11. A missing `// language:` line refuses.
  12. A successful run writes `noise.metal` LF, and its manifest has the `msl` rows and the top-level `msl` block.
  13. `default_msl()` returns `HOG_NOISE_MSL` when set, and the `cargo run` command when not.

  The existing tests pass the fake MSL emitter in, so they keep proving what they prove now.

### S4. `hog_noise.shaders` knows Metal

- `LANGUAGES = ("wgsl", "hlsl", "glsl", "spirv", "metal")`, and `_WHOLE` gains `"metal": "noise.metal"`.
  `source("metal")` returns `str`, as for HLSL.
- `test_an_unknown_language_names_the_known_ones` takes `"cuda"` in both calls, and its match becomes
  `wgsl, hlsl, glsl, spirv, metal`.
- `test_the_bindings_name_each_languages_slot` adds `r["msl"] == {"buffer": r["binding"]}` for every row. A new test
  holds the top-level `msl` block to the following:
  - `lang_version` is `"2.1"`;
  - `sizes_buffer` is `{"buffer": 7, "fields": [...]}`, with the four fields `size2` to `size5` holding bindings 2 to
    5;
  - each entry point maps to its own name.
- A new test reads the shipped `noise.metal`. It holds the following, with the parameter list as S3 bounds it:
  - no `[[user(`;
  - in every kernel, the slots are distinct and `_buffer_sizes` is at `[[buffer(7)]]`.

  This is the check on the real shader that the crate's tests do not make (S2.6).
- `test_every_emitted_file_matches_its_manifest_entry` hard-codes its expected set (`test_shaders.py` 73), and gains
  `"noise.metal"`. `test_every_language_and_entry_point_has_its_file` takes it in through `LANGUAGES`, with no change.
- No other change to the package: no Python API, `NoiseParams` or kernel argument change (LargeWorlds' ADR-016).

### S5. Apple's compiler

In `compile_shaders`:

- `NEEDS["metal"] = ("xcrun",)`.
- `METAL_STD = "macos-metal2.1"`, the standard that matches `LANG_VERSION`. A test holds
  `METAL_STD == f"macos-metal{shaders.manifest()['msl']['lang_version']}"`.
- `metal_tool() -> str | None` returns `find("xcrun")`, but only when
  `[xcrun, "-sdk", "macosx", "metal", "--version"]` exits 0; it returns None when either fails. Both `main` (below)
  and the Metal host (S9) use it, so the check is written once.
- `metal_commands(xcrun, source, air, lib)` returns the two calls, in order. The Metal host uses the same function
  (S9).
  - `[xcrun, "-sdk", "macosx", "metal", f"-std={METAL_STD}", "-Werror", "-c", source, "-o", air]`
  - `[xcrun, "-sdk", "macosx", "metallib", air, "-o", lib]`
- `commands("metal", ...)` is `metal_commands` on `shaders.path("metal")`, with `out.air` and `out.metallib` beside
  `out`.
- **The version check.** For `xcrun`, `main` uses `metal_tool()`, which runs
  `[xcrun, "-sdk", "macosx", "metal", "--version"]`, not `xcrun --version`, and logs that line as the version. A
  non-zero exit there is treated as the tool missing: exit 2, and the message says that the
  Metal toolchain is not installed and names `xcodebuild -downloadComponent MetalToolchain`.
- **Tests.** They run on any system, monkeypatching `c.subprocess.run` and `c.find`, as the `calls` fixture in
  `test_compile_shaders.py` does.
  - The commands for `metal` are the two above, in order.
  - A version call that fails gives exit 2, with the message naming `MetalToolchain`.
  - `metal_tool()` is None when `find` is None, and when the version call fails.
- **`shaders.yml` gains a `metal` job** on `macos-latest`. Its steps are checkout, `setup-uv`, `uv python install` and
  `uv sync --group dev`. Then two more steps run:
  - `xcrun -sdk macosx metal --version || xcodebuild -downloadComponent MetalToolchain`, then
    `xcrun -sdk macosx metal --version` again, so a toolchain that still fails stops the job here;
  - `uv run hog-noise-compile-shaders metal`.

### S6. The README, increment 1

`packages/python/hog-noise/src/hog_noise/shaders/README.md`:

- **The opening paragraph and the code sample** gain Metal (`shaders.source("metal")`).
- **The files table** gains the row
  `` `noise.metal` | Metal Shading Language 2.1, every entry point, written by the MSL emitter; compiles in Apple's
  `metal` ``. The paragraph *"Metal is not shipped…"* is replaced by one sentence: the MSL emitter writes it,
  because naga's command line cannot bind it.
- **The pin paragraph** says that two tools write the files: naga's command line, and `hog-noise-msl` built from the
  same naga version, with Rust's `cargo`.
- **The bindings table** gains an *MSL buffer* column, `[[buffer(n)]]` for binding `n`.
- **A new section, *Metal*.** A host can bind and dispatch from it alone:
  - Every kernel takes the bindings it reads at `[[buffer(n)]]`, and the sizes buffer at `[[buffer(7)]]`.
  - The sizes buffer is the manifest's `msl.sizes_buffer.fields`, each a `uint` holding the byte length of the
    buffer at the binding it names: bindings 2, 3, 4 and 5, in that order. It is in every kernel, and a kernel that
    does not read a binding ignores its entry, which a host fills with 0.
  - A kernel does not carry its workgroup size: dispatch threadgroups of `(64, 1, 1)`, counted as *Dispatch* says.
  - The function name for each entry point is the manifest's `msl.entry_points`.
- **Increment 1 adds no Metal host row** to *What is proven*. It adds one sentence: `noise.metal` compiles in Apple's
  `metal` and links in `metallib` on every push.

The glossary's *Emitted shader* row drops *"once its design is built"*.

### S7. The gate and CI, increment 1

- **The Rust gate.**
  - `tests/test_rust_crate.py`: `CRATES` gains `"hog-noise-msl"`, and `LINT_TABLES` gains its entry, which is
    `hog-noise`'s table.
  - `test_the_crate_has_no_runtime_dependency` stays on `hog-noise` alone.
  - A new test, `test_the_msl_emitters_naga_is_the_pin`, reads the root's `Cargo.lock` and
    `apps/hog-noise-tools/naga-version.txt`, and holds `naga`'s version in the first equal to the second. With S2.7,
    this ties the crate's constant to the pin, and no crate reads outside its own folder and the workspace's lock.
  - `Docs/standards/rust.md` names `hog-noise-msl` once, in *Layers*: a tool, not a port, whose one runtime
    dependency, naga, is the Metal design's MS1.
- **The cargo cache (MS11).** In `ci.yml`'s `check` job, before *Rust toolchain*, an `actions/cache@v6` step caches
  `~/.cargo/registry`, `~/.cargo/git` and `target`.
  - Its key is `cargo-${{ runner.os }}-${{ hashFiles('Cargo.lock', 'rust-toolchain.toml') }}`.
  - Its restore key is `cargo-${{ runner.os }}-`.
- **The `regenerate` job.** `shaders.yml`'s `regenerate` job gains the same cache and a `rustup toolchain install`
  step, both right after checkout and before *Build naga-cli*. It gains nothing else. Its *Emit* step
  (`uv run hog-noise-emit-shaders`) runs the MSL emitter through `cargo run`, so a hand-edited `noise.metal` fails
  *Nothing changed*.

### S8. The Metal harness (increment 2)

`apps/hog-noise-tools/hosts/metal/metal_host.mm`, Objective-C++ under ARC. It includes `../frames.h` and is written
from the README and `frames.h` alone. `build.sh` builds it:

```sh
clang++ -std=c++17 -fobjc-arc -O2 -Wall -Wextra -Werror -o "$here/metal_host" "$here/metal_host.mm" \
  -framework Metal -framework Foundation
```

`.gitignore` gains `apps/hog-noise-tools/hosts/metal/metal_host`.

- **Arguments.** `--api metal`, and nothing else. Any other is refused: status 1 with the message, then it ends, as
  the Vulkan harness refuses an unknown API.
- **The device** is `MTLCreateSystemDefaultDevice()`. With no device, status 2 says `no Metal device`.
- **The target line**, sent in the init reply, is `<device.name> (Metal)`.
- **Init.**
  - It reads the frames' five `(name, program)` pairs.
  - For each, it calls `newLibraryWithData:` on the program bytes and `newFunctionWithName:` on the name, then
    `newComputePipelineStateWithFunction:`.
  - Any failure is status 1, with Metal's message, naming the entry point.
  - It creates the tables buffer once.
- **A request.** Buffers use `MTLResourceStorageModeShared`.
  - The params are bound at 0 and the tables at 1.
  - The axes are bound at 2, 3 and 4, as many as the entry point reads. `OUT` is bound at 5, with
    `n * width * 4` bytes.
  - The Grid is bound at 6 for `sample_grid`.
  - A sizes buffer at 7 holds four `uint32`: the byte lengths of the buffers at 2 to 5, with 0 for one not bound.
  - It dispatches `dispatchThreadgroups:MTLSizeMake(groups_x, groups_y, 1)` with
    `threadsPerThreadgroup:MTLSizeMake(64, 1, 1)`, then commits and waits.
  - A command buffer that ends with an error is status 1, with its description.
  - It replies with `OUT`'s bytes.
- The frames' refusals and their loop are `frames.h`'s, unchanged.

### S9. `hog_noise_tools.hosts.metal` (increment 2)

- `NAME = "metal"`. `HARNESS_DIR = APP_ROOT / "hosts" / "metal"`. `SOURCE` is `metal_host.mm`, and `EXE` is
  `metal_host`.
- `harness()` raises `HostUnavailable` off macOS (`sys.platform != "darwin"`), saying that Metal needs macOS.
  Otherwise it returns `built(EXE, (SOURCE, FRAMES), HARNESS_DIR / "build.sh")`.
- `compile_metallib(source: str) -> bytes` writes the hashed source to a temporary folder and runs
  `compile_shaders.metal_commands`.
  - `compile_shaders.metal_tool()` returning None raises `HostUnavailable`.
  - A compile or link failure raises `RuntimeError`, with the tool's output: a finding, never a skip.
- `open_host()` checks the harness first, so a missing one skips before the compile. It then returns
  `Harness(NAME, [str(exe), "--api", "metal"], [lib] * len(shaders.ENTRY_POINTS), verified_tables())`, where
  `lib = compile_metallib(verified("metal"))`.
- `HOSTS` gains `"metal": "hog_noise_tools.hosts.metal"`.
- `verified("metal")` returns the text, as for HLSL. Its `language == "spirv"` branch is unchanged.

### S10. The host's tests and its CI job (increment 2)

`apps/hog-noise-tools/tests/hosts/test_metal.py` mirrors `test_vulkan.py`.

**On every system:**

1. Off macOS, the host is unavailable.
2. A harness that was never built is unavailable, naming `build.sh`.
3. A harness older than its source or `frames.h` is unavailable.
4. `compile_metallib` with no `xcrun` is unavailable.
5. `compile_metallib` with a failing `metal` raises `RuntimeError`, not a skip, with `subprocess.run` and `metal_tool` monkeypatched as in S5's tests.

**On macOS with the harness built,** these are skipped elsewhere:

1. Bytes that are not a `metallib` are an error, not a skip.
2. A library without the named function is an error that names it.
3. An unknown API is refused by the harness.
4. The harness ends when its input closes.

**The hog set** runs through `test_hosts.py`, which picks up `metal` from `HOSTS`.

**`hosts.yml` gains a `metal` job** on `macos-latest`, modelled on `spirv-vulkan`:

1. Checkout and Python 3.13.
2. The same pip install, editable.
3. S5's toolchain step.
4. `sh apps/hog-noise-tools/hosts/metal/build.sh`.
5. The test step, with `HOG_NOISE_REQUIRE_HOST: metal` and `HOG_NOISE_HOST_TARGET: Apple Paravirtual device`:
   `pytest apps/hog-noise-tools/tests/hosts -rA -n 0`.

`tests.yml`'s macOS leg is unchanged. It requires only `spirv-naga`, so `metal` skips there unbuilt.

### S11. The README and records, increment 2

- **The README's *What is proven* table** gains the row
  `` `noise.metal` | Apple's `metal` and `metallib`, loaded with `newLibraryWithData`, in an Objective-C++ harness | Apple's paravirtual GPU ``.
- **The README's last paragraph** says that the Metal harness opens the runner's paravirtual device alone.
- The glossary's *Host harness* row lists `metal` among the built hosts.
- The ticket lands with this increment.

### What the build found

Increment 1's build ([PR #127](https://github.com/HogJonny-AMZN/HogNoise/pull/127)) held to S1 to S7 but for these,
each recorded where it was found:

- **`check_translation` takes the entry point names** (the plan's P2), `&[&str]`, not a count: `Refusal::EntryPoint`
  names the entry point, and naga's `Err` holds none. `Count`'s `expected` is the slice's length.
- **S1's `u8::try_from` sentence is wrong.** That conversion accepts 31, so it cannot refuse binding 31. The explicit
  `binding > MAX_SLOT` check refuses (`MAX_SLOT = 30`), and the conversion stays after it, so no `as` cast truncates; its
  error path cannot be reached.
- **The sizes order follows naga's rule, not S1's words.** naga gives a sizes field to a global that is a runtime-sized
  array, and also to a struct whose last member is one (`needs_array_length`, `back/msl/writer.rs` 603). The check
  uses the same rule, so `size<n>` holds binding `n`'s length for both. `noise.wgsl` has only the first kind.
- **naga renames an entry point that Metal reserves**: a WGSL `fn main` is written as another name. The shipped entry
  points keep their names, which `msl.entry_points` records and the S4 test holds; the crate's tests name theirs `run`.
- **`.gitattributes` gains `*.metal text eol=lf`** (the plan's P5), which this spec missed.
- **The `regenerate` job's cache has its own key** (the plan's P6), `cargo-emit-<os>-<hash>`, so the check job and it
  do not save one another's `target`.
- **The binary's error paths** (the plan's P7): beyond S2.8's three, a missing input, an input that is not UTF-8 and an
  output in a missing folder each exit 1 naming the path, with nothing created. S3 gains one test beyond its thirteen:
  `check_msl` refuses a `--version` call that exits non-zero, which the fake emitter cannot reach.
- **The runner's toolchain.** `macos-latest` is the macOS 26 arm64 image (`20261207.0551.1`), with Xcode 26.6 its
  default; its readme lists no Metal toolchain, so the `metal` job's download step may run. The job's first run, on
  the pull request, found it installed: Apple metal 32023.883 (`metalfe-32023.883`). The job has a 15-minute limit,
  so a stalled download cannot hold a macOS runner.
- **`-Werror` met naga's unused module constants**, as the fourth open risk foresaw. The first `metal` job failed on
  five `-Wunused-const-variable` errors (`FRACTAL_PING_PONG`, `CELL_DIST_EUCLIDEAN_SQ`, `TRANSFORM_NONE`,
  `WARP_BASIC_GRID`, `WARP_INDEPENDENT`): naga writes every WGSL module constant, read by a kernel or not, and no S1
  option reaches that. S5's `-Werror` stands; the compile adds `-Wno-unused-const-variable`, so only that one warning
  passes (the coordinator's decision, a two-way door). No standard was deprecated.
- **Apple's two calls are a chain.** After the failed compile, `metallib` ran on the `.air` that was never written and
  failed too, and one failure was counted twice ("2 of 2 failed"). A failed call in Metal's chain now skips the rest,
  each skip logged; HLSL's twenty calls are independent and each still runs.
- **The README's *What is proven*** said "All three also run"; with `noise.metal` beside them, it says naga's three.

Increment 2's build ([PR #129](https://github.com/HogJonny-AMZN/HogNoise/pull/129)) held to S8 to S11 but for these:

- **Three CI round trips, each planned:** the stub, the real harness, and the mutation with its revert. The real
  harness passed on its first run. The runner was `macos-26-arm64` (`20261215.0569.1`), with Apple metal 32023.883,
  and its device `Apple Paravirtual device`.
- **Neither Metal risk bit.** `newLibraryWithData` loaded the offline `metallib` with no deployment-target trouble, so
  `newLibraryWithSource` was not needed; and `metal`'s default fast math kept every hog case within
  `vectors/tolerance/wgpu.json`. The harness compiled clean under `-Werror`.
- **The plan's list of stub outcomes left out `test_frames.py`'s `metal` cases**, which pass on the stub: they check
  refusals and shapes, not values. The stub's run failed the plan's four and nothing else.
- **`test_spirv_naga_is_the_wgpu_rung_bit_for_bit` has no `metal` row.** It is `spirv-naga`'s alone, not parametrized
  over the hosts, so the plan's "skips" was wrong.
- **A finished command buffer is the success test.** The harness refuses any status but `Completed` after
  `waitUntilCompleted`, not only `Error`, so a buffer that ends some other way is never read as output.
- **Every buffer is made before the command buffer and its encoder.** A failed allocation then never leaves an
  encoder open without `endEncoding`. Each `@autoreleasepool` catches inside and throws after the pool drains, so no
  exception crosses it.
- **The `metal` job's limit is 20 minutes**, where S10 set none: the toolchain download and a stalled device cannot hold
  a macOS runner.
- **`test_metal.py`'s four macOS tests landed with the first five**, in the module's commit, skipping off macOS, where
  the plan put them with the harness.
- **The deliberate review added four tests beyond S10's nine.** On every system: `compile_metallib`'s timeout, its exit 0
  with no output, and the chain that skips `metallib` after a failed `metal`. On macOS: P3's negative control,
  `sample_points_3d` capped by `[[max_total_threads_per_threadgroup(32)]]` and refused naming it, which passed on the
  runner. The module's missing-toolchain message is the compile gate's own `METAL_TOOLCHAIN`.

## Acceptance

Increment 1 is done when all of the following hold:

- `cargo test -p hog-noise-msl` passes every case of S2's eight items, and the gate's `tests/test_rust_crate.py` passes with the
  crate in `CRATES`.
- `make shaders`, with Rust and the pinned naga-cli, writes `noise.metal` and a manifest with the `msl` rows. A second
  run changes nothing.
- S3's thirteen tests and S4's tests pass, and so does the whole gate, `make check`.
- On the pull request, CI's `regenerate` job passes with `noise.metal` in it, and the `metal` job compiles and links
  it.

Increment 2 is done when all of the following hold:

- S10's tests pass on every system (macOS-only ones skipped with a reason).
- The hosts workflow's `metal` job runs all five entry points on the Apple Paravirtual device. Every hog case passes
  within `vectors/tolerance/wgpu.json`, with `-rA` showing `metal` passed and not skipped.

## Not in this

- **The shader move:** [ADR-2026-12-17](../../decisions/ADR-2026-12-17-the-shader-move-waits-for-the-rust-gpu-host.md).
- **HLSL, GLSL and SPIR-V through the Rust emitter** (the design's *Out of scope*).
- **Argument buffers, iOS, a hardware Mac, and a Metal rung in Python.**

## Decisions

| # | Decision | Why |
| --- | --- | --- |
| S1 | The refusals as a `Refusal` enum, with the group check on every binding, used or not | A binding outside group 0 is a WGSL change a host must hear of, even before an entry point reads it |
| S1 | Slots past 30 refused | Metal has 31 buffer slots; naga would write an index Metal rejects at compile time, far from the cause |
| S2 | The omission check as its own function, tested directly | S1's group check refuses every case known to make naga omit an entry point (a group-1 binding read by one validates, and naga omits it) before naga runs, so only a direct test reaches the check |
| S3 | The Metal facts read from the emitted text, the same as the HLSL registers | A naga change shows in the manifest's diff (MS5) |
| S5 | `-Werror` on Apple's compiler | A warning in generated code is a naga or WGSL change to look at, as FXC's and DXC's are |
| S5 | The version check runs `metal --version` through `xcrun` | A missing Metal toolchain is then a missing tool (exit 2) and not a compile failure (exit 1) |
| S8 | Shared storage for every buffer | The paravirtual device and Apple silicon share memory; no blit is needed to read `OUT` |

## Open risks

- **The Metal toolchain on the runner.** If `xcodebuild -downloadComponent MetalToolchain` is unavailable or slow on
  `macos-latest`, the first `metal` job says so. The plan's first CI task reads the runner image's Xcode before
  anything depends on it.
- **The paravirtual device and `newLibraryWithData`.** A library compiled offline for macOS loads on the runner's
  device in principle, but nobody here can try it. The first increment-2 run settles it. If it fails,
  `newLibraryWithSource` is the fallback, and that is a change to this spec.
- **Cold builds.** The first run of each cache key pays about 45 s per naga build.
- **`-Werror` and `-std=macos-metal2.1` on current Xcode.** naga's generated code may warn, and a current Xcode may
  warn that the standard is deprecated. Nobody here can check either without a Mac. If the first `metal` job warns,
  the warning is read before anything else is done. A warning from naga's output is fixed through S1's options where
  an option reaches it. A deprecation is fixed by raising `LANG_VERSION` and `METAL_STD` together, which the S5 test
  holds level. Dropping `-Werror` is a change to this spec, with its reason (the author's call).
- **Untested harness paths.** S8's "no Metal device" (status 2) and a command buffer error (status 1) cannot be
  produced on the runner. Both are written by reading, like the Vulkan harness's equivalents.

## Cost

- **Increment 1:** 1.5 d. The crate and its tests take 0.5 d, the emitter, the manifest and `shaders` 0.5 d, and
  Apple's compiler, CI and the README 0.5 d.
- **Increment 2:** 1 d. The harness takes 0.5 d, and the module, its tests and the job 0.5 d, with CI round trips
  that this machine cannot shorten.

## Terms introduced

None beyond the design's **MSL emitter** and **Sizes buffer**, already in the glossary.
