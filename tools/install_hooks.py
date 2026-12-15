"""
Framework: install the git hooks: point this clone at ``.githooks/`` and make the hook files executable.
Package: tools/install_hooks

Git has no way to ship a hook with a repository: a hook runs only if the clone's ``core.hooksPath`` names the folder
that
holds it. The hooks are in ``.githooks/`` (``pre-commit`` runs the fast stages of ``tools/check.py``; ``commit-msg``
runs ``tools/check_commit_msg.py``; ``pre-push`` runs ``tools/check_push.py``, which refuses a push to the default
branch), and this tool is the one step per clone that turns them on. A hook nobody installed
enforces nothing, which is why ``--check`` exists (and why the check runner prints a reminder when they are missing).

**Git LFS** (#519). Where a ``.gitattributes`` routes a path through ``filter=lfs``, git-lfs needs four hooks in the
folder ``core.hooksPath`` names. Its ``pre-push`` is the template's own: ``tools/check_push.py`` hands every push it
lets go to ``git lfs pre-push``, and ``git lfs install`` then stops at that file and writes none of the other three.
So this tool writes git-lfs's ``post-checkout``, ``post-commit`` and ``post-merge`` where they are missing, in
git-lfs's own shape, and names them in the clone's ``info/exclude`` so ``git status`` does not list them: like
``core.hooksPath`` itself, they belong to the clone, and a tracked copy would need an attributes line every repository
owns to keep its line endings. ``--check`` fails, naming the reason, where LFS is in use (or an attributes file cannot
be read, which is "could not tell", never "no") and the ``pre-push`` there runs no ``git lfs pre-push``: a push would
then upload pointers without their objects. It also fails, with or without LFS, where git-lfs's own ``pre-push``
stands in place of the template's (``pre-push-replaced``): that one uploads the objects but drops the guard on the
default branch, so the way back is to restore the template's, which runs ``git lfs pre-push`` itself.

Run standalone (exit code 0 installed, 1 ``--check`` found them not installed, 2 this is not a git checkout or git
cannot be run)::

    uv run python tools/install_hooks.py [--check] [-v] [--root PATH]
"""

from __future__ import annotations

import argparse
import logging as _logging
import os
import subprocess
import sys
from pathlib import Path

import check_push
import log_setup

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.install_hooks"
__version__ = "0.3.0"
__updated__ = "2026-12-13"
_LOGGER = _logging.getLogger(_MODULE_NAME)

ROOT = Path(__file__).resolve().parent.parent

#: The folder the hooks live in, relative to the root, and the hooks the framework ships.
HOOKS_DIR = ".githooks"
HOOKS = ("pre-commit", "commit-msg", "pre-push")
#: git-lfs's hooks other than ``pre-push``, which this tool writes where a ``.gitattributes`` uses Git LFS.
LFS_HOOKS = ("post-checkout", "post-commit", "post-merge")
#: git-lfs 3's guard line, as it writes it: without ``git-lfs`` on the path the hook stops with this message.
_LFS_GUARD = (
    """command -v git-lfs >/dev/null 2>&1 || {{ printf >&2 "\\n%s\\n\\n" "This repository is configured for Git LFS """
    """but 'git-lfs' was not found on your path. If you no longer wish to use Git LFS, remove this hook by deleting """
    """the '{name}' file in the hooks directory (set by 'core.hookspath'; usually '.git/hooks')."; exit 2; }}"""
)
#: Why ``--check`` fails, for the states that need more than their name.
REASONS = {
    "lfs-pre-push-missing": (
        "the pre-push hook runs no git lfs pre-push, and Git LFS is in use (or an attributes file cannot be read, so "
        "it may be), so a push could upload LFS pointers without their objects; restore the template's {dir}/pre-push"
    ),
    "lfs-hooks-missing": "Git LFS is in use and git-lfs's {missing} not in {dir}/; run: make hooks",
    "pre-push-replaced": (
        "{dir}/pre-push is git-lfs's own, which runs git lfs pre-push but drops the guard on the default branch; "
        "restore the template's: git checkout -- {dir}/pre-push (it runs git lfs pre-push itself)"
    ),
}


def lfs_hook_text(name: str) -> str:
    """The hook git-lfs writes for ``name``: ``#!/bin/sh``, its guard line, then ``git lfs <name> "$@"``."""
    return f'#!/bin/sh\n{_LFS_GUARD.format(name=name)}\ngit lfs {name} "$@"\n'


def _commands(text: str) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]


def _runs_lfs_pre_push(text: str) -> bool:
    """Whether a ``pre-push`` hook runs ``git lfs pre-push`` as the template means it to: the template's ``exec`` into
    ``tools/check_push.py``, which hands every push it lets go to it. git-lfs's own is ``_is_git_lfs_pre_push``."""
    return any(ln.startswith("exec uv run python tools/check_push.py") for ln in _commands(text))


def _is_git_lfs_pre_push(text: str) -> bool:
    """Whether a ``pre-push`` hook is git-lfs's own in place of the template's: it runs ``git lfs pre-push`` and not
    ``tools/check_push.py``. The hooks test and updating.md refuse it, since it drops the default branch's guard."""
    return 'git lfs pre-push "$@"' in _commands(text) and not _runs_lfs_pre_push(text)


def _lfs(root: Path) -> bool | None:
    """Whether a ``.gitattributes`` of ``root`` routes a path through Git LFS; None when one cannot be read."""
    answer, unread = check_push.lfs_answer(root)
    if answer is None:
        _LOGGER.warning(f"{', '.join(unread)} cannot be read, so whether this repository uses Git LFS is unknown")
    return answer


def _lfs_state(root: Path, lfs: bool | None) -> str | None:
    """The state the ``pre-push`` and the Git LFS hooks put ``root`` in, or None when they are as they should be."""
    try:
        pre_push = (root / HOOKS_DIR / "pre-push").read_bytes().decode("utf-8", errors="replace")
    except OSError as e:
        raise HooksError(f"cannot read {HOOKS_DIR}/pre-push: {e}") from e
    if _is_git_lfs_pre_push(pre_push):
        return "pre-push-replaced"
    if lfs is False:
        return None
    if not _runs_lfs_pre_push(pre_push):
        return "lfs-pre-push-missing"
    if lfs and not all((root / HOOKS_DIR / name).is_file() for name in LFS_HOOKS):
        return "lfs-hooks-missing"
    return None


def reason(state: str, root: Path = ROOT) -> str:
    """What ``state`` means, for ``--check``'s line; empty for a state whose name says it."""
    missing = [name for name in LFS_HOOKS if not (root / HOOKS_DIR / name).is_file()]
    said = ", ".join(missing) + (" hook is" if len(missing) == 1 else " hooks are")
    return REASONS.get(state, "").format(dir=HOOKS_DIR, missing=said)


class HooksError(Exception):
    """This is not a git checkout, or git cannot be run."""


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    except OSError as e:
        raise HooksError(f"cannot run git: {e}") from e


def status(root: Path = ROOT) -> str:
    """Whether the hooks are installed in ``root``.

    :raises HooksError: git cannot be run, or fails for a reason other than the setting not being there.
    :returns: ``installed``; ``not-git`` (no ``.git``); ``not-configured`` (``core.hooksPath`` is not ``.githooks``);
        ``missing-files`` (a hook file is absent); or ``not-executable`` (a hook file lacks the execute bit, POSIX
        only; git-lfs's hooks count only where Git LFS is in use); ``pre-push-replaced`` (the ``pre-push`` is
        git-lfs's own, which drops the default branch's guard, whether or not LFS is in use);
        ``lfs-pre-push-missing`` (Git LFS is in use, or may be, and the ``pre-push`` hook runs no ``git lfs
        pre-push``); or ``lfs-hooks-missing`` (Git LFS is in use and one of ``LFS_HOOKS`` is absent).
    """
    if not (root / ".git").exists():
        return "not-git"
    configured = _git(root, "config", "--local", "--get", "core.hooksPath")
    if configured.returncode not in (0, 1):  # 1 is "the key is not set"; anything else is git failing
        raise HooksError(f"git config failed: {configured.stderr.strip() or configured.returncode}")
    if configured.returncode == 1 or configured.stdout.strip() != HOOKS_DIR:
        return "not-configured"
    files = [root / HOOKS_DIR / name for name in HOOKS]
    if not all(f.is_file() for f in files):
        return "missing-files"
    lfs = _lfs(root)
    # git-lfs's hooks count only where LFS is in use: that is where install makes them executable. Elsewhere git runs
    # a left-over that is not executable as no hook at all, and counting it made status and install loop (#519)
    lfs_files = [root / HOOKS_DIR / name for name in LFS_HOOKS if (root / HOOKS_DIR / name).is_file()] if lfs else []
    if os.name != "nt" and not all(os.access(f, os.X_OK) for f in files + lfs_files):
        return "not-executable"
    return _lfs_state(root, lfs) or "installed"


def _write_lfs_hooks(root: Path) -> list[str]:
    """Write git-lfs's ``LFS_HOOKS`` that are missing, executable, and name every one in the clone's
    ``info/exclude``; returns the names written. A hook already there is kept, whoever wrote it.

    :raises HooksError: a hook or the exclude file cannot be written, or git cannot say where the exclude file is.
    """
    written = []
    try:
        for name in LFS_HOOKS:
            path = root / HOOKS_DIR / name
            if os.path.lexists(path) and not path.is_file():  # a dangling link or a folder: never written through
                raise OSError(f"{name} is there and is not a file (a dangling link, or a folder)")
            if not path.is_file():
                with path.open("x", encoding="utf-8", newline="\n") as f:  # never over one made since the look
                    f.write(lfs_hook_text(name))
                written.append(name)
            path.chmod(path.stat().st_mode | 0o111)
    except OSError as e:
        raise HooksError(f"cannot write git-lfs's hooks in {HOOKS_DIR}/: {e}") from e
    where = _git(root, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude")
    if where.returncode != 0 or not where.stdout.strip():
        raise HooksError(f"git cannot say where info/exclude is: {where.stderr.strip() or where.returncode}")
    exclude = Path(where.stdout.strip())
    try:
        # bytes, never decoded: the file is the person's, in whatever encoding they wrote it (#519's review)
        held = exclude.read_bytes() if exclude.is_file() else b""
        lines = {line.rstrip(b"\r") for line in held.split(b"\n")}
        wanted = [f"/{HOOKS_DIR}/{name}".encode() for name in LFS_HOOKS]
        wanted = [line for line in wanted if line not in lines]
        if wanted:
            exclude.parent.mkdir(parents=True, exist_ok=True)
            with exclude.open("ab") as f:
                f.write((b"" if not held or held.endswith(b"\n") else b"\n") + b"".join(w + b"\n" for w in wanted))
    except (OSError, ValueError) as e:
        raise HooksError(f"cannot add git-lfs's hooks to {exclude}: {e}") from e
    return written


def install(root: Path = ROOT) -> str:
    """Set ``core.hooksPath``, make the hook files executable and, where Git LFS is in use, write git-lfs's
    ``LFS_HOOKS`` that are missing; returns the status afterwards, ``installed`` or what ``status`` says is still
    wrong (``lfs-pre-push-missing``: a ``pre-push`` that runs no ``git lfs pre-push`` is not this tool's to replace).

    :raises HooksError: this is not a git checkout, git cannot be run, a hook file is missing or cannot be made
        executable (in which case the configuration is left as it was), or git-lfs's hooks or the exclude file cannot
        be written (git-lfs's hooks written before it stay: they are git-lfs's own shape, and the next run keeps them).
    """
    if not (root / ".git").exists():
        raise HooksError(f"{root} is not a git checkout (no .git)")
    missing = [name for name in HOOKS if not (root / HOOKS_DIR / name).is_file()]
    if missing:
        raise HooksError(f"{HOOKS_DIR}/ has no {', '.join(missing)}")
    for name in HOOKS:  # first, so that a failure leaves the clone as it was and not pointed at unusable hooks
        path = root / HOOKS_DIR / name
        try:
            path.chmod(path.stat().st_mode | 0o111)
        except OSError as e:  # a read-only checkout, say
            raise HooksError(f"cannot make {path} executable: {e}") from e
    if _lfs(root):
        written = _write_lfs_hooks(root)
        _LOGGER.info(f"Git LFS is in use: wrote {', '.join(written) or 'none'} of git-lfs's {', '.join(LFS_HOOKS)}")
    done = _git(root, "config", "--local", "core.hooksPath", HOOKS_DIR)
    if done.returncode != 0:
        raise HooksError(f"git config failed: {done.stderr.strip()}")
    _LOGGER.info(f"core.hooksPath set to {HOOKS_DIR} in {root}; made {', '.join(HOOKS)} executable")
    return status(root)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="report whether the hooks are installed; change nothing")
    parser.add_argument("--root", type=Path, default=ROOT, help="the repository (default: this one)")
    parser.add_argument("-v", "--verbose", action="store_true", help="log what was done to standard error")
    args = parser.parse_args(argv)
    log_setup.configure(args.verbose)
    root = args.root.resolve()
    try:
        if args.check:
            state = status(root)
            if state == "not-git":
                raise HooksError(f"{root} is not a git checkout (no .git)")
        else:
            state = install(root)
        why = reason(state, root)
    except HooksError as e:
        print(f"hooks: cannot run: {e}", file=sys.stderr)
        return 2
    print(f"hooks: {state}" + (f": {why}" if why else ""))
    return 0 if state == "installed" else 1


if __name__ == "__main__":
    sys.exit(main())
