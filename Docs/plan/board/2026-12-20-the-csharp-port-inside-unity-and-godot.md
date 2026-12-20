# The C# port run inside Unity and Godot

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed
**Cost:** 2 to 3 d: Godot headless in CI about 1 d; Unity needs a licence in CI (a secret, the owner's) and about 1 to 2 d more
**Verdict:** Fair: it would prove the bits where the users are, and IL2CPP's fused multiply-add is a real risk; but the port must land first, and Unity in CI is the owner's spend
**Raised:** [the C# port's design](../../design/2026-12-20-a-csharp-port.md), *Risks* and *Out of scope*, 2026-12-20
**Waits on:** [the C# port](2026-12-11-a-csharp-port.md)

The C# port is proven on .NET 8 only. Unity's IL2CPP compiles C# to C++, where a compiler may fuse `a * b + c`, and
Unity's and Godot's runtimes are not CI's. This runs the port's hog-set test inside each engine: Godot 4's .NET build
headless, and Unity's test runner (NUnit, which the port's tests already use) on Mono and on IL2CPP.
