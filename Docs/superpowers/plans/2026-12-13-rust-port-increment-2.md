# The Rust port, increment 2: the rest of the originals

**Status:** Accepted 2026-12-13 by the owner's merge of [PR #100](https://github.com/HogJonny-AMZN/HogNoise/pull/100)
(`c530ac3`), Q5 to Q8 as recommended. Written from [the Rust spec](../specs/2026-12-12-rust-port.md) (Accepted 2026-12-12,
[PR #97](https://github.com/HogJonny-AMZN/HogNoise/pull/97)), its section *What increment 1's build found*, and
[increment 1's plan](2026-12-12-rust-port-increment-1.md) as built in
[PR #98](https://github.com/HogJonny-AMZN/HogNoise/pull/98). Its trial was probes (*The trial*). The build ticks each
step as it lands.
**Board:** [`2026-12-11-rust-port`](../../plan/board/2026-12-11-rust-port.md)

**Goal:** cellular (every distance and return, NoiseLookup and Cave), white noise, classic Simplex, Billow, RigidMulti,
the domain warp (all three types, all three warp fractals, with `warp_points(_2d)`) and the five perturbs, in 2D and
3D. The spec's 283 increment-2 hog cases pass bit for bit, and the 51 original cases of them that are judged (43
`points`, 8 `shape`) pass their rules. `tests/pending.rs` is left holding increment 3's two entries.

**Who builds it:** the builder session, in its own worktree, on `feat/rust-port-2` from `main` after this plan's merge.

## Before you start

- Read [the spec](../specs/2026-12-12-rust-port.md) whole, its *What increment 1's build found* above all, and
  [increment 1's plan](2026-12-12-rust-port-increment-1.md) for how its tasks were proven. The crate as it stands
  (`packages/rust/hog-noise/`) is the pattern: `/// scalar.py: <name>` on every port, `wrap32` and `i64` hashes,
  `py_min`, and `wrapping_*` where a saturated `as i64` can reach an integer step.
- Read the ledger's P-35 to P-37 in [failure-modes-project.md](../../standards/failure-modes-project.md): no push
  without the full gate during a GPU hold, absolute paths for any .NET write, and a must-fail test that tells failed,
  skipped and ran apart.
- Test first in every task: see each new case fail on a stub that returns a wrong value (not on a compile error), then
  pass. Revert a mutation by editing, or touch the file (increment 1's Task 1).
- If HogShade's builder has asked for a GPU hold, run no full gate until it lifts; `cargo` alone uses no GPU.

## What the cases need

From `vectors/manifest.json` (*The trial*). Hog cases by feature, 2D and 3D together:

| Feature | Hog cases | Notes |
| --- | --- | --- |
| Cellular | 177 (59 in 2D, 118 in 3D) | Every distance with the seven returns from `CELL_VALUE` to `DISTANCE2_DIV`; Cave and NoiseLookup with Euclidean, Manhattan and Natural. Every NoiseLookup case looks up OpenSimplex2 |
| Classic Simplex | 30 | 9 in 2D, 21 in 3D; 21 under FBm, 3 each with none, Billow and RigidMulti; 3 on the `genasgrid` grids |
| White noise | 3 | |
| Billow, RigidMulti | 13, 12 | over several noises |
| Domain warp | 27 noise cases, 27 warp-output cases | 3 types (BasicGrid, OpenSimplex2, OpenSimplex2Reduced) by 3 warp fractals (none, progressive, independent) |
| Perturb | 15 | 5 types, every one over classic Simplex |

Some cases need two features (a warp over Value, a perturb under classic Simplex), so the rows sum past 283. The
smooth noises and increment 1's fractals appear again under the warps and perturbs: they are ported and must not change.

Of the 239 original cases, 188 are `advisory`; **51 are judged**: the 27 warp outputs (`points`), 16 FastNoiseSIMD
noises (`points`) and 8 `shape` cases. Increment 1 had no judged original, so this is the first time the harness's
`points` and `shape` rules meet real data. `hog_noise.conformance` passes all 51 for the numpy rendering, so a port
that matches the hog set bit for bit passes them too. **An original case that fails while its hog twin passes is a
fault in the harness's comparison**, not in the noise: find the cause against `conformance.py`'s rule for that kind.

## The traps in `scalar.py`

Each is a place a natural Rust line gives other bits. Line numbers at `86599b5`.

- **Cellular (882-1065).**
  - `distance1 = max(min(distance1, new_distance), distance0)` is Python's `min` and `max`: `py_max` gets its first
    caller here, written as the spec says (`if b > a { b } else { a }`).
  - `range(xr - 1, xr + 2)` with `xr` from `_fast_round`, a saturated `as i64` at an extreme coordinate: write the
    loop as three offsets with `wrapping_add`, not as a `Range`, which would overflow in debug.
  - `(xi - x)`: an integer cell index widened to `f64`, then the subtraction.
  - `_cellular_finish` compares the return type by **value** (`ret_type >= CELL_RET_DISTANCE`), with
    `DISTANCE2_DIV = 6`, `NOISE_LOOKUP = 7` and `DISTANCE2_CAVE = 8`. Compare `value()`, never the enum's declaration
    order. `CELL_VALUE` is `closest_hash as f64 * (1.0 / 2147483648.0)`.
  - Cave is the lesser (`min`, so `py_min`) of two `DISTANCE2_DIV` fields, the second at `wrap32(seed + 1)` and the
    point plus 0.5 on every axis.
  - NoiseLookup samples the lookup noise at the nearest jittered cell point times `lookup_freq`, at the **same** seed,
    with `_transform2(lookup_type, ..)` in 2D and, in 3D, `TRANSFORM_DEFAULT_OS2` for the two OpenSimplex2 types only
    (905-945). A lookup type of `CELLULAR` gives 0.0.
- **White noise (1068-1104).** `_fns_bits(v)` is `(v as f32).to_bits() as i32 as i64`, then `b ^ (b >> 16)`, an
  arithmetic shift on the signed value. `white_noise2` is the 3D function with a third prime-hashed axis of 0.
- **Classic Simplex (1107-1206).**
  - `np.floor` then `int()`: `f64::floor` then `as i64`, the one place besides the perturb where `floor` is used.
  - `_FNS_G33` is `3.0 / 6.0 - 1.0`; keep each constant as the expression `scalar.py` writes.
  - The corners are summed **t3, t2, t1, t0**, in that order, into `total`.
  - `simplex_classic2` is the 3D function at `z = 0.0`.
- **The FastNoiseSIMD hashes.** `_fns_hash` ends `(h >> 13) ^ h`; `_fns_val_coord` scales by `_FNS_HASH_TO_FLOAT`;
  `_fns_grad_vec` (the perturb's) has no shift-xor and gives `(h & 1023) as f64 - 511.5` and its shifts by 10 and 20.
  Three different finishes of the same mix: port each where `scalar.py` has it.
- **Domain warp (1209-1576).**
  - The frequency is the `f32` frequency widened (`frequency as f32 as f64`), as the spec's findings say. The warp
    runs on the raw coordinate widened to `f64`, then `x = xw * freq64`; nothing is rounded to `f32` until the output.
  - `warp_amp` is `kernel_args`' (`domain_warp_amp * fractal_bounding`); the OpenSimplex2 warps multiply it again by
    their constants (`38.283687591552734375`, `16.0`, `32.69428253173828125`, `7.71604938271605`), written as
    `scalar.py` writes them.
  - `_rv2` and `_rv3` widen the table value **before** the lerp; `_grad_out2/3` and `_grad_dual2/3` use the table
    values in `f64` arithmetic too, widened where they meet an `f64`.
  - In `_warp_simplex_grad3`: `int(-x0 - 1.0) | 1` truncates, `x_nsign * -x0` and `x1 += x_nsign` mix an integer
    into a float, `b -= x_nsign * 2.0 * x1` is `((x_nsign as f64) * 2.0) * x1`, and the second pass's
    `(x_nsign >> 1) & PRIME_X` is integer. Each integer step that a saturated value can reach is `wrapping_*`.
  - The warp fractal is `warp_fractal()`'s value: 0 single, 1 progressive, and anything else independent, which
    transforms the original point once and then accumulates (1528-1541). Progressive re-transforms the running point
    each octave. Both use the **noise's** `octaves`, `lacunarity` and `gain`. 3D takes `warp_transform_3d()`.
  - `domain_warp` `NONE` returns the raw point; it is not BasicGrid's fallback.
- **Perturb (1579-1660).**
  - `amp / 511.5` first; the fractal perturbs start at `amp * bounding`, the **noise's** `fractal_bounding`. The loop
    runs `1..octaves`, and its order is lacunarity, then `wrap32(seed_f - 1)`, then gain, then the next single
    (1637-1641).
  - The seed is `wrap32(seed - 1)`, falling, where the warp's rises.
  - The normalise is `np.sqrt` (`f64::sqrt`), `normalise / length` only where `length > 0.0`, else 0.0, with
    `normalise` the normalise length times the widened frequency.
  - `perturb2` is the 3D perturb at `z = 0.0`, its z dropped.
- **Billow and RigidMulti (1784-1791, 1852-1859).** RigidMulti's amplitude starts at 1.0, not `fractal_bounding`. Its
  first octave adds and the rest subtract `-n * amp`, and its amplitude moves by `gain` alone. Billow weights with
  `(n + 1.0) * 0.5` in both dimensions, unclamped.
- **The point path (2059-2256).** The order is warp (on the raw point), then the frequency, then perturb (on the
  scaled point), then the noise's transform, then the fractal. Port it once into the crate's `point_2d` and
  `point_3d`, so `sample`, `sample_points(_2d)` and `sample_grid` all take it. `warp_points(_2d)` is `warp_2d` and
  `warp_3d` (2258-2319): the warp alone, each component `as f32`, row-major.

## Files

- New modules: `src/cellular.rs`, `src/fns.rs` (white noise, classic Simplex and the FastNoiseSIMD hashes),
  `src/warp.rs` and `src/perturb.rs`. `noise.rs` keeps the smooth noises and the dispatch, and `fractal.rs` gains
  Billow and RigidMulti (Q5).
- Changed: `src/sampler.rs` (the point path, `warp_points(_2d)`, what it refuses), `src/hash.rs` (`py_max`),
  `tests/common/mod.rs` (`OUTPUTS_PORTED` gains `"warp"`), `tests/pending.rs`, `tests/sampler.rs` (the extreme
  coordinates), the crate's `README.md`, and the spec's *What increment 2's build found*.

## Tasks

### Task 1: the warp output and the judged originals, in the harness

Answers *The proof* for outputs other than noise. The harness has compared real `points` and `shape` cases only in
its own unit tests.

- [x] Test first, in `tests/harness.rs`: a warp case's output is `dims` values per point, row-major, and the `points`
  rule judges every component at that point, with a `coordinate_scaled` allowance from the point's own coordinates.
  A synthetic 2D and 3D warp output with one component past its bound fails, naming the point. A `shape` case and a
  `points` case with `min_correlation` and `within` are judged by real file shapes (two points, three) as
  `vectors/README.md` defines them. Each is seen to fail against a stub that judges only the first component.
  *Built: the judge already took each point's largest component; what was new is a message naming the point (and,
  for a hog case, its component). The first-component stub passed all three judged tests.*
- [x] `"warp"` in `OUTPUTS_PORTED`; `Sampler::warp_points` and `warp_points_2d` exist and refuse with `Unsupported`
  `warp` until Task 6. `cargo test` passes with the warp cases still unsupported. *Built: the refusal is
  `Sampler::new`'s, which already refuses any record with a warp (all 54 warp-output cases have one). The calls port
  `warp2/3`'s `WARP_NONE` branch, the raw point, under the spec's signature. `output:warp` left `PENDING` here, not
  in Task 6, because with the output's entry point in place no case is refused for it, and the list fails a stale
  entry.*

### Task 2: white noise, and the FastNoiseSIMD hashes

- [x] `src/fns.rs`: `_fns_val_coord`, `_fns_bits`, `_fns_hash`, `_fns_grad_coord`, `white_noise2` and `white_noise3`,
  each with a unit test worked from Python's values (`_fns_bits(-1.0)`, `_fns_bits(0.0) == 0`, one `_fns_hash` by
  hand). Remove `noise:WHITE_NOISE` from `PENDING`. Its 3 hog cases fail on a 0.0 stub, then pass bit for bit in
  debug and release. *Built: its judged original failed on the stub too, and passes.*

### Task 3: classic Simplex

- [x] `simplex_classic3` and `simplex_classic2`; remove `noise:SIMPLEX_CLASSIC`. Its 30 hog cases, the `genasgrid` ones
  through `sample_grid`, fail on a stub, then pass. Some need Billow or RigidMulti and stay unsupported until Task 5;
  say which in the tick. *Built: 9 hog cases (`simplex_none`, `simplex_fbm`, the three `genasgrid`) and 6 judged
  originals failed on a 0.0 stub, then passed in debug and release. Still unsupported: `fns/simplex_billow` (3) and
  `fns/simplex_rigidmulti` (3) until Task 5, and the 15 `fns/simplex_fbm_perturb_*` until Task 7. The other 10
  classic Simplex cases, gradients and slope-damped, are increment 3's.*

### Task 4: cellular

- [x] `_cellular2_scan`, `_cellular3_scan`, `_cellular_finish`, `cellular2` and `cellular3`, with `py_max`. First every
  distance with the returns but NoiseLookup and Cave, then Cave, then NoiseLookup. Port NoiseLookup's whole dispatch as `scalar.py` has it, though the vectors look up
  only OpenSimplex2 (so its 3D path through `TRANSFORM_DEFAULT_OS2` is proven, and the other lookup types are not).
  Remove `noise:CELLULAR`. The 177 hog cases fail on a stub, then pass. A unit test holds `_cellular_finish`'s
  comparison by value: `NOISE_LOOKUP` (7) takes the square root under Euclidean where `CELL_VALUE` (0) does not.
  *Built: all 177 and 4 judged originals failed on a 0.0 stub. With the scans and the finish, all but Cave and
  NoiseLookup (18 hog, 2 original) passed; then Cave; then NoiseLookup. In debug and release: 285 pass, 0 fail, 234
  advisory, 263 unsupported. Through `_cellular_finish`'s return, the root a return of 7 takes cannot be seen,
  because 7 falls through to 0.0. So the by-value step is its own function, `finish_distances`, and the unit test
  holds that. The single noises now take a `Noise` (the type and a `Cell` of the five cellular settings) where they
  took the type alone, and the lookup goes through a dispatch of every type but cellular, which gives 0.0 as
  `_lookup_single` does.*
- [x] The extreme coordinates: `tests/sampler.rs` samples cellular (every distance, and Cave and NoiseLookup), white
  noise and classic Simplex at ±inf, NaN, ±1e30 and 3e38, in both profiles, without a panic. It fails first on an
  unguarded `Range` or `+` that overflows. *Built: cellular under all 45 pairs of distance and return. An
  unguarded `(r - 1) * prime` in the scan and a plain `*` in classic Simplex's floor product each panicked in
  debug.*

### Task 5: Billow and RigidMulti

- [x] Both fractals in `fractal2` and `fractal3`; remove `fractal:BILLOW` and `fractal:RIGID_MULTI`. Their hog cases
  fail on a stub, then pass, and the extreme-coordinate test covers both. *Built: 21 hog cases (the 6 classic
  Simplex ones Task 3 named among them) and 8 judged originals failed on the stub, then passed in debug and release:
  318 pass, 0 fail, 243 advisory, 221 unsupported.*

### Task 6: the domain warp

- [x] `src/warp.rs`: `_grad_out2/3`, `_grad_dual2/3`, `_rv2/3`, `_warp_basic_grid2/3`, `_warp_simplex_grad2/3`,
  `_warp_transform2`, `_do_warp2/3`, `warp2` and `warp3`. First BasicGrid single, through `warp_points(_2d)` against
  the warp-output cases; then the two OpenSimplex2 types; then progressive and independent. Remove `warp`,
  `output:warp`, `fractal:DOMAIN_WARP_PROGRESSIVE` and `fractal:DOMAIN_WARP_INDEPENDENT`. *Built in a different
  order: `warp2/3` went in whole, with `_do_warp2/3` returning no displacement, so the three fractals' loops were
  proven with BasicGrid rather than after the OpenSimplex2 types. On that stub 81 cases failed; with BasicGrid its 27
  passed; with the OpenSimplex2 types, all 81. (`output:warp` had already left in Task 1.)*
- [x] The warp in the point path, so the 27 warped noise cases pass as well as the 27 warp outputs. The 27 judged
  warp-output originals pass their coordinate-scaled `points` bounds. *Built: 399 pass, 0 fail, 270 advisory, 113
  unsupported, in debug and release. The 27 warped noise originals are advisory.*
- [x] The extreme-coordinate test covers each warp type and fractal. *Built: through the point path and
  `warp_points(_2d)`. An unguarded product in BasicGrid, and one in the OpenSimplex2 warp, each panicked in debug.*

### Task 7: the perturbs

- [x] `src/perturb.rs`: `_fns_grad_vec`, `_perturb_single3`, `perturb3` and `perturb2`, into the point path after the
  frequency; remove `perturb`. The 15 hog cases fail on a stub, then pass, and the 5 judged perturb originals pass.
  The extreme-coordinate test covers each type. A unit test holds the origin's normalise to `(0, 0, 0)`, not NaN.
  *Built: `_fns_grad_vec` sits in `fns.rs` beside the hashes it shares a mix with (Q5's reasoning), the rest in
  `perturb.rs`. On a stub that left the point unmoved, the 15 and the 5 failed, then passed. The origin's test
  failed with the `length > 0.0` guard removed, and the extreme-coordinate test caught an unguarded product in the
  lattice coordinate.*
- [x] `vectors: 782 cases: 419 pass, 0 fail, 275 advisory, 88 unsupported`, in debug and release: 368 hog cases (85
  and 283), the 51 judged originals, and 88 unsupported, increment 3's hog cases. `PENDING` is exactly
  `fractal:SLOPE_DAMPED` and `output:gradient`, and no entry is stale. *Built: exactly so, in both profiles. On the
  way the stale-entry rule caught a `perturb` entry left in `PENDING`, where `cargo fmt` had folded the list onto
  one line and my line-based edit had missed it.*

### Task 8: the mutations, and the documents

- [x] Two mutations, each one bit, each reverted by editing: `HASH_MUL` (it reaches cellular and the warps as well as
  increment 1) and `_FNS_HASH_MUL` (the FastNoiseSIMD family, which `HASH_MUL` does not reach). Run
  `cargo test --release --test vectors`, and paste each summary line and its first `FAIL` line into the pull request.
  `_FNS_HASH_MUL`'s must fail the 33 white-noise and classic-Simplex hog cases (the 15 perturb cases among them, all over classic Simplex) and no other hog case (Q6).
  *Built: `HASH_MUL` gave `57 pass, 362 fail`: 335 hog cases, every one but the FastNoiseSIMD family's 33, and 27
  originals. `_FNS_HASH_MUL` gave `370 pass, 49 fail`: exactly the 33 hog cases, as Q6 requires, and 16 originals
  over them. Each revert gave 419 pass again. The lines are in the pull request.*
- [x] The crate's `README.md`: what it now covers, and that the gradients and the slope-damped fractal are increment
  3's. The spec's new section *What increment 2's build found*. `uv run python tools/check.py --only docs` passes.
  *Built: the README's coverage table, its refusal example (`fractal:SLOPE_DAMPED`) and a `warp_points` line in its
  example, whose doctest passes.*

### Task 9: close-out

- [x] `make check`, unpiped: every stage passes, with `test_rust_crate.py` passed and not skipped; note the tests
  stage's time against increment 1's 156 s. CI is green on every leg, and both required legs' logs show the Rust tests
  ran. *Ran at `02892b9`, after HogShade's GPU hold was released: `All 9 stages passed at 02892b9 (clean)`, `5951
  passed, 504 skipped`, with no skip naming the Rust test. The tests stage took 345.6 s on that run, with other
  sessions' builds running alongside (46 cargo, rustc and python processes). Run again alone, it took 198 s, and pytest
  itself took 154 s against increment 1's 156 s. The Rust test alone takes 17 s warm.*
- [x] This plan's steps ticked with what each ran; *Built* filled in; the ticket's `State`, the handoff's ports row and
  the journal.
- [x] The pull request with [review-and-pr](../../../.agents/skills/review-and-pr/SKILL.md): `significant`, so Copilot,
  else the deliberate review. Message the coordinator with its link, and anything the spec got wrong. Never merge.
  After the merge, clean up (the worktree, the local and remote branch, a prune). *[PR #102](https://github.com/HogJonny-AMZN/HogNoise/pull/102), merged 2026-12-13.*

## Built

Built 2026-12-13 on `feat/rust-port-2` by the builder session:

- **The crate gains four modules**, flat as Q5 chose: `fns.rs` (the FastNoiseSIMD hashes, white noise, classic
  Simplex and `_fns_grad_vec`), `cellular.rs` (every distance and return, Cave and NoiseLookup included), `warp.rs`
  (BasicGrid and the OpenSimplex2 warps, with the single, progressive and independent fractals) and `perturb.rs`
  (every perturb type). `fractal.rs` gains Billow and RigidMulti. `sampler.rs` gains `warp_points` and
  `warp_points_2d`, and the point path runs warp, perturb, transform, fractal. Still no `[dependencies]`.
- **The proof**: `vectors: 782 cases: 419 pass, 0 fail, 275 advisory, 88 unsupported`, in debug and release. That is
  368 hog cases bit for bit, the 51 judged originals by rule, and 88 unsupported, increment 3's. `PENDING` is
  `fractal:SLOPE_DAMPED` and `output:gradient`.
- **Every task's cases failed on a stub first, then passed at the first full run.** No hog case missed by a bit, so Q8
  and find-the-cause were never needed.
- **The mutations**: `HASH_MUL` failed 335 hog cases and 27 originals. `_FNS_HASH_MUL` failed exactly the 33 hog cases
  Q6 names, plus the 16 FastNoiseSIMD originals judged by points over them.
- **The harness** judges a warp output over all three components and names the point and component of a miss.
- **Extreme coordinates** found unguarded products in cellular, classic Simplex, both warps and the perturb lattice,
  each written `wrapping_*`. `tests/sampler.rs` samples every new feature at ±inf, NaN and 1e30 in both profiles.
- **What the spec should know** is in its new section, *What increment 2's build found*.

## The trial

Run on 2026-12-13 against `86599b5`, as probes (increment 1's Q1):

- **The case split**, from `vectors/manifest.json` by each case's params, with the rule increment 1's trial used:
  **283 hog cases** need increment 2's capabilities and no increment 3 one, and 239 original cases go with them (188
  `advisory`, 43 `points`, 8 `shape`). The judged 51 are listed by id in the trial's output; the 27 warp outputs are
  among them. 85 + 283 + 88 = 456, the hog set.
- **The arithmetic needs no new rule.** A read of `scalar.py` 882-1660 and the drivers (2059-2319) finds only what
  R6 already covers: `i64` hashes with `wrap32`, `f64` with tables widened, `np.floor` where named, `np.sqrt` in
  cellular and the perturb's normalise (both correctly rounded, in Rust as in numpy), and Python's `min` and `max`.
  Increment 1 matched every noise at its first run under these rules; the traps above are where they bite.
- **The frequency.** `samplers.py` turns only the frequency into `float32` (102); every other kernel argument arrives
  as `float64`, as `kernel_args` gives it.
- **Not run:** no Rust was written for this plan. Increment 1 settled the one thing a probe could have (R6 holds, bit
  for bit, in both profiles), so a probe here would be the build's first task done twice.

## Decisions

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| Q5 | The layout | Four new flat modules (`cellular.rs`, `fns.rs`, `warp.rs`, `perturb.rs`); `noise.rs` keeps the smooth noises and the dispatch | Increment 1 found the flat layout reads well, and the spec leaves the split to this increment; `fns.rs` keeps the three FastNoiseSIMD hashes beside the two noises that share them | A `src/noise/` folder, moving increment 1's files too |
| Q6 | The mutations | Two, `HASH_MUL` and `_FNS_HASH_MUL` | `HASH_MUL` does not reach white noise, classic Simplex or the perturb; one mutation would leave three of the features this increment adds unproven to bite | One, as the spec's *The proof* asks at the least |
| Q7 | The order | The harness's warp output first; then white noise, classic Simplex, cellular (NoiseLookup last), the two fractals, the warp, the perturbs | Each task's cases are failing for one reason; the perturb cases are all over classic Simplex, so it comes first, and the warp-output cases prove the warp before it enters the point path | By feature size, cellular first |
| Q8 | A judged original that fails | A fault in the harness's comparison until shown otherwise, found against `conformance.py` | The numpy rendering passes all 51, and a bit-for-bit port computes the same values | Loosen the rule, which the spec forbids |

## Not covered

- Increment 3 (the gradients, the slope-damped fractal): its own plan, after this one lands (R1).
- Speed: nothing measured but the tests stage's time.
- NoiseLookup over any noise but OpenSimplex2: ported, but no vector case looks one up.

## Terms introduced

None.
