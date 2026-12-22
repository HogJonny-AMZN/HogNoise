# Tooling: the layers, the stages and the hooks

**Status:** Living. Managed by the template: a repository's copy must match, so do not edit it here; propose a change to the
template. It says where logic lives, what `make check` runs, and what the git hooks enforce.

**This project's additions** go in `tooling-project.md` beside this file, when it has any: an extension adds rules and
never weakens these. To relax or contradict a rule here, override this file in `framework.toml` with a reason that names
the rule.

## The layers, and the one hard rule

| Layer | Holds | Rule |
| --- | --- | --- |
| `tools/*.py` | All logic and all composition: the checks, the check runner, the hook installer, a newcomer's roster join (`roster_join.py`), the machine's readiness (`doctor.py`), the required checks' ruleset (`required_checks.py`), a pull request's review tier and its review (`review_policy.py`) | Cross-platform by construction; tested |
| `Makefile` | Dispatch only | **Every recipe is a single `uv` invocation** |
| `.githooks/*` | The git hooks | One `exec uv run python tools/...` line each |

The rule exists because logic in a Makefile has to be written a second time for a machine without make (a wrapper script
"Make-free equivalent of `make install`" is the failure it came from), and a launcher that parses its own arguments has to
be written again in another shell. Keep the Makefile a dispatcher and losing make costs typing, nothing more:

```text
make check    ==    uv run python tools/check.py
```

No conditionals, no loops, no operating-system branching, no `&&`, no pipe (a pipe can swallow a failure, and a gate whose
failure a pipe swallowed passes). `tests/test_tooling.py` parses the Makefile and fails on a recipe that is more than one
`uv` command, on a target missing from `.PHONY` or from `make help`, and on a feature GNU Make 3.81 (the build commonly
found on Windows and macOS) lacks. A project adds its own targets to the Makefile, under the same rule.

## What a machine needs

| Need | For | When it is missing or too old |
| --- | --- | --- |
| Python 3.11 or newer | Every tool, and `init` | `uv python install 3.11`; `init` run by an older Python says so and stops |
| `uv`, at or above `required-version` in `pyproject.toml` | Every command here is `uv run ...`; an older `uv` refuses the project and names the floor | `uv self update`, or install a current `uv` beside the old one and put it first on the path |
| git | The hooks, the checks that read history | Install it; nothing here works around it |
| `make` | Typing only | Run the recipe's one `uv` line (`make check` is `uv run python tools/check.py`) |
| The forge's command line (`gh` on GitHub), signed in | Opening a pull request, reading its checks and reviews, `framework_sync.py --upstream` | The `review-and-pr` skill says what to do without it |

Then, once per clone, the steps in [Set up this machine](#set-up-this-machine), which end with `make doctor`.
**`make doctor`** (`uv run python tools/doctor.py`) then says whether the machine is ready, one line each: git and its
version; `uv` at the floor; the forge's command line signed in to the host of the `origin` remote; the hooks
installed; the command line of each enabled harness; and each module's own checks. Each line is `PASS`, `WARN` (work
can go on: no forge CLI, a harness run from an editor) or `FAIL` (it cannot: no git, `uv` below the floor, the hooks
not installed, a module's check failing), and it exits 1 on a `FAIL`. It changes nothing itself. A module, or an
installed layer, declares its own checks as data in `framework.toml`:

```toml
[[doctor_check]]
name = "agent folders"                        # the line reads "ai-studio: agent folders"
module = "ai-studio"                          # a template module (run while it is on) or an installed layer
command = ["python", "framework/doctor.py"]   # run in the root, without a shell; exit 0 passes
level = "warn"                                # optional: what a failure counts as, "fail" (the default) or "warn"
```

A table that breaks this is one `FAIL` line naming the key. Doctor runs each `command` the repository declares, as it
is written, so whatever a clone's `framework.toml` says runs on your machine: run `make doctor` only in a clone you
trust, as you would its tests. Run the tests through `uv run` (`make check`, or `uv run pytest`): a bare `pytest` finds neither the workspace's own packages nor the plugins the configuration names, and fails at
collection.

**The other operating system.** CI runs a Linux leg and a Windows leg, and a person or an agent works on one of them.
A fault that only the other one has (a file name it refuses, a path separator, a file held open) is found on that leg
and nowhere else, so read both legs before saying a change works. A test of a case one platform cannot make is skipped
on that platform with a reason, and every test beside it that makes the same case carries the same skip.

## Set up this machine

For a clone on a machine that has never worked in it, followed by a person or by an agent (the agent's procedure is
the [set-up-this-machine](../../.agents/skills/set-up-this-machine/SKILL.md) skill). Each step that runs a command
gives its `uv` line, and its `make` target in brackets where there is one.

1. **Is `uv` here?** `uv --version`. A version at or above the floor in `pyproject.toml`'s
   `[tool.uv] required-version`: go to step 3. Below it: `uv self update`, then step 3; when that says it cannot
   update a `uv` a package manager installed, update it with that manager, or install a current `uv` beside it and put
   it first on the path, as [What a machine needs](#what-a-machine-needs) says. Not found: step 2.
2. **Install `uv`**, then open a new terminal and run `uv --version` again:

   | System | Command |
   | --- | --- |
   | Windows, from PowerShell or cmd | `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 \| iex"` |
   | macOS and Linux | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |

   The installer is `uv`'s own, from its publisher. It puts `uv` in the user's `~/.local/bin` (on Windows,
   `%USERPROFILE%\.local\bin`) and adds that to the path of terminals opened after it, not of the one it ran in. In VS
   Code, a terminal opened from the editor may still not find it until the editor is restarted. Nothing it does needs
   an administrator; taking it away is deleting `uv`, `uvx` and `uvw` from that folder (`uv`'s documentation,
   *Uninstallation*).
3. **Make the venv:** `uv sync` (`make sync`). It makes `.venv` in the repository's root from `uv.lock`, and downloads
   the Python `.python-version` names when no installed one matches. On Windows, a sync that fails because a file in
   `.venv\Scripts` is held open is [an editor holding a tool open](#an-editor-holding-a-tool-open-windows).
4. **Prove `uv run` uses it:** `uv run python -m site`. Its `sys.path` list holds the root's `.venv` site-packages
   folder: `.venv\Lib\site-packages` on Windows, printed with its backslashes doubled, as Python writes a string, and
   `.venv/lib/python3.X/site-packages` elsewhere, for the version `.python-version` names. It is `-m site`, not
   `python -c`, so an agent can run it past the repository's hook.
5. **The hooks, then the doctor:** `uv run python tools/install_hooks.py` (`make hooks`), then
   `uv run python tools/doctor.py` (`make doctor`). The machine is set up when the doctor exits 0: its last line says
   `0 FAIL`.
6. **See the venv, by eye** (the person's step). Working here never needs activation, since every command is
   `uv run ...`; activating is how a person sees the venv, and how a tool that wants a plain `python` finds it.

   | Shell | Activate | Which `python` |
   | --- | --- | --- |
   | PowerShell | `.venv\Scripts\activate.ps1` | `Get-Command python` |
   | cmd | `.venv\Scripts\activate.bat` | `where python` (the first line) |
   | Git Bash | `source .venv/Scripts/activate` | `which python` |
   | macOS and Linux | `source .venv/bin/activate` | `which python` |

   The prompt then starts with the name of the repository's folder in brackets (`uv` names the venv after the folder
   it is in, so a clone into `my-clone` shows `(my-clone)`), and the `python` it names is inside `.venv`. `deactivate`
   ends it. When PowerShell refuses the script ("running scripts is disabled on this system"),
   `Set-ExecutionPolicy -Scope Process Bypass` lets it run in that terminal only, and changes nothing on the machine;
   cmd has no such policy.

   Then in VS Code, with its Python extension: *Python: Select Interpreter* from the command palette, and pick the one
   in `.venv`. The status bar names it, and a terminal opened in the editor after that starts with the venv active.
   Without the extension, the terminal's check is the check.

## The check runner and its stages

`tools/check.py` runs every check CI runs, in CI's order, and is also the oracle the CI parity test reads
([ci.md](ci.md)). A stage runs only while its module is `on` in `framework.toml`. Every fast stage runs even after one fails, so
that one run shows every cheap failure. A stage that is not fast (the tests) is not started once a fast one has failed, so a
finding that took a second is not left above minutes of test output; the summary says `SKIP`, and `--keep-going` runs
it anyway. The summary names the stages that failed and gives, for each, the command that runs it alone. The exit code is 0 when every stage passed, 1
when one failed and 2 when the arguments or the configuration are unusable (a run with no stage to run is unusable, never a
pass).

**The verdict names the tree it was measured on.** In a git checkout the last line carries the commit and whether the
working tree was clean: `All 11 stages passed at 1a2b3c4 (clean)`, or `(dirty: 2 paths)` when a path is changed, staged
or untracked. A verdict pasted into a pull request then carries its own evidence, and a reader compares the commit with
the pull request's head. Every untracked file counts, whatever the machine's git settings hide. The tree is read
before the first stage and after the last: when the two differ the line names both and a note says the result is of
neither. The two readings compare contents as well as the count (the staged ids, and each changed file's size and
time, and the same again inside each submodule whose own files are changed), so a second edit to a file that was
already changed is seen though the words on the line are the same. `an unknown tree (...)` means git could not say, with why; it is never
printed as clean. A folder that is not a checkout gets the line without a tree. In CI the commit is the one the
workflow checked out, which for a pull request is the forge's merge of it and not its head.

| Stage | Command | Module | Fast | A failure means |
| --- | --- | --- | --- | --- |
| `lint` | `uv run ruff check .` | core | yes | The Python standard is broken |
| `format` | `uv run ruff format --check .` | core | yes | A file is not formatted; fix with `make format` |
| `docs` | `uv run python tools/check_docs.py` | core | yes | Documentation has drifted, or a markdown file or a file git tracks holds a conflict marker (`conflict-marker`, code included) ([definition-of-done.md](definition-of-done.md) lists each check) |
| `hygiene` | `uv run python tools/check_hygiene.py` | hygiene | yes | An identifier on the project's list is in a tracked file |
| `log-format` | `uv run python tools/check_log_format.py` | python-uv | yes | A log call is not an f-string |
| `graph` | `uv run python tools/render_framework_graph.py --check` | graph | yes | The framework graph is malformed or its page is stale |
| `process-map` | `uv run python tools/render_process_map.py --check` | process-map | yes | The process map's data is malformed or its page is stale |
| `adapters` | `uv run python tools/sync_adapters.py --check` | harness-adapters | yes | An adapter, skills mirror or harness deny is not the generated one, an enabled harness has no passing probe, or a managed document names a harness |
| `sync` | `uv run python tools/framework_sync.py --check` | core | yes | A managed file differs from the lock without an override in `framework.toml`, or is missing, or the lock cannot be read, or a merge policy names a template module that is off or planned (`merge-policy-off`); or a module is on with none of its managed files in the lock (`module-absent`: it was switched on without being installed, [#483](https://github.com/HogJonny-AMZN/ai-first-template/issues/483)) |
| `tests` | `uv run pytest -q` | python-uv | no | Behaviour is broken |
| `payload` | `uv run python scripts/check_payload.py` | payload-suite | no | The template's own: the payload's lint or suite fails, for a change under `payload/` (nothing differing there is a skip, and says so) |

The `sync` stage needs `framework.lock`: a repository without one fails it with a `corpus` finding, so the pre-commit hook
refuses commits in a repository that is mid-adoption until the lock exists (`init adopt --apply` writes it). It holds a
repository to its own record; it cannot notice that someone edited a file and regenerated the lock too, and the CI
workflow is the project's own file. Whether the record is the template's is `--upstream`'s question.

**The merge policy** is `framework.toml`'s `[[merge_policy]]` tables, a repository's declared exception to "an agent
never merges" ([definition-of-done.md](definition-of-done.md), *Who merges and who decides*):

```toml
[[merge_policy]]
who = "coordinator"       # an agent's name: letters, digits, '.', '_' and '-'; one table per agent
module = "ai-studio"      # a template module (applies while it is on) or an installed layer (applies while declared)
when = "its review passed and the gate's sign-off, or a recorded delegation, is on the pull request"
reason = "the ai-studio's coordinator merges after Testing's PASS; its measured runs depend on it"
```

Every key is required and one line of text; a missing or wrong one is refused with its name. `uv run python
tools/framework_config.py merge-policy [path/to/framework.toml]` prints who may merge and when, and what is declared but
not in force; a tool asks `framework_config.may_merge(config, who)`. The sync check prints each policy in force on every
run, as it prints the overrides, and fails a policy whose template module is off or planned (`merge-policy-off`): it
lets nobody merge, and the file would say it did. A person on the roster may still merge anything.

**The harness denies** follow it. Where a harness takes permission rules from a settings file in the repository
(the compatibility matrix says which), `make adapters` (`tools/sync_adapters.py --write`) adds denies for an
agent's merge (`gh pr merge`) and its force-push, and keeps the file's other settings and rules; the `adapters`
stage fails on one that is missing (`permissions`). The merge deny is left out while the merge policy lets that
harness's agent merge: a policy naming the harness's key, or one naming an installed layer's agent, since a deny in
a shared settings file binds every agent the harness runs. The force-push deny is never left out. A deny matches
the command as written, so it is a guard against a slip, not a lock.

A repository that predates the template is brought under it by `init adopt`, not `init new`: [adopting.md](adopting.md).

`uv run python tools/framework_sync.py --upstream` is the other half, and is **not** a stage: it needs the network and git.
It reads the newest `vX.Y.Z` tag of the repository named by `[framework] upstream` in `framework.toml` (`git ls-remote`
on `https://<host>/<owner>/<name>.git`, the host `[framework] upstream` names or github.com for a bare `owner/name`, so
a private one needs git's own credentials for that host), and if the lock is
behind it lists the managed files that would change, appear or go, by running the tag's own `init` read-only, in a child
process with a scrubbed environment (**it executes code from the release**: the trust is whoever can push a `vX.Y.Z` tag
to the upstream, and the child is isolated but not a sandbox). The window counts from the tag's day (an annotated
tag's tagger date, a lightweight tag's commit date). It exits 0 when current or behind for no more than
`max_age_days` (default 14), 1 when behind for longer, and 2 when it could not tell (no git, no tag, no upstream, a
release that is not a payload, a credential git cannot get). Run it by hand or from a scheduled review; it writes
nothing. A `v` tag of another form, such as a fork's `v0.15.1-fork.1`, is not read as a release, and both modes
name it in a `note:` line ([#454](https://github.com/HogJonny-AMZN/ai-first-template/issues/454)).

`uv run python tools/framework_sync.py --update` takes the newest release onto a new local branch,
`template-update/vB`, as one commit, and is **not** a stage either: it writes. It refuses a repository that is not
clean, decides everything before it writes, rolls back a failure, runs no hook, and pushes nothing. A folder its
deletions leave empty goes with them, since git keeps no folder
([#465](https://github.com/HogJonny-AMZN/ai-first-template/issues/465)); one that holds anything else stays. What
it leaves to a person is in [updating.md](updating.md), *With `--update`*.

A test compares this table with the stages the runner has, in both directions and in order: a stage that runs and is not
listed, or listed and not run, fails it.

```text
uv run python tools/check.py            # every stage
uv run python tools/check.py --fast     # the fast stages: what the pre-commit hook runs
uv run python tools/check.py --only docs tests
uv run python tools/check.py --list     # names and commands, runs nothing
```

The `tests` stage runs `pytest` with a temp folder of its own (`--basetemp`), made for the run under
`PYTEST_DEBUG_TEMPROOT` when that is set and the system's temp folder otherwise, and removed when the tests pass; a
failed run keeps it and prints where. A root inside a git repository (it, or a folder above it or above where its links lead, holds a `.git`) fails
the stage, naming both: a test that runs git without a `git init` of its own would find that repository
([#461](https://github.com/HogJonny-AMZN/ai-first-template/issues/461)). Several sessions on one machine, each running a suite, otherwise share pytest's
one folder per user, and a run could fail there with every test passed.

**A kept folder goes after a week.** A run holds a lock on a file in its folder, `in-use.lock`, from the moment the
folder is made until the run ends. One instant is left unheld, between the folder being made and its lock being
taken: the clean-up assumes no gate's clock is more than 7 days ahead of the one that made a folder, which is all
that would make a folder that young look old in that instant.

When the stage starts, it removes the folders earlier runs of the same stage kept more than 7 days ago (`KEPT_DAYS`
in `tools/check.py`), from the same temp root, and says how many in one line. It does so only when that root is the
system's temp folder, the one Python's `tempfile.gettempdir()` names (from `TMPDIR`, `TEMP` or `TMP`, else the
system's default): under a folder `PYTEST_DEBUG_TEMPROOT` names instead, it removes nothing and says `kept
folders are not cleaned up under <root>`. On Windows the system's temp folder is the user's own (not for an
account whose `TEMP` is a shared folder, such as a service's `C:\Windows\Temp`: run the gate there under a
`PYTEST_DEBUG_TEMPROOT` of its own), and the clean-up assumes no one else writes in its root while it runs: `shutil.rmtree` there does not guard against a folder
swapped for a junction while it walks a tree, and would remove what the junction leads to. On POSIX, where `/tmp`
is shared, the removal goes through descriptors of the folder it looked at, which a swap cannot redirect. A
folder is removed only when all of
these hold: its name is the gate's own, `check-<stage>-` and eight of the letters, digits and underscore Python's
`tempfile` uses; it is a folder, not a link or a junction; on POSIX it is the user's own (Windows has no owner check:
each user's temp folder there is their own); it holds only what a run leaves (`t`, `result.xml`, the lock file); its
date is more than 7 days before the clock (a date ahead of the clock is not old); and no process holds its lock. A
folder another gate is using is never removed, however old it looks and whatever the clock says, since the lock
goes only with that gate's process; a folder from a gate before the lock has none, and its date alone decides. A
link inside a kept folder is removed and never followed, and a read-only file with a hard link outside the folder is
never made writable, since the link outside shares its mode: it is left, the rest of the folder still goes, and one
note names what was left. Such a folder stays, with the same note on each run, until the file is removed by hand: the
safe side. The folder removed is the one looked at: one replaced by a link or by another folder after the look is
a note, and nothing is removed through it or counted. On Windows the lock file a removal holds open pins the folder,
which cannot be renamed while a file in it is open; on POSIX the lock file is opened, and the removal goes, through a
descriptor of the folder itself, opened without following a link. The lock file goes last, while it is still held:
on POSIX through that descriptor, on Windows by its name while the folder is pinned (a claim opens it sharing delete;
a running gate holds its own without, so that one can never be removed). The last step then removes only the emptied
folder, by its name, after one more look: one swapped for a link by then is a note. What the clean-up cannot read or
remove (a file held open on Windows, a folder it cannot list) is a note, and the stage goes on.

The clean-up runs beside the stage's command, since removing what a suite that makes repositories left can take
minutes a folder, and the stage waits for it at most a minute after the command ends (`SWEEP_WAIT`); one still
going then goes on until the gate ends, and says so; a note it makes after that is logged as a warning, which
reaches standard error without `-v`. A folder it removes is first renamed with `.removing` at the end of its name,
so a removal cut short is finished by a later run whatever its date, which the removal moves to now.

Several gates' clean-ups can meet over one temp root. A renamed folder is removed only by the clean-up that holds its
lock, which it takes for the removal and gives back last, so two never remove one folder together (on Windows the
second delete of a file is refused while the first is pending), and only the one whose removal took the folder away
counts it. Windows also refuses to rename a folder while another gate's look at it holds it open for an instant: a
refused rename is asked about again, and passed over in silence when another gate now holds the folder, and tried
again for about a second (`SHARED_RETRIES`) before it is a note. A renamed folder, or its lock file, that another
clean-up is deleting is refused to everyone on Windows until the delete ends: such a refusal is looked at again for
about a second, and is no note when the folder is then gone.

**`make test` is the stage alone**: `uv run python tools/check.py --only tests`, with the same folder and the same
clean-up. `uv run pytest` typed by hand still uses pytest's shared folder: give it a `--basetemp` of its own, outside
the repository, when another suite is running. The pytest configuration does not set one: a fixed `--basetemp`
would be one folder for every run in the checkout, and pytest empties it when it starts, so two runs at once would
delete each other's files.

`FRAMEWORK_TESTS=all` in the environment makes the stage run the tests the release proved, which it otherwise
skips with the reason shown ([testing.md](testing.md), *A test the release proved*).

To add a stage: add it to `ALL_STAGES` in `tools/check.py` with its module, add the step to
`.github/workflows/ci.yml`, and add the row above. The parity test and the table test fail until all three agree.

## The layer rules

`framework.toml` `[layers]` names the import packages of the workspace's members from the lowest layer to the highest,
which of them are pure, and which are deliberately outside the order. `tools/boundaries.py` reads the root manifest's
members, reads every member's `src/` with `ast`, and prints each broken rule as `[rule] path:line: detail` (exit 0 clean,
1 findings, 2 unusable arguments or configuration); `tests/test_boundaries.py` runs it, so it is part of the `tests`
stage. The rules within packages are in *Layers* in [python.md](python.md); the rules between members, and a root
`src/` as a finding, in [layout.md](layout.md).

## The renderers

Five tools write a page derived from the repository's own files. Each page is git-ignored or checked for being current, so it
cannot drift from its sources:

| Tool | Writes | `make` | The rules |
| --- | --- | --- | --- |
| `tools/render_journal_index.py` | `Docs/journal/INDEX.md`, the journal's browsable index (git-ignored) | `make journal` | [journal.md](journal.md) |
| `tools/render_board.py` | `Docs/plan/BOARD.md`, the board page from its ticket files (git-ignored) | `make board` | [workflow.md](workflow.md) |
| `tools/render_streams.py` | `Docs/plan/STREAMS.html`, the streams page, with `--page` (git-ignored), from the ticket files on the default branch and the pushed branches; it prints the work streams, or with `--brief` the lines a session reads at its start | `make streams` | [pick-up-where-it-stopped](../../.agents/skills/pick-up-where-it-stopped/SKILL.md) |
| `tools/render_framework_graph.py` | `Docs/knowledge/ai-first-framework-graph.md`, from the graph's data (committed; the `graph` stage holds it current) | none | this file's check runner |
| `tools/render_process_map.py` | `Docs/knowledge/process-map.html`, the process map's page from its data (committed; the `process-map` stage holds it current; the `process-map` module only) | none | the `process-map` skill |

## The transient folder

`.temp/` at the repository's root is the **transient folder**: where a tool puts output and working files that are
never a record. Four things hold of it:

- **Git ignores it.** The seeded `.gitignore` has the line, and a tool that writes there makes the folder ignore
  itself too (a `.gitignore` of `*` inside it), so a repository whose own `.gitignore` lost the line still tracks
  nothing from it.
- **Each tool or purpose has a folder of its own** directly under it, named for the tool, and writes nowhere else
  in it.
- **Nothing in it is a record.** A document that matters is moved out and committed where its kind lives; the docs
  check does not read the folder.
- **It is safe to delete whole**, at any time: every tool that uses it makes what it needs again.

`tools/journal_rollup.py` is its first user. It gathers the **rollup facts** for a week of the journal, or a range of
days, into `.temp/journal-rollup/<folder>/facts.json`, and the `journal-rollup` skill drafts a report beside them.
It writes no page, so it is not in the renderers' table above; before it writes it asks git whether the path is
ignored, and refuses when it is tracked or not ignored. It has no `make` target: the command takes arguments, and
the skill runs it.

## The git hooks

Git cannot ship a hook with a repository: a hook runs only if the clone's `core.hooksPath` names the folder that holds it.
The hooks are in `.githooks/`, and **`make hooks` (once per clone) turns them on**; `make hooks-check` says whether they
are. The check runner prints a reminder when it runs in a checkout where they are not. A hook nobody installed enforces
nothing.

| Hook | Runs | Stops the commit or the push when |
| --- | --- | --- |
| `pre-commit` | `tools/check.py --fast` | A fast stage fails. It checks the working tree, not only what is staged, and the tests are not run here (they take longer than a commit should); CI and `make check` run them |
| `commit-msg` | `tools/check_commit_msg.py` | The message carries an AI attribution, or lacks an accepted sign-off (the owner's, or a roster person's own) when the project requires one |
| `pre-push` | `tools/check_push.py` | The push updates or deletes the default branch (`default_branch` in `project.json`), unless `ALLOW_DEFAULT_PUSH=1` is set for that command |

**The pre-push guard.** Work reaches the default branch through a pull request, so a push to it is refused. When a
push to it is meant, set the variable for that one command: `ALLOW_DEFAULT_PUSH=1 git push ...` in a POSIX shell or
Git Bash, `$env:ALLOW_DEFAULT_PUSH = "1"; git push ...; Remove-Item Env:ALLOW_DEFAULT_PUSH` in PowerShell. Only `1`
allows it; any other value is named in the refusal. The first push that creates the default branch on an empty remote
goes (`init new` ends with one), a push of other branches and of tags goes, and records that cannot say which branch
is the default stop the push, naming the file. Where a `.gitattributes` routes a path through `filter=lfs`, a push the
guard lets go is handed to `git lfs pre-push` with the same arguments and lines, as git-lfs's own hook would hand it:
git runs one `pre-push` hook, so git-lfs's own file is not kept beside it, and `git lfs install` reporting that the
hook exists is expected. A `.gitattributes` that is there and cannot be read is not taken as "no LFS": the push is
handed to `git lfs pre-push` all the same (it does nothing where the push has no LFS objects), and without git-lfs on
the path it stops, naming the file. It is a guard against a slip, not a lock: `--no-verify` skips it and nothing in
CI repeats it; the forge's branch protection is the lock.

**Git LFS's other hooks.** Since `git lfs install` stops at the template's `pre-push` and writes none of its other
three, `make hooks` writes git-lfs's `post-checkout`, `post-commit` and `post-merge` into `.githooks/` where a
`.gitattributes` routes a path through `filter=lfs`, in git-lfs's own shape, and names them in the clone's
`info/exclude`: like `core.hooksPath`, they belong to the clone, so `git status` does not list them and they are
not committed. A hook already there is kept. `make hooks-check` fails, with the reason, where LFS is in use (or an
attributes file cannot be read) and the `pre-push` runs no `git lfs pre-push`, or where one of the three is
missing. It also fails, with or without LFS, where git-lfs's own `pre-push` stands in place of the template's,
which drops the guard on the default branch, and names the way back: `git checkout -- .githooks/pre-push` ([#519](https://github.com/HogJonny-AMZN/ai-first-template/issues/519)).

The commit-message rules are the definition of done's *Identity* section:

- **No AI attribution.** A `Co-Authored-By`, `Assisted-by` or `Generated-by` trailer naming an AI tool, or a `Generated with` /
  `Generated by` footer naming one, is rejected, also when the line starts with `#` (git keeps such a line when the message is
  given with `-m`, so a commented-out attribution would ship). The list of names is a floor in `tools/check_commit_msg.py`;
  add a name when a new tool first appears in a trailer. A human co-author is not rejected, except one who shares a tool's
  name: name them in the message body instead.
- **The sign-off.** When `signoff` is true in `project.json`, the message needs a `Signed-off-by: <name> <email>` that is an
  accepted identity: the owner's, exactly as `project.json` gives them, or a roster person's `name` with one of the `emails`
  on their `[[people]]` row in `framework.toml` (the email without regard to case, the name exactly; a person with no address
  cannot sign). `git commit -s` writes it, using git's `user.name` and `user.email`, so those must be one of them; the
  rejection lists every accepted identity. When the message has one `Signed-off-by:` line the roster does not hold, and
  there is a roster, the rejection adds a line for a newcomer: from the repository's root (the checkout the hook
  checked, named), `uv run python tools/roster_join.py` writes their `[[people]]` row from git's identity and their
  GitHub login, then they stage `framework.toml` and commit again; the pull request that carries the row is how a
  person on the roster accepts them. The tool writes nothing else, and the journal's `journal-author` finding for a
  login not on the roster names it too. A repository with no `framework.toml` accepts the owner alone; one whose
  `framework.toml` cannot be read or is invalid stops the hook rather than narrowing to the owner silently. A `#` line is no sign-off. A merge message (`Merge branch`,
  `Merge pull request`...) and a `fixup!`, `squash!` or `amend!` message need none of their own.

A hook can be bypassed (`git commit --no-verify`). For the **fast stages** that is why CI runs the same stages: the hook is a
convenience that fails early and CI is the enforcement. **The commit-message rules are rechecked on a pull request:**
CI's `commits` job runs `check_commit_msg.py --range` over every commit the pull request brings, so a commit made with
`--no-verify` is caught there ([ci.md](ci.md)). A direct push to the default branch is not checked, and nor is the message
GitHub writes for a squash merge.

### A sign-off is not a signature

`git commit -s` adds a line to the message. It is not a cryptographic signature, so a forge may mark each commit
"Unverified". Signed commits are not asked for. A repository that wants them turns on its forge's rule, and each person
sets up a key; nothing here changes.

## Required checks

`tools/required_checks.py` compares `.github/rulesets/default-branch.json` with the forge's ruleset of the same name
and applies it ([ci.md](ci.md), *Required checks: the ruleset*). It speaks to github.com through `gh`, which must be
installed and signed in; it is no stage of the gate, since a stage that asks a forge fails where there is no network.

| Command | Does | Exit code |
| --- | --- | --- |
| `uv run python tools/required_checks.py` (`--check`) | Reads the file, finds the ruleset, compares them, and asks whether each required check has reported on the head of the branch's open pull request, or else of the default branch. Changes nothing | 0 in place; 1 absent or different, a required check has not reported on that commit, an automated-review rule in the file or on the branch, or there is no file; 2 could not tell, or `--root` is not the top of its repository |
| `uv run python tools/required_checks.py --apply` | The same steps, then creates or updates the ruleset and reads it back. **A person, never an agent.** It asks for the repository's `owner/name` (`--yes` skips the question); `--force` goes past a required check not yet reported, or a commit with no CI run to compare | 0 in place; 1 not confirmed, stopped for a required check not reported or for no run, an automated-review rule in the file, no file, or the forge gives back something else; 2 could not tell or the forge refused |
| `uv run python tools/required_checks.py --print` | Prints the file and where the forge's settings import it. Calls neither `git` nor `gh` | 0 printed; 1 no file; 2 the file cannot be used |

"Could not ask the forge" is always 2, with the forge's own words, and never "absent": a 404 is also a repository
the sign-in cannot see.

## Review policy

`tools/review_policy.py` says which review a pull request earns and whether it is posted and remedied
([the definition of done](definition-of-done.md), *Which review runs*). Like `required_checks.py` it is no stage of the
gate: two of its commands ask the forge.

| Command | Does | Exit code |
| --- | --- | --- |
| `uv run python tools/review_policy.py tier [--base REF]` | Names the review tier from the diff between the merge base and the head (`BASE` and `HEAD` from the environment, else `origin/<default branch>`); on a checkout's own head, a line on stderr when the tree holds work not committed, which the answer does not count | 0 the tier and its reason; 2 could not tell |
| `uv run python tools/review_policy.py request <n>` | Asks the forge's automated review once, after every check passed. A forge write | 0 `requested`, or `refused: <reason>`; 1 `waiting`, `failed` or `already`; 2 could not tell |
| `uv run python tools/review_policy.py remedied <n>` | Reads *Review* in the pull request's body and its review threads; at the head, the checklist against `.github/pull_request_template.md`, *Verified* naming the head when the `make check` box is ticked, at most eight *Decisions* rows when its box is ticked, and the tier worked out. Changes nothing, and fetches nothing | 0 `remedied`; 1 a line for each thing missing (`no tier`, `not posted`, `low tier`, `no checklist`, `no box`, `unticked`, `stale gate`, `too many decisions`, `no reply`); 2 could not tell, a head or base not in the clone among it |

A forge read that fails is tried once more; a request is never sent twice. "Could not tell" is never an answer.

## Line endings

`.gitattributes` keeps text files LF in the repository and native in the working tree, and forces LF for the Makefile and
the hook files: a hook with a carriage return does not run under `sh`, and a Makefile with one does not parse. A test fails
on either.

## An editor holding a tool open (Windows)

`uv run` re-syncs the environment first, and on Windows a file another process holds open cannot be replaced. VS Code's
Ruff extension runs the environment's own `ruff.exe` as its language server, so while the editor is open a re-sync that
updates ruff fails (`failed to remove ... ruff.exe`, access denied), and every stage after it, the hooks and `make board`
with it. The remedy is once per machine: add `"ruff.importStrategy": "useBundled"` to the editor's user settings
(*Preferences: Open User Settings (JSON)*), then run *Ruff: Restart Server*, since the setting is read when the server
starts. The extension then runs the Ruff it ships with and never holds an environment's copy, in every repository on
the machine. Stopping the server (*Ruff: Stop Server*) does not hold: the extension starts another from the same file,
sometimes before the next sync. The extension's Ruff moves with the extension and the gate's with `uv.lock`, so the
two can format a line differently when one moves first; the gate's is the one that decides. `UV_NO_SYNC=1` skips the
re-sync for one shell; it also reaches any repository a tool launches from that shell, so unset it before a proof that
makes one. The gate, the pre-commit hook and the pre-push hook each start `uv run` themselves, and `--no-sync` on the
outer command does not reach them: only `UV_NO_SYNC=1` in the environment does. A sync stopped part-way on `ruff.exe`
can leave the environment without the workspace's own packages, and every command after it fails on an import.

## What is deliberately not here

No hook installer that runs by itself (it would change a clone's configuration unasked), no stage for a tool that is
configured and never run, and no logic in the Makefile or a hook, however small.
