# Analytic derivatives, 4D and tileable noise

**Section:** next
**Owner:** @HogJonny-AMZN
**State:** Queued 2026-11-28 for the derivatives alone, on the owner's "let's do the derivative work then next", after [the ±64k slice](2026-11-28-held-to-65536-units-from-the-origin.md) unless the owner moves it; a design first; 4D and tileable stay later
**Cost:** 1 to 2 w (per feature; derivatives first)
**Verdict:** Good
**Raised:** [README, Wanted](../../../README.md)

Derivatives (checked against finite differences), 4D (against FastNoise2's output), tileable noise (checked for
periodicity). None has a reference library of its own, so each is verified by properties. Not now: built when a consumer
needs one.

**The consumer, 2026-11-28.** LargeWorlds' terrain asked for derivatives: slope and curvature from its height signal,
where it now takes finite differences on the stored heights; border normals from the signal, so two Tiles shade their
shared border alike; and a slope-damped fractal, which can only be built inside the fractal loop. Its "Noise Phase D"
row records the ask ([LargeWorlds PR #158](https://github.com/HogJonny-AMZN/LargeWorlds/pull/158)).
