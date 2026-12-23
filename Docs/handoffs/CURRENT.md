# Handoff: where HogNoise is right now

**Status:** Living. Rewritten whenever work is interrupted, a decision changes, the state moves, or the owner states a
preference worth carrying forward.

**Last updated:** 2026-12-22 (UTC): **the C# port's increment 2 has landed**: the library at
`packages/csharp/HogNoise/` covers every noise, fractal, warp and perturb but the gradients and the slope-damped
fractal, 368 hog cases bit for bit in Debug and Release, in [PR #140](https://github.com/HogJonny-AMZN/HogNoise/pull/140)
(increment 1 in [PR #136](https://github.com/HogJonny-AMZN/HogNoise/pull/136)), from its
[design](../design/2026-12-20-a-csharp-port.md) and [spec](../superpowers/specs/2026-12-20-a-csharp-port.md).
[Increment 3's plan](../superpowers/plans/2026-12-22-csharp-port-increment-3.md), the gradients and the slope-damped
fractal, is Proposed. Metal landed on 2026-12-20
([PR #127](https://github.com/HogJonny-AMZN/HogNoise/pull/127), [PR #129](https://github.com/HogJonny-AMZN/HogNoise/pull/129)).
The repository carries its first template override, on the live-layers test
([PR #128](https://github.com/HogJonny-AMZN/HogNoise/pull/128)). The story is in
[../journal/](../journal/README.md) and `git log`.

A new session reads this, then [../plan/BOARD.md](../plan/BOARD.md) (gates first), then the newest file in
[../journal/](../journal/README.md). This file is project truth: where the project is, the gates, what the owner said
that holds. A person's session truth (their branch and what is mid-build) is their own `people/<login>.md` beside it,
which nobody else writes, and a lane's is its own `people/<login>.<lane>.md`, written only by that lane's sessions; a
ticket's *Where it stopped* and `make streams` say what is mid-build on it. What each section holds, and when an entry
shrinks, is in [workflow.md](../standards/workflow.md), *What the handoff holds*.

## What is true now

- **HogNoise** is a Python port of the FastNoiseLite and FastNoiseSIMD algorithms (the workspace member
  [`packages/python/hog-noise/`](../../packages/python/hog-noise/README.md), import `hog_noise`), rendered three ways
  from one `NoiseParams` and compared against committed vectors from the originals; its only runtime dependency is
  numpy. [README.md](../../README.md) is the public story; [PROVENANCE.md](../../PROVENANCE.md) is where it came from.
- **Published** at [https://github.com/HogJonny-AMZN/HogNoise](https://github.com/HogJonny-AMZN/HogNoise), a fresh
  public history; the filtered history stays on the private local branches `main`, `stage2/stand-alone` and
  `stage3/publish-ready`, never pushed. On `ai-first-template` 0.18.0
  ([ADR-001](../decisions/ADR-001-adopt-the-framework.md)) with one override in `framework.toml`: the live-layers test in
  `tests/test_boundaries.py` leaves the build folders `target/`, `bin/` and `obj/` out of its copy, until a release carries
  [ai-first-template#649](https://github.com/HogJonny-AMZN/ai-first-template/issues/649). Gate G2 is closed: the
  [north-star roadmap](../design/2026-11-01-north-star-roadmap.md) is Accepted.
- **The GPU rung:** every feature on wgpu in WGSL ([PR #22](https://github.com/HogJonny-AMZN/HogNoise/pull/22)); HLSL,
  GLSL and SPIR-V emitted by naga ([PR #34](https://github.com/HogJonny-AMZN/HogNoise/pull/34)) and run against the
  vectors in CI ([PR #49](https://github.com/HogJonny-AMZN/HogNoise/pull/49), [PR #59](https://github.com/HogJonny-AMZN/HogNoise/pull/59),
  [PR #65](https://github.com/HogJonny-AMZN/HogNoise/pull/65)); tolerances from fresh samples
  ([PR #58](https://github.com/HogJonny-AMZN/HogNoise/pull/58)); the buffer limit refused in the caller's terms
  ([PR #61](https://github.com/HogJonny-AMZN/HogNoise/pull/61)). Metal, `noise.metal`, written by the MSL emitter
  `packages/rust/hog-noise-msl` and compiled in Apple's `metal` on every push
  ([PR #127](https://github.com/HogJonny-AMZN/HogNoise/pull/127)), runs against the vectors on Apple's paravirtual GPU
  in an Objective-C++ host ([PR #129](https://github.com/HogJonny-AMZN/HogNoise/pull/129)).
- **The DCC hosts:** [the matrix](../standards/compatibility-matrix-project.md) ([PR #57](https://github.com/HogJonny-AMZN/HogNoise/pull/57)).
- **Derivatives:** the gradient call ([PR #71](https://github.com/HogJonny-AMZN/HogNoise/pull/71)) and the slope-damped
  fractal ([PR #78](https://github.com/HogJonny-AMZN/HogNoise/pull/78)).
- **Ports:** the language-neutral spec, `spec/` ([PR #95](https://github.com/HogJonny-AMZN/HogNoise/pull/95)); the Rust
  crate `packages/rust/hog-noise`, bit for bit with the vectors ([PR #108](https://github.com/HogJonny-AMZN/HogNoise/pull/108));
  the C interface and C++ wrapper over it, `packages/rust/hog-noise-c` ([PR #119](https://github.com/HogJonny-AMZN/HogNoise/pull/119));
  the C# library `packages/csharp/HogNoise`, increments 1 and 2 of 3 landed in
  [PR #136](https://github.com/HogJonny-AMZN/HogNoise/pull/136) and [PR #140](https://github.com/HogJonny-AMZN/HogNoise/pull/140),
  368 hog cases bit for bit; increment 3, the gradients and the slope-damped fractal (88), has its plan Proposed.
- **LargeWorlds** takes `hog_noise` from a pinned commit of this `main` (its ADR-014 and ADR-016).

## In flight

`make streams` lists the work in flight, who holds it and where it stopped; nothing in flight needs more than it says.

**Paused from 2026-12-23** for a few days, at the owner's word; nothing is half-built. On resume, in this order:
1. [PR #142](https://github.com/HogJonny-AMZN/HogNoise/pull/142) (branch `fix/windows-ci`): `main`'s `windows-latest`
   leg, red since `818016d`, from `dotnet format`'s lost CLI probe and the C# end-to-end test crowding the wall-clock
   tests. Read its CI, mark it ready, the owner merges, then read `main`'s own push run (ledger P-42).
2. [PR #141](https://github.com/HogJonny-AMZN/HogNoise/pull/141) (this plan, `docs/csharp-plan-3`): rerun its Windows
   job on #142's fix, tick its CI box, and the owner's merge accepts increment 3's plan.
3. Brief the builder session for increment 3 on `feat/csharp-port-3`.

Ports go to the builder once the coordinator session has written their spec and plan
([the layout ADR](../decisions/ADR-2026-12-11-a-layout-for-ports-in-many-languages.md)).

## What the owner has said that still holds

- **A coordinator session and a builder** (2026-12-11): *"You are the main coordinator session, you do the thinking,
  you hand off big task to the builder"*; *"the builders name is "HogNoise Builder" and it's operating in this
  workspace"*. The coordinator analyses, designs, writes specs and plans, reviews and keeps the records; a plan-sized
  build goes to the session named `HogNoise Builder` by message, with a brief that stands alone. Two sessions in one
  checkout share its branch and its files, so the builder builds in its own git worktree and never switches, stashes or edits in
  the main checkout (agreed by the builder, 2026-12-11).
- **AI reviews are expensive: only where they earn it** (2026-12-11; Copilot cost $400 gross in 10 days across the repositories). Since template 0.15.4 the template's review tiers hold, from `tools/review_policy.py tier`: `none` for records, a template update or docs; the deliberate review for code; Copilot asked for once, with `review_policy.py request`, only on a `significant` one. The rule: [the definition of done](../standards/definition-of-done.md), *Which review runs*; [review-and-pr's additions](../../.agents/skills/review-and-pr/project.md) say what the earlier rule became.
- **A contact who works on MaterialX** (2026-11-22): the owner may send them findings later. Sending anything is the
  owner's call; [the survey](../design/2026-11-22-noise-in-materialx.md) says what option A would give them.
- **"I don't want to f with LargeWorlds"**: HogNoise is a one-way copy; the source repository is not refactored for it.
- **The README is a field report, not a frontier claim**: "I wanted it all with no restraints", built with AI in days to
  weeks instead of weeks to months, used in LargeWorlds and SpriteJammer, "I'm not a noise researcher" (keep both, 2026-11-01).
  It claims only what the vectors prove.
- **What lies beyond the edge is not known yet**, and stays an open slot, not a roadmap.
- **HogNoise imports in every supported DCC host, on that host's Python and numpy** (2026-11-25): *"we will need to be
  able to have a HogNoise that is importable to the DCC packages that we are going to support, their versions of
  Python. and their versions of NumPy, etc"*. It supports a range, not the shared table's lock: *"HogNoise is special
  it's the type of project and packages that supports many languages and should probably support multiple python
  versions"* (2026-11-24, relayed by HogHydra). Raising the numpy floor to 2.x was tried once and *"wasn't the right
  direction to head in"*. The hosts: *"maya 2026 is the floor, Blender we can set the floor now, Houdini whatever I have
  installed, unreal 5.8, max I really don't care about, substance tools haven't started yet but I would generally try to
  support one significant version back from whatever the latest is ... what's running currently in the HogShade BATS is
  the current focus and we aren't looking back"*; Unreal through HogHydra (*"it supports USD and MaterialX"*); Toolbag:
  *"If I have to update to marmoset toolbag 5 I will, not a current high priority to solve for"*.
  [The DCC hosts](../standards/compatibility-matrix-project.md) hold the rule.
- **Inigo Quilez's noise work** (2026-11-30): *"I have always been intrigued by Inigo Quilez and I would like to incorporate his procedural noise work into this repo"*. [A survey row](../plan/board/2026-11-30-inigo-quilez-procedural-noise.md) holds it, licences first.
- **Hog branding** (2026-10-15): repository `HogNoise`, distribution `hog-noise`, import `hog_noise`.
- **Fresh public history, `src/` layout, the template adopted before publishing** (2026-11-01). The layout is
  now the template's (2026-11-13, "yes we need to adapt to the specified layout"): the library is the member
  `packages/python/hog-noise/`, taken with ai-first-template 0.9.4.
- **A template update records its machine** (2026-11-15, through the template session): the machine, the OS,
  `git --version`, `uv --version` and the from and to versions go in the update's pull request, so a home-machine
  run can be compared with the work-machine migration test the template's `--update` waits on.
- **PyPI waits** (2026-11-13, 2026-11-27): *"PyPI isn't a priority yet"*. The repository is public; the
  package release is the owner's call. Do not offer the release as the next step. *"I don't know exactly if/when I
  want to do a PyPI public release"* (2026-11-24): no consumer may depend on a PyPI release.
- **Template updates between cycles of work** (2026-12-16): *"we can take the 0.17.x updates between cycles of
  work"*. An ai-first-template release waits until the increment in flight lands, then is taken before the next starts.
- **The agent keeps HogNoise and LargeWorlds in step** (2026-11-24): "it's now your job to help collab, coordinate and
  keep in sync so LargeWorlds doesn't become too stale (and we can have a CI/CD path ongoing between projects)".
  LargeWorlds pins a commit of this `main` through uv's git source at `packages/python/hog-noise`, so moving that folder
  breaks LargeWorlds' lock. A change to a preset or a numpy-rung result fails LargeWorlds' canary within a week; move
  LargeWorlds' pin in the same session that lands such a change. When a HogNoise change lands, say in LargeWorlds' handoff
  what it means there. **LargeWorlds' session coordinates its own work and parleys with this one** (2026-12-13): *"LargeWorlds
  is mainly a coordinator now of it's own work and parlay with you on this workspace"*; it does not touch this checkout.
  **Its node graph stores HogNoise's names** (2026-12-13, owner's yes): every `NoiseParams` field by name, and each enum
  member by its first key in the six `*_NAMES` maps. Renaming or removing a field or a key, or changing a first key, is
  a one-way door; `tests/test_largeworlds_coupling.py` fails on it. A new field is a two-way door: tell LargeWorlds.
- **HogSDF is a downstream too** (2026-12-02): "did you also message HogSDF, it is a downstream also". The owner's private
  HogSDF does not import `hog_noise`; its samplers mirror HogNoise's calls (its `ADR-2026-11-30-samplers-mirror-hognoise`).
  When a change lands that adds or changes a call, or a field of a public parameter record, tell HogSDF's session what it
  means there; with no session running, say so to the owner rather than skip it.
- **Reply to and resolve every automated review thread, whenever possible** (2026-12-04, on
  [PR #84](https://github.com/HogJonny-AMZN/HogNoise/pull/84)): *"always reply to and resolve copilot reviews when
  possible; make this a durable and shared project memory"*. Check for the review after a push; reply with the evidence,
  and resolve, unasked. A go still pending (to file upstream, say) is no reason to leave a thread open; only a question to
  the owner is. LargeWorlds' `owner-preferences.md` holds the same.
- **The outcome the work is for** (2026-11-13): "the outcome driven value stream is the most modern and every
  language version of fastnoise". A change earns its place by moving toward that: a more modern FastNoise, in more
  of its languages, each checked against the same vectors.
- **Clean up always** (2026-12-12): after a merge, the worktree, the local branch and the remote branch go, and the clone is pruned.
- No publishing, pushing, repository creation or PyPI registration without the owner's explicit go; the owner merges.

## Open, and waiting on a person

- **What is built next:** the ports and surveys Ready on the board, [Noise in MaterialX](../plan/board/2026-11-22-noise-in-materialx.md) on *Now*,
  [OSL](../plan/board/2026-12-11-an-osl-port.md) on *Next* ([C#](../plan/board/2026-12-11-a-csharp-port.md) is in
  progress on *Now*); and
  whether to pull forward the Iceboxed [PyO3 rung](../plan/board/2026-12-11-rust-port-pyo3-rung.md) or
  [Rust GPU host](../plan/board/2026-12-11-rust-gpu-host.md).
- **The GPU fast track's [account](../design/2026-11-20-gpu-fast-track-account.md)**: a verdict on its gaps not yet
  taken (1, 3, 4 and 6 were).
- **The member's author email** ([PR #18](https://github.com/HogJonny-AMZN/HogNoise/pull/18)): kept or changed.
- **PyPI:** the owner's call and credentials, when it becomes a priority (the owner's section says why not yet).
