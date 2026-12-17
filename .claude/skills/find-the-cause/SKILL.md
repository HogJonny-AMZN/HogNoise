---
name: find-the-cause
description: Find why something fails before changing anything to fix it, by making it happen again, reading what changed, and testing one guess at a time. Use when a test fails, a fault is reported, behaviour cannot be explained, or a fix has already failed once.
---

# find-the-cause

**This project's additions** go in `project.md` in this skill's folder, when it has any. When that file is there, read
it before you follow this skill: an extension adds rules and never weakens these. To relax or contradict a rule here,
override this file in `framework.toml` with a reason that names the rule.

Adapted from `systematic-debugging` in [obra/superpowers](https://github.com/obra/superpowers) at `22f0b463e7a5`,
Copyright (c) 2025 Jesse Vincent, under the MIT licence: [NOTICE.md](../NOTICE.md).

A fix made before the cause is known hides the fault or moves it. This is the procedure for finding the cause. The
fix is [build-test-first](../build-test-first/SKILL.md)'s.

## 1. No fix before the cause is known

Most of all when time is short, when the fix looks obvious, or when two fixes
have already failed: those are the times a guess costs most.

## 2. Read, reproduce, and see what changed

1. **Read the whole error**, to the end of the trace, with its line numbers and codes. It often says the answer.
2. **Make it happen again, reliably.** Write down the exact steps. If you cannot make it happen, gather more; do
   not guess.
3. **See what changed**: the diff, the recent commits, the dependencies, the configuration, the machine.
4. **Where there are several parts**, look at what goes in and what comes out at each boundary in one run. Find the
   boundary where the value goes wrong, and only then look inside that part.
5. **Follow a wrong value back** to where it was made, and fix it there, not where it was noticed.

Look inside with the project's logger, as [python.md](../../../Docs/standards/python.md) has it. What was added only
to look is taken out again before the fix is committed; detail the next failure would need stays, at `DEBUG`.

## 3. Compare with a case that works

Find something close that works. Read it completely, not in passing. List every difference between it and the
failing case, however small, before deciding which one matters.

## 4. One guess, one test

1. **Write one guess, "X because Y".** Written, so it can be wrong.
2. **Say what can tell the two cases apart.** Change the thing that differs between the failing case and the working
   one, and say first what result would change your mind. A probe that can only return the answer you expect has
   told you nothing: [the framework ledger](../../../Docs/standards/failure-modes.md), entries 11 (*A probe or check
   that can only return the boring answer*) and 13 (*A control that cannot distinguish the alternatives*).
3. **Test it with the smallest change**, one thing at a time.
4. **If it was wrong, make a new guess**: never a second fix on top of the first.
5. **Say when you do not understand.** "I do not know why" is a finding; a confident story is not.

## 5. Then the fix

The failing test first, by [build-test-first](../build-test-first/SKILL.md): the test that reproduces the fault,
seen to fail. Then one change, at the cause, with nothing else in it.

**After three fixes that failed, stop.** Each fix showing a new problem somewhere else means the design is in
question, not the line. That is the person's to decide: say what was tried and what each attempt showed.

## 6. When no cause is found

Some failures stay unexplained. Do not add a retry, a longer timeout or a wider `except` and call it handled: a
failure is never kept as the empty answer ([python.md](../../../Docs/standards/python.md) and
[testing.md](../../../Docs/standards/testing.md), *Error paths*), and the ledger's entry 15 (*Something failed that
had no business failing*) says not to route around it. Write what was looked at in the journal, say it is not
explained, and open an issue.

## Thoughts that mean stop

| The thought | What it means |
| --- | --- |
| "A quick fix now, and look into it later" | The cause is not known. Go back to section 2 |
| "Just try changing this and see" | A guess with no test of it. Write it as "X because Y" first |
| "It is probably this" | Probably is a guess. Say what result would change your mind |
| "One more fix", after two | Back to section 2 with what the two showed. After a third, stop: the design is the person's |
| "It passes now, so it is fixed" | A test that never failed for the fault proves nothing about it |
| "I will change several things at once to save time" | Then nobody knows which one mattered |
