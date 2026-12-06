# Spec: derivatives, stage 2: the slope-damped fractal

Where this says board row, board rows, row id, row ids, row file, row files, landed row or landed rows, read ticket, tickets, ticket id, ticket ids, ticket file, ticket files, landed ticket or landed tickets: the board's unit was renamed in 0.13.0, and this record stands as written.

**Status:** Accepted 2026-11-30 by the owner's merge of [PR #75](https://github.com/HogJonny-AMZN/HogNoise/pull/75), T1 to T5 as recommended. Written from
[the slope-damped fractal's design](../../design/2026-11-30-slope-damped-fractal.md), Accepted 2026-11-30 with SD1 to
SD5 as recommended, stage 2 of [the derivatives design](../../design/2026-11-28-analytic-derivatives.md).
**Board:** [`2026-11-01-derivatives-4d-tileable`](../../plan/board/2026-11-01-derivatives-4d-tileable.md)

What gets built, exactly enough that a plan is a list of tasks and a reviewer can check the result against this page.
The design says why and what it looks like; this page says where it goes.

## Facts this rests on

Read at `75be6af`, main after [PR #74](https://github.com/HogJonny-AMZN/HogNoise/pull/74). Paths are under
`packages/python/hog-noise/src/hog_noise/` unless they say otherwise.

**Where the design was silent or loose, and what this spec does:**

| # | The design said | The code says | This spec |
| --- | --- | --- | --- |
| F1 | Nothing about an unknown fractal type | The value loops end in a bare `else:  # PING_PONG` (`scalar.py:1763` and `:1816`, the WGSL at `wgsl/noise.wgsl:1807` and `:1852`), so any type the loop does not name runs as PingPong. `FastNoiseLiteSampler` maps an unknown type to `FractalType_None` (`samplers.py:388`) | The new type gets its own branch before the `else` on the CPU, and the binding hands it to numpy (SD5). The WGSL is not given a branch; decision T4 says how a shader host is stopped from getting PingPong |
| F2 | `g_i` goes back through "stage 1's transposes" in every dimension | The three 3D transforms are rotations: `DEFAULT_OPEN_SIMPLEX2` is `(2/3)J - I` and the two `IMPROVE` ones are orthonormal. A sum of rotated vectors has the same length as the sum of the unrotated ones. Only 2D's skew, for OpenSimplex2 and 2S (`_transform2`, `scalar.py:1704-1709`), is not a rotation | The 3D loop sums gradients in the noise's own axes, with no transpose, and the result is the same up to rounding. The 2D loop applies the skew's transpose for OpenSimplex2 and 2S, which it can tell from `noise_type`. Acceptance 2 holds both against a composition made in the caller's axes |
| F3 | The field is "appended last" | `slope_damping` is last in the dataclass, after `cellular_lookup_frequency` (`params.py:356`), and last in `kernel_args()`, after `perturb_normalise_length` (`:473`). The samplers slice `kernel_args()` by index (`samplers.py:98-107`), so a 28th value is ignored until it is sliced | The samplers take index 27 and pass it to the drivers. Every value driver (`sample_one_*`, `sample_2d`, `sample_3d`, `sample_grid`, on both rungs) and `fractal2`, `fractal3` and numpy's `_fractal` gain a `slope_damping` parameter. The driver-signature test (`tests/test_kernels.py`) holds the two rungs alike |
| F4 | Nothing about cellular, white noise, warps or perturbs under this fractal | Cellular and white noise have no gradient (`gradient_refusal`, `vectorized.py:1631-1653`). A domain warp or a perturb moves the point the noise samples, and the derivative of that move comes in stage 3 | Decisions T2 and T3 |
| F5 | Nothing about the manifest | `NoiseParams.to_dict` writes every field (`params.py:480-492`), and `from_dict` gives a missing field its default (`:495`) | The regenerated hog manifest writes `slope_damping` on every case. The original sets' manifests are not regenerated: their cases read the default, which they never use |

**The rest of what the build rests on:**

- **The per-octave gradient** exists on both rungs from stage 1: `noise_single2_with_gradient` and
  `noise_single3_with_gradient` in `scalar.py`, and their numpy twins. Each twin's value equals the value kernel's
  bit for bit (stage 1's acceptance 2), so a damped octave's `n` is FBm's `n`.
- **The order of work in one sample** (`scalar.sample_one_3d`, `:1915`): the seed wrapped, a warp if any, the float32
  frequency multiply, a perturb if any, `_transform3`, then `fractal3`. The fractal loop sees the transformed point and
  multiplies it by `lacunarity` each octave, so `g_i` from the twin is in the octave's own units, as the design asks.
- **The hog set** is made by the numpy rung (`generate_hog`, `apps/hog-noise-tools/.../gen_noise_vectors.py`). The
  wgpu run requires `ok and complete` over the noise and warp cases (`tests/test_gpu.py:170-180`), and a hog case that
  no tolerance rule covers fails by design.
- **The GPU uniform:** `PARAM_KINDS` is 27 characters (`gpu.py:132`) and `pack_params` pads to 16 bytes (`:144-153`):
  108 bytes go to 112, and a 28th `f` fills the padding.

## What gets built

### The type and the field

- `FractalType.SLOPE_DAMPED = 8`, after RigidMulti. `FRACTAL_TYPE_NAMES` gains `"slope_damped"` and
  `"slopedamped"`, and `IMPLEMENTED_FRACTAL_TYPES` includes it.
- `NoiseParams.slope_damping: float = 1.0`, the last field, read only by this type. Its docstring line gives the
  formula's `k`, says that 0 is FBm, and links the design. `kernel_args()` appends it, and its docstring's order
  gains it.
- **Construction refuses what has no damping yet** (T2, T3): this fractal with cellular or white noise, or with a domain
  warp or a perturb. Each refusal names its feature and the stage that lifts it, or says "never" for white noise.

### The loop

In `fractal2` and `fractal3` (`scalar.py`) and `_fractal` (`vectorized.py`), a branch for `SLOPE_DAMPED` before the
`else`:

```text
d = 0
for each octave:
    n, g = noise_single*_with_gradient(...)        # the octave's value and its gradient, in its own units
    g = skew transpose of g                        # 2D OpenSimplex2 and 2S only (F2)
    d = d + g
    total += amp * n / (1 + k * |d|^2)
    amp   *= lerp(1, min(n + 1, 2) * 0.5, weighted)  # FBm's weighting, from the undamped n; the clamp in 2D only
    point *= lacunarity; amp *= gain
```

- **At `k = 0` it is FBm bit for bit.** `n / 1.0` is `n` in IEEE arithmetic, and the rest is FBm's own order of
  operations. Acceptance 1 holds it on every FBm configuration in the hog set.
- `d` is float64 on both rungs, as the sums are (`vectorized.py:1288`).
- **The gradient call refuses this fractal** (SD4): `gradient_refusal` names second derivatives and the derivatives
  design.

### The rungs

- **numba and numpy** have the type. `warm_up` compiles the new branch: the type is in `IMPLEMENTED_FRACTAL_TYPES`, so
  its matrix loop runs it once the loop skips the combinations construction refuses.
- **`FastNoiseLiteSampler`** adds the type to the cases it hands to the numpy rung (`samplers.py:408-420`). The log line
  becomes "pyfastnoiselite lacks this feature", since this one is not FastNoiseSIMD's.
- **`GpuSampler`** refuses at construction, naming stage 5. `PARAM_KINDS` gains an `f`, and the WGSL `Params` struct
  gains `slope_damping : f32`, so the uniform stays 112 bytes. The emitted shaders and their manifest are regenerated
  from the WGSL by the existing emitter. The shader README lists the 28th field and says the type is not available on
  the GPU until stage 5 (T4).

### The vectors

- **New hog noise cases**, made by the numpy rung, `hog_only`, under a library name of their own, `slope_damped`, on
  `scatter_2d` and `scatter_3d`:
  - each of the six smooth noises at `k = 1`, in 2D and 3D;
  - OpenSimplex2 at `k = 0.5` and `k = 2`;
  - weighted strength 0.5 on OpenSimplex2 and Perlin;
  - the 3D rotations IMPROVE_XY and IMPROVE_XZ on Perlin and OpenSimplex2S.

  The count is the generator's, read from the manifest by a command after generation. The vectors' format stays 2:
  the output is noise.
- **Proven when generated:** the generator compares each case with the independent composition (acceptance 2) and
  refuses to write a case past its bound, as it does a gradient case.
- **The wgpu run leaves them out until stage 5** (T5). The hog-only count test counts them separately, as stage 1's
  gradient cases are counted.

### The documents

- The README: the type, the field, the refusals, that the range shrinks (the design's table), and that no original
  library has this fractal.
- `vectors/README.md`: the new cases, and how the wgpu run leaves them out.
- `shaders/README.md`: the 28th field and T4.
- The glossary's *Slope damping* row: "built", in place of "accepted, not yet built".

## Acceptance

1. **`k = 0` is FBm:** for every FBm configuration in the hog set, this type at `k = 0` equals FBm, `np.array_equal`,
   on numba and numpy, in 2D and 3D. This is checked on the vectors' points and, as P-32 asks, on a second sample far
   from them: other seeds, frequencies, lacunarities and coordinates up to ±60,000.
2. **The value is the composition's:** each new case, on both rungs, is within a bound of a float64 composition made
   from the numpy rung's per-octave gradient twins, with every `g_i` taken back to the caller's axes. The bound is
   measured by the plan's trial on two independent samples (P-28). It holds F2 too: a 3D loop that summed in the wrong
   axes would fail this check.
3. **The instrument is proven:** a kernel with `d` not updated, and one with the skew's transpose dropped, each fail
   acceptance 2. Each mutant is restored from a copy.
4. **The rungs agree:** numba equals numpy bit for bit on every new case, and the binding's hand-off returns numpy's
   values.
5. **Each refusal is raised before any work** and names its feature and stage. That covers construction (cellular,
   white noise, warp, perturb), the gradient call, `GpuSampler` and T4.
6. **Nothing else moves:** every existing case passes on every rung, the existing `.f32` files are byte-identical after
   regeneration, the wgpu run passes over the cases it reads, and the uniform is 112 bytes.
7. `make check` passes, run unpiped, and CI is green on every leg.

## Not in this

- The gradient of this fractal: it needs second derivatives (SD4).
- The GPU (stage 5), warps and perturbs under it (stage 3), and cellular under it (stage 4).
- Swiss and Jordan turbulence ([their row](../../plan/board/2026-11-30-swiss-and-jordan-turbulence.md)) and gullies
  ([their row](../../plan/board/2026-11-30-gullies-down-the-slope.md)).
- LargeWorlds sampling it with the 2D call (SD3): LargeWorlds' board row *Signals carry a gradient*, in
  [LargeWorlds PR #168](https://github.com/HogJonny-AMZN/LargeWorlds/pull/168).

## Decisions

Five, each with a recommendation, accepted as recommended by the owner's merge of [PR #75](https://github.com/HogJonny-AMZN/HogNoise/pull/75).

| # | Question | Recommended | The alternative |
| --- | --- | --- | --- |
| T1 | The type's name and number | **`SLOPE_DAMPED = 8`**, names `slope_damped` and `slopedamped`: the glossary's term, next after RigidMulti | `ERODED` or `QUILEZ`: shorter, but one claims more than it does and the other names a person in an API |
| T2 | This fractal with cellular or white noise | **Refused at construction:** cellular as `NotImplementedError` naming stage 4, white noise as `ValueError` (never) | Damp with `d = 0`, which is FBm: no error, but a caller asking for damping silently gets none |
| T3 | This fractal with a domain warp or a perturb | **Refused at construction until stage 3**, which brings the warp's derivative, so `g_i` can be in the caller's axes as SD1 says | Damp by the slope in the warped point's axes now: available today, but stage 3 would then change these values, and the vectors would have to move |
| T4 | A shader host that sends type 8 before stage 5 | **`pack_params` refuses it, and the shader README says so:** the documented way to fill the uniform stops it, and the WGSL is unchanged apart from the field | A WGSL branch that writes NaN: loud on the GPU too, but a shader change for a type it cannot compute, and the emitted languages must all carry it |
| T5 | How the wgpu run leaves the new cases out | **One function, `conformance.gpu_deferred(case)`**, true for this type, used by the wgpu run, `Tolerance.load` and `measure_gpu`. A test checks that the cases it skips are exactly the slope-damped ones, by count | Their own folder and manifest: no filter, but a second hog set for stage 5 to merge back |

## Open risks

- **The 2D transpose's cost.** The skew's transpose runs every octave for OpenSimplex2 and 2S. The plan measures the
  type against FBm on both rungs and records it; there is no bound to hold.
- **numba's compile time.** The branch calls the gradient twins inside the value drivers, so `warm_up` and the cache
  grow. The plan measures before and after, as stage 1's did.
- **Acceptance 2's bound** may differ between 2D and 3D, because F2's 3D shortcut rounds differently from the
  composition. The trial says how much.

## Cost

1.5 to 2.5 d, as the design estimated: the type, the loop and the refusals on two rungs (½ to 1 d), the field through
the drivers, the uniform and the emitted shaders (½ d), and the vectors, the composition proof and the documents (½ to
1 d).

## Terms introduced

None new. *Slope-damped fractal* and *Slope damping* have their glossary rows. The build changes the second to say it
is built.
