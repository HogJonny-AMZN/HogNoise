"""
Framework: the ticket lines, kinds and child id schemes a module declares, read from framework.toml.
Package: tools/ticket_schema

A module adds its own ticket header lines as data, not code (``Docs/plan/board/README.md``, *Lines a module
declares*). Three tables of ``framework.toml`` hold the declarations, beside the roster and the overrides, because an
installed layer must be able to write them and the manifest is the template's, managed and rewritten on update:

.. code-block:: toml

    [[ticket_field]]
    name = "Attempts"        # the header line's label
    module = "ai-studio"     # a template module: applies while it is on; any other name: while it is declared
    sections = ["now"]       # where the line may appear
    form = "integer"         # text | integer | number | login | link | list | bool | choice
    # choices = ["a", "b"]   # with form = "choice", and only then
    # lane = true            # the line holds a ticket's lane (form text or choice); one such field at most

    [[ticket_kind]]
    name = "build"           # a Kind beyond the five core ones
    module = "ai-studio"

    [[child_ids]]
    module = "ai-studio"     # the folders of a parent whose Kind this module declares
    pattern = "<PREFIX>-NNN-<slug>"

A declared name may not be a core line's (``Cost`` stays the Icebox's estimate in days), and no name is declared twice
(names compare ignoring case). The docs check reads the declarations through ``load_schema`` and holds each declared
line to its form and sections (``ticket-field``); ``framework_config`` only lets the three tables through, so the two
parsers never disagree about who owns them. Every refusal is a ``framework_config.ConfigError`` naming the field.

A child id pattern is made of tokens and literal characters: ``YYYY-MM-DD`` (a day), ``<PREFIX>`` (an upper-case word:
a letter, then letters and digits), a run of ``N`` (that many digits or more) and ``<slug>`` (lower-case letters, digits
and single hyphens); a literal is a lower-case letter, a digit, ``-`` or ``_``. A pattern holds at least one token.
"""

from __future__ import annotations

import functools
import logging as _logging
import re
import tomllib
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import framework_config as fc

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.ticket_schema"
__version__ = "0.2.0"
__updated__ = "2026-12-16"
_LOGGER = _logging.getLogger(_MODULE_NAME)

#: The ``framework.toml`` tables this module owns; ``framework_config`` accepts them and leaves them to it.
TABLES = ("ticket_field", "ticket_kind", "child_ids")
#: The forms a declared line's value may take.
FORMS = ("text", "integer", "number", "login", "link", "list", "bool", "choice")
#: The core ticket kinds; a module may declare more.
CORE_KINDS = ("feature", "task", "bug", "document", "chore")
#: The values a ``bool`` line may hold, any case.
BOOL_VALUES = ("yes", "no", "true", "false")

#: A header line's label, as the docs check reads one (``**Name:** value``).
_NAME_RE = re.compile(r"[A-Za-z][A-Za-z ]*[A-Za-z]|[A-Za-z]")
#: A module's or a kind's name: lower-case letters, digits and single hyphens, starting with a letter.
_SLUG_NAME_RE = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
_INTEGER_RE = re.compile(r"[+-]?[0-9]+")
_NUMBER_RE = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)")
_LINK_RE = re.compile(r"\[[^\]]+\]\([^)\s]+\)|https?://\S+")
_LOGIN_RE = re.compile(rf"@(?P<login>{fc.LOGIN_PATTERN})")
#: A child id pattern's tokens, in the order they are tried.
_TOKENS = (
    ("YYYY-MM-DD", "[0-9]{4}-[0-9]{2}-[0-9]{2}"),
    ("<PREFIX>", "[A-Z][A-Z0-9]*"),
    ("<slug>", "[a-z0-9]+(?:-[a-z0-9]+)*"),
)
_LITERAL_RE = re.compile(r"[a-z0-9_-]")


@dataclass(frozen=True)
class TicketField:
    """One declared header line: its label, the module that declares it, the sections it may appear in, its form."""

    name: str
    module: str
    sections: tuple[str, ...]
    form: str
    choices: tuple[str, ...] = ()
    lane: bool = False  # ``lane = true``: the line holds a ticket's lane; at most one field in a repository


@dataclass(frozen=True)
class TicketKind:
    """One declared ``Kind`` beyond the core five, and the module that declares it."""

    name: str
    module: str


@dataclass(frozen=True)
class ChildIds:
    """A module's child id scheme: ``pattern`` names the children in the folder of a parent whose Kind it declares."""

    module: str
    pattern: str

    @property
    def regex(self) -> re.Pattern[str]:
        return compile_pattern(self.pattern)


@dataclass(frozen=True)
class TicketSchema:
    """Everything the modules declare. ``active`` keeps what applies under a set of module states."""

    fields: tuple[TicketField, ...] = ()
    kinds: tuple[TicketKind, ...] = ()
    child_ids: tuple[ChildIds, ...] = ()

    @property
    def field_names(self) -> tuple[str, ...]:
        return tuple(f.name for f in self.fields)

    def field(self, name: str) -> TicketField | None:
        """The declaration of the line ``name`` (any case), or ``None`` when nothing declares it."""
        return next((f for f in self.fields if f.name.lower() == name.lower()), None)

    @property
    def lane_field(self) -> TicketField | None:
        """The declared field marked ``lane = true``, or ``None``. The template's code reads a lane only through this;
        the one field it names is its own, ``CORE_LANE_FIELD``, which ``with_core_lane`` declares."""
        return next((f for f in self.fields if f.lane), None)

    @property
    def kind_names(self) -> tuple[str, ...]:
        return CORE_KINDS + tuple(k.name for k in self.kinds)

    def child_ids_for(self, kind: str) -> ChildIds | None:
        """The id scheme of a parent's children when the parent's Kind is ``kind``: the scheme of the module that
        declares that kind, or ``None`` (the default scheme, ``YYYY-MM-DD-<slug>``)."""
        owner = next((k.module for k in self.kinds if k.name == kind.strip().lower()), None)
        if owner is None:
            return None
        return next((c for c in self.child_ids if c.module == owner), None)

    def active(self, modules: Mapping[str, str]) -> TicketSchema:
        """The declarations that apply while the modules are in ``modules``' states (``applies``)."""
        return TicketSchema(
            tuple(f for f in self.fields if applies(f.module, modules)),
            tuple(k for k in self.kinds if applies(k.module, modules)),
            tuple(c for c in self.child_ids if applies(c.module, modules)),
        )


def applies(module: str, modules: Mapping[str, str]) -> bool:
    """A declaration applies while its module is on when the module is the template's (``framework_config.MODULES``);
    a retired module's (``framework_config.RETIRED_MODULES``) never applies; any other name is an installed layer, which
    applies while it is declared."""
    if module in fc.RETIRED_MODULES:
        return False
    return modules.get(module) == "on" if module in fc.MODULES else True


# -------------------------------------------------------------------------
# parsing
@functools.lru_cache(maxsize=64)
def compile_pattern(pattern: str) -> re.Pattern[str]:
    """A child id pattern as a regular expression matching a whole id (no ``.md``); raises ``ValueError`` naming what
    is wrong."""
    out: list[str] = []
    tokens = 0
    index = 0
    while index < len(pattern):
        token = next((t for t in _TOKENS if pattern.startswith(t[0], index)), None)
        if token is not None:
            out.append(token[1])
            index += len(token[0])
            tokens += 1
            continue
        if pattern[index] == "N":
            end = index
            while end < len(pattern) and pattern[end] == "N":
                end += 1
            out.append(f"[0-9]{{{end - index},}}")
            index, tokens = end, tokens + 1
            continue
        if not _LITERAL_RE.fullmatch(pattern[index]):
            raise ValueError(
                f"{pattern[index]!r} at {index} is neither a token (YYYY-MM-DD, <PREFIX>, N, <slug>) nor a literal "
                "(a lower-case letter, a digit, - or _)"
            )
        out.append(re.escape(pattern[index]))
        index += 1
    if tokens == 0:
        raise ValueError("holds no token (YYYY-MM-DD, <PREFIX>, N, <slug>), so it names one file")
    return re.compile("".join(out))


def _list_of_tables(value: Any, field: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise fc.ConfigError(field, "must be a list of tables (written [[" + field + "]])")
    return value


def _keys(item: dict[str, Any], field: str, allowed: tuple[str, ...], required: tuple[str, ...]) -> None:
    for key in item:
        if key not in allowed:
            raise fc.ConfigError(f"{field}.{key}", f"unknown key (allowed: {', '.join(allowed)})")
    for key in required:
        if key not in item:
            raise fc.ConfigError(f"{field}.{key}", "is required")


def _slug_name(value: Any, field: str, what: str) -> str:
    if not isinstance(value, str) or not _SLUG_NAME_RE.fullmatch(value):
        raise fc.ConfigError(field, f"must be {what}: lower-case letters, digits and single hyphens")
    return value


def _strings(value: Any, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and v.strip() for v in value):
        raise fc.ConfigError(field, "must be a non-empty list of non-empty strings")
    if len({v.strip().lower() for v in value}) != len(value):
        raise fc.ConfigError(field, "names one value twice")
    return tuple(v.strip() for v in value)


def _parse_field(item: dict[str, Any], field: str, reserved: Collection[str], sections: Collection[str]) -> TicketField:
    _keys(
        item, field, ("name", "module", "sections", "form", "choices", "lane"), ("name", "module", "sections", "form")
    )
    name = item["name"]
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name) or "  " in name:
        raise fc.ConfigError(f"{field}.name", "must be a header label: letters and single spaces, as `**Name:**` reads")
    if name.lower() in {r.lower() for r in reserved}:
        raise fc.ConfigError(f"{field}.name", f"'{name}' is a core ticket line; a module may not redefine it")
    module = _slug_name(item["module"], f"{field}.module", "a module name")
    where = _strings(item["sections"], f"{field}.sections")
    unknown = [s for s in where if s not in sections]
    if unknown:
        raise fc.ConfigError(f"{field}.sections", f"'{unknown[0]}' is not a section (one of {', '.join(sections)})")
    form = item["form"]
    if not isinstance(form, str) or form not in FORMS:
        raise fc.ConfigError(f"{field}.form", f"must be one of {', '.join(FORMS)}")
    if form == "choice":
        if "choices" not in item:
            raise fc.ConfigError(f"{field}.choices", "is required with form = 'choice'")
        choices = _strings(item["choices"], f"{field}.choices")
    elif "choices" in item:
        raise fc.ConfigError(f"{field}.choices", "is only for form = 'choice'")
    else:
        choices = ()
    lane = item.get("lane", False)
    if not isinstance(lane, bool):
        raise fc.ConfigError(f"{field}.lane", "must be true or false")
    if lane and form not in ("text", "choice"):
        raise fc.ConfigError(f"{field}.lane", "a lane field holds a role's name: form text or choice")
    return TicketField(name, module, where, form, choices, lane)


def parse_schema(data: Mapping[str, Any], *, reserved: Collection[str], sections: Collection[str]) -> TicketSchema:
    """The declarations in a decoded ``framework.toml`` (``data``), validated. ``reserved`` are the core line names a
    declaration may not take, ``sections`` the board's sections. Raises ``framework_config.ConfigError``."""
    fields: list[TicketField] = []
    for index, item in enumerate(_list_of_tables(data.get("ticket_field", []), "ticket_field")):
        declared = _parse_field(item, f"ticket_field[{index}]", reserved, sections)
        if any(f.name.lower() == declared.name.lower() for f in fields):
            raise fc.ConfigError(f"ticket_field[{index}].name", f"'{declared.name}' is declared twice")
        first = next((f for f in fields if f.lane), None)
        if declared.lane and first is not None:
            raise fc.ConfigError(
                f"ticket_field[{index}].lane",
                f"'{declared.name}' is a second lane field; '{first.name}' is one already, and a repository has at "
                "most one",
            )
        fields.append(declared)
    kinds: list[TicketKind] = []
    for index, item in enumerate(_list_of_tables(data.get("ticket_kind", []), "ticket_kind")):
        field = f"ticket_kind[{index}]"
        _keys(item, field, ("name", "module"), ("name", "module"))
        name = _slug_name(item["name"], f"{field}.name", "a kind")
        if name in CORE_KINDS or any(k.name == name for k in kinds):
            raise fc.ConfigError(f"{field}.name", f"'{name}' is a core kind or is declared twice")
        kinds.append(TicketKind(name, _slug_name(item["module"], f"{field}.module", "a module name")))
    schemes: list[ChildIds] = []
    for index, item in enumerate(_list_of_tables(data.get("child_ids", []), "child_ids")):
        field = f"child_ids[{index}]"
        _keys(item, field, ("module", "pattern"), ("module", "pattern"))
        module = _slug_name(item["module"], f"{field}.module", "a module name")
        if any(c.module == module for c in schemes):
            raise fc.ConfigError(f"{field}.module", f"'{module}' declares a child id scheme twice")
        pattern = item["pattern"]
        if not isinstance(pattern, str):
            raise fc.ConfigError(f"{field}.pattern", "must be a string such as '<PREFIX>-NNN-<slug>'")
        try:
            compile_pattern(pattern)
        except ValueError as e:
            raise fc.ConfigError(f"{field}.pattern", str(e)) from e
        schemes.append(ChildIds(module, pattern))
    return TicketSchema(tuple(fields), tuple(kinds), tuple(schemes))


def load_schema(path: Path, *, reserved: Collection[str], sections: Collection[str]) -> TicketSchema:
    """The declarations in the ``framework.toml`` at ``path``; an absent file declares nothing. A file that cannot be
    read or decoded raises ``framework_config.ConfigError``."""
    if not path.exists():
        return TicketSchema()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise fc.ConfigError("<file>", f"cannot be read for its ticket declarations: {type(e).__name__}: {e}") from e
    schema = parse_schema(data, reserved=reserved, sections=sections)
    _LOGGER.info(
        f"read {path}: {len(schema.fields)} ticket field(s), {len(schema.kinds)} kind(s), "
        f"{len(schema.child_ids)} child id scheme(s) declared"
    )
    return schema


#: The ``Lane`` line the template declares itself when the roster declares a lane and no field is marked
#: ``lane = true`` (``with_core_lane``): text, in Now, Next and Blocked.
CORE_LANE_FIELD = TicketField("Lane", "core", ("now", "next", "blocked"), "text", (), True)


def roster_declares_lanes(people: Sequence[fc.Person]) -> bool:
    """A row of ``people`` declares a lane, live or retired: the condition for the template's own ``Lane`` line and for
    the lane rules on tickets."""
    return any(person.lanes or person.retired_lanes for person in people)


def with_core_lane(schema: TicketSchema, people: Sequence[fc.Person]) -> TicketSchema:
    """``schema`` with ``CORE_LANE_FIELD`` added when a row of ``people`` declares a lane (live or retired), no field is
    marked ``lane = true``, and no field is named ``Lane`` in any case; otherwise ``schema`` itself. Applied after
    ``TicketSchema.active``, so a fork's lane field whose module is off gives way to the template's."""
    if not roster_declares_lanes(people):
        return schema
    if schema.lane_field is not None or schema.field(CORE_LANE_FIELD.name) is not None:
        return schema
    return TicketSchema((*schema.fields, CORE_LANE_FIELD), schema.kinds, schema.child_ids)


# -------------------------------------------------------------------------
# values
def form_problem(declared: TicketField, value: str, logins: Collection[str]) -> str | None:
    """Why ``value`` is not a ``declared`` line's form, or ``None``. ``logins`` is the roster, lower-cased; empty means
    there is none, so any well-formed login passes."""
    text = value.strip()
    if not text:
        return f"`{declared.name}` is empty"
    form = declared.form
    ok = True
    if form == "integer":
        ok = _INTEGER_RE.fullmatch(text) is not None
    elif form == "number":
        ok = _NUMBER_RE.fullmatch(text) is not None
    elif form == "bool":
        ok = text.lower() in BOOL_VALUES
    elif form == "choice":
        ok = text in declared.choices
    elif form == "link":
        ok = _LINK_RE.fullmatch(text) is not None
    elif form == "list":
        ok = all(part.strip() for part in text.split(","))
    elif form == "login":
        match = _LOGIN_RE.fullmatch(text)
        if match is None or len(match.group("login")) > fc.LOGIN_MAX:
            ok = False
        elif logins and match.group("login").lower() not in logins:
            return f"`{declared.name}` names {text}, who is not on the roster ([[people]] in framework.toml)"
    if ok:
        return None
    wanted = f"one of {', '.join(declared.choices)}" if form == "choice" else f"a {form}"
    if form == "bool":
        wanted = f"one of {', '.join(BOOL_VALUES)}"
    return f"`{declared.name}` is {text[:60]!r}, not {wanted} (its declaration's form, {declared.module})"
