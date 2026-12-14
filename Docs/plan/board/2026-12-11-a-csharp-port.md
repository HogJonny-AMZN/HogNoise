# C#: a hand port for Unity and Godot

**Section:** next
**Owner:** @HogJonny-AMZN
**State:** Ready: Pulled forward 2026-12-11 by the owner; the spec it waited on lands in [PR #95](https://github.com/HogJonny-AMZN/HogNoise/pull/95), so it starts when that merges and its own spec and plan are written
**Cost:** 4 to 6 d
**Verdict:** Good: Unity and Godot .NET are the largest group of game developers who use noise
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): the owner, *"board them all, pull forward C, C#, Metal and OSL, the rest icebox"*

A pure C# library at `packages/csharp/HogNoise/`, ported from `scalar.py` as the Rust crate is, held to the hog set bit
for bit by a test that reads `vectors/` and `spec/`. No native code, so it runs wherever .NET or Unity's Mono and IL2CPP
do. Its design answers: the .NET target (netstandard2.1 reaches Unity), whether to use `System.Numerics` vectors, and
whether float64 arithmetic in IL2CPP stays exact (the vectors say).
