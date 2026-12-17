---
name: set-up-this-machine
description: Get this clone ready to work in on this machine, from a missing uv to a doctor that exits 0 and the person seeing the venv active, by following tooling.md's Set up this machine. Use when a uv command is not found, when the repository's root has no .venv, or when a person asks to set up the machine or the clone.
---

# set-up-this-machine

**This project's additions** go in `project.md` in this skill's folder, when it has any. When that file is there, read
it before you follow this skill: an extension adds rules and never weakens these. To relax or contradict a rule here,
override this file in `framework.toml` with a reason that names the rule.

A clone on a machine that has never worked in it has no `.venv`, and the machine may have no `uv`, which every command
here runs through. This skill takes the clone from there to a doctor that exits 0, and leaves the last look, the venv
active, to the person.

## 1. When it applies

- A `uv` command is not found: the shell says there is no such command. A harness or a permission check refusing a
  command is not that; say it to the person as a refusal, and do not install anything because of it.
- The repository's root has no `.venv`.
- A person asks to set up the machine or the clone.

## 2. Follow the page

The steps are [Set up this machine](../../../Docs/standards/tooling.md#set-up-this-machine) in `tooling.md`. Follow
them in order, with the commands the page gives. This skill does not repeat them, so the page is the one place they
change; what follows is only what an agent adds.

## 3. Step 1

Run it, and say what it found: the version and the floor, or that `uv` is not there.

When it is not found, look in the installer's folder before step 2: a `uv` installed after the shell started is not
on the shell's path. The folder is `UV_INSTALL_DIR` when that is set, and otherwise the page's:
`%USERPROFILE%\.local\bin` on Windows (in Git Bash, `$HOME/.local/bin`, as *After an install* says),
`~/.local/bin` elsewhere. When `uv` is there, run its `--version` by its full path and say that it is installed but
not on this shell's path; then go on with that folder on the path, as *After an install* says, with no install. When
it is not there, step 2.

## 4. Installing

Install only on the person's yes. Show the line for the machine's system from the page's step 2: the system the
harness reports, or, when it reports none, an `OS` environment variable of `Windows_NT` for Windows, and otherwise
what `uname` names. Say what the line does: it downloads `uv`'s installer from its publisher and runs it, for this
user only. Then wait. On a yes, run it. When the harness or a permission check refuses it, give the person the line
to run, and wait for them to say it ran.

## 5. After an install

The shell the harness started still has the path it had before, and a harness's shell state does not carry from one
command to the next. So for the rest of the session, put `uv`'s folder first on the path in each command, in that
same command. The folder is the one the installer reported it installed to (`~/.local/bin` by default, which
`UV_INSTALL_DIR` changes):

- PowerShell: `$env:Path = "<folder>;$env:Path"; <command>`
- a POSIX shell: `PATH="<folder>:$PATH" <command>`
- Git Bash on Windows, the shell many harnesses run there: the same, with the folder in POSIX form, since the colon
  after a drive letter splits the path there. `cygpath -u "<folder>"` gives it (`C:\Users\me\.local\bin` becomes
  `/c/Users/me/.local/bin`), and the default folder is `$HOME/.local/bin`; Git Bash expands no `%USERPROFILE%`.

A full path to `uv` alone is not enough: the doctor and the git hooks find `uv` by name. Tell the person that a new
terminal, or a restarted editor, finds `uv` without this.

## 6. Steps 3 to 5

Run each, and report the line of its output that shows it passed or failed. A failure stops the setup there: give the
page's advice for it when the page has some, and follow the [find-the-cause](../find-the-cause/SKILL.md) skill when it
has none.

## 7. Step 6

Step 6 is the person's. Say what they should see, in their shell and in VS Code, as the page's step 6 describes it,
and ask them what they saw. Never report the venv as checked before they have said so.

## 8. The summary

End with one line per step, each `done`, `the person's` (with what they said), or `failed`.
