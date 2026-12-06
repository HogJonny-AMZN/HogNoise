# Derivatives, stage 2: the slope-damped fractal

Where this says board row, board rows, row id, row ids, row file, row files, landed row or landed rows, read ticket, tickets, ticket id, ticket ids, ticket file, ticket files, landed ticket or landed tickets: the board's unit was renamed in 0.13.0, and this record stands as written.

**Status:** Accepted 2026-11-30 by the owner's merge of [PR #77](https://github.com/HogJonny-AMZN/HogNoise/pull/77) (`7256c9e`, 19:58 UTC), with H1 to H7 as recommended; landed 2026-11-30 in [PR #78](https://github.com/HogJonny-AMZN/HogNoise/pull/78) (`0c2ab4f`, 21:19 UTC), with the build's I1 as recommended. Proposed 2026-11-30. Written from [the spec](../specs/2026-11-30-slope-damped-fractal.md),
Accepted 2026-11-30 by the owner's merge of [PR #75](https://github.com/HogJonny-AMZN/HogNoise/pull/75), with T1 to T5
as recommended. Trial-run before it was proposed: its code is the branch
[`trial/derivatives-stage-2`](https://github.com/HogJonny-AMZN/HogNoise/tree/trial/derivatives-stage-2), one commit
per task (decision H1). The build ticks each step as it lands.
**Board:** [`2026-11-01-derivatives-4d-tileable`](../../plan/board/2026-11-01-derivatives-4d-tileable.md)

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to carry this out task by task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `FractalType.SLOPE_DAMPED` and `NoiseParams.slope_damping` on the numba and numpy rungs and through the
binding's hand-off, Quilez's `total += amp * n / (1 + k |d|^2)`; FBm bit for bit at `k = 0`; refused where it has no
meaning yet (cellular, white noise, warps, perturbs, the gradient call, the GPU); proven by 24 new hog cases, each
checked against an independent float64 composition before it is written.

**Architecture:** the field is threaded through every value driver first, unused, so that nothing moves before the
type exists. The type is a branch in each fractal loop (`vectorized._fractal`, `scalar.fractal2/3`) that calls the
octave's gradient twin from stage 1 with the octave's own seed, sums it into `d` (in 2D after the skew's transpose; in
3D in the noise's own axes, since the 3D transforms are rotations, the spec's F2), and divides the octave by
`1 + k |d|^2`. `vectorized.prove_slope_damped` builds the same fractal apart from the kernel, every gradient taken back
to the caller's axes, and the generator refuses a case past `SLOPE_DAMPED_BOUND`. The GPU keeps the field in its
uniform and refuses the type; `conformance.gpu_deferred` leaves the cases out of every run a tolerance judges.

**Tech stack:** Python 3.11 to 3.13, numpy, numba (the fast rung); naga 29.0.2 for the emitted shaders; pytest through
the `pytest` console script (`uv run pytest`, never `python -m pytest`).

---

## Before you start

- Read the spec and [the design](../../design/2026-11-30-slope-damped-fractal.md).
- Read [the project ledger](../../standards/failure-modes-project.md), above all P-23 (a plan's code is trial-run in
  task order), P-27 (a changed fact is searched for across `Docs/`), P-28 (a bound is checked on a second sample), P-31
  (a merge's date is read from the merge, in UTC) and P-32 (bit for bit is tested off the vectors' points).
- Work in a worktree on a branch from `origin/main`. Commits are signed off (`git commit -s`) with the owner's identity
  and no AI attribution.
- **The emitted shaders need the pinned naga, 29.0.2** ([testing-project.md](../../standards/testing-project.md)):
  `cargo install naga-cli --version 29.0.2 --locked --root <folder>`, then
  `HOG_NOISE_NAGA=<folder>/bin/naga make shaders`. The owner's machine has naga 30.0.1 on its path; the emitter refuses
  it, as it should.
- Before every gate run, `uv run ruff format .` and `uv run ruff check --fix .`; revert `vectors/portability.md` if the
  gate re-stamps it; stage named paths only.
- **A case that fails its proof is a finding for the owner,** never a bound widened in this pull request. Stop and
  report it.

## Facts this plan rests on

Read from the code at `4779810` (the merge of [PR #75](https://github.com/HogJonny-AMZN/HogNoise/pull/75)) and
measured on the owner's machine. The spec's *Facts* hold, but for F5; these are what the trial added:

- **F5 was half right.** `to_dict` writes every field, but the generator copies the original cases' parameter records
  into the hog cases made from them rather than writing them afresh. After regeneration 90 of the 782 cases carry
  `slope_damping` (the 64 gradient cases, the 2 grids at odd scales, the 24 new cases); the other 692 read its default.
  Nothing reads it but the new type, so nothing moves (decision H6).
- **`samplers.warm_up` ran the new type as PingPong** between the type and numba's branch: its matrix loop sweeps
  `IMPLEMENTED_FRACTAL_TYPES`, and numba's loops end in a bare `else`. No test caught it, because nothing raises. The
  plan's order (the numpy branch, then numba's in the next task) leaves that window inside the branch only.
- **The noise gallery draws every implemented fractal type** (`apps/hog-noise-tools/.../noise_gallery.py`), so the type
  changes `Docs/noise/GALLERY.md` and `Docs/noise/gallery/fractals.png`, and its test fails until they are regenerated.
  The picture is the numpy rung's: the first rendering of the type in the repository.
- **The single-point `sample()` returns float64,** the batch calls float32. They agree once `sample()` is rounded to
  float32; nothing in the code promised more.
- **A tolerance only ever judges a GPU rendering:** `vectors/tolerance/` holds `wgpu.json` alone, and `check(...,
  tolerance=)` is the one road for the wgpu run, the three shader hosts and the command line's `--tolerance`. One
  filter there covers all of them (decision H3).
- **The binding's mutant is partly blind:** with the type dropped from its hand-off, the two classic Simplex
  configurations still pass, because that noise is handed to numpy anyway. The other 22 fail.

## Files

| File | Responsibility |
| --- | --- |
| Modify `packages/python/hog-noise/src/hog_noise/params.py` | `SLOPE_DAMPED = 8`, its names, `slope_damping`, `kernel_args()`'s 28th value, `slope_damped_refusal` |
| Modify `packages/python/hog-noise/src/hog_noise/vectorized.py` | The field through the drivers; `_fractal`'s branch; `_slope_gradient2/3`; `gradient_refusal`'s second derivatives; `prove_slope_damped`, `SLOPE_DAMPED_BOUND` |
| Modify `packages/python/hog-noise/src/hog_noise/scalar.py` | The field through the drivers; `fractal2/3`'s branch; `FRACTAL_SLOPE_DAMPED` |
| Modify `packages/python/hog-noise/src/hog_noise/samplers.py` | Index 27 to every value driver; `warm_up` skips what construction refuses; the binding's hand-off |
| Modify `packages/python/hog-noise/src/hog_noise/gpu.py`, `wgsl/noise.wgsl` | `PARAM_KINDS`' 28th `f`, the `Params` field; `SLOPE_DAMPED_REFUSAL` in `GpuSampler` and `pack_params` |
| Modify `packages/python/hog-noise/src/hog_noise/shaders/*` | Regenerated by `make shaders`; the README's 28th field and T4 |
| Modify `packages/python/hog-noise/src/hog_noise/conformance.py` | `gpu_deferred`; `check` and `Tolerance.load` leave the deferred cases out |
| Modify `apps/hog-noise-tools/src/hog_noise_tools/gen_noise_vectors.py`, `measure_gpu.py` | `SLOPE_DAMPED_CASES`, `SlopeDampedProofError`, the cases proven and written; `_hog()` leaves them out |
| Create `packages/python/hog-noise/tests/test_slope_damped.py` | Acceptance 1 to 5 on every CPU rung |
| Modify `test_kernels.py`, `test_gradients.py`, `test_gpu.py`, `test_conformance.py`; `apps/hog-noise-tools/tests/test_gen_noise_vectors.py`, `test_measure_gpu.py` | The 28th value, the driver signatures, the deferral, the counts |
| Modify `vectors/manifest.json`; create `vectors/hog/slope_damped/**/*.f32` | The 24 cases |
| Modify `README.md`, `vectors/README.md`, `Docs/glossary.md`, `llms.txt`, `Docs/noise/GALLERY.md`, `Docs/noise/gallery/fractals.png` | The type and its limits, the cases, the rows, the gallery |
| Modify the board row, `Docs/handoffs/CURRENT.md`, the journal | Done includes the documents |

---

Each task takes its files from the trial branch's commit for it: `git checkout <commit> -- <paths>`, then the task's
commands, then a commit. The code is read and reviewed there, where it ran (decision H1).

### Task 1: the field through every driver, unused

**Files:** `params.py`, `scalar.py`, `vectorized.py`, `samplers.py`, `gpu.py`, `wgsl/noise.wgsl`, `shaders/*`;
`test_kernels.py`, `test_gradients.py`, `test_gpu.py`; `vectors/manifest.json`.

- [x] **Step 1:** take the files from `c2959e8`. `slope_damping: float = 1.0` is the last field and `kernel_args()`'s
  28th value; every value driver on both rungs (`sample_one_2d/3d` on numba, `sample_2d`, `sample_3d`, `sample_grid`)
  takes it last, and `fractal2/3` and `_fractal` take it last; the gradient drivers do not. `PARAM_KINDS` gains an `f`
  and the WGSL `Params` the field: 28 four-byte fields, 112 bytes with no padding.
- [x] **Step 2:** `HOG_NOISE_NAGA=<folder>/bin/naga make shaders`. Expected: the HLSL and the five `.comp` files gain
  one line each, `noise.spv` goes from 113,180 to 113,204 bytes, the shaders' manifest the new hashes; the tables do
  not change.
- [x] **Step 3:** `uv run hog-noise-vectors --set hog`. Expected: 432 hog cases, no `.f32` changed, 66 cases gain
  `"slope_damping": 1.0` in the manifest (Facts, F5).
- [x] **Step 4:** `timeout 900 make check`, unpiped. Expected: 9 of 9, 3,691 passed, 177 skipped.

### Task 2: the type, its refusals, the numpy loop and its proof

**Files:** `params.py`, `scalar.py` (the constant only), `vectorized.py`, `samplers.py`; create
`tests/test_slope_damped.py`; `Docs/noise/GALLERY.md`, `Docs/noise/gallery/fractals.png`.

- [x] **Step 1:** take the files from `12afe17`. Construction refuses this type with white noise (`ValueError`,
  never), a warp or a perturb (stage 3) and cellular (stage 4), in that order, before anything is computed;
  `gradient_refusal` names second derivatives. The branch computes the octave's gradient with the octave's own seed,
  before `seed += 1`, and the order of operations is the spec's, so `k = 0` is FBm bit for bit. `warm_up` skips what
  construction refuses.
- [x] **Step 2:** `uv run hog-noise-gallery`: the gallery's fractal family gains the type (Facts).
- [x] **Step 3:** `uv run pytest packages/python/hog-noise/tests/test_slope_damped.py -q -n 0`. Expected: 182
  passed, on the numpy rung.
- [x] **Step 4: the mutants** (acceptance 3). (a) In `_fractal`'s branch, stop updating `d`; `-k within_its_bound`.
  Expected: 24 of 24 fail. (b) In `_slope_gradient2`, drop `_transform2_gradient`. Expected: exactly the five
  OpenSimplex2 and 2S 2D configurations fail. Each restored from a copy and compared byte for byte.

### Task 3: the numba loop, bit for bit with numpy

**Files:** `scalar.py`; `tests/test_slope_damped.py`.

- [x] **Step 1:** take the two files from `74fd914`: the branch in `fractal2` and `fractal3`, expression for
  expression numpy's, the squared length associated as numpy's sum is.
- [x] **Step 2:** `uv run pytest packages/python/hog-noise/tests/test_slope_damped.py -q -n 0`. Expected: 430
  passed: numba equals numpy `np.array_equal` on the 24 configurations, on the vectors' points and on the second
  sample (P-32).
- [x] **Step 3: the mutants,** as Task 2's in `fractal2/3`, with `-k "numba and within_its_bound"`. Expected: 24 of
  24; then exactly the five numba 2D OpenSimplex2 and 2S configurations. Restore from a copy.
- [x] **Step 4:** `timeout 900 make check`, unpiped. Expected: 9 of 9, 4,121 passed, 177 skipped.

### Task 4: the binding hands the type to numpy; the GPU and `pack_params` refuse it

**Files:** `samplers.py`, `gpu.py`, `shaders/README.md`; `tests/test_slope_damped.py`.

- [x] **Step 1:** take the files from `6a5c915`. The binding's hand-off condition, `lacks_feature`, includes the type
  and its log line no longer says FastNoiseSIMD. `SLOPE_DAMPED_REFUSAL` is raised first in `GpuSampler.__init__`,
  before any device, and in `pack_params` before packing (T4). The shader README gives the 28th field and what a host
  that packs the uniform itself gets for type 8: PingPong.
- [x] **Step 2: the mutant.** Drop the type from the hand-off condition. Expected: 24 failed: 22 of the binding's 24
  value tests (the classic Simplex two pass, Facts) and its 2 grid tests. Restore from a copy.
- [x] **Step 3:** `timeout 900 make check`, unpiped. Expected: 9 of 9, 4,149 passed, 177 skipped.

### Task 5: `gpu_deferred`, and every GPU run leaves the cases out

**Files:** `conformance.py`, `measure_gpu.py`; `test_conformance.py`, `test_gpu.py`, `test_measure_gpu.py`.

- [x] **Step 1:** take the files from `d5697ac`. `gpu_deferred(case)` is the one test; `check(..., tolerance=)` leaves
  the deferred cases out of the report and counts them in its log line (decision H3); `Tolerance.load` builds its
  features without them; `measure_gpu._hog()` filters, and `measured_range` and `derive_files` read through it.
- [x] **Step 2: the mutant.** `gpu_deferred` always False. Expected: 4 failed (the type's row of the truth table, the
  tolerance run, the tolerance rule, `measure_gpu`); the count over the committed vectors is 0 = 0 until Task 6.
  Restore from a copy.
- [x] **Step 3:** `timeout 900 make check`, unpiped. Expected: 9 of 9, 4,162 passed, 177 skipped.

### Task 6: the 24 cases, proven when generated

**Files:** `gen_noise_vectors.py`; `test_gen_noise_vectors.py`, `test_conformance.py`; `vectors/manifest.json`,
`vectors/hog/slope_damped/`.

- [x] **Step 1:** take the files from `9e5c8a2`. The cases are library `slope_damped`, `hog_only`, output `noise`,
  compared at points scale 0 as every numpy-made hog case is; each records `source.proof.worst` (decision H4); the
  generator's tests turn them off in the autouse fixture, beside the gradient cases, and test two of them, a failed
  proof and a NaN proof apart.
- [x] **Step 2:** `uv run hog-noise-vectors --set hog`. Expected: 456 hog cases, in about 8 s, the log line
  "slope-damped: 24 cases proven, worst relative error 2.94e-08 (bound 1.2e-07)"; the manifest and the 24 files equal
  `9e5c8a2`'s byte for byte, and `git diff --name-only -- '*.f32'` is empty.
- [x] **Step 3:** count by command: the manifest's cases by set, output and library. Expected: hog gradient 64, hog
  noise 199 `fnl`, 142 `fns`, 24 `slope_damped`, hog warp 27; original noise 299, original warp 27; hog-only 136.
- [x] **Step 4: the mutant.** `gpu_deferred` always False, over the conformance, GPU, `measure_gpu` and generator
  tests. Expected: 8 failed, among them the count over the committed vectors (24 against 0). Restore from a copy.
- [x] **Step 5:** `timeout 900 make check`, unpiped. Expected: 9 of 9, 4,166 passed, 177 skipped.

### Task 7: the documents

**Files:** `README.md`, `vectors/README.md`, `Docs/glossary.md`, `llms.txt`, `shaders/README.md`, `vectorized.py`
(the bound's comment).

- [x] **Step 1:** take them from `9acdf0f`: the README's *The slope-damped fractal* section (the type, `k = 0` is FBm,
  the range it shrinks to, the refusals by stage, no original library, about twice FBm's cost); the vectors' *Slope-
  damped cases*; the glossary's *Slope damping* "built", *Slope-damped fractal*, *Hog-only case* and *Measurement
  record*; the bound's comment quoting what the committed tests measure.
- [x] **Step 2:** P-27: search `Docs/`, the READMEs and `llms.txt` for the fractal list, the uniform's size and field
  count, the hog case counts, "every hog case" and "every noise" on the GPU, and the type "not yet built". The trial's
  search changed three README sentences, the shader README's "pass every hog case", `llms.txt` (which also lacked
  stage 1's gradients) and the *Measurement record* row; journals, plans and accepted specs and designs keep their
  words.
- [x] **Step 3:** `timeout 900 make check`, unpiped. Expected: 9 of 9, 4,166 passed, 177 skipped.

### Task 8: the board, the handoff, the journal

- [x] **Step 1:** the row: stage 2 built, this pull request, what ran, and that the merge's date is written on `main`
  after it (P-31, P-11).
- [x] **Step 2:** the handoff's *Last updated*, and the journal. Tick this plan's steps and fill *Built*.

### Task 9: review, then out of draft

- [x] **Step 1:** the `local-review` skill on the diff; its table in the pull request's *Review*.
- [x] **Step 2:** fix every finding below 7 or say why not; re-run the gate.
- [x] **Step 3:** `gh pr ready`, read CI on every leg: the wgpu run and the three host jobs are the first runs of the
  deferral on a real GPU and real shader hosts (the trial's machine had no `[gpu]` extra and no built harnesses).
  Assess the automated review. The owner merges.

## Built

In [PR #78](https://github.com/HogJonny-AMZN/HogNoise/pull/78), on a branch from `7256c9e` (the plan's merge).

| Task | Commit | What ran |
| --- | --- | --- |
| 1 to 7 | `ee57aea`, `41e2add`, `c3d0e87`, `562b072`, `0caa3cd`, `b5c7a46`, `583e310` | The trial's seven commits, cherry-picked in order and titled without "Trial"; the tree differs from the trial's head, `9acdf0f`, only in the five documents `main` gained in #76 and #77. The mutants ran on the trial's commits, whose code this is |
| 1, 6 | the branch | `make shaders` with naga 29.0.2 and `hog-noise-vectors --set hog` (456 hog cases, the slope-damped 24 proven, worst 2.94e-8): both manifests byte for byte the committed ones, no other file written |
| 7 | the branch | `make check` 9 of 9, 4,166 passed, 177 skipped. With every extra and the RTX 5090, 4,197 passed, 145 skipped, and `test_warm_start_from_cache_is_fast` failed once at 7.37 s against its 5 s bound, then passed alone twice (2.8 s, 2.1 s): [the warm-start row](../../plan/board/2026-11-21-warm-start-test-crashes-blind-under-xdist.md)'s load sensitivity, its second day |
| Not covered | `86de1e2` | The warning at `test_gradients.py:274` is stage 1's test: `np.empty` arrays cast to float64, whose uninitialised bits can be a signalling NaN. Zeros instead; the five cases pass under `-W error` |
| 8 | `722613a` | The row, the handoff, the journal, the warm-start row; this plan's ticks |
| 9 | `53195e7` | The deliberate review, lowest metric 5 (error handling), two findings, each probed by the reviewer: `conformance.load` let construction's `NotImplementedError` escape bare (a slope-damped record over cellular, a warp or a perturb), and `slope_damping` took any value (`k = -1` gave -1269, NaN every value NaN). Caught as malformed naming the case; a negative or non-finite `k` refused under any fractal (a decision in the pull request). Each test fails against the code before its fix (2 of 4, 11 of 16). `make check` 9 of 9, 4,216 passed, 145 skipped, every extra installed |
| 9 | `11614a0` | Out of draft; CI 18 of 18, the first runs of the deferral on a real GPU (wgpu on llvmpipe, WARP and Metal) and on the shader hosts (HLSL on WARP, SPIR-V on lavapipe, GLSL on llvmpipe). No automated review was posted |

## The trial

Run 2026-11-30 on the owner's machine (Windows 11 Pro 10.0.26300, Python 3.13.6, numba from the lock, naga 29.0.2
installed beside the path's 30.0.1). Each task's command ran on its commit alone, the later tasks' files absent.

| Task | Commit | Result |
| --- | --- | --- |
| 1 | `c2959e8` | `make check` 9 of 9, 3,691 passed, 177 skipped; the shaders re-emitted; 432 hog cases, no `.f32` changed |
| 2 | `12afe17` | 182 passed in `test_slope_damped.py`; the mutants failed 24 and 5; `make check` 9 of 9, 3,873 passed |
| 3 | `74fd914` | 430 passed; the mutants failed 24 and 5; `make check` 9 of 9, 4,121 passed |
| 4 | `6a5c915` | the mutant failed 24; `make check` 9 of 9, 4,149 passed |
| 5 | `d5697ac` | the mutant failed 4; `make check` 9 of 9, 4,162 passed |
| 6 | `9e5c8a2` | 456 hog cases in about 8 s, no existing `.f32` changed; the mutant failed 8; `make check` 9 of 9, 4,166 passed |
| 7 | `9acdf0f` | `make check` 9 of 9, 4,166 passed, 177 skipped |

**The tests each commit collects** (`pytest --collect-only -q`), against the commit before: 3,866 at `4779810`, then
+2, +182, +248, +28, +13, +4 and +0, to 4,343. One id leaves, in Task 6: the hog-only count test, renamed to count the
24 apart.

**How the bound was measured** (acceptance 2, P-28). A spike before Task 1 ran the planned loop, float32 out, against
the composition on the spec's 24 configurations; the committed tests measure the same on both rungs.

| Sample | Worst, 2D | Worst, 3D |
| --- | --- | --- |
| The vectors' points (4,096, y within ±256, seed 12345) | 2.94e-8 | 2.94e-8 |
| The spike's second: 8,192 points, y within ±4,096, another point seed, seed 777 | 2.92e-8 | 2.84e-8 |
| The tests' second: 8,192 points to ±60,000, seed 777, five octaves, 0.003/1.7 and 0.02/2.3 | 2.98e-8 | 2.76e-8 |

So the bound is **1.2e-7**, four times the worst of all three: the float32 output's rounding, half an ulp near 1, and
nothing else. The spec's open risk, that F2's 3D shortcut would round differently, is not there: 3D's worst is 2D's.
The mutants miss it by orders of magnitude: no `d` update by 0.08 to 0.78, no transpose by 0.14 to 0.17.

**The costs the spec's open risks asked for,** numba, 4-octave OpenSimplex2 on 1,000,000 points, best of 5 over four
runs: the type takes 1.8 to 2.1 times FBm's time in 2D and 1.7 to 2.8 in 3D (runs of about 10 ms on a desktop in use,
so approximate). `warm_up` from a cold cache: 21.0 and 21.3 s before Task 3, 20.0 and 19.9 s after; the branch adds
nothing measurable.

**What the trial changed:**

- **The spec's F5**, above, and decision H6.
- **Where the deferral lives** (decision H3): in `check`, not in the three callers T5 names, which would have left the
  three shader hosts out.
- **The gallery**, which no document had named.
- **A separate proof error**, `SlopeDampedProofError` (decision H4), and a NaN proof refused by `not worst <= bound`.

## Decisions

| # | Decision | Recommended | Alternative | Why |
| --- | --- | --- | --- | --- |
| H1 | How the plan carries its code | A pushed trial branch, one commit per task, as stage 1's G1 | The code inline: 993 lines added under `packages/` and `apps/` (`git diff --numstat`), and the 24 files | The code is reviewed where it ran, and each task's result is reproducible from its commit |
| H2 | Acceptance 2's bound | **1.2e-7**, four times the worst of three samples | 6e-8, one float32 ulp near 1 | The measured worst is the output's rounding; four times it is the margin stage 1 took, and a mutant misses it by six orders of magnitude either way |
| H3 | Where `gpu_deferred` is read | **In `check` under a tolerance, in `Tolerance.load` and in `measure_gpu`** | T5's three callers: the wgpu run, `Tolerance.load`, `measure_gpu` | **This changes the owner's T5.** A tolerance only judges a GPU rendering, and `check` is the one road for the wgpu run, the three shader hosts and the command line; three callers would have missed the hosts. A CPU tolerance, if one is ever made, would also leave the cases out |
| H4 | A case past its bound | `SlopeDampedProofError`, apart from `GradientProofError`; the worst in `source.proof` | One proof error for both | The two proofs report different numbers (no points left unjudged here) |
| H5 | The cases' feature names | `<noise>_k1`, `open_simplex2_k0.5`, `open_simplex2_k2`, `<noise>_k1_weighted`, `<noise>_k1_improve_x{y,z}_planes` | The noise alone, with `k` in the parameters only | `k` is what the cases vary; a reader of a failing id sees it |
| H6 | The 692 cases without the field | Left as they are; they read the default | Rewrite every case's parameters through `to_dict` | Nothing reads the field but the type; rewriting would touch every line of the manifest for no value |
| H7 | `slope_damped_refusal` | A public function in `params.py`, not exported from `hog_noise` | Private, `_slope_damped_refusal` | `warm_up` reads it to skip what construction refuses; it is the one statement of the refusals, and a caller sweeping configurations can ask it too |
| I1 | A negative or non-finite `slope_damping` (the build's review) | Refused with a `ValueError` under any fractal, naming the field; accepted by the merge of [PR #78](https://github.com/HogJonny-AMZN/HogNoise/pull/78) | Refused only under this fractal; or a negative `k` allowed, the documents saying "for `k ≥ 0`" | A negative `k` makes an octave larger (`k = -1` gave values to -1269) and NaN makes every value NaN, against the README's and the design's "never makes an octave larger" |

## Not covered

- **The GPU (stage 5),** warps and perturbs (stage 3) and cellular (stage 4) under this fractal, and its gradient
  (second derivatives), as the spec says.
- **`Spikes/far_coordinates/probe.py`** loads the hog set whole; it is evidence of 2026-11-21 and is left as it ran.
- **LargeWorlds sampling the type with the 2D call** (SD3): LargeWorlds' row *Signals carry a gradient*.

## Self-review against the spec

- **The type and the field:** Tasks 1 and 2; the refusals T2 and T3 in Task 2.
- **The loop:** numpy in Task 2, numba in Task 3; `d` float64; F2's 3D shortcut measured, not assumed.
- **The rungs:** the binding and the GPU in Task 4, with T4; `warm_up` in Task 2.
- **The vectors:** Task 6, the count read by command; T5's deferral in Task 5, where it moved (H3).
- **The documents:** Task 7, and the gallery in Task 2.
- **Acceptance** 1 to 6: Tasks 2 to 6's tests and mutants; 7 is Task 9's CI.

## Terms introduced

None. *Slope-damped fractal* and *Slope damping* have their rows; Task 7 marks the second built. `gpu_deferred`,
`prove_slope_damped` and `SLOPE_DAMPED_BOUND` are named only in the code and the vectors' README.
