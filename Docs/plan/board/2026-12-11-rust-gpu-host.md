# A Rust host for the shipped WGSL, through wgpu

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed; the Rust port it waited on lands in [PR #108](https://github.com/HogJonny-AMZN/HogNoise/pull/108), so it is the owner's to decide again
**Cost:** 1 to 2 d (after the Rust port lands; the shader and its bindings exist)
**Verdict:** Good and cheap: Rust programs get the GPU noise from the same `noise.wgsl`, checked against the same tolerance file
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): option C of the Rust port, the owner: *"B and C follow-ups."*

It pays for moving the shaders to `shaders/` at the root
([the layout ADR](../../decisions/ADR-2026-12-11-a-layout-for-ports-in-many-languages.md)'s L2), about 1 d, and decides
how the wheel still carries them under `uv_build`:
[ADR-2026-12-17](../../decisions/ADR-2026-12-17-the-shader-move-waits-for-the-rust-gpu-host.md) moved the trigger here
from [the Metal shaders](2026-12-11-metal-shaders.md).
A module or crate in the Rust workspace that runs `shaders/wgsl/noise.wgsl` through
`wgpu` in Rust, with the uniforms filled from the Rust `NoiseParams`, held to `vectors/tolerance/wgpu.json` against the
hog set as the Python wgpu rung is. Not a port: no new noise code, a second host for the one shader. `wgpu` behind a
feature, so the CPU crate keeps no run-time dependency.
