# Every feature held to its rule out to 65,536 units, on the GPU and against float64 on the CPU

**Section:** next
**Owner:** @HogJonny-AMZN
**State:** Ready: Queued 2026-11-28 on the owner's "Yes", widened from 32,768 to 65,536 units on their second "Yes"; after [the DCC hosts' import](2026-11-25-hognoise-imported-inside-each-dcc-host.md); [the derivatives](2026-11-01-derivatives-4d-tileable.md) were pulled ahead of it the same day, and their design builds the float64 reference this row reuses
**Cost:** 1.5 to 2 d (fresh points out to 65,536 units on every adapter in two bands and the tolerance file derived again; a float64 reference for the CPU, then its comparison)
**Verdict:** Good, and cheap: a world of ±65,536 units (131,072 across) is a likely terrain size, every measurement so far says it already works, and only the claim is missing. Going from 32,768 to 65,536 costs nothing more
**Raised:** [the session journal, 2026-11-28](../../journal/2026-11/2026-11-28-HogJonny-AMZN-0006.md): the owner, *"Can we currently support +/- 32k worlds (64k total)?"*, then *"Yes"* to this row, and *"Yes"* to *"Should we try +/- 64k?"*

The slice of [the large-coordinate row](2026-11-01-large-coordinate-correctness.md) that a world of this size needs.
That row stays for 1e5 to 1e7 units, where float32 does fall apart.

**What is known.** [The far-coordinate probe](../../../Spikes/far_coordinates/README.md) compared the GPU with the CPU
out to 1,048,576 units. Between 4,096 and 32,768 units the noise probes failed about as often as inside 4,096 (10 of
228, by a handful of points in 15 million), and between 32,768 and 262,144 fewer did (3 of 228). Since [the warp
rules](2026-11-21-warp-output-rules-coordinate-scaled.md) every warp output passes past 32,768. In float32 one step at
65,536 is 0.0078 units, and a point is hashed by its integer cell, so neither the precision nor the hash should limit a
world this size.

**What is missing, and what this row does:**

1. **The GPU's claimed range stops at 4,096 units.** The tolerance file's `range` is the vectors' own, frequency 0.01
   out to 4,096, and the README claims nothing outside it. The probe ran before [the fresh-sample
   bounds](2026-11-21-gpu-bounds-from-a-large-fresh-sample.md), and their acceptance run stayed inside 4,096. This row
   draws the fresh points on every adapter in the file in two bands, out to 32,768 and from 32,768 to 65,536, derives
   the rules again, and moves `range`. Each band keeps its own record, so if the outer one surprises, the claim can
   stop at 32,768 honestly. It is the owner's call if a rule would loosen.
2. **The CPU has never been compared with float64.** The probe compares two float32 renderings, so a drift they share
   is invisible to it. This row needs a float64 reference first: the C++ oracle built in double, if FastNoiseLite
   allows it, or the numpy rung given float64. Then it compares the CPU's float32 with it in the same two bands, per
   feature.

Done when the README and `vectors/README.md` state the range the two bands support, from those runs.
