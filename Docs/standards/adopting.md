# Adopting a repository that predates the template

**Status:** Living. Managed by the template: a repository's copy must match, so do not edit it here; propose a change to the
template. `init adopt` brings an existing repository under the template without losing anything it owns. A repository made
with `init new` never needs it; this is for the ones that were written first and learned the practices the hard way.

**This project's additions** go in `adopting-project.md` beside this file, when it has any: an extension adds rules and
never weakens these. To relax or contradict a rule here, override this file in `framework.toml` with a reason that names
the rule.

## What adoption is, and is not

It is **one reviewable diff**: the template's managed files are added or reconciled, the lock records what the template
would write, and every file where the repository differs on purpose carries an **override** with a reason. After it,
`tools/framework_sync.py --check` passes, `--upstream` can tell the repository when the template has moved on, and
`init new` over the result changes nothing.

It does not rewrite the repository's own documents, code or history, run `uv sync` or the repository's checks, commit, or push.
A project-owned file (a README, `pyproject.toml`, the board, the handoff) is **never overwritten**: if it is absent it is
seeded, and if it is present it is left alone.

## Keep a findings log

Adoption meets a repository the template has never seen, so this procedure will be wrong somewhere. Keep the findings
log from the first step, as [updating.md](updating.md) describes it (*Keep a findings log*): each place this guide or
the report was wrong, unclear or silent, with the step, what it said, what was true, what was done and the evidence. The
adoption's pull request (step 5) carries it as *Template findings*, or "none", and on the owner's go it is filed upstream
as one issue.

## The steps

1. **Answers.** An `answers.json` in the `project.json` schema: the name, slug, owner, default branch, whether commits are
   signed off, and any identifiers the hygiene check must refuse. The owner may carry a `login`, which `project.json`
   keeps; `adopt` seeds no roster from it (unlike `init new`), so add the owner's `[[people]]` row by hand
   ([journal.md](journal.md), *The roster*) if you want authorship checked.
2. **The report (nothing is written).** From the template's checkout:
   `uv run python payload/tools/init.py adopt --target <the repository> --answers answers.json [--off specimens]`.
   Each file the template would write is one of: `identical` (already what the template would write), `differs` (a managed or
   parametrised file with other content, with how many lines), `missing` (would be added), `seed-present` / `seed-absent` (a
   project-owned file the repository has / lacks), `skipped` (its module is off) or `blocked` (a file where a directory
   belongs, a symlinked folder that leaves the repository, a name that differs only in capitalisation, an unknown token, no
   rule: resolve it first). The report starts with the counts, then the `differs` files largest first, then the rest counted
   per folder (`-v` lists every file; `--json` gives every entry). `--diff PATH` shows how one file differs. Run it on a
   **copy** the first time, read the `differs` list, and decide per file.
3. **Leave out what does not apply.** `--off MODULE` leaves a module off (a repository with code of its own turns
   `specimens` off, so the mock members are neither added nor reported). A module the seeded documents link to (`journal`,
   `python-uv`, `graph`, `harness-adapters`) cannot be off: the report says so as `blocked`. Turning `specimens` off also
   drops the seeded `[layers]` table, which names the mock members: if the repository already has workspace members the
   table is written from their packages **in alphabetical order, a placeholder**, and the apply says to set the real
   order (see *Layers* in `python.md`). **A root `src/` is layout debt**: the report names its packages, the boundary
   test fails on it (`legacy-src`) until they move into members, and no `[layers]` is written from it. A package at the
   root (a flat layout), or a root manifest that builds a project, is the same debt, `legacy-root`: the report names
   each package at the root, and says when `pyproject.toml` builds a project, by the boundary test's own rule, so the
   report and the gate name the same folders. Moving them is
   the repository's own change, by the steps in `updating.md`, "0.7.0: the repository layout". **A member manifest
   without `[project] authors`** (or an entry without a name or an email) is a finding of the same test, `no-authors`,
   for an app or a package; add them by hand.
4. **Apply.** On the root of a clean git working tree (it refuses otherwise, so that the adoption is one diff, and it refuses
   a path the repository's `.gitignore` would hide from that commit, such as `*.lock` or a generated folder): the same command with
   `--apply`. It adds what is missing, seeds what is absent, writes `project.json`, `framework.toml` (the repository must not
   have one yet) and `framework.lock`, and for each `differs` file records an override: `adopted: differs from template X;
   reconcile`. `--take PATH` (repeatable) or `--take-all` takes the template's version of a differing file instead.
   **Expect to take nearly every differing framework Python file.** A differing `.py` file that the template's own
   files use is never kept, and the template's tests use nearly all of its tools. That is the owner's call ("Keep it,
   say it"): some of those files break when kept, by a changed behaviour or signature that no static scan could see,
   and the rest are caution. So take them with `--take-python`, which takes every differing `.py` file and keeps the
   documents, and carry the repository's changes over after, each as its own change. **Review the report's differing
   documents too**: the template's tests read many of them (the standards, the skills, `AGENTS.md`), so a kept one can
   fail those tests, and `--apply` does not refuse to keep a document.
   How it finds the Python files it refuses to keep:
   - The report names each as `depended on`, with the files that use it (`imported by`, or `loaded by its path by`),
     and `--apply` refuses until it is taken. Kept, the repository's version would meet files written against the
     template's, and their tests would fail at collection on the day of adoption, with the sync check clean.
   - A user is a `.py` file that holds the template's bytes after the adoption, a seeded one included.
   - An import between two differing files keeps both or takes both: kept, the pair is the repository's own; split,
     one meets the template's version of the other. So taking a file refuses a kept differing file whose own bytes
     use it (`taking X leaves Y, kept, importing the template's X`), and one report names the whole set to take, a
     chain included, so you never take, re-run and take again.
   - A module is matched by its name: its dotted path under a `src/` folder, elsewhere its file's stem (`check_docs`)
     or its folder's and its stem (`tools.check_docs`).
   - A path is read only where it is used: the strings ending a `/` chain
     (`ROOT / "Docs" / "standards" / "examples" / "tool_root_logging.py"`), a string given to a loader or a subprocess
     (`spec_from_file_location`, `run_path`, `Path`, `open`, `subprocess.run`), and a string in an argv list
     (`[sys.executable, "tools/x.py"]`). A path in a docstring, a dict key, an f-string, a list of names or a
     command's text is a mention, not a use.
   - A differing `.py` file whose module cannot be named that way (a `conftest`, a package outside a `src/` folder, a
     file in a folder below another that holds the template's Python, a name two of its files share), or whose own
     bytes do not parse, is named as `depended on` too and refused the same way: what uses it cannot be told, which
     is not a no.
   - Not seen: a module named by a computed string (`importlib.import_module`, `__import__`); a file run in a
     subprocess by a module name (`-m`) or a path built at run time; a path built with `joinpath` or run through
     `os.system`; a Python file run by a file that is not
     Python (a `Makefile`, a workflow, a hook's settings); a path written as data and used elsewhere (a list of
     names a test walks); an import that a module of the same name elsewhere on the path (the repository's own, the
     standard library's) answers first; the repository's own Python files, which the template does not
     manage, that import a file taken; and a differing document the template's code reads, which is kept.
5. **Commit it on a branch** and open one pull request, with *Template findings*: the findings log, or "none". Nothing
   was committed for you.
6. **Reconcile the overrides, one at a time.** Each is a decision, and each is its own commit:
   - *take the template's*: copy it over, delete the override (the sync check calls a stale override a finding);
   - *extend*: the repository only adds rules; move them into the extension the base names (`python-project.md`
     beside `python.md`, `project.md` in a skill's folder), copy the template's base over, delete the override. An
     update never touches an extension;
   - *keep the repository's*: it contradicts or relaxes a rule of the template's; leave the override and make its
     reason name that rule. A reason that says only "reconcile" is a to-do, not a reason;
   - *improve the template*: the repository's version is better; propose it to the template and take it back when it lands.
7. **The ruleset file.** The apply seeds `.github/rulesets/default-branch.json` where the repository has none
   (`seed-absent` in the report): the checks a merge requires, by the names the seeded workflow reports them
   under. An adopted repository's workflow is its own, so check its leg names against your own workflow first
   (`uv run python tools/required_checks.py` names a required check that the commit it reads has not reported),
   correct the
   file, and then a person, never an agent, runs `uv run python tools/required_checks.py --apply`
   ([ci.md](ci.md), *Required checks: the ruleset*). It speaks to github.com only: on another forge, import the file
   by hand ([#473](https://github.com/HogJonny-AMZN/ai-first-template/issues/473)).

## What the files mean afterwards

`framework.lock` holds the **template's** hash of every managed and parametrised file, including the ones the repository
overrides, so an override is a standing difference from the template and not a difference from the lock. The sync check lists
every override in force on every run; a growing list is the repository drifting.

An override is the repository's own text, and the checks treat it so: the neutrality check (no managed document names a
harness) does not read an overridden file, and a test that pins the framework's wording of a document skips, with the
reason shown, while that document is overridden (`tests/pins.py`, `@pins("Docs/standards/workflow.md")`). The skip ends
when the override does. What an override cannot excuse is a generated adapter (an enabled harness's pointer file holds no text of its
own) or a skills mirror: override the canonical `.agents/skills/` file and regenerate the mirror instead.

## When it refuses

- the target is not the root of a git working tree, or has uncommitted changes (commit or stash first);
- it already has a `framework.toml` or a `framework.lock` (it is adopted, made, or half adopted: to take a newer release into one, see [updating.md](updating.md); after a failed
  adoption restore the tree first);
- the `.gitignore` would hide a file the adoption writes (change the rule, or `git add -f` after);
- a file is blocked (the report names it);
- a differing Python file the template's own files use, one the scan cannot tell about, or one that uses a file
  taken, would be kept (the report names each as `depended on`): take it, or take them all with `--take-python`;
- the root manifest cannot be read, or the root or a folder at it cannot be listed, so the layout debt cannot be told;
- `--take` names a file that does not differ, or `--off` names a module that cannot be off.

Nothing is written when it refuses. If a write fails part-way (exit 2) the files are written in this order: the added and
seeded files, `project.json`, `framework.toml`, and the lock last, so no lock ever claims files that are not there. `git
status` shows what was written; put the tree back with `git stash -u` (or `git clean -fd` and `git checkout .`) and run adopt
again. A file that appears after the plan was made is never replaced, and an existing file keeps its permissions when the
template's version is taken.
