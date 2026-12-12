# The port spec: `spec/` written from the Python package, and kept true

**Status:** Accepted 2026-12-12 by the owner's merge of [PR #93](https://github.com/HogJonny-AMZN/HogNoise/pull/93) (`61a99eb`, 06:51 UTC), P1 to P4 as
recommended. Written from [the spec](../specs/2026-12-12-language-neutral-spec.md), accepted in the same merge. The trial was a probe, not a branch (P1, *The
trial*). The build ticks each step as it lands.
**Board:** [`2026-12-11-a-language-neutral-spec`](../../plan/board/2026-12-11-a-language-neutral-spec.md)

**Goal:** `uv run hog-noise-spec` writes `spec/` (the manifest, the parameter schema, the parameter cases, the four
tables) from `hog_noise`; `--check` and a test in the gate keep it current; `spec/PORTING.md` tells a port what to read.

**Who builds it:** the builder session, in its own git worktree, on a branch `feat/port-spec` from `main` after this
plan's merge.

## Before you start

- Read [the spec](../specs/2026-12-12-language-neutral-spec.md) whole: its *Facts*, *What gets built* and *Acceptance*
  are the contract, and this plan does not repeat them. Read `apps/hog-noise-tools/src/hog_noise_tools/emit_shaders.py`
  for the house pattern of a generator (a script, `hog_noise_tools.repo.REPO_ROOT`, whole files or none, a manifest of
  sha256s).
- `uv sync` may fail on the main checkout's `.venv` (VS Code's ruff server holds `.venv\Scripts\ruff.exe`). In a
  worktree, use the worktree's own environment, or set `UV_PROJECT_ENVIRONMENT` to a folder outside the checkout.
- Test first in every task: write the test, run it, see it fail for the reason it names, then the code.

## Files

| File | Change | Its one job |
| --- | --- | --- |
| `.gitattributes` | change | `spec/**/*.json text eol=lf` (spec S9) |
| `apps/hog-noise-tools/src/hog_noise_tools/gen_spec.py` | new | build, write and check `spec/` |
| `apps/hog-noise-tools/pyproject.toml` | change | `hog-noise-spec = "hog_noise_tools.gen_spec:main"` under `[project.scripts]` |
| `Makefile` | change | `spec:` runs `uv run hog-noise-spec`; listed in `help` |
| `apps/hog-noise-tools/tests/test_gen_spec.py` | new | every acceptance item, against the committed files |
| `spec/` (seven generated files; *eight* before the build counted them) | new | written by the tool, never by hand |
| `spec/PORTING.md` | new | hand-written, per the spec's *`PORTING.md`* |
| `NOTICE`, `vectors/README.md`, `README.md`, `Docs/README.md` | change | per the spec's *The documents* |

**Names every task uses**, in `gen_spec.py`:

- `SPEC_DIR = REPO_ROOT / "spec"`; `HAND_WRITTEN = frozenset({"PORTING.md"})`; `MANIFEST = "manifest.json"`.
- `TABLES`: the four names in `binding_table()`'s order, `("gradients_2d", "gradients_3d", "rand_vecs_2d", "rand_vecs_3d")`,
  each mapped to its array in `hog_noise.tables`.
- `Case`: a frozen dataclass, `id: str`, `input: dict`, `kind: str | None` (`None` for accepted, else `"invalid"` or
  `"unsupported"`), `field: str | None`, `nonfinite: tuple[str, ...] = ()`. `ACCEPTED` and `REFUSED`: tuples of `Case`.
- `SpecError(Exception)`: the generator refuses, with nothing written.
- `build() -> dict[str, bytes]`: every generated file by its posix path under `spec/`, the manifest included.
- `check(spec_dir: Path) -> list[str]`: one line per problem, empty when current.
- `write(spec_dir: Path, files: dict[str, bytes]) -> None`; `main(argv: list[str] | None = None) -> int`.

## Tasks

### Task 1: the tables, the manifest, `--check`, and the line endings

Answers the spec's *`tables/` and `manifest.json`*, *Kept true*, S6 and S9; acceptance 1, 2, 6, 7.

- [x] Tests first, in `test_gen_spec.py`: `build()` twice gives equal bytes; each table file's bytes equal its array's
  `astype("<f4").tobytes()`; the four in `binding_order` equal `hog_noise/shaders/tables.f32`'s bytes; every sha256 in
  the manifest is its file's; `check()` on a `tmp_path` copy reports, naming the file, one byte changed in a table, a
  deleted file, a stray `extra.json`, and a directory where a file should be (unreadable is not missing: the line says
  which); `check()` on an untouched copy is empty. Run: `uv run pytest apps/hog-noise-tools/tests/test_gen_spec.py`;
  they fail on the missing module.
- [x] `.gitattributes`: the S9 line beside the shaders' block, with a one-line comment.
- [x] `gen_spec.py` with `TABLES`, `build()` (tables and manifest only for now), `check()`, `write()` (every file to a
  temporary name in the same folder, then `os.replace`, the manifest last, as `emit_shaders.install` does) and
  `main()` (no option: write; `--check`: check, print each problem, exit 1 if any). The script line and the Makefile
  target.
- [x] `uv run hog-noise-spec` writes `spec/`; `uv run hog-noise-spec --check` prints nothing and exits 0; the tests pass.

### Task 2: `params.schema.json`

Answers the spec's *`params.schema.json`*; acceptance 5.

- [x] Tests first: the schema's `properties` keys are `dataclasses.fields(NoiseParams)` in order; each `default` equals
  `NoiseParams().to_dict()`'s value; each enum field is a `$ref` into `$defs`; each of the eight enums' `x-values`
  equals `{m.name: m.value}` and its `enum` lists the names in value order; `x-aliases` equals the `*_NAMES` dict
  (alias to member name) where one exists; `slope_damping` has `minimum: 0`; every field has a non-empty `description`;
  `additionalProperties` is false.
- [x] Build it in `build()`. Descriptions come from the `:param <name>:` entries of `NoiseParams.__doc__`, joined onto
  one line; a field with no entry is a `SpecError` naming it, so a new field without a docstring line cannot ship.
- [x] `uv run hog-noise-spec`, then the tests pass and `--check` exits 0.

### Task 3: `params.cases.json`

Answers the spec's *`params.cases.json`*, S3, S4 and S7; acceptance 3 and 4.

- [x] Tests first, reading the **committed** file: for each accepted case, `NoiseParams.from_dict(input)` (non-finite
  strings decoded first) gives `to_dict() == normalised` and the six `derived` values; for each refused case,
  `ValueError` for `invalid` and `NotImplementedError` for `unsupported`, and no other exception; every member of the
  seven field enums appears in some `normalised`, every `Transform3D` member in some `derived`; every refusal the
  spec's *Facts* lists appears once. And on the generator: a `Case` whose expected kind is wrong (monkeypatched)
  makes `build()` raise `SpecError` naming its `id`, and `main()` exits 1 with nothing in `spec/` changed.
- [x] `ACCEPTED` and `REFUSED` in `gen_spec.py`. The probe's 14 and 14 are the core (*The trial* lists their ids and
  inputs); add one accepted case per enum member not yet covered, at its field with the rest default, so acceptance 4
  holds. `kernel_args` written with enums as their integers, as `kernel_args()` gives them.
- [x] Build it in `build()`: run each input through `from_dict`, compare the outcome with the case's `kind` and refuse
  on a mismatch before anything is written.
- [x] `uv run hog-noise-spec`, then the tests pass and `--check` exits 0.

### Task 4: the drift test

Answers *Kept true* and S5; acceptance 8's half that is the gate.

- [x] `test_committed_spec_is_current`: `check(SPEC_DIR) == []`. Show it bites once, by hand: change a default in
  `params.py` (say `gain = 0.6`), run `uv run pytest apps/hog-noise-tools/tests/test_gen_spec.py -k current`, see it
  fail naming `params.schema.json` and `params.cases.json`; revert. Paste the failing line into the pull request.

### Task 5: `PORTING.md` and the documents

Answers the spec's *`PORTING.md`* and *The documents*, S8.

- [x] `spec/PORTING.md`, about a page, with exactly the six parts the spec lists, each linking its source (the glossary,
  `vectors/README.md`, `scalar.py`, the layout ADR, `NOTICE`). No numeric rule that is not a link to the code.
- [x] `NOTICE`, `vectors/README.md`, `README.md` and `Docs/README.md` as the spec says.
- [x] `uv run python tools/check.py --only docs` passes.

### Task 6: close-out

- [ ] `make check`, unpiped: every stage passes. CI green on both required legs. *(not done: the gate passed at be763ec; CI runs on this commit's push and the pull request's Verified reads it)*
- [x] This plan's steps ticked, each with what it ran; *Built* filled in; the spec amended with anything the build found.
- [x] The ticket's `State` says landed, naming the pull request; the handoff's ports row says the port spec landed and
  the Rust plan is next; the journal.
- [ ] Open the pull request with [review-and-pr](../../../.agents/skills/review-and-pr/SKILL.md). It adds a tool, so
  `tools/review_policy.py tier` will likely say `significant`: Copilot, then the deliberate review if it refuses. *(not done: opened as a draft, PR #95; the significant tier's review comes before it is marked ready)*
- [ ] Message the coordinator session with the pull request's link. The builder does not merge. *(not done: after the review, with CI green)*

## Built

Built on `feat/port-spec` from `61a99eb`, by the builder session, each test seen to fail before its code.

- **Task 1.** The 15 tests failed on the missing module (`ImportError` at collection), then passed. `uv run
  hog-noise-spec` wrote 5 files; `--check` exited 0. The tests set `SPEC_DIR` with `monkeypatch` rather than
  giving `main()` a folder option the plan does not have.
- **Task 2.** The schema tests failed on the missing file and the docstring refusal did not raise; then 22 passed.
  **Two differences from the plan.** The spec asks for `properties` in the dataclass's order and for every JSON
  file with `sort_keys=True`, which sorts them; the order is kept as `x-field-order`, an annotation beside
  `properties` (a two-way door, in the pull request's *Decisions*). And on its first run the docstring rule refused
  the build: `NoiseParams` had no `:param` entry for `perturb_lacunarity` or `perturb_gain`, so the two entries were
  added to `params.py`'s docstring, no behaviour changed. A `--check` that crashed on a refusal was found the same
  run; its test failed first, then `main()` reported it and exited 1.
- **Task 3.** Six tests failed (no file, no `Case`, no `REFUSED`), then 28 passed. The 15 core accepted cases are
  the trial's 14 and `transform_xy`, which the `Transform3D` coverage needs; 26 more are written by `_coverage()`,
  one per enum member no core case has, at its enum's first field: 41 accepted. 15 refused: the trial's 14 and
  `enum_alias_not_a_name` (`"simplex"`, an alias `from_dict` refuses since it reads member names only).
- **Task 4.** `test_committed_spec_is_current` passed on the tree; with `gain: float = 0.6` in `params.py` it failed:
  `AssertionError: spec/ is out of date ... Left contains 3 more items, first extra item: 'params.schema.json:
  differs from what hog-noise-spec writes'`, and `--check` named `params.schema.json`, `params.cases.json` and
  `manifest.json`. Reverted; `--check` exits 0.
- **Task 5.** `spec/PORTING.md` in the six parts, each linking its source; `NOTICE` names `hog_noise/tables.py` and
  `spec/tables/` under FastNoiseLite; the vectors' README, the root README's *How it's checked* and the docs map link
  `PORTING.md`. The docs stage read every new link without a finding; its one finding, `journal-branch`, was this
  branch's missing session file, which the close-out commits.
- **Task 6.** The first full gate, at `3f0ed34`, failed two tests the branch broke: the `make spec` help line had a
  `;`, which `make help`'s test refuses, and the package's `NOTICE` copy had not followed the root's. Fixed; at
  `be763ec`, on a clean tree, `5862 passed, 504 skipped` and `All 9 stages passed`. [PR #95](https://github.com/HogJonny-AMZN/HogNoise/pull/95)
  opened as a draft, then the ticket marked landed in it. The spec is amended in one place, its schema section: sorted
  keys against the fields' order, settled by `x-field-order` (task 2).
- **The deliberate review** (lowest metric 5/10, error handling) found the write and listing failures untested: a
  failed `write()` escaped as a traceback and a part-way replace did not say what it had replaced. Each fix's test
  failed first: `write()` now raises `SpecError` ("nothing written", no temporary file left) when staging fails and
  `PartialWrite` naming the files replaced when a replace fails, as `emit_shaders.install` does; `check()` says once
  when `spec/` is a file and reports a folder it cannot list; every file written is logged with its size. Two guards
  got negative controls, each seen to fail with its guard taken out; two acceptance tests were tightened (a deleted
  `params.cases.json` alone; each *Facts* refusal by its id); **record case** got its glossary row; acceptance 1's
  count is seven generated files, amended in the spec. 37 tests.

## The trial

Run on 2026-12-12 against `77a522a`, as probes, not as a trial branch (P1):

- **The cases, through Python:** a scratch script ran `from_dict` on the 14 accepted inputs (`defaults`,
  `octaves_zero` 0, `octaves_negative` -3, `perturb_octaves_zero` 0, `int_in_float_field` `frequency: 1`,
  `seed_past_int32_up` 2^31, `seed_past_int32_down` -2^31-1, `gain_negative` -0.5 with FBM and 5 octaves,
  `transform_os2s`, `transform_perlin`, `transform_xz`, `warp_progressive` BASIC_GRID, `warp_independent`
  OPEN_SIMPLEX2_REDUCED, `slope_damped` with `slope_damping` 0) and the 14 refused (`unknown_field`, `enum_bad_name`,
  `enum_as_int`, `bool_for_int`, `string_for_number`, `float_for_int`, `slope_damping_negative`, `_nan`, `_inf`,
  `lookup_cellular`, `sd_white`, `sd_warp`, `sd_perturb`, `sd_cellular`). Every outcome was the one the spec says;
  every `kernel_args` float survived `json.dumps` and `json.loads` exactly; `json.dumps(nan)` writes `NaN`, which is
  why S4 exists. Octaves 0 and -3 normalise to 1, giving `fractal_bounding` 1.0; the defaults give
  0.5714285714285714.
- **A top-level `spec/` and the docs check:** a scratch `spec/PORTING.md` was read by the docs check (it found a
  planted broken link), so `PORTING.md`'s links are checked like any document's. The same run refused the spec's new
  term until it had a glossary row, which is why **port spec** lands with the spec.
- **Line endings:** `.gitattributes` has `*.json text`, which checks out CRLF on Windows; the shaders use `eol=lf` for
  the same reason (S9).
- **Not run:** the generator itself, `--check` and the tests: they do not exist yet. The build is their first run.

## Decisions

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| P1 | The trial | Probes of every assumption the plan rests on, not a trial branch | The owner splits the work: the coordinator plans, the builder builds; a full trial would be the build done twice. What the plan cannot know without code, the build's first run of each task shows | A trial branch, as the slope-damped fractal's plan had; a day of building before the build |
| P2 | Where the tool lives | `hog_noise_tools.gen_spec`, script `hog-noise-spec` | Beside the other generators, with `REPO_ROOT` | A module in `tools/`, which is the template's |
| P3 | Where the tests live | `apps/hog-noise-tools/tests/test_gen_spec.py`, in the gate's tests stage | `testpaths` already collects `apps/*/tests`; both required CI legs run it | A test in `packages/python/hog-noise/tests`, which should not know about `spec/` |
| P4 | Writing | Each file to a temporary name and `os.replace`, the manifest last; any `SpecError` before the first write | `emit_shaders`' pattern; a half-written `spec/` fails `--check` loudly rather than passing | Write in place |

## Not covered

- Moving `shaders/` (the ADR's L2) and any port: their own tickets.
- A JSON Schema validator run over the schema: the spec's *Not in this*.

## Terms introduced

None beyond the spec's **port spec**, which lands with the spec.
