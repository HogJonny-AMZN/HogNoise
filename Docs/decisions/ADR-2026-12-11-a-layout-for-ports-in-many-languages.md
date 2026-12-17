# ADR-2026-12-11: A layout for ports in many languages

**Status:** Accepted 2026-12-12 by the owner's merge of [PR #92](https://github.com/HogJonny-AMZN/HogNoise/pull/92) (`77a522a`, 05:55 UTC), with L1 to L4 as recommended. Proposed 2026-12-11. The owner
asked for it: *"the layout needs to be designed to support more languages"*, then boarded a port per language.
L2's trigger is superseded by [ADR-2026-12-17](ADR-2026-12-17-the-shader-move-waits-for-the-rust-gpu-host.md): the
move waits for the Rust GPU host.

## Context

The layout grew around one language. `vectors/` at the root is already language-neutral, but everything else a port needs
lives inside the Python package: the lookup tables are 2,110 lines of `tables.py`, `NoiseParams`'s fields, defaults, enum
names and refusals exist only in `params.py`, and the WGSL source and naga's translations sit in
`packages/python/hog-noise/src/hog_noise/wgsl/` and `shaders/`. A port in another language would copy all three by hand,
and the vectors catch a wrong number but not a missed default or a refusal that differs. The owner has now pulled forward
ports in Rust, C, C# and OSL, and Metal shaders, with more in the Icebox. LargeWorlds pins
`packages/python/hog-noise` through uv's git source, so that folder must not move.

## Decision

- **L1. A generated, language-neutral `spec/` at the root**, beside `vectors/`: `spec/params.schema.json` (every field of
  `NoiseParams` with its type and default, each enum's member names and values, and each refusal with an example that
  must be refused), `spec/tables/` (the lookup tables as raw little-endian float32 with a manifest, what
  `shaders/tables.f32` is today) and `spec/PORTING.md` (what a port must do to count). Python stays the source of truth:
  a tool in `apps/hog-noise-tools` writes `spec/` from `params.py` and `tables.py`, and the docs check fails when it drifts.
  No port copies from Python by hand.
- **L2. One shader tree at the root, `shaders/`** (`wgsl/noise.wgsl`, `generated/` for naga's output, and a folder per hand
  port such as `osl/`), moved out of the Python package **when the first host outside Python needs it**: the Rust GPU host
  or the Metal shaders, whichever starts first. The Python wheel still carries the shaders: its build copies them in.
- **L3. Each port at `packages/<language>/<name>/`**: `packages/rust/hog-noise/`, `packages/csharp/HogNoise/`, and so on,
  each with its own README, a copy of `LICENSE` and `NOTICE`, and tests that read `spec/` and `vectors/` by a relative
  path. A language's workspace file, where it has one (`Cargo.toml`), sits at the root.
- **L4. CI per language, in two steps.** The first port's checks run as steps in `ci.yml`'s `check` job, inside the two
  checks a merge already waits on. At the third language, each gets its own job and one summary job, `ports`, is added
  to the ruleset once, so a new language never changes the required checks.

The glossary gains **port**: an implementation of HogNoise's noise outside the Python package, held to `spec/` and
`vectors/`. A port is a rendering; it is not a rung.

## Consequences

- A port starts from data, not from reading Python. Its tables and its parameter record are generated or read, and its
  refusals are tested from the schema's examples.
- `spec/` comes before the Rust crate's first increment, about 1 to 1.5 d, so the crate reads it from the start.
- Moving the shaders touches `shaders.yml`, `hosts.yml`, the shaders' README and the Python package's build, about 1 d,
  paid by whichever ticket first needs it.
- LargeWorlds and HogSDF see no change: the pinned path stays, and the wheel's contents are the same.

## Revisit if

- A port needs something from Python that `spec/` cannot express as data (a behaviour, not a value): then `PORTING.md`
  names it, or the schema grows.
- The required checks need a language's own job before the third language, because the `check` job has grown too slow.
