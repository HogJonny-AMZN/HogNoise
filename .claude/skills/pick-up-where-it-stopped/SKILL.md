---
name: pick-up-where-it-stopped
description: Say, at the start of a session, whether any work stream changed or stalled since this person's last session, offer to pick a ticket up, and name decided tickets that could share a batch with the work about to start. Use after reading the handoff, when asked what is next, or when asked what others are doing or where some work stopped.
---

# pick-up-where-it-stopped

**This project's additions** go in `project.md` in this skill's folder, when it has any. When that file is there, read
it before you follow this skill: an extension adds rules and never weakens these. To relax or contradict a rule here,
override this file in `framework.toml` with a reason that names the rule.

A work stream is the chain of not-done tickets one holder carries; each ticket in flight says in its
`## Where it stopped` section how far the work got. This skill tells a person, once at the start of a session, whether
anything in the streams moved or stalled since their last session, and hands a ticket over when they say so.

## 1. Run the brief

```sh
uv run python tools/render_streams.py --brief --me <your login>
```

`<your login>` is the person's login on the roster (`framework.toml`, `[[people]]`). Add `--lane <your lane>` when the
session has one (`AGENTS.md`, *Know your lane*): that lane's stream is then this session's own, and "your last
session" is that lane's. Once this session's journal file is written, add `--session <this session's file>`, so the
file is left out of what "your last session" means. The
brief fetches from origin first; offline it says the fetch failed and goes on with the local refs.

## 2. Nothing printed

Say nothing about the streams, and go on with the session. Silence means nothing changed and nothing stalled.

## 3. Lines printed

Tell the person, in one sentence, how many tickets changed and how many stalled, and ask whether they want the view.
On yes, run `make streams` and show its output. It also writes the streams page, `Docs/plan/STREAMS.html`.

## 4. A pick-up

Only on the person's word, for the ticket they name, and in one commit on the branch that will carry the work:

1. `Owner` becomes the new holder's login.
2. The lane line (`Lane`, or the line the repository marks `lane = true`) becomes the new holder's lane, or is removed
   when the new holder is a bare login.
3. A `Was owned by` line names the previous holder; when it is there already, the login is appended, comma-separated.
4. An activity-log line, the time in UTC:
   `- <UTC day> <HH:MM> | @<new> | <status> | Picked up from @<old>.`
5. `## Where it stopped` is kept as it is: it is where the new holder starts.

Push the commit; the view shows the ticket in the new holder's stream from then. Two pick-ups of one ticket on two
branches show in the view as the two-copies warning, and the person settles which stands.

## 5. Work that could share the pull request

When a ticket is about to start, or the person asks what is next, look on the board for tickets that could be built
with it as one batch, by the test in the [batch skill](../batch/SKILL.md): decided (an issue that names the fault and
the fix, or a design, spec or plan a person has accepted), independent of it and of each other, and not one of the
three that go alone. Name each in one line, with why it fits, and ask whether to batch them. Say nothing when none
fits. A ticket that still needs a person's choice is not offered: it is asked.

## 6. What it never does

- Pick a ticket up without the person's word.
- Start a batch without the person's word.
- Edit another login's handoff file or session file.
- Merge.
