# OSL: a hand port for offline renderers

**Section:** next
**Owner:** @HogJonny-AMZN
**State:** Ready: Pulled forward 2026-12-11 by the owner; the spec it waited on lands in [PR #95](https://github.com/HogJonny-AMZN/HogNoise/pull/95), so it starts when that merges and its own spec and plan are written
**Cost:** 3 to 5 d
**Verdict:** Good: Arnold, RenderMan, Cycles and 3Delight shade in OSL, and the MaterialX survey's goal 1 needs it
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): the owner, *"what about OSL?"*, then *"board them all, pull forward C, C#, Metal and OSL, the rest icebox"*

HogNoise's noises as OSL functions and shaders, a hand port (naga does not emit OSL), at `shaders/osl/` under the layout
ADR's L2. Checked against the hog set through OSL's `testshade`, run locally against a recorded OSL version as
[the MaterialX survey](../../design/2026-11-22-noise-in-materialx.md) planned for its oracle vectors, unless CI can build
OSL. Its design answers: float32 or OSL's own precision, the bound it is held to, and whether it is also the source for
the survey's `hognoise:` MaterialX library (goal 1), which this brings forward from
[its ticket](2026-11-22-noise-in-materialx.md).
