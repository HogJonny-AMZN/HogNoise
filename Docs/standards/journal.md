# The journal

**Status:** Living. Managed by the template (the `journal` module): a repository's copy must match, so do not edit it here;
propose a change to the template. How the journal is written, how a session file is named, who is named as its author, and how
its browsable index is made. The files themselves are the project's; [the journal directory's README](../journal/README.md) holds
the table of the older sessions.

**This project's additions** go in `journal-project.md` beside this file, when it has any: an extension adds rules and
never weakens these. To relax or contradict a rule here, override this file in `framework.toml` with a reason that names
the rule.

## The commands

```bash
uv run python tools/render_journal_index.py            # render Docs/journal/INDEX.md (make journal does the same)
uv run python tools/render_journal_index.py --print    # the same text on standard output; writes nothing
uv run python tools/render_journal_index.py --authors  # who committed each session file; never fails the run
```

The page is **derived and not committed**: it is git-ignored, the docs check does not read it, and it cannot drift from the files.
Render it when you want to browse. The command is the interface; `make journal` is a convenience a repository may add (the
Makefile is the project's own file, so a repository that predates the target adds it by hand).

## What goes in it

- **The session's story, for a person.** Say what the developer is actually doing and the outcome they are driving
  towards, and why it matters now; then what moved towards it, and what the person decided. Someone who was not there
  should be able to follow it and care how it ends. Detail serves the story: the file, the finding or the commit
  belongs where it explains a turn in it, and an entry that is only a list of what was fixed is a log, not a journal.
- **Continuous, not retrospective.** At least one file per calendar day, and one per session. Batch at natural breakpoints: the
  test is whether someone reading it later could reconstruct *why*, not just *what*.
- **Beliefs that changed** are the most valuable content: what was believed, what contradicted it, what is true now.
- End an entry with a trailing arrow (`→`) linking the durable artifact it produced, when there is one.
- A session that crosses midnight closes its file with `**Continued in:**` and opens the next day's with `**Preceded by:**`,
  and writes `continued`, or its own words, in the first file's last `Outcome:` (under [the intent rules](#the-intent-rules),
  left `open` it is a finding once the next day's file exists). The
  next day's file is named for the time it opens, in UTC, since the session's start falls on the day before. The
  split is never retroactive: entries are not moved between files. Before appending to a file, compare its day
  with `date -u +%F`: an evening west of UTC is already the next day's file. The docs check warns afterwards (`journal-midnight`, a
  warning that does not fail the run) when a commit of the branch adds a section to a file dated before the commit's
  UTC day ([#315](https://github.com/HogJonny-AMZN/ai-first-template/issues/315)). Two sessions on one day carry `**Ran in parallel with:**`.
- The journal is history: nothing in it is rewritten to match what is true now. A later file corrects an earlier one.
- **Two pull requests open at once from one session** both append to its file, and the second to merge conflicts.
  Stack the second on the first's branch, and say in its description that the first merges first. Work that must merge
  *before* a long-running branch (a template update, a fix the branch needs) does not stack on it: it goes off the
  default branch, and the long branch takes it by merging the default branch in, keeping both sides' journal entries
  and rows.

## A session file

**Each branch brings its own.** A branch whose commits change anything adds or appends to a session file in those
commits (`journal-branch`): the day having a file is not enough when another session wrote it. Write the entry before
the first commit, since the check reads commits and not the working tree. A branch that has a commit and no entry
stages one and commits it: a staged session file counts, so the hook lets that commit through. A branch every
commit of which Dependabot wrote is exempt.

Two name forms are session files, and every check that finds them recognises both:

| Form | Name | Author | Index |
| --- | --- | --- | --- |
| New | `YYYY-MM/YYYY-MM-DD-<login>-HHMM.md`: in the **month folder** of its day, the author's GitHub login (1 to 39 letters, digits or single hyphens), and the session's start in **UTC** (a session continued from the day before: the time this file opens) | Named in each entry, checked against the roster | None: the directory listing is the index |
| Old | `YYYY-MM-DD-session-NN.md`, at the top of the journal directory. Refused for a file dated on or after the day in `checks.journal_rules_from`, when `framework.toml` has one ([The intent rules](#the-intent-rules)) | The owner | A row in the table in the journal README |

Use the new form for a new file, under its month folder (`Docs/journal/2026-11/` for a file dated in November 2026; make the
folder when the month starts); with a day in `checks.journal_rules_from`, `journal-index` refuses an old-form file dated
that day or later. The old form stays valid at the top for every file dated before it, and is never renamed or moved, so no link moves. The two
cannot be confused: the old ends `-session-` and two digits, the new a hyphen and four. A `journal-index` finding: a file that
starts with a date and is neither form, a time that is not a time (`2460`), a day that is not a day, a new-form file outside its
month folder (at the top, or under another month), an old-form file inside one, anything else inside one, a month folder that
is not a month (`2026-13`), or a folder nested below a month folder. `INDEX.md` and the README stay at the top.

A link across a month is an ordinary relative link: `**Preceded by:**` in `2026-11/2026-11-01-ada-0100.md` names
`../2026-10/2026-10-31-ada-2300.md`, or an old-form file as `../2026-10-28-session-01.md`.

```markdown
# Session, 2026-10-27

**Status:** Living (append-only within the session).
**Summary:** One line, at most 200 characters: what this session decided or found.
**Building:** What the thing is.
**For and why:** Who it serves, and the problem they have.
**Done means:** The end state someone could observe.
**This session:** The slice this session means to move.
**Outcome:** open
**Preceded by:** a link to the previous file.   <- optional; **Ran in parallel with:** likewise

### A heading
**By:** @login[, @login ...] · **Agent:** the tool and model   <- the · **Agent:** part is left off when a person wrote it alone
**Said by:** @login[, @login ...]                <- optional; the line directly after the By line
**Board:** [`<ticket id>`](../../plan/board/<ticket id>.md)   <- when the entry is about a ticket

Prose. A quote is tagged at the start of its line: @login: "what was said".
```

- **`Summary:`** is a header line, before the first `###`. It is the link text on the rendered page.
- The five **intent lines** are header lines too, each one line of at most 200 characters, written when the session
  starts and before its first entry ([The intent rules](#the-intent-rules) says from when they are checked):
  - **`Building:`** what the thing is, in the words a newcomer would understand.
  - **`For and why:`** who it serves, and the problem they have.
  - **`Done means:`** the end state someone could observe. Copy these three from the session before, and change
    one when the answer has changed: that change is itself worth an entry.
  - **`This session:`** the slice this session means to move.
  - **`Outcome:`** how that slice ended. Write the bare word `open` when the session starts, and replace it when
    the slice ends: what landed, and what is left.
- A session that moves on to **another slice** adds a second `This session:` and `Outcome:` pair below the first,
  after writing the first one's outcome. The rendered page has a row for each slice.
- An **entry** is a `###` section. Its first non-blank line is the `By:` line; `·` (U+00B7) separates `By` from `Agent`. `Agent:`
  is free text and may be `none`; it is never read beyond being present. An entry a person wrote alone may leave off
  the `· **Agent:** ...` part, `**By:** @login` alone; a `·` that is there needs `**Agent:**` text after it. **An agent is a tool, not a person**: it never appears in
  `By:` or `Said by:`.
- An entry about a ticket names it in a **`Board:`** line in its header (after `By:` and `Said by:`, before
  the first blank line), as a design does: the ticket's id as the link's text. The `ticket-ref` check reads it there,
  the board page lists the entry under the ticket, and `journal-intent` holds the file's open outcome by its tickets
  (below). An entry about no ticket may say `none (reason)`, or leave the line out.
- A pairing session lists both people in `By:`. Several people may write in one file only by editing an entry they author.
- `@login:` at the start of a line tags a quote; write a doc tag such as `@param:` inside code or not at the start of a line.

## The intent rules

A session file that says only what was done cannot be held against what the session meant to do. So a new session
file opens with five **intent lines** in its header, and two findings hold it to them.

**The key.** `framework.toml` says from which day, in its `[checks]` table:

```toml
[checks]
handoff_max_lines = 150
journal_rules_from = "2026-12-10"   # a quoted day, or "off"
```

- **A day** (quoted, `YYYY-MM-DD`): the rules are on from that day, when the `journal` module is on.
- **`"off"`**: the rules are silent, and an update leaves the line alone.
- **No key**: the rules are silent too. `init new` and `init adopt` write the key into a `framework.toml` they
  create, as the day after the run. An update adds it, as the day after the update, to a repository whose
  `journal` module is on and whose file has no key, and says so in a `note:` line; where it cannot add the line by
  a plain edit (a `checks` table written inline) it says that instead, and the line is added by hand. The
  update that first brings this rule is run by the repository's older tool, which does not add it: that
  release's hand steps in [updating.md](updating.md) say to add the line, and the next update adds it where it
  is still missing.

A **new session file** is a session file in its place whose name's date is that day or later. Files dated before it
are never read by these rules, so the day is a start and nothing earlier is rewritten.

**The two findings**, both from the docs check and both silent without a day:

- **`journal-index`**: an old-form file (`YYYY-MM-DD-session-NN.md`) dated that day or later. From the day, a
  session file is in the new form.
- **`journal-intent`**, at each new-form file dated that day or later, when:
  - one of the five lines is not in the header, has nothing after its name, or is longer than 200 characters (the
    summary's limit);
  - `Building`, `For and why` or `Done means` is there more than once;
  - the `This session` and `Outcome` lines do not come in pairs, the slice first;
  - the `Outcome` of a slice that is not the last is `open`: a later slice was started, so say how that one ended;
  - the last `Outcome` is `open`, and the same login has a session file dated on a later day: go back and say
    whether it landed and what is left. A later file on the same day does not count, since two sessions may be
    open at once. This is the login rule, for a file whose entries name no ticket.
  - **The ticket rule**, for a file whose entries' `Board:` lines name tickets on a board in directory form (a link
    that reaches no ticket file, and `none (reason)`, name none, and such a file keeps the login rule): its last
    `Outcome` is `open`, and either a session file of the same login dated on a later day names one of the same
    tickets, or one of its tickets is done (Landed, Closed or Dropped) and the same login has a session file dated
    after both this file's day and the newest day in that ticket's activity log. A later file about other tickets
    does not count, and a done ticket with no dated activity-log line flags nothing by the second case.

`open` is the bare word, in any case; `open: waiting on review` is an outcome with something in it. A line inside a
code fence or an HTML comment, or below the first `###` entry, is not a header line. Neither finding needs a roster.

## The roster

`framework.toml` may have a `[[people]]` table for each person who may be named:

```toml
[[people]]
login = "octocat"
name = "The Octocat"
role = "owner"                 # "owner" or "contributor"; the roster needs at least one owner, and may have several
emails = ["octocat@example.org"]   # the addresses this person commits with, each on the roster once; none: cannot sign a commit
```

**`init new` seeds the owner's row** when its answers carry `owner.login` (the prompt asks for it after the email;
an empty reply gives no login and no roster): the row above, with the owner's name, `role = "owner"` and the owner's
email, appended to the `framework.toml` it creates. A `framework.toml` already in the target is kept as it is, and the
run says no roster was seeded. Everyone else, and a second address, is added by hand.

A repository with **no roster is not checked for authorship**, and nothing else changes for it. With one, the docs check's
`journal-author` finding names a file whose login, entry authors, `Said by:` logins or `@login:` quote tags are not on it, a
file with no usable `Summary:`, an entry without its `By:` line or with one it cannot read (the finding names the part), or a `##` heading (an entry is a `###`
heading, and what follows a `##` one would be checked by nothing). Logins compare ignoring case, as GitHub does.

The roster also decides **who may commit**. The `commit-msg` hook accepts a `Signed-off-by` from the owner in `project.json`
or from a person on the roster with their `name` and one of their `emails`; a person with no address cannot sign. So adding a
row with an address lets that person commit, and anyone on the roster may merge that row: it is where a review is most worth
asking for. The rules are in [definition-of-done.md](definition-of-done.md) (*Identity* and *Who merges and who decides*).

Two limits are stated, not hidden. The roster is **evidence, not proof**: a squash merge or a rebase rewrites a commit's author,
and nothing proves an agent wrote what its entry says. And a decision a gate reserves for a person is judged in review, not by a
check. `--authors` compares each file with the commit that added it and prints a note where they differ; it reads git history, so
it says it skipped on a shallow clone, a repository with no commits, when git is absent, or when it cannot read the
configuration or the journal directory, and exits 0 each time. A file renamed later is attributed to
the commit that gave it its current name, because git sees a rename as an add of the new name.

## Two sessions that start in the same minute

Two sessions of one login that start in the same minute choose one name, and git reports an add/add conflict when the second
arrives. That is loud and cheap to fix (rename one by a minute), which is why the name does not carry a random part.
