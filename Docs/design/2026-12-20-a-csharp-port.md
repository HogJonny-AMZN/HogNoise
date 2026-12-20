# A C# port: the noise as a pure C# library, held to the hog set bit for bit

**Status:** Accepted 2026-12-20 by the owner's merge of [PR #131](https://github.com/HogJonny-AMZN/HogNoise/pull/131) (`c5a4ab8`, 07:13 UTC), CS1 to CS13 as written. Proposed the same day. The owner chose its shape in the session (2026-12-20): *"A go with the pure C# hand
port"*, over a wrapper on the C interface (B) and the wrapper first with the port later (C). The decisions below (CS1
to CS13) are the coordinator's recommendations for the rest, accepted as written by the owner's lock unless the owner
says otherwise; where a line says *the author's call*, it is a detail the coordinator decided, open to correction.
**Board:** [`2026-12-11-a-csharp-port`](../plan/board/2026-12-11-a-csharp-port.md)

## Why

Unity and Godot's .NET build are where most game developers who use noise write their code, and both run C#. The
owner pulled a C# port forward on 2026-12-11 (*"pull forward C, C#, Metal and OSL"*), and the outcome the work is for
is *"the most modern and every language version of fastnoise"* (2026-11-13). FastNoiseLite itself ships a single C#
file, so a C# user expects a library with no native code. The Rust crate
([its design](2026-12-11-rust-port.md), [PR #108](https://github.com/HogJonny-AMZN/HogNoise/pull/108)) proved that a
hand port reaches the hog set bit for bit; this is the second.

## What the owner chose (2026-12-20)

| Option | Verdict |
| --- | --- |
| **A. A pure C# hand port**, from `scalar.py`, with the Rust crate as the guide to its structure | **Chosen** |
| B. A C# wrapper over `hog-noise-c` through P/Invoke | Not chosen: a native library per platform, none for WebGL, and a native plugin for every Unity user |
| C. B now, A later | Not chosen: two ways in to design and test, and B thrown away when A lands |

## What it is

A C# class library, `HogNoise` (assembly `HogNoise`, namespace `HogNoise`), at `packages/csharp/HogNoise/`, that
computes every noise HogNoise's numpy rendering computes, from the same parameters, to the same float32 bits. It is a
**port** and a CPU **rendering**, so its tolerance contract is zero, as the Rust crate's is (its RP1). It has no native
code and no dependency at run time, so it is built for wherever .NET runs: .NET 6 and later, Godot 4's .NET build, and
Unity's Mono and IL2CPP back ends. That it loads and keeps its bits inside Unity and Godot is not proven here (*Out of
scope*).

"All of it" is the hog set's whole surface: 456 cases today, in `vectors/hog/`'s four folders (`fnl/` 226, `fns/` 142,
`hog/` 64, `slope_damped/` 24). The Python package does not change; the repository's tools gain the tables' command
(CS6) and its tests one file (CS10).

Its surface is the Python sampler's, call for call, in C#'s names (CS7 sets the types):

| C# | Python | Rust |
| --- | --- | --- |
| `NoiseParams`, its properties, `NoiseParams.FromFields(...)` | `NoiseParams` | `NoiseParams`, `from_fields` |
| `new Sampler(NoiseParams)` | `make_sampler` (the numpy rung) | `Sampler::new` |
| `Sample(x, y, z)` | `sample` | `sample` |
| `SamplePoints`, `SamplePoints2D` | `sample_points`, `sample_points_2d` | the same |
| `SamplePointsWithGradient`, `SamplePointsWithGradient2D` | `sample_points_with_gradient`, `_2d` | the same |
| `SampleGrid`, into a span or returning an array | `sample_grid` | `sample_grid_into`, `sample_grid` |
| `WarpPoints`, `WarpPoints2D`, into a span or returning an array | `warp_points`, `warp_points_2d` | `_into`, and the `Vec` forms |

## Decisions

Each is a two-way door: nothing is published (CS13), so no name it exports is anyone's to keep yet. The spec writes
the exact signatures from these.

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| CS1 | What it is held to | **The hog set, bit for bit**, every case, in Debug and in Release; the original set **by each case's compare rule** (points within its bound, shape, or advisory), as the Rust crate's harness holds it (`tests/common/mod.rs`) | A CPU rendering's contract is zero, and it is reachable: `scalar.py` uses arithmetic, `abs`, `min`, `max`, `floor` and `sqrt`, each exact or correctly rounded in IEEE 754 and in .NET, and .NET never fuses `a * b + c` unless told to | A measured bound. Needless where exactness is reachable |
| CS2 | What it is ported from | **`scalar.py`**, the reference [PORTING.md](../../spec/PORTING.md) names, line for line with its types at each step; **the Rust crate as the guide to structure** (its files, its order, its wrapping hashes), since it already says each step's type. A conversion is an explicit `(float)` or `(double)` cast at each step `scalar.py` converts, never left to the compiler | The hog set is numpy's output, and the Rust crate has resolved every float32 and float64 step against it. ECMA-335 lets a runtime hold a float wider than its type between stores; an explicit cast rounds it | Port from FastNoiseLite's C#. Its numbers are the original set's, not the hog set's |
| CS3 | Where it lives | **`packages/csharp/HogNoise/`**: `src/HogNoise.csproj`, `tests/HogNoise.Tests.csproj`, its own `README.md`, and copies of `LICENSE` and `NOTICE`. At the root, as the layout ADR's L3 says of a language's workspace file: **`HogNoise.sln`**, and **`global.json`** pinning the .NET SDK to a version, `8.0.417` (this machine's, the trial's) with `rollForward` `latestPatch`, as `rust-toolchain.toml` pins Rust's (`1.98.1`); `ci.yml` installs it with `actions/setup-dotnet` reading `global.json`, so the runner image's own SDKs do not decide it | L3, as the Rust crate did. An exact pin makes a build on CI and on a person's machine the same compiler | Pin the major version only. The runner's newest 8.0 would change under the tests |
| CS4 | The target | **`netstandard2.1`, C# 9** (`LangVersion 9.0`), `Nullable` enabled, warnings as errors; **no `init` accessors and no `record` types**, which need an `IsExternalInit` shim on netstandard2.1 that would travel into a Unity project. The tests on **`net8.0`** | netstandard2.1 is the newest Unity (2021.2 and later) loads, and Godot 4 and .NET from 3.0 load it; it has `Span<T>` and `BitConverter.Int32BitsToSingle` (checked by a trial build). C# 9 is the most Unity's compiler accepts | `net8.0` only. Godot alone; Unity cannot load it |
| CS5 | Its dependencies | **None at run time**: `src/HogNoise.csproj` has no `PackageReference`. The tests take **NUnit** with its adapter and the test SDK, restored in locked mode from a committed `packages.lock.json`; JSON and SHA-256 come from .NET 8's own library | Mirrors the Python package's numpy-only rule and the Rust crate's RP4. NUnit is the framework Unity's own test runner uses, so the same tests can run inside Unity later | xUnit. As good on .NET, unusable in Unity's runner |
| CS6 | The tables | **A generated C# source file, `src/Tables.g.cs`**, holding each table of `spec/tables/` as its float32 bit patterns (`uint`), turned to `float` once with `BitConverter.Int32BitsToSingle(unchecked((int)bits))`; written by a command in `apps/hog-noise-tools` beside `hog-noise-spec`, and checked in. **Two tests hold it**: the C# tests compare every value's bits with `spec/tables/`, and `tests/test_csharp_port.py` runs the command into a temporary folder and fails when its output differs from the committed file | A Unity user often copies source files, not a DLL, and an embedded resource does not travel with source. Bit patterns cannot be rounded by a literal's parsing. Generated and committed, like `spec/` and `hog_noise.h` | An embedded resource read at start-up. Smaller source, but lost when the files are copied |
| CS7 | Its interface | **Mirrors the Python sampler (the Rust crate's RP5) in .NET's naming.** `NoiseParams` is a sealed class with a property per field, each defaulting to Python's default; enums carry the schema's integer values under C# member names (`NoiseType.OpenSimplex2`). `NoiseParams.FromFields(IEnumerable<KeyValuePair<string, object?>>)` takes enum members by the schema's names (`"OPEN_SIMPLEX2"`, no aliases) and refuses a wrong value type as the record cases say, so every record case can be expressed, `bool_for_int` included. **`new Sampler(p)`** validates, normalises and keeps its own copy, so changing the record later changes no sampler; `FromFields` validates too. The derived values and the kernel arguments are `internal`, seen by the tests through `InternalsVisibleTo`. **`Sample(double x, double y, double z = 0)`** returns a `double`, the point rounded to float32 first, as Rust's `sample`. Point calls take `ReadOnlySpan<float>` inputs and a `Span<float>` output, with array overloads. **`SampleGrid((long, long, long) start, (int, int, int) shape, (double, double, double) scales, Span<float> out)`**, and the grid and warp calls also return a new array, as Python's do (the types are the author's call) | One set of calls in every language, and HogSDF mirrors them by name. Spans let a Unity `NativeArray` or a pooled buffer be used without a copy; the array forms are what a script expects | An idiomatic interface of its own (`IEnumerable`, a builder). It would drift from Python's and HogSDF's |
| CS8 | Lengths and refusals | **Exceptions, as .NET does, each before anything is written.** A refused record throws `NoiseParamsException` with `Kind` (`Invalid` for Python's `ValueError`, `Unsupported` for its `NotImplementedError`, as PORTING.md maps them) and `Field`. A gradient a configuration has not got throws `NotSupportedException`. Lengths, as the C interface's CI3: inputs and `out` are `n` long, a gradient's output `3n` (`2n` in 2D), a warp's output `3n` (`2n`); a grid's `out` equals the shape's product, a product past `int.MaxValue` (a span's limit) and a `start + i` past `long` throw `ArgumentOutOfRangeException`, any other mismatch `ArgumentException`. No output may overlap an input | Exceptions are how a C# caller expects a refusal; unlike the C++ wrapper (CI9) no host turns them off | Status codes as the C interface returns. Foreign to C# |
| CS9 | Threads and speed | **A `Sampler` is immutable and may be read from any number of threads at once.** Single-threaded scalar code, no `System.Numerics` vectors, no Burst; threads and SIMD are follow-ups if a user asks | A job system samples one noise from many workers. Vectorising reorders floating-point work, which breaks CS1 | SIMD now. Faster, but a second proof of exactness for each width |
| CS10 | How CI runs it | **`tests/test_csharp_port.py`** runs `dotnet restore --locked-mode` (`dotnet test` has no such switch, the trial found), then `dotnet format --verify-no-changes`, `dotnet build --no-restore` with warnings as errors, and `dotnet test --no-build` in Debug and Release from the root, as `tests/test_rust_crate.py` runs cargo, with the same three cases: **`HOG_NOISE_REQUIRE_DOTNET=1`**, set in `ci.yml`'s `check` job, makes a missing `dotnet` a failure; elsewhere it runs where `dotnet` is on `PATH` and skips where it is not. `ci.yml`'s `check` job gains the `setup-dotnet` step and that variable; **the ruleset does not change**, since `check` already blocks a merge on Ubuntu and Windows | The pattern the Rust crate set. The C interface is not a port (the glossary), so C# is the second language with ports, and the layout ADR's L4 move to a job per language waits for a third | A `csharp` job of its own. It would need the ruleset changed to block a merge, which is the owner's call; L4 says when |
| CS11 | Unported features | **The Rust spec's R3, unchanged**: while the build is in increments, a feature not yet ported is refused at `new Sampler` as `Unsupported` and named by capability in the port's **pending list**; a case refused for a capability not on it fails, and an entry no case is refused for fails as stale, so the list only shrinks. The last increment empties it, and it then takes outputs only, as the glossary says | The rule already proven on the Rust crate; nothing passes by being skipped | `[Ignore]` on tests, which nobody un-ignores |
| CS12 | A C# standard | **`Docs/standards/csharp.md`**, short, written with the spec as [rust.md](../standards/rust.md) was: naming; hashing in `unchecked` blocks; CS2's explicit casts; `min` and `max` written as `scalar.py`'s comparisons are, never `Math.Min`, `Math.Max` or `MathF`, whose NaN rules differ; no `unsafe`; and the SDK's analyzers at `AnalysisLevel` `latest-recommended` as errors | A second hand-written port needs its rules written down before the builder writes it, and the gate's reviewers read the standards | Rely on `dotnet format` alone. It checks layout, not CS2's casts |
| CS13 | Name, licence, publishing | **`HogNoise`**, MIT with the repository's `LICENSE` and `NOTICE` copied in, **`IsPackable` false**; no NuGet package, no Unity package (`package.json`) and no Godot add-on | Publishing to NuGet or the Unity registry is outward-facing and the owner's call later, as crates.io and PyPI are | Publish now. Not asked for, and a package name is hard to take back |

## How it is proven

**The tests** are in `tests/HogNoise.Tests`, run in Debug and Release on both of CI's checks through
`tests/test_csharp_port.py`, which holds the structure too:

- **The port spec.** Every file `spec/manifest.json` lists hashes to its sha256; `Tables.g.cs` equals `spec/tables/`
  bit for bit, and equals the command's fresh output (CS6).
- **The record cases.** Every accepted case builds a record whose fields equal `normalised` and whose derived values
  equal `derived`, `kernel_args` in its order; every refused case throws `NoiseParamsException` of its kind. Every case
  runs; none is exempt.
- **The hog set.** Every hog case builds its record by name and goes through the call its output and point set name,
  as the Rust harness chooses (`tests/common/mod.rs`): a point set with `from` through `SampleGrid`, reordered only
  when its `order` is `"F"`; otherwise the point call for the case's dimensions; a gradient case through the gradient
  call, comparing the gradient. The output's bits equal the case's file.
- **The original set**, each case by its compare rule (CS1).
- **The harness's own tests**, as the Rust crate's `tests/harness.rs`: a malformed manifest, a path that leaves the
  folder, a stale pending entry and a refusal not on the list each fail.
- **The edges**: each of CS8's lengths throws its exception and writes nothing; a gradient refused throws
  `NotSupportedException`; `Sample` at a point equals `SamplePoints` at that point; one sampler read from eight threads,
  each interleaving many calls over different cases, gives the single-threaded bits.
- **The structure**, in `tests/test_csharp_port.py`, as `tests/test_rust_crate.py` holds the crates: the README exists,
  `LICENSE` and `NOTICE` equal the root's byte for byte, `IsPackable` is false, `src/HogNoise.csproj` has no
  `PackageReference`, and CS4's and CS12's build settings are set; plus its own error paths (a nonzero exit, a `dotnet`
  that cannot start).

**A mutation**, one wrong constant in a hash, is shown failing the hog-set test once in the build's pull request: a
demonstration that the test bites, not a test.

## What the build touches beside the port

- **Line endings, LF everywhere**: `.gitattributes` gains `*.cs`, `*.csproj`, `*.sln`, `*.props`, `global.json` and
  `packages/csharp/**/packages.lock.json` as `text eol=lf`, and a root `.editorconfig` sets `end_of_line = lf` for
  `*.cs`, so `dotnet format` refuses a CRLF file. The trial found that, without `end_of_line`, `dotnet format` does not
  check line endings at all, and a fresh Windows checkout writes C# files as CRLF.
- **`.gitignore` gains `bin/` and `obj/`.** The trial found it covers neither, and that every gate stage passed with 246
  build outputs staged, some holding a local user's home path; nothing else would stop them.
- **The live-layers test leaves `bin` and `obj` out of its copy, as it does `target`.** The trial reproduced
  [PR #128](https://github.com/HogJonny-AMZN/HogNoise/pull/128)'s race with `dotnet`: beside a `dotnet clean` and
  `dotnet build` loop, 1 run in 12 failed copying a `.pdb` the build held open. `framework.toml`'s override on
  `tests/test_boundaries.py` widens with it, and
  [ai-first-template#649](https://github.com/HogJonny-AMZN/ai-first-template/issues/649) hears of it.
- [PORTING.md](../../spec/PORTING.md)'s *The ports* gains C#, and the README's *How it's checked* gains the port when it
  lands.

## The build, in increments

The ticket's stages: this design, locked by the owner; a spec; a plan per increment; each increment one pull request,
built test first by the builder session. The builder session ran a trial of the tools on 2026-12-20 (the
projects of CS4 and CS5, the gate's fast stages, the live-layers test and line endings); its findings are in CS3, CS10,
*What the build touches* and *Risks*. The increments are the Rust crate's three, each green on its own and each
emptying part of the pending list:

1. **The library and the smooth noises:** the projects, `global.json`, the test harness, `NoiseParams` and
   `FromFields`, `Tables.g.cs` and its command, OpenSimplex2, OpenSimplex2S, Perlin, Value, ValueCubic, the 3D
   transforms, and FBm, Ridged and PingPong.
2. **The rest of the originals:** cellular, white noise, classic Simplex, Billow, RigidMulti, domain warp and the
   perturbs.
3. **HogNoise's own:** the gradients and the slope-damped fractal.

Cost: **3 to 5 days**, below the 4 to 6 the ticket was written with, because the Rust crate has already resolved each
step's type.

## Risks

- **IL2CPP and fused multiply-add.** Unity's IL2CPP compiles C# to C++, and a C++ compiler may fuse `a * b + c`
  (Clang's default on ARM). CS1 is proven on .NET 8 only; whether IL2CPP keeps the bits is not known, and the README
  says so. Proving it needs Unity in CI, which needs a licence: a ticket of its own (see *Out of scope*).
- **Greater precision between stores.** ECMA-335 allows a runtime to hold a float wider than its type. CoreCLR and
  Mono on x64 and ARM64 do not, and CS2's casts round where `scalar.py` rounds; nothing checks a cast is there but the
  hog set's result, which is why every case runs in both build profiles. 32-bit x86 under the old x87 instructions is
  not supported, and the README says so.
- **The template's tools and C#.** The trial (2026-12-20) ran the gate's eight fast stages over C# sources, `bin/`
  and `obj/`: none refused a C# file, and none guarded against build outputs either, which the `.gitignore` lines
  above settle. A check that refuses a C# file later is boarded, never worked round.
- **NuGet at test time.** The tests restore NUnit from nuget.org: about 17 s the first time, about 2 s warm, and a
  92 MB package cache. The lock file pins it (the trial saw locked mode refuse a changed version, `NU1004`), and a
  machine with no network and no cache cannot run the tests, which the skip message says.

## Out of scope

- **The port inside Unity and Godot**, run against the hog set: Godot can run headless in CI for nothing, Unity needs
  a licence. Boarded in the Icebox with this design as
  [`2026-12-20-the-csharp-port-inside-unity-and-godot`](../plan/board/2026-12-20-the-csharp-port-inside-unity-and-godot.md).
- Packages for NuGet, Unity or Godot (CS13); threads, SIMD and Burst (CS9); the GPU.
- A C# wrapper over the C interface (option B).

## Terms introduced

None. **Port**, **rendering** and **pending list** are already in [the glossary](../glossary.md); the pending list's
row gains the C# port's beside the Rust crate's in the build's first pull request.

## Downstream

LargeWorlds and HogSDF are Python and are unchanged; nothing they pin moves. HogSDF mirrors HogNoise's calls by name,
and CS7 keeps the same calls in C#; both sessions are told when the port lands.
