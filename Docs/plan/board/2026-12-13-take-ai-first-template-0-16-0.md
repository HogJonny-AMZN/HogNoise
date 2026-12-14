# Take ai-first-template 0.16.0: ticket statuses, work streams and the pre-push guard

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** In progress: started 2026-12-14 on the owner's "start the 0.16.0 template update", on `template-update/v0.16.0`, after the Rust port's increment 3 merged ([PR #108](https://github.com/HogJonny-AMZN/HogNoise/pull/108))
**Cost:** 0.5 to 1 d: the update, the workflow port, the board's example ticket, and a second commit for `stream_rules_from`
**Verdict:** Good: HogNoise is on 0.15.5, and the template's checks and skills move on without it
**Raised:** [the session journal, 2026-12-13](../../journal/2026-12/2026-12-13-HogJonny-AMZN-0652.md): the template's session announced [v0.16.0](https://github.com/HogJonny-AMZN/ai-first-template/releases/tag/v0.16.0); the owner, *"yes to both"*, to boarding it after increment 3

0.16.0 gives tickets statuses, dependencies, criteria, a proof and an activity log. It checks each pull request's
`**Board:**` line in CI, and adds work streams (`## Where it stopped`, `make streams`, the skill
`pick-up-where-it-stopped`), a pre-push guard, harness denies for an agent's merge and force-push, and `make doctor`.

The steps are `updating.md`'s *0.16.0* section. The template's session named where a reader trips:

1. Run `framework_sync.py --update`, sync, then `make adapters`, which the update does not run.
2. Write the session's journal entry before `make check`, or it stops at `journal-branch` before the tests.
3. Port the workflow: the `jq -er` filter, `persist-credentials: false` on the checkouts (the `changed` job needs a new
   `with:` block), and the test job's `timeout-minutes` from 15 to 25. Five workflow test cases fail until it is done.
4. Port the board README's example ticket, since a managed test reads it.
5. Add `stream_rules_from` under `[checks]` in a commit after the update's, dated the day after it, since 0.15.5's
   tools refuse the key.
6. `make hooks` in each clone after the merge.

The 25-minute limit is not urgent here: HogNoise's Windows job takes about 3.5 minutes, and no run has hit the 15.
Anything the update gets wrong goes in a findings log, filed on the template.
