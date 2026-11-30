# Spike: what the slope-damped fractal's candidates look like

Evidence for [the slope-damped fractal's design](../../Docs/design/2026-11-30-slope-damped-fractal.md), not product.

`prototype.py` composes each candidate formula from stage 1's public gradient call, one call per octave, and renders
hillshaded heightfields. Before any damping it checks the composition itself: the composed FBm against the sampler's
own FBm (worst 5.38e-8 at `5d5fdd2`).

```sh
uv run python -I Spikes/slope_damped/prototype.py <output folder outside the repository>
```

It refuses a folder inside the repository: the pictures go in the design's pull request, not in the tree. The numbers
it printed are the design's table.
