# The Rust port, increment 3: the gradients and the slope-damped fractal

**Status:** Accepted 2026-12-13 by the owner's merge of [PR #107](https://github.com/HogJonny-AMZN/HogNoise/pull/107)
(`ad7a265`), Q9 to Q13 as recommended; built in [PR #108](https://github.com/HogJonny-AMZN/HogNoise/pull/108). Written from [the Rust spec](../specs/2026-12-12-rust-port.md) (Accepted 2026-12-12,
[PR #97](https://github.com/HogJonny-AMZN/HogNoise/pull/97)), its sections *What increment 1's build found* and *What
increment 2's build found*, and [increment 2's plan](2026-12-13-rust-port-increment-2.md) as built in
[PR #102](https://github.com/HogJonny-AMZN/HogNoise/pull/102). Its trial was probes (*The trial*). The build ticks each
step as it lands.
**Board:** [`2026-12-11-rust-port`](../../plan/board/2026-12-11-rust-port.md)

**Goal:** `sample_points_with_gradient` and `sample_points_with_gradient_2d` for the six smooth noises under the
fractals none, FBm, Billow and Ridged, and the slope-damped fractal. The spec's 88 increment-3 hog cases pass bit for
bit (64 gradient outputs, 24 slope-damped noise cases), and `tests/pending.rs`'s list is empty.

**Who builds it:** the builder session, in its own worktree, on `feat/rust-port-3` from `main` after this plan's merge.

## Before you start

- Read [the spec](../specs/2026-12-12-rust-port.md) whole, both *What … found* sections above all, and increment 2's
  plan for how its tasks were proven. The crate as it stands is the pattern: `/// scalar.py: <name>` on every port,
  `wrap32` and `i64` hashes, `py_min`, `wrapping_*` where a saturated `as i64` can reach an integer step, and
  [rust.md](../../standards/rust.md)'s lints, `#[expect(..., reason)]` and never `#[allow]`.
- Read the ledger's P-35 to P-38 in [failure-modes-project.md](../../standards/failure-modes-project.md): no push
  without the full gate, the GPU holds file read before every full gate, absolute paths for any .NET write, and a
  must-fail test that tells failed, skipped and ran apart.
- Test first in every task: see each new case fail on a stub that returns a wrong value (not on a compile error), then
  pass.

## What the cases need

From `vectors/manifest.json` (*The trial*). All 88 are hog cases with no original behind them, so nothing new is
judged by rule. Every one is seed 12345, frequency 0.01, 4 octaves, lacunarity 2, gain 0.5, on `scatter_2d` (40) or
`scatter_3d` (48):

| Cases | Output | What they cover |
| --- | --- | --- |
| 64 `hog/hog/<feature>/<point set>/gradient` | `gradient`, `dims` values per point, row-major, the gradient only | Each of OpenSimplex2, OpenSimplex2S, Perlin, Value, ValueCubic and classic Simplex, under none, FBm, Billow and Ridged, in 2D and 3D (48). Weighted strength 0.5 on OpenSimplex2 and Perlin under FBm, Billow and Ridged (12). The two 3D rotations on Perlin and OpenSimplex2S FBm (4) |
| 24 `hog/slope_damped/<feature>/<point set>` | `noise` | The six noises at `slope_damping` 1 (12); OpenSimplex2 at 0.5 and 2 (4); weighted strength 0.5 on OpenSimplex2 and Perlin (4); in 3D, the two rotations on Perlin and OpenSimplex2S (4) |

A gradient file holds no values. The values the call writes to `out` are held instead by Task 4's test: they equal
`sample_points`' bit for bit, as Python's docstring promises.

## The traps in `scalar.py`

Each is a place a natural Rust line gives other bits. Line numbers at `329449b`.

- **The gradient twins (2406-3155).** Each `<noise>_gradient` gives the derivative only; the value the call writes is
  always the value kernel's own (`noise_single2/3`, through the fractal), never a twin's internal one (`_perlin3_edge`
  computes a value it uses only for the derivative).
  - `_grad_vec2` masks `h &= 127 << 1` after `h ^= h >> 15`, and `_grad_vec3` masks `63 << 2`: not the value noises'
    `_grad_coord` selection. The tables are widened to `f64`.
  - `_kernel_term2/3` return zeros when the mask is false, and `a3 = (a * a) * a`, then `a3 * (a * gvx - 8.0 * g * dx)`.
    `8.0 * g * dx` is `(8.0 * g) * dx`. The mask is `a > 0.0` in the OpenSimplex ports and `t >= 0.0` in classic
    Simplex's `_classic_term`.
  - `_d_cubic_lerp`'s `t * t * 3.0 * p` is `((t * t) * 3.0) * p`. `_d_interp_quintic` is
    `t * t * (t * (t * 30.0 - 60.0) + 30.0)`. Keep each as written, left to right.
  - `_sign` gives 0.0 at exactly 0.0 (and for NaN, since neither comparison holds).
  - `opensimplex2_3_gradient` uses `_fast_round`, and `int(-1.0 - x0) | 1` truncates. `opensimplex2s_3_gradient` has
    `int(-0.5 - xi)`. `simplex_classic3_gradient` floors with `np.floor` (`f64::floor`), then
    `int(xf) * _FNS_PRIME_X`, a saturated value times a prime: `wrapping_mul`.
  - The scale constants are the twins' own literals (`simplex2_gradient`'s `99.83685446303647` is a separate literal
    from `simplex2`'s), so each sits in `gradient.rs` beside its twin.
- **The gradient's transforms (3192-3213).** 2D: only the two OpenSimplex2 types, `t = (gx + gy) * _F2`, and `gx + t`,
  `gy + t`. 3D: by `transform_3d()`'s value, `IMPROVE_XY`, `IMPROVE_XZ` and `DEFAULT_OS2` with the constants as
  written (`-0.211324865405187`, `0.577350269189626`, `_R3`); `r - gx` in `DEFAULT_OS2`, not `gx - r`.
- **The fractal with its gradient (3216-3356).**
  - `seed += 1` per octave, unwrapped, as `fractal2/3` do.
  - 2D FBm's weight derivative branches: `if n + 1.0 < 2.0` gives `dnx * 0.5`, else 0.0; its step is
    `lerp(1.0, min(n + 1.0, 2.0) * 0.5, weighted)` with `py_min`. 3D FBm has neither the branch nor the clamp:
    `(dnx * 0.5) * weighted`.
  - Ridged and Billow take `_sign(n)` before `abs`; Billow's `dnx * sign * 2.0` is `(dnx * sign) * 2.0`, and its
    `amp * (dnx * 0.5 * weighted)` is `amp * ((dnx * 0.5) * weighted)`. Ridged's `dax * step - amp * (dnx * weighted)`
    subtracts.
  - The tail of each octave: `x *= lacunarity` (each axis), `scale *= lacunarity`, `amp *= gain`, then each
    `da* = da* * gain`.
  - Fractal `NONE` returns `noise_single`'s value and the twin's gradient.
- **The drivers (3359-3497).** `x = (xs[i] * frequency) as f64` with the `f32` frequency, as `sample_points`; the
  noise's transform; the fractal; the gradient's transform; then each component times `freq64`, the `f32` frequency
  widened, stored `as f32`. No warp and no perturb: the call refuses both first.
- **The slope-damped fractal (`fractal2` 1738-1800, `fractal3` 1803-1868).**
  - 2D takes each octave's gradient **back through `_transform2_gradient`** (the caller's axes); 3D takes it in the
    noise's own axes, untransformed. Copy each dimension's choice; do not make them agree.
  - The octave's gradient is taken at the same seed as `n`, before `seed += 1`.
  - `total += amp * n / (1.0 + slope_damping * (dx * dx + dy * dy))`: `(amp * n) / (...)`, not FBm's `n * amp`. 3D's
    sum is `((dx * dx + dy * dy) + dz * dz)`.
  - Its weight is FBm's: 2D with the `py_min` clamp, 3D without.
  - `slope_damping` is the record's (default 1.0), and `NoiseParams::new` already refuses what Python refuses.
- **The refusal (`vectorized.gradient_refusal` 1689-1716, `samplers.refuse_gradient` 54-64).** In this order: white
  noise, a warp, a perturb, cellular, the slope-damped fractal, a fractal not in none/FBm/Billow/Ridged, a noise not in
  the six. The fractal tested is `noise_fractal_type()`. The message is
  `"{call}: no gradient for this configuration: {reason}"`, each reason copied from `gradient_refusal` with
  `DERIVATIVES_DESIGN` (already in `params.rs`) for its design path. The refusal comes before the length check, as
  Python's does.

## Files

- New: `src/gradient.rs`, the noise gradients, `_kernel_term2/3`, the derivative helpers and the gradient's
  transforms (the spec's *The crate* names it).
- Changed: `src/fractal.rs` (`fractal2_with_gradient`, `fractal3_with_gradient`, and the slope-damped branch of
  `fractal2/3`, with `slope_damping` in `Octaves`); `src/sampler.rs` (the two calls, `GradientError`, and the
  not-ported refusal path removed, Q11); `src/lib.rs` (re-export `GradientError`); `tests/common/mod.rs` (`gradient`
  in `OUTPUTS_PORTED`, the gradient dispatch); `tests/pending.rs` (emptied); `tests/sampler.rs`; the crate's
  `README.md`; the spec's *What increment 3's build found*.

## Decisions

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| Q9 | The layout | `src/gradient.rs` for the noise gradients and the gradient's transforms; the `_with_gradient` fractals and the slope-damped branch in `fractal.rs` | The spec names `gradient.rs`; a fractal's value and its gradient must stay operation for operation alike, so they sit beside each other | Everything in `gradient.rs`, splitting each fractal from its value twin |
| Q10 | The gradient call's errors | `pub enum GradientError { NoGradient(String), Length(LengthError) }`, implementing `Display` and `Error`; the calls return `Result<(), GradientError>`; refusal first | Python raises `NotImplementedError` then `ValueError`, in that order, and a caller can tell a configuration with no gradient from a slip in its slices | `ParamsError` for the refusal, which is about the record but arrives at a call, not at `Sampler::new` |
| Q11 | The not-ported path, once the list is empty | Remove `FRACTALS_PORTED`, `fractal_capability`, `unported` and `Sampler::new`'s not-ported branch; keep `tests/pending.rs` with `PENDING: &[&str] = &[]` and the harness's refusal rule, so a hog case refused as `Unsupported` fails | Code with no caller left is what `rust.md` asks a builder to delete; the empty list and its rule still guard a future feature | Keep the mechanism for a feature not yet in `scalar.py` |
| Q12 | The mutation | One: `simplex2_gradient`'s `99.83685446303647` by one bit, in `gradient.rs`. It must fail exactly the 11 OpenSimplex2 2D cases of this increment (7 gradient, 4 slope-damped) and no other case | Increment 2 proved `HASH_MUL` reaches everything; this one proves the new code is what the new cases test, and that the value path does not share the literal | `HASH_MUL` again, which fails every case and says nothing about the gradients |
| Q13 | The order | The call and the harness first; the 2D twins; the 3D twins; the fractals with their gradient; then the slope-damped fractal, which needs the twins | Each task's cases fail for one reason, and the slope-damped fractal's 24 cases use the gradients Tasks 2 and 3 prove | Slope-damped first, its gradients unproven by any gradient case |

## Tasks

### Task 1: the call, its refusals, and the harness

- [x] Test first, in `tests/sampler.rs`: `sample_points_with_gradient` and `_2d` exist, refuse in
  `gradient_refusal`'s order with its messages (one test per reason: white noise, a warp, a perturb, cellular,
  PingPong, RigidMulti, slope-damped), refuse before checking lengths, and refuse unequal slices with
  `GradientError::Length` before writing (`out_gradient` must be `dims` times the points). Each fails on a stub that
  accepts everything. *Built in `c0ae30d`: the three tests failed on calls that accepted everything, then passed. The
  slope-damped case joined in Task 5, since `Sampler::new` refused that fractal until then.*
- [x] `tests/common/mod.rs`: a gradient case goes through `sample_points_with_gradient(_2d)` and compares its
  `out_gradient` by bits, a miss naming the point and the component as the warp's do. A synthetic 2D and 3D case with
  one component off by a bit fails, naming both. `"gradient"` stays out of `OUTPUTS_PORTED` until Task 3, and
  `output:gradient` stays in `PENDING`, so the committed tree is green; Tasks 2 and 3 run their cases with it added
  locally, and record the counts in the tick. *Built: `common::sample` holds the dispatch; the harness test failed on a
  dispatch that fell to the noise path. With `gradient` added locally, all 64 gradient cases failed on a stub of zeros
  (419 pass, 64 fail).*

### Task 2: the 2D gradients

- [x] `src/gradient.rs`: `_grad_vec2`, `_kernel_term2`, `_d_interp_hermite`, `_d_interp_quintic`, `_d_cubic_lerp`,
  `_sign`, `simplex2_gradient`, `simplex2s_gradient`, `perlin2_gradient`, `value2_gradient`, `value_cubic2_gradient`
  (with `_cubic_row_with_d2`), `simplex_classic2_gradient` (through the 3D one, so with Task 3's classic port; or a
  stub until then, said in the tick), `noise_gradient2` and `_transform2_gradient`; and `fractal2_with_gradient`'s
  `NONE` branch. The six 2D fractal-none gradient cases fail on a stub of zeros, then pass in debug and release.
  *Built in `af6d667`, classic Simplex's 3D twin with it (and the transforms in Task 1's commit); `_sign` waited for
  Task 4, its first caller. The six passed at the first run: 425 pass, 58 fail, in debug and release.*

### Task 3: the 3D gradients

- [x] `_grad_vec3`, `_fns_grad_sign3`, `_kernel_term3`, `opensimplex2_3_gradient`, `opensimplex2s_3_gradient` (with
  `_os2s_add`), `perlin3_gradient` (with `_perlin3_edge`, `_trilinear_gradient`), `value3_gradient` (with
  `_value3_edge`), `value_cubic3_gradient` (with its row and plane helpers), `simplex_classic3_gradient` (with
  `_classic_term`), `noise_gradient3`, `_transform3_gradient`; `fractal3_with_gradient`'s `NONE` branch. The six 3D
  fractal-none gradient cases fail on a stub, then pass. Then `"gradient"` into `OUTPUTS_PORTED` and `output:gradient`
  out of `PENDING`: every fractal-none case passes, and the cases under a fractal fail until Task 4 (the only commit in
  this plan that is not green on its own; say so in its message). *Built in `6db602e`, folded with Task 4 so every
  commit is green. The six failed on the zeros stub and passed at the first run; that tree gave 431 pass, 52 fail.*

### Task 4: the fractals with their gradient

- [x] `fractal2_with_gradient` and `fractal3_with_gradient`, FBm, Ridged and Billow, as *The traps* say. The 52
  gradient cases under a fractal fail on the Task 3 tree, then pass in debug and release: all 64 gradient cases pass.
  *Built in `6db602e`: one loop over `N` axes, FBm's clamp its one difference. 483 pass, 0 fail, 24 unsupported, in
  debug and release, at the first run.*
- [x] `tests/sampler.rs`: for every gradient case's configuration, the values `sample_points_with_gradient(_2d)`
  writes to `out` equal `sample_points(_2d)`'s bit for bit at the case's points. It fails on a stub that writes the
  value of the octave sum without the weighting. *Built: all 64; it failed with the amplitude never weighted, at the
  first weighted case.*
- [x] The extreme-coordinate test samples every gradient noise under each of the four fractals at ±inf, NaN, ±1e30 and
  3e38, in both profiles, without a panic. It fails first on an unguarded product (classic Simplex's floor times its
  prime is the likely one). *Built: it failed first on `opensimplex2s_3_gradient`'s `jp + py2`, an add the twin
  reaches because it builds every corner's lattice before the mask. The three sums with a negative mask are
  `wrapping_add`. Then classic Simplex's product, unwrapped, failed it as predicted.*

### Task 5: the slope-damped fractal

- [x] `slope_damping` into `Octaves`; the slope-damped branch in `fractal2` and `fractal3` as *The traps* say; remove
  `fractal:SLOPE_DAMPED` from `PENDING`, which is now empty, and the not-ported path (Q11). The 24 cases fail on a
  stub that runs FBm, then pass in debug and release. The extreme-coordinate test covers the fractal. *Built in
  `3b2e98c`: on the FBm stub the 24 failed and the stale-entry rule named `fractal:SLOPE_DAMPED`. The harness fails any
  case `Sampler::new` refuses; a test of that failed first on a refusal that named nothing.*
- [x] A unit test holds the dimensions' difference: on one OpenSimplex2 point, 2D's octave gradient is the transformed
  one and 3D's is not. It fails when 3D also transforms. *Built, with one change: the 3D transforms are rotations, so
  one point gave the same bits either way. The test holds 3D over 64 points, at least one of which tells each
  rotation apart by rounding. It failed with 3D transforming; the vectors did not (507 pass).*
- [x] `vectors: 782 cases: 507 pass, 0 fail, 275 advisory, 0 unsupported`, in debug and release.

### Task 6: the mutation, and the documents

- [x] The mutation (Q12), reverted by editing: `cargo test --release --test vectors`, its summary line and first `FAIL`
  line pasted into the pull request. It fails exactly the 11 cases Q12 names. *Built in `acff1c4`, with one change:
  the literal's lowest bit failed nothing (507 pass), since 1e-16 relative never reaches an `f32` output. Its mantissa
  bit 32 (2^-20 relative) failed exactly the 11: `496 pass, 11 fail`. Reverted from a copy; 507 again.*
- [x] The crate's `README.md`: the gradient calls with an example (its doctest passes), that the crate now covers the
  whole hog set, and what the gradient call refuses. The spec's new section *What increment 3's build found*.
  `uv run python tools/check.py --only docs` passes. *Built; the root README's line on the crate, stale since
  increment 2, now says all 456 hog cases.*

### Task 7: close-out

- [x] Read the GPU holds file; `make check`, unpiped: every stage passes, with `test_rust_crate.py` passed and not
  skipped; note the tests stage's time against increment 2's. CI is green on every leg, and both required legs' logs
  show the Rust tests ran. *Ran at `acff1c4` with no hold open: `All 9 stages passed at acff1c4 (clean)`, `5967
  passed, 504 skipped`, no skip naming the Rust test, which also passed alone (38 tests). The tests stage took
  248.8 s, pytest itself 207.6 s, against increment 2's 154 s run alone; whether other sessions' builds ran alongside
  was not checked. CI: in the pull request.*
- [x] This plan's steps ticked with what each ran; *Built* filled in; the ticket's `State` (the Rust port's last
  increment built; its follow-ups, the PyO3 rung and the rest, stay their own tickets), the handoff's ports row and the
  journal.
- [x] The pull request with [review-and-pr](../../../.agents/skills/review-and-pr/SKILL.md): `significant`, so Copilot,
  else the deliberate review. Message the coordinator with its link, and anything the spec got wrong. Never merge.
  After the merge, clean up (the worktree, the local and remote branch, a prune). *Opened as [PR #108](https://github.com/HogJonny-AMZN/HogNoise/pull/108); the deliberate review goes in its Review section before it leaves draft.*

## The trial

Run on 2026-12-13 against `329449b`, as probes (increment 1's Q1):

- **The baseline**: `cargo test --release --locked --test vectors` on `main` gives
  `vectors: 782 cases: 419 pass, 0 fail, 275 advisory, 88 unsupported`.
- **The case split**, from `vectors/manifest.json` by output and fractal: 88 cases, all `hog`; 64 `gradient`, 24
  `noise` under `SLOPE_DAMPED`; 40 on `scatter_2d`, 48 on `scatter_3d`; no warp, perturb or cellular among them. Every
  one shares seed, frequency, octaves, lacunarity and gain; 12 gradient cases and 4 slope-damped ones are weighted 0.5;
  8 use a 3D rotation; 4 use a `slope_damping` other than 1.
- **The gradient files** hold `dims` values per point, the gradient only (`vectors/README.md`; a `scatter_2d` file is
  32,768 bytes, a `scatter_3d` one 49,152).
- **The arithmetic needs no new rule.** A read of `scalar.py` 2406-3497 finds only R6's: `i64` hashes with `wrap32`,
  `f64` with tables widened, `np.floor` where named, Python's `min`, and `int()` truncation. The traps above are where
  they bite.
- **Q12's count**: the literal `99.83685446303647` appears in `scalar.py` at 259 (`simplex2`) and 2527
  (`simplex2_gradient`); the crate has the first in `simplex.rs`. The OpenSimplex2 2D cases of this increment are 7
  gradient (none 1, FBm 2, Ridged 2, Billow 2) and 4 slope-damped.
- **Not run:** no Rust was written for this plan, for increment 2's reason: two increments matched at the first full
  run under R6, so a probe here would be the build's Task 2 done twice.

## Not covered

- Issue [#106](https://github.com/HogJonny-AMZN/HogNoise/issues/106), `sample_grid`'s overflow at extreme starts:
  boarded on its own, waiting on the PyO3 rung.
- The gradient through a warp, a perturb or cellular, and of PingPong and RigidMulti: Python refuses them, so the crate
  does.
- Speed: nothing measured but the tests stage's time.

## Terms introduced

None.
