# AGENTS.md

Tool-neutral entry point for any coding agent in HogNoise. Short on purpose: the knowledge lives in small topic files,
and this is the map. It carries no status, counts or phase; the state is in the handoff and the board.

## Read first

**A machine not set up for this repository.** In a session a person opened, if a `uv` command is not found or the
repository's root has no `.venv`, follow the [set-up-this-machine](.agents/skills/set-up-this-machine/SKILL.md)
skill before other work.

1. *Know your lane, when the roster declares lanes for your login (`lanes` on your `[[people]]` row in
   `framework.toml`). The person says it when starting the session ("you are `builder`"); if they did not, ask
   once. "None" is the bare login. Never choose one yourself. With no lanes declared for you, you are the bare
   login: do not ask.* Then
   [Docs/handoffs/CURRENT.md](Docs/handoffs/CURRENT.md): where the project is (project truth), then your lane's
   `Docs/handoffs/people/<login>.<lane>.md` when you have a lane, then your own `Docs/handoffs/people/<login>.md` if
   you have one (session truth: your branch, what you were mid-way through).
   Then follow the [pick-up-where-it-stopped](.agents/skills/pick-up-where-it-stopped/SKILL.md) skill: it says whether
   a work stream changed or stalled since your last session, and says nothing when none did. Then
   [Docs/plan/BOARD.md](Docs/plan/BOARD.md), the tracker (rendered by `make board` from the ticket files under
   `Docs/plan/board/`, one file per ticket; read the tickets when the page is not there): the gates a person on the roster closes
   (nothing downstream of an open one may be committed to), what is in flight, what is blocked on whom, and the Icebox
   where every idea said out loud lands with a cost. If this repository has a roster (`framework.toml`,
   `[[people]]`) and your git identity is not on it, run `uv run python tools/roster_join.py` from the repository's
   root and include the row in your first pull request.
2. [Docs/README.md](Docs/README.md): the map from a task to the document that governs it. Project-specific pointers go
   there, so this file stays the same in every repository made from the template.
3. [Docs/glossary.md](Docs/glossary.md): the vocabulary. Use these exact words, no synonyms.
4. [Docs/decisions/README.md](Docs/decisions/README.md): the decisions made, as ADRs, before a structural change.
5. The newest file in [Docs/journal/](Docs/journal/README.md) when resuming after a break: the narrative, and what
   changed in what the project believes.
6. The ledgers, before starting work and whenever something goes wrong in the process:
   [Docs/standards/failure-modes.md](Docs/standards/failure-modes.md) (the framework's, as triggers) and
   [Docs/standards/failure-modes-project.md](Docs/standards/failure-modes-project.md) (this project's). Retrieval is the
   enforcement: a ledger nobody loads is a diary.
7. The standards, each with its extension (`X-project.md` beside it) when there is one, before you build or finish anything:
   [Docs/standards/workflow.md](Docs/standards/workflow.md) (the stages from conversation to merge, and which record owns
   what), [Docs/standards/definition-of-done.md](Docs/standards/definition-of-done.md) (what ends an increment, and the
   autonomy protocol), [Docs/standards/python.md](Docs/standards/python.md) and
   [Docs/standards/testing.md](Docs/standards/testing.md) before writing code or tests.

## Non-negotiable rules

- **Claims follow evidence.** Say done, passing or fixed only after the check ran, and say what was not covered.
- **A mentioned feature is not a work order.** It goes on the board's Icebox with a cost, a reason and a verdict, and a link
  to where it was said, in the same session it was said. It is built when a person on the roster says so, when it blocks work in flight, or when it is smaller than the
  conversation about it. Ask "pull it forward now?" in those words before building an Icebox ticket.
- **The design chain.** Converse and lock a design, then a spec, then a plan, then test-first code; for anything a person
  will touch, a UX mock pass comes after the lock and before the spec. A board yes is not a lock. A request that is
  just the gist is analysed first (options, alternatives, their pros and cons, a recommendation), and the person
  picks before anything is designed or built.
- **Two kinds of door.** A two-way door (cheap to reverse) is decided, recorded in the pull request's *Decisions* table,
  and continued past; more than eight in one pull request means split it. A one-way door (expensive to reverse,
  outward-facing, or a person's call) is asked of the person you work for. Anyone on the roster merges anything, their
  own work included, and the merge is the review. An agent never merges unless the repository's merge policy names it,
  under its condition (`[[merge_policy]]` in `framework.toml`), and never decides a one-way door.
- **Use the glossary vocabulary.** A new concept gets its word in the glossary first, in the same change and before the
  code that uses it. A concept with two names is retrieved by neither.
- **Journal continuously**, not retrospectively, under `Docs/journal/`: at least one file per calendar day, one per
  session.
- **Keep the handoff a snapshot, not a log.** Update it when a decision changes, work is interrupted, or a person on the
  roster states a preference worth carrying forward; history belongs in the journal and in git.
- **Commits and pull requests carry a person's identity, never an agent's**: the owner, HogJonny-AMZN <hogjonny-github@protonmail.com>,
  or a person on the roster signing as themselves. No attribution line for an AI. The default branch is `main`.

## Skills and tools

A procedure done twice becomes a plain-markdown skill under `.agents/skills/<name>/SKILL.md`. Follow a matching skill
before improvising. A skill here wins over a plugin's skill or hook for the same step: where a plugin says to use its
own skill first, use the matching one here. These are in every repository, each for a stage of the workflow:

- [pick-up-where-it-stopped](.agents/skills/pick-up-where-it-stopped/SKILL.md): a session's start, whether a work
  stream changed or stalled since the last one, and handing a ticket over.
- [think-it-through](.agents/skills/think-it-through/SKILL.md): a request that is just the gist, up to a locked design.
- [write-a-plan](.agents/skills/write-a-plan/SKILL.md): an accepted spec, up to an accepted plan.
- [build-test-first](.agents/skills/build-test-first/SKILL.md): a plan's tasks, or one change, each test seen to fail first.
- [find-the-cause](.agents/skills/find-the-cause/SKILL.md): a failing test or a fault, before any fix.
- [deliberate-review](.agents/skills/deliberate-review/SKILL.md): a deliberate review by a reviewer who has not seen the author's
  reasoning, against the standards and a rubric.
- [batch](.agents/skills/batch/SKILL.md): several independent, decided tickets as one pull request.
- [review-and-pr](.agents/skills/review-and-pr/SKILL.md): opening a pull request, and assessing an automated review on one.

The pull request template is `.github/pull_request_template.md`.
