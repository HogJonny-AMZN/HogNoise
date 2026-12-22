# Take ai-first-template 0.18.0: conflict markers, deferral tickets, lanes on tickets

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** In progress: 0.18.0 taken from 0.17.0 on `template-update/v0.18.0`, after the C# port's increment 1 landed ([PR #136](https://github.com/HogJonny-AMZN/HogNoise/pull/136)), under the owner's standing rule to take template releases between cycles
**Cost:** 0.5 d: the update, the kept override's merge, four seeds and the deferral key by hand
**Verdict:** Good: HogNoise is on 0.17.0, and 0.18.0's conflict-marker check closes a gap every gate had
**Raised:** [the session journal, 2026-12-22](../../journal/2026-12/2026-12-22-HogJonny-AMZN-0420.md): the template's session announced [v0.18.0](https://github.com/HogJonny-AMZN/ai-first-template/releases/tag/v0.18.0), held until increment 1 landed

0.18.0 is a minor. It adds two `docs` findings, `conflict-marker` and `deferral-ticket`, lanes on tickets, a stricter
`review_policy.py remedied`, and fails a ticket whose `State` opens with free text. HogNoise has no such ticket, no lanes
on its roster, no attribution workaround and no `pick-up-where-it-stopped` override, so those steps change nothing.

## Where it stopped

- **Line:** `template-update/v0.18.0`, pushed; #137 (draft)
- **Half-built:** nothing: the update, the override's merge, the seeds and the deferral key are done, and the full gate passed at `a0cd1c3`
- **Next:** the deliberate review's findings answered, CI green, then out of draft for the owner's merge

## Activity log

- 2026-12-22 04:20 | @HogJonny-AMZN | In progress | Increment 1 of the C# port merged, so 0.18.0 is taken: `--update` from 0.17.0; the kept `tests/test_boundaries.py` takes the release's `legacy_root` rename; the glossary, board README, Makefile and hook-command seeds ported; `deferral_rules_from` added by hand, since 0.17.0's `--update` does not know it.
