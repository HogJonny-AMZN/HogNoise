# Workflow: from conversation to merge

**Status:** Living. Managed by the template: a repository's copy must match, so do not edit it here; propose a change to the
template.
**Read with:** [definition-of-done.md](definition-of-done.md) · [failure-modes.md](failure-modes.md) ·
[../README.md](../README.md) · [../journal/README.md](../journal/README.md)

**This project's additions** go in `workflow-project.md` beside this file, when it has any: an extension adds rules and
never weakens these. To relax or contradict a rule here, override this file in `framework.toml` with a reason that names
the rule.

**The order is: roadmap, then align in conversation and lock a design, then (for anything a person will touch) a UX mock
pass, then one spec, one plan and one test-driven build per increment, reviewed, closed out, merged by a person on the roster.** The
design is a hand-written lock of what was discussed and decided; the spec and the plan follow from it.

## The stages

| # | Stage | Produces | Lives in | Gate |
| --- | --- | --- | --- | --- |
| 0 | **Roadmap** (optional until there are several tracks) | Tracks, phases, order, what waits on a person | `Docs/ROADMAP.md` | Amended as decisions land |
| 1 | **Converse and lock a design** (the `think-it-through` skill) | Intent, acceptance criteria, decomposition, decisions locked, open questions | `Docs/design/<date>-<topic>.md` | **A person on the roster locks it**: its status moves from `Proposed` to `Accepted` |
| 1a | **UX mock pass**, only for something a person will touch (an app, a screen, a panel, an editor, a CLI) | A mock reviewed on its own: layout, interaction, states | Beside the design, under `Docs/design/` | A person on the roster accepts the mock before the widget or screen is built |
| 2 | **Spec** | One increment's exact deliverable, interfaces, acceptance gate, out of scope | `Docs/superpowers/specs/` | Accepted by a person on the roster |
| 3 | **Plan** (the `write-a-plan` skill) | Ordered tasks with checkboxes, each small enough to verify | `Docs/superpowers/plans/` | Accepted by a person on the roster |
| 4 | **Build** (the `build-test-first` skill) | Code and tests, test-first | A branch `type/<slug>` (a worktree is optional) | `make check` green on CI |
| 5 | **Review** | The deliberate review on an `ordinary` or `significant` pull request, a second AI reviewer encouraged on a `significant` one, and every review posted and remedied | The pull request | Findings fixed or declined with a reason |
| 6 | **Close out** | Plan task ticked with its verification, spec amended, journal, handoff, board | Per [definition-of-done.md](definition-of-done.md) | The docs check green |
| 7 | **Merge** | The increment on the default branch | The forge | **A person on the roster merges and deletes the branch** (their own work included; with more than one person on the roster, ask another for a review first) |

**A design and a spec get a builder check before a person reads them.** A reviewer who has not seen the author's
reasoning reads the document as the one who must build it, runs what can be run, and says what would stop or
mislead the build. With no such reviewer, the author says the check is owed, and does not do it and call it done.
The `think-it-through` skill has the procedure.

A plan task is ticked when its verification ran, never when its code was written. A phase is done when the spec's acceptance
gate passed and the roadmap, README and affected design were updated.

A **spike** branches off at stage 1 or 2 when a question has to be answered by running something: the question and the
result that would stop the work are stated first, the code is frozen under `Spikes/` and excluded from lint, the result is
written up in the spike's README, and nothing in production imports it. A **roadmap** is the order of tracks and phases; the
**board** is the status of each.

A board yes is not a lock. A ticket with a cost and a verdict is permission to open the conversation, not the design.

**A gist is analysed before anything is designed or built.** A request is a gist when it is a sentence or a few
bullets of intent, or when its author calls it one ("this is just the gist", "help me think it through"). It is
written quickly and is incomplete on purpose: taken as a work order, it gets the first idea built, not the best one.
A request that does not say, but is light in context and in facts for what it asks, may be one: ask, in words
like "This looks like just the gist; should I help you think it through?", and go by the answer.
The answer to a gist is a report with five parts:

1. the request, restated as understood;
2. the options, and at least one alternative the request did not name;
3. the pros and cons of each;
4. the open questions;
5. a recommendation.

The report ends in the recommendation, so the person decides from a position and not from a blank page. Nothing is
designed or built from the report: the person's pick, not the report, starts the design. A request that already says
what to build (a locked design, a spec, a plan task, a fault with its fix agreed) is not a gist, and this does not
hold it up. The `think-it-through` skill is the procedure.

**How to ask.** To get that report on purpose, say the text is incomplete and ask for the weighing:

```text
I would like ...
- an acceptance criterion, or a fact about the feature
- another

This is just the gist, help me think it through. Analyze the request, explore the options available and some
alternatives, weigh the pros and cons. Report back with your best recommendations.
```

**Locking a design writes its ADRs.** When a design moves to `Accepted`, each one-way door it decides gets an ADR under
`Docs/decisions/` in the same pull request, and the design links them. The definition of done asks again at the end of
an increment, but the lock is where the decision is made.

**A plan's code is trial-run before the plan is proposed.** Run each task's code and commands in order, each against
the tree that task will see, and carry the trial through the documents' tasks with the docs check run on them. A plan
that has only been read has not been tried
(the framework ledger's entry 53, *A plan's trial run done all at once, or stopped before its documents' tasks*).

## Who owns what

A program of several increments has several records, and each owns one thing. Duplicating between them is how they drift.

| Record | Owns | Does not own |
| --- | --- | --- |
| **Roadmap** | The tracks, the phases, the gates | Any increment's design |
| **Design** | **Why**: goal, options, what is decided and why | Status, or an increment's detailed design |
| **Spec** | **What one increment builds** and how it is verified | The program; it links up to its design |
| **Plan** | The ordered tasks and their verification notes | Rationale beyond a line |
| **Board** | **Status**: gates, now, next, blocked, Icebox | Rationale beyond a line |
| **ADR** | One structural decision, its consequences and when to revisit it | The narrative that led to it |
| **Journal** | **The narrative**: what happened, which beliefs changed | Current truth |
| **Handoff** | **The snapshot** a new session needs: project truth in the shared `CURRENT.md`, session truth per login in its own `people/<login>.md`, and per lane in `people/<login>.<lane>.md` | History |
| **Glossary** | The words | Their use in a document |
| **Ledger** | How the process has failed, as triggers | The work |

**What the handoff holds.** The handoff stays a snapshot when each part holds one thing and an entry shrinks when its
work lands. A handoff grows a line or two with each pull request until its limit stops it, unless something shrinks it:

- **Where it is** (the snapshot that replaces the day 0 checklist): what exists now, one line per landed increment
  with its link. Never dates, run results, costs, or the story of how it was built: those are the pull request's and
  the journal's.
- **In flight**: what `make streams` does not already say.
- **Next**, when the handoff keeps one: only what is not done. An item leaves the list when it lands.
- **What the owner has said that still holds**: each preference or standing decision once, until the owner changes it.
- **Open, and waiting on a person**: only what waits on a person now.

Three habits keep it that way:

- **An entry shrinks when its ticket lands**: to one line and a link, in the same pull request, or in the records-only
  one that writes its *Landed* line.
- **A sweep before each edit.** Every claim in the handoff that something is open, next, waiting or blocked is
  checked against the board and the forge before the handoff is written, and corrected where it has gone stale.
- **Keep about a third of the limit free.** Aim for about two thirds of `checks.handoff_max_lines`, so that two open
  pull requests that each add a few lines cannot merge past it.

## Standing rules at every stage

- **A mentioned feature is not a work order.** Search the board first (the ticket files under `Docs/plan/board/`, or the
  rendered page), so two people do not start one idea. It goes on the board's Icebox with a cost (a number and its unit, or `unsized: <reason>` when no one can size it yet), a reason it
  is not built now and a verdict, and the idea links to where it was said (the journal entry, design, spec or pull request;
  a pull request or issue as its full URL), unless a person on the roster says build it or it blocks work in flight. Ask "pull it forward now?" before building an Icebox ticket.
  Pulling it forward moves its ticket file to *Now* (the board README, *Moving a ticket*); it never writes a second ticket. A
  ticket whose decision waits on other work says so in a `Waits on` line that links that ticket.
- **Deferred work is tied to the board.** What a design, spec or plan leaves for later goes in its deferral section,
  a `##` or `###` heading that starts *Not in* (*Not in scope*, *Not in this increment*), *Out of scope*, or
  *What ... does not do*, after any section number or emphasis, written as a list at the margin. Each item links its
  board ticket or its forge issue, or ends `No ticket: <reason>` (smaller than a ticket when it arrives; never; a
  limit, not work to come back to; covered by a named section of another document), on its own lines: an item runs
  from its marker to the next item, a heading, a rule, a fence at the margin, or a line at the margin after a blank
  line (a comment, or a fence inside the item, counts as one), so indent what belongs to it. A deferral nobody
  ticketed is read once, when the document is accepted, and never again
  ([#609](https://github.com/HogJonny-AMZN/ai-first-template/issues/609)). From the day
  `checks.deferral_rules_from` names, the docs check holds each design, spec and plan git adds to it
  (`deferral-ticket`), dated by the earliest commit in the branch's history that adds it.
- **A ticket's id is its file name, and every artifact names it.** The id is the ticket file's name without `.md`
  (`YYYY-MM-DD-<slug>`, the **UTC** day it was written, as a journal file's time is UTC); once the ticket is on the
  default branch its file is never renamed or deleted, though its title may change (`ticket-kept`). Every design, spec
  and plan names its ticket in a `**Board:**` header line, ``**Board:** [`<id>`](<the ticket file>)``, or
  `**Board:** none (reason)`; an ADR, a journal entry and a pull request may (`ticket-ref`). The board page lists each
  ticket's artifacts. When you mention a ticket, give its id beside its title.
- **A ticket says where it is, and what it needs.** Its `State` opens with a ticket status (Draft, Ready, In progress, In
  review, Changes requested, Blocked, Landed, Closed, Dropped) that fits its section; it may add a `Kind`, the tickets it
  `Depends on` (Landed before it starts), its `Pull request`, the `Proof` that it is done (a Landed ticket names it), the
  `Rules` and `Tests` it touches, a `Question` naming who answers while it is Blocked, an `## Acceptance criteria`
  checklist ticked before it lands, and an append-only `## Activity log`. A ticket with children keeps them in a folder
  named for its id, each with a `Parent` line; a module declares its own lines in `framework.toml`. The board README
  (`Docs/plan/board/README.md`) holds the rules, and the `ticket-*` checks hold the tickets to them.
- **A nit or a small patch skips the board.** A nit changes no behaviour: a typo, a wording, a link, a comment. A
  small patch is one fault's fix with its test, or a repair to a document, in one pull request that asks nothing by
  hand of a repository taking it. Neither gets a ticket: the pull request says `**Board:** none (a nit)` or
  `**Board:** none (a small patch)`, and it, with the issue it closes when there is one, is the record. Work that
  adds a rule, a check or a stage, that a person must act on, or that needs a design, still gets its ticket; when
  in doubt, write the ticket.
- **Every reference is a link that opens.** The person who merges reviews by opening what is mentioned; a bare number
  or a file name makes them go looking.
  - In a reply to a person, a pull request's description, and a comment on a pull request or an issue, **every pull
    request and every issue mentioned is a link to it**, never a bare `#12`, at least once in that text: once it is
    linked, a later mention may be bare, and so may a pull request's own number in its own description (the owner,
    2026-12-17: "Linked once is enough"). The number after a closing keyword (`Closes #N`) stays bare, because that
    is what closes the issue.
  - There too, **every document or artifact mentioned** (a design, the handoff, a journal entry, a ticket, a log, a
    source file) **is a link to the file itself on its branch**, so the reader sees the file and not a diff: on GitHub,
    `https://<host>/<owner>/<repo>/blob/<branch>/<path>`. A file that exists only on an open pull request's branch
    links that branch; once the pull request merges, link the default branch. A relative link does not do it: a
    description does not resolve one against the repository's files, so it opens nothing.
  - **Inside the repository's own files, a link to another of its files stays relative**, because the docs check
    verifies those. A file in another repository is linked by its address on its branch.
  - **CI's `commits` job warns of a description that breaks it, and never fails on it** ([ci.md](ci.md)): once
    for each relative link's destination, and once for each number bare in its prose that no address in the
    description links, all outside code, so a quoted command is not read. A number after a closing keyword
    (`Closes`, `fixes`, `resolves` and their other forms) and the pull request's own number are not warned of. Each
    warning is an annotation on the run's page, ten at most, and the job's exit is what it would be without them.
- **Independent, decided tickets are built as one batch.** A gate run, a CI run and a person's read cost about the same
  whether a pull request holds one change or six, so tickets that are independent of each other and already decided (a
  fix whose issue names it, a change whose design, spec or plan is accepted) share one branch, one gate run, one CI
  run and one read by a person, with a block per ticket in the description. Three kinds of change never go in a batch:
  a one-way door; a rename or a rewrite across many files; and a change to the gate, a check or the CI workflow,
  which can hide a fault in every other ticket. A batch stops at six tickets or eight decisions, whichever comes first, and
  its release tier is its highest ticket's. The procedure is the `batch` skill.
- **The board holds this repository's work.** An idea whose change is in another repository (its layout, its retrofit, a
  standard only it and its siblings use) goes on that repository's board, wherever it was said. A ticket here may name another
  repository as the evidence for a change to this one, and links to that repository's ticket when this one waits on it.
- **Two-way doors are decided and recorded in the pull request's *Decisions* table; one-way doors are asked.** The autonomy
  protocol is in [definition-of-done.md](definition-of-done.md).
- **Never stop a process you did not start.**
- **Work lands through a pull request a person merges.** An agent never merges unless the repository's merge policy
  names it, under its condition. Who merges and who decides is in
  [definition-of-done.md](definition-of-done.md#who-merges-and-who-decides).
- **A new word gets its glossary row first**, and every design, spec and plan carries a *Terms introduced* section.
- **A spec lists, for every framework file it adds or changes (one `framework-manifest.toml` classifies), its module,
  its kind (managed, parametrised, project-owned) and who owns it.** In the template that is every payload file; in a
  project, the managed and parametrised files and any seed it changes. A project's own files are in no manifest, so
  the spec lists them by path alone. A file the spec does not list is not in scope. (A spec assumed one module for
  every file, ignored a derived page the docs check walks, and assumed a project-owned file reaches clones.)
- **A script or a patch that contains backslashes or quotes is written to a file and the file run**, never carried through a
  shell heredoc. (Framework 3 and 4 hold the cause; the rule is where the work starts. It recurred in at least seven pull
  requests.)
- **The ledgers are read before work starts** and appended to, in the same pull request, when the process fails.
