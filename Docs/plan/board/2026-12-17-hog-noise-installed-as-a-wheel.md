# hog_noise installed as a built wheel from a tagged release

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed; HogNoise's part of one packaging design across the owner's repositories, not yet designed
**Cost:** 1 to 2 d: HogNoise's part, to build the wheel and sdist in CI on a version tag, attach them to a GitHub release, and say in the README how a consumer installs a tagged version
**Verdict:** Fair: LargeWorlds already takes `hog_noise` from a pinned commit through uv's git source, not an editable sibling, so HogNoise's part is small; the value is in the repositories that still install by sibling paths
**Raised:** [the session journal, 2026-12-17](../../journal/2026-12/2026-12-17-HogJonny-AMZN-0055.md): the owner, through HogHydra Main, *"I want to untangle code though in the future, or like build .pyd files and install libs via a legit path. I am thinking of opensourcing a lot of things ... the core libs, over time"*

HogHydra's analysis proposes one design across the repositories: a wheel for each core library, consumers installing a
tagged version with `uv add` instead of editable siblings, private libraries from a private folder or index, and open
ones on PyPI when the owner chooses. LargeWorlds has it on its own Icebox, after its plan 4, and is likely to own the
design; this ticket is HogNoise's part of it, and waits for that design. Related: HogShade's Icebox ticket for a self-contained `hogshade` package, and
HogHydra's `2026-12-17-a-shared-wgpu-adapter-package`.

Here:

- `hog_noise` is pure Python on numpy, so its wheel is `py3-none-any`; there is no `.pyd` to build. A compiled module
  would come from [the PyO3 rung](2026-12-11-rust-port-pyo3-rung.md), Iceboxed, and would then need a wheel per
  platform and Python version (maturin).
- A GitHub release asset is not PyPI: the owner's rule that no consumer may depend on a PyPI release holds, and PyPI
  stays the owner's call.
- The package name and its import name are the parts LargeWorlds' lock and node graph depend on; neither changes here.

## Activity log

- 2026-12-17 05:25 | @HogJonny-AMZN | Draft | Boarded from HogHydra Main's relay of the owner's idea; the design is the owner's to start, across the repositories.
