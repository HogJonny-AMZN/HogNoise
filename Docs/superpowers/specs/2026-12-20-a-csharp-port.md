# Spec: the C# port, a pure C# library held to the hog set bit for bit

**Status:** Accepted 2026-12-21 by the owner's merge of [PR #132](https://github.com/HogJonny-AMZN/HogNoise/pull/132)
(`09ff79d`, 04:22 UTC), S1 to S10 as written; increment 1's plan is
[`2026-12-21-csharp-port-increment-1`](../plans/2026-12-21-csharp-port-increment-1.md). Written from [the C# port's design](../../design/2026-12-20-a-csharp-port.md),
Accepted 2026-12-20 by the owner's merge of [PR #131](https://github.com/HogJonny-AMZN/HogNoise/pull/131) (`c5a4ab8`,
07:13 UTC) with CS1 to CS13, and from [the Rust port's spec](2026-12-12-rust-port.md), whose shape it follows; it reads
[the port spec](../../../spec/PORTING.md). S1 to S10 are recommendations; a merge of this spec's pull request accepts
them as written.
**Board:** [`2026-12-11-a-csharp-port`](../../plan/board/2026-12-11-a-csharp-port.md)

What gets built, exactly enough that each increment's plan is a list of tasks and a reviewer can check the result
against this page. The design says why; this page says what the library is and how it is proven.

## Facts this rests on

Read from the code at `c5a4ab8`:

- **The reference is `hog_noise/scalar.py`** (3,515 lines). Everything the Rust spec's *Facts* say of it holds and is
  not repeated here: the two frequency paths, `_wrap32`, `_fast_floor`, `_fast_round` and `_ping_pong`, the math used
  (`np.sqrt`, `np.floor`, `abs`, Python's `min` and `max`), float32 tables widened before use, float64 kernels rounded
  to float32 on store, `sample` unrounded, the seed's wraps, and grid point sets sampled through `sample_grid`.
- **The Rust crate's builds found more**, each in its spec's *What increment N's build found*, and the C# port takes
  them as rules (S5): the warp path's frequency is the float32 frequency widened; `sample` rounds its point to float32
  first; `Sampler::new` checks the record again; comparisons against an enum are by value (`ret_type >=
  CELL_RET_DISTANCE`); a gradient twin builds every corner's lattice before its mask; the 2D FBm clamps with `py_min`
  and the cellular distance with `py_max`; a one-bit mutation of a float constant can be invisible.
- **The Rust crate** (`packages/rust/hog-noise/`, 4,853 lines of `src/`): `params.rs`, `tables.rs`, `hash.rs`,
  `noise.rs` (Value, Perlin, ValueCubic, the dispatch), `simplex.rs`, `cellular.rs`, `fns.rs`, `transform.rs`,
  `fractal.rs`, `warp.rs`, `perturb.rs`, `gradient.rs`, `sampler.rs`; its tests `common/mod.rs`, `vectors.rs`,
  `record_cases.rs`, `tables.rs`, `sampler.rs`, `harness.rs`, `pending.rs` (empty).
- **The vectors**: 782 cases, 456 hog (bit for bit) and 326 original (275 `advisory`, the rest `points` with a bound or
  `shape`); outputs `noise` 664, `warp` 54, `gradient` 64. By the increments of S9: **85** hog cases, then **283**,
  then **88**, as the Rust crate's; every original case increment 1 touches is `advisory`.
- **The port spec**: `spec/params.schema.json` (25 fields), `spec/params.cases.json` (56 record cases: 41 accepted,
  15 refused, `bool_for_int` among them), `spec/tables/` (`gradients_2d.f32` and `gradients_3d.f32` 256 values each,
  `rand_vecs_2d.f32` 512, `rand_vecs_3d.f32` 1,024), `spec/manifest.json` with each file's sha256.
- **The gate**: its stages are the template's (`tools/check.py`); the tests stage runs pytest over `tests`,
  `apps/*/tests` and `packages/*/*/tests` (`pyproject.toml` 52), so `packages/csharp/HogNoise/tests/` is collected and
  holds no Python. `tests/test_rust_crate.py` is the pattern for a language's gate test (`HOG_NOISE_REQUIRE_CARGO`).
- **The toolchain trial** (the builder session, 2026-12-20, nothing committed): .NET SDK 8.0.417 on this machine, its
  only SDK; netstandard2.1 with C# 9 builds with 0 warnings under warnings-as-errors; NUnit 3.14.0 with
  NUnit3TestAdapter 4.6.0 and Microsoft.NET.Test.Sdk 17.11.1 restores and runs; `dotnet restore --locked-mode` refuses a
  changed version (`NU1004`), and `dotnet test` has no `--locked-mode`; `dotnet format` checks line endings only when
  `.editorconfig` sets `end_of_line`; the gate's eight fast stages pass over C# files; `.gitignore` covers neither
  `bin/` nor `obj/`; the live-layers test failed 1 run in 12 beside a `dotnet` build. A first restore is about 17 s off
  the network, a warm `dotnet test` about 2 s.
- **Files the build touches outside the library** are project-owned in `framework-manifest.toml` (`.gitignore`,
  `.gitattributes`, `Makefile`, `.github/workflows/ci.yml`), but for `tests/test_boundaries.py`, which is managed and already under an
  override in `framework.toml`.

## What gets built

### The library and its tests

```text
global.json                          {"sdk": {"version": "8.0.417", "rollForward": "latestPatch"}}
HogNoise.sln                         the two projects below; LF, no BOM (S7)
.editorconfig                        root = true; [*.cs]: end_of_line = lf, charset = utf-8,
                                     insert_final_newline = true, indent_style = space, indent_size = 4
packages/csharp/HogNoise/
  README.md  LICENSE  NOTICE         LICENSE and NOTICE copied from the root, byte for byte
  src/HogNoise.csproj                netstandard2.1, LangVersion 9.0, Nullable enable, TreatWarningsAsErrors,
                                     AnalysisLevel latest-recommended, GenerateDocumentationFile true,
                                     CheckForOverflowUnderflow true in Debug only, IsPackable false,
                                     RestorePackagesWithLockFile, InternalsVisibleTo HogNoise.Tests,
                                     no PackageReference
  src/packages.lock.json
  src/Enums.cs                       the eight enums and their names (S1)
  src/NoiseParams.cs                 the record, its reader, its refusals, its derived values
  src/NoiseParamsException.cs
  src/Tables.g.cs                    generated (S4)
  src/Hash.cs                        Wrap32, the hashes, FastFloor, FastRound, PingPong, PyMin, PyMax
  src/Noise.cs  src/Simplex.cs  src/Cellular.cs  src/Fns.cs
  src/Transform.cs  src/Fractal.cs  src/Warp.cs  src/Perturb.cs  src/Gradient.cs
  src/Sampler.cs                     the sampler and its calls
  tests/HogNoise.Tests.csproj        net8.0; NUnit, NUnit3TestAdapter, Microsoft.NET.Test.Sdk at the trial's
                                     versions; RestorePackagesWithLockFile
  tests/packages.lock.json
  tests/Common/Repository.cs         finds the repository's root (S6)
  tests/Common/Manifest.cs           the vectors' and the port spec's readers, with the sha256 checks
  tests/Common/Compare.cs            the compare rules: hog bits, points, shape, advisory
  tests/Common/Capabilities.cs       what each case needs, for the pending list
  tests/Pending.cs                   the pending list (S8)
  tests/VectorsTests.cs  tests/RecordCaseTests.cs  tests/TablesTests.cs
  tests/SamplerTests.cs  tests/HarnessTests.cs
apps/hog-noise-tools/src/hog_noise_tools/gen_csharp_tables.py   the tables' command (S4)
apps/hog-noise-tools/tests/test_gen_csharp_tables.py
tests/test_csharp_port.py            the gate's way in (S6)
```

The source files' split follows the Rust crate's, and like it may be made coarser or finer by the build; nothing
outside the library sees it.

### The interface (CS7, made exact)

- **Enums**: `NoiseType`, `FractalType`, `Rotation3D`, `DomainWarpType`, `PerturbType`, `CellularDistance`,
  `CellularReturn`, `Transform3D`, members in C#'s naming (`OpenSimplex2`), each member's value the schema's
  `x-values`. A static class `EnumNames` gives, for each enum, `string Name(this NoiseType value)` (the member name,
  `"OPEN_SIMPLEX2"`) and `bool TryFromName(string name, out NoiseType value)`, and, for each enum the schema gives
  `x-aliases`, `bool TryFromAlias(string alias, out NoiseType value)`. The eight enums and `EnumNames` share
  `src/Enums.cs`, the one file holding several public types (csharp.md, *Names and layout*).
- **`NoiseParams`**: a `public sealed class` with the 25 fields of `spec/params.schema.json` as `get; set;`
  properties in PascalCase (`Seed`, `Frequency`, `NoiseType`, ...), C#'s types (`long` for integers, the seed
  included; `double` for floats; the enums), each defaulting to the schema's default. **`NoiseParams Validated()`**
  returns a normalised copy (`Octaves` and `PerturbOctaves` raised to at least 1, then Python's `__post_init__`
  refusals in Python's order) or throws; the record it is called on is unchanged. **`static NoiseParams
  FromFields(IEnumerable<KeyValuePair<string, object?>> fields)`** reads the manifest's form and returns a validated
  record: a value is an integer if it is `long` or `int`, a float if `double` or `float`, a string if `string`, a
  boolean if `bool`, and anything else, `null` included, is refused; it refuses what Python's `from_dict` refuses (an
  unknown key, an enum value that is not a member name, a boolean or string for a number, a float for an integer
  field), and an integer for a float field becomes a float. A field given twice keeps its last value. `Clone()`
  returns a copy.
- **`NoiseParamsException : Exception`**: `ParamsErrorKind Kind` (`Invalid` or `Unsupported`), `string? Field`, and
  a message of the port's own (PORTING.md), naming the field and the reason. While the build is in increments, an
  `internal IReadOnlyList<string> Unported` names every not-ported capability a refusal is for (`noise:CELLULAR`), in
  the order noise, fractal, `warp`, `perturb`, as the Rust crate's `unported` named them, so the harness can judge
  them (S8); increment 3 removes it. *Amended 2026-12-21 by increment 1's plan (its Q9): this said one `string?
  Capability`, and with one name every pending entry past the first is stale.*
- **Derived values**, `internal` and seen by the tests: `FractalBounding()`, `NoiseTransform3D()` (Rust's
  `transform_3d`; `Transform3D()` would hide the enum's name inside the class, `CS0119`), `WarpTransform3D()`,
  `NoiseFractalType()`, `WarpFractal()`, and `KernelArgs()`, an `IReadOnlyList<object>` of the 28 in Python's order,
  each a `long` or a `double`, enums as their values.
- **`Sampler`**: `public sealed class`, `new Sampler(NoiseParams p)` calls `p.Validated()` and keeps the result;
  `NoiseParams Params` returns a copy of it. Its calls, each refusing a length that does not match before anything is
  written (S3):
  - `double Sample(double x, double y, double z = 0.0)`, the point rounded to float32 first, the result unrounded;
  - `void SamplePoints(ReadOnlySpan<float> xs, ReadOnlySpan<float> ys, ReadOnlySpan<float> zs, Span<float> output)`,
    and `SamplePoints2D` without `zs`;
  - `void SamplePointsWithGradient(xs, ys, zs, Span<float> output, Span<float> outputGradient)` and `...2D`, the
    gradient row-major, `dims` values a point;
  - `void SampleGrid((long X, long Y, long Z) start, (int X, int Y, int Z) shape, (double X, double Y, double Z)
    scales, Span<float> output)`, C order (`x` outermost), and `float[] SampleGrid(start, shape, scales)`;
  - `void WarpPoints(xs, ys, zs, Span<float> output)` and `WarpPoints2D`, row-major, `dims` values a point, and the
    forms returning `float[]`;
  - every point call has an overload over `float[]`, which calls the span form.

### The arithmetic (S5)

Each method is a port of the `scalar.py` function it names in an XML doc comment (`/// <remarks>scalar.py:
simplex2</remarks>`), with the same type at each step, and the Rust crate's port of it beside it to read from:

- **Every rounding to float32 is written**: the no-warp frequency multiply is `(double)(float)(x * frequency32)`,
  `frequency32` being `(float)p.Frequency`; the warp path's is `(double)frequency32` times the widened coordinate; a
  table value is `(double)Tables.X[i]`; an output is `(float)value`. ECMA-335 lets a runtime keep a float wider than
  its type until it is stored or cast; the cast makes the rounding Python's.
- **Hashes** are `long` arithmetic with a `Wrap32` helper equal to `_wrap32`, at the same places. Debug builds check
  overflow (`CheckForOverflowUnderflow`), as a Rust debug build does, so every step that may wrap, and every `(long)`
  of a double that may be out of range, is written inside `unchecked`, as the Rust crate writes `wrapping_*`; a step
  left out throws `OverflowException` in Debug at an extreme coordinate, and the tests find it. Release does not
  check. `>>` on `long` is arithmetic, as Python's.
- **`FastFloor`, `FastRound` and `PingPong`** are ported as written, with `(long)` truncation; `Math.Floor` only where
  Python calls `np.floor`. **`PyMin(a, b)`** is `b < a ? b : a` and **`PyMax(a, b)`** is `b > a ? b : a`; `Math.Min`,
  `Math.Max`, `Math.Clamp` and `MathF` are not used, since their NaN rules are not Python's. `Math.Abs` and
  `Math.Sqrt` are, being exact and correctly rounded.
- **No `Math.FusedMultiplyAdd`** (netstandard2.1 has none), **no reordered sum, no `Math.Pow`**.
- **An extreme coordinate** (±infinity, NaN, 1e30) throws nothing, in Debug or Release: an unchecked `(long)` of it
  is unspecified in C# (`long.MinValue` on .NET 8 x64, the check found; it saturates on ARM64), so its value is not
  promised, and the README says so.

### Lengths and refusals (S3)

As the design's CS8: inputs and `output` are `n` long, a gradient output `3n` (`2n` in 2D), a warp output `3n` (`2n`);
a grid's `output` is the shape's product. A mismatch throws `ArgumentException` naming the argument; a shape with a
negative axis, a product past `int.MaxValue`, or a `start` whose last cell overflows `long` throws
`ArgumentOutOfRangeException`; each before anything is written. A gradient asked of a configuration with none throws
`NotSupportedException`, its message naming the call and the reason; that refusal comes before the lengths are
checked, as the Rust crate's does. No output may overlap an input; the XML docs say so, and nothing checks it.

### The tables (S4)

`hog-noise-csharp-tables`, a console script of `apps/hog-noise-tools` (`gen_csharp_tables:main`), reads the four
`spec/tables/*.f32` files, checks each against `spec/manifest.json`'s sha256, and writes
`packages/csharp/HogNoise/src/Tables.g.cs`: a header comment naming the command and saying not to edit it, then
`internal static class Tables` with one `internal static readonly float[]` per table (`Gradients2D`, `Gradients3D`,
`RandVecs2D`, `RandVecs3D`), each built once from a `uint[]` of the values' bit patterns (`0x3F3504F3u`, eight a line)
by `BitConverter.Int32BitsToSingle(unchecked((int)bits))`. UTF-8 without BOM, LF, final newline, so every platform
writes the same bytes. `--check` writes nothing and exits 1 naming the file when it is missing or differs. Its
refusals, each exiting 1 with a message and writing nothing: a table file missing or unreadable; a file whose length
is not four bytes times the table's count (256, 256, 512, 1,024); a file whose sha256 is not `spec/manifest.json`'s;
and `spec/manifest.json` missing or not listing the table. The file is built in memory, written to a temporary name
beside it and replaced, as `gen_spec` writes. `make csharp-tables` runs it, after `make spec`, since the tables come
from `spec/` (*What increment 1's build found*: a recipe is one `uv` command, so it has its own target).

*A refinement of CS6:* the design put the command's drift test in `tests/test_csharp_port.py`;
`apps/hog-noise-tools/tests/test_gen_csharp_tables.py` holds it instead, with `--check`, as `test_gen_spec.py` holds
`spec/`, and runs on every leg, `dotnet` or not.

### The proof

- **`VectorsTests`** reads `vectors/manifest.json` (format 2), checks every file's sha256 before reading it, and runs
  every case, choosing the call as the Rust harness does (`tests/common/mod.rs`): a `noise` case through
  `SampleGrid` when its point set has `from`, reordered only when its `order` is `"F"`, otherwise `SamplePoints` or
  `SamplePoints2D` by the point set's dimensions; a `warp` case through `WarpPoints(2D)`; a `gradient` case through
  `SamplePointsWithGradient(2D)`, comparing the gradient.
  - A **hog** case passes when every output's bits equal the file's (`BitConverter.SingleToInt32Bits`); a miss names
    the point and, for a warp or a gradient, the component.
  - An **original** case is judged by its compare rule, as `hog_noise.conformance` judges it: `points` by its bound
    (`scale`, `coordinate_scaled` per point, `within`, `min_correlation`), `shape` by its checks, `advisory` reported
    and never failed.
  - A case refused as `Unsupported` passes only when every name the refusal's `Unported` gives is on the pending list
    (S8) **and** is one the case needs by the harness's own `Capabilities`, as the Rust harness judges
    (`tests/common/mod.rs`); a refusal naming none, or one the case does not need, fails the case.
  - It writes one line per failure and a count per verdict, and fails if any case failed.
- **Reading the port spec's JSON**: `spec/params.schema.json` and `spec/params.cases.json` are checked against
  `spec/manifest.json`'s sha256 before they are read. A JSON number is an integer (`long`) when its text has no `.`,
  `e` or `E`, and a float (`double`) otherwise, as Python's `json` reads it; `3.0` is a float.
- **`RecordCaseTests`** runs every record case: non-finite strings decoded as `nonfinite` lists; each `accepted`
  case through `FromFields` gives a record whose fields equal `normalised` and whose derived values equal `derived`,
  `kernel_args` in its order; each `refused` case throws `NoiseParamsException` of its `kind`, with `Field` the case's
  field where it names one. Every case runs, `bool_for_int` included. It also holds the defaults to the schema's,
  each enum's values to `x-values`, and `TryFromAlias` to `x-aliases`.
- **`TablesTests`** holds `Tables` to `spec/tables/`, value by value in bits, and the files to their sha256s.
- **`SamplerTests`**: each of S3's lengths throws its exception and writes nothing (the output pre-filled and
  checked unchanged); a gradient refused throws `NotSupportedException`; `(float)Sample(x, y, z)` equals `SamplePoints`'
  output at that point; the span and array forms of each call give the same bits; a record whose properties were set
  out of range without `Validated()` is normalised or refused by `new Sampler`, and `Params` returns a copy that,
  changed, changes nothing; every ported noise, fractal, warp, perturb, cellular setting, gradient call and the
  slope-damped fractal at ±infinity, NaN and 1e30 throws nothing, in Debug (overflow checked) and Release; and, for
  each ported hog case, one sampler shared by eight threads, each sampling the case's points in a different order,
  20 rounds, gives the single-threaded bits.
- **`HarnessTests`**, as the Rust crate's `tests/harness.rs`, each with its message: a malformed manifest; a format
  other than 2; a file listed with no digest; a file missing, and one whose sha256 differs, told apart; a file of the
  wrong length whose digest matches; a path that leaves its folder; a malformed grid or compare rule; a grid in
  Fortran order (`"F"`), reordered; a stale pending entry; a refusal whose capability is not listed; and a refusal
  for a capability the case does not need. And **each compare rule on made-up data**, from increment 1, since every
  original case increment 1 touches is advisory: `points` with `scale`, `coordinate_scaled`, `within` and
  `min_correlation`, and `shape`, each passing and failing.
- **A mutation**, once per increment, shown in its pull request: an integer hash constant changed by one fails
  `VectorsTests`, naming cases. A float constant's mutation reaches past float32's precision (the Rust crate's
  increment 3 found a lowest-bit change invisible).

### The gate (S6)

`tests/test_csharp_port.py` runs, in order, from the repository's root, each a subprocess whose nonzero exit fails the
test with its output, with `DOTNET_CLI_TELEMETRY_OPTOUT=1` and `DOTNET_NOLOGO=1` set:

1. `dotnet restore HogNoise.sln --locked-mode`
2. `dotnet format HogNoise.sln --verify-no-changes --no-restore`
3. `dotnet build HogNoise.sln -c Debug --no-restore -warnaserror`, then `dotnet test HogNoise.sln -c Debug --no-build`
4. the same two in `Release`

Where it runs is decided by **`HOG_NOISE_REQUIRE_DOTNET`**, as `test_rust_crate.py`'s `HOG_NOISE_REQUIRE_CARGO`: `1`
(set on `ci.yml`'s `check` job's tests step) runs everything and fails on a missing `dotnet`; `CI` set without it
(`tests.yml`'s legs) skips, naming the job that runs it; elsewhere (unset or `0`) it runs where `dotnet` is on `PATH`
and skips where it is not; any other value fails. **A restore that cannot reach NuGet** (no network and no package
cache, NuGet's `NU1301`) skips with NuGet's message where `dotnet` is not required, as the design says, and fails
where it is; any other restore failure fails.

The tests find `vectors/` and `spec/` by walking up from the test assembly's folder to the first folder holding
`global.json` and `vectors/manifest.json`, failing with both names if none does.

`tests/test_csharp_port.py` also holds the structure, as `test_rust_crate.py` holds the crates':

- the README exists; `LICENSE` and `NOTICE` equal the root's byte for byte;
- `src/HogNoise.csproj` has `IsPackable` false, no `PackageReference`, `TargetFramework` `netstandard2.1`,
  `LangVersion` `9.0`, `Nullable` `enable`, `TreatWarningsAsErrors` `true`, `AnalysisLevel` `latest-recommended`,
  `GenerateDocumentationFile` `true`, `CheckForOverflowUnderflow` `true` in Debug, and no `AllowUnsafeBlocks`;
- no file under `src/` calls `Math.Min`, `Math.Max`, `Math.Clamp`, `Math.Pow` or `MathF` (S5), found by a pattern
  over the source, with its own test that the pattern finds each;
- `HogNoise.sln` has no BOM and LF line ends (`dotnet sln add` writes the BOM back, so the check is needed);
- `ci.yml`'s `check` job has a `actions/setup-dotnet` step reading `global.json`, and its tests step sets
  `HOG_NOISE_REQUIRE_DOTNET` to `"1"` (and, since 2026-12-22, deselects the end-to-end test, which a later `C# port`
  step runs alone: *CI (S6)*);
- its own error paths, monkeypatched as the Rust test's: a nonzero exit fails naming the command and its output; every
  command runs from the root in order; a `dotnet` that cannot start fails; and the four cases of the switch.

C# 9's `init` and `record` need no test: netstandard2.1 has no `IsExternalInit`, so the build refuses them (`CS0518`,
the trial).

### CI (S6)

`ci.yml`'s `check` job gains, before its tests step, `actions/setup-dotnet` at its current major (`@v6`, as `ci.yml`
takes `checkout@v7` and `cache@v6`) with
`global-json-file: global.json`, `cache: true` and `cache-dependency-path: packages/csharp/**/packages.lock.json`; its
tests step gains `HOG_NOISE_REQUIRE_DOTNET: "1"`. The job's `timeout-minutes` stays 25 unless increment 1's
*Time against the limit* line says otherwise. The ruleset does not change.

*Amended 2026-12-22 by `fix/windows-ci`:* the tests step deselects the end-to-end test by its id, and a **`C# port`**
step after it runs that test alone (`uv run pytest -q -n 0 <its id>`, `HOG_NOISE_REQUIRE_DOTNET: "1"`,
`if: ${{ !cancelled() }}` so it runs when the tests step failed). Beside the parallel suite on a 4-core runner, its
restore, builds and test runs stretched short tests 14 to 37 times, the worst 140 (measured with the suite pinned to 4
cores, with it and without), and `windows-latest` failed two of the template's. `make check` still runs it in its
tests stage, beside the rest.

### The repository (S7)

- **`.gitattributes`**: `*.cs`, `*.csproj`, `*.sln`, `*.props`, `global.json`, `.editorconfig` and
  `packages/csharp/**/packages.lock.json` as `text eol=lf`. `HogNoise.sln` is written by `dotnet new sln` as UTF-8
  with a BOM and CRLF; it is committed without the BOM and with LF.
- **`.gitignore`**: `packages/csharp/**/bin/` and `packages/csharp/**/obj/`.
- **`tests/test_boundaries.py`**: the live-layers test's ignore list gains `"bin"` and `"obj"` beside `"target"`, its
  comment says any folder named `target`, `bin` or `obj` is a build's; `framework.toml`'s override reason names
  `dotnet`'s `bin/` and `obj/` too; and a comment on
  [ai-first-template#649](https://github.com/HogJonny-AMZN/ai-first-template/issues/649) says the race reproduces with
  `dotnet`, 1 run in 12.

### The documents

- **`Docs/standards/csharp.md`**, in this spec's pull request (CS12).
- The library's `README.md`: what it is, its calls with an example, its contract (the hog set bit for bit on .NET 8),
  what is not proven (Unity's IL2CPP and Mono, Godot, 32-bit x86, extreme coordinates), that it is not on NuGet, and how
  to run its tests.
- Increment 1: `spec/PORTING.md`'s *The ports* names the C# port and its pending list; `Docs/README.md` maps "the C#
  port" to it; the glossary's **Pending list** row names the C# port's `tests/Pending.cs` beside the Rust crate's; and
  `NOTICE` (every copy) names `Tables.g.cs`'s tables as FastNoiseLite's, since increment 1 ships them.
- Increment 3: the root `README.md`'s *How it's checked* names the C# port.
- **Each increment's build** adds a section *What increment N's build found* to this spec, for the next plan to read,
  as the Rust spec has.

### The increments (S9)

Each is one pull request, green on its own, each emptying part of `tests/Pending.cs`, each with its own plan written
when the one before it has landed.

1. **The library and the smooth noises**: every file under *The library and its tests* but those for later features;
   `NoiseParams` whole (every record case passes from the first increment); `Tables.g.cs` and its command; OpenSimplex2,
   OpenSimplex2S, Perlin, Value and ValueCubic in 2D and 3D; the 3D transforms; FBm, Ridged and PingPong; `Sample`,
   `SamplePoints(2D)` and `SampleGrid`; S6's gate and CI, and S7. **85 hog cases.** Its plan ports one noise first and
   proves its bits before any other.
2. **The rest of the originals**: cellular (every distance and return, NoiseLookup, Cave), white noise, classic
   Simplex, Billow, RigidMulti, domain warp (both fractals, with `WarpPoints(2D)`) and the perturbs. **283 hog cases.**
3. **HogNoise's own**: the gradients (`SamplePointsWithGradient(2D)`) and the slope-damped fractal. **88 hog cases.**
   `tests/Pending.cs` is empty after it, and the not-ported refusal is removed from `new Sampler`.

### What increment 1's build found

*Amended by the build (2026-12-21, on `feat/csharp-port-1`), for increments 2 and 3 to plan from:*

- **The arithmetic held as written.** Each noise matched bit for bit at its first real run, in Debug and Release:
  `85 pass, 0 fail, 87 advisory, 610 unsupported`, the Rust increment's count. *The arithmetic*'s rules are enough as
  they stand.
- **The layout is a little coarser than *The library and its tests* draws it.** `Noise.cs` is a `partial class
  Noise` holding the dispatch, Value, Perlin and ValueCubic; `Simplex.cs` holds the four simplex noises in the same
  class; `Fractal.cs` holds a `Kernel` struct, the record's scalars the fractal and the noise read, made once by `new
  Sampler`. Where cellular goes is increment 2's call; nothing outside the library sees it.
- **`PyMax` has no caller yet**; it is written and tested, for increment 2's.
- **The analyzers at `latest-recommended` meet tests hardest.** CA1861 flags every constant array passed as an
  argument; the tests pass them through a `params` helper `V` rather than turning the rule off. CA1859 asks for
  concrete return types on private helpers.
- **A length refusal names the first argument that differs from `xs`'s**, as the Rust crate's `same_lengths` does:
  `xs` alone wrong names `ys`. Increment 2's `WarpPoints(2D)` and increment 3's gradient call keep that rule.
- **The harness checks the output before `new Sampler`**, and judges every name of both, `output:<name>` first:
  increment 2 adds `"warp"` to `Compare.OutputsPorted` with its call, and increment 3 `"gradient"`.
- **An extreme coordinate reaches different steps.** With an `unchecked` removed from `OpenSimplex2In3D`'s
  `x_nsign * PRIME_X`, ±infinity and ±1e30 threw `OverflowException` in Debug and NaN did not: every comparison with
  NaN is false, so it takes the z branch. Each extreme test keeps all five values.
- **A recipe is one `uv` command, and a `make help` line has no `#`.** The tables have their own target, `make
  csharp-tables`, after `make spec`; "C#" in a help line is a comment to `sh`. The fast stages do not run
  `test_tooling.py`, so after a Makefile change it is run by hand.
- **A null array is refused by name.** S3 did not say: `AsSpan` reads a null array as empty, so `SamplePoints` with
  every argument null returned having done nothing. The array forms throw `ArgumentNullException` naming the first
  null argument, before anything is written; increment 2's `WarpPoints(2D)` and increment 3's gradient calls do too.
- **CI's SDK is the runner's newest 8.0.4xx, not 8.0.417.** S10's `latestPatch` let `setup-dotnet` take the 8.0.428
  that `ubuntu-latest` and `windows-latest` carry, and install nothing; the bits held on it. A runner image that
  moves the band's patch changes CI's compiler without a commit here: the hog cases are what would show it.
- **`dotnet format` lost the CLI once on `windows-latest`.** At `a6100e8` it exited 4, "Unable to locate dotnet CLI",
  after `dotnet restore` had run in the same test, on the runner image and SDK that passed twice before; the rerun
  passed. Not fixed unless it recurs; then find-the-cause, with `DOTNET_HOST_PATH` or `dotnet`'s full path the lead.
  *Amended 2026-12-22 by `fix/windows-ci`:* it recurred on `main` at `818016d` and `d740636`, and the lead was wrong.
  The SDK's own `dotnet format` runs `dotnet --version` and reads its output by asynchronous redirection; on a loaded
  machine it can wait for the exit before the redirection starts, lose the version, and print this sentence
  ([dotnet/format#2000](https://github.com/dotnet/format/pull/2000) narrowed the race in 2023;
  [dotnet/sdk#44957](https://github.com/dotnet/sdk/issues/44957) is still open on SDK 8). `tests/test_csharp_port.py`
  runs `dotnet format` once more when it exits non-zero with that sentence, and only then; a second loss fails,
  showing both runs' output.

### What increment 2's build found

*Amended by the build (2026-12-22, on `feat/csharp-port-2`), for increment 3 to plan from:*

- **The arithmetic held again.** Every feature matched bit for bit at its first real run, in Debug and Release, to
  `419 pass, 0 fail, 275 advisory, 88 unsupported`, the Rust increment 2's count. The mutations bit as the Rust
  build's did: `HashMul` by one, `57 pass, 362 fail`; `FnsHashMul` by one, `370 pass, 49 fail`, exactly the 33
  white-noise and classic-Simplex hog cases and 16 originals.
- **The layout grew by four files.** `Cellular.cs` is more of `partial class Noise`; `Fns.cs` holds the FastNoiseSIMD
  family (its hash, white noise and classic Simplex, and the perturb's random vector); `Warp.cs` and `Perturb.cs` are
  static classes over the `Kernel`, which now carries the warp's and the perturb's scalars as well.
- **A plan's count copied from the Rust plan can be wrong.** Task 5's stub failed 25 hog cases where the plan said 21,
  and the total, 318, was the Rust build's own: the Rust plan's tick undercounted, and this plan copied it. A count
  is checked against the vectors before a plan relies on it.
- **The eight-thread test meets every newly ported output.** It samples every ported hog case, so when the warp
  outputs became ported (Task 6) its shuffled path, which called `SamplePoints`, failed all 27; it now takes a warp
  case through `WarpPoints(2D)`, moving a point's values together. Increment 3's gradient outputs will meet it the
  same way, through the gradient call.
- **A test's frequency is rounded before it scales.** The normalise length multiplies the noise's frequency as
  float32 widened, so a test that sets frequency 0.01 does not get the Rust tests' exact normalise 0.01; the perturb
  tests set frequency 1 and length 0.01.
- **A warp at a small frequency can leave a point where it is.** At frequency 0.01, OpenSimplex2's warp of points on
  the x axis near the origin gives them back unmoved, in Python as here; the README's example warps at 0.1.
- **The extremes gained `3e38`**, the largest a float32 coordinate comes near, and every configuration of both
  increments throws nothing at it in Debug and Release.

## Acceptance

Per increment, and all three at the end:

1. `tests/test_csharp_port.py` passes on this machine and on both of `ci.yml`'s `check` legs, where
   `HOG_NOISE_REQUIRE_DOTNET=1` makes a skip a failure; `tests/Pending.cs` names exactly the capabilities of the
   increments not yet built.
2. Every hog case of the increment's features passes bit for bit in Debug and Release; every original case of them
   passes its rule.
3. Every record case passes (from increment 1).
4. `src/HogNoise.csproj` has no `PackageReference` and `IsPackable` false; `dotnet format --verify-no-changes` and
   the warnings-as-errors builds pass.
5. `hog-noise-csharp-tables --check` passes, and `apps/hog-noise-tools/tests/test_gen_csharp_tables.py` passes on every
   leg.
6. `make check` passes, its tests stage naming `test_csharp_port.py` as passed, not skipped.
7. The pull request shows the mutation's failing line.
8. Nothing in the Python package, `vectors/` or `spec/` changed, but for documents.

## Not in this

- Unity, Godot, IL2CPP and Mono runs: [their Icebox ticket](../../plan/board/2026-12-20-the-csharp-port-inside-unity-and-godot.md).
- Threads, SIMD, Burst or any speed work (CS9), and any benchmark claim.
- NuGet, a Unity package or a Godot add-on (CS13).
- A C# reader of `vectors/` offered to other ports: the reader lives in `tests/Common/` and is the port's own.

## Decisions

Two-way doors, recommended; accepted with the merge unless the owner says otherwise.

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| S1 | Enum names | Members in C#'s naming with the schema's values; the schema's names through `EnumNames` | A C# user writes `NoiseType.OpenSimplex2`; the manifest's names are still read exactly | Members named as the schema (`OPEN_SIMPLEX2`). Unidiomatic, and the analyzers flag them |
| S2 | Construction | Settable properties, `Validated()` returning a normalised copy, and `new Sampler` validating again | Unity's inspector and object initialisers set properties; a sampler cannot hold an unvalidated record | Validation in every setter. A record half set is refused before it is whole |
| S3 | Lengths | `ArgumentException` for a mismatch, `ArgumentOutOfRangeException` for a size past its type, before writing | .NET's own convention for each | One exception type for both. Loses the distinction .NET callers expect |
| S4 | The tables' drift test | `--check` in `apps/hog-noise-tools/tests`, as `gen_spec`'s | Runs on every leg and needs no `dotnet`; the pattern `spec/` uses | In `test_csharp_port.py`, as CS6 first said. Skipped wherever `dotnet` is |
| S5 | The arithmetic | Every rounding to float32 cast in the code; `PyMin` and `PyMax`; `unchecked` hashing, with Debug checking overflow so a missing `unchecked` is found; no `Math.Min`, `Math.Max`, `Math.Clamp`, `MathF` or `Math.Pow`, held by a pattern test | CS1 and CS2: the same operations in the same order on the same types, with ECMA-335's wider floats rounded where Python rounds | Idiomatic C#. Wrong at the quirks and at NaN |
| S6 | The gate | `test_csharp_port.py` with `HOG_NOISE_REQUIRE_DOTNET`, restore in locked mode first, then format, build and test in both configurations; `setup-dotnet` from `global.json` with the NuGet cache | The Rust crate's R5 pattern; the trial found `dotnet test` takes no `--locked-mode` | `dotnet` steps in `ci.yml` only, which `make check` never runs |
| S7 | Line endings and outputs | LF for every C# file, enforced by `.editorconfig`; `bin/` and `obj/` ignored; the live-layers test leaves them out | The trial: format checks no endings without `end_of_line`; nothing stops build outputs; the race reproduces | Native endings, unchecked. Passes on both platforms and checks nothing |
| S8 | Unported features | The Rust spec's R3: refused at `new Sampler` as `Unsupported` by capability (`noise:CELLULAR`, `fractal:BILLOW`, `warp`, `perturb`, `output:gradient`), listed in `tests/Pending.cs`, a stale entry failing; empty after increment 3, then outputs only | Proven on the Rust crate; the list only shrinks | `[Ignore]` on tests |
| S9 | Plans | One spec, a plan per increment, each written when the one before has landed | The Rust crate's R1: each increment teaches the next | One plan for all three |
| S10 | The SDK pin | `8.0.417` with `rollForward` `latestPatch` | The trial's SDK, and this machine's only one; a patch is a fix, a feature band can change the compiler | `latestFeature`. A newer band's analyzers could fail the warnings-as-errors build unasked |

## Open risks

- **A type the map missed.** The Rust crate found none in three increments; increment 1 still ports one noise first.
- **`setup-dotnet` and the NuGet cache on CI.** Increment 1's first push proves both on Ubuntu and Windows before any
  noise beyond the first.
- **The tests stage's time.** A cold restore and two builds add perhaps a minute to `make check`; increment 1 measures
  it.
- **IL2CPP** stays unproven (the design's risk), and the README says so.

## Cost

The design's 3 to 5 d stands: increment 1 about 1.5 to 2 d (the projects, the harness and the gate are in it),
increment 2 about 1 to 2 d, increment 3 about 1 d.

## Terms introduced

None. **Pending list** is the Rust spec's; its row names the C# port's list in increment 1.
