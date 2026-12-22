# C# coding standards

**Status:** Living. HogNoise's own, written 2026-12-20 as [rust.md](rust.md) was, from [python.md](python.md) translated
section by section, for the C# port at `packages/csharp/HogNoise/`
([the design](../design/2026-12-20-a-csharp-port.md), CS12). If the template adopts a C# standard, this file becomes
`csharp-project.md` and keeps only *HogNoise's additions*.
**Read with:** [testing.md](testing.md) · [rust.md](rust.md) · [the C# port's spec](../superpowers/specs/2026-12-20-a-csharp-port.md) ·
[failure-modes-project.md](failure-modes-project.md)

**The rule for translating** is rust.md's: a principle of `python.md` is kept; a tool's setting takes C#'s own
community default, so a C# programmer's editor and habits agree with the code.

`dotnet format` is the formatter, at its defaults and the root `.editorconfig` (LF, UTF-8, four spaces). The compiler
and the SDK's analyzers are the linter, at `AnalysisLevel` `latest-recommended` with warnings as errors. The SDK is
pinned in `global.json`, and packages restore in locked mode from committed `packages.lock.json` files.
`tests/test_csharp_port.py` runs the restore, `dotnet format --verify-no-changes`, and the build and tests in Debug and
Release from the gate's tests stage, so `make check` and CI's `check` job hold all of it. CI's `check` job runs that
end-to-end test alone, in a `C# port` step after the parallel suite: beside it on a 4-core runner, the builds starved
short wall-clock tests.

## The language level

- **netstandard2.1 and C# 9** for the library, so Unity 2021.2 and later and Godot 4 can load it; **net8.0** for the
  tests. No language feature past C# 9, and none of C# 9's that needs a type netstandard2.1 lacks: no `init`
  accessors and no `record` types (`IsExternalInit`; the build refuses them).
- **Nullable reference types on.** A `null` is a value only where the type says `?`.

## The file header

Every file starts with a `//` comment of one line saying what the file is for, then more where the line is
not enough, as rust.md's `//!`. There is no per-file metadata block; the version is the project file's, and git is the
record of who changed what.

## Names and layout

- .NET's conventions: `PascalCase` for types, methods, properties and enum members; `camelCase` for parameters and
  locals; `_camelCase` for private fields; constants in `PascalCase`. One public type per file, the file named after it, but for a set of small enums and their
  helpers, which share one file (the port's `Enums.cs`).
- `using` directives at the top, `System` first, then alphabetical; file-scoped namespaces are C# 10, so the namespace
  is a block.
- A schema name (`"OPEN_SIMPLEX2"`) appears only where the manifest's form is read or written (`EnumNames`).

## Types and doc comments

- **XML doc comments on everything public**: a `<summary>` of one sentence saying what it is for; `<exception>` for each
  exception a public member throws, saying when; `<param>` where a parameter's meaning is not its name.
- **Types carry meaning**: an enum, not an integer code or a string, for a closed set; a named type past two values,
  but for the value tuples the sampler's grid call takes.
- **Spans for buffers**: a call that fills a caller's buffer takes `ReadOnlySpan<T>` inputs and a `Span<T>` output;
  an array overload calls the span form.

## Errors

- **A library throws and never exits.** A refused input throws the most specific .NET exception that fits
  (`ArgumentException`, `ArgumentOutOfRangeException`, `NotSupportedException`) or the library's own,
  `NoiseParamsException`, whose `Kind` and `Field` a caller can branch on. Nothing is thrown after an output has been
  partly written.
- **No `catch` that swallows**: a `catch` names its exception type and either handles it or rethrows with context.
- **Messages are context then detail**, as Python's two-part messages, with interpolated strings; ASCII only.
- **A library does not log or print**: no `Console`, no `Debug.WriteLine`. Its exceptions carry what a log would say.
- **Nothing unbuilt merged**: no `throw new NotImplementedException()` as a placeholder. A feature not yet ported is
  refused by `new Sampler` as `Unsupported` and listed in the pending list.

## Structure

- **No `unsafe`**, and no `AllowUnsafeBlocks`. A need for it is a decision with a design.
- **No mutable static state.** `static readonly` tables built once are fine; nothing static changes after.
- **A `Sampler` is immutable** after construction, so one is read from any number of threads.

## Tests

- **NUnit**, in `tests/`, with shared helpers in `tests/Common/`. Test first, as [testing.md](testing.md) says: each
  test is seen to fail on a wrong value, not only on a compile error.
- A test that code fails, where that code can also skip or return early, tells the outcomes apart (ledger P-37):
  no `Assert.Ignore` or `Assume` that would let a missing case pass.
- Tests may print with `TestContext.WriteLine`.

## The analyzers

`AnalysisLevel` `latest-recommended` with `TreatWarningsAsErrors`, and `GenerateDocumentationFile`, so a public member
with no XML doc fails the build (`CS1591`). A suppression is `#pragma warning disable` of one
rule around the fewest lines, with a comment saying why, or a `[SuppressMessage(..., Justification = "...")]`; never a
project-wide `NoWarn`. No analyzer that suggests `Math.FusedMultiplyAdd`, `MathF` or a reordered sum is followed:
each changes the bits the port is held to.

## HogNoise's additions

These are what stay in `csharp-project.md` when the template's standard arrives:

- **A port is a port.** Each method ported from `scalar.py` names it (`/// <remarks>scalar.py: simplex2</remarks>`), and
  keeps the reference's types and order of operations, as the spec's *The arithmetic* (S5) says.
- **Every rounding to float32 is a cast in the code**, `(float)`, where `scalar.py` rounds; a widening is `(double)`.
  ECMA-335 lets a runtime keep a float wider than its type until it is stored or cast.
- **Hashing is `long` arithmetic in `unchecked`**, reduced with `Wrap32` where `scalar.py` reduces; so is every
  `(long)` of a double that may be out of range. Debug builds check overflow (`CheckForOverflowUnderflow`), so a
  missing `unchecked` throws at an extreme coordinate in the tests, as a Rust debug build panics.
- **Python's `min` and `max` are `PyMin` and `PyMax`** (`b < a ? b : a`, `b > a ? b : a`). `Math.Min`, `Math.Max`,
  `Math.Clamp`, `MathF` and `Math.Pow` are not used: their NaN rules or rounding are not Python's. `Math.Floor` is used
  only where Python calls `np.floor`; `FastFloor` truncates with `(long)`.
- **Extreme coordinates throw nothing**, in Debug or Release: the tests sample every ported feature at ±infinity, NaN,
  ±1e30 and 3e38 (the largest a float32 coordinate comes near). Their values are not promised.
- **The port is held to the vectors bit for bit**, and a mutation in each increment proves the test bites.

## Hygiene

Before every push the gate is clean (`make check`); during another session's GPU hold, see ledger P-35 and P-38. Commit
identity is the rule in [definition-of-done.md](definition-of-done.md). `bin/` and `obj/` are never committed (they
hold a person's local paths). FastNoiseLite's tables and algorithms are credited in `NOTICE`, whose copies are held
byte for byte.
