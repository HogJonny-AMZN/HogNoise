# Spec: derivatives, stage 1: the gradient call on the CPU

**Status:** Accepted 2026-11-28 by the owner's merge of [PR #69](https://github.com/HogJonny-AMZN/HogNoise/pull/69)
(`bbd06e9`, 23:46 UTC) and their "Looks good", with S1 to S4 as recommended. The proof's numbers below are the
plan's trial's, as this page said they would be ([the plan](../plans/2026-11-28-derivatives-stage-1.md)). Written from [the derivatives design](../../design/2026-11-28-analytic-derivatives.md), Accepted 2026-11-28, its stage 1.
**Board:** [`2026-11-01-derivatives-4d-tileable`](../../plan/board/2026-11-01-derivatives-4d-tileable.md)

What gets built, exactly enough that a plan is a list of tasks and a reviewer can check the result against this page.
The design says why: LargeWorlds' terrain wants the gradient of its height, which is HogNoise's 3D noise on y = 0.

## Facts this rests on

Read at `752a1e6`, the design's merge. Paths are under `packages/python/hog-noise/src/hog_noise/` unless they say
otherwise.

**Where the design was wrong, and what this spec does instead:**

| # | The design said | The code says | This spec |
| --- | --- | --- | --- |
| F1 | A port that predates gradients skips the new kind of output | `conformance._case` raises `ConformanceError(f"unknown output ...")` for anything but noise or warp (`conformance.py:316-317`), and `load` re-raises it per case, so the whole manifest fails to load. The format is checked by equality, `FORMAT = 1` (`:33-34`, `:197-199`) | The manifest's format goes to 2, so a reader of format 1 refuses it at once and says why, rather than partway through; decision S1 |
| F2 | The pyfastnoiselite rung must hand off, or "a machine without numba, whose ladder resolves to that rung", is refused | Its priority is -10 (`samplers.py:374`) and `backends.select` skips every negative priority as override only (`backends.py:193-195`); without numba the ladder picks numpy. The `__init__.py` docstring saying otherwise (lines 9-10, 20) is stale | The hand-off stays, for a caller who names the rung; the reason is that a named rung should answer what its siblings answer. The stale docstring is fixed in the build |
| F3 | Weighted strength's `min` clamp is a kink | The clamp is in 2D FBm only: `fractal2` has `min(n + 1.0, 2.0)` (`scalar.py:1749`), `fractal3` has none (`:1802`), and the numpy rung matches (`vectorized.py:1296`) | The kink rule names 2D FBm's clamp, and Ridged's and Billow's `abs`, and nothing else |
| F4 | Refused: warp, perturb, cellular, PingPong, RigidMulti | White noise hashes the float32 bits of the coordinate (`scalar.py:1074-1092`): it has no derivative at all | White noise is refused too, as never differentiable, not as a later stage |

**The rest of what the build rests on:**

- **Rungs.** `NumbaSampler` and `NumpySampler` differ only by the module they call (`samplers.py:197-212`); each
  public call is one driver call, `sample_3d(xs, ys, zs, out, seed, frequency, ...)` (`:70-84`). The two modules'
  drivers are held to identical parameter lists by `test_kernels.py:743-754`.
- **Precision.** numba's arithmetic is float64 after the float32 frequency multiply, with `fastmath` off
  (`scalar.py:15-17`, `:51`); the output is cast to float32 on write (`:2184`). The numpy rung's tables and fractal
  sums are float64 (`vectorized.py:78-81`, `:1288-1289`); only its drivers force float32 (`:1372-1373`,
  `:1451-1453`). So the numpy rung's internals run in float64 if called below the drivers.
- **Order of work** in one 3D sample (`scalar.sample_one_3d`, `:1914-2005`): the seed wrapped, a warp if any, the
  float32 frequency multiply, a perturb if any, `_transform3`, `fractal3`. Stage 1 has no warp and no perturb, so its
  gradient goes back through `fractal3`, then `_transform3` (linear: its transpose), then the frequency (a scale).
- **The 2D skew** applies to OpenSimplex2 and 2S only (`_transform2`, `scalar.py:1704-1709`). Classic Simplex in 2D is
  its 3D field at z = 0 (`:1199-1202`).
- **Generation.** The hog set is made by the numpy rung in `generate_hog`
  (`apps/hog-noise-tools/src/hog_noise_tools/gen_noise_vectors.py:412-544`); case ids and file names know only `warp`
  as a suffix (`case_id`, `case_file`, `:241-248`). It stages into a temporary folder and swaps it in; the manifest's
  replace is the commit point (`:280-298`, `:383-409`).
- **The checks that would break.**
  - `test_the_hog_set_has_the_48_hog_only_cases` asserts exactly 48 (`tests/test_conformance.py:424-432`).
  - The wgpu run requires `ok and complete` over the hog set (`tests/test_gpu.py:174-180`), and a hog case no
    tolerance rule covers fails by design (`vectors/README.md:124-125`).
  - `Tolerance.load` refuses an output other than noise or warp (`conformance.py:498-499`), and `measure_gpu`
    refuses records that are not (`apps/hog-noise-tools/.../measure_gpu.py:435-436`).
- **Names.** `sample_points_with_gradient` collides with nothing public. `*_grad` already names the warp's gradient
  lattice (`_warp_simplex_grad2`), and "gradient" alone names FastNoiseSIMD's gradient perturb (`perturb="gradient"`),
  so kernels here say `_with_gradient` and messages say "gradient perturb" for the perturb.

## What gets built

### The call

On `NumbaSampler`, `NumpySampler` and `FastNoiseLiteSampler`:

```python
def sample_points_with_gradient(self, xs, ys, zs, out, out_gradient) -> tuple[NDArray, NDArray]
def sample_points_with_gradient_2d(self, xs, ys, out, out_gradient) -> tuple[NDArray, NDArray]
```

- `out` is float32 (N,), `out_gradient` float32 (N, 3), or (N, 2) for the 2D call. Both are filled and returned.
- The gradient is d(value)/d(caller's coordinate): `out_gradient[:, 0]` is d/dx.
- **The value equals `sample_points`' value bit for bit** on the same rung, for every point.
- **Refusals**, as `NotImplementedError` raised before any work. The message names the feature, the stage that adds
  it, and the design. The conformance harness already reads `NotImplementedError` as *unsupported*
  (`conformance.py:587-588`).
  - Domain warp (including the domain-warp fractal types): stage 3. Gradient perturb and the other perturbs: stage 3.
  - Cellular: stage 4. PingPong and RigidMulti: a later stage, named in the message as not yet planned.
  - White noise: never, since it has no derivative.
- **`FastNoiseLiteSampler`** holds a `NumpySampler` for the gradient, made on first use, and logs once that the numpy
  rung answers the gradient, as it does a domain warp (`samplers.py:312-316`).
- **`GpuSampler`** gets both methods, refusing as above with stage 5 named.
- **Input checks.** The value calls check nothing today (`samplers.py:70-84`). The gradient calls check that the
  arrays' lengths agree and that `out_gradient` has the right shape and dtype, refusing with a `ValueError` that names
  the shapes, because a wrong (N, 2) passed to the 3D call would otherwise write past or short of a row.

### The kernels

In `scalar.py` and `vectorized.py`, one twin per smooth noise and dimension, sharing the hash helpers:

| Value kernel | Twin | Returns |
| --- | --- | --- |
| `simplex2`, `simplex2s`, `perlin2`, `value2`, `value_cubic2`, `simplex_classic2` | `<name>_with_gradient` | value, d/dx, d/dy |
| `opensimplex2_3`, `opensimplex2s_3`, `perlin3`, `value3`, `value_cubic3`, `simplex_classic3` | `<name>_with_gradient` | value, d/dx, d/dy, d/dz |

- Each twin computes the value in its value kernel's order of operations, so the value is identical; the test holds it.
- `noise_single*_with_gradient`, `fractal*_with_gradient` (None, FBm, Billow, Ridged, weighted strength included) and
  the transforms' transposes, `_transform*_gradient`.
- Drivers `sample_2d_with_gradient` and `sample_3d_with_gradient` in both modules, with the value drivers' parameters
  plus `out_gradient` after `out`. The driver-signature test covers them.
- `warm_up` compiles the new numba drivers too.

**At a kink** the gradient is the derivative of the branch the value code takes: Ridged's and Billow's `abs` at
exactly 0 give 0, and 2D FBm's clamp at exactly 2 takes the clamped branch, so its derivative there is 0.

### The float64 reference

A driver below the numpy rung's float32 drivers, `vectorized.sample_points_float64(params, xs, ys, zs)` and its 2D
twin: frequency applied in float64, then `_transform*`, `_single*` and `_fractal` as they are, returning float64.
Stage 1 needs it for the smooth noises without warp or perturb, and refuses anything else as the gradient call does.
[The ±64k row](../../plan/board/2026-11-28-held-to-65536-units-from-the-origin.md) extends it to every feature; decision
S3 is where it lives.

### The vectors

- **Format 2.** `conformance.FORMAT` becomes 2; the generator writes it; a format 1 reader refuses the new manifest
  with its existing message.
- **A third output kind, `gradient`.** `Case.output` gains it; its file holds `dims` float32 values per point,
  row-major, like a warp's; its id ends `/gradient` and its file `.gradient`; `compare` is points within 0.0, bit for
  bit on the CPU, as every hog case is.
- **The cases**, generated by the numpy rung's gradient driver, all `hog_only`, on `scatter_2d` and `scatter_3d`:
  - each of the six smooth noises, with fractal None, FBm, Billow and Ridged, in 2D and 3D;
  - weighted strength 0.5 with FBm, Billow and Ridged, on OpenSimplex2 and Perlin, in 2D and 3D;
  - the 3D rotations IMPROVE_XY and IMPROVE_XZ, with FBm, on Perlin and OpenSimplex2S.

  The count is the generator's, read from the manifest by a command after generation, not this page's arithmetic.
- **Proven when generated (decision S2).** Each gradient case's every point is compared with a Richardson-extrapolated
  central difference of the float64 reference, taken at the rendering's own noise coordinate (the float32 product of
  coordinate and frequency), with step `h = 1e-6` in noise units. A point passes if each component is within
  `2e-6 * max(1, |difference|)`. A point within a kink's reach (its differences at `h` and `h / 2` disagree by more
  than `1e-6 * max(1, |difference|)`) is not judged and is counted; a case fails if more than 0.25% of its points are
  not judged. The generator refuses to write a case that fails. These are the plan's trial's numbers, measured on two
  independent samples of the 64 configurations; this page's first values (a step of 1e-4 in the caller's coordinates,
  a bound of 1e-4, 0.1%) were trial values, and the trial found the step truncation-limited and the 0.1% within one
  point of a measured case (the plan, *The trial*).
- **The checks that would break** are each changed to name what they mean:
  - the hog-only count counts noise and warp cases (48) and gradient cases separately;
  - `load` gains `outputs=` to read only some output kinds, and the wgpu run, `Tolerance.load` and `measure_gpu` read
    only noise and warp until stage 5;
  - `renderings` keeps its two-tuple (thirteen callers); a separate `gradient_rendering(name)` serves gradient cases,
    as `grid_rendering` serves grids (`conformance.py:709-723`).

### The documents

- The README: the call, the kink rule, the refusals, and that a gradient has no original library behind it.
- `vectors/README.md`: format 2 and the gradient output.
- The glossary's *Case* row: noise, warp or gradient.
- The stale ladder sentence in `__init__.py`'s docstring (F2).

## Acceptance

1. Every gradient case passes on the numpy and numba rungs, bit for bit, through the conformance harness, with
   `ok and complete`; and each was proven against the float64 reference when generated.
2. **The value is the value:** for every gradient case's parameters, `sample_points_with_gradient`'s values equal
   `sample_points`' on both rungs, `np.array_equal`.
3. **The instrument is proven:** a gradient kernel with one term dropped (the plan names which) fails the generation
   proof, and the mutant is restored from a copy.
4. Each refusal is raised before any work and names its feature and stage; the wgpu rung refuses both calls.
5. Every existing case still passes on every rung, and the wgpu run still passes over the noise and warp cases.
6. `make check` passes, run unpiped, and CI is green on every leg.

## Not in this

- Warps, perturb, cellular and the GPU (stages 3 to 5); PingPong and RigidMulti; second derivatives.
- The slope-damped fractal: stage 2, its own short design.
- LargeWorlds carrying the gradient through its signals: [its row](https://github.com/HogJonny-AMZN/LargeWorlds/blob/main/Docs/plan/BOARD.md), its board.
- A grid gradient call (`sample_grid_with_gradient`): LargeWorlds samples points, and a grid can be sampled as points.

## Decisions

Four, each with a recommendation. They are the owner's.

| # | Question | Recommended | The alternative |
| --- | --- | --- | --- |
| S1 | How the vectors take a third output kind | **Format 2, one manifest**: every reader is told at once that it is older, and one harness reads everything | Gradient cases in their own folder and manifest at format 1: no reader is disturbed, but the vectors become two sets of files, and stage 5 joins them anyway |
| S2 | How the generation proof treats a kink | **Count the points a kink reaches and fail the case past 0.1%**, the numbers measured in the plan's trial | Exclude no point and widen the bound until every point passes: simpler, but the bound then says nothing away from kinks |
| S3 | Where the float64 reference lives | **In `vectorized.py`, below the float32 drivers**: it calls the numpy rung's own functions, and the ±64k row reuses it | In the tools app: keeps the package lean, but reaches into `vectorized`'s private functions across a layer |
| S4 | Kernel names | **`<name>_with_gradient`**, matching the public call | `<name>_grad`: shorter, but `_grad` already names the warp's lattice (`_warp_simplex_grad2`) |

## Open risks

- **Bit-identical values.** The twins must reproduce the value kernels' order of operations exactly; numba with
  `fastmath` off keeps it, but a twin that reorders one sum breaks acceptance 2. The test finds it at once.
- **Compile time.** Twelve more numba kernels and two drivers lengthen `warm_up` and the cache; the plan measures it
  before and after.
- **The proof's numbers** (S2) may need a different step or bound for ValueCubic or classic Simplex; the trial says.

## Cost

4 to 6 d, as the design estimated: the twelve twins and the fractal on two rungs (2 to 3 d), the vectors, the format
and the proof (1 to 1.5 d), the call, the refusals and the documents (1 d).

## Terms introduced

None new. *Gradient* (of a case) and *slope-damped fractal* came with the design; the build widens the glossary's
*Case* row to name the third output, in the change that adds it.
