---
name: batch
description: Build several independent, already decided tickets on one branch, prove them with one gate run and one CI run, and hand a person one pull request with a block per ticket. Use when two or more small fixes or accepted changes are waiting, when a person asks to batch, group or stack work, or when test runs and review are what the work is waiting on.
---

# batch

**This project's additions** go in `project.md` in this skill's folder, when it has any. When that file is there, read
it before you follow this skill: an extension adds rules and never weakens these. To relax or contradict a rule here,
override this file in `framework.toml` with a reason that names the rule.

A gate run, a CI run and a person's read cost about the same whether a pull request holds one change or six. A
**batch** spends each of them once for several tickets. The rule is in
[the workflow](../../../Docs/standards/workflow.md), *Independent, decided tickets are built as one batch*; this is the
procedure.

## 1. Choose the tickets

A ticket may join a batch when all of these hold:

- **It is decided.** A fix whose issue names the fault and the fix, or a change whose design, spec or plan a person has
  accepted. A ticket that still needs a person's choice is not in a batch; it is asked.
- **It is independent of the others.** No ticket needs another's code, and no two rewrite the same lines. Tickets that touch
  the same file in different places may share a batch.
- **It is not one of the three that go alone:** a one-way door; a rename or a rewrite across many files; and a change
  to the gate, a check or the CI workflow itself, which can hide a fault in every other ticket.

Stop at **six tickets or eight decisions, whichever comes first** (the *Decisions* table's limit is the pull request's,
not each ticket's). The batch's release tier is the highest tier of its tickets. Say which tickets you chose and why before
you build, in one line each.

## 2. Build

1. **Tests for every ticket first.** Write them all, run them, and read each one fail for its own reason.
2. **Then the code, ticket by ticket.** After each ticket, regenerate what it made stale (the lock when a managed file
   changed, the adapters when a skill did, in the order the repository's own instructions give), then run the
   fast stages (`make fast`, seconds), not the full gate. A tree with a stale lock or a stale adapter fails
   them, and the commit hook with them.
3. **Commit by ticket where the tickets share no generated file.** Tickets that change managed files share the lock, and one
   that changes a skill shares the generated adapters: a commit for one of them would carry the others' lock. Those
   tickets are one commit, and the description's blocks do the separating.
4. **Regenerate once more on the finished tree**, then run the fast stages again before anything long. A long
   proof started on a tree the fast stages refuse is wasted.

## 3. Prove once

Run the full gate once, alone and unpiped, and anything else the tickets need (day 0, where the template is the
repository) once, on the finished tree. **When that run fails, do not rerun it per ticket**: run the failing test or
stage alone, find the ticket it belongs to, and fix that ticket or take it out of the batch. A ticket taken out goes back to
the board with what was found.

## 4. One pull request, a block per ticket

Open it as the `review-and-pr` skill says, with these differences:

- **The Board line lists every ticket**, and each issue has its own `Closes #N` line.
- ***What changed* has one block per ticket**: the ticket, the change in a sentence or two, and the tests that hold it.
  A person reads the pull request ticket by ticket and can ask for one to be taken out.
- ***Verified* quotes the one gate run** and says it covers every ticket.
- ***Decisions* is one table**, each line naming its ticket.

The tier is the batch's, from the whole diff, and its review runs once, posted and remedied, as `review-and-pr` says.

## 5. When a person wants a ticket out

Take its commit out, or its changes where the tickets share a commit, regenerate, and run the gate again: the proof
was of the tree with that ticket in it. Its ticket goes back to where it was, with the reason.
