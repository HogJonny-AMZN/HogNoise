# Swiss and Jordan turbulence: ridges with eroded flanks

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed
**Cost:** 1.5 to 2.5 d (after the derivatives' stage 3, Swiss first; Jordan about 1 d more if asked)
**Verdict:** Awesome for mountains: sharp ridgelines with eroded flanks from one noise. It waits on stage 3, which brings a warp's derivatives
**Raised:** [the session journal, 2026-11-30](../../journal/2026-11/2026-11-30-HogJonny-AMZN-0452.md): the owner, *"What other types or naturalization and erosion type effects might make sense? Like crevices, ravines, etc.?"*, then *"Board it all, here or there"*
**Waits on:** [the derivatives row](2026-11-01-derivatives-4d-tileable.md)

Giliam de Carpentier's two fractals from "Scape" (2009 to 2010), recalled here and to be read before a design:

- **Swiss turbulence:** Ridged, with each octave's coordinate warped by the slope so far and its amplitude damped by
  it. Sharp ridges, smooth eroded flanks.
- **Jordan turbulence:** a fractal with more settings, damping and warping by the slope differently on the first
  octave and the rest, which gives gullied steep ground and smooth lowlands.

Both are option C of [the slope-damped fractal's design](../../design/2026-11-30-slope-damped-fractal.md), set aside
there because warping the next octave by the slope needs the warp's own derivatives: the derivatives' stage 3. Like
the slope-damped fractal, each is a new fractal type with no FastNoise original, proven by its parts; its gradient
needs second derivatives, and the wgpu rung waits on stage 5.
