# Metal Shading Language from the WGSL, through naga

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** Landed 2026-12-20 in [PR #129](https://github.com/HogJonny-AMZN/HogNoise/pull/129) (`f5c92a7`): `noise.metal` emitted, compiled in Apple's `metal` and run on Apple's paravirtual GPU against every noise and warp hog case within the wgpu rung's tolerance. [The design](../../design/2026-12-17-metal-shaders.md) Accepted 2026-12-17 in [PR #123](https://github.com/HogJonny-AMZN/HogNoise/pull/123), option A, with the shader move deferred; [the spec](../../superpowers/specs/2026-12-17-metal-shaders.md) Accepted 2026-12-18 in [PR #124](https://github.com/HogJonny-AMZN/HogNoise/pull/124); [increment 1's plan](../../superpowers/plans/2026-12-18-metal-increment-1.md) Accepted 2026-12-18 in [PR #125](https://github.com/HogJonny-AMZN/HogNoise/pull/125); increment 1, the MSL emitter and `noise.metal`, merged in [PR #127](https://github.com/HogJonny-AMZN/HogNoise/pull/127) (`937b887`); [increment 2's plan](../../superpowers/plans/2026-12-18-metal-increment-2.md) Accepted 2026-12-18 in [PR #126](https://github.com/HogJonny-AMZN/HogNoise/pull/126); increment 2, the Metal host, merged in [PR #129](https://github.com/HogJonny-AMZN/HogNoise/pull/129)
**Proof:** the `metal` job of `hosts.yml`, run 50571536025 at `c675348`: the six `test_hosts.py` checks pass for `metal`, none skipped; the `r.gy - 1` mutation (`1eb76a6`) failed only the dispatch past 65,535 workgroups and was reverted; `tools/check.py` 9 of 9 at `c675348`, 5,287 passed
**Cost:** 2 to 2.5 d: the MSL emitter over naga's library with `noise.metal` and Apple's compiler in CI, then a Metal host on the macOS runner; the shader move no longer comes with it
**Verdict:** Good: the last of the north star's four shader languages, and the GPU fast track's stretch
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): the owner, *"board them all, pull forward C, C#, Metal and OSL, the rest icebox"*

[The GPU fast track](2026-11-01-gpu-fast-track.md) shipped naga's HLSL, GLSL and SPIR-V; Metal was its stretch, and the
README says "there is no Metal file". This emits `noise.metal` with the same pinned naga, compiles it with Apple's `metal`
tool on the macOS runner, and runs it against the hog set within `vectors/tolerance/wgpu.json` on the runner's Apple
Paravirtual device, through a host written from the shaders' README alone, as the other three were. If it starts before
the Rust GPU host, it pays for the shader move (the layout ADR's L2).

**2026-12-17:** naga's command line cannot write bindable Metal, so the owner chose a Rust emitter over naga's library
(option A). The shader move is deferred to the Rust GPU host by
[ADR-2026-12-17](../../decisions/ADR-2026-12-17-the-shader-move-waits-for-the-rust-gpu-host.md): nothing in Metal
needs it, and `uv_build` cannot copy files from outside the package into the wheel.

## Activity log

- 2026-12-17 17:26 | @HogJonny-AMZN | In progress | The owner chose option A, *"go with the Rust emitter for Metal"*, and deferred the shader move; the design is written, Proposed.
- 2026-12-17 20:03 | @HogJonny-AMZN | In progress | The builder check's seven findings fixed; the owner answered the OSL question, *"OSL starts the root shaders folder"*; the design opened as [PR #123](https://github.com/HogJonny-AMZN/HogNoise/pull/123), waiting for the lock.
- 2026-12-17 23:14 | @HogJonny-AMZN | In progress | The owner merged the design and the ADR in [PR #123](https://github.com/HogJonny-AMZN/HogNoise/pull/123), the lock; the spec, S1 to S11 in two increments, is written, Proposed.
- 2026-12-17 23:48 | @HogJonny-AMZN | In progress | The spec's builder check found four wrong statements and eleven guesses, all fixed; the spec opened as [PR #124](https://github.com/HogJonny-AMZN/HogNoise/pull/124), waiting for the owner's acceptance.
- 2026-12-18 02:45 | @HogJonny-AMZN | In progress | The owner merged the spec in [PR #124](https://github.com/HogJonny-AMZN/HogNoise/pull/124), its acceptance; increment 1's plan, nine tasks with P1 to P7, is written, Proposed.
- 2026-12-18 03:10 | @HogJonny-AMZN | In progress | The plan's builder check found seven wrong statements and six guesses, all fixed; the plan opened as [PR #125](https://github.com/HogJonny-AMZN/HogNoise/pull/125), waiting for the owner's acceptance.
- 2026-12-18 04:20 | @HogJonny-AMZN | In progress | The owner merged increment 1's plan in [PR #125](https://github.com/HogJonny-AMZN/HogNoise/pull/125), and the builder session was briefed to build it; increment 2's plan, six tasks with P1 to P7, is written, Proposed.
- 2026-12-18 04:21 | @HogJonny-AMZN | In progress | The builder built increment 1's nine tasks test-first on `feat/metal-emitter`; its full gate and pull request follow.
- 2026-12-18 06:55 | @HogJonny-AMZN | In progress | Increment 2's plan opened as [PR #126](https://github.com/HogJonny-AMZN/HogNoise/pull/126), its builder check's three wrong statements fixed, waiting for the owner's acceptance.
- 2026-12-19 06:48 | @HogJonny-AMZN | In progress | The owner merged increment 2's plan in [PR #126](https://github.com/HogJonny-AMZN/HogNoise/pull/126), its acceptance; increment 1's deliberate review passed in its third round, the full gate passed, and main is merged into `feat/metal-emitter`, waiting for the owner's go to push.
- 2026-12-19 07:16 | @HogJonny-AMZN | In progress | The full gate passed on the merge (`2d7e43e`); with the owner's go, `feat/metal-emitter` was pushed and [PR #127](https://github.com/HogJonny-AMZN/HogNoise/pull/127) opened as a draft, for Copilot's review and then the owner's.
- 2026-12-19 23:24 | @HogJonny-AMZN | In progress | The owner merged increment 1 in [PR #127](https://github.com/HogJonny-AMZN/HogNoise/pull/127); the builder started increment 2 on `feat/metal-host`: the module and its tests, the stub harness and the hosts job, its full gate passed.
- 2026-12-20 01:42 | @HogJonny-AMZN | In review | Increment 2 built: the stub failed the plan's four on CI, the real harness passed all six host checks on Apple's paravirtual GPU, and the mutation failed as planned; [PR #129](https://github.com/HogJonny-AMZN/HogNoise/pull/129) waits for its review and the owner's merge.
- 2026-12-20 05:45 | @HogJonny-AMZN | Landed | The owner merged increment 2 in [PR #129](https://github.com/HogJonny-AMZN/HogNoise/pull/129) (`f5c92a7`), after the builder's deliberate review and the coordinator's; the Metal shaders are done.
