# A test for noise.wgsl's `scalar.py:` comments and its line width

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed
**Cost:** 0.25 d, a test reading `noise.wgsl` and `scalar.py`, plus the shader's next re-emit for the 6 drifted line numbers and 3 long lines
**Verdict:** Good, when the shader next changes for its own reason: until then the comments are right by name, and only their line numbers have drifted
**Raised:** [the session journal, 2026-12-13](../../journal/2026-12/2026-12-13-HogJonny-AMZN-0652.md), writing [wgsl.md](../../standards/wgsl.md), whose *As it stands* measured both

[wgsl.md](../../standards/wgsl.md) asks every ported function in `noise.wgsl` to name its `scalar.py` original in a
`// scalar.py: <name> (<line>)` comment, and every line to fit in 120 characters. Nothing checks either. At `ad7a265`,
70 of the 77 functions have the comment, and every name holds. Six line numbers have drifted (`fractal3`,
`sample_one_2d`, `sample_one_3d`, `sample_grid`, `warp_points_3d`, `warp_points_2d`), and three lines are 121
characters.

A test in `test_gpu.py`'s neighbourhood would read both files. It would fail on a named function `scalar.py` does not
have, on a line number more than one away from the `def`, and on a line past 120. Fixing what it finds edits the
shader, so it lands with the next pull request that re-emits the shaders (`make shaders`) for its own reason.
