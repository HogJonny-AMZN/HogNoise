# Spec: the port spec, a language-neutral `spec/` beside the vectors

**Status:** Accepted 2026-12-12 by the owner's merge of [PR #93](https://github.com/HogJonny-AMZN/HogNoise/pull/93) (`61a99eb`, 06:51 UTC), S1 to S9 as
recommended. Written from [the layout ADR](../../decisions/ADR-2026-12-11-a-layout-for-ports-in-many-languages.md),
Accepted 2026-12-12 by the owner's merge of [PR #92](https://github.com/HogJonny-AMZN/HogNoise/pull/92), its L1.
**Board:** [`2026-12-11-a-language-neutral-spec`](../../plan/board/2026-12-11-a-language-neutral-spec.md)

What gets built, exactly enough that a plan is a list of tasks and a reviewer can check the result against this page.
The ADR says why; this page says what the files hold and how they stay true.

## Facts this rests on

Read from the code at `77a522a`:

- **`NoiseParams`** (`hog_noise/params.py`) is a frozen dataclass of 25 fields, each with a default. Its
  `__post_init__` **normalises** (`octaves` and `perturb_octaves` to `max(1, int(v))`, `seed` to `int(v)`, each enum
  field to its enum) and **refuses**: `slope_damping` not finite or below 0 (`ValueError`); `cellular_lookup_type`
  `CELLULAR` (`ValueError`); and, under `FractalType.SLOPE_DAMPED`, `slope_damped_refusal`'s four cases in its order:
  white noise (`ValueError`), a domain warp, a perturb, cellular noise (each `NotImplementedError`).
- **`NoiseParams.from_dict`** reads the manifest's form and refuses, with `ValueError`: an unknown key; an enum value
  that is not a member *name*; a `bool`, or anything not an `int` or `float`, for a number; a non-`int` for an
  integer field. A float field takes an `int` and keeps it as a float.
- **Derived values** every kernel reads, computed from a record: `fractal_bounding` (float64, from `gain` and
  `octaves`), `transform_3d` and `warp_transform_3d` (a `Transform3D`, which is not a field), `noise_fractal_type`,
  `warp_fractal` (0, 1 or 2), and `kernel_args()`, the 28 positional scalars in the kernels' one order, with
  `domain_warp_amp` already scaled by `fractal_bounding`.
- **Seven enums are fields' types** (`NoiseType`, `FractalType`, `Rotation3D`, `DomainWarpType`, `PerturbType`,
  `CellularDistance`, `CellularReturn`) and one is derived (`Transform3D`). Their integer values are FastNoiseLite's or
  FastNoiseSIMD's, and the shaders' uniforms use them. Caller-facing aliases (`"simplex"`, `"cubic"`) are in the
  `*_NAMES` dicts.
- **The tables** (`hog_noise/tables.py`) are four float32 arrays transcribed from FastNoiseLite.h's `Lookup<float>`:
  `GRADIENTS_2D` (256), `GRADIENTS_3D` (256), `RAND_VECS_2D` (512), `RAND_VECS_3D` (1024). `binding_table()`
  concatenates them in that order into the 2,048 float32 that the emitter writes as `hog_noise/shaders/tables.f32`.
- **The pattern for generated files** is `hog-noise-emit-shaders` and `hog-noise-vectors` in `apps/hog-noise-tools`:
  a script per tool, the repository found by `hog_noise_tools.repo`, files written whole or not at all, every file
  hashed with sha256 in a manifest.
- **`spec`** already names a document type in this repository (`Docs/superpowers/specs/`).

## What gets built

### The files

```text
spec/
  PORTING.md                  hand-written: what a port must do to count, and the reading order
  manifest.json               generated: format, every generated file's sha256, the tables' shapes
  params.schema.json          generated: NoiseParams as a JSON Schema (2020-12), with the enums
  params.cases.json           generated: records and what Python does with each
  tables/gradients_2d.f32     generated: raw little-endian float32, no header
  tables/gradients_3d.f32
  tables/rand_vecs_2d.f32
  tables/rand_vecs_3d.f32
```

Every generated file is written by one command, `uv run hog-noise-spec` (also `make spec`), from `hog_noise` as it is
installed. Text is UTF-8, LF, JSON with `indent=2` and `sort_keys=True` and a final newline, so a run on Windows and a
run on Linux write the same bytes. `.gitattributes` gives `spec/**/*.json` `text eol=lf` (S9): its `*.json text` rule
alone would check them out CRLF on Windows, and `--check` there would see drift that is not there.

### `params.schema.json`

A JSON Schema, draft 2020-12, that a NoiseParams record in the manifest's form (`NoiseParams.to_dict`) validates
against:

- `type: object`, `additionalProperties: false`, every field in `properties` in the dataclass's order, none
  `required` (a missing field takes its default, as `from_dict` does).
- Each field: `type` (`integer` for an `int` default, `number` for a `float`, `string` for an enum), `default` (the
  manifest's form: an enum by member name), and `description`, taken from the field's `:param` entry in the
  `NoiseParams` docstring. An enum field is a `$ref` to its enum under `$defs`.
- *Amended by the build, 2026-12-12:* the file is written with sorted keys like every other, which puts `properties`
  in name order; the dataclass's order is the list `x-field-order` beside it, an annotation JSON Schema ignores.
- `slope_damping` carries `minimum: 0`. That is the only rule JSON Schema can say; the rest are in the cases.
- `$defs` holds the eight enums, `Transform3D` included. Each: `type: string`, `enum` (member names in value order),
  and two annotations JSON Schema ignores: `x-values` (name to integer) and `x-aliases` (alias to member name, from
  the `*_NAMES` dict, where the enum has one).

### `params.cases.json`

What Python does with each of a fixed list of inputs, so a port tests its own record against Python's behaviour
without reading Python:

- **`accepted`**: each entry has `id`, `input` (the dict given to `from_dict`), `normalised` (`to_dict()` of the
  result) and `derived`: `fractal_bounding`, `transform_3d` and `warp_transform_3d` (member names),
  `noise_fractal_type` (a member name), `warp_fractal`, and `kernel_args` (the list, in order, enums as their
  integers).
- **`refused`**: each entry has `id`, `input`, `kind` and `field`. `kind` is `invalid` where Python raises
  `ValueError` and `unsupported` where it raises `NotImplementedError`; a port raises its language's equivalent of
  each, and the two must not be confused. `field` names the field the refusal is about, or is `null` (an unknown
  key). The message is Python's and is not part of the contract.
- **Non-finite numbers**: JSON has none, so an input that needs one writes the string `"NaN"`, `"Infinity"` or
  `"-Infinity"` and lists the field in the entry's `nonfinite`. A port decodes those fields before it builds the
  record.
- Floats are written by Python's `json`, the shortest text that reads back as the same float64, so `fractal_bounding`
  and the float `kernel_args` are exact.

The inputs are a list in the generator, chosen so that: every member of every field's enum is accepted at least once;
each normalisation shows (`octaves` 0 and -3, `perturb_octaves` 0, an `int` in a float field, a seed past int32 both
ways); each `Transform3D` and each `warp_fractal` is derived at least once; a negative `gain` reaches
`fractal_bounding`; and every refusal in *Facts* appears once, `slope_damping`'s three ways (-1, NaN, Infinity). An
input whose outcome is not the one the list expects stops the generator, naming the `id`, rather than writing a case
that says something different.

### `tables/` and `manifest.json`

- Each table file is its array's bytes as `<f4`, in the array's order: `gradients_2d.f32` 256 floats (128 `x, y`
  pairs), `gradients_3d.f32` 256 (64 `x, y, z, 0` quadruples), `rand_vecs_2d.f32` 512 (256 `x, y` pairs),
  `rand_vecs_3d.f32` 1024 (256 `x, y, z, 0` quadruples).
- `manifest.json`: `format` 1; `files`, every generated file but the manifest by its path under `spec/`, with its
  sha256 hex; `tables`, each by name with `file`, `count`, `layout` (the words above) and `source`
  (`FastNoiseLite.h Lookup<float>`); `binding_order`, the four names in `binding_table()`'s order.

### Kept true

- `uv run hog-noise-spec --check` writes nothing and exits 1, naming each file, when a generated file differs from
  what the run would write, is missing, or a file in `spec/` is neither generated nor `PORTING.md`. It exits 0 when
  all is current.
- A test in `apps/hog-noise-tools/tests/` runs the check, so the gate's tests stage, and with it CI's `ubuntu-latest`
  and `windows-latest`, fail on drift (S5).
- A test holds `hog_noise/shaders/tables.f32` byte for byte to the four table files in `binding_order`, so the two
  copies of the tables cannot part.

### `PORTING.md`

Hand-written, about a page: what counts as a port (the glossary's word); the reading order (`spec/`, then
`vectors/README.md`, then `hog_noise/scalar.py` as the reference for each kernel); the contracts (a CPU port matches
the hog set bit for bit; a GPU port meets a tolerance file); what a port's tests must cover (the manifest's sha256s,
every accepted case's `normalised` and `derived`, every refused case's `kind`, the hog set); where a port lives and
how its CI runs (the ADR's L3 and L4); and the licence: the tables are FastNoiseLite's, under MIT, as `NOTICE` says.
It states no numeric rule the code does not: for how each kernel computes, it points at `scalar.py`.

### The documents

- **The glossary**: **port spec** is added with this spec, since the docs check refuses a term used before its row.
  The build changes nothing there.
- **`NOTICE`** names `spec/tables/` beside `tables.py` under FastNoiseLite.
- **`vectors/README.md`** and the root `README.md` link `spec/PORTING.md` where they say a port can check itself;
  **`Docs/README.md`** maps "write a port" to it.

## Acceptance

1. `uv run hog-noise-spec` from a clean checkout writes the seven generated files (*amended by the build*: the
   listing above has eight with the hand-written `PORTING.md`); a second run leaves every byte as
   it was.
2. `uv run hog-noise-spec --check` exits 0 on the committed files, and exits 1, naming the file, after: one byte of a
   table changed; `params.cases.json` deleted; a stray `spec/extra.json` added.
3. For every `accepted` case, `NoiseParams.from_dict(input)` gives a record whose `to_dict()` equals `normalised` and
   whose derived values equal `derived`; for every `refused` case it raises `ValueError` for `invalid` and
   `NotImplementedError` for `unsupported`. (A test reads the committed file, so it checks the file, not the
   generator's memory.)
4. Every member of the seven field enums appears in some accepted case's `normalised`; every member of `Transform3D`
   in some `derived`; each refusal in *Facts* in some refused case.
5. The schema's `properties` are the dataclass's fields in order, with their defaults in the manifest's form; every
   enum's `x-values` equals the Python enum.
6. The four table files equal `tables.py`'s arrays, and in `binding_order` equal `shaders/tables.f32` byte for byte.
7. Every sha256 in `manifest.json` is its file's.
8. `make check` passes, and CI on both required legs.

## Not in this

- **Moving the shaders** (the ADR's L2): `shaders/tables.f32` stays where the emitter writes it, held to `spec/tables/`
  by a test.
- **Any port.** The Rust crate is its own ticket and reads this from its first commit.
- **A JSON Schema validator** as a dependency: the schema's shape is held by acceptance 5, not by validating with a
  library.
- **Kernel constants** (the hash primes, the noise's own constants): code, not data. Each port carries them in code
  from `scalar.py`, and the vectors check them.

## Decisions

Two-way doors, recommended; accepted with the merge unless the owner says otherwise.

| # | Decision | Recommendation | Why | The alternative |
| --- | --- | --- | --- | --- |
| S1 | The word | Keep the ADR's folder name `spec/`; the glossary calls its contents the **port spec** | The ADR fixed the path; a two-word term keeps "spec" the document type unambiguous | Rename the folder (`contract/`), which takes a superseding ADR |
| S2 | One file or two for the record | Two: `params.schema.json` a real JSON Schema, `params.cases.json` the behaviour | Cross-field refusals and derived values are not JSON Schema; a real schema lets any language's validator read the shape | One file, as the ADR's sentence has it, with the cases inside a schema it is not |
| S3 | What a refused case pins | The `kind` (`invalid` or `unsupported`) and the `field`, not the message | Messages are Python's prose; a port words its own | Pin the messages, which every port would then copy |
| S4 | Non-finite inputs | Strings, listed in `nonfinite` | Standard JSON has no NaN, and Python's `json` would write a token other parsers refuse | Leave NaN out, and lose the case that refuses it |
| S5 | Where drift fails | A test in the gate's tests stage, which runs the `--check` | The docs stage is the template's (`tools/check_docs.py`, managed); a test is this project's and runs in both required legs. This refines L1's "the docs check fails" to "the gate fails" | A project hook into the docs stage, which the template does not offer |
| S6 | The tables' form | One file per table, plus `binding_order` | A CPU port indexes each table by name; a GPU host concatenates them in the stated order | One concatenated file, as `shaders/tables.f32`; a CPU port would split it by hand |
| S7 | The cases' inputs | A fixed list in the generator, every outcome asserted before writing | A case file that only records what happened would record a regression as the truth | Random inputs; not reviewable |
| S8 | `PORTING.md` | Hand-written, and it states no numeric rule the code does not | A summary of `scalar.py`'s arithmetic would be a second version of it, wrong somewhere | Generate it, which no tool can do for prose |
| S9 | Line endings | `spec/**/*.json text eol=lf` in `.gitattributes`, as the shaders have | A port hashing the files on Windows gets the manifest's sha256, and `--check` sees no false drift | Normalise CRLF when comparing and hashing, as `shaders.sha256` does; every port would have to do the same |

## Open risks

- **The cases miss a behaviour a port gets wrong.** The vectors still catch it in the numbers; a missed refusal is
  found when a port accepts something Python refuses, and becomes a case.
- **`from_dict` and the constructor differ.** The cases go through `from_dict`, the manifest's path. A port that
  mirrors the constructor's positional form is still held by the same cases through its own reader.

## Cost

1 to 1.5 d, as the ticket says: the generator and its check about half a day, the cases list and their tests about
half a day, `PORTING.md` and the documents the rest.

## Terms introduced

- **Port spec**: the generated files under `spec/` (`manifest.json`, `params.schema.json`, `params.cases.json`,
  `tables/`) with the hand-written `PORTING.md`, which every port reads. Its glossary row lands with this spec.
