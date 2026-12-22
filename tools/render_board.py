"""
Framework: render the board page from the ticket files of a board in directory form.
Package: tools/render_board

    uv run python tools/render_board.py            # the same as --write: render the board page from <board_dir>
    uv run python tools/render_board.py --print    # the same text on standard output; writes nothing

``make board`` runs the first form; the command is the interface and the target is a convenience.

A board in directory form keeps one file per ticket under ``board_dir`` (``Docs/plan/board/``), named
``YYYY-MM-DD-<slug>.md``, each with a title and the header lines its section needs (``check_docs`` holds the rules). The
page is the configured board path (``Docs/plan/BOARD.md``): ``## Warnings`` first when anything could not be
rendered, then ``## Waiting on you``, then a section per board heading in the fixed order Gates, Now, Next, Blocked,
Icebox, each a table of the section's tickets (open tickets first, newest first by the file's day and then its slug;
done tickets after them, struck through; ``None.`` when there are none), then ``## By owner``, each login's open
tickets of every section but the Icebox, then ``## Children`` when a ticket has any, then ``## Artifacts``: under each
ticket that one names, the designs, specs, plans, ADRs and journal files whose ``**Board:**`` header line names its id
(``check_docs.ticket_artifacts``, the same reading the ``ticket-ref`` check validates). It is **derived and not
committed** (git-ignored, and the docs check skips exactly that path once ticket files exist), so a pull request that
adds a ticket never edits the page and the page cannot drift.

**Waiting on you** (the inbox) is per person on the roster (``[[people]]`` in ``framework.toml``), in this order: the
open gates they decide (a gate with no ``Decider`` is the roster's owners'), the open tickets whose ``Question`` asks
them (``Question for you``, Blocked or not), the tickets In review they own, and the Drafts in *Next* (the Icebox's
Drafts are parked, not waiting), which wait for the roster's owners' approval. Child tickets count: a pipeline's item
blocked on a person waits on that person. A person with nothing waiting is told so; a repository with no roster is told
the inbox needs one. What waits on someone the roster does not hold (a ``Decider``, a question's login or an owner off
it, an ``Owner`` that is no login, the owners of a roster with none) is listed under *Waiting on no one on the roster*,
so it is seen and not dropped.

**Status columns.** *Now* opens with a table of a column per ticket status, Ready, In progress, In review and Changes
requested, then any other status an open ticket there has, then ``No status`` for a ticket whose ``State`` opens with
none; each open ticket is in its column, newest first. Done tickets are not in it: the table after it keeps them. It is
left out while no ticket in *Now* opens with a status.

A child ticket (in ``<board_dir>/<parent id>/``, ``check_docs`` holds its rules) is not in the sections or the view by
owner: its parent's row adds the children's count by ticket status and a link to the parent's table under
``## Children``, where each child is listed with its owner, section and state. A section of this page, not a page of its
own: nothing more is generated, and nothing more is git-ignored.

Every inline markdown link in a rendered field is rebased from the ticket file's directory to the page's, so a link that
resolves from a ticket resolves from the page; a reference-style link in a field does not resolve on the page (its
definition lives in the body, which is not rendered), so a field writes inline links. The roster is read for the inbox
only: the docs check holds a ticket's logins to it, and the page renders whatever the tickets say.

**It renders past a bad file** (the design *Tickets take the pipeline's best*, section 3). A ticket file that fails the
header rules, one that cannot be read or decoded, a parent's folder that cannot be listed, and a document whose
``Board`` line could not be read (so *Artifacts* may miss it) each go in ``## Warnings`` and on the run's output, and
the rest of the page is rendered. The docs check stays strict: it fails on every one of them.

Exit codes: 0 written; 1 written with warnings (each named above); 2 something the page cannot be made without could not
be read or written (the configuration, the board directory, the page), or the board is not in directory form (no ticket
file under ``board_dir``: the board is hand-kept and there is nothing to render). ``--root PATH`` points it at another
repository (the default is the one this file is in); ``-v`` logs what it read, decided and wrote to standard error.
"""

from __future__ import annotations

import argparse
import logging as _logging
import os
import posixpath
import re
import sys
import tempfile
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import check_docs as cd
import framework_config as fc
import log_setup
import ticket_schema as ts

_MODULE_NAME = "tools.render_board"
__version__ = "0.5.4"
__updated__ = "2026-12-16"
_LOGGER = _logging.getLogger(_MODULE_NAME)

ROOT = Path(__file__).resolve().parents[1]
HEADER = cd.BOARD_HEADER
#: An inline markdown link: the text, the destination (bare, or in angle brackets, which may hold spaces), and anything
#: after a space inside the parentheses (a title).
_LINK_RE = re.compile(r"\[([^\]]*)\]\((?:<([^>\n]*)>|([^)\s]+))((?:\s[^)]*)?)\)")
#: The statuses *Now*'s columns always show, in the order work moves through them.
NOW_COLUMNS = ("Ready", "In progress", "In review", "Changes requested")
#: The column of an open ticket whose ``State`` opens with no ticket status.
NO_STATUS = "No status"
#: At most this many unreadable documents are named in the warning about *Artifacts*; the run's output names each.
_NAMED_MAX = 5
#: What waits on a person, each kind by its name. A question is any open ticket's ``Question``, Blocked or not.
GATE_KIND = "Gate to decide"
QUESTION_KIND = "Question for you"
REVIEW_KIND = "In review, yours"
DRAFT_KIND = "Draft to approve"
#: The kinds in the inbox's order.
INBOX_KINDS = (GATE_KIND, QUESTION_KIND, REVIEW_KIND, DRAFT_KIND)
#: The inbox's heading for what waits on someone and reaches no one on the roster.
UNROUTED_HEADING = "Waiting on no one on the roster"
_OWNERS = "the roster's owners"
_NO_OWNER = "its owner"


class BoardError(Exception):
    """Something the tool could not read or write, or a board that is hand-kept; ``main`` reports it and exits 2."""


@dataclass(frozen=True)
class Rendered:
    """A ticket read for the page: the parsed ticket, the problems the rules found with it, and its parent's id when it
    is a child ticket. A ticket with a problem is shown only in the warnings, by its file."""

    ticket: cd.Ticket
    problems: tuple[str, ...]
    parent: str | None = None

    @property
    def sort_key(self) -> tuple[str, str]:  # a child named by a module's scheme has no day: by its id
        return (self.ticket.day, self.ticket.slug or self.ticket.id)


# -------------------------------------------------------------------------
# reading the tickets
def _configuration(base: Path) -> tuple[fc.DocsConfig, ts.TicketSchema, tuple[fc.Person, ...]]:
    path = base / "framework.toml"
    if not path.exists():
        _LOGGER.info(f"no framework.toml under {base}: the default board paths apply, and there is no roster")
        return fc.DocsConfig(), ts.TicketSchema(), ()
    try:
        config = fc.load_framework(path)
        schema = cd.load_ticket_schema(path, config.modules, config.people)
    except fc.ConfigError as e:
        raise BoardError(f"cannot read {path}: {e}") from e
    docs = config.docs
    if docs.board_sections != fc.DocsConfig().board_sections:
        _LOGGER.info(
            "board_sections is set in framework.toml; it applies to a hand-kept board only and is ignored here"
        )
    _LOGGER.info(
        f"read {path}: board directory {docs.board_dir}, page {docs.board}, {len(config.people)} on the roster"
    )
    return docs, schema, config.people


def _unreadable(rel: str, problem: str, parent: str | None = None) -> Rendered:
    """A ticket file (or a parent's folder) the page could not read, as a ticket with only that problem."""
    day, slug = cd.ticket_file_name(posixpath.basename(rel)) or ("", "")
    _LOGGER.warning(f"{rel}: {problem}; it goes in the page's warnings and the rest is rendered")
    return Rendered(cd.Ticket(rel, day, slug, "", {}, (problem,)), (problem,), parent)


def _read_ticket(
    base: Path, directory: Path, name: str, rel: str, schema: ts.TicketSchema, scheme: ts.ChildIds | None = None
) -> tuple[Rendered, str | None]:
    """One ticket file, parsed with the problems the rules found, at its own ``conflict-marker-size``
    (``check_docs.ticket_marker_size``); one that cannot be read is a ticket with that problem and no text."""
    try:
        text = (directory / name).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        return _unreadable(rel, f"cannot be read: {type(e).__name__}: {e}"), None
    ticket = cd.parse_ticket(rel, text, schema.field_names, marker_size=cd.ticket_marker_size(base, rel, text))
    return Rendered(ticket, tuple(cd.ticket_problems(ticket, set(), schema.field_names, scheme))), text


def _children(
    base: Path, docs: fc.DocsConfig, schema: ts.TicketSchema, parent: Rendered, text: str | None
) -> list[Rendered]:
    """The child tickets in ``parent``'s folder, if it has one, named by the folder's scheme (``check_docs``'s). A
    folder that cannot be listed is one warning in their place; a parent that could not be read gives its folder the
    default scheme."""
    folder = base / docs.board_dir / parent.ticket.id
    if not folder.is_dir():
        return []
    rel_folder = posixpath.join(docs.board_dir, parent.ticket.id)
    try:
        names = sorted(entry.name for entry in folder.iterdir())
    except OSError as e:
        return [_unreadable(rel_folder, f"its folder of children cannot be listed: {type(e).__name__}: {e}")]
    scheme = cd.child_scheme(schema, text)
    found: list[Rendered] = []
    for name in names:
        if not cd.is_child_name(name, scheme) or not (folder / name).is_file():
            continue
        rel = posixpath.join(rel_folder, name)
        child, _ = _read_ticket(base, folder, name, rel, schema, scheme)
        found.append(Rendered(child.ticket, child.problems, parent.ticket.id))
    return found


def read_tickets(base: Path, docs: fc.DocsConfig, schema: ts.TicketSchema | None = None) -> list[Rendered]:
    """Every ticket file under the board directory, parsed, with the problems the rules found, and the children in each
    parent's folder; a file that is not a ticket file is left alone (the docs check's finding), and a ticket file that
    cannot be read is a ticket with that problem, so the rest still renders."""
    schema = schema if schema is not None else ts.TicketSchema()
    directory = base / docs.board_dir
    try:
        names = sorted(entry.name for entry in directory.iterdir())
    except FileNotFoundError:  # no board directory: the usual hand-kept board, as an empty one is (issue #96)
        names = []
    except OSError as e:  # there, and unreadable or not a directory: an error, never "hand-kept" (ledger P-16)
        raise BoardError(f"cannot list the board directory {directory}: {type(e).__name__}: {e}") from e
    tickets: list[Rendered] = []
    for name in names:
        if cd.ticket_file_name(name) is None:
            continue
        rendered, text = _read_ticket(base, directory, name, posixpath.join(docs.board_dir, name), schema)
        tickets.append(rendered)
        tickets += _children(base, docs, schema, rendered, text)
    _LOGGER.info(f"read {len(names)} entries in {directory}: {len(tickets)} ticket file(s), children included")
    if not tickets:
        raise BoardError(
            f"no ticket file under {docs.board_dir}: the board is hand-kept, and there is nothing to render"
        )
    return tickets


# -------------------------------------------------------------------------
# the page
def plain_text(text: str) -> str:
    """``text`` with every control, format and line- or paragraph-separator character turned into a space, so a field
    cannot split a table row or reorder the text around it."""
    return "".join(" " if unicodedata.category(char) in ("Cc", "Cf", "Zl", "Zp") else char for char in text)


def _cell(text: str) -> str:
    """A field as a table cell: plain, pipes escaped, the markdown it carries (links, emphasis) kept."""
    return plain_text(text).replace("|", "\\|").strip()


def rebase_links(text: str, from_dir: str, to_dir: str) -> str:
    """``text`` with every relative link destination rewritten from ``from_dir`` to ``to_dir`` (repository-relative
    POSIX directories). A URL, a fragment-only link and a root-relative link are left as they are."""

    def rewrite(match: re.Match[str]) -> str:
        label, bracketed, bare, rest = match.group(1), match.group(2), match.group(3), match.group(4)
        target = bracketed if bracketed is not None else bare
        if target.startswith(("#", "/")) or re.match(r"^(?://|[A-Za-z][A-Za-z0-9+.-]+:)", target):
            return match.group(0)
        path, sep, fragment = target.partition("#")
        absolute = posixpath.normpath(posixpath.join(from_dir, path)) if path else ""
        moved = posixpath.relpath(absolute, to_dir) if absolute else ""
        destination = f"<{moved}{sep}{fragment}>" if bracketed is not None else f"{moved}{sep}{fragment}"
        return f"[{label}]({destination}{rest})"

    return _LINK_RE.sub(rewrite, text)


def _href(rel: str, page_dir: str) -> str:
    """A link destination from the page to ``rel``, percent-encoded: a space would break the link, and a ``#`` or ``?``
    would become a fragment or a query. The docs check decodes it again."""
    return quote(posixpath.relpath(rel, page_dir), safe="/")


def _title_link(rendered: Rendered, page_dir: str) -> str:
    ticket = rendered.ticket
    target = _href(ticket.rel, page_dir)
    return f"[{_cell(ticket.title) or ticket.slug}]({target})"


def _owner(ticket: cd.Ticket) -> str:
    return _cell(ticket.owner) if ticket.owner else "none"


def _section_tickets(tickets: list[Rendered], section: str) -> list[Rendered]:
    members = [r for r in tickets if not r.problems and r.parent is None and r.ticket.section == section]
    open_tickets = sorted((r for r in members if not r.ticket.done), key=lambda r: r.sort_key, reverse=True)
    done_tickets = sorted((r for r in members if r.ticket.done), key=lambda r: r.sort_key, reverse=True)
    return open_tickets + done_tickets


def children_anchor(parent_id: str) -> str:
    """The id of the children's list of a parent on the page, linked from the parent's row."""
    return f"children-{parent_id}"


def status_counts(children: list[Rendered]) -> str:
    """The children's counts by ticket status, in the list's order (``2 In progress, 1 Landed``); a child whose state
    opens with no status counts as ``no status``."""
    counts: dict[str, int] = {}
    for r in children:
        word = r.ticket.status or "no status"
        counts[word] = counts.get(word, 0) + 1
    order = [*cd.TICKET_STATUSES, "no status"]
    return ", ".join(f"{counts[word]} {word}" for word in order if word in counts)


def _login(value: str) -> str:
    """``@login`` as the key a roster login is compared by (GitHub logins ignore case); ``""`` for anything else."""
    return value[1:].lower() if value.startswith("@") else ""


@dataclass(frozen=True)
class Waiting:
    """One thing that waits on a person: what it is (one of ``INBOX_KINDS``), the ticket, the detail shown (its state,
    or for a question the question), whom it waits on (lower-case logins; empty when it names none) and how that is
    said where it reaches no one on the roster."""

    kind: str
    rendered: Rendered
    detail: str
    whom: tuple[str, ...]
    said: str


def _waiting(tickets: list[Rendered], people: tuple[fc.Person, ...]) -> list[Waiting]:
    """Everything that waits on someone, in the order gates to decide, questions to answer, tickets in review, Drafts
    to approve; within each, newest first. A done ticket, an Icebox Draft and a ticket with a problem wait on
    nobody."""
    owners = tuple(person.login.lower() for person in people if person.role == "owner")
    readable = sorted((r for r in tickets if not r.problems and not r.ticket.done), key=lambda r: r.sort_key)
    found: list[Waiting] = []
    for kind in INBOX_KINDS:
        for r in reversed(readable):
            ticket = r.ticket
            detail = ticket.state
            if kind == GATE_KIND and ticket.section == "gate":
                written = ticket.lines.get("Decider", "").strip()
                decider = _login(written)
                whom, said = ((decider,), written) if decider else (owners, _OWNERS)
                detail = ticket.state if decider else f"{ticket.state} (no `Decider`: the roster's owners)"
            elif kind == QUESTION_KIND and (asked := cd.question_of(ticket)) is not None:
                whom = tuple(login.lower() for login in asked[0])
                said, detail = ", ".join(f"@{login}" for login in asked[0]), asked[1]
            elif kind == REVIEW_KIND and ticket.status == "In review":
                owner = _login(ticket.owner)
                whom, said = ((owner,), ticket.owner) if owner else ((), _NO_OWNER)
            elif kind == DRAFT_KIND and ticket.status == "Draft" and ticket.section == "next":
                whom, said = owners, _OWNERS
            else:
                continue
            found.append(Waiting(kind, r, detail, tuple(dict.fromkeys(whom)), said))
    return found


def inbox(tickets: list[Rendered], people: tuple[fc.Person, ...]) -> dict[str, list[tuple[str, Rendered, str]]]:
    """What waits on each person on the roster, by lower-case login: ``(what, ticket, detail)`` in the order gates to
    decide, questions to answer, tickets in review they own, Drafts to approve; within each, newest first. ``detail``
    is the ticket's state, or for a question the question.

    A gate with no ``Decider`` and a Draft in *Next* wait on the roster's owners (``role = "owner"``). A done ticket, an
    Icebox Draft and a ticket with a problem wait on nobody. What reaches no one on the roster is ``unrouted``'s."""
    found: dict[str, list[tuple[str, Rendered, str]]] = {person.login.lower(): [] for person in people}
    for item in _waiting(tickets, people):
        for login in item.whom:
            if login in found:
                found[login].append((item.kind, item.rendered, item.detail))
    return found


def unrouted(tickets: list[Rendered], people: tuple[fc.Person, ...]) -> list[tuple[str, Rendered, str]]:
    """What waits on someone and reaches no one on the roster, as ``(what, ticket, detail)``, the detail saying whom it
    waits on: a Decider, a question's login or an owner off the roster, an owner that is not a login, or the roster's
    owners where it has none. Listed on the page, so nothing waits unseen (review D23)."""
    roster = {person.login.lower() for person in people}
    found: list[tuple[str, Rendered, str]] = []
    for item in _waiting(tickets, people):
        if any(login in roster for login in item.whom):
            continue
        if item.whom:
            why = f"waits on {item.said}, not on the roster"
        elif item.said == _OWNERS:
            why = "waits on the roster's owners, and it has none"
        else:
            why = "waits on its owner, and its `Owner` names no login"
        found.append((item.kind, item.rendered, f"{item.detail} ({why})"))
    return found


def _inbox_lines(
    tickets: list[Rendered], people: tuple[fc.Person, ...], page_dir: str, rebase: Callable[..., str]
) -> list[str]:
    """``## Waiting on you``: a heading per person on the roster, in its order, with what waits on them."""
    lines = ["## Waiting on you", ""]
    if not people:
        return [*lines, "No roster (`[[people]]` in `framework.toml`): the inbox is per person on it.", ""]
    lines += [
        "What waits on each person on the roster: the gates they decide, the questions asked of them, their tickets in",
        "review, and the Drafts in *Next* waiting for approval (the roster's owners').",
        "",
    ]
    waiting = inbox(tickets, people)
    for person in people:
        lines += [f"### @{_cell(person.login)}", ""]
        items = waiting.get(person.login.lower(), [])
        if not items:
            lines.append("Nothing waiting.")
        for kind, r, detail in items:
            lines.append(f"- {kind}: {_title_link(r, page_dir)}: {rebase(detail, r.ticket)}")
        lines.append("")
    lost = unrouted(tickets, people)
    if lost:
        _LOGGER.warning(f"{len(lost)} item(s) wait on no one on the roster; listed under 'Waiting on no one'")
        lines += [
            f"### {UNROUTED_HEADING}",
            "",
            "Each waits on someone the roster does not hold: name a person on it (`Decider`, `Question`, `Owner`), or",
            "add them to the roster (`[[people]]` in `framework.toml`).",
            "",
        ]
        lines += [f"- {kind}: {_title_link(r, page_dir)}: {rebase(detail, r.ticket)}" for kind, r, detail in lost]
        lines.append("")
    return lines


def _now_columns(tickets: list[Rendered], page_dir: str) -> list[str]:
    """*Now*'s open tickets as a column per ticket status (``NOW_COLUMNS``, then any other status there, then
    ``NO_STATUS``), each newest first; nothing while no ticket in *Now* opens with a status."""
    members = [r for r in _section_tickets(tickets, "now") if not r.ticket.done]
    if not any(r.ticket.status for r in members):
        return []
    columns: dict[str, list[Rendered]] = {status: [] for status in NOW_COLUMNS}
    for status in cd.TICKET_STATUSES:
        if status not in columns and any(r.ticket.status == status for r in members):
            columns[status] = []
    for r in members:
        columns.setdefault(r.ticket.status or NO_STATUS, []).append(r)
    names = list(columns)
    lines = [
        "Open tickets by ticket status; the table after it holds each one's state.",
        "",
        "| " + " | ".join(names) + " |",
        "| " + " | ".join("---" for _ in names) + " |",
    ]
    for row in range(max(len(column) for column in columns.values())):
        cells = []
        for name in names:
            column = columns[name]
            r = column[row] if row < len(column) else None
            cells.append(f"{_title_link(r, page_dir)} {_owner(r.ticket)}" if r is not None else "")
        lines.append("| " + " | ".join(cells) + " |")
    return [*lines, ""]


def _warning_lines(warned: list[Rendered], notes: list[str], page_dir: str) -> list[str]:
    """``## Warnings``: each ticket the page could not render, by its file, and each note; nothing when there are
    none."""
    if not warned and not notes:
        return []
    lines = [
        "## Warnings",
        "",
        "Not rendered, or not complete: the docs check fails on each (`make docs`); the rest of the page is rendered.",
        "",
    ]
    for r in sorted(warned, key=lambda r: r.ticket.rel):
        target = _href(r.ticket.rel, page_dir)
        lines.append(f"- [{posixpath.basename(r.ticket.rel)}]({target}): {'; '.join(_cell(p) for p in r.problems)}")
    lines += [f"- {_cell(note)}" for note in notes]
    return [*lines, ""]


def render(
    tickets: list[Rendered],
    docs: fc.DocsConfig,
    artifacts: dict[str, list[str]] | None = None,
    *,
    people: tuple[fc.Person, ...] = (),
    notes: list[str] | None = None,
) -> str:
    """The page text for ``tickets``: the warnings (the tickets with a problem, and ``notes``), the inbox of each of
    ``people``, the sections in order (*Now* with its status columns), the view by owner, each parent's children, and
    each ticket's artifacts (``artifacts``: ticket id to the files naming it). A child ticket is not in the sections or
    the view by owner: its parent's row counts the children by status and links their list, so a pipeline's dozens of
    items never swamp the board."""
    board_dir, page_dir = docs.board_dir, posixpath.dirname(docs.board)
    children: dict[str, list[Rendered]] = {}
    for r in tickets:
        if r.parent is not None and not r.problems:
            children.setdefault(r.parent, []).append(r)

    def rebase(text: str, ticket: cd.Ticket | None = None) -> str:
        source = posixpath.dirname(ticket.rel) if ticket is not None else board_dir
        return rebase_links(_cell(text), source, page_dir)

    def state_of(ticket: cd.Ticket) -> str:
        state = rebase(ticket.state, ticket)
        mine = children.get(ticket.id)
        if not mine:
            return state
        noun = "child" if len(mine) == 1 else "children"
        return f"{state} ([{len(mine)} {noun}](#{children_anchor(ticket.id)}): {status_counts(mine)})"

    lines = [
        HEADER,
        "",
        "# The board",
        "",
        f"Rendered from the ticket files under `{board_dir}/` by `tools/render_board.py` (`make board`); not",
        "committed. A ticket is one file there: change the ticket, not this page. Open tickets first, newest first;",
        "done tickets struck.",
        "",
    ]
    lines += _warning_lines([r for r in tickets if r.problems], notes or [], page_dir)
    lines += _inbox_lines(tickets, people, page_dir, rebase)
    for section in cd.BOARD_SECTIONS:
        lines += [cd.BOARD_HEADINGS[section], ""]
        members = _section_tickets(tickets, section)
        if not members:
            lines += ["None.", ""]
            continue
        if section == "gate":
            lines += ["| Gate | Decider | State |", "| --- | --- | --- |"]
        elif section == "icebox":
            lines += ["| Idea | Owner | Cost | Verdict | State |", "| --- | --- | --- | --- | --- |"]
        else:
            if section == "now":
                lines += _now_columns(tickets, page_dir)
            lines += ["| Ticket | Owner | State |", "| --- | --- | --- |"]
        for r in members:
            ticket = r.ticket
            title = _title_link(r, page_dir)
            if ticket.done:
                title = f"~~{title}~~"
            state = state_of(ticket)
            if section == "gate":
                decider = _cell(ticket.lines.get("Decider", "")) or "the owner"
                lines.append(f"| {title} | {decider} | {state} |")
            elif section == "icebox":
                cost = rebase(ticket.lines.get("Cost", ""), ticket)
                verdict = rebase(ticket.lines.get("Verdict", ""), ticket)
                lines.append(f"| {title} | {_owner(ticket)} | {cost} | {verdict} | {state} |")
            else:
                lines.append(f"| {title} | {_owner(ticket)} | {state} |")
        lines.append("")
    lines += ["## By owner", ""]
    owners: dict[str, list[tuple[str, Rendered]]] = {}
    for r in tickets:
        ticket = r.ticket
        if r.problems or r.parent is not None or ticket.done or ticket.section == "icebox":
            continue
        if not ticket.owner.startswith("@"):
            continue
        owners.setdefault(ticket.owner.lower(), []).append((ticket.section, r))
    if not owners:
        lines += ["None.", ""]
    for login in sorted(owners):
        newest = max((r for _, r in owners[login]), key=lambda r: r.sort_key)
        shown = newest.ticket.owner  # the newest ticket's spelling
        lines += [f"### {_cell(shown)}", ""]
        ordered = sorted(owners[login], key=lambda pair: (cd.BOARD_SECTIONS.index(pair[0]), pair[1].sort_key))
        for section, r in ordered:
            lines.append(
                f"- {cd.BOARD_HEADINGS[section][3:]}: {_title_link(r, page_dir)}: {rebase(r.ticket.state, r.ticket)}"
            )
        lines.append("")
    lines += _children_lines(tickets, children, page_dir, rebase)
    lines += _artifact_lines(tickets, artifacts or {}, page_dir)
    return "\n".join(lines).rstrip("\n") + "\n"


def _children_lines(
    tickets: list[Rendered], children: dict[str, list[Rendered]], page_dir: str, rebase: Callable[..., str]
) -> list[str]:
    """``## Children``: under each parent that has any, newest parent first, its children (open first, then done, each
    group by id) with their section and state; nothing at all when no ticket has children."""
    if not children:
        return []
    lines = ["## Children", ""]
    parents = {r.ticket.id: r for r in tickets if r.parent is None and not r.problems}
    warned = {r.ticket.id for r in tickets if r.parent is None and r.problems}
    for parent_id in sorted(children, key=lambda p: parents[p].sort_key if p in parents else ("", p), reverse=True):
        parent = parents.get(parent_id)
        if parent is not None:
            title = _title_link(parent, page_dir)
        elif parent_id in warned:  # there, and not rendered: "no parent ticket" would send a person looking for it
            title = f"`{parent_id}` (its ticket has a problem: see *Warnings*)"
        else:
            title = f"`{parent_id}` (no parent ticket)"
        lines += [f'### <a id="{children_anchor(parent_id)}"></a>{title}', ""]
        lines += ["| Child | Owner | Section | State |", "| --- | --- | --- | --- |"]
        mine = sorted(children[parent_id], key=lambda r: (r.ticket.done, r.ticket.id))
        for r in mine:
            link = _title_link(r, page_dir)
            link = f"~~{link}~~" if r.ticket.done else link
            lines.append(f"| {link} | {_owner(r.ticket)} | {r.ticket.section} | {rebase(r.ticket.state, r.ticket)} |")
        lines.append("")
    return lines


def _artifact_lines(tickets: list[Rendered], artifacts: dict[str, list[str]], page_dir: str) -> list[str]:
    """``## Artifacts``: each ticket that a file names, newest first, with a link to each file; ``None.`` when none."""
    lines = ["## Artifacts", ""]
    named = [
        (r, artifacts[ticket_id])
        for r in sorted(tickets, key=lambda r: r.sort_key, reverse=True)
        if not r.problems and (ticket_id := posixpath.basename(r.ticket.rel)[: -len(".md")]) in artifacts
    ]
    if not named:
        return [*lines, "None.", ""]
    for r, paths in named:
        lines += [f"### {_title_link(r, page_dir)}", ""]
        lines += [f"- [`{rel}`]({_href(rel, page_dir)})" for rel in paths]
        lines.append("")
    return lines


def _is_rendered(page: Path) -> bool:
    """The page carries the generated header, so it is a rendered page and may be replaced; a page that cannot be read
    is not one either."""
    try:
        return page.read_text(encoding="utf-8-sig").split("\n", 1)[0].strip() == HEADER
    except (OSError, UnicodeDecodeError):
        return False


def write_page(page: Path, text: str) -> None:
    temporary: Path | None = None
    try:  # written beside the page and moved over it, so a failed write cannot leave half a page
        page.parent.mkdir(parents=True, exist_ok=True)  # the page's folder need not exist yet (a configured path)
        handle, name = tempfile.mkstemp(dir=page.parent, prefix=page.name + ".", suffix=".tmp")
        temporary = Path(name)
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        temporary.chmod(0o644)
        os.replace(temporary, page)
    except OSError as e:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise BoardError(f"cannot write {page}: {type(e).__name__}: {e}") from e


def _artifacts(base: Path) -> tuple[dict[str, list[str]], dict[str, str]]:
    """Each ticket id and the files naming it, read from the whole corpus as the docs check reads it, and the documents
    that could not be read (path to why): a ticket one of them names is missing from what the first holds."""
    try:
        ctx = cd.load_context(base)
    except fc.ConfigError as e:
        raise BoardError(f"cannot read the documents under {base}: {e}") from e
    found = cd.ticket_artifacts(ctx)
    _LOGGER.info(
        f"read {len(ctx.files)} documents: {len(found)} ticket(s) named by a Board line; "
        f"{len(ctx.unreadable)} could not be read"
    )
    return found, dict(ctx.unreadable)


def artifact_note(unreadable: dict[str, str]) -> list[str]:
    """The warning that *Artifacts* may be missing a ticket's files, naming the documents that could not be read (the
    first few; the run's output names each); none when every document was read."""
    if not unreadable:
        return []
    count = len(unreadable)
    noun = "document could not be read" if count == 1 else "documents could not be read"
    named = ", ".join(f"`{rel}`" for rel in sorted(unreadable)[:_NAMED_MAX])
    more = f", and {count - _NAMED_MAX} more" if count > _NAMED_MAX else ""
    return [
        f"*Artifacts* may be missing a ticket's files: {count} {noun}, so its `Board` line was not read: {named}{more}"
    ]


def _emit(text: str) -> None:
    """Write ``text`` to standard output as UTF-8 bytes with the newlines it has, so ``--print`` is byte for byte what
    ``--write`` puts in the file, whatever the console's codec or newline translation."""
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is None:
        sys.stdout.write(text)
        return
    sys.stdout.flush()
    buffer.write(text.encode("utf-8"))
    buffer.flush()


# -------------------------------------------------------------------------
def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="render the page (the default)")
    mode.add_argument("--print", action="store_true", dest="show", help="print the page text; write nothing")
    parser.add_argument("--root", type=Path, default=None, help="the repository to read (default: this one)")
    parser.add_argument("-v", "--verbose", action="store_true", help="log what was read, decided and written")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # tickets may hold non-ASCII text; reporting them must not crash
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
    log_setup.configure(args.verbose)
    base = args.root if args.root is not None else (root if root is not None else ROOT)
    if not base.is_dir():
        print(f"board: cannot run: {base} is not a directory", file=sys.stderr)
        return 2
    try:
        docs, schema, people = _configuration(base)
        tickets = read_tickets(base, docs, schema)
        artifacts, unreadable_docs = _artifacts(base)
        warned = [r for r in tickets if r.problems]
        reported = {r.ticket.rel for r in warned}
        unread = {rel: why for rel, why in unreadable_docs.items() if rel not in reported}  # a ticket: said already
        text = render(tickets, docs, artifacts, people=people, notes=artifact_note(unread))
        findings = sys.stderr if args.show else sys.stdout  # --print's standard output is the page and nothing else
        for r in warned:
            for problem in r.problems:
                print(f"[board] {r.ticket.rel}: {problem}", file=findings)
        for rel, why in sorted(unread.items()):
            print(f"[board] {rel}: cannot be read: {why}; *Artifacts* may be missing a ticket it names", file=findings)
        if args.show:
            _emit(text)
        else:
            page = base / docs.board
            if page.is_file() and not _is_rendered(page):
                raise BoardError(
                    f"{docs.board} exists and is not a rendered page (no generated header): a hand-kept board beside "
                    "ticket files is two trackers, and rendering over it would lose it; convert or delete it first"
                )
            write_page(page, text)
            _LOGGER.info(f"wrote {docs.board}: {len(tickets)} ticket(s), {len(warned) + len(unread)} warning(s)")
            print(f"board: wrote {docs.board} ({len(tickets)} tickets)")
        return 1 if warned or unread else 0
    except BoardError as e:
        print(f"board: cannot run: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
