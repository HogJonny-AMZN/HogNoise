---
name: journal-rollup
description: Draft a report of a week of the journal, or of a range of days, with a summary, what is new, the work by outcome and the common goal, written from facts a tool gathers and left as a draft for a person to edit. Use when asked for a status update, a weekly report, a rollup of the journal, or what the work came to over a period.
---

# journal-rollup

**This project's additions** go in `project.md` in this skill's folder, when it has any. When that file is there, read
it before you follow this skill: an extension adds rules and never weakens these. To relax or contradict a rule here,
override this file in `framework.toml` with a reason that names the rule.

A **journal rollup** is a draft report of what a period's work came to, for a person to edit and send, written from
the **rollup facts** a tool gathers. It is about the work and its outcomes, never the people.

## 1. Run the tool

A week runs Saturday to Friday, in UTC days. Run the form the person asked for, from the repository's root:

```text
uv run python tools/journal_rollup.py                                  # this week
uv run python tools/journal_rollup.py --week 2026-12-02                # the week that day is in
uv run python tools/journal_rollup.py --from 2026-11-01 --to 2026-11-30
```

It prints what it read and where it wrote: `.temp/journal-rollup/<folder>/facts.json`, in the **transient folder**,
which git ignores. If it exits 2 it printed one line saying why: give the person that line and stop.

## 2. Read the facts, and nothing else as a source

Read `facts.json` whole, in parts where it is long. **A statement that is not in the facts is not in the draft**: not
from memory, the conversation or the repository's other files. The lines the tool printed are facts too.

`work` is the session files: each has its `summary`, `intent`, `slices` and `entries`, and an entry's `text` is the
main source. `tickets` are the tickets those entries name. `default_branch` holds the commits and tags dated in the
period. Nothing joins a commit to a ticket or a session but a number both name (`#12` in a merge's subject and in an
entry or a ticket's state): join by that, never by similar wording.

## 3. Write the draft

One markdown file beside the facts, in this shape:

- **The title**: `# The week ending Friday <day>` for a week, `# <first> to <last>` for a range.
- **The first lines, quoted** (`>`): that this is a draft, the day it was made, the period in UTC, for a week whether
  it is over, and how many of its session files have no intent lines. End with "Edit it before it goes anywhere."
- **`## Summary`**: a short paragraph a reader who reads nothing else can stop after.
- **`## What is new`**: what a reader can now use or rely on.
- **`## The work, by outcome`**: each piece of work, the outcome it drives towards, and where it stands.
- **`## The common goal`**: the theme the period's work has in common.
- **`## What this draft could not say`**: section 5.

Each part ends with one `Sources:` line for the whole part, never one for each piece of work: the period's days, the
tickets by id, the commits and tags.

## 4. The rules

- **The work, not the people.** Nothing is counted, ranked or compared per person, and nothing ties a login to a
  day or says how long anyone worked. Every piece of work names who drove it, once ("Driven by @login", from its
  entries' `by`); a login appears nowhere else.
- **What is new needs evidence dated in the period**: a merge commit (`landed` is `at this time`) or a tag. A
  commit whose `landed` is `not known` is listed apart, as committed in the period and not known to have landed in
  it. A ticket's state is today's and dates nothing; neither does a slice's outcome that says something landed.
- **Work that is not finished is in flight, never late.** A slice whose `outcome.state` is `open` or `none` is in
  flight; say where it stands.
- **Group the work** by ticket where entries name one, then by a session's purpose (its intent lines and slices),
  then by summary and title, saying so.
- **The common goal is an overview**, a sentence or three. Where the work has no common theme, say so.
- **Keep the facts' words.** Shorten, never embellish or generalise; where two facts disagree, say both.

## 5. What the facts could not say goes in the draft's last part

- Git's reason, where `default_branch.could_say` is false: then nothing in the draft claims that anything landed.
- Work that a ticket or a session says landed and that has no commit in the facts.
- Each item of `could_not_read`, with its reason.
- That ticket states are as of the day the facts were made; and each ticket that is `missing` or was not read.
- Each item whose `cut` is true: the draft saw only its beginning.
- For a week that is not over, that the draft covers it only up to the day it was made.

Where there is nothing of a kind, say so plainly.

## 6. Never write over a draft

Write `report.md` where the folder has none. Where it has one, write `report-2.md`, then `report-3.md`, the first
number that is free, and say which file was written and why. A draft that is there is a person's work.

## 7. Hand it over as a draft

Say where the draft is, and that it is a draft: the person edits it and owns what is sent. Say that `facts.json`
beside it is **not for sharing**: anyone who opens it could count who wrote what, which is why it stays where git
ignores it. Send nothing anywhere; posting a report is the person's act.
