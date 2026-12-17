# Take ai-first-template 0.17.0: lanes, and the fixes from taking 0.16.x

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** Landed: ai-first-template 0.17.0 was taken from 0.16.1 in [PR #120](https://github.com/HogJonny-AMZN/HogNoise/pull/120), after the C interface landed ([PR #119](https://github.com/HogJonny-AMZN/HogNoise/pull/119)), on the owner's "proceed with what is next"
**Cost:** 0.5 d: the update, the seeds, the template's issue numbers out of `ci.yml`'s comments and the specimen code
**Verdict:** Good: HogNoise is on 0.16.1, and the template's checks and skills move on without it
**Raised:** [the session journal, 2026-12-16](../../journal/2026-12/2026-12-16-HogJonny-AMZN-0453.md): the template's session announced [v0.17.0](https://github.com/HogJonny-AMZN/ai-first-template/releases/tag/v0.17.0); the owner, *"we can take the 0.17.x updates between cycles of work"*
**Pull request:** [#120](https://github.com/HogJonny-AMZN/HogNoise/pull/120)
**Proof:** `framework_sync.py --upstream`: "lock is current: 0.17.0 locked, 0.17.0 is the latest release"; `tools/check.py` 9 of 9 at `e269a14`, clean; CI 18 of 18 at `ca79110`

0.17.0 adds lanes, which are optional: a roster row may declare lanes, each with its own handoff and a **Lane:** line,
and nothing is held until a row declares one and `checks.lane_rules_from` is a day. It also carries the template's
fixes for what repositories found taking 0.16.x: `--upstream` counts changed, added and removed files apart, the gate
says when pytest wrote no result, the ticket-status warning's wording, `workflow.md`'s *What the handoff holds*, and
each skill reads its `project.md` first.

The steps are `updating.md`'s *0.17.0* section at the tag:

1. Run `uv run python tools/framework_sync.py --update`.
2. If `AGENTS.md` is overridden, fold in *Read first* step 1.
3. Port the seeds kept, and remove the template's issue numbers from `.github/workflows/ci.yml`'s comments and the
   specimen code under `apps/` and `packages/` (`grep -rnE '#[0-9]{2,}' apps packages .github/workflows`): here they
   name unrelated issues.
4. Lanes only if wanted; not today, with one coordinator and one builder.
5. Commit the journal entry, `make check`, then `--upstream` says `lock is current: 0.17.0 locked`.

Anything the update gets wrong goes in a findings log, filed on the template on the owner's go. A later 0.17.x patch
released before this is taken is taken with it.

## Where it stopped

- **Line:** `template-update/v0.17.0`, pushed; [#120](https://github.com/HogJonny-AMZN/HogNoise/pull/120)
- **Half-built:** nothing
- **Next:** nothing: landed

## Activity log

- 2026-12-16 15:45 | @HogJonny-AMZN | Ready | Boarded on the owner's word: taken between cycles of work.
- 2026-12-17 00:55 | @HogJonny-AMZN | In progress | Taken after the C interface landed: `--update`, the seeds ported, the template's issue numbers out of `ci.yml`, the handoff swept.
- 2026-12-17 02:10 | @HogJonny-AMZN | In review | Pushed on the owner's go; [PR #120](https://github.com/HogJonny-AMZN/HogNoise/pull/120) opened, the deliberate review passed on its second round.
- 2026-12-17 02:40 | @HogJonny-AMZN | Landed | Merged in [PR #120](https://github.com/HogJonny-AMZN/HogNoise/pull/120) (`910ed6c`); no template findings.
