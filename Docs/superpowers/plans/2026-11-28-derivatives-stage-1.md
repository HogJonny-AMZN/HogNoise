# Derivatives, stage 1: the gradient call on the CPU

Where this says board row, board rows, row id, row ids, row file, row files, landed row or landed rows, read ticket, tickets, ticket id, ticket ids, ticket file, ticket files, landed ticket or landed tickets: the board's unit was renamed in 0.13.0, and this record stands as written.

**Status:** Accepted 2026-11-29 by the owner's merge of [PR #70](https://github.com/HogJonny-AMZN/HogNoise/pull/70) (`3bdb19a`, 00:51 UTC), with G1 to G7 as recommended; landed 2026-11-29 in [PR #71](https://github.com/HogJonny-AMZN/HogNoise/pull/71) (`fb08219`, 04:39 UTC). Proposed 2026-11-29. Written from [the spec](../specs/2026-11-28-derivatives-stage-1.md), Accepted
2026-11-28 by the owner's merge of [PR #69](https://github.com/HogJonny-AMZN/HogNoise/pull/69), with S1 to S4 as
recommended. Trial-run before it was proposed: its code is the branch
[`trial/derivatives-stage-1`](https://github.com/HogJonny-AMZN/HogNoise/tree/trial/derivatives-stage-1), one commit
per task (decision G1). The build ticks each step as it lands.
**Board:** [`2026-11-01-derivatives-4d-tileable`](../../plan/board/2026-11-01-derivatives-4d-tileable.md)

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to carry this out task by task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `sample_points_with_gradient` and its `_2d` twin on the numba and numpy rungs, for the six smooth noises with
fractal none, FBm, Billow and Ridged, in 2D and 3D: the values `sample_points` gives, bit for bit, and their gradient
with respect to the caller's coordinates, proven by 64 gradient cases in the vectors.

**Architecture:** each smooth noise gets a gradient twin, `<name>_gradient`, which gives only the derivative; a value is
always the value kernel's own, so no value HogNoise returns today changes (decision G2). `_fractal_with_gradient` and
`fractal2/3_with_gradient` carry the derivative through the octaves by the chain rule, and the transforms' transposes
carry it back to the caller's coordinates. The numba twins are the numpy ones expression for expression, so the two
rungs agree bit for bit. A float64 reference below the numpy rung's drivers, `sample_points_float64`, and a
Richardson-extrapolated central difference of it, `prove_gradient`, prove every gradient case before the generator
writes it. The vectors go to format 2 with a third output, `gradient`.

**Tech stack:** Python 3.11 to 3.13, numpy, numba (the fast rung); pytest through the `pytest` console script
(`uv run pytest`, never `python -m pytest`).

---

## Before you start

- Read the spec and [the design](../../design/2026-11-28-analytic-derivatives.md).
- Read [the project ledger](../../standards/failure-modes-project.md), above all P-14 (never `python -`), P-23 (a plan's
  code is trial-run in task order), P-27 (a changed fact is searched for across `Docs/`) and P-31 (a merge's date is
  read from the merge, in UTC).
- Work in a worktree on a branch from `origin/main`. Commits are signed off (`git commit -s`) with the owner's identity
  and no AI attribution.
- Before every gate run, `uv run ruff format .` and `uv run ruff check --fix .`; revert `vectors/portability.md` if the
  gate re-stamps it; stage named paths only.
- **A gradient case that fails its proof is a finding for the owner,** never a bound widened in this pull request.
  Stop and report it.

## Facts this plan rests on

Read from the code at `bbd06e9` (the merge of [PR #69](https://github.com/HogJonny-AMZN/HogNoise/pull/69)) and
measured on the owner's machine, not assumed. The spec's *Facts* hold; these are what the trial added:

- **Every simplex-type noise is a sum of terms `a^4 (g . d)`**, `a = r - |d|^2` for a lattice vertex's offset `d` and
  gradient `g`, with `r` 0.5 (OpenSimplex2 2D), 2/3 (OpenSimplex2S 2D), 0.6 (OpenSimplex2 3D, classic Simplex) or 0.75
  (OpenSimplex2S 3D). The value kernels compute some `a` incrementally (OpenSimplex2 3D's second lattice, OpenSimplex2S
  3D's flips) or by a formula equal to the radial one (OpenSimplex2 2D's third vertex); each term's derivative is
  `a^3 (a g - 8 (g . d) d)` whichever way `a` was computed. The 2D offsets are unskewed, and their derivative with
  respect to the kernel's input is `I - G2` for every vertex.
- **Which vertices are summed is the value kernel's.** OpenSimplex2S's first two vertices are summed unmasked, even
  where their `a` is negative (`simplex2s`, `opensimplex2s_3`), so their gradient terms are unmasked too; classic
  Simplex sums a term where `t >= 0`, the others where `a > 0`.
- **Classic Simplex has jumps.** Its kernel radius, `sqrt(0.6)`, reaches past the simplex a vertex belongs to, so its
  value is not continuous: classic Simplex FBm's points within a step of a jump are where the proof finds a kink with no
  `abs` in the fractal.
- **The rung evaluates the float32 noise coordinate.** `x = float64(float32(xs) * float32(frequency))`
  (`scalar.sample_3d`, `vectorized.sample_3d`), so the analytic gradient is the gradient at that point. A difference
  taken at the exact `xs * frequency` disagrees with it by the coordinate's rounding: the trial's first probe, which did,
  found 1.3e-5 where the derivation is right to 1e-7.
- **The generator's tests call `generate_hog` 12 times** (`grep -c` at `bbd06e9`) on folders with the real scatter point sets
  (`test_gen_noise_vectors.py`), and several count or name every hog case.

## Files

| File | Responsibility |
| --- | --- |
| Modify `packages/python/hog-noise/src/hog_noise/vectorized.py` | `gradient_refusal`; the twelve `<name>_gradient` twins; the transforms' transposes; `_fractal_with_gradient`; `sample_2d/3d_with_gradient`; `sample_points_float64`; `prove_gradient` and its four numbers |
| Modify `packages/python/hog-noise/src/hog_noise/scalar.py` | The numba twins of every one of those but the reference and the proof, and the parallel drivers |
| Modify `packages/python/hog-noise/src/hog_noise/samplers.py` | `refuse_gradient`, the shape checks, the two calls on every CPU sampler, the binding's hand-off, `warm_up` |
| Modify `packages/python/hog-noise/src/hog_noise/gpu.py` | `GRADIENT_REFUSAL`; both calls refused |
| Modify `packages/python/hog-noise/src/hog_noise/conformance.py` | Format 2, `OUTPUTS`, `TOLERANCE_OUTPUTS`, `load(outputs=)`, `check(gradient=)`, `gradient_rendering` |
| Modify `apps/hog-noise-tools/src/hog_noise_tools/gen_noise_vectors.py` | `GRADIENT_CASES`, `GradientProofError`, the gradient cases proven and written |
| Modify `apps/hog-noise-tools/src/hog_noise_tools/measure_gpu.py` | Loads the tolerance outputs only |
| Create `packages/python/hog-noise/tests/test_gradients.py` | The rungs, the proof and its instrument, the refusals, the calls on every sampler |
| Modify `test_kernels.py`, `test_conformance.py`, `test_gpu.py`; `apps/hog-noise-tools/tests/test_gen_noise_vectors.py`, `test_measure_gpu.py`, `hosts/test_hosts.py` | The driver signatures, format 2 and the gradient output, the hog-only count, the tolerance outputs |
| Modify `vectors/manifest.json`; create `vectors/hog/hog/*.gradient.f32` | Format 2 and the 64 gradient cases |
| Modify `README.md`, `vectors/README.md`, `Docs/glossary.md`, `hog_noise/__init__.py` | The call and its limits, the format, the *Case* and *Hog-only case* rows, the ladder sentence |
| Modify the board row, `Docs/handoffs/CURRENT.md`, the journal | Done includes the documents |

---

Each task takes its files from the trial branch's commit for it: `git checkout <commit> -- <paths>`, then the task's
command, then a commit. The code is read and reviewed there, where it ran (decision G1).

### Task 1: the numpy rung's gradients, the float64 reference and the proof

**Files:** `vectorized.py`; create `tests/test_gradients.py`.

- [x] **Step 1:** take the two files from `dbac88c`. `gradient_refusal` names the feature and the stage of the design
  that adds it, in the order white noise, warp, perturb, cellular, the fractal; the twins follow their value kernels'
  vertices and masks line for line (*Facts*); `prove_gradient` differences `sample_points_float64` at `h` and `h / 2`
  at the rendering's own noise coordinate and extrapolates.
- [x] **Step 2:** `uv run pytest packages/python/hog-noise/tests/test_gradients.py -q -n 0`, with `scalar.py` at
  `main`'s. Expected: 141 passed.
- [x] **Step 3: the mutant.** In `perlin2_gradient`, drop `+ (gb - ga) * dxs` from `dx0`; Step 2's command. Expected:
  the seven 2D Perlin configurations fail the proof. Restore from a copy and compare byte for byte.

### Task 2: the numba rung's gradients, bit for bit with numpy

**Files:** `scalar.py`; `tests/test_gradients.py`, `tests/test_kernels.py`.

- [x] **Step 1:** take the three files from `6102ae7`: the twins, `noise_gradient2/3`, the transposes,
  `fractal2/3_with_gradient`, the parallel drivers; the driver-signature test names the two new drivers.
- [x] **Step 2:** `uv run pytest packages/python/hog-noise/tests/test_gradients.py
  "packages/python/hog-noise/tests/test_kernels.py::test_scalar_and_vectorized_expose_the_same_driver_signatures" -q
  -n 0`. Expected: 270 passed.
- [x] **Step 3: the mutant.** In `scalar._kernel_term3`, make the z component's `8.0` `8.000001`; Step 2's command with
  `-k numba`. Expected: 17 failed, the 3D configurations of the three noises that use the term. Restore from a copy.

### Task 3: the call on every sampler

**Files:** `samplers.py`, `gpu.py`; `tests/test_gradients.py`.

- [x] **Step 1:** take the three files from `2b1c5d2`. The calls refuse before any work, then check the arrays' shapes
  and dtypes, naming them in a `ValueError`. The binding's call fills the numpy rung's gradient and then its own values,
  so its values are its `sample_points`' (decision G3). `warm_up` runs the gradient drivers over every configuration
  that has a gradient.
- [x] **Step 2:** `uv run pytest packages/python/hog-noise/tests -q`. Expected: 686 passed, 30 skipped (the trial had
  no `[gpu]` extra; the wgpu refusal is tested without a device).
- [x] **Step 3: the mutant.** In `FastNoiseLiteSampler.sample_points_with_gradient`, drop the line that writes the
  binding's own values; `-k own_values`. Expected: the binding's FBm 3D test fails (its Billow is the numpy rung's
  either way, so it cannot). Restore from a copy.

### Task 4: the vectors' format 2 and the gradient output

**Files:** `conformance.py`, `measure_gpu.py`, `vectors/manifest.json`; `test_conformance.py`, `test_gpu.py`,
`test_measure_gpu.py`, `hosts/test_hosts.py`.

- [x] **Step 1:** take the eight files from `8f3af61`. The manifest's change is its `format` line alone: the generator
  reads the manifest before it writes one, so it cannot make the step itself. A run judged by a tolerance loads
  `outputs=TOLERANCE_OUTPUTS`, and one that does not, meeting a gradient case, is a `ValueError` saying so (decision
  G5).
- [x] **Step 2:** `uv run hog-noise-vectors --set hog`. Expected: 368 hog cases, and the manifest byte for byte what
  Step 1 wrote.
- [x] **Step 3:** `timeout 900 make check`, unpiped. Expected: 9 of 9, 3,651 passed, 177 skipped.
- [x] **Step 4: the mutant.** In `_case`, make a gradient's width 1 again; `test_conformance.py -k gradient`. Expected:
  4 failed. Restore from a copy.

### Task 5: the 64 gradient cases, proven when generated

**Files:** `gen_noise_vectors.py`; `vectors/manifest.json`, `vectors/hog/hog/`; `test_gen_noise_vectors.py`,
`test_measure_gpu.py`, `test_conformance.py`, `test_kernels.py`.

- [x] **Step 1:** take the generator and the four test files from `a072529`. The cases are library `hog` (decision
  G4); each records its proof in its `source` (decision G6); the generator's tests turn the cases off in an autouse
  fixture and test two of them, and a failed proof, apart (decision G7).
- [x] **Step 2:** `uv run hog-noise-vectors --set hog`. Expected: 432 hog cases, in about 7 s; the manifest and the 64
  files equal `a072529`'s byte for byte.
- [x] **Step 3:** count by command: the manifest's cases by set and output, and the recorded proofs' worst error and
  most points not judged. Expected: hog gradient 64, hog noise 341, hog warp 27, original noise 299, original warp 27;
  worst 4.56e-7; at most 1 point not judged.
- [x] **Step 4:** `timeout 900 make check`, unpiped. Expected: 9 of 9, 3,654 passed, 177 skipped.

### Task 6: the documents

**Files:** `README.md`, `vectors/README.md`, `Docs/glossary.md`, `hog_noise/__init__.py`.

- [x] **Step 1:** take them from `f8f69b3`: the README's *Gradients* section, its features, limits and checks; the
  vectors' format 2, the gradient output and a *Gradient cases* section with the proof's numbers; the glossary's
  *Case* and *Hog-only case* rows; the ladder sentence (the spec's F2).
- [x] **Step 2:** P-27: search `Docs/`, the READMEs and `llms.txt` for the outputs ("noise or warp"), the formats,
  "derivatives", the hog-only count and "every hog case", and fix what the build made untrue. The trial's search also
  found the README's limit "the SPIR-V only through naga, not yet a Vulkan driver", untrue since
  [PR #65](https://github.com/HogJonny-AMZN/HogNoise/pull/65); Step 1's commit fixes it.
- [x] **Step 3:** `timeout 900 make check`, unpiped. Expected: 9 of 9, 3,654 passed, 177 skipped. With
  `uv run --all-extras pytest -q` on a machine with a GPU, 3,686 passed and 145 skipped: the wgpu tests, which load the
  tolerance outputs, run and pass.

### Task 7: the board, the handoff, the journal

- [x] **Step 1:** the row: stage 1 built, this pull request, what ran, and that the merge's date is written on `main`
  after it (P-31, P-11).
- [x] **Step 2:** the handoff's *Last updated*, and the journal. Tick this plan's steps and fill *Built*.

### Task 8: review, then out of draft

- [x] **Step 1:** the `local-review` skill on the diff; its table in the pull request's *Review*.
- [x] **Step 2:** fix every finding below 7 or say why not; re-run the gate.
- [x] **Step 3:** `gh pr ready`, read CI on every leg: `hosts.yml`'s jobs are the first run of the host tests with the
  tolerance outputs (they skip on a machine without the built harnesses). Assess the automated review. The owner
  merges.

## Built

In [PR #71](https://github.com/HogJonny-AMZN/HogNoise/pull/71), on a branch from `3bdb19a` (the plan's merge).

| Task | Commit | What ran |
| --- | --- | --- |
| 1 to 6 | `502bf4f`, `1c4d628`, `e9936fe`, `f20edb7`, `79fef47`, `5e3217d` | The trial's six commits, cherry-picked in order; the tree under `packages/`, `apps/`, `vectors/` and `README.md` byte for byte the trial's head, `f8f69b3` |
| 5 | the branch | `hog-noise-vectors --set hog`: 432 hog cases, and `git diff` empty |
| 6 | the branch | `make check` 9 of 9, 3,654 passed, 177 skipped; with every extra and the RTX 5090, 3,686 passed, 145 skipped |
| 7 | this commit | the row, the handoff, the journal; this plan's ticks |
| 8 | `950a13c` | the deliberate review: two hard findings (a NaN gradient passed the proof; `load`'s filters skipped malformed cases) and, beside them, numpy's rotations disagreeing with numba in the last bit off the vectors' points (ledger P-32); each fixed with a test that failed against the code before it. `make check` 9 of 9, 3,721 passed, 145 skipped (every extra installed); CI 18 of 18 at `33e164b`, the host jobs (HLSL on WARP, SPIR-V on lavapipe, GLSL on llvmpipe) among them, the first run of the host tests with the tolerance outputs |

## The trial

Run 2026-11-28 and 29 on the owner's machine (Windows 11 Pro 10.0.26300, Python 3.13.6, numba from the lock). Each
task's command ran on its commit alone, the later tasks' files absent: Task 1's with `scalar.py` at `main`'s.

| Task | Commit | Result |
| --- | --- | --- |
| 1 | `dbac88c` | 141 passed; the mutant failed 7 |
| 2 | `6102ae7` | 270 passed; the mutant failed 17 |
| 3 | `2b1c5d2` | 292 passed in `test_gradients.py`, 686 passed and 30 skipped in the package; the mutant failed 1 |
| 4 | `8f3af61` | `make check` 9 of 9, 3,651 passed, 177 skipped; regeneration reproduced the manifest byte for byte; the mutant failed 4 |
| 5 | `a072529` | 432 hog cases written in 7 s; `make check` 9 of 9, 3,654 passed, 177 skipped |
| 6 | `f8f69b3` | `make check` 9 of 9, 3,654 passed, 177 skipped; with every extra and the RTX 5090, 3,686 passed, 145 skipped |

**The tests each commit collects** (`pytest --collect-only -q`), against the commit before: 3,529 at `main`, then
+141, +128, +23, +7, +4 and +0, to 3,831. One id leaves, in Task 5: the 48 hog-only test, renamed to count the
value and gradient cases apart.

**How the proof's numbers were measured.** A probe ran the 64 configurations, at 4,096 points with every axis in
±4,096, then on a second, independent sample: 8,192 points, another point seed and another noise seed.

| Difference | Kink threshold | Worst relative error | Most points not judged |
| --- | --- | --- | --- |
| central, `h = 1e-4` in the caller's coordinates (the spec's first value) | n/a | 1.3e-5 (the coordinate's rounding) | n/a |
| Richardson, `h = 1e-5` in noise units | 1e-3 | 2.6e-4 (kinks between `h / 2` and `h`, a third of the threshold) | 7 |
| Richardson, `h = 1e-6` | 1e-5 | 2.5e-6 | 2 |
| **Richardson, `h = 1e-6`** | **1e-6** | **4.7e-7; 1.2e-7 on the second sample** | **3; 2 of 8,192 on the second** |
| Richardson, `h = 1e-7` | 1e-6 | 1.6e-6 (rounding) | 8 |

So: `h = 1e-6`, the kink threshold 1e-6, the bound 2e-6 (four times both samples' worst), and at most 0.25% of a
case's points not judged (10 of 4,096; the spec's 0.1% is 4, one more than the first sample needed). On the vectors'
own points, whose y is within ±256, the worst is 4.56e-7 and no case leaves more than 1 point unjudged.

**What the trial changed:**

- **The proof's numbers**, above: the spec's were trial values and said so. The spec's S2 bullet now carries these.
- **The twins give the derivative alone** (decision G2): the value comes from the value kernel itself, which makes
  "the value is the value" true by construction rather than by a second copy of every value kernel.
- **The generator's tests needed a seam:** with the 64 cases on, each of their 12 runs proves and writes 64 cases
  and every count changes (decision G7). One of them calls `monkeypatch.undo()`, which also undid the fixture; it sets
  the fixture's patch again.
- **`test_measure_gpu`'s `hog_vectors` fixture** replaces `conformance.load` and ignores its arguments, so it loads the
  tolerance outputs itself.
- **The README's SPIR-V limit**, untrue since [PR #65](https://github.com/HogJonny-AMZN/HogNoise/pull/65), found by
  Task 6's search.

## Decisions

| # | Decision | Recommended | Alternative | Why |
| --- | --- | --- | --- | --- |
| G1 | How the plan carries its code | A pushed trial branch, one commit per task, in task order, as [the lavapipe plan](2026-11-27-the-emitted-spirv-on-lavapipe.md)'s L1 | The code inline: 2,806 lines added under `packages/` and `apps/` (`git diff --numstat`) | The code is reviewed where it ran, and each task's result is reproducible from its commit |
| G2 | The kernels' names, and what a twin returns | **`<name>_gradient`, the derivative alone**; a value is always the value kernel's. The fractal and the drivers keep `_with_gradient`, since they return both | The spec's S4, `<name>_with_gradient` twins returning both | **This changes the owner's S4.** S4 named twins that returned both; the trial found that a twin returning the derivative alone makes the value bit for bit by construction, and a name should say what it returns |
| G3 | The binding's values | Its own, written after the numpy rung's gradient | The numpy rung's values with its gradient | The spec's "the value is `sample_points`' on the same rung"; the binding's values differ from numpy's in their last bits |
| G4 | The gradient cases' library and ids | Library `hog`: `hog/hog/<feature>/<point set>/gradient` | `fnl` or `fns` by the noise's origin | No original library has derivatives; naming one would say it does |
| G5 | A tolerance run meeting a gradient case | A `ValueError` naming `outputs=TOLERANCE_OUTPUTS` | Skipping it silently | A silent skip would let a GPU run look complete over cases it never read |
| G6 | Each case's proof | Recorded in its `source.proof` (worst error, points not judged) | Logged only | The manifest then says how close each case came, and a later change that moves it shows in the diff |
| G7 | The generator's tests | An autouse fixture sets `GRADIENT_CASES` to none; two tests run two cases and a failed proof | Every test generates the 64 | Twelve runs of the 64 add minutes and change every count the value-case tests make |

## Not covered

- **The far-coordinate probe** (`Spikes/far_coordinates/probe.py`) loads the hog set whole and would meet the gradient
  cases. It is evidence of 2026-11-21 and is left as it ran; a rerun passes `outputs=TOLERANCE_OUTPUTS`.
- **Speed.** A gradient call costs about two value calls on the numba rung (a value kernel and its twin per octave);
  not benchmarked.
- **Stages 2 to 5 and second derivatives**, as the spec says.

## Self-review against the spec

- **The call** (the spec's *The call*): Task 3, both rungs, the refusals by stage, the shape checks, the binding's
  hand-off (G3), the wgpu refusal.
- **The kernels**: Tasks 1 and 2; the names changed (G2), which the owner decides.
- **The float64 reference**: Task 1, `sample_points_float64` in `vectorized.py` (S3).
- **The vectors**: format 2 (S1) and the output in Task 4; the cases and their proof (S2, the measured numbers) in
  Task 5; the count read by command.
- **The checks that would break**: the hog-only count, `load(outputs=)`, `Tolerance.load`, `measure_gpu`, the wgpu run,
  the host tests and `gradient_rendering`, Tasks 4 and 5.
- **The documents**: Task 6. **Acceptance** 1 to 6: Tasks 1 to 6's commands and mutants, and CI in Task 8.

## Terms introduced

None. *Gradient* (of a case) has its glossary row from the design; Task 6 widens *Case* and *Hog-only case*.
`prove_gradient`, `sample_points_float64` and `GRADIENT_CASES` are named only in the code and the vectors' README.
