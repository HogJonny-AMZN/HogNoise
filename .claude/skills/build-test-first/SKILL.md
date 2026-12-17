---
name: build-test-first
description: Build an accepted plan's tasks, or one change with no plan, with each test written and seen to fail before the code that passes it. Use when a plan is accepted and the build starts, when fixing a fault whose cause is known, or when resuming a build after a break.
---

# build-test-first

**This project's additions** go in `project.md` in this skill's folder, when it has any. When that file is there, read
it before you follow this skill: an extension adds rules and never weakens these. To relax or contradict a rule here,
override this file in `framework.toml` with a reason that names the rule.

Adapted from `executing-plans` and `test-driven-development` in [obra/superpowers](https://github.com/obra/superpowers)
at `22f0b463e7a5`, Copyright (c) 2025 Jesse Vincent, under the MIT licence: [NOTICE.md](../NOTICE.md).

A test seen to fail for the right reason is the only proof that it tests the thing. This is the procedure for the
build stage. What ends an increment is in [the definition of done](../../../Docs/standards/definition-of-done.md),
and how tests are written is in [testing.md](../../../Docs/standards/testing.md).

## 1. Two ways in

- **A plan's tasks.** Read the plan once, whole, and its spec. Check that what each task gives is what the next one
  takes: the same names, the same types. Decide a mismatch now and record it in the plan, beside the task.
- **One change with no plan**: a small patch, or a fix handed over by
  [find-the-cause](../find-the-cause/SKILL.md). Sections 2 and 4 to 6 apply; there are no ticks to keep. (A nit
  changes no behaviour and has no test to write.)

## 2. The cycle

1. **One test of one behaviour**, named for what it shows, using the real code. A test double only where the real
   thing cannot be used.
2. **Run it and see it fail, not error**, because the behaviour is missing. A typo is an error: fix it and run
   again until the failure is the right one. **A test that passes at once is wrong**: it tests what already
   exists. Fix the test.
3. **Write the simplest code that passes**, and nothing more: no option nobody asked for.
4. **Run it, and the tests around it.** All pass, with nothing new in the output. If one fails, fix the code,
   not the test: no test is weakened, skipped or deleted to get to green.
5. **Tidy only while everything passes**, adding no behaviour, inside the task.

**Code written before its test is not proof.** Take the change out, see the test fail, put it back.

**A bug's fix starts with the test that reproduces it.**

**When stuck**, write the call you wish you could make, and its assertion, first. A test that is hard to write is
telling you about the design: too much set-up means the code is tied to too much.

## 3. Task by task

1. **Read the task's text again.** What you remember of it is a summary.
2. **Work the cycle** for each behaviour the task names, with the cases of
   [testing.md](../../../Docs/standards/testing.md), *Error paths*, where the code reads what it did not write.
3. **Compare each result with the line the plan expects.** It matches; or the code is wrong, so find the cause by
   [find-the-cause](../find-the-cause/SKILL.md); or the plan is wrong, so make the smallest change the spec allows
   and record the difference in the plan, beside the task, so a later task reads it.
4. **A task is done** when every test it names exists and has run, the last run passed, and every difference from
   the plan is recorded. Then it is ticked, with what verified it.

## 4. What is run, and when

A task's own tests as it goes; the fast stages after a task
([tooling.md](../../../Docs/standards/tooling.md): `uv run python tools/check.py --fast`); the full gate once, on the
finished tree, alone, and its last line read. What must be green is [the definition of done](../../../Docs/standards/definition-of-done.md)'s.
Not the whole suite after every task, and not only the command a task names.

## 5. Keep going, and when to stop

A two-way door is decided and recorded in the pull request's *Decisions* table, with what it costs if it is wrong.
**A one-way door stops for the person.** Which is which is the definition of done's, *The autonomy protocol*, not
this skill's. A tidy-up outside the task is logged, not done.

Do not stop to ask whether to go on. Stop for a one-way door; for a ninth decision in the *Decisions* table
(the backstop: split the pull request); for a failure with no cause after
[find-the-cause](../find-the-cause/SKILL.md); or when the plan cannot be followed and the spec does not say
what to do.

## 6. After a break

Coming back to a build, trust the record over what you recall: the plan's ticks, the journal and `git log`. Do not redo a task they say is
done; do check that the tree is the one they describe.

## Thoughts that mean stop

| The thought | What it means |
| --- | --- |
| "I will write the tests after" | Then they pass at once, and prove nothing. Section 2 |
| "It is too simple to test" | Simple code breaks, and the test is one minute |
| "I tried it by hand" | Nobody can run that again. Write the test |
| "Keep the code as reference and write the test now" | That is testing after. Take it out, see the test fail |
| "The plan's test passed at once, so on to the next" | The test is wrong. Fix it and record the difference |
| "This task is done, I remember doing it" | Trust the record, and tick only what was verified |
