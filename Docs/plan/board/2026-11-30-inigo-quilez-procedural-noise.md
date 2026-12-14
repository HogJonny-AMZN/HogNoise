# Inigo Quilez's procedural noise: a survey, then a row for each piece worth having

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed
**Cost:** 1 d (the survey; each piece it recommends is sized in its own row)
**Verdict:** Awesome: the owner's own interest, and his work is the field's reference for noise with analytic derivatives, which HogNoise now has. The slope-damped fractal is already his
**Raised:** [the session journal, 2026-11-30](../../journal/2026-11/2026-11-30-HogJonny-AMZN-0452.md): the owner, *"I have always been intrigued by Inigo Quilez and I would like to incorporate his procedural noise work into this repo"*

Inigo Quilez's articles (iquilezles.org) and Shadertoy shaders cover much of procedural noise for terrain and
materials. HogNoise already has one piece of it in flight: [the slope-damped fractal](../../design/2026-11-30-slope-damped-fractal.md)
is his "Elevated" terrain loop from "More noise".

**The survey** reads his noise work and lists each piece with what it gives, what HogNoise already has that matches it,
its licence, how it would be proven, and a verdict. It is a design in `Docs/design/`, as
[the MaterialX survey](../../design/2026-11-22-noise-in-materialx.md) was, and each piece it recommends becomes its own
row. A first list, from memory, for the survey to confirm or correct:

| Piece | What it gives | Against HogNoise today | First verdict |
| --- | --- | --- | --- |
| Voronoi edges ("voronoilines") | The exact distance to the cell borders, not F2 - F1's estimate | Cellular has Distance2Sub, which is uneven along an edge | Awesome: the right base for cracks and crevasses |
| Voronoise | One noise that blends from cell noise to value noise, by two parameters | Nothing like it | Good |
| Smooth Voronoi | Cellular with smooth cell borders | Cellular's borders are sharp | Good |
| Domain warping ("warp") | fBm of fBm: the warp's input is itself warped | FastNoiseLite's progressive and independent warps | Good, maybe a recipe rather than a feature |
| fBm by the Hurst exponent ("fbm") | Gain as `2^-H`, the self-similarity parameter | Gain alone | Meh: a documented conversion, not code |
| Value and gradient noise with derivatives ("morenoise", "gradientnoise") | His noises, with derivatives | Six smooth noises with gradients, stage 1 | Meh as new noises; useful as a check on stage 1's gradients |
| Texture repetition | Breaking a tile's visible repeat | The tileable row | Read with [the derivatives row](2026-11-01-derivatives-4d-tileable.md)'s tileable part |
| Filtering procedurals | Noise band-limited by its footprint, so it does not alias | Nothing | Good for the GPU rung, later |

**Licences come first.** HogNoise is MIT and public. Shadertoy's default licence is not MIT, and some of his shaders
state their own; the survey reads each piece's licence before anything is ported. A piece under a licence MIT cannot
take is written from the article's mathematics, in HogNoise's own code and named for its source, or left out. This is
recalled here, not read, and is the survey's first job.

**How each piece is proven.** Like the slope-damped fractal, none has a FastNoise original, so each is proven by its
parts and properties. Where his shader is the reference, an oracle captured from it (as the MaterialX survey proposed
for GLSL) is an option the survey weighs.
