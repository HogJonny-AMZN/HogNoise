# The Rust port, increment 1: the crate, its proof, and the smooth noises

**Status:** Accepted 2026-12-12 by the owner's merge of [PR #97](https://github.com/HogJonny-AMZN/HogNoise/pull/97)
(`a7efe04`, 19:06 UTC), Q1 to Q4 as recommended; built in [PR #98](https://github.com/HogJonny-AMZN/HogNoise/pull/98), merged 2026-12-12. Written from
[the Rust spec](../specs/2026-12-12-rust-port.md), proposed in the same pull request. Its trial was probes, the decisive one a line-for-line
`value2` matching its hog case bit for bit (*The trial*). The build ticks each step as it lands.
**Board:** [`2026-12-11-rust-port`](../../plan/board/2026-12-11-rust-port.md)

**Goal:** the Rust workspace and crate at `packages/rust/hog-noise/`, run by `make check` and both required CI legs;
`NoiseParams` whole, every record case passing; and the five smooth noises in 2D and 3D, the 3D transforms, FBm, Ridged
and PingPong, `sample`, `sample_points(_2d)` and `sample_grid`, with the spec's 85 increment-1 hog cases bit for bit.

**Who builds it:** the builder session, in its own worktree, on `feat/rust-port-1` from `main` after this plan's merge.

## Before you start

- Read [the spec](../specs/2026-12-12-rust-port.md) whole. Its *Facts*, *The interface*, *The arithmetic* and *The proof*
  are the contract, and this plan does not repeat them. Read [`spec/PORTING.md`](../../../spec/PORTING.md) and
  [`vectors/README.md`](../../../vectors/README.md) (*The manifest*, *How a case is compared*).
- Port each function from `packages/python/hog-noise/src/hog_noise/scalar.py`, with a `/// scalar.py: <name>` line on
  it. The map of `scalar.py` by feature, with line numbers, is in *The trial* below.
- Test first in every task: write the test, see it fail for the reason it names, then the code. A test that fails only
  because it does not compile has not been seen to fail. Give the item a stub that returns a wrong value, and see the
  test fail on the value.
- If HogShade's builder has asked for a GPU hold, run no full gate (`make check`) until it lifts; `cargo` alone uses no
  GPU.

## Files

The spec's *The crate* lists every file and its job. This increment creates all of them but `src/warp.rs`,
`src/perturb.rs`, `src/gradient.rs` and the cellular, white-noise and classic-Simplex noise modules. It also changes
`.github/workflows/ci.yml` (the toolchain step), `.gitignore`, `README.md`, `spec/PORTING.md`, `Docs/README.md` and
`NOTICE`.

**Names every task uses:**

- In `src/hash.rs`: `wrap32(v: i64) -> i64`, `fast_floor(f: f64) -> i64`, `fast_round(f: f64) -> i64`,
  `py_min(a: f64, b: f64) -> f64`, `py_max(a: f64, b: f64) -> f64`, and the constants named as in `scalar.py` in
  upper snake case (`PRIME_X`, `HASH_MUL`).
- In `src/noise/`: one module per noise, with functions named as `scalar.py` names them (`value2`, `perlin3`,
  `opensimplex2s_3`).
- The pending list: `pub const PENDING: &[&str]` in `tests/pending.rs`, entries `noise:<NAME>`, `fractal:<NAME>`,
  `warp`, `perturb` and `output:<name>`; `fn capabilities(case) -> Vec<String>` in `tests/common/mod.rs`, which gives
  the capabilities a case needs from its params and output; `Sampler::new` refuses with the same strings in its
  message.
- `Verdict { Pass, Fail(String), Advisory(String), Unsupported }` in `tests/common/mod.rs`.

## Tasks

### Task 1: the workspace, the crate, and the gate's way in

Answers the spec's *The crate*, *The gate* and R5, R8; acceptance 4, 5 and 6.

- [x] *(Each error path seen to fail on a stub, `6 failed`; then the real run failed for the right reason, no
  `Cargo.toml`. Added: the crate's `LICENSE` and `NOTICE` equal the root's, and its `Cargo.toml` has no
  `[dependencies]` and `publish = false`, each seen to fail on a mutation.)* Test first, `tests/test_rust_crate.py`: with `cargo` found, each of the four commands runs from the root and a
  nonzero exit fails, naming the command and its output; with `shutil.which("cargo")` returning `None` (monkeypatched),
  the test skips with "cargo not on PATH" unless `CI` is set, when it fails. Name the error cases: a nonzero exit, a
  missing `cargo`, `CI` set without `cargo`. Run with `uv run pytest tests/test_rust_crate.py`.
- [x] *(`serde_json` 1.0.157 and `sha2` 0.11.3, from `cargo add --dev`.)* `Cargo.toml`, `rust-toolchain.toml`, the crate's `Cargo.toml` (no `[dependencies]`; `serde_json` and `sha2` as
  dev-dependencies), `src/lib.rs` with `#![forbid(unsafe_code)]`, `README.md` (a stub), `LICENSE` and `NOTICE` copied
  byte for byte, `/target/` in `.gitignore`, `Cargo.lock` committed.
- [x] *(`E   Failed: cargo test --locked exited 101:` ... `planted failure`. Restoring the file with `Copy-Item` kept
  its old time stamp, so `cargo` reused the planted build and the next gate failed on it; touching the file fixed it.
  Revert a mutation by editing, or touch the file.)* Prove the gate's path bites: add a `#[test]` that fails, see `uv run pytest tests/test_rust_crate.py` fail with
  its output, then remove it.
- [x] *(CI run 49015473605 at `af89dc3`: on both legs `rustup toolchain install` printed `the active toolchain 1.98.1-<target> has been installed` and `cargo 1.98.1`, the tests step ran with `HOG_NOISE_REQUIRE_CARGO: 1`, and no skip names the Rust test: `5950 passed` on Ubuntu, `5943 passed` on Windows. `HOG_NOISE_REQUIRE_CARGO` is the coordinator's refinement of R5, so `tests.yml`'s legs skip it.)* `ci.yml`: in the `check` job, a step before the tests that runs `rustup toolchain install` (it reads
  `rust-toolchain.toml`), then `cargo --version`. Push the branch as a draft pull request now: both
  `ubuntu-latest` and `windows-latest` must show the Rust test ran, not skipped. This is the spec's risk about `rustup`
  in CI, settled before any noise.
- [x] *(`All 9 stages passed at a7efe04 (dirty: 14 paths)`, `5938 passed, 504 skipped`; the tests stage took 150 s,
  against 208 s and 323 s for the two full gates before it on this machine the same day, so the load around it
  outweighs the crate's builds, which were warm. `test_rust_crate.py` alone, cold: 16 s.)* `make check` passes; note how long the tests stage took before and after (the spec's risk about time).

### Task 2: the tables

Answers *The crate* (`src/tables.rs`) and R2; part of acceptance 1.

- [x] *(Against a stub of zeros: `4 failed`, each on `the sha256 of tables/<name>.f32`; then `4 passed`.)* Test first, `tests/tables.rs`: each table's bytes (as `f32::to_le_bytes`, in order) hash to `spec/manifest.json`'s
  sha256 for its file, and its length is the manifest's `count`.
- [x] `src/tables.rs`: `pub static GRADIENTS_2D: [f32; 256]` and the other three, decoded at compile time from
  `include_bytes!` of `spec/tables/<name>.f32` by a `const fn` (`f32::from_bits(u32::from_le_bytes(..))`); no
  `build.rs`.

### Task 3: `NoiseParams`, whole

Answers *The interface* (enums, `NoiseParams`, `ParamValue`, `ParamsError`, the derived values) and R4; acceptance 3.

- [x] *(Against a stub of the shapes with every behaviour wrong: `5 failed`, `15 mismatches` among the refused; then `5 passed`. Added: a refused case's `field` is checked as well as its `kind`, and `to_fields`, the inverse of `from_fields` (Python's `to_dict`), reads the record back. `serde_json` takes `float_roundtrip`, without which a float the cases hold could parse a bit off.)* Test first, `tests/record_cases.rs`: every `accepted` record case (its `nonfinite` fields decoded first) gives
  `normalised` and `derived`, `kernel_args` compared element by element as `Number`s (an `Int` to an integer, a `Float`
  bit for bit); every `refused` case gives its `kind`; `NoiseParams::default()` equals the schema's defaults; every
  enum's `value` equals `x-values`, and `from_alias` agrees with `x-aliases`. All 56 cases run, not some.
- [x] *(clippy clean with `-D warnings`.)* `src/params.rs`. Port `__post_init__`'s order exactly. The refusals come in the spec's *Facts* order, and
  `from_fields`' type refusals come before construction. `fractal_bounding` is ported from `params.py` 432-440,
  in `f64`.

### Task 4: the proof's harness, everything pending

Answers *The proof* and R3, R7.

- [x] *(`tests/harness.rs`, 15 tests, against a stub of the shapes: `15 failed`; then four expectations corrected, three to the case id the message now leads with and one to an exactly representable value, since `0.1f32` widened is past a bound of 0.1, as numpy holds it too; then `15 passed`. A sampler test that passed at once was removed as proving nothing. Differs from the names above: `Verdict::Unsupported` carries the capabilities it was refused for, so the stale and unlisted checks can name them.)* Test first, in `tests/common/mod.rs`'s own `#[cfg(test)]` module or a `tests/harness.rs`: the reader refuses
  a manifest whose `format` is not 2, a file whose sha256 differs (naming it), a path that leaves `vectors/` (`..`, an
  absolute path), and a missing file (as missing, not as a mismatch); `capabilities` gives the right list for one case
  of each kind; a stale pending entry fails; a case that is `Unsupported` without a pending capability fails.
- [x] *(Each check's own branches are among the 15; NaN counts as past a bound, as in `conformance.py`.)* The reader, the three comparisons (`points` with `scale`, `coordinate_scaled`, `min_correlation` and `within`
  as `vectors/README.md` defines them; `shape`; `advisory`), grid cases through `sample_grid` with `from`'s `start`,
  `shape`, `scales` and `order`, and `tests/vectors.rs` printing a count per verdict.
- [x] *(`vectors: 782 cases: 0 pass, 0 fail, 0 advisory, 782 unsupported`, no entry stale, in debug and release; clippy clean.)* `src/sampler.rs` with `Sampler::new` refusing every capability, and `PENDING` listing them all. `cargo test`
  passes, with every case unsupported.

### Task 5: the hash, Value and Perlin, the 3D transforms: the first bits

Answers *The arithmetic* and R6.

- [x] `src/hash.rs`, with unit tests for `wrap32` at ±2^31 and `fast_floor` at -1.0 (gives -2), -0.5 (-1), 0.0 and
  1.5. Python's values: `_wrap32(2**31) == -2**31`, `_fast_floor(-1.0) == -2`. *Ran: 7 unit tests (also
  `fast_round`, `ping_pong`, `py_min`/`py_max` on NaN, the interpolants' ends, two hashes worked by hand) failed
  on `todo!` stubs, then passed. The helpers later tasks use carry a `dead_code` allow until Task 7.*
- [x] `value2` and `value3` first, alone: remove `noise:VALUE` from `PENDING` and see the Value hog cases with fractal
  `NONE` fail (there is no fractal yet), then pass. Then `perlin2` and `perlin3`, `src/transform.rs`
  (`_transform2`, `_transform3`) and `sample_points(_2d)`. *Ran: with the noise returning 0.0, the 6 Value cases
  failed ("4096 of 4096 values differ in their bits"), then passed; Perlin the same, 12 cases. The grid cases
  (`grid_y0`) need `sample_grid`, so it landed here and not in Task 7, with `sample`, both on the one 3D point
  path.*
- [x] Every hog case with Value or Perlin and fractal `NONE` passes bit for bit in debug and release. *Ran:
  `vectors: 782 cases: 18 pass, 0 fail, 16 advisory, 748 unsupported` in both profiles; the IMPROVE_XY and
  IMPROVE_XZ rotations among them, first time.*

### Task 6: OpenSimplex2 and OpenSimplex2S

- [x] `simplex2`, `opensimplex2_3` (its second lattice at `~seed`), `simplex2s`, `opensimplex2s_3` (`seed2`); remove
  `noise:OPEN_SIMPLEX2` and `noise:OPEN_SIMPLEX2S` from `PENDING`. Their fractal-`NONE` hog cases pass bit for bit.
  *Ran: dispatched as 0.0, the 12 simplex cases failed; with the four ports in `src/simplex.rs`, `vectors: 782
  cases: 30 pass, 0 fail, 28 advisory, 724 unsupported` in both profiles, at the first run.*

### Task 7: ValueCubic, the three fractals, `sample` and `sample_grid`

- [x] `value_cubic2`, `value_cubic3` and its two helpers; `fractal2` and `fractal3` for `NONE`, `FBM`, `RIDGED` and
  `PING_PONG`. Keep the 2D FBm's clamp (`py_min(n + 1.0, 2.0)`) and the 3D FBm without it, as `scalar.py` 1773 and
  1840 have them. Remove `noise:VALUE_CUBIC`, `fractal:FBM`, `fractal:RIDGED` and `fractal:PING_PONG` from
  `PENDING`. *Ran: with ValueCubic dispatched as 0.0 and the fractal a stub returning 0.0, `vectors: 782 cases: 0
  pass, 85 fail` (every increment-1 case, since every one goes through the fractal), then 85 pass. `py_max` had
  no caller and went; the `dead_code` allow from Task 5 is gone.*
- [x] `sample` (returns `f64`, unrounded) and `sample_grid` (`(x0 + ix) as f64 * sx`, then `as f32`, C order).
  *Both landed in Task 5 (the grid cases needed `sample_grid`). `sample` has no vector case, so
  `tests/sampler.rs` holds it to `sample_points` bit for bit over 64 points; it failed with `sample`'s axes
  swapped, then passed.*
- [x] The 85 increment-1 hog cases pass bit for bit in both profiles, the genasgrid one included. *Ran: `vectors: 782
  cases: 85 pass, 0 fail, 87 advisory, 610 unsupported`, debug and release; `PENDING` is the 12 below, and the
  harness found no stale entry.* `PENDING` is exactly:
  `noise:CELLULAR`, `noise:WHITE_NOISE`, `noise:SIMPLEX_CLASSIC`, `fractal:BILLOW`, `fractal:RIGID_MULTI`,
  `fractal:SLOPE_DAMPED`, `fractal:DOMAIN_WARP_PROGRESSIVE`, `fractal:DOMAIN_WARP_INDEPENDENT`, `warp`, `perturb`,
  `output:warp`, `output:gradient`.

### Task 8: the mutation, and the documents

Answers acceptance 7 and *The documents*.

- [x] The mutation: change `HASH_MUL` by one bit, run `cargo test --release --test vectors`, see it fail naming
  cases, then revert. Paste the summary line into the pull request. *Ran: `0x27D4_EB2D` to `0x27D4_EB2C` gave
  `vectors: 782 cases: 0 pass, 85 fail, 87 advisory, 610 unsupported`, each `FAIL` line naming its case (the first
  `hog/fnl/cubic_fbm/grid_y0: 16384 of 16384 values differ in their bits`); reverted by rewriting the file and
  touching it, then 85 pass and the tree clean.*
- [x] The crate's `README.md` in full; the root `README.md`, `spec/PORTING.md`, `Docs/README.md` and both `NOTICE`s
  as the spec says. `uv run python tools/check.py --only docs` passes. *Ran: the README's example compiled and ran
  as a throwaway test (then deleted); `--only docs`: 177 files, no drift; `test_rust_crate.py`: 13 passed, the
  two `NOTICE`s byte-identical. A pitfall on the way: `[IO.File]` resolves a relative path against the process's
  directory, not PowerShell's location, so the first attempt wrote these four edits into the main checkout. They
  were the only change there and were restored; the edits were redone by absolute path.*

### Task 9: close-out

- [x] `make check`, unpiped: every stage passes, `test_rust_crate.py` passed and not skipped. CI is green on every leg,
  and both required legs' logs show the Rust tests ran. *Ran at `76227b1`, clean: `All 9 stages passed at 76227b1
  (clean)`, `5951 passed, 504 skipped`, no skip naming the Rust test; the tests stage took 156 s, against 150 s at
  Task 1 (the crate then had no noise). CI run 49019480059: all 18 checks pass; `ubuntu-latest` and `windows-latest`
  each installed `cargo 1.98.1` and ran the tests with `HOG_NOISE_REQUIRE_CARGO: 1`, with no skip of it. The full
  gate waited out a GPU hold of HogShade's; CI at `257e392`, pushed meanwhile, caught a third `NOTICE` copy the gate
  would have.*
- [x] This plan's steps ticked with what each ran; *Built* filled in; the spec amended with what the build found; the
  increment-2 plan is noted in the ticket as next.
- [x] The ticket's `State`; the handoff's ports row; the journal.
- [x] The pull request, out of draft, with [review-and-pr](../../../.agents/skills/review-and-pr/SKILL.md). It is
  `significant`: Copilot, else the deliberate review. Message the coordinator with its link, and anything the spec got
  wrong. Never merge. After the merge, clean up (the worktree, the local and remote branch). *[PR #98](https://github.com/HogJonny-AMZN/HogNoise/pull/98), merged 2026-12-12.*

## Built

Built 2026-12-12 on `feat/rust-port-1`, in [PR #98](https://github.com/HogJonny-AMZN/HogNoise/pull/98), by the
builder session:

- **The crate**, `packages/rust/hog-noise`: `params.rs` (the record whole), `tables.rs`, `hash.rs`, `transform.rs`,
  `noise.rs` (Value, Perlin, ValueCubic and the dispatch), `simplex.rs` (OpenSimplex2 and OpenSimplex2S, 2D and 3D),
  `fractal.rs` (none, FBm, Ridged, PingPong), `sampler.rs`. No `[dependencies]`, `#![forbid(unsafe_code)]`.
- **The proof**: `vectors: 782 cases: 85 pass, 0 fail, 87 advisory, 610 unsupported`, debug and release; 41 accepted
  and 15 refused record cases; the four tables' sha256s; `PENDING` the 12 named in Task 7. The mutation failed all
  85 by name.
- **Every noise matched at its first full run** after the stub that proved its cases could fail, Value as the trial
  had. No hog case missed by a bit, so find-the-cause was never needed.
- **The gate**: `tests/test_rust_crate.py`, with `HOG_NOISE_REQUIRE_CARGO` (the coordinator's refinement of R5);
  `ci.yml`'s `check` job installs 1.98.1 and requires it.
- **Where the build differs from the spec's layout**, recorded in the spec: one `noise.rs` and one `simplex.rs`
  rather than `src/noise/*.rs`, and `py_max` not yet written (no caller until increment 2).

## The trial

Run on 2026-12-12 against `07620f4`, as probes (P1 of the port spec's plan, which the owner accepted, sets the
pattern):

- **Bit for bit, on a real case.** A scratch Rust program ported `_wrap32`, `_hash2`, `_val_coord2`, `_fast_floor`,
  `_lerp`, `_interp_hermite` and `value2` line for line (`i64` with `wrap32`, `f64`, the frequency multiply in `f32`)
  and read `vectors/points/scatter_x.f32`, `scatter_z.f32` and `hog/fnl/value_none.scatter_2d.f32` (seed 12345,
  frequency 0.01). **4,096 of 4,096 points matched bit for bit, in release and in debug**, with no overflow panic.
  The program is not kept; Task 5 builds the same functions in the crate.
- **The case split**, from `vectors/manifest.json` by each case's params: 85 hog cases need only increment 1's
  capabilities (84 on scatter or `grid_y0`, 1 on a grid point set); every original case of them is `advisory`.
- **The map of `scalar.py`** (an Explore pass over all 3,515 lines):
  - Helpers 120-211; `simplex2` 215; `simplex2s` 262; `perlin2` 344; `value2` 363; `value_cubic2` 378.
  - `opensimplex2_3` 427; `opensimplex2s_3` 499; `perlin3` 776; `value3` 805; `value_cubic3` 850 (helpers 828-847).
  - `noise_single2/3` 1662-1701; `_transform2/3` 1704-1734; `fractal2` 1737; `fractal3` 1802.
  - `sample_one_2d/3d` 1873-2053; `sample_2d` 2058; `sample_3d` 2154; `sample_grid` 2320.
  - Increment 1 is about 1,400 of those lines.
- **The gate:** `tools/check.py`'s stages are the template's (`ALL_STAGES`), so the Rust tests reach `make check`
  through a pytest test (R5); its tests stage collects `tests/`.
- **Not run:** the crate, its harness and the CI toolchain step; Task 1 proves the last on both runners first.

## Decisions

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| Q1 | The trial | Probes, with the one that could sink the design (bit for bit) run for real | The port spec's P1 set the pattern; a trial crate would be the build done twice | A trial branch of increment 1 |
| Q2 | Pending by capability | Entries `noise:<NAME>`, `fractal:<NAME>`, `warp`, `perturb` and `output:<name>`, derived from each case's params | About a dozen entries instead of hundreds of feature names, and `Sampler::new` refuses by the same names | Feature names from case ids |
| Q3 | The first noise | Value, alone, before anything else | It is the shortest path through the hash, the floor quirk and the frequency multiply, and the trial already matched it | OpenSimplex2, the default noise, which has more to get wrong |
| Q4 | CI first | A draft pull request after Task 1, to prove `rustup` installs the pinned toolchain on both runners | The one thing the trial could not run, and it gates every later task's CI | Find out at the end |

## Not covered

- Increments 2 and 3: their own plans (R1).
- Speed: nothing measured but the tests stage's time.

## Terms introduced

None beyond the spec's **pending list**, which lands with the spec.
