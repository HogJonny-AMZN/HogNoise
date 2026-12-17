# An example app built on hog_noise and open packages only

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed; relayed by HogHydra Main at the owner's request, not a decision
**Cost:** 0.5 to 1 d: a small interactive viewer under `apps/`, on `hog_noise`, numpy and PySide6, with its own tests
**Verdict:** Good: it shows building with HogNoise, in the open repository, with nothing of LargeWorlds released or refactored
**Raised:** [the session journal, 2026-12-17](../../journal/2026-12/2026-12-17-HogJonny-AMZN-0055.md): the owner, through HogHydra Main, *"what if I was to move the noise app into HogNoise just as an example of building with it? But not have to refactor or release anything but the core libraries!?"*

LargeWorlds' `apps/noise-viewer` (856 lines of source, 1,551 with its tests) imports `hog_noise`, and also the owner's
private `large_worlds` (its units and legacy sampler), `hog_wild`, `hog_color_ui` and `hog_noise_ui`, which is
LargeWorlds' own (its [PR #273](https://github.com/HogJonny-AMZN/LargeWorlds/pull/273)), so its `NoisePanel` is not
available here. LargeWorlds has the same idea on its own Icebox. Moving it here
as it is would build only on the owner's machine; untangling it is the refactor the owner wants to avoid. HogHydra's
analysis recommends a small new example written here on open packages alone, and leaving the viewer in LargeWorlds.
That is this ticket. `apps/hog-noise-tools`' `noise_gallery.py` already renders every noise to contact sheets; the
example would be the interactive counterpart, a parameter panel over one `NoiseParams` and a live image.

A new dependency (PySide6) enters only the example's own member, never `hog_noise`, which imports with numpy alone in
each DCC host's Python (the owner's 2026-11-25 rule).

## Activity log

- 2026-12-17 05:25 | @HogJonny-AMZN | Draft | Boarded from HogHydra Main's relay of the owner's idea; for the owner to take up.
