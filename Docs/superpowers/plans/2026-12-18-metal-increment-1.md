# Metal, increment 1: the MSL emitter and `noise.metal`: the plan

**Status:** Accepted 2026-12-18 by the owner's merge of [PR #125](https://github.com/HogJonny-AMZN/HogNoise/pull/125) (`1765c62`, 03:54 UTC), P1 to P7 as written; built by the builder session and landed in [PR #127](https://github.com/HogJonny-AMZN/HogNoise/pull/127) (`937b887`). Proposed the same day. Written from [the spec](../specs/2026-12-17-metal-shaders.md), Accepted 2026-12-18 by
the owner's merge of [PR #124](https://github.com/HogJonny-AMZN/HogNoise/pull/124) (`4fe2522`, 02:18 UTC), S1 to S11.
Its increment 1 is S1 to S7. The spec rests on [the design](../../design/2026-12-17-metal-shaders.md), Accepted
2026-12-17 in [PR #123](https://github.com/HogJonny-AMZN/HogNoise/pull/123), MS1 to MS12. P1 to P7 below are
recommendations, and a merge of this plan's pull request accepts them as written. The build ticks each step as it
lands.
**Board:** [`2026-12-11-metal-shaders`](../../plan/board/2026-12-11-metal-shaders.md)

**Goal:** a crate `packages/rust/hog-noise-msl` that writes `noise.metal` from `noise.wgsl` through naga 29.0.2's
library, with `[[buffer(n)]]` for binding `n` and the sizes buffer at `[[buffer(7)]]`. `make shaders` runs it, and the
manifest records its Metal rows. `hog_noise.shaders` serves `metal`. Apple's `metal` and `metallib` compile it on the
macOS runner, and CI's `regenerate` job holds it to the emitter.

**Who builds it:** the builder session, in its own worktree, on `feat/metal-emitter` from `main` after this plan's
merge. One pull request. Increment 2, the Metal host, is a later plan.

## Before you start

- Read [the spec](../specs/2026-12-17-metal-shaders.md) whole. S1 to S7 are the text the build is checked against.
  This plan copies their constraints where a task needs them. S8 to S11 are increment 2's.
- Read [rust.md](../../standards/rust.md) and the crate `packages/rust/hog-noise` as the pattern: its `Cargo.toml`
  lint table, `#[expect(..., reason = "...")]` and never `#[allow]`, and the root's `clippy.toml`, which lets `#[test]`
  functions unwrap and print while a helper outside one states its own `#[expect]`.
- Read the ledger's P-35 to P-40 in [failure-modes-project.md](../../standards/failure-modes-project.md):
  - no push without the full gate;
  - never write a file by a relative path from PowerShell's .NET calls (P-36);
  - read the GPU holds file before every full gate;
  - a must-fail test must tell failed, skipped and ran apart;
  - a mutation must be one the output can see;
  - never check out local `main` in the main checkout.
- **The pinned naga-cli.** `make shaders` needs it, and this machine's `naga` is 30.0.1. Install it once with
  `cargo install naga-cli --version 29.0.2 --locked --root <folder>`, about a minute. Then set
  `HOG_NOISE_NAGA=<folder>/bin/naga.exe` for every `make shaders` (testing-project.md, *The emitted shaders*).
- Test first in every task. Each new test must fail for the reason it names, not on a compile error, and in Python not
  on a missing name or argument (`AttributeError`, `TypeError`). Get there with stubs first. In Rust, a `translate`
  that returns `Ok(String::new())`. In Python, the new names and parameters, doing nothing: `emit` takes `msl` and
  ignores it, `metal_tool` returns None, and `METAL_STD = ""`. Then see each test fail, and make it pass.
- **Every commit is green.** Run `cargo fmt --check`, `cargo clippy --all-targets --locked -- -D warnings` and
  `cargo test --locked` in both profiles, from the root. The pre-commit hook runs the 8-stage gate, but not the Rust
  tests, so run them yourself before each commit.

## Files

As the spec's *The files* says, increment 1's rows, with these names fixed here so every task uses the same one:

- **`packages/rust/hog-noise-msl/src/lib.rs`**
  - The constants: `NAGA_VERSION`, `LANG_VERSION`, and `MAX_SLOT: u32 = 30`.
  - `pub fn translate(wgsl: &str) -> Result<String, Refusal>`.
  - `pub fn check_translation<E: std::fmt::Display>(entry_points: &[&str], names: &[Result<String, E>]) ->
    Result<(), Refusal>` (P2).
  - `pub enum Refusal`, with these variants:
    - `Parse(String)` and `Invalid(String)`, each holding naga's `emit_to_string(wgsl)` report;
    - `Group { name: String, group: u32, binding: u32 }`;
    - `Slot { name: String, slot: u32 }`;
    - `SizesOrder { name: String, index: usize, binding: u32 }`;
    - `Write(String)`;
    - `EntryPoint { name: String, message: String }`;
    - `Count { expected: usize, written: usize }`.
  - A global with no name is named `global #<index>`.
- **`src/main.rs`**: `fn run(args: &[String]) -> Result<Outcome, String>` holds the logic.
  - `Outcome` is `Version` or `Wrote`, and `Err` is the message.
  - `main` parses, calls `run`, and prints through `fn say(text: &str)` and `fn complain(text: &str)`, the two
    functions with an `#[expect(clippy::print_stdout / print_stderr, reason = "...")]`.
  - The exit codes are 0, 1 and 2, as S1 says.
- **The crate's tests**, one file per area (P3):
  - `tests/translate.rs` holds S2.1 to S2.6;
  - `tests/pin.rs` holds S2.7;
  - `tests/cli.rs` holds S2.8 and the binary's error paths.
- **`emit_shaders.py`**:
  - the constants `MSL_ENV`, `BUILD_TIMEOUT = 1800` and `METAL_FILE = "noise.metal"`;
  - `default_msl()` and `check_msl(msl, pin)`. `check_msl` logs `hog-noise-msl <version line> at <command>`, as
    `check_naga` logs its line;
  - `kernel_params(text, entry_point) -> str`, the parameter list as S3 bounds it, used by the next two;
  - `msl_bindings(text, declared) -> dict[int, int]`, mapping each binding to its slot;
  - `msl_facts(text) -> dict[str, Any]`, the top-level `msl` block.
- **`test_emit_shaders.py`**:
  - `FAKE_MSL` and `fake_msl(tmp_path, version="29.0.2", body=None, rc=0)`. `rc` is the exit of the writing call,
    S3's test 4; `--version` always exits 0, and `version=""` prints a line with no version, S3's test 2;
  - `metal_body(declared, **change) -> str`, the trial's shape, with one change per refusal test (P4).
- **`compile_shaders.py`**: `METAL_STD`, `metal_tool()` and `metal_commands(xcrun, source, air, lib)`. `metal_tool()`
  logs the `metal --version` line it ran, so `main` does not run it twice.

## Decisions

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| P1 | The order | The crate with the pin and the Rust gate's checks; `translate` and its refusals; the binary; `emit_shaders` against a fake; `hog_noise.shaders` with the real `noise.metal` emitted; Apple's compiler and its job; the cargo caches; the documents; close-out | Each task's tests fail for one reason. The drift tests change in the same task that emits the file they now expect, so no commit holds a manifest without its file | `emit_shaders` and `make shaders` first, with the crate a stub: a commit whose `noise.metal` is not what the real emitter writes |
| P2 | `check_translation`'s first argument | The module's entry point names, in order (`&[&str]`), not the spec's `entry_points: usize` | S1 asks that `Refusal::EntryPoint` name the failing entry point, and naga's `Err` holds none, so the names have to come in. `Count`'s `expected` is the slice's length | The count, with the refusal naming the entry point by its index |
| P3 | The crate's test files | `tests/translate.rs`, `tests/pin.rs`, `tests/cli.rs` | A failure names its area, and `cli.rs` alone needs the built binary | One `tests/msl.rs` |
| P4 | The fake MSL emitter | One script, `FAKE_MSL`. It prints `hog-noise-msl 0.1.0 naga <version>` for `--version`, or exits `rc`, or writes the `body` the test gives it, CRLF. `metal_body` builds that body from the trial's shape, with one change per refusal: a binding dropped, an entry point dropped, a second slot, a clash, two sizes slots, no `// language:` line | The trial's shape is written once, and each refusal test states only its one change | A fake with a flag per refusal, as `FAKE` has, which grows with every test |
| P5 | `.gitattributes` | It gains `*.metal text eol=lf`, beside `*.wgsl`, `*.hlsl` and `*.comp` | The spec missed it. Without it a Windows checkout has CRLF, and the manifest's text hash already allows for that, but `noise.metal` would be the one emitted text file that is not LF on every checkout | Leave it to `* text=auto` |
| P6 | The `regenerate` job's cache key | It gets its own prefix: `cargo-emit-${{ runner.os }}-${{ hashFiles('Cargo.lock', 'rust-toolchain.toml') }}`, restored from `cargo-emit-${{ runner.os }}-` | S7 gives `ci.yml`'s key and says "the same cache" for `regenerate`. Both jobs run on Linux, so the same key would let whichever finishes first save its `target`. `regenerate` builds one crate in release, so the check job would restore a cache that holds little it needs | One key for both, as S7 reads |
| P7 | The binary's error paths | Besides S2.8's three: an input that does not exist, and an input that is not UTF-8, each exit 1 naming the path. An output in a folder that does not exist also exits 1 naming the path, with nothing created | S1 states all three. testing.md's *Error paths* asks for a test of each, for code that reads the filesystem | S2.8's three alone |

## Tasks

### Task 1: the crate, its pin, and the Rust gate's checks (S1's `Cargo.toml`, S2.7, S7's Rust gate)

**Built** in `e1ddaab`: the five new gate checks failed first; `pin.rs` failed at `29.0.1`; the lock gained 21 packages,
the crate and the trial's 20; 67 passed with `HOG_NOISE_REQUIRE_CARGO=1`, none skipped.

- [x] `tests/test_rust_crate.py` first:
  - `CRATES` gains `"hog-noise-msl"`;
  - `LINT_TABLES` gains `"hog-noise-msl": (RUST_LINTS, CLIPPY_LINTS, ())`, which is `hog-noise`'s table;
  - `test_the_msl_emitters_naga_is_the_pin` reads the root's `Cargo.lock`, finds the `[[package]]` whose `name` is
    `naga`, and holds its `version` to `apps/hog-noise-tools/naga-version.txt`. Parse it with `tomllib`.
  - `test_the_crate_has_no_runtime_dependency` stays on `hog-noise` alone.
  - Run `uv run pytest tests/test_rust_crate.py -q`. It must fail on the parametrized crate checks naming
    `hog-noise-msl`, and on the pin test, because no `naga` is locked yet.
- [x] The crate:
  - The root `Cargo.toml`'s `members` gains `"packages/rust/hog-noise-msl"`.
  - `packages/rust/hog-noise-msl/Cargo.toml` is exactly as S1 says, with `hog-noise`'s lint table and its comment.
  - `LICENSE` and `NOTICE` are copied byte for byte from the root.
  - A first `README.md` gives its one line, and `src/lib.rs` has a crate doc, `#![forbid(unsafe_code)]`,
    `NAGA_VERSION` and `LANG_VERSION`.
  - `cargo build --locked` must refuse at first, because the lock lacks `naga`. Then
    `cargo build -p hog-noise-msl` writes the lock: 20 packages join it (the trial), naga 29.0.2 among them.
- [x] `tests/pin.rs` (S2.7), test first: seen to fail with `NAGA_VERSION` set to `"29.0.1"`, then pass at `"29.0.2"`.
- [x] `uv run pytest tests/test_rust_crate.py -q` with `HOG_NOISE_REQUIRE_CARGO=1`: every test passes, none skipped.
  Both profiles are green from the root.

### Task 2: `translate` and its refusals (S1's `lib.rs`, S2.1 to S2.6)

**Built** in `9ced4cb`: 10 of 11 tests failed on the stubs (the 11th is `check_translation`'s passing case); four
mutations (group, slot, sizes order, sizes slot) each failed their test. The sizes order follows naga's
`needs_array_length` (*What the build found*).

- [x] `tests/translate.rs` first, against a `translate` that returns `Ok(String::new())` and a `check_translation`
  that returns `Ok(())`. Every case below must fail on the stubs:
  - **S2.1:** a uniform at 0 and a read-write `array<f32>` at 1, with `arrayLength` on it. The output has
    `[[buffer(0)]]` and `[[buffer(1)]]`, `_buffer_sizes [[buffer(2)]]`, no `[[user(`, and `// language: metal2.1` as
    its first line.
  - **S2.2:** a group-1 binding gives `Refusal::Group`, naming it, both when an entry point reads it and when none
    does.
  - **S2.3:** each of these refuses, naming what it names:
    - binding 31 gives `Refusal::Slot`;
    - binding 30 gives `Refusal::Slot` naming `the sizes buffer`, at slot 31;
    - a runtime-sized array declared second but bound at 0 gives `Refusal::SizesOrder`.
  - **S2.4:** a WGSL that does not parse gives `Refusal::Parse`. A helper `fn f() -> f32 { return 1u; }` gives
    `Refusal::Invalid`: naga parses it, and validation refuses it (the check, against naga 29.0.2). Not every type
    error does: `let x: f32 = 1u;` is a parse error. Each message runs to more than one line: S1's line, then naga's
    report.
  - **S2.5:** with `Ok::<String, &str>("a".to_owned())` and `Err("bad")`, a list of `[Ok, Err]` against the names
    `["a", "b"]` gives `Refusal::EntryPoint { name: "b", .. }`. A list of `[Ok]` alone gives
    `Refusal::Count { expected: 2, written: 1 }`.
  - **S2.6:** the inline seven-binding WGSL, as S2.6 describes, with uniforms at 0 and 6, a fixed-size
    `array<f32, 2048>` at 1 as `noise.wgsl`'s `T` is, runtime-sized read-only arrays at 2 to 4, and a runtime-sized
    read-write array at 5. It has two entry points: one reads every binding, and one reads 0, 1, 5 and 6. In
    each kernel the slots are distinct, and `_buffer_sizes` is at `[[buffer(7)]]` in both. naga adds the sizes
    parameter to any kernel that reads a runtime-sized global (`writer.rs` 6950 to 6955), so both have it.
- [x] `translate` in S1's seven steps, in S1's order. The slot check is `binding > MAX_SLOT`. S1 says the refusal is
  `u8::try_from`'s error path, but that conversion accepts 31, so the explicit check refuses and the conversion then
  cannot fail. Keep the conversion, so no `as` cast truncates, and record S1's mistake for *What the build found*.
  Build `Options` with `fake_missing_bindings: false` and every other `Options`
  field at its default. Every `BindTarget` is `{ buffer: Some(n), ..Default::default() }`: naga 29.0.2's Metal writer
  never reads `mutable` (the trial).
- [x] `Refusal`'s `Display` is one line naming the refusal. `Parse` and `Invalid` follow it with naga's report. It
  implements `std::error::Error`.
- [x] The tests pass in both profiles, with clippy and fmt clean.

### Task 3: the binary (S1's `main.rs`, S2.8, P7)

**Built** in `b5ba208`: all seven `cli.rs` tests failed against a `main` that exited 0 and wrote nothing.

- [x] `tests/cli.rs` first, on `env!("CARGO_BIN_EXE_hog-noise-msl")`, with outputs in a fresh folder under
  `std::env::temp_dir()` that a `Drop` removes, as `hog-noise`'s `tests/harness.rs` does:
  - `--version` exits 0, and its last word is `NAGA_VERSION`;
  - no arguments exits 2, with the usage on stderr;
  - a refusal (a group-1 binding) exits 1, with stderr starting `hog-noise-msl:` and a space, and the output not created;
  - P7's three: a missing input, a non-UTF-8 input, and an output in a missing folder each exit 1, naming the path,
    with nothing created;
  - a good input exits 0 and writes what `translate` returns, byte for byte.
  - Each must fail against a `main` that exits 0 and writes nothing.
- [x] `main.rs` as the *Files* section says. It writes the output only after `translate` returns.
- [x] The tests pass in both profiles, and clippy shows no `print_stdout` or `print_stderr` outside `say` and
  `complain`.

### Task 4: `emit_shaders` runs the MSL emitter (S3, P4)

**Built** in `5f9491f`: the thirteen and the count change failed on the stubs; one test beyond them holds `check_msl`'s
non-zero `--version`, seen to fail with that check mutated away.

- [x] `test_emit_shaders.py` first: `FAKE_MSL`, `fake_msl` and `metal_body`, then S3's thirteen tests, in S3's
  order.
  - Every existing call to `e.emit` gains `msl=fake_msl(tmp_path)`, so the tests keep proving what they prove now.
  - `test_a_failure_while_replacing_...` changes its match to `replaced 1 of 10 \(noise\.hlsl\)`.
  - Test 3 passes `msl=[str(tmp_path / "no-such-msl")]`, and its match names `rustup` and `HOG_NOISE_MSL`.
  - Test 12 holds `noise.metal` free of `\r\n`, every manifest row's `"msl"` equal to `{"buffer": binding}`, and the
    top-level `msl` block equal to the block `metal_body`'s shape gives.
  - Test 13 uses `monkeypatch.setenv` and `delenv`.
  - Add the stubs ("Before you start"), then run the file. The thirteen must fail on their assertions or their
    `pytest.raises`, and the existing tests still pass.
- [x] `emit_shaders.py` as S3 says.
  - `check_msl` comes after `check_naga`, and both run before the build folder is made.
  - `build` runs the MSL emitter after naga's jobs, with `cwd=REPO_ROOT` and `BUILD_TIMEOUT`.
  - `bindings` adds `"msl": {"buffer": slot}` to each row from `msl_bindings`, and the manifest gains
    `"msl": msl_facts(text)`.
  - `expected_files()` adds `METAL_FILE`.
  - The module docstring and the Makefile's `shaders` help line name Metal.
- [x] `.gitattributes` gains `*.metal text eol=lf` under the shaders' comment (P5).
- [x] `uv run pytest apps/hog-noise-tools/tests/test_emit_shaders.py -q`: every test passes. The shipped shaders are
  not re-emitted in this task.

### Task 5: `hog_noise.shaders` knows Metal, and `noise.metal` is emitted (S4)

**Built** in `099bd0f`: six S4 checks failed first; `make shaders` wrote 10 files in 11.6 s (release build warm),
additions only, and a second run left every byte the same; the mutation failed both tests and `make shaders` restored
it.

- [x] `test_shaders.py` first, as S4 says:
  - the unknown-language test with `"cuda"` in both calls, matching `wgsl, hlsl, glsl, spirv, metal`;
  - the drift test's set gains `"noise.metal"`;
  - `test_the_bindings_name_each_languages_slot` gains the `msl` row check;
  - a new test holds the top-level `msl` block;
  - a new test reads the shipped `noise.metal`, bounding each kernel's parameter list as S3 does. The test writes the
    bound inline, because `hog_noise`'s tests do not import `hog_noise_tools`.
  - Run them. They must fail: the language is unknown, the manifest has no `msl`, and the file is missing.
- [x] `LANGUAGES` and `_WHOLE` as S4 says, and the module's docstring names Metal.
- [x] Run `HOG_NOISE_NAGA=<folder>/bin/naga.exe make shaders`. It writes `noise.metal`, and the manifest gains the
  `msl` rows and block. The first run builds the crate in release, about 35 s cold (the trial). A second run changes
  nothing: `git status --short` shows the same files after both runs.
- [x] **The mutation.** In the shipped `noise.metal`, change `sample_grid`'s `_buffer_sizes [[buffer(7)]]` to
  `[[buffer(6)]]`: `sample_grid` alone binds `G` at 6. The new shipped-file test must fail, naming the clash in
  `sample_grid`, and the drift test must fail, naming
  `noise.metal`. Then put it back with `make shaders`, not by hand, and both pass.
- [x] `uv run pytest packages/python/hog-noise/tests/test_shaders.py apps/hog-noise-tools/tests -q` passes.

### Task 6: Apple's compiler (S5)

**Built** in `c2c120c`: `macos-latest` is the macOS 26 arm64 image `20261207.0551.1`, default Xcode 26.6, no Metal
toolchain listed; the four tests failed on the stubs.

- [x] **The runner's toolchain**, before writing the job (the spec's first open risk). Read the
  [runner images](https://github.com/actions/runner-images) page for the image `macos-latest` points to now. Record
  three things in the pull request: the image, its default Xcode, and whether the Metal toolchain is listed as
  installed or as a separate component.
- [x] `test_compile_shaders.py` first, with the `calls` fixture's monkeypatching:
  - `metal`'s commands are S5's two, in order, on `shaders.path("metal")`, with `.air` and `.metallib` beside `out`;
  - a version call that exits non-zero gives exit 2, and stderr names `MetalToolchain`;
  - `metal_tool()` is None when `find` is None, and when the version call fails;
  - `METAL_STD == f"macos-metal{shaders.manifest()['msl']['lang_version']}"`.
  - With the stubs in place, they must fail on their assertions.
- [x] `compile_shaders.py` as S5 says. For `xcrun`, `main` calls `find("xcrun")` first:
  - not found keeps the existing "not found" message, exit 2;
  - found, then `metal_tool()` returning None gives S5's toolchain message, exit 2;
  - otherwise the version line is `metal_tool()`'s log, in place of `xcrun --version`.
  - The other tools keep their loop unchanged.
  - The usage lines in the docstring gain `metal`.
- [x] `shaders.yml` gains the `metal` job exactly as S5 says, with the name
  `Metal in Apple's metal and metallib (macOS)`.
- [x] `uv run pytest apps/hog-noise-tools/tests/test_compile_shaders.py -q` passes. The job's first run is on the pull
  request (Task 9).

### Task 7: the cargo caches (S7's CI, P6)

**Built** in `5182951`: both files read back through a YAML parser; `test_tooling.py` 110 passed.

- [x] `ci.yml`'s `check` job: before *Rust toolchain*, add an `actions/cache@v6` step on `~/.cargo/registry`,
  `~/.cargo/git` and `target`, with S7's key and restore key. Add a comment naming MS11.
- [x] `shaders.yml`'s `regenerate` job: right after checkout, add the same cache under P6's key, then a `rustup
  toolchain install` step, both before *Build naga-cli*. Nothing else changes in the job.
- [x] Read both files back against S7 and P6, the indentation included. Run
  `uv run pytest tests/test_tooling.py -q`: it reads `ci.yml`'s steps and commands line by line (`workflow_steps`,
  `workflow_commands` and the checkout checks), and must still pass. Nothing parses `shaders.yml`, so a mistake there
  first shows on the pull request, where Task 9 reads each job's cache step.

### Task 8: the documents (S6, and the standards)

**Built** in `d039a70`: the docs check passed.

- [x] The shaders' README, as S6 says: the opening and the sample, the files table's row and the sentence replacing
  *"Metal is not shipped…"*, the pin paragraph, the bindings table's *MSL buffer* column, the new *Metal* section, and
  the one sentence under *What is proven*. Do not add a host row.
- [x] The glossary's *Emitted shader* row (`Docs/glossary.md` 44) drops `once [its design](design/2026-12-17-metal-shaders.md) is built`,
  the link with it, and keeps "Metal through the *MSL emitter*".
- [x] `rust.md`'s *Layers* names `hog-noise-msl` once: a tool, not a port, whose one runtime dependency, naga, is the
  Metal design's MS1.
- [x] `testing-project.md`:
  - *The emitted shaders*' opening (34) says naga's HLSL, GLSL and SPIR-V and the MSL emitter's Metal. "Three things
    hold them" stays three: the `metal` job is a compile job;
  - its *The compile jobs* bullet gains the `metal` job;
  - its paragraph on regenerating locally adds that `make shaders` needs Rust's `cargo` too, for the MSL emitter,
    or `HOG_NOISE_MSL`;
  - *The Rust crate* says the workspace's three crates.
- [x] The crate's `README.md`: what it is, its usage line, its exit codes, and that `make shaders` runs it.
- [x] `uv run python tools/check.py --only docs` passes.

### Task 9: close-out

- [x] Read the GPU holds file. Run `make check`, unpiped: every stage passes, and `test_rust_crate.py` passes rather
  than skips. Record the tests stage's time. *(the full gate passed on the merge of main, `2d7e43e`; its times are in
  [PR #127](https://github.com/HogJonny-AMZN/HogNoise/pull/127))*
- [x] Push only with the owner's go in your own session (P-35). Then check CI: *(pushed with the owner's go in the
  builder's session; the first `metal` run failed on `-Wunused-const-variable` for five constants no kernel reads,
  and `metallib` then ran on the missing `.air`; `-Werror` stays with that one warning let through, and the chain stops
  at its first failure; the next run passed in 29 s)*
  - `regenerate` passes with `noise.metal` in it, and its *Emit* log shows `check_msl`'s line naming naga 29.0.2.
    `cargo run -q` prints no build lines, so quote the step's time instead;
  - the `metal` job compiles and links all five entry points. Quote its toolchain step's two lines in the pull
    request;
  - both `check` legs are green. Quote each leg's *Time against the limit* line and its cache step's result.
  If the `metal` job warns under `-Werror`, read the warning before anything else. Then follow the spec's fourth open
  risk: naga's options, or `LANG_VERSION` and `METAL_STD` raised together. Dropping `-Werror` is a spec change, and
  goes to the coordinator.
- [x] Tick this plan's steps with what each ran. Add the spec's new section *What the build found*: P2's signature,
  P5, P6, S1's `u8::try_from` sentence (Task 2), the toolchain the runner had, and anything else the build changed. Update the ticket's `State` and
  *Where it stopped*, the handoff and the journal. *(this task's four were ticked when the ticket landed, on
  2026-12-20)*
- [x] Open the pull request with [review-and-pr](../../../.agents/skills/review-and-pr/SKILL.md), its tier from
  `tools/review_policy.py tier`. Message the coordinator with its link and anything the spec got wrong. Never merge.
  After the merge, clean up: the worktree, the local and remote branch, and a prune.

## The trial

Run on 2026-12-18 against `4fe2522`:

- **The crate's build.** A skeleton `hog-noise-msl` with S1's dependency line (`default-features = false`, `wgsl-in`
  and `msl-out`) went into the workspace. It parsed, validated with `msl::supported_capabilities()`, wrote with
  `write_string`, and called `emit_to_string` on both error types.
  - The release build took 33.5 s cold, on rustc 1.98.1.
  - `Cargo.lock` gained 20 packages, naga 29.0.2 among them.
  - It was then removed.
- **naga 29.0.2's names**, read from its source:
  - `BindTarget`, `EntryPointResources { resources, immediates_buffer, sizes_buffer }`, `Options.lang_version`,
    `per_entry_point_map`, `fake_missing_bindings`, `TranslationInfo.entry_point_names`, and `write_string`
    (`back/msl/mod.rs` 114 to 835);
  - the sizes parameter goes to every kernel that reads a runtime-sized global (`writer.rs` 6950 to 6955);
  - the sizes are byte lengths, divided by the stride where `arrayLength` is read (`writer.rs` 1611);
  - `BindTarget.mutable` is read nowhere in the Metal writer.
- **The spec's map on the real shader**, from the design check's `specmap.metal`:
  - the seven bindings at `[[buffer(0)]]` to `[[buffer(6)]]`;
  - `// language: metal2.1`;
  - the fields `size2` to `size5`;
  - `_buffer_sizes [[buffer(7)]]` in all five kernels, which carry the WGSL's entry point names;
  - `sample_grid`'s parameter list ending at the first `) {`, with slots 0, 1, 5, 6 and 7.
- **The emitter today.** The pinned naga-cli 29.0.2 was installed (53 s), and `hog-noise-emit-shaders` was run with
  it on Windows. It wrote the 9 files with no change git can see; only the manifest's line endings differed from the
  CRLF checkout. So Task 5's diff will be `noise.metal` and the manifest's new rows alone.
- **Not run:**
  - Apple's `metal` and `metallib`, since there is no Mac here, so Task 6's job runs first on the pull request;
  - the cargo cache steps;
  - S3's regular expressions on the crate's own output, which the build sees first.

## Not covered

- Increment 2, S8 to S11: the harness, its module, its tests and the hosts workflow's job.
- The spec's *Not in this*: the shader move, the other languages through the Rust emitter, argument buffers, iOS, a
  hardware Mac, and a Metal rung in Python.
- Speed: nothing measured but the tests stage's time, CI's leg times and the cold build.

## Terms introduced

None. **MSL emitter** and **Sizes buffer** are already in the glossary, from the design.
