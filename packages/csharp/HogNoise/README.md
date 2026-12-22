# HogNoise for C#

A pure C# port of HogNoise's Python package `hog_noise` (its scalar reference, `scalar.py`), for Unity and Godot, held
bit for bit to the hog cases in [`vectors/`](../../../vectors/README.md). It is a [port](../../../spec/PORTING.md): the
same noise, not a new one, and right only where it gives the vectors' numbers.

One library, `netstandard2.1`, C# 9: no dependencies, no `unsafe`, no threads of its own. It is not on NuGet; use it
from this repository, by adding `src/HogNoise.csproj` to a solution or by copying `src/` into a project.

It is built in increments ([the C# port's spec](../../../Docs/superpowers/specs/2026-12-20-a-csharp-port.md)).

## What it covers

| Feature | State |
| --- | --- |
| The parameter record: every field, its defaults, its refusals and derived values | all of it |
| Every noise, 2D and 3D, with the 3D rotations: OpenSimplex2, OpenSimplex2S, Perlin, Value, ValueCubic, Cellular (every distance and return, Cave and NoiseLookup among them), white noise and classic Simplex | ported |
| The fractals none, FBm, Ridged, PingPong, Billow and RigidMulti | ported |
| The domain warp (OpenSimplex2, OpenSimplex2Reduced and BasicGrid; single, progressive and independent), in the point path and alone through `WarpPoints` | ported |
| The perturbs, every type | ported |
| The gradient call and the slope-damped fractal | increment 3 |

`new Sampler` refuses a record needing what is not ported yet, as `NoiseParamsException` with `Kind`
`Unsupported`, naming each missing capability in its message. 368 hog cases pass bit for bit, and the 51 original cases
this build can sample pass as `hog_noise.conformance` judges them; the rest of the hog set, the gradients and the
slope-damped fractal, comes with increment 3.

## Using it

```csharp
using HogNoise;

var p = new NoiseParams
{
    Seed = 1337,
    Frequency = 0.01,
    NoiseType = NoiseType.OpenSimplex2,
    FractalType = FractalType.Fbm,
    Octaves = 4,
};
var sampler = new Sampler(p); // a validated copy: normalises and refuses as Python's NoiseParams does

// Many points: float in, float out, a length mismatch refused before anything is written.
float[] xs = { 0.0f, 1.5f, 3.0f };
float[] ys = new float[3];
float[] zs = new float[3];
var output = new float[3];
sampler.SamplePoints(xs, ys, zs, output); // and SamplePoints2D without zs; each also takes spans

// A grid, C order (x outermost): cell [ix, iy, iz] at (float)((start + i) * scale) on each axis.
float[] field = sampler.SampleGrid((0, 0, 0), (256, 256, 1), (1.0, 1.0, 1.0));

// One point, as a double and unrounded, as Python's `sample` returns it.
double value = sampler.Sample(10.0, 20.0, 30.0);

// The domain warp alone: where each point moves to, three values a point (x, y, z), in the points' order.
var warp = new Sampler(new NoiseParams { Frequency = 0.1, DomainWarp = DomainWarpType.OpenSimplex2, DomainWarpAmp = 30.0 });
float[] moved = warp.WarpPoints(xs, ys, zs); // and WarpPoints2D, two a point; each also takes an output or spans
```

`NoiseParams.FromFields` reads the record from name and value pairs, the vectors' form, refusing what Python's
`NoiseParams.from_dict` refuses. `Validated()` returns a normalised copy, or throws `NoiseParamsException` naming the
field; `sampler.Params` is a copy too, so changing either record changes nothing in the sampler.

A sampler holds nothing a call changes: one may be shared by any number of threads. No output may overlap an input;
nothing checks it.

## The contract

Each method is a port of the `scalar.py` function its `<remarks>` names, with the same operations on the same types in
the same order: `long` wrapped to 32 bits where Python wraps, `double` after the frequency multiply, each rounding to
`float` written as a cast, FastNoiseLite's rounding quirks kept (`FastFloor(-1.0)` is -2), and no fused multiply-add,
no `Math.Min` or `Math.Max` (whose NaN rules are not Python's). That is what "bit for bit" rests on, and the tests prove
it case by case, on .NET 8, in Debug (overflow checked) and Release.

Not proven: Unity's IL2CPP and Mono, Godot's .NET, and 32-bit x86, none of which the tests run on. A coordinate that is
NaN, infinite or past about 2^63 after the frequency multiply gives a number and throws nothing; which number is not
promised, since C# leaves an unchecked `(long)` of it unspecified.

## Its tests

From the repository's root:

```bash
dotnet restore HogNoise.sln --locked-mode
dotnet build HogNoise.sln -c Debug --no-restore -warnaserror
dotnet test HogNoise.sln -c Debug --no-build       # and the same two in Release: both must pass
dotnet format HogNoise.sln --verify-no-changes --no-restore
```

`tests/VectorsTests.cs` runs every case in `vectors/`, each file's sha256 checked first:

- a hog case passes when every value's bits are equal;
- an original case is judged as `hog_noise.conformance` judges it;
- a case refused is allowed only for a capability `tests/Pending.cs` lists and the case needs; an entry no case is
  refused for fails as stale, so that list only shrinks, to empty at increment 3.

`tests/RecordCaseTests.cs` holds the record to `spec/params.cases.json`, `tests/TablesTests.cs` holds the tables to
`spec/manifest.json`, `tests/SamplerTests.cs` holds the calls' contract, and `tests/HarnessTests.cs` proves the
harness itself. The repository's gate (`make check`) runs all of these through `tests/test_csharp_port.py`, and CI runs
them on Ubuntu and Windows. The SDK is pinned by `global.json` at the root.

`src/Tables.g.cs` is generated from `spec/tables/` by `make csharp-tables`; do not edit it.

## Licence

MIT, see [LICENSE](LICENSE). The lookup tables in `src/Tables.g.cs`, from `spec/tables/`, are FastNoiseLite's, as
[NOTICE](NOTICE) says.
