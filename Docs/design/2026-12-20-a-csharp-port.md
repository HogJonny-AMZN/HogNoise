# A C# port: the noise as a pure C# library, held to the hog set bit for bit

**Status:** Proposed 2026-12-20. The owner chose its shape in the session (2026-12-20): *"A go with the pure C# hand
port"*, over a wrapper on the C interface (B) and the wrapper first with the port later (C). The decisions below (CS1
to CS12) are the coordinator's recommendations for the rest, accepted as written by the owner's lock unless the owner
says otherwise.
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
code and no dependency at run time, so it runs wherever .NET does: .NET 6 and later, Godot 4's .NET build, and Unity's
Mono and IL2CPP back ends.

"All of it" is the hog set's whole surface, 456 cases today, in the Rust crate's four folders (`hog/fnl/` 226,
`hog/fns/` 142, `hog/hog/` 64, `hog/slope_damped/` 24). Nothing in Python changes.

Its surface is the Python sampler's, call for call, in C#'s names:

| C# | Python and Rust |
| --- | --- |
| `NoiseParams`, its properties, `NoiseParams.FromFields(...)` | `NoiseParams`, `NoiseParams::from_fields` |
| `new Sampler(NoiseParams)` | `make_sampler` (the numpy rung), `Sampler::new` |
| `Sample(x, y, z)` | `sample` |
| `SamplePoints`, `SamplePoints2D` | `sample_points`, `sample_points_2d` |
| `SamplePointsWithGradient`, `SamplePointsWithGradient2D` | `sample_points_with_gradient`, `_2d` |
| `SampleGrid` | `sample_grid` (Rust's `sample_grid_into`) |
| `WarpPoints`, `WarpPoints2D` | `warp_points`, `warp_points_2d` (Rust's `_into`) |

## Decisions

Each is a two-way door: nothing is published (CS12), so no name it exports is anyone's to keep yet. The spec writes
the exact signatures from these.

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| CS1 | What it is held to | **The hog set, bit for bit**, every case, in Debug and in Release; the original set within each case's manifest bound, as the Rust crate is | A CPU rendering's contract is zero, and it is reachable: `scalar.py` uses only arithmetic, `floor` and `sqrt`, which IEEE 754 and .NET give correctly rounded, and .NET never fuses `a * b + c` unless `Math.FusedMultiplyAdd` is written | A measured bound. Needless where exactness is reachable |
| CS2 | What it is ported from | **`scalar.py`**, the reference [PORTING.md](../../spec/PORTING.md) names, line for line with its types at each step; **the Rust crate as the guide to structure** (its files, its order, its `wrapping_` hashes), since it already says each step's type | The hog set is numpy's output; the Rust crate has already resolved every float32 and float64 step against it. A conversion is written as an explicit `(float)` or `(double)` cast at each step `scalar.py` converts, never left to the compiler, because ECMA-335 lets a runtime hold a float at greater precision between stores | Port from FastNoiseLite's C#. Its numbers are the original set's, not the hog set's |
| CS3 | Where it lives | **`packages/csharp/HogNoise/`**: `src/HogNoise.csproj` and `tests/HogNoise.Tests.csproj`, its own `README.md`, and copies of `LICENSE` and `NOTICE`. At the root, as the layout ADR's L3 says of a language's workspace file: **`HogNoise.sln`**, and **`global.json`** pinning the .NET SDK's major version, as `rust-toolchain.toml` pins Rust | L3, as the Rust crate did | Its own repository. A copy of `vectors/` that goes stale |
| CS4 | The target | **`netstandard2.1`, C# 9** (`LangVersion 9.0`), `Nullable` enabled and warnings as errors; the tests on **`net8.0`** | netstandard2.1 is the newest that Unity (2021.2 and later) loads, and Godot 4 and every .NET from 3.0 load it; it has `Span<T>`. C# 9 is the most Unity's compiler accepts | `net8.0` only. Godot alone; Unity cannot load it |
| CS5 | Its dependencies | **None at run time.** The tests take **NUnit** with its adapter and the test SDK, restored in locked mode from a committed `packages.lock.json`; JSON and SHA-256 come from .NET 8's own library | Mirrors the Python package's numpy-only rule and the Rust crate's RP4. NUnit is the framework Unity's own test runner uses, so the same tests can run inside Unity later | xUnit. As good on .NET, unusable in Unity's runner |
| CS6 | The tables | **A generated C# source file, `src/Tables.g.cs`**, holding each table of `spec/tables/` as its float32 bit patterns (`uint`), turned to `float` once at start-up with `BitConverter.Int32BitsToSingle`; written by a command in `apps/hog-noise-tools`, checked in, and held to `spec/tables/` by a test that compares every value's bits and fails on drift | A Unity user often copies source files, not a DLL, and an embedded resource does not travel with source. Bit patterns cannot be rounded by a literal's parsing. Generated and committed, like `spec/` and `hog_noise.h` | An embedded resource read at start-up. Smaller source, but lost when the files are copied |
| CS7 | Its interface | **Mirrors the Python sampler (the Rust crate's RP5) in .NET's naming.** `NoiseParams` is a sealed class whose properties default to Python's defaults, with each enum by the schema's integer values and C# member names (`NoiseType.OpenSimplex2`); `FromFields` takes name and value pairs with enum members by the schema's names (`"OPEN_SIMPLEX2"`), as the record cases do. `new Sampler(p)` validates and keeps a copy, so a record changed later changes no sampler. Point calls take `ReadOnlySpan<float>` inputs and a `Span<float>` output; an overload taking arrays calls it | One set of calls in every language, and HogSDF mirrors them by name. Spans let a Unity `NativeArray` or a pooled buffer be used without a copy | An idiomatic interface of its own (`IEnumerable`, a builder). It would drift from Python's and HogSDF's |
| CS8 | Refusals | **Exceptions, as .NET does.** A refused record throws `NoiseParamsException` with `Kind` (`Invalid` for Python's `ValueError`, `Unsupported` for its `NotImplementedError`, as PORTING.md maps them) and `Field`; a gradient a configuration has not got throws `NotSupportedException`; a length that does not match throws `ArgumentException`, before anything is written | Exceptions are how a C# caller, Unity and Godot included, expects a refusal; unlike the C++ wrapper (CI9) no host turns them off | Status codes as the C interface returns. Foreign to C# |
| CS9 | Threads and speed | **A `Sampler` is immutable and may be read from any number of threads at once.** Single-threaded scalar code, no `System.Numerics` vectors, no Burst; threads and SIMD are follow-ups if a user asks | A job system samples one noise from many workers. Vectorising reorders floating-point work, which breaks CS1 | SIMD now. Faster, but a second proof of exactness for each width |
| CS10 | How it is proven | **`dotnet test`** reads the manifest and checks every file's sha256, runs every hog case by its fields and compares bits, holds the original set to its bounds, runs every record case (accepted: fields and derived values; refused: its kind), and holds `Tables.g.cs` to `spec/tables/`. **`tests/test_csharp_port.py`** runs `dotnet format --verify-no-changes`, `dotnet build` with warnings as errors, and `dotnet test` in Debug and Release from the root, as `tests/test_rust_crate.py` runs cargo; **`HOG_NOISE_REQUIRE_DOTNET=1`** in `ci.yml`'s `check` job makes a missing `dotnet` fail there, and elsewhere it skips. A list of features not yet ported is the only exemption while the build is in increments, and the last empties it. **A mutation** (one wrong constant in a hash) is shown failing once in the build's pull request | The pattern the Rust crate set, so CI and the ruleset do not change: `check` already runs on Ubuntu and Windows, whose runners carry the .NET SDK. The C interface is not a port (the glossary), so C# is the second language with ports, and the layout ADR's L4 move to a job per language waits for a third | A `csharp` job of its own. It would need the ruleset changed to block a merge, which is the owner's call; L4 says when |
| CS11 | A C# standard | **`Docs/standards/csharp.md`**, short, written with the spec as [rust.md](../standards/rust.md) was: naming, `unchecked` hashing, the explicit casts of CS2, no `unsafe`, no `Math.FusedMultiplyAdd`, and the analyzers the build turns on | A second hand-written port needs its rules written down before the builder writes it, and the gate's reviewers read the standards | Rely on `dotnet format` alone. It checks layout, not CS2's casts |
| CS12 | Name, licence, publishing | **`HogNoise`**, MIT with the repository's `LICENSE` and `NOTICE` copied in, **`IsPackable` false**; no NuGet package, no Unity package (`package.json`) and no Godot add-on | Publishing to NuGet or the Unity registry is outward-facing and the owner's call later, as crates.io and PyPI are | Publish now. Not asked for, and a package name is hard to take back |

## How it is proven

Each item is a test in `tests/HogNoise.Tests`, run in Debug and Release on both of CI's checks through
`tests/test_csharp_port.py`.

- **The port spec.** Every file `spec/manifest.json` lists hashes to its sha256; `Tables.g.cs` equals `spec/tables/`
  bit for bit.
- **The record cases.** Every accepted case builds a record whose fields equal `normalised` and whose derived values
  equal `derived`; every refused case throws `NoiseParamsException` of its kind. A case C# cannot express is named by
  the test and fails if the cases gain another it does not know, as the C interface's test does with `bool_for_int`.
- **The hog set.** Every hog case builds its record by name, samples its point set through the call the case names,
  and the output's bits equal the file's. A gradient case compares the gradient; a grid case is reordered as the
  Rust crate's harness reorders it.
- **The original set**, each case within its manifest bound, as the numpy rendering is held.
- **The edges**: a length that differs throws before anything is written; a gradient refused throws
  `NotSupportedException`; one sampler read from eight threads at once gives the single-threaded bits.
- **A mutation proves the test bites**, shown once in the build's pull request.

## The build, in increments

The ticket's stages: this design, locked by the owner; a spec; a plan per increment; each increment one pull request,
built test first by the builder session. Before the plan, a trial checks the tools: the builder session is running it
now (2026-12-20), and its findings join the spec. The increments are the Rust crate's three, each green on its own and
each emptying part of the exemption list:

1. **The library and the smooth noises:** the projects, `global.json`, the test harness, `NoiseParams` and
   `FromFields`, `Tables.g.cs` and its command, OpenSimplex2, OpenSimplex2S, Perlin, Value, ValueCubic, the 3D
   transforms, and FBm, Ridged and PingPong.
2. **The rest of the originals:** cellular, white noise, classic Simplex, Billow, RigidMulti, domain warp and the
   perturbs.
3. **HogNoise's own:** the gradients and the slope-damped fractal.

Cost: **3 to 5 days**, below the ticket's 4 to 6, because the Rust crate has already resolved each step's type.

## Risks

- **IL2CPP and fused multiply-add.** Unity's IL2CPP compiles C# to C++, and a C++ compiler may fuse `a * b + c`
  (Clang's default on ARM). CS1 is proven on .NET 8 only; whether IL2CPP keeps the bits is not known, and the README
  says so. Proving it needs Unity in CI, which needs a licence: a ticket of its own (see *Out of scope*).
- **Greater precision between stores.** ECMA-335 allows a runtime to hold a float wider than its type. CoreCLR and
  Mono on x64 and ARM64 do not, and CS2's explicit casts round where `scalar.py` rounds; 32-bit x86 under the old
  x87 instructions is not supported, and the README says so.
- **The template's tools and C#.** A gate check that refuses a `.cs`, `.csproj`, `.sln` or `global.json` file, or that
  trips on `bin/` and `obj/` (the live-layers test copies the root, as it copied cargo's `target/` until
  [PR #128](https://github.com/HogJonny-AMZN/HogNoise/pull/128)), is found by the trial and fixed or boarded before
  the plan, never worked round.
- **NuGet at test time.** The tests restore NUnit from nuget.org; the lock file pins it, and a machine with no network
  and no cache cannot run them, which the skip message says.

## Out of scope

- **The port inside Unity and Godot**, run against the hog set: Godot can run headless in CI for nothing, Unity needs
  a licence. Boarded in the Icebox with this design as
  [`2026-12-20-the-csharp-port-inside-unity-and-godot`](../plan/board/2026-12-20-the-csharp-port-inside-unity-and-godot.md).
- Packages for NuGet, Unity or Godot (CS12); threads, SIMD and Burst (CS9); the GPU.
- A C# wrapper over the C interface (option B).

## Terms introduced

None. **Port** and **rendering** are already in [the glossary](../glossary.md), and the C# port is one of each.

## Downstream

LargeWorlds and HogSDF are Python and are unchanged; nothing they pin moves. HogSDF mirrors HogNoise's calls by name,
and CS7 keeps the same calls in C#; both sessions are told when the port lands.
