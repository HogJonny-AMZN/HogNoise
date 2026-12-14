"""
Framework: the pre-push guard: a push to the default branch is refused unless ALLOW_DEFAULT_PUSH=1 is set for it.
Package: tools/check_push

Run by the ``pre-push`` git hook. Git hands the hook the remote's name and URL as arguments, and one line per ref on
standard input: ``<local ref> <local object> <remote ref> <remote object>``. Work reaches the default branch through a
pull request, so a line whose remote ref is ``refs/heads/<default branch>`` is refused, updating it or deleting it,
unless ``ALLOW_DEFAULT_PUSH`` is exactly ``1`` in the push's environment (any other value allows nothing, and the
refusal says so). The default branch is the one the repository's records name, ``default_branch`` in
``project.json``; it is never assumed.

The rules that are choices, and why:

- **The first push that creates the default branch goes** (the remote object is all zeros): ``init new`` ends with
  ``git push -u origin <default branch>`` to an empty remote, and a new repository has no pull request to go
  through.
- **Records that cannot say which branch is the default stop the push** (exit 2), naming the file, unless
  ``ALLOW_DEFAULT_PUSH=1`` is set: guessing ``main`` would let a push to ``trunk`` through. A push of tags alone does
  not read them.
- **A malformed line stops the push** (exit 2): it is an error, not a smaller push.
- **Git LFS.** Git has one ``pre-push`` hook, and git-lfs needs it to upload a push's objects. Where any
  ``.gitattributes`` the repository has routes a path through ``filter=lfs``, a push this guard lets go is handed to
  ``git lfs pre-push`` with the same arguments and lines, and its exit code is the hook's; without ``git-lfs`` on the
  path, the push stops as git-lfs's own hook stops it. A refused push never reaches it. An attributes file that is
  there and cannot be read is "could not tell", never "no LFS": the push is handed to ``git lfs pre-push`` all the
  same (it does nothing where the push has no LFS objects), and without ``git-lfs`` it stops (exit 2), naming the
  file, since going on could leave a push's objects behind.

The hook can be bypassed (``git push --no-verify``), and nothing in CI repeats it: it is a guard against a slip, not a
lock. A forge's branch protection is the lock. Run standalone (exit code 0 the push goes, 1 refused, 2 the input or
the records are unusable; any other code is git-lfs's)::

    uv run python tools/check_push.py [-v] [--root PATH] REMOTE URL < lines
"""

from __future__ import annotations

import argparse
import logging as _logging
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

import framework_config as fc
import log_setup

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.check_push"
__version__ = "0.1.2"
__updated__ = "2026-12-07"
_LOGGER = _logging.getLogger(_MODULE_NAME)

ROOT = Path(__file__).resolve().parent.parent

#: The variable that lets one push to the default branch go, and the only value that does.
ALLOW_VARIABLE = "ALLOW_DEFAULT_PUSH"
ALLOW_VALUE = "1"
BRANCH_PREFIX = "refs/heads/"
_OBJECT_RE = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")  # SHA-1 or SHA-256
_LFS_FILTER_RE = re.compile(r"(?<!\S)filter=lfs(?!\S)")
HOW_TO_ALLOW = (
    f"  to push to it anyway, set {ALLOW_VARIABLE}={ALLOW_VALUE} for that one command:",
    f"    {ALLOW_VARIABLE}={ALLOW_VALUE} git push ...                (a POSIX shell, Git Bash)",
    f'    $env:{ALLOW_VARIABLE} = "{ALLOW_VALUE}"; git push ...; Remove-Item Env:{ALLOW_VARIABLE}   (PowerShell)',
)
LFS_MISSING = (
    "This repository is configured for Git LFS but 'git-lfs' was not found on your path. Install it, or remove "
    "filter=lfs from .gitattributes."
)

#: Runs a command in a folder with the given standard input; returns None when the command cannot be started.
Runner = Callable[[list[str], Path, str | None], "subprocess.CompletedProcess[str] | None"]


class PushError(Exception):
    """What git handed the hook cannot be read."""


@dataclass(frozen=True)
class PushedRef:
    """One line git hands a ``pre-push`` hook."""

    local_ref: str
    local_sha: str
    remote_ref: str
    remote_sha: str

    @property
    def deletes(self) -> bool:
        """The push deletes the remote ref (git sends the zero object as the local one)."""
        return set(self.local_sha) == {"0"}

    @property
    def creates(self) -> bool:
        """The remote ref does not exist yet (git sends the zero object as the remote one)."""
        return set(self.remote_sha) == {"0"} and not self.deletes


def parse_refs(text: str) -> list[PushedRef]:
    """The refs of a push, one per non-blank line of ``text``.

    :raises PushError: a line is not four fields, or a field that names an object does not.
    """
    refs: list[PushedRef] = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        fields = line.split()
        if len(fields) != 4 or not all(_OBJECT_RE.fullmatch(fields[i]) for i in (1, 3)):
            raise PushError(f"line {number} of what git sent is not '<ref> <object> <ref> <object>': {line!r}")
        refs.append(PushedRef(*fields))
    return refs


def _allow_problem(env: Mapping[str, str]) -> str | None:
    """None when the variable allows a push to the default branch; else why not, for the refusal."""
    value = env.get(ALLOW_VARIABLE, "")
    if value == ALLOW_VALUE:
        return None
    if value:
        return f"  {ALLOW_VARIABLE} is {value!r}, which allows nothing: only {ALLOW_VALUE} does"
    return ""


def refusals(refs: list[PushedRef], default_branch: str, env: Mapping[str, str]) -> list[str]:
    """One message per ref the push may not change: an update or a deletion of the default branch, unless the
    variable allows it. A push that creates the default branch on the remote goes."""
    problem = _allow_problem(env)
    if problem is None:
        return []
    target = BRANCH_PREFIX + default_branch
    found: list[str] = []
    for ref in refs:
        if ref.remote_ref != target or ref.creates:
            continue
        verb = "deletes" if ref.deletes else "updates"
        message = f"this push {verb} {default_branch}, the default branch: work reaches it through a pull request"
        found.append(message + (f"\n{problem}" if problem else ""))
    return found


def run(argv: list[str], cwd: Path, text: str | None) -> subprocess.CompletedProcess[str] | None:
    """Run a command to completion with ``text`` as its standard input; None when it cannot be started."""
    try:
        return subprocess.run(argv, cwd=cwd, input=text, capture_output=True, text=True, check=False)
    except OSError as e:
        _LOGGER.info(f"could not start {argv[0]}: {e}")
        return None


def _routes_lfs(root: Path, name: str) -> bool | None:
    """Whether the attributes file ``name`` routes a path through Git LFS: ``False`` when there is no such file,
    ``None`` when it is there and cannot be read."""
    try:
        text = (root / name).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return False
    except OSError as e:
        _LOGGER.warning(f"{name} cannot be read, so whether it routes a path through Git LFS is unknown: {e}")
        return None
    lines = (ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    if any(_LFS_FILTER_RE.search(ln) for ln in lines):
        _LOGGER.info(f"{name} routes a path through Git LFS")
        return True
    return False


def lfs_answer(root: Path, runner: Runner = run) -> tuple[bool | None, list[str]]:
    """Whether any ``.gitattributes`` of the repository routes a path through Git LFS (a commented-out line does not),
    with the attributes files that could not be read. The answer is ``None`` when none that was read does and one
    could not be read: could not tell, which is never "no"; the list is empty unless it is ``None``.

    The root's file is read first and answers alone when it routes a path through LFS, since listing the others walks
    the working tree, on every push. ``git lfs track`` run in a folder writes that folder's ``.gitattributes``, so git
    lists them; where git cannot, the root's is read alone. A file that is not there routes nothing.
    """
    root_says = _routes_lfs(root, ".gitattributes")
    if root_says:
        return True, []
    unread = [] if root_says is not None else [".gitattributes"]
    listed = runner(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", ":(glob)**/.gitattributes"],
        root,
        None,
    )
    names = listed.stdout.split("\0") if listed is not None and listed.returncode == 0 else []
    for name in dict.fromkeys(name for name in names if name and name != ".gitattributes"):
        says = _routes_lfs(root, name)
        if says:
            return True, []
        if says is None:
            unread.append(name)
    return (None, unread) if unread else (False, [])


def _hand_to_lfs(
    remote: str, url: str, text: str, root: Path, runner: Runner, stderr: TextIO, missing: str = LFS_MISSING
) -> int:
    """Run ``git lfs pre-push`` as git-lfs's own hook would, and return its exit code; ``missing`` is said, with exit
    2, when git-lfs is not installed."""
    _LOGGER.info(f"handing the push to git lfs pre-push {remote} {url}")
    done = runner(["git", "lfs", "pre-push", remote, url], root, text)
    if done is None or (done.returncode != 0 and "not a git command" in (done.stderr or "")):
        print(f"\n{missing}\n", file=stderr)
        return 2
    if done.stdout:
        print(done.stdout, end="", file=stderr)
    if done.stderr:
        print(done.stderr, end="", file=stderr)
    return done.returncode


def check(
    remote: str,
    url: str,
    text: str,
    root: Path,
    env: Mapping[str, str],
    runner: Runner = run,
    stderr: TextIO = sys.stderr,
) -> int:
    """Decide the push git described in ``text``; returns the hook's exit code."""
    try:
        refs = parse_refs(text)
    except PushError as e:
        print(f"pre-push: cannot run: {e}", file=stderr)
        return 2
    allowed = env.get(ALLOW_VARIABLE, "") == ALLOW_VALUE
    _LOGGER.info(f"push to {remote}: {len(refs)} ref(s); {ALLOW_VARIABLE} allows the default branch: {allowed}")
    if any(r.remote_ref.startswith(BRANCH_PREFIX) for r in refs):
        try:
            branch = fc.load_project(root / "project.json").default_branch
        except (fc.ConfigError, OSError) as e:
            if not allowed:
                print(f"pre-push: cannot tell which branch is the default: {e}", file=stderr)
                print("  fix project.json, or:", file=stderr)
                print("\n".join(HOW_TO_ALLOW), file=stderr)
                return 2
            print(f"pre-push: {ALLOW_VARIABLE}={ALLOW_VALUE}, so the push goes unread: {e}", file=stderr)
        else:
            found = refusals(refs, branch, env)
            for message in found:
                print(f"pre-push: refused: {message}", file=stderr)
            if found:
                print("\n".join(HOW_TO_ALLOW), file=stderr)
                return 1
            if allowed and any(r.remote_ref == BRANCH_PREFIX + branch and not r.creates for r in refs):
                print(f"pre-push: pushing {branch}, the default branch: allowed by {ALLOW_VARIABLE}=1", file=stderr)
    lfs, unread = lfs_answer(root, runner)
    if lfs:
        return _hand_to_lfs(remote, url, text, root, runner, stderr)
    if lfs is None:  # could not tell: git-lfs's own hook does nothing where the push has no LFS objects
        named = ", ".join(unread)
        print(
            f"pre-push: {named} cannot be read, so whether this push carries Git LFS objects is unknown; it goes "
            "through git lfs pre-push, which does nothing where there are none",
            file=stderr,
        )
        missing = (
            f"pre-push: stopped: {named} cannot be read and git-lfs is not on your path, so this push could leave "
            "its Git LFS objects behind. Make the file readable, or install git-lfs."
        )
        return _hand_to_lfs(remote, url, text, root, runner, stderr, missing)
    return 0


def main(
    argv: list[str] | None = None,
    stdin: TextIO | None = None,
    env: Mapping[str, str] | None = None,
    runner: Runner = run,
    stderr: TextIO | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("remote", help="the remote's name, as git hands it to the hook")
    parser.add_argument("url", help="the remote's URL, as git hands it to the hook")
    parser.add_argument("--root", type=Path, default=ROOT, help="the repository whose records apply (default: this)")
    parser.add_argument("-v", "--verbose", action="store_true", help="log what was read to standard error")
    args = parser.parse_args(argv)
    log_setup.configure(args.verbose)
    text = (sys.stdin if stdin is None else stdin).read()
    return check(
        args.remote,
        args.url,
        text,
        args.root.resolve(),
        os.environ if env is None else env,
        runner,
        sys.stderr if stderr is None else stderr,
    )


if __name__ == "__main__":
    sys.exit(main())
