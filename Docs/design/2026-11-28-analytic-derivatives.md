# Analytic derivatives: a gradient call, then a slope-damped fractal

**Status:** Accepted 2026-11-28 by the owner's merge of [PR #68](https://github.com/HogJonny-AMZN/HogNoise/pull/68) (`752a1e6`, 23:09 UTC), with the four decisions below as the owner chose them in the session ([the journal](../journal/2026-11/2026-11-28-HogJonny-AMZN-0006.md)).
**Board:** [`2026-11-01-derivatives-4d-tileable`](../plan/board/2026-11-01-derivatives-4d-tileable.md)

The owner, 2026-11-28: *"Derivatives"*, chosen over the other rows on *Next* after asking what HogNoise could add for
3D terrain. The consumer is LargeWorlds' terrain: slope and curvature from its height signal, where it now takes
finite differences of stored heights; normals for a Tile's border taken from the signal, so that two Tiles shade
their shared border alike; and a slope-damped fractal, which gives an eroded look without simulating erosion.

[The roadmap](2026-11-01-north-star-roadmap.md) put derivatives "beyond the edge", to get their own design when a
consumer needs one. This is that design. No original library has derivatives (FastNoiseLite and FastNoiseSIMD
return values only), so nothing here can be captured from an original: every gradient is proven by its own value.

## What the consumer does today

LargeWorlds samples its height as **3D** noise on the plane y = 0:
`perlin_height.sample_points(all_positions_x, zeros, all_positions_z)` in
[`large_worlds/core.py`](https://github.com/HogJonny-AMZN/LargeWorlds/blob/main/packages/large_worlds/core.py). So
terrain needs the 3D gradient, and its x and z components; a 2D gradient alone would not serve it.

That height then passes through LargeWorlds' own signals (Remap, Clamp, Multiply, layers). A gradient from HogNoise
reaches the mesh only if those signals carry it through by the chain rule, or LargeWorlds takes differences of its own
finished signal. That is LargeWorlds' work, a row on its board, not this design's.

## The decisions

The owner chose each of these on 2026-11-28; each was the agent's recommendation.

| # | Decision | Chosen | The alternatives |
| --- | --- | --- | --- |
| D1 | What comes first | **The gradient call, then the slope-damped fractal on it** | The fractal first, needing no API change; first and second derivatives together, about twice the work |
| D2 | The call's shape | **New methods with out arrays**, as today's calls take | A `gradient=` keyword on `sample_points`; a separate sampler returning (N, 4) |
| D3 | A configuration or rung without gradients yet | **Refused before any work, naming the feature or rung and the stage that adds it** | A float32 central-difference fallback; the fallback only when asked |
| D4 | Verification | **Gradient cases in the hog vectors, each proven against float64 central differences** | Property tests only, the vectors format unchanged until the GPU stage |

## How a gradient is computed

**A gradient kernel beside each value kernel.** Each smooth noise gets a twin (`simplex2_grad` beside `simplex2` in
`scalar.py`, the same in `vectorized.py`) that shares the hash helpers, computes the value in the value kernel's order
of operations, and carries the derivative of each term with it. This is the classic hand-derived form and the fastest.
The value kernels do not change, so every value HogNoise returns today, and its speed, stays as it is.

Two other ways were set aside:

- **Dual numbers** (forward-mode automatic differentiation): one body for value and gradient, but numba has no cheap
  operator overloading, it would be slow, and it does not carry to WGSL.
- **One kernel returning both**, the value call dropping the gradient: less code, but every value call would change,
  slow down, and put its exact output at risk.

**Through the fractal.** `fractal2` and `fractal3` sum one sample per octave. The gradient follows the same loop: each
octave's gradient is scaled by its amplitude and by the coordinate's lacunarity so far. Weighted strength makes the
next octave's amplitude depend on this octave's value, so its derivative enters the sum too.

**Through frequency and rotation.** The gradient is with respect to the caller's coordinates: frequency scales it, and
the simplex skew and the 3D rotations (`_transform2`, `_transform3`) are linear, so the gradient goes back through
each one's transpose.

**At a kink.** Ridged's and Billow's `abs` and weighted strength's `min` clamp have points where the derivative
jumps. There, the gradient is the derivative of the branch the value code takes: `abs` at exactly 0 gives 0. The
README states this once.

## The call

```python
values = np.empty(n, np.float32)
gradient = np.empty((n, 3), np.float32)
sampler.sample_points_with_gradient(xs, ys, zs, values, gradient)  # gradient[:, 0] is d/dx
sampler.sample_points_with_gradient_2d(xs, ys, values, gradient_2d)  # gradient_2d is (n, 2)
```

- **The value is the value.** `values` equals what `sample_points` returns for the same points, bit for bit, on the
  same rung; the tests hold both to it.
- **Nothing existing changes.** The value calls, their signatures and their output are untouched.

**Refusals (D3).**

- A configuration stage 1 cannot differentiate (a domain warp, a gradient perturb, cellular, PingPong, RigidMulti) is
  refused before any work, naming the feature and the stage that adds it.
- The wgpu rung refuses the same way until stage 5.
- **The pyfastnoiselite rung is the exception:** it hands the gradient to the numpy rung with one log line, as it
  already does for a domain warp (`FastNoiseLiteSampler` in `samplers.py`). Otherwise a machine without numba, whose
  ladder resolves to that rung, would be refused by the default sampler.

## Verification (D4)

1. **Gradient cases in the vectors.** They join the hog set as a new kind of output beside noise and warp, generated
   by the numpy rung. Other ports can conform to them as they do to values.
2. **Each case proven when it is generated.** Its gradient is compared with central differences of the value computed
   in float64. That float64 reference is the one [the ±64k row](../plan/board/2026-11-28-held-to-65536-units-from-the-origin.md)
   needs for its CPU comparison: it is built once, here, and that row reuses it.
3. **The rungs agree.** numba must match numpy on gradients as it does on values.
4. **The instrument is proven.** A gradient kernel with one term deliberately dropped must fail the check, or the
   check proves nothing.
5. **A port that predates gradients** skips the new kind of output rather than failing on it. The spec reads how the
   current vectors format treats an output it does not know, and changes the format only if it must.

## The stages

Each stage lands on its own and is useful on its own.

| Stage | What | Estimate |
| --- | --- | --- |
| **1** | The gradient call on the numba and numpy rungs: OpenSimplex2, OpenSimplex2S, Perlin, Value, ValueCubic and classic Simplex; fractal None, FBm, Billow and Ridged with weighted strength; 2D and 3D with the 3D rotations | 4 to 6 d |
| **2** | The slope-damped fractal: a new `FractalType`, HogNoise's first with no FastNoise original, built on stage 1's per-octave gradient. It returns a value, so no API change; its formula and parameters are settled in its own short design | 1 to 2 d |
| 3 | Domain warp and gradient perturb, by the chain rule through the warp, which needs the warp's own derivatives, so a warped gradient is expected to cost well over a warped value (not measured) | sized after stage 1 |
| 4 | Cellular: the distance returns have gradients; cell value and NoiseLookup are flat between jumps, so zero almost everywhere | sized after stage 1 |
| 5 | The GPU: WGSL, the three emitted shaders, their manifest, and a tolerance rule per gradient | sized after stage 1 |

Second derivatives (curvature) are not a stage here: they get their own row when the first derivatives have landed.

## What comes next

1. This design, Accepted, with [the row](../plan/board/2026-11-01-derivatives-4d-tileable.md) moved to *Now*.
2. A spec for stage 1 in `Docs/superpowers/specs/`, then its plan, each for the owner to accept.
3. LargeWorlds' session gets a row for carrying gradients through its signals, once this design is accepted.

## Terms introduced

- **Gradient** (of a case): a case's output when it is the derivative of a noise with respect to the caller's
  coordinates, beside noise and warp. A glossary row in this change.
- **Slope-damped fractal**: a fractal whose octaves are damped by the slope so far, stage 2. A glossary row in this
  change.
- "Stage" is used as [the GPU fast track](2026-11-01-gpu-fast-track.md) uses it, a part of one design that lands on
  its own; it is not a *check stage*.
