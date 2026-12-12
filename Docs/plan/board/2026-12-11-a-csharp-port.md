# C#: a hand port for Unity and Godot

**Section:** next
**Owner:** @HogJonny-AMZN
**State:** Pulled forward 2026-12-11 by the owner; starts when the spec lands
**Cost:** 4 to 6 d
**Verdict:** Good: Unity and Godot .NET are the largest group of game developers who use noise
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): the owner, *"board them all, pull forward C, C#, Metal and OSL, the rest icebox"*
**Waits on:** [the language-neutral spec](2026-12-11-a-language-neutral-spec.md)

A pure C# library at `packages/csharp/HogNoise/`, ported from `scalar.py` as the Rust crate is, held to the hog set bit
for bit by a test that reads `vectors/` and `spec/`. No native code, so it runs wherever .NET or Unity's Mono and IL2CPP
do. Its design answers: the .NET target (netstandard2.1 reaches Unity), whether to use `System.Numerics` vectors, and
whether float64 arithmetic in IL2CPP stays exact (the vectors say).
