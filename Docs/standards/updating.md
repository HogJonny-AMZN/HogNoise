# Taking a template release into a repository

**Status:** Living. Managed by the template: a repository's copy must match, so do not edit it here; propose a change to the
template. How a repository made from the template (`init new`) or brought under it (`init adopt`) takes a newer release:
`framework_sync.py --update` does the mechanical part on a local branch (*With `--update`*), and the steps by hand stay,
as what it does and for a release it cannot take.
Where an older release's notes say board row, board rows, row id, row ids, row file, row files, landed row or landed rows, read ticket, tickets, ticket id, ticket ids, ticket file, ticket files, landed ticket or landed tickets: 0.13.0 renamed the board's unit, and the notes stand as written.

**This project's additions** go in `updating-project.md` beside this file, when it has any: an extension adds rules and
never weakens these. To relax or contradict a rule here, override this file in `framework.toml` with a reason that names
the rule.

## What an update is, and is not

It is **one reviewable pull request**: the managed and parametrised files that the release changed, added or removed, the
lock that records the release's hash of every managed file, and the version in `framework.toml`. It does not touch a
project-owned file (a README, `pyproject.toml`, the board, the handoff, the glossary, `framework.toml` beyond its version), a
file the repository overrides, or the repository's history.

`init new` over a repository locked to another version **refuses**, on purpose: it would overwrite what the repository has
changed since. So the release is rendered into a scratch folder and ported from there.

A release that adds a renderer may need two project-owned lines the repository adds by hand, because the update does not
touch its Makefile or `.gitignore`: a target that runs the renderer, and an ignore line for the page it writes (`make journal`
and `Docs/journal/INDEX.md`; `make board` and `Docs/plan/BOARD.md`). The release notes say which. A hand-kept board stays
valid: a repository takes the row-file form when it converts its board, never through an update.

## Patch, minor or major

A release's version says what taking it asks of a repository. One question decides it: **on the day a repository takes
the release, can its gate turn red, or must it do something by hand?** If so, the release is a minor; if not, a patch.
One exception comes first: a check fixed to catch what it already claims to catch is a patch even when it turns a gate
red, because the rule it enforces was already stated.

| A change of this kind | Is a | Because |
| --- | --- | --- |
| A fix to a managed file that changes no check | patch | Nothing to do but take it |
| A check fixed to catch what it already claims to catch | patch | The repository already broke a stated rule; the notes warn that its gate may name it (0.11.4's log-format fix) |
| A fix to a seed (a project-owned file) | patch | An update never rewrites a seed; the release names it under *Seeds it fixed*, and porting it is the repository's choice |
| A harness setting in a managed adapter file that changes no check | patch | It changes what an agent does, not what the gate passes |
| A framework ledger entry, a standard's wording, a new skill | patch | Read, not enforced |
| A new finding name in an existing stage, or a check that refuses what it passed before (other than the fix above) | minor | The gate can turn red on the day |
| A new stage, or a new step in CI | minor | The same, and the repository's CI may need it |
| A changed contract: a flag, a configuration key, a file's required form | minor | The repository may need to change what it wrote |
| A step the release notes ask a repository to do by hand | minor | It must act |
| A change that removes or renames what a repository relies on, with no path forward in the release | major | Only after `1.0.0`; before it, a minor that says so |

A release carries the largest bump of its changes. **Before `1.0.0`** nothing is promised beyond the release notes, and
nothing is major: a breaking change goes in a minor whose notes say so. **`1.0.0`** is declared by the template's owner,
when its contracts are stable enough to promise; this table is the promise it makes. In the template's tracker, an
issue carries the label `release: patch` or `release: minor` by this table
([#300](https://github.com/HogJonny-AMZN/ai-first-template/issues/300)).

## Before you start

- The working tree has no modified or staged path and is on a branch (an untracked file may stay where the
  update does not write: *With `--update`*): by hand, a branch of its own (`git switch -c chore/template-X.Y.Z`);
  with `--update`, the branch it should start from: the default branch, a worktree on a local branch at it, or a
  branch holding only the commits the update needs first (the removal of a copy, or a restored locked copy, below). `--update` makes
  `template-update/vB` from there itself, so a branch made only to hold it is left unused.
- **In a worktree** ([#526](https://github.com/HogJonny-AMZN/ai-first-template/issues/526)), give it a branch of any
  name but `template-update/vB`, at the default branch's tip: `git fetch origin` then
  `git worktree add -b update-base <path> origin/<default>`, and run `--update` there. The two usual ways are both
  refused: `-b template-update/vB` makes the branch `--update` makes itself (`template-update/vB exists`), and
  `--detach` leaves no branch (`HEAD is detached`). `update-base` is left unused; once the update has merged,
  remove the worktree and then the branch (`git worktree remove <path>`, then `git branch -D update-base`).
- `uv run python tools/framework_sync.py --check` is clean. An edit that is already there would be mixed into the update's
  diff and hidden by the new lock.
- When `--check` names an `edited` file that is already on the default branch (an accepted suggestion on an earlier pull
  request, say), decide it before the update
  ([#489](https://github.com/HogJonny-AMZN/ai-first-template/issues/489)). Where the release you take fixes what the edit
  repaired, or the edit was not meant, restore the locked copy in a commit of its own on the branch you start from:
  `git log --oneline -- <path>` lists the file's commits, and `git checkout <edit-commit>^ -- <path>` brings back its
  copy from just before the edit. Where the edit came in the same commit as a template update, no commit holds the
  locked copy: take it from the template, `git show vA:payload/<path>` in a clone at the locked release. `--check` is
  then clean. Where the edit must stay, give the file an override in `framework.toml` with its reason, and it is kept
  past the update; from then on the release's changes to that file are yours to merge by hand.
- Start the findings log (below). It is kept as the work goes, not written from memory at the end.
- Take the template's releases at most weekly, unless one fixes what blocks the repository: each update is a pull
  request, and a pull request is the unit of review cost.

## Keep a findings log

This procedure, and the release's notes, are wrong somewhere for some repository. When it is yours, write it down as it
happens, so that the template is fixed for the next one: the log is how a repository reports back. Record:

- **What is a finding.** A step or the notes were wrong, unclear, or silent where a decision was needed. A guess was
  made. A check passed while the repository was not done. Something broke that no step mentioned. A step cost far more
  than it said.
- **Each entry:** the guide, its section and step; what it said; what was true; what was done instead; and the evidence
  (a command and its output, a commit).
- **Where it goes.** The update's pull request (step 7) has a section *Template findings*: the log, or "none". A
  repository with a handoff notes it there too, for a session that resumes the update.
- **Back to the template.** Once the pull request is open, file the log as one issue on the upstream
  (`gh issue create --repo <upstream>`, where `<upstream>` is the upstream as `--upstream`'s first line prints it,
  with its host: `github.com/owner/name` for a bare value), and link each to the other. **Filing waits for the owner's
  go**: it writes to another repository.
- **Do not fix the template from here.** Work around the finding, say so in the entry, and leave the fix to the
  template's own pull request.

## With `--update`

`uv run python tools/framework_sync.py --update` does steps 2 to 5 below and commits the result as **one commit on a new
local branch**, `template-update/vB`. The code that runs is the repository's own copy of the tool, so the release that
first ships `--update` is taken by hand, by its own section; every later release can be taken with it. Its limits are
those of the release you are on, not of the one you take: the 0.12.0 copy refuses any untracked file (0.12.1's step
1), so a repository on 0.12.0 commits or ignores them first ([#461](https://github.com/HogJonny-AMZN/ai-first-template/issues/461)). That release
can also be taken by running its own `tools/framework_sync.py --update --root <repository>` from a clone of its tag:
the same trust as step 3's render, which runs the release's code too.

- **Where it starts.** On the branch the update goes on top of (usually the default branch), with no modified or
  staged path and a clean `--check`, as *Before you start* says; it makes the branch itself. An untracked file
  (an editor's workspace file, a scratch note) is left alone and named in the report, unless it is where the
  update writes or deletes, or where the release adds a file, whatever the untracked one holds and whether
  or not git ignores it: its commit stages its own paths by name, and git could not restore a file it never
  held ([#328](https://github.com/HogJonny-AMZN/ai-first-template/issues/328)). It refuses, exit 1 and nothing written, a
  modified or staged path and an untracked one in its way (it lists the paths), a detached `HEAD`, a sync
  finding, a `--root` below the top level, and a branch
  `template-update/vB` that already exists. When the lock is the newest release, or ahead of it, it says so and writes
  nothing.
- **What it does.** It lists the tags with `git ls-remote`, fetches the newest and the locked one, and plans with each
  release's own `init` in a child process (the same trust `--upstream` extends). It decides every path as step 4 does,
  edits `framework.toml` as text (the version, any override the release made stale or no longer names, and, where the
  `journal` module is on and the file has no `journal_rules_from`, that line with the day after the update), keeping its
  comments, and checks the commit message with the repository's own `tools/check_commit_msg.py`, all before it writes.
  Then it writes on the new branch, runs `--check`, and commits with no hook run, so `make check` on the branch is
  the commit's first check. A failure in the write or the commit
  rolls back to where it started. A `--check` finding after the write is the tool's own fault: it keeps the branch,
  uncommitted, and prints how to drop it.
- **What it leaves to you.** Each overridden file the release changed, listed in the message with the `git diff` that
  shows what changed (step 4's judgment); the release's hand steps, their titles a checklist in the commit message and
  their text in the report, read by *Several releases at once*: each *Take* is marked as the render it did, the
  seeds it wrote are named, so a step that copies one is done, and a
  skipped release's *Check it* as waiting for the one check against B; the sync the repository's CI runs, extras included (`make sync` syncs the `dev` group
  only, so it removes them, and `make check` then skips their tests without a finding), and `make check` on the branch.
  The sync is needed when the update changed a manifest or `uv.lock`; when it changed neither, the environment
  is already the one the lock describes, and the report's `next:` line says which: the manifests and lock its
  commit changed, or no sync unless a hand step changes one ([#601](https://github.com/HogJonny-AMZN/ai-first-template/issues/601)). A machine that holds packages beside the lock (a sibling repository's
  package installed by hand, editable) loses them to an exact sync, and `make check` then skips their tests
  without a finding too: sync inexact there (`uv sync --inexact`, with the groups and extras CI names), or
  put them back afterwards, and say which in the pull request ([#348](https://github.com/HogJonny-AMZN/ai-first-template/issues/348)). Also yours:
  a journal entry staged on the branch before `make check`, whose one commit brings none (`journal-branch` counts
  a staged session file), and committed with the hand steps' repairs, since the hook runs the whole docs check. When
  the day's session file is open on another branch, write a second session file for the same day, with its own
  intent lines, so the two branches do not conflict in one file
  ([#509](https://github.com/HogJonny-AMZN/ai-first-template/issues/509)). Link it only to files on this branch:
  its `**Preceded by:**` names a file the default branch has (the previous day's), and the day's other file is
  named in words with its branch, since `links` fails a link to a file this branch does not have ([#601](https://github.com/HogJonny-AMZN/ai-first-template/issues/601)); and
  step 7: push the branch and open one pull request with *Template findings*. It pushes nothing.
- **What it does not take.** A release whose plan refuses this repository, a path the repository's `.gitignore`
  ignores, a `framework.toml` it cannot edit by plain lines (an override in an inline table), and a message the
  repository's check rejects are each refused, exit 1, nothing written: take that release by the steps below, or fix
  the cause and run it again. So is a file the release first makes managed that the repository already has a copy
  of, which the lock does not record (`exists with different content and is not recorded in framework.lock`):
  commit the removal of the repository's own copy first, then run it again, and the release's copy is written.
- **Credentials.** It reads the upstream with git, at `https://<upstream>.git`, so a private upstream needs git's own
  credentials (a credential manager, or SSH through git's configuration), not `gh`'s login. An upstream on another
  GitHub host is named `host/owner/name` in `framework.toml`; git needs a credential for that host too. It never
  prompts: a credential git cannot get is exit 2, with git's own words. `git ls-remote https://<upstream>.git` from the
  repository shows whether git can read it. Until a repository has taken the release that accepts `host/owner/name`,
  configuration that sends git to another host (`url.<base>.insteadOf`) goes in the global config, not the
  repository's: the fetch runs in a scratch folder, which does not read the repository's configuration.

## The steps

By hand: what `--update` does, and the way to take a release it cannot.

1. **See what moved.** `uv run python tools/framework_sync.py --upstream` prints `lock is behind: A locked, B current, N managed
   file(s) changed, M added, K removed` and lists each path as `changed`, `added` or `removed` (and marks one the repository overrides). It writes
   nothing. **It says "current" whenever the versions are equal, without comparing files**, so a fix released without a version
   bump is not seen: the template bumps the version for every release. It names the latest release, never `main`:
   the version bump merges before its tag, so for a while `main` names a version that is not yet one to take
   ([#178](https://github.com/HogJonny-AMZN/ai-first-template/issues/178)).
2. **Get the release.** Clone the tag into a scratch folder **outside** the repository:
   `git clone --branch vB --depth 1 https://<upstream>.git <scratch>/template` (`<upstream>` is the upstream as
   `--upstream`'s first line prints it, with its host). The tag is annotated, so the clone prints
   `warning: refs/tags/vB ... is not a commit!` and git's advice about a detached HEAD: both are expected, and the
   checkout is the release. Read the release's notes (`https://<upstream>/releases/tag/vB`, or
   `gh release view vB --repo <upstream>`): they say what a repository has to do beyond the files.
3. **Render it for this repository.** Make `<scratch>/rendered` and copy the repository's `project.json`, `framework.toml` and
   `framework.lock` into it, then change `"template_version": "A"` to `"B"` **in the lock's copy** (JSON), so `init`
   accepts it. A lock left at A is refused, and the refusal names the cause: `framework.lock is for template A but this
   payload is B`. The `framework.toml` copy stays as it is: `init` takes the version from the release, and reads only
   the module choices, the overrides and the roster from it
   ([#224](https://github.com/HogJonny-AMZN/ai-first-template/issues/224)).
   `init` reads the repository's module choices and overrides from `framework.toml`, and the day it was first run from the
   lock, not from `project.json`: render into an empty folder and a module the repository turned off comes back on and a
   dated file takes today's name. Then, from the repository's root:
   `uv run python <scratch>/template/payload/tools/init.py new --answers project.json --target <scratch>/rendered --no-sync --no-checks`.
   This is what the release would write for this repository, in a folder that is not the repository. **It runs code from the release** (the same trust `--upstream` extends); read the diff of
   `payload/tools/init.py` first if you do not trust the tag's author.
4. **Port the files, one path at a time**, from the list in step 1:
   - *changed*, not overridden: copy `<scratch>/rendered/<path>` over `<path>`.
   - *added*: copy it in. *Removed*, not overridden: delete it.
   - *removed and overridden* (the report says so): the release no longer ships the file, so the new lock drops it. Decide
     whether the repository keeps the file as its own (it stays, unlocked, like a project-owned file) or deletes it, and
     **delete its `[[overrides]]` entry either way**: an override for a path the lock does not list is `override-unknown`.
   - *changed and overridden* (the report says so): do not copy. Compare (`diff <path> <scratch>/rendered/<path>`) and decide as
     in *Adopting*, step 6: take the template's (copy it, delete the override), extend (the repository's additions move
     into the extension the base names, the template's base is copied over, the override goes), keep the repository's
     (the override and its reason stay, and the reason must still name the rule it contradicts), or improve the
     template. **To keep it, first read what the release changed in the file**: in a clone with both tags,
     `git diff vA vB -- payload/<path>`. To carry that change into the kept copy, merge three ways:
     `git merge-file <your copy> <its vA> <its vB>`, with the two releases' copies from `git show vA:payload/<path>`
     and `git show vB:payload/<path>`, each redirected to a file from Git Bash (Windows PowerShell 5.1's `>`
     writes UTF-16, which the merge reads as a different file). Give all three the same line endings first: a
     CRLF working copy against the releases' LF makes the whole file one conflict ([#601](https://github.com/HogJonny-AMZN/ai-first-template/issues/601)); start from the
     repository's committed copy, `git show HEAD:<path>`, written the same way, and copy the result over
     `<path>`. For a parametrised file (`AGENTS.md`), the releases' copies still hold their placeholders
     where your copy has the project's name: take the release's side from the render,
     `<scratch>/rendered/<path>`, or expect those lines to conflict. `--update`'s message names the same merge
     for each kept file.
     A tool ported in the same update may now enforce a rule that only the new text
     states (a new board field, a new ledger entry): carry each such rule into the kept file, and say so in the
     override's reason. A kept `failure-modes.md` never receives the release's new framework entries, while the
     managed files that cite them (the definition of done, the skills) do: the release notes list the
     entries added, so carry them in, or cite them as the template's entries. A managed file cites one as "the
     framework ledger's entry N" with its title, so where a kept ledger numbers its own entries the title shows
     that the number lands elsewhere ([#345](https://github.com/HogJonny-AMZN/ai-first-template/issues/345)). **A kept file is also
     cited by the managed files that arrive beside it**: a section by its name (the pull request template's
     *Error paths* line names one in `testing.md`), an entry by its number. Search the managed files for the
     kept file's name (`git grep -n "testing.md" -- Docs .agents .github AGENTS.md`), and for each section or
     entry they name, see that the kept file has it; add what is missing to the kept file or to its
     `X-project.md` extension. The `links` check follows a link to the file and not to a section in it
     ([#335](https://github.com/HogJonny-AMZN/ai-first-template/issues/335)). When the release changed only text the
     kept file never had (a row the repository's copy left out), and no check that runs here enforces a rule from it
     (its check is off, or needs what the repository does not have), there is nothing to carry: keep the override as
     it is, and say so in the pull request ([#213](https://github.com/HogJonny-AMZN/ai-first-template/issues/213)). A
     check counts whether this update ported it or it ran before: where `landed-rows` already ran, 0.10.1's draft-first
     step had to be carried into a kept copy of the `review-and-pr` skill
     ([#220](https://github.com/HogJonny-AMZN/ai-first-template/issues/220)). An extension (`python-project.md` beside `python.md`, `project.md` in a skill's folder) is never
     touched by an update: it is the project's, and no release ships one.
   - A *skills mirror* or a generated adapter is not ported by hand: port the canonical `.agents/skills/` file, then
     `uv run python tools/sync_adapters.py --write`.
5. **Record the release.** Copy `<scratch>/rendered/framework.lock` over `framework.lock` (it keeps the repository's own
   `initialised` day, because step 3 seeded it). Set `template_version` in `framework.toml` to B. The lock holds the
   template's hash of every managed file **including the ones the repository overrides**, so an override stays a standing
   difference from the template, not from the lock. Do not copy the rendered `framework.toml`: it is the template's seed, not
   the repository's.
6. **Check it.** `uv run python tools/framework_sync.py --check` is clean (every override in force still listed with its
   reason), `--upstream` says `lock is current: B locked, B is the latest release`, and `make check` passes. If the docs
   check calls a document the release **added** an orphan, the managed file that links it is one this repository overrides
   (an overridden file keeps the repository's text, so the template's new link never arrives): link the new document from
   the repository's own map, `Docs/README.md`, beside the other standards.
7. **Commit it on the branch and open one pull request** that names the release, lists the paths ported, says what was
   kept as an override and why, and carries *Template findings*: the findings log, or "none". Nothing is committed for
   you.

**Several releases at once.** B is always the latest release, however far behind A is: one render of B ports every
managed file changed since A, so there is no stop at a release in between, which would be rendered and locked only to be
replaced. What the render does not carry is each release's hand steps. After step 4, work through the release sections
below from the one after A up to B's, oldest first, and do each one's steps in its order, with three exceptions found by
name, not by number. A section's *Take* step is the render already done, though what it says `make check` then reports
still holds. A step that comes before *Take* (0.8.0's history fetch in CI) is done before the render. A section's
*Check it* waits: step 5 records B, and step 6 checks once, against B
([#218](https://github.com/HogJonny-AMZN/ai-first-template/issues/218)).

## Turning a module on

A module that is off (`process-map`, say) is turned on later by its own procedure, not by an update: `--upstream` says
*current* whenever the versions are equal and lists no path, the lock lists managed files only, so a project-owned seed is in
no list, and step 5 keeps the repository's own `framework.toml`, so a module set on only in the scratch copy is off again in
the repository. The release locked must be one that ships the module; take that release first if it is not. A module
set on with none of its managed files in the lock is the sync check's `module-absent` finding, from step 1 until
step 5 records the lock, so a module switched on and never installed does not pass the gate
([#483](https://github.com/HogJonny-AMZN/ai-first-template/issues/483)). A module whose files are all project-owned
has nothing in the lock, so the check cannot see it: step 4 is the whole of it.

1. **Set it on in the repository's own `framework.toml`** (`process-map = "on"` under `[modules]`). This is the choice that
   persists.
2. **Render the locked version, not a new one:** steps 2 and 3 above with B the version already locked, so nothing else
   changes. The render reads the repository's `framework.toml`, now with the module on.
3. **The managed files:** every path in `<scratch>/rendered/framework.lock` that the repository's lock lacks is the module's;
   copy each one in. A skills mirror is regenerated (`uv run python tools/sync_adapters.py --write`), not copied.
4. **The project-owned seeds:** the render's record (the log under `<scratch>/rendered/logs/` whose path the render prints)
   names each file with its class and module (`create  <path>  [project-owned, <module>]`); copy each one the repository
   lacks, and **never one it has**: a file there is the project's.
5. **Record it:** copy the rendered lock over the repository's (it keeps the repository's `initialised` day, which the
   render in step 2 seeded).
6. **The workflow step:** the CI parity test (`tests/test_tooling.py`) names the command of every stage the workflow does not
   run; add a step for the module's stage to `.github/workflows/ci.yml`, in the check runner's order.
7. **Check it:** `uv run python tools/framework_sync.py --check` is clean, `make check` passes with the module's stage in its
   summary, and the docs check is clean. Commit it on a branch and open one pull request that names the module.

## Seeds it fixed

A project-owned file is the repository's once it is seeded, so neither `--update` nor the steps above rewrite it, and a
fix the template makes to one does not arrive on its own
([#290](https://github.com/HogJonny-AMZN/ai-first-template/issues/290)). The mock project ([layout.md](layout.md), *The mock project*) is where this matters most:
it is code, and code has faults. A release that fixes a seed says so in its section below, under **Seeds it fixed**,
with the issue and the paths. For each one:

- **The repository removed the mock project, or rewrote the file:** nothing to do.
- **It still has the seed as written:** port the fix by hand. In a clone of the template,
  `git diff v<previous>..v<release> -- payload/<path>` shows it, with the placeholders (`your-project-name`,
  `your_project_name`) and the project's name token where the repository has its own names.
- **A row for a table the repository keeps in its own shape** (a docs map adopted with its own columns, such as
  `| Read this | For |`): a section gives each new row in the seed's order, `| If you are... | Read |`, so put its
  cells in your order ([#465](https://github.com/HogJonny-AMZN/ai-first-template/issues/465)).

## When it goes wrong

- *Step 3 refuses (exit 1) or fails (exit 2).* The message names the file or the answer: the lock's copy left at A (step
  3), a managed file in the folder that differs and the lock does not record, two names that differ only in capitals,
  a file where a folder must go, or a release that changed what `project.json` must hold (read the release notes). A
  folder that is not empty is not refused as such ([#224](https://github.com/HogJonny-AMZN/ai-first-template/issues/224)).
  The rendered folder is scratch: delete it and run again.
- *`--update` refuses (exit 1) or cannot tell (exit 2).* Its first line says which and why, and nothing was written,
  unless it says it kept its branch after a `--check` finding: then it prints the steps that drop it. A refusal it
  cannot get past is a release to take by the steps above, and a finding for the log.
- *`--check` reports `edited` after step 5.* A path from the list in step 1 was not ported, or was ported from the wrong
  folder. Run `diff <path> <scratch>/rendered/<path>`.
- *`--check` reports `override-stale`.* A kept override now equals the template's version: delete the override.
- *`--upstream` says git has no credential for a host.* An enterprise host is a separate sign-in: sign in to it once
  with git, or run `gh auth login --hostname <host>` and `gh auth setup-git --hostname <host>`, then run step 1 again.
- *`--upstream` still says behind.* The version in `framework.toml` or the lock was not set to B, or B is not the latest
  release: run step 1 again.
- *A file you did not expect is in the list.* The release changed a managed file for every repository; read the release
  notes before keeping an override.
- *`git status` lists git-lfs's hooks in `.githooks/` as untracked* (`post-checkout`, `post-commit`, `post-merge`),
  in a repository that uses Git LFS. Do not commit them. If it also lists `.githooks/pre-push` as modified, git-lfs
  wrote its own over the template's: restore the template's (`git checkout -- .githooks/pre-push`), which runs
  `git lfs pre-push` itself. Then run `make hooks` on a release from 0.16.0 on: it keeps git-lfs's other
  three, writes any that is missing, and names them in the clone's `info/exclude`, so `git status` no longer lists
  them; run it once in each clone and worktree. A repository that already committed them may keep them
  ([#519](https://github.com/HogJonny-AMZN/ai-first-template/issues/519)).

Missing the next release costs more than this one: `--upstream` exits 1 when a lock has been behind for longer than
`max_age_days` (default 14, under `[framework]` in `framework.toml`), so the procedure is best run when it is first reported.

## 0.6.0: board rows stay true

0.6.0 adds two docs-check findings for a board kept as row files, `board-state` and `waits-on`, and framework ledger
entries 33 and 34. It was released with its steps in [its notes](https://github.com/HogJonny-AMZN/ai-first-template/releases/tag/v0.6.0)
only; this section is them, so a repository taking several releases by this guide does not miss them
([#207](https://github.com/HogJonny-AMZN/ai-first-template/issues/207)).

1. **Take 0.6.0**, by the steps above.
2. **The board README and the glossary are the repository's own**, so the update does not change them. Copy from the
   release's seeds: into `Docs/plan/board/README.md`, the `Waits on` line in the example, `Verdict` on any row but a
   gate, the *Moving a row* and *A wait on other work* paragraphs, and the rule that a row is work in this repository;
   into `Docs/glossary.md`, a **Waits on** row, and the **Row file** row naming its new line.
3. **Tidy what `make check` finds.** A landed row in *Next*: its `Section` becomes `now`. A queued row in *Now*: `next`.
   An Icebox row saying it was pulled forward beside its *Now* row: delete it (the *Now* row keeps the history). A
   verdict that waits on other work in prose ("after X lands"): a `Waits on` line linking X's row, and if X has
   landed, the row decided again. A row moved off the Icebox to *Now* also needs an `Owner`.
4. **Check it.** `make check` passes.

## 0.7.0: the repository layout

0.7.0 moves a repository's code into workspace members ([layout.md](layout.md)), from a root `src/` or from a package
at the root (a flat layout). The update itself (the steps above) brings the managed files, and after it the gate fails
(`legacy-src`, `legacy-root`) until the code moves. Moving it is this section, done in the repository's own session, one
step at a time, each ending with the check it names. Paste the section into that session as it is, and keep the
findings log (above) through it.

1. **Take 0.8.0 or later first**, by the steps above: `legacy-root` arrived in 0.8.0, so a repository that stops at 0.7.0
   is not checked for the flat layout. `make check` then fails with `legacy-src` for each package of a root `src/`, and
   with `legacy-root` for a root manifest that builds a project (`[project]`) and for each package folder at the root,
   and with nothing else that the release did not bring. So the 0.8.0 update's own *Check it* passes except for those
   two findings, which this section clears; the update and this section may be one pull request or two.
2. **Choose the members.** For each package either finding names, under `src/` or at the root: an app (`apps/<app>/`) if
   it is launched, a library (`packages/python/<name>/`) if other code imports it. Name each from the slug: folders and
   distribution names with hyphens (`acme-tools-core`), import packages with underscores (`acme_tools_core`). A package
   that keeps its import name keeps every import of it working; a rename is a separate change, after this one.
3. **Before moving, search** for what the move breaks without failing an import or a test:
   - **Counted parents.** `Path(__file__).parents[N]` and `__file__` that find the checkout: the move shifts every count
     silently, and an off-by-N path fails far from its cause. Replace the count with a walk up to a marker
     (`framework.toml`), in one helper.
   - **Each folder that moves, by name**, not only `src/`: string literals in code and tests included (a job's default
     output naming the old folder recreates it).

   **Move each package**, with `git mv` so its history follows: `git mv src/<package> apps/<app>/src/<package>`, or from
   the root `git mv <package> packages/python/<name>/src/<package>` (or the app's). Write the member's
   `pyproject.toml`: `[project]` with its name, version, `requires-python`, `authors` (each with a name and an email:
   `no-authors` refuses either missing; a project that deliberately named no address takes the owner's from
   `project.json`, which its signed-off commits already carry) and `dependencies` (each member it imports, with `[tool.uv.sources] <name> = { workspace = true }`),
   `[project.scripts]` for an app's entry points, and `[build-system]` (`requires = ["uv_build>=0.9,<0.12"]`,
   `build-backend = "uv_build"`). `uv_build` looks for the package under the distribution's name with underscores
   (`src/acme_tools_core/`): a package that keeps another import name (`core`) says so, with
   `[tool.uv.build-backend] module-name = "core"`, or `uv sync` fails with "Expected a Python module at". What the root
   manifest held for the package moves with it:
   - **Optional dependencies** stay on the member (`[project.optional-dependencies]`); `uv sync --all-extras` at the root
     installs them.
   - **Data files** under the package (a schema, a template) are packed by `uv_build` as they are; setuptools
     `package-data` has no counterpart to write.
   - **The license** is an SPDX string (`license = "Apache-2.0"`): a member cannot ship a file outside its folder, so
     `license = { file = "LICENSE" }` at the root does not carry over. A file the licence's terms require to travel
     with the code (the `LICENSE` text, a `NOTICE`) is copied into the member and named in
     `license-files = ["LICENSE", "NOTICE"]`; a test that compares each copy with the root's keeps them level.

   **A project's own scripts in `tools/`** (with their tests in the root `tests/`) are launchable units, so they are
   an app: `tools/` and the root `tests/` hold only the framework's files ([layout.md](layout.md)). Move them as a
   package is moved; when that is too much for this update, leave them, and say so in the pull request's *Decisions*
   with a board row for the move.

   Move its tests to the member's `tests/` with `git mv`, and remove every `tests/__init__.py`, the root's included. A test
   that added `src/` to `sys.path` stops doing so: the member is installed. A test that imports a helper beside it by bare
   name needs its folder's `conftest.py` to put that folder on `sys.path`, and the name unique across the members
   ([layout.md](layout.md), *Tests across members*). Then `uv run ruff check --fix .` removes the imports that leaves
   unused (`sys`, `Path`), and re-sorts the blocks when the project selects the isort rules (`I`), since each member's
   package is now first-party.
4. **The root manifest.** Remove the root `pyproject.toml`'s `[project]` table, and the `[build-system]` and
   `[project.scripts]` with it, now in the members. Add `[tool.uv.workspace] members = ["apps/*", "packages/python/*"]`
   (and any nested part). Keep the `dev` group and the tools' configuration; set ruff's `src` to
   `["tools", "tests", "apps/*/src", "packages/*/*/src"]`, and pytest's `testpaths` to
   `["tests", "apps/*/tests", "packages/*/*/tests"]` with `addopts = "--import-mode=importlib"` and
   `pythonpath = ["tests"]`. A member nested one level deeper (`apps/<app>/<part>/`) is named in all three
   ([layout.md](layout.md), *Workspace members*). List both families in all three even before the first app: a glob
   that matches nothing is accepted, and the first app then needs no edit. Then `uv sync` (it installs every member) and `uv run pytest`:
   every test is collected. The virtual root builds nothing: a test or script that ran `uv build` at the root builds a
   member, `uv build --package <member>`.
   **Extras the root manifest held go with its `[project]` table**, and nothing reports it: the tests that need
   them skip, with no finding. An extra that belongs to one package moves to that member's
   `[project.optional-dependencies]`; one the workspace's own tooling needs becomes a dependency group at the
   root, or the `dev` group names the members' extras. Search for every install line that named a root extra
   (CI, the Makefile, a launcher, another repository's pin) and change it: `--extra` at the root now reaches
   every member that has an extra of that name, so a leg that installed one library says `--package <member>`.
   Compare what each install line installs before and after (`uv pip freeze`), since a missing extra shows only
   as skipped tests ([#333](https://github.com/HogJonny-AMZN/ai-first-template/issues/333)).
5. **`[layers]`.** Name the import packages in `framework.toml`, lowest first. Run `uv run python tools/boundaries.py` and
   fix each finding: `undeclared` is a dependency to add to the importing member's manifest; `app-import` and `app-to-app`
   are code to move into a package; `unreached` is a member folder to add to the members list; `cycle` is modules that
   import each other in a ring, which the code may never have been checked for. A late import counts, one under
   `if __name__ == "__main__":` included: move what both sides need into a module of its own. From 0.14.0 an import
   under `if TYPE_CHECKING:` closes no ring, and a ring to keep for now is listed in `[[layers.accepted_rings]]` with
   its reason (*Layers* in [python.md](python.md)).
6. **The rest of the repository.** Each module's `Package:` line and `_MODULE_NAME` become its import path; a test
   file's `Package:` line becomes its path from the root without `.py` ([python.md](python.md)). A launcher in
   `launchers/` for each entry point, a `.cmd` and a `.sh` that pass on their arguments ([layout.md](layout.md),
   *Launchers*); on Windows, `git add --chmod=+x launchers/*.sh`.
   - **The documents that name the old path** (`src/`, or the package's old folder at the root). Rewrite the living ones:
     the standards, the README, the handoff, the board. Leave the records as they were (the journal, the ADRs, the
     ledgers, a built spec or plan): they describe the code as it was, and only a broken link in one is fixed. The text
     of a generated block changes in its generator, not in the document.
   - **Every script and CI step** of the repository's own that names the old path.
   - **Where else the package is imported from**, outside the uv environment: a DCC's Python, a worker profile, a CI
     image, a `PYTHONPATH`. Nothing in the gate sees them. Point each at the member's `src/`, and run one job there
     before step 7.
   - **Two files are the repository's own** and the update does not change them. The map, `Docs/README.md`, gets a row
     for [layout.md](layout.md) ("adding an app or a library, or asking where code lives"). The glossary,
     `Docs/glossary.md`, gets the five words *layout.md* uses (**Workspace member**, **App root**, **Package root**,
     **Launcher**, **Experiment**), and adds or amends its **Layer** and **Boundary test** rows to say members, not
     `src/`, as the template's seed does; the **Mock project** and **Faux library** rows (the second is defined by the
     first) only where the repository has the mock project.
   - **Install lines that name the repository.** A `pip install "<dist> @ git+<url>"` in the README or the docs now
     meets a virtual root that builds nothing: it needs `#subdirectory=packages/python/<name>` (or the app's folder).
     Nothing in the gate runs these lines: run one.
7. **Check it.** `make check` passes, with no `legacy-src` and no `legacy-root`; each launcher's `--help` prints its
   tool's usage; a job ran where step 6 found another importer. Commit it on a branch and open one pull request that names
   this section and carries *Template findings*.

## 0.8.0: the row id and member authors

0.8.0 makes a board row's file name its id, kept for life, and has every design, spec and plan name its row
([workflow.md](workflow.md), *A row's id is its file name*). It brings two findings of the docs check, `row-ref` and
`row-kept`. Both apply only to a board in directory form (row files under `Docs/plan/board/`); a repository whose
board has always been one page meets neither, and its `make check` says `row-kept: skipped: the board is one page`.
It also has `init new` ask for the owner's GitHub login and seed the owner's roster row from it (step 5), and every
app and package manifest name its authors, a new finding of the boundary check, `no-authors` (step 6), and CI
recheck every commit message on a pull request (step 7). The boundary check gains `legacy-root` (step 8), and the
update guides a findings log (step 9).

1. **Fetch the history in CI, before the update.** Your workflows are your own, so the update does not change them:
   add `with: fetch-depth: 0` to the `actions/checkout` step of **every workflow that runs the docs check** (`ci.yml`,
   and any other that runs `check_docs.py` or `make check`), in the update's pull request or before it. Without it, `row-kept` cannot read a pull request's base and stops the docs check with a message that says
   so, starting with that pull request.
2. **Take 0.8.0**, by the steps above. `make check` then names each design, spec and plan with no `**Board:**`
   header line, and each with the old plain `Board:` line (`row-ref`), and nothing else the release did not bring,
   but for a repository not yet moved: `legacy-src` or `legacy-root` until *0.7.0: the repository layout* is done (step 8).
3. **Name each one's row.** In its header, after `**Status:**`: ``**Board:** [`<row id>`](<path to the row file>)``,
   the id being the row file's name without `.md`, or `**Board:** none (reason)` for one that serves no row. Rewrite an
   old `Board:` line the same way. The new line stands on its own line, and only the header (the lines before the
   first `##`) is edited: an old link that runs on into other prose, or wraps across lines, is split off by hand, and a
   whole-file clean-up must not touch the body (it can remove blank lines a code block needs). Where rows' files
   already link the document, the `row-ref` finding names them.
4. **Your seeds.** The board README (`Docs/plan/board/README.md`) gets the paragraph *A row's id* and the UTC day in
   its first line, as the template's seed has them; the glossary gets the **Row id** row.
5. **The owner's login (optional).** `init new` now asks for the owner's GitHub login and seeds the owner's
   `[[people]]` row from it. A repository made earlier may do the same by hand: add `"login"` to `owner` in
   `project.json`, and the owner's row to `framework.toml` ([journal.md](journal.md), *The roster*). Both are optional,
   and nothing in the update needs them.
6. **Authors in every app and package manifest.** Add `[project] authors` to each member under `apps/` and
   `packages/`, each entry with a name and an email: `authors = [{ name = "Ada Example", email = "ada@example.org" }]`.
   Without it, `make check` fails on the boundary test, naming each manifest (`no-authors`). An experiment needs none.
   `python.md` also stops banning `__author__`: a repository that overrode `python.md` for that alone can drop the
   override.
7. **The `commits` job.** `.github/workflows/ci.yml` is your own, so the update does not change it: copy the
   `commits` job from the release's `payload/.github/workflows/ci.yml` into yours, after the `check` job. It runs on pull
   requests only and checks every commit's message with `tools/check_commit_msg.py --range` (the file this release
   updates). It accepts Dependabot's own sign-off only on a pull request Dependabot opened.
8. **`legacy-root`.** A repository that took 0.7.0 with its package at the root, or with a root manifest that still
   builds a project, now fails the boundary check with `legacy-root`. *0.7.0: the repository layout* (above) moves it.
9. **The findings log.** The glossary is your own, so the update does not change it: copy the **Findings log** row from
   the release's `payload/Docs/glossary.md` (that row, which links the guide, not the template's own). Keep the log
   (*Keep a findings log*, above) from this update on.
10. **Check it.** `make check` passes, or fails only with `legacy-src` or `legacy-root`, which the 0.7.0 section clears
    next. Then, on a scratch branch, rename one row file: `make check` fails with
    `row-kept` naming the old id. Undo the rename.

## 0.9.0: logging in tiers

0.9.0 replaces `python.md`'s *The three loggers* with *The tool-root pattern*: one `_LOGGER` per module is the default,
and an App takes the pattern only when it has a second audience for its logs or an embedding host, and says so in its
design. The pattern's reference is `Docs/standards/examples/tool_root_logging.py`, with its tests in
`tests/test_tool_root_logging.py` (both python-uv). `testing.md` gains *Capturing logs under a tool-root logger*. The
template's own tools log through `tools/log_setup.py` (core), so every diagnostic line on stderr carries the time, the
level and the module. The gate gains no stage. The docs check gains one finding, `control-char`, and reads two things
more loosely: an Icebox `Cost` may be `unsized: <reason>`, and `status-copy` no longer reads a per-login handoff.

1. **Take 0.9.0**, by the steps above. `make check` then brings one new finding, and only if your documents have the
   fault: `control-char`, a C0 control character (but tab and line feed) or DEL in a Markdown file, named by file, line
   and code point. Delete the character: it is invisible in an editor, and usually came through a shell heredoc that
   turned a backslash escape into the character (framework ledger 3).
2. **Your own tests of a tool's stderr.** The template's tests pass unchanged, but a test of your own that compares a
   tool's whole stderr line with a bare message now meets the time, level and module in front of it. Compare the
   message's part of the line instead.
3. **An App that followed the 2026-11-03 text** (*The three loggers*): move its handler setup into a
   `configure_logging()` called from `main()`, never at import; configure each shared library's root once per process;
   cap the vendor namespaces only in the App that owns the process. The variable names are unchanged, and the example
   is the reference: copy it and change its constants. An App that does not need the pattern drops it for one `_LOGGER`
   per module.
4. **An override of `python.md`** kept only to stay with one logger per module can be dropped: that is now the default.
5. **Your glossary.** Copy six rows from the release's `payload/Docs/glossary.md`: **Tool-root pattern**, **Logging
   self-check** and **Unsized** (new), **Tool-root logger**, **Third-party cap** and **Status copy** (changed, or new where your glossary lacks
   them: the 2026-11-03 text that introduced the first two came with no step to copy them,
   [#176](https://github.com/HogJonny-AMZN/ai-first-template/issues/176)).
6. **The ledger.** `failure-modes.md` gains entries 45, 46 and 47. A repository that keeps its own copy (an override)
   receives none of them: copy them, with their rows in the trigger index. A ledger kept in its own numbering has no
   place for an entry 45: carry each entry's rule into the files that cite it, or first split the ledger into the
   template's base and your extension (`failure-modes-project.md`), then copy them
   ([#175](https://github.com/HogJonny-AMZN/ai-first-template/issues/175)).
7. **Your board README** (`Docs/plan/board/README.md`, yours): the `Cost` rule gains two forms. A row's `Cost` is a
   number and a unit, or `unsized: <reason>`; and a `Closed` or `Dropped` Icebox row may leave it out. A README with
   the seed's example block copies the two lines from the release's seed; one in its own form says the rule in its
   own words ([#177](https://github.com/HogJonny-AMZN/ai-first-template/issues/177)). An Icebox row whose cost was a guess written as a
   number may now say `unsized: <reason>`, and a `Closed` or `Dropped` Icebox row may drop its `Cost`. Delete the line:
   a placeholder kept there (`Cost: -`) is still read, and still a finding. `workflow.md`'s *A mentioned feature is not
   a work order* names the `unsized` form too.
8. **Your `.gitignore`** (yours): add `.worktrees/`, as the seed now has it. Framework entry 47 sends work beside a
   checkout another session holds into a worktree there, which `git status` would otherwise list.
9. **`DTZ` (optional).** `pyproject.toml` is your own: add `"DTZ"` to `select` under `[tool.ruff.lint]`, as the seed
   now has it, to refuse `date.today()` and `datetime.now()` without a zone. A record date is the UTC day:
   `datetime.now(UTC).date()`. It does not see a call made through a module alias.
10. **Check it.** `make check` passes, and `uv run python tools/boundaries.py -v` writes lines to stderr that start
   with the time, the level and `tools.boundaries:`.

## 0.9.1: the other invisible characters

0.9.1 widens `control-char` ([#159](https://github.com/HogJonny-AMZN/ai-first-template/issues/159)). It changes no
contract, gains no stage and adds no finding name. A repository on 0.8.0 does *0.9.0*'s hand steps too, by *Several releases at once*.

1. **Take 0.9.1**, by the steps above. `make check` brings `control-char` findings only if your files hold one of the
   characters it now also reads: a C1 control (U+0080 to U+009F); a bidirectional embedding, override or isolate
   (U+202A to U+202E, U+2066 to U+2069), which makes a line display other than it reads; the zero-width space
   (U+200B); or a byte-order mark after the start of a file. Each is named by file, line and code point. Delete it.
   The joiners (U+200C, U+200D), the direction marks (U+200E, U+200F) and the word joiner (U+2060) still pass.
2. **Check it.** `make check` passes.

## 0.9.2: the logging example's faults, and the line separators

0.9.2 fixes the logging example a repository's update found faults in ([#172](https://github.com/HogJonny-AMZN/ai-first-template/issues/172) to
[#174](https://github.com/HogJonny-AMZN/ai-first-template/issues/174)), widens `control-char` once more, and corrects three of 0.9.0's steps
([#175](https://github.com/HogJonny-AMZN/ai-first-template/issues/175) to [#177](https://github.com/HogJonny-AMZN/ai-first-template/issues/177)). It changes no contract, gains no stage, adds no
finding name and adds no framework ledger entry. A repository on 0.9.0 does *0.9.1*'s hand steps too, by *Several releases at once*.

1. **Take 0.9.2**, by the steps above. `make check` brings `control-char` findings only if your Markdown holds a line
   separator (U+2028) or a paragraph separator (U+2029): invisible in an editor, and a line break to
   `str.splitlines()`. The usual cause is an escape written as the character, by a heredoc or an agent's file tools.
   Write the escape back, or delete the character.
2. **An App that copied `tool_root_logging.py`** (python-uv): the reference arrives fixed
   (`Docs/standards/examples/tool_root_logging.py`, `__version__` 0.1.1), but your App's copy keeps the faults. Bring
   the copy level with it: `git diff v0.9.1 v0.9.2 -- payload/Docs/standards/examples/tool_root_logging.py` in a clone
   of the template shows every changed line, and your constants stay as they are. The copy then:
   - on Linux and macOS, holds a shared lock on each file it writes, and its pruning keeps a file another instance
     holds (before, it deleted a running instance's log there); a file pruned before it was locked is opened again.
     Only an instance that takes the lock is protected: one still running an older copy, or another program with
     the file open, is not, so bring every copy of the App level
     ([#184](https://github.com/HogJonny-AMZN/ai-first-template/issues/184));
   - shows a line break in a console message as its escape, so one record is one console line (the file still gets
     the message as written);
   - inside a host, never takes the host's own level for its earlier cap.

   A test of your own that compares a multi-line message on the console now meets the escape. The reference's tests,
   `tests/test_tool_root_logging.py`, show each case.
3. **0.9.0's steps, corrected.** A repository that took 0.9.0 and skipped a step for one of these reasons reads it
   again: step 5 (a glossary row marked changed is new where yours lacks it), step 6 (a ledger in its own numbering)
   and step 7 (the board README's `Cost` rule, for a README without the seed's example block).
4. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.9.2 locked`.

## 0.9.3: the logging example's prune, and who its lock protects

0.9.3 fixes one more fault in the logging example's pruning ([#186](https://github.com/HogJonny-AMZN/ai-first-template/issues/186)) and says who its lock
protects ([#184](https://github.com/HogJonny-AMZN/ai-first-template/issues/184)). It changes no contract, gains no stage, adds no finding name and adds no
framework ledger entry. A repository on 0.9.1 does *0.9.2*'s hand steps too, by *Several releases at once*.

1. **Take 0.9.3**, by the steps above. `make check` brings no new finding.
2. **An App that copied `tool_root_logging.py`** (python-uv): the reference arrives fixed (`__version__` 0.1.2), and
   your App's copy is brought level as in *0.9.2*, with
   `git diff v0.9.2 v0.9.3 -- payload/Docs/standards/examples/tool_root_logging.py` (from `v0.9.1` for a copy that
   skipped 0.9.2). The copy then:
   - on Linux and macOS, deletes a file while pruning only while its name still leads to the file it locked. Before,
     two prunes overlapping a launch that re-opened its file could delete the launch's new log;
   - says in `_prune`'s docstring that only a holder that took the lock is protected: an instance still running an
     older copy, or another program with the file open, is not. Bring every copy of the App level before relying on
     it (*0.9.2*'s step 2 now says so too).

   The reference's tests, `tests/test_tool_root_logging.py`, show the case.
3. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.9.3 locked`.

## 0.9.4: a prune whose file was gone when it looked

0.9.4 fixes one more fault in the logging example's pruning ([#190](https://github.com/HogJonny-AMZN/ai-first-template/issues/190)). It changes no contract,
gains no stage, adds no finding name and adds no framework ledger entry. A repository on 0.9.2 does *0.9.3*'s hand steps too,
by *Several releases at once*.

1. **Take 0.9.4**, by the steps above. `make check` brings no new finding.
2. **An App that copied `tool_root_logging.py`** (python-uv): the reference arrives fixed (`__version__` 0.1.3), and
   your App's copy is brought level as in *0.9.2*, with
   `git diff v0.9.3 v0.9.4 -- payload/Docs/standards/examples/tool_root_logging.py` (from the tag your copy came
   from, if older). The copy then, on Linux and macOS, looks at a file it prunes once, with `os.lstat`: a file another
   prune already deleted is kept and reported, never deleted without the lock. Before, it counted as "not a file", and
   a launch that re-opened its file at that name in between lost it.

   The reference's tests, `tests/test_tool_root_logging.py`, show the case.
3. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.9.4 locked`.

## 0.10.0: a `##` in a session file, and the journal's story

0.10.0 adds a `journal-author` finding, gives the template's own gate a stage, and fixes a test that needed the GitHub
CLI ([#200](https://github.com/HogJonny-AMZN/ai-first-template/issues/200)). It changes no contract a repository acts on
and adds no framework ledger entry. A repository on 0.9.3 does *0.9.4*'s hand steps too, by *Several releases at once*.

1. **Take 0.10.0**, by the steps above.
2. **A `##` heading in a session file** (with a `[[people]]` roster): `make check` reports it as `journal-author`,
   "'## Title' is not an entry heading: an entry is a ### heading". The checks read `###` entries only, so what followed
   a `##` was checked by nothing. Make it a `###` entry with its `**By:**` line, or plain text if it was never an entry.
   The words stay as they were written; only the heading changes.
3. **The new stage, `payload`**, belongs to the `payload-suite` module, the template's own. Your `framework.toml` does
   not name it, and an absent module reads as off: there is nothing to add.
4. **`journal.md`** arrives with two rules: an entry tells the session's story for a person (what the developer is
   doing, the outcome they drive towards and why), and two pull requests open at once from one session stack the second
   on the first, since both append to its file.
5. **A repository that patched `framework_sync.main`** to take `which` (a CI runner without the GitHub CLI fails
   `test_the_command_line_runs_upstream_and_returns_its_code` otherwise): the release has the fix
   (`framework_sync.py` `__version__` 0.1.1). Drop your edit and its override.
6. **The seeded glossary** gains *Payload suite*: copy the row from the release's `payload/Docs/glossary.md` if you
   want it, or leave it, since your repository has no such module.
7. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.10.0 locked`.

## 0.10.1: two error paths, and the guide's gaps

0.10.1 answers what two repositories' updates found
([#207](https://github.com/HogJonny-AMZN/ai-first-template/issues/207) to
[#209](https://github.com/HogJonny-AMZN/ai-first-template/issues/209),
[#213](https://github.com/HogJonny-AMZN/ai-first-template/issues/213)). It changes no contract, gains no stage, adds no
finding name and adds no framework ledger entry. A repository on 0.9.4 does *0.10.0*'s hand steps too, by *Several releases at once*.

1. **Take 0.10.1**, by the steps above. `make check` brings no new finding.
2. **Two tools behave better where a folder cannot be read.** `check_hygiene.py` (`__version__` 0.3.2), run without
   git, no longer reports a folder the allowlist covers, nor calls its entry, or one beneath it, stale. `init_adopt.py`
   (`__version__` 0.2.1) refuses, naming the folder, where `src/` or a package under it cannot be listed, instead of
   failing with a traceback or leaving the package out.
3. **The guide and the standards say more.** Nothing to do unless one of these is a decision your repository met:
   - this guide has a *0.6.0* section, and its *0.7.0* covers install lines, a project's own tools, licence files,
     authors, the members lists and a test file's `Package:` line; step 4 covers a kept override that never had the
     changed text;
   - `journal.md`: work that must merge before a long-running branch goes off the default branch;
   - `python.md`: a test file's `Package:` line is its path from the root without `.py`;
   - the `review-and-pr` skill: a pull request that lands a board row opens first, as a draft (its steps are renumbered
     from 3).
4. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.10.1 locked`.

## 0.10.2: several releases in one render, and the guide's gaps

0.10.2 answers what two repositories' 0.10.1 updates found
([#218](https://github.com/HogJonny-AMZN/ai-first-template/issues/218),
[#220](https://github.com/HogJonny-AMZN/ai-first-template/issues/220)). It changes the guide and the journal standard
only: no tool, no contract, no stage, no finding name and no framework ledger entry. A repository on 0.10.0 does
*0.10.1*'s hand steps too, by *Several releases at once*.

1. **Take 0.10.2**, by the steps above. `make check` brings no new finding.
2. **The guide and the journal standard say more.** Nothing to do unless one of these is a decision your repository met:
   - this guide: *Several releases at once* says how a repository more than one release behind takes the latest in one
     render and then each skipped release's hand steps; step 2 says the clone's `is not a commit!` warning is expected;
     step 4's kept-override clause asks whether a check that runs here enforces the new text, however it arrived;
   - `journal.md`: a session continued past midnight names its next-day file for the time it opens, in UTC.
3. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.10.2 locked`.

## 0.11.0: `--update`, and `--upstream` on git

0.11.0 adds `framework_sync.py --update` (*With `--update`*, above) and moves `--upstream` from `gh` to git,
ships a harness hook for ledger entry 48, and brings parallel suites and a uv floor. It gains no stage and adds no finding name. A repository on 0.10.1 or earlier
does the hand steps of each release it skipped too, by *Several releases at once*. Before taking it, an `upstream` in
`framework.toml` that ends in `.git` loses the suffix: 0.11.0 refuses it, since the URL git is given adds its own
`.git` ([#238](https://github.com/HogJonny-AMZN/ai-first-template/issues/238)).

**The order, for a template on another GitHub host:** take 0.11.0 with the bare `owner/name` still in `upstream`,
and only then change it to `host/owner/name`. The tools a repository runs before the update refuse the host form;
until then git reaches a template on another host with a global `url.<base>.insteadOf`, as *Credentials* says.
Step 1 runs the repository's own `--upstream`, which before 0.11.0 reads with `gh`, and `gh` ignores git's
`insteadOf`: set `GH_HOST=<host>` for that run and log `gh` in to the host (`gh auth login --hostname <host>`),
or skip step 1 and read the release's version from its notes.

1. **Take 0.11.0 by hand**, by the steps above. The repository's own `framework_sync.py` is the one that runs, and
   before this release it has no `--update`; every later release can be taken with it. `make check` brings no new
   finding.
2. **`--upstream` reads the upstream with git, not `gh`.** A private upstream now needs git's credentials for
   `https://<upstream>.git` (with `github.com/` before a bare `owner/name`): run `git ls-remote https://<upstream>.git`
   from the repository to see that git can read it. The report's first line says `newest release vB`, with the tag's day when the lock is behind,
   and the window counts from the tag's day, not from a published GitHub Release's.
   **`upstream` can name its host:** `host/owner/name` is accepted, and the report names the host. A repository does
   nothing unless its template lives on another GitHub host; then it sets `upstream = "host/owner/name"` and gives
   git a credential for that host. Only a release that carries this change reads a host-qualified value, since
   `--upstream` and `--update` plan with the release's own `init`, which reads `framework.toml` with the release's
   own validator.
3. **The guide says more.** *With `--update`*; step 2 clones with git; step 3 sets the version in the lock's copy only,
   and a lock left at the old version is refused with its cause named; *When it goes wrong* names the refusals `init`
   makes ([#224](https://github.com/HogJonny-AMZN/ai-first-template/issues/224)).
4. **Wire the inline-script hook** (ledger entry 48), when `harness-adapters` is on. The managed list brings the hook
   and its test; the settings file that runs it is project-owned, so no list brings it. The
   [compatibility matrix](compatibility-matrix.md) names that file:
   - **The repository has none:** copy the one the render seeded, from `<scratch>/rendered/`.
   - **It has its own:** add the entry the matrix's *What follows from the matrix* shows, beside what is already
     there.

   The entry skips uv's configuration (`--no-config`), so a uv below the floor of step 5 cannot refuse it, and
   every shell call with it (with a floor, the hook's test fails a command without it). The hook's test fails until one of the two is done. Prove it once more by hand, from the repository's root:
   `printf '%s' '{"tool_name":"Bash","tool_input":{"command":"python -c 1"}}' | <the entry's command>`, with
   the project folder variable in it replaced by `.`, exits 2 with the entry's advice, and the same with `git status` exits 0. Asking the agent to run an inline
   script proves it too, but only in a session whose project folder is this repository (a downstream test of the
   0.11.0 candidate). A repository that already carries its own copy of the hook
   replaces it with this one, and adds a `**Promoted:**` line to its project entry; with `--update`, it commits the
   removal of its own copy and of the copy's test first, or `--update` refuses to plan (*With `--update`*).
5. **Parallel suites and a uv floor**, in this order:
   - **Update uv first** to 0.12.22 or later (`uv self update`), the first uv that writes `uv.lock`'s revision 5;
     an older one rewrites the lock as revision 3 and no check sees it. Once the floor is in `pyproject.toml`, an
     older uv refuses every `uv run` in the repository, and the hook too if its command lacks `--no-config`.
   - **The hook's command** is the one with `--no-config` (step 4). That also skips a user's or a system `uv.toml`
     (a Python install mirror, `native-tls`): a machine that needs one for the hook's Python sets the matching
     `UV_*` environment variable instead.
   - **The repository's own `pyproject.toml`** (project-owned, so no list brings it): `"pytest-xdist>=3.8"` in the
     `dev` group, `-n auto` at the end of `[tool.pytest.ini_options]` `addopts`, and
     `[tool.uv]` `required-version = ">=0.12.22"`. Then `uv lock`: the lock's first lines read `revision = 5`,
     whatever an older uv had written. `uv run` installs pytest-xdist with its next sync; where it cannot sync
     (`UV_NO_SYNC` set, or a sync that failed), run `uv sync` first, or pytest stops with `unrecognized
     arguments: -n`.
   - **Everything else that runs pytest gets pytest-xdist too:** a workflow, script, tox or nox session that
     installs a member's extras with pip, not the root's `dev` group, still reads `-n auto` from the root's
     `addopts` and stops with `unrecognized arguments: -n`. `make check` cannot see it, since it syncs the `dev`
     group; add `pytest-xdist>=3.8` to the extra those runs install, and relock (a downstream test of 0.11.0).
   - **A conftest hook that reports what tests set** (a terminal summary, a session-finish writer) prints nothing
     in parallel, with no failure: the tests run in workers and the hook in the controller. Look for one with
     `git grep -n 'pytest_' -- '*conftest.py'`, which reads paths with spaces and finds a hook defined, imported
     or loaded by `pytest_plugins` (exit 1 and nothing printed: none; any other exit is an error), and
     have the workers hand the state over or write it where the controller reads it (a downstream test of 0.11.0).
     The controller loads only the conftest at a test root, so the hook that reports goes there, not in a deeper
     folder's conftest; and a run started above a test root (`pytest packages`) loads none of them, so run the
     configured test paths.
   - **A test of the project's own that fails only in parallel shares state, or has a time bound** set on an idle
     machine, which a run with every core busy exceeds, or counts a logger's handlers and so counts pytest's
     own ([testing.md](testing.md); [#341](https://github.com/HogJonny-AMZN/ai-first-template/issues/341)): fix it,
     or leave `-n auto` out until it is fixed. The managed files work without it, but not quickly: 0.11.0's
     `--update` and upstream tests run git many times, and on Windows they took one repository's serial suite from about
     2 minutes to about 10 (in parallel, under 3).
6. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.11.0 locked`.

## 0.11.1: the hook's wrappers and heredocs, and what 0.11.0's downstream updates found

0.11.1 is a patch: it fixes managed files and asks nothing new of a repository. The inline-script hook reads `xargs`,
`sudo` and `cmd /c` ([#241](https://github.com/HogJonny-AMZN/ai-first-template/issues/241)), reads a heredoc's body
whole, and no longer refuses a delimiter that holds `$(...)` or an escaped `<<\EOF`; `init` keeps the executable bit
when a release asks for it on a file that exists (from the update after this one: `--update` writes with the
repository's own `init`); and, from the update after this one too, since the report is the repository's own
`--update`'s, it names the seeds it wrote and says its commit ran no hooks. It gains no stage and adds no finding name or framework ledger entry. A repository on 0.10.x takes 0.11.0's
hand steps too, by *Several releases at once*.

1. **Take 0.11.1.** A repository on 0.11.0 runs its own `uv run python tools/framework_sync.py --update`, the first
   release it can take that way (*With `--update`*); one that keeps its own copy of the hook commits the removal of the
   copy first, or `--update` refuses to plan. `make check` brings no new finding.
2. **The guide says more about 0.11.0's step 5.** A repository that took 0.11.0 reads its new bullets: everything else
   that runs pytest (a pip extra, tox, nox) needs pytest-xdist too; a time bound set on an idle machine fails in
   parallel; a reporting conftest hook lives at a test root, and a run started above one loads none. `testing.md` says
   a filtered run (`-k`) can be slower in parallel.
3. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.11.1 locked`.

## 0.11.2: Python 3.14 refuses a path as 3.13 did, and the guide's last 0.11.1 findings

0.11.2 is a patch: it fixes managed files and asks nothing new of a repository. `framework_config` reads a path it
cannot open as an error naming the path on Python 3.14 too, where `is_dir()` and `is_file()` answer False instead of
raising ([PR #257](https://github.com/HogJonny-AMZN/ai-first-template/pull/257)); from the update after this one,
`--update`'s report says to sync as the repository's CI syncs, extras included, before `make check` (the run that
takes 0.11.2 is the repository's own 0.11.1 `--update`, so its `next:` line still says `make sync`: sync as step 1
says), and the guide says which branch `--update` starts from and how to find a reporting conftest hook
([PR #253](https://github.com/HogJonny-AMZN/ai-first-template/pull/253)); `python.md` says adding a package needs no
dev-group entry and no root `[tool.uv.sources]` entry, since a virtual root syncs every member
([PR #260](https://github.com/HogJonny-AMZN/ai-first-template/pull/260)); and the framework ledger gains entry 49, a
convention probe that measured one output of a setting. It gains no stage and adds no finding name. A repository
that keeps its own `failure-modes.md` receives no entry: read entry 49 and add it if it applies. A repository on
0.11.0 or older takes the earlier releases' hand steps too, by *Several releases at once*.

1. **Take 0.11.2.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start from
   (*Before you start*). Then sync as your CI syncs, extras included, before `make check`: `make sync` alone removes
   the extras, and `make check` then skips their tests without a finding.
2. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.11.2 locked`.

## 0.11.3: a newcomer joins the roster in one step, and the last downstream findings

0.11.3 is a patch: it changes managed files and asks nothing new of a repository. `tools/roster_join.py`, a new managed
tool, writes a newcomer's `[[people]]` row; the `commit-msg` hook's rejection of an identity not on the roster, and
`journal-author`'s finding for one, name it, and `AGENTS.md`'s *Read first* step 1 says when to run it
([PR #272](https://github.com/HogJonny-AMZN/ai-first-template/pull/272)). `src_packages` turns a folder it cannot list into an error naming the folder, where 0.11.2 gave a
traceback on Python 3.11 and passed over the folder on 3.12 and later ([PR #269](https://github.com/HogJonny-AMZN/ai-first-template/pull/269),
[#268](https://github.com/HogJonny-AMZN/ai-first-template/issues/268)). `init adopt` blocks a folder that differs only in capitalisation on macOS too, and refuses a folder
it cannot list ([PR #273](https://github.com/HogJonny-AMZN/ai-first-template/pull/273), [#265](https://github.com/HogJonny-AMZN/ai-first-template/issues/265)); `--update` plans with the release's own `init`, so the update
that takes 0.11.3 already checks this, and such a folder blocks it, named in its report. The seeds' `Package:` lines spell the import path, as `python.md`
says, and `python.md`'s header template does too ([PR #266](https://github.com/HogJonny-AMZN/ai-first-template/pull/266)); the seeds are project-owned, so a repository's
own modules keep their lines. A `.flake8` seed sets flake8's line length to ruff's, for editors
([PR #270](https://github.com/HogJonny-AMZN/ai-first-template/pull/270)); `--update` writes it only where a repository has none. It gains no stage, and adds no finding
name or framework ledger entry. A repository on 0.11.1 or older takes the earlier releases' hand steps too, by
*Several releases at once*.

1. **Take 0.11.3.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start from
   (*Before you start*), then sync as your CI syncs, extras included, before `make check`. A repository with its own
   `tools/roster_join.py` renames it first: the template's is managed, and `--update` refuses a managed path that
   exists with other content and is not in the lock. `roster_join` is now a framework module name, which a
   project's import name may not be: a project whose slug is `roster-join` cannot take 0.11.3 without a new slug,
   as with every tool a release adds, and renaming a file does not help. None of the repositories the template
   knows uses it.
2. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.11.3 locked`.

## 0.11.4: the log-format check reports a folder it cannot read, and the roster join states its limit

0.11.4 is a patch: it changes managed files and asks nothing new of a repository. `tools/check_log_format.py` walks
the tree on `os.scandir`, so a folder whose kind cannot be read is a finding, *cannot be read, so its log calls are
unchecked*. 0.11.3 walked with `os.walk`, which files such an entry as a file without a word, so the folder's Python
went unchecked and the check stayed clean. A folder the walk skips is still skipped, before its kind is read
([PR #278](https://github.com/HogJonny-AMZN/ai-first-template/pull/278), [#277](https://github.com/HogJonny-AMZN/ai-first-template/issues/277)). `tools/roster_join.py` now says what its last comparison catches: an edit made
before it, not a second join that replaces `framework.toml` between the comparison and the write. Two joins
interleaved there both exit 0 and one row is lost, so run one join at a time in a checkout; a test pins the limit
([PR #280](https://github.com/HogJonny-AMZN/ai-first-template/pull/280), [#279](https://github.com/HogJonny-AMZN/ai-first-template/issues/279)). It gains no stage, and adds no finding name or framework ledger entry. A
repository on 0.11.2 or older takes the earlier releases' hand steps too, by *Several releases at once*.

1. **Take 0.11.4.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start from
   (*Before you start*), then sync as your CI syncs, extras included, before `make check`.
2. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.11.4 locked`. A new `log-format`
   finding that names a folder is one the check could not read before and passed over: make it readable. Leaving it
   out with `exclude_parts` in the `[docs]` table is the last resort. A value there is a folder name, not a path,
   and matches at every depth, in the Markdown checks as well as this one: `cache` skips `src/cache` and
   `Docs/cache` too, so every folder of that name must be safe to skip. A list you write replaces the default one,
   so keep the defaults (`DocsConfig.exclude_parts` in `tools/framework_config.py`) in it, with any exclusions you
   already have.

## 0.11.5: the mock project's faults, each shell's backslashes, and ledger entries 50 to 56

0.11.5 is a patch: it changes managed files and fixes seeds, and asks nothing new of a repository. The inline-Python
hook reads a command as each shell does: a PowerShell backslash is text, a Bash backslash before a quote, a separator, a
space or a dash makes it text, a shell's options are read before its script, and `env -S` carries a command, which is
judged ([PR #318](https://github.com/HogJonny-AMZN/ai-first-template/pull/318),
[#316](https://github.com/HogJonny-AMZN/ai-first-template/issues/316)). `waits-on` reads a `Waits on` line written below
a row's body, which it passed over before ([PR #313](https://github.com/HogJonny-AMZN/ai-first-template/pull/313),
[#294](https://github.com/HogJonny-AMZN/ai-first-template/issues/294)). This file gains *Patch, minor or major*, the
table this section's verdict comes from ([PR #309](https://github.com/HogJonny-AMZN/ai-first-template/pull/309)).
`workflow.md` asks for an ADR for each one-way door a locked design decides, and for a plan's code to be trial-run
before the plan is proposed; the review rubric's *Error handling* row asks for the line and the test behind every
declared limit ([PR #314](https://github.com/HogJonny-AMZN/ai-first-template/pull/314),
[#304](https://github.com/HogJonny-AMZN/ai-first-template/issues/304),
[#311](https://github.com/HogJonny-AMZN/ai-first-template/issues/311)). Framework ledger entries 50 to 56 are new
([PR #314](https://github.com/HogJonny-AMZN/ai-first-template/pull/314),
[#298](https://github.com/HogJonny-AMZN/ai-first-template/issues/298),
[#311](https://github.com/HogJonny-AMZN/ai-first-template/issues/311);
[PR #318](https://github.com/HogJonny-AMZN/ai-first-template/pull/318),
[#310](https://github.com/HogJonny-AMZN/ai-first-template/issues/310)). It gains no stage, and adds no finding name. A
repository on 0.11.3 or older takes the earlier releases' hand steps too, by *Several releases at once*.

**Seeds it fixed.** Each is project-owned, so the update leaves it alone: port it by hand as *Seeds it fixed* above
says, or pass over it where the repository removed or rewrote the file.

- The mock project's ids, `done` and writers ([PR #293](https://github.com/HogJonny-AMZN/ai-first-template/pull/293),
  [#288](https://github.com/HogJonny-AMZN/ai-first-template/issues/288),
  [#289](https://github.com/HogJonny-AMZN/ai-first-template/issues/289),
  [#287](https://github.com/HogJonny-AMZN/ai-first-template/issues/287)). A removed highest id is no longer reused after
  a save and reload: `TaskList` keeps `next_id`, and the store writes a `next` line only when it is not one past the
  highest id. `Task` refuses a `done` that is not a `bool`. `cli.py` and `store.py` say one writer at a time, and a test
  pins what two writers lose. Paths: `task.py` and `task_list.py` in
  `packages/python/your-project-name-core/src/your_project_name_core/`, `store.py` and `cli.py` in
  `apps/your-project-name/src/your_project_name/`, and their tests.
- `store.load` on a file that exists and cannot be read
  ([PR #312](https://github.com/HogJonny-AMZN/ai-first-template/pull/312),
  [#292](https://github.com/HogJonny-AMZN/ai-first-template/issues/292)): four tests, in
  `apps/your-project-name/tests/test_store.py` and `test_cli.py`.
- The example Icebox row ([PR #312](https://github.com/HogJonny-AMZN/ai-first-template/pull/312),
  [#305](https://github.com/HogJonny-AMZN/ai-first-template/issues/305)): `Docs/plan/board/<day>-first-idea.md` says to
  mark it Dropped once the board has a real row, since `row-kept` refuses deleting it.
- The handoff's day-0 checklist ([PR #312](https://github.com/HogJonny-AMZN/ai-first-template/pull/312),
  [#306](https://github.com/HogJonny-AMZN/ai-first-template/issues/306)): `Docs/handoffs/CURRENT.md` gives the first
  commit, and says what `init new` already ran.
- The harness's attribution line ([PR #314](https://github.com/HogJonny-AMZN/ai-first-template/pull/314),
  [#301](https://github.com/HogJonny-AMZN/ai-first-template/issues/301)): the settings file the [compatibility
  matrix](compatibility-matrix.md) names for the inline-script hook sets `attribution` to `{"commit": "", "pr": "",
  "sessionUrl": false}` and `includeCoAuthoredBy` to `false`, so an agent adds no attribution line to a commit or a pull
  request. Merge the two keys into the repository's own file, from the release's copy under `payload/` at its tag
  (`--update` leaves no render to read when the repository already has the file). The shorter
  `"attribution": false` needs a newer harness, and an older one skips the whole file that holds it.

1. **Take 0.11.5.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start from
   (*Before you start*), then sync as your CI syncs, extras included, before `make check`.
2. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.11.5 locked`. A new `waits-on` finding
   names a row whose `Waits on` line sits below its body and links a row that is done, or one the board does not have:
   the line was never checked before. Correct the link, or remove the line. A command the inline-Python hook now refuses
   ran Python inline all along: write the Python to a file, as framework ledger entry 48 says.

## 0.12.0: four checks on what the records say

0.12.0 is a minor: a repository's gate can turn red on the day it takes it, in three ways, and one step is done by
hand. `board` refuses a header line written below a row's body, where nothing reads it
([PR #321](https://github.com/HogJonny-AMZN/ai-first-template/pull/321), [#308](https://github.com/HogJonny-AMZN/ai-first-template/issues/308)). `journal-branch` is a new finding: a branch whose commits change
anything brings a session file in those commits ([PR #326](https://github.com/HogJonny-AMZN/ai-first-template/pull/326), [#303](https://github.com/HogJonny-AMZN/ai-first-template/issues/303)). `landed-docs` is a
new finding: a design, spec or plan stops saying its work is open once its board row has landed
([PR #327](https://github.com/HogJonny-AMZN/ai-first-template/pull/327), [#297](https://github.com/HogJonny-AMZN/ai-first-template/issues/297)). The `commits` job holds a pull request's description to the
attribution rule, with `tools/check_commit_msg.py --pr-body`
([PR #322](https://github.com/HogJonny-AMZN/ai-first-template/pull/322), [#302](https://github.com/HogJonny-AMZN/ai-first-template/issues/302)); the job is in your own `ci.yml`, so that one is the hand step.
`--update`'s report says to commit a journal entry on the branch it made, and a staged session file answers
`journal-branch`, so that commit passes the hook ([PR #329](https://github.com/HogJonny-AMZN/ai-first-template/pull/329)). Framework ledger entries 18 and 32 name the
two new findings; no entry is new. It gains no stage. A repository on 0.11.4 or older takes the earlier releases' hand
steps too, by *Several releases at once*.

**Seeds it fixed.** Each is project-owned, so the update leaves it alone: port it by hand as *Seeds it fixed* above
says, from the release's copy under `payload/` at the tag `v0.12.0`, or pass over it where the repository removed or
rewrote the file.

- The board's README ([PR #321](https://github.com/HogJonny-AMZN/ai-first-template/pull/321), [#308](https://github.com/HogJonny-AMZN/ai-first-template/issues/308)): `Docs/plan/board/README.md` says where a
  row's header ends. After "`Waits on` is refused on `now` and on a gate." it gains: "The header ends at the first
  blank line after it, and a header line written below that, in the prose, is refused too: nothing reads it there. One
  in fenced or indented code is an example, and is not read."
- The mock project's build backend ([PR #324](https://github.com/HogJonny-AMZN/ai-first-template/pull/324)): `apps/your-project-name/pyproject.toml` and
  `packages/python/your-project-name-core/pyproject.toml` require `uv_build>=0.13.10,<0.14`.

1. **Take 0.12.0.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start from
   (*Before you start*), then sync as your CI syncs, extras included, before `make check`.
2. **Write your journal entry on the update's branch, and stage it.** The branch has one commit and no session
   file, so `make check` reports `journal-branch` until the branch brings an entry. Write the entry for the update
   and `git add` it: a staged session file counts
   ([PR #329](https://github.com/HogJonny-AMZN/ai-first-template/pull/329)). Do not commit it alone. The hook runs
   the whole docs check, so while steps 4 and 5 have findings it refuses any commit; do those steps, run
   `make check`, and commit the entry with the repairs. The copy of `--update` you run for this release does not
   say so yet; from 0.12.0 on its report does. The same finding on any other branch has the same answer: append an
   entry to your session file, stage it and commit it. A branch every commit of which Dependabot wrote is exempt.
3. **The `commits` job reads the description.** `.github/workflows/ci.yml` is your own, so the update does not change
   it. In its `commits` job, replace the last step, *Commit messages*, with the one in the release's
   `payload/.github/workflows/ci.yml`: it adds `PR_BODY` to the step's `env`, writes it to a file under `RUNNER_TEMP`,
   and passes that file as `--pr-body`. A repository with no `commits` job copies the whole job, as 0.8.0's section
   says. Until the step is copied nothing checks a description. After it, a pull request whose description carries an
   AI attribution outside fenced code is refused: edit the description, then push again, since the job runs on a push
   and not on an edit. A tool that adds the line when it opens a pull request is turned off in its own settings
   (0.11.5's *Seeds it fixed* names the keys for one).
4. **A `board` finding for a header line below a row's body.** "`Cost` is below the body, where nothing reads it" names
   a header line (`Section`, `Owner`, `State`, `Cost`, `Verdict`, `Raised`, `Waits on` and the rest) written after the
   header ended, at its first blank line or at a line that is not a header line. Move the line up into the header. A
   header line wrapped onto two lines ends the header at its second: join it into one line. "`Cost` is given again
   below the body" names a second copy: remove the one in the body. A line in fenced or indented code is an example and
   is not read.
5. **`landed-docs` findings.** Each names a design, spec or plan whose `**Board:**` rows have all landed. A status that
   is still `Proposed`: the merge accepted it, so say `Accepted` and how the work landed. A status paragraph that says
   `in review`, `in progress` or `being built`, or names a branch in backticks after "on": say how the work landed, with
   its pull request. An unticked `- [ ]` item: tick it if it was done, or say in the item why it was not, as
   `*(not done: reason)*`, on one line. A document that was replaced or dropped says `Superseded` or `Abandoned`, and is
   then not read. A repository whose board is one page has no row ids, and sees none of these.
6. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.12.0 locked`.

## 0.12.1: what 0.12.0's updates found, launchers that run from any folder, and the gist rule

0.12.1 is a patch: it changes managed files and fixes seeds, and asks nothing new of a repository. `--update` no
longer refuses to start over an untracked file it never touches: an untracked or ignored path is refused only when it
is in the update's way, and the rest are named in the report ([PR #354](https://github.com/HogJonny-AMZN/ai-first-template/pull/354), [#328](https://github.com/HogJonny-AMZN/ai-first-template/issues/328)). The description check reads a
line as its text and decides what is fenced code as CommonMark does, so an attribution line in emphasis, wrapped onto
two lines, behind a quote or list marker, or after a fence that a reader sees closed is found; four slow patterns are
fixed ([PR #350](https://github.com/HogJonny-AMZN/ai-first-template/pull/350), [#343](https://github.com/HogJonny-AMZN/ai-first-template/issues/343), [#347](https://github.com/HogJonny-AMZN/ai-first-template/issues/347); [PR #355](https://github.com/HogJonny-AMZN/ai-first-template/pull/355), [#351](https://github.com/HogJonny-AMZN/ai-first-template/issues/351)). `check_commit_msg.py --range` lets a bot's
commit keep the bot's own sign-off when a `vX.Y.Z` tag in the checkout holds it, so a fork that takes a release passes
over the template's own Dependabot commits; it prints each one, and whoever can push a tag is trusted
([PR #356](https://github.com/HogJonny-AMZN/ai-first-template/pull/356), [#340](https://github.com/HogJonny-AMZN/ai-first-template/issues/340)). The hooks test allows the four hooks git-lfs writes, where a `.gitattributes` routes a
path through `filter=lfs` ([PR #352](https://github.com/HogJonny-AMZN/ai-first-template/pull/352), [#339](https://github.com/HogJonny-AMZN/ai-first-template/issues/339)). `landed-docs` passes a branch named before its own sentence says
it landed as a pull request ([#346](https://github.com/HogJonny-AMZN/ai-first-template/issues/346)), `undeclared` counts a member named in an extra as declared
([#349](https://github.com/HogJonny-AMZN/ai-first-template/issues/349)), and three time bounds a loaded machine failed are wider ([#344](https://github.com/HogJonny-AMZN/ai-first-template/issues/344); all [PR #352](https://github.com/HogJonny-AMZN/ai-first-template/pull/352)). A citation of
a framework ledger entry gives the entry's title beside its number ([PR #353](https://github.com/HogJonny-AMZN/ai-first-template/pull/353), [#345](https://github.com/HogJonny-AMZN/ai-first-template/issues/345)), and this file and
`testing.md` gain what four downstream updates asked for ([#333](https://github.com/HogJonny-AMZN/ai-first-template/issues/333), [#335](https://github.com/HogJonny-AMZN/ai-first-template/issues/335), [#341](https://github.com/HogJonny-AMZN/ai-first-template/issues/341), [#348](https://github.com/HogJonny-AMZN/ai-first-template/issues/348)).
`workflow.md` and `AGENTS.md` gain the gist rule: a request that is just the gist is analysed first (the request
restated, the options and an alternative, their pros and cons, the open questions, a recommendation), and the person
picks before anything is designed or built ([PR #361](https://github.com/HogJonny-AMZN/ai-first-template/pull/361), [#357](https://github.com/HogJonny-AMZN/ai-first-template/issues/357)). `layout.md` says a launcher names its project,
and how a desktop app is launched with no console; the logging example,
`Docs/standards/examples/tool_root_logging.py`, is 0.1.4 and gives a console handler only where there is a console
([PR #360](https://github.com/HogJonny-AMZN/ai-first-template/pull/360), [#359](https://github.com/HogJonny-AMZN/ai-first-template/issues/359)). It gains no stage, and adds no finding name or framework ledger entry. A repository on
0.11.5 or older takes the earlier releases' hand steps too, by *Several releases at once*.

**Seeds it fixed.** Each is project-owned, so the update leaves it alone: port it by hand as *Seeds it fixed* above
says, from the release's copy under `payload/` at the tag `v0.12.1`, or pass over it where the repository removed or
rewrote the file.

- The launchers ([PR #360](https://github.com/HogJonny-AMZN/ai-first-template/pull/360), [#359](https://github.com/HogJonny-AMZN/ai-first-template/issues/359)): `launchers/your-project-name.cmd` runs
  `uv run --project "%~dp0.." your-project-name %*`, and `launchers/your-project-name.sh` runs
  `exec uv run --project "$(dirname "$0")/.." your-project-name "$@"`. Without `--project` a launcher started from
  another folder finds no project, unless that shell already has the repository's environment on its path. Give each
  launcher of your own the same form; `layout.md`, *Launchers*, has the pair for a desktop app.
- The glossary ([PR #361](https://github.com/HogJonny-AMZN/ai-first-template/pull/361), [#357](https://github.com/HogJonny-AMZN/ai-first-template/issues/357)): `Docs/glossary.md` gains the row **Gist**. Copy it from the release's
  `payload/Docs/glossary.md`. The release also reworded the row **Status copy** (its citation of the framework
  ledger's entry 32 gained the entry's title), and this list left that out until 0.14.1: copy that row too, or a
  later release's change to it does not match yours line for line.
- The docs map ([PR #361](https://github.com/HogJonny-AMZN/ai-first-template/pull/361), [#357](https://github.com/HogJonny-AMZN/ai-first-template/issues/357)): `Docs/README.md` gains the row "Asking for something you have not thought
  through yet", which points at `workflow.md`, *How to ask*. Copy it from the release's `payload/Docs/README.md`.

1. **Take 0.12.1.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start from
   (*Before you start*), then sync when the update changed a manifest or `uv.lock` (*With `--update`*), before
   `make check`. The copy of `--update` you run for this release is the old one, so it still refuses an untracked
   file; from 0.12.1 on it does not.
2. **An App that copied the logging example brings its copy level.** `tool_root_logging.py` is copied into an App,
   not imported, so the update changes the example and not the copy. A copy whose `__version__` is below `0.1.4`
   attaches a console handler where there is no console: take the example's `on_console` and its use. A repository
   that never copied it has nothing to do.
3. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.12.1 locked`. A pull request whose
   description is now refused had an attribution line outside code on the rendered page: edit the description, then
   push again. A pull request that takes a release into a fork needs that release's tag in the checkout, which
   `fetch-depth: 0` in the `commits` job brings where the fork has the tag: push the release's tags to the fork
   first.

## 0.13.0: the board's unit is a ticket, a gate that stops early, and tests the release proved

0.13.0 is a minor: a repository's gate can turn red on the day it takes it, and the repairs are done by hand. The
board's unit was called a row (a row id, a row file, a landed row, a board row), and the same word means a table row,
so a reader could not tell which a sentence meant; the unit is now a **ticket**
([#401](https://github.com/HogJonny-AMZN/ai-first-template/issues/401)). The glossary's board terms are *Ticket*,
*Ticket id*, *Ticket file* and *Landed ticket*; *Board page* and *Waits on* are reworded; and a new term, *Jira issue*,
says an item in Jira is a Jira issue and never a ticket. *Retired terms* gains `row id` (use ticket id), `row file`
(use ticket file), `landed row` (use landed ticket) and `board row` (use ticket), and each plural on a row of its own
(`row ids`, `row files`, `landed rows`, `board rows`), since the check matches a whole word and a plural is another
word. The `vocabulary` check then names each line of a repository's own documents that uses one of those eight
spellings without its replacement on the same line, outside the journal and a `Superseded` or `Abandoned` document.
It cannot see a board-sense "row" in any other phrase ("an Icebox row", "a gate row", "the row this needs", "pull a
row forward"), and bare "row" is not retired: it still means a table row. Two
findings are renamed: `row-ref` is `ticket-ref`, and `row-kept` is `ticket-kept`. For this release a lookup by an old
name (`check_docs.CHECKS[name]`, `in` and `get` on it, and `check_docs.check_named`) is still answered, with a warning
that the name is retired; 0.14.0 removes the old names. The docs check's helpers follow the word with no alias
(`ticket_files`, `parse_ticket`, `Ticket`, `ticket_file_name`, `ticket_problems`, `ticket_artifacts`,
`check_ticket_ref`, `check_ticket_kept`, `TICKET_NAMES`, `TICKET_SLUG_MAX`, and `Context.base_tickets`), and the board
page heads its tables' first column *Ticket* and lists what it cannot read under *Unreadable tickets*. The board's
files stay in `Docs/plan/board/` under their names: no ticket file moves and no ticket id changes. The framework
ledger's entries stand as written, with a header translation for the four terms. It gains no stage, and adds no
framework ledger entry. A repository on 0.12.0 or older takes the earlier releases' hand steps too, by *Several
releases at once*.

**What else it holds.** Each arrives with the update unless it says otherwise; the steps below give the hand work.

- **A glossary term has one row.** The `glossary-row` check refuses a live term that has a second row
  ("... has a row already, at line N: a term has one row"). A repository whose glossary defines a term twice is
  told so on the day it takes this (step 6).
- **A failed fast stage means the tests did not run** ([#372](https://github.com/HogJonny-AMZN/ai-first-template/issues/372)). The gate stops before its `tests` stage
  when a fast stage fails and prints `SKIP  tests ... not run: a fast stage failed (--keep-going runs it anyway)`;
  the summary names each failed stage and the command that runs it alone. A red gate no longer says anything
  about the tests: fix the stage and run again, or pass `--keep-going`.
- **The gate's tests get a temp folder of their own** ([#385](https://github.com/HogJonny-AMZN/ai-first-template/issues/385)): the `tests` stage passes `--basetemp`,
  under `PYTEST_DEBUG_TEMPROOT` when it is set and the system's temp folder otherwise, so two gates on one machine
  do not delete each other's files.
- **A test the release proved is skipped** ([#334](https://github.com/HogJonny-AMZN/ai-first-template/issues/334)). `tests/test_framework_sync_update.py` and
  `tests/test_framework_sync_upstream.py`, the tests that were most of a repository's suite time, are skipped with
  their reason shown wherever `framework.lock` says every managed tool and the files they name are the release's
  bytes with no override. They run when any of those differs, when the lock cannot answer, and when
  `FRAMEWORK_TESTS` is set (`FRAMEWORK_TESTS=all make check` in a POSIX shell). The rule and what the lock cannot
  see (the machine: `uv.lock`, the Python version, git) are in `testing.md`, *A test the release proved*. **Nothing
  in an existing repository asks for every test until its owner adds the line of step 9.**
- **A pull request that changes only records can skip the tests step** in CI: `tools/records_only.py` and the
  optional `records_dirs` key decide it, `ci.md` says how, and the workflow lines are in step 9.
- **`--update` refuses a locked file that git does not track** ([#381](https://github.com/HogJonny-AMZN/ai-first-template/issues/381)), an ignored one included: the
  sync check reads the disk and passed over it, and the update would have committed a lock naming a file the
  commit does not hold (step 1).
- **The logging example is 0.1.5** ([#382](https://github.com/HogJonny-AMZN/ai-first-template/issues/382)): a shared library's console handler follows the console on
  every call, not only the first (step 7).
- **Day 0 says what a machine needs** ([#373](https://github.com/HogJonny-AMZN/ai-first-template/issues/373)): `tooling.md` gains *What a machine needs*; `init` run by
  a Python older than 3.11 says so, where it was a missing-module error; and `init new` ends with what ran and
  the steps that follow.
- **The description check reads `<param>` and `<source>` as block tags** ([#391](https://github.com/HogJonny-AMZN/ai-first-template/issues/391)): an attribution
  line in a fence after either is now found, so a pull request's description that passed may be named.
- **Every reference is a link that opens** ([#388](https://github.com/HogJonny-AMZN/ai-first-template/issues/388)): the rule is in `workflow.md`, the pull request
  template's *Board* line is a link to the ticket file, and the `review-and-pr` skill says so. A repository that
  wrote the same rule into its own `workflow-project.md` removes its copy.
- **A batch has its word, its rule and its skill**: several tickets built on one branch and proved by one gate
  run and one CI run (`workflow.md`, the `batch` skill, and the pull request template's *Board* line).
- **`ci.md` gains *When each system runs***, for the workflow lines of step 9, and three smaller fixes come with
  the update ([#392](https://github.com/HogJonny-AMZN/ai-first-template/issues/392), [#393](https://github.com/HogJonny-AMZN/ai-first-template/issues/393), [#394](https://github.com/HogJonny-AMZN/ai-first-template/issues/394)).

**Seeds it fixed.** Each is project-owned, so the update leaves it alone: port it by hand as *Seeds it fixed* above
says, from the release's copy under `payload/` at the tag `v0.13.0`, or pass over it where the repository removed or
rewrote the file.

- The glossary ([#401](https://github.com/HogJonny-AMZN/ai-first-template/issues/401)): in `Docs/glossary.md` the
  rows **Row id**, **Row file** and **Landed row** become **Ticket id**, **Ticket file** and **Landed ticket**; it
  gains **Ticket** and **Jira issue**; **Board**, **Waits on**, **Decider**, **Board page**, **Unsized** and **Status
  copy** say ticket; and *Retired terms* gains the four rows above. Replace the old rows, never keep them beside the
  retired ones, and copy the rest from the release's `payload/Docs/glossary.md`. The retired rows are what turn the
  check on: a repository that does not copy them is not told where its documents still say row. A glossary of
  your own that defines **Board row** itself renames that row **Ticket**, and no longer says a ticket is what
  the word is not.
- The board's README: `Docs/plan/board/README.md` says ticket wherever it meant the board's unit (its title is "The
  board's tickets", and *Moving a row* is *Moving a ticket*). Copy it from the release where the repository kept the
  seed's text.
- The docs map: the *Board* row of `Docs/README.md` reads "rendered by `make board` from the ticket files under
  `plan/board/` (the tickets' README says the lines)", its link unchanged. This row and the board's README
  describe a board in directory form: a repository whose board is a page kept by hand passes over both.
- The handoff's day-0 checklist and the board's two example tickets (`Docs/handoffs/CURRENT.md`,
  `Docs/plan/board/<day>-first-gate.md` and `<day>-first-idea.md`) say ticket, and the Icebox example names
  `ticket-kept`. A repository past day 0 has rewritten or dropped them, and passes over them.
- The glossary, three more rows: **Records-only pull request**, **Batch** and **Proven at the release**. Copy each
  from the release's `payload/Docs/glossary.md`: a managed standard that arrives with the update uses each word.
- The workflow, `.github/workflows/ci.yml`: the *Records only* step, the nightly schedule with its `changed` job,
  the Windows exclusion, `!cancelled()` in the job's condition, the event in the concurrency group and the
  `FRAMEWORK_TESTS` line. All are optional and none turns a gate red; step 9 gives them.
- The README ([#373](https://github.com/HogJonny-AMZN/ai-first-template/issues/373)): one paragraph, "To set up a machine (Python, `uv`, the hooks): ...", pointing at
  `tooling.md`'s *What a machine needs*.
- The docs map, a second row: "Setting up a machine, running the checks, adding a stage, or setting up a clone's
  git hooks", whose description starts "what a machine needs".
- The handoff's day-0 checklist is in the order a new machine does it ([#373](https://github.com/HogJonny-AMZN/ai-first-template/issues/373)). A repository past day 0
  passes over it.
- The Makefile: the `make board` help line says "ticket files".
- The mock project ([#373](https://github.com/HogJonny-AMZN/ai-first-template/issues/373)): in the 15 files under `apps/your-project-name` and
  `packages/python/your-project-name-core`, a module's docstring puts the name on a line of its own, so a long
  project name does not push a line past the limit. A repository made before this already has its names in
  place and passes over it.

1. **Take 0.13.0.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start from
   (*Before you start*), then sync as your CI syncs, extras included, before `make check`. If it refuses
   because a locked file is on disk and not tracked by git, track the file, or list it under `[[overrides]]`
   with a reason if the repository means to keep its own; an ignored file is un-ignored first.
2. **Port the glossary first**, as *Seeds it fixed* says: until its retired rows are in, the `vocabulary` check does
   not know the words, and step 3 finds nothing.
3. **`vocabulary` findings.** Each names a line of your own documents that uses a retired term without its
   replacement. In a living document (the handoff, the docs map, an open ticket, a proposed design, your own
   standards) say the new word: ticket id, ticket file, landed ticket, ticket. A record that stands as written (an ADR,
   an accepted design, spec or plan, a landed ticket, the project ledger, whose entries are append-only) is not
   rewritten: give it a header translation, one line in its first 12 lines naming each term with its replacement, such
   as "Where this says board row, board rows, row id, row ids, row file, row files, landed row or landed rows, read ticket, tickets, ticket id, ticket ids, ticket file, ticket files, landed ticket or landed tickets: the board's unit was renamed in 0.13.0, and this record stands as written." Keep that sentence on one line: the check reads a line, and a pair split across two is not a translation.
   In a ticket file the header lines follow the title with nothing between, so the translation goes after the
   blank line that ends the header; where that is past line 12 the check does not read it there, so name the
   replacement on each line the check names instead, as in "the board row (a ticket)". A quotation of what a person said is
   not reworded either: keep it as it was said and name the replacement beside it, on the same line. A document
   whose status an open pull request is changing is sorted by the status that pull request gives it. The
   journal is not read, and a `Superseded` or `Abandoned` document is not either. A line that names the `landed-rows` finding is a finding too,
   since a hyphen reads as a space: say what it holds on the same line ("`landed-rows`, for landed tickets"), as the
   definition of done does. Bare "row" is never a finding, so read for the rest by hand: in the living documents,
   `git grep -niwE "row (file|id)s?|landed rows?|board rows?|icebox rows?|gate rows?|(now|next|blocked) rows?|a rows? forward|rows? this needs"`
   lists the phrases that most often mean the board's unit. Where a line means the board's unit, say ticket, and leave
   a table's row a row. The command names no path, so it also lists this guide and every line that holds a header
   translation: pass over those, or end the command with `-- ` and the folders your living documents are in.
4. **`terms` findings.** A design, spec or plan whose *Terms introduced* lists **Row id** or **Row file** names a term
   the glossary no longer has. Amend the line with a dated note rather than rewriting it:
   "**Ticket id** (named *row id* until YYYY-MM-DD)".
5. **The old finding names.** Search for them outside the journal and the records that stand as written
   (`git grep -n -e row-ref -e row-kept`). A test that looks a check up by an old name still runs until 0.14.0 and
   logs that the name is retired: rename it. A test that compares a finding's `check` with an old name finds nothing
   now, so rename it there too, and in a ledger's `**Mechanised by:**` line, a CI comment and a document. Code of your
   own that imported a docs-check helper by its old name (`row_files`, `parse_row`, `Row`, `base_rows`...) takes the
   new one, listed above.
6. **`glossary-row` findings.** Each names a term your glossary defines in two rows. Keep one row and fold what
   the other said into it; a term retired under *Retired terms* is not a second row of the live one.
7. **An App that copied the logging example brings its copy to 0.1.5**, as for 0.1.4 in 0.12.1, so a library's
   console handler follows the console on each call. Port the whole of the change to `configure_logging()`,
   keeping the App's own settings: the `_LIBRARY_MARK` constant, the `library_consoles` dictionary and the loop
   over the shared libraries that fills it, and both later loops that read it (the one that marks the handlers
   and the one that installs them). A part of it alone does not run: the loops name `library_consoles`. Compare
   your copy with the release's `Docs/standards/examples/tool_root_logging.py`. An older copy's handler carries
   no mark and is left in place by a newer copy in the same process: bring every App's copy level together. A
   repository that never copied the example has nothing to do.
8. **A pull request's description that is now refused** has an attribution line in a fence after a line holding
   `<param>` or `<source>`: edit the description and run the check again.
9. **The workflow, if you want what a new repository gets.** `.github/workflows/ci.yml` is yours, so the update
   leaves it alone, and nothing fails without these. Read `ci.md`, *When each system runs*, then copy from the
   release's `payload/.github/workflows/ci.yml` at the tag `v0.13.0` the ones you want:
   - **Ask for every test somewhere (recommended).** On the `check` job:
     `env:` with `FRAMEWORK_TESTS: ${{ (github.event_name == 'schedule' || github.event_name == 'workflow_dispatch') && 'all' || '' }}`.
     Without it no run of your repository runs the two skipped files again. A repository with no schedule and no
     run by hand runs `FRAMEWORK_TESTS=all make check` on a machine before it takes a release. The release's
     comment above the line, "The runs with both systems in them ask for every test", is true of a workflow that
     also takes the nightly below: where you take this line alone, write what is true of yours, such as "A run
     by hand asks for every test".
   - **Records only**: the step with `id: changes` before *Sync dependencies*, and
     `if: steps.changes.outputs.records_only != 'true'` on *Tests*.
   - **Windows nightly, Linux on a push**: `schedule:` with its `cron` line and `workflow_dispatch:` under `on:`;
     the `changed` job; `needs: changed` and the `if:` on the `check` job; and the two `exclude:` lines of the
     matrix. Windows minutes are billed at about twice Linux's; a repository that wants both systems on every
     pull request leaves the `exclude:` lines out.
   - **`!cancelled()`, not `always()`**, in any job condition of your own: a job whose condition says `always()`
     is not cancelled when a newer push supersedes its run, and goes on being billed.
   - **The event in the concurrency group**:
     `group: ${{ github.workflow }}-${{ github.event_name }}-${{ github.ref }}`, so a push to the default
     branch does not cancel the nightly run that shares its ref.
   - The comment beside `fetch-depth: 0` names `ticket-kept`.
10. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.13.0 locked`.

## 0.14.0: launchers are checked, a ring can be kept with its reason, and an exemption says what it holds back

0.14.0 is a minor: a repository's gate can turn red on the day it takes it, in three places, and each is put right
by hand. The boundary check reads `launchers/`, which nothing read before
([#358](https://github.com/HogJonny-AMZN/ai-first-template/issues/358)); a `status_exempt` entry that names no file is a finding
([#408](https://github.com/HogJonny-AMZN/ai-first-template/issues/408)); and the finding names retired in 0.13.0 (`row-ref`, `row-kept`) are gone, so a lookup by one
raises `KeyError`. Against that, the `cycle` rule gains the answer it lacked: an import under `if TYPE_CHECKING:`
closes no ring, and a ring a repository keeps for now is listed with its reason
([#332](https://github.com/HogJonny-AMZN/ai-first-template/issues/332)). It gains no stage. It adds framework ledger entries 57 and 58. A repository on 0.13.0 or older
takes the earlier releases' hand steps too, by *Several releases at once*.

**What else it holds.** Each arrives with the update unless it says otherwise; the steps below give the hand work.

- **`launchers/` is checked** ([#358](https://github.com/HogJonny-AMZN/ai-first-template/issues/358)). Three findings of the boundary check, in [layout.md](layout.md),
  *Launchers*: `launcher-command` (a `uv run` line names a command no workspace member installs, or the command
  cannot be told from the line), `launcher-pair` (a `.cmd` with no `.sh` of the same name, or the reverse) and
  `launcher-mode` (git records a `.sh` as not executable). A file in the folder with no `uv run` line is the
  repository's own script: it is not read and needs no twin, but a `.sh` among them is still held to its mode.
- **An import that never runs closes no ring** ([#332](https://github.com/HogJonny-AMZN/ai-first-template/issues/332)). An import in the body of `if TYPE_CHECKING:` is
  left out of `cycle`, and of nothing else. A late import, and one under `if __name__ == "__main__":`, still count.
- **A ring can be kept, with its reason**: `[[layers.accepted_rings]]` in `framework.toml`, each entry a table
  with `modules` and `reason` ([python.md](python.md), *Layers*). The list only shrinks: an entry whose ring is
  gone or changed is itself a `cycle` finding. The glossary's word is **Accepted ring**.
- **The text of a `cycle` finding changed** where the modules that depend on each other are more than the one
  ring the finding shows: it ends with every module's name,
  `(one ring of 4 modules that depend on each other: a, b, c, d)`, which is what an entry lists. A finding
  whose arrows already name every module is as it was.
- **`status_exempt` is read both ways** ([#407](https://github.com/HogJonny-AMZN/ai-first-template/issues/407), [#408](https://github.com/HogJonny-AMZN/ai-first-template/issues/408)). An entry that names no markdown file
  the check reads is a `status` finding. An entry that holds no finding back is a warning and does not fail the
  run. `uv run python tools/check_docs.py --exempt-report` prints every entry under what it holds back; it changes
  nothing and exits 0. The rule is in the definition of done, *`status_exempt` is read both ways*.
- **The retired finding names are removed**, as 0.13.0's section said: `check_docs.CHECKS["row-ref"]` and
  `check_named("row-kept")` raise `KeyError`, `in` is false and `get` gives `None`.
- **The gate's verdict names the tree it was measured on** ([#419](https://github.com/HogJonny-AMZN/ai-first-template/issues/419)): the last line of `make check` reads
  `All 11 stages passed at 1a2b3c4 (clean)`, or `(dirty: 2 paths)`. A script of your own that matched the old
  last line to its end no longer matches. `tooling.md` says what the line means, and the pull request template's
  first checkbox asks that the commit it names is the pull request's head. The template is a managed file and
  arrives with the update; a repository that overrides it adds the words to its own.
- **"Could not tell" is never the ordinary empty value**: a rule in `python.md` (*Errors and logging*) and a case
  in `testing.md`'s *Error paths* checklist. Nothing checks it.
- **The sync check reports a path the system cannot encode** as a finding, where it stopped with a traceback
  ([#413](https://github.com/HogJonny-AMZN/ai-first-template/issues/413)).
- **The `review-and-pr` skill** reads the checks once more when a watch of them exits non-zero
  ([#410](https://github.com/HogJonny-AMZN/ai-first-template/issues/410)), and ledger entry 57 extends entry 51 from documents to everything a removal leaves behind
  ([#420](https://github.com/HogJonny-AMZN/ai-first-template/issues/420)).

**Seeds it fixed.** One, and it is project-owned, so the update leaves it alone: port it by hand as *Seeds it
fixed* above says, from the release's copy under `payload/` at the tag `v0.14.0`.

- The glossary: a new row, **Accepted ring**; **Boundary test** says it reads `launchers/`; and **Launcher** gives
  the form `uv run --project <folder> <entry-point> "$@"`. Copy the three rows from the release's
  `payload/Docs/glossary.md`: `python.md` and `layout.md`, which arrive with the update, use the new word. A
  repository whose launchers have no `uv run` line keeps a **Launcher** row that says what its own are.

1. **Take 0.14.0.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start
   from (*Before you start*), then sync as your CI syncs, extras included, before `make check`.
2. **`launcher-mode`, on a repository first committed from Windows.** Windows keeps no executable bit, so git
   recorded each `.sh` as `100644`, and the finding names each one with its command. Record the bit once and
   commit it: `git add --chmod=+x launchers/*.sh` (git expands the `*` itself where the shell does not).
   `git ls-files --stage launchers` then shows `100755` beside each. The check asks git, not the disk, and only
   about files git tracks in a root that has a `.git`.
3. **`launcher-command` and `launcher-pair`.** For each finding: remove a launcher whose command is gone (a
   launcher left behind when its app was removed is what the check was written for); name a command that a
   member's `[project.scripts]` or `[project.gui-scripts]` has; add the missing `.cmd` or `.sh`; or move a script
   that runs something else through `uv run` (`uv run pytest`, `uv run python -m ...`) out of `launchers/`, to
   `scripts/`. A line the check cannot read (an option of `uv` it does not know, a quote left open in a `.sh`)
   says "cannot tell": write the line in the standard form.
4. **`status` findings that name `status_exempt`.** Each names an entry of `[docs] status_exempt` in
   `framework.toml` that matches no markdown file the check reads: the file was moved, renamed or removed, or
   the entry was never spelled as the path is. Remove the entry, or correct its spelling.
5. **`status` warnings.** Run `uv run python tools/check_docs.py --exempt-report` and read each entry under
   "holds no finding back: remove the entry". Remove those: while one stays, its document can lose its status
   line with no finding. Nothing fails if you leave them.
6. **The old finding names, if step 5 of 0.13.0 was not done.** `git grep -n -e row-ref -e row-kept` outside the
   journal and the records that stand as written. A test or a script that looks a check up by an old name now
   fails with `KeyError`: use `ticket-ref` and `ticket-kept`.
7. **A repository that pinned its rings.** If you kept a test of your own that holds the `cycle` findings by
   their text, or marked `tests/test_boundaries.py` as expected to fail (on the test, or from a hook in
   `tests/conftest.py`: search for the test's name, `git grep -n test_boundaries -- tests/`, not only for the
   decorator), the text has changed and the test fails.
   Run `uv run python tools/boundaries.py` and write each ring you keep as an entry: the names in the
   parentheses the finding ends with, or, where it ends with none, each name of its arrows once (the first is
   repeated at the end). Give each entry its reason, and remove your own test and the mark. A ring whose only closing import was under `if TYPE_CHECKING:` is gone or smaller, or the
   check now shows a different ring among the same modules: list what the
   check prints now, not what it printed before.

   ```toml
   [[layers.accepted_rings]]
   modules = ["your_package.registry", "your_package.operation"]
   reason = "each registers the other; taking them apart is ticket <id>"
   ```

8. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.14.0 locked`.

## 0.14.1: a blank line in `packed-refs`, a fork's ledger entries, and small work without a ticket

0.14.1 is a patch: it changes managed files and two seeds, and asks nothing of a repository. `tools/init.py` no
longer stops with `IndexError` on a repository whose branch is recorded in git's `packed-refs` and not in a file of
its own, where a line of only whitespace comes before the branch's line; such a line is passed over, as an empty
one was ([PR #436](https://github.com/HogJonny-AMZN/ai-first-template/pull/436), [#433](https://github.com/HogJonny-AMZN/ai-first-template/issues/433)). `tests/test_ledger.py` reads a prefix before a project ledger
entry's number and numbers each prefix from 1 by itself, so a fork that keeps the ledger it forked can number its
own entries `ABC-1`, `ABC-2`, and a take no longer moves them; a ledger with only `P-` entries is read as it was
([PR #438](https://github.com/HogJonny-AMZN/ai-first-template/pull/438), [#342](https://github.com/HogJonny-AMZN/ai-first-template/issues/342)). **Your gate may name something it did not before**, in one
place: after a fenced example in your project ledger that holds the line `## How to add an entry`. The old test
stopped reading headings at that line, so after the fence it missed a heading out of shape, and it read nothing of
an entry under a prefix other than `P-`: not its number, and not its **Trigger**, **Do** and **Because**. The new
one reads to the section itself, and names each. Put the heading right (`### <PREFIX>-<n> · <title>`, keeping the
entry's own prefix), number each prefix from 1 in order, and give the entry its three parts. The seeded ledger has
no such fence. `workflow.md` gains a
standing rule, **A nit or a small patch skips the board**: a nit (a typo, a wording, a link, a comment) or a small patch (one fault's fix with its test, or a
document's repair, in one pull request that asks nothing by hand of a repository taking it) gets no ticket, and its
pull request says `**Board:** none (a nit)` or `**Board:** none (a small patch)`; nothing checks it, and the
`ticket-ref` check accepted `none (reason)` before ([PR #437](https://github.com/HogJonny-AMZN/ai-first-template/pull/437)). This guide's 0.13.0 section is repaired
in six places that three repositories' updates found short ([PR #436](https://github.com/HogJonny-AMZN/ai-first-template/pull/436), [#434](https://github.com/HogJonny-AMZN/ai-first-template/issues/434)); they are
listed below for a repository that has already taken 0.13.0. It gains no stage, and adds no finding name or
framework ledger entry. A repository on 0.14.0 or older takes the earlier releases' hand steps too, by *Several
releases at once*.

**What the 0.13.0 section now says**, for a repository that followed it before 0.14.1. Nothing here is new work
where the gate passes; each is the answer to a question the section left open.

- Step 3, a ticket file: the header lines follow the title with nothing between, so the translation sentence goes
  after the blank line that ends the header. Where that is past line 12 the check does not read it there: name the
  replacement on each line the check names, as in "the board row (a ticket)".
- Step 3, a quotation of what a person said is not reworded: keep it and name the replacement beside it, on the
  same line.
- Step 3, a document whose status an open pull request is changing is sorted by the status that pull request
  gives it.
- Step 3, the `git grep` names no path, so it lists this guide and every line that holds a header translation
  too: pass over those, or end the command with `-- ` and the folders your living documents are in.
- Step 9, the comment above the `FRAMEWORK_TESTS=all` line is true of a workflow that also takes the nightly:
  where you take the line alone, write what is true of yours.
- 0.12.1, *Seeds it fixed*: the glossary row **Status copy** was reworded by that release and the list left it
  out. Copy that row too.

**Seeds it fixed.** Two, and they are project-owned, so the update leaves them alone: port each by hand as
*Seeds it fixed* above says, from the release's copy under `payload/` at the tag `v0.14.1`, or pass over one
that does not apply to you.

- `Docs/standards/failure-modes-project.md`, *How to add an entry*: a last paragraph, for a fork of the
  repository. It numbers its own entries under a prefix of its own, in a section of its own above *Entries*
  ([#342](https://github.com/HogJonny-AMZN/ai-first-template/issues/342)). Pass over it where the repository will never be forked.
- The mock project's build backend ([PR #440](https://github.com/HogJonny-AMZN/ai-first-template/pull/440)): `apps/your-project-name/pyproject.toml` and
  `packages/python/your-project-name-core/pyproject.toml` require `uv_build>=0.13.12,<0.14`.

1. **Take 0.14.1.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start
   from (*Before you start*), then sync as your CI syncs, extras included, before `make check`.
2. **A fork that already has entries of its own under `P-`**, if it wants them to stop moving: move them to a
   section of their own above *Entries*, renumber them once under a prefix of capitals (`ABC-1`, `ABC-2`, ...),
   and follow each reference to them (`git grep -n "P-<old number>"`). Nothing asks this: a ledger left as it is
   passes as before.
3. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.14.1 locked`.

## 0.15.0: a merge waits for its checks, and a session file says what it meant to do

0.15.0 is a minor: it asks two things of a repository by hand, and neither turns a gate red on the day. A
repository gets a ruleset file and a tool that has the forge require its CI legs before a merge, which nothing did
before ([#371](https://github.com/HogJonny-AMZN/ai-first-template/issues/371)); a person applies it. And a session file opens with five
**intent lines**, held by a new finding, `journal-intent`, from a day the repository states
([#379](https://github.com/HogJonny-AMZN/ai-first-template/issues/379)); from the same day the old journal name is a
`journal-index` finding ([#374](https://github.com/HogJonny-AMZN/ai-first-template/issues/374)). Until the repository states
that day, both journal rules are silent. It gains no stage and one finding name, and adds no framework ledger
entry. A repository on 0.14.1 or older takes the earlier releases' hand steps too, by *Several releases at once*.

**Your gate may name something it did not before**, in one place: a session file with a line that is `###` and
nothing after it. That line is a heading with an empty title, and it was not read as an entry heading; now it is,
so `journal-author` asks it for its `**By:**` line, and a `**Summary:**` below it is no longer the header's. Give
the heading its title.

**What else it holds.** Each arrives with the update unless it says otherwise; the steps below give the hand work.

- **The ruleset, as a file** ([#371](https://github.com/HogJonny-AMZN/ai-first-template/issues/371)):
  `.github/rulesets/default-branch.json`, in the form the forge imports. As seeded it stops the default branch
  being deleted or force-pushed, and requires two checks, `ubuntu-latest` and `commit messages`. The admin role may
  bypass it on a pull request, which the forge records. [ci.md](ci.md), *Required checks: the ruleset*, says what
  it does and does not stop.
- **`tools/required_checks.py`** stands between the file and the forge ([tooling.md](tooling.md), *Required
  checks*). With no option it compares the two and changes nothing; `--apply` creates or updates the ruleset and
  reads it back; `--print` prints the file. It speaks to github.com through `gh`, and it is no stage of the gate.
  **A person runs `--apply`, never an agent**, with `--yes` or without. "Could not ask the forge" is exit 2,
  never "absent".
- **Changing the file does not change the forge.** The live ruleset is what a person last applied. A leg added
  is applied after the merge that adds it; a leg renamed or removed is applied from its own pull request's branch
  before that merges. `ci.md` gives both orders.
- **The intent lines** ([#379](https://github.com/HogJonny-AMZN/ai-first-template/issues/379)): `**Building:**`,
  `**For and why:**`, `**Done means:**`, and a `**This session:**` with its `**Outcome:**` for each slice, each
  one line in a session file's header. [journal.md](journal.md) shows them in *A session file* and gives the rules
  in *The intent rules*. The glossary's words are **Intent lines**, **Slice** and **New session file**.
- **`checks.journal_rules_from`**, a new key under `[checks]` in `framework.toml`: a quoted day, or `"off"`. With
  no key, with `"off"`, or with the `journal` module off, the docs check prints what it printed before. With a
  day, a session file dated that day or later is a **new session file**, and two findings hold it.
- **`journal-intent`**, the new finding: one of the five lines is missing, empty, or longer than 200 characters;
  `Building`, `For and why` or `Done means` is there twice; the slices and outcomes are not in pairs; or an
  `Outcome` is still `open` after a later slice started, or after the same login opened a file on a later day.
- **`journal-index` refuses the old name** from the same day: a `YYYY-MM-DD-session-NN.md` file dated that day or
  later. Older files are never read by either rule.
- **The rendered index** (`tools/render_journal_index.py`) has two more columns, `This session` and `Outcome`,
  and a row for each slice of a session.
- **`init new` and `init adopt` write the key** into a `framework.toml` they create, as the day after the run.
  **An update adds it** where the `journal` module is on and the file has no key, as the day after the update, and
  says so in a `note:` line; where it cannot add the line by a plain edit it says that instead. The update that
  brings 0.15.0 is run by your 0.14.1 tool, which does not add it: step 2 is that line, by hand.
- **The definition of done's growth ladder** has a rung "Day 0, after the first push": required checks on the
  default branch. *A second contributor* keeps required reviews.

**What the 0.13.0 and 0.14.0 sections now say**, for a repository that followed them before 0.15.0. A repository's
update from 0.12.1 found each short; nothing here is new work where the gate passes.

- 0.13.0, *Seeds it fixed*, the glossary: a glossary of your own that defines **Board row** itself renames that
  row **Ticket**, and no longer says a ticket is what the word is not.
- 0.13.0, *Seeds it fixed*, the board's README and the docs map's *Board* row: both describe a board in
  directory form. A repository whose board is a page kept by hand passes over both.
- 0.14.0, *Seeds it fixed*, the glossary's **Launcher** row: a repository whose launchers have no `uv run` line
  keeps a row that says what its own launchers are.
- 0.14.0, step 7: the mark may be set away from the test, in `tests/conftest.py`; and a ring whose closing import
  was under `if TYPE_CHECKING:` may be gone, smaller, or followed by a different ring among the same modules.

**Seeds it fixed.** Each is project-owned, so the update leaves it alone: port it by hand as *Seeds it fixed*
above says, from the release's copy under `payload/` at the tag `v0.15.0`, or pass over one that does not apply.
The one new seed is the exception: the update writes `.github/rulesets/default-branch.json` where the repository
has no file of that name, and names it in its report.

- The glossary, six new rows: **Forge**, **Ruleset**, **Required check**, **Intent lines**, **Slice** and **New
  session file**; and **Journal index** says what the rendered page now shows. Copy each from the release's
  `payload/Docs/glossary.md`: the standards that arrive with the update use each word.
- `Docs/journal/README.md`, two sentences: a session file's header says what the session meant to do, and the old
  name form is not used for a file dated on or after the day in `checks.journal_rules_from`.
- The handoff's day-0 checklist (`Docs/handoffs/CURRENT.md`) gains a checkbox: a person has the forge require the
  checks. A repository past day 0 passes over it; step 4 is the same act.
- The day-0 session file shows the five intent lines. A repository past day 0 passes over it.

1. **Take 0.15.0.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start
   from (*Before you start*), then sync as your CI syncs, extras included, before `make check`. Do this before
   step 2: the 0.14.1 tools refuse a `framework.toml` that already has the new key.
2. **State the journal's day**, where the `journal` module is on. Under `[checks]` in `framework.toml`, add one
   line, and commit it with the update:

   ```toml
   [checks]
   handoff_max_lines = 150
   journal_rules_from = "2026-12-10"   # a quoted day, or "off"
   ```

   Write the day after the update's commit, in UTC, as `init new` and a later `--update` would; you need not know
   when the pull request will merge ([#489](https://github.com/HogJonny-AMZN/ai-first-template/issues/489)). From that
   day every new session file, on every branch, opens with the five lines (copy them from `journal.md`, *A session
   file*) and has the new name form. A session file dated from that day on a branch that does not yet hold this
   line fails the docs check when it meets the default branch: add the five lines to it then. Where other branches are in
   flight, a later day (a week out) leaves them the time to merge first. Write `"off"` to keep the rules silent for good. A
   repository that adds neither is given the day after its next update, in that update's `note:` line.
3. **Read the ruleset file against your own workflow.** `uv run python tools/required_checks.py --print` shows
   it. Each `context` must be a name your pull requests report: `gh pr checks <number>` on a recent pull request
   lists them. Take out a name yours does not report (a required check that never reports blocks every merge),
   and add `windows-latest`, or a leg of your own, where it runs on every pull request. Where the repository
   already had a file of that name, the update left it alone.
4. **A person applies it**, after the update's pull request has merged, from the default branch:
   `uv run python tools/required_checks.py --apply`. It asks for the repository's `owner/name` before it sends
   anything, and reads the ruleset back. Until then nothing has changed: a pull request with a red leg can still
   be merged. On a plan whose private repositories have no rulesets, it prints what the forge said.
   The tool reads the checks of one commit: the head of the open pull request of the branch you are on, or
   else the default branch's head. With the seeded workflow that head reports both names (`commit messages`
   as skipped). Where a required check of yours runs only on a pull request, the default branch's head never
   reports it, and the tool stops, exit 1, naming the check: run it from the branch of an open pull request
   whose checks have all reported, or pass `--force` where the name is right.
5. **Check it.** `make check` passes, `--upstream` says `lock is current: 0.15.0 locked`, and, once step 4 is
   done, `uv run python tools/required_checks.py` exits 0, run from the place step 4 was run from.

## 0.15.1: the workflow's own four skills, and a builder check before a person reads a design or a spec

0.15.1 is a patch: it adds managed files and fixes two seeds, and asks nothing of a repository. Four skills arrive
with the update, each for a stage of [the workflow](workflow.md), in every enabled harness
([PR #449](https://github.com/HogJonny-AMZN/ai-first-template/pull/449), [the spec](https://github.com/HogJonny-AMZN/ai-first-template/blob/v0.15.1/Docs/superpowers/specs/the-workflow-s-skills-are-the-template-s-own.md)):
`think-it-through` (a request that is just the gist, up to a locked design), `write-a-plan` (an accepted spec, up to
an accepted plan), `build-test-first` (a plan's tasks, or one change, each test seen to fail first) and
`find-the-cause` (a failure, up to its cause). They are adapted from a skill pack under the MIT licence, and
`.agents/skills/NOTICE.md` arrives with them: it holds the pack's copyright line and permission text, which the
licence asks of every copy, so keep it where the skills are. Each skill links the standard that holds a rule in
place of restating it, and where the two differ the standard stands. `workflow.md` gains one rule, **A design and
a spec get a builder check before a person reads them**: a reviewer who has not seen the author's reasoning reads
the document as the one who must build it, and with no such reviewer the check is said to be owed. Nothing checks
it. The stages table names the skill at each stage that has one, and `AGENTS.md`'s *Skills and tools* lists the
skills every repository has. One test of the framework's own, which times the journal's entry scan on two sizes
of input, failed now and then on a machine running more processes than it has cores; it takes its measure up to
three times, and its control still fails work that grows with the square. It gains no stage, and adds no finding
name or framework ledger entry. A repository
on 0.15.0 or older takes the earlier releases' hand steps too, by *Several releases at once*.

**Where a person already has such a pack installed for their harness**, there are now two voices at those four
stages: the pack's, from the person's own settings, and the repository's. Nothing here removes or disables the
pack. Where they differ, the repository's skill is the one written against its standards: the report for a gist
ends in its recommendation, code written before its test is taken out and put back and not deleted, and a
failure nobody can explain is written up and not wrapped in a retry.

**A skill of your own with one of the four names** (`.agents/skills/think-it-through/` and so on) is in the
update's way: it reports the file as existing and not in the lock. Rename yours before taking the update. To keep
your text under the template's name, move it aside and commit that, take the update, and only then put it back as
an override of the template's file: an override written before the update names a file the old lock does not
have, which is an `override-unknown` finding, and the update starts by refusing a repository with a sync finding.

**What the 0.14.0 section now says**, for a repository that followed it before 0.15.1
([#448](https://github.com/HogJonny-AMZN/ai-first-template/issues/448); its other three points were answered in 0.15.0's repairs to the 0.13.0 and 0.14.0
sections).

- Step 7: a mark set from a hook in `tests/conftest.py` is found by searching for the test's name
  (`git grep -n test_boundaries -- tests/`), not only for the decorator on the test.

**Seeds it fixed.** Two, and they are project-owned, so the update leaves them alone: port each by hand as
*Seeds it fixed* above says, from the release's copy under `payload/` at the tag `v0.15.1`.

- The glossary: a new row, **Builder check**. `workflow.md`, which arrives with the update, uses the word.
- The docs map, `Docs/README.md`: a new row, "Asking where a skill's text came from, or under what licence",
  linking `.agents/skills/NOTICE.md`.

1. **Take 0.15.1.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start
   from (*Before you start*), then sync as your CI syncs, extras included, before `make check`.
2. **Port the two seeds**, or pass over one that does not apply.
3. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.15.1 locked`.

## 0.15.2: the journal rolls up into a week's report, and the review skill has a name of its own

0.15.2 is a patch: it adds managed files, renames one skill, and fixes three seeds. It asks something by hand only of
a repository that wrote beside the review skill or overrides it. It gains no stage, and adds no finding name or
framework ledger entry. A repository on 0.15.1 or older takes the earlier releases' hand steps too, by *Several
releases at once*.

**What it holds.** Each arrives with the update unless it says otherwise.

- **The journal rollup** ([PR #457](https://github.com/HogJonny-AMZN/ai-first-template/pull/457), [the spec](https://github.com/HogJonny-AMZN/ai-first-template/blob/v0.15.2/Docs/superpowers/specs/the-journal-rolls-up-into-a-week-s-report.md)), in the `journal` module:
  `tools/journal_rollup.py` gathers the **rollup facts** for a week of the journal (Saturday to Friday, in UTC days)
  or a range of days, and the `journal-rollup` skill drafts a report from them for the person who asked to edit. It
  has no `make` target and is no stage of the gate. [tooling.md](tooling.md) has its section.
- **The transient folder**, `.temp/` at the root: tool output that is never a record, a folder under it for each tool,
  safe to delete whole. The rollup is its first user, and makes the folder ignore itself (a `.gitignore` of `*` in
  it) where it has none. [tooling.md](tooling.md), *The transient folder*.
- **The docs check reads a journal entry in one place**, for itself and the rollup. It prints what it printed
  before.
- **The review skill is `deliberate-review`**, no longer `local-review` ([PR #459](https://github.com/HogJonny-AMZN/ai-first-template/pull/459)): a person who keeps a
  skill of their own named `local-review` saw one name with two bodies. The new name is the standards' word for the
  step. The update removes the old folder's managed files, in `.agents/skills/` and in each mirror, and writes the
  new folder; `AGENTS.md`, the pull request template, the definition of done and the skills that name it follow.
- **A skill here wins over a plugin's skill or hook for the same step**, one sentence in `AGENTS.md`'s *Skills and
  tools* ([PR #456](https://github.com/HogJonny-AMZN/ai-first-template/pull/456), [#455](https://github.com/HogJonny-AMZN/ai-first-template/issues/455)): where a plugin says to use its own skill first, the agent uses
  the matching one here.

**Where you wrote beside the review skill, or override it.** The update leaves what is yours in the old folder,
which then names a skill that is no longer there:

- **A `project.md`** of your own in `.agents/skills/local-review/` stays where it is. Move it beside the new skill
  (`git mv .agents/skills/local-review/project.md .agents/skills/deliberate-review/project.md`), then `make
  adapters`, which writes its mirror copies and removes the old ones.
- **An override** of a file in `.agents/skills/local-review/`, or of its mirror copy, is taken out of
  `framework.toml`, and the update's report lists it under *Overrides removed* as "no longer the template's: keep it
  or delete it" and under *Left in place, no longer locked*; your file stays. Until you act, the docs check names a
  broken link in the old `SKILL.md`, to the `references/rubric.md` the update removed. Carry your change into the
  same file under `.agents/skills/deliberate-review/`, delete the old folder (`git rm -r
  .agents/skills/local-review`), and run `make adapters`, which writes the new mirror copies and removes the old;
  stage what it removed (`git add -u`), since an unstaged deletion is still in the index.
  Then give the new file an override with your reason, and its mirror copy one too wherever you had one for the old:
  the sync check names each copy that differs from the lock. Write the new overrides after the update, not before:
  before it, they name files the old lock does not have.

**Seeds it fixed.** Three, and they are project-owned, so the update leaves them alone: port each by hand as *Seeds
it fixed* above says, from the release's copy under `payload/` at the tag `v0.15.2`.

- `.gitignore`: a `.temp/` line, with the comment above it, and a `.mypy_cache/` line beside `.ruff_cache/`: an
  editor running mypy in the background writes that cache beside the source, and one `git add -A` committed a cache
  of 3,864 files ([#458](https://github.com/HogJonny-AMZN/ai-first-template/issues/458)).
- The glossary: three new rows, **Journal rollup**, **Rollup facts** and **Transient folder**. `tooling.md` and the
  skill, which arrive with the update, use them.
- The docs map, `Docs/README.md`: a new row, "Writing up what a week's work came to", linking the skill.

1. **Take 0.15.2.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start
   from (*Before you start*), then sync as your CI syncs, extras included, before `make check`.
2. **Where you wrote beside the review skill, or override it**, follow the paragraph above.
3. **Port the three seeds**, or pass over one that does not apply.
4. **Check it.** `make check` passes, `--upstream` says `lock is current: 0.15.2 locked`, and
   `git ls-files | grep /skills/local-review/` lists nothing: not in `.agents/skills/`, and not in a mirror. It
   reads the index, so stage the deletions first (`git add -u`), or it lists the mirror copies `make adapters`
   removed from the disk.

## 0.15.3: the findings from taking 0.15.x, fixed

0.15.3 is a patch: it fixes ten tool faults, makes the update tidy the folders it empties, and adds seven sentences of
wording. It asks nothing by hand, gains no stage, and adds no finding name or framework ledger entry. Two of its fixes
are checks that now catch what they already claimed to, so a gate may name something it passed before (*Patch, minor
or major*, the exception); each is below with what to do. A repository on 0.15.1 or older takes the earlier
releases' hand steps too, by *Several releases at once*.

**What it holds.** Each arrives with the update.

- **The update removes the folders its deletions leave empty** ([PR #468](https://github.com/HogJonny-AMZN/ai-first-template/pull/468), [#465](https://github.com/HogJonny-AMZN/ai-first-template/issues/465)), deepest first, and no
  other folder: one that still holds a file of yours, an empty folder of your own, and a link or junction to a
  folder all stay. 0.15.2 left the old review skill's folders on disk, where a harness that lists skill folders could
  still show the old name. Taking 0.15.3 does not remove those, since the update that emptied them has already
  run: delete an empty `local-review` folder that 0.15.2 left, if you have one. The tidying is in the tool that
  runs, which is your own copy, so a repository whose own tool is older than 0.15.3 has the four empty folders after
  the update whichever release it lands on (`.agents/skills/local-review`, its `references`, and the same two in each
  harness adapter's skills mirror): delete them by hand ([#509](https://github.com/HogJonny-AMZN/ai-first-template/issues/509)).
- **A tag that is not `vX.Y.Z` is named** ([PR #468](https://github.com/HogJonny-AMZN/ai-first-template/pull/468), [#454](https://github.com/HogJonny-AMZN/ai-first-template/issues/454), its option 3): `--upstream` and `--update` give
  a `note:` line naming every `v` tag they did not read as a release, such as a fork's `v0.15.1-fork.1`, the first
  five and a count of the rest. Before, those tags were dropped without a word.
- **Nine faults in four tools** ([PR #467](https://github.com/HogJonny-AMZN/ai-first-template/pull/467), [#464](https://github.com/HogJonny-AMZN/ai-first-template/issues/464)), found by a review of a repository's update:
  - `required_checks.py`: `--apply` stops for a commit with no CI run to compare, as for an unreported check
    (`--force` goes past it, `--check` only reports it); a branch's pull request is read from this repository only,
    and two open on one branch stop it with both numbers; `--root` must be the top of its repository (exit 2
    otherwise); git runs without an inherited `GIT_DIR` or `GIT_WORK_TREE`.
  - `boundaries.py`: a `.sh` launcher continues a line with `\` and a `.cmd` launcher with `^`, each reader
    accepting only its own; a recorded file mode is found by its exact path; a folder with a launcher's name is not
    its twin.
  - `check.py`: the changed paths are read as bytes, so a file whose name is not UTF-8 is found.
  - `journal_rollup.py`: only a regular file is read, and a named pipe is named, not waited on; the folder beside
    `facts.json` must be ignored too.
- **A temp root inside a git repository fails the `tests` stage** ([PR #467](https://github.com/HogJonny-AMZN/ai-first-template/pull/467), [#461](https://github.com/HogJonny-AMZN/ai-first-template/issues/461), finding 1), naming
  the root and the repository: a test that runs git without a `git init` of its own would find that repository.
- **Wording** ([PR #466](https://github.com/HogJonny-AMZN/ai-first-template/pull/466)): the handoff's `**Last updated:**` lead changes only with project truth
  ([#409](https://github.com/HogJonny-AMZN/ai-first-template/issues/409)); the session that opened a pull request removes its worktree and branch after the merge, never by
  force ([#411](https://github.com/HogJonny-AMZN/ai-first-template/issues/411)); read `date -u +%F` before appending to a journal file ([#315](https://github.com/HogJonny-AMZN/ai-first-template/issues/315)); `--update`'s limits are those of the
  release you are on ([#461](https://github.com/HogJonny-AMZN/ai-first-template/issues/461)); a new row for a table you keep in your own shape goes in your column order, and a
  deliberate review of an update covers only what the repository changes by hand in it ([#465](https://github.com/HogJonny-AMZN/ai-first-template/issues/465)).

**If the gate names something it passed before.** Two checks are stricter, each to catch what it already claimed:

- *The `tests` stage stops on a temp root inside a repository.* `PYTEST_DEBUG_TEMPROOT`, or the system's temp
  folder when it is unset, is in a checkout or below one. Set `PYTEST_DEBUG_TEMPROOT` to a folder outside every
  checkout, as the message says; the tests that ran there could have read that repository's git.
- *The boundary test (`tests/test_boundaries.py`, in the `tests` stage) names a launcher it read differently.* A
  `.sh` line ending in `^`, or a `.cmd` line ending in `\`, was never continued by its shell, so the launcher's
  next line is now read on its own. Use the shell's own continuation, or join the line.

**Seeds it fixed.** None.

1. **Take 0.15.3.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start
   from (*Before you start*), then sync as your CI syncs, extras included, before `make check`.
2. **If the gate names something it passed before**, follow the paragraph above.
3. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.15.3 locked`.

## 0.15.4: an AI review is asked for by tier

0.15.4 is a patch on the owner's word, though it asks six things by hand and two checks now name what they passed
before: `required_checks.py` refuses an automated-review rule, and the sync check gains the finding `module-absent`.
Each is below with what to do. A pull request earns a review tier, which `tools/review_policy.py tier` names from its
diff; the review the tier asks for is posted on the pull request and every finding remedied, whoever gave it
([the definition of done](definition-of-done.md), *Which review runs*). It adds no stage and no framework ledger
entry. A repository on 0.15.2 or older takes the earlier releases' hand steps too, by *Several releases at once*.

**What it holds.** Each arrives with the update.

- **`tools/review_policy.py`, a new tool** ([PR #500](https://github.com/HogJonny-AMZN/ai-first-template/pull/500), [#491](https://github.com/HogJonny-AMZN/ai-first-template/issues/491), [#490](https://github.com/HogJonny-AMZN/ai-first-template/issues/490)), with three commands:
  - `tier` names a pull request's review tier, `none`, `ordinary` or `significant`, from the branch against its merge
    base. It sets aside documents, tests, the lock, dependencies, a template update's managed files, and the
    template's own mirror copies; what is left is code written by hand.
  - `request <number>` asks the forge's automated review once, and only when every check has passed and none was
    asked for or given. A refusal, such as no quota, is `refused: <reason>`, exit 0.
  - `remedied <number>` checks that the pull request's *Review* names a tier and a posted review, and that every
    review thread has a reply. It does not judge the review; the merge does.
- **The definition of done says which review runs** ([PR #500](https://github.com/HogJonny-AMZN/ai-first-template/pull/500)): *When the deliberate review runs* is now *Which review
  runs*, with the tiers and items 9 and 10. The pull request template's *Review* starts with `Tier:` and `Reviewers:`
  and is never deleted; the review-and-pr, batch and deliberate-review skills, `workflow.md`, `tooling.md` and the
  compatibility matrix (a new section, *The forge's automated review*) follow. review-and-pr now says to resolve each
  handled review thread without waiting to be told, and to leave a declined or deferred one open.
- **The deliberate review's report headings start at level three** ([PR #500](https://github.com/HogJonny-AMZN/ai-first-template/pull/500)), so a report pasted under a pull
  request's `## Review` stays in that section, where `remedied` reads it.
- **`required_checks.py` refuses an automated-review rule** ([PR #500](https://github.com/HogJonny-AMZN/ai-first-template/pull/500)): an automated-review rule (the
  compatibility matrix names its type) in `.github/rulesets/default-branch.json` or in force on the default branch is `--check` exit 1, and `--apply` refuses
  before it writes anything.
- **A module switched on without its files is a sync finding** ([PR #486](https://github.com/HogJonny-AMZN/ai-first-template/pull/486), [#483](https://github.com/HogJonny-AMZN/ai-first-template/issues/483)): `module-absent`, below.
- **Take releases at most weekly**, unless one fixes what blocks the repository (*Before you start*): each update is
  a pull request, and a pull request is the unit of review cost.

**By hand, once, for each person** ([the compatibility matrix](compatibility-matrix.md), *The forge's automated
review*, says where each setting is):

1. **Turn off the forge's automatic review** in your account's settings, and your organisation's if it has one. A
   review is asked for by `review_policy.py request` now, on a `significant` pull request only.
2. **Set a budget** on the automated review's additional usage, so a month cannot run past it.
3. **Run `uv run python tools/required_checks.py --check`.** An automated-review rule in the file or on the branch is
   now exit 1: remove it from `.github/rulesets/default-branch.json`, and from the forge's ruleset by editing it there
   (a person's step, as `--apply` is). On an origin that is not github.com, `--check` refuses (exit 2, `origin is not a
   github.com remote`): read `.github/rulesets/default-branch.json` by eye instead, and leave the forge's own ruleset to
   a person, in its settings ([#579](https://github.com/HogJonny-AMZN/ai-first-template/issues/579)).

**By hand, once, for the repository.** No check finds these; each was found by a repository taking 0.15.4:

- **Its own rule for which review runs.** Search the handoff, the project extensions (`*-project.md`) and the skills'
  `project.md` files for a rule about AI review, such as the automated review first and a fresh-eyes review only as
  the fallback, perhaps written for the gap before 0.15.4. Bring it into line with the tiers, or ask the owner which
  stands, and record the answer where the rule was ([#509](https://github.com/HogJonny-AMZN/ai-first-template/issues/509)).
- **A pull request template you keep as your own.** If `framework.toml` overrides `.github/pull_request_template.md`,
  take the release's *Review* text into it: `Tier:` on the section's first line, where `remedied` reads it, the
  comment that the section is never deleted, and the checklist's `review_policy.py remedied` line.
- **The renamed heading.** *When the deliberate review runs* is now *Which review runs*. The `links` check follows a
  link to its file and not to its section, so run `git grep -n "When the deliberate review runs"` and rename what
  your own files cite, an overridden `AGENTS.md` or a `definition-of-done-project.md` among them.

**If the gate names something it passed before.** The `sync` stage is stricter in two ways:

- *`module-absent` on `framework.toml`.* A module is `on` in `framework.toml`, the manifest gives it at least one rule
  that is not project-owned, and no file in the lock is classified to it by the first manifest rule that matches. It
  was switched on and never installed. Install it by *Turning a module on*, or set it off. A module whose rules are
  all project-owned is not checked, and neither is any module when the lock holds no `framework-manifest.toml`.
- *`unreadable` on `framework-manifest.toml`.* The locked manifest cannot be read as a manifest, so no module was
  checked. It is a managed file: restore the release's copy (take the update again). When another finding for it
  is already given, or an override accepts its deletion, this one is not added.

**Seeds it fixed.** An update never rewrites a seed, so these reach you only if you port them:

- `Docs/glossary.md`: two new rows in the *Process* table, *Review tier* and *Posted and remedied*, and new text for
  *Deliberate review* and *Significant increment*, from the release's copy under `payload/` at the tag `v0.15.4`.
- `Docs/README.md`: its *Finishing an increment* row says the definition of done gives *which review runs*, where it
  said when the deliberate review runs.

1. **Take 0.15.4.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start
   from (*Before you start*), then sync as your CI syncs, extras included, before `make check`.
2. **Do the steps by hand** above: three once for each person, and three once for the repository.
3. **If the gate names something it passed before**, follow the paragraph above.
4. **Port the seeds** above if you keep them as the template does.
5. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.15.4 locked`.

## 0.15.5: the findings from taking 0.15.3 and 0.15.4, and two modules retired

0.15.5 is a patch on the owner's word: it fixes what repositories found taking 0.15.3 and 0.15.4, and retires the
`lanes` and `branch-ownership` modules, which never had files. No check is stricter, so the gate names nothing it
passed before; it adds no stage, no finding name and no framework ledger entry. It asks one thing by hand, after the
update has merged, and has one seed to port. A repository on 0.15.3 or older takes the earlier releases' hand steps
too, by *Several releases at once*.

**What it holds.** Each arrives with the update.

- **A redirected update report is UTF-8** ([PR #502](https://github.com/HogJonny-AMZN/ai-first-template/pull/502), [#489](https://github.com/HogJonny-AMZN/ai-first-template/issues/489)): `framework_sync.py` writes UTF-8 when its output is
  not a terminal, so `--update > report.txt` on Windows keeps a `·`; a terminal keeps its own encoding, and
  `PYTHONIOENCODING` wins when set. This guide's *Before you start* says what to do with an edited managed file
  already on the default branch, and 0.15.0's step 2 which day its journal lines are dated.
- **The commits job reads the description when it runs** ([PR #503](https://github.com/HogJonny-AMZN/ai-first-template/pull/503), [#489](https://github.com/HogJonny-AMZN/ai-first-template/issues/489)), so a corrected description
  clears a re-run of the failed job; where the forge cannot be read it warns and checks the event's copy. `ci.md`
  says so. The workflow is a seed: port it (below).
- **A fork's take of a release is the release's** ([PR #506](https://github.com/HogJonny-AMZN/ai-first-template/pull/506), [#505](https://github.com/HogJonny-AMZN/ai-first-template/issues/505)): `review_policy.py tier` sets aside a file whose
  bytes are a release's that the branch takes, or that a release removes, when the release's commit is reached
  through a merge and not written on the branch. The definition of done's `none` row says so.
- **The checklist stays and is read again** ([PR #506](https://github.com/HogJonny-AMZN/ai-first-template/pull/506), [#504](https://github.com/HogJonny-AMZN/ai-first-template/issues/504)): the pull request template says its checklist is never
  deleted, a box is ticked only against the head commit, and the boxes are read again after a push; review-and-pr
  step 6 follows, and leaves a refuted or deferred finding's thread open for the person who merges
  ([#471](https://github.com/HogJonny-AMZN/ai-first-template/issues/471)).
- **`init new` names the launchers' executable bit** ([PR #506](https://github.com/HogJonny-AMZN/ai-first-template/pull/506), [#474](https://github.com/HogJonny-AMZN/ai-first-template/issues/474)): its closing steps add
  `git add --chmod=+x -- "launchers/*.sh"` when there are launchers, since Windows records no executable bit.
- **A journal entry's By line needs no Agent part** ([PR #507](https://github.com/HogJonny-AMZN/ai-first-template/pull/507), [#479](https://github.com/HogJonny-AMZN/ai-first-template/issues/479)): `**By:** @login` alone is
  accepted when a person wrote the entry, and a refused By line is named by its faulty part. `journal.md` follows.
- **`lanes` and `branch-ownership` are retired** ([PR #508](https://github.com/HogJonny-AMZN/ai-first-template/pull/508), [#484](https://github.com/HogJonny-AMZN/ai-first-template/issues/484)): neither is offered or checked as a
  module, and `framework.toml` still accepts either line, in any module state, so nothing has to change on the day of
  the update. Coordinating parallel work is designed afresh as work streams
  ([#480](https://github.com/HogJonny-AMZN/ai-first-template/issues/480)).
- **Wording, from repositories' updates** ([#509](https://github.com/HogJonny-AMZN/ai-first-template/issues/509), and the template findings of three updates to 0.15.4): 0.15.3's
  note on the empty `local-review` folders covers a repository whose own tool is older than 0.15.3; 0.15.4 gains
  three steps by hand for the repository (its own rule on which review runs, a pull request template it keeps as
  its own, and its own files citing the renamed heading); *With `--update`* says to write a second session file
  when the day's is open on another branch.

**By hand, once, after the update has merged: delete the two retired lines.** Remove `lanes = ...` and
`branch-ownership = ...` from `[modules]` in `framework.toml`, in a later pull request. Not before: `--update` plans
with the code of the release you are on, and before 0.15.5 that code requires both lines, as does every branch that
has not yet merged the update. Leaving them costs nothing; the line is accepted and ignored.

**If the gate names something it passed before.** It should not: no check is stricter. If one does, it is a fault
of the release; open an issue with the finding.

**Seeds it fixed.** An update never rewrites a seed, so these reach you only if you port them:

- `.github/workflows/ci.yml`: in the `commits` job, a `permissions:` block (`contents: read`, `pull-requests: read`);
  a new step before *Commit messages*, *Read the description*, which reads the body from
  `$GITHUB_API_URL/repos/$GITHUB_REPOSITORY/pulls/$PR_NUMBER` into `$RUNNER_TEMP/pr-body.md`, falling back to the
  event's copy with a `::warning::`; and *Commit messages* loses its `PR_BODY` and the `printf` that wrote the file.
  Take the job from the release's copy under `payload/` at the tag `v0.15.5`.
- `framework.toml`: the two retired lines, by the step above.

1. **Take 0.15.5.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start
   from (*Before you start*), then sync as your CI syncs, extras included, before `make check`.
2. **Port the workflow** above if you keep it as the template does.
3. **Check it.** `make check` passes, and `--upstream` says `lock is current: 0.15.5 locked`.
4. **After it merges**, delete the two retired lines in a later pull request.

## 0.16.0: tickets take the pipeline's best, work streams, and the findings from taking 0.15.x

0.16.0 is a minor. A ticket gains a status, dependencies, acceptance criteria, a proof, an activity log, children and
lines a module declares; a pull request moves its ticket and answers its questions in CI; the board page says what
waits on whom; a pre-push guard and harness denies refuse a push to the default branch and an agent's merge or
force-push; `make doctor` says whether a machine is ready
([the design](https://github.com/HogJonny-AMZN/ai-first-template/blob/main/Docs/design/2026-12-06-tickets-take-the-pipeline-s-best.md),
[PR #528](https://github.com/HogJonny-AMZN/ai-first-template/pull/528)). Work streams follow the work, not only the
person: a ticket in flight says where it stopped, `make streams` shows each holder's stream and writes a page, and the
skill `pick-up-where-it-stopped` opens a session
([#480](https://github.com/HogJonny-AMZN/ai-first-template/issues/480),
[PR #527](https://github.com/HogJonny-AMZN/ai-first-template/pull/527)). It also fixes what repositories found taking
0.15.x. It adds no stage, nine docs-check finding names (`ticket-status`, `ticket-depends`, `ticket-criteria`,
`ticket-proof`, `ticket-question`, `ticket-log`, `ticket-parent`, `ticket-field`, `ticket-stopped`), a docs-check
warning (`journal-midnight`), a sync finding (`merge-policy-off`), an adapters finding (`permissions`), three hooks
findings (`lfs-pre-push-missing`, `lfs-hooks-missing`, `pre-push-replaced`), and framework ledger entries 59 to 61. It
asks several things by hand, and **one of them, the workflow, turns the gate red until it is done** (step 2). A
repository on 0.15.4 or older takes the earlier releases' hand steps too, by *Several releases at once*.

**Your gate names something it did not before**, in four places:

- **The managed tests read your workflow.** `tests/test_tooling.py` holds the `commits` job's description read
  (`jq -er ...`) and `persist-credentials: false` on every checkout of the jobs the template seeds (`changed`,
  `check`, `commits`, where you have them). Until the workflow is ported (step 2) three of its tests fail, five cases
  in all: `test_the_workflow_checks_every_commit_of_a_pull_request`,
  `test_every_checkout_leaves_no_token_in_git_config[ci.yml]` and the three cases of
  `test_the_description_is_the_forges_and_the_events_copy_only_where_the_forge_cannot_be_read`. A job of your own is
  not read.
- **A managed test reads your board README.** Where the board is a directory of ticket files,
  `tests/test_check_docs.py::test_the_board_readme_s_example_ticket_passes_where_it_stopped` fails until the board
  README's example ticket is ported (step 4).
- **The `adapters` stage names `permissions`** for each enabled harness that takes permission rules until
  `make adapters` writes its denies (step 1 runs it).
- **CI's `commits` job reads the description's Board line and its open questions.** Where the board is a directory
  of ticket files, every pull request description needs a `**Board:**` line naming the tickets it works on (a link to
  the ticket file, or its id in backticks), each changed by the branch, its `State` or its progress, or
  `none (reason)`. **Where the board is a page kept by hand** (no ticket files under the board folder at either end
  of the branch), the Board line's value is taken as written: any words, a link or `none (reason)`; an empty value,
  a bare `none` or an empty list item is still refused. Each `Q<n> (@login):` needs its `A<n> (@login):`. A pull
  request a bot in `BOTS` opened needs no Board line.

And it **warns**, without failing:

- a ticket written before ticket statuses whose `State` opens with free text. It passes in 0.16.0 and becomes a
  finding in a later minor
  ([the ticket](https://github.com/HogJonny-AMZN/ai-first-template/blob/main/Docs/plan/board/2026-12-13-a-free-text-ticket-state-becomes-a-finding.md)).
  The ordinary run prints one line with the count; `uv run python tools/check_docs.py --ticket-status-list` lists
  each, with the status to write. Only a ticket in a board section other than the gate's, with a `State`, no ticket
  status, and none of the new lines or sections is warned of; one that has any new line or section (*Where it
  stopped* among them) is held by the rules at once.
- `journal-midnight`: a commit on the branch that adds a new section to a journal file dated before the commit's
  UTC day (a session that crossed midnight UTC and kept writing to the day before). Close the old file with its
  `**Continued in:**` line and write on in the new day's file.
- `tools/review_policy.py tier`, read at the checkout's own head, says on standard error how many paths the working
  tree holds that are not committed: the answer covers commits only
  ([#545](https://github.com/HogJonny-AMZN/ai-first-template/issues/545)). The answer and the exit code are unchanged.

**What else it holds.** Each arrives with the update unless it says otherwise; the steps below give the hand work.

- **Tickets** ([PR #528](https://github.com/HogJonny-AMZN/ai-first-template/pull/528)): `State` opens with a
  **ticket status** from a fixed list (Draft, Ready, In progress, In review, Changes requested, Blocked, Landed,
  Closed, Dropped); `Kind`, `Parent`, `Depends on`, `Pull request`, `Proof`, `Rules`, `Tests` and `Question` lines; the
  `## Acceptance criteria` and append-only `## Activity log` sections; child tickets in a folder named for the parent;
  lines a module declares as `[[ticket_field]]` in `framework.toml`. Every rule reads only a line that exists, so a
  ticket written before stays valid. The board README's seed says how (*Seeds it fixed*). The activity log accepts the
  default branch's lines merged in among the branch's by day and time, each base line kept as it was
  ([#478](https://github.com/HogJonny-AMZN/ai-first-template/issues/478)).
- **The board page** opens with a warnings block for a ticket it cannot render and with each person's inbox, *Waiting
  on you*; *Now* has a column per ticket status.
- **A merge policy**, `[[merge_policy]]` in `framework.toml`, is the one way an agent may merge;
  `uv run python tools/framework_config.py merge-policy` prints it. A policy naming a template module that is off is
  `merge-policy-off`; one naming a retired module is refused.
- **The pre-push guard**, `.githooks/pre-push` running `tools/check_push.py`, refuses a push that updates or deletes
  the default branch, unless `ALLOW_DEFAULT_PUSH=1` is set for that command; the push that creates it goes. Where
  `.gitattributes` uses Git LFS it hands the push to `git lfs pre-push`.
- **Harness denies**: `make adapters` adds to an enabled harness's settings file a deny for an agent's `gh pr merge`
  (left out while the merge policy lets that harness's agent merge) and for a force-push. A guard against a slip,
  not a lock.
- **`make doctor`** (`tools/doctor.py`) says whether this machine is ready: git, `uv` at the floor, the forge's CLI,
  the hooks, the enabled harnesses' commands, and any `[[doctor_check]]` a module declares. It changes nothing.
- **`init new` enables the harnesses whose command answers** `--version` on the machine that makes the repository,
  and keeps the payload's list when none does
  ([#476](https://github.com/HogJonny-AMZN/ai-first-template/issues/476)). A harness left out gets no adapter
  and no skills mirror; its settings file stays, so enabling it later in `framework.toml` and running
  `make adapters` is enough. **In a repository that already exists**, a payload harness its `framework.toml` does not
  enable has its adapter and skills mirror dropped from `framework.lock` on this update; the files stay on disk, for
  you to delete or to keep by enabling the harness again (step 8).
- **The pull request template** (managed) gains `**Review round:**` and `**Person time (minutes):**`; the
  `review-and-pr` skill sends the work to a person after a third failed round; `deliberate-review` ends its report
  with `Review result: PASS` or `FAIL`.
- **The definition of done** says a pull request's records are written as they read after its merge, never "being
  taken" or "on the branch"; a dated field (a ticket's Landed activity-log line, a plan's Accepted day) is written
  after the merge, from the merge time, all together in one records-only pull request
  ([#435](https://github.com/HogJonny-AMZN/ai-first-template/issues/435)).
- **Work streams** ([PR #527](https://github.com/HogJonny-AMZN/ai-first-template/pull/527)): a ticket in flight carries
  `## Where it stopped` (`Line`, `Half-built`, `Next`), held by `ticket-stopped` from the day in
  `checks.stream_rules_from`; `make streams` (`tools/render_streams.py`) prints each holder's stream from git and
  writes `Docs/plan/STREAMS.html`, git-ignored; `--brief` is the session-start line; `[streams] stalled_days`
  (default 2) says when a ticket is stalled. `journal-intent` keys on a session file's `Board:` tickets. The skill
  `pick-up-where-it-stopped` is in `AGENTS.md`'s *Read first*.
- **A timed-out command ends with every process under it.** The tools that run git or gh with a time limit start each
  command through `tools/process_tree.py`, which on Windows puts it in a job object and ends the job: a walk of the
  tree by parent missed a grandchild whose parent had exited and one started a moment before
  ([#520](https://github.com/HogJonny-AMZN/ai-first-template/issues/520)). `make doctor`'s commands keep their time
  limit the same way.
- **Fixes from taking 0.15.x**: the commits job's description read falls back on an answer with no `body` field,
  and no checkout keeps the job's token (#523, #518, #542; the workflow is a seed: step 2); `remedied` reads a tier in
  bold (#515); two encoding tests clear `PYTHONIOENCODING` (#517); *Before you start* gives a worktree command
  `--update` accepts (#526); `make hooks` chains git-lfs's hooks (#519); `is_link` sees a junction on Python 3.11
  (#543); the gate's tree print sees a second edit inside a dirty submodule (#470); the streams page links only a
  ticket copy on the default branch (#536); `init new`'s last step says `--apply` needs github.com (#473); two
  flaky tests settled (#546, #545).
- **Framework ledger entries 59 to 61**: a test that code fails, satisfied by a skip; a file written by a relative
  path from PowerShell lands in another checkout; a resource hold confirmed to another session, forgotten before its
  release.

**Seeds it fixed.** Each is project-owned, so the update leaves it alone: port it by hand from the release's copy under
`payload/` at the tag `v0.16.0`, or pass over one that does not apply.

- `.github/workflows/ci.yml` ([#523](https://github.com/HogJonny-AMZN/ai-first-template/issues/523),
  [#542](https://github.com/HogJonny-AMZN/ai-first-template/issues/542)): in *Read the description*, the `jq` filter
  becomes `jq -er 'if type == "object" and has("body") then (.body // "") else error("no body field") end'`; and
  every `actions/checkout` step of the `changed`, `check` and `commits` jobs gains `persist-credentials: false` under
  `with:` (the `changed` job's checkout has no `with:` yet: add one). The comment above *Read the description* now
  names the Board line and the open questions beside the attribution rule. The `commits` job's own comment, which
  names a *Records only* step, is unchanged: where your workflow has no such step, keep your own. The test job's
  `timeout-minutes` becomes 25: the template's tests alone take about 15 minutes on Windows, so at 15 GitHub
  cancels the job mid-run ("exceeded the maximum execution time of 15m0s"), and pytest reports a `KeyboardInterrupt`.
  Step 2.
- `.gitattributes`: `.githooks/pre-push     text eol=lf`, beside the other two hooks' lines, so a Windows checkout
  keeps the hook runnable.
- `Makefile`: a `streams` target, `uv run python tools/render_streams.py --page`, and a `doctor` target,
  `uv run python tools/doctor.py`, each in `.PHONY` with its `help` line.
- `.gitignore`: `Docs/plan/STREAMS.html`, beside `Docs/plan/BOARD.md`.
- `Docs/plan/board/README.md`, where the board is a directory of ticket files: copy *The ticket status*, *Depends on,
  Waits on*, *Landing a ticket in the new form*, *The activity log*, *Where it stopped*, *Handing a ticket over*, *A
  parent and its children* and *Lines a module declares*, and the example ticket's new lines and sections.
- `Docs/glossary.md`, 23 rows: **Ticket status**, **Depends on**, **Acceptance criteria**, **Proof**, **Child ticket**,
  **Activity log**, **Ticket field**, **Work stream**, **Holder**, **Lane**, **Ticket in flight**, **Where it stopped**,
  **Stalled**, **Streams page**, **Inbox**, **Merge policy**, **Review round**, **Review result line**, **Person time**,
  **Open question**, **Harness deny**, **Doctor** and **Pre-push guard**; and **Board page** says what the page now
  opens with. Copy each from the release's `payload/Docs/glossary.md`: the standards that arrive with the update use
  each word. A glossary with more columns than the payload's adapts each row to its own, and the **Board page** change
  applies where the board is rendered from ticket files
  ([#590](https://github.com/HogJonny-AMZN/ai-first-template/issues/590)). Where a seeded word overlaps a term of your
  own (**Inbox** beside a domain's *Inbox event*, say), port the word and add a clause to whichever row a reader could
  mistake ([#579](https://github.com/HogJonny-AMZN/ai-first-template/issues/579)).
- `Docs/handoffs/CURRENT.md`: *In flight* becomes "`make streams` lists the work in flight, who holds it and where it
  stopped."; the paragraph on session truth gains "What is mid-build on a ticket is on the ticket, in its *Where it
  stopped*." Both are true only where the board is a directory of ticket files
  ([#589](https://github.com/HogJonny-AMZN/ai-first-template/issues/589)): with a board kept by hand `make streams`
  lists nothing, so pass over both. A handoff with no *In flight* section puts the first in its session-truth paragraph
  with the second, as one short sentence ([#573](https://github.com/HogJonny-AMZN/ai-first-template/issues/573)); a
  handoff at its line limit (`checks.handoff_max_lines`) trims a line to make room. The day-0 checklist's step 3 names
  the pre-push guard and `make doctor`; a repository past day 0 passes over it.
- `README.md`: one clause, "`make doctor` says what this machine still lacks". Optional.
- An enabled harness's settings file: not by hand. `make adapters` (step 1) writes the denies.

1. **Take 0.16.0.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start from
   (*Before you start*), then sync as your CI syncs, extras included, then `make adapters` (the update does not run it).
   Do this before step 3: the tools of the release you are on (0.15.5's, or an older one's when you take several at
   once) do not know the new key. Write the session's journal entry (*With `--update`*) before `make check`: until it
   exists, `make check` stops at `journal-branch`, before the tests that name what steps 2 and 4 repair.
2. **Port the workflow** above, in the same pull request: the five workflow test cases fail until it is done.
3. **State the streams' day.** Under `[checks]` in `framework.toml`, add one line, and commit it after the update's
   own commit, with the journal entry and the repairs of steps 1, 2 and 4 (the settings file `make adapters` wrote,
   the workflow, the seeds):

   ```toml
   [checks]
   journal_rules_from = "2026-12-10"
   stream_rules_from = "<the day after this update's commit, UTC>"   # a quoted day, or "off"
   ```

   From that day a ticket in flight (In progress, Changes requested, In review or Blocked) whose newest
   activity-log line is dated that day or later needs its `## Where it stopped` section; a gate, a parent and a
   ticket with no dated log line are not held. Write `"off"` to keep the rule silent. The update that brings the next
   release adds the line where it is missing.
4. **Port the seeds** above that apply: the Makefile, `.gitignore`, `.gitattributes`, the board README, the glossary
   and the handoff. Where the board is a directory of ticket files, the board README is not optional: the gate fails
   until its example ticket is ported.
5. **Run `make hooks` once in each clone and worktree**, after the update merges: it makes the new pre-push guard
   executable and, where Git LFS is used, writes git-lfs's other three hooks and names them in the clone's
   `info/exclude`. Do not commit those stubs. In the clone that builds the update, run it on the update's branch as
   soon as the update is checked out: what it writes is the clone's own, not the branch's, and until it has run
   there `make doctor` names `lfs-hooks-missing` and the commit hook prints it as a note
   ([#567](https://github.com/HogJonny-AMZN/ai-first-template/issues/567)). Every other clone and worktree runs it
   after the update merges. `make hooks-check` then names `lfs-pre-push-missing`,
   `lfs-hooks-missing` or `pre-push-replaced` with its reason. A `pre-push` you merged by hand that runs
   `git lfs pre-push "$1" "$2"` is read as missing: restore the template's, which runs it for you.
6. **If an agent of yours merges**, declare it as a `[[merge_policy]]` table (the glossary's **Merge policy**); until
   then the harness deny refuses its `gh pr merge`.
7. **Give your old tickets a ticket status** (`check_docs.py --ticket-status-list`), in this pull request or soon
   after: they pass in 0.16.0 and become a finding in a later minor. A ticket that gains `## Where it stopped` is in
   the new form from that commit: give it its status and the lines its status needs in the same commit.
8. **If you do not use a payload harness**, check that your `framework.toml` leaves it out: this update stops
   tracking its adapter and skills mirror (the report lists them under *Left in place, no longer locked*). Delete
   them, or enable the harness again: the `adapters` stage refuses an adapter of a harness that is not enabled, before
   this update and after it.
9. **A fork that designed work streams of its own** replaces that design and its ADR with the template's.
10. **Check it.** `make check` passes, `make doctor` has no FAIL, `--upstream` says `lock is current: 0.16.0 locked`
    (once the `v0.16.0` tag exists; before it, `lock is ahead`), and `make streams` prints your streams.

**Stated limits.**
- The guard and the denies match the command as written; `--no-verify` skips the guard.
- `make hooks` uses `git rev-parse --path-format=absolute`, which needs git 2.31 or later.
- A `pre-push` merged by hand with git-lfs's is read as missing (step 5).
- The commits check reads the base and the head's history: in a shallow clone, or a branch with no history shared
  with its base, it cannot run (exit 2) and says why; CI's checkout fetches the whole history.
- A link in the board folder with a ticket's name counts by its name: one that leads to a folder or to nothing makes
  the board "ticket files" to the commits check and not to the docs check.
- `journal-midnight` does not see a commit that adds one section and removes another. It reads a file moved in from
  outside the journal folder, or one git's rename detection does not pair, as new; and since it dates a commit by its
  committer date, an amend, rebase or cherry-pick after midnight UTC warns of the sections it re-dates.
- `make streams` reads `origin`'s default branch: in a clone with no `origin` it cannot run (exit 2) and says so.

## 0.16.1: the findings from taking 0.16.0, and a faster managed suite

0.16.1 is a patch on the owner's word: it fixes what repositories found taking 0.16.0, makes the managed tests start
fewer processes and skip more of what the release already proved, has CI say how much of a leg's time limit it
used, and says how to set up a machine for a clone, with a skill an agent follows. No check is stricter, so the gate names nothing it passed before; it adds no stage and no finding name, and one
framework ledger entry, 62. It asks nothing by hand, and has six seeds to port. A repository on 0.15.5 or older
takes 0.16.0's hand steps too, by *Several releases at once*.

**What it holds.** Each arrives with the update.

- **The managed tests start fewer processes** ([PR #557](https://github.com/HogJonny-AMZN/ai-first-template/pull/557)): each git repository a test needs is built once and copied,
  about a third fewer processes, which costs most on Windows.
- **Nineteen more test files say the release proved them** ([PR #563](https://github.com/HogJonny-AMZN/ai-first-template/pull/563), [PR #564](https://github.com/HogJonny-AMZN/ai-first-template/pull/564)), so they are skipped where their
  tools and files are the locked release's. `testing.md` says which files may: a list, `SAY_PROVEN` in
  `tests/test_pins.py`, held by a test. A made repository's own Windows leg runs them all (`FRAMEWORK_TESTS=all`);
  the marks shorten local gates.
- **`tools/leg_time.py`, a new tool** ([PR #562](https://github.com/HogJonny-AMZN/ai-first-template/pull/562)): it says how much of a CI leg's `timeout-minutes` the leg
  used, as a warning from 80% of it, and never fails the leg. `ci.md` says how; the workflow steps that run it are
  a seed (below).
- **`remedied` and `request` work on a GitHub Enterprise origin** ([#565](https://github.com/HogJonny-AMZN/ai-first-template/issues/565), [PR #569](https://github.com/HogJonny-AMZN/ai-first-template/pull/569)): `review_policy.py`
  passes the origin's own host to `gh`, and a host with no automated reviewer is could-not-tell (exit 2), never a
  pass. `required_checks.py` gains `parse_forge_remote`; its `--apply` still refuses any host but github.com.
- **`tier` sets aside what `make adapters` writes** ([#531](https://github.com/HogJonny-AMZN/ai-first-template/issues/531), [PR #569](https://github.com/HogJonny-AMZN/ai-first-template/pull/569)): a skills mirror equal to its source, and
  the entries it generates in a harness's settings; a generated entry removed still counts. A version line is set
  aside only when it is its file's only change ([#553](https://github.com/HogJonny-AMZN/ai-first-template/issues/553)). The definition of done's `none` row says both.
- **The checkout tests see a forge's mirror of the checkout action** ([#566](https://github.com/HogJonny-AMZN/ai-first-template/issues/566), [PR #569](https://github.com/HogJonny-AMZN/ai-first-template/pull/569)), such as
  `<owner>/checkout@`, where they knew only `actions/checkout@`.
- **A Windows wait that gives up says what the process still listed is** ([#475](https://github.com/HogJonny-AMZN/ai-first-template/issues/475), [PR #572](https://github.com/HogJonny-AMZN/ai-first-template/pull/572)): running, exited
  after the wait, or a reused id, by a new managed helper, `tests/process_watch.py`. It diagnoses; it does not
  retry, and #475 stays open until a failure is read.
- **On Windows, a write `init` makes is tried again while the file is held** ([#475](https://github.com/HogJonny-AMZN/ai-first-template/issues/475)'s part 1,
  [PR #582](https://github.com/HogJonny-AMZN/ai-first-template/pull/582)): `write_atomic`, which `--update` and `init adopt` use too, tries a rename refused
  with `PermissionError` up to five times in under a second, whether the new file or the one it replaces is held;
  a likely cause is an indexer or an antivirus scan holding it for a moment. A lasting refusal, such as a read-only
  file, now takes that second before the same error. Off Windows, for any other error, and for a file written only if
  it is new, the first refusal is raised as before. The other tools' own writes are not tried again.
- **A write that fails says why** ([#585](https://github.com/HogJonny-AMZN/ai-first-template/issues/585)): when `write_atomic`'s
  rename failed over a read-only file, removing its temporary file failed too on Windows, and that second error
  hid the first and left an `.init-tmp` behind. After a failed write the temporary file is removed whatever its
  mode, and a removal that still fails (the file held) is a warning, never the error raised. After a write that
  succeeded, a temporary file that cannot be removed still fails the write, as before, and `--update`'s rollback
  removes it.
- **`--update`'s rollback removes a new file whose write failed after it was in place**
  ([#588](https://github.com/HogJonny-AMZN/ai-first-template/issues/588)): such a file, a seed most likely, was left
  behind while the rollback said `nothing left behind`. `write_atomic` now raises `PublishedError`, an `OSError`,
  for that one failure, and the rollback removes such a file only then: a file someone made at that path meanwhile
  is left as it is.
- **A board kept as one page no longer fails a managed test**
  ([#591](https://github.com/HogJonny-AMZN/ai-first-template/issues/591)):
  `tests/test_check_docs.py::test_the_board_readme_s_example_ticket_passes_where_it_stopped` read the board folder's
  README with no guard, so it failed where there is no `Docs/plan/board/` folder, though 0.16.0's notes said it bit
  only where the board is ticket files. It is now skipped there, with its reason shown. If you marked it to be
  skipped or expected to fail meanwhile, remove the mark with this update: a strict `xfail` will not fail to remind
  you, because pytest reports the test as skipped once it skips.
- **A machine is set up from one page** ([PR #593](https://github.com/HogJonny-AMZN/ai-first-template/pull/593)): `tooling.md` gains *Set up this machine*, from
  installing `uv` to a doctor that exits 0 and the venv seen active, and a new skill, `set-up-this-machine`,
  is that page as an agent's procedure. `AGENTS.md` gains a paragraph: in a session a person opened, where a
  `uv` command is not found or the root has no `.venv`, the agent follows the skill before other work. The
  glossary's row and the README's quick start are seeds (below).
- **Framework ledger entry 62, *A mutation that a narrower output rounds away*** ([#555](https://github.com/HogJonny-AMZN/ai-first-template/issues/555), [PR #572](https://github.com/HogJonny-AMZN/ai-first-template/pull/572)), with its
  trigger row.
- **Wording** ([#567](https://github.com/HogJonny-AMZN/ai-first-template/issues/567), [PR #569](https://github.com/HogJonny-AMZN/ai-first-template/pull/569)): 0.16.0's step 5 says `make hooks` may run on the update's own
  branch as soon as it is checked out, and that `make doctor` names `lfs-hooks-missing` until it has.

**If the gate names something it passed before.** It should not: no check is stricter. If one does, it is a fault
of the release; open an issue with the finding.

**Seeds it fixed.** An update never rewrites a seed, so these reach you only if you port them:

- `.github/workflows/ci.yml`: in the `check` job, a first step, *Start the clock* (`shell: bash`, writing
  `LEG_STARTED=$(date +%s)` to `$GITHUB_ENV`), and a last, *Time against the limit*
  (`if: ${{ !cancelled() }}`, running `uv run --no-sync python tools/leg_time.py --limit-minutes 25`). The number
  is the job's `timeout-minutes`: if yours is not 25, write yours, and change the two together from then on. Take
  the steps from the release's copy under `payload/` at the tag `v0.16.1`.
- `apps/your-project-name/pyproject.toml` and `packages/python/your-project-name-core/pyproject.toml`, under
  your own names: the build backend's pin is `uv_build>=0.13.14,<0.14`.
- `pyproject.toml` and `uv.lock`: `ruff>=0.17.7`; run `uv lock` after changing the first.
- `Docs/plan/board/<the day the repository was made>-first-idea.md` ([#584](https://github.com/HogJonny-AMZN/ai-first-template/issues/584)), the example Icebox
  ticket, if you still have it: its `State` now reads `Draft: an example, proposed and not approved` (or write
  `Dropped`, as its text says, once the board has a real ticket). It opened with `Iceboxed`, which is not a ticket status, from before 0.16.0, so
  every repository that kept it has had the `ticket-status` warning for it since 0.16.0; `uv run python tools/check_docs.py
  --ticket-status-list` lists every ticket still in free text.
- `Docs/glossary.md` ([PR #593](https://github.com/HogJonny-AMZN/ai-first-template/pull/593)): a row, **Machine setup**, beside **Doctor**. Take it from the
  release's copy under `payload/` at the tag `v0.16.1`.
- `README.md` ([PR #593](https://github.com/HogJonny-AMZN/ai-first-template/pull/593)): a *Quick start* in place of the paragraph that pointed at `tooling.md`'s
  *What a machine needs*, linking *Set up this machine*. Port it if your README still has that paragraph.

1. **Take 0.16.1.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start
   from (*Before you start*).
2. **Port the seeds** above if you keep them as the template does, then sync as your CI syncs, extras included:
   the `ruff` seed changes the lock.
3. **Check it.** Commit the branch's journal entry with the seeds you ported, as `--update`'s closing lines say
   ("commit the entry with your repairs"); until then the `docs` stage names `journal-branch`. Then `make check` passes, and `--upstream` says `lock is current: 0.16.1 locked` (once
   the `v0.16.1` tag exists; before it, `lock is ahead`).

## 0.17.0: lanes, their handoffs and their journal line, and the findings from taking 0.16.x

0.17.0 is a minor. A person who runs several agent sessions at once gives each a **lane**, a name on their roster
row, and each lane keeps its own handoff and its own journal files, so two sessions never write one file
([the design](https://github.com/HogJonny-AMZN/ai-first-template/blob/main/Docs/design/2026-12-15-lanes-work-like-developers.md),
[the spec](https://github.com/HogJonny-AMZN/ai-first-template/blob/main/Docs/superpowers/specs/lanes-work-like-developers.md)).
It adds no stage and one docs-check finding name, `lane-handoff`. A repository whose roster rows declare no lanes, and
whose session files have no `**Lane:**` line, sees no check stricter than before. It also fixes what repositories
found taking 0.16.0 and 0.16.1: wording, two tools that now say more, and seeds that named the template's own
issues. It adds no framework ledger entry. It asks little by hand (below). A repository on 0.16.0 or older takes
the earlier releases' hand steps too, by *Several releases at once*.

**What it holds.** Each arrives with the update unless it says otherwise.

- **The roster** ([journal.md](journal.md), *The roster* and *Lanes*): a `[[people]]` row may carry `lanes` and
  `retired_lanes`, lists of lane names (1 to 24 lower-case letters, digits or single hyphens, neither first nor last;
  not `none`, nor a name Windows reserves), each lane on one list of its row once. `tools/framework_config.py`
  refuses a row that breaks this, naming it.
- **Lane handoffs**: `Docs/handoffs/people/<login>.<lane>.md`, beside `people/<login>.md`. The `handoff` finding
  holds each to the line limit and a real `Last updated` day, and names one whose lane is on no list of its login's
  row, or that has no roster. `journal-day` holds it to its lane's own files, as it holds a per-login handoff to the
  bare login's; a retired lane's is not held.
- **The `Lane` line** in a session file's header, after `**Status:**`, says which lane the session works.
  `journal-author` reads it from the key's day (below); left out, the session is the bare login.
- **The open-`Outcome` key**: `journal-intent` reads an open outcome against later files of the same login and the
  same lane. A file with no `Lane` line keys as before, so a repository with none sees no change.
- **`lane-handoff`**, a new finding, from the key's day: each live lane's handoff is rewritten the day the lane
  works. Once a row declares a lane, live or retired, its login's own `people/<login>.md` is held the same way, to
  the sessions with no `Lane` line. A row with no lanes is not held.
- **`AGENTS.md`**, *Read first*, step 1: *Know your lane*, then the lane's handoff before the login's.
- **The definition of done**, `journal.md` and `workflow.md` say each of the above.
- **`--upstream` counts added and removed files apart** ([PR #605](https://github.com/HogJonny-AMZN/ai-first-template/pull/605)): `lock is behind: 0.16.1 locked, 0.17.0
  current, N managed file(s) changed, M added, K removed`, the words `--update` uses, where it gave one number
  for all three. A file the repository overrides is still counted, though `--update` keeps it out.
- **A pytest stage that wrote no result says so** ([#579](https://github.com/HogJonny-AMZN/ai-first-template/issues/579)'s fourth item, [PR #604](https://github.com/HogJonny-AMZN/ai-first-template/pull/604)): `check.py` gives each
  pytest stage `--junit-xml` beside its `--basetemp`, and when the stage fails and wrote no result, the gate adds
  `pytest wrote no result: it stopped before its session finished, so the output above may name no test`, with
  what to do. A usage error (exit 4) is not marked.
- **The ticket-status warning** ([#574](https://github.com/HogJonny-AMZN/ai-first-template/issues/574), [PR #598](https://github.com/HogJonny-AMZN/ai-first-template/pull/598)): a *Now* ticket's suggested status reads `In progress`
  here (the Now section's default; `Ready` if nobody has started it). A ticket's free-text `State` still passes,
  and the warning no longer names a release it fails from: a release that makes it fail says so in its notes.
- **What the handoff holds** ([#580](https://github.com/HogJonny-AMZN/ai-first-template/issues/580), [PR #602](https://github.com/HogJonny-AMZN/ai-first-template/pull/602)): `workflow.md` gains it, after its records table: what
  each section of `CURRENT.md` holds, and three habits that keep it a snapshot (an entry shrinks when its ticket
  lands, a sweep before each edit, a third of the line limit kept free). The seeded handoff points at it (below).
- **A skill's extension is read first** ([#586](https://github.com/HogJonny-AMZN/ai-first-template/issues/586), [PR #602](https://github.com/HogJonny-AMZN/ai-first-template/pull/602)): each of the eleven skills says that when its
  `project.md` is there, it is read before the skill is followed.
- **Wording, corrected in place** ([#573](https://github.com/HogJonny-AMZN/ai-first-template/issues/573), [#589](https://github.com/HogJonny-AMZN/ai-first-template/issues/589), [#590](https://github.com/HogJonny-AMZN/ai-first-template/issues/590), [#579](https://github.com/HogJonny-AMZN/ai-first-template/issues/579)'s items 1 to 3, [PR #598](https://github.com/HogJonny-AMZN/ai-first-template/pull/598)): the
  0.16.0 section's seed bullets for `CURRENT.md` and the glossary, and its step 1; the 0.15.4 section's step 3 for
  an origin that is not github.com. A repository that took those releases has nothing to redo.

**The key, `checks.lane_rules_from`.** A quoted day, `"off"`, or absent; absent and `"off"` hold nothing, and so does
a day while the `journal` module is off. `init new` and `init adopt` write it. An update adds it where it is
missing, as the day after the update, with a `note:` line that says what it holds. **This update does not add
it:** your older tool runs it, and does not know the key. Nothing is held without it, so there is no hurry: add it
by hand (step 4) when you want the rules, or let the next update add it.

**If the gate names something it passed before.** It should not, until a row declares a lane and the key is a day.
Then the first bare-login session of that person after the key's day is held to `people/<login>.md`: if theirs is
stale, that session rewrites it (step 4). Any other new finding is a fault of the release; open an issue with it.

**Seeds it fixed.** An update never rewrites a seed, so these reach you only if you port them:

- `Docs/glossary.md`: the rows **Lane handoff**, **Retired lane** and **Bare login**, new; **Lane**, rewritten (it
  named only a ticket field's role, and now names a person's standing role first); and **Session truth**'s
  clauses for a lane handoff (its path, and who writes it). Take them from the release's copy under `payload/` at
  the tag `v0.17.0`.
- `Docs/handoffs/CURRENT.md`: the session-truth sentence names a lane's handoff beside the per-login one. From
  [PR #602](https://github.com/HogJonny-AMZN/ai-first-template/pull/602): the checklist's snapshot item points at `workflow.md`'s *What the handoff holds*, and *In flight*,
  *What the owner has said that still holds* and *Open, and waiting on a person* each gain a line on what they
  hold. Port the lines into your own handoff's sections if it still has them.
- `Docs/README.md`: the *Starting any session* row names your lane's handoff before your own.
- `Docs/glossary.md`, beyond the lanes rows: the **Activity log** row escapes the three pipes in its code span
  ([#590](https://github.com/HogJonny-AMZN/ai-first-template/issues/590)), which GitHub split into six cells; the **Review round** and ~~row id~~ rows no longer link the
  template's issues ([#578](https://github.com/HogJonny-AMZN/ai-first-template/issues/578)).
- `Docs/plan/board/README.md` ([#574](https://github.com/HogJonny-AMZN/ai-first-template/issues/574)): its sentence on a free-text `State` names no release it fails from,
  as the warning now says.
- `.github/workflows/ci.yml`: the *Read the description* step's comment is rewrapped at 120 columns ([#575](https://github.com/HogJonny-AMZN/ai-first-template/issues/575)),
  and its comments no longer cite four of the template's issues, six times ([#578](https://github.com/HogJonny-AMZN/ai-first-template/issues/578)). In your workflow those
  numbers name issues of your own tracker that have nothing to do with them: remove them by hand.
- The specimen code under `apps/` and `packages/` ([#578](https://github.com/HogJonny-AMZN/ai-first-template/issues/578)), if you still have it: the docstrings of eight files no
  longer cite the template's issues. Remove the numbers by hand, as in the workflow;
  `grep -rnE '#[0-9]{2,}' apps packages .github/workflows` finds them.

1. **Take 0.17.0.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start
   from (*Before you start*). Nothing is held until a roster row declares a lane; to decline the rules altogether,
   write `lane_rules_from = "off"` under `[checks]` in `framework.toml`, and every later update leaves the line
   alone.
2. **If `AGENTS.md` is overridden**, the update says `changed: AGENTS.md (you override this file)`: fold in *Read
   first*'s step 1 by hand, from the release's copy.
3. **Optionally, port the seeds** above. Remove the template's issue numbers from the workflow and the specimen
   code whether or not you port the rest: a reader takes them for yours.
4. **To add lanes**: add `lanes = [...]` to your row, and, if the update did not, the key under `[checks]`:

   ```toml
   [checks]
   lane_rules_from = "<the day after this update's commit, UTC>"   # a quoted day, or "off"
   ```

   From then each lane's first session writes its handoff (what it holds is in `journal.md`, *Lanes*), and your
   own bare-login sessions keep
   `people/<login>.md` current; rewrite it first if it is stale.
5. **Check it.** Commit the branch's journal entry, as `--update`'s closing lines say. Then `make check` passes, and
   `--upstream` says `lock is current: 0.17.0 locked` (once the `v0.17.0` tag exists; before it, `lock is ahead`).

## 0.18.0: a conflict marker is a finding, lanes on tickets, and the description's attribution switch

0.18.0 is a minor: a repository's gate can turn red on the day it takes it. It adds two finding names to the `docs`
stage: `deferral-ticket`, from a day `--update` sets, for deferred work tied to no ticket
([#609](https://github.com/HogJonny-AMZN/ai-first-template/issues/609)); and `conflict-marker`, for a merge left
unfinished and committed: a downstream repository pushed a ticket with git's conflict markers in it, and the commit
hook, the gate, the description check and the ticket parser all passed it
([#581](https://github.com/HogJonny-AMZN/ai-first-template/issues/581)). Its third part is lanes on tickets, the second
increment of 0.17.0's lanes: where the roster declares a lane, the template declares a ticket's `Lane` line itself, and
from `lane_rules_from`'s day the existing `ticket-field` finding holds its value to the owner's row. It also has the
inline-Python hook find `uv` where its installer puts it
([PR #606](https://github.com/HogJonny-AMZN/ai-first-template/pull/606), which added it to this section before the
release). `review_policy.py remedied` reads the pull request's checklist, two of its ticked boxes and the tier at
the head ([#522](https://github.com/HogJonny-AMZN/ai-first-template/issues/522)), so a ready pull request it passed
before can fail it. A ticket written before the ticket statuses fails on a `State` that opens with free text, where 0.16.0
gave it a warning until a release said otherwise in its notes
([the ticket](https://github.com/HogJonny-AMZN/ai-first-template/blob/main/Docs/plan/board/2026-12-13-a-free-text-ticket-state-becomes-a-finding.md)),
and *The description's attribution rule is a switch* (below) adds a `framework.toml` key, `[ci]
check_pr_attribution`, that changes nothing until a repository sets it. The gate's `tests` stage also removes a failed
run's kept temp folder once it is a week old, and `make test` runs that stage. `init adopt` names the flat layout
as layout debt, and no longer keeps a differing file the template's own files depend on (*`init adopt` names the
flat layout*, below). `--update`'s report says when to sync and how to merge a kept file
([PR #611](https://github.com/HogJonny-AMZN/ai-first-template/pull/611)). CI's `commits` job now warns of a
description's relative links and of a bare `#12` linked nowhere in it
([PR #637](https://github.com/HogJonny-AMZN/ai-first-template/pull/637)): the warnings never fail a build, so
a repository whose descriptions do either sees them on its next pull request and has nothing to do (*The
description's links are warned of*, below). The release adds no stage, adds
framework ledger entry 63 (*An app proved by building it in code, never by starting its command*), and has four
seeds to port, the glossary (its **Lane** row and a new **Deferral section** row), the board README, the hook's
command and the Makefile's `make test`. A repository on 0.16.1 or older takes the earlier releases' hand steps
too, by *Several releases at once*.

**What it holds.** Each arrives with the update.

- **`conflict-marker`, a new finding in the `docs` stage**: a line as git writes it into a file it could not merge, one
  that opens with `<<<<<<<`, with `>>>>>>>`, or (the `diff3` style) with seven vertical bars, alone or before a space
  and a label, or a line that is `=======` alone. It reads every markdown file the docs check reads, and every file git
  tracks, code included, in which `git grep` finds a line that may be one: not an untracked file, such as the `*.orig`
  backup `git mergetool` leaves, nor LFS content. git grep reads the working-tree copy of each file in the index, so a
  new file is read once it is staged, and CI reads the copy that was committed. A file with a NUL byte in its first
  8,000 bytes is taken as binary and skipped, a heuristic like the test git's merge makes: a text file whose first 8,000
  bytes hold a NUL after a merge is skipped as binary even when git merged it as text; a `-diff` file, such as a
  lockfile, is read, since git still merges it as text. A tracked file with a `working-tree-encoding` attribute, UTF-16
  for one, is decoded from its encoding and read whatever it holds: git writes a merge's markers into it in that
  encoding, where git grep cannot see them. A code block is no exemption: a conflict in a README's code sample is a
  finding. A `=======` directly under a line of text (a heading's underline), or a reStructuredText over-and-under
  title's overline, is not a marker unless a conflict above it is still open. A file git grep says it could not read,
  and the check cannot read either, is a finding, and so is one git grep names that is then not there, from the root or
  from a folder below it. A file listed only for its encoding that is not in the working tree (deleted and not staged,
  skip-worktree, outside a sparse checkout) is skipped: it holds no marker there. git's encoding names are iconv's: a
  UCS or UTF name is read in the byte order it names, or the order a byte-order mark says, and with neither in both
  orders, their findings joined, since git's iconv writes UCS-2 and UCS-4 big-endian with no mark where it is libiconv
  (Git for Windows) and in the host's order where it is glibc. A file git grep matched is read as its own bytes too, for
  git leaves a file as it is when its iconv does not know the name. A file in an encoding Python does not know is a
  finding, whose remedy is to name the encoding in `.gitattributes` by a name Python knows, such as UTF-16LE, since a
  `conflict-marker-size` does not opt it out. The definition of done's `conflict-marker` row says the whole rule.
- **Lines it can flag that no merge wrote**: a nested blockquote whose line opens `>>>>>>> text`, a `=======` alone with
  a blank line above it (a plain-text divider, a reStructuredText transition), and a marker-like line after a lone
  carriage return, which the check takes as a line break. Each is rare; a file that needs one sets its own
  `conflict-marker-size` (below). Two more come from reading an encoded file more than one way: a UTF-16 or UCS-2 file
  with no byte-order mark and no order in its attribute's name is read in the wrong order too, and that reading can
  spell a marker at the file's start or after a U+0A00 or U+0D00 (whose bytes, swapped, are a line break); and a file in
  an encoding other than UTF-8 that git grep matched is read as its own bytes too, where a line blank in one reading is
  not blank in the other, so a `=======` under it can be an underline in one and a separator in the other. The way out
  for either is the attribute: name the byte order (`UTF-16LE`, say), or set the file's own `conflict-marker-size`.
- **The ticket parser refuses a ticket with a marker**: each marker is a problem naming its line, so the board page
  lists the ticket among its warnings and does not render it, and `make board` exits 1 until the merge is finished. A
  ticket is read at its own `conflict-marker-size`, by the docs check and by `make board`, so the attribute opts a
  ticket out as it does any file; `make board` asks git only for a ticket with a line that may be a marker, and reads it
  at git's 7 when git cannot say. The streams page and the journal rollup read a ticket's title and state, never its
  problems, so they read every ticket at 7 and nothing they show changes.
- **The `docs` stage stops when git fails** to search: `docs` exits 2, never a pass, when `git grep`, `git check-attr`,
  `git ls-files` or `git rev-parse` fails other than by there being no git or no work tree, when git grep writes an
  `error:` that names no file, when it names a file outside the folder the check was given, or when it writes a line
  that is neither a `warning:` nor an `error:` naming a file. git runs with `LC_ALL=C`, no `LANGUAGE`, every
  `GIT_TRACE*` variable taken out and `GIT_TRACE2`, `GIT_TRACE2_PERF` and `GIT_TRACE2_EVENT` at `0` (which override a
  `trace2.*Target` setting), so no trace lands among its lines, and its lines are in English whatever the machine's
  language: a translated git words a file it could not read in its own language, and that file would pass. A checkout
  git refuses as *dubious ownership* (a folder owned by another user, as some CI containers mount one) is such a
  failure; mark it safe (`git config --global --add safe.directory <path>`). With no git at all, or outside a work tree,
  only the markdown files are read, and the run says so.
- **A file opts out with git's own attribute.** A file that holds git's markers on purpose, such as a guide that
  teaches merging by showing them, sets any positive `conflict-marker-size` other than 7 in `.gitattributes`, for
  example `Docs/guides/merging.md conflict-marker-size=32`: the check reads a file at its own size, so its
  seven-character markers are content. The attribute also sets the size of the markers git writes into that file for
  a real conflict, so a conflict there, at that size, is still a finding. It is the only opt-out: a fence hides
  nothing. The size is read as git reads it, ASCII digits with a sign allowed (`+9` and `009` are 9; `12abc`, `0` and
  `-3` leave git's 7). A size below 7 is not searched for, since the search finds a run of seven.
- **What it costs**: the search is git's, and only the files it matched are read, a binary one only as far as its first
  8,000 bytes. On Windows, over a scratch tree of 20,000 tracked binary files and one 100 MB text file, the check took
  0.5 to 0.6 s; opening every tracked file in Python, as this release's first build did, took 7.6 to 8.4 s over the same
  tree. git grep reads binary files too: over four 256 MB binary files not under LFS it took 0.6 to 0.7 s, where
  skipping them by their NUL byte took 0.3 s. A text file git grep matches is read whole, in time linear in its size:
  1.6 s for a 200 MB file on the same machine. Over the template's own tree it takes about 0.5 s. The cost grows with
  the tracked bytes not under LFS: git grep reads every one, binary files included, on every run, the pre-commit hook's
  run too: about 1.5 GB/s from a warm cache on one Windows machine, where 6 GB of tracked binary files not under LFS
  took 4 to 5 s. git grep is given `GIT_TIMEOUT`, 60 s, and past it the `docs` stage stops, exit 2. A cold disk read at
  100 MB/s reaches that limit near 6 GB, and a network share or a slow cloud volume sooner, near 1 to 3 GB at 20 to
  50 MB/s. The remedy is LFS: large binary files tracked with `filter=lfs` are not searched. Files with a
  `working-tree-encoding` are listed by one `git ls-files` and read whole, on every run: 5,000 UTF-16 files of 8 KB took
  3.3 s, against 1.5 s with the attribute taken away, about 0.36 ms for each encoded file, and linear in their number,
  the pre-commit hook's run included.
- **`deferral-ticket`, a new finding in the `docs` stage**: each item of a deferral section (a `##` or `###` heading
  that starts *Not in*, *Out of scope* or *What ... does not do*, after any section number or emphasis) in a
  design, spec or plan links its board ticket or forge issue, or ends `No ticket: <reason>`, and such a section is a
  list at the margin. A limit rather than work to come back to is `No ticket:` with that reason. It holds only the
  documents git first added on or after `checks.deferral_rules_from`, which `--update` adds as the day after the
  update, with a note, where the key is absent, so nothing already on the branch turns red. A document is dated by
  the earliest commit in the branch's history that adds it: a merged branch's own commit, or the commit that lands
  it by a squash, a rebase or a cherry-pick. A design written before the day and landed after it by one of those
  three is held, so tie its deferred items, or set the day after the pull requests open on the update day have
  landed. A repository that wants it later sets its own day, or `"off"`. The definition of done's
  `deferral-ticket` row says the whole rule, and `workflow.md`'s *Deferred work is tied to the board* the rule a
  person follows.
- **`framework_config.path_text`** reads a name git printed back to its bytes; the hygiene check's private copy of it
  is gone, and both checks read git's names through it.
- **Lanes on tickets: the template's `Lane` field.** When a `[[people]]` row declares a lane (`lanes` or
  `retired_lanes`) and no `[[ticket_field]]` carries `lane = true`, the template declares `Lane` itself: text, in Now,
  Next and Blocked. A ticket's `**Lane:** builder` then puts it in its owner's `builder` stream instead of being an
  unknown line, and from `checks.lane_rules_from`'s day its value must be a lane of the ticket's `Owner` (live or
  retired, without case), or it is a `ticket-field` finding naming the lanes on that row. A ticket with no `Owner` on
  the roster is not held here; `board` already speaks to `Owner: none` where it is wrong. A field named `Lane` (any
  case) without `lane = true` keeps the template from declaring its own, so once a row declares a lane it is one
  `ticket-field` finding at `framework.toml`, whatever the key says.
- **A fork's own lane field is warned of, not held.** For a field the repository marks `lane = true`, a value off its
  owner's row is a docs-check warning, one line for each owner and value, which passes; a later release makes it a
  finding and says so in its notes. Nothing is printed while no row declares a lane.
- **Streams and the brief.** A lane names one stream without case (`Builder` and `builder` are one, shown as first
  spelled), and `render_streams.py --brief` takes `--lane LANE`: that lane's stream is the session's own, and "since"
  is that lane's newest session file, read from each of the person's session files' `**Lane:**` line. `--lane none`
  and a name that is no lane's exit 2; a session file of the person's that cannot be read exits 1. The
  `pick-up-where-it-stopped` skill's step 1 passes `--lane` when the session has one, and its pick-up sets or removes
  the lane line.
- **`load_ticket_schema` takes the modules and the roster.** `check_docs.load_ticket_schema(config_path, modules,
  people)` returns the declarations that apply under `modules`, with the template's `Lane` field when `people`
  declares a lane (`ticket_schema.with_core_lane`); it was `load_ticket_schema(config_path)`, and its callers called
  `.active(modules)` on the result. A repository with no code of its own that calls it has nothing to do.
- **A free-text `State` fails on every ticket.** `ticket-status` held a `State` that opens with no ticket status only
  on a ticket in the new form (one with a line or a section from `Kind` on); a ticket written before the statuses got a
  warning, which passed, and the ordinary run printed one line with their count. Now that ticket's free text is the
  same `ticket-status` finding, naming the status to write, and the count line is gone. `check_docs.py
  --ticket-status-list` still lists each such ticket with its word, exits 0 and runs no other check; its lines read
  `ticket-status: <ticket>: ...`, where they read `ticket-status: warning: <ticket>: ...`. A file or folder in the
  board directory that cannot be read has a line of its own, and so does the directory when it, or a folder above
  it, cannot be listed: they were left out, and the list could say none was left.
  `check_docs.ticket_status_warnings` is `check_docs.free_text_states` and `check_docs.ticket_status_summary` is gone:
  a repository with no code of its own that calls them has nothing to do. A gate keeps its free `State`.
- **`remedied` reads the checklist, two ticked boxes and the tier at the head**
  ([the spec](https://github.com/HogJonny-AMZN/ai-first-template/blob/main/Docs/superpowers/specs/remedied-reads-the-checklist.md)).
  Every box of `.github/pull_request_template.md` at the pull request's head is in the description, after its last
  `---`, each ticked or with a reason in parentheses in any words (`no checklist`, `no box`, `unticked`); a ticked
  `make check` box has *Verified* naming the head's first 7 characters (`stale gate`); a ticked *Decisions* box has
  at most 8 rows (`too many decisions`); and a *Review* that names `none` or `ordinary` is held to the tier worked
  out at the head (`low tier`). A head or base not in the clone is could not tell, exit 2: nothing is fetched. So is a template, or a
  `.github`, committed as a symbolic link. A
  repository whose template has no box gets no checklist finding. The template's *Error paths* box loses its last
  parenthesis, which read as the place for a reason, and its comment says what `remedied` reads.
- **Module versions**: `check_commit_msg` 0.7.0, `check_docs` 0.14.0, `framework_config` 0.11.0, `check_hygiene` 0.3.3,
  `render_board` 0.5.4, `render_streams` 0.2.0, `ticket_schema` 0.2.0, `init` 0.4.0 (0.4.1 with *`init adopt`* below), `framework_sync` 0.5.0, `check`
  0.5.0, `review_policy` 0.2.0.
- **A git runner given to `check_docs.main` takes `stdin=`.** Its `git` argument, a callable that runs one git command,
  is now also called as `runner(argv, stdin=data)`, with bytes for git's standard input (one `git check-attr --stdin`
  for the files with a candidate line, and one for the files with a `working-tree-encoding`); a runner that takes only
  `argv` raises `TypeError` there. Every other call passes only `argv`. A repository with no code of its own that calls
  `main` with `git=` has nothing to do.
- **`run_with_uv.sh`, beside the inline-Python hook**
  ([the ticket](https://github.com/HogJonny-AMZN/ai-first-template/blob/main/Docs/plan/board/2026-12-15-the-inline-python-hook-runs-without-uv.md)):
  it runs the hook under the Python found by a `uv` on the path, else in `UV_INSTALL_DIR`, else in `.local/bin`
  under `HOME` or `USERPROFILE`, so a `uv` installed during a session turns the guard on without a restart, once
  `uv` has a Python (after `uv sync`, as a rule); with no hook file it can read, no `uv` or no Python it says so in
  one line, and the call goes ahead as before. Nothing runs it until the seed below is ported.
- **0.11.0's step 4** says the entry skips uv's configuration, where it said the entry runs `uv run`.
- **A failed run's kept folder goes after a week**
  ([the ticket](https://github.com/HogJonny-AMZN/ai-first-template/blob/main/Docs/plan/board/2026-12-06-the-gate-s-temp-folders-are-cleaned.md),
  from [PR #389](https://github.com/HogJonny-AMZN/ai-first-template/pull/389)'s *Not covered*). Since 0.13.0 a failed
  run of the `tests` stage keeps its own temp folder, `check-tests-` and eight characters, under
  `PYTEST_DEBUG_TEMPROOT` or the system's temp folder, as evidence, and nothing removed it: on one machine 87 had
  gathered in two weeks. Now a run marks its folder in use with a locked file, `in-use.lock`, from the moment the
  folder is made, and the stage removes, beside its tests, the folders earlier runs of it kept more than 7 days ago
  (`KEPT_DAYS` in `tools/check.py`), in one line: `removed N folders kept by failed runs more than 7 days ago, under
  <root>`. Only a folder named as the gate names its own is a candidate, and it stays when it is a link or a junction,
  is another user's (on POSIX; Windows has no owner check), holds anything a run does not leave (`t`, `result.xml`,
  the lock file), is dated ahead of the clock, or has its lock held by a gate that is running. A gate from an earlier
  release, running beside it, holds no lock, so its folder is kept by its date alone: safe while no run lasts a week
  and the clock is right. A link inside a kept folder is removed and never followed, and a read-only file with a hard
  link outside the folder is left as it is while the rest goes, with one note naming it on each run. A folder
  replaced by a link after the clean-up looked at it is a note, never removed through. Gates cleaning up at once each
  remove a folder only while holding its lock, so none removes one another is removing, and each folder is counted
  once. It cleans up only the system's temp folder: under a folder `PYTEST_DEBUG_TEMPROOT` names, it removes
  nothing and says so. What cannot be read or removed, such as a file held open on Windows, is a `note:` line,
  and the stage's verdict is still its tests'. `tooling.md`, under the stage table, says the whole rule.
- **The first run with a backlog may print `goes on`, not `removed N`.** The stage waits for the clean-up at most a
  minute after its tests end (`SWEEP_WAIT`). A machine with many old folders, from suites that make repositories, can
  take longer: the stage then says `the clean-up of old kept folders goes on after 60s` and prints no count. A folder
  is renamed with `.removing` before it is removed, so what one run does not finish, the next does, and a note the
  clean-up makes after the minute is logged as a warning.
- **`make test` runs the gate's `tests` stage**, once its seed is ported (below): `uv run python tools/check.py --only
  tests`, with the gate's own temp folder and its clean-up instead of pytest's shared one, and the gate's header and
  verdict around pytest's output. A hand-typed `uv run pytest` is unchanged: the pytest configuration sets no
  `--basetemp`, since a fixed one would be one folder for every run in the checkout, emptied by each run that starts.
- **`check`'s temp folder functions**: `make_own_temp` now marks the folder it makes in use, until `drop_own_temp`, or
  the new `release_own_temp(folder)`, is given it; `KEPT_DAYS`, `LOCK_NAME`, `GONE_SUFFIX`, `SWEEP_WAIT`,
  `SHARED_RETRIES`, `SHARED_PAUSE`, `in_use`, `sweep_kept` and `sweep_in_background` are new; `own_temp_root` now
  returns an absolute, normalised path; `drop_own_temp` now passes over a file already gone, and clears no read-only
  bit through a link or on a file with a hard link outside the folder. A repository with no code of its own that
  calls them has nothing to do.

**`init adopt` names the flat layout, and takes a file the template's own files import.** Two fixes to the adoption
of a repository that predates the template, from the board's
[`2026-11-07-init-adopt-s-report-names-the-flat-layout-as-layout`](https://github.com/HogJonny-AMZN/ai-first-template/blob/main/Docs/plan/board/2026-11-07-init-adopt-s-report-names-the-flat-layout-as-layout.md)
and
[`2026-10-31-adopt-refuses-to-keep-a-depended-on-managed-file`](https://github.com/HogJonny-AMZN/ai-first-template/blob/main/Docs/plan/board/2026-10-31-adopt-refuses-to-keep-a-depended-on-managed-file.md).
`init adopt` runs from the template's checkout, against a repository with no lock yet, so a repository taking this
release sees only the changed files (the three tools, `init_adopt.py`, `init.py` and `boundaries.py`; their tests,
`tests/test_init_adopt.py`, `tests/test_boundaries.py` and `tests/test_init.py`; `adopting.md` and this guide): its
gate, and its boundary check's findings, are as before, and there is nothing to do by hand.

- **The report names the flat layout as layout debt.** Beside a root `src/` (`legacy-src`), a `layout debt` line
  names the packages at the root (`the root has 2 packages (acme, acme_cli)`), and another says when the root
  `pyproject.toml` builds a project (`[project]`), each naming `legacy-root` and the migration guide. Both come from
  the boundary check's own rule, now public as `boundaries.legacy_root`, so the report names what the gate fails on.
  `--json` adds `layout_debt_root` (the packages at the root) and `layout_debt_manifest` (true or false);
  `layout_debt` is still the packages of a root `src/` alone. A root manifest that cannot be read or parsed, or a root
  or a folder at it that cannot be listed, is a refusal that names it, exit 1, in the dry run too: the report does
  not say there is no debt when it could not tell. For the manifest it asks for what is wrong: that it be readable,
  saved as UTF-8, or valid TOML.
- **A differing file that the template's own files use is never kept as an override, and in practice that is nearly
  every differing framework Python file.** An adoption kept its own `tools/check_docs.py`, and the template's board
  and journal renderers import functions only the template's version has, so their tests failed at collection on the
  day of adoption, with the sync check clean. Now the report's second line says `--apply would refuse: 1 differing
  file is imported by the template's own files`, a `depended on` line names each such file with the files that use
  it (`imported by`, or `loaded by its path by`; the tools first, then the tests, three and a count of the rest), and
  `--json` adds `depended_on`, each file with all its users. `--apply` refuses, exit 1 with nothing written, until
  each is taken; a refusal lists its `--take PATH` one a line. The new `--take-python` takes every differing Python
  file at once and keeps the documents; `--take-all` still takes everything. The dry run still exits 0. The owner's
  call is to keep that rule and say it ("Keep it, say it"): some of the files it takes break when kept, by a
  behaviour or a signature no static scan sees, and the rest are caution. **A kept differing document can fail the
  template's tests too**: they read the standards, the skills and `AGENTS.md`, and `--apply` does not refuse to keep
  a document, so review the report's documents as well. A user is a `.py` file that holds the template's bytes after
  the adoption (managed and identical, missing or taken, or seeded because the repository lacks it). An import
  between two differing files keeps both or takes both: a pair the repository keeps does not count, and taking one
  half refuses the other half when its own bytes use it (`taking X leaves Y, kept, importing the template's X`, and
  `--json`'s `depended_on_left`). One report names the whole set to take, a chain included. The imports are read with
  `ast`, every `import` and `from ... import` wherever it is written (under `if TYPE_CHECKING:` too), a relative one
  against its package under a `src/` folder; a module is matched by its dotted path under a `src/` folder, elsewhere
  by its file's stem or its folder's and its stem (`check_docs`, `tools.check_docs`). A `.py` path counts only where
  it is used: a `/` chain's strings, a string given to a loader or a subprocess, a string in an argv list. So the
  hook and the logging example that the template's tests load with `spec_from_file_location` count, and a path in a
  docstring or a list of names does not. A differing `.py` file whose module cannot be named that way (a `conftest`,
  a package outside a `src/` folder, a file in a folder below another that holds the template's Python, a name two
  of its files share), or whose own bytes do not parse, is a `depended on` line too, saying what uses it cannot be
  told, and `--json` lists it under `depended_on_unknown` with why; `--apply` refuses it the same way. Not seen: a
  module named by a computed string (`importlib.import_module`, `__import__`), a file run in a subprocess by a module
  name or a path built at run time, a path written as data and used elsewhere, an import that a module of the same
  name elsewhere on the path answers first, the repository's own Python files that import a file taken, and a
  differing document the template's code reads. Every managed `.py` file the template ships is named, every one its
  files load by a written path is reached, and tests say so. A template `.py` file that does not parse refuses the
  run as the payload's fault.
- **`adopting.md`** says both, in steps 3 and 4 and in *When it refuses*.
- **Module versions**: `init_adopt` 0.3.0, `init` 0.4.1 (its `adopt` takes `--take-python`), `boundaries` 0.3.1 (its `legacy-root` rule is public; what it finds is
  unchanged).

**If the gate names something it passed before.** A `deferral-ticket` finding is in a design, spec or plan written since
the update: link the item's ticket or issue, or end it `No ticket: <reason>`. A `conflict-marker` finding is a merge
left unfinished: open the file at the line it names, keep the side you meant, and delete the marker lines. If the file
holds markers on purpose, give it its own `conflict-marker-size` (above). A `board` finding that names a conflict marker
is the same merge, in a ticket. A `ticket-field` finding that a ticket's `Lane` is not a lane of its owner, once a row
declares a lane and `lane_rules_from` is a day, is answered on the ticket (the lane it is worked in) or on the row (the
lane added to `lanes`, or to `retired_lanes` for one that ended); a `ticket-field` finding at `framework.toml` that a
field named `Lane` lacks `lane = true`, once a row declares a lane, is answered by marking the field or renaming it.
A `ticket-status` finding that a `State` opens with no ticket status, on a ticket that passed with a warning before, is
answered on the ticket: write the status that fits it before the free text. The finding names its section's default;
a *Now* ticket nobody has started is `Ready`, and one whose free text says it is done opens with `Landed`, `Closed` or
`Dropped`.

**Seeds it fixed.** An update never rewrites a seed, so these reach you only if you port them, from the release's copy
under `payload/` at the tag `v0.18.0`:

- `Docs/glossary.md`: the **Lane** row's ticket clause, which said the template's code never names the field; it now
  names the `Lane` line the template declares itself. And a new row, **Deferral section**, after **Ticket id**:
  the section of a design, spec or plan that `deferral-ticket` reads.
- `Docs/plan/board/README.md`: a new paragraph, *A ticket's lane*, after *Lines a module declares*, and *Handing a
  ticket over*'s lane line, which now becomes the new holder's lane or is removed for a bare login; *The ticket
  status*'s last paragraph, which said a ticket written before the statuses may keep a free-text `State` for now, and
  now says it fails from 0.18.0; and the paragraph above *The ticket status*, whose "checked as before" now excepts
  the `State`.
- The harness's settings file, which the [compatibility matrix](compatibility-matrix.md) names, when
  `harness-adapters` is on: the inline-Python hook's command is the one the matrix's *What follows from the matrix*
  shows, which runs `run_with_uv.sh`. The entry's other keys are unchanged, and the old command keeps working,
  without the lookup. A running session may take the new command at once, and takes it at its next start for
  certain (the matrix says what reloads a hook).
- `Makefile`: the `test:` recipe, `uv run python tools/check.py --only tests`, and its help line, `make test        -
  the tests only, as the gate runs them, with a temp folder of their own`. Until it is ported, `make test` runs pytest
  in the shared folder as before, and nothing fails.

1. **Take 0.18.0.** Run your own `uv run python tools/framework_sync.py --update` from the branch it should start
   from (*Before you start*).
2. **Answer each `conflict-marker` finding** that `make check` names, as above, and run `make board` if a ticket
   was one of them.
3. **Give each old ticket its status.** `uv run python tools/check_docs.py --ticket-status-list` lists each ticket whose
   `State` opens with free text, with its section's default status; write the status that fits before each one's
   free text (as above), then run the list again until it says `no ticket opens its State with free text`. A line
   that says a path could not be read, so the list may be incomplete, is the `corpus` finding's: make it readable
   and run the list again. A repository
   whose list says none already has nothing to do here.
4. **Fold the skill's step 1 in by hand** where your `pick-up-where-it-stopped` skill is an override: its brief
   command adds `--lane <your lane>` when the session has one, and its pick-up's second item sets the lane line to
   the new holder's lane or removes it. Port the four seeds (*Seeds it fixed*), the `Makefile`'s two `make test`
   lines among them.
5. **Answer the lane findings and warnings**, as above. For a fork with its own lane field, add each value the
   warning names to its owner's row, before the release that makes it a finding. `lane_rules_from = "off"` declines
   the check of a ticket's lane value with the rest of the lane rules; it does not decline the finding for a field
   named `Lane` without `lane = true`, which needs only a row that declares a lane.
6. **Undo a workaround for the description's attribution rule**, if you took the description out of the `commits`
   job and overrode `tests/test_tooling.py` to match: put the job back as the seed has it, drop the override, and take
   the template's copy of the test, `git show v0.18.0:payload/tests/test_tooling.py`, as *The description's
   attribution rule is a switch* (below) says; then set `[ci] check_pr_attribution = false` if you still need it.
7. **Read each open pull request's checklist again** against the template at its head before running `remedied` on
   it: write the reason, in parentheses, on each box left unticked, and name the head in *Verified*. A description
   written on the old template still has the *Error paths* box's last parenthesis, "(the review's *Error paths*
   table, where it ran)": take it out, since on a box left unticked it reads as that box's reason.
8. **Check it.** Commit the branch's journal entry, as `--update`'s closing lines say; until then the `docs` stage
   names `journal-branch`. Then `make check` passes, and `--upstream` says `lock is current: 0.18.0 locked` (once
   the `v0.18.0` tag exists; before it, `lock is ahead`).

### The description's attribution rule is a switch

([#551](https://github.com/HogJonny-AMZN/ai-first-template/issues/551).) `framework.toml` takes a new table, `[ci]`,
with one key, `check_pr_attribution`: `true` or `false`, and `true` when the key or the table is absent, so a
repository taking 0.18.0 sees nothing change. Any other value, any other key in `[ci]`, and a `ci` that is not a table, are refused
by name wherever `framework.toml` is read: the commit hook, the gate and the `commits` job all stop (exit 2), so no
commit can be made until it is corrected. `tools/check_commit_msg.py` (0.7.0) reads
the switch from `framework.toml`, as it reads the roster, so the workflow and `tests/test_tooling.py`'s pin of it are
the same either way. `framework_config.FrameworkConfig` has a new field, `check_pr_attribution`, and
`dump_framework` writes the table only when it is `false`.

**To turn the rule off**, for a repository whose pull requests are opened from a tool that writes an attribution
footer into the description, which the author cannot take out, add the table to `framework.toml` with the reason
beside it:

```toml
[ci]
check_pr_attribution = false   # the cloud session's tooling writes its footer into every description
```

Off, the description is still read, and still held to its other rules: the `Board` line, the tickets it names being
changed by the branch, and the open questions. Only its attribution rule is off, and the job's count line says so:
`the description: accepted (the board is ticket files; attribution not checked: [ci] check_pr_attribution is false)`.
Every commit is still held to the attribution rule and the sign-off, by the hook and by the job. The job reads the
pull request's own `framework.toml`, so a pull request can turn the rule off for itself: where the base's file has it
on, or has no key or no file, the count line adds `this pull request turns it off`, for whoever merges it; where
the base's file cannot be read or is not valid, it adds `whether this pull request turns it off could not be
told`, and fails nothing. Turning the rule back
on is the line taken out, or set `true`.

**If you worked around it before this release**, by taking the description out of the `commits` job and overriding
`tests/test_tooling.py` to match: put the job back as the seed has it (its `permissions:` block with
`pull-requests: read`, the *Read the description* step, and `--pr-body "$RUNNER_TEMP/pr-body.md"` at the end of the
*Commit messages* step's command, from `payload/.github/workflows/ci.yml` at `v0.18.0`), take the `[[overrides]]` entry
for `tests/test_tooling.py` out of `framework.toml`, and take the template's copy of the test, from Git Bash in a clone
of the template: `git show v0.18.0:payload/tests/test_tooling.py > <your repository>/tests/test_tooling.py`. `make check`'s
`sync` stage then finds the file as the lock has it. This is step 6 above.

### The description's links are warned of

([The ticket](https://github.com/HogJonny-AMZN/ai-first-template/blob/main/Docs/plan/board/2026-12-06-a-description-s-links-are-checked.md),
from [PR #390](https://github.com/HogJonny-AMZN/ai-first-template/pull/390)'s *Not covered*.) CI's `commits` job,
which already reads a pull request's description, now warns of two breaks of `workflow.md`'s *Every reference is a
link that opens*: a relative link (to `Docs/standards/ci.md`, `../x` or `/Docs/x.md`), which a description does
not resolve, and a bare number (`#12`) that is linked nowhere in the description. Linked once is enough: an address
of the pull request or issue (`.../pull/12`, `.../issues/12`) anywhere in the description's prose, in a link or
alone, lets every other mention of `#12` stay bare, and the rule in `workflow.md` now says so. The pull request's
own number is not warned of either, where CI gives it (`GITHUB_REF`; a run elsewhere knows none), nor is a number
after a closing keyword (`Closes #12`, `fixes`, `resolves`), nor a link to a fragment of the page (`#decisions`).
Only prose is read: fenced code (one that never closes too), indented code, `<pre>`, an inline code span, a `<code>`
element and an HTML comment are not, so a quoted `gh pr view #12` is no alarm, nor is `C#`, `#1st`, an address's
`#12` or `owner/repo#12`.

**It never fails a build.** On GitHub Actions each warning is an annotation on the run's page, ten at most: past
ten, the tenth counts the rest, which are lines in the job's log. Elsewhere each is a line on standard error. A
count line follows them, and the job's own count line and exit code are what they would be without them. A fault in
reading the links is logged and is one warning, *the description's links could not be read*. A pull request
Dependabot opened (the check's `BOTS`) is not warned of: its numbers are its upstream's. There is nothing to do on
taking it, no setting, and no seed to port. Over the template's last 40 merged pull requests (#560 to #628) it
warned on 10 of the 38 a person opened, 16 warnings, each a number in prose linked nowhere in its description; none
was in code, and the 2 Dependabot opened were skipped. A repository whose descriptions do the same sees the warnings
on its next pull request: link the number once, or leave it, since nothing waits on it.

### A document whose suffix is not lower-case is read

This part alone makes a release a minor: the docs check refuses what it passed before
([the ticket](https://github.com/HogJonny-AMZN/ai-first-template/blob/main/Docs/plan/board/2026-12-06-the-docs-check-reads-a-suffix-that-is-not-lower-case.md),
from [#367](https://github.com/HogJonny-AMZN/ai-first-template/pull/367)'s *Not covered*). It adds no finding name, no
stage and no seed to port.

- **The docs check reads a name ending in `.md` in any case.** Its walk kept a file only when the name ended in
  lower-case `.md`, so a `README.MD` or a `Notes.Md` was read by no check: its links, its status and its place in the
  map were governed by nothing. It is now a document, judged as a `README.md` is. Only the last suffix counts:
  `a.b.MD` is read, and `notes.md.txt`, `notes.mdx` and `notes.MD5` are not.
- **The records-only decision follows it.** `records_only.py` took a file under a records folder as a record only
  when it ended in lower-case `.md`, because the docs check read no other. Such a file is now a record, since the docs
  check judges it, so a pull request that adds or changes only records named so skips *Tests*. A case-only rename
  (`readme.md` to `README.MD`) is a rename, which runs the suite, as any rename does.
- **What stays exact.** A ticket's file name, a session file's and a handoff's keep the spelling their rules give,
  `.md` in lower case: `2026-12-18-session-01.MD` in the journal directory is a `journal-index` finding, as a name in
  neither form is. The board directory, a month folder and the people folder are listed from disk, so a file there
  with another suffix was already a finding, and is still that one finding; in the board directory, a ticket's name
  with `.MD` is told its suffix is `.md` in lower case, where it was told its slug was wrong. An ADR's name was already
  matched in any case, so `ADR-003-x.MD` is now an ADR the decisions index must list. A link's target is matched
  with its exact spelling, as before.
- **Module versions**: `check_docs` 0.14.0, the release's last, as the section's own line says (0.13.0 was its
  version before this change); `records_only` 0.2.0.

**If the gate names a document it passed before.** It is a file whose suffix is `.md` in another case, and the
finding is the one a lower-case `.md` would get there: a `links` finding for a link that resolves to nothing, a
`status` and an `orphan` finding in a governed directory, a `journal-index` finding for a dated name in the journal
directory. Answer it one of three ways:

1. **Rename it to `.md`**, the usual answer: `git mv README.MD README.md`, which git does in one step on a
   case-insensitive disk too, and correct each link that names the old spelling, since a link is matched exactly.
2. **Answer the finding** as for any document: a `**Status:**` line, a link from the map.
3. **Exempt it, spelled as the file is**: a `status_exempt` entry for `status`, an `orphan_allow` entry for `orphan`,
   or, for a whole folder that is not documentation, its name in `exclude_parts`. Before this release such an entry
   named no file the check read, and was a finding itself.

**What it was compared on.** The docs check before and after was run over eleven downstream checkouts on one machine,
each as a clone of its committed tree. Ten pass under both, with no finding under either: none is newly refused and
none newly accepted. One could not run under either, since its `framework.toml` holds keys the template does not know.
No checkout, nor any of its worktrees on that machine, holds a file whose suffix is `.md` in another case, tracked or
untracked, and none of their histories ever held one. The records-only decision before and after, over each
checkout's last commits, up to 300 (1,428 in all, each against its first parent), flips none. A control, a clone with
a `README.MD` and a `NOTES.MD` record added, is newly refused three findings, and its one commit flips to records only.

### `--update`'s report, and two rules in the standards

([PR #611](https://github.com/HogJonny-AMZN/ai-first-template/pull/611) and
[PR #619](https://github.com/HogJonny-AMZN/ai-first-template/pull/619), from a downstream repository's findings in taking
0.16.1.) They change no check and add no finding; they arrive with the update unless the file is overridden.

- **`--update` asks for a sync only when it changed a manifest.** Its closing `next:` line asks for `uv sync` only when
  the update's commit wrote, seeded or deleted a `pyproject.toml` or a `uv.lock`, and names them; otherwise it says
  `next: no sync`, and why, and that a hand step that changes one is synced as CI syncs.
- **A kept file the release changed gets a `merge:` line** under its `see:` line, a `git merge-file` of your copy with
  the two releases' copies, all three with the same line endings. Step 4 of *The steps* (above) says how to get
  the three: the releases' copies from `git show`, written from Git Bash, since PowerShell 5.1's `>` writes UTF-16, and
  your own from `git show HEAD:<path>`.
- **A second journal file for the day** links only to files on its branch: *With `--update`* now says to name the
  day's other file in words, with its branch, where it is not on this one.
- **The update's count agrees with `git diff --stat`**: the commit message's count ends with a line of its own,
  `framework.toml and framework.lock updated.`
- **`testing.md`: a fake matches only the part of a path it owns.** A test double that picks its answer from a path
  reads `Path(path).name`, never the whole path, since pytest's temporary folder is random.
- **`tooling.md` and the deliberate-review skill: a subagent's gate run sets `UV_NO_SYNC=1`.** The gate and both
  hooks start `uv run` themselves, so `--no-sync` on the outer command does not reach them; the reviewer's brief sets
  `UV_NO_SYNC=1` for every command it runs, and the author runs the fast stages when the reviewer returns.
- **Module versions**: `framework_sync` 0.5.0, as the list above says.

### Two wording fixes about lanes

Found by a downstream repository's review of its 0.17.0 update. They change no check, add no finding and have no seed
to port; they arrive with the update unless the file is overridden.

- **`AGENTS.md`, *Read first*, step 1** asked a session for its lane even in a repository whose roster declares no
  lanes for the login, where the only answer is the bare login. It now asks only when the roster declares lanes for
  that login, and otherwise says the session is the bare login and does not ask. A repository that overrides
  `AGENTS.md` ports the sentence by hand if it wants it.
- **`journal.md`, *Lanes*** called a lane "a named work stream of their login". In the glossary a lane is a standing
  role that has a work stream, not a work stream; it now says "a named role of their login, with its own work stream".
