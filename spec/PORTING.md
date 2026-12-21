# Porting HogNoise

What a port reads, what it must do to count as one, and where it lives. Everything in this folder but this page is
written by `uv run hog-noise-spec` from the Python package; do not edit it by hand.

## What counts as a port

A **port** is an implementation of HogNoise's noise outside the Python package, held to this folder and to
`vectors/` ([the glossary](../Docs/glossary.md)). It is a rendering of the same noise, not a new rung of the Python
package, so it is right when it gives the vectors' numbers, and not otherwise.

## The reading order

1. **This folder.** [`manifest.json`](manifest.json) lists every file with its sha256 and describes the four tables;
   [`params.schema.json`](params.schema.json) is the parameter record as a JSON Schema, with each enum's names,
   integer values and aliases; [`params.cases.json`](params.cases.json) holds the record cases (the glossary's word): what
   Python does with a list of records, accepted or refused; [`tables/`](tables/) holds the lookup tables as raw little-endian float32.
2. **[The vectors' README](../vectors/README.md)**: the cases, their points and parameters, the stored values, and
   how a result is compared.
3. **[`scalar.py`](../packages/python/hog-noise/src/hog_noise/scalar.py)**, the reference for how each kernel
   computes: its constants, its hashes and its order of operations. This page states none of them; the code is the
   only statement of them.

## The contracts

- A **CPU port** gives the hog cases in `vectors/` bit for bit.
- A **GPU port** meets its rendering's [tolerance file](../vectors/tolerance/), as
  [`wgpu.json`](../vectors/tolerance/wgpu.json) holds the WGSL shader; how a bound is read is in
  [the vectors' README](../vectors/README.md#tolerance-files).

## What a port's tests cover

- Every file `manifest.json` lists hashes to its sha256 there, so the port reads what was written.
- In every record case, accepted or refused, an input field listed in `nonfinite` holds `"NaN"`, `"Infinity"` or
  `"-Infinity"` as a string; decode it before building the record.
- Every `accepted` record case builds a record whose fields equal `normalised` and whose derived values equal
  `derived`, `kernel_args` in its order.
- Every `refused` record case is refused with the port's equivalent of its `kind`: `invalid` for Python's
  `ValueError`, `unsupported` for its `NotImplementedError`. The two are never confused; the message is the port's
  own.
- The hog cases in `vectors/`, against the contract above.

## Where a port lives, and its CI

Each port sits at `packages/<language>/<name>/` with its own README, a copy of `LICENSE` and `NOTICE`, and tests that
read this folder and `vectors/` by a relative path; its checks join CI as [the layout ADR](../Docs/decisions/ADR-2026-12-11-a-layout-for-ports-in-many-languages.md)
says (its L3 and L4).

## The ports

- **Rust**, [`packages/rust/hog-noise`](../packages/rust/hog-noise/README.md), the first: a CPU port, held to the hog
  cases bit for bit. Its `tests/pending.rs` lists what it has not ported yet.
- **C#**, [`packages/csharp/HogNoise`](../packages/csharp/HogNoise/README.md), for Unity and Godot: a pure C# library,
  held to the hog cases bit for bit on .NET 8, built in three increments. Its `tests/Pending.cs` lists what it has not
  ported yet.

## The licence

The tables are FastNoiseLite's, under the MIT licence, as [`NOTICE`](../NOTICE) says; a port that carries them carries
that notice.
