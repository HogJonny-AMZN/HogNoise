# ADR-2026-12-17: The shader move waits for the Rust GPU host

**Status:** Accepted 2026-12-17 by the owner's merge of [PR #123](https://github.com/HogJonny-AMZN/HogNoise/pull/123) (`0936824`, 23:09 UTC). Proposed the same day. The owner chose it in the session, asked whether the shader move comes with Metal:
*"Defer the move (Recommended)"*. Supersedes the trigger of
[ADR-2026-12-11](ADR-2026-12-11-a-layout-for-ports-in-many-languages.md)'s L2, and nothing else in it.

## Context

The layout ADR's L2 moves the shaders out of the Python package to one tree at the root, `shaders/`, *"when the first
host outside Python needs it: the Rust GPU host or the Metal shaders, whichever starts first"*. It also says the
wheel's build copies them back in. Metal starts first ([its design](../design/2026-12-17-metal-shaders.md)). Reading
for it found two things the ADR did not know:

- **Metal does not need the move.** Its emitter, Apple's compiler step and its host harness all read the shaders
  through `hog_noise.shaders`, as the HLSL, GLSL and SPIR-V hosts do. None of them is outside Python's reach.
- **The copy has no mechanism.** The package builds with `uv_build`, which cannot copy files from outside the
  package's folder into the wheel. LargeWorlds installs HogNoise from a pinned git commit, building it from
  `packages/python/hog-noise/`. A move now would mean a different build backend, or a checked-in copy of every shader
  with a check to hold the two equal. Either one risks LargeWorlds' install, which cannot depend on a PyPI release.

## Decision

The shaders stay in the Python package until **the Rust GPU host** starts, the first host that reads them from outside
Python. The rest of L2 stands: one tree at the root, with `wgsl/`, `generated/` and a folder per hand port, and a wheel
that still carries the shaders. The ticket that does the move also decides how the wheel carries them, given
`uv_build`.

**The OSL port starts the root tree** (the owner, 2026-12-17: *"OSL starts the root shaders folder"*).
[Its ticket](../plan/board/2026-12-11-an-osl-port.md) is Ready and places the hand port at `shaders/osl/`, under L2.
When it begins, it creates `shaders/` at the root with its own folder. It is not copied into the wheel, so it has no
packaging question, and `wgsl/` and `generated/` join it when the Rust GPU host starts. The alternative, OSL waiting
for the move, was not chosen.

## Consequences

- Metal's design does not pay for the move, about 1 d less.
- The Rust GPU host's ticket carries the move and its packaging question.
- `noise.metal` lands in `hog_noise/shaders/` beside the other emitted shaders, and moves with them later.

## Revisit if

- A host or tool outside Python needs the shaders before the Rust GPU host starts: then that one carries the move.
- A hand port other than OSL writes into the tree before the Rust GPU host starts, and the wheel must carry it.
- The package's build backend changes to one that can copy files from outside the package: the move's packaging
  question is then answered, and the move costs less.
