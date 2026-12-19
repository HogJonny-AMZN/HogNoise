# Rust coding standards

**Status:** Living. HogNoise's own, written 2026-12-13 as [python.md](python.md) translated, section by section, for the
Rust crate at `packages/rust/hog-noise/`. Proposed to the template as a module beside `python-uv`
([ai-first-template #538](https://github.com/HogJonny-AMZN/ai-first-template/issues/538)). When the template adopts one,
this file becomes `rust-project.md` and keeps only what is HogNoise's own (*HogNoise's additions*).
**Read with:** [testing.md](testing.md) · [testing-project.md](testing-project.md) (*The Rust crate*) ·
[the Rust port's spec](../superpowers/specs/2026-12-12-rust-port.md) · [failure-modes-project.md](failure-modes-project.md)

**The rule for translating.** Where `python.md` states a principle (say what a function is for; "could not tell" is not
empty; no mutable module state), the Rust rule keeps it. Where it states a tool's setting (ruff's 120 columns, the
`_LOGGER` line), Rust takes its own community's default, so a Rust programmer's editor and habits agree with the
code.

`cargo fmt` is the formatter, at rustfmt's defaults: 100 columns, no `rustfmt.toml`. `cargo clippy` is the linter, with
`-D warnings`. The toolchain is pinned in `rust-toolchain.toml`, and every `cargo` call takes `--locked`.
`tests/test_rust_crate.py` runs `cargo fmt --check`, `cargo clippy --all-targets --locked -- -D warnings` and
`cargo test --locked` in both profiles from the gate's tests stage, so `make check` and CI's `check` job hold all of it.

## The module header

Every file starts with a `//!` doc comment, the module docstring's equivalent: one line saying what the module is for,
then more where the line is not enough, such as what it reads, what it writes and what it must not use. `lib.rs`'s
`//!` is the crate's, and names its contract.

```rust
//! The reference's 32-bit integer emulation, hashes and interpolation helpers (`scalar.py`'s first section).
//!
//! Integers are `i64` and reduced with [`wrap32`] at the places `scalar.py` reduces them.
```

There is no per-file metadata block. The version is `Cargo.toml`'s alone, and git is the record of who changed what and
when. There is no per-file logger either (*Errors and logging*).

## Imports

`use` paths are absolute within the crate (`crate::tables::GRADIENTS_2D`), never `super::super`. No glob imports
(`use x::*`), except a test module's `use super::*`. Group them standard library, external crates, then `crate`,
alphabetical within each group: `cargo fmt` sorts within a block, and the grouping is by hand, because rustfmt's
`group_imports` is not stable.

## Types, doc comments, paths

- **Doc comments on everything public**: `///` on each `pub` item, in Markdown. The first line is one sentence saying
  what the item is for; rustdoc shows it alone in lists. A private helper may have one line.
- **The sections stand in for reST's fields:** `# Errors` on every function that returns `Result`, saying when it
  fails; `# Panics` on any function that can panic, saying when; `# Examples` on the crate's entry points. An example is
  a doctest: `cargo test` compiles and runs it, so it cannot drift from the code.
- **Types carry meaning**: an enum, not an integer code or a string, for a closed set; a named struct, not a tuple, past
  two fields. `as` casts are allowed where a port mirrors a conversion of its reference.
- **Paths are `&Path` and `PathBuf`**, never `&str` for a path, with `std::path` joining. A `String` only at the
  boundary of an API that needs one.

## Data and config files

The same formats as `python.md`, for the same reasons:

- JSON for what code writes and reads back, through `serde_json` (a dev-dependency here).
- TOML only where Cargo owns it: `Cargo.toml`, `rust-toolchain.toml`.
- No YAML.

## Errors and logging

- **A library returns errors and never exits.** A fallible function returns `Result<T, E>`. `E` is a type of the
  crate's own that implements `std::error::Error` and `Display`, with a kind a caller can match on, such as
  `ParamsError`'s `kind` and `field`. Propagate with `?`.
- **No `unwrap()`, `expect()` or `panic!` in library code**, except where an invariant makes the failure impossible.
  Then the line says why (`expect("the table has 256 entries")`), and a `# Panics` section says so. Arithmetic that
  can overflow on an input the API accepts is written so it cannot: `wrapping_*`, `checked_*` or `saturating_*`, as
  the case needs.
- **"Could not tell" is never the empty value.** A function that may fail to find out returns `Option` or `Result`,
  never the empty `Vec` or `""` that also means "there are none". `python.md`'s exception stands: empty may stand for
  both where it is the safe answer for every caller and the doc comment says so.
- **Two-part messages, context then detail**: `format!("refused {field}: {detail}")`, with inline format arguments
  (`{field}`, not `"{}", field`). This is `python.md`'s f-string rule in Rust. No emoji or non-ASCII in error text.
- **A library crate does not log or print.** It has no logger, because logging would be a dependency (the `log` facade)
  and the caller owns the output. Its errors carry what a log would have said. A Rust binary, if one is ever added,
  logs as `python.md`'s *What a log is for* says. Taking a logging crate for it is a decision, made in its design.
- **No `todo!`, `unimplemented!` or `dbg!` merged.** A feature not yet built is refused through a `Result`, as the
  crate's gradient call refuses a configuration with no gradient (`GradientError::NoGradient`).

## Structure

- `#![forbid(unsafe_code)]` in every crate. A crate that needs `unsafe` is a decision with a design, not a line.
- No mutable global state: no `static mut`, and no interior-mutable `static`. Constants and `const fn`-built tables
  are fine.
- `hog-noise-c` is the one exception to both: it allows `unsafe`, for its C exports, and holds the one
  interior-mutable `static`, the thread-local message `hog_noise_last_error()` returns
  ([the C interface's design](../design/2026-12-16-a-c-interface.md), CI5 and CI6).
- A binary's logic lives in functions the tests can call; `main` parses and dispatches.
- A smoke run is an `examples/` file, run by `cargo run --example`, not code left in `main`.

## Layers

The workspace is the root `Cargo.toml`; each crate is a member under `packages/rust/<name>/`
([the layout ADR](../decisions/ADR-2026-12-11-a-layout-for-ports-in-many-languages.md), L3).

- A crate's public interface is what `lib.rs` declares `pub` or re-exports. Everything else is private or `pub(crate)`.
- A runtime dependency is a decision, not a convenience: the noise crate has none, and
  `tests/test_rust_crate.py` holds its `Cargo.toml` to that. `hog-noise-msl`, the *MSL emitter*, is a tool and not a
  port: its one runtime dependency, naga at the shaders' pin, is the Metal design's MS1
  ([the design](../design/2026-12-17-metal-shaders.md)). A dev-dependency is a reviewed change, since `Cargo.lock`
  is committed.
- A crate never reaches into another member's files. What crosses is the vectors and `spec/`, read through their own
  manifests.

## Tests

- **Unit tests beside the code**, in a `#[cfg(test)] mod tests` at the end of the file. **Behaviour across the
  crate's interface** goes in `tests/`, with shared helpers in `tests/common/mod.rs`. **Examples** are doctests.
- Test first, as [testing.md](testing.md) says: each test is seen to fail on a wrong value, not only on a compile
  error.
- A test that code fails, where that code can also skip or return early, tells the outcomes apart (ledger P-37).
- Tests may `unwrap()`, `expect()` and print, since a panic in a test is its failure. `clippy.toml` allows them in
  `#[test]` functions. A helper in `tests/` outside one states its own `#[expect(..., reason = "...")]`.

## The lints

Held in the crate's `Cargo.toml` (a `[lints]` table) and the root's `clippy.toml`, and run by the gate with
`-D warnings`:

| Lint | What it holds |
| --- | --- |
| `unsafe_code = "forbid"` | *Structure* |
| `missing_docs` | Every public item documented |
| `clippy::missing_errors_doc`, `clippy::missing_panics_doc` | The `# Errors` and `# Panics` sections |
| `clippy::unwrap_used`, `clippy::expect_used` | No `unwrap()` or `expect()` in library code; allowed in tests by `clippy.toml` |
| `clippy::print_stdout`, `clippy::print_stderr`, `clippy::dbg_macro` | A library does not print |
| `clippy::todo`, `clippy::unimplemented` | Nothing unbuilt merged |
| `clippy::uninlined_format_args` | Inline format arguments |
| `clippy::allow_attributes_without_reason` | Every suppression says why |
| `clippy::allow_attributes` | A suppression is `#[expect(..., reason = "...")]`, never `#[allow]`: an expectation whose lint stops firing fails the build, so no suppression outlives its cause. The lint sees outer attributes only; `tests/test_rust_crate.py` refuses an inner `#![allow]` |

**Never enabled:** clippy's `suboptimal_flops` and `imprecise_flops`. They suggest `mul_add`, `hypot` and the like,
which change the bits a port is held to. The pedantic cast lints (`cast_possible_truncation` and its kin) are also off:
a port's `as` mirrors its reference's conversions, and the vectors prove each one.

*The table and `clippy.toml` landed after the Rust port's increment 2, in the pull request that brought the crate to
them: 34 undocumented public items, 5 missing `# Errors` sections and 4 `allow`s without a reason in `src/`; in
`tests/`, 2 `allow`s without a reason and 19 `unwrap()`s in helpers outside a `#[test]`, each helper now stating
its own `allow`. Its review found six of those `allow`s suppressed nothing, which `allow_attributes` now prevents: a
follow-up turned every `allow` into an `expect`.*

## HogNoise's additions

These are what stay in `rust-project.md` when the template's standard arrives:

- **A port is a port.** Each function ported from `scalar.py` names it in a doc comment (`/// scalar.py: simplex2`), and
  keeps the reference's types and order of operations, as the Rust spec's *The arithmetic* (R6) says. Idiomatic Rust
  that changes a bit is wrong here, however clean.
- **Extreme coordinates never panic**, in debug or release (the spec's *What increment 1's build found*):
  `tests/sampler.rs` samples every ported feature at ±inf, NaN and ±1e30.
- **The crate is held to the vectors bit for bit**, and a mutation in each increment proves the test bites.

## Hygiene

Before every push the gate is clean (`make check`); during another session's GPU hold, see ledger P-35 and P-38. Commit
identity is the rule in [definition-of-done.md](definition-of-done.md). Nothing copied from a tree you do not own:
FastNoiseLite's tables and algorithms are credited in `NOTICE`, whose three copies are held byte for byte.
