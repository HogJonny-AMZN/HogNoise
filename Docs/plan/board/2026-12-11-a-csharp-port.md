# C#: a hand port for Unity and Godot

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** In progress: [the design](../../design/2026-12-20-a-csharp-port.md) Accepted 2026-12-20 in [PR #131](https://github.com/HogJonny-AMZN/HogNoise/pull/131), CS1 to CS13; [the spec](../../superpowers/specs/2026-12-20-a-csharp-port.md) Accepted 2026-12-21 in [PR #132](https://github.com/HogJonny-AMZN/HogNoise/pull/132), S1 to S10, with [csharp.md](../../standards/csharp.md); [increment 1's plan](../../superpowers/plans/2026-12-21-csharp-port-increment-1.md) Accepted 2026-12-21 in [PR #133](https://github.com/HogJonny-AMZN/HogNoise/pull/133); increment 1, 85 hog cases bit for bit, landed 2026-12-22 in [PR #136](https://github.com/HogJonny-AMZN/HogNoise/pull/136); [increment 2's plan](../../superpowers/plans/2026-12-22-csharp-port-increment-2.md) Accepted 2026-12-22 in [PR #138](https://github.com/HogJonny-AMZN/HogNoise/pull/138); increment 2, 368 hog cases bit for bit, landed 2026-12-22 in [PR #140](https://github.com/HogJonny-AMZN/HogNoise/pull/140); [increment 3's plan](../../superpowers/plans/2026-12-22-csharp-port-increment-3.md) Proposed
**Cost:** 3 to 5 d (the design: the Rust crate has already resolved each step's type)
**Verdict:** Good: Unity and Godot .NET are the largest group of game developers who use noise
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): the owner, *"board them all, pull forward C, C#, Metal and OSL, the rest icebox"*

A pure C# library at `packages/csharp/HogNoise/`, ported from `scalar.py` as the Rust crate is, held to the hog set bit
for bit by a test that reads `vectors/` and `spec/`. No native code, so it runs wherever .NET or Unity's Mono and IL2CPP
do. Its design answers: the .NET target (netstandard2.1 reaches Unity), whether to use `System.Numerics` vectors, and
whether float64 arithmetic in IL2CPP stays exact (the vectors say).

**2026-12-20:** the design answers the ticket's three: netstandard2.1 (CS4), no `System.Numerics` vectors (CS9), and IL2CPP's exactness unproven, boarded as [the port inside Unity and Godot](2026-12-20-the-csharp-port-inside-unity-and-godot.md).

## Where it stopped

- **Line:** `docs/csharp-plan-3`, pushed
- **Half-built:** nothing: increments 1 and 2 have landed, `419 pass, 0 fail, 275 advisory, 88 unsupported` on `main`
- **Next:** paused by the owner from 2026-12-22 for a few days; on resume, PR #142 (main's Windows CI) merges first, then this plan's PR #141 has its Windows job rerun and is accepted, then the builder session builds it on `feat/csharp-port-3`

## Activity log

- 2026-12-20 06:30 | @HogJonny-AMZN | In progress | The owner chose option A, *"A go with the pure C# hand port, write the design"*; the design is written, Proposed, and the builder session runs a toolchain trial.
- 2026-12-20 07:20 | @HogJonny-AMZN | In progress | The builder check found wrong statements and gaps, and the builder session's toolchain trial found five things (the restore switch, `bin/` and `obj/` ignored by nothing, the live-layers race with `dotnet`, line endings); all are in the design, now CS1 to CS13, waiting for the owner's lock.
- 2026-12-20 07:17 | @HogJonny-AMZN | In progress | The owner merged the design in [PR #131](https://github.com/HogJonny-AMZN/HogNoise/pull/131) (`c5a4ab8`), its lock; the spec, S1 to S10 in three increments, and `csharp.md` are written, Proposed.
- 2026-12-20 07:26 | @HogJonny-AMZN | In progress | A correction: the two lines above at 06:30 and 07:20 were guessed; their commits say 06:09 and 06:15. The spec's builder check found three wrong statements and gaps the Rust spec covered; all are fixed, and the spec waits for the owner's acceptance.
- 2026-12-21 04:25 | @HogJonny-AMZN | In progress | The owner merged the spec in [PR #132](https://github.com/HogJonny-AMZN/HogNoise/pull/132) (`09ff79d`), its acceptance; increment 1's plan is written, ten tasks, its trial a C# `value2` matching its hog case bit for bit in Debug and Release, Proposed.
- 2026-12-21 05:26 | @HogJonny-AMZN | In progress | The owner merged increment 1's plan in [PR #133](https://github.com/HogJonny-AMZN/HogNoise/pull/133) (`4e0c4a4`), its acceptance; the builder session builds it on `feat/csharp-port-1`.
- 2026-12-21 17:53 | @HogJonny-AMZN | In review | The builder session built increment 1's ten tasks on `feat/csharp-port-1`: `85 pass, 0 fail, 87 advisory, 610 unsupported` in Debug and Release, the full gate passed, and CI is green on both legs in [PR #136](https://github.com/HogJonny-AMZN/HogNoise/pull/136); it waits on the owner's merge.
- 2026-12-22 04:20 | @HogJonny-AMZN | In progress | The owner merged increment 1 in [PR #136](https://github.com/HogJonny-AMZN/HogNoise/pull/136) (`52c9419`, 04:13 UTC) after choosing (a) for its third review round; the comment on ai-first-template#649 is posted; template 0.18.0 goes in before increment 2's plan.
- 2026-12-22 05:20 | @HogJonny-AMZN | In progress | Template 0.18.0 merged in [PR #137](https://github.com/HogJonny-AMZN/HogNoise/pull/137); increment 2's plan is written, ten tasks on the Rust increment 2's order, its trial a C# `white_noise3` matching its hog case bit for bit, Proposed.
- 2026-12-22 08:10 | @HogJonny-AMZN | In progress | The owner merged increment 2's plan in [PR #138](https://github.com/HogJonny-AMZN/HogNoise/pull/138) (`818016d`, 08:06 UTC), its acceptance; the builder session builds it on `feat/csharp-port-2`.
- 2026-12-22 09:30 | @HogJonny-AMZN | In progress | The builder session built increment 2 on `feat/csharp-port-2` to `419 pass, 0 fail, 275 advisory, 88 unsupported` in Debug and Release, the Rust increment 2's count; both mutations gave the Rust build's lines; the full gate passed at `d9f25b5`. Not pushed: the push waits on the owner's go.
- 2026-12-22 20:30 | @HogJonny-AMZN | In progress | The owner merged increment 2 in [PR #140](https://github.com/HogJonny-AMZN/HogNoise/pull/140) (`1599cdb`, 20:18 UTC), CI 20 of 20; increment 3's plan is written, seven tasks on the Rust increment 3's order, its trial a C# `simplex2_gradient` matching its hog case bit for bit, Proposed.
- 2026-12-23 05:20 | @HogJonny-AMZN | In progress | The owner pauses HogNoise for a few days. Open: [PR #142](https://github.com/HogJonny-AMZN/HogNoise/pull/142), main's red Windows leg fixed (draft, CI running), and this plan in [PR #141](https://github.com/HogJonny-AMZN/HogNoise/pull/141), whose Windows job is rerun once #142 merges. Nothing is half-built.
