# Definition of done, and the autonomy protocol

**Status:** Living. Managed by the template: a repository's copy must match, so do not edit it here; propose a change to the
template. It states what ends an increment and how much to decide alone.

**This project's additions** go in `definition-of-done-project.md` beside this file, when it has any: an extension adds
rules and never weakens these. To relax or contradict a rule here, override this file in `framework.toml` with a reason
that names the rule.

## Principle

**Minimal now, growing with the codebase.** Process that does not catch a real failure is tax. Every rule here exists
because something drifted or broke in one of the repositories this framework was drawn from. The growth ladder at the bottom
says what gets added when; do not add a tier before its trigger.

## DoD: an increment

An increment ends with the docs comprehensively updated so nothing drifts. A checklist item saying "keep the docs
consistent" degrades into a rubber stamp within a month, so as much as possible is mechanised. One command runs every check
that CI runs, in CI's order, except the commit-message job on a pull request ([ci.md](ci.md)):

```bash
make check                      # the same stage list as CI (`tools/check.py --list` prints it; tooling.md explains each)
uv run python tools/check.py    # the same thing without make, for a machine that has none
```

`make check` is a one-line dispatcher over `tools/check.py`, which holds the stage list and logic; a machine without make loses
typing and nothing else. A test asserts that the CI workflow runs the same stages in the same order, so local green and CI
green cannot drift apart. The stages, the git hooks and the Makefile rule are in [tooling.md](tooling.md); the workflow is in
[ci.md](ci.md).

| # | Requirement | Enforced by |
| --- | --- | --- |
| 1 | Tests and lint pass on CI, on every leg. No test is deleted or skipped to get green; a replacement is in the same pull request, named | CI; judgment |
| 1a | Code that reads the filesystem, runs a subprocess, calls the network or parses text it did not write has a test for each case of [testing.md](testing.md)'s *Error paths* that applies to it, or the pull request says which case and why not (the ledger's entries 42 and 43: the checklist existed, and was not applied where the code was written) | The pull request template's checkbox; the deliberate review's *Error paths* table |
| 2 | Hygiene: no identifier on the project's list appears in any tracked file outside the allowlist | The hygiene check, in CI and before every push |
| 3 | Docs match reality: the plan task ticked with its verification, the spec amended if an interface changed, status lines, the project README reflecting the present state (a README that says no code exists after code landed misleads the next reader), the affected topic file, and every new term's glossary row | The docs check (`links`, `status`, `terms`, `vocabulary`); judgment for content |
| 4 | A one-way-door decision has its ADR | Judgment |
| 4a | Every two-way-door decision is in the pull request's *Decisions* table, no more than eight | The pull request template's checkbox; judgment |
| 5 | The journal is appended for this session | The docs check (`journal-index`, `journal-day`, `journal-branch`), plus judgment on content |
| 6 | The handoff reflects the present state when work was interrupted, a decision changed, the state moved, or **the owner stated a preference, constraint or correction** (it has been the review finding on more than one pull request). A session rewrites its own file, `Docs/handoffs/people/<login>.md`, or its lane's, `Docs/handoffs/people/<login>.<lane>.md`, for the context no ticket holds (session truth: the branch, what the next session picks up); the work's own state, what is mid-build on a ticket, is that ticket's `## Where it stopped`. It rewrites the shared `CURRENT.md` only when project truth changed (where the project is, the gates, what the owner said that holds). Its `**Last updated:**` lead changes with it and not otherwise: a documents-only or small pull request leaves the lead alone, so two open pull requests do not conflict on it for nothing ([#409](https://github.com/HogJonny-AMZN/ai-first-template/issues/409)). A lane handoff moves its `Last updated` lead each day its lane works: one session writes it at a time, so it conflicts with no one, and `lane-handoff` asks for it. A per-login handoff does too once its login's row declares a lane: that person's agents then work in lanes, and their own sessions write the per-login file | The docs check (`handoff`, the line limit, `lane-handoff`); judgment |
| 7 | The board is updated when a ticket lands, a gate closes, or an idea is said out loud; a landed ticket keeps its pull request number and its `State:` starts with `Landed` (a ticket file) or its row is struck through (a hand-kept board), never deleted. A board in directory form is one file per ticket under `Docs/plan/board/`, rendered by `make board`; search the tickets before adding one. A landed ticket's `Section` is `now`; an idea pulled forward from the Icebox is its ticket moved, never copied; a wait on other work is a `Waits on` line linking that ticket; a `State` opens with its ticket status, a ticket in flight says in its `## Where it stopped` where the work stopped (`ticket-stopped`), and a ticket that lands ticks its acceptance criteria and names its `Proof` (the board README). When work lands, every ticket and handoff it touches is updated, not only the ticket you came to fix | The docs check (`board`, `landed-rows` for landed tickets, `board-state`, `waits-on`, and the `ticket-status` to `ticket-field` rows and `ticket-stopped` below); judgment (the framework ledger's entry 34, *Work lands and the rows it touched do not move*) |
| 8 | The failure ledger is appended **in the same pull request** when the process failed | Judgment; the ledger's entry for the class |
| 9 | Every review that came is assessed and remedied: each finding fixed, or declined with a reason; every thread replied to; a handled thread resolved, a declined or deferred one left open; `tools/review_policy.py remedied` passes | The `review-and-pr` skill; the tool |
| 10 | The review tier's review ran and is posted on the pull request, and *Review* names the tier (`tools/review_policy.py tier`) and the reviewers | The pull request template's checkbox; the merge |
| 11 | Landed through a pull request a person merges, or an agent the merge policy names | Process: an agent never merges unless the repository's merge policy names it, under its condition |

**A pull request's records are written as they read after its merge** ([#435](https://github.com/HogJonny-AMZN/ai-first-template/issues/435)). What a pull request writes about
itself in the living records (the handoff's lead, a journal entry, a ticket's `State`) reaches the default branch only
by the merge, so it is written in the words that are true there: `was taken in` or `landed in`, then a link to the pull request,
never `being taken`, `in review` or `on the branch`, which leave a records-only pull request to say "taken". What only
the merge knows, its commit and its time, is left out: the link leads to both. The dated fields are the exception: the
day and time on a ticket's activity-log line that moves it to `Landed`, and the day in a plan's `Accepted` status, are
the merge's in UTC, read from the forge's `mergedAt` and never the day of work, so they are written after the merge, and every merge's since the last are written together in one
records-only pull request, not one per merge.

**A session memory is not a record.** It helps only a session that recalls it, and the next session is a different one. If a
process failure can recur it earns a ledger entry or a check that goes red, here and now.

### What the docs check catches, and why each check exists

| Check | The failure it catches |
| --- | --- |
| `control-char` | An invisible control character is invisible in an editor and on the page, and passes every other check: a C0 code but tab and line feed, DEL, a C1 code, a bidirectional embedding, override or isolate (U+202A to U+202E, U+2066 to U+2069), the line or paragraph separator (U+2028, U+2029), the zero-width space, or a byte-order mark after the start of the file. A C0 code is the trace a shell heredoc leaves when it turns a backslash escape into the character (framework ledger 3); a bidirectional control makes a line display other than it reads, in a file an agent takes as instructions. The joiners, the direction marks and the word joiner are left alone: prose uses them. One finding per character, with its file, line and code point |
| `conflict-marker` | A merge left unfinished is committed and pushed, and every other check passes it: a downstream repository's ticket kept git's conflict markers through the commit hook, the gate, the description check and the ticket parser ([#581](https://github.com/HogJonny-AMZN/ai-first-template/issues/581)). A line as git writes it: one that opens with `<<<<<<<`, with `>>>>>>>`, or (the `diff3` style) with seven vertical bars, each alone on the line or followed by a space and a label, or a line that is `=======` alone. It reads every markdown file the docs check reads, and every file git tracks, code included, in which `git grep` finds a candidate line or says it could not read: not an untracked file, such as the `*.orig` backup `git mergetool` leaves, nor LFS content (the `filter=lfs` attribute). git grep reads the working-tree copy of each file in the index, so a new file is read once it is staged, and CI reads the copy that was committed. A file whose first 8,000 bytes hold a NUL byte is taken as binary and skipped: a heuristic on the file as it is on disk, like the test git's merge makes on the versions it merges, not git's own decision, so a text file whose first 8,000 bytes hold a NUL after a merge is skipped as binary even when git merged it as text (a NUL moved forward by the lines the merge took out); a file whose attributes say `-diff`, a lockfile often, is still merged as text and is read. A file with a `working-tree-encoding` attribute (UTF-16, say) is kept by git as UTF-8 and written out in its encoding, a merge's markers included, so git grep cannot see into it: every such tracked file is decoded from its encoding and read, whatever it holds, with a UCS or UTF name read in the byte order it names; with none, in the order a byte-order mark says, and with no mark in both orders, their findings joined (git's iconv writes UCS-2 and UCS-4 big-endian with no mark where it is libiconv, as Git for Windows ships, and in the host's order where it is glibc); a file git grep matched is read as its own bytes too, since git leaves a file as it is when its iconv does not know the name; and one in an encoding Python does not know is a finding, which a `conflict-marker-size` does not opt out: name the encoding by a name Python knows, such as UTF-16LE. A code block is no exemption: git writes markers into a fence as anywhere, and a conflict can span a fence's end. A `=======` that is a title's rule is not a marker unless a conflict above it is still open: directly under a line of text (a markdown or reStructuredText heading's underline), or a reStructuredText over-and-under title's overline (the next line text, the one after it the same `=======`). A file whose `conflict-marker-size` attribute is any positive size other than 7, read as git reads it (ASCII digits, a sign allowed: `+9` and `009` are 9, `12abc` is 7), is read at that size: a file that holds markers on purpose opts out with a line in `.gitattributes`, such as `Docs/guides/merging.md conflict-marker-size=32`, and it is the only opt-out; the attribute also sets the size of the markers git writes into that file for a real conflict, so one is still found. A size below 7 is not searched for, since the search finds a run of seven. A file git grep says it could not read is a finding only when the check cannot read it either, and so is a file git grep names that the check then cannot find: git names an unreadable file from the top of the work tree, and the check takes off the path from there to its root (`git rev-parse --show-prefix`), stopping the run if the file is outside it. A file listed only for its `working-tree-encoding` that is not in the working tree (deleted and not staged, skip-worktree, outside a sparse checkout) is skipped, since it holds no marker there. git runs with `LC_ALL=C` and no `LANGUAGE`, so its messages are English, and a line from git grep that is neither a `warning:` nor an `error:` naming a file stops the run. One finding per line, with its file and line. The ticket parser refuses such a ticket too, at the ticket file's own `conflict-marker-size`, so the board page lists it among its warnings and the attribute is a ticket's opt-out as any file's. Without git (no git, no work tree) only the markdown files are read, and the run says so; a git that fails otherwise (such as git's *dubious ownership*, or an `error:` from git grep that names no file) stops the run, exit 2 |
| `links` | A renamed file leaves every link to it dangling; a link whose case differs from the file passes on a case-insensitive disk and fails on a case-sensitive CI runner; a link that climbs above the repository root passes on one machine and fails on another |
| `fences` | A code fence that never closes hides the rest of its file from every other check, so each of them would pass vacuously over it |
| `status`, `single-status` | Without a status header a reader cannot tell a decision from a hypothesis or a live document from a stale one; the vocabulary is closed (`Proposed`, `Accepted`, `Living`, `Superseded`, `Abandoned`) and covers specs and plans too; a second status further down is invisible to a check that reads the first twelve lines; an entry of `status_exempt` that names no markdown file the check reads is a `status` finding, because a list that is only ever asked "is this document on you?" keeps an entry after its document is gone |
| `status-copy` | A status written beside a link (in parentheses right after it, in parentheses and a colon right before it, or in a table cell of a row that links it) is a copy, and it goes stale when the document it points to moves: eight times in pull requests 21 to 47 it was left behind. It is compared with the target's own `**Status:**`; a parenthesis that names a second status (`Proposed then Accepted`) is history, and the journal and the per-login handoffs (each written by its login alone) are exempt. Link and let the document carry its status |
| `journal-index`, `journal-day` | A session file linked from nowhere is a session that did not happen for the next reader; a handoff dated after the newest journal file means a day that changed the state has no entry. A per-login handoff is held to that login's own new-form files: dated after their newest, or with none at all, is a finding (the session that writes a handoff writes its journal file). A lane handoff, `people/<login>.<lane>.md`, is held so to its lane's files, those whose `**Lane:**` names it; a retired lane's is not held. With `checks.journal_rules_from` set to a day, an old-form `YYYY-MM-DD-session-NN.md` file dated that day or later is a `journal-index` finding: from then a session file is in the new form |
| `lane-handoff` | A handoff nobody rewrites, which the next session trusts. Runs only when the `journal` module is on and `framework.toml` has `checks.lane_rules_from` set to a day (absent or `"off"`: silent): for each live lane on a `[[people]]` row with a new-form session file dated that day or later, its handoff `people/<login>.<lane>.md` exists and its `Last updated` day is on or after that lane's newest session file; and, for a login whose row declares a lane (live or retired), the same of `people/<login>.md` and its files with no `Lane` line. A retired lane, a row with no lanes and a repository with no roster are not held (`Docs/standards/journal.md`, *Lanes*) |
| `journal-author` | A journal that cannot say who wrote an entry, or names someone the project never listed. Runs only when `framework.toml` has a `[[people]]` roster (a repository without one is not checked): each entry of a `YYYY-MM-DD-<login>-HHMM.md` file starts with `**By:** @login · **Agent:** …`, every login it names (and every `@login:` quote tag) is on the roster, the file name's login is too, and the file has a `**Summary:**` line. An entry is a `###` heading, so a `##` heading in the file is reported: what follows it would escape these checks. `Agent:` is free text and never read beyond being present. With `checks.lane_rules_from` a day, a file dated that day or later is held to its `**Lane:**` line too: once at most, not empty, a lane's name written alone, on its login's row (`lanes` or `retired_lanes`), and with the colon inside the bold |
| `adr-index` | An unindexed ADR is invisible to anyone browsing decisions |
| `adr-duplicate` | Two ADRs with one id. A new ADR is named `ADR-YYYY-MM-DD-<slug>.md` (the day it was written; the slug lowercase letters, digits and single hyphens), so two branches never choose one name; the numbered `ADR-NNN-<slug>.md` form stays valid forever and is never renamed. Two branches that each add the next number merge cleanly and collide only here, so the check names both files; a dated name with an unreal day or a slug that breaks the rule is a finding too |
| `board` | A hand-kept board missing a section a reader looks for (Gates, Now, Next, Blocked, Icebox) is a tracker degrading into a list. A board in directory form (ticket files under `board_dir`, `YYYY-MM-DD-<slug>.md`) has a title and the header lines its section needs on every ticket: `Section`, `Owner` (a login, or `none` on a gate or an Icebox ticket) and `State` always; a gate may name a `Decider`; an Icebox ticket needs a `Cost` (a number or a range and a unit, or `unsized: <reason>` when no one can size it yet; a done one, `Closed` or `Dropped`, may leave it out), a `Verdict` and `Raised` (a link to where the idea was said, or `unrecorded (converted YYYY-MM-DD)` on a converted ticket); an unknown or repeated line, a login off the roster, anything in the directory but tickets and a README, and a hand-kept page beside the tickets (two trackers) are findings |
| `landed-rows` | Landed tickets that name no pull request (a ticket file whose `State` starts with `Landed`, or a struck-through row of a hand-kept board) point at nothing once the branch is deleted. A closed gate (decided, not landed) and a ticket that says it closed with no pull request, and why, are exempt (the reason is required: the words alone are not enough) |
| `board-state` | A ticket file whose `Section` contradicts its `State`: moving work forward edits the state, and nothing made the section follow. A state that starts with `Landed` outside *Now* (a gate excepted: it closes in place), one that starts with `Queued` in *Now*, an Icebox ticket whose state says `Pulled forward` (a second copy of the ticket; pulling an idea forward moves its ticket), and a state that is not done with `Landed`, `Closed` or `Dropped` opening a later clause (the ticket still reads as open) are findings. On the template's own board two landed tickets sat in *Next* and three pulled-forward tickets stayed on the Icebox |
| `waits-on` | A ticket that waits on other work, with nothing to notice when that work lands: five Icebox verdicts on the template's board waited on work that had landed, one for three weeks. A ticket's `Waits on` line links the tickets it waits for; a link to a ticket that is done (landed, closed or dropped) is a finding (decide the ticket again), and so is a link that reaches no ticket file, or a line with no link. A wait written as prose is not read |
| `ticket-ref` | A design, spec or plan that names no ticket, so nothing leads from the idea to its records or back. Each carries a `**Board:**` header line linking its ticket by id (the ticket file's name, the link's text in backticks), or `none (reason)`; an ADR or a journal entry may, and is checked when it does. A link that reaches no ticket, text that is not the id, `none` with no reason, two lines in one header, and the old plain `Board:` line are findings. Only headers are read. A board kept as one page has no ids, and the check stands down. Named `row-ref` before 0.13.0 |
| `landed-docs` | A design, spec or plan that still says the work is open after its ticket landed: the ticket was fixed, and the documents that name it were a second copy nothing compared. A plan said "in review" on a branch already deleted while its ticket said `Landed`, and a reader following the ticket's link would have resumed work that had landed. For a document whose `**Board:**` tickets have all landed, three things are findings: a status that is still `Proposed`; a status paragraph that says `in review`, `in progress` or `being built`, or names a branch in backticks after `on` (unless the same sentence goes on to say `landed ... as #N`: the branch is then how the work was built); and an unticked `- [ ]` item, unless the item says why, as `*(not done: reason)*`. A `Superseded` or `Abandoned` document is history and is not read. The phrases are a closed list, so the check narrows what is read after a merge and does not replace reading the status |
| `journal-intent` | A session file that records what was done and never what the session meant to do, so nobody can say afterwards whether it got there. Runs only when the `journal` module is on and `framework.toml` has `checks.journal_rules_from` set to a day (absent or `"off"`: silent): each `YYYY-MM-DD-<login>-HHMM.md` file dated that day or later has the five intent lines in its header, filled and within the summary's limit (`**Building:**`, `**For and why:**`, `**Done means:**`, and a `**This session:**` with its `**Outcome:**` for each slice, in pairs), and no outcome is left `open` once a later slice, or a later day's file of the same login and the same lane (its `**Lane:**` line, or none for the bare login), has started; for a file whose entries' `Board:` lines name tickets, the ticket rule replaces that last case (`Docs/standards/journal.md`): a later file of the same login and lane naming one of the same tickets, or one of them done and a later file of that login and lane dated after the ticket's newest log day. From that day an old-form `YYYY-MM-DD-session-NN.md` file is `journal-index`'s finding |
| `journal-branch` | A day's journal file written by another session: `journal-day` passes, and the session that did the work wrote nothing (the framework ledger's entry 18, *An unmechanised discipline, under pressure*: the journal lapses exactly where nothing checks it). A branch whose commits change anything adds or edits a session file in those commits; the base is `ticket-kept`'s. Unstaged work is not read, so the gate is quiet until the first commit: write the entry before it. A staged session file counts, so a branch that has a commit and no entry can still commit one through the hook. A branch every commit of which Dependabot wrote is exempt, and with no git or no base the check is silent |
| `ticket-kept` | A ticket renamed or deleted after it reached the default branch: every pull request, commit and document outside the checkout that named it now names nothing, and a rename with its links updated passes every other check. A ticket file on the base (`origin/<base>` in a pull request on CI, the merge base with the default branch locally) that is gone from the tree is a finding. With no git or no base it is skipped, and the run says why; in CI a base that cannot be read stops the run (fetch the history: `fetch-depth: 0`). A board kept as one page is still compared with a base that has ticket files, so deleting every ticket does not turn the check off. Named `row-kept` before 0.13.0 |
| `ticket-status` | A ticket whose `State` gives no machine-readable status, or one that contradicts its section: a person reads "Started" and a tool reads nothing. `State` opens with a ticket status (Draft, Ready, In progress, In review, Changes requested, Blocked, Landed, Closed, Dropped, any case), then free text; each fits sections (Draft: next, icebox; Ready: next, now; In progress, In review, Changes requested: now; Blocked: blocked; Landed: now; Closed, Dropped: any). A gate is not read (it closes by a decision), and `Landed` outside *Now* is `board-state`'s finding. A free-text `State` fails on every ticket, one written before ticket statuses (with none of the new lines) too, since 0.18.0; `--ticket-status-list` lists each with the status to write |
| `ticket-depends` | Work started before what it needs has landed, or an order nothing can satisfy. A `Depends on` line links tickets on the board (read as `waits-on` reads its line); a link that reaches no ticket, a cycle (one finding, naming the path), and a ticket In progress, In review or Changes requested while a dependency is not Landed are findings. `Depends on` is execution order; `Waits on` stays a decision's wait |
| `ticket-criteria` | A ticket marked Landed with its own checklist unfinished. An unticked `- [ ]` item under `## Acceptance criteria` on a Landed ticket is a finding, unless the item says why, as `*(not done: reason)*` |
| `ticket-proof` | A ticket that says it is done and names no evidence. A Landed ticket in the new form (carrying any of the lines or sections this release added) has a `Proof` line naming the test, check, status or measurement that shows it; a ticket written before them is not asked |
| `ticket-question` | A block nobody is asked to lift. A `Question` line opens with the login of who answers and a colon (`@login: which layout?`), on the roster when there is one; a Blocked ticket in the new form carries one |
| `ticket-log` | A ticket's history rewritten. The `## Activity log` is append-only: every line it has on the base (`ticket-kept`'s base, read with `git show`) is still there, unedited and in its order; a new line comes after them, or among them by its day and, on one day, its time, held by the nearest dated lines (the default branch and the pull request each added one, merged by date); a correction is a new line at the end. With no git or no base the check is skipped, and the run says why |
| `ticket-stopped` | Work nobody else can pick up: a ticket in flight that does not say where it stopped. With `checks.stream_rules_from` a day in `framework.toml`, a ticket In progress, Changes requested, In review or Blocked whose newest dated activity-log line is on or after that day carries `## Where it stopped` before its log, with **Line:** (the branch and whether it is pushed, in one of its forms; a pull request there agrees with the `Pull request` line), **Half-built:** and **Next:**, each once, in that order, none empty. A gate, a parent and a ticket with no dated log line are not held; children are. It reads the working tree only (`Docs/plan/board/README.md`, *Where it stopped*) |
| `ticket-parent` | A child ticket cut loose from its parent. Children live in the folder named for their parent's id (`Docs/plan/board/<parent id>/`), each with a `Parent` line linking that ticket; a child whose `Parent` is missing or links another ticket, a `Parent` line outside a folder, and a folder named for a ticket that is not on the board are findings. A folder holds child ticket files only, named by the default scheme or by the scheme of the module whose kind the parent has (`[[child_ids]]`), and a ticket id is unique on the board (`board`) |
| `deferral-ticket` | Deferred work nobody will see again. With `checks.deferral_rules_from` a day in `framework.toml`, a design, spec or plan (`terms_dirs`) that git first added on that day or later, or has not seen yet, ties each top-level list item of its deferral sections to the board: a `##` or `###` heading (an underlined one is not read as a heading) that starts *Not in*, *Out of scope* or *What ... does not do* (whole words, case ignored, after any section number or emphasis), read to the next heading of its level or higher, outside fenced code. Each item links a ticket file in `board_dir` (not its README), inline or by reference, or names a forge issue by its URL (`/issues/<n>`: a link, an autolink or bare), or carries `No ticket:` and a reason anywhere in its text (the workflow asks for it at the end); a bare `#12` is no link. A section written as prose, with no list, is one finding. The day a document was added is read with one `git log` of `HEAD`, and of every head a merge not yet committed brings in (each line of `MERGE_HEAD`), so the commit hook dates what a merge brings in by its own commits (merges against their first parent, renames not paired, UTC days); with no git, no work tree or a shallow clone the check says it is skipped, and a git that fails otherwise, answers a yes-or-no query with neither, times out, or writes output not in its log's shape stops the run. A file is dated by the earliest commit in the branch's history that adds it: a merged branch's own commit, a rename's commit, or the commit that lands it by a squash, rebase or cherry-pick, so a design written before the day and landed after it by one of those three is held. An item is a line at the margin that starts with a list marker and a space or tab, or is the marker alone; it runs to the next item, a heading, a rule or a fence at the margin, or a line at the margin after a blank line (a comment, or a fence inside the item, counts as one), so a list indented from the margin is prose ([#609](https://github.com/HogJonny-AMZN/ai-first-template/issues/609)) |
| `ticket-field` | A line a module declares, in the wrong place or the wrong shape. A `[[ticket_field]]` line (in `framework.toml`) appears only in the sections its declaration names and holds its form (text, integer, number, login, link, list, bool, or choice from its list); `Kind` is a core kind (feature, task, bug, document, chore) or a declared one; `Pull request` names one; `Proof`, `Rules` and `Tests` are not empty; and, from `lane_rules_from`'s day, a ticket's lane is one of its owner's (the template's own `Lane` line, which it declares when the roster declares a lane and nothing is marked `lane = true`; a fork's own lane field off the row is a warning for now). Once the roster declares a lane, a field named `Lane` without `lane = true` is a finding at `framework.toml`. A line nothing declares, or one whose module is off, is refused by `board` as before |
| `handoff` | A handoff past the project's line limit has become a log (the limit is `handoff_max_lines` in `framework.toml`, default 150); one with no real `Last updated` day leaves `journal-day` nothing to compare. The same two rules hold each per-login handoff under `handoff_people_dir`, which is named for a login and nothing else (no README: `readme` is a login), not a name Windows reserves (`CON`, `NUL`, `COM1` and the rest, which a Windows checkout could not hold), and on the roster when there is one. They hold each lane handoff there too, `<login>.<lane>.md`, whose lane is a lane's name on its login's row (`lanes` or `retired_lanes`), which needs a roster |
| `terms` | A design, spec or plan without a *Terms introduced* section, or naming a term with no glossary row: a word whose meaning only its author holds. The documents written before the rule are listed in `terms_grandfathered`, and that list only shrinks: a listed file that is gone or now has a sound section is a finding |
| `vocabulary`, `glossary-row` | A retired term used as if current: two names for one concept means an agent retrieves it by neither. A line may name a retired term only if it also names its replacement (so the ledger and a migration note can record a change). The only places the check does not look are `retired_exempt_dirs` (by default the append-only journal), a `Superseded` or `Abandoned` document, and a document whose header translates the term on one line naming both. A retired-table row must be enforceable: one term, a replacement that is a short name and does not appear inside the term (`Color Stack Window` replaced by `Color Stack` is found on every line that has the term, so it enforces nothing), no term twice; an explanation goes in the *Why* column. A live term has one row too: a second row for it is a second definition, and a reader finds one of them. A word with two senses says which in parentheses after the term, as `**Gate** (board)` does; any case and a hyphen for a space are one term, a plural is another |
| `corpus` | A check that scanned zero files and passed; a file the check could not read, which it therefore did not check. A markdown file is a name ending in `.md` in any case: a `README.MD` is read and judged as a `README.md` is, where before 0.18.0 it was governed by nothing |
| `orphan` | A governed document that no chain of links reaches from the map (every file outside `governed_dirs`, plus the `orphan_allow` entry points, by default `Docs/README.md`): written, never wired in, so invisible to the agents it is for. Two documents that link only to each other are still orphans; a journal entry's own links wire nothing in; a link to a directory does not reach what is inside it. An extension beside its base (`python-project.md` beside `python.md`) is reached through the base, whose sentence names it |
| `extension-base` | An extension with no base beside it: a governed `<name>-project.md` with no `<name>.md` in the same directory, because the base's name was misspelled or the file sits in another folder, so nothing leads a reader to it; a document that is no extension but whose name ends in `-project` is read as one, and is renamed. The journal, the board and the per-login handoff directories are not read (there a name is a session, a ticket or a login, and a login may end in `-project`) |
| `adr-refs` | A one-sided relation between ADRs. The header is the label in bold (`**Superseded by:**`, or `Supersedes`, `Extended by`, `Extends`; the colon inside or outside the bold, any case, in a list item or a block quote) followed by a link to the other ADR on the same line, and a status line that says `Superseded by` with a link counts as `Superseded by`. Each needs the inverse kind in the target, linking back to this ADR, in every direction |
| `nested-instructions` | An instruction file (the entry file or a harness adapter, by name) below the root, which some harnesses load automatically: a vendored copy once injected another project's conventions. A project that wants scoped instructions lists the file in `instructions_allow` and records why in an ADR |

A test compares this table with the checks the tool runs, in both directions: a check that runs and is not listed, or listed and not run, fails it. A row may be marked *Planned* while its check is being built; the test then requires that it is not run yet.

The docs check also fails a `Superseded` status that does not say by what. Where it looks and what it leaves alone (excluded
directories by name at any depth (on top of `.git`, `.venv`, `node_modules` and `__pycache__`, which nothing puts back), the governed directories, the index paths, the board's sections) is the optional `[docs]` table of
`framework.toml`; the status words are not configurable, on purpose. It exits 0 when clean, 1 on findings and 2 when its
configuration is unusable.

**`status_exempt` is read both ways.** An entry that holds no finding back any more (its document has its status
line, or was never governed, and no copy of its status elsewhere disagrees with it) is printed as a warning and does
not fail the run: while the entry stays, the document can lose its line again with no finding, so remove the entry.
An entry also keeps `status-copy` from reading the copies of its document's status in other documents, and a copy
that would be a finding without the entry is one of the entry's reasons. An entry whose file, or a folder it is in,
could not be read is neither missing nor unneeded: nothing is known of it. `uv run python tools/check_docs.py --exempt-report` prints every
entry under what it holds back, grouped by reason with the largest group first, so the documents that share one
status word are seen as one decision; it changes nothing and exits 0. The entry the framework's default supplies is
in the report and is never a finding or a warning: the repository did not write it.

**A session past midnight UTC is a warning, `journal-midnight`** ([#315](https://github.com/HogJonny-AMZN/ai-first-template/issues/315)). A commit of the branch's own (from the
base to the head, merges left out) that adds a `###` section to a session file dated before the commit's day in UTC
is printed as a warning, and the run still passes: the session went on past midnight UTC and kept writing to the day
before's file, where `journal.md` asks it to close that file with `**Continued in:**` and open the next day's. Only a
new section counts; the `Continued in:` line, a fix inside a section, a reworded heading, a heading in fenced code or
an HTML comment, and a file moved within the journal folder with its lines largely unchanged do not (a move in from
outside the folder, or one that changes more than git's rename detection pairs, reads as a new file), and a commit
that adds one section and removes another is not warned. The day is the commit's committer date, so an amend, rebase
or cherry-pick after midnight UTC re-dates the commit, and its sections are warned. Lines already on the default
branch are never asked about, since they are never moved. With no base, or a git that fails, one line says it could
not tell; a commit it cannot read (a date no clock holds) is counted in one line, and the rest are read.

The `[docs]` keys: `exclude_parts`, `governed_dirs`, `status_exempt`, `adr_index`, `journal_index`, `journal_dir`,
`handoff`, `handoff_people_dir` (the per-login handoffs, default `Docs/handoffs/people`), `board`, `board_dir` (the ticket files of a board in directory form, default `Docs/plan/board`; the `board` path is then the rendered page), `glossary`, `board_sections` (a hand-kept board only), `terms_dirs` (where a *Terms introduced* section is required),
`terms_grandfathered` (the files written before that rule, a list that only shrinks), `orphan_allow` (entry points
nothing links to), `retired_exempt_dirs` and `instructions_allow`. Each defaults to the framework's layout.

### The hygiene check

Requirement 2 is `tools/check_hygiene.py`. The project lists the identifiers it must not leak or revive (a former codename, a
private name, a checkout path) in `project.json`, under `hygiene`; the list is empty by default, and an empty list passes. The
check reads every file git tracks or would add, and every file name, and reports where an identifier is found, never the
line itself, so that the check does not copy the leak into a CI log.

- **What matches.** An identifier is a literal, compared after Unicode normalisation and case folding, as a substring; a
  space in it matches any run of whitespace, including a line break. A file is read as UTF-8, also as Latin-1 when it is not
  valid UTF-8, and also as UTF-16 and UTF-32 when it holds a NUL byte (a Windows shell writes UTF-16; a binary may hold a
  path). **Other encodings are not read.** A symbolic link is not followed, but its name and target text are checked. A
  submodule's files are not read, and a warning says so.
- **Exceptions.** `project.json` is always allowed, since it holds the list. Any other file or directory is a
  `[[hygiene_allow]]` table in `framework.toml` with a path and **a reason**. An entry whose path carries no identifier any
  more is a finding, so the list only shrinks. An entry must not name a file by the identifier itself: the entry is in
  `framework.toml`, which is scanned too, so rename the file instead.
- **When it cannot vouch.** A file too large to read, or one that cannot be read, is a finding unless it is allowed. **A file
  git stores through LFS (`filter=lfs` in `.gitattributes`) is a binary asset: its content is never read, at any size, and its name
  still is; an `[[hygiene_allow]]` entry for one is not reported stale, because its content was not shown free of identifiers.**
  Where git cannot say which files are LFS (no git, an error), none is exempt, so the large ones are findings as before. Without
  git, or when git fails, it walks the tree instead and warns that a different set of files was checked.

## Identity

Commits and pull requests carry **a person's identity, never an agent's**: the owner's, the one in `project.json`, or a
roster person's own (`[[people]]` in `framework.toml`, with one of the addresses on their row): no attribution trailer or
footer for an AI, and agents commit as the git user of the person they work for, never an agent address. This overrides any
tool's default. When the project requires a sign-off (`signoff` in `project.json`), every commit carries a `Signed-off-by` of
one of those identities: commit with `git commit -s`. A repository with no roster accepts the owner's alone. **One
exception, on a pull request only:** a commit authored by `dependabot[bot]`, on a pull request GitHub records as opened by
Dependabot, may carry that bot's own sign-off; so may one that a release tag (`vX.Y.Z`) in the repository holds, which is
what a pull request that takes a release by merging its tag brings. CI's `commits` job alone accepts it; the hook does not, and the attribution
rule applies to it as to any commit. The same job holds the pull request's description to the attribution rule, outside
fenced code, unless `framework.toml` sets `[ci] check_pr_attribution = false`, for a repository whose pull requests are
opened from a tool that writes its footer into the description where the author cannot take it out
([ci.md](ci.md)); the switch reaches no commit, and no other rule of the description. The description needs no
sign-off. It also holds the description to the record: the ticket its `Board`
line names is changed by the pull request (its `State` at least), and no open question is left without its answer. Adding a row with an address to the roster is what lets a person commit through the
hook; anyone on the roster may merge that row, so it is where a review is most worth asking for. The hook itself only
matches the message against the roster it loads. The `commit-msg` hook ([tooling.md](tooling.md)) rejects a message that
breaks either rule; `make hooks` installs it. Already-merged commits keep whatever trailers they have; do not rewrite
history.

## Whose work is it

Several sessions and several people may work the repository at once, and **nothing about a pull request identifies its
session**: the author is a person's account, the owner's or a roster person's, and one account may run several sessions.
Before reading or touching a branch, pull request or review you did not
create in this session, ask whose it is. A check can usually prove *not yours* cheaply and can almost never prove *yours*:
being next to a branch is not owning it. When it is not yours, ask the person you work for. A pull request number is not a work order, just
as a mentioned feature is not one. The ledger has the near misses. A repository with more than one person on its roster turns on
the forge's *require branches to be up to date before merging*: it protects every shared file, not only ADRs, and it is a setting,
not a managed file, so nothing checks it.

## Making a change

1. **Minimise the scope of the change.** The smallest change that satisfies the request. Do not modify unrelated code or
   reformat for style unless asked; a reformatted file hides the real diff.
2. **Preserve existing behaviour.** Keep to the established organisation and naming; do not break a public interface
   without saying so and getting agreement.
3. **Handle ambiguity safely.** Where a request is unclear, state the assumption and proceed on the most reasonable
   reading; ask when the decision is genuinely a person's.
4. **Keep it reversible.** Prefer changes that are easy to read and easy to revert.
5. **Log an unscoped idea, do not build it.** A worthwhile improvement outside the task goes on the board with a cost and a
   verdict.
6. **Not without asking:** a global refactor, a new dependency, a change to the core architecture, or renaming an existing
   public identifier.

### Scope

Land the requested scope; do not quietly narrow it, widen it, or substitute something adjacent. If part of it turns out to
be blocked, finish everything else in full and **say plainly what was left out and why**. Scaling the work down is the
call of the person you work for.

## Who merges and who decides

- **A person on the roster merges**, their own work included: the merge is a person's act of trust, and the merge is the
  review, so whoever merges reads the *Decisions* table. With more than one person on the roster, ask another for a review
  first; it is suggested, not required. The forge's *require a pull request before merging* with one approving review is
  recommended for such a repository: a safeguard, not a check of who may merge.
- **A person on the roster decides**: a one-way door, a design's lock, a spec's or plan's acceptance, a gate's close, an
  Icebox ticket's pull-forward. The agent asks the person it is working for and helps them decide (the options, a
  recommendation and why, the cost to reverse, any precedent in the ADRs, designs or ledgers), then records the answer with
  their login.
- **With no roster**, the owner in `project.json` is the one person, and merges and decides.
- **An agent never merges unless the repository's merge policy names it, under its condition, and never decides a
  one-way door.** The merge policy is `framework.toml`'s `[[merge_policy]]` tables (`who`, the agent; `module`, the
  template module or installed layer it belongs to; `when`, the condition; `reason`), a declared exception that a
  person on the roster writes and merges like any other change. `uv run python tools/framework_config.py merge-policy`
  prints who may merge and when. A policy for a template module applies only while that module is on, and the sync
  check reports one whose module is off. A person on the roster may still merge anything.
- **After the merge, the session that opened the pull request removes what it made**: its worktree (`git worktree
  remove`, never `--force`) and its local branch (`git branch -d` once the default branch is pulled, never `-D`),
  after the forge says the pull request merged with the head it pushed, the worktree is clean, and nothing in it is
  ahead of the default branch. A worktree that fails any of those is left and reported, never forced ([#411](https://github.com/HogJonny-AMZN/ai-first-template/issues/411)).
- **An owner** (a roster role several may hold) tags a release. Adding a person to the roster or giving a role is a merge
  like any other, so it is where a review is most worth asking for.

## The autonomy protocol

> Keep going until you feel there is a real human-in-the-loop review need or decision. If a decision is a two-way door and
> easily changed, just go with an option and log it. If too many of these "didn't review" decisions queue up, stop for
> thorough review.

### Two-way door: decide, record, continue

Cheap to reverse, no data loss, no outward effect, nothing built on top yet: naming, file layout, document structure, which
of several adequate implementations, tooling before anything depends on it, wording, test structure, anything reversible in
under an hour. **Record it in the pull request's *Decisions* table** (the decision, the alternative, why, the cost to
reverse) and keep moving. The merge is the review, so a decision not in the table was not reviewed.

### One-way door: stop and ask

Expensive to reverse, or a person on the roster has already shown they hold an opinion:

- A new ADR, or a change to a locked design
- Anything outward-facing: merging, publishing, creating a repository, posting outside the project's own pull requests
- Deleting or rewriting history: the journal, an ADR, a superseded document
- Stopping a process the agent did not start
- Topics a person on the roster has already corrected
- Anything that invalidates a recorded verification

### The backstop

**Eight decisions per pull request.** More than that and the pull request is too big to review in one sitting: split it.
Eight keeps the table a five-minute read, low enough that a wrong assumption cannot compound far and high enough that the
autonomy is real. A decision reversed in review is changed before merge, and the row says so; a reversal is part
of the record, not an erasure.

## Journaling cadence

Continuous, see [the journal](../journal/README.md) and [its rules](journal.md): appended as work happens, in at least one file per calendar day and one
per session: every meaningful exchange, each step that changed or taught something, and whenever a belief changes.

## Which review runs

A pull request earns a **review tier**, which `uv run python tools/review_policy.py tier` names from its diff. A person
may raise it, for a contract change or anything they judge significant, and never lowers it; the tool's could-not-tell
is treated as `significant`.

| Tier | The review |
| --- | --- |
| `none` | No AI review: only documents, tests, the locks, dependency tables, what `make adapters` writes (a skills mirror equal to its source, and the entries it generates in a harness's settings; a generated entry removed is counted), what a template update brings, the template's own mirror and version lines (a file whose only change is its version; beside any other change the whole file is counted), or, in the template or a fork of it, what a release whose tag this pull request merges in brings changed. *Review* says `Tier: none` and the tool's reason |
| `ordinary` | The deliberate review, by a fresh reviewer, of what the pull request changes by hand |
| `significant` | The deliberate review, and a second AI reviewer encouraged: the automated review asked for once with `tools/review_policy.py request`, after CI is green and the deliberate review's fixes are pushed, or another model, a local one included. Nothing waits for the second reviewer |

A template update is reviewed only for what the repository changes by hand in it (its overrides,
the seeds it ports, its repairs): the managed files it takes were reviewed in the template's own pull requests and
are not changed here, so a finding in one goes back to the template as an issue ([#465](https://github.com/HogJonny-AMZN/ai-first-template/issues/465)). The deliberate review is the `deliberate-review` skill: an isolated reviewer (a subagent, a second session or another
model that has not seen the author's reasoning) against the repository's standards and a rubric of design, architecture,
readability, maintainability, performance, security, error handling, logging, coding standards and, where it applies,
layering, each scored out of ten with 7 as the baseline. Put its score table in the pull request's *Review* section; its
report ends with one line, `Review result: PASS` or `Review result: FAIL`. The description's `Review round:` counts
the rounds, and after the third that fails the work goes to a person with what was tried, never a fourth round by the
same author (the `review-and-pr` skill).

**Posted and remedied**, whichever reviewer gave the review. *Posted*, for `ordinary` and `significant`: the review is on
the pull request, the deliberate review's score table in *Review*, and a reviewer that is not on the forge (a local
model) with its findings under its name there, written by the session; a review that is owed, or did not run, is not
posted. *Remedied*, for every tier, since a review that comes unasked is assessed too: every finding fixed, or declined
with a reason, a defect deferred being a tracker issue named under *Not covered*; every review thread replied to; a
thread whose finding is fixed or mitigated, with the fix pushed, resolved, and one that declines or defers left open for
the person who merges. `uv run python tools/review_policy.py remedied <number>` checks what can be read of it, a filled
*Review* whose tier is not below the one worked out at the head, the checklist's boxes each ticked or with a reason,
*Verified* naming the head and at most eight *Decisions* rows where their boxes are ticked, and a reply on every
thread, and the session runs it before it merges, or asks a person to merge; whether each finding was
rightly fixed or declined is the merge's. The trigger is the pull request template, not memory.

## A spike's definition of done

A spike is throwaway evidence code that answers one question. State the question and what result would stop the work (a
spike without a stated fail action is not a gate), write the result up in the spike's own README whatever it is (a failed
spike is a result), and freeze the code under `Spikes/`: committed as evidence, never maintained, never imported by
production code, and excluded from lint. It is held to this definition and not to the code one.

## Growth ladder

| Trigger | Add |
| --- | --- |
| Day 0, after the first push | Required checks on the default branch: a person applies the ruleset file ([ci.md](ci.md), *Required checks: the ruleset*) |
| The first spike | The spike definition above: a stated question, a written result, frozen code |
| The first code | Tests first, tests passing, lint clean, the deliberate review before merge when the increment is significant |
| The standards pass | These standards, the first ADRs, a status line on every governed document, the ledger |
| A second contributor | Required reviews |
| Several sessions at once | Nothing new: each ticket's `Owner` line says who holds it, each ticket is its own file so two sessions never edit one row, and each per-login handoff says where that login's session stopped |
| A user-facing surface | A UX standard and a smoke gate that launches and drives each app (the `ux` module); the mock pass itself is already a stage in the workflow |
| A second repository on the same framework | The sync check, so an improvement made once reaches all of them |

## What is deliberately not here

A DoD for code that does not exist is ceremony. There are no templates for everything, no formal review gate on
documentation changes, no estimation ritual and no process document about process documents.
