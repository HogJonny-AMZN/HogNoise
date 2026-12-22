# CI: the definition of done, enforced

**Status:** Living. Managed by the template: a repository's copy must match, so do not edit it here; propose a change to the
template. It says what the workflow runs and why it is shaped as it is. The stages themselves are in
[tooling.md](tooling.md).

**This project's additions** go in `ci-project.md` beside this file, when it has any: an extension adds rules and never
weakens these. To relax or contradict a rule here, override this file in `framework.toml` with a reason that names the
rule.

## The shape

`.github/workflows/ci.yml` (GitHub's format, since GitHub requires YAML; everywhere else the framework uses JSON or TOML)
has one job on two legs, `windows-latest` and `ubuntu-latest` (which of them a run starts is in *When each system
runs*), and one step per stage of `tools/check.py`, in its order, so
that a failure names its stage in the log:

```text
start the clock, checkout, install uv, set up Python, Records only (on a pull request), sync dependencies (uv sync --group dev)
then one step per stage, in the order `uv run python tools/check.py --list` prints them (the stage table in tooling.md)
then Time against the limit
```

**The job says how much of its time limit it used.** A leg that passes says nothing of how close it came to its
`timeout-minutes`, and a leg that reaches it is cancelled mid-run, which pytest reports as a `KeyboardInterrupt`
and not as "too slow". The first step, *Start the clock*, writes the time to `LEG_STARTED`; the last, *Time against
the limit*, runs `tools/leg_time.py --limit-minutes <the job's timeout-minutes>`, which prints `this leg took 12.3 of
its 25 minutes (49%)` and adds it to the job's summary. The time is from the first step: the forge's own set-up of
the job, which the limit also counts, comes before it and is not in the number, usually under a minute.

- **From 80% of the limit the line is a warning** the forge shows on the run: raise the limit, or make the job
  faster, before a run is cancelled. It never fails the leg; the leg's own steps decide that.
- **A start it cannot read is said, as a warning of its own,** and never read as a time.
- **The step names the job's own limit:** change the two numbers together, or the step warns at the old one. No
  managed test reads a repository's workflow for it, since each repository shapes its own; the template holds its
  own two workflows to it.
- **The step runs after a failed step too** (`if: ${{ !cancelled() }}`), and not in a run that was cancelled.

**One step decides and judges nothing: *Records only*.** A pull request that only adds or modifies records, an
ordinary `.md` file under the folders `[docs] records_dirs` names in `framework.toml` (the journal, the plan and the
handoffs by default), skips the *Tests* step and runs every other step. The docs check is what reads a record, and it
still runs; the suite reads no record's text, so its verdict could not have changed. `tools/records_only.py` gives the
answer and prints its reason in the job's log (`records only: true (3 paths)`, or `records only: false:` and the
first file that decided it):

- **Anything it cannot tell is a false,** and a false runs the suite: a deleted or renamed record, a link, an
  executable file, a submodule, a file that does not end in `.md` in any case (the docs check reads no other), a
  path outside the folders, a commit it cannot find, a `framework.toml` that does not load.
- **It asks git twice, and both answers must be records only:** the branch against its merge base, and the base
  against the commit the job checked out. On a pull request that commit is the merge into the base, which is what
  the tests would run on, and it can differ from the branch: where the base renamed a record to a place a test
  reads, git carries the branch's edit there. A workflow that checks out the branch itself gets a false once the
  base has moved.
- **A push to the default branch and a run by hand skip the step,** so *Tests* runs there: everything runs on the
  default branch, and a test that came to read a record shows there.
- **The job still reports,** so a required check is satisfied. A workflow-level `paths-ignore` would report nothing
  and skip the docs check too.
- **A project whose own tests read its records** sets `records_dirs = []`, which turns the skip off, or names fewer
  folders.
- **The managed tests read no record's text.** Measured on the template's own suite, with every `open`,
  `os.listdir` and `os.scandir` under those folders recorded by an audit hook: no managed test opened a file there,
  and five listed the folders as part of a walk of the whole tree, taking names and kinds only, which is why only an
  added or modified ordinary `.md` file counts. That says nothing of a project's own tests: see the bullet above.
  An audit hook hears a test's own process and no other, so a test that reads a record through a child process, or
  through `git`, is found by reading the test and not by the hook.

**Parity is a test, not a hope.** `tests/test_tooling.py` takes the stages from `tools/check.py` (the same function
`make check` runs), reads the `run:` commands out of the workflow and fails when a stage is not run, is run in another
order, or when the workflow runs a check command the runner does not. A command that is commented out is not a step. Turn a
module on or off in `framework.toml` and the test names the step to add or remove. Without it, local green and CI green mean
different things, which is the failure the first CI run of a project usually finds.

## Why two operating systems

The project may be developed on one system, but a path is case-sensitive on the other. A link or an import with the wrong
case works on a case-insensitive disk and fails on a case-sensitive one, so the docs check would pass on Windows alone and a
dead link would ship. The matrix does not cancel the other leg when one fails (`fail-fast: false`): a failure on one system
only is exactly the signal it exists to produce.

## When each system runs

**A pull request and a push to the default branch run Linux. Windows runs nightly, when the default branch has a
commit from the last 26 hours, and whenever the workflow is run by hand.** That is how the seeded workflow starts, and
it is a choice about cost: a forge bills a Windows minute at about twice a Linux one, and the tests are the longest
thing the job does. A failure only Windows shows is therefore found the next morning and not on the pull request; run
the workflow by hand on a branch when a change is likely to be one (paths, line endings, a subprocess, a file lock).

- **Both systems stay listed in the matrix,** and an `exclude` with one expression takes Windows out of the runs
  that are not nightly or by hand. A managed test asks every repository's workflow for the two systems, each on a
  line of its own, so a workflow that drops one is a finding.
- **To run both systems on every pull request and push,** delete the `exclude` and its one line. A project whose
  authors do not work on Windows, or whose users mostly do, has a reason to.
- **To add an occasion,** add it to the expression: `(github.event_name == 'pull_request' &&
  startsWith(github.head_ref, 'release/'))` runs Windows on a pull request from a release branch.
- **The `changed` job decides and judges nothing.** It runs on the schedule only, asks git for a commit from the
  last 26 hours (two hours of slack, since a scheduled run starts late on a busy forge) and the `check` job runs when
  there is one. A git that fails there fails the job; it is never read as "nothing new".
- **The `check` job's condition says `!cancelled()`, never `always()`.** It has to run when `changed` was
  skipped, which a plain condition would not allow. A forge asks a running job's condition again when its
  run is cancelled, and a job that answers `always()` is not cancelled: a newer push would leave the older
  run's job running, and billed.
- **The run's event is in the concurrency group,** so a push to the default branch does not cancel the nightly run
  or a run by hand, which share its ref.
- **The nightly run and a run by hand ask for every test** (`FRAMEWORK_TESTS: all` in the job's `env`). On a
  pull request and a push, a test the release proved is skipped where the lock says nothing it tests has
  changed ([testing.md](testing.md), *A test the release proved*). What the lock cannot see is the machine,
  so the runs that have both systems in them are the ones that ask it. A night with no new commit runs
  nothing; the next push brings the next one.
- **A workflow made before this section** has neither the schedule nor the exclusion and runs both systems every
  time. It is the repository's own file and no update changes it: the release notes in `updating.md` give the
  lines to add.

## Rules for a step

- **One command per step, never piped.** A pipe can swallow the exit code of the command before it; the test fails on a `|`.
- **Hardware the runner lacks is skipped with a reason**, never silently and never to get green
  ([testing.md](testing.md)).
- **A failing run is read before the push is called finished** (`gh pr checks --watch` on GitHub): a push is not done until its
  CI run's conclusion has been read.
- **No stage step can fail silently or be skipped.** A stage step with `continue-on-error` or an `if:` stays green while it fails
  or never runs; the parity test fails on one. **One `if:` is allowed, on the tests stage and nowhere else:**
  `if: steps.changes.outputs.records_only != 'true'`, exactly. Where a workflow carries it, the same test holds the
  *Records only* step to its shape: one step with `id: changes`, before *Tests*, on a pull request only, the two
  commits passed through `env`, and a run line with no `$` in it.
- **The token reads the repository and nothing else** (`permissions: contents: read` at the top). A step that needs more
  says so in its own job, scoped to what it uses, and a secret is never echoed.

## Required checks: the ruleset

Nothing in a workflow stops a merge: a pull request with a red leg can be merged until the forge is told which
checks a merge requires. That is a setting of the forge and not a file, so the repository keeps it as a file all the
same, `.github/rulesets/default-branch.json`, and `tools/required_checks.py` stands between the file and the forge
([tooling.md](tooling.md), *Required checks*).

- **The file is the ruleset**, as the forge imports it: the default branch cannot be deleted or force-pushed, and
  the required checks are listed by the names the forge reports them under. As seeded they are `ubuntu-latest` and
  `commit messages`, the two every pull request of the seeded workflow reports. `windows-latest` is not among them:
  as seeded, Windows does not run on a pull request (*When each system runs*), and a required check that never
  reports blocks every merge. A repository that deletes the two `exclude` lines adds `windows-latest` to the file.
  A pull request is not required to be up to date with the default branch: requiring it would rerun every open pull
  request at each merge.
- **Changing the file does not change the forge.** The live ruleset is what a person last applied.
  `uv run python tools/required_checks.py` says where the two differ, and whether each required check has reported
  on a real commit; a person runs `--apply`. **An agent never runs `--apply`, with `--yes` or without**: a forge's
  settings are a person's act. `--apply` asks the person to type the repository's name before it sends anything.
- **A leg added** is not required until its name is in the file and a person applies it, after the merge that adds
  the leg: required first, it would block the pull request that brings it. **A leg renamed or removed** would block
  its own pull request, since the live ruleset still requires a name that no longer reports: a person runs `--apply`
  from that pull request's branch before merging it, and other open pull requests take the default branch in before
  they can merge. `--check` names the case.
- **Going around it.** The admin role may bypass the ruleset, on a pull request only: the forge shows the merge as
  blocked and offers the bypass, which it records, so merging red is possible and never an accident. A direct push
  to the default branch is narrowed and not ended: commits no check has passed are refused, and commits that
  passed on another ref still go in. The ruleset does not require a pull request or a review; add those rules to the
  file if the repository wants them.
- **A plan without rulesets.** The forge does not offer rulesets on every plan for a private repository. The tool
  reads no answer as "there is none": it prints what the forge said, and adds a sentence when the forge itself
  speaks of a plan. It says what the forge answered, and not whether a plan enforces a ruleset it accepted.

## Dependency updates

`.github/dependabot.yml` opens a weekly pull request for the dependencies (the `uv` ecosystem, which updates the lock file
with `pyproject.toml`) and for the actions the workflow uses. Each
goes through this CI like any other change, which is the point: a bump that breaks the suite is found by the gate and not by
a user.

## What is deliberately not here

No second workflow that repeats the stages under another name, and no step that runs a command `tools/check.py` does not:
if a check is worth running in CI it is worth running locally, so it is a stage. **There are three exceptions.** The
`changed` job (*When each system runs*) checks nothing either: it decides whether a scheduled run has anything to
prove. The
*Records only* step (*The shape*) is no stage because it checks nothing: it decides whether *Tests* runs, from a
pull request's two commits, which exist only on the forge. **The other is the `commits`
job**, on a pull request: `tools/check_commit_msg.py --range` checks every commit the pull request brings, and who opened
it (a bot's commit keeps the bot's own sign-off on a pull request the bot opened, or when a release tag in the
repository holds it: the job prints each of those with its tag, and what is trusted is whoever can push a tag), and holds the pull request's description to the attribution rule (`--pr-body`; fenced code is an example and is not
read; a switch can turn this one rule off, below) and to two rules of the record: its `Board` line names tickets or says `none (reason)`, read as `ticket-ref`
reads a document's (a description with none is rejected, unless a bot such as Dependabot opened the pull request),
its value the label's own line and a list directly under it, ended by anything that is not a list item or by an
item that opens with a bold label, and each ticket it names is changed by the branch, its `State` or its progress (a
criterion ticked, a log line). Where the board is one page kept by hand (no ticket file under `board_dir` at the
branch's head nor where it left the base, the form in which the docs check stands down), the value is taken as written: anything but an empty
value or `none` without a reason; and each
open question (`Q1 (@login): ...`) has its answer (`A1 (@login): ...`), every `Q`/`A` line held to that form
under an `## Open questions` heading or bold title, and elsewhere a line whose parentheses open with a login. It
warns of a relative link and a bare `#12` linked nowhere in the description's prose, outside code, each as an
annotation on the run's page, ten at most, and never fails on one ([workflow.md](workflow.md), *Every reference
is a link that opens*). The
description is read from the forge when the job runs, on each push, so after correcting it re-run the failed
job, or push again; an edit to it alone runs nothing. Where the forge cannot be read, the job warns and checks the
copy the event carried (#489). That exists only on the forge: locally there is no pull request, so a stage could only guess its base, and the
`commit-msg` hook already checks each commit as it is made. Any other check is a stage. The job runs the pull request's
own `tools/check_commit_msg.py`, `project.json` and `framework.toml` (its roster and its `[ci]` switch), so a pull request that edits any of them is checked by its
edited copy: that change is in its diff, and the merge is where it is reviewed, as for a new roster row.

**The description's attribution rule is a switch** ([#551](https://github.com/HogJonny-AMZN/ai-first-template/issues/551)):
`check_pr_attribution` in `framework.toml`'s `[ci]` table, `true` when the key or the table is absent. A repository
whose pull requests are opened from a tool that writes an attribution footer into the description, which the author
cannot take out, sets it `false`, with the reason in a comment beside it. `tools/check_commit_msg.py` reads it from
`framework.toml`, as it reads the roster, so the workflow is the same either way: the job still reads the description,
with its token, and still holds it to the `Board` line, the tickets it names and the open questions. Only the
attribution rule of the description is off, and the job's count line says so (`attribution not checked`). Every
commit is still held to the attribution rule and the sign-off, by the hook and by this job. A pull request that turns
the switch off is checked with it off, as one that edits the roster is checked with its row (above), and where the
base's `framework.toml` has the rule on, the count line adds `this pull request turns it off`, so whoever merges
it sees that the pull request is the one that turned it off. Where the base's file cannot be read or is not valid, it adds
`whether this pull request turns it off could not be told` and fails nothing: not knowing is said, so the person
merging looks, and never taken for "it does not" ([python.md](python.md)).
