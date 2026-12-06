# The slope-damped fractal: its formula and its parameter

Where this says board row, board rows, row id, row ids, row file, row files, landed row or landed rows, read ticket, tickets, ticket id, ticket ids, ticket file, ticket files, landed ticket or landed tickets: the board's unit was renamed in 0.13.0, and this record stands as written.

**Status:** Accepted 2026-11-30 by the owner's merge of [PR #73](https://github.com/HogJonny-AMZN/HogNoise/pull/73), SD1 to SD5 as recommended. Stage 2 of
[the derivatives design](2026-11-28-analytic-derivatives.md), Accepted 2026-11-28, which left this fractal's "formula
and parameters" to "its own short design". This is that design; its spec and plan follow it.
**Board:** [`2026-11-01-derivatives-4d-tileable`](../plan/board/2026-11-01-derivatives-4d-tileable.md)

LargeWorlds' terrain asked for a slope-damped fractal: an FBm whose later octaves are quieter where the terrain so far
is steep. Steep slopes come out smooth and flats keep their detail, which reads as eroded without simulating erosion.
No FastNoise library has one, so this is HogNoise's first fractal with no original to capture. Stage 1 landed the
per-octave gradient it needs ([PR #71](https://github.com/HogJonny-AMZN/HogNoise/pull/71), `fb08219`).

## The formula

Inigo Quilez's form, from ["More noise"](https://iquilezles.org/articles/morenoise/):

```glsl
d += n.yz;                      // this octave's own derivative, summed unweighted
a += b * n.x / (1.0 + dot(d, d));
```

In HogNoise's fractal loop, for octave `i` with value `n_i`, amplitude `amp_i` (FBm's, from `fractal_bounding`, `gain`
and weighted strength) and `g_i`, the octave's gradient in its own noise units:

```text
d     = d + g_i
total = total + amp_i * n_i / (1 + k * |d|^2)
```

- **`g_i` is in the caller's axes.** Each octave's gradient goes back through the transform (`_transform2`,
  `_transform3`, stage 1's transposes) before it is summed. Otherwise 2D OpenSimplex2's skew, which is not a rotation,
  would damp more along one diagonal than the other.
- **`g_i` is in the octave's own units**, as Quilez's `n.yz` is: not scaled by the octave's frequency or amplitude. So
  the damping does not depend on `frequency`, and the look a `k` gives is the same at every world scale.
- **Everything else is FBm's,** weighted strength and 2D FBm's clamp included. So at `k = 0` the loop is FBm. The
  build holds it to FBm's value bit for bit (*Verification*).
- **No rotation between octaves.** Quilez rotates `p` each octave (`m`); FastNoiseLite's fractals do not, and neither
  does this one.
- **The range shrinks.** Damping multiplies each octave by at most 1, so the value stays within FBm's bound. It no
  longer fills it: in the prototype below, the standard deviation fell from 0.326 (FBm) to 0.098 at `k = 1`. A caller
  that wants the full range rescales, as it would for Ridged.

### What the candidates look like

`Spikes/slope_damped/prototype.py` builds each candidate from stage 1's public call, one call per octave (fractal
none, the octave's frequency and seed), so it needed no new kernel. First it checks its own composition: the composed
FBm matches the sampler's FBm, worst difference 5.38e-8. It renders hillshaded 2048-unit heightfields at 512 pixels:
OpenSimplex2, frequency 0.002, 8 octaves, lacunarity 2, gain 0.5, seed 1337. The pictures are not committed; the
prototype makes them again in a few seconds ([its README](../../Spikes/slope_damped/README.md)). The numbers:

| Candidate | Range | Std |
| --- | --- | --- |
| FBm, 2D | -0.819 to 0.807 | 0.326 |
| A, `k = 0.5`, 2D | -0.710 to 0.638 | 0.128 |
| **A, `k = 1`, 2D (Quilez)** | -0.710 to 0.595 | 0.098 |
| A, `k = 2`, 2D | -0.707 to 0.543 | 0.074 |
| B, `k = 1`, 2D | -0.709 to 0.667 | 0.161 |
| B, `k = 4`, 2D | -0.710 to 0.594 | 0.098 |
| A, `k = 1`, 3D on y = 0, all three axes | -0.507 to 0.520 | 0.055 |
| A, `k = 1`, 3D on y = 0, x and z only | -0.568 to 0.523 | 0.082 |

B (SD1's alternative) at `k = 4` measures as A at `k = 1`. That is expected: with gain times lacunarity equal to 1,
B's weight `amp_i * lacunarity^i` is the fractal bounding (0.502 here) for every octave, so B is A with `k` scaled by
0.502 squared.

## The parameter

`k`, the damping strength, as a new `NoiseParams` field `slope_damping: float = 1.0`, Quilez's value. It is read only
by the new fractal type, as `ping_pong_strength` is read only by PingPong.

It is appended last, after `cellular_lookup_frequency`, so positional callers keep their order. It is also last in
`kernel_args()`, which is packed field for field into the GPU's `Params` uniform (`gpu.PARAM_KINDS`, `pack_params`).
That uniform is 27 scalars today, 108 bytes padded to 112; a 28th fills the padding, so its size stays 112. A host
packing the emitted shaders' uniform by hand from today's README sends 0 there, which no shader reads until stage 5.
The WGSL `Params` struct, the emitted shaders, their manifest and the shaders README gain the field in the build.

## The decisions

Five, each with a recommendation. They are the owner's.

| # | Question | Recommended | The alternatives |
| --- | --- | --- | --- |
| SD1 | The formula | **A, Quilez's:** each octave's own gradient summed unweighted, in the caller's axes. The known look, and independent of world scale | B, the gradient of the sum so far: a true slope, but its `k` moves with gain and lacunarity, and with the defaults it is A with `k` rescaled (the table). C, de Carpentier's "Swiss turbulence" (Ridged with the derivative warping the next octave): a stronger look, but it needs a warp's derivatives, which are stage 3 |
| SD2 | The strength | **A new field, `slope_damping`, default 1.0**, appended last; the GPU uniform's size does not change | No parameter, `k = 1` fixed: no new field, but no way to soften or sharpen it. `ping_pong_strength`'s slot reused: no layout change, but one field with two meanings |
| SD3 | 3D: which components damp | **All three:** a 3D field damps by its own slope. A height field gets Quilez's look from the 2D call | Only x and z: Quilez's look for LargeWorlds' height, which is 3D noise on y = 0 today. But it is not rotation-invariant, and it makes y special in a 3D field |
| SD4 | The gradient call on this fractal | **Refused**, naming the second-derivatives row: a damped octave's gradient needs the derivative of `d`, which is each octave's second derivatives | A float32 central difference: available now, but the derivatives design's D3 refused fallbacks, so a caller always knows which gradient it got |
| SD5 | Which rungs | **numba and numpy; the binding hands it to numpy with one log line**, as it does a domain warp; **the wgpu rung refuses it until stage 5**, which brings gradients to WGSL | WGSL now: stage 5's gradient kernels pulled forward for one fractal |

**What SD3 means for LargeWorlds.** Its height is 3D noise sampled on y = 0 (the derivatives design, *What the
consumer does today*). With SD3 as recommended, the 3D slope-damped fractal also damps by the noise's slope along y,
which a height field never shows: the prototype's "all three axes" is smoother (std 0.055) than "x and z only" (0.082).
For Quilez's look, LargeWorlds samples this fractal with the 2D call. That is a change on its side, recorded on its
board row *Signals carry a gradient*.

## Verification

No original library has this fractal, so every value is proven by its parts:

1. **`k = 0` is FBm, bit for bit,** on numba and numpy: every FBm configuration in the hog set gives FBm's value with
   the new fractal type at `k = 0`, compared with `np.array_equal`.
2. **An independent composition agrees.** The prototype's method, in float64: each octave from stage 1's proven
   gradient call, combined by the formula above. The plan's trial measures how close the rung must come, and the bound
   is checked on a second, independent sample before it is written down.
3. **The instrument is proven.** The kernel with one part dropped, such as `d` not updated, must fail check 2.
4. **Cases in the vectors.** Hog-only noise cases with the new fractal type, made by the numpy rung, with numba bit for
   bit. The vectors' format does not change: the output is noise.
5. **The wgpu run stays complete.** It requires `ok and complete` over the hog set, and a case its rung refuses is
   not complete. The spec says how the run leaves these cases out until stage 5, as stage 1 left out gradient cases.

## Cost

1.5 to 2.5 d, against the derivatives design's 1 to 2 d. The extra is the field: the WGSL struct, the emitted shaders
regenerated, and their manifest and README.

- the fractal type and the loop on two rungs, which reuse stage 1's gradient kernels: ½ to 1 d;
- the field through `kernel_args`, the uniform and the emitted shaders: ½ d;
- the vectors, the composition check and the documents: ½ to 1 d.

## What comes next

1. This design, Accepted with the owner's choices.
2. A spec in `Docs/superpowers/specs/`, then its plan, each for the owner to accept, as stage 1's were.
3. LargeWorlds' row *Signals carry a gradient* records SD3's consequence for its height.

## Terms introduced

- **Slope damping**: the strength `k` of the slope-damped fractal, the field `slope_damping`. A glossary row in this
  change. *Slope-damped fractal* has its row from the derivatives design.
