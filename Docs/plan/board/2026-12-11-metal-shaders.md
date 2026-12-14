# Metal Shading Language from the WGSL, through naga

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** Ready: Pulled forward 2026-12-11 by the owner; nothing built
**Cost:** 1 to 2 d
**Verdict:** Good: the last of the north star's four shader languages, and the GPU fast track's stretch
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): the owner, *"board them all, pull forward C, C#, Metal and OSL, the rest icebox"*

[The GPU fast track](2026-11-01-gpu-fast-track.md) shipped naga's HLSL, GLSL and SPIR-V; Metal was its stretch, and the
README says "there is no Metal file". This emits `noise.metal` with the same pinned naga, compiles it with Apple's `metal`
tool on the macOS runner, and runs it against the hog set within `vectors/tolerance/wgpu.json` on the runner's Apple
Paravirtual device, through a host written from the shaders' README alone, as the other three were. If it starts before
the Rust GPU host, it pays for the shader move (the layout ADR's L2).
