# WGSL coding standards

**Status:** Living. HogNoise's own, written 2026-12-13 from [the GPU port's spec](../superpowers/specs/2026-11-14-gpu-port.md)
and the shader as it stands, as [python.md](python.md) and [rust.md](rust.md) are for their languages.
**Read with:** [the GPU port's spec](../superpowers/specs/2026-11-14-gpu-port.md) (*The shader*, *The tolerance*) ·
[the emitted languages' spec](../superpowers/specs/2026-11-15-emitted-languages.md) ·
[the shaders' README](../../packages/python/hog-noise/src/hog_noise/shaders/README.md) · [testing.md](testing.md)

**What it covers.** `packages/python/hog-noise/src/hog_noise/wgsl/noise.wgsl`, the one shader written by hand. HLSL,
GLSL and SPIR-V are **emitted shaders**: naga writes them from that file with `make shaders`, and nobody edits them (the
glossary's *Emitted shader*). Metal will be emitted the same way. `Spikes/` is outside this standard.

**The rule for translating** is rust.md's: where `python.md` states a principle, WGSL keeps it; where it states a
tool's setting, WGSL takes its own default. WGSL has no official formatter or linter, so the settings below are this
file's own, and naga is the check.

## The file's header

The file starts with a `//` comment saying what it is, what it is a port of, its precision, and the spec that governs
it. WGSL has no doc comments, so this is the module docstring's equivalent:

```wgsl
// HogNoise: every noise in WGSL, ported function for function from src/hog_noise/scalar.py; the CPU function's name and
// line are in the comment above each function. Float32 throughout, where the CPU computes in float64 after the frequency
// multiply. i32 arithmetic wraps, as scalar.py's _wrap32 emulates, and >> on i32 is arithmetic, as Python's is.
// Spec: Docs/superpowers/specs/2026-11-14-gpu-port.md.
```

A section of the file opens with a rule line (`// ----`) and a comment naming what follows, in `scalar.py`'s order.

## Comments, the docstrings' equivalent

- **Every ported function names its original** in the comment line above it, `// scalar.py: <name> (<line>)`, then
  anything a reader needs that the code does not say. The name is the anchor; the line number is a convenience that
  drifts as `scalar.py` grows, and is brought up to date when the function is next touched.
- **A function with no original** (a table accessor, an entry point, `point_index`) says what it is for in one line,
  and what it must agree with elsewhere (`gpu._MAX_GROUPS`, a test by name).
- **A shape that differs from `scalar.py`'s says why**, in the comment, and the GPU spec carries the amendment: the
  single warp run as the progressive loop once (WARP on Direct3D 12 computed the CPU's shape wrongly), the wrapped
  `PRIME_X2` constants (an overflowing constant shift is a shader-creation error), the noise lookup calling the noises
  directly (WGSL forbids recursion).
- No commented-out code, and no `TODO` merged without a board ticket named beside it.

## Names

- **Functions keep `scalar.py`'s names**, the leading underscore of a private helper included (`_hash2`,
  `_cellular_finish`), so a search finds both sides.
- **Constants keep `scalar.py`'s names in capitals** (`PRIME_X`, `NOISE_OPEN_SIMPLEX2`), and their values are the
  schema's `x-values` where the schema has them.
- **A parameter the function changes is taken as `<name>_in`** and copied to a `var <name>`, since WGSL parameters are
  immutable (`seed_in`, `x_in`).
- **Bindings are short capitals** (`P` the parameters, `T` the tables, `XS`, `YS`, `ZS`, `OUT`, `G` the grid), declared
  once at the top, each with its `@group(0) @binding(n)`. The host's binding order and the emitted shaders' binding
  tables follow them, and the shader manifest records each.
- **Entry points are the drivers' names** (`sample_points_3d`, `sample_grid`, `warp_points_2d`), each
  `@compute @workgroup_size(64)`.

## Types and arithmetic

What the GPU is held to is the tolerance file, not the bits, so these rules keep it inside that tolerance:

- **`f32` throughout.** No float64 emulation and no coordinate split (the spec's *Precision*). `i32` for anything
  `scalar.py` reduces with `_wrap32`: WGSL's `i32` multiply and add wrap, and `>>` on an `i32` is arithmetic, as
  Python's is. `u32` only for indices and the grid's counts.
- **Float constants are abstract** (`const SQRT3 = 1.7320508075688772935274463415059;`, no type), so an expression over
  them folds at full precision and rounds to `f32` once where it is used, as the CPU's float64 literal would. An integer
  constant is typed `i32`.
- **`scalar.py`'s quirks are reproduced, not corrected**: `_fast_floor`'s `int(f) - 1` for every negative `f`, Python's
  `min` and `max` order, the integer steps `scalar.py` takes. Where it calls `np.floor`, WGSL calls `floor`; nowhere else.
- **No `fma`, and no rewrite for speed** that changes the order of operations: the drivers may contract on their own,
  and the tolerance file measures that; the source does not add to it.
- **`let` by default; `var` only for what changes.**
- **No recursion** (WGSL forbids it) and no dynamic indexing past a table's length: an index is masked as `scalar.py`
  masks it.

## Layout

- **Four-space indents, no tabs, lines at most 120 characters**, `python.md`'s width, since WGSL has no community
  default and the file's comments wrap there.
- **Declarations spaced as the file has them**: `x : f32`, `fn name(a : i32) -> f32`, struct fields one per line. A
  one-line accessor may sit on one line (`fn gradients_2d(i : i32) -> f32 { return T[i]; }`).
- **Order: structs, bindings, table accessors, constants, then the functions in `scalar.py`'s order**, the entry points
  last.

## The host's side

The shader trusts nothing it cannot check, and the host checks it first (`gpu.py`):

- **Lengths before dispatch.** WGSL's robust access clamps an index past a buffer's end to its last element, silently,
  so `gpu.py` refuses unequal coordinate arrays before anything is bound (`test_gpu.py` holds it).
- **Refusals before the shader**: an `octaves` or `perturb_octaves` past 32, and any feature the shader has no branch
  for (the slope-damped fractal, until the derivatives design's stage 5), are refused when the sampler is built.
- **A constant that couples the two sides** (`point_index`'s `65535u * 64u` and `gpu._MAX_GROUPS * gpu.WORKGROUP`) is
  named in both comments, and a test holds them together.

## The checks

| Check | What it holds | Where it runs |
| --- | --- | --- |
| naga's validation, when the pipelines are built | The file is valid WGSL, every entry point builds | `test_gpu.py::test_every_pipeline_builds`, on any adapter, software ones included |
| The vectors, under `vectors/tolerance/wgpu.json` | The values, per feature, against the hog set | the `wgpu` rung's conformance run, on CI's GPU legs |
| The shader manifest's hashes | The emitted shaders are what the pinned naga writes from this file | the drift tests in `tests.yml`; `shaders.yml` against naga itself |
| The emitted shaders' hosts | Each emitted shader compiles and runs in its own language's tools | `hosts.yml` and the GPU legs |

Not held by any check yet: the `scalar.py:` comment above each function, and the 120-character width. Both are
measured in *As it stands* below.

## Changing the shader

- **Any edit to `noise.wgsl` changes its hash**, so the same pull request runs `make shaders` with the pinned naga
  (`apps/hog-noise-tools/naga-version.txt`) and commits the emitted shaders and the manifest it writes.
- **A change that moves the values is measured, not guessed.** If the tolerance file no longer holds, the bounds are
  measured again with `hog-noise-measure-gpu` and its records committed, as the GPU spec's
  *The tolerance* says. A bound is never widened by hand.
- **Read the GPU holds file before any run that uses the GPU** (ledger P-38), and run no full gate during another
  session's hold (P-35).

## As it stands

Measured on `noise.wgsl` at `ad7a265`: 77 functions, 70 of them with a `// scalar.py: <name> (<line>)` comment. Every
name is a function `scalar.py` has; 6 of the line numbers have drifted. The other 7 have no original: the four table
accessors, `point_index`, and the entry points `sample_points_3d` and `sample_points_2d`. Three lines
are 121 characters (2, 528 and 796). None of these is fixed here, since any edit to the shader is a re-emit of every
emitted shader: they are brought into line by the next pull request that changes the shader for its own reason.

## Hygiene

Before every push the gate is clean (`make check`). Commit identity is the rule in
[definition-of-done.md](definition-of-done.md). The shader's algorithms are FastNoiseLite's and FastNoiseSIMD's,
credited in `NOTICE`.
