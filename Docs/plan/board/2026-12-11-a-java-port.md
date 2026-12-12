# Java: a hand port for Minecraft modding and the JVM

**Section:** icebox
**Owner:** none
**State:** Iceboxed
**Cost:** 4 to 6 d (after the spec; less after the C# port, which it would follow closely)
**Verdict:** Good: Minecraft modding is one of noise's heaviest users
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): the owner, *"board them all, pull forward C, C#, Metal and OSL, the rest icebox"*
**Waits on:** [the language-neutral spec](2026-12-11-a-language-neutral-spec.md)

A pure Java library at `packages/java/hog-noise/`, ported from `scalar.py`, held to the hog set bit for bit by a test
reading `vectors/` and `spec/`. Java's `strictfp` semantics are the default since Java 17, which helps the bits match.
