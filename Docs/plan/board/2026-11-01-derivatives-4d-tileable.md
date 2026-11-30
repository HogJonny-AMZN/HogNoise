# Analytic derivatives, 4D and tileable noise

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** Started 2026-11-28 for the derivatives alone, pulled ahead of the ±64k row on the owner's "Derivatives": [the design](../../design/2026-11-28-analytic-derivatives.md) Accepted 2026-11-28 by the owner's merge of [PR #68](https://github.com/HogJonny-AMZN/HogNoise/pull/68), its four decisions the owner's; [stage 1's spec](../../superpowers/specs/2026-11-28-derivatives-stage-1.md) Accepted 2026-11-28 by the owner's merge of [PR #69](https://github.com/HogJonny-AMZN/HogNoise/pull/69), S1 to S4 as recommended; [its plan](../../superpowers/plans/2026-11-28-derivatives-stage-1.md) Accepted 2026-11-29 by the owner's merge of [PR #70](https://github.com/HogJonny-AMZN/HogNoise/pull/70); stage 1 landed 2026-11-29 in [PR #71](https://github.com/HogJonny-AMZN/HogNoise/pull/71) (`fb08219`): the gradient call on the CPU; stage 2, the slope-damped fractal, has [its own design](../../design/2026-11-30-slope-damped-fractal.md), Accepted 2026-11-30 by the owner's merge of [PR #73](https://github.com/HogJonny-AMZN/HogNoise/pull/73), SD1 to SD5 as recommended; [its spec](../../superpowers/specs/2026-11-30-slope-damped-fractal.md) Accepted 2026-11-30 by the owner's merge of [PR #75](https://github.com/HogJonny-AMZN/HogNoise/pull/75), T1 to T5 as recommended; [its plan](../../superpowers/plans/2026-11-30-slope-damped-fractal.md) Accepted 2026-11-30 by the owner's merge of [PR #77](https://github.com/HogJonny-AMZN/HogNoise/pull/77), H1 to H7 as recommended; stage 2 built in [PR #78](https://github.com/HogJonny-AMZN/HogNoise/pull/78), in review: the trial's seven commits, the gate 9 of 9, and on the RTX 5090 with every extra; its landing date is written on `main` after the merge; 4D and tileable stay later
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
