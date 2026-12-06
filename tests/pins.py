"""
Framework: the marker for a test that pins the framework's own text of a managed document.
Package: tests/pins

A managed document that a repository overrides is the repository's text, and a test that asserts the framework's
wording of it would fail for the right reason in the wrong place. ``pins(*documents)`` skips such a test, with the
reason shown (a skip is never silent), when ``framework.toml`` lists any of those documents as an override, and runs it
otherwise. The sync check already lists every override on each run, so the debt stays visible; reconciling one removes
the skip.

``proven(*files)`` is the other marker, for a test whose every input is a managed file and which reads nothing the
repository wrote. The framework's own suite ran that test on those bytes before the release was tagged, so a
repository that holds the same bytes would be running the same proof again: the test is skipped, with the reason
shown, when ``unchanged`` says every managed tool, the files named and this file match ``framework.lock`` with no
override. It runs when any differs, when the lock cannot answer (the payload itself has none), and when the
environment asks for everything (``FRAMEWORK_TESTS=all``; any value that is not empty does).
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import framework_config as fc  # noqa: E402
import framework_sync as fs  # noqa: E402
import init as ini  # noqa: E402

#: The variable that asks a run for every test: any value that is not empty runs what ``proven`` would skip.
ALL_TESTS = "FRAMEWORK_TESTS"
#: This file, as the lock names it: the marker is an input of every test that carries it.
THIS = "tests/pins.py"


def pins(*documents: str, root: Path = ROOT) -> pytest.MarkDecorator:
    """``@pins("Docs/standards/workflow.md")``: skip the test when that document is overridden in ``root``."""
    excused = fc.overridden(root, *documents)
    names = ", ".join(excused)
    return pytest.mark.skipif(
        bool(excused),
        reason=f"{names} overridden in framework.toml: this test pins the framework's text, which the project replaced",
    )


def shipped(root: Path, documents: list[str]) -> list[str]:
    """The documents the framework ships, of ``documents``: in a repository with a lock, only those the lock lists (a
    skill the project added is its own); with no lock (the payload itself), all of them."""
    try:
        listed = set(json.loads((root / "framework.lock").read_text(encoding="utf-8"))["files"])
    except (OSError, ValueError, KeyError, TypeError, RecursionError):  # a lock nested deeply overflows the parser
        return documents
    return [d for d in documents if d in listed]


def unchanged(root: Path, paths: Iterable[str]) -> str | None:
    """The template version ``root``'s lock names when every one of ``paths`` is the release's own bytes there;
    ``None`` when any is not, or when that cannot be told.

    It asks the sync check's own report (``framework_sync.report``), so "as locked" means here what it means to the
    ``sync`` stage. ``None`` for: no ``framework.toml`` or one that does not load, no lock, a lock that cannot be read
    or lists no files or names another version than ``framework.toml``, a path the lock does not list, a path with
    any finding (edited, missing, unreadable, a link), a path that is overridden whether or not the override is in
    force, and no paths at all. It raises nothing: a question that was not answered is a "no"."""
    asked = list(paths)
    if not asked:
        return None
    try:
        report = fs.report(root)
        lock = ini.read_lock(root)
    # RuntimeError: a loop of links where the root resolves. ValueError: a lock key the system cannot encode.
    except (fc.ConfigError, OSError, RuntimeError, ValueError):
        return None
    if lock is None:
        return None
    version, files, _ = lock
    touched = {finding.path for finding in report.findings} | {path for path, _ in report.honoured}
    if fs.LOCK in touched or any(path not in files or path in touched for path in asked):
        return None
    return version


def _locked_tools(root: Path) -> list[str] | None:
    """Every ``.py`` file the lock lists under ``tools/``; ``None`` when there is no lock or it cannot be read.

    ``None`` and not an empty list: a caller that took "could not tell" for "no tools" would compare nothing
    under ``tools/`` and could then be told, by a later read that worked, that all is as locked."""
    try:
        lock = ini.read_lock(root)
    except (fc.ConfigError, OSError, ValueError):
        return None
    if lock is None:
        return None
    return sorted(path for path in lock[1] if path.startswith("tools/") and path.endswith(".py"))


def proven(*files: str, root: Path = ROOT, environ: Mapping[str, str] | None = None) -> pytest.MarkDecorator:
    """``pytestmark = proven("tests/test_x.py", "tests/helper.py")``: skip the tests when the release proved them.

    ``files`` are the test's own file and each helper it imports. Every managed tool and this file are added, so the
    caller keeps no list of what imports what. The tests run when ``environ`` (the process's, by default) asks for
    everything, and when ``unchanged`` cannot say the files are the release's.

    :raises ValueError: no file is named: a test that names nothing has claimed nothing.
    """
    if not files:
        raise ValueError("proven() names no file: name the test's own file and each helper it imports")
    asked_for_all = (os.environ if environ is None else environ).get(ALL_TESTS, "") != ""
    tools = None if asked_for_all else _locked_tools(root)
    version = None if tools is None else unchanged(root, [*files, THIS, *tools])
    return pytest.mark.skipif(
        version is not None,
        reason=f"the release proved it: tools/ and {', '.join(files)} match framework.lock at template {version} "
        f"({ALL_TESTS}=all runs it)",
    )
