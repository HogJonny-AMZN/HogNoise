"""
Framework: the check runner: every check CI runs, in one command, in CI's order, on every platform.
Package: tools/check

The sequence lives here, in the one language every repository made from the template has, and ``make check`` is a
one-line dispatcher to it (``Docs/standards/tooling.md``). A machine without make loses typing and nothing else.

``stages(root)`` is the stage list, and it is also the CI parity oracle: ``tests/test_tooling.py`` asserts that
``.github/workflows/ci.yml`` runs these same commands in this same order, so local green and CI green cannot drift
apart.
A stage belongs to a module of ``framework.toml`` and is in the list only while that module is ``on``: the hygiene check
runs when ``hygiene`` is on, the log-format check and the tests when ``python-uv`` is, the graph check when ``graph``
is, the process map's check when ``process-map`` is, the adapters check when ``harness-adapters`` is. The sync check
belongs to the core.

Every fast stage runs even after one fails (a run that stops at the first failure hides the others and turns one
fix-and-rerun cycle into several). A stage that is not fast, the tests, is not started once a fast one has failed:
a finding that took a second to make is not left above minutes of test output, and the summary says the stage was
not run.
``--keep-going`` runs it anyway. The summary names the stages that failed and, for each, the command that runs it
alone. A stage that cannot be started at all (``uv`` is missing) is a failed stage with its reason, not a traceback.

The tests run with a temp folder of their own (``--basetemp``), made for the run and removed when they pass. Without
one, every ``pytest`` of one user on one machine shares ``pytest-of-<user>`` and its ``pytest-current`` link, and two
that finish together race on it: on Windows the stage then failed with every test passed. The folder is under
``PYTEST_DEBUG_TEMPROOT`` when that is set, else the system's temp folder, and never inside the repository, where a
test's ``git`` would find the repository's own ``.git`` above it. A failed run keeps its folder and prints where.
pytest writes its result report (``--junit-xml``) into that folder when its session finishes; a failed run with
none stopped before it could name a test, and the stage says so rather than leave a bare FAIL (#579). The
option is the gate's alone: CI runs the bare command, and in a gate run it takes the place of a ``--junitxml``
a project's own pytest options name.

Run standalone (exit code 0 every stage passed, 1 a stage failed, 2 the arguments or the configuration are unusable)::

    uv run python tools/check.py [--fast] [--only NAME ...] [--keep-going] [--list] [-v] [--root PATH]

``--fast`` runs only the stages cheap enough for a pre-commit hook (everything but the tests, and the template's
``payload``); ``--list`` prints the stage names and commands and runs nothing; ``--only`` runs the named stages.
"""

from __future__ import annotations

import argparse
import logging as _logging
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import framework_config as fc
import log_setup

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.check"
__version__ = "0.4.2"
__updated__ = "2026-12-16"
_LOGGER = _logging.getLogger(_MODULE_NAME)

#: The repository root: the parent of the folder this file is in.
ROOT = Path(__file__).resolve().parent.parent
#: pytest's option for the folder its temp folders are made in; it empties that folder when it starts.
BASETEMP = "--basetemp"
#: pytest's own variable for where its temp folders go. A run's own folder is made under it when it is set.
TEMPROOT_ENV = "PYTEST_DEBUG_TEMPROOT"
#: pytest's option for the result report it writes when its session finishes, and nowhere before: a run that
#: failed with none stopped before it could name a test (#579).
RESULT_REPORT = "--junit-xml"
#: The report's name in the run's own folder, beside its base temp.
RESULT_NAME = "result.xml"
#: pytest's exit code for a command line or configuration it refused; it says why itself, and writes no report.
USAGE_ERROR = 4
#: What a run that wrote no result report is told, after its own output. A worker that dies leaves a report
#: (xdist names the crash); pytest itself dying, or never starting its session, does not.
NO_RESULT = (
    "pytest wrote no result: it stopped before its session finished, so the output above may name no test "
    "(pytest itself died, or could not start: see any error above). Run the stage again alone."
)


@dataclass(frozen=True)
class Stage:
    """One check: a label, the argv to run, why it is here, the module that owns it, and whether it is fast.

    :param name: Short label shown in the progress output, the summary and ``--only``.
    :param argv: The command, as an argv and never a shell string, so that no platform disagrees about quoting.
    :param why: One line saying what a failure of this stage means.
    :param module: The ``framework.toml`` module that must be ``on`` for the stage to run.
    :param fast: Whether a pre-commit hook may run it (the tests, and the template's ``payload`` stage, are not).
    :param own_temp: Whether the command is a ``pytest`` that runs with a temp folder of its own, added to the argv
        when the stage runs and never part of ``argv`` here, which is the command CI runs.
    """

    name: str
    argv: tuple[str, ...]
    why: str
    module: str
    fast: bool = True
    own_temp: bool = False


#: Every stage the framework knows, in the order they run. CI runs them in this order, as separate steps, so a failure
#: names its stage in the CI log; the cheapest and most informative come first, the tests last.
ALL_STAGES: tuple[Stage, ...] = (
    Stage("lint", ("uv", "run", "ruff", "check", "."), "Coding standards: Docs/standards/python.md", "core"),
    Stage(
        "format",
        ("uv", "run", "ruff", "format", "--check", "."),
        "Formatting, so that diffs stay about content. Fix with: make format",
        "core",
    ),
    Stage(
        "docs",
        ("uv", "run", "python", "tools/check_docs.py"),
        "Documentation drift: the definition of done's 'nothing is drifting', mechanised",
        "core",
    ),
    Stage(
        "hygiene",
        ("uv", "run", "python", "tools/check_hygiene.py"),
        "No identifier on the project's list in any tracked file",
        "hygiene",
    ),
    Stage(
        "log-format",
        ("uv", "run", "python", "tools/check_log_format.py"),
        "Log calls use f-strings: Docs/standards/python.md",
        "python-uv",
    ),
    Stage(
        "graph",
        ("uv", "run", "python", "tools/render_framework_graph.py", "--check"),
        "The framework graph is well formed and its page is current",
        "graph",
    ),
    Stage(
        "process-map",
        ("uv", "run", "python", "tools/render_process_map.py", "--check"),
        "The process map's data is well formed and its page is current",
        "process-map",
    ),
    Stage(
        "adapters",
        ("uv", "run", "python", "tools/sync_adapters.py", "--check"),
        "The harness adapters and skills mirrors are the generated ones, and no enabled harness lacks a passing probe",
        "harness-adapters",
    ),
    Stage(
        "sync",
        ("uv", "run", "python", "tools/framework_sync.py", "--check"),
        "A managed file differs from the lock without an override, or is missing",
        "core",
    ),
    Stage(
        "tests",
        ("uv", "run", "pytest", "-q"),
        "Behaviour. Hardware the runner lacks is skipped with a reason, never silently",
        "python-uv",
        fast=False,
        own_temp=True,
    ),
    Stage(
        "payload",
        ("uv", "run", "python", "scripts/check_payload.py"),
        "The template's own: the payload's lint and suite, when payload/ differs from main (ledger P-22)",
        "payload-suite",
        fast=False,
    ),
)


def stages(root: Path = ROOT, *, fast: bool = False) -> tuple[Stage, ...]:
    """The stages that run in ``root``: those whose module is ``on`` in its ``framework.toml``, only the fast ones if
    asked.

    :param root: The repository root.
    :param fast: Keep only the stages a pre-commit hook may run.
    :raises fc.ConfigError: ``framework.toml`` is missing or invalid.
    """
    modules = fc.load_framework(root / "framework.toml").modules
    chosen = tuple(s for s in ALL_STAGES if modules.get(s.module) == "on" and (s.fast or not fast))
    _LOGGER.info(f"stages for {root}: {', '.join(s.name for s in chosen)}{' (fast)' if fast else ''}")
    return chosen


def shell_form(argv: Sequence[str]) -> str:
    """An argv as it would be typed at a shell: an argument with a space is double-quoted, so the echo can be pasted.

    Printing ``-m not gpu`` bare would look like the command that ran and not be.
    """
    return " ".join(f'"{a}"' if " " in a else a for a in argv)


def own_temp_root() -> Path:
    """Where a run's own temp folder is made: ``PYTEST_DEBUG_TEMPROOT`` when set and not empty, else the system's."""
    return Path(os.environ.get(TEMPROOT_ENV) or tempfile.gettempdir())


def _repository_holding(folder: Path) -> Path | None:
    """The nearest folder at or above ``folder`` with a ``.git`` in it, or ``None``: above the path as given, which
    a tool handed it walks, and above where its links lead, where git runs (#467's review). A path whose links
    cannot be followed (a loop) is read as given."""
    given = Path(os.path.abspath(folder))
    try:
        led = folder.resolve()
    except (OSError, RuntimeError):  # a loop: RuntimeError before Python 3.13
        led = given
    for start in dict.fromkeys((given, led)):
        for place in (start, *start.parents):
            if os.path.lexists(place / ".git"):
                return place
    return None


def make_own_temp(label: str) -> Path:
    """Make, and return, a folder no other run has: under ``PYTEST_DEBUG_TEMPROOT`` when set, else the system's temp.

    :param label: A word for the folder's name, so that a kept one says what left it.
    :raises OSError: The machine has no usable temp folder, or the temp root is missing, is not a folder, cannot
        be written to, or is inside a git repository (it or a folder above it holds a ``.git``). The message names
        the root when there is one, so that a caller never asks for it again.
    """
    root = own_temp_root()  # raises when no temp folder is usable at all: there is no root to name
    inside = _repository_holding(root)
    if inside is not None:  # a fixture running git with no `git init` of its own would find that one (#461)
        where = f"it is inside the repository at {inside}"
        raise OSError(f"under {root}: {where}; set {TEMPROOT_ENV} to a folder outside any checkout")
    try:
        return Path(tempfile.mkdtemp(prefix=f"check-{label}-", dir=root))
    except OSError as e:
        raise OSError(f"under {root}: {e}") from e


def drop_own_temp(folder: Path, *, keep: bool) -> None:
    """Remove a run's own temp folder, or keep it and say where when the run failed and its leavings are evidence.

    git's read-only object files are removed too (Windows will not delete a read-only file, and a suite that makes
    repositories leaves many). A folder that still cannot be removed (a file in it is open) is a note, never a
    failed stage.
    """
    if keep:
        print(f"    kept, with what the run left: {folder}", flush=True)
        return

    def writable(func: Callable[..., object], name: str, error: object) -> None:
        # rmtree also reports what is not a delete (a folder it could not open or list, with os.open or os.scandir):
        # calling that again with the name alone is a TypeError, so only a delete is tried again
        if func not in (os.unlink, os.rmdir):
            raise error[1] if isinstance(error, tuple) else error  # onerror gives exc_info, onexc the exception
        os.chmod(name, stat.S_IWRITE)
        func(name)

    try:
        if sys.version_info >= (3, 12):
            shutil.rmtree(folder, onexc=writable)
        else:  # onexc is new in 3.12; a repository's tools may run on 3.11
            shutil.rmtree(folder, onerror=writable)
    except OSError as e:
        print(f"    note: could not remove {folder}: {e}", file=sys.stderr)


#: How long git may take to say which tree a run measures; a slower answer is "could not tell".
GIT_TIMEOUT = 30
_OID_RE = re.compile(r"[0-9a-f]{7,64}")
#: Every untracked file by name, and no submodule left out, whatever the machine's git configuration says: a new test
#: hidden by ``status.showUntrackedFiles=no`` would be read by the stages and reported as a clean tree.
_STATUS = ("git", "status", "--porcelain=v2", "--branch", "--untracked-files=all", "--ignore-submodules=none")
#: The paths whose working copy is not the index's or is untracked, NUL-separated and unquoted, for the print below.
_CHANGED = ("git", "ls-files", "-z", "--modified", "--others", "--exclude-standard")
#: The same status NUL-separated, for the submodules' paths: without ``-z`` git C-quotes a name outside ASCII (#470).
_STATUS_Z = ("git", "status", "--porcelain=v2", "-z", "--untracked-files=all", "--ignore-submodules=none")


@dataclass(frozen=True)
class Tree:
    """The tree a run measures. ``label`` is what the verdict prints; ``print`` is compared and never printed: the
    status text (which holds the staged content's ids) and the size and time of each changed or untracked file, so a
    second edit to a file that was already dirty is a different tree with the same label; the same again for each
    submodule whose work tree is changed, whose line in the status does not change with a second edit (#470)."""

    label: str
    print: tuple[Any, ...] = ()


def tree_state(root: Path, run: Callable[..., Any] = subprocess.run) -> Tree | None:
    """Which tree a run measures. Its label is ``1a2b3c4 (clean)``, ``1a2b3c4 (dirty: 2 paths)`` or ``no commit yet
    (clean)``. Three outcomes, never two: ``None`` when ``root`` is not the top of a git checkout (git is not asked),
    a tree, and a tree labelled ``an unknown tree (<why>)`` when git could not say, which is never "clean".

    A path counts when it is changed, staged, unmerged or untracked; an ignored one does not."""
    if not (root / ".git").exists():
        return None

    def unknown(why: str) -> Tree:
        _LOGGER.info(f"which tree {root} is at could not be told: {why}")
        return Tree(f"an unknown tree ({why})")

    def ask(argv: tuple[str, ...], *, raw: bool = False, where: Path = root) -> Any:
        """git's answer, or ``_CouldNotTell`` with the reason; bytes when ``raw``, for paths the disk is asked about."""
        if where != root and not where.is_dir():  # else the run's error reads as a git that is not there
            raise _CouldNotTell(f"the submodule folder {where.relative_to(root).as_posix()} is not there")
        try:
            # UTF-8 with replacement, not the machine's encoding: a path or a message that encoding cannot read
            # would raise UnicodeDecodeError here and end the gate over a line that only informs. Paths to be
            # looked up are bytes instead: a name decoded with replacement is another name (#464)
            text = {} if raw else {"encoding": "utf-8", "errors": "replace"}
            done = run(list(argv), cwd=where, capture_output=True, timeout=GIT_TIMEOUT, check=False, **text)
        except FileNotFoundError:
            raise _CouldNotTell("git is not installed") from None
        except subprocess.TimeoutExpired:
            raise _CouldNotTell(f"git did not answer in {GIT_TIMEOUT} seconds") from None
        except OSError as e:
            raise _CouldNotTell(f"git could not be run ({type(e).__name__})") from None
        if done.returncode != 0:
            stderr = done.stderr or ""
            said = (stderr.decode("utf-8", "replace") if isinstance(stderr, bytes) else stderr).strip().splitlines()
            raise _CouldNotTell(f"git {argv[1]} exited {done.returncode}" + (f": {said[0]}" if said else ""))
        return done.stdout or (b"" if raw else "")

    def changed_files(where: Path, prefix: str) -> list[tuple[str, int | None, int | None]]:
        """Each changed or untracked file under ``where`` with its size and mtime, named from ``root``."""
        files = []
        for raw_name in filter(None, ask(_CHANGED, raw=True, where=where).split(b"\0")):
            name = os.fsdecode(raw_name)
            try:
                found = os.lstat(where / name)
                files.append((prefix + name, found.st_size, found.st_mtime_ns))
            except (OSError, ValueError):  # deleted, or unreadable: that is its state, and it is compared as such
                files.append((prefix + name, None, None))
        return files

    def submodules(where: Path, status: str, prefix: str, prints: list[Any]) -> None:
        """Fold in each submodule whose work tree git marks changed (``S.M.``) or holding untracked files
        (``S..U``): its own status and its files, and its own such submodules, since a second edit inside it changes
        neither its line in ``status`` nor the file list above (#470). Their paths are read NUL-separated, as git
        wrote them, and never unquoted."""

        def dirty(fields: list[str]) -> bool:
            return len(fields) > 2 and fields[2].startswith("S") and (fields[2][2] == "M" or fields[2][3] == "U")

        if not any(dirty(line.split(" ", 3)) for line in status.splitlines() if line[:2] in ("1 ", "2 ")):
            return  # the common case: no second call to git
        records = ask(_STATUS_Z, raw=True, where=where).split(b"\0")
        names = []
        index = 0
        while index < len(records):
            record = os.fsdecode(records[index])
            index += 1
            kind = record[:2]
            if kind == "2 ":
                index += 1  # a rename's next record is its old path
            if kind not in ("1 ", "2 "):
                continue
            fields = record.split(" ", 9 if kind == "2 " else 8)
            if dirty(fields):
                names.append(fields[-1])
        for name in names:
            inner = where / name
            text = ask(_STATUS, where=inner)
            prints.append((prefix + name, text, tuple(sorted(changed_files(inner, f"{prefix}{name}/")))))
            submodules(inner, text, f"{prefix}{name}/", prints)

    try:
        status = ask(_STATUS)
        lines = status.splitlines()
        oid = next((ln.split(" ", 2)[2] for ln in lines if ln.startswith("# branch.oid ")), "")
        if oid == "(initial)":
            commit = "no commit yet"
        elif _OID_RE.fullmatch(oid):
            commit = oid[:7]
        else:
            return unknown("git status named no commit")
        paths = sum(1 for ln in lines if ln and not ln.startswith("#"))
        files = changed_files(root, "") if paths else []
        inside: list[Any] = []
        if paths:
            submodules(root, status, "", inside)
    except _CouldNotTell as e:
        return unknown(str(e))
    words = "clean" if not paths else f"dirty: {paths} path" + ("s" if paths != 1 else "")
    return Tree(f"{commit} ({words})", (status, tuple(sorted(files)), tuple(inside)))


class _CouldNotTell(Exception):
    """git did not answer; the message is why."""


def run_stage(stage: Stage, root: Path) -> tuple[bool, float]:
    """Run one stage with its output going straight through to the console. Returns (passed, seconds)."""
    # flushed, so that the header comes out before the child's output when stdout is a pipe
    print(f"\n=== {stage.name} " + "=" * max(4, 60 - len(stage.name)), flush=True)
    argv, folder = stage.argv, None
    if stage.own_temp:
        try:
            folder = make_own_temp(stage.name)
        except OSError as e:  # not run in the shared root after all: the race would be back without a word
            print(f"    {shell_form(argv)}", flush=True)
            print(f"    could not make a temp folder for {stage.name}: {e}", file=sys.stderr)
            _LOGGER.info(f"stage {stage.name}: FAILED, no temp folder: {e}")
            return False, 0.0
        argv = (*argv, BASETEMP, str(folder / "t"))  # pytest empties its base temp: a folder inside ours, not ours
        argv = (*argv, RESULT_REPORT, str(folder / RESULT_NAME))  # beside it, kept with it when the run fails
    print(f"    {shell_form(argv)}", flush=True)
    started = time.perf_counter()
    keep = False
    try:
        try:
            code: int | None = subprocess.run(argv, cwd=root, check=False).returncode
        except OSError as e:  # the command could not be started at all: uv is not installed, say
            print(f"    could not start {argv[0]!r}: {e}", file=sys.stderr)
            code = None
        passed = code == 0
        keep = code is not None and not passed
        if keep and code != USAGE_ERROR and folder is not None and not (folder / RESULT_NAME).is_file():
            # on a line of its own: a run that died mid-line leaves the cursor after its progress dots
            print(f"\n    {NO_RESULT}", file=sys.stderr, flush=True)
    finally:  # an interrupt too: a folder nobody was told about is never left
        if folder is not None:
            drop_own_temp(folder, keep=keep)
    elapsed = time.perf_counter() - started
    _LOGGER.info(f"stage {stage.name}: {'passed' if passed else 'FAILED'} in {elapsed:.2f}s")
    return passed, elapsed


def hooks_note(root: Path) -> str:
    """A one-line reminder when this is a git checkout whose hooks are not installed and this is not CI; else empty."""
    if os.environ.get("CI") or not (root / ".git").exists():
        return ""
    import install_hooks

    try:
        state = install_hooks.status(root)
        why = install_hooks.reason(state, root)
    except install_hooks.HooksError as e:  # a reminder is never worth failing the run for
        _LOGGER.info(f"could not tell whether the hooks are installed: {e}")
        return ""
    if state == "installed":
        return ""
    if why:  # a state make hooks does not fix says what does (#519)
        return f"note: the git hooks: {state}: {why}"
    return "note: the git hooks are not installed; run: make hooks"


def main(argv: list[str] | None = None) -> int:
    """Run the stages, print a summary, and return 0 when every stage passed, 1 when one failed, 2 when unusable
    (130 when interrupted)."""
    try:
        return _run(argv)
    except KeyboardInterrupt:  # Ctrl-C ends the run with the conventional code, not a traceback
        print("\ncheck: interrupted", file=sys.stderr)
        return 130


def _run(argv: list[str] | None) -> int:
    for stream in (sys.stdout, sys.stderr):  # a stage's name or reason is never worth a crash on a narrow console
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fast", action="store_true", help="only the stages a pre-commit hook may run")
    parser.add_argument("--only", nargs="+", metavar="NAME", help="run only the named stages")
    parser.add_argument(
        "--keep-going",
        action="store_true",
        help="run the stages that are not fast (the tests) even after a fast stage failed",
    )
    parser.add_argument("--list", action="store_true", help="print the stage names and commands; run nothing")
    parser.add_argument("--root", type=Path, default=ROOT, help="the repository to check (default: this one)")
    parser.add_argument("-v", "--verbose", action="store_true", help="log what was decided to standard error")
    args = parser.parse_args(argv)
    log_setup.configure(args.verbose)
    root = args.root.resolve()
    if not root.is_dir():
        print(f"check: cannot run: {root} is not a directory", file=sys.stderr)
        return 2
    try:
        chosen = stages(root, fast=args.fast)
    except fc.ConfigError as e:
        print(f"check: cannot run: {e}", file=sys.stderr)
        return 2
    if args.only:
        unknown = sorted(set(args.only) - {s.name for s in chosen})
        if unknown:
            print(
                f"check: cannot run: no such stage here: {', '.join(unknown)} (the stages are "
                f"{', '.join(s.name for s in chosen) or 'none'})",
                file=sys.stderr,
            )
            return 2
        chosen = tuple(s for s in chosen if s.name in args.only)
    if not chosen:  # a gate that runs nothing and passes is the failure the docs check's corpus rule exists for
        print("check: no stage is enabled (framework.toml modules are all off); nothing was checked", file=sys.stderr)
        return 2
    if args.list:
        for stage in chosen:
            print(f"{stage.name}\t{shell_form(stage.argv)}")
        return 0

    print(f"check: {root}")
    before = tree_state(root)
    results: list[tuple[Stage, bool | None, float]] = []
    for stage in chosen:
        fast_failed = any(ran.fast and passed is False for ran, passed, _ in results)
        if not stage.fast and not args.keep_going and fast_failed:
            _LOGGER.info(f"stage {stage.name}: not run, a fast stage failed")
            results.append((stage, None, 0.0))
            continue
        results.append((stage, *run_stage(stage, root)))
    failed = [stage.name for stage, passed, _ in results if passed is False]
    not_run = [stage.name for stage, passed, _ in results if passed is None]
    print("\n" + "=" * 68)
    for stage, passed, elapsed in results:
        if passed is None:
            print(f"  SKIP  {stage.name:<11}      -    not run: a fast stage failed (--keep-going runs it anyway)")
            continue
        print(f"  {'PASS' if passed else 'FAIL'}  {stage.name:<11} {elapsed:6.2f}s   {stage.why}")
    total = sum(elapsed for _, _, elapsed in results)
    print("=" * 68)
    after = tree_state(root)
    # the tree the verdict is about, beside it: a count pasted from here carries the commit it was taken at
    at = ""
    if before is not None or after is not None:
        first, last = (tree.label if tree else "no checkout" for tree in (before, after))
        at = f" at {first}" + ("" if last == first else f", then {last}")
    note = hooks_note(root)
    if note:
        print(note)
    if after != before:  # framework ledger 41: a proof run while its inputs were edited proves neither
        same = before is not None and after is not None and before.label == after.label
        how = " (the same paths, with other contents)" if same else ""
        print(f"note: the tree changed during the run{how}, so this is the result of neither: run it again")
    if failed:
        skipped = f"; not run: {', '.join(not_run)}" if not_run else ""
        print(f"FAILED: {', '.join(failed)}{skipped}{at}   ({total:.2f}s total)")
        # the finding is above, under the stage's header; this shows it again without the rest, in the same root
        alone = ("uv", "run", "python", "tools/check.py", *(() if root == ROOT else ("--root", str(root))))
        for name in failed:
            print(f"  to run {name} alone: {shell_form(alone)} --only {name}")
        return 1
    print(f"All {len(results)} stages passed{at}   ({total:.2f}s total)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
