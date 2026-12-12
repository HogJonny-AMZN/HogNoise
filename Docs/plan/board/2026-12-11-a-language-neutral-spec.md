# A language-neutral spec beside the vectors: the parameter schema and the tables

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** Landed 2026-12-12 in [PR #95](https://github.com/HogJonny-AMZN/HogNoise/pull/95): `spec/` written from `hog_noise` by `hog-noise-spec`, its drift failing the gate's tests stage (the spec's S5, not the docs stage this row first said), built from [the plan](../../superpowers/plans/2026-12-12-language-neutral-spec.md) on [the spec](../../superpowers/specs/2026-12-12-language-neutral-spec.md), both Accepted in [PR #93](https://github.com/HogJonny-AMZN/HogNoise/pull/93)
**Cost:** 1 to 1.5 d
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): the owner, *"the layout needs to be designed to support more languages"*

`spec/params.schema.json` (`NoiseParams`'s fields, defaults, enum names and values, and each refusal with an example),
`spec/tables/` (the lookup tables as raw float32 with a manifest) and `spec/PORTING.md`, written by a tool in
`apps/hog-noise-tools` from `params.py` and `tables.py`, with a drift check in the docs stage. Every port reads it:
[Rust](2026-12-11-rust-port.md), [C#](2026-12-11-a-csharp-port.md), [OSL](2026-12-11-an-osl-port.md) and the rest.
