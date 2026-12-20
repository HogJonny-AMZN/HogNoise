# C#: a hand port for Unity and Godot

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** In progress: [the design](../../design/2026-12-20-a-csharp-port.md) Proposed 2026-12-20, option A, the pure hand port; waits for the owner's lock, then a spec and a plan per increment
**Cost:** 3 to 5 d (the design: the Rust crate has already resolved each step's type)
**Verdict:** Good: Unity and Godot .NET are the largest group of game developers who use noise
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): the owner, *"board them all, pull forward C, C#, Metal and OSL, the rest icebox"*

A pure C# library at `packages/csharp/HogNoise/`, ported from `scalar.py` as the Rust crate is, held to the hog set bit
for bit by a test that reads `vectors/` and `spec/`. No native code, so it runs wherever .NET or Unity's Mono and IL2CPP
do. Its design answers: the .NET target (netstandard2.1 reaches Unity), whether to use `System.Numerics` vectors, and
whether float64 arithmetic in IL2CPP stays exact (the vectors say).

**2026-12-20:** the design answers the ticket's three: netstandard2.1 (CS4), no `System.Numerics` vectors (CS9), and IL2CPP's exactness unproven, boarded as [the port inside Unity and Godot](2026-12-20-the-csharp-port-inside-unity-and-godot.md).

## Where it stopped

- **Line:** `docs/csharp-design`, pushed
- **Half-built:** nothing: the design is written, Proposed, with the builder check's findings and the toolchain trial's in it
- **Next:** the owner's lock in [PR #131](https://github.com/HogJonny-AMZN/HogNoise/pull/131), then the spec and `csharp.md`

## Activity log

- 2026-12-20 06:30 | @HogJonny-AMZN | In progress | The owner chose option A, *"A go with the pure C# hand port, write the design"*; the design is written, Proposed, and the builder session runs a toolchain trial.
- 2026-12-20 07:20 | @HogJonny-AMZN | In progress | The builder check found wrong statements and gaps, and the builder session's toolchain trial found five things (the restore switch, `bin/` and `obj/` ignored by nothing, the live-layers race with `dotnet`, line endings); all are in the design, now CS1 to CS13, waiting for the owner's lock.
