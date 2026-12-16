# The C interface and the C++ wrapper: the plan

**Status:** Accepted 2026-12-16 by the owner's merge of [PR #118](https://github.com/HogJonny-AMZN/HogNoise/pull/118) (`129f6b4`), P1 to P7 as written; built and landed in [PR #119](https://github.com/HogJonny-AMZN/HogNoise/pull/119). Written from [the spec](../specs/2026-12-16-a-c-interface.md) (Accepted 2026-12-16 by
the owner's merge of [PR #117](https://github.com/HogJonny-AMZN/HogNoise/pull/117), S1 to S12) and
[the design](../../design/2026-12-16-a-c-interface.md) (Accepted 2026-12-16, [PR #116](https://github.com/HogJonny-AMZN/HogNoise/pull/116),
CI1 to CI12). P1 to P7 below are recommendations; a merge of this plan's pull request, [PR #118](https://github.com/HogJonny-AMZN/HogNoise/pull/118), accepts them as written. The
build ticks each step as it lands.
**Board:** [`2026-12-11-a-c-interface`](../../plan/board/2026-12-11-a-c-interface.md)

**Goal:** a crate `packages/rust/hog-noise-c` exporting S1's C interface over `hog_noise::Sampler`, a generated header
held to its source, and a header-only C++ wrapper. All 456 hog cases pass bit for bit through a C driver and the C++
driver's two builds, in both profiles, from `cargo test`, so `make check` and CI's two `check` legs run them.

**Who builds it:** the builder session, in its own worktree, on `feat/c-interface` from `main` after this plan's merge.
One pull request.

## Before you start

- Read [the spec](../specs/2026-12-16-a-c-interface.md) whole. This plan copies its constraints where a task needs them,
  but the spec's S1 rules, S7 flags and S8 grammar are the text the build is checked against.
- Read [rust.md](../../standards/rust.md) and the existing crate `packages/rust/hog-noise` as the pattern: its
  `Cargo.toml` lint table, `#[expect(..., reason)]` and never `#[allow]`, and its harness `tests/common/mod.rs`.
- Read the ledger's P-35 to P-40 in [failure-modes-project.md](../../standards/failure-modes-project.md). No push
  without the full gate. Read the GPU holds file before every full gate. A must-fail test must tell failed, skipped and
  ran apart. A mutation must be one the output can see. Never check out local `main` in the main checkout.
- Test first in every task. See each new test fail for the reason it names, not on a compile error: a stub export
  that returns `HOG_NOISE_OK` and writes nothing, or a driver that writes zeros. Then make it pass.
- Every commit is green: `cargo fmt --check`, `cargo clippy --all-targets --locked -- -D warnings` and `cargo test
  --locked` in both profiles, from the repository's root. The pre-commit hook runs the 8-stage gate and does not run
  the Rust tests, so run them yourself before each commit.

## What the hog set needs

From `vectors/manifest.json` at `9dbb7a0` (*The trial*). There are 456 cases with `"set": "hog"`, every one compared
bit for bit (`compare.kind` is `points` for all 456). They map to S8's kinds by output, point set dims and whether the
point set has a `from` grid:

| Kind | Cases | The C call |
| --- | --- | --- |
| `points3` | 239 | `hog_noise_sample_points` |
| `points2` | 122 | `hog_noise_sample_points_2d` |
| `grid` | 4 | `hog_noise_sample_grid`; each `start [-64, -64, 1]`, `shape [128, 128, 1]`, `order "C"` |
| `warp3` | 18 | `hog_noise_warp_points` |
| `warp2` | 9 | `hog_noise_warp_points_2d` |
| `grad3` | 34 | `hog_noise_sample_points_with_gradient`; the file holds the gradient alone |
| `grad2` | 30 | `hog_noise_sample_points_with_gradient_2d`; likewise |

The parameter values are JSON integers (1,368), floats (6,018) and strings (3,648); there is no boolean. A JSON
integer goes to `set_int` even for a float field, since `from_fields` takes an `Int` there. That is the same rule as
`hog-noise`'s harness (`param_value`, `tests/common/mod.rs` 203-211), so the record is the one that harness builds.
The 326 `"set": "original"` cases are judged by rule in the Rust crate and are not run here.

## Files

As the spec's *The files*, with these names fixed here so every task uses the same one:

- **`src/error.rs`:**
  - `#[repr(C)] pub enum HogNoiseStatus { HogNoiseOk = 0, HogNoiseInvalid = 1, HogNoiseUnsupported = 2,
    HogNoiseNoGradient = 3, HogNoiseNullArgument = 4, HogNoiseBadLength = 5, HogNoisePanic = 6 }`.
  - `fn set_message(text: &str)`, which replaces an interior NUL with U+FFFD.
  - `fn guard(c_name: &'static str, body: impl FnOnce() -> Result<(), Refusal>) -> HogNoiseStatus`, which sets the
    message to `""` on `Ok`.
  - `guard_void(c_name, body)` and `guard_str(body) -> *const c_char`.
  - `pub(crate) struct Refusal { status: HogNoiseStatus, message: String }`, with
    `Refusal::null(c_name, argument)` and `Refusal::length(c_name, argument, what)` for S1's rule 1 and rule 2 texts,
    and `From` impls for `ParamsError`, `GradientError` and `LengthError`.
- **`src/params.rs`:** `pub struct HogNoiseParams { fields: Vec<(String, ParamValue)> }` and the five `hog_noise_params_*`
  exports.
- **`src/sampler.rs`:**
  - `pub struct HogNoiseSampler { inner: hog_noise::Sampler }` and the eight sampling exports.
  - `hog_noise_sampler_new`, `_free`, `hog_noise_last_error` and `hog_noise_version`.
  - `fn slice<'a, T>(c_name, argument, ptr: *const T, len: usize) -> Result<&'a [T], Refusal>` and `slice_mut`, which
    hold rule 1's null check and rule 2's `isize::MAX` byte bound in one place and give `&[]` for a length of 0.
- **`cbindgen.toml`'s `[export.rename]`:** `HogNoiseStatus` → `hog_noise_status`, `HogNoiseParams` → `hog_noise_params`,
  `HogNoiseSampler` → `hog_noise_sampler`.
- **`tests/common/mod.rs`:**
  - `pub fn hog_cases() -> Vec<HogCase>`, which reads the manifest with its sha256 checks.
  - `pub struct HogCase { id, kind: Kind, fields: Vec<(String, Field)>, axes: Vec<Vec<f32>>, grid: Option<Grid>,
    expected: Vec<f32> }`.
  - `pub fn write_batch(cases, dir, out_dir) -> PathBuf`.
- **`tests/drivers.rs`:** `fn compilers() -> (cc::Tool, cc::Tool)`, `fn probe(tool: &cc::Tool, dir: &Path) ->
  Result<(), String>`, `fn static_library() -> (PathBuf, Vec<String>)` and `fn build_driver(...)`.
- **The executables**, in `<target>/c-drivers/bin/`: `driver_c`, `driver_cpp17` and `driver_cpp20`, plus `.exe` on
  Windows.

## Decisions

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| P1 | The order | S2's `_into` calls; the crate's skeleton with the guards and the drift test; the record exports with `tests/records.rs`; the sampling exports with `tests/edges.rs`; the C driver; the C++ wrapper and its driver; `test_rust_crate.py`; the documents and the mutation; close-out | Each task's tests fail for one reason. The drift test arrives with the first export, so the header grows task by task and is never written in one go at the end | The header and drivers first, with every export a stub: one large commit that is not green until the last |
| P2 | The header across tasks | Each task that adds an export rewrites `include/hog_noise.h` with `HOG_NOISE_WRITE_HEADER=1 cargo test -p hog-noise-c --test header`, runs it again without the variable, and commits the header with the export | Every commit's drift test passes, and the diff of each export shows its C declaration beside it | One header commit at the end, with each earlier commit's drift test failing |
| P3 | The Rust names | `HogNoiseStatus`, `HogNoiseParams` and `HogNoiseSampler` in Rust, renamed by `[export.rename]`; variants `HogNoiseOk`... under `rename_variants = "ScreamingSnakeCase"` | The trial's spelling, which gives `HOG_NOISE_OK` and the opaque typedefs (spec, *Facts*). Rust's naming lints stay quiet | Rust types named `hog_noise_status`, each needing `#[expect(non_camel_case_types)]` |
| P4 | The probe's unit test | `cc::Build::new().compiler("hog-noise-no-such-compiler")` then `try_get_compiler()` gives a `Tool` with that path; `probe` on it returns `Err` whose text names the path and says how to install a compiler | The spec's S7 asks for the test; `cc::Tool` has no public constructor, and `Build::compiler` is the documented way to name one | A probe taking a bare path, which would not carry MSVC's environment from `get_envs()` |
| P5 | The files the drivers read and write | `<target>/c-drivers/cases/<n>-<axis>.f32` for case number `n`'s points (`n` its index among the 456); one batch file per build, `<target>/c-drivers/<build>.batch`, naming `<target>/c-drivers/out/<build>/<n>.f32` | Case ids hold `/` and `.`, so a number is the path. Three batches with three output folders let the three builds run one after another without sharing a file | Paths made from the ids, escaped |
| P6 | The edges' buffers past `isize::MAX` | A non-null dangling pointer (`NonNull::<f32>::dangling()`) with the huge `n`. Rule 2 refuses before anything is read, and that refusal is what the test proves | A real buffer that size cannot be allocated; a null pointer would be rule 1's refusal, not rule 2's | Skip the case, which leaves the `from_raw_parts` bound untested |
| P7 | The mutation | `hog_noise_sample_points` passing `ys` where `zs` goes, in `src/sampler.rs`. All 239 `points3` cases fail through all three builds. No `points3` point set has `ys == zs` (spec, *Facts*), so the swap shows in every output | The spec's S9 names it. It proves the drivers reach the export and compare what it writes, unlike a mutation inside `hog-noise`, which the Rust crate's own test already catches | A one-bit change to a constant, which P-39 warns can round away |

## Tasks

### Task 1: `hog-noise` gains the three `_into` calls (S2)

- [x] Test first, in `packages/rust/hog-noise/tests/sampler.rs`:
  - `sample_grid_into`, `warp_points_into` and `warp_points_2d_into` give the same bits as `sample_grid`,
    `warp_points` and `warp_points_2d` on one hog case of each.
  - Each refuses a wrong `out` length, leaves `out` untouched, and returns the `LengthError` the spec names:
    `("cells", product), ("out", out.len())` for the grid; the inputs and then `("out", out.len())` for the warps.
  - The tests fail on stubs that return `Ok(())` and write nothing, then pass.
  *Both failed on the stubs (the grid's output was all sentinel; the refusal test got `Ok`), then passed.*
- [x] One private function per call that fills a slice and cannot fail, shared by the `Vec` version and the `_into`
  call. The `Vec` versions keep their length checks first, and `tests/sampler.rs` 143-144 still passes unchanged.
  *`fill_grid`, `fill_warp3` and `fill_warp2`. The grid's product saturates, so a shape that overflows is refused.*
- [x] `cargo test --locked` and `--release` in `hog-noise`: every existing test passes. The hog set still reads
  `vectors: 782 cases: 507 pass, 0 fail, 275 advisory, 0 unsupported`. `forbid(unsafe_code)` stands. *As stated, in
  both profiles; clippy `-D warnings` and fmt clean.*

### Task 2: the crate, its errors, its guards and the drift test (S1's guards and message, S5, S6)

- [x] The root `Cargo.toml` gains the member. `.gitattributes` gains `*.h *.hpp *.c *.cpp text eol=lf`.
  `packages/rust/hog-noise-c/` gets:
  - `Cargo.toml`, as the spec's *The files* says, with the lint table S6 gives;
  - `build.rs` (S7.1);
  - `cbindgen.toml` (S5);
  - `LICENSE` and `NOTICE` copied byte for byte;
  - a first `README.md`;
  - `src/lib.rs` with a crate doc.
  `Cargo.lock` gains `cbindgen` 0.29.4 and `cc` 1.14.0. *Both, with their dependencies; `cmp` holds the copies to the
  root's.*
- [x] `src/error.rs`, test first: unit tests run `guard`, `guard_void` and `guard_str` over closures that panic, and get:
  - `HogNoisePanic` with the message `"<c_name>: panicked: <payload>"`;
  - a swallowed panic with the message set;
  - a static `""`.
  Further unit tests check that `set_message` turns an interior NUL into U+FFFD, and that `guard` sets `""` on success.
  Each fails on a stub guard that returns `HogNoiseOk` without catching. *All five failed on stubs that ran the body
  uncaught (a first stub that never ran the body let `guard_str`'s test pass, so it was redone), then passed. A sixth
  holds `Refusal::length`'s text to S1's example. Items the later exports use carry `#[cfg_attr(not(test),
  expect(dead_code, ...))]`, which fails as unfulfilled once they are used.*
- [x] `hog_noise_last_error` and `hog_noise_version`, the first exports, each under `guard_str`. `tests/header.rs`, as
  S5 says:
  - It builds the header with `cbindgen::Builder` from `cbindgen.toml` and compares it with `include/hog_noise.h` byte
    for byte.
  - On a difference it prints the first differing line of each and the rewrite command.
  - Under `HOG_NOISE_WRITE_HEADER=1` it writes the file and then fails.
  - Seen to fail with no header, then on a header with one character changed, then under the variable; pass after
    the rewrite. *Seen: no header ("cannot find the path"), the variable ("wrote ...: run the test again without"),
    `hog_noise_versio` ("first at line 31"), then a pass.*
- [x] Both profiles green from the root, `clippy -D warnings` included: every `unsafe` block has its `// SAFETY:`
  comment and every export its `# Safety` doc.

### Task 3: the record exports and `tests/records.rs` (S1's setters, S9, S10)

- [x] `tests/records.rs` first, as S9 says: every case of `spec/params.cases.json` through `hog_noise_params_new`, the
  setters and `hog_noise_sampler_new`, called from Rust through the `rlib`.
  - The mapping: a JSON integer goes to `set_int`, a non-integer number to `set_float`, a `nonfinite` field to
    `set_float` with its decoded value, and any other string to `set_str`.
  - `unknown_field` expects `HOG_NOISE_INVALID` from the setter, with `"<name>: unknown field"`.
  - The inexpressible list is `["bool_for_int"]`. The test prints the case it skips. It fails if the list names a case
    not in the file, or if the file has a boolean case the list does not name.
  - The test fails on stub exports that return `HogNoiseOk` throughout: every refused case then shows `OK`. *Seen:
    the 14 refused cases each "refused as ..., but OK", with `bool_for_int` skipped and named.*
- [x] `src/params.rs`: `hog_noise_params_new`, `_free` and the three setters.
  - Rule 1 comes first. The name is checked to be UTF-8 and in `hog_noise::params::FIELD_ORDER`, and `set_str`'s value
    to be UTF-8.
  - A failure is `HOG_NOISE_INVALID`, records nothing, and its message is `"<name>: unknown field"` or
    `"<name>: not UTF-8"`, with the name lossily decoded.
  - A name set again replaces its value in place.
- [x] `hog_noise_sampler_new` and `_free` in `src/sampler.rs`: the pairs go to `NoiseParams::from_fields`, then
  `Sampler::new`, and a `ParamsError` maps by its `kind` to `_INVALID` or `_UNSUPPORTED`. The header is rewritten (P2).
  *Rewritten; its declarations match S1's so far.*
- [x] The test passes with 55 cases run and `bool_for_int` named, in both profiles. *Both profiles; clippy and fmt clean.*

### Task 4: the sampling exports and `tests/edges.rs` (S1, S9)

- [x] `tests/edges.rs` first. Each check below is against S1's rules. Output buffers are filled with a sentinel
  (`f32::from_bits(0x7fc0_dead)`) first, and checked unchanged after every refusal:
  - **Null arguments:** every null argument of every call gives `HOG_NOISE_NULL_ARGUMENT`, and the message
    `"<C function>: <argument> is null"`.
  - **Zero length:** `n` of 0 with null buffers, on each point, gradient and warp call, gives `HOG_NOISE_OK`.
  - **Overflowing lengths**, each with dangling buffers (P6):
    - `n = usize::MAX / 3 + 1` on the 3D gradient and the 3D warp gives `HOG_NOISE_BAD_LENGTH`.
    - `n = isize::MAX as usize / 4 + 1` on `hog_noise_sample_points` gives `HOG_NOISE_BAD_LENGTH`.
  - **The grid:**
    - `out_len` one short and one long gives `HOG_NOISE_BAD_LENGTH`, the short one with the message
      `"hog_noise_sample_grid: out_len is <given>, the shape needs <product>"`.
    - A shape whose product overflows gives `HOG_NOISE_BAD_LENGTH`.
    - `start[0] = i64::MAX` with `shape[0] = 2` gives `HOG_NOISE_BAD_LENGTH`.
    - `start[0] = i64::MAX` with `shape[0] = 1` gives `HOG_NOISE_OK`.
  - **No gradient:** a gradient call on a configuration with none (white noise), at `n` of 3 and of 0, gives
    `HOG_NOISE_NO_GRADIENT`.
  - **A field set twice:** the sampler's bits equal those of a sampler built from the second value alone.
  - **The single point:** `hog_noise_sample` equals `Sampler::sample` at three points.
  - **The other calls:** both `_free(NULL)`s do nothing, and `hog_noise_version()` equals `env!("CARGO_PKG_VERSION")`.
  - **The message:**
    - A refusal sets it, and a success sets it to `""`.
    - `last_error` and `version` leave it unchanged.
    - It stays unchanged on this thread while another thread is refused and then succeeds.
  - **Threads:** one sampler read from eight threads at once over `scatter_3d` gives the single-threaded bits. A
    `const` assertion checks that `HogNoiseSampler: Send + Sync` and `HogNoiseParams: Send`.
  - These fail on stub sampling exports that return `HogNoiseOk` and write nothing. *On the stubs 8 of
    10 failed; zero length passes either way (OK is its answer), and the record calls' nulls are Task 3's. "Set twice"
    and "threads" first passed on the stubs, both sides sentinel, so each now also requires every point written.*
- [x] The eight sampling exports in `src/sampler.rs`, each in `guard` with its C name:
  - The checks run in S1's order: null, lengths, then the Rust call.
  - The slices come from `slice` and `slice_mut`.
  - The grid and warps call Task 1's `_into` calls.
  - `GradientError::NoGradient` maps to `_NO_GRADIENT`, and a `LengthError` after rule 2 maps to `_BAD_LENGTH`.
  - The header is rewritten (P2).
- [x] The tests pass in both profiles.

### Task 5: the C driver and the hog set (S7, S8)

- [x] `tests/common/mod.rs`:
  - `hog_cases()`: the manifest reader, rewritten from `hog-noise`'s, not imported. It checks each file's sha256 and
    keeps the 456 `hog` cases.
  - It fails naming any hog grid whose `order` is not `"C"`.
  - `write_batch`: S8's grammar, floats as the `f64`'s 16 lowercase hex digits, and the points as raw little-endian
    `f32` files (P5). It asserts no path it writes holds whitespace.
  - A unit test reads one batch line of each kind back.
- [x] `tests/drivers.rs`, test first:
  - **The compilers:** `compilers()` as S7.1 says, from `env!("HOG_NOISE_C_TARGET")` and `env!("HOG_NOISE_C_HOST")`.
  - **The probe:** `probe()` as S7.2 says, with P4's unit test, seen to fail with the naming message.
  - **The static library:** `static_library()` as S7.3 says, its command
    `$CARGO rustc -p hog-noise-c --lib --crate-type staticlib --locked --color never [--release] -- --print native-static-libs`
    with `CARGO_TARGET_DIR` set to `<target>/c-drivers`.
  - **The C driver** is built with S7.4's flags: `-std=c99 -pedantic-errors -Wall -Wextra -Werror` on gcc, and
    `/std:c11 /W4 /WX` on MSVC, `/MD`, with the linker options after `/link`.
  - **Reading the result:** the outputs are compared bit for bit with each case's expected values, and the failure
    message names each differing case by build. A driver that exits nonzero fails the test, with its stderr.
  - It fails first against a `driver.c` that writes zeros.
- [x] `tests/drivers/driver.c`:
  - Before the cases, it calls `hog_noise_version()`, `hog_noise_sample()` at one point, `hog_noise_last_error()` and
    both `_free(NULL)`s, so every name in S1 is used.
  - It reads the batch. For each case it builds the record with the setters, calls the kind's function, writes the
    output, and frees what it made.
  - On any status but OK it writes the case id, the status and the message to stderr and exits 2.
- [x] `cargo test -p hog-noise-c --test drivers`, then with `--release`: all 456 pass through `driver_c`.
  *Against a `driver.c` writing zeros: 0 of 456. The probe's test failed on a probe stubbed to
  succeed, then passed. Then 456 of 456 in debug and in release, at `/W4 /WX` on MSVC. A case's points are one file,
  `cases/<n>.f32`, its axes in turn, as S8.2's single `points` line needs, not P5's file per axis; in the pull
  request's Decisions.*

### Task 6: the C++ wrapper and its driver (S3, S4)

- [x] `tests/drivers/driver.cpp`, the wrapper's test, written first against a `hog_noise.hpp` that declares S3's API
  and whose methods return `Status::Ok` without calling C. It fails against that stub (its outputs are the sentinel).
  - It uses only `hog_noise.hpp`.
  - Under `HOG_NOISE_DRIVER_SPANS` it begins with `#ifndef __cpp_lib_span` / `#error`, and uses the span overloads for
    every call it makes.
  - It covers the same cases and before-case calls as the C driver.
- [x] `include/hog_noise.hpp`, as S3 says:
  - It is C++17, with `<version>` under `__has_include` and `<span>` under `__cpp_lib_span`.
  - It throws and catches nothing, and uses no `dynamic_cast` or `typeid`.
  - A method on an empty object passes the null handle to C.
  - A span overload whose sizes disagree calls nothing, and returns `Status::BadLength` with
    `"<method>: sizes differ: xs 4, ys 4, zs 3, out 4"`.
  - The integer and float setters are named apart.
- [x] `tests/drivers.rs` builds `driver_cpp17` and `driver_cpp20` with S7.4's flags:
  - on g++: `-std=c++17` and `-std=c++20`, with `-fno-exceptions -fno-rtti -Wall -Wextra -Werror`;
  - on MSVC: `/std:c++17` and `/std:c++20`, with `/Zc:__cplusplus /EHs-c- /GR- /D_HAS_EXCEPTIONS=0 /W4 /WX`;
  - the C++20 build adds `-DHOG_NOISE_DRIVER_SPANS`.
  The test then runs both builds over the hog set.
- [x] A check of the span overload's mismatch, in the C++20 build: before the cases, `driver.cpp` gives sizes 4, 4, 3
  and 4 and expects `BadLength` with that exact message and nothing written. The driver exits 3 if not, and the test
  fails naming that exit.
- [x] All 456 pass through all three builds, in both profiles.
  *Against the stub both C++ builds exited 4 at the before-case checks (a success left a message); with those checks
  skipped for one run, `driver_cpp17` gave 0 of 456, every value the sentinel. With the wrapper, 456 of 456 through
  all three, debug and release, at `/W4 /WX` with exceptions and RTTI off. The span message mutated (`sizes disagree`)
  made `driver_cpp20` exit 3, named by the test; reverted. The before-case checks also hold an empty `Params` and an
  empty `Sampler` to `NullArgument` from C.*

### Task 7: the gate's checks of both crates (S9)

- [x] `tests/test_rust_crate.py`, test first. Its crate checks run over both crates:
  - each crate's `README.md` exists;
  - `LICENSE` and `NOTICE` are byte for byte the root's;
  - `publish = false`;
  - there is no inner `#![allow]`.
- [x] Its lint check takes the crate's expected table:
  - `hog-noise` keeps `RUST_LINTS` and `CLIPPY_LINTS`.
  - `hog-noise-c` drops `unsafe_code`, which must be absent, and adds `unsafe_op_in_unsafe_fn = "deny"`, clippy's
    `undocumented_unsafe_blocks` and `missing_safety_doc`. `lint_findings`' parametrized test gains `hog-noise-c`'s
    good and missing cases.
- [x] The no-runtime-dependency check stays on `hog-noise`. A new check holds `hog-noise-c`'s runtime dependencies to
  `{"hog-noise": {"path": "../hog-noise"}}` and no `build-dependencies`. It fails on a manifest that adds `libc`.
- [x] Each new or changed test is seen to fail on a broken fixture, then pass. `uv run pytest tests/test_rust_crate.py`
  passes with `HOG_NOISE_REQUIRE_CARGO=1`, not skipped.
  *Broken fixtures in `hog-noise-c` (no README, NOTICE changed, `libc` added, `publish = true`, `unsafe_code` set, an
  inner `#![allow]`) failed the six crate checks; removing the "is set" and "is declared" checks failed four of the new
  parametrized cases. Then 60 passed with `HOG_NOISE_REQUIRE_CARGO=1`, none skipped, in 64 s.*

### Task 8: the documents and the mutation

- [x] The crate's `README.md`: what it is, how to build the static and the dynamic library, how to link on gcc and MSVC
  (the native libraries line), and the two drivers as examples. In the root `README.md`, line 126 gains the C
  interface beside the Rust crate.
- [x] rust.md, under *Structure*, gains one line naming `hog-noise-c` as the crate that allows `unsafe` and holds the
  one interior-mutable `static`, the thread-local message, with a link to the design's CI5 and CI6.
- [x] `Docs/standards/testing-project.md`'s *The Rust crate* names both crates, and gains one line: the Rust tests need
  a C and a C++ compiler where they run (CI11).
- [x] The mutation (P7): swap `ys` and `zs` in `hog_noise_sample_points` and run
  `cargo test --release -p hog-noise-c --test drivers`. Its result must name all 239 `points3` cases in each of the
  three builds, and no other case. Paste the failure count and the first failing line into the pull request. Revert
  by editing the line back, not from a copy (testing-project.md: a copy keeps the old time stamp). The test passes
  again.
- [x] `uv run python tools/check.py --only docs` passes.
  *The mutation, in release: `717 failures`, 239 in each build, the same 239 ids in all three, none from another
  kind; the first, `driver_c: hog/fnl/cellular_euclidean_cellvalue/grid_y0: 16099 of 16384 values differ, first at 0:
  -0.2866756, expected 0.15336284`. Edited back, then 456 of 456 through all three. The docs stage: 204 files, no drift.*

### Task 9: close-out

- [x] Read the GPU holds file. Run `make check`, unpiped: every stage passes, and `test_rust_crate.py` passes rather
  than skips. Record the tests stage's time.
  *No hold open. `All 9 stages passed at 7107730 (clean)`, `5090 passed, 2542 skipped`, the tests stage 134.29 s; no
  skip names the Rust test. Run again after the review's fixes, in the pull request.*
- [x] Check CI on both `check` legs: both are green, and each log shows `drivers` ran, and `header` passed on CI's
  fresh Windows checkout and on Linux (acceptance 4). Quote CI's
  `Time against the limit` step from each leg in the pull request. If it warns (80% of 25 minutes), say so and board a
  ticket to split the leg (acceptance 8).
  *At `7107730` every check passed. Both legs installed `cargo 1.98.1` with `HOG_NOISE_REQUIRE_CARGO: 1` and named no
  skip of the Rust test, so `drivers` and `header` ran on a fresh Windows checkout and on Linux: "this leg took 3.3 of
  its 25 minutes (13%)" on `ubuntu-latest`, "3.7 of its 25 minutes (15%)" on `windows-latest`. No warning, no ticket.
  The gcc and g++ flags passed at their first run.*
- [x] Tick this plan's steps with what each ran. Add the spec's new section *What the build found*, naming any gcc or
  g++ flag that failed on Linux and what changed. Update the ticket's `State`, the handoff and the journal.
  *None failed. The section also records the deliberate review's grid finding, rule 2's colon, and the case list.*
- [x] Open the pull request with [review-and-pr](../../../.agents/skills/review-and-pr/SKILL.md), its tier from
  `tools/review_policy.py tier`. Message the coordinator with its link and anything the spec got wrong. Never merge.
  After the merge, clean up: the worktree, the local and remote branch, and a prune.
  *Opened as [PR #119](https://github.com/HogJonny-AMZN/HogNoise/pull/119), tier `significant`; the deliberate review's
  round 1 failed and its fixes are in the pull request. The clean-up waits on the owner's merge.*

## The trial

Run on 2026-12-16 against `9dbb7a0`, with probes:

- **The hog set**, read from `vectors/manifest.json` by a script: 456 hog cases, split as *What the hog set needs*
  says, all compared bit for bit, with no boolean value. The four grids are all C order. 326 cases are originals.
- **The build mechanics**, rerun in the spec's throwaway crate (`cbindgen` 0.29.4, `cc` 1.14.0, rustc 1.98.1, MSVC
  14.44). A `build.rs` forwarding `TARGET` and `HOST` as `HOG_NOISE_C_TARGET` and `HOG_NOISE_C_HOST`, read with
  `env!` in the test, takes the place of the spec check's hard-coded triple.
  - `cargo test -p hog-noise-c --test drivers` built the static library with the nested `cargo rustc`, read
    `native-static-libs: kernel32.lib ntdll.lib userenv.lib ws2_32.lib dbghelp.lib /defaultlib:msvcrt`, and compiled,
    linked and ran a C driver and C++17 and C++20 drivers: all exited 0.
  - It passed in debug, 11 s warm, and in release, 32 s.
- **The names** read from the code: `hog_noise::params::FIELD_ORDER` (25 fields, `params.rs` 306), `ErrorKind::Invalid`
  and `Unsupported`, `ParamValue::{Int, Float, Str, Bool}`, `LengthError { lengths }` with its `Display`
  `"the slices differ in length: ..."` (`sampler.rs` 22-36), and `sample_grid`'s loop with `start[a] + i as i64`
  (364-377), which is why S1's rule 2 checks `start[a] + (shape[a] - 1)`.
- **Not run:** the gcc and g++ flags (no Linux here; CI's `ubuntu-latest` `check` leg is their first run, as the
  spec's *Open risks* says). No export was written: the trial crate's exports were the spec check's, over a stand-in
  sampler.

## Not covered

- The design's *Out of scope*: an Unreal plugin, prebuilt libraries and publishing, getters, in-place sampling,
  threads or SIMD inside a call, the GPU, and a Python rung.
- Issue [#106](https://github.com/HogJonny-AMZN/HogNoise/issues/106), `sample_grid`'s overflow at extreme starts in the
  Rust crate. The C interface refuses those starts before the call (S1 rule 2), and the Rust crate is unchanged here.
- Speed: nothing measured but the tests stage's time and CI's leg time.

## Terms introduced

**Case list**, added by the build: the drivers' input, `<build>.cases`, with S8.2's grammar (the glossary). No other beyond the design's **C interface** and **C++ wrapper**.
