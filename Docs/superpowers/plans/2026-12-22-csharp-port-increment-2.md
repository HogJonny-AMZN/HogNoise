# The C# port, increment 2: the rest of the originals

**Status:** Accepted 2026-12-22 in [PR #138](https://github.com/HogJonny-AMZN/HogNoise/pull/138) (proposed 2026-12-22); built in [PR #140](https://github.com/HogJonny-AMZN/HogNoise/pull/140). Written from [the C# spec](../specs/2026-12-20-a-csharp-port.md) (Accepted 2026-12-21,
[PR #132](https://github.com/HogJonny-AMZN/HogNoise/pull/132)), its *What increment 1's build found*, and
[increment 1's plan](2026-12-21-csharp-port-increment-1.md) as built in
[PR #136](https://github.com/HogJonny-AMZN/HogNoise/pull/136). Its trial was probes, the decisive one a line-for-line
C# `white_noise3` matching its hog case bit for bit (*The trial*). The build ticks each step as it lands.
**Board:** [`2026-12-11-a-csharp-port`](../../plan/board/2026-12-11-a-csharp-port.md)

**Goal:** cellular (every distance and return, NoiseLookup and Cave), white noise, classic Simplex, Billow, RigidMulti,
the domain warp (all three types, all three warp fractals, with `WarpPoints(2D)`) and the five perturbs, in 2D and 3D.
The spec's 283 increment-2 hog cases pass bit for bit in Debug and Release, and the 51 original cases of them that are
judged (43 `points`, 8 `shape`) pass their rules. `tests/Pending.cs` is left holding increment 3's two entries.

**Who builds it:** the builder session, in its own worktree, on `feat/csharp-port-2` from `main` after this plan's merge.

## Before you start

- Read [the spec](../specs/2026-12-20-a-csharp-port.md) whole, its *What increment 1's build found* above all, and
  [increment 1's plan](2026-12-21-csharp-port-increment-1.md) for how its tasks were proven. The library as it stands
  (`packages/csharp/HogNoise/`) is the pattern: `/// <remarks>scalar.py: <name></remarks>` on every port, `Wrap32`
  and `long` hashes in `unchecked`, `PyMin` and `PyMax`, `(float)` where `scalar.py` rounds.
- Read **[the Rust increment 2's plan](2026-12-13-rust-port-increment-2.md)**, its *What the cases need* and *The traps in
  `scalar.py`* whole, and the Rust spec's *What increment 2's build found*. Its line numbers hold: `scalar.py` has not
  changed since `86599b5`, nor have `vectors/` and `spec/tables/`. Each trap holds in C#, read with these translations:
  - `wrapping_*`, or an `as i64` a saturated value can reach, is a step inside `unchecked`. Debug checks overflow, so
    a step left out throws `OverflowException` at an extreme coordinate, and Task 8 finds it.
  - A `Range` over `_fast_round`'s result is three offsets, each in `unchecked`, never a `for` whose bound can
    overflow.
  - `f64::floor` is `Math.Floor`, `f64::sqrt` is `Math.Sqrt`, `py_max` is `PyMax`.
  - `(v as f32).to_bits() as i32 as i64` is `(long)BitConverter.SingleToInt32Bits((float)v)`; `>>` on `long` is
    arithmetic, as Python's.
  - A comparison by value is on the enum's value cast to an integer (`(int)ret >= (int)CellularReturn.Distance`),
    never on declaration order. A unit test holds each such comparison.
  - Each constant is written as `scalar.py` writes it (`(3.0 / 6.0) - 1.0`, `38.283687591552734375`).
- **An extreme coordinate reaches different steps** (increment 1's build): NaN takes branches ±infinity does not. Each
  extreme test keeps every value of `Extremes` in `tests/SamplerTests.cs`, which Task 8 widens to six with `3e38`,
  the value the Rust tests added after their increment 1's review and C#'s increment 1 left out.
- **Increment 1's build, carried:** constant arrays in tests go through the `V()` helper or a `static readonly` field
  (`CA1861`); run [testing.md](../../standards/testing.md)'s *Error paths* checklist over each new function before
  the first review, since increment 1's review took three rounds on error paths; and if `dotnet format` loses the
  CLI on Windows again, find the cause with `DOTNET_HOST_PATH` as the lead (the spec's finding).
- Test first in every task: see each new case fail on a stub that returns a wrong value, not on a compile error, then
  pass. A stub of an instance member reads a field (`CA1822`). Revert a mutation by editing, never by copying a file
  back.
- Before any full gate (`make check`), read the GPU holds file and honour a hold, and ask `HogShade Main` for a slot,
  telling it the result when the gate ends. No push without the owner's go typed in the builder's session.

## Files

- **New:** `src/Cellular.cs`, `src/Fns.cs` (the FastNoiseSIMD hashes, white noise, classic Simplex and `FnsGradVec`),
  `src/Warp.cs` and `src/Perturb.cs`, each a `partial class Noise` or a static class of its own, as increment 1's
  layout reads best (Q9). The Rust crate's modules of the same names are the map.
- **Changed:** `src/Noise.cs` (the dispatch's new arms), `src/Fractal.cs` (Billow and RigidMulti; `Kernel` gains the
  warp's and the perturb's scalars), `src/Sampler.cs` (the point path, `WarpPoints(2D)`, `NoisesPorted`,
  `FractalsPorted`, `Unported`), `tests/Common/Compare.cs` (`OutputsPorted` gains `"warp"`, and `Sample` a branch to `WarpPoints(2D)`), `tests/Pending.cs`,
  `tests/HarnessTests.cs`, `tests/SamplerTests.cs`, the library's `README.md`, and the spec's *What increment 2's
  build found*.

**Names every task uses:**

- In `src/Fns.cs`: `FnsPrimeX`, `FnsPrimeY`, `FnsPrimeZ`, `FnsHashMul` and `FnsHashToFloat`; `FnsValCoord`,
  `FnsBits`, `FnsHash`, `FnsGradCoord`, `FnsGradVec`; `WhiteNoiseIn2D`, `WhiteNoiseIn3D`, `SimplexClassicIn2D`,
  `SimplexClassicIn3D`.
- In `src/Cellular.cs`: `CellularIn2D`, `CellularIn3D`, `ScanIn2D`, `ScanIn3D` (`_cellular2/3_scan`), `Finish`
  (`_cellular_finish`) and `FinishDistances`, the by-value step on its own, which the Rust build split out because
  `NOISE_LOOKUP` (7) falls through `_cellular_finish` to 0.0 and its square root cannot be seen there.
- `Kernel` gains `double Frequency`, `(double)(float)p.Frequency` (the float32 frequency widened, which `warp2/3`
  take as `freq`, and whose product with `perturb_normalise_length` is the perturb's `normalise`), and the warp's
  and the perturb's scalars as `kernel_args` gives them: `WarpType`, `WarpAmp` (`domain_warp_amp *
  fractal_bounding`), `WarpFractal`, `WarpTransform`, `PerturbType`, `PerturbAmp`, `PerturbFrequency`,
  `PerturbOctaves`, `PerturbLacunarity`, `PerturbGain`, `PerturbNormalise`.
- In `src/Warp.cs`: `static class Warp` with `(double X, double Y) In2D(in Kernel k, long seed, double x, double y)`
  and `(double X, double Y, double Z) In3D(...)` (`warp2`, `warp3`); the helpers `GradOutIn2D/3D`, `GradDualIn2D/3D`,
  `RandVecIn2D/3D` (`_rv2/3`), `BasicGridIn2D/3D`, `SimplexGradIn2D/3D`, `TransformIn2D` (`_warp_transform2`),
  `DoWarpIn2D/3D`.
- In `src/Perturb.cs`: `static class Perturb` with `In2D` and `In3D` (`perturb2`, `perturb3`) returning the moved point
  as a tuple, and `SingleIn3D` (`_perturb_single3`).
- `Sampler`: `WarpPoints(xs, ys, zs, output)` and `WarpPoints2D(xs, ys, output)` over spans, each with a `float[]` form
  and a form returning `float[]`, row-major, `dims` values a point (spec S3).

## Tasks

### Task 1: the warp output, in the harness and the sampler

Answers *The proof* for the warp output, and S3 for `WarpPoints(2D)`.

- [x] The judging is built: increment 1's `tests/HarnessTests.cs` holds the four warp tests
  (`AWarpCaseJudgesEveryComponentAgainstItsPointsOwnBound`, `AWarpShapeCaseIsJudgedOverEveryComponent`,
  `AWarpPointsCaseTakesItsCorrelationOverEveryComponentAndWithinPerPoint`,
  `AHogWarpCaseFailsOnOneBitInAnyComponentNamingThePoint`), and `Compare.Judge` names the point and component. Prove
  they bite: mutate `Judge` to judge only component 0, see each of the four fail, revert by editing. *Ran:* the
  mutation (every component but the first taken from the file) failed all eight, 2D and 3D; reverted by editing.
- [x] Test first, the harness's warp dispatch: `Compare.Sample` calls `SampleGrid` or `SamplePoints(2D)` for every case,
  with no branch for a warp output. Add one, a `warp` case through `WarpPoints` or `WarpPoints2D` by its point set's
  dimensions, with a test that a warp case reaches it, seen to fail first (the case sampled as noise). *Ran:*
  `AWarpCaseIsSampledThroughWarpPointsByItsPointSetsDimensions` failed in 2D and 3D, two noise values where four and
  six were wanted; the branch is first, before the grid's, as the Rust harness's `sample` matches the output first.
- [x] `"warp"` in `Compare.OutputsPorted`; `WarpPoints` and `WarpPoints2D` in `Sampler.cs`, porting `warp_2d` and
  `warp_3d`'s `WARP_NONE` path (the raw point), each refusing as the spec's S3 says and as increment 1's build found:
  a length refusal names the first argument that differs from `xs`'s, and an array form throws
  `ArgumentNullException` naming the first null argument, before anything is written. Their tests in
  `tests/SamplerTests.cs`, each seen to fail on a mutation. Remove `output:warp` from `Pending.Entries` here, not in
  Task 6: with the call in place no case is refused for it, and the stale rule fails the entry. The 54 warp-output
  cases stay refused by `new Sampler` for `warp`. *Ran:* three mutations, each reverted by editing: no output width
  check failed both length tests' `output` cases; no null check of `output` failed `ANullArrayIsRefusedByName`; the 2D
  warp's second component written as x failed the forms test and the harness's 2D dispatch. The run-order test moved
  from `output:warp` to `output:gradient` and `fractal:SLOPE_DAMPED`, the two increment 2 leaves. 283 tests pass;
  `vectors: 782 cases: 85 pass, 0 fail, 87 advisory, 610 unsupported`, unchanged, as the 54 warp outputs stay refused.

### Task 2: white noise, and the FastNoiseSIMD hashes

- [x] `src/Fns.cs`'s hashes and `WhiteNoiseIn2D/3D`, with unit tests worked from Python's values: `_fns_bits(-1.0)`,
  `_fns_bits(0.0) == 0`, and one `_fns_hash` by hand. Remove `noise:WHITE_NOISE`. Its 3 hog cases and its judged
  original fail on a stub returning 0.0, then pass bit for bit in Debug and Release. *Ran:* `FnsTests` (`FnsBits` at
  -1, 0, -0, 1.5 and 1e300; `FnsHash` by hand and a second; `FnsValCoord`; white noise 3D, 2D, and 2D as 3D at z = 0,
  the Rust crate's values from `scalar.py`) failed on the stubs; on the stub the three hog cases and
  `original/fns/whitenoise_none/scatter_3d` failed, 4,093 of 4,096 values off; then
  `vectors: 782 cases: 89 pass, 0 fail, 88 advisory, 605 unsupported` in Debug and Release, 293 tests.

### Task 3: classic Simplex

- [x] `SimplexClassicIn3D` and `SimplexClassicIn2D`; remove `noise:SIMPLEX_CLASSIC`. Its fractal-`NONE` and FBm hog
  cases, the `genasgrid` ones through `SampleGrid`, fail on a stub, then pass. The tick names those still refused, as
  the Rust build's did: Billow and RigidMulti (Task 5) and the perturbs (Task 7).
  *Ran:* `FnsGradCoord`'s three scalar.py values failed on a stub, as did the 9 hog cases and 6 judged originals
  (`simplex_none` and `simplex_fbm` on `scatter_2d`, `scatter_3d` and `grid_y0`, and the three `genasgrid` grids); then
  `vectors: 782 cases: 104 pass, 0 fail, 88 advisory, 590 unsupported` in Debug and Release, 305 tests. Still refused
  over classic Simplex: Billow and RigidMulti, 3 hog and 2 original each (Task 5); the five perturbs, 15 hog and 10
  original (Task 7); and increment 3's slope-damped fractal (2) and gradients (8).

### Task 4: cellular

- [x] `ScanIn2D`, `ScanIn3D`, `Finish`, `FinishDistances`, `CellularIn2D` and `CellularIn3D`, with `PyMax` its first
  caller. First every distance with the returns but NoiseLookup and Cave, then Cave, then NoiseLookup, whose whole
  dispatch is ported as `scalar.py` has it, a lookup of `CELLULAR` giving 0.0. Remove `noise:CELLULAR`. The 177 hog
  cases and 4 judged originals fail on a stub, then pass. A unit test holds `FinishDistances` by value:
  `NOISE_LOOKUP` (7) takes the square root under Euclidean where `CELL_VALUE` (0) does not.
  *Ran:* on the stub, 177 hog cases and 4 judged originals failed, and `CellularTests` (`FinishDistances` by value, five
  cases; `Finish`'s 0.0 for NoiseLookup) failed. Every distance and return but Cave and NoiseLookup: 265 pass, the 20
  Cave and NoiseLookup cases failing; Cave: 275; NoiseLookup, with the dispatch split into cellular and the smooth
  noises that `LookupIn2D/3D` share: `vectors: 782 cases: 285 pass, 0 fail, 234 advisory, 263 unsupported` in Debug
  and Release, 533 tests.
- [x] Every distance and return, Cave and NoiseLookup at the five `Extremes`, in Debug and Release, without an
  exception; seen to throw `OverflowException` in Debug first with one `unchecked` removed from the scan's primed
  cell. *Ran:* `EveryCellularDistanceAndReturnAtAnExtremeCoordinateThrowsNothing`, 45 configurations; with the
  `unchecked` taken out of `FirstPrimed` all 45 threw `OverflowException` in Debug; reverted by editing, all pass in
  Debug and Release.

### Task 5: Billow and RigidMulti

- [x] Both in `Fractal.In2D` and `In3D`; add them to `FractalsPorted` and remove `fractal:BILLOW` and
  `fractal:RIGID_MULTI`. Their 21 hog cases and 8 judged originals (the Rust build's) fail on a stub, then pass;
  RigidMulti's amplitude starts at 1.0, its first octave adds and the rest subtract, and Billow is unclamped in both
  dimensions. *Ran:* on a stub adding nothing, **25 hog cases**, not 21, and 8 judged originals failed: the four noises
  under each fractal on `grid_y0`, `scatter_2d` and `scatter_3d`, 24, and `simplex_billow/scatter_3d#shape`. The Rust
  plan's tick (its line 181) says 21 and its count 318, which is 285 + 33: its 21 undercounts by four, and this plan
  copied it; the coordinator agreed to record it as found. Then
  `vectors: 782 cases: 318 pass, 0 fail, 243 advisory, 221 unsupported` in Debug and Release, the Rust Task 5 line.

### Task 6: the domain warp

- [x] `src/Warp.cs` whole, first with `DoWarpIn2D/3D` returning no displacement, so the three warp fractals' loops are
  proven with BasicGrid, as the Rust build found best; then BasicGrid; then the two OpenSimplex2 types. The warp's
  frequency is the float32 frequency widened, and nothing is rounded to float32 until the output. Add
  `FractalType.DomainWarpProgressive` and `DomainWarpIndependent` to `FractalsPorted`, and remove `warp`,
  `fractal:DOMAIN_WARP_PROGRESSIVE` and `fractal:DOMAIN_WARP_INDEPENDENT` from `Pending.Entries`: `Unported` refuses a
  fractal not in `FractalsPorted`, so removing the entries alone leaves every warp-fractal case refused for a name
  the list no longer holds. The 27 warp outputs and the 27 judged
  warp-output originals (coordinate-scaled `points`) pass.
  *Ran:* with no displacement, 54 hog cases (27 outputs, 27 warped noises) and 27 judged originals failed; BasicGrid,
  336 pass (its 9 outputs and 9 originals); the two OpenSimplex2 types, 372 (every output and original). `Kernel`
  gained `Frequency` (`(float)p.Frequency` widened), `WarpAmp`, `WarpFractal` and `WarpTransform`; `Unported` no
  longer names `warp`.
- [x] The warp in the point path, so the 27 warped noise cases pass too: the warp on the raw point widened, then
  `x = xw * k.Frequency`, **unrounded**. Increment 1's no-warp branch, `(double)(float)(x * frequency32)`, is the one
  to not copy here (`sample_one_2d/3d`, S5).
  *Ran:* the 27 warped noise cases, failing until then, passed:
  `vectors: 782 cases: 399 pass, 0 fail, 270 advisory, 113 unsupported` in Debug and Release. The eight-thread test
  then met the warp outputs among the ported hog cases and failed on all 27, its shuffled path calling `SamplePoints`:
  it now samples a warp case through `WarpPoints(2D)`, its values a point moved together, which is Task 8's step done
  here because it could not stay red; 612 tests.
- [x] Each warp type and fractal at the five `Extremes`, through the point path and `WarpPoints(2D)`, in Debug and
  Release; seen to throw in Debug first with one `unchecked` removed from BasicGrid's lattice.
  *Ran:* `EveryWarpTypeAndFractalAtAnExtremeCoordinateThrowsNothing`, 9 configurations; with the `unchecked` taken out of
  `BasicGridIn2D`'s x lattice the three BasicGrid ones threw `OverflowException` in Debug; reverted by editing, all nine
  pass in Debug and Release.

### Task 7: the perturbs

- [x] `src/Perturb.cs` and `FnsGradVec`, into the point path after the frequency and before the transform; remove
  `perturb`. The 15 hog cases (every one over classic Simplex) and the 5 judged perturb originals fail on a stub that
  leaves the point unmoved, then pass. A unit test holds the origin's normalise to `(0, 0, 0)`, not NaN, seen to fail
  with the `length > 0.0` guard removed. Each type at the five `Extremes`.
  *Ran:* on the stub, 15 hog cases and 5 judged originals failed, as planned, with the unit tests of `FnsGradVec` and
  the perturb. With the guard removed the origin test failed, and with `perturb2`'s z set to 1 the 2D-is-3D test
  failed (it passed on the stub, which moved nothing). The perturb unit tests set the noise's frequency to 1 and the
  normalise length to 0.01: a frequency of 0.01 is rounded through float before it multiplies, and the normalise was
  then not the 0.01 the Rust tests pass. With the lattice product's `unchecked` removed, the four lattice types threw
  at the extremes in Debug (Normalise has no lattice).
- [x] `vectors: 782 cases: 419 pass, 0 fail, 275 advisory, 88 unsupported`, in Debug and Release, as the Rust
  increment 2 counted: 368 hog cases (85 and 283), the 51 judged originals, and 88 unsupported, increment 3's.
  `Pending.Entries` is exactly `fractal:SLOPE_DAMPED` and `output:gradient`, and no entry is stale. If the count
  differs, find why before going on.
  *Ran:* 419 pass, 0 fail, 275 advisory, 88 unsupported, Debug and Release, 646 tests; `Pending.Entries` is exactly
  the two, and the stale-entry test passes.

### Task 8: the sampler's contract, extended

- [x] `Extremes` gains `3e38`, and increment 1's configurations pass at it in Debug and Release.
  *Ran:* every configuration passes at `3e38` in Debug and Release: the 209 extreme-coordinate tests, which are the
  144 noise, fractal and rotation configurations, cellular 45, warp 9, perturb 5, and increment 1's OpenSimplex2 3D
  test at each of the six `Extremes`.
- [x] `tests/SamplerTests.cs`'s extreme-coordinate test runs over every configuration this increment adds, not only
  Tasks 4, 6 and 7's: each noise under each fractal, each cellular distance and return, each warp type and fractal,
  each perturb type. The eight-thread test runs over every ported hog case, the warp outputs among them through
  `WarpPoints(2D)`. Each is seen to fail once, on a mutation of what it holds (an `unchecked` removed; a shared
  scratch field).
  *Ran:* `Noises` now holds all eight and `Fractals` all six of the noise fractals, 144 configurations; with classic
  Simplex's lattice product left checked its 18 threw in Debug. The cellular (45), warp (9) and perturb (5) tests are
  Tasks 4, 6 and 7's, each seen to fail there. The eight-thread test runs over all 368 ported hog cases; with a
  `double[3]` field shared by `Point3D` in place of its locals, 229 failed (the mutation was in `Point3D` alone, so
  the 2D cases and the warps, which do not reach it, could not meet it). Its warp handling went in at Task 6. 731
  tests pass in Debug and Release.

### Task 9: the mutations, and the documents

- [x] Two mutations, each by one, each reverted by editing (Q10): `HashMul` (it reaches cellular and the warps too)
  and `FnsHashMul` (the FastNoiseSIMD family, which `HashMul` does not reach). Run `dotnet test -c Release` and paste
  each summary line and its first `FAIL` line into the pull request. The Rust build's lines are the expectation:
  `HashMul` gave `57 pass, 362 fail`; `FnsHashMul` must fail exactly the 33 white-noise and classic-Simplex hog cases
  (the 15 perturb cases among them) and no other hog case, `370 pass, 49 fail` with the 16 originals over them.
  *Ran:* `HashMul` `0x27D4EB2D` to `...2E`: `vectors: 782 cases: 57 pass, 362 fail, 275 advisory, 88 unsupported`
  (335 hog, 27 original), the first `FAIL hog/fnl/cellular_euclidean_cellvalue/grid_y0: 16384 of 16384 values differ
  in their bits; the first, at point 0, is 0.837197423, the file's 0.15336284`. `FnsHashMul` 60493 to 60494:
  `vectors: 782 cases: 370 pass, 49 fail, 275 advisory, 88 unsupported` (33 hog, 16 original), the first `FAIL
  hog/fns/genasgrid_simplex_fbm_scales_0.7_1.0_1.3/genasgrid_0.7_1.0_1.3: 16384 of 16384 values differ in their bits;
  the first, at point 0, is 0.423774838, the file's 0.0804561079`; all 33 under `hog/fns/`, the manifest's 30 ported
  classic-Simplex and 3 white-noise hog cases. Each reverted by editing, `src` checked against the commit.
- [x] The library's `README.md`: what it now covers, `WarpPoints` in its example, and that the gradients and the
  slope-damped fractal are increment 3's; its example run as a throwaway test and deleted. The spec's *What increment
  2's build found*. `uv run python tools/check.py --only docs` passes.
  *Ran:* the README's table and count; its example ran as a throwaway test, passed, and was deleted. At the
  example's frequency, 0.01, the warp left its points on the x axis unmoved, in Python as in C#, so the example warps
  at 0.1. The spec's section written; `--only docs` passed, 234 files.

### Task 10: close-out

- [x] `make check`, unpiped, after a slot from `HogShade Main`: every stage passes, `test_csharp_port.py` passed and
  not skipped; the tests stage's time against increment 1's. CI green on every leg, both `check` legs' logs showing
  the C# tests ran, and each leg's minutes against `timeout-minutes` 25.
  *Ran, the gate:* after `HogShade Main`'s slot, with `gpu-holds.txt` read and empty: `All 9 stages passed at d9f25b5
  (clean)`, 357.8s; the tests stage 5924 passed, 2945 skipped, 342.4s against increment 1's 82.7s. Alone,
  `test_csharp_port.py` gives 62 passed, its long test 154.7s, the slowest test in the suite, and in a parallel run
  the stage cannot end before it; the rest of the rise was not measured (the suite has 559 more tests than at
  increment 1). No skip names C#. The head, `873e9c7`, had its own gate after the review's fixes: all 9 stages,
  5924 passed, 2945 skipped (32 more than `a0cd1c3`'s, every one a `wgpu` test the new worktree had not installed:
  ledger P-41), the tests stage 247.7s.
  *CI, ticked by the coordinator after the merge:* 20 of 20 green at `873e9c7` in
  [PR #140](https://github.com/HogJonny-AMZN/HogNoise/pull/140); `ubuntu-latest` 8m2s and `windows-latest` 10m58s,
  each with `HOG_NOISE_REQUIRE_DOTNET=1`, against `timeout-minutes` 25.
- [x] Acceptance 8: `git diff --stat origin/main -- packages/python vectors spec` lists nothing.
  *Ran:* at d9f25b5 against `origin/main` 818016d: nothing listed.
- [x] This plan's steps ticked with what each ran; *Built* filled in; the ticket's `State` and *Where it stopped*; the
  handoff's ports row; the journal.
  *Ran:* Tasks 1 to 9 ticked, *Built* filled in, the ticket's *Where it stopped* and log, the handoff's lead and
  ports row, and the journal, before the review.
- [x] The pull request with [review-and-pr](../../../.agents/skills/review-and-pr/SKILL.md): `significant`, so the
  deliberate review. Message the coordinator with its link and anything the spec got wrong. Never merge. After the
  merge, clean up (the worktree, the local and remote branch).
  *Ran:* [PR #140](https://github.com/HogJonny-AMZN/HogNoise/pull/140), the deliberate review's round 2 passed;
  the owner merged it (`1599cdb`, 2026-12-22 20:18 UTC), and the coordinator cleaned up.

## Built

Built 2026-12-22 on `feat/csharp-port-2` by the builder session:

- **The library**, `packages/csharp/HogNoise/src`, gains `Cellular.cs` (more of `partial class Noise`), `Fns.cs`
  (the FastNoiseSIMD family: its hash, white noise, classic Simplex, the perturb's random vector), `Warp.cs` and
  `Perturb.cs`; `Fractal.cs` gains Billow and RigidMulti, and its `Kernel` the warp's and the perturb's scalars;
  `Sampler.cs` gains `WarpPoints` and `WarpPoints2D`, three forms each, and refuses only the slope-damped fractal and
  the gradient output.
- **The proof**: `vectors: 782 cases: 419 pass, 0 fail, 275 advisory, 88 unsupported`, Debug and Release, the Rust
  increment 2's count; `Pending.Entries` exactly `fractal:SLOPE_DAMPED` and `output:gradient`; 737 tests. The
  mutations gave the Rust build's lines: `HashMul` 57 pass, 362 fail; `FnsHashMul` 370 pass, 49 fail.
- **Every feature matched at its first real run** after the stub that proved its cases could fail; find-the-cause
  was never needed for the port. Three tests of mine were wrong first (the perturb's float-rounded frequency, the
  README example's origin, and round 1's first `Width` case, which wrapped to `int.MinValue`, not 0), each found by
  reading the failure or by its guard surviving.
- **Where the build differs from the plan**, each in its task's tick: Task 5's stub failed 25 hog cases, not 21 (the
  Rust plan undercounted); Task 8's thread-test step went in at Task 6, when the warp outputs became ported; the
  error-paths checklist added a harness test, a warp case of one value a point.
- **The deliberate review**: round 1 failed at 752722c on error handling, the warp's `Values` and `Width` guards
  untested (ledger 52); e8ed415 made them internal with a test each, seen to fail with each guard removed. Round 2
  passed at e8ed415.
- **The gate**: all 9 stages at d9f25b5; the tests stage 342.4s, of which `test_csharp_port.py`'s long test is
  154.7s alone.

## The trial

Run on 2026-12-22 against `fe20f2c`, as probes, as increment 1's was:

- **Bit for bit, on the family new to C#.** A scratch .NET 8 console program, C# 9, warnings as errors, ported
  `_fns_val_coord`, `_fns_bits` and `white_noise3` line for line (`long` in `unchecked`, `BitConverter.SingleToInt32Bits`
  of the coordinate rounded to float32, the arithmetic `>>`) and read `vectors/points/scatter_x`, `scatter_y`,
  `scatter_z` and `hog/fns/whitenoise_none.scatter_3d.f32` (seed 12345, frequency 0.01). **4,096 of 4,096 points
  matched bit for bit, in Debug with `CheckForOverflowUnderflow` and in Release**, at its first run. Not kept. It
  ran on net8.0; the builder check confirmed `BitConverter.SingleToInt32Bits` is in netstandard2.1's reference
  assembly, so the library can call it.
- **The case split** is the Rust increment 2's, on the same vectors: `git diff --stat 86599b5 fe20f2c` over
  `scalar.py`, `vectors/` and `spec/tables/` is empty. 283 hog cases, 239 originals of which 51 are judged.
- **The library** (`fe20f2c`): `Kernel` already carries the cellular settings, so the dispatch's cellular arm needs no
  new record (the Rust build's `Noise` record); `Unported` refuses `warp` and `perturb` by params; the harness's
  `OutputsPorted` is `{ "noise" }`.
- **Not run:** the library's changes. Increment 1 settled the arithmetic's rules (every noise matched at its first
  run); the probe settled the one bit operation increment 1 did not use.

## Decisions

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| Q1 | The trial | One probe, white noise, the FastNoiseSIMD family's bit hash | The one operation increment 1 did not prove in C# (a float's bits as an integer); the rest is increment 1's arithmetic | A probe per feature: the build's first tasks done twice |
| Q2 | The traps | The Rust increment 2 plan's list, read with C#'s translations, not copied | Its line numbers hold, and a copy is a second version to drift | Copy it into this plan |
| Q3 | The order | The Rust build's: the warp output in the harness first, then white noise, classic Simplex, cellular (NoiseLookup last), the two fractals, the warp, the perturbs | Each task's cases fail for one reason, and it was proven so | By size, cellular first |
| Q4 | `output:warp` | Removed in Task 1, with `WarpPoints` | The stale rule fails an entry no case is refused for, which the Rust build found | Removed in Task 6 |
| Q5 | The warp's first step | `DoWarp` returning no displacement, so the fractal loops are proven with BasicGrid | The Rust build's order, which found it clearer than its plan's | BasicGrid single first |
| Q6 | A judged original that fails | A fault in the harness's comparison until shown otherwise, found against `conformance.py` | The numpy rendering and the Rust crate pass all 51 | Loosen the rule, which the spec forbids |
| Q7 | The extreme and thread tests | Their own task (8), over every configuration, as increment 1's Task 8 | A reviewer can refuse the contract and accept the bits; each feature's task also tests its own extremes as it lands | Only in each feature's task |
| Q8 | The count's check | `419 / 0 / 275 / 88`, the Rust increment's, as the pass line | The same vectors and the same harness rules | A count the build finds |
| Q9 | The layout | Four new files beside increment 1's, each as increment 1's layout reads best, the Rust crate's modules the map | The spec leaves the split to the build, and nothing outside the library sees it | A `Noise/` folder |
| Q10 | The mutations | Two, `HashMul` and `FnsHashMul` | `HashMul` does not reach the FastNoiseSIMD family; one mutation would leave three features unproven to bite | One, as the spec asks at the least |

## Not covered

- Increment 3, the gradients and the slope-damped fractal: its own plan, after this one lands, on
  [the C# port's ticket](../../plan/board/2026-12-11-a-csharp-port.md).
- Speed: nothing measured but the tests stage's time. No ticket: the spec's CS9 rules speed work out of the port.
- NoiseLookup over any noise but OpenSimplex2: ported, but no vector case looks one up. No ticket: the vectors are
  the contract, and the Rust crate has the same gap.
- Unity, Godot, IL2CPP and Mono: [their Icebox ticket](../../plan/board/2026-12-20-the-csharp-port-inside-unity-and-godot.md).

## Terms introduced

None.
