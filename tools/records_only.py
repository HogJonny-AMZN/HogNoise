"""
Framework: does a pull request change only records, so that CI may skip the tests step.
Package: tools/records_only

A pull request that only adds or modifies records (a journal entry, a ticket, the handoff) is judged by the docs
check, which always runs. The suite reads no record's text, so CI skips its *Tests* step for such a pull request
(``Docs/standards/ci.md``). This tool decides whether a pull request is one. It judges nothing: it prints one line
and, in CI, writes ``records_only=true`` or ``records_only=false`` to the file ``GITHUB_OUTPUT`` names.

The answer is **true** only when every one of these holds, and **false** otherwise. False runs the suite, so an
unknown is never a skip:

1. ``BASE`` and ``HEAD``, read from the environment, are each 40 or 64 hexadecimal characters. Anything else is
   false and git is not run: a value that starts with ``-`` would be read by git as an option. They come from the
   environment and not from the command line because the job also runs on Windows, where the default shell does not
   expand ``"$BASE"`` to the environment variable.
2. ``framework.toml`` loads, and ``[docs] records_dirs`` is not empty.
3. ``git diff --raw -z --no-abbrev --ignore-submodules=none <BASE>...<HEAD> --`` exits 0 and names at least one
   entry. The three dots compare with the merge base, so a base branch that has moved adds nothing. A submodule
   set to ``ignore = all`` would otherwise be left out of the answer.
4. Every entry's status is ``A`` or ``M``, with no score: git writes a score for a rename or a copy only. A delete,
   a rename, a copy, a type change and a letter this tool does not know are false: some tests take a record's name
   and kind from the tree, though none reads its text.
5. Every entry's new mode is ``100644``, and its old mode is ``100644`` or, for an added file, ``000000``. A
   symbolic link, a submodule and an executable file are false.
6. Every path is under one of ``records_dirs``, matched on whole path segments and with exact case.
7. Every path ends in ``.md``, in lower case. The docs check reads no other suffix (``NOTES.MD`` is not checked),
   and a record is skipped past the suite because the docs check judges it.
8. Rules 3 to 7 hold again for ``<BASE>`` against ``HEAD``, the commit that is checked out. On a pull request the
   job tests the merge of the branch into its base, not the branch: where the base renamed a record to a place a
   test reads, git carries the branch's edit there, and only this second diff shows it. A job that checks out the
   branch itself gets a false whenever the base has moved, which runs the suite.

The stream is read as bytes and split at NUL only, never on whitespace. A printed path goes through ``ascii()``, so a
newline in a file's name cannot reach the job's log, and the runner's log-command marker (two hashes and a bracket)
is broken up wherever it appears in the line.

Run standalone (exit code 0 for either verdict and whatever the reason for a false; 2 only when ``GITHUB_OUTPUT`` is
set and cannot be written, since nothing downstream could then read the answer)::

    uv run python tools/records_only.py [--root PATH]
"""

from __future__ import annotations

import argparse
import logging as _logging
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import framework_config as fc

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.records_only"
__version__ = "0.1.0"
__updated__ = "2026-12-03"
_LOGGER = _logging.getLogger(_MODULE_NAME)

ROOT = Path(__file__).resolve().parent.parent
#: Seconds ``git diff`` may take before it counts as not answering.
GIT_TIMEOUT = 60
#: A git answer: its exit code, its standard output and its standard error, as bytes. ``check_docs.run_git``
#: decodes with replacement, which would hide a path that is not UTF-8, so this tool has its own.
Runner = Callable[[list[str]], tuple[int, bytes, bytes]]

_COMMIT_RE = re.compile(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}")
#: ``:<old mode> <new mode> <old id> <new id> <status letter>``, one blank between fields. A rename or a copy
#: carries a score after its letter; a score on any other letter is not something git writes.
_HEADER_RE = re.compile(r":([0-7]{6}) ([0-7]{6}) [0-9a-f]+ [0-9a-f]+ (?:([RC])[0-9]{1,3}|([A-Z]))")
#: The most characters of a path or of git's own message that reach the job's log.
_SHOWN_MAX = 200
#: Where the second diff decided a false, its reason starts with this.
_TESTED = "in the checkout the job tests"
#: The marker of the runner's older log commands, and how it is printed instead.
_MARKER = "#" + "#["
_MARKER_SHOWN = "#" + chr(92) + "x23["
_NUL = bytes([0])
_ORDINARY = "100644"
_ABSENT = "000000"
_TWO_PATHS = ("R", "C")
_STATUS_WORDS = {"D": "deleted", "R": "renamed", "C": "copied", "T": "changed in type"}
# -------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    """One entry of ``git diff --raw``: the two modes, the status letter, and one path (two for a rename or a copy)."""

    old_mode: str
    new_mode: str
    status: str
    paths: tuple[str, ...]


@dataclass(frozen=True)
class Verdict:
    """Whether every entry is a record, how many entries there were, and for a false the reason that decided it."""

    records_only: bool
    count: int
    reason: str


def parse_raw(stream: bytes) -> tuple[list[Entry], str | None]:
    """The entries of a ``git diff --raw -z`` stream, or ``([], reason)`` when it cannot be read. Never raises.

    An entry is its header, a NUL, a path and a NUL, and for a rename or a copy a second path and NUL. A path may hold
    any byte but NUL, a blank and a line feed included, so nothing here splits on whitespace.
    """
    if not stream:
        return [], None
    if not stream.endswith(_NUL):
        return [], "the stream ends inside an entry"
    fields = stream[:-1].split(_NUL)
    entries: list[Entry] = []
    index = 0
    while index < len(fields):
        try:
            header = fields[index].decode("ascii")
        except UnicodeDecodeError:
            return [], f"entry {len(entries) + 1} has a header that is not ASCII"
        match = _HEADER_RE.fullmatch(header)
        if match is None:
            return [], f"entry {len(entries) + 1} does not start with a header: {ascii(header[:80])}"
        old_mode, new_mode, scored, plain = match.groups()
        status = scored or plain
        wanted = 2 if status in _TWO_PATHS else 1
        raw_paths = fields[index + 1 : index + 1 + wanted]
        if len(raw_paths) < wanted or not all(raw_paths):
            return [], f"entry {len(entries) + 1} ({status}) has a path missing"
        try:
            paths = tuple(raw_path.decode("utf-8") for raw_path in raw_paths)
        except UnicodeDecodeError:
            return [], f"entry {len(entries) + 1} has a path that is not UTF-8"
        entries.append(Entry(old_mode, new_mode, status, paths))
        index += 1 + wanted
    return entries, None


def _fault(entry: Entry, records_dirs: tuple[str, ...]) -> str | None:
    """Why ``entry`` is not an added or modified record, or None when it is one."""
    path = entry.paths[-1]
    shown = ascii(path if len(path) <= _SHOWN_MAX else path[:_SHOWN_MAX] + "...")
    if entry.status not in ("A", "M"):
        word = _STATUS_WORDS.get(entry.status)
        return f"{shown} is {word}" if word else f"{shown} has a status this tool does not know, {entry.status!r}"
    old_wanted = _ABSENT if entry.status == "A" else _ORDINARY
    if entry.new_mode != _ORDINARY or entry.old_mode != old_wanted:
        return f"{shown} is not an ordinary file before and after (modes {entry.old_mode} and {entry.new_mode})"
    if not any(path.startswith(folder + "/") for folder in records_dirs):
        return f"{shown} is not under a records folder"
    if not path.endswith(".md"):
        return f"{shown} is not a .md file"
    return None


def decide(entries: list[Entry], records_dirs: tuple[str, ...]) -> Verdict:
    """True when there is at least one entry and each adds or modifies an ordinary ``.md`` file under one of
    ``records_dirs``; for a false, the reason names the first entry that decided it."""
    if not records_dirs:
        return Verdict(False, len(entries), "records_dirs is empty, so nothing is a record")
    if not entries:
        return Verdict(False, 0, "the diff names no file")
    for entry in entries:
        fault = _fault(entry, records_dirs)
        if fault is not None:
            return Verdict(False, len(entries), fault)
    return Verdict(True, len(entries), "")


def _end_tree(process: subprocess.Popen) -> None:
    """End ``process`` and every process under it, then reap it. A tree already gone is not an error.

    On Windows ``git`` is a wrapper that starts the real one: ending the wrapper alone leaves git running and holding
    the pipes, and the caller then waits for it however short the limit was."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(process.pid)],
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=30,
                check=False,
            )
        else:
            os.killpg(process.pid, 9)  # SIGKILL, by number: signal.SIGKILL does not exist on Windows
    except (OSError, subprocess.TimeoutExpired) as e:
        _LOGGER.warning(f"could not end the process tree of {process.args[0]} ({process.pid}): {e}")
    try:
        process.kill()
    except OSError:
        pass
    try:
        process.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        _LOGGER.warning(f"{process.args[0]} ({process.pid}) still holds its output after being ended")


def run_git(argv: list[str]) -> tuple[int, bytes, bytes]:
    """Run ``argv`` with no stdin, in a process group of its own, and give its exit code, its standard output and
    its standard error, as bytes.

    :raises subprocess.TimeoutExpired: it did not finish in ``GIT_TIMEOUT`` seconds; its whole process tree was ended
        first.
    :raises OSError: the program could not start (``FileNotFoundError`` when it is not installed)."""
    group: dict = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    )
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **group)
    try:
        out, said = process.communicate(timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        _end_tree(process)
        raise
    return process.returncode, out, said


def _first_line(text: bytes) -> str:
    """The first line of what git said, as ASCII and at most 200 characters, for the job's log; empty for nothing."""
    lines = text.decode("utf-8", errors="replace").strip().splitlines()
    return ascii(lines[0][:_SHOWN_MAX]) if lines else ""


def _commit(name: str) -> str | None:
    """The commit id the environment variable ``name`` holds, or None when it holds anything else or nothing."""
    value = os.environ.get(name, "")
    return value if _COMMIT_RE.fullmatch(value) else None


def verdict_for(root: Path, run: Runner) -> Verdict:
    """The verdict for the pull request whose commits ``BASE`` and ``HEAD`` name, in the repository at ``root``.

    Every way of not knowing is a false with its reason: a commit id that is not one, a ``framework.toml`` that does
    not load, git missing, failing or not answering, and a stream that cannot be read.
    """
    base, head = _commit("BASE"), _commit("HEAD")
    if base is None or head is None:
        return Verdict(False, 0, f"{'BASE' if base is None else 'HEAD'} is not a commit id")
    try:
        records_dirs = fc.load_framework(root / "framework.toml").docs.records_dirs
    except fc.ConfigError as error:  # the loader gives a file it cannot read as one of these too
        return Verdict(False, 0, f"framework.toml could not be read ({ascii(str(error))})")
    if not records_dirs:
        return decide([], records_dirs)
    entries, unknown = _diff(root, run, f"{base}...{head}")
    if unknown is not None:
        return Verdict(False, 0, unknown)
    verdict = decide(entries, records_dirs)
    if not verdict.records_only:
        return verdict
    # The job tests its checkout, on a pull request the merge into the base, and that can differ from the branch.
    tested, unknown = _diff(root, run, base, "HEAD")
    if unknown is not None:
        return Verdict(False, 0, f"{_TESTED}, {unknown}")
    merged = decide(tested, records_dirs)
    if not merged.records_only:
        return Verdict(False, merged.count, f"{_TESTED}, {merged.reason}")
    return verdict


def _diff(root: Path, run: Runner, *commits: str) -> tuple[list[Entry], str | None]:
    """The entries of git's diff of ``commits``, or ``([], reason)`` for every way of not knowing them."""
    argv = ["git", "-C", str(root), "diff", "--raw", "-z", "--no-abbrev", "--ignore-submodules=none", *commits, "--"]
    try:
        code, out, said = run(argv)
    except FileNotFoundError:
        return [], "git is not installed"
    except subprocess.TimeoutExpired:
        return [], f"git did not answer in {GIT_TIMEOUT} seconds"
    except OSError as error:
        return [], f"git could not be run ({type(error).__name__})"
    if code != 0:  # a shallow checkout has no base: git's own line says which commit it could not find
        why = _first_line(said)
        return [], f"git diff exited {code}" + (f": {why}" if why else "")
    entries, unreadable = parse_raw(out)
    if unreadable is not None:
        return [], f"git's answer could not be read: {unreadable}"
    return entries, None


def _line(verdict: Verdict) -> str:
    """The one line the job's log gets: the verdict, and its count or its reason. The runner reads its older log
    commands from anywhere in a line, so their marker in a file's name or in what git said is broken up."""
    if verdict.records_only:
        return f"records only: true ({verdict.count} path{'' if verdict.count == 1 else 's'})"
    return f"records only: false: {verdict.reason}".replace(_MARKER, _MARKER_SHOWN)


def main(argv: list[str] | None = None, run: Runner = run_git) -> int:
    """Print the verdict, and append it to the file ``GITHUB_OUTPUT`` names when it names one. 0 for either verdict;
    2 when that file cannot be written."""
    for stream in (sys.stdout, sys.stderr):  # a path is printed as ASCII; anything else is never worth a crash
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=ROOT, help="the repository to read (default: this one)")
    args = parser.parse_args(argv)
    verdict = verdict_for(args.root, run)
    print(_line(verdict))
    output = os.environ.get("GITHUB_OUTPUT")
    if not output:
        return 0
    try:
        with Path(output).open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(f"records_only={'true' if verdict.records_only else 'false'}\n")
    except OSError as error:
        print(f"records only: GITHUB_OUTPUT could not be written ({type(error).__name__})", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
