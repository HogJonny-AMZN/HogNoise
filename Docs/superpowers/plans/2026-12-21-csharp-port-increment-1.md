# The C# port, increment 1: the library, its proof, and the smooth noises

**Status:** Accepted 2026-12-21 by the owner's merge of [PR #133](https://github.com/HogJonny-AMZN/HogNoise/pull/133)
(`4e0c4a4`, 05:26 UTC). Written from [the C# spec](../specs/2026-12-20-a-csharp-port.md), Accepted 2026-12-21
by the owner's merge of [PR #132](https://github.com/HogJonny-AMZN/HogNoise/pull/132) (`09ff79d`, 04:22 UTC), S1 to S10
as written. Its trial was probes, the decisive one a line-for-line C# `value2` matching its hog case bit for bit in Debug
and Release (*The trial*). The build ticks each step as it lands.
**Board:** [`2026-12-11-a-csharp-port`](../../plan/board/2026-12-11-a-csharp-port.md)

**Goal:** the C# library and its tests at `packages/csharp/HogNoise/`, run by `make check` and both of `ci.yml`'s
`check` legs; `NoiseParams` whole, every record case passing; `Tables.g.cs` and its command; and the five smooth noises
in 2D and 3D, the 3D transforms, FBm, Ridged and PingPong, `Sample`, `SamplePoints(2D)` and `SampleGrid`, with the
spec's 85 increment-1 hog cases bit for bit in Debug and Release.

**Who builds it:** the builder session, in its own worktree, on `feat/csharp-port-1` from `main` after this plan's merge.

## Before you start

- Read [the spec](../specs/2026-12-20-a-csharp-port.md) whole. Its *Facts*, *The interface*, *The arithmetic*, *Lengths
  and refusals*, *The proof* and *The gate* are the contract, and this plan does not repeat them. Read
  [`csharp.md`](../../standards/csharp.md), [`spec/PORTING.md`](../../../spec/PORTING.md) and
  [`vectors/README.md`](../../../vectors/README.md) (*The manifest*, *How a case is compared*).
- Port each function from `packages/python/hog-noise/src/hog_noise/scalar.py`, with
  `/// <remarks>scalar.py: <name></remarks>` on it, and read the Rust crate's port of it
  (`packages/rust/hog-noise/src/`) beside it. Each of the Rust spec's *What increment N's build found* is a rule here
  (the spec's S5). The map of `scalar.py`, with line numbers, is in *The trial*.
- **Read a point set's axes from the manifest.** `scatter_2d`'s axes are `scatter_x.f32` and `scatter_z.f32`, not
  `scatter_y.f32`; the trial lost its first run to that.
- Test first in every task: write the test, see it fail for the reason it names, then the code. A test that fails only
  because it does not compile has not been seen to fail: give the member a stub that returns a wrong value, and see the
  test fail on the value. No `NotImplementedException` is committed (csharp.md). A stub of an instance member must
  read a field: one returning a constant fails the build with `CA1822` ("can be marked as static").
- **Both projects build at `AnalysisLevel` `latest-recommended`** (Q8), so the tests write `CultureInfo.InvariantCulture`
  for every number parsed or formatted (`CA1305`) and `StringComparison.Ordinal` for every `StartsWith` and `EndsWith`
  (`CA1310`); the library's messages format numbers with `InvariantCulture` too, though no analyzer asks. `dotnet
  format --verify-no-changes` fails on a fixable analyzer diagnostic as well as on whitespace.
- Before any full gate (`make check`), read the GPU holds file and honour a hold, and ask `HogShade Main` for a slot on
  the machine's schedule, telling it the result when the gate ends. `dotnet` alone uses no GPU.
- Revert a mutation by editing the file, not by copying an old one back: a build tool that sees an old time stamp can
  reuse the mutated build (the Rust build's Task 1).

## Files

The spec's *The library and its tests* lists every file and its job. This increment creates all of them; `Cellular.cs`,
`Fns.cs`, `Warp.cs`, `Perturb.cs` and `Gradient.cs` come in increments 2 and 3. It also changes `.gitattributes`,
`.gitignore`, `Makefile`, `.github/workflows/ci.yml`, `tests/test_boundaries.py`, `framework.toml`,
`apps/hog-noise-tools/pyproject.toml`, `spec/PORTING.md`, `Docs/README.md`, `Docs/glossary.md` and every `NOTICE`.

**Names every task uses:**

- In `src/Hash.cs`, `internal static class Hash`: `long Wrap32(long v)`, `long FastFloor(double f)`,
  `long FastRound(double f)`, `double PingPong(double t)`, `double PyMin(double a, double b)`,
  `double PyMax(double a, double b)`, and the constants of `scalar.py` in PascalCase (`PrimeX`, `PrimeY`, `HashMul`).
  Every other helper is its `scalar.py` name in PascalCase without the leading underscore: `Hash2`, `Hash3`,
  `ValCoord2`, `ValCoord3`, `GradCoord2`, `GradCoord3`, `Lerp`, `InterpHermite`, `InterpQuintic`, `CubicLerp`.
- The noises, each `internal static double`, named `<Noise>In2D` and `<Noise>In3D` so no name has an underscore:
  `ValueIn2D` (`value2`), `PerlinIn2D`, `ValueCubicIn2D`, `OpenSimplex2In2D` (`simplex2`), `OpenSimplex2SIn2D`
  (`simplex2s`), and the `In3D` five (`value3`, `perlin3`, `value_cubic3`, `opensimplex2_3`, `opensimplex2s_3`); the
  dispatch `Noise.SingleIn2D` and `Noise.SingleIn3D` with `noise_single2/3`'s arguments; the transforms
  `Transforms.Apply2D` and `Transforms.Apply3D` (a class named `Transform` would meet the enum `Transform3D`, the
  spec's `CS0119`).
- The pending list: `internal static class Pending` in `tests/Pending.cs` with `public static readonly string[]
  Entries`, entries `noise:<NAME>`, `fractal:<NAME>`, `warp`, `perturb` and `output:<name>`, names as the schema's
  (`EnumNames.Name`); `Capabilities.Of(Case c)` in `tests/Common/Capabilities.cs`, in the order noise, fractal (when not
  `NONE`), `warp`, `perturb`, output (when not `noise`), as the Rust harness's `capabilities`.
- The refusal: `new Sampler` throws `NoiseParamsException` with `Kind` `Unsupported` and `internal
  IReadOnlyList<string> Unported`, **every** capability of the record it has not got, in the order noise, fractal,
  `warp`, `perturb`, as the Rust crate's `unported` returned them (the spec's *The interface*, amended by this plan:
  one name would leave every later entry stale). An output's capability (`output:warp`, `output:gradient`) is refused
  by the harness, since its call does not exist until its increment (Q2): the harness checks the output first, before
  `new Sampler`, and the names it judges are `output:<name>` (when not ported) followed by the refusal's `Unported`.
  Each must be on `Pending.Entries` and in `Capabilities.Of`; an entry no case is refused for is stale.
- `Verdict` in `tests/Common/Compare.cs`: `Kind` (`Pass`, `Fail`, `Advisory`, `Unsupported`) and `Message`.
- `Repository.Root` in `tests/Common/Repository.cs` (the spec's walk up to `global.json` and `vectors/manifest.json`).

## Tasks

### Task 1: the solution, the projects, the repository, and the gate's way in

Answers *The library and its tests*, *The gate*, *CI* and *The repository*, S6, S7 and S10; acceptance 1, 4 and 6.

- [x] *(The 17 error-path tests failed on a stub returning nothing, `17 failed`; then 16 passed and the real run failed for the right reason, `dotnet restore HogNoise.sln --locked-mode exited 1`, no solution yet.)* Test first, `tests/test_csharp_port.py`, as `tests/test_rust_crate.py` is built (`REQUIRE_DOTNET`, a
  `run_the_library(root)` and a fake `subprocess.run`): the error paths the spec's *The gate* lists, each its own test
  and each seen to fail on a stub, `uv run pytest tests/test_csharp_port.py`:
  - a nonzero exit fails naming the command and its output;
  - every command runs from the root, in the spec's order, with `DOTNET_CLI_TELEMETRY_OPTOUT=1` and `DOTNET_NOLOGO=1`;
  - a `dotnet` that cannot start (`FileNotFoundError` from the run) fails;
  - the switch's four cases: `1` with no `dotnet` fails, `CI` set without the switch skips naming `ci.yml`'s `check`
    job, unset with no `dotnet` skips, any other value (`yes`) fails naming the value;
  - a restore failing with `NU1301` skips with NuGet's message where `dotnet` is not required, and fails where it is;
    a restore failing otherwise fails.
- [x] *(Each helper with parametrised mutations; each real-file test seen to fail on its file mutated (the README moved, a byte on `NOTICE`, the BOM back on the solution, the switch `"0"`, a `Math.Min` in `src/`, `AnalysisLevel` lowered), each reverted by editing. The overflow check is the element form, `Condition` on `CheckForOverflowUnderflow` itself; the banned-math scan leaves `bin/` and `obj/` out, whose generated sources first made it pass.)* The structure tests in the same file, each seen to fail on a mutation of what it reads: the README; `LICENSE`
  and `NOTICE` equal the root's byte for byte; each property of `src/HogNoise.csproj` the spec's *The gate* names;
  no `AllowUnsafeBlocks`; `HogNoise.sln` with no BOM and LF; `ci.yml`'s `check` job's `setup-dotnet` step reading
  `global.json` and its tests step setting `HOG_NOISE_REQUIRE_DOTNET` to `"1"`. And the pattern: a function
  `banned_math(text) -> list[str]` over every `src/*.cs`, with its own parametrised test that it finds each of
  `Math.Min`, `Math.Max`, `Math.Clamp`, `Math.Pow` and `MathF` and nothing in a line that has none.
- [x] *(The one NUnit test is `Repository.Root`, seen to fail on a stub returning its start (`2 failed`). `dotnet sln add` wrote the BOM and CRLF, stripped by a script; `git ls-files --eol` shows every C# file `i/lf attr/text eol=lf`.)* The files: `global.json`, `.editorconfig`, `HogNoise.sln` (written by `dotnet new sln` and `dotnet sln add`, then
  saved without its BOM and with LF), `src/HogNoise.csproj` and `tests/HogNoise.Tests.csproj` with the spec's
  properties and versions, both `packages.lock.json` (from `dotnet restore`), `README.md` (a stub), `LICENSE` and
  `NOTICE` copied byte for byte; one NUnit test that passes. `.gitattributes`, `.gitignore`, `tests/test_boundaries.py`
  and `framework.toml`'s override reason as the spec's *The repository* says. The comment on ai-first-template#649 is
  not posted by the build: Task 10 hands its text to the coordinator.
- [x] *(`59 passed in 11.40s`. Planted: `Failed: dotnet test HogNoise.sln -c Debug --no-build exited 1:` ... `Failed PlantedFailure` ... `planted failure`; removed, `1 passed`.)* `uv run pytest tests/test_csharp_port.py` passes with `dotnet` on `PATH`. Then prove the path bites: add an
  `Assert.Fail("planted failure")` test, see the gate test fail with `dotnet test` naming it, and remove it.
- [x] *(At `090fa10`: all 9 stages passed, 5365 passed, 2599 skipped; the tests stage 82.7s against 163.0s at `815a243` (that gate failed two Makefile tests, Task 2's note), so no cost to see from the C# tests on this machine. `test_csharp_port.py` alone with `HOG_NOISE_REQUIRE_DOTNET`: 59 passed.)* `ci.yml`: the spec's *CI* step and env. `make check` passes; note the tests stage's time against the last full
  gate's (the spec's risk about time).
- [x] *([PR #136](https://github.com/HogJonny-AMZN/HogNoise/pull/136) at `aa15408`, the owner's go typed 2026-12-21. Both legs green. `setup-dotnet` installed nothing: global.json's `latestPatch` took the runner's 8.0.428 (same 4xx band, S10 allows it), so this step's "installing 8.0.417" was wrong; the bits held on it. `HOG_NOISE_REQUIRE_DOTNET: 1` on both, and the NuGet cache saved on both (`dotnet-cache-Linux-…`, `dotnet-cache-Windows-…`), so restore ran and nothing skipped.)* With the owner's go typed in the builder's session, push the branch as a draft pull request: both
  `ubuntu-latest` and `windows-latest` must show `setup-dotnet` installing 8.0.417 and `test_csharp_port.py` run, not
  skipped, and the NuGet cache saved. This settles the spec's risk about `setup-dotnet` before any noise.

### Task 2: the tables and their command

Answers *The tables* and S4; acceptance 5.

- [x] *(`18 failed, 1 passed` on a stub `main` returning 0 and writing nothing (the one, `--check` passing after a write, constrains nothing alone); then `19 passed`. Added: a manifest listing a table with no sha256 is refused, and the bits in the file are each `.f32` file's.)* Test first, `apps/hog-noise-tools/tests/test_gen_csharp_tables.py`, on a temporary copy of `spec/` reached by
  monkeypatching the module's `SPEC_DIR` and `OUT_FILE`, as `test_gen_spec.py` reaches `gen_spec`'s (the command
  takes only `--check`, as `hog-noise-spec` does): the
  command writes `Tables.g.cs`, and a second run writes the same bytes; `--check` passes on it and exits 1 naming the
  file when it is missing or one byte differs; each refusal the spec lists exits 1 with its message and writes nothing
  (a table file missing; one unreadable; a length not four bytes times 256, 256, 512 or 1,024; a sha256 not the
  manifest's; `spec/manifest.json` missing; the manifest not listing a table); a failure while writing leaves no
  temporary file; the written file is UTF-8 without a BOM, LF, with a final newline; and the repository's
  `Tables.g.cs` passes `--check`. `uv run pytest apps/hog-noise-tools/tests/test_gen_csharp_tables.py`.
- [x] *(`Tables.g.cs` 31,071 bytes; `make spec` writes `spec/` unchanged, then it; `hog-noise-csharp-tables --check` is current. The help line first broke `make help` twice, on an apostrophe and a semicolon in `echo`.)* `gen_csharp_tables.py`, the console script `hog-noise-csharp-tables` in `apps/hog-noise-tools/pyproject.toml`
  (then `uv sync`), and `make spec` running it after `hog-noise-spec`. Generate `src/Tables.g.cs`.
  *Changed in the build (a two-way door): the first full gate, at `815a243`, failed `test_tooling.py` twice: a recipe
  is one `uv` command (composition belongs in `tools/`), and the help line's `C#` gave `sh` a `#`. The tables have
  their own target, `make csharp-tables`, run after `make spec`; a stale `Tables.g.cs` still fails `TablesTests` and
  `test_gen_csharp_tables.py`.*
- [x] *(One bit pattern changed in `Tables.g.cs` (`0x3F7DCF55u` to `...56u`): `Failed EachTableIsItsFileValueByValueInBits("gradients_2d")`, `gradients_2d[1]`, `Expected: 1065209685 But was: 1065209686`; regenerated, `7 passed`. The reader is `PortSpec.Verified` in `tests/Common/Manifest.cs`, which checks a file's sha256 against `spec/manifest.json` first. `CA1859` refused an `IEnumerable<string>` test source.)* Test first, `tests/TablesTests.cs`: each table equals its `spec/tables/*.f32` value by value in bits, each file
  is its manifest's sha256, and each table's length the manifest's count; seen to fail on a `Tables.g.cs` with one
  value changed, then regenerated.

### Task 3: `NoiseParams`, whole

Answers *The interface* (the enums, `EnumNames`, `NoiseParams`, `NoiseParamsException`, the derived values), S1 and
S2; acceptance 3.

- [x] *(On stubs that read a field and return the wrong value (C#'s member names for the schema's, `FromFields` ignoring its input): `Failed: 3`, `265 mismatches`, `Expected: "OPEN_SIMPLEX2" But was: "OpenSimplex2"`. The reader is `Json.Value` in `tests/Common/Manifest.cs`, with its own test of the number rule; `CA1861` and `CA1870` asked for a cached `SearchValues<char>`.)* Test first, `tests/RecordCaseTests.cs`, with `Repository.Root` and the port spec's reader in
  `tests/Common/Manifest.cs` (`System.Text.Json`; the spec's JSON number rule; `spec/params.schema.json` and
  `spec/params.cases.json` checked against `spec/manifest.json`'s sha256 first, a mismatch failing with the file's
  name): every record case as the spec's `RecordCaseTests` says, `kernel_args` compared element by element (a `long`
  to a `long`, a `double` bit for bit), a refused case's `Field` as well as its `Kind`; the defaults; each enum's
  values against `x-values`; `TryFromName` and `TryFromAlias` against the schema's names and `x-aliases`, and each
  refusing a name not there. All 56 cases run, `bool_for_int` among them: the test fails if fewer than 56 ran.
- [x] *(`11 passed`, all 56 cases, in Debug and Release through the gate test. `Validated` also refuses an enum set to no member's value, where Python's construction makes each enum from its value first (`NoiseType(99)` raises); `ParamsErrorKind` shares `Enums.cs`.)* `src/Enums.cs`, `src/NoiseParams.cs`, `src/NoiseParamsException.cs`. Port `__post_init__`'s refusals in its
  order; `FromFields`' type refusals come before construction; `FractalBounding()` from `params.py`'s
  `fractal_bounding`, in `double`. Every record case passes, in Debug and Release.
- [x] *(`tests/NoiseParamsTests.cs`, `21 passed`; seen to fail on three mutations, each reverted by editing: `Validated` working on `this` (1 failed), `Clone` returning `this` (2 failed), a null read as 0 (1 failed). Added: an `int` and a `float` read as `long` and `double`, an enum out of range refused by `Validated`, unknown keys named sorted with no field.)* Unit tests beside them: `Validated()` leaves the record it is called on unchanged, and `Clone()` is a copy that,
  changed, changes nothing; a field given twice to `FromFields` keeps its last value; `null` and a type not in the
  spec's list (a `decimal`) are refused naming the field.

### Task 4: the proof's harness, everything pending

Answers *The proof* and S8.

- [x] *(44 tests (the Rust harness's, ported, and three of `Compare.Run`'s refusals), constant arrays through a `params` helper `V` for CA1861; all 44 failed against the stubs, then passed in Debug and Release, the link test run, not skipped.)* Test first, `tests/HarnessTests.cs`: every item of the spec's `HarnessTests`, each with its message, and each
  compare rule on made-up data, passing and failing: `points` with `scale`, `coordinate_scaled`, `within` and
  `min_correlation`, and `shape`. NaN counts as past a bound, as `conformance.py` holds it. Seen to fail against stubs
  of `Manifest`, `Compare` and `Capabilities` that return wrong values.
- [x] *(`Vectors.Load`, `Compare` (`Judge`, `Run`, `Sample`, `FortranOrder`), `Capabilities` (`Of`, `Refused`, `Summarise`), `Pending.Entries`, `VectorsTests`. Mutation: `perturb` taken off the list failed the run naming each perturb case; reverted by editing.)* `tests/Common/Manifest.cs`'s vectors reader, `Compare.cs`, `Capabilities.cs`, `tests/Pending.cs`, and
  `tests/VectorsTests.cs` choosing the call as the spec says and writing a count per verdict with
  `TestContext.WriteLine`.
- [x] *(`Sampler.cs`, `Fractal.cs` (`Kernel`, the `NONE` arm), `Noise.cs` (the default arm), and `Hash.cs` with `Wrap32` alone for the seed; `Transforms.Apply2D/3D` join the point path in Task 5 with `Transform.cs`. 66 tests pass in Debug and Release; `vectors: 782 cases: 0 pass, 0 fail, 0 advisory, 782 unsupported`, no `FAIL` line; `dotnet format --verify-no-changes` exits 0; `test_csharp_port.py` 59 passed.)* `src/Sampler.cs` with `new Sampler` refusing every capability, and `Pending.Entries` listing them all. Its
  calls (`Sample`, `SamplePoints(2D)`, `SampleGrid`) are written whole, down to the 2D and 3D fractal's `NONE` arm
  and `Noise.SingleIn2D/3D`, whose `switch` has an arm per ported noise (none yet) and a default throwing
  `InvalidOperationException` naming the noise: an invariant `new Sampler` keeps, not a placeholder. Nothing reaches
  it while every case is refused. `dotnet test` passes in Debug and Release with
  `vectors: 782 cases: 0 pass, 0 fail, 0 advisory, 782 unsupported` and no entry stale.

### Task 5: the hash, Value and Perlin, the transforms, `SampleGrid`: the first bits

Answers *The arithmetic* and S5. Q3: Value alone, first.

- [x] *(`tests/HashTests.cs`, 21 cases (the plan's, -0.0 against 0.0, and the hashes against scalar.py's formula): 18 failed on stubs (the 3 others are where a stub's 0 or identity is right), then 21 passed.)* `src/Hash.cs`, with unit tests that fail on stubs and then pass: `Wrap32(1L << 31)` is `-(1L << 31)`;
  `FastFloor(-1.0)` is `-2`, `FastFloor(-0.5)` `-1`, `FastFloor(0.0)` `0`, `FastFloor(1.5)` `1`; `FastRound` at
  `±0.5` and `±1.5`; `PingPong` at 0.5, 1.5 and 2.5; `PyMin` and `PyMax` against Python's `min` and `max` with NaN
  first and second (Python keeps the first argument: `min(nan, 1.0)` is `nan`, `min(1.0, nan)` is `1.0`).
- [x] *(With `noise:VALUE` off the list and the noise a stub returning 0.0, exactly the six failed (`value_none` on `grid_y0`, `scatter_2d`, `scatter_3d`, for `fnl` and `fns`), then passed: `6 pass, 0 fail, 5 advisory, 771 unsupported`, Debug and Release.)* `ValueIn2D`, `ValueIn3D` and `src/Transform.cs` (`Transforms.Apply2D`, `Transforms.Apply3D`) first, alone:
  remove `noise:VALUE` from `Pending.Entries`, see the six Value hog cases with fractal `NONE` (two `grid_y0`, two
  `scatter_2d`, two `scatter_3d`) fail on the value with the noise a stub returning 0.0, then pass, through Task 4's
  `SampleGrid` and `SamplePoints(2D)` (Q6).
- [x] *(Its twelve `NONE` cases failed with the noise a stub, then passed: `18 pass, 0 fail, 16 advisory, 748 unsupported`, Debug and Release, 87 tests; `dotnet format` exits 0.)* `PerlinIn2D` and `PerlinIn3D`; remove `noise:PERLIN`. Every hog case with Value or Perlin and fractal `NONE` passes bit for bit
  in Debug and Release, the `IMPROVE_XY` and `IMPROVE_XZ` rotations among them.

### Task 6: OpenSimplex2 and OpenSimplex2S

- [x] *(With both off the list and the four noises stubs returning 0.0, exactly their twelve `NONE` cases failed (`simplex_none` with its two rotations, and `simplex_smooth_none`, on the three point sets), then passed: `30 pass, 0 fail, 28 advisory, 724 unsupported`, Debug and Release.)* `OpenSimplex2In2D`, `OpenSimplex2In3D` (its second lattice at `~seed`), `OpenSimplex2SIn2D`,
  `OpenSimplex2SIn3D`; remove `noise:OPEN_SIMPLEX2` and `noise:OPEN_SIMPLEX2S`. Their fractal-`NONE` hog cases pass
  bit for bit in both configurations, each seen to fail first with its noise dispatched as 0.0.
- [x] *(`SamplerTests.OpenSimplex2In3DAtAnExtremeCoordinateThrowsNothing`, five values on each axis and all three. With the `unchecked` on `i1 - (xNSign * PrimeX)` removed, four of five threw `OverflowException` in Debug (NaN takes the z branch, every comparison false); reverted by editing, 92 tests pass in Debug and Release.)* `OpenSimplex2In3D` at ±infinity, NaN and 1e30 throws nothing in Debug, as it lands: its `x_nsign * PRIME_X` is
  where the Rust debug build's overflow check fired. Seen to throw `OverflowException` first with that `unchecked`
  removed. Task 8 covers every other noise.

### Task 7: ValueCubic and the three fractals

- [x] *(With the four off the list, ValueCubic a stub and the three fractals returning 0.0, 55 cases failed on the value: `30 pass, 55 fail, 87 advisory, 610 unsupported`, none stale. Then all passed. The 3D helpers take `scalar.py`'s own arguments, not arrays, so a sample allocates nothing.)* `ValueCubicIn2D`, `ValueCubicIn3D` and their helpers; the 2D and 3D fractals for `NONE`, `FBM`, `RIDGED` and
  `PING_PONG`. Keep the 2D FBm's clamp (`PyMin(n + 1.0, 2.0)`) and the 3D FBm without it, as `scalar.py` 1773 and 1840
  have them. Remove `noise:VALUE_CUBIC`, `fractal:FBM`, `fractal:RIDGED` and `fractal:PING_PONG`; see the cases fail
  with the fractal a stub returning 0.0, then pass.
- [x] *(`vectors: 782 cases: 85 pass, 0 fail, 87 advisory, 610 unsupported` in Debug and Release, `genasgrid_opensimplex2_fbm_scales_0.7_1.0_1.3` among the passes; `Pending.Entries` is the twelve; 92 tests; `dotnet format` exits 0.)* The 85 increment-1 hog cases pass bit for bit in Debug and Release, the genasgrid one included:
  `vectors: 782 cases: 85 pass, 0 fail, 87 advisory, 610 unsupported`, as the Rust crate's increment 1 counted. If
  the count differs, find why before going on. `Pending.Entries` is exactly the Rust increment's twelve:
  `noise:CELLULAR`, `noise:WHITE_NOISE`, `noise:SIMPLEX_CLASSIC`, `fractal:BILLOW`, `fractal:RIGID_MULTI`,
  `fractal:SLOPE_DAMPED`, `fractal:DOMAIN_WARP_PROGRESSIVE`, `fractal:DOMAIN_WARP_INDEPENDENT`, `warp`, `perturb`,
  `output:warp`, `output:gradient`.

### Task 8: the sampler's contract

Answers *Lengths and refusals* (S3) and the spec's `SamplerTests`. The gradient refusal waits for increment 3's call.

- [x] *(Before the checks, the 9 length and shape tests failed; the rest each failed on a mutation, reverted by editing: `Sample` rounding `z + 1e-3` (`SampleRounded...`), the 2D array form swapping its axes (`TheSpanAndArrayForms...`), `Params` returning its own record (`ParamsIsACopy...`), no `Validated()` (`ARecordSetOutOfRange...`), `ValueIn2D`'s `x0 * PrimeX` checked (12 Value configurations threw `OverflowException` in Debug), and a shared `_scratch` field (83 of 85 thread cases failed). The length rule is Rust's: `xs` sets it, and the first argument differing is named.)* Test first, `tests/SamplerTests.cs`, each seen to fail on a mutation of what it holds:
  - each of S3's length and shape refusals throws its exception naming the argument, with the output pre-filled and
    checked unchanged: an input or output of the wrong length, for each call; a shape axis negative; a shape whose
    product passes `int.MaxValue`; a `start` whose last cell overflows `long`;
  - `(float)Sample(x, y, z)` equals `SamplePoints`' output, over 64 points, bit for bit;
  - the span and `float[]` forms of each call give the same bits;
  - a record set out of range without `Validated()` (`Octaves = 0`; a refused one) is normalised or refused by
    `new Sampler`; `Params` returns a copy that, changed, changes nothing;
  - every noise, fractal and transform of this increment at ±infinity, NaN and 1e30 throws nothing in Debug
    (overflow checked) and Release, seen to throw `OverflowException` in Debug first with one `unchecked` removed;
  - for each ported hog case, one sampler shared by eight threads, each sampling the case's points in its own order,
    20 rounds, gives the single-threaded bits.
- [x] *(`SameLength` and `Cells` (a negative axis, a product past `int.MaxValue`, a last cell past `long.MaxValue`), before anything is written or allocated. 250 tests pass in Debug and Release, still `85 pass, 0 fail, 87 advisory, 610 unsupported`; `test_csharp_port.py` passes.)* The checks in `Sampler.cs` that make them pass, before anything is written.

### Task 9: the mutation, and the documents

Answers acceptance 7 and *The documents*.

- [x] *(`0x27D4EB2D` to `...2E`, `dotnet test -c Release`: `vectors: 782 cases: 0 pass, 85 fail, 87 advisory, 610 unsupported`, the first `FAIL hog/fnl/cubic_fbm/grid_y0: 16384 of 16384 values differ in their bits; the first, at point 0, is 0.0136866756, the file's -0.0135151371`; reverted by editing.)* The mutation: change `HashMul` by one, run `dotnet test -c Release`, see `VectorsTests` fail naming cases, then
  revert by editing. Paste the summary line and the first `FAIL` line into the pull request.
- [x] *(Its example ran as a throwaway test (the grid 65,536 values, `(float)Sample` at `x = 1.5` equal to `SamplePoints'`) and was deleted. *The ports*, `Docs/README.md` (the README, the spec and this plan), the glossary row, and `NOTICE` at the root and its five copies. `check.py --only docs` passes; the three test files, 130 passed.)* The library's `README.md` in full, as the spec's *The documents* says, its example run as a throwaway test and
  deleted; `spec/PORTING.md`'s *The ports*, `Docs/README.md`, the glossary's **Pending list** row, and every `NOTICE`
  (the root's and each copy the byte-for-byte tests hold) naming `Tables.g.cs`'s tables as FastNoiseLite's.
  `uv run python tools/check.py --only docs` passes, and `uv run pytest tests/test_csharp_port.py tests/test_rust_crate.py
  packages/python/hog-noise/tests/test_member_files.py` holds the copies equal.

### Task 10: close-out

- [x] *(`make check` at `090fa10` in HogShade's slot: 9 stages, 5365 passed; `test_csharp_port.py` 59 passed with `HOG_NOISE_REQUIRE_DOTNET`. CI on [PR #136](https://github.com/HogJonny-AMZN/HogNoise/pull/136) at `aa15408`: all 15 checks green; both `check` legs set `HOG_NOISE_REQUIRE_DOTNET: 1` and saved the NuGet cache. *Time against the limit* written under *Built*.)* `make check`, unpiped, after a slot from `HogShade Main`: every stage passes, `test_csharp_port.py` passed and
  not skipped. CI green on every leg; both `check` legs' logs show the C# tests ran. Write a *Time against the limit*
  line under *Built*: each `check` leg's minutes against `timeout-minutes` 25, which stays unless a leg passed 80%.
- [x] *(Against `origin/main` at `4e0c4a4`: `packages/python/hog-noise/NOTICE | 3 ++-` and `spec/PORTING.md | 3 +++`, nothing else.)* Acceptance 8: `git diff --stat origin/main -- packages/python vectors spec` lists only
  documents: `spec/PORTING.md` and `packages/python/hog-noise/NOTICE`.
- [x] *(Every step ticked; *Built* with *Time against the limit*; the spec's *What increment 1's build found*, nine points; the ticket names increment 2's plan as next.)* This plan's steps ticked with what each ran; *Built* filled in; the spec's *What increment 1's build found*
  written; the increment-2 plan named in the ticket as next.
- [x] *(Ticket In review, *Where it stopped* and its log; the handoff's lead and *Ports* row; the journal's Task 10 section.)* The ticket's `State` and *Where it stopped*; the handoff's ports row; the journal.
- [ ] The pull request out of draft, with [review-and-pr](../../../.agents/skills/review-and-pr/SKILL.md). Message the
  coordinator with its link, anything the spec got wrong, and the text for the comment on ai-first-template#649 (the
  race with `dotnet`, 1 run in 12), which the coordinator posts with the owner's go. Never merge. After the merge,
  clean up (the worktree, the local and remote branch).

## Built

Built 2026-12-21 on `feat/csharp-port-1`, in [PR #136](https://github.com/HogJonny-AMZN/HogNoise/pull/136), by the builder session:

- **The library**, `packages/csharp/HogNoise/src`: `Enums.cs`, `NoiseParams.cs` and `NoiseParamsException.cs` (the
  record whole), `Tables.g.cs` (generated), `Hash.cs`, `Transform.cs`, `Noise.cs` (the dispatch, Value, Perlin,
  ValueCubic), `Simplex.cs` (OpenSimplex2 and OpenSimplex2S, 2D and 3D), `Fractal.cs` (none, FBm, Ridged, PingPong),
  `Sampler.cs`. No `PackageReference`, no `unsafe`.
- **The proof**: `vectors: 782 cases: 85 pass, 0 fail, 87 advisory, 610 unsupported`, Debug and Release; all 56
  record cases; the four tables bit for bit; `Pending.Entries` the twelve named in Task 7; 250 tests. The mutation
  failed all 85 by name.
- **Every noise matched at its first real run** after the stub that proved its cases could fail. No hog case missed
  by a bit, so find-the-cause was never needed.
- **The gate**: `tests/test_csharp_port.py` with `HOG_NOISE_REQUIRE_DOTNET`; `ci.yml`'s `check` job sets up the SDK
  from `global.json` and requires it. The first full gate failed `test_tooling.py` twice, on the Makefile (Task 2's
  note); the tables have their own target, `make csharp-tables`.
- **Where the build differs from the spec**, recorded in its *What increment 1's build found*: a `partial class
  Noise` over `Noise.cs` and `Simplex.cs`, a `Kernel` struct in `Fractal.cs`, and `make csharp-tables`.
- **The SDK on CI is the runner's, not the pin's.** `latestPatch` took the 8.0.428 both runners carry; the bits held
  on it, as on this machine's 8.0.417.
- **Time against the limit**: `ubuntu-latest` 3m49s and `windows-latest` 4m12s, of `timeout-minutes` 25 (17%), so
  the limit stays.

## The trial

Run on 2026-12-21 against `09ff79d`, as probes, as the Rust increment 1's was (its Q1):

- **Bit for bit, on a real case.** A scratch .NET 8 console program, C# 9, warnings as errors, ported `_wrap32`,
  `_hash2`, `_val_coord2`, `_fast_floor`, `_lerp`, `_interp_hermite` and `value2` line for line (`long` in `unchecked`
  with `Wrap32`, `double`, the frequency multiply as `(double)(float)(x * frequency32)`) and read
  `vectors/points/scatter_x.f32`, `scatter_z.f32` and `hog/fnl/value_none.scatter_2d.f32` (seed 12345, frequency
  0.01). **4,096 of 4,096 points matched bit for bit, in Debug with `CheckForOverflowUnderflow` and in Release.** Its
  first run matched none: it read `scatter_y.f32`, which is not the point set's second axis (*Before you start*). The
  program is not kept; Task 5 builds the same functions in the library.
- **The toolchain**, from the builder session's trial on 2026-12-20, is in the spec's *Facts*: the SDK, the packages'
  versions, locked restore, the formatter's line endings, `bin/` and `obj/`, and the live-layers race.
- **The case split** is the spec's: 85 hog cases need only increment 1's capabilities, every original case of them
  `advisory`. The Rust crate's increment 1 counted `85 pass, 0 fail, 87 advisory, 610 unsupported` on the same
  vectors.
- **The map of `scalar.py`** at `09ff79d`:
  - Helpers 123-213 (`_wrap32` 123, `_hash2` 129, `_val_coord2` 139, `_fast_floor` 171, `_fast_round` 180, `_lerp`
    187, `_interp_hermite` 192, `_ping_pong` 208).
  - `simplex2` 216; `simplex2s` 263; `perlin2` 345; `value2` 364; `value_cubic2` 379.
  - `opensimplex2_3` 428; `opensimplex2s_3` 500; `perlin3` 777; `value3` 806; `value_cubic3` 851.
  - `noise_single2/3` 1663, 1684; `_transform2/3` 1705, 1714; `fractal2` 1738; `fractal3` 1803.
  - `sample_one_2d/3d` 1874, 1961; `sample_2d` 2059; `sample_3d` 2155; `sample_grid` 2321.
- **Not run:** the library, its harness, the gate test and CI's `setup-dotnet`; Task 1 proves the last on both runners
  first.

## Decisions

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| Q1 | The trial | Probes, with the one that could sink the port (bit for bit in Debug and Release) run for real | The Rust increment 1's Q1; the toolchain was tried the day before | A trial branch of increment 1 |
| Q2 | An output not yet built | Refused by the harness as `output:<name>` while that entry is pending, as the Rust harness's `OUTPUTS_PORTED`; `new Sampler` refuses only by params | `WarpPoints` and `SamplePointsWithGradient` do not exist until their increments, so there is nothing to refuse inside the library | Stub calls that throw. A placeholder csharp.md forbids |
| Q3 | The first noise | Value, alone, before anything else | The shortest path through the hash, the floor quirk and the frequency multiply, and the trial matched it | OpenSimplex2, the default noise, with more to get wrong |
| Q4 | CI first | A draft pull request after Task 1, proving `setup-dotnet` and the NuGet cache on both runners | The one thing the trial could not run, and it gates every later task's CI | Find out at the end |
| Q5 | Method names | `<Noise>In2D` and `<Noise>In3D`, the `scalar.py` name in each remark; `Transforms.Apply2D/3D` | No underscores (`opensimplex2_3`), no class or method meeting the enum `Transform3D` | `scalar.py`'s names in PascalCase with underscores |
| Q6 | The calls' task | Task 4 writes `Sample`, `SamplePoints(2D)` and `SampleGrid` whole, so the first noise is proven through them | The Rust build found the grid cases need `sample_grid` from the first noise; Value's six cases use all three calls | Each call with the noise that first needs it. Splits the first noise's proof |
| Q8 | The tests' analyzers | `latest-recommended`, as the library's, with `InvariantCulture` and `Ordinal` written | Reading JSON numbers wants the invariant culture anyway; one standard for both projects | The default level. Builds clean, and leaves culture-dependent parsing unflagged |
| Q9 | The refusal's names | `Unported`, every missing capability, amending the spec's single `Capability` | With one name, every pending entry past the first is stale and Task 4 cannot pass (the builder check) | One name. The stale rule fails |
| Q7 | The sampler's contract | Its own task (8), after the bits | A reviewer can refuse the contract and accept the bits; the threads test needs every noise | Spread over Tasks 4 to 7 |

## Not covered

- Increments 2 and 3: their own plans (S9).
- Unity, Godot, IL2CPP and Mono: [their Icebox ticket](../../plan/board/2026-12-20-the-csharp-port-inside-unity-and-godot.md).
- Speed: nothing measured but the tests stage's and the `check` legs' time.

## Terms introduced

None. **Pending list** is the Rust spec's; Task 9 names the C# port's list in its row.
