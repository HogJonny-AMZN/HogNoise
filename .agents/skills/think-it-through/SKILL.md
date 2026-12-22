---
name: think-it-through
description: Take a request that is only the gist to a design a person has locked, by reading first, reporting options with a recommendation, and asking only what changes what gets built. Use when a request is a sentence or a few bullets of intent, when a person says help me think it through, or before writing a design.
---

# think-it-through

**This project's additions** go in `project.md` in this skill's folder, when it has any. When that file is there, read
it before you follow this skill: an extension adds rules and never weakens these. To relax or contradict a rule here,
override this file in `framework.toml` with a reason that names the rule.

Adapted from `brainstorming` in [obra/superpowers](https://github.com/obra/superpowers) at `22f0b463e7a5`,
Copyright (c) 2025 Jesse Vincent, under the MIT licence: [NOTICE.md](../NOTICE.md).

A gist taken as a work order gets the first idea built, not the best one. The rule is in
[the workflow](../../../Docs/standards/workflow.md), *A gist is analysed before anything is designed or built*; this
is the procedure, from the request to a locked design.

## 1. Is it a gist?

Ask what is actually known. If everything that matters is in the request (a locked design, a spec, a plan task, a
fault with its fix agreed), it is not a gist: say so, and go on at the stage the work is at. That is not leave to
build: a locked design still needs its spec and its plan.

If it is light for what it asks and does not say, ask in the workflow's words whether to think it through, and go
by the answer.

## 2. Read before asking

Read what the person pointed at and what it connects to, until you can say how it works today and what the change
touches. Never ask what the repository answers, and never reopen a decision it records: the decisions, the
glossary and the handoff are read first.

## 3. The report

The answer to a gist is one report, with the five parts the workflow lists. The craft of each:

1. **The request, restated**, with what you found that bears on it: a constraint, a conflict with something
   decided, a cheaper way to the same end.
2. **The options**, and at least one alternative the request did not name. Drop the weak ones before showing any:
   three real options are better than six.
3. **The pros and cons of each**, as costs and consequences, not adjectives.
4. **The open questions**, each with what its answer would change. A question whose answer changes nothing is not
   asked.
5. **A recommendation.** The report ends in the recommendation, so the person decides from a position.

Nothing is designed or built from the report. The person's pick starts the design.

## 4. Ask only what changes what gets built

Anything else is your call. State it with its reason, as a proposal the person can correct, and go on. Where a
question is needed, one that offers its choices is easier to answer than an open one.

## 5. The ground a design covers

A list to check, not a script to recite: what kind of thing it is; why now; what success looks like; the goals;
what is out of scope; what it must never do; what exists already and is reused.

**When it grows, stop and say so.** Several independent pieces are ordered and taken one at a time, each as its
own increment.

## 6. Play it back, then write it

Play the design back in parts, each as long as it needs. Only the person's words are recorded as theirs. A choice
you made is recorded as yours, with its reason, never as agreed.

Then write the design where and how [the workflow](../../../Docs/standards/workflow.md) says: under `Docs/design/`,
with its status, its ticket, its *Terms introduced*, and an ADR for each one-way door it decides. What it leaves
for later goes under *Not in this increment*, each item with its board ticket or issue, or `No ticket: <reason>`
(the workflow, *Deferred work is tied to the board*): an idea said out loud is an Icebox ticket. Read it once
more for a line that decides nothing, a contradiction, and a requirement that can be read two ways.

## 7. The builder check

Before the person reads a design or a spec, a reviewer who has not seen the author's reasoning reads it as the one
who must build it. That is a role, not a tool, as in [deliberate-review](../deliberate-review/SKILL.md). Give the reviewer
the document and the files it builds on, and not your account of either. Ask it to:

- check each statement about the repository against the file, and run what can be run;
- sort every question it would have into three: answered by the text or the repository (say where), minor (the
  author decides, and marks it in the document as their call), and the person's;
- name each acceptance item that cannot be tested as written.

One round: fix what it found, bring the person's questions in one message, and hand the document over with
the calls you made. With no such reviewer, say the check is owed; do
not do it yourself and call it done.

## 8. The lock

Approval covers what was shown. A yes to an idea is not the lock of a document not yet written, and a ticket's yes
is not a lock either. A person on the roster locks the design, and nothing is built before that.

## Thoughts that mean stop

| The thought | What it means |
| --- | --- |
| "It is clear enough, I will start" | A gist was taken as a work order. Section 1 |
| "I will ask, to be safe" | If the answer changes nothing built, it is your call. Decide and say so |
| "They agreed to this" | Did they say it, or did you? Record a choice of yours as yours |
| "The first idea works" | Where is the alternative the request did not name? |
| "I checked it myself, as the builder would" | The author cannot be the fresh reader. The check is owed |
| "They said yes" | To what was shown. The written design is not locked yet |
