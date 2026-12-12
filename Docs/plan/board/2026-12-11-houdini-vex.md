# Houdini VEX: the noise for Houdini's artists

**Section:** icebox
**Owner:** none
**State:** Iceboxed
**Cost:** 3 to 4 d (after the spec)
**Verdict:** Good for artists; checking it numerically needs Houdini run headless (`hython`), which CI does not have
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): the owner, *"board them all, pull forward C, C#, Metal and OSL, the rest icebox"*
**Waits on:** [the language-neutral spec](2026-12-11-a-language-neutral-spec.md)

A VEX library (`.h` include files) at `shaders/vex/`, a hand port. Checked locally through `hython` against the hog set
within a bound, as the OSL port is through `testshade`. Related: [HogNoise imported inside each DCC
host](2026-11-25-hognoise-imported-inside-each-dcc-host.md), which runs the Python package in Houdini instead.
