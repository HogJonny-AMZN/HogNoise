# The board's tickets

**Status:** Living. One file per ticket of the board, named `YYYY-MM-DD-<slug>.md` (the UTC day the ticket was written; the
slug lowercase letters, digits and single hyphens). The page a reader sees, [BOARD.md](../BOARD.md), is rendered from these files
by `make board` (`uv run python tools/render_board.py`) and is git-ignored: change the ticket, not the page.

A ticket file is a title line, then header lines, then prose:

```markdown
# The thing the ticket is about

**Section:** now            <- gate, now, next, blocked or icebox
**Owner:** @login           <- who holds it; `none` on a gate or an Icebox ticket
**State:** In review: the review's two findings are fixed   <- opens with its ticket status, then free text
**Decider:** @login         <- a gate only: who closes it (anyone on the roster when absent)
**Cost:** 2 d               <- an Icebox ticket: a number or a range and a unit, then an explanation if you like;
                               `unsized: <reason>` when no one can size it yet; a Closed or Dropped ticket may leave it out
**Verdict:** Good           <- an Icebox ticket; any ticket but a gate may keep it
**Raised:** [where](../../journal/README.md)   <- an Icebox ticket: a link to where the idea was said
**Waits on:** [the ticket](<ticket file>.md)   <- next, blocked or icebox: the ticket whose landing would change this one's decision
**Kind:** feature           <- feature, task, bug, document or chore, or a kind a module declares
**Parent:** [`<parent id>`](../<parent id>.md)   <- a child ticket only: its folder's ticket
**Depends on:** [`<ticket id>`](<ticket file>.md), ...   <- must be Landed before this starts
**Pull request:** [#123](https://<host>/<owner>/<repo>/pull/123)
**Proof:** `tests/test_x.py::test_y`   <- the evidence that it is done; a Landed ticket names it
**Rules:** `PY-LOG-002`     <- the rule IDs it applies or relies on
**Tests:** `TC-012`         <- a test plan's case IDs
**Question:** @login: which of the two layouts?   <- who answers, then the question; a Blocked ticket asks one

The prose the ticket needs, with its links.

## Acceptance criteria

- [ ] what must be true for it to land

## Where it stopped

- **Line:** `feat/the-thing`, pushed; #123
- **Half-built:** the review's second finding: its fix is written, its test is not
- **Next:** write the test for the second finding, then ask for the review again

## Activity log

- 2026-12-06 14:05 | @login | In progress | Started.
```

The `<-` notes are not part of a file. A line its section does not allow is refused: a `now` ticket carries `Section`,
`Owner` and `State`, and may add `Cost`, `Verdict`, `Raised`, `Was owned by` and the lines from `Kind` to `Question`;
`Decider` is a gate's alone, and a gate takes none of the lines from `Kind` on; `Waits on` is refused on `now` and on a
gate. The header ends at the first blank line after it, and a header line written below that, in the prose, is refused
too: nothing reads it there. One in fenced or indented code is an example, and is not read. Every line from `Kind` on,
and the three sections, are optional (but see *Where it stopped*): a ticket written without them is checked as before,
but for its `State` (*The ticket status*, below).

**The ticket status.** `State` opens with one word from a fixed list, then free text (`ticket-status`):

| Status | Sections | Meaning |
| --- | --- | --- |
| Draft | next, icebox | Proposed, not approved |
| Ready | next, now | Approved; may start once its `Depends on` have landed |
| In progress | now | Being worked |
| In review | now | A pull request is open for it |
| Changes requested | now | A review asked for changes |
| Blocked | blocked | Cannot continue without an answer; carries a `Question` |
| Landed | now | Done; names its pull request, and its `Proof` |
| Closed, Dropped | any | Not done, on purpose |

A gate closes by a person's decision and keeps a free `State`. Every other ticket opens its `State` with a status, one
written before the statuses too: until 0.18.0 that ticket's free text was a warning, and from 0.18.0 it fails.
`uv run python tools/check_docs.py --ticket-status-list` lists each ticket whose `State` opens with free text, with the
word to write, and runs no other check.

**Depends on, Waits on.** `Depends on` is execution: this cannot start (In progress, In review, Changes requested)
before that has landed, and the dependencies form no cycle (`ticket-depends`). `Waits on` is a decision's wait. A ticket
may have both.

**Landing a ticket in the new form** ticks every item of its `## Acceptance criteria`, or says why one was not done as
`*(not done: reason)*` (`ticket-criteria`), and names its proof in a `Proof` line (`ticket-proof`). A Blocked ticket
asks its `Question` of a person on the roster (`ticket-question`).

**The activity log** is append-only: a line on the default branch is never edited or removed (`ticket-log`, which reads
the base with git); a correction is a new line at its end. When the default branch took a line while a pull
request added its own, the two may be merged by day: the branch's line goes among the default branch's by its
date (and its time on the same day), between the nearest of theirs that have a date, and each of theirs stays unedited and in its order. The journal stays the session's story; the log is the
ticket's own history, one line per event.

**Where it stopped.** A ticket in flight (In progress, Changes requested, In review or Blocked) says where its work
stopped, so that anyone can pick it up: a `## Where it stopped` section before its `## Activity log`, of three lines,
each once and in this order, none empty:

```markdown
## Where it stopped

- **Line:** `feat/the-thing`, pushed; #123 (draft)
- **Half-built:** what exists and is not finished, or nothing
- **Next:** the first step of whoever picks it up
```

`Line` is the branch and whether it is pushed, in one of these forms: `no branch yet`; `` `<branch>`, pushed ``;
`` `<branch>`, not pushed ``; or `` `<branch>`, pushed; #<n> ``, where `#<n>` may also be written as a link to the
pull request (a URL ending `/pull/<n>`); a pull request may be followed by `(draft)` after a space. The words
match in any case, and the branch is a name git takes. A pull request needs `pushed`, and one that the ticket's
`Pull request` line contradicts is a finding. A line indented two spaces or more continues the line above it.
The section is a snapshot, not a log: it is rewritten in the work's own commits as the work moves, and its history is
in the activity log and in git. The `ticket-stopped` check holds it from the day `checks.stream_rules_from` in
`framework.toml` names: a ticket in flight whose newest dated activity-log line is on or after that day carries the
section, in this form; a gate, a parent and a ticket with no dated log line are not held. A ticket that carries the
section is in the new form, so the rules that read a missing line hold it.

**Handing a ticket over.** Anyone on the roster may pick up a ticket in another holder's stream, on the word of the
person they work for, as the `pick-up-where-it-stopped` skill's pick-up says: in one commit on the branch that will
carry the work, `Owner` becomes the new holder, the lane line becomes the new holder's lane or is removed for a bare
login, a `Was owned by` line names the
previous holder (appended, comma-separated, when it is there already), the activity log gains
`- <UTC day> <HH:MM> | @<new> | <status> | Picked up from @<old>.`, and `## Where it stopped` is kept. `make streams`
shows it in the new stream once the commit is pushed; two pick-ups on two branches show as the two-copies warning, and
the people settle which stands.

**A parent and its children.** A ticket with children keeps them in a folder named for its id, beside it:
`Docs/plan/board/<parent id>/`, each child a ticket file with a `Parent` line linking the parent back
(`ticket-parent`). A folder holds its children only, one level deep, and a folder named for a ticket that is not here is
a finding. A child's name follows the default scheme, `YYYY-MM-DD-<slug>.md`, unless the parent's `Kind` is one a module
declares with its own scheme (below). A ticket id is unique on the board, children included. The board page lists a
parent once, with its children's counts by status and a link to their list in its *Children* section; the children are
not in the sections or the view by owner, so a pipeline's dozens of items never swamp the board.

**Lines a module declares.** A module, or an installed layer such as the ai-studio, adds its own ticket lines, kinds and
child id scheme as data, in the repository's `framework.toml` (`tools/ticket_schema.py` reads them; the manifest is the
template's, so they do not go there):

```toml
[[ticket_field]]
name = "Attempts"        # the header line's label; never a core line's (`Cost` stays the Icebox's estimate)
module = "ai-studio"     # a template module: applies while it is on; any other name: while it is declared
sections = ["now"]       # where it may appear
form = "integer"         # text | integer | number | login | link | list | bool | choice
# choices = [...]        # with form = "choice", and only then

[[ticket_kind]]
name = "feature-epic"    # a Kind beyond the five
module = "ai-studio"

[[child_ids]]
module = "ai-studio"     # the folders of a parent whose Kind this module declares
pattern = "<PREFIX>-NNN-<slug>"   # tokens YYYY-MM-DD, <PREFIX>, N (a digit each, or more), <slug>
```

A declared line is held to its form and sections (`ticket-field`); a line nothing declares, or one whose module is off,
is refused as an unknown line.

**A ticket's lane.** One declared field may carry `lane = true` (form `text` or `choice`): its value is the lane the
ticket is worked in, and the streams show the ticket in its owner's stream of that lane
([the journal standard](../../standards/journal.md), *Lanes*). When the roster declares a lane and no field carries
`lane = true`, the template declares `Lane` itself (text, in Now, Next and Blocked), and from the key's day
(`checks.lane_rules_from`) its value must be a lane of the ticket's `Owner`, live or retired, compared without case. A
field named `Lane` without `lane = true` keeps the template from declaring its own, so once a row declares a lane it is
a finding at `framework.toml`: mark it, or rename it. A fork's own lane field is not held so yet: a value off its
owner's row is a warning.

**A ticket's id** is its file name without `.md`. Once the ticket is on the default branch the file is never renamed or
deleted (the `ticket-kept` check compares the tree with the base, children included): its title may be reworded, its
name may not. Before then a rename is free, and is how two branches that chose the same day and slug are reconciled.
Every design, spec and plan names its ticket in a `**Board:**` header line,
``**Board:** [`<id>`](<path to this file>)``, or `none (reason)`; the board page lists, under each ticket, the files
that name it.

**Moving a ticket.** Pulling an Icebox idea forward edits its ticket file in place, never a second ticket on *Now*: `Section`
becomes `now`; `Owner` becomes the login that takes it (an Icebox ticket may say `none`, a *Now* ticket may not); `State` is
rewritten; a `Waits on` line is removed, because the wait has been decided; `Cost`, `Verdict` and `Raised` stay as
history. The same holds for a ticket moved to *Next* or *Blocked*, which keep a `Waits on` line that still applies. Work
lands from *Now*: a ticket whose state says `Landed` in *Next*, *Blocked* or the Icebox is a finding (`board-state`), and so
is a `Queued` ticket in *Now*.

**A wait on other work is a `Waits on` line**, not prose. The `waits-on` check fails when the ticket it links is done, so
the ticket is decided again; a wait written as prose is checked by nothing.

A ticket is work in this repository. Work in another repository goes on that repository's board, even when it was said here;
a ticket here names another repository only as the evidence for a change to this one, or links that repository's ticket when it
waits on it (`Docs/standards/workflow.md`, *Standing rules*).

Before adding an Icebox ticket, search these files for the idea: two people must not start one piece of work. The docs check
holds every ticket to its section's lines (`Docs/standards/definition-of-done.md`, the `board` row of its table, and the
`ticket-*` rows after it).
