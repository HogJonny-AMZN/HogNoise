"""
Framework: the schemas and loader for framework.toml, project.json and answers.json.
Package: tools/framework_config

``framework.toml`` says which modules are on, which harnesses are enabled, the handoff line limit, where the docs check
looks (the optional ``[docs]`` table; every key defaults to the framework's own layout), the files the hygiene check
may find an identifier in (``[[hygiene_allow]]``, each with a reason), the layer rules of ``src/`` (the optional
``[layers]`` table), the overrides, and the merge policy (``[[merge_policy]]``: the agents a repository lets merge, each
with its condition; ``merge-policy`` prints it). ``[docs] records_dirs`` names the folders whose ``.md`` files are
records (the journal, the plan and the handoffs by default), which ``tools/records_only.py`` reads.
``project.json`` holds a project's values. ``answers.json`` is the initialiser's input and uses the ``project.json``
schema. Every file is validated on load and every refusal names the field (``ConfigError.field``), so a typo is a
message and never a silently ignored key. The dumpers validate too: this module never writes a file it would refuse.

The rules that are choices, not facts, and why:

- ``checks.handoff_max_lines`` is 20 to 1000 (default 150). The upper bound is the soft length guideline of Copilot's
  instruction-file documentation; the lower keeps the check meaningful. A value other than the default needs an override
  with a reason.
- ``checks.journal_rules_from`` is optional: a quoted day, ``"YYYY-MM-DD"``, from which a session file is held to
  the new name form and the intent lines, or ``"off"``. Absent and ``off`` both leave the rules silent; they differ
  in that an update adds a day where there is no key and the journal module is on, and leaves ``off`` alone.
  It needs no override: it states when a rule starts, and does not loosen one.
- ``checks.deferral_rules_from`` is read the same way: the day from which ``deferral-ticket`` holds a design, spec
  or plan git added on it or after (#609).
- ``checks.stream_rules_from`` is read the same way: the day from which ``ticket-stopped`` holds a ticket in flight
  to its *Where it stopped* section, or ``"off"``. An update adds a day where there is no key, whatever the journal
  module's state.
- ``checks.lane_rules_from`` is read the same way: the day from which ``lane-handoff`` holds a lane's handoff, and
  the ``Lane`` line is checked, or ``"off"``. An update adds a day where there is no key; it holds nothing while
  the journal module is off.
- ``[streams] stalled_days`` is 1 to 365 (default 2): the days a ticket in flight may go without an activity-log line
  before the view calls it stalled.
- ``[ci] check_pr_attribution`` is true or false (default true): whether a pull request's description is held to
  the attribution rule (``tools/check_commit_msg.py --pr-body``; #551). False turns that one rule off: the
  description's other rules, and every rule for a commit, stay. It is written only when false, and needs no
  override: the switch is the record, and a comment beside it gives the reason.
- ``slug`` is lower-case words joined by single hyphens and starts with a letter, so it is a valid package and
  repository name everywhere (a leading digit is refused although PEP 508 allows it).
- ``owner.email`` is ``local@domain.tld`` over ASCII letters, digits and ``._%+-``; no ``<>,;"'`` or spaces, because the
  value is written into a ``Signed-off-by`` trailer and into generated files. ``user@localhost`` is refused.
- ``default_branch`` is a valid git branch name over ``A-Za-z0-9._/-``, because it is written into a CI workflow and
  into hooks.
- All free text is a single line without control characters, and ``name`` and ``owner.name`` also refuse ``<`` and
  ``>``, so a value cannot forge or break a trailer.

The module has no dependency beyond the standard library: TOML is read with ``tomllib`` and written by a small
deterministic emitter, because the schema is fixed and a writer package would be the only new dependency.
"""

from __future__ import annotations

import datetime as _dt
import errno
import json
import keyword
import logging as _logging
import os
import re
import stat
import sys
import tomllib
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.framework_config"
__version__ = "0.11.0"
__updated__ = "2026-12-17"
_LOGGER = _logging.getLogger(_MODULE_NAME)

MODULES = (
    "core",
    "journal",
    "ux",
    "python-uv",
    "tasking",
    "hygiene",
    "graph",
    "harness-adapters",
    "specimens",
    "devblog",
    "process-map",
    "payload-suite",
)
#: Modules a ``framework.toml`` may leave out, which then read as ``off``; a present one is validated like every other.
#: ``process-map`` came after 0.4.0, so an older file does not name it; ``payload-suite`` is the template's own, and
#: a repository made from it never names it. The modules of 0.4.0 stay required.
OPTIONAL_MODULES = ("process-map", "payload-suite")
#: Modules retired with no files ever behind them (issue 484). A ``framework.toml`` that still names one is read: its
#: state is validated like a module's, then left out, and a rewrite of the file drops the line.
RETIRED_MODULES = ("lanes", "branch-ownership")
MODULE_STATES = ("on", "off", "planned")
HARNESSES = ("claude", "gemini", "copilot", "codex", "cursor")
#: Each harness's command line, by its key: what ``make doctor`` and ``init new`` ask for ``--version``.
HARNESS_CLIS = {
    "claude": "claude",
    "gemini": "gemini",
    "copilot": "copilot",
    "codex": "codex",
    "cursor": "cursor-agent",
}
DEFAULT_HANDOFF_MAX_LINES = 150
HANDOFF_LIMIT_RANGE = (20, 1000)
#: How long a repository may stay behind the template's latest release before ``framework_sync.py --upstream`` fails.
DEFAULT_MAX_AGE_DAYS = 14
MAX_AGE_RANGE = (1, 365)
HANDOFF_OVERRIDE_TARGET = "handoff_max_lines"
#: ``checks.journal_rules_from`` switched off by a word: the journal's intent rules are silent, and an update that
#: would add a day where there is no key leaves this line alone.
JOURNAL_RULES_OFF = "off"
#: ``checks.stream_rules_from`` switched off by the same word: ``ticket-stopped`` is silent, and an update leaves it.
STREAM_RULES_OFF = "off"
#: ``checks.deferral_rules_from`` switched off by the same word: ``deferral-ticket`` is silent, and an update leaves
#: it.
DEFERRAL_RULES_OFF = "off"
#: ``checks.lane_rules_from`` switched off by the same word: ``lane-handoff`` and the ``Lane`` line's findings are
#: silent, and an update leaves it.
LANE_RULES_OFF = "off"
#: ``[streams] stalled_days``: how many days a ticket in flight may go without an activity-log line before it is
#: stalled; and the range a repository may set.
DEFAULT_STALLED_DAYS = 2
STALLED_DAYS_RANGE = (1, 365)
_DAY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

_SEMVER_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_UPSTREAM_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_HOST_LABEL = r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?"  # 1 to 63 characters, no hyphen at either end
_HOST_RE = re.compile(rf"{_HOST_LABEL}(\.{_HOST_LABEL})+")  # two labels or more: a hostname, never one word
_SLUG_RE = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")
_EMAIL_LOCAL = r"[A-Za-z0-9_%+-]+(\.[A-Za-z0-9_%+-]+)*"  # dot-separated; no leading, trailing or doubled dot
_EMAIL_LABEL = r"[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?"  # no leading or trailing hyphen
_EMAIL_RE = re.compile(rf"{_EMAIL_LOCAL}@{_EMAIL_LABEL}(\.{_EMAIL_LABEL})+")
_DRIVE_RE = re.compile(r"[A-Za-z]:")
_BRANCH_CHARS_RE = re.compile(r"[A-Za-z0-9._/-]+")
LOGIN_PATTERN = r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*"  # a GitHub login: no leading, trailing or doubled hyphen
LOGIN_MAX = 39  # and no more characters than this; the docs check builds its own patterns from these two
_LOGIN_RE = re.compile(LOGIN_PATTERN)
#: A lane's name on a roster row (``lanes``, ``retired_lanes``): lower-case, since it is also part of a file name,
#: ``people/<login>.<lane>.md``. The docs check builds its own patterns from these two.
LANE_PATTERN = r"[a-z0-9]+(?:-[a-z0-9]+)*"
LANE_MAX = 24
_LANE_RE = re.compile(LANE_PATTERN)
#: Names no lane may take: ``AGENTS.md`` tells a session that "none" means the bare login.
RESERVED_LANES = frozenset({"none"})
PERSON_ROLES = ("owner", "contributor")
MERGE_POLICY_KEYS = ("who", "module", "when", "reason")
_AGENT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")  # an agent's name as a harness or a layer writes it
_NAME_FORBIDDEN = "<>"
_ROOT = "<root>"
_FILE = "<file>"
_NAME_MAX = 80
#: Tables ``tools/ticket_schema.py`` owns and validates (a module's ticket lines, kinds and child id schemes). They are
#: let through here and not read: an installed layer writes them, and ``dump_framework`` does not carry them.
TICKET_TABLES = ("ticket_field", "ticket_kind", "child_ids")
#: The table ``tools/doctor.py`` owns and validates (a module's own machine checks), let through here the same way.
DOCTOR_TABLES = ("doctor_check",)
#: Every table another tool owns: accepted at the root of ``framework.toml``, validated by its owner.
OWNED_TABLES = (*TICKET_TABLES, *DOCTOR_TABLES)


class ConfigError(Exception):
    """A configuration file broke its schema; ``field`` is the dotted path of the offending key."""

    def __init__(self, field: str, message: str, source: str | None = None) -> None:
        super().__init__(field, message, source)  # all three, so copy and pickle rebuild it
        self.field = field
        self.message = message
        self.source = source

    def __str__(self) -> str:
        where = f"{self.source}: " if self.source else ""
        return f"{where}field '{self.field}': {self.message}"

    def with_source(self, source: str) -> ConfigError:
        return ConfigError(self.field, self.message, source)


@dataclass(frozen=True)
class Override:
    """A file or setting a project deliberately differs on, with the reason."""

    target: str
    reason: str


@dataclass(frozen=True)
class HygieneAllow:
    """A tracked file or directory that may carry a hygiene identifier, and why."""

    path: str
    reason: str


@dataclass(frozen=True)
class AcceptedRing:
    """Modules of one package that import each other in a ring the project keeps, and why. The modules are as
    written; compare them as a set."""

    modules: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class Person:
    """One person on the roster: a GitHub login, a name, a role, the addresses they commit with, and the lanes their
    agents work in (``lanes``) or once worked in (``retired_lanes``)."""

    login: str
    name: str
    role: str
    emails: tuple[str, ...] = ()
    lanes: tuple[str, ...] = ()
    retired_lanes: tuple[str, ...] = ()

    def lane_status(self, lane: str) -> str | None:
        """``"live"`` when ``lane`` is one of ``lanes``, ``"retired"`` when one of ``retired_lanes``, else ``None``;
        compared after ``casefold()``, so a journal's ``Builder`` is the row's ``builder``."""
        wanted = lane.casefold()
        if any(name.casefold() == wanted for name in self.lanes):
            return "live"
        if any(name.casefold() == wanted for name in self.retired_lanes):
            return "retired"
        return None


@dataclass(frozen=True)
class MergePolicy:
    """An agent the repository lets merge, as a declared exception to "an agent never merges": ``who`` (the agent's
    name), ``module`` (a template module, the policy applying only while it is on, or an installed layer such as the
    ai-studio, applying while declared), ``when`` (the condition, in prose) and ``reason``."""

    who: str
    module: str
    when: str
    reason: str


@dataclass(frozen=True)
class DocsConfig:
    """Where the docs check looks and what it leaves alone; every field defaults to the framework's own layout."""

    # in addition to the directories no configuration can put back (.git, .venv, node_modules, __pycache__)
    exclude_parts: tuple[str, ...] = (".claude", ".worktrees", ".temp", "Spikes")
    governed_dirs: tuple[str, ...] = ("Docs",)
    status_exempt: tuple[str, ...] = ("Docs/decisions/README.md",)
    adr_index: str = "Docs/decisions/README.md"
    journal_index: str = "Docs/journal/README.md"
    journal_dir: str = "Docs/journal"
    handoff: str = "Docs/handoffs/CURRENT.md"
    handoff_people_dir: str = "Docs/handoffs/people"  # one file per login: that person's session truth
    board: str = "Docs/plan/BOARD.md"
    board_dir: str = "Docs/plan/board"  # the ticket files of a board in directory form; the board path is then rendered
    glossary: str = "Docs/glossary.md"
    board_sections: tuple[str, ...] = ("## Gates", "## Now", "## Next", "## Blocked", "## Icebox")
    # the documents that must end with a Terms introduced section, and those written before the rule (only ever shrinks)
    terms_dirs: tuple[str, ...] = ("Docs/design", "Docs/superpowers/specs", "Docs/superpowers/plans")
    terms_grandfathered: tuple[str, ...] = ()
    # governed documents no other document links to on purpose (the map every other one is reached from)
    orphan_allow: tuple[str, ...] = ("Docs/README.md",)
    # append-only dated records, where a retired term may be named without its replacement; each entry is a place
    # the vocabulary check does not look, so the default is the journal alone
    retired_exempt_dirs: tuple[str, ...] = ("Docs/journal",)
    # instruction files (CLAUDE.md, GEMINI.md, AGENTS.md) allowed below the root, with the reason in the project's ADR
    instructions_allow: tuple[str, ...] = ()
    # the folders whose ordinary .md files are records: a pull request that only adds or modifies those skips the
    # tests step (tools/records_only.py). An empty list turns the skip off; it switches no check off
    records_dirs: tuple[str, ...] = ("Docs/journal", "Docs/plan", "Docs/handoffs")


@dataclass(frozen=True)
class LayersConfig:
    """The layer rules of ``src/``: the packages from the lowest layer to the highest (a package may import itself
    and the packages before it), those that are pure (standard library and themselves only), those deliberately
    outside the order, and the accepted rings: each the modules of one package that import each other in a ring
    the project has decided to keep, with its reason. ``tools/boundaries.py`` enforces it."""

    order: tuple[str, ...]
    pure: tuple[str, ...] = ()
    unlayered: tuple[str, ...] = ()
    accepted_rings: tuple[AcceptedRing, ...] = ()


@dataclass(frozen=True)
class FrameworkConfig:
    template_version: str
    modules: Mapping[str, str]
    harnesses: tuple[str, ...]
    handoff_max_lines: int
    overrides: tuple[Override, ...]
    docs: DocsConfig = DocsConfig()
    hygiene_allow: tuple[HygieneAllow, ...] = ()
    layers: LayersConfig | None = None  # None: no [layers] table, so nothing for the boundary test to hold
    upstream: str | None = None  # [host/]owner/name of the template this repository came from (``--upstream`` reads it)
    max_age_days: int = DEFAULT_MAX_AGE_DAYS
    people: tuple[Person, ...] = ()  # the [[people]] roster; empty: no roster, so nothing checks authorship
    merge_policy: tuple[MergePolicy, ...] = ()  # the [[merge_policy]] tables; empty: no agent merges
    #: ``checks.journal_rules_from``: a real ``YYYY-MM-DD`` day, ``JOURNAL_RULES_OFF``, or ``None`` (no key).
    journal_rules_from: str | None = None
    #: ``checks.stream_rules_from``: a real ``YYYY-MM-DD`` day, ``STREAM_RULES_OFF``, or ``None`` (no key).
    stream_rules_from: str | None = None
    #: ``checks.deferral_rules_from``: a real ``YYYY-MM-DD`` day, ``DEFERRAL_RULES_OFF``, or ``None`` (no key).
    deferral_rules_from: str | None = None
    #: ``checks.lane_rules_from``: a real ``YYYY-MM-DD`` day, ``LANE_RULES_OFF``, or ``None`` (no key).
    lane_rules_from: str | None = None
    #: ``[streams] stalled_days``.
    stalled_days: int = DEFAULT_STALLED_DAYS
    #: ``[ci] check_pr_attribution``: a pull request's description is held to the attribution rule (#551).
    check_pr_attribution: bool = True


@dataclass(frozen=True)
class Owner:
    name: str
    email: str
    login: str | None = None  # a GitHub login: with one, init new seeds the owner's row on the roster


@dataclass(frozen=True)
class ProjectConfig:
    name: str
    slug: str
    owner: Owner
    default_branch: str
    signoff: bool
    hygiene: tuple[str, ...]


# -------------------------------------------------------------------------
# validation helpers
def _join(prefix: str, key: str) -> str:
    return f"{prefix}.{key}" if prefix else key


def _has_control(value: str) -> bool:
    return any(unicodedata.category(c).startswith("C") for c in value)


def _is_clean(value: Any) -> bool:
    """A non-blank single line of text without control characters or lone surrogates."""
    if not isinstance(value, str) or not value.strip() or _has_control(value):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _text(value: Any, field: str, what: str = "text") -> str:
    if not _is_clean(value):
        raise ConfigError(field, f"must be non-empty single-line {what} without control characters")
    return value.strip()


def _table(data: Any, field: str, allowed: tuple[str, ...], required: tuple[str, ...]) -> dict[str, Any]:
    """``data`` as a table: a dict with only ``allowed`` keys and every ``required`` key present."""
    if not isinstance(data, dict):
        raise ConfigError(field, "must be an object (a table in TOML)")
    prefix = "" if field == _ROOT else field
    for key in data:
        if key not in allowed:
            raise ConfigError(_join(prefix, str(key)), f"unknown key (allowed: {', '.join(allowed)})")
    for key in required:
        if key not in data:
            raise ConfigError(_join(prefix, key), "is required")
    return data


def _ends_in_git(value: Any) -> bool:
    """A clone URL's ``.git`` on the name, in any case: ``release_url`` adds its own, so it would be ``.git.git``."""
    return isinstance(value, str) and value.lower().endswith(".git")


def _is_owner_name(value: str) -> bool:
    """``owner/name``: two names of letters, digits, ``_``, ``.`` and ``-``, neither of them only dots, and the name
    not ending in ``.git``."""
    return (
        _UPSTREAM_RE.fullmatch(value) is not None
        and not any(part.strip(".") == "" for part in value.split("/"))
        and not _ends_in_git(value)
    )


def _is_repository(value: Any) -> bool:
    """``owner/name`` on github.com, or ``host/owner/name`` on another GitHub host.

    Two parts are ``owner/name``. Three are a host of two labels or more (``_HOST_RE``), then ``owner/name``. Any other
    number of parts is not a repository. Whether git can reach the host is git's error at run time, not this rule's.
    """
    if not isinstance(value, str):
        return False
    parts = value.split("/")
    if len(parts) == 2:
        return _is_owner_name(value)
    if len(parts) == 3:
        return _HOST_RE.fullmatch(parts[0]) is not None and _is_owner_name(f"{parts[1]}/{parts[2]}")
    return False


def split_upstream(value: str) -> tuple[str, str]:
    """The host and the ``owner/name`` of an upstream: ``("github.com", value)`` for two parts, the host as written.

    Raises ``ValueError`` on a value the parser refuses, so a caller that skipped validation never hands git a bad host.
    """
    if not _is_repository(value):
        raise ValueError(f"not a repository like owner/name or host/owner/name: {value!r}")
    parts = value.split("/")
    if len(parts) == 2:
        return "github.com", value
    return parts[0], f"{parts[1]}/{parts[2]}"


def _is_plain_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_relative_path(text: str) -> bool:
    """A normalised relative path with forward slashes: no leading slash, drive, backslash, empty, ``.`` or ``..``
    segment, and no control character. The one rule for an override's target and a lock's keys."""
    return not (
        text.startswith("/")
        or _DRIVE_RE.match(text)
        or "\\" in text
        or any(part in ("", ".", "..") for part in text.split("/"))
        or any(ord(char) < 0x20 or ord(char) == 0x7F for char in text)
    )


def _override_target(value: Any, field: str) -> str:
    target = _text(value, field, "text naming a file or a setting")
    if not is_relative_path(target):
        raise ConfigError(field, "must be a normalised relative path with forward slashes, or a setting name")
    return target


# -------------------------------------------------------------------------
# framework.toml
def _parse_overrides(value: Any) -> tuple[Override, ...]:
    if not isinstance(value, list):
        raise ConfigError("overrides", "must be a list of tables")
    seen: set[str] = set()
    result: list[Override] = []
    for index, item in enumerate(value):
        field = f"overrides[{index}]"
        if not isinstance(item, dict):
            raise ConfigError(field, "must be a table with 'target' and 'reason'")
        _table(item, field, ("target", "reason"), ())
        if "target" not in item:
            raise ConfigError(f"{field}.target", "is required")
        target = _override_target(item["target"], f"{field}.target")
        if target in seen:
            raise ConfigError(f"{field}.target", f"'{target}' is overridden twice")
        seen.add(target)
        if "reason" not in item:
            raise ConfigError(f"{field}.reason", "is required: an override without a reason is a drift")
        result.append(Override(target, _text(item["reason"], f"{field}.reason", "text giving the reason")))
    return tuple(result)


def _parse_hygiene_allow(value: Any) -> tuple[HygieneAllow, ...]:
    """The ``[[hygiene_allow]]`` tables: a path (a file, or a directory with everything below it) and the reason it may
    carry an identifier. A reason is required: an allowlist entry without one is a hole nobody can review."""
    if not isinstance(value, list):
        raise ConfigError("hygiene_allow", "must be a list of tables")
    seen: set[str] = set()
    result: list[HygieneAllow] = []
    for index, item in enumerate(value):
        field = f"hygiene_allow[{index}]"
        if not isinstance(item, dict):
            raise ConfigError(field, "must be a table with 'path' and 'reason'")
        _table(item, field, ("path", "reason"), ("path", "reason"))
        path = _relative_path(item["path"], f"{field}.path")
        if path in seen:
            raise ConfigError(f"{field}.path", f"'{path}' is allowed twice")
        seen.add(path)
        result.append(HygieneAllow(path, _text(item["reason"], f"{field}.reason", "text giving the reason")))
    return tuple(result)


DOCS_PATH_KEYS = (
    "adr_index",
    "journal_index",
    "journal_dir",
    "handoff",
    "handoff_people_dir",
    "board",
    "board_dir",
    "glossary",
)
DOCS_PATH_LIST_KEYS = (
    "governed_dirs",
    "status_exempt",
    "terms_dirs",
    "terms_grandfathered",
    "orphan_allow",
    "retired_exempt_dirs",
    "instructions_allow",
    "records_dirs",
)
DOCS_KEYS = ("exclude_parts", *DOCS_PATH_KEYS, "board_sections", *DOCS_PATH_LIST_KEYS)
_HEADING_RE = re.compile(r"#{1,6} \S.*")
#: A check whose list is empty checks nothing, silently: refused, as a scan of zero files is a finding and not a pass.
DOCS_NONEMPTY = ("governed_dirs", "board_sections", "terms_dirs")


def _relative_path(value: Any, field: str) -> str:
    """A normalised repository-relative path with forward slashes: no drive, no ``..``, no empty part."""
    text = _text(value, field, "a repository-relative path")
    # A leading or trailing slash and a doubled one all produce an empty part, so one test covers them.
    if _DRIVE_RE.match(text) or "\\" in text or any(p in ("", ".", "..") for p in text.split("/")):
        raise ConfigError(field, "must be a normalised path relative to the repository root, with forward slashes")
    return text


def _unique_strings(value: Any, field: str, one: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ConfigError(field, "must be a list")
    items = [one(item, f"{field}[{index}]") for index, item in enumerate(value)]
    for item in items:
        if items.count(item) > 1:
            raise ConfigError(field, f"names '{item}' twice")
    return tuple(items)


def _path_part(value: Any, field: str) -> str:
    text = _text(value, field, "a directory name")
    if "/" in text or "\\" in text or text in (".", ".."):
        raise ConfigError(field, "must be one directory name, not a path")
    return text


def _heading(value: Any, field: str) -> str:
    text = _text(value, field, "a markdown heading")
    if not _HEADING_RE.fullmatch(text):
        raise ConfigError(field, "must be a markdown heading such as '## Gates'")
    return text


def parse_docs(data: Any) -> DocsConfig:
    """Validate the optional ``[docs]`` table; an absent key keeps the framework's default."""
    table = _table(data, "docs", DOCS_KEYS, ())
    values: dict[str, Any] = {}
    for key, value in table.items():
        field = f"docs.{key}"
        if key in DOCS_PATH_KEYS:
            values[key] = _relative_path(value, field)
        elif key == "exclude_parts":
            values[key] = _unique_strings(value, field, _path_part)
        elif key == "board_sections":
            values[key] = _unique_strings(value, field, _heading)
        else:
            values[key] = _unique_strings(value, field, _relative_path)
        if key in DOCS_NONEMPTY and not values[key]:
            raise ConfigError(field, "must name at least one entry: an empty list would switch its checks off")
    return DocsConfig(**values)


LAYERS_KEYS = ("order", "pure", "unlayered", "accepted_rings")
_PACKAGE_RE = re.compile(r"[a-z_][a-z0-9_]*")


def _package_name(value: Any, field: str) -> str:
    """A top-level package of ``src/``: lower-case ASCII, a valid identifier and not a keyword."""
    text = _text(value, field, "a package name")
    if not _PACKAGE_RE.fullmatch(text) or keyword.iskeyword(text):
        raise ConfigError(
            field, "must be a package name: lower-case letters, digits and underscores, not starting with a digit"
        )
    return text


def _module_name(value: Any, field: str) -> str:
    """A module as ``tools/boundaries.py`` names it: a package name, then any number of ``.identifier`` parts with
    their case kept (a module file may be ``MainWindow.py``), none of them a keyword."""
    text = _text(value, field, "a module name")
    first, *rest = text.split(".")
    if not _PACKAGE_RE.fullmatch(first) or keyword.iskeyword(first):
        raise ConfigError(field, "must be a dotted module name such as 'core.tasks', starting with its package")
    if any(not part.isidentifier() or keyword.iskeyword(part) for part in rest):
        raise ConfigError(field, "must be a dotted module name such as 'core.tasks': each part an identifier")
    return text


def _accepted_rings(value: Any, field: str) -> tuple[AcceptedRing, ...]:
    """``[[layers.accepted_rings]]``: a list of tables, each with ``modules`` (two or more modules of one package)
    and ``reason``; no ring twice, in any order. The modules are kept as written."""
    if not isinstance(value, list):
        raise ConfigError(field, "must be a list of tables, each with 'modules' and 'reason'")
    rings = []
    for index, item in enumerate(value):
        entry = f"{field}[{index}]"
        if not isinstance(item, dict):
            raise ConfigError(
                entry, "must be a table with 'modules' and 'reason', written under [[layers.accepted_rings]]"
            )
        _table(item, entry, ("modules", "reason"), ("modules", "reason"))
        where = f"{entry}.modules"
        if not isinstance(item["modules"], list):
            raise ConfigError(where, "must be a list of module names")
        names = tuple(_module_name(name, f"{where}[{at}]") for at, name in enumerate(item["modules"]))
        if len(names) < 2:
            raise ConfigError(where, "must name two modules or more: one module is no ring")
        twice = [name for name in names if names.count(name) > 1]
        if twice:
            raise ConfigError(where, f"names '{twice[0]}' twice")
        packages = sorted({name.split(".")[0] for name in names})
        if len(packages) > 1:
            raise ConfigError(
                where,
                f"names modules of '{packages[0]}' and '{packages[1]}': a ring is looked for among the modules of "
                "one package",
            )
        reason = _text(item["reason"], f"{entry}.reason", "text giving the reason")
        if frozenset(names) in [frozenset(ring.modules) for ring in rings]:
            raise ConfigError(where, f"lists the ring of '{names[0]}' a second time")
        rings.append(AcceptedRing(names, reason))
    return tuple(rings)


#: Standard-library modules removed in Python 3.12 and 3.13: still importable on the 3.11 floor.
_REMOVED_STDLIB = frozenset(
    "aifc asynchat asyncore audioop cgi cgitb chunk crypt distutils imghdr imp lib2to3 mailcap msilib nis nntplib "
    "ossaudiodev pipes smtpd sndhdr spwd sunau telnetlib uu xdrlib".split()
)
#: Import names a project's packages may not take: the standard library's, and the framework's own folders.
#: The framework's modules, importable when the tests run (``tools/`` and ``tests/`` are on the path then).
_FRAMEWORK_MODULES = frozenset(p.stem for p in Path(__file__).resolve().parent.glob("*.py")) | {"pins", "conftest"}
TAKEN_NAMES = (
    frozenset(sys.stdlib_module_names) | _REMOVED_STDLIB | _FRAMEWORK_MODULES | {"tools", "tests", "test", "__future__"}
)
#: Names Windows reserves for devices: no folder or file may be called one, with any extension.
WINDOWS_RESERVED = frozenset({"con", "prn", "aux", "nul"} | {f"{d}{n}" for d in ("com", "lpt") for n in range(1, 10)})


def import_name(slug: str) -> str:
    """The import name of a slug: its hyphens become underscores (``acme-tools`` is ``acme_tools``).

    A slug is lower-case already (``_SLUG_RE``), so this is the only change. Paths and distribution names keep the slug;
    an import package cannot hold a hyphen. A slug that is not one is refused, and so is one whose import name is a
    keyword, or would shadow a standard-library module or the framework's ``tools`` and ``tests`` (``logging``,
    ``tools``): the mock members are named for it, and a package that shadows another fails the gate on day 0.
    """
    if not isinstance(slug, str) or not _SLUG_RE.fullmatch(slug):
        raise ConfigError("slug", f"{slug!r} is not a slug: lower-case words joined by single hyphens, a letter first")
    name = slug.replace("-", "_")
    if keyword.iskeyword(name):
        raise ConfigError("slug", f"{slug!r} gives the import name {name!r}, which is a Python keyword")
    if slug in WINDOWS_RESERVED:
        raise ConfigError("slug", f"{slug!r} is a name Windows reserves: no folder can be called it there")
    shadowed = sorted({name, f"{name}_core"} & TAKEN_NAMES)
    if shadowed:
        raise ConfigError(
            "slug",
            f"{slug!r} gives the import name {shadowed[0]!r}, which the standard library or the framework already "
            "uses (its tools and tests are importable when the tests run): a package of that name would shadow it",
        )
    return name


@dataclass(frozen=True)
class Author:
    """One entry of a member manifest's ``[project] authors`` (PEP 621): a field that is absent, blank or not text is
    ``None``, and an entry that is not a table is ``Author(None, None, table=False)``, so the boundary check can name
    it."""

    name: str | None
    email: str | None
    table: bool = True


@dataclass(frozen=True)
class Member:
    """One workspace member: its folder (relative, POSIX), its distribution name and the members it may import.

    ``name`` and ``dependencies`` are normalised as packaging compares distribution names (lower case, runs of ``-``,
    ``_`` and ``.`` as one ``-``); ``packages`` are the top-level packages of its ``src/``, the names its code imports.
    ``authors`` is its manifest's ``[project] authors``, read leniently: absent or not a list is ``()``.
    ``extras`` are the names under ``[project.optional-dependencies]``, every group together and normalised as
    ``dependencies`` are: what the member declares and an install may leave out.
    ``scripts`` are the commands its manifest installs: the names under ``[project.scripts]`` and
    ``[project.gui-scripts]``, exactly as written (a command is typed, not compared as a distribution name).
    """

    path: str
    name: str
    dependencies: tuple[str, ...]
    packages: tuple[str, ...]
    authors: tuple[Author, ...] = ()
    extras: tuple[str, ...] = ()
    scripts: tuple[str, ...] = ()


_DIST_SEPARATORS_RE = re.compile(r"[-_.]+")
_REQUIREMENT_NAME_RE = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _distribution_name(text: str) -> str:
    return _DIST_SEPARATORS_RE.sub("-", text).lower()


def _toml_file(path: Path, field: str) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(field, f"cannot be read: {e}") from e


def _requirement_names(entries: object) -> list[str]:
    """The distribution names of a list of requirement strings; anything else in it, or in its place, is passed
    over, as a manifest the build would refuse is not this reader's to report."""
    names: list[str] = []
    for requirement in entries if isinstance(entries, list) else []:
        found = _REQUIREMENT_NAME_RE.match(requirement) if isinstance(requirement, str) else None
        if found:
            names.append(_distribution_name(found.group(1)))
    return names


def _member_at(root: Path, folder: Path) -> Member:
    rel = folder.relative_to(root).as_posix()
    manifest = _toml_file(folder / "pyproject.toml", f"{rel}/pyproject.toml")
    project = manifest.get("project", {}) if isinstance(manifest.get("project"), dict) else {}
    name = project.get("name") if isinstance(project.get("name"), str) else folder.name
    optional = project.get("optional-dependencies")
    groups = list(optional.values()) if isinstance(optional, dict) else []
    raw_authors = project.get("authors")
    authors = raw_authors if isinstance(raw_authors, list) else []
    tables = [project.get(key) for key in ("scripts", "gui-scripts")]
    scripts = sorted({name for table in tables if isinstance(table, dict) for name in table})
    return Member(
        rel,
        _distribution_name(name),
        tuple(_requirement_names(project.get("dependencies"))),
        tuple(src_packages(folder / "src")),
        tuple(_author(entry) for entry in authors),
        tuple(name for group in groups for name in _requirement_names(group)),
        tuple(scripts),
    )


def _author(entry: Any) -> Author:
    """One ``authors`` entry, leniently: a field that is not non-blank text is ``None``."""
    if not isinstance(entry, dict):
        return Author(None, None, table=False)
    name, email = entry.get("name"), entry.get("email")
    return Author(
        name if isinstance(name, str) and name.strip() else None,
        email if isinstance(email, str) and email.strip() else None,
    )


def path_kind(path: Path) -> str:
    """``"dir"``, ``"file"``, ``"other"`` or ``"missing"``, read with ``stat()``: ``is_dir()`` and ``is_file()`` answer
    False for a symlink loop and raise nothing (or, on Python 3.11 to 3.13, raise a permission error), so a check built
    on them passes what it never saw (framework ledger 43). The one copy every tool's walk uses.

    :raises OSError: the path is there and cannot be read (a loop, a denied folder); only a path that is not there
        (``FileNotFoundError``, ``NotADirectoryError``, a dangling link) is ``"missing"``.
    """
    try:
        mode = path.stat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return "missing"
    return "dir" if stat.S_ISDIR(mode) else "file" if stat.S_ISREG(mode) else "other"


def is_link(path: Path) -> bool:
    """A symlink, or a Windows junction, which ``is_symlink()`` does not see and ``os.walk`` follows (out of the
    repository, or round a loop until the path is too long). ``Path.is_junction`` is Python 3.12 and later, and the
    floor is 3.11, so the junction is read from the same ``lstat()``: its reparse tag is a mount point (#543). Read
    with ``lstat()`` here, not ``is_symlink()``, whose answer to a refusal changes between Python versions.

    :raises OSError: the entry is there and cannot be read (a folder that can be listed but not searched refuses it on
        POSIX); a path that is not there is no link.
    """
    try:
        found = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    if stat.S_ISLNK(found.st_mode):
        return True
    mount_point = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None)  # Windows only: absent on Linux and macOS
    if mount_point is not None and getattr(found, "st_reparse_tag", None) == mount_point:
        return True
    is_junction = getattr(path, "is_junction", None)
    return bool(is_junction is not None and is_junction())


def path_text(raw: bytes) -> str:
    """A path git printed, as the file system names it: a name that is not valid UTF-8 keeps its bytes (as surrogate
    escapes) instead of being replaced, so ``root / name`` still finds the file and a check that reads the name still
    sees it. The hygiene check and the docs check's ``conflict-marker`` both read git's names through it."""
    try:
        return os.fsdecode(raw)
    except UnicodeDecodeError:  # Windows decodes names strictly; keep the bytes the same way
        return raw.decode("utf-8", errors="surrogateescape")


def _has_python(folder: Path) -> bool:
    """Whether a file named ``*.py`` is anywhere under ``folder``, never through a link. A folder that cannot be listed,
    or an entry whose kind cannot be read, raises its ``OSError``. It is built on ``os.scandir`` because both walks the
    standard library offers pass over such a folder: ``Path.rglob`` skips one it cannot list (Python 3.12 and later),
    and ``os.walk`` reads an entry whose ``is_dir()`` raises as a file, without calling its ``onerror``. Either way a
    package whose Python sits under the failing folder was dropped without a word."""
    pending = [folder]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))
                elif entry.name.endswith(".py"):
                    return True
    return False


def src_packages(src: Path) -> list[str]:
    """The top-level names a ``src/`` provides: every folder with Python in it (a namespace package too) and every
    module at the top, as the boundary check reads them. Hidden folders, caches and ``*.egg-info`` are not packages.

    :raises ConfigError: the folder cannot be read or listed."""
    try:
        if path_kind(src) != "dir":
            return []
    except OSError as e:
        raise ConfigError(src.as_posix(), f"cannot be read: {e}") from e
    try:
        entries = sorted(src.iterdir())
    except OSError as e:
        raise ConfigError(src.as_posix(), f"cannot be listed: {e}") from e
    names = set()
    for entry in entries:
        if entry.name.startswith(".") or entry.name == "__pycache__" or entry.name.endswith(".egg-info"):
            continue
        kind = _kind_or_refuse(entry, src)
        if kind == "dir":
            try:
                has_python = _has_python(entry)
            except OSError as e:
                failed = Path(e.filename) if e.filename else entry
                where = failed.relative_to(src).as_posix() if failed.is_relative_to(src) else failed.as_posix()
                raise ConfigError(where, f"cannot be listed: {e}") from e
            if has_python:
                names.add(entry.name)
        elif kind == "file" and entry.suffix == ".py" and entry.stem != "__init__":
            names.add(entry.stem)
    return sorted(names)


def _globs(workspace: dict[str, Any], key: str) -> list[str]:
    """``members`` or ``exclude`` of a workspace table: a list of relative globs, or a ``ConfigError`` naming it."""
    value = workspace.get(key, [])
    if not isinstance(value, list) or not all(isinstance(p, str) and is_relative_path(p) for p in value):
        raise ConfigError(
            "pyproject.toml", f"[tool.uv.workspace] {key} must be a list of relative paths or globs, got {value!r}"
        )
    return value


def workspace_members(root: Path) -> tuple[Member, ...]:
    """The members the root ``pyproject.toml`` names in ``[tool.uv.workspace]``, as uv resolves them.

    Each ``members`` entry is a glob relative to the root; a match that is a folder with its own ``pyproject.toml`` is a
    member, unless an ``exclude`` glob matches it. A matched folder with no manifest is not a member (uv would refuse
    the workspace; that is uv's message to give). No root manifest, or one with no workspace, means no members. Sorted
    by path, so callers and their findings are stable.
    """
    manifest_path = root / "pyproject.toml"
    if _kind_or_refuse(manifest_path, root) != "file":
        return ()
    data = _toml_file(manifest_path, "pyproject.toml")
    workspace: Any = data
    for key in ("tool", "uv", "workspace"):
        if key not in workspace:
            return ()
        workspace = workspace[key]
        if not isinstance(workspace, dict):
            raise ConfigError("pyproject.toml", f"[{key}] in the root manifest must be a table")
    patterns = _globs(workspace, "members")
    excluded = {f.resolve() for p in _globs(workspace, "exclude") for f in root.glob(p)}
    folders = {
        found.resolve()
        for pattern in patterns
        for found in root.glob(pattern)
        if _kind_or_refuse(found, root) == "dir" and _kind_or_refuse(found / "pyproject.toml", root) == "file"
    }
    base = root.resolve()
    outside = sorted(f for f in folders if not f.is_relative_to(base))
    if outside:
        raise ConfigError("pyproject.toml", f"a workspace member resolves outside the repository: {outside[0]}")
    return tuple(_member_at(base, f) for f in sorted(folders - excluded))


# The errors ``is_dir()`` and ``is_file()`` answered False to on Python 3.11 to 3.13, as ``pathlib._ignore_error``
# listed them: a path that is not there (which ``path_kind`` has already read as missing), a bad descriptor, a loop,
# and their Windows codes (21 not ready, 123 a bad name, 1921 a link it cannot resolve). Every other error was raised.
_NOT_A_PATH_ERRNOS = frozenset({errno.ENOENT, errno.ENOTDIR, errno.EBADF, errno.ELOOP})
_NOT_A_PATH_WINERRORS = frozenset({21, 123, 1921})


def _kind_or_refuse(path: Path, base: Path) -> str:
    """``path_kind`` as ``is_dir()`` and ``is_file()`` read it on Python 3.11 to 3.13: a path that cannot be read for
    any reason but a loop (a refusal, a failing disk) is a ``ConfigError`` naming it (relative to ``base`` when it is
    under it), and a loop is ``"other"``, neither a folder nor a file, which the boundary check's own walk reports. On
    3.14 ``is_dir()`` and ``is_file()`` answer False for every error, so a refused or failing path read as no member and
    no package, in silence (framework ledger 43)."""
    try:
        return path_kind(path)
    except OSError as e:
        if e.errno in _NOT_A_PATH_ERRNOS or getattr(e, "winerror", None) in _NOT_A_PATH_WINERRORS:
            return "other"
        where = path.relative_to(base).as_posix() if path.is_relative_to(base) else path.as_posix()
        raise ConfigError(where, f"cannot be read: {e}") from e


def parse_layers(data: Any) -> LayersConfig:
    """Validate the optional ``[layers]`` table: ``order`` is required and non-empty; ``pure`` and ``unlayered`` default
    to empty; ``pure`` is a subset of ``order``; ``unlayered`` shares no name with ``order``; ``accepted_rings``
    defaults to empty (``_accepted_rings``)."""
    table = _table(data, "layers", LAYERS_KEYS, ("order",))
    order = _unique_strings(table["order"], "layers.order", _package_name)
    if not order:
        raise ConfigError("layers.order", "must name at least one package: a layers table with no layers rules nothing")
    pure = _unique_strings(table.get("pure", []), "layers.pure", _package_name)
    unlayered = _unique_strings(table.get("unlayered", []), "layers.unlayered", _package_name)
    outside = [name for name in pure if name not in order]
    if outside:
        raise ConfigError("layers.pure", f"names '{outside[0]}', which is not in layers.order")
    shared = [name for name in unlayered if name in order]
    if shared:
        raise ConfigError("layers.unlayered", f"names '{shared[0]}', which is a layer in layers.order")
    rings = _accepted_rings(table.get("accepted_rings", []), "layers.accepted_rings")
    return LayersConfig(order, pure, unlayered, rings)


def _parse_people(value: Any) -> tuple[Person, ...]:
    """The ``[[people]]`` tables: who may be named as an author in the journal. A roster needs its owner."""
    if not isinstance(value, list) or not value:
        raise ConfigError("people", "must be a non-empty list of tables")
    seen: set[str] = set()
    seen_emails: set[str] = set()
    result: list[Person] = []
    for index, item in enumerate(value):
        field = f"people[{index}]"
        if not isinstance(item, dict):
            raise ConfigError(field, "must be a table with 'login', 'name' and 'role'")
        _table(item, field, ("login", "name", "role", "emails", "lanes", "retired_lanes"), ("login", "name", "role"))
        login = _login(item["login"], f"{field}.login")
        if login.lower() in seen:
            raise ConfigError(f"{field}.login", f"'{login}' is on the roster twice (logins compare ignoring case)")
        seen.add(login.lower())
        name = _text(item["name"], f"{field}.name", "text giving the person's name")
        role = item["role"]
        if not isinstance(role, str) or role not in PERSON_ROLES:
            raise ConfigError(f"{field}.role", f"must be one of {', '.join(PERSON_ROLES)}")
        raw_emails = item.get("emails", [])
        if not isinstance(raw_emails, list):
            raise ConfigError(f"{field}.emails", "must be a list of addresses")
        for position, email in enumerate(raw_emails):
            if not isinstance(email, str) or not _EMAIL_RE.fullmatch(email):
                raise ConfigError(f"{field}.emails[{position}]", "must be an email address")
            if email.lower() in seen_emails:
                raise ConfigError(
                    f"{field}.emails[{position}]", f"'{email}' is on the roster twice (addresses compare ignoring case)"
                )
            seen_emails.add(email.lower())
        lanes, retired = _parse_lanes(item, field, login)
        result.append(Person(login, name, role, tuple(raw_emails), lanes, retired))
    if not any(person.role == "owner" for person in result):
        raise ConfigError("people", "needs a person whose role is owner: a gate names the owner")
    return tuple(result)


def is_lane(value: Any) -> bool:
    """``value`` is a lane's name: a string of ``LANE_PATTERN``, at most ``LANE_MAX`` long, that Windows does not
    reserve for a device (a lane is part of a file name) and that is not in ``RESERVED_LANES``."""
    return (
        isinstance(value, str)
        and len(value) <= LANE_MAX
        and _LANE_RE.fullmatch(value) is not None
        and value not in WINDOWS_RESERVED
        and value not in RESERVED_LANES
    )


def _parse_lanes(item: dict, field: str, login: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """A roster row's ``lanes`` and ``retired_lanes``, both optional and empty by default. Each name once across the
    two lists; nothing is compared across rows, so two people may each have a ``builder``."""
    seen: set[str] = set()
    found: list[tuple[str, ...]] = []
    for key in ("lanes", "retired_lanes"):
        raw = item.get(key, [])
        if not isinstance(raw, list):
            raise ConfigError(f"{field}.{key}", 'must be a list of lane names, such as ["main", "builder"]')
        for position, name in enumerate(raw):
            where = f"{field}.{key}[{position}]"
            if not isinstance(name, str) or len(name) > LANE_MAX or not _LANE_RE.fullmatch(name):
                raise ConfigError(
                    where,
                    f"@{login}: {name!r} is not a lane's name: 1 to {LANE_MAX} lower-case letters, digits or single "
                    "hyphens, neither first nor last",
                )
            if name in WINDOWS_RESERVED:
                raise ConfigError(
                    where,
                    f"@{login}: '{name}' is a name Windows reserves for a device: a lane is also a file name, so it "
                    "is kept off the roster",
                )
            if name in RESERVED_LANES:
                raise ConfigError(where, f"@{login}: '{name}' means the bare login, so it cannot name a lane")
            if name in seen:
                raise ConfigError(
                    where,
                    f"@{login}: '{name}' is on this row twice (lanes and retired_lanes together hold each name once)",
                )
            seen.add(name)
        found.append(tuple(raw))
    return found[0], found[1]


def _parse_merge_policy(value: Any) -> tuple[MergePolicy, ...]:
    """The ``[[merge_policy]]`` tables: every key required and one line of text, ``who`` an agent's name, ``module`` a
    module's name (lower-case words joined by hyphens), and one table per agent (names compare ignoring case)."""
    if not isinstance(value, list):
        raise ConfigError("merge_policy", "must be a list of tables, each written under [[merge_policy]]")
    seen: set[str] = set()
    result: list[MergePolicy] = []
    for index, item in enumerate(value):
        field = f"merge_policy[{index}]"
        if not isinstance(item, dict):
            raise ConfigError(
                field, f"must be a table with {', '.join(MERGE_POLICY_KEYS)}, written under [[merge_policy]]"
            )
        _table(item, field, MERGE_POLICY_KEYS, MERGE_POLICY_KEYS)
        who = _text(item["who"], f"{field}.who", "text naming an agent")
        if not _AGENT_RE.fullmatch(who):
            raise ConfigError(f"{field}.who", "must be an agent's name: letters, digits, '.', '_' and '-', no spaces")
        if who.lower() in seen:
            raise ConfigError(f"{field}.who", f"'{who}' has a merge policy twice: one agent, one condition")
        seen.add(who.lower())
        module = _text(item["module"], f"{field}.module", "text naming a module")
        if module in RETIRED_MODULES:  # no installed layer: read as one, it would lift the merge deny
            raise ConfigError(
                f"{field}.module",
                f"names the retired module '{module}', which can hold no merge policy: name the module or the "
                "installed layer that does the merging",
            )
        if not _SLUG_RE.fullmatch(module):
            raise ConfigError(
                f"{field}.module",
                "must be a module's name, lower-case words joined by hyphens: a template module "
                f"({', '.join(MODULES)}) or an installed layer's (such as ai-studio)",
            )
        when = _text(item["when"], f"{field}.when", "text giving the condition")
        reason = _text(item["reason"], f"{field}.reason", "text giving the reason")
        result.append(MergePolicy(who, module, when, reason))
    return tuple(result)


def merge_policy_in_force(config: FrameworkConfig) -> tuple[MergePolicy, ...]:
    """The merge policies that apply now: a template module's while that module is ``on``, an installed layer's (any
    other module name) while it is declared. In the order written."""
    return tuple(p for p in config.merge_policy if p.module not in MODULES or config.modules[p.module] == "on")


def merge_policy_not_in_force(config: FrameworkConfig) -> tuple[MergePolicy, ...]:
    """The merge policies of a template module that is ``off`` or ``planned``: the sync check reports each."""
    return tuple(p for p in config.merge_policy if p not in merge_policy_in_force(config))


def may_merge(config: FrameworkConfig, who: str) -> MergePolicy | None:
    """The merge policy in force that names the agent ``who`` (ignoring case), or ``None``: then it never merges."""
    return next((p for p in merge_policy_in_force(config) if p.who.lower() == who.lower()), None)


def parse_framework(data: Any) -> FrameworkConfig:
    """Validate the decoded ``framework.toml``; raises ``ConfigError`` naming the first offending field."""
    required = ("framework", "modules", "harnesses", "checks")
    _table(
        data,
        _ROOT,
        (
            *required,
            "docs",
            "hygiene_allow",
            "overrides",
            "layers",
            "people",
            "merge_policy",
            "streams",
            "ci",
            *OWNED_TABLES,
        ),
        required,
    )

    framework = _table(
        data["framework"], "framework", ("template_version", "upstream", "max_age_days"), ("template_version",)
    )
    version = framework["template_version"]
    if not isinstance(version, str) or not _SEMVER_RE.fullmatch(version):
        raise ConfigError("framework.template_version", "must be a version like 1.2.3")
    upstream = framework.get("upstream")
    if "upstream" in framework and _ends_in_git(upstream):
        raise ConfigError(
            "framework.upstream", "must name the repository without .git, like owner/name or host/owner/name"
        )
    if "upstream" in framework and not _is_repository(upstream):
        raise ConfigError(
            "framework.upstream", "must be a repository like owner/name, or host/owner/name for another GitHub host"
        )
    max_age = framework.get("max_age_days", DEFAULT_MAX_AGE_DAYS)
    age_low, age_high = MAX_AGE_RANGE
    if not _is_plain_int(max_age) or not age_low <= max_age <= age_high:
        raise ConfigError("framework.max_age_days", f"must be a whole number of days from {age_low} to {age_high}")

    required_modules = tuple(name for name in MODULES if name not in OPTIONAL_MODULES)
    table = data["modules"]
    retired = {k: v for k, v in table.items() if k in RETIRED_MODULES} if isinstance(table, dict) else {}
    current = {k: v for k, v in table.items() if k not in retired} if isinstance(table, dict) else table
    raw_modules = dict(_table(current, "modules", MODULES, required_modules))
    for name in MODULES:
        state = raw_modules.setdefault(name, "off")
        if not isinstance(state, str) or state not in MODULE_STATES:
            raise ConfigError(f"modules.{name}", f"must be one of {', '.join(MODULE_STATES)}")
    for name, state in retired.items():  # after the modules in use, so their faults are named first
        if not isinstance(state, str) or state not in MODULE_STATES:
            raise ConfigError(f"modules.{name}", f"must be one of {', '.join(MODULE_STATES)} (a retired module)")
    if raw_modules["core"] != "on":
        raise ConfigError("modules.core", "must be on: the core is not optional")
    modules = MappingProxyType({name: raw_modules[name] for name in MODULES})

    harness_table = _table(data["harnesses"], "harnesses", ("enabled",), ("enabled",))
    enabled = harness_table["enabled"]
    if not isinstance(enabled, list) or not all(isinstance(h, str) for h in enabled):
        raise ConfigError("harnesses.enabled", "must be a list of harness names")
    unknown = [h for h in enabled if h not in HARNESSES]
    if unknown:
        raise ConfigError("harnesses.enabled", f"unknown harness {unknown[0]!r} (known: {', '.join(HARNESSES)})")
    if len(set(enabled)) != len(enabled):
        raise ConfigError("harnesses.enabled", "names a harness twice")
    if enabled and modules["harness-adapters"] != "on":
        raise ConfigError("harnesses.enabled", "harnesses need the harness-adapters module to be on")

    checks = _table(
        data["checks"],
        "checks",
        ("handoff_max_lines", "journal_rules_from", "stream_rules_from", "lane_rules_from", "deferral_rules_from"),
        ("handoff_max_lines",),
    )
    limit = checks["handoff_max_lines"]
    low, high = HANDOFF_LIMIT_RANGE
    if not _is_plain_int(limit) or not low <= limit <= high:
        raise ConfigError("checks.handoff_max_lines", f"must be a whole number from {low} to {high}")

    rules_from = checks.get("journal_rules_from")
    if "journal_rules_from" in checks and rules_from != JOURNAL_RULES_OFF and not is_day(rules_from):
        raise ConfigError("checks.journal_rules_from", f'must be a quoted day, "YYYY-MM-DD", or "{JOURNAL_RULES_OFF}"')
    stream_from = checks.get("stream_rules_from")
    if "stream_rules_from" in checks and stream_from != STREAM_RULES_OFF and not is_day(stream_from):
        raise ConfigError("checks.stream_rules_from", f'must be a quoted day, "YYYY-MM-DD", or "{STREAM_RULES_OFF}"')
    lane_from = checks.get("lane_rules_from")
    if "lane_rules_from" in checks and lane_from != LANE_RULES_OFF and not is_day(lane_from):
        raise ConfigError("checks.lane_rules_from", f'must be a quoted day, "YYYY-MM-DD", or "{LANE_RULES_OFF}"')

    deferral_from = checks.get("deferral_rules_from")
    if "deferral_rules_from" in checks and deferral_from != DEFERRAL_RULES_OFF and not is_day(deferral_from):
        raise ConfigError(
            "checks.deferral_rules_from", f'must be a quoted day, "YYYY-MM-DD", or "{DEFERRAL_RULES_OFF}"'
        )

    streams = _table(data.get("streams", {}), "streams", ("stalled_days",), ())
    stalled_days = streams.get("stalled_days", DEFAULT_STALLED_DAYS)
    stalled_low, stalled_high = STALLED_DAYS_RANGE
    if not _is_plain_int(stalled_days) or not stalled_low <= stalled_days <= stalled_high:
        raise ConfigError(
            "streams.stalled_days", f"must be a whole number of days from {stalled_low} to {stalled_high}"
        )

    ci = _table(data.get("ci", {}), "ci", ("check_pr_attribution",), ())
    check_pr_attribution = ci.get("check_pr_attribution", True)
    if not isinstance(check_pr_attribution, bool):
        raise ConfigError("ci.check_pr_attribution", "must be true or false")

    overrides = _parse_overrides(data.get("overrides", []))
    if limit != DEFAULT_HANDOFF_MAX_LINES and HANDOFF_OVERRIDE_TARGET not in {o.target for o in overrides}:
        raise ConfigError(
            "checks.handoff_max_lines",
            f"differs from the default {DEFAULT_HANDOFF_MAX_LINES}, so an override with target "
            f"'{HANDOFF_OVERRIDE_TARGET}' and a reason is required",
        )
    docs = parse_docs(data["docs"]) if "docs" in data else DocsConfig()
    hygiene_allow = _parse_hygiene_allow(data.get("hygiene_allow", []))
    layers = parse_layers(data["layers"]) if "layers" in data else None
    people = _parse_people(data["people"]) if "people" in data else ()
    merge_policy = _parse_merge_policy(data.get("merge_policy", []))
    return FrameworkConfig(
        version,
        modules,
        tuple(enabled),
        limit,
        overrides,
        docs,
        hygiene_allow,
        layers,
        upstream,
        max_age,
        people,
        merge_policy,
        journal_rules_from=rules_from,
        stream_rules_from=stream_from,
        lane_rules_from=lane_from,
        deferral_rules_from=deferral_from,
        stalled_days=stalled_days,
        check_pr_attribution=check_pr_attribution,
    )


def parse_framework_text(text: str) -> FrameworkConfig:
    try:
        decoded = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError) as e:
        raise ConfigError(_FILE, f"is not valid TOML: {type(e).__name__}: {e}") from e
    return parse_framework(decoded)


_TOML_ESCAPES = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r"}


def toml_string(value: str) -> str:
    """A TOML basic string: quotes, backslashes and control characters escaped, everything else literal."""
    out = []
    for char in value:
        if char in _TOML_ESCAPES:
            out.append(_TOML_ESCAPES[char])
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            out.append(f"\\u{ord(char):04X}")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def is_day(value: Any) -> bool:
    """``value`` is a string naming a real day as ``YYYY-MM-DD`` and nothing else (no space, no time, no other form)."""
    if not isinstance(value, str) or not _DAY_RE.fullmatch(value):
        return False
    try:
        _dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def day_after(day: str) -> str:
    """The day after ``day``, both as ``YYYY-MM-DD``.

    :raises ValueError: ``day`` is not a real ``YYYY-MM-DD`` day, or is the last day there is.
    """
    if not is_day(day):
        raise ValueError(f"{day!r} is not a real YYYY-MM-DD day")
    try:
        return _dt.date.fromordinal(_dt.date.fromisoformat(day).toordinal() + 1).isoformat()
    except (ValueError, OverflowError) as e:
        raise ValueError(f"{day} has no day after it") from e


_LINE_RE = re.compile(r"[^\n]*\n|[^\n]+")  # a line as TOML has it: ended by a newline and by nothing else
_ANY_TABLE_RE = re.compile(r"\s*\[")
_CHECKS_TABLE_RE = re.compile(r"\s*\[\s*checks\s*\]\s*(#.*)?")


def _rules_key_re(key: str) -> re.Pattern[str]:
    return re.compile(rf"\s*{re.escape(key)}\s*=")


def with_journal_rules_from(text: str, day: str) -> str | None:
    """``with_checks_key(text, "journal_rules_from", day)``.

    :raises ValueError: ``day`` is not a real ``YYYY-MM-DD`` day.
    """
    return with_checks_key(text, "journal_rules_from", day)


def with_checks_key(text: str, key: str, day: str) -> str | None:
    """``text`` (a ``framework.toml``) with ``<key> = "<day>"`` added as the line after the last key line of its
    ``[checks]`` table, by plain lines: comments, order and line endings kept. A line ends at a newline only
    (``str.splitlines`` also breaks at U+2028, a form feed and others, which a TOML comment may hold, and what
    follows one would be read as a line of its own). ``None`` when that cannot be
    done: no ``[checks]`` header on a line of its own, more than one, or ``key`` there already. ``init`` and the
    update both add the day keys here; the caller checks that the result parses to what it expects.

    :raises ValueError: ``day`` is not a real ``YYYY-MM-DD`` day.
    """
    if not is_day(day):
        raise ValueError(f"{day!r} is not a real YYYY-MM-DD day")
    lines = _LINE_RE.findall(text)
    bare = [line.rstrip("\r\n") for line in lines]
    headers = [i for i, line in enumerate(bare) if _CHECKS_TABLE_RE.fullmatch(line)]
    if len(headers) != 1:
        return None
    start = headers[0]
    end = next((i for i in range(start + 1, len(bare)) if _ANY_TABLE_RE.match(bare[i])), len(bare))
    keys = [i for i in range(start + 1, end) if bare[i].strip() and not bare[i].lstrip().startswith("#")]
    key_re = _rules_key_re(key)
    if any(key_re.match(bare[i]) for i in keys):
        return None
    after = keys[-1] if keys else start
    ending = lines[after][len(bare[after]) :]
    newline = ending or ("\r\n" if "\r\n" in text else "\n")
    if not ending:
        lines[after] += newline
    lines.insert(after + 1, f"{key} = {toml_string(day)}{newline}")
    return "".join(lines)


def _framework_as_data(config: FrameworkConfig) -> dict[str, Any]:
    data: dict[str, Any] = {
        "framework": {"template_version": config.template_version},
        "modules": dict(config.modules),
        "harnesses": {"enabled": list(config.harnesses)},
        "checks": {"handoff_max_lines": config.handoff_max_lines},
    }
    if config.journal_rules_from is not None:
        data["checks"]["journal_rules_from"] = config.journal_rules_from
    if config.stream_rules_from is not None:
        data["checks"]["stream_rules_from"] = config.stream_rules_from
    if config.lane_rules_from is not None:
        data["checks"]["lane_rules_from"] = config.lane_rules_from
    if config.deferral_rules_from is not None:
        data["checks"]["deferral_rules_from"] = config.deferral_rules_from
    if config.stalled_days != DEFAULT_STALLED_DAYS:
        data["streams"] = {"stalled_days": config.stalled_days}
    if not config.check_pr_attribution:
        data["ci"] = {"check_pr_attribution": False}
    if config.upstream is not None:
        data["framework"]["upstream"] = config.upstream
    if config.max_age_days != DEFAULT_MAX_AGE_DAYS:
        data["framework"]["max_age_days"] = config.max_age_days
    changed = _docs_changes(config.docs)
    if changed:
        data["docs"] = changed
    if config.layers is not None:
        data["layers"] = {"order": list(config.layers.order)}
        if config.layers.pure:
            data["layers"]["pure"] = list(config.layers.pure)
        if config.layers.unlayered:
            data["layers"]["unlayered"] = list(config.layers.unlayered)
        if config.layers.accepted_rings:
            data["layers"]["accepted_rings"] = [
                {"modules": list(ring.modules), "reason": ring.reason} for ring in config.layers.accepted_rings
            ]
    if config.hygiene_allow:
        data["hygiene_allow"] = [{"path": a.path, "reason": a.reason} for a in config.hygiene_allow]
    if config.overrides:
        data["overrides"] = [{"target": o.target, "reason": o.reason} for o in config.overrides]
    if config.merge_policy:
        data["merge_policy"] = [
            {"who": p.who, "module": p.module, "when": p.when, "reason": p.reason} for p in config.merge_policy
        ]
    if config.people:
        data["people"] = [
            {
                "login": p.login,
                "name": p.name,
                "role": p.role,
                **({"emails": list(p.emails)} if p.emails else {}),
                **({"lanes": list(p.lanes)} if p.lanes else {}),
                **({"retired_lanes": list(p.retired_lanes)} if p.retired_lanes else {}),
            }
            for p in config.people
        ]
    return data


def _docs_changes(docs: DocsConfig) -> dict[str, Any]:
    """The ``[docs]`` keys that differ from the defaults, as TOML-ready values, in schema order."""
    default = DocsConfig()
    changed: dict[str, Any] = {}
    for key in DOCS_KEYS:
        value = getattr(docs, key)
        if value != getattr(default, key):
            changed[key] = list(value) if isinstance(value, tuple) else value
    return changed


def dump_framework(config: FrameworkConfig) -> str:
    """The deterministic TOML text of ``config``; refuses a config that ``parse_framework`` would refuse."""
    config = parse_framework(_framework_as_data(config))
    lines = ["[framework]", f"template_version = {toml_string(config.template_version)}"]
    if config.upstream is not None:
        lines += [f"upstream = {toml_string(config.upstream)}"]
    if config.max_age_days != DEFAULT_MAX_AGE_DAYS:
        lines += [f"max_age_days = {config.max_age_days}"]
    lines += ["", "[modules]"]
    lines += [f"{name} = {toml_string(config.modules[name])}" for name in MODULES]
    enabled = ", ".join(toml_string(h) for h in config.harnesses)
    lines += ["", "[harnesses]", f"enabled = [{enabled}]", "", "[checks]"]
    lines += [f"handoff_max_lines = {config.handoff_max_lines}"]
    if config.journal_rules_from is not None:
        lines += [f"journal_rules_from = {toml_string(config.journal_rules_from)}"]
    if config.stream_rules_from is not None:
        lines += [f"stream_rules_from = {toml_string(config.stream_rules_from)}"]
    if config.lane_rules_from is not None:
        lines += [f"lane_rules_from = {toml_string(config.lane_rules_from)}"]
    if config.deferral_rules_from is not None:
        lines += [f"deferral_rules_from = {toml_string(config.deferral_rules_from)}"]
    if config.stalled_days != DEFAULT_STALLED_DAYS:
        lines += ["", "[streams]", f"stalled_days = {config.stalled_days}"]
    if not config.check_pr_attribution:
        lines += ["", "[ci]", "check_pr_attribution = false"]
    changed = _docs_changes(config.docs)
    if changed:
        lines += ["", "[docs]"]
        for key, value in changed.items():
            shown = (
                "[" + ", ".join(toml_string(item) for item in value) + "]"
                if isinstance(value, list)
                else toml_string(value)
            )
            lines += [f"{key} = {shown}"]
    if config.layers is not None:
        lines += ["", "[layers]"]
        for key in LAYERS_KEYS:
            names = getattr(config.layers, key)
            if key == "accepted_rings":  # tables of their own, after the keys of [layers]
                continue
            if key == "order" or names:
                lines += [f"{key} = [" + ", ".join(toml_string(n) for n in names) + "]"]
    for ring in config.layers.accepted_rings if config.layers is not None else ():
        lines += [
            "",
            "[[layers.accepted_rings]]",
            "modules = [" + ", ".join(toml_string(name) for name in ring.modules) + "]",
            f"reason = {toml_string(ring.reason)}",
        ]
    for allowed in config.hygiene_allow:
        lines += [
            "",
            "[[hygiene_allow]]",
            f"path = {toml_string(allowed.path)}",
            f"reason = {toml_string(allowed.reason)}",
        ]
    for override in config.overrides:
        lines += ["", "[[overrides]]", f"target = {toml_string(override.target)}"]
        lines += [f"reason = {toml_string(override.reason)}"]
    for policy in config.merge_policy:
        lines += ["", "[[merge_policy]]"]
        lines += [f"{key} = {toml_string(getattr(policy, key))}" for key in MERGE_POLICY_KEYS]
    for person in config.people:
        lines += ["", *dump_person(person).rstrip("\n").split("\n")]  # not splitlines: a name may hold U+2028
    return "\n".join(lines) + "\n"


def dump_person(person: Person) -> str:
    """One ``[[people]]`` table, as ``dump_framework`` writes it (``init new`` appends the owner's with it)."""
    lines = ["[[people]]", f"login = {toml_string(person.login)}", f"name = {toml_string(person.name)}"]
    lines += [f"role = {toml_string(person.role)}"]
    if person.emails:
        lines += ["emails = [" + ", ".join(toml_string(e) for e in person.emails) + "]"]
    if person.lanes:
        lines += ["lanes = [" + ", ".join(toml_string(n) for n in person.lanes) + "]"]
    if person.retired_lanes:
        lines += ["retired_lanes = [" + ", ".join(toml_string(n) for n in person.retired_lanes) + "]"]
    return "\n".join(lines) + "\n"


# -------------------------------------------------------------------------
# project.json and answers.json
def _login(value: Any, field: str) -> str:
    """A GitHub login (a roster's, or the owner's in ``project.json``); raises ``ConfigError`` naming ``field``."""
    if value == "" and field == "owner.login":  # the prompt's empty reply omits the key; a file says so
        raise ConfigError(field, "must not be empty: omit the key for no roster")
    if not isinstance(value, str) or len(value) > LOGIN_MAX or not _LOGIN_RE.fullmatch(value):
        raise ConfigError(field, f"must be a GitHub login (1 to {LOGIN_MAX} letters, digits or single hyphens)")
    return value


def is_branch_name(value: Any) -> bool:
    """``value`` is a safe git branch name: letters, digits and ``. _ - /`` only, no leading ``-``, not ``HEAD``, no
    ``..``, no trailing ``.``, and no part that is empty, starts with ``.`` or ends ``.lock``. The default branch's
    rule, and the rule a ticket's *Where it stopped* ``Line`` names its branch by."""
    if not isinstance(value, str) or not value:
        return False
    return not (
        not _BRANCH_CHARS_RE.fullmatch(value)
        or value[0] in "-"
        or value == "HEAD"
        or ".." in value
        or value.endswith(".")
        or any(not part or part.startswith(".") or part.endswith(".lock") for part in value.split("/"))
    )


def _branch(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ConfigError("default_branch", "must be a branch name")
    if not is_branch_name(value):
        raise ConfigError(
            "default_branch",
            f"{value!r} is not a safe git branch name (letters, digits and . _ - / only; no empty or dotted parts)",
        )
    return value


class _Object(list):
    """A decoded JSON object kept as its list of ``(key, value)`` pairs, so duplicates and the path survive."""


def _unpack(node: Any, path: str) -> Any:
    """Turn ``_Object`` pairs into dicts, refusing a duplicated key with its full dotted path."""
    if isinstance(node, _Object):
        result: dict[str, Any] = {}
        for key, value in node:
            field = _join(path, str(key))
            if key in result:
                raise ConfigError(field, "appears twice in the file")
            result[key] = _unpack(value, field)
        return result
    if isinstance(node, list):
        return [_unpack(item, f"{path}[{index}]") for index, item in enumerate(node)]
    return node


def parse_project(data: Any) -> ProjectConfig:
    """Validate a decoded ``project.json`` (or ``answers.json``); raises ``ConfigError`` naming the field."""
    keys = ("name", "slug", "owner", "default_branch", "signoff", "hygiene")
    _table(data, _ROOT, keys, keys)

    name = data["name"]
    if not _is_clean(name) or len(name.strip()) > _NAME_MAX or any(c in name for c in _NAME_FORBIDDEN):
        raise ConfigError("name", f"must be single-line text of at most {_NAME_MAX} characters, without < or >")
    slug = data["slug"]
    if not isinstance(slug, str) or not _SLUG_RE.fullmatch(slug):
        raise ConfigError("slug", "must be lower-case words joined by single hyphens, starting with a letter")
    import_name(slug)  # its import name names the project's packages, so a keyword is refused here

    owner = _table(data["owner"], "owner", ("name", "email", "login"), ("name", "email"))
    owner_name = _text(owner["name"], "owner.name")
    if any(c in owner_name for c in _NAME_FORBIDDEN):
        raise ConfigError("owner.name", "must not contain < or >: it is written into a Signed-off-by trailer")
    email = owner["email"]
    if not isinstance(email, str) or not _EMAIL_RE.fullmatch(email):
        raise ConfigError("owner.email", "must look like name@domain.tld over letters, digits and . _ % + -")
    login = _login(owner["login"], "owner.login") if "login" in owner else None

    branch = _branch(data["default_branch"])
    if not isinstance(data["signoff"], bool):
        raise ConfigError("signoff", "must be true or false")

    hygiene = data["hygiene"]
    if not isinstance(hygiene, list):
        raise ConfigError("hygiene", "must be a list of identifiers (empty by default)")
    cleaned: list[str] = []
    seen: set[str] = set()
    for index, item in enumerate(hygiene):
        identifier = _text(item, f"hygiene[{index}]", "text")
        if identifier.lower() in seen:
            raise ConfigError(f"hygiene[{index}]", f"{identifier!r} is listed twice")
        seen.add(identifier.lower())
        cleaned.append(identifier)

    return ProjectConfig(name.strip(), slug, Owner(owner_name, email, login), branch, data["signoff"], tuple(cleaned))


def parse_project_text(text: str) -> ProjectConfig:
    try:
        decoded = _unpack(json.loads(text, object_pairs_hook=_Object), "")
    except (json.JSONDecodeError, RecursionError) as e:
        raise ConfigError(_FILE, f"is not valid JSON: {type(e).__name__}: {e}") from e
    return parse_project(decoded)


def dump_project(config: ProjectConfig) -> str:
    """The JSON text of ``config`` in a fixed key order; refuses a config that ``parse_project`` would refuse."""
    data = {
        "name": config.name,
        "slug": config.slug,
        "owner": {
            "name": config.owner.name,
            "email": config.owner.email,
            **({"login": config.owner.login} if config.owner.login is not None else {}),
        },
        "default_branch": config.default_branch,
        "signoff": config.signoff,
        "hygiene": list(config.hygiene),
    }
    parse_project(data)
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


# -------------------------------------------------------------------------
# files
def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, ValueError) as e:  # ValueError covers a bad encoding and a NUL byte in the path
        raise ConfigError(_FILE, f"cannot be read: {e}", str(path)) from e


def _load(path: Path, parse_text: Any) -> Any:
    path = Path(path)
    try:
        return parse_text(_read(path))
    except ConfigError as e:
        if e.source:
            raise
        raise e.with_source(str(path)) from e.__cause__


def load_framework(path: Path) -> FrameworkConfig:
    config = _load(path, parse_framework_text)
    _LOGGER.debug(f"read {path}: template {config.template_version}, harnesses {list(config.harnesses)}")
    return config


def overridden(root: Path, *paths: str) -> list[str]:
    """Which of ``paths`` the repository at ``root`` lists as an override, in the order given.

    A test that pins the framework's own text of a managed document asks this, so that a repository which kept its own
    version of that document (and said why) is not held to the framework's. A ``framework.toml`` that is missing or
    unreadable answers ``[]``: nothing is excused when the answer is not known."""
    try:
        targets = {o.target for o in load_framework(Path(root) / "framework.toml").overrides}
    except (ConfigError, OSError):
        return []
    return [p for p in paths if p in targets]


def load_project(path: Path) -> ProjectConfig:
    config = _load(path, parse_project_text)
    _LOGGER.debug(f"read {path}: project {config.slug}")
    return config


def load_answers(path: Path) -> ProjectConfig:
    """The initialiser's answers: JSON in the ``project.json`` schema; a refusal names this file and the field."""
    return load_project(path)


def merge_policy_report(config: FrameworkConfig, source: str) -> list[str]:
    """The lines ``merge-policy`` prints: each agent in force with its module, condition and reason, then each policy
    not in force and why, then the rule for everyone else."""
    if not config.merge_policy:
        return [
            f"merge policy of {source}: none declared, so no agent merges; a person on the roster may merge anything"
        ]
    lines = [f"merge policy of {source}:"]
    for policy in merge_policy_in_force(config):
        kind = "template module" if policy.module in MODULES else "installed layer"
        lines += [
            f"  {policy.who} may merge (the {kind} '{policy.module}')",
            f"    when: {policy.when}",
            f"    reason: {policy.reason}",
        ]
    for policy in merge_policy_not_in_force(config):
        state = config.modules[policy.module]
        lines += [f"  not in force: {policy.who} (the template module '{policy.module}' is {state})"]
    lines += ["a person on the roster may merge anything; no other agent merges"]
    return lines


def _merge_policy_command(arguments: list[str]) -> int:
    """``merge-policy [framework.toml]``: print who may merge and when; 0 printed, 1 the file refused, 2 a bad call."""
    if len(arguments) > 1:
        print("usage: framework_config.py merge-policy [path/to/framework.toml]", file=sys.stderr)
        return 2
    target = Path(arguments[0]) if arguments else Path(__file__).resolve().parent.parent / "framework.toml"
    try:
        config = load_framework(target)
    except ConfigError as e:
        print(e, file=sys.stderr)
        return 1
    print("\n".join(merge_policy_report(config, str(target))))
    return 0


def main(argv: list[str] | None = None) -> int:
    """Validate each named file (``*.toml`` as framework.toml, anything else as project.json); 0 if all are valid.

    ``merge-policy [framework.toml]`` instead prints the repository's merge policy (this repository's by default).
    """
    arguments = sys.argv[1:] if argv is None else argv
    if arguments[:1] == ["merge-policy"]:
        return _merge_policy_command(arguments[1:])
    status = 0
    for argument in arguments:
        target = Path(argument)
        try:
            (load_framework if target.suffix == ".toml" else load_project)(target)
        except ConfigError as e:
            print(e, file=sys.stderr)
            status = 1
        else:
            print(f"{target}: ok")
    return status


if __name__ == "__main__":
    sys.exit(main())
