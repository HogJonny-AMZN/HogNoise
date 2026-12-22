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

A run holds a lock on a file in its folder (``in-use.lock``) from the moment the folder is made until it is dropped.
When the stage starts, it removes the folders earlier runs of the same stage kept more than ``KEPT_DAYS`` days ago,
from the same temp root, when that root is the system's temp folder (under another, which others could write in, it
removes nothing and says so): only a folder named as the gate names its own (``check-<stage>-`` and mkdtemp's eight
characters), a real folder and not a link, on POSIX the user's own (Windows has no owner check: a user's temp folder
is their own), holding nothing a run does not leave, and whose lock no process holds. A folder another gate is using
is never removed, whatever its date and whatever the clock says; a link is removed and never followed, and a
read-only file with a hard link outside the folder is never made writable. What the clean-up cannot read or remove is
a note, and never fails the stage. It runs beside the stage's command, since a folder can take minutes to remove, and
renames a folder before removing it, so a removal cut short is finished later. It removes a renamed folder while
holding that folder's lock, so two gates' clean-ups never remove one folder together.

Run standalone (exit code 0 every stage passed, 1 a stage failed, 2 the arguments or the configuration are unusable)::

    uv run python tools/check.py [--fast] [--only NAME ...] [--keep-going] [--list] [-v] [--root PATH]

``--fast`` runs only the stages cheap enough for a pre-commit hook (everything but the tests, and the template's
``payload``); ``--list`` prints the stage names and commands and runs nothing; ``--only`` runs the named stages.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import logging as _logging
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, TypeVar

import framework_config as fc
import log_setup

if sys.platform == "win32":
    import _winapi
    import msvcrt
else:
    import fcntl

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.check"
__version__ = "0.5.0"
__updated__ = "2026-12-18"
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
#: How many days a folder a failed run kept stays in the temp root: a later run of the same stage removes one older,
#: when it starts. A week, so a failure can be come back to after a weekend, and the root does not fill.
KEPT_DAYS = 7
#: The file a run holds locked in its own folder for as long as it runs: a folder whose lock another process holds is
#: in use, whatever its date says, and is never removed. The lock goes with the process, so a run that died frees it.
LOCK_NAME = "in-use.lock"
#: What a run leaves in its own folder, and what each is. A folder holding anything else was not left by a run alone.
_LEFT_BY_A_RUN = {"t": "folder", RESULT_NAME: "file", LOCK_NAME: "file"}
#: How a lock another process holds is refused: EACCES or EDEADLOCK from msvcrt, EAGAIN (EWOULDBLOCK) from flock.
_HELD = frozenset({errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK})
#: What an old kept folder is renamed to end with before it is removed. mkdtemp never puts a dot in a name, so only the
#: clean-up makes one, after its checks: a removal cut short (a file held open, the gate ended) is finished by a later
#: run whatever the folder's date, which the removal itself moves to now.
GONE_SUFFIX = ".removing"
#: How often, and how far apart in seconds, the clean-up tries again a rename or a removal Windows refused because
#: another gate's look at the folder held it open for an instant, or a look at a renamed folder or its lock file refused
#: while another clean-up's delete of it is pending: about a second in all.
SHARED_RETRIES = 20
SHARED_PAUSE = 0.05
#: The lock file each folder this process made holds open, by folder, from ``make_own_temp`` to ``release_own_temp``.
_HOLDING: dict[Path, IO[bytes]] = {}
#: What ``_looked_again`` returns: whatever the look it is given returns.
_T = TypeVar("_T")
#: Whether a folder can be removed through a descriptor of its own, never through a link swapped in for it after it
#: was looked at: POSIX with descriptor-relative calls, and an rmtree that guards against links. Windows pins a
#: claimed folder instead, by the lock file its removal holds open (``_claim``).
_AT_FD = (
    hasattr(os, "O_DIRECTORY")
    and hasattr(os, "O_NOFOLLOW")
    and shutil.rmtree.avoids_symlink_attacks
    and os.scandir in os.supports_fd
    and os.unlink in os.supports_dir_fd
    and os.open in os.supports_dir_fd
)
#: Windows' ``CreateFile`` share mode that lets others read, write and delete (FILE_SHARE_READ, WRITE and DELETE), and
#: its disposition that opens a file or makes it (OPEN_ALWAYS): a claim's lock file (``_sharing_delete``).
_SHARE_ALL = 0x1 | 0x2 | 0x4
_OPEN_ALWAYS = 4
#: How long a stage waits, after its command ends, for the clean-up running beside it. It removes folders while the
#: command runs; one that outlasts this goes on until the gate ends, and a later run finishes what it did not.
SWEEP_WAIT = 60.0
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
    """Where a run's own temp folder is made: ``PYTEST_DEBUG_TEMPROOT`` when set and not empty, else the system's.
    Absolute and normalised (no ``..``), as ``mkdtemp`` makes the folders it names, so that a folder made under it is
    the same path wherever it is compared."""
    return Path(os.path.abspath(os.environ.get(TEMPROOT_ENV) or tempfile.gettempdir()))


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

    The folder is marked in use (``in-use.lock``) as soon as it is made, and stays so until ``release_own_temp`` or
    ``drop_own_temp`` is given it: empty and dated now, it would otherwise be an old kept folder to a gate whose
    clock runs more than ``KEPT_DAYS`` days ahead.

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
        folder = Path(tempfile.mkdtemp(prefix=f"check-{label}-", dir=root))
    except OSError as e:
        raise OSError(f"under {root}: {e}") from e
    handle = _hold(folder)  # at once: the instant between the two is the one a skewed clock could still meet
    if handle is not None:
        _HOLDING[folder] = handle
    return folder


def drop_own_temp(folder: Path, *, keep: bool) -> None:
    """Remove a run's own temp folder, or keep it and say where when the run failed and its leavings are evidence.
    Either way the run's mark on it is given back first.

    git's read-only object files are removed too (Windows will not delete a read-only file, and a suite that makes
    repositories leaves many). A folder that still cannot be removed (a file in it is open) is a note, never a
    failed stage.
    """
    release_own_temp(folder)
    if keep:
        print(f"    kept, with what the run left: {folder}", flush=True)
        return
    error = _remove_tree(folder)
    if error is not None:
        print(f"    note: could not remove {folder}: {error}", file=sys.stderr)


def _is_link(path: str | Path) -> bool:
    """Whether ``path`` is a symbolic link or a Windows junction, or cannot be told (then it is taken for one)."""
    try:
        st = os.lstat(path)
    except OSError:
        return True  # a path that cannot be read is not changed through
    return _links(st)


def _links(st: os.stat_result) -> bool:
    """Whether ``st``, a look that did not follow links, found a symbolic link or a Windows junction. A clean-up asks
    this of the look it already has: a second look could find the path gone and take it for a link."""
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _links_inside(folder: Path) -> dict[tuple[int, int], int]:
    """How many names each file under ``folder`` has under it, by its device and file number; links to folders are
    counted as names and never followed. A folder that cannot be listed is passed over: its names are not counted,
    so a file linked from it counts as linked from outside, the safe way to be wrong."""
    counts: dict[tuple[int, int], int] = {}
    stack = [folder]
    while stack:
        try:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    st = os.lstat(entry.path)
                    if stat.S_ISDIR(st.st_mode) and not _is_link(entry.path):
                        stack.append(Path(entry.path))
                    else:
                        counts[(st.st_dev, st.st_ino)] = counts.get((st.st_dev, st.st_ino), 0) + 1
        except OSError:  # a folder it cannot list, or an lstat failed partway through one: the names not counted
            continue  # make more files count as linked from outside, which are left as they are: the safe side
    return counts


def _remove_tree(folder: Path, *, spare: str | None = None, looked: os.stat_result | None = None) -> OSError | None:
    """Remove ``folder`` and everything in it, read-only files included and links never followed (rmtree removes a
    link, not what it leads to). Returns the error that stopped it, or ``None`` when it is gone.

    A read-only file is made writable to be removed (Windows will not delete it otherwise), unless it has a hard link
    outside ``folder``, which shares its mode: then it is left as it is, the rest is still removed, and the error
    names what was left. ``spare`` is a name directly in ``folder`` left in place, with ``folder`` itself: the lock
    file a removal holds open until it ends, which Windows cannot delete while it is open. ``looked`` is the folder
    as the clean-up looked at it: on POSIX the removal then goes through a descriptor of the folder itself, and
    ``spare`` goes too, last, while it is still held (``_remove_at``)."""
    if looked is not None and _AT_FD:
        return _remove_at(folder, looked, spare)
    inside: dict[tuple[int, int], int] | None = None  # counted when first needed: most trees have no hard link
    left: list[str] = []  # read-only files with a hard link outside, not made writable

    def writable(func: Callable[..., object], name: str, error: object) -> None:
        nonlocal inside
        exc = error[1] if isinstance(error, tuple) else error  # onerror gives exc_info, onexc the exception
        if not isinstance(exc, BaseException):
            raise TypeError(f"rmtree reported {error!r}, not an exception")
        if isinstance(exc, FileNotFoundError):
            return  # gone already
        # rmtree also reports what is not a delete (a folder it could not open or list, with os.open or os.scandir):
        # calling that again with the name alone is a TypeError, so only a delete is tried again
        if func not in (os.unlink, os.rmdir):
            raise exc
        if func is os.rmdir and any(kept.startswith(os.fspath(name) + os.sep) for kept in left):
            return  # it holds a file left above: that is the one reported
        try:
            st = os.lstat(name)
        except FileNotFoundError:
            return  # gone since its delete was refused
        if not _is_link(name):  # through a link, chmod would change what it leads to, outside the folder
            if st.st_nlink > 1 and not stat.S_ISDIR(st.st_mode):  # a folder's count is its subfolders, on POSIX
                if inside is None:
                    inside = _links_inside(folder)
                if st.st_nlink > inside.get((st.st_dev, st.st_ino), 0):
                    left.append(name)  # its mode is not changed; the rest of the tree still goes
                    return
            os.chmod(name, stat.S_IWRITE)
        try:
            func(name)
        except FileNotFoundError:
            return  # gone between the refusal and this retry
        # No count to correct: a name removed here had all its file's names inside, and the file's count falls with
        # each one removed, so it stays at or below the names counted, and no later name of it is taken for outside.

    def rmtree(path: str | Path) -> None:
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=writable)
        else:  # onexc is new in 3.12; a repository's tools may run on 3.11
            shutil.rmtree(path, onerror=writable)

    try:
        if spare is None:
            rmtree(folder)
        else:
            with os.scandir(folder) as entries:
                children = [entry.path for entry in entries if entry.name != spare]
            for child in children:
                if stat.S_ISDIR(os.lstat(child).st_mode) and not _is_link(child):
                    rmtree(child)
                else:
                    try:
                        os.unlink(child)
                    except OSError as e:
                        writable(os.unlink, child, e)
    except OSError as e:
        return e
    if left:
        named = ", ".join(left[:3]) + (f" and {len(left) - 3} more" if len(left) > 3 else "")
        return OSError(errno.EACCES, f"left {len(left)} read-only file(s) with a hard link outside {folder}: {named}")
    return None


def _remove_at(folder: Path, looked: os.stat_result, spare: str) -> OSError | None:
    """Remove what is in ``folder``, and ``spare`` last, through a descriptor of ``folder`` opened without following a
    link and checked to be the folder ``looked`` at; ``folder`` itself is left. On POSIX a folder can be renamed, or
    swapped for a link, while a file in it is held open: what is removed is only ever what is in the folder that was
    looked at. ``spare`` is the lock file the removal holds: it goes once the rest is gone, while it is still held,
    so the last step removes nothing by its name (``_remove_emptied``). A read-only file needs no change of mode to
    be removed here, so none is made.

    :returns: The first error met, naming the path under ``folder`` it was met at, or ``None`` when all is gone.
    """
    errors: list[OSError] = []

    def named(e: OSError, name: str) -> OSError:  # what is met through the descriptor is named relative to it
        return OSError(e.errno, e.strerror, str(folder / name))

    def met(func: Callable[..., object], name: str, error: object) -> None:
        exc = error[1] if isinstance(error, tuple) else error  # onerror gives exc_info, onexc the exception
        if isinstance(exc, OSError) and not isinstance(exc, FileNotFoundError):
            errors.append(named(exc, name))

    try:
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as e:
        return e
    try:
        if not os.path.samestat(os.fstat(fd), looked):
            return OSError(errno.ESTALE, f"{folder} is not the folder that was looked at: it was replaced")
        with os.scandir(fd) as entries:
            children = [(entry.name, entry.is_dir(follow_symlinks=False)) for entry in entries if entry.name != spare]
        for name, is_dir in children:
            try:
                if not is_dir:
                    os.unlink(name, dir_fd=fd)
                elif sys.version_info >= (3, 12):
                    shutil.rmtree(name, dir_fd=fd, onexc=met)
                else:  # onexc is new in 3.12; a repository's tools may run on 3.11
                    shutil.rmtree(name, dir_fd=fd, onerror=met)
            except FileNotFoundError:
                continue  # gone already
            except OSError as e:
                errors.append(named(e, name))
        if not errors:
            with contextlib.suppress(FileNotFoundError):  # unlinked already: another clean-up's last step
                os.unlink(spare, dir_fd=fd)
    except OSError as e:
        errors.append(e)
    finally:
        os.close(fd)
    return errors[0] if errors else None


def _lock(handle: IO[bytes]) -> None:
    """Take the lock on the first byte of ``handle``'s file, without waiting.

    :raises OSError: Another process holds it (an errno in ``_HELD``), or it cannot be taken at all.
    """
    handle.seek(0)
    if sys.platform == "win32":
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(handle: IO[bytes]) -> None:
    """Give back the lock ``_lock`` took. Closing the file gives it back too."""
    handle.seek(0)
    if sys.platform == "win32":
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _hold(folder: Path) -> IO[bytes] | None:
    """Mark a run's own folder in use, by its lock file made and locked, and return the file, held open while the run
    lasts. ``None``, after a note, when it cannot be: the folder is then kept from the clean-up by its date alone, as
    a folder from a gate before the lock is."""
    try:
        handle = open(folder / LOCK_NAME, "xb")  # noqa: SIM115  (held open for the run; release_own_temp closes it)
    except OSError as e:
        print(f"    note: could not mark {folder} in use: {e}", file=sys.stderr)
        return None
    try:
        handle.write(f"held by the gate's process {os.getpid()} while its stage runs\n".encode())
        handle.flush()
        _lock(handle)
    except OSError as e:
        handle.close()
        print(f"    note: could not mark {folder} in use: {e}", file=sys.stderr)
        return None
    return handle


def release_own_temp(folder: Path) -> None:
    """Give back the mark ``make_own_temp`` put on ``folder``: the lock given back and its file closed, so the folder
    can be removed. A folder not marked, or already given back, is left as it is."""
    handle = _HOLDING.pop(folder, None)
    if handle is None:
        return
    try:
        _unlock(handle)
    except OSError as e:  # closing gives it back all the same
        _LOGGER.debug(f"could not unlock {handle.name}: {e}")
    finally:
        handle.close()


#: Where the clean-up says what it did: a line, and whether it is a note for standard error.
Say = Callable[[str, bool], None]


def _say(text: str, error: bool) -> None:
    """Print one line of the clean-up's at once, a note to standard error."""
    print(text, file=sys.stderr if error else sys.stdout, flush=True)


def in_use(folder: Path, say: Say = _say) -> bool:
    """Whether a process holds ``folder``'s lock, or whether it cannot be told (a note): either way it is not removed.

    A folder with no lock file was made by a gate from before the lock, or by a run that died before taking it; it is
    not in use, and its date decides."""
    try:
        handle = open(folder / LOCK_NAME, "rb")  # noqa: SIM115  (closed below, after the lock is given back)
    except FileNotFoundError:
        return False
    except OSError as e:
        say(f"    note: could not tell whether {folder} is in use: {e}", True)
        return True
    with handle:
        try:
            _lock(handle)
        except OSError as e:
            if e.errno not in _HELD:
                say(f"    note: could not tell whether {folder} is in use: {e}", True)
            return True
        try:
            _unlock(handle)
        except OSError as e:  # closing gives it back all the same
            _LOGGER.debug(f"could not unlock {folder / LOCK_NAME}: {e}")
    return False


def _why_it_stays(folder: Path, now: float | None) -> tuple[str | None, os.stat_result]:
    """Why ``folder``, named as the gate names its own, is not one to remove (``None`` when it is), and the folder as
    it was looked at, which the removal checks it still is (``_claim``). ``now`` is the time its age is measured
    from, or ``None`` for a folder the clean-up already renamed, whose age was checked then.

    :raises OSError: It, or what is in it, cannot be read.
    """
    st = os.lstat(folder)
    if _links(st):
        return "it is a link", st
    if not stat.S_ISDIR(st.st_mode):
        return "it is not a folder", st
    getuid = getattr(os, "getuid", None)
    if getuid is not None and st.st_uid != getuid():
        return "it is another user's", st
    if now is not None and now - st.st_mtime < KEPT_DAYS * 86400:  # a date ahead of this clock is not old either
        return f"it is not more than {KEPT_DAYS} days old", st
    with os.scandir(folder) as entries:
        for entry in entries:
            kind = _LEFT_BY_A_RUN.get(entry.name)
            if kind is None:
                return f"it holds {entry.name}, which no run leaves", st
            entry_st = entry.stat(follow_symlinks=False)
            mode = entry_st.st_mode
            if _links(entry_st) or not (stat.S_ISDIR(mode) if kind == "folder" else stat.S_ISREG(mode)):
                return f"its {entry.name} is not a {kind}", st
    return None, st


def _renamed_unless_held(folder: Path, say: Say) -> Path | None:
    """Rename ``folder`` to end with ``GONE_SUFFIX`` and return the new path, or ``None`` when it is not this
    clean-up's to remove: held by a process (in silence), gone (another clean-up came first, in silence), or refused
    for as long as ``SHARED_RETRIES`` allow while no process holds it (a note: a file in it is held open).

    Windows refuses to rename a folder while any file in it is open, so another gate's look at it (its ``in_use``,
    its listing) refuses it for an instant: a refused rename is asked about again, and tried again, before it is
    said."""
    if in_use(folder, say):
        _LOGGER.debug(f"{folder} stays: it is in use")
        return None
    gone = folder.with_name(folder.name + GONE_SUFFIX)
    refused: OSError | None = None
    for _ in range(SHARED_RETRIES):
        try:
            os.rename(folder, gone)
            return gone
        except FileNotFoundError:
            return None  # another gate's clean-up renamed it first
        except OSError as e:
            if in_use(folder, say):
                return None  # another gate holds it now, its run's or its clean-up's: it is theirs
            refused = e
            time.sleep(SHARED_PAUSE)
    say(f"    note: could not remove an old kept folder {folder}: {refused}", True)
    return None


def _looked_again(folder: Path, call: Callable[..., _T], *args: Any) -> _T:
    """``call(*args)``, a look at ``folder`` or a file in it. For a renamed folder, a refusal (EACCES) is looked at
    again: on Windows a folder or file another clean-up is deleting is refused to everyone until its last handle
    closes, and then it is gone, which ``call`` raises ``FileNotFoundError`` for. Tried as often as
    ``SHARED_RETRIES`` allow, ``SHARED_PAUSE`` apart.

    :raises OSError: What ``call`` raised: at once for a folder not renamed, or for any other error; still refused
        once the tries are spent; or ``FileNotFoundError``, the folder gone.
    """
    for _ in range(SHARED_RETRIES - 1):
        try:
            return call(*args)
        except OSError as e:
            if e.errno != errno.EACCES or not folder.name.endswith(GONE_SUFFIX):
                raise
            time.sleep(SHARED_PAUSE)
    return call(*args)


#: What ``_changed_from`` says of a lock file that is not the one held but a plain file in the folder looked at: on
#: POSIX, another clean-up's last step unlinked the one held, and a third clean-up made it again to claim the folder.
_MADE_AGAIN = "its lock file was made again: another clean-up claims it"


def _changed_from(folder: Path, looked: os.stat_result, handle: IO[bytes] | None = None) -> str | None:
    """Why ``folder`` is not the folder ``looked`` at (replaced, a link now, or not a folder), or why its lock file is
    not the one ``handle`` holds (``_MADE_AGAIN`` when it is a plain file all the same); ``None`` when both are as
    they were.

    :raises OSError: Either cannot be looked at; ``FileNotFoundError`` when the folder or its lock file is gone.
    """
    st = os.lstat(folder)
    # samestat alone refuses a link or a file, as ``looked`` was a folder; the first two say so outright, a second
    # line of defence kept on purpose (no test can fail without them while samestat holds)
    if _links(st) or not stat.S_ISDIR(st.st_mode) or not os.path.samestat(st, looked):
        return "it is not the folder that was looked at: it was replaced, or is a link now"
    if handle is None:
        return None
    lock = os.lstat(folder / LOCK_NAME)
    if os.path.samestat(os.fstat(handle.fileno()), lock):
        return None
    return _MADE_AGAIN if stat.S_ISREG(lock.st_mode) else "its lock file is not the one this clean-up holds"


def _open_lock(folder: Path, looked: os.stat_result) -> IO[bytes]:
    """Open ``folder``'s lock file for a claim, making it if there is none. On POSIX it is opened through a descriptor
    of the folder, opened without following a link and checked to be the one ``looked`` at, and never through a link
    itself: a folder swapped for a link since it was looked at makes nothing where the link leads. Windows opens it
    by its path (a folder swapped there is refused by the look after the lock, in ``_claim``), sharing delete, so the
    removal can remove it by its name while it is held and pins the folder (``_remove_claimed``).

    :raises OSError: It cannot be opened or made, or the folder is not the one looked at (ESTALE, or ELOOP for a
        link); ``FileNotFoundError`` when the folder is gone.
    """
    if sys.platform == "win32":
        return open(folder / LOCK_NAME, "a+b", opener=_sharing_delete)  # noqa: SIM115  (closed by _give_back)
    if not _AT_FD:
        return open(folder / LOCK_NAME, "a+b")  # noqa: SIM115  (the claim's, closed by _give_back)
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if not os.path.samestat(os.fstat(fd), looked):
            raise OSError(errno.ESTALE, f"{folder} is not the folder that was looked at: it was replaced")

        def at_folder(_: str, flags: int) -> int:
            return os.open(LOCK_NAME, flags | os.O_NOFOLLOW, 0o666, dir_fd=fd)

        return open(folder / LOCK_NAME, "a+b", opener=at_folder)  # noqa: SIM115  (the claim's, closed by _give_back)
    finally:
        os.close(fd)


def _sharing_delete(path: str, flags: int) -> int:
    """Windows: open ``path`` for reading and writing, making it if there is none, as ``open`` would, but sharing
    delete. Held so, it still pins its folder, and another gate's look at it still finds its lock held; and it can
    be removed by its name while it is held. A file held open without sharing delete (a running gate's lock file,
    ``_hold``) cannot be removed at all.

    :raises OSError: It cannot be opened or made: EACCES while its delete is pending, ``FileNotFoundError`` when its
        folder is gone.
    """
    handle = _winapi.CreateFile(
        path,
        _winapi.GENERIC_READ | _winapi.GENERIC_WRITE,
        _SHARE_ALL,
        0,  # no security attributes
        _OPEN_ALWAYS,
        0,  # no flags: not deleted on close, which would refuse every other gate's look at it
        0,  # no template file
    )
    try:
        return msvcrt.open_osfhandle(handle, flags & os.O_APPEND)
    except OSError:
        _winapi.CloseHandle(handle)
        raise


def _give_back(handle: IO[bytes], folder: Path) -> None:
    """Give back a claim's lock and close its file."""
    try:
        _unlock(handle)
    except OSError as e:  # closing gives it back all the same
        _LOGGER.debug(f"could not unlock {folder / LOCK_NAME}: {e}")
    handle.close()


def _claim(folder: Path, say: Say, looked: os.stat_result) -> IO[bytes] | None:
    """Take ``folder``'s lock for this clean-up, making the lock file if there is none, and return it held; ``None``
    when another process holds it or the folder is gone (in silence), or when it cannot be told (a note).

    ``looked`` is the folder as the clean-up looked at it. The folder claimed is that one, still a folder and not a
    link, and its lock file the one held, or it is not removed and not counted (a note): another process could
    replace a folder with a link in the instant after the look, and the removal would go through it. It is looked at
    before the lock file is opened, so a link swapped in is not written through (on POSIX not even in the instant
    after: ``_open_lock``), and again once the lock is held. On Windows the lock file held open then pins the folder
    until the claim is given back: a folder holding an open file cannot be renamed, so it cannot be swapped. On POSIX
    it can, and ``_remove_tree`` removes through the folder's own descriptor instead.

    On POSIX a lock file can also be unlinked while it is locked: another clean-up's last step can unlink the one
    this clean-up has just locked, and remove the folder, or a third clean-up can make it again and claim it. Either
    is found when the folder is looked at again, and passed over in silence: the folder is that other's."""
    try:
        changed = _looked_again(folder, _changed_from, folder, looked)
    except FileNotFoundError:
        return None  # the folder is gone: another clean-up finished it
    except OSError as e:
        changed = f"it could not be looked at again: {e}"
    if changed is not None:
        say(f"    note: could not remove an old kept folder {folder}: {changed}", True)
        return None
    try:  # held while the folder is removed, closed after; a pending delete is looked at again
        handle = _looked_again(folder, _open_lock, folder, looked)
    except FileNotFoundError:
        return None  # the folder is gone: another clean-up finished it
    except OSError as e:
        say(f"    note: could not tell whether {folder} is in use: {e}", True)
        return None
    try:
        _lock(handle)
    except OSError as e:
        handle.close()
        if e.errno not in _HELD:
            say(f"    note: could not tell whether {folder} is in use: {e}", True)
        return None
    try:
        changed = _changed_from(folder, looked, handle)
    except FileNotFoundError:
        _give_back(handle, folder)
        return None  # its lock file, or the folder, is gone: another clean-up's last step unlinked it (POSIX)
    except OSError as e:
        changed = f"it could not be looked at again: {e}"
    if changed == _MADE_AGAIN:
        _give_back(handle, folder)
        _LOGGER.debug(f"{folder} stays: {changed}")
        return None
    if changed is not None:
        _give_back(handle, folder)
        say(f"    note: could not remove an old kept folder {folder}: {changed}", True)
        return None
    return handle


def _remove_claimed(gone: Path, say: Say, looked: os.stat_result) -> bool:
    """Remove a renamed folder while holding its lock, so that no other clean-up removes it at the same time; the
    lock file goes last while it is still held, and then the folder. ``True`` when this clean-up removed it, and only
    then: a folder another removed first is counted by that one. A folder another holds, or removed, is passed over
    in silence; what cannot be removed is a note, and the folder, renamed, is finished by a later run. ``looked`` is
    the folder as the clean-up looked at it: only that folder is removed (``_claim``).

    The lock file goes while the claim still pins the folder: on POSIX through the folder's descriptor
    (``_remove_at``), on Windows by its name, the folder pinned by the lock file held open (``_sharing_delete``). So
    no lock file is ever removed through a link, and a running gate's could not be on Windows anyway: it is held open
    without sharing delete. The last step, by name after the claim is given back, removes only the emptied folder,
    and the folder is looked at again just before it: one swapped for a link by then is a note."""
    handle = _claim(gone, say, looked)
    if handle is None:
        return False
    try:
        error = _remove_tree(gone, spare=LOCK_NAME, looked=looked)
        if error is None and not _AT_FD:  # Windows: by its name, the folder pinned; another gate's look is waited out
            try:
                _looked_again(gone, os.unlink, gone / LOCK_NAME)
            except FileNotFoundError:
                pass  # gone already: another clean-up's last step
            except OSError as e:
                error = e
    finally:
        _give_back(handle, gone)
    if error is None:
        try:
            changed = _changed_from(gone, looked)
        except FileNotFoundError:
            return False  # another clean-up's last step removed it, and counts it
        except OSError as e:
            changed = f"it could not be looked at again: {e}"
        if changed is not None:
            say(f"    note: could not remove an old kept folder {gone}: {changed}", True)
            return False
        try:
            return _remove_last(gone)
        except OSError as e:
            error = e
    if not os.path.lexists(gone):
        # removed by another clean-up: on POSIX its last step can unlink the lock file this one then claimed, and
        # remove the folder under it; on Windows its pending delete refuses everyone, which lexists takes for gone
        return False
    if in_use(gone, say):
        return False  # another clean-up took it over between this one's close and its last step: it finishes
    say(f"    note: could not remove an old kept folder {gone}: {error}", True)
    return False


def _remove_last(folder: Path) -> bool:
    """Remove a folder, emptied and its lock file gone: ``True`` when this call removed it, ``False`` when it was gone
    already (another clean-up removed it, and counts it). Another gate's look at it holds it open for an instant,
    which Windows refuses a removal for, and another clean-up's claim can make its lock file again in it: it is tried
    again, as often as ``SHARED_RETRIES`` allow.

    :raises OSError: The removal is still refused once the tries are spent.
    """
    for _ in range(SHARED_RETRIES - 1):
        try:
            return _remove_emptied(folder)
        except OSError:
            time.sleep(SHARED_PAUSE)
    return _remove_emptied(folder)


def _remove_emptied(folder: Path) -> bool:
    """Remove ``folder``, emptied: ``False`` when it was gone. Never a lock file: that went while it was held
    (``_remove_claimed``), and one here now is another clean-up's claim. A link is refused (POSIX) or removed itself,
    never what it leads to (Windows).

    :raises OSError: It is refused, or is not empty.
    """
    try:
        os.rmdir(folder)
    except FileNotFoundError:
        return False
    return True


def sweep_kept(label: str, *, keep: Path | None = None, now: float | None = None, say: Say = _say) -> list[Path]:
    """Remove the folders earlier runs of the stage ``label`` kept more than ``KEPT_DAYS`` days ago, from the temp
    root this run's folder is made in, and return those it removed. Empty both when it could not look and when it
    removed none: the safe answer either way, since a folder is only ever returned by the clean-up that removed it.
    It removes nothing, and says so, when ``PYTEST_DEBUG_TEMPROOT`` names a folder other than the system's temp
    folder: the clean-up assumes no one but the user writes in its root.

    A folder is one only if its name is the gate's own for ``label`` (``check-<label>-`` and mkdtemp's eight
    characters), it is a folder and not a link, on POSIX it is the user's own (Windows has no owner check), it holds
    only what a run leaves, it is older than the limit, and no process holds its lock (``in_use``). ``keep`` is this
    run's own folder. Each is renamed (``GONE_SUFFIX``) and then removed while this clean-up holds its lock, and one
    already renamed is removed whatever its date, once its lock is free. A folder another gate holds, or renamed or
    removed first, is passed over in silence and not returned: each folder is returned by the one clean-up that
    removed it. A renamed folder refused while another's delete of it is pending is looked at again. What cannot be
    read or removed is a note, never an error: the clean-up never fails a stage.

    :param label: The stage's name, as ``make_own_temp`` was given it.
    :param keep: A folder never removed: the one this run was given.
    :param now: The time to measure ages from, for a test; the clock's when not given.
    :param say: Where its lines go; printed at once when not given.
    """
    now = time.time() if now is None else now
    tail = r"[a-z0-9_]{8}"  # tempfile's names: eight of these characters, never a dot
    own = re.compile(rf"check-{re.escape(label)}-{tail}({re.escape(GONE_SUFFIX)})?")
    try:
        root = own_temp_root()
        # Only the system's temp folder, the user's own on Windows, is cleaned up: under a folder named by
        # PYTEST_DEBUG_TEMPROOT, which others could write in, a subfolder swapped for a junction while rmtree walks
        # it would have what it leads to removed (Windows' rmtree does not guard against that; tooling.md).
        if os.path.normcase(root) != os.path.normcase(os.path.abspath(tempfile.gettempdir())):
            say(f"    kept folders are not cleaned up under {root}: only the system's temp folder is", False)
            return []
        with os.scandir(root) as entries:
            names = sorted(entry.name for entry in entries if own.fullmatch(entry.name))
    except OSError as e:
        say(f"    note: could not look for folders failed runs kept: {e}", True)
        return []
    removed: list[Path] = []
    for name in names:
        folder = root / name
        renamed = name.endswith(GONE_SUFFIX)
        if keep is not None and folder == keep:
            continue
        try:
            why, looked = _looked_again(folder, _why_it_stays, folder, None if renamed else now)
        except FileNotFoundError:
            continue  # gone since it was listed: another gate's clean-up came first
        except OSError as e:
            say(f"    note: could not read {folder}: {e}", True)
            continue
        if why is not None:
            _LOGGER.debug(f"{folder} stays: {why}")
            continue
        gone = folder if renamed else _renamed_unless_held(folder, say)
        if gone is None or not _remove_claimed(gone, say, looked):
            continue
        _LOGGER.debug(f"removed {gone}")  # debug: the clean-up runs beside the command, and -v would print it among
        removed.append(folder)
    if removed:
        count = f"{len(removed)} folder" + ("s" if len(removed) != 1 else "")
        say(f"    removed {count} kept by failed runs more than {KEPT_DAYS} days ago, under {root}", False)
    _LOGGER.debug(f"clean-up of {label}'s kept folders: {len(names)} named as the gate's, {len(removed)} removed")
    return removed


def sweep_in_background(label: str, keep: Path) -> Callable[[], None]:
    """Start ``sweep_kept`` for ``label`` beside a stage's command, and return the call that ends it: it waits up to
    ``SWEEP_WAIT`` seconds for the clean-up, then prints what it said. Removing a run's folder can take minutes (a
    suite that makes repositories leaves many files), and the command is minutes long already.

    The clean-up runs in a daemon thread: one still going when the gate ends stops there, and a later run finishes
    what it renamed. Its lines are printed by the returned call, never over the command's output; a note it makes
    after that is logged as a warning, which reaches standard error without ``-v``, and any other line it says then
    is logged at info. A fault in it that is not an ``OSError`` is a note too, never a traceback among the output."""
    lines: list[tuple[str, bool]] = []
    guard = threading.Lock()
    printed = False  # set once the returned call has printed what was said in time

    def collect(text: str, error: bool) -> None:
        with guard:
            if not printed:
                lines.append((text, error))
                return
        if error:
            _LOGGER.warning(text.strip())
        else:
            _LOGGER.info(text.strip())

    def sweep() -> None:
        try:
            sweep_kept(label, keep=keep, say=collect)
        except Exception as e:  # the clean-up never fails a stage, and never prints over its command
            _LOGGER.debug(f"the clean-up of {label}'s kept folders stopped", exc_info=True)
            collect(f"    note: the clean-up of old kept folders stopped: {type(e).__name__}: {e}", True)

    worker = threading.Thread(target=sweep, name=f"sweep-{label}", daemon=True)
    worker.start()

    def finish() -> None:
        nonlocal printed
        worker.join(SWEEP_WAIT)
        with guard:
            printed = True
            said = list(lines)
        for text, error in said:
            _say(text, error)
        if worker.is_alive():
            _say(
                f"    note: the clean-up of old kept folders goes on after {SWEEP_WAIT:.0f}s while the gate does;"
                " what it does not finish, a later run does",
                True,
            )

    return finish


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
    finish: Callable[[], None] | None = None
    if stage.own_temp:
        try:
            folder = make_own_temp(stage.name)
        except OSError as e:  # not run in the shared root after all: the race would be back without a word
            print(f"    {shell_form(argv)}", flush=True)
            print(f"    could not make a temp folder for {stage.name}: {e}", file=sys.stderr)
            _LOGGER.info(f"stage {stage.name}: FAILED, no temp folder: {e}")
            return False, 0.0
    started = time.perf_counter()
    keep = False
    try:
        if folder is not None:
            finish = sweep_in_background(stage.name, folder)
            argv = (*argv, BASETEMP, str(folder / "t"))  # pytest empties its base temp: a folder inside ours
            argv = (*argv, RESULT_REPORT, str(folder / RESULT_NAME))  # beside it, kept with it when the run fails
        print(f"    {shell_form(argv)}", flush=True)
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
        if finish is not None:  # after the command's output, never among it
            finish()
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
