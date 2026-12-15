# Gullies down the slope: a fractal whose octaves are stripes along the slope so far

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed
**Cost:** 2 to 3 d (after the slope-damped fractal: a short design for the formula and its parameters, then a new fractal type on the numba and numpy rungs, with hog-only cases)
**Verdict:** Awesome: the nearest a point-by-point noise gets to ravines and gullies, and it reuses the slope-damped fractal's per-octave gradient
**Raised:** [the session journal, 2026-11-30](../../journal/2026-11/2026-11-30-HogJonny-AMZN-0452.md): the owner, *"What other types or naturalization and erosion type effects might make sense? Like crevices, ravines, etc.?"*, then *"Board it all, here or there"*
**Waits on:** [the derivatives row](2026-11-01-derivatives-4d-tileable.md)

LargeWorlds' terrain wants ravines and gullies. Real ones are cut by water flowing across the whole terrain, which a
noise sampled point by point cannot know. A known approximation can: each octave, instead of plain noise, adds stripes
running down the slope accumulated so far, so the detail lines up into branching channels. It is the same loop as
[the slope-damped fractal](../../design/2026-11-30-slope-damped-fractal.md), with the octave's sample changed rather
than its amplitude, and it needs the same per-octave gradient in the caller's axes.

The published versions are shader experiments, recalled here from memory and to be read before the design: Fewes'
"eroded terrain" noise on Shadertoy (2023), after Clay John's, and runevision's write-up of the same idea. The design
names the one it follows, its parameters (the stripes' frequency and strength, and how the gradient steers them), and
whether it combines with the slope damping or replaces it.

The same refusals as the slope-damped fractal: its gradient needs second derivatives, and the wgpu rung waits on the
derivatives' stage 5.
