# The C# port, increment 3: the gradients and the slope-damped fractal

**Status:** Proposed 2026-12-22. Written from [the C# spec](../specs/2026-12-20-a-csharp-port.md) (Accepted 2026-12-21,
[PR #132](https://github.com/HogJonny-AMZN/HogNoise/pull/132)), its *What increment 1's build found* and *What
increment 2's build found*, and [increment 2's plan](2026-12-22-csharp-port-increment-2.md) as built in
[PR #140](https://github.com/HogJonny-AMZN/HogNoise/pull/140). Its trial was probes, the decisive one a line-for-line
C# `simplex2_gradient` matching its hog case bit for bit (*The trial*). The build ticks each step as it lands.
**Board:** [`2026-12-11-a-csharp-port`](../../plan/board/2026-12-11-a-csharp-port.md)

**Goal:** `SamplePointsWithGradient` and `SamplePointsWithGradient2D` for the six smooth noises under the fractals
none, FBm, Billow and Ridged, and the slope-damped fractal, in 2D and 3D. The spec's 88 increment-3 hog cases pass bit
for bit in Debug and Release (64 gradient outputs, 24 slope-damped noise cases), `tests/Pending.cs` is empty, and
`new Sampler`'s not-ported refusal is gone: `vectors: 782 cases: 507 pass, 0 fail, 275 advisory, 0 unsupported`.

**Who builds it:** the builder session, in its own worktree, on `feat/csharp-port-3` from `main` after this plan's merge.

## Before you start

- Read [the spec](../specs/2026-12-20-a-csharp-port.md) whole, both *What … found* sections above all, and
  [increment 2's plan](2026-12-22-csharp-port-increment-2.md) for how its tasks were proven. The library as it stands
  (`packages/csharp/HogNoise/`) is the pattern: `/// <remarks>scalar.py: <name></remarks>` on every port, `Wrap32`
  and `long` hashes in `unchecked`, `PyMin` and `PyMax`, `(float)` where `scalar.py` rounds.
- Read **[the Rust increment 3's plan](2026-12-13-rust-port-increment-3.md)**, its *What the cases need* and *The
  traps in `scalar.py`* whole, and the Rust spec's *What increment 3's build found*. Its line numbers hold:
  `git diff --stat 329449b` over `scalar.py`, `vectorized.py`, `samplers.py`, `vectors/` and `spec/tables/` is empty.
  Each trap holds in C#, read with increment 2's translations (its *Before you start*), and these:
  - **A gradient twin reaches integer steps its value kernel never does** (the Rust build). The twins build every
    corner's lattice before the corner's mask, so at a saturated coordinate `opensimplex2s_3_gradient`'s three sums
    with a negative mask (`jp + (yn & wrap32(PRIME_Y << 1))` and its two neighbours) overflow `long`: each is in
    `unchecked`, as is classic Simplex's floor times its prime.
  - `8.0 * g * dx` is `(8.0 * g) * dx`, and `t * t * 3.0 * p` is `((t * t) * 3.0) * p`: C# evaluates `*` left to
    right as Python does, so write each as `scalar.py` does and do not regroup it.
  - **Each twin's scale literal is its own** (`simplex2_gradient`'s `99.83685446303647` is not `Simplex.cs`'s
    constant). Write it at its use in `Gradient.cs`; Task 6's mutation needs the two apart.
  - **2D's slope-damped octave takes its gradient through `_transform2_gradient`, and 3D's does not.** Copy each
    dimension's choice. Only a unit test over many points tells 3D's apart (the Rust build: the 3D transforms are
    rotations, so no hog case does).
  - **`Sign` is `_sign`'s three branches, never `Math.Sign`.** `_sign(NaN)` is 0.0, and `Math.Sign(double.NaN)` throws
    `ArithmeticException`, which Task 4's extremes test at NaN would meet under Ridged and Billow.
  - **An empty array is `Array.Empty<string>()`**, not `{ }`: `CA1825` under `latest-recommended` fails the build.
- **Increment 2's build, carried:** a count copied from a plan is checked against the vectors before it is relied on;
  the eight-thread test meets every newly ported output, so a gradient case goes through the gradient call there;
  constant arrays in tests go through `V()` (`CA1861`); run [testing.md](../../standards/testing.md)'s *Error paths*
  checklist over each new function before the first review.
- **Ledger P-41:** a new worktree's gate skips the `wgpu` tests. Read the gate's skipped count beside its passed count,
  and say so in the pull request, as increment 2's did.
- Test first in every task: see each new case fail on a stub that returns a wrong value, not on a compile error, then
  pass. A stub of an instance member reads a field (`CA1822`). Revert a mutation by editing, never by copying a file
  back.
- Before any full gate (`make check`), read the GPU holds file and honour a hold, and ask `HogShade Main` for a slot,
  telling it the result when the gate ends. No push without the owner's go typed in the builder's session.

## What the cases need

Checked against `vectors/manifest.json` at `1599cdb` (*The trial*). All 88 are hog cases with no original behind them,
so nothing new is judged by rule. Every one is seed 12345, frequency 0.01, 4 octaves, lacunarity 2, gain 0.5:

| Cases | Output | By fractal and point set |
| --- | --- | --- |
| 64 `hog/hog/<feature>/<point set>/gradient`, `dims` values a point, the gradient only | `gradient` | None 6 + 6; FBm 8 + 12; Billow 8 + 8; Ridged 8 + 8 (2D + 3D). By noise: OpenSimplex2 14, OpenSimplex2S 10, Perlin 16, Value 8, ValueCubic 8, classic Simplex 8 |
| 24 `hog/slope_damped/<feature>/<point set>` | `noise` | 10 on `scatter_2d`, 14 on `scatter_3d` |

A gradient file holds no values. The values the call writes to `output` are held instead by Task 4's test: they equal
`SamplePoints(2D)`'s bit for bit.

## Files

- **New:** `src/Gradient.cs` (the spec's *The library and its tests* names it): the noise gradients, the derivative
  helpers and the gradient's transforms.
- **Changed:** `src/Fractal.cs` (the fractals with their gradient beside their value twins; the slope-damped branch of
  `In2D` and `In3D`; `Kernel` gains `SlopeDamping`); `src/Sampler.cs` (the two calls and their refusal; the not-ported
  path removed, Q4); `src/NoiseParamsException.cs` (`Unported` removed, the spec's *The interface*);
  `src/NoiseParams.cs` (`DerivativesDesign` internal); `src/Enums.cs` (`ParamsErrorKind.Unsupported`'s doc);
  `tests/Common/Compare.cs` (`OutputsPorted` gains `"gradient"`, `Sample` a branch to the gradient call, `Run` no
  longer reads `Unported`); `tests/Pending.cs` (emptied); `tests/HarnessTests.cs`; `tests/SamplerTests.cs`; the
  library's `README.md`; `spec/PORTING.md`'s *The ports*; the glossary's **Pending list** row; the root `README.md`'s
  *How it's checked*; the spec's *What increment 3's build found*.

**Names every task uses:**

- In `src/Gradient.cs`, `internal static class Gradient`: the helpers `GradVec2`, `GradVec3`, `FnsGradSign3`,
  `KernelTerm2`, `KernelTerm3`, `DInterpHermite`, `DInterpQuintic`, `DCubicLerp`, `Sign`; the twins
  `OpenSimplex2In2D`, `OpenSimplex2SIn2D`, `PerlinIn2D`, `ValueIn2D`, `ValueCubicIn2D`, `SimplexClassicIn2D` and their
  `In3D`s, each returning the derivative as a tuple; the dispatch `(double Gx, double Gy) In2D(NoiseType noise, long
  seed, double x, double y)` and `In3D` (`noise_gradient2/3`); and `TransformIn2D(NoiseType noise, double gx, double
  gy)` and `TransformIn3D(Transform3D transform, ...)` (`_transform2/3_gradient`). The twins' own helpers keep
  `scalar.py`'s names in C#'s case (`Perlin3Edge`, `TrilinearGradient`, `Value3Edge`, `ClassicTerm`, `Os2sAdd`), and
  ValueCubic's are the gradient's own, not the value path's: `CubicRowWithD2`, `CubicRowWithD3` and
  `CubicPlaneWithD3` (`_cubic_row_with_d2`, `_cubic_row_with_d3`, `_cubic_plane_with_d3`).
- In `src/NoiseParams.cs`: `DerivativesDesign` becomes `internal` (it is `private` at line 93), so
  `Sampler.GradientRefusal` can name the design path.
- In `src/Fractal.cs`: `Fractal.WithGradientIn2D(in Kernel k, long seed, double x, double y)` returning `(double
  Value, double Gx, double Gy)`, and `WithGradientIn3D` returning `(double Value, double Gx, double Gy, double Gz)`
  (`fractal2/3_with_gradient`); `Kernel.SlopeDamping`, the record's `slope_damping`.
- `Sampler`: `SamplePointsWithGradient(ReadOnlySpan<float> xs, ReadOnlySpan<float> ys, ReadOnlySpan<float> zs,
  Span<float> output, Span<float> outputGradient)` and `SamplePointsWithGradient2D(xs, ys, output, outputGradient)`,
  each with a `float[]` overload (spec, *The interface*); `outputGradient` row-major, `dims` values a point. The
  refusal is worked out once, in `new Sampler`, by `private static string? GradientRefusal(NoiseParams p)`
  (`vectorized.py: gradient_refusal`, 1689-1716) into a `string?` field, over `GradientNoises` and
  `GradientFractals`, and on `p.NoiseFractalType()`.

## Tasks

### Task 1: the call, its refusals, and the harness

Answers *The interface* and *Lengths and refusals* for the gradient calls, and *The proof* for the gradient output.

- [ ] Test first, in `tests/SamplerTests.cs`: both calls exist, in both forms, and refuse a configuration with no
  gradient with `NotSupportedException`, its message `"{call}: no gradient for this configuration: {reason}"`, the call
  `SamplePointsWithGradient` or `SamplePointsWithGradient2D` and the reason `gradient_refusal`'s sentence word for
  word, `DerivativesDesign` (already in `NoiseParams.cs`) for its design path. One test per reason, in its order:
  white noise, a warp, a perturb, cellular, PingPong, RigidMulti (the slope-damped one joins in Task 5, since `new
  Sampler` refuses that fractal until then). The refusal comes first, in both forms: before a null argument and
  before a length (Q2). Then the lengths, each refused with `ArgumentException` naming the first argument that differs,
  before anything is written: `ys`, `zs` and `output` as `xs`'s length (`SameLength`), and `outputGradient` as `dims`
  times it (`Width`); and the array form's nulls, `ArgumentNullException` naming the first. A refused length writes
  nothing: both `output` and `outputGradient` are pre-filled and checked unchanged. The span and array forms give the
  same bits (the spec's `SamplerTests`). Each test fails on a stub that accepts everything.
- [ ] The driver, as `sample_2d_with_gradient` and `sample_3d_with_gradient` (`scalar.py` 3359-3497): the point at
  `(double)(float)(x * frequency32)`, the noise's transform, `Fractal.WithGradientIn2D/3D`, the gradient's transform,
  then each component times `(double)frequency32`, stored `(float)`; the value to `output`. No warp and no perturb: the
  refusal has taken both. Until their tasks, `Gradient.In2D` and `In3D` return zeros (Tasks 2 and 3), and
  `WithGradientIn2D/3D` under a fractal return a zero value and gradient (Task 4), never throw: a throw would end the
  local vectors runs below before they print a count.
- [ ] `tests/Common/Compare.cs`: a `gradient` case goes through `SamplePointsWithGradient(2D)` by its point set's
  dimensions and is judged on `outputGradient`. Test first: `AGradientCaseIsSampledThroughTheGradientCallByItsPointSetsDimensions`,
  seen to fail with the case sampled as noise; and the judging, a hog gradient case one bit off in its last component
  failing `point 1, component <dims - 1>`, in 2D and 3D, proven to bite by a mutation of `Judge` if it passes at once,
  as increment 2's warp tests were. `Compare.Run` judges the gradient call's `NotSupportedException` as a `Fail`
  naming its reason, as it does an `ArgumentException`, so a gradient case whose record has no gradient fails rather
  than escaping the run: a test with a gradient case over PingPong, seen to throw first. `"gradient"` stays out of
  `OutputsPorted` until Task 3 and `output:gradient` in
  `Pending.Entries`, so the committed tree is green; Tasks 2 and 3 run their cases with it added locally and record
  the counts in the tick. Expect, on the zeros stub with it added: 419 pass, 64 fail.

### Task 2: the 2D gradients

- [ ] `GradVec2`, `KernelTerm2`, `DInterpHermite`, `DInterpQuintic`, `DCubicLerp`, `OpenSimplex2In2D`,
  `OpenSimplex2SIn2D`, `PerlinIn2D`, `ValueIn2D`, `ValueCubicIn2D` (with its row helper), `SimplexClassicIn2D`
  (through the 3D one: write that here, or stub it and say so in the tick), `Gradient.In2D`, `TransformIn2D`; and
  `WithGradientIn2D`'s `NONE` branch, which returns `noise_single2`'s value and the twin's gradient. `Sign` waits for
  its first caller, Task 4. The six 2D fractal-none gradient cases fail on the zeros stub, then pass in Debug and
  Release (the Rust build: 425 pass, 58 fail, with `gradient` added locally).

### Task 3: the 3D gradients, and the gradient output ported

- [ ] `GradVec3`, `FnsGradSign3`, `KernelTerm3`, `OpenSimplex2In3D`, `OpenSimplex2SIn3D` (with `Os2sAdd`),
  `PerlinIn3D` (with `Perlin3Edge`, `TrilinearGradient`), `ValueIn3D` (with `Value3Edge`), `ValueCubicIn3D` (with its
  row and plane helpers), `SimplexClassicIn3D` (with `ClassicTerm`), `Gradient.In3D`, `TransformIn3D`;
  `WithGradientIn3D`'s `NONE` branch. The six 3D fractal-none cases fail on a stub, then pass (431 pass, 52 fail with
  `gradient` added locally).
- [ ] Then `"gradient"` into `Compare.OutputsPorted` and `output:gradient` out of `Pending.Entries`. The 52 cases
  under a fractal fail until Task 4, so this step lands in Task 4's commit, as the Rust build folded it, and every
  commit stays green. The eight-thread test meets the gradient cases here, since `PortedHogCases` takes a case as soon
  as `Run` passes it: its branch goes in `SamplerTests`' `Shuffled`, not `Compare.Sample`, since every gradient case
  is a scatter with no grid. A gradient case's width is `dims`; it samples into a buffer of `n` values and an
  `outputGradient` of `n * dims`, through the gradient call, and compares `outputGradient`. Without it the
  `SamplePoints` fallback samples all 64 as noise and fails them.

### Task 4: the fractals with their gradient

- [ ] `WithGradientIn2D` and `WithGradientIn3D` for FBm, Ridged and Billow, as the Rust plan's *The fractal with its
  gradient* says: a `scale` from 1.0, each octave's noise gradient times it (`dnx = nx * scale`, `scalar.py` 3233);
  `seed++` per octave unwrapped; 2D FBm's weight derivative only below the clamp, and its weight with `PyMin`; 3D FBm
  with neither; `Sign` before `Math.Abs` in Ridged and Billow; each octave's tail in `scalar.py`'s order (3274-3279):
  `x`, `y` (and `z`) `*= lacunarity`, `scale *= lacunarity`, `amp *= gain`, then each `da* = da* * gain`. Without
  `scale`, every case under a fractal fails. The 52 cases fail on the Task 3 tree, then pass in Debug and Release:
  `vectors: 782 cases: 483 pass, 0 fail, 275 advisory, 24 unsupported`.
- [ ] `tests/SamplerTests.cs`: for every gradient case's configuration, the values the gradient call writes to
  `output` equal `SamplePoints(2D)`'s bit for bit at the case's points. It fails on a stub that leaves the amplitude
  unweighted.
- [ ] The extreme-coordinate test: every gradient noise under each of the four fractals, 2D and 3D, through the
  gradient call, at the six `Extremes`, in Debug and Release, throwing nothing. It fails first in Debug with one
  `unchecked` removed (`OpenSimplex2SIn3D`'s masked sum is the likely one, the Rust build's).

### Task 5: the slope-damped fractal, and the not-ported path removed

- [ ] `Kernel.SlopeDamping`; the slope-damped branch in `Fractal.In2D` and `In3D`, as the Rust plan's *The
  slope-damped fractal* says, branching before `Octave`, which has no case for it: each octave's gradient at the same
  seed as `n`, before `seed++`, and **not** times a `scale` (unlike Task 4's); 2D's through `TransformIn2D`, 3D's
  untransformed; `d` the running sum, `dx += gx; dy += gy` each octave (`scalar.py` 1775-1776); then
  `total += (amp * n) / (1.0 + (slopeDamping * ((dx * dx) + (dy * dy))))`, 3D's sum `((dx * dx) + (dy * dy)) + (dz *
  dz)`; FBm's weight, 2D with the `PyMin` clamp. The 24 cases fail on a stub that runs FBm, then pass in Debug and
  Release.
- [ ] A unit test holds the dimensions' difference: over 64 points, 2D's octave gradient is the transformed one, and
  3D's is not, at least one point telling each rotation apart by rounding. It fails when 3D also transforms.
- [ ] The not-ported path goes (Q4): `NoisesPorted`, `FractalsPorted` and `Unported` from `Sampler.cs`, the refusal
  branch in `new Sampler`, and `NoiseParamsException.Unported` with its constructor; and the text that names the path:
  `Sampler.cs`'s header comment and its constructor's exception doc, `Fractal.cs`'s "not ported: new Sampler refuses
  it" (its `In2D`/`In3D` exception docs and `Octave`'s default), `Enums.cs`'s `ParamsErrorKind.Unsupported` ("or not
  ported to C# yet"), and `NoiseParamsException.cs`'s first line. `Pending.Entries` is `Array.Empty<string>()`, kept
  with its stale-entry rule; `Compare.Run` judges every `Unsupported` refusal with no names, so a refused case fails
  (`ARefusalNamingNoCapabilityFailsTheSummary` holds it). `ARunJudgesTheOutputItHasNoCallForThenEveryNameTheSamplerRefusesFor`
  becomes a test that an output with no call (a made-up one) is refused as `output:<name>`. The gradient refusal's
  slope-damped test joins Task 1's, between cellular and PingPong, `gradient_refusal`'s order. The extreme-coordinate test covers the slope-damped fractal over each of the six
  noises in 2D and 3D.
- [ ] `vectors: 782 cases: 507 pass, 0 fail, 275 advisory, 0 unsupported`, in Debug and Release, as the Rust
  increment 3 counted. If the count differs, find why before going on.

### Task 6: the mutation, and the documents

- [ ] The mutation (Q5), reverted by editing: `OpenSimplex2In2D`'s `99.83685446303647` with its mantissa bit 32
  flipped, `99.83679342788022`. Run `dotnet test -c Release`; paste its summary line and first `FAIL` line into the
  pull request. It must fail exactly the 11 OpenSimplex2 2D cases of this increment and no other: `496 pass, 11 fail`,
  the 7 `hog/hog/open_simplex2_{none,fbm,fbm_weighted,billow,billow_weighted,ridged,ridged_weighted}/scatter_2d/gradient`
  and the 4 `hog/slope_damped/open_simplex2_{k0.5,k1,k1_weighted,k2}/scatter_2d`.
- [ ] The library's `README.md`: the gradient calls with an example (run as a throwaway test, then deleted), that the
  library now covers all 456 hog cases, and what the gradient call refuses. `spec/PORTING.md`'s C# line: its
  `tests/Pending.cs` is empty since increment 3. The glossary's **Pending list** row says the same of the C# list.
  The root `README.md`'s *How it's checked* names the C# port beside the Rust crate (the spec's *The documents*). The
  spec's *What increment 3's build found*, and its *The proof* line on the mutation amended: this increment's is a
  float literal's mantissa bit 32, not an integer hash constant (Q5). `uv run python tools/check.py --only docs` passes.

### Task 7: close-out

- [ ] `make check`, unpiped, after a slot from `HogShade Main` with the GPU holds file read: every stage passes,
  `test_csharp_port.py` passed and not skipped, the skipped count read beside the passed (P-41); the tests stage's
  time against increment 2's 247.7s at `873e9c7`. CI green on every leg, both `check` legs' logs showing the C# tests
  ran, each leg's minutes against `timeout-minutes` 25.
- [ ] Acceptance 8: `git diff --stat origin/main -- packages/python vectors spec` lists only `spec/PORTING.md`, a
  document.
- [ ] This plan's steps ticked with what each ran, *Built* filled in, and *Not covered* checked; the ticket's `State`
  (the C# port's three increments built) and *Where it stopped*; the handoff's lead and ports row; the journal.
- [ ] The pull request with [review-and-pr](../../../.agents/skills/review-and-pr/SKILL.md): `significant`, so the
  deliberate review. Message the coordinator with its link and anything the spec got wrong. Never merge. After the
  merge, clean up (the worktree, the local and remote branch).

## Built

*Filled in by the build.*

## The trial

Run on 2026-12-22 against `1599cdb`, as probes, as increments 1 and 2 were:

- **Bit for bit, on a gradient twin.** A scratch .NET 8 console program, C# 9, warnings as errors, compiled with the
  library's own `Hash.cs` and `Tables.g.cs`, ported `_grad_vec2`, `_kernel_term2`, `simplex2_gradient` and
  `_transform2_gradient` line for line, with the 2D driver's gradient path (the point at `(double)(float)(x *
  frequency32)`, the noise's transform, the twin, the gradient's transform, times `(double)frequency32`, stored
  `(float)`). It read `points/scatter_x` and `scatter_z` (`scatter_2d`'s axes) and
  `hog/hog/open_simplex2_none.scatter_2d.gradient.f32`. **4,096 of 4,096 points matched bit for bit, both components,
  in Debug with `CheckForOverflowUnderflow` and in Release**, at its first run. Not kept.
- **The mutation reaches a float32 output.** The same probe with the scale literal's mantissa bit 32 flipped
  (`99.83679342788022`) matched 0 of 4,096 points: Q5's mutation bites, where the literal's lowest bit would not (the
  Rust build's finding).
- **The baseline**: `dotnet test HogNoise.sln -c Release --filter FullyQualifiedName~VectorsTests` on `main` gives
  `vectors: 782 cases: 419 pass, 0 fail, 275 advisory, 88 unsupported`.
- **The case split**, from `vectors/manifest.json` (*What the cases need*): 88 cases, all `hog`; 64 `gradient` and 24
  slope-damped `noise`; 40 on `scatter_2d`, 48 on `scatter_3d`; 12 under fractal none and 52 under a fractal; 11
  OpenSimplex2 2D cases (7 gradient, 4 slope-damped), the mutation's count. Each count is the Rust plan's, and each was
  checked against the manifest, not copied (increment 2's build).
- **The library** (`1599cdb`): `Sampler` has no gradient call; `Unported` refuses only `fractal:SLOPE_DAMPED`; the
  harness's `OutputsPorted` is `{ "noise", "warp" }`; `Compare.Judge` takes a point's width from the lengths, so a
  gradient's `dims` values a point need no new rule; `NoiseParams.cs` holds `DerivativesDesign`, the refusal messages'
  design path; `Simplex.cs` holds the value path's `99.83685446303647`, and nothing else does.
- **Not run:** the library's changes. Two increments matched at their first real run under the spec's rules; the probe
  settled the one family new to C#.

## Decisions

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| Q1 | The trial | One probe, `simplex2_gradient` with the 2D driver, and its mutation | The twins are the one family no C# has run; the mutation's bite is a prediction a plan should not make unrun (ledger P-39) | A probe per twin: the build's Tasks 2 and 3 done twice |
| Q2 | The gradient call's order | The refusal first, in both forms, then the array form's nulls, then the lengths | Python refuses the configuration before it reads an array, and the spec puts the refusal before the lengths; a null is an argument slip like a length | Nulls first, as the other array forms: a caller with no gradient would be told about an argument instead |
| Q3 | Where the refusal is worked out | Once, in `new Sampler`, into a field | The sampler is immutable and shared by threads; the record cannot change under it | Each call works it out again |
| Q4 | The not-ported path, once the list is empty | Removed: `NoisesPorted`, `FractalsPorted`, `Unported` and `NoiseParamsException.Unported`; `Pending.Entries` kept empty with its stale-entry rule, and the harness failing any case `new Sampler` refuses | The spec says increment 3 removes it; the Rust crate's Q11; the empty list still guards a future feature | Keep the mechanism for a feature not yet in `scalar.py` |
| Q5 | The mutation | One: `OpenSimplex2In2D`'s scale literal, mantissa bit 32, failing exactly 11 cases. It departs from the spec's *The proof* ("an integer hash constant changed by one"), which Task 6 amends | It proves the new code is what the new cases test, and that the value path does not share the literal; the trial saw it bite; the Rust spec's increment-3 finding backs a float literal | `HashMul` again, which fails every case and says nothing about the gradients |
| Q6 | The order | The Rust build's: the call and the harness; the 2D twins; the 3D twins; the fractals with their gradient (with Task 3's porting step, so every commit is green); the slope-damped fractal | Each task's cases fail for one reason, and the slope-damped fractal needs the twins Tasks 2 and 3 prove | Slope-damped first, its gradients unproven by any gradient case |
| Q7 | The layout | `Gradient.cs` a static class of its own; the `WithGradient` fractals in `Fractal.cs` beside their value twins | The spec names `Gradient.cs`; a fractal's value and its gradient must stay operation for operation alike | Everything in `Gradient.cs`, each fractal apart from its value twin |
| Q8 | The count's check | `507 / 0 / 275 / 0`, the Rust increment 3's, with each task's count from its build | The same vectors and harness rules, and the counts were checked against the manifest | A count the build finds |

## Not covered

- The gradient through a warp, a perturb or cellular, and of PingPong, RigidMulti and the slope-damped fractal. No
  ticket: `hog_noise` refuses them, and the port follows `hog_noise`.
- A gradient call returning a new array. No ticket: the spec names the span and `float[]` forms only, as the Rust
  crate has.
- Speed: nothing measured but the tests stage's time, which this increment adds to. Its slowest test is
  [an Icebox ticket](../../plan/board/2026-12-22-a-faster-csharp-port-test.md).
- Unity, Godot, IL2CPP and Mono: [their Icebox ticket](../../plan/board/2026-12-20-the-csharp-port-inside-unity-and-godot.md).

## Terms introduced

None.
