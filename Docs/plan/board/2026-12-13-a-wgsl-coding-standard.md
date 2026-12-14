# A WGSL coding standard: the hand-written shader source's rules, out of the GPU spec

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** Landed 2026-12-13: [wgsl.md](../../standards/wgsl.md) in [PR #109](https://github.com/HogJonny-AMZN/HogNoise/pull/109), pulled forward by the owner, *"write the wgsl.md standard"*
**Cost:** 0.25 d
**Verdict:** Good: `wgsl/noise.wgsl` is 2,000 lines written by hand, and its conventions live only in the GPU port's spec
**Raised:** [the session journal, 2026-12-13](../../journal/2026-12/2026-12-13-HogJonny-AMZN-0652.md): the owner, *"what's the equivelant for all of the other supported languages?"*, then *"board wgsl.md too"*

Of HogNoise's shader languages, only WGSL is written by hand: HLSL, GLSL and SPIR-V are naga's output and never edited,
and Metal will be the same. `Docs/standards/wgsl.md` would take the WGSL rules out of
[the GPU port's spec](../../superpowers/specs/2026-11-14-gpu-port.md) and put them beside `python.md` and
[`rust.md`](../../standards/rust.md):

- the file's header comment;
- a `scalar.py: <name>` comment above each ported function;
- float32 throughout, and `i32` wrapping where `scalar.py` uses `_wrap32`;
- naga's validation as the linter, since WGSL has no official formatter;
- what is held by the vectors' tolerance file rather than bit for bit.

The other languages' standards are written with their ports' specs: C#, C and OSL.
