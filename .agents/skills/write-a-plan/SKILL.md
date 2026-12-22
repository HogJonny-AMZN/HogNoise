---
name: write-a-plan
description: Turn an accepted spec into a plan of small tasks, each with its own test and a result that can be checked, written for a builder who has seen neither the code nor the spec. Use when a spec is accepted and before any code, or when a plan in progress has to be rewritten.
---

# write-a-plan

**This project's additions** go in `project.md` in this skill's folder, when it has any. When that file is there, read
it before you follow this skill: an extension adds rules and never weakens these. To relax or contradict a rule here,
override this file in `framework.toml` with a reason that names the rule.

Adapted from `writing-plans` in [obra/superpowers](https://github.com/obra/superpowers) at `22f0b463e7a5`,
Copyright (c) 2025 Jesse Vincent, under the MIT licence: [NOTICE.md](../NOTICE.md).

A plan is where the decisions that only you can make are written down, so the build does not make them again and
differently. Where a plan lives, who accepts it and what a ticked task means are in
[the workflow](../../../Docs/standards/workflow.md); this is how to write one.

## 1. Who it is for

Write for someone who has seen neither the code nor the spec, and who is capable. Record what only you decided:
the files, the names, the signatures, the spec's values, and the test that proves each. Leave out what any
competent builder would do anyway.

## 2. Map the files first

Before any task, list each file the build creates or changes, with its one responsibility. Follow the patterns
already in the repository. Things that change together live together. Names the tasks share (a function, a
constant, a fixture) are fixed here, once, so every task uses the same one.

## 3. Tasks and steps

- **A task is the smallest piece with its own test.** Split only where a reviewer could refuse one task and accept
  its neighbour. Fold set-up and documents into the task that needs them.
- **A step is one action with a result that can be checked**: the command, and the line that means it passed.
- **A task says**: the files it creates and changes; what it takes from earlier tasks and gives to later ones, as
  exact names; its steps, test first; and the spec section it answers.
- **The spec's constraints are copied, not paraphrased**: a limit, a message, a name, an order. A paraphrase is a
  second version, and the build follows the plan.
- **The error cases are named in the task**, from [testing.md](../../../Docs/standards/testing.md), *Error paths*,
  for code that reads the filesystem, runs a subprocess, calls the network or parses text it did not write.

## 4. Two opposite failures

**A plan longer than its code has written the code.** It was not run, so it is wrong in ways only the build will
find, and the builder will copy it. Say what to build and how to prove it.

The other failure is a line that decides nothing: "handle edge cases", "add tests", "as appropriate". Either say
which cases, or leave the line out.

## 5. The header and the close-out

The header has the plan's `Status` (the docs check requires it), its `**Board:**` line and a link to its spec,
and the plan carries a *Terms introduced* section ([the workflow](../../../Docs/standards/workflow.md),
*Standing rules at every stage*). What the plan leaves for later goes under *Not in this plan*, each item with its
board ticket or issue, or `No ticket: <reason>` (the workflow, *Deferred work is tied to the board*).

The close-out is tasks too, the last ones: the plan's ticks with their verification, the spec amended with what
the build found, the journal, the handoff, the board. Opening the pull request is
[review-and-pr](../review-and-pr/SKILL.md)'s, and the plan names it, not its commands.

A task that will not be done is marked
`*(not done: reason)*`, on one line ([updating.md](../../../Docs/standards/updating.md) describes the mark).

## 6. Try it, then read it back

**Run each task's commands in order**, each against the tree that task will see, before the plan is proposed: the
trial run the workflow asks for. A command that was only read has not been tried. Carry the trial through the
documents' tasks, with the docs check run on them.

Then read the plan back against the spec:

- every section of the spec has a task, and every acceptance item has the test that proves it;
- every name agrees from task to task;
- the length fits the spec. A section left empty on purpose says so: it shows you looked.

The plan is proposed to a person on the roster, and nothing is built before it is accepted.

## Thoughts that mean stop

| The thought | What it means |
| --- | --- |
| "I will write the code out in the plan, to be safe" | A plan longer than its code. Say what, and how it is proved |
| "The builder will know what I mean" | The builder has seen neither the code nor the spec. Write the name |
| "Roughly what the spec says" | Copy the constraint. The build follows the plan |
| "The commands are obviously right" | Run them in order. That is the trial run |
| "Close-out is not really a task" | Then it is not done. It is the last tasks of the plan |
