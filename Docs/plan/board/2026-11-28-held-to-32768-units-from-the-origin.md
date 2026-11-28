# Every feature held to its rule out to 32,768 units, on the GPU and against float64 on the CPU

**Section:** next
**Owner:** @HogJonny-AMZN
**State:** Queued 2026-11-28 on the owner's "Yes", ahead of [the derivatives](2026-11-01-derivatives-4d-tileable.md) and after [the DCC hosts' import](2026-11-25-hognoise-imported-inside-each-dcc-host.md), unless the owner moves it
**Cost:** 1.5 to 2 d (fresh points out to 32,768 units on every adapter and the tolerance file derived again; a float64 reference for the CPU, then its comparison)
**Verdict:** Good, and cheap: a world of ±32,768 units (65,536 across) is a likely terrain size, every measurement so far says it already works, and only the claim is missing
**Raised:** [the session journal, 2026-11-28](../../journal/2026-11/2026-11-28-HogJonny-AMZN-0006.md): the owner, *"Can we currently support +/- 32k worlds (64k total)?"*, then *"Yes"* to this row

The slice of [the large-coordinate row](2026-11-01-large-coordinate-correctness.md) that a ±32k world needs. That row
stays for 1e5 to 1e7 units, where float32 does fall apart.

**What is known.** [The far-coordinate probe](../../../Spikes/far_coordinates/README.md) compared the GPU with the CPU
out to 1,048,576 units. Between 4,096 and 32,768 units the noise probes failed about as often as inside 4,096 (10 of
228, by a handful of points in 15 million), and since [the warp rules](2026-11-21-warp-output-rules-coordinate-scaled.md)
every warp output passes past 32,768. In float32 one step at 32,768 is 0.0039 units, and a point is hashed by its
integer cell, so neither the precision nor the hash should limit a world this size.

**What is missing, and what this row does:**

1. **The GPU's claimed range stops at 4,096 units.** The tolerance file's `range` is the vectors' own, frequency 0.01
   out to 4,096, and the README claims nothing outside it. The probe ran before [the fresh-sample
   bounds](2026-11-21-gpu-bounds-from-a-large-fresh-sample.md), and their acceptance run stayed inside 4,096. This row
   draws the fresh points out to 32,768 on every adapter in the file, derives the rules again, and moves `range`. It
   is the owner's call if a rule would loosen.
2. **The CPU has never been compared with float64.** The probe compares two float32 renderings, so a drift they share
   is invisible to it. This row needs a float64 reference first: the C++ oracle built in double, if FastNoiseLite
   allows it, or the numpy rung given float64. Then it compares the CPU's float32 with it at 32,768 units, per feature.

Done when the README and `vectors/README.md` state the range as 32,768 units, from those runs.
