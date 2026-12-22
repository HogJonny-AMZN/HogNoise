"""
Framework: the initialiser. `init new` writes a repository from the payload and records what it did.
Package: tools/init

    uv run payload/tools/init.py new --answers answers.json --target ../my-project
    uv run payload/tools/init.py new --target ../my-project --dry-run      # asks for the answers on a terminal

``adopt`` (``init_adopt.py``) brings a repository that predates the template under it: a report by default, ``--apply``
to do it, never overwriting a file the project owns.

``new`` reads the project's values (``answers.json`` in the ``project.json`` schema, or prompts), then writes into the
target, by the class the payload's ``framework-manifest.toml`` gives each file:

- **managed** and **parametrised** files are written verbatim or with the project's values substituted, and their hashes
  go into ``framework.lock``;
- **project-owned** files are seeded once, only if absent, and never overwritten (so ``pyproject.toml`` and ``uv.lock``,
  which a project edits on its first ``uv add``, are seeds);
- a file of a module that is not ``on`` in ``framework.toml`` is skipped, and the record says why.

It writes ``project.json`` and ``framework.lock`` and, if the target has none, a ``framework.toml`` from the payload's.
That new ``framework.toml`` enables only the payload's harnesses whose command answers ``<command> --version`` on this
machine, as ``make doctor`` asks it (a command found on the path that exits non-zero does not answer); when none
answers the payload's list is kept. A target that has a ``framework.toml`` is not asked: its harnesses are its own.
A payload harness that a target's ``framework.toml`` does not enable gets no adapter and no skills mirror, on any
run; its settings file and its hook stay, so enabling it later and ``make adapters`` makes it whole.

It is idempotent (a second run over a finished target changes no file), refuses before writing anything when the
answers are invalid, when an unrelated file or a file where a directory belongs is in the way, when a managed file was
edited since the lock, or when the template version moved, and ends by running ``uv sync`` and the target's own gate
(``tools/check.py``) if it has one. Files are written to a temporary name and renamed, and the lock is written last, so
a failure part-way leaves no file truncated and no lock claiming files that are not there; a re-run recovers.

Exit codes: 0 done; 1 refused input (nothing written); 2 the write, ``uv sync`` or the gate failed after writing began.
A real run leaves ``logs/init-<UTC timestamp>.log`` in the target (git-ignored, outside every "no file changes"
assertion), also when it fails; ``--dry-run`` writes no file anywhere and prints the plan instead.

Not here yet: ``--github`` and ``--clear-specimens`` (the design's later increments).
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import datetime as _dt
import fnmatch
import hashlib
import json
import logging as _logging
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 and older have none: say what is needed, not a traceback (#373)
    sys.exit(
        f"init: needs Python 3.11 or newer, and this is {sys.version_info[0]}.{sys.version_info[1]}. "
        "Run it with one: uv run --python 3.11 python <this file> new ..."
    )

import framework_config as fc

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.init"
__version__ = "0.4.1"
__updated__ = "2026-12-18"
_LOGGER = _logging.getLogger(_MODULE_NAME)

SOURCE = Path(__file__).resolve().parents[1]
MANIFEST_NAME = "framework-manifest.toml"
KINDS = ("managed", "parametrised", "project-owned")
ROOT_JUNK = frozenset({".venv", ".git", "logs"})  # skipped at the payload root only
ANYWHERE_JUNK = frozenset({"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"})
GENERATED = frozenset({"project.json", "framework.lock"})  # written by init, never part of a payload
LINKED_MODULES = (
    "journal",
    "python-uv",
    "graph",
    "harness-adapters",
)  # modules whose files the always-seeded documents link to
EXIT_OK, EXIT_REFUSED, EXIT_FAILED = 0, 1, 2
_TOKEN_RE = re.compile(r"\{\{(\w+)\}\}|your-project-name|your_project_name")
#: The placeholders a runnable payload uses for the project's names: the slug, and its import name.
PLACEHOLDERS = {"your-project-name": "slug", "your_project_name": "package"}
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_PATH_TOKENS = frozenset({"today"})  # the only tokens a payload path may carry, and only in its last component
_DAY_GLOB = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]"


class ManifestError(Exception):
    """The payload manifest is not valid (a template bug, not a bad input)."""


class RunResult(NamedTuple):
    """What a subprocess did: its exit code and the output it printed."""

    code: int
    output: str = ""


Runner = Callable[[list[str], Path], RunResult]
#: Runs a harness's ``<command> --version``: what it said, or None when it cannot be started.
Probe = Callable[[list[str], Path], RunResult | None]
Say = Callable[[str], None]


@dataclass(frozen=True)
class Rule:
    """One manifest rule: files matching ``pattern`` belong to ``module`` and are of class ``kind``."""

    pattern: str
    module: str
    kind: str


@dataclass
class Action:
    """What the plan does with one path: ``op`` is create, update, unchanged, keep, override, skip, orphan or refuse."""

    path: str
    op: str
    kind: str
    module: str
    note: str = ""


@dataclass
class Plan:
    """The whole decision, made before anything is written: actions, refusals, and the bytes to write."""

    actions: list[Action]
    refusals: list[str]
    contents: dict[str, bytes]  # path to the bytes to write, for create and update
    generated: dict[str, str]  # project.json and framework.lock text
    initialised: str = ""  # the day recorded in the lock (the UTC day of the first run)
    template: dict[str, bytes] = field(default_factory=dict)  # path to what the template would write, for every file
    executable: frozenset[str] = frozenset()  # paths whose payload file is executable (a launcher's .sh)


# -------------------------------------------------------------------------
# the manifest
def load_manifest(path: Path) -> tuple[Rule, ...]:
    """Read and validate a ``framework-manifest.toml``; raises ``ManifestError``."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, ValueError) as e:
        raise ManifestError(f"{path}: cannot be read: {e}") from e
    return parse_manifest(text, str(path))


def parse_manifest(text: str, path: str) -> tuple[Rule, ...]:
    """Validate a manifest's text, read from disk or from git; ``path`` names it in errors. Raises ``ManifestError``."""
    try:
        data = tomllib.loads(text)
    except (ValueError, RecursionError) as e:
        raise ManifestError(f"{path}: cannot be read: {e}") from e
    if set(data) - {"rule"} or not isinstance(data.get("rule"), list):
        raise ManifestError(f"{path}: must hold only [[rule]] tables")
    rules = []
    for index, item in enumerate(data["rule"]):
        where = f"{path}: rule {index}"
        if not isinstance(item, dict) or set(item) != {"pattern", "module", "kind"}:
            raise ManifestError(f"{where}: needs exactly pattern, module and kind")
        pattern, module, kind = item["pattern"], item["module"], item["kind"]
        if not isinstance(pattern, str) or not pattern or pattern.startswith("/") or "\\" in pattern or ".." in pattern:
            raise ManifestError(f"{where}: pattern must be a relative forward-slash path pattern")
        if module not in fc.MODULES:
            raise ManifestError(f"{where}: unknown module {module!r}")
        if kind not in KINDS:
            raise ManifestError(f"{where}: kind must be one of {', '.join(KINDS)}")
        rules.append(Rule(pattern, module, kind))
    return tuple(rules)


def discover(source: Path) -> list[str]:
    """Every payload file as a sorted relative posix path, without caches, environments and run records."""
    found = []
    for path in source.rglob("*"):
        rel = path.relative_to(source)
        parts = rel.parts
        if not path.is_file() or path.suffix == ".pyc" or rel.as_posix() in GENERATED:
            continue
        if parts[0] in ROOT_JUNK or set(parts) & ANYWHERE_JUNK:
            continue
        found.append(rel.as_posix())
    return sorted(found)


def classify(rules: tuple[Rule, ...], rel: str) -> Rule | None:
    """The first rule whose pattern matches ``rel``, or None."""
    for rule in rules:
        if fnmatch.fnmatchcase(rel, rule.pattern):
            return rule
    return None


def check_manifest(source: Path) -> list[str]:
    """Problems with a payload's manifest: a file no rule describes, and a rule that describes no file."""
    rules = load_manifest(source / MANIFEST_NAME)
    files = discover(source)
    problems = [f"{rel}: no rule in {MANIFEST_NAME} matches it" for rel in files if classify(rules, rel) is None]
    problems += [
        f"rule {rule.pattern!r} matches no file"
        for rule in rules
        if not any(fnmatch.fnmatchcase(rel, rule.pattern) for rel in files)
    ]
    return problems


# -------------------------------------------------------------------------
# content
def _values(project: fc.ProjectConfig, today: str, template_version: str) -> dict[str, str]:
    """The ``{{name}}`` tokens. The placeholders ``your-project-name`` (the slug) and ``your_project_name`` (its import
    name, ``{{package}}``) keep a payload file runnable as it is: a package the payload's own tests import, a seeded
    ``pyproject.toml``.

    ``today`` is the day the repository was initialised (kept in the lock, so a re-run on another day does not seed a
    second dated file); it may appear in a file's content and in a file's path.
    """
    return {
        "name": project.name,
        "slug": project.slug,
        "package": fc.import_name(project.slug),
        "owner_name": project.owner.name,
        "owner_email": project.owner.email,
        "default_branch": project.default_branch,
        "today": today,
        "template_version": template_version,
    }


def normalised(raw: bytes) -> bytes:
    """Text with LF line endings (git rewrites them), anything that is not UTF-8 text unchanged."""
    try:
        return raw.decode("utf-8").replace("\r\n", "\n").encode("utf-8")
    except UnicodeDecodeError:
        return raw


def unknown_tokens(raw: bytes, values: dict[str, str]) -> list[str]:
    """``{{word}}`` tokens in a template that no project value answers (a typo), found before substitution.

    A file that is not UTF-8 text has none, and that is an answer, not a guess: ``_render`` writes such a file as
    its bytes and substitutes nothing in it, so no token in it could be left unanswered."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return []
    return sorted({m.group(0) for m in _TOKEN_RE.finditer(text) if m.group(1) and m.group(1) not in values})


def _render_text(text: str, values: dict[str, str], *, toml: bool = False, python: bool = False) -> str:
    """Substitute every token in one pass, so a value that looks like a token is never expanded again.

    With ``toml``, each value is escaped for a double-quoted string, where a payload ``.toml`` file keeps its tokens
    (``tests/test_init.py`` holds it to that), by the one TOML escaper ``framework_config`` writes with. With
    ``python``, each value is escaped for a double-quoted Python string, where a payload ``.py`` file keeps its tokens
    (its module docstring): a backslash in a name would otherwise be an invalid escape (issue #127). The placeholders
    are escaped like any value; a slug or an import name has nothing to escape."""

    def value(match: re.Match[str]) -> str:
        found = values[match.group(1) or PLACEHOLDERS[match.group(0)]]
        if toml:
            return fc.toml_string(found)[1:-1]
        return found.replace("\\", "\\\\").replace('"', '\\"') if python else found

    return _TOKEN_RE.sub(value, text)


def _render(raw: bytes, values: dict[str, str], *, toml: bool = False, python: bool = False) -> bytes:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw
    return _render_text(text, values, toml=toml, python=python).encode("utf-8")


def _is_day(text: object) -> bool:
    """A real calendar day written YYYY-MM-DD (``2026-13-45`` is not one)."""
    return fc.is_day(text)


def _recovered_day(source: Path, target: Path, rules: tuple[Rule, ...], rendered_modules: set[str]) -> str | None:
    """The earliest day carried by an existing dated seed, for a lock that lost its ``initialised`` field.

    The true first day is still written in the name of the file the first run seeded (``{{today}}`` in its name), so a
    deleted or older lock gets that day back instead of being stamped with today's.
    """
    days: list[str] = []
    for rel in discover(source):
        rule = classify(rules, rel)
        if (
            rule is None
            or rule.kind != "project-owned"
            or rule.module not in rendered_modules
            or "{{today}}" not in rel
        ):
            continue
        directory, _, name = rel.rpartition("/")
        folder = target / directory
        if not folder.is_dir():
            continue
        shape = re.compile(re.escape(name).replace(re.escape("{{today}}"), "([0-9]{4}-[0-9]{2}-[0-9]{2})"))
        for existing in folder.iterdir():
            match = shape.fullmatch(existing.name)
            if match and existing.is_file() and _is_day(match.group(1)):
                days.append(match.group(1))
    return min(days) if days else None


def file_hash(data: bytes) -> str:
    """SHA-256 of content already passed through ``normalised``: the same on every platform and checkout."""
    return hashlib.sha256(data).hexdigest()


def lock_hash(raw: bytes) -> str:
    """The hash ``framework.lock`` records for a file with these bytes: line endings normalised, then SHA-256. The sync
    check calls this, so that it and ``init`` can never disagree about whether a file is as locked."""
    return file_hash(normalised(raw))


# -------------------------------------------------------------------------
# the plan
def read_lock(target: Path) -> tuple[str, dict[str, str], str | None] | None:
    """``(template version, {path: hash}, day initialised)`` from ``target/framework.lock``; ``None`` if there is none.

    :raises fc.ConfigError: the lock exists and cannot be read, or a key is not a normalised relative path.
    """
    path = target / "framework.lock"
    if not path.exists():
        return None
    try:
        text = path.read_text(encoding="utf-8")  # a directory here raises OSError: refused, not "absent"
    except (OSError, ValueError) as e:
        message = f"cannot be read ({e}); fix it, or delete it to start the lock afresh"
        raise fc.ConfigError("<file>", message, str(path)) from e
    return parse_lock(text, str(path))


def parse_lock(text: str, path: str) -> tuple[str, dict[str, str], str | None]:
    """``(template version, {path: hash}, day initialised)`` from a lock's text, read from disk or from git.

    :raises fc.ConfigError: it cannot be parsed, or a key is not a normalised relative path; ``path`` names it.
    """
    try:
        data = json.loads(text)
        version, files = data["template_version"], data["files"]
        if not isinstance(version, str) or not isinstance(files, dict):
            raise TypeError("wrong shape")
        for key, value in files.items():
            if not fc.is_relative_path(key):
                raise TypeError(f"the key {key!r} is not a normalised relative path")
            if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
                raise TypeError(f"the entry for {key!r} is not a SHA-256 hex string")
        initialised = data.get("initialised")
        if initialised is not None and not _is_day(initialised):
            raise TypeError("'initialised' is not a real YYYY-MM-DD date")
        return version, dict(files), initialised
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as e:
        message = f"cannot be read ({e}); fix it, or delete it to start the lock afresh"
        raise fc.ConfigError("<file>", message, str(path)) from e


def _folder_in_other_case(top: Path, parts: tuple[str, ...]) -> str | None:
    """The stored path, relative to ``top``, of the first folder of ``parts`` that exists only in other
    capitalisation, or ``None``. It reads each folder's stored names with ``os.listdir``, since ``realpath`` reports the
    stored case on Windows but keeps the case it was given on macOS (issue #265). A name in other case counts only when
    the wanted name opens it too (a case-insensitive file system): on a case-sensitive one they are two folders."""
    folder, stored = top, []
    for part in parts:
        if not folder.is_dir():
            return None
        names = os.listdir(folder)
        if part not in names:
            other = [name for name in names if name.lower() == part.lower()]
            if other and (folder / part).exists():
                return "/".join([*stored, other[0]])
        stored.append(part)
        folder = folder / part
    return None


def _placement_problem(target: Path, dest: Path, out: str) -> str | None:
    """Why ``dest`` cannot safely be written, or ``None``: a symlink on its path that leaves the target, a name the
    target already has with other capitalisation (the same file on a case-insensitive file system), or a folder on
    its path that cannot be listed."""
    top = Path(os.path.realpath(target))
    parent = Path(os.path.realpath(dest.parent))
    if parent != top and top not in parent.parents:
        return "a folder on its path is a symlink that leaves the target, so nothing is written through it"
    try:
        shown = _folder_in_other_case(top, Path(out).parent.parts)
        names = os.listdir(dest.parent) if dest.parent.is_dir() else None
    except OSError as e:
        return f"a folder on its path cannot be read, so nothing is written through it: {e}"
    if shown is not None:
        return f"a folder on its path exists as {shown!r}, which differs only in capitalisation"
    if names is not None:
        clash = [name for name in names if name.lower() == dest.name.lower() and name != dest.name]
        if clash and dest.name not in names:
            return f"the target has {clash[0]!r}, which differs only in capitalisation"
    return None


def _blocked_parent(target: Path, dest: Path) -> Path | None:
    """The first existing parent of ``dest`` inside ``target`` that is not a directory, if any."""
    for parent in dest.parents:
        if parent == target or target not in parent.parents:
            break
        if parent.exists() and not parent.is_dir():
            return parent
    return None


def _decide(
    rule: Rule, rel: str, data: bytes, dest: Path, locked: dict[str, str] | None, overridden: set[str]
) -> tuple[Action, str | None]:
    """The action for one file of an ``on`` module, and a refusal message if it must not be touched."""
    if rule.kind == "project-owned":
        if dest.is_file():
            return Action(rel, "keep", rule.kind, rule.module, "project-owned and present"), None
        return Action(rel, "create", rule.kind, rule.module, "seeded"), None
    if not dest.is_file():
        return Action(rel, "create", rule.kind, rule.module), None
    current = normalised(dest.read_bytes())
    if current == data:
        return Action(rel, "unchanged", rule.kind, rule.module), None
    refuse = Action(rel, "refuse", rule.kind, rule.module)
    if rel in overridden:
        return Action(rel, "override", rule.kind, rule.module, "differs, and framework.toml overrides it"), None
    if locked is None:
        return refuse, f"{rel}: already exists with different content and this target has no framework.lock"
    if rel not in locked:
        return refuse, f"{rel}: exists with different content and is not recorded in framework.lock"
    if file_hash(current) == locked[rel]:
        return Action(rel, "update", rule.kind, rule.module, "the payload changed"), None
    return refuse, f"{rel}: differs from the lock (edited here); edit it in the template or add an override"


#: A ticket file's name, as ``check_docs`` reads it: the board is in directory form once one exists.
_TICKET_SEED_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z0-9]+(?:-[a-z0-9]+)*\.md\Z")


def _has_board(target: Path, docs: fc.DocsConfig) -> bool:
    """The target already has a board, in either form: a page at the board path (hand-kept or rendered) or a ticket file
    under the board directory. Then the board seeds are not written: a seeded page beside the repository's tickets, or
    seeded tickets beside its page, would be two trackers."""
    if (target / docs.board).is_file():
        return True
    folder = target / docs.board_dir
    try:
        return folder.is_dir() and any(p.is_file() and _TICKET_SEED_RE.fullmatch(p.name) for p in folder.iterdir())
    except OSError:
        return False


def plan_new(
    source: Path,
    target: Path,
    project: fc.ProjectConfig,
    today: str | None = None,
    module_states: dict[str, str] | None = None,
    *,
    seed_roster: bool = False,
    harnesses: tuple[str, ...] | None = None,
) -> Plan:
    """Decide everything ``init new`` would do, writing nothing. Reads the target; raises ConfigError/ManifestError.

    ``module_states`` sets module states for a target that has no ``framework.toml`` yet (``init adopt --off``); it is
    ignored when the target has one, which decides for itself.

    ``harnesses`` (``init new`` alone sets it, from ``answering_harnesses``) is the payload's harnesses to enable in a
    ``framework.toml`` this run creates; the others are left out of it. It is ignored when the target has a
    ``framework.toml``. None, the default, keeps the payload's list. On every run, a payload harness that the chosen
    ``framework.toml`` does not enable gets no adapter and no skills mirror (``harness_files``), so a second run over a
    repository that left one out writes nothing new.

    ``seed_roster`` (``init new`` alone sets it) appends the owner's ``[[people]]`` row to a ``framework.toml`` this run
    creates, when the answers have a login. A target that has one keeps it, and the plan says no roster was seeded.
    ``adopt`` and the sync check leave it off, so a login in their answers seeds nothing.

    A ``framework.toml`` this run creates also gets ``checks.journal_rules_from``, for every caller: the day after
    the day of the run (``today``, else the UTC day), from which a session file carries the intent lines. It is the
    run's day and not the lock's first day, so a repository rendered a new ``framework.toml`` beside old session
    files is not held to the rules for them. A kept ``framework.toml`` is left as it is.

    ``today`` (a real YYYY-MM-DD day, default the UTC day, the zone of every record's date and of the run record's name)
    matters only on a first run: the lock keeps the day it first used. A dated seed (``{{today}}`` in the last
    component of its path) is also skipped when a file of that shape already exists, so a lost or older lock cannot
    seed a second one.
    """
    if today is not None and not _is_day(today):
        raise fc.ConfigError("today", f"{today!r} is not a real YYYY-MM-DD day")
    run_day = today or _dt.datetime.now(_dt.UTC).date().isoformat()
    refusals: list[str] = []
    rules = load_manifest(source / MANIFEST_NAME)
    template = fc.load_framework(source / "framework.toml")
    if (target / "framework.toml").is_file():
        chosen = fc.load_framework(target / "framework.toml")
    elif module_states:
        chosen = dataclasses.replace(template, modules={**template.modules, **module_states})
    else:
        chosen = template
    if harnesses is not None and not (target / "framework.toml").is_file():
        chosen = dataclasses.replace(chosen, harnesses=tuple(key for key in chosen.harnesses if key in harnesses))
    # a payload harness the repository does not enable gets no adapter and no skills mirror, on any run
    left_out = tuple(key for key in template.harnesses if key not in chosen.harnesses)
    not_written = harness_files(left_out)
    lock = read_lock(target)
    if lock is not None and lock[0] != template.template_version:
        refusals.append(
            f"framework.lock is for template {lock[0]} but this payload is {template.template_version}: "
            "updating a repository to a newer template is a later increment (--update)"
        )
    locked = lock[1] if lock else None
    on_modules = {name for name, state in chosen.modules.items() if state == "on"}
    initialised = (lock[2] if lock else None) or _recovered_day(source, target, rules, on_modules) or run_day
    values = _values(project, initialised, template.template_version)
    for module in LINKED_MODULES:  # the entry file and the docs map link to these modules' files
        if chosen.modules[module] != "on" and any(rule.module == module for rule in rules):
            refusals.append(
                f"modules.{module} is {chosen.modules[module]}, but the seeded documents link to its files: set it on "
                "(the documents init writes link to its files, so leave it on)"
            )
    overridden = {o.target for o in chosen.overrides}

    actions: list[Action] = []
    contents: dict[str, bytes] = {}
    executable: set[str] = set()
    rendered: dict[str, bytes] = {}
    lock_files: dict[str, str] = {}
    for rel in discover(source):
        rule = classify(rules, rel)
        if rule is None:
            refusals.append(f"{rel}: no rule in {MANIFEST_NAME} matches it")
            continue
        state = chosen.modules[rule.module]
        if state != "on":
            actions.append(Action(rel, "skip", rule.kind, rule.module, f"module {rule.module} is {state}"))
            continue
        owner = _owner(rel, not_written)
        if owner is not None:
            note = f"harness {owner} is not enabled in framework.toml, so its adapter and skills mirror are not written"
            actions.append(Action(rel, "skip", rule.kind, rule.module, note))
            continue
        raw = (source / rel).read_bytes()
        out = rel
        directory, _, name = rel.rpartition("/")
        in_path = [m.group(1) or m.group(0) for m in _TOKEN_RE.finditer(rel)]
        residue = rel.replace("{{today}}", "")  # anything brace-shaped left is a malformed or disallowed token
        if (
            any(token not in _PATH_TOKENS and token not in PLACEHOLDERS for token in in_path)
            or "{{" in directory
            or "{{" in residue
            or "}}" in residue
            or rule.kind == "managed"
            and in_path
        ):
            refusals.append(
                f"{rel}: only {{{{today}}}} may appear in a payload path, in the file name only, "
                "and never in a managed file; the placeholders your-project-name and your_project_name may "
                "name any folder or file that is not managed"
            )
            continue
        if rule.kind != "managed":
            bad = unknown_tokens(raw, values)
            if bad:
                known = ", ".join("{{" + key + "}}" for key in values)
                refusals.append(f"{rel}: unknown token {', '.join(sorted(set(bad)))} (known: {known})")
                continue
            out = _render_text(rel, values)
        # defence in depth: unreachable while the token rules above hold, but cheap insurance if they ever loosen
        if not Path(os.path.normpath(target / out)).is_relative_to(target):
            refusals.append(f"{rel}: renders to {out}, which is outside the target")
            continue
        data = (
            normalised(raw)
            if rule.kind == "managed"
            else normalised(_render(raw, values, toml=out.endswith(".toml"), python=out.endswith(".py")))
        )
        dest = target / out
        problem = _placement_problem(target, dest, out)
        if problem is not None:
            refusals.append(f"{out}: {problem}")
            continue
        blocked = _blocked_parent(target, dest)
        if blocked is not None:
            refusals.append(
                f"{out}: {blocked.relative_to(target).as_posix()} exists in the target and is not a directory"
            )
            continue
        if dest.exists() and not dest.is_file():
            refusals.append(f"{out}: exists in the target and is not a file")
            continue
        if os.path.lexists(dest) and not dest.exists():
            refusals.append(f"{out}: is a symlink to nowhere in the target, so it is not replaced")
            continue
        if (
            rule.kind == "project-owned"
            and out.startswith(template.docs.board_dir + "/")  # a board seed: where the payload keeps its tickets
            and not dest.is_file()
            and _has_board(target, chosen.docs)  # a board the target has, wherever the target keeps it
        ):
            note = "the repository has a board already (a page or ticket files), so this board seed is not written"
            actions.append(Action(out, "keep", rule.kind, rule.module, note))
            continue
        if rule.kind == "project-owned" and "{{today}}" in rel and not dest.is_file():
            pattern = name.replace("{{today}}", _DAY_GLOB)
            earlier = sorted(q.name for q in dest.parent.glob(pattern) if q.is_file()) if dest.parent.is_dir() else []
            if earlier:
                note = f"an earlier dated file exists ({earlier[0]}), so no second one is seeded"
                actions.append(Action(out, "keep", rule.kind, rule.module, note))
                continue
        roster_note = rules_note = harness_note = ""
        if out == "framework.toml" and not dest.is_file():
            data, rules_note = _seed_journal_rules(data, run_day)
            if chosen.harnesses != template.harnesses:
                data, harness_note = _seed_harnesses(data, chosen.harnesses, left_out)
        if seed_roster and out == "framework.toml":
            data, roster_note = _seed_roster(data, project, chosen.people if dest.is_file() else None)
        rendered[out] = data
        # Windows reports a mode by extension (a .cmd is "executable", a .sh never is), so there the suffix decides
        if out.endswith(".sh") or (os.name != "nt" and (source / rel).stat().st_mode & 0o111):
            executable.add(out)
        if rule.kind != "project-owned":
            lock_files[out] = file_hash(data)
        try:
            action, refusal = _decide(rule, out, data, dest, locked, overridden)
        except OSError as e:
            refusals.append(f"{out}: cannot be read in the target: {e}")
            continue
        said = "; ".join(note for note in (action.note, roster_note, rules_note, harness_note) if note)
        if said != action.note:
            action = dataclasses.replace(action, note=said)
        actions.append(action)
        if refusal:
            refusals.append(refusal)
        if action.op in ("create", "update"):
            contents[out] = data
    for rel in sorted(set(locked or {}) - set(lock_files)):
        if (target / rel).is_file():
            note = "was locked; no longer in the payload or its module is not on; left in place"
            actions.append(Action(rel, "orphan", "managed", "-", note))

    generated: dict[str, str] = {}
    for name in sorted(GENERATED):  # a directory where a generated file goes is a collision, found before any write
        if (target / name).exists() and not (target / name).is_file():
            refusals.append(f"{name}: exists in the target and is not a file")
    if (target / "logs").exists() and not (target / "logs").is_dir():
        refusals.append("logs: exists in the target and is not a directory, so the run record cannot be written")
    project_path = target / "project.json"
    if project_path.is_file():
        try:
            same = fc.load_project(project_path) == project
        except fc.ConfigError as e:
            refusals.append(str(e))
            same = True
        if same:
            actions.append(Action("project.json", "unchanged", "generated", "core"))
        else:
            refusals.append("project.json exists and differs from the answers; edit it or give matching answers")
    else:
        actions.append(Action("project.json", "create", "generated", "core"))
        generated["project.json"] = fc.dump_project(project)

    files = dict(sorted(lock_files.items()))
    lock_body = {"template_version": template.template_version, "initialised": initialised, "files": files}
    lock_text = json.dumps(lock_body, indent=2) + "\n"
    lock_path = target / "framework.lock"
    if lock_path.is_file() and normalised(lock_path.read_bytes()).decode("utf-8") == lock_text:
        actions.append(Action("framework.lock", "unchanged", "generated", "core"))
    else:
        actions.append(Action("framework.lock", "update" if lock_path.is_file() else "create", "generated", "core"))
        generated["framework.lock"] = lock_text
    return Plan(actions, refusals, contents, generated, initialised, rendered, frozenset(executable))


def probe_version(argv: list[str], cwd: Path) -> RunResult | None:
    """Run a harness's ``<command> --version`` as ``make doctor`` does, with its time limit; None if it cannot start."""
    import doctor  # only init new asks, and only for a target with no framework.toml of its own

    answer = doctor.run(argv, cwd)
    return None if answer is None else RunResult(answer.code, answer.out)


def answering_harnesses(enabled: tuple[str, ...], probe: Probe, cwd: Path) -> tuple[tuple[str, ...], list[str]]:
    """The harnesses of ``enabled`` whose command answers ``--version`` (exits 0), in order, and a line on each for the
    record. When none answers, ``enabled`` itself: a machine where no harness is found yet keeps the payload's list.

    A command found on the path that exits non-zero does not answer (an editor can put a shim on the path that only
    says how to install the real command), so finding it is not enough.
    """
    if not enabled:
        return enabled, []
    answering: list[str] = []
    lines: list[str] = []
    for key in enabled:
        cli = fc.HARNESS_CLIS[key]
        answer = probe([cli, "--version"], cwd)
        if answer is None:
            lines.append(f"  {key}: not on the path ({cli})")
        elif answer.code != 0:
            lines.append(f"  {key}: {cli} --version exited {answer.code}")
        else:
            answering.append(key)
            lines.append(f"  {key}: {cli} answered ({_last_line(answer.output)})")
    if not answering:
        lines.append(f"  no harness command answered, so the payload's list is kept: {', '.join(enabled)}")
        return enabled, lines
    left = [key for key in enabled if key not in answering]
    said = f"  enabled: {', '.join(answering)}"
    if left:
        said += f"; left out: {', '.join(left)} (enable one later in framework.toml, then make adapters)"
    lines.append(said)
    return tuple(answering), lines


def _last_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else "no output"


def harness_files(keys: tuple[str, ...]) -> dict[str, str]:
    """The files a harness left out does not get, each path to its harness: each one's adapter, and its skills mirror
    as a folder ending in ``/``. The harness layer (``sync_adapters``) is the one table of them, read only when a
    harness is left out. Its settings file is the project's (hooks wiring and keys beyond the permission rules
    ``make adapters`` writes) and its hook is read by the hook's tests, so both stay."""
    if not keys:
        return {}
    import sync_adapters  # it imports this module, so it is read here and not at the top

    found: dict[str, str] = {}
    for harness in sync_adapters.HARNESS_TABLE:
        if harness.key in keys:
            mirror = harness.mirror and harness.mirror + "/"
            found.update({path: harness.key for path in (harness.adapter, mirror) if path})
    return found


def _owner(rel: str, files: dict[str, str]) -> str | None:
    """The harness whose generated file ``rel`` is, of ``files`` (from ``harness_files``); else None."""
    for path, key in files.items():
        if rel == path or path.endswith("/") and rel.startswith(path):
            return key
    return None


#: ``enabled = [...]`` on one line: what comes before the list, and what comes after it (a comment, the ending).
_ENABLED_LINE_RE = re.compile(r"(\s*enabled\s*=\s*)\[[^\]\n]*\](.*)\Z", re.DOTALL)


def _seed_harnesses(data: bytes, harnesses: tuple[str, ...], left_out: tuple[str, ...]) -> tuple[bytes, str]:
    """The seeded ``framework.toml`` with ``[harnesses] enabled`` set to ``harnesses``, every other line as it was, and
    the plan's note naming the ones left out.

    Only the list between the brackets changes: the line's ending and any comment after it stay as the payload has
    them, and a header may carry a comment.

    :raises fc.ConfigError: the payload's file does not parse, has no single ``[harnesses]`` table with its
        ``enabled`` list on one line, or the result is not the same configuration with that list (a fault in the
        payload, never in the target); the message names the file.
    """
    text = data.decode("utf-8")
    seeded = None
    try:
        want = dataclasses.replace(fc.parse_framework_text(text), harnesses=harnesses)
        lines = text.splitlines(keepends=True)
        headers = [i for i, line in enumerate(lines) if line.split("#", 1)[0].strip() == "[harnesses]"]
        for i in range(headers[0] + 1, len(lines)) if len(headers) == 1 else ():
            if lines[i].lstrip().startswith("["):
                break
            found = _ENABLED_LINE_RE.match(lines[i])
            if found is not None:
                listed = "[" + ", ".join(fc.toml_string(key) for key in harnesses) + "]"
                lines[i] = found.group(1) + listed + found.group(2)
                seeded = "".join(lines)
                break
        same = seeded is not None and fc.parse_framework_text(seeded) == want
    except fc.ConfigError:  # the payload's file does not parse, or a list spread over lines left its rest behind
        same = False
    if not same or seeded is None:
        raise fc.ConfigError(
            "harnesses.enabled",
            "cannot be set in the seeded framework.toml: the payload's file needs one [harnesses] table, headed on a "
            "line of its own, with its enabled list on one line",
        )
    return seeded.encode("utf-8"), f"harnesses enabled: {', '.join(harnesses)}; left out: {', '.join(left_out)}"


def _seed_journal_rules(data: bytes, run_day: str) -> tuple[bytes, str]:
    """The seeded ``framework.toml`` with ``checks.journal_rules_from``, ``checks.stream_rules_from``,
    ``checks.lane_rules_from`` and ``checks.deferral_rules_from`` all set to the day after ``run_day``, whatever the
    modules' states, and the plan's note that names the day.

    :raises fc.ConfigError: a line cannot be added to the payload's file by plain lines, or the result is not the
        same configuration with those four keys (a fault in the payload, never in the target); the field names the key.
    """
    try:
        day = fc.day_after(run_day)
    except ValueError as e:  # the last day there is
        raise fc.ConfigError("today", f"{run_day} has no day after it") from e
    text = data.decode("utf-8")
    config = fc.parse_framework_text(text)
    seeded = text
    for key in ("journal_rules_from", "stream_rules_from", "lane_rules_from", "deferral_rules_from"):
        added = fc.with_checks_key(seeded, key, day)
        config = dataclasses.replace(config, **{key: day})
        if added is None or fc.parse_framework_text(added) != config:
            raise fc.ConfigError(
                f"checks.{key}",
                "cannot be added to the seeded framework.toml: the payload's file needs one [checks] table, headed on "
                "a line of its own, that does not have the key",
            )
        seeded = added
    return seeded.encode("utf-8"), (
        f"journal rules from {day}; stream rules from {day}; lane rules from {day}; deferral rules from {day}"
    )


def _seed_roster(data: bytes, project: fc.ProjectConfig, kept: tuple[fc.Person, ...] | None) -> tuple[bytes, str]:
    """The seeded ``framework.toml`` with the owner's roster row appended, and the plan's note on it.

    ``kept`` is the roster of the target's own ``framework.toml`` (project-owned: never rewritten), or ``None`` when the
    target has none. With no login, or a kept file, the bytes are as they were and the note says what the repository's
    roster is: the owner already on it, a roster of its own, or none.
    """
    login = project.owner.login
    if kept:
        if login is not None and login.lower() in {person.login.lower() for person in kept}:
            return data, f"framework.toml kept; @{login} is on its roster"
        missing = "" if login is None else f" (@{login} is not on it: add the owner's row by hand)"
        return data, f"framework.toml kept; its roster is its own{missing}"
    if login is None:
        return data, "no login: no roster"
    if kept is not None:
        return data, "framework.toml kept: no roster seeded (add the owner's row by hand)"
    owner = fc.Person(login, project.owner.name, "owner", (project.owner.email,))
    text = data.decode("utf-8").rstrip("\n") + "\n\n" + fc.dump_person(owner)
    return text.encode("utf-8"), f"the owner, @{login}, seeded on the roster"


def format_plan(plan: Plan) -> list[str]:
    """The plan as aligned text lines, one per path."""
    width = max((len(a.path) for a in plan.actions), default=0)
    lines = []
    for a in plan.actions:
        note = f"  ({a.note})" if a.note else ""
        lines.append(f"  {a.op:<9} {a.path:<{width}}  [{a.kind}, {a.module}]{note}")
    return lines


# -------------------------------------------------------------------------
# prompts
def _slugify(name: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", name.lower())).strip("-")


_PLACEHOLDER = {
    "name": "x",
    "slug": "x",
    "owner": {"name": "x", "email": "x@x.xx"},
    "default_branch": "main",
    "signoff": True,
    "hygiene": [],
}


def _yes_no(reply: str) -> bool:
    """y/yes/true or n/no/false, in any case; anything else is rejected so a typo cannot switch a policy off."""
    lowered = reply.strip().lower()
    if lowered in ("y", "yes", "true"):
        return True
    if lowered in ("n", "no", "false"):
        return False
    raise ValueError(f"answer y or n, not {reply!r}")


def prompt_answers(ask: Callable[[str], str], say: Say) -> fc.ProjectConfig:
    """Ask for each value, re-asking until ``framework_config`` accepts it; EOF or Ctrl-C propagate to the caller."""
    answers: dict[str, Any] = copy.deepcopy(_PLACEHOLDER)

    def put(field: str, value: Any) -> None:
        if field == "owner.login" and value == "":
            answers["owner"].pop("login", None)  # empty: no login, so no roster
        elif field.startswith("owner."):
            answers["owner"][field.split(".", 1)[1]] = value
        else:
            answers[field] = value

    def ask_field(field: str, prompt: str, default: str = "", convert: Callable[[str], Any] = str) -> None:
        while True:
            reply = ask(f"{prompt}{f' [{default}]' if default else ''}: ").strip() or default
            try:
                put(field, convert(reply))
                fc.parse_project(answers)
                return
            except ValueError as e:
                say(f"  {e}")
            except fc.ConfigError as e:
                if e.field != field and not e.field.startswith(f"{field}["):
                    return  # a different field is wrong (not asked yet); this one is accepted
                say(f"  {e}")

    def identifiers(reply: str) -> list[str]:
        return [part.strip() for part in reply.split(",") if part.strip()]

    ask_field("name", "Project name")
    ask_field("slug", "Slug (lower-case, hyphens)", _slugify(answers["name"]))
    ask_field("owner.name", "Owner name")
    ask_field("owner.email", "Owner email")
    ask_field("owner.login", "Owner's GitHub login (empty: no roster)")  # no default: a wrong guess is a stranger
    ask_field("default_branch", "Default branch", "main")
    ask_field("signoff", "Require a sign-off on commits (y/n)", "y", _yes_no)
    ask_field("hygiene", "Hygiene identifiers (comma separated, may be empty)", "", identifiers)
    return fc.parse_project(answers)


# -------------------------------------------------------------------------
# running
def _default_runner(argv: list[str], cwd: Path) -> RunResult:
    """Run ``argv`` in ``cwd``, echoing its output as it arrives and returning it for the record."""
    try:
        proc = subprocess.Popen(
            argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace"
        )
    except OSError as e:
        return RunResult(127, f"could not start {argv[0]!r}: {e} (is it installed and on PATH?)")
    chunks = []
    assert proc.stdout is not None
    for line in proc.stdout:
        sys.stdout.write(line)
        chunks.append(line)
    return RunResult(proc.wait(), "".join(chunks))


def quiet_runner(argv: list[str], cwd: Path) -> RunResult:
    """Run ``argv`` in ``cwd`` and return its output without echoing it (for ``git status`` and the like)."""
    try:
        done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, errors="replace", check=False)
    except OSError as e:
        return RunResult(127, f"could not start {argv[0]!r}: {e} (is it installed and on PATH?)")
    return RunResult(done.returncode, (done.stdout or "") + (done.stderr or ""))


# On Windows a rename fails with PermissionError while another process holds the new file or the one it replaces open
# for a moment (an indexer, an antivirus scan), and succeeds a moment later (#475). A lasting refusal (a read-only
# file, a directory) is tried again too, and raised after the last try. Elsewhere a PermissionError is a real refusal,
# raised at once.
_RETRY_REPLACE = os.name == "nt"
_REPLACE_ATTEMPTS = 5
_REPLACE_FIRST_WAIT = 0.05  # seconds, doubled after each refusal: at most 0.75 s of waiting in all
_sleep = time.sleep


def _replace(temp: Path, dest: Path) -> None:
    """``os.replace``, tried again on Windows while the rename is refused with ``PermissionError``.

    :raises PermissionError: the last refusal, after ``_REPLACE_ATTEMPTS`` tries; any other error at once.
    """
    wait = _REPLACE_FIRST_WAIT
    for attempt in range(1, _REPLACE_ATTEMPTS + 1):
        try:
            os.replace(temp, dest)
            return
        except PermissionError as e:
            if not _RETRY_REPLACE:
                raise
            if attempt == _REPLACE_ATTEMPTS:
                _LOGGER.warning(f"rename to {dest} still refused after {attempt} tries; giving up: {e}")
                raise
            _LOGGER.debug(f"rename to {dest} refused ({e}); try {attempt + 1} of {_REPLACE_ATTEMPTS} in {wait:.2f} s")
            _sleep(wait)
            wait *= 2


def _publish_new(temp: Path, dest: Path) -> None:
    """Give ``temp`` the name ``dest`` only if nothing has it, in one step: a hard link fails if the name exists (a file
    made since the plan, or a symlink to nowhere), where a check followed by a rename could be too late. Where hard
    links are not available the check is made just before the rename.

    :raises FileExistsError: ``dest`` exists, or is a symlink.
    """
    message = f"{dest} appeared after the plan was made, or is a symlink; it was not replaced"
    try:
        os.link(temp, dest)
    except FileExistsError as e:
        raise FileExistsError(message) from e
    except (OSError, NotImplementedError):
        if os.path.lexists(dest):
            raise FileExistsError(message) from None
        # Never tried again: a refusal here most likely means a file appeared since the check and is held, and a
        # retry would replace the file this function exists to keep.
        os.replace(temp, dest)


def write_atomic(dest: Path, data: bytes, *, create_only: bool = False, executable: bool = False) -> None:
    """Write to a temporary name and rename, so a failure never leaves a truncated file.

    An existing file keeps its permissions; a new one is made executable when ``executable`` (the payload's file is).
    With ``create_only`` the write is refused (``FileExistsError``) if ``dest`` appeared since it was planned (or is a
    symlink, even to nowhere), so a file made in between is never replaced.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(
        prefix=dest.name + ".", suffix=".init-tmp", dir=dest.parent
    )  # unique, exclusive
    temp = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        if executable:
            os.chmod(temp, stat.S_IMODE(temp.stat().st_mode) | 0o111)
        if create_only:
            _publish_new(temp, dest)
        else:
            if dest.exists():  # the old file's mode, and the executable bit when the release now asks for it
                os.chmod(temp, stat.S_IMODE(dest.stat().st_mode) | (0o111 if executable else 0))
            _replace(temp, dest)
    except BaseException:
        _remove_temporary(temp)
        raise
    # Written: the temporary file is gone, or is create_only's hard link to the new file. A removal that fails here
    # fails the write, as before #585, so --update's rollback removes the run's temporary files, and says that the new
    # file is in place, so the rollback removes that too (#588).
    try:
        temp.unlink(missing_ok=True)
    except OSError as e:
        raise PublishedError(f"{dest} is written, but its temporary file was not removed: {e}") from e


class PublishedError(OSError):
    """``write_atomic`` put the new file in place and then failed: its temporary file could not be removed (#588).

    The only failure of ``write_atomic`` after which the file at ``dest`` is the one it wrote; after any other, a file
    there is not its own, so a caller undoing a run removes it only on this one.
    """


def _remove_temporary(temp: Path) -> None:
    """Remove ``write_atomic``'s temporary file after its write failed, never raising over that failure (#585).

    It may have taken a read-only destination's mode, which Windows refuses to delete: when the removal is refused
    its write bit is set and the removal tried once more. A removal that still fails is a warning, and the error
    that failed the write stays the one raised.
    """
    try:
        try:
            temp.unlink(missing_ok=True)
        except PermissionError:
            os.chmod(temp, stat.S_IMODE(temp.stat().st_mode) | stat.S_IWRITE)
            temp.unlink(missing_ok=True)
    except OSError as e:
        _LOGGER.warning(f"the temporary file {temp} could not be removed: {e}")


def _record(target: Path, lines: list[str]) -> Path:
    stamp = _dt.datetime.now(_dt.UTC).strftime("%Y%m%dT%H%M%S%fZ")
    path = target / "logs" / f"init-{stamp}.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


def _tail(output: str, count: int = 25) -> list[str]:
    return [f"    | {line}" for line in output.splitlines()[-count:]]


def _apply(plan: Plan, target: Path, lines: list[str]) -> None:
    """Write every create and update, the generated files, and the lock last."""
    writes = {**plan.contents, **{k: v.encode("utf-8") for k, v in plan.generated.items() if k != "framework.lock"}}
    for rel, data in writes.items():
        write_atomic(target / rel, data, executable=rel in plan.executable)
        lines.append(f"wrote {rel}")
        _LOGGER.debug(f"wrote {rel} ({len(data)} bytes)")
    if "framework.lock" in plan.generated:
        write_atomic(target / "framework.lock", plan.generated["framework.lock"].encode("utf-8"))
        lines.append("wrote framework.lock")


def _finish(args: argparse.Namespace, target: Path, runner: Runner, lines: list[str], said: dict[str, str]) -> int:
    """``uv sync`` and the target's gate, recording what each said; returns the exit status.

    ``said`` takes one word for each, for the console: ``passed``, ``FAILED``, ``skipped`` or ``not run``."""
    if args.no_sync:
        said["sync"] = "skipped"
        lines.append("uv sync skipped (--no-sync)")
    elif (target / "pyproject.toml").is_file():
        result = runner(["uv", "sync"], target)
        lines.append(f"uv sync exited {result.code}")
        said["sync"] = "FAILED" if result.code else "passed"
        if result.code:
            lines += _tail(result.output)
            lines.append("the gate was not run: uv sync failed")
            return EXIT_FAILED
    else:
        lines.append("uv sync not run: no pyproject.toml in the target")
    if args.no_checks:
        said["gate"] = "skipped"
        lines.append("the gate was skipped (--no-checks)")
    elif (target / "tools" / "check.py").is_file():
        result = runner(["uv", "run", "python", "tools/check.py"], target)
        lines.append(f"tools/check.py exited {result.code}")
        said["gate"] = "FAILED" if result.code else "passed"
        if result.code:
            lines += _tail(result.output)
            return EXIT_FAILED
    else:
        lines.append("no tools/check.py in the target, so no gate was run")
    return EXIT_OK


_COMMIT_ID_RE = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_HEAD_REF_RE = re.compile(r"ref: (refs/heads/([^\s\x00-\x1f\x7f\\:~^?*\[]+))")


def _git_text(path: Path) -> str | None:
    """The text of one of git's own small files, or None when it is not there, not readable or not text."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None


def _git_dir(target: Path) -> Path | None:
    """The folder git keeps ``target``'s ``HEAD`` in: ``.git``, or where a ``.git`` file points (a worktree, a
    submodule). None when the pointer leads to no folder."""
    git = target / ".git"
    if git.is_dir():
        return git
    pointer = (_git_text(git) or "").strip()
    where = pointer.removeprefix("gitdir:").strip() if pointer.startswith("gitdir:") else ""
    private = (target / where) if where else None
    return private if private is not None and private.is_dir() else None


def _has_ref(private: Path, ref: str) -> bool:
    """Whether branch ``ref`` has a commit: its own file, or a line of ``packed-refs``, here or in the common folder
    a worktree shares its branches through."""
    common = private / ((_git_text(private / "commondir") or "").strip() or ".")
    if any((folder / ref).is_file() for folder in (private, common)):
        return True
    packed = _git_text(common / "packed-refs") or ""
    # A line is ``<commit id> <ref>``. A comment (``#``) and a peeled tag (``^``) are not one, and neither is a
    # line of another shape: empty, only whitespace, or with more or fewer fields.
    lines = (line.split() for line in packed.splitlines() if line[:1] not in ("#", "^"))
    return any(len(fields) == 2 and fields[1] == ref for fields in lines)


def git_state(target: Path) -> tuple[str, str | None]:
    """What ``target`` is to git, and the branch its ``HEAD`` names, read from git's files and without running git.

    ``none``: no ``.git``. ``commits``: ``HEAD`` is a commit id (detached), or names a branch that has one.
    ``empty``: a repository whose ``HEAD`` names a branch with no commit yet, or one that cannot be read. The branch
    is None when ``HEAD`` is detached or is not a branch's name. ``HEAD`` is text someone else wrote, so a name with
    ``..`` in it or one that is not under ``refs/heads/`` is not followed. A history that cannot be read counts as
    none: the steps it would have spared are then printed, and cost nothing."""
    try:
        (target / ".git").lstat()
    except FileNotFoundError:
        return "none", None
    except OSError:
        return "empty", None
    try:
        private = _git_dir(target)
        head = (_git_text(private / "HEAD") or "").strip() if private is not None else ""
        if _COMMIT_ID_RE.fullmatch(head):
            return "commits", None
        named = _HEAD_REF_RE.fullmatch(head)
        if private is None or named is None or any(part in ("", ".", "..") for part in named[2].split("/")):
            return "empty", None
        return ("commits" if _has_ref(private, named[1]) else "empty"), named[2]
    except OSError:
        return "empty", None


def closing_lines(target: Path, branch: str, said: dict[str, str]) -> list[str]:
    """What the console says last: what ``uv sync`` and the gate said, then the steps to a first push, in order, and
    after it the one that has the forge require the checks (a person's act, so it is printed and never run).

    A repository that already has commits gets no steps (``make regenerate`` runs ``init new`` over one). One that
    has none and is not on ``branch`` (``git init`` without ``-b`` made another) renames its branch after the first
    commit, or the push of ``branch`` would find no such ref."""
    lines = [f"  uv sync: {said['sync']}", f"  the gate: {said['gate']}"]
    state, current = git_state(target)
    if state == "commits":
        return lines
    steps = []
    if said["sync"] != "passed" or said["gate"] != "passed":
        steps.append("uv sync, then make check, until both pass   (the record has what each said)")
    if state == "none":
        steps.append(f"git init -b {branch}")
    steps += [
        "make hooks   (once per clone; without make: uv run python tools/install_hooks.py)",
        "git add -A",
    ]
    if any((target / "launchers").glob("*.sh")):
        steps.append('git add --chmod=+x -- "launchers/*.sh"   (Windows records no executable bit; elsewhere a no-op)')
    steps += [
        "git commit -s   (as the owner; no attribution line for an AI)",
    ]
    if state == "empty" and current != branch:
        was = f"is on {current}" if current else "is on a branch that could not be read"
        steps.append(f"git branch -M {branch}   (the repository here {was})")
    steps += [
        "git remote add origin <the repository's URL>",
        f"git push -u origin {branch}",
        # --apply speaks to github.com only (#473): the step says what it needs, and what to do on another forge
        "on github.com: uv run python tools/required_checks.py --apply; "
        "on another forge, import .github/rulesets/default-branch.json by hand"
        "   (a person, never an agent; once the first CI run has finished)",
    ]
    return [*lines, f"next, in {target}:", *(f"  {number}. {step}" for number, step in enumerate(steps, 1))]


def run_new(
    args: argparse.Namespace,
    source: Path,
    runner: Runner,
    say: Say,
    warn: Say,
    ask: Callable[[str], str],
    today: str | None = None,
    probe: Probe = probe_version,
) -> int:
    """Plan, refuse or apply ``init new``; ``say`` and ``warn`` are stdout and stderr writers, ``ask`` reads a reply.

    ``probe`` runs each payload harness's ``--version`` when the target has no ``framework.toml`` (#476).
    """
    target = Path(args.target).resolve()
    source = Path(source).resolve()
    if target == source:
        warn("refused: a repository cannot be initialised from itself; give a different --target")
        return EXIT_REFUSED
    if target.is_relative_to(source):
        warn("refused: --target is inside the payload; it would become part of the payload")
        return EXIT_REFUSED
    if target.exists() and not target.is_dir():
        warn(f"refused: --target {target} exists and is not a directory")
        return EXIT_REFUSED
    try:
        if args.answers:
            project = fc.load_answers(Path(args.answers))
        elif sys.stdin.isatty():
            project = prompt_answers(ask, say)
        else:
            warn("refused: no --answers file and no terminal to ask on")
            return EXIT_REFUSED
        harnesses: tuple[str, ...] | None = None
        heard: list[str] = []
        if not (target / "framework.toml").is_file():  # only a new repository is asked; one with its own keeps it
            payload_harnesses = fc.load_framework(source / "framework.toml").harnesses
            harnesses, heard = answering_harnesses(payload_harnesses, probe, source)
        plan = plan_new(source, target, project, today, seed_roster=True, harnesses=harnesses)
    except fc.ConfigError as e:
        warn(f"refused: {e}")
        return EXIT_REFUSED
    except ManifestError as e:
        warn(f"refused: the payload itself is broken (a template bug): {e}")
        return EXIT_REFUSED
    except (EOFError, KeyboardInterrupt):
        warn("refused: the questions were not answered (input ended or was interrupted); nothing was written")
        return EXIT_REFUSED
    if plan.refusals:
        warn("refused: nothing was written")
        for refusal in plan.refusals:
            warn(f"  {refusal}")
        return EXIT_REFUSED

    started = _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds")
    lines = [f"init new, {started}", f"source {source}", f"target {target}", f"project {project.slug} ({project.name})"]
    lines.append(f"initialised {plan.initialised} (the UTC day of the first run, kept in framework.lock)")
    if heard:
        lines += ["harnesses (each command's --version):", *heard]
    lines += ["decisions:", *format_plan(plan)]
    if args.dry_run:
        say(f"init new into {target}: {len(plan.actions)} paths considered")
        for line in heard:
            say(line)
        for line in format_plan(plan):
            say(line)
        say("dry run: nothing written")
        return EXIT_OK

    status = EXIT_FAILED
    said = {"sync": "not run", "gate": "not run"}
    try:
        target.mkdir(parents=True, exist_ok=True)
        _apply(plan, target, lines)
        status = _finish(args, target, runner, lines, said)
    except OSError as e:
        lines.append(f"FAILED while writing: {e}")
        warn(f"the write failed: {e}; files written so far are listed in the record, and a re-run recovers")
    finally:
        lines.append(f"exit {status}")
        record = None
        if target.exists():
            try:
                record = _record(target, lines)
            except OSError as e:  # never let a record failure replace the real outcome
                warn(f"the run record could not be written: {e}")
    changed = sum(1 for a in plan.actions if a.op in ("create", "update"))
    _LOGGER.info(f"init new: exit {status}, {changed} files planned for {target}; record {record}")
    say(f"init new into {target}: exit {status}; record {record}")
    for line in closing_lines(target, project.default_branch, said):
        say(line)
    if status:
        warn("the repository may be incomplete, or uv sync or the gate failed (see the record)")
    return status


def main(
    argv: list[str] | None = None,
    source: Path = SOURCE,
    runner: Runner | None = None,
    today: str | None = None,
    probe: Probe = probe_version,
) -> int:
    """The command line: ``init new``; returns the exit code."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    new = sub.add_parser("new", help="write a repository from the payload")
    new.add_argument("--answers", help="answers.json, in the project.json schema; prompts on a terminal if omitted")
    new.add_argument("--target", required=True, help="the directory to write into (created if missing)")
    new.add_argument("--dry-run", action="store_true", help="print the plan and write nothing")
    new.add_argument("--no-sync", action="store_true", help="do not run uv sync at the end")
    new.add_argument("--no-checks", action="store_true", help="do not run the target's gate at the end")
    adopt = sub.add_parser("adopt", help="bring a repository that predates the template under it (see init_adopt.py)")
    adopt.add_argument("--answers", help="answers.json, in the project.json schema; prompts on a terminal if omitted")
    adopt.add_argument("--target", required=True, help="the existing repository")
    adopt.add_argument(
        "--apply", action="store_true", help="write the adoption (without it: a report, nothing written)"
    )
    adopt.add_argument(
        "--take", action="append", metavar="PATH", help="overwrite this differing file with the template's"
    )
    adopt.add_argument("--take-all", action="store_true", help="overwrite every differing file with the template's")
    adopt.add_argument(
        "--take-python",
        action="store_true",
        help="overwrite every differing Python (.py) file with the template's, and keep the documents (a kept "
        "document the template's tests read can fail them: review the report's documents too)",
    )
    adopt.add_argument("--json", action="store_true", help="print the report as JSON (not with --apply)")
    adopt.add_argument("-v", "--verbose", action="store_true", help="list every file, not only the ones that differ")
    adopt.add_argument(
        "--diff", metavar="PATH", help="print how one differing file differs from the template's, and stop"
    )
    adopt.add_argument("--off", action="append", metavar="MODULE", help="leave this module off (repeatable)")
    args = parser.parse_args(argv)
    if args.command == "adopt":
        import init_adopt

        return init_adopt.run_adopt(
            args, source, runner or quiet_runner, print, lambda text: print(text, file=sys.stderr), input, today
        )
    return run_new(
        args, source, runner or _default_runner, print, lambda text: print(text, file=sys.stderr), input, today, probe
    )


if __name__ == "__main__":
    _logging.basicConfig(level=_logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(main())
