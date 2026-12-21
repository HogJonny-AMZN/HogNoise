# C#: a hand port for Unity and Godot

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** In progress: [the design](../../design/2026-12-20-a-csharp-port.md) Accepted 2026-12-20 in [PR #131](https://github.com/HogJonny-AMZN/HogNoise/pull/131), CS1 to CS13; [the spec](../../superpowers/specs/2026-12-20-a-csharp-port.md) Accepted 2026-12-21 in [PR #132](https://github.com/HogJonny-AMZN/HogNoise/pull/132), S1 to S10, with [csharp.md](../../standards/csharp.md); [increment 1's plan](../../superpowers/plans/2026-12-21-csharp-port-increment-1.md) Accepted 2026-12-21 in [PR #133](https://github.com/HogJonny-AMZN/HogNoise/pull/133); increment 1 building on `feat/csharp-port-1`
**Cost:** 3 to 5 d (the design: the Rust crate has already resolved each step's type)
**Verdict:** Good: Unity and Godot .NET are the largest group of game developers who use noise
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): the owner, *"board them all, pull forward C, C#, Metal and OSL, the rest icebox"*

A pure C# library at `packages/csharp/HogNoise/`, ported from `scalar.py` as the Rust crate is, held to the hog set bit
for bit by a test that reads `vectors/` and `spec/`. No native code, so it runs wherever .NET or Unity's Mono and IL2CPP
do. Its design answers: the .NET target (netstandard2.1 reaches Unity), whether to use `System.Numerics` vectors, and
whether float64 arithmetic in IL2CPP stays exact (the vectors say).

**2026-12-20:** the design answers the ticket's three: netstandard2.1 (CS4), no `System.Numerics` vectors (CS9), and IL2CPP's exactness unproven, boarded as [the port inside Unity and Godot](2026-12-20-the-csharp-port-inside-unity-and-godot.md).

## Where it stopped

- **Line:** `feat/csharp-port-1`, not pushed
- **Half-built:** increment 1, Tasks 1 to 9 (85 hog cases bit for bit, the sampler's contract, the documents); Task 10's gate and pull request remain, in the builder session's worktree
- **Next:** the rest of increment 1's ten tasks, then its pull request

## Activity log

- 2026-12-20 06:30 | @HogJonny-AMZN | In progress | The owner chose option A, *"A go with the pure C# hand port, write the design"*; the design is written, Proposed, and the builder session runs a toolchain trial.
- 2026-12-20 07:20 | @HogJonny-AMZN | In progress | The builder check found wrong statements and gaps, and the builder session's toolchain trial found five things (the restore switch, `bin/` and `obj/` ignored by nothing, the live-layers race with `dotnet`, line endings); all are in the design, now CS1 to CS13, waiting for the owner's lock.
- 2026-12-20 07:17 | @HogJonny-AMZN | In progress | The owner merged the design in [PR #131](https://github.com/HogJonny-AMZN/HogNoise/pull/131) (`c5a4ab8`), its lock; the spec, S1 to S10 in three increments, and `csharp.md` are written, Proposed.
- 2026-12-20 07:26 | @HogJonny-AMZN | In progress | A correction: the two lines above at 06:30 and 07:20 were guessed; their commits say 06:09 and 06:15. The spec's builder check found three wrong statements and gaps the Rust spec covered; all are fixed, and the spec waits for the owner's acceptance.
- 2026-12-21 04:25 | @HogJonny-AMZN | In progress | The owner merged the spec in [PR #132](https://github.com/HogJonny-AMZN/HogNoise/pull/132) (`09ff79d`), its acceptance; increment 1's plan is written, ten tasks, its trial a C# `value2` matching its hog case bit for bit in Debug and Release, Proposed.
- 2026-12-21 05:26 | @HogJonny-AMZN | In progress | The owner merged increment 1's plan in [PR #133](https://github.com/HogJonny-AMZN/HogNoise/pull/133) (`4e0c4a4`), its acceptance; the builder session builds it on `feat/csharp-port-1`.
