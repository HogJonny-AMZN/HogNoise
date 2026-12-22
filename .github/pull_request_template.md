<!--
Title: what is now true -- e.g. "Rate limiter: requests over the limit are refused with a retry hint (plan task 3)".
Branch: type/<slug> (feat, fix, docs, chore). A person on the roster merges and deletes the branch.
Delete any section that has nothing in it, but never *Review*.
Every pull request, issue and file mentioned here is a link that opens: a file by its address on this branch, never a
relative path, which a description does not resolve (Docs/standards/workflow.md, "Every reference is a link that opens").
-->

**Board:** <!-- the ticket this lands, closes or adds, by its id, as a link to the ticket file on this branch (on GitHub: [`<ticket id>`](https://<host>/<owner>/<repo>/blob/<branch>/Docs/plan/board/<ticket id>.md)); "none (reason)" is an answer, an omission is not; a batch lists each of its tickets, on this line or as a list directly under it (an item that opens with a bold label ends the list), and *What changed* has one block per ticket. This pull request changes each ticket it names, its State or its progress (a criterion ticked, a log line), so the record merges with the work: CI's commits job reports one it does not -->
**Review round:** <!-- the round of review this pull request is in, from 1: a round is a review and the fixes it asks for. After the third that fails, the work goes to a person on the roster with what was tried, never a fourth round by the same author (the review-and-pr skill) -->
**Person time (minutes):** <!-- each person's minutes on this pull request, review and decisions included: `@login 20, @login 5`. The cost an AI-first repository exists to bring down -->

## What changed

<!-- What is now true that was not. Lead with the result, not the process. Name the plan task. -->

## Verified

<!--
What ran, where, and the artifact it left: `make check` and its verdict, the tests, the pictures or logs. A claim
comes after the evidence exists. Numbers without a command are estimates; quote a number with its commit.
-->

## Measured

<!--
Optional: only if this pull request claims a measurement. Before and after, taken back to back on the same machine, with the
command that produced each. A comparison against an old capture is not a comparison.
-->

## Decisions

<!--
Every two-way-door decision made on this branch: the autonomy protocol's record (Docs/standards/definition-of-done.md).
The merge is the review, by whoever merges, so a decision not listed here was not reviewed. MORE THAN 8 means the pull request is
too big: split it. One-way doors do not belong here; they stop work and get asked. Quotes, with the login, where a person decided.
-->

| Decision | Alternative | Why | Reverse cost |
| --- | --- | --- | --- |
| | | | |

## Open questions

<!--
Each question a person must answer before this merges, naming who answers by roster login: `Q1 (@login): ...`. The
answer goes under it, naming who answered: `A1 (@login): ...`. Nothing merges with a question open: CI's commits job
reports a question with no answer. It reads the description from the forge when its job runs, so re-run the failed job, or push again, after an answer is written.
"None." when there are none.
-->

## Wrong along the way

<!-- Beliefs, records or measurements that did not survive. This is the research record, not an apology. -->

## Review

<!--
Never delete this section, whatever the tier (Docs/standards/definition-of-done.md, "Which review runs"). Start with
`Tier: <tier> (<the reason tools/review_policy.py tier gives>)`, then `raised: <why>` when a person raised it, then
`Reviewers:` and each that gave a review: deliberate review, automated review, another model by name; `no AI review` on
the none tier; `owed` until the deliberate review is posted. Say in a few words when an automated review asked for
refused or had not come by the merge. Then, for ordinary and significant, the deliberate-review skill's score table, each
finding fixed or declined with the reason, and a reviewer not on the forge with its findings under its name.
-->

## Not covered

<!--
What this does not verify, test or change, said plainly. An open gate is stated, never implied. A defect found here and
not fixed here is a tracker issue opened before this merges (or, for a review that posts after the merge, before the
session ends): name its number.
-->

---

<!--
This checklist stays in the description and is never deleted. Tick a box only after checking it against the head commit.
A box that cannot be true in this repository (no CI run here, say) stays unticked, with the reason on its line:
"(not run: no CI for this repository)". Read the boxes again after every push that changes the head.
`tools/review_policy.py remedied` reads every box against this template at the head: a box missing, or left
unticked with no reason in parentheses on its line, in any words, is a finding; so is a ticked `make check` box
whose *Verified* does not name the head, and a ticked last box over more than 8 decisions.
-->

- [ ] `make check` passes locally, **run unpiped** and its verdict read: the commit it names is this pull request's
      head and its tree was clean, or *Verified* says what changed since and why that cannot matter; either way,
      *Verified* names the head
- [ ] CI green on every leg, read with the forge's checks command, not assumed
- [ ] New terms: every word this coins (a module, type, enum value, level, kind, CLI verb, document type) has its glossary
      row, and each new design, spec or plan ends with a `## Terms introduced` section (or says None)
- [ ] Docs match reality, as the definition of done lists them: the board, the plan task, the spec, the journal, the handoff,
      the ledger if the process failed
- [ ] Review: `tools/review_policy.py tier` run, its tier's review posted, every finding answered, and
      `tools/review_policy.py remedied` passes
- [ ] Error paths: code here that reads the filesystem, runs a subprocess, calls the network or parses text it did
      not write has a test for each case of `Docs/standards/testing.md`'s *Error paths* that applies, or *Verified*
      names the case and why not, as the review's *Error paths* table does where it ran
- [ ] Every two-way-door decision is in *Decisions*, and there are no more than 8
