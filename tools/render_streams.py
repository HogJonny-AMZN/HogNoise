"""
Framework: the work streams, read from the ticket files on the default branch and on the pushed branches.
Package: tools/render_streams

    uv run python tools/render_streams.py [--root DIR] [--no-fetch]
        [--page | --brief --me LOGIN [--lane LANE] [--session FILE]] [-v]

A work stream is the chain of not-done tickets one holder carries. This tool fetches from origin (unless
``--no-fetch``), reads each ticket's copies (the default branch's, and those the pushed branches not merged into it
change) with nine git commands (``read_git``), chooses the copy that shows (``choose_copies``), puts the chosen
tickets in their holders' streams (``build_streams``), and prints them: the view (``render_view``), or with ``--brief``
the few lines a session reads when it starts (``render_brief``; ``--session`` names the starting session's own file,
which is left out, and ``--lane`` the lane it works, whose stream is its own and whose session files say since when).
With ``--page`` it also writes the streams page, ``STREAMS.html`` beside the board page (``render_page``), after the
view is printed. It reads git, ``framework.toml`` and the journal's file names, and with ``--brief`` the text of the
person's own session files, for their ``Lane`` line (``my_session_lanes``). It writes no file in the work tree but
that page, never commits and never pushes; the fetch updates the remote-tracking refs and nothing else. Unpushed or
uncommitted work, and branches on a contributor's fork, are not shown, and the view's last line says so.

``run`` is the runner (bytes in and out, and a timeout that ends git's whole process tree), and ``_git`` answers
through it. ``-v`` logs what was read, with each step's time, to standard error.

Exit codes: 0 the view or the brief printed, warnings or not; 1 it could not run (``streams: cannot run: <what>``, a
session file of the person's it cannot read among them), or the page could not be written (``streams: cannot write
<path>: <why>``, the view printed); 2 a call ``argparse`` refuses, ``--page`` with ``--brief`` and ``--lane``
without it among them, ``--session`` naming no session file in the journal, or ``--lane`` naming ``none`` or no
lane's name.
"""

from __future__ import annotations

import argparse
import html
import logging as _logging
import os
import posixpath
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import quote

import check_docs as cd
import framework_config as fc
import log_setup
import process_tree as pt
import render_board as rb
import ticket_schema as ts

_MODULE_NAME = "tools.render_streams"
__version__ = "0.2.0"
__updated__ = "2026-12-17"
_LOGGER = _logging.getLogger(_MODULE_NAME)

#: What a warning calls the default branch's copy of a ticket.
THE_DEFAULT = "the default"


@dataclass(frozen=True)
class Blob:
    """One ticket file as git holds it, not yet decoded: on the default (``branch`` and ``tip`` ``None``) or on a
    pushed branch, with the newest commit that touched it there and that commit's time (seconds since the epoch)."""

    path: str
    branch: str | None
    tip: str | None
    commit: str
    time: int
    data: bytes


@dataclass(frozen=True)
class Copy:
    """One copy of a ticket, decoded: its id, its path, its text, its branch (``None`` for the default's), the
    branch's tip, and the newest commit that touched it with that commit's time."""

    id: str
    path: str
    text: str
    branch: str | None
    tip: str | None
    commit: str
    time: int

    @property
    def where(self) -> str:
        """The copy's branch, or ``the default``, as a warning names it."""
        return self.branch if self.branch is not None else THE_DEFAULT


def ticket_of_path(path: str, board_dir: str) -> tuple[str, str | None] | None:
    """The ticket id at ``path`` and its parent's id (``None`` at the top), by the path's shape only, or ``None`` when
    the path is not a ticket's: ``<board_dir>/<name>`` with a ticket file's name, or ``<board_dir>/<folder>/<name>.md``
    where ``<folder>.md`` is a ticket file's name. A child's name is judged by ``choose_copies``, which knows its
    parent's scheme."""
    prefix = board_dir.rstrip("/") + "/"
    if not path.startswith(prefix):
        return None
    parts = path[len(prefix) :].split("/")
    if len(parts) == 1:
        return (cd.ticket_id(path), None) if cd.ticket_file_name(parts[0]) is not None else None
    if len(parts) == 2 and len(parts[1]) > len(".md") and parts[1].endswith(".md"):
        if cd.ticket_file_name(parts[0] + ".md") is not None:
            return cd.ticket_id(path), parts[0]
    return None


def _decode(blob: Blob, ident: str, warnings: list[str]) -> Copy | None:
    """``blob`` as a copy, its byte-order mark removed; ``None``, with a warning, when it is not UTF-8."""
    where = blob.branch if blob.branch is not None else THE_DEFAULT
    try:
        text = blob.data.decode("utf-8")
    except UnicodeDecodeError:
        warnings.append(f"{ident} (from {where}): not UTF-8; left out")
        return None
    return Copy(ident, blob.path, text.removeprefix("\ufeff"), blob.branch, blob.tip, blob.commit, blob.time)


def _choose(
    ident: str,
    copies: list[Copy],
    field_names: Sequence[str],
    is_ancestor: Callable[[str, str], bool],
    warnings: list[str],
) -> Copy | None:
    """The copy of one ticket that shows: the default's when it is done; else the newest branch copy (ties by branch
    name) when it is newer than the default's, or there is none; else the default's. A branch copy whose tip is an
    ancestor of another copy's tip is dropped first, and two branches at one tip count once."""
    default = next((c for c in copies if c.branch is None), None)
    if default is not None and cd.parse_ticket(default.path, default.text, field_names).done:
        return default
    branches = sorted((c for c in copies if c.branch is not None), key=lambda c: c.branch or "")
    kept: list[Copy] = []
    for copy in branches:
        stacked = False
        for other in branches:
            if other is copy or copy.tip is None or other.tip is None:
                continue
            if other.tip == copy.tip:
                stacked = stacked or (other.branch or "") < (copy.branch or "")
            elif is_ancestor(copy.tip, other.tip):
                stacked = True
        if not stacked:
            kept.append(copy)
    newest = min(kept, key=lambda c: (-c.time, c.branch or ""), default=None)
    shown = newest if newest is not None and (default is None or newest.time > default.time) else default
    if len(kept) >= 2 and shown is not None:
        others = [c.where for c in kept if c is not shown]
        warnings.append(
            f"{ident} is changed on {len(kept)} branches; shown from {shown.where}, also on {', '.join(others)}"
        )
    return shown


def choose_copies(
    blobs: Sequence[Blob], board_dir: str, schema: ts.TicketSchema, is_ancestor: Callable[[str, str], bool]
) -> tuple[list[Copy], list[str]]:
    """The copy of each ticket that shows, by id, and the warnings in the order they arose. Top-level tickets are
    chosen first; a child path whose name its parent's chosen copy's scheme refuses is not a ticket. A chosen copy
    with a problem (``cd.ticket_problems``) is left out with a warning for each problem. ``is_ancestor(a, b)``
    answers whether tip ``a`` is an ancestor of tip ``b``."""
    warnings: list[str] = []
    top: dict[str, list[Blob]] = {}
    children: dict[str, list[tuple[str, Blob]]] = {}
    for blob in blobs:
        found = ticket_of_path(blob.path, board_dir)
        if found is None:
            continue
        ident, parent = found
        if parent is None:
            top.setdefault(ident, []).append(blob)
        else:
            children.setdefault(ident, []).append((parent, blob))
    field_names = schema.field_names
    chosen: list[tuple[Copy, ts.ChildIds | None]] = []
    parents: dict[str, Copy] = {}
    for ident in sorted(top):
        copies = [c for b in top[ident] if (c := _decode(b, ident, warnings)) is not None]
        shown = _choose(ident, copies, field_names, is_ancestor, warnings)
        if shown is not None:
            parents[ident] = shown
            chosen.append((shown, None))
    schemes: dict[str, ts.ChildIds | None] = {}
    for ident in sorted(children):
        named: list[Blob] = []
        scheme: ts.ChildIds | None = None
        for parent, child in children[ident]:
            if parent not in schemes:
                parent_copy = parents.get(parent)
                schemes[parent] = cd.child_scheme(schema, None if parent_copy is None else parent_copy.text)
            if cd.is_child_name(posixpath.basename(child.path), schemes[parent]):
                named.append(child)
                scheme = schemes[parent]
        copies = [c for b in named if (c := _decode(b, ident, warnings)) is not None]
        shown = _choose(ident, copies, field_names, is_ancestor, warnings)
        if shown is not None:
            chosen.append((shown, scheme))
    kept: list[Copy] = []
    for copy, scheme in chosen:
        ticket = cd.parse_ticket(copy.path, copy.text, field_names)
        problems = cd.ticket_problems(ticket, set(), field_names, scheme)
        warnings += [f"{copy.id} (from {copy.where}): {problem}" for problem in problems]
        if not problems:
            kept.append(copy)
    _LOGGER.debug(f"chose {len(kept)} copies of {len(top) + len(children)} tickets; {len(warnings)} warning(s)")
    return sorted(kept, key=lambda c: c.id), warnings


# -------------------------------------------------------------------------
# the streams
#: The order of the statuses in a stream; a ticket with any other status is in no stream.
STREAM_STATUSES = ("In progress", "Changes requested", "In review", "Blocked", "Ready", "Draft")
_DEPENDENCY_SHOWN = 60


@dataclass(frozen=True)
class Entry:
    """A ticket in a stream: its chosen copy, read; its status; its accepted *Where it stopped* (in flight only, else
    ``None``); its parent's id and title (a child only); and, when Ready, its ``Depends on`` tickets not Landed."""

    copy: Copy
    ticket: cd.Ticket
    status: str
    stopped: cd.Stopped | None = None
    parent: str | None = None
    parent_title: str | None = None
    after: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return self.copy.id


@dataclass(frozen=True)
class Stream:
    """One holder's tickets in their order: ``login`` as the ticket with the smallest id spells it, and the lane, or
    ``None`` for the holder's bare stream."""

    login: str
    lane: str | None
    entries: tuple[Entry, ...]


def _dependencies(copy: Copy, ticket: cd.Ticket, paths: dict[str, str], warnings: list[str]) -> list[str]:
    """The ids ``ticket``'s ``Depends on`` links reach among the chosen copies (by path), in the order written, each
    once; a link that reaches none is a warning."""
    value = ticket.lines.get("Depends on")
    if value is None:
        return []
    links, undefined = cd.header_line_links(copy.path, value, copy.text)
    found: list[str] = []
    for shown, path in links:
        target = None if path is None else paths.get(path)
        if target is None:
            warnings.append(f"{copy.id}: Depends on {shown[:_DEPENDENCY_SHOWN]} names no ticket")
        elif target not in found:
            found.append(target)
    warnings += [f"{copy.id}: Depends on {label[:_DEPENDENCY_SHOWN]} names no ticket" for label in undefined]
    return found


def _in_order(ready: list[Entry], edges: dict[str, list[str]], warnings: list[str]) -> list[Entry]:
    """``ready`` in topological order of ``edges`` (an id to the ids it depends on) among them, the smallest id first at
    each step; those a cycle leaves, by id, with a warning."""
    by_id = {e.id: e for e in ready}
    waiting = {e.id: {d for d in edges.get(e.id, []) if d in by_id and d != e.id} for e in ready}
    ordered: list[Entry] = []
    while True:
        free = sorted(ident for ident, deps in waiting.items() if not deps)
        if not free:
            break
        ordered.append(by_id[free[0]])
        del waiting[free[0]]
        for deps in waiting.values():
            deps.discard(free[0])
    left = sorted(waiting)
    if left:
        warnings.append(f"Depends on forms a cycle among {', '.join(left)}")
    return ordered + [by_id[ident] for ident in left]


def build_streams(copies: Sequence[Copy], board_dir: str, schema: ts.TicketSchema) -> tuple[list[Stream], list[str]]:
    """The work streams of the chosen ``copies``, in the holders' order, and the warnings in the order they arose.

    In no stream: a done copy, a gate, a parent (a chosen copy sits in a folder named for its id), ``Owner: none``,
    and a copy with no ticket status (counted in one warning). The holder is the ``Owner`` login, matched without case;
    with ``schema.lane_field`` declared and the copy's line of that name not empty, its value is the lane, matched
    without case and shown as first spelled. A stream
    holds its tickets by status (``STREAM_STATUSES``), by id within one, its Ready tickets in the order of the
    ``Depends on`` links between them."""
    names = schema.field_names
    tickets = {c.id: cd.parse_ticket(c.path, c.text, names) for c in copies}
    paths = {c.path: c.id for c in copies}
    parents = {found[1] for c in copies if (found := ticket_of_path(c.path, board_dir)) is not None} - {None}
    lane_field = schema.lane_field
    warnings: list[str] = []
    no_status = 0
    held: dict[tuple[str, str | None], list[Entry]] = {}
    spelling: dict[str, str] = {}
    lane_spelling: dict[tuple[str, str | None], str | None] = {}
    edges: dict[str, list[str]] = {}
    for copy in sorted(copies, key=lambda c: c.id):
        ticket = tickets[copy.id]
        if ticket.done or ticket.section == "gate" or copy.id in parents or ticket.owner == "none":
            continue
        status = ticket.status
        if status is None:
            no_status += 1
            continue
        if status not in STREAM_STATUSES:
            continue
        login = ticket.owner.removeprefix("@")
        lane = ticket.lines.get(lane_field.name, "").strip() if lane_field is not None else ""
        stopped: cd.Stopped | None = None
        if status in cd.IN_FLIGHT:
            read, details = cd.where_it_stopped(ticket, copy.text)
            stopped = read if not details else None
        after: tuple[str, ...] = ()
        if status == "Ready":
            edges[copy.id] = _dependencies(copy, ticket, paths, warnings)
            after = tuple(d for d in edges[copy.id] if tickets[d].status != "Landed")
        found = ticket_of_path(copy.path, board_dir)
        parent = found[1] if found is not None else None
        parent_title = None
        if parent is not None:
            parent_ticket = tickets.get(parent)
            parent_title = parent_ticket.title if parent_ticket is not None and parent_ticket.title else parent
        entry = Entry(copy, ticket, status, stopped, parent, parent_title, after)
        key = (login.lower(), lane.casefold() or None)
        held.setdefault(key, []).append(entry)
        spelling.setdefault(login.lower(), login)
        lane_spelling.setdefault(key, lane or None)
    if no_status:
        warnings.append(f"{no_status} tickets open with no ticket status, in no stream (old free-text State)")
    streams: list[Stream] = []
    for key, lane in sorted(held, key=lambda k: (k[0], k[1] is not None, k[1] or "")):
        entries = held[(key, lane)]
        ordered: list[Entry] = []
        for status in STREAM_STATUSES:
            run = sorted((e for e in entries if e.status == status), key=lambda e: e.id)
            ordered += _in_order(run, edges, warnings) if status == "Ready" else run
        streams.append(Stream(spelling[key], lane_spelling[(key, lane)], tuple(ordered)))
    _LOGGER.debug(f"{len(streams)} stream(s) of {sum(len(s.entries) for s in streams)} ticket(s)")
    return streams, warnings


# -------------------------------------------------------------------------
# the view
#: A value printed (a title, a line's value, a branch, a warning) is cut to at most this many characters, its ``...``
#: included.
VALUE_MAX = 160
STATUS_WIDTH = 19
NO_STREAM = "No ticket is in a work stream."
LAST_LINE = "Not shown: unpushed or uncommitted work, and branches on a contributor's fork."
#: The first line's three forms: the fetch ran, ``--no-fetch``, or the fetch failed and the local refs are shown.
FETCHED = "fetched"
NOT_FETCHED = "not fetched"
FETCH_FAILED = "fetch failed; local refs"
_CUT = "..."


def _value(text: str) -> str:
    """``text`` as the view prints it: each control, format and separator character a space (``rb.plain_text``),
    then cut at ``VALUE_MAX`` characters with ``...``."""
    plain = rb.plain_text(text)
    return plain if len(plain) <= VALUE_MAX else plain[: VALUE_MAX - len(_CUT)] + _CUT


def _tail(entry: Entry) -> tuple[str, list[str]]:
    """What follows a ticket's id on its line, and its continuation lines (the spec's table of tails)."""
    if entry.status in cd.IN_FLIGHT:
        stopped = entry.stopped
        if stopped is None:
            return "no Where it stopped", []
        if stopped.branch is None:
            tail = "no branch yet"
        else:
            tail = f"{_value(stopped.branch)}, {'pushed' if stopped.pushed else 'not pushed'}"
        if stopped.pull_request is not None:
            tail += f"; #{stopped.pull_request}"
        if stopped.draft:
            tail += " (draft)"
        more = [f"Half-built: {_value(stopped.half_built)}", f"Next: {_value(stopped.next)}"]
        question = entry.ticket.lines.get("Question", "").strip()
        if entry.status == "Blocked" and question:
            more.append(f"Question: {_value(question)}")
        return tail, more
    if entry.status == "Ready" and entry.after:
        return f"after {', '.join(entry.after)}", []
    return "", []


def render_view(
    streams: Sequence[Stream], warnings: Sequence[str], *, default: str, branches: int, fetch: str, now: datetime
) -> str:
    """The view ``make streams`` prints: the first line (the default, the count of pushed branches read, and the
    fetch's form, its time in UTC from ``now``), a block per stream, ``Warnings`` when any, and ``LAST_LINE``."""
    when = f"fetched {now.astimezone(UTC):%H:%M} UTC" if fetch == FETCHED else fetch
    noun = "branch" if branches == 1 else "branches"
    lines = [f"Work streams, from {_value(default)} and {branches} pushed {noun} ({when})", ""]
    width = max((len(e.id) for s in streams for e in s.entries), default=0) + 2
    if not any(s.entries for s in streams):
        lines.append(NO_STREAM)
    for number, stream in enumerate(streams):
        if number:
            lines.append("")
        lines.append(f"@{stream.login}" + (f" (lane: {_value(stream.lane)})" if stream.lane else ""))
        parent: str | None = None
        for entry in stream.entries:
            if entry.parent is not None and entry.parent != parent:
                lines.append(f"  {_value(entry.parent_title or entry.parent)} ({entry.parent})")
            parent = entry.parent
            indent = "    " if entry.parent is not None else "  "
            tail, more = _tail(entry)
            lines.append(f"{indent}{entry.status.ljust(STATUS_WIDTH)}{entry.id.ljust(width)}{tail}".rstrip())
            lines += [f"{' ' * (len(indent) + STATUS_WIDTH)}{line}".rstrip() for line in more]
    lines.append("")
    if warnings:
        lines.append("Warnings")
        lines += [f"  {_value(warning)}".rstrip() for warning in warnings]
    lines.append(LAST_LINE)
    return "\n".join(lines) + "\n"


# -------------------------------------------------------------------------
# the brief
class StreamsError(Exception):
    """Something the view or the brief cannot be made without could not be read; the command exits 1."""


def journal_sessions(root: Path, journal_dir: str) -> list[str]:
    """The new-form session files in their month folders (``cd.well_placed``), listed from the tree under ``root``:
    the journal folder and its month folders only, not every document as ``cd.load_context`` reads them. No journal
    folder is none; a folder that cannot be listed is a ``StreamsError``, a month's link to nothing or to itself among
    them (ledger P-16: unreadable is a finding); an entry of a month's name that is a file is passed over."""
    base = root / journal_dir
    try:
        months = os.listdir(base)
    except FileNotFoundError:
        return []
    except OSError as e:
        raise StreamsError(f"cannot list {journal_dir} ({type(e).__name__}: {e})") from e
    found: list[str] = []
    for month in sorted(months):
        if cd.MONTH_DIR_RE.fullmatch(month) is None:
            continue
        folder = posixpath.join(journal_dir, month)
        try:
            names = os.listdir(base / month)
        except NotADirectoryError:
            continue
        except FileNotFoundError as e:
            if not (base / month).is_symlink():
                continue  # gone since the folder was listed
            raise StreamsError(f"cannot list {folder} (a link to nothing: {e})") from e
        except OSError as e:
            raise StreamsError(f"cannot list {folder} ({type(e).__name__}: {e})") from e
        for name in names:
            rel = posixpath.join(folder, name)
            if cd.journal_file_form(name) == "new" and cd.well_placed(rel, journal_dir):
                found.append(rel)
    return sorted(found)


def session_problem(session: str, sessions: Sequence[str]) -> str | None:
    """Why ``--session`` cannot name ``session`` (a repository-relative path): it is not one of ``sessions``."""
    if session in sessions:
        return None
    return f"streams: --session names {session}, which is not a session file in the journal"


def _session_moment(rel: str) -> tuple[str, datetime] | None:
    """The login and the start, in UTC, a new-form session file's name says, or ``None``."""
    match = cd.NEW_SESSION_RE.fullmatch(posixpath.basename(rel))
    if match is None:
        return None
    try:
        moment = datetime.strptime(f"{posixpath.basename(rel)[:10]}{match.group('hhmm')}+0000", "%Y-%m-%d%H%M%z")
    except ValueError:  # not a real day, or not a time of day (2460)
        return None
    return match.group("login"), moment


def last_day(entry: Entry) -> str:
    """The newest day of ``entry``'s activity log (``cd.log_days``), or its copy's commit day in UTC with none."""
    days = cd.log_days(entry.copy.text)
    if days:
        return max(days)
    return datetime.fromtimestamp(entry.copy.time, tz=UTC).date().isoformat()


def is_stalled(entry: Entry, today: date, stalled_days: int) -> bool:
    """A ticket in flight whose ``Half-built`` is not ``nothing`` (any case), or which has no section
    ``ticket-stopped`` accepts, and whose ``last_day`` is more than ``stalled_days`` days before ``today``."""
    if entry.status not in cd.IN_FLIGHT:
        return False
    if entry.stopped is not None and entry.stopped.half_built.strip().lower() == "nothing":
        return False
    return (today - date.fromisoformat(last_day(entry))).days > stalled_days


def my_session_lanes(root: Path, sessions: Sequence[str], me: str, session: str | None) -> dict[str, str | None]:
    """The lane each of ``me``'s session files works (``cd.file_lane``), by path: ``me``'s files of ``sessions``,
    the login matched without case, but not ``session``'s. Another login's files are not read. A file gone since it
    was listed is left out, as ``journal_sessions`` passes one over; a link to nothing, or any other file that cannot
    be read or decoded, is a ``StreamsError`` (ledger P-16: unreadable is a finding)."""
    began = time.perf_counter()
    lanes: dict[str, str | None] = {}
    for rel in sessions:
        found = _session_moment(rel)
        if rel == session or found is None or found[0].lower() != me.lower():
            continue
        try:
            text = (root / rel).read_text(encoding="utf-8-sig")
        except FileNotFoundError as e:
            if not (root / rel).is_symlink():
                continue  # gone since it was listed
            raise StreamsError(f"cannot read {rel} (a link to nothing: {e})") from e
        except (OSError, UnicodeDecodeError) as e:
            raise StreamsError(f"cannot read {rel} ({type(e).__name__}: {e})") from e
        lanes[rel] = cd.file_lane(text)
    _LOGGER.info(f"read the Lane line of {len(lanes)} session file(s) of {me}: {time.perf_counter() - began:.2f} s")
    return lanes


def render_brief(
    streams: Sequence[Stream],
    *,
    me: str,
    sessions: Sequence[str],
    session: str | None,
    now: datetime,
    stalled_days: int,
    lanes: Mapping[str, str | None],
    lane: str | None = None,
) -> str:
    """The brief for ``me`` working ``lane`` (``None``, the bare login): nothing when nothing is due; else a first line
    counting the tickets changed since ``me``'s newest session file of that lane before this one, and the stalled ones,
    then a line for each. ``lanes`` gives the lane of each of ``me``'s files that could be read (``my_session_lanes``),
    and a file not in it is left out; so is the one ``session`` names, and one whose start is after ``now``. With none
    left, every ticket counts as changed. A changed ticket is in a stream other than ``me``'s own, the one of ``lane``
    (``me``'s other lanes and bare login count as others'); a stalled one is in any stream (``is_stalled``)."""
    moments = [
        found[1]
        for rel in sessions
        if rel != session
        and (found := _session_moment(rel)) is not None
        and found[0].lower() == me.lower()
        and rel in lanes
        and lanes[rel] == lane
    ]
    since = max((m for m in moments if m <= now), default=None)
    today = now.astimezone(UTC).date()
    changed: list[str] = []
    stalled: list[str] = []
    for stream in streams:
        holder = f"@{stream.login}" + (f" (lane: {_value(stream.lane)})" if stream.lane else "")
        own = stream.login.lower() == me.lower() and (stream.lane.casefold() if stream.lane else None) == lane
        for entry in stream.entries:
            if not own and (since is None or entry.copy.time > since.timestamp()):
                changed.append(f"  changed  {holder}  {entry.id}  {entry.status}")
            if is_stalled(entry, today, stalled_days):
                stalled.append(f"  stalled  {holder}  {entry.id}  {entry.status}, last {last_day(entry)}")
    if not changed and not stalled:
        return ""
    when = "(no earlier session of yours to compare with)"
    if since is not None:
        when = f"since your session of {since:%Y-%m-%d %H:%M} UTC"
    first = f"Work streams: {len(changed)} changed {when}, {len(stalled)} stalled. `make streams` shows them."
    return "\n".join([first, *changed, *stalled]) + "\n"


# -------------------------------------------------------------------------
# the page
PAGE_HEADER = "<!-- generated by tools/render_streams.py; not committed; do not edit -->"
PAGE_NAME = "STREAMS.html"
_STYLE = """\
body { font-family: system-ui, sans-serif; margin: 2em; color: #1b1b1b; }
h1 { margin-bottom: 0.2em; }
.first, .last { color: #555; }
.card { border: 1px solid #ccc; border-radius: 6px; padding: 0.5em 1em; margin: 1em 0; }
table { border-collapse: collapse; width: 100%; table-layout: fixed; }
th, td { text-align: left; vertical-align: top; padding: 0.3em 0.6em; border-top: 1px solid #eee; }
td { overflow-wrap: anywhere; }
.id, .parent { color: #555; font-size: 0.9em; }
.stalled { background: #fde2c4; border-radius: 3px; padding: 0 0.3em; }
"""
#: The page's four columns, the same width in every card, so the cards line up.
PAGE_COLUMNS = (
    '<colgroup><col style="width: 12%"><col style="width: 30%"><col style="width: 40%"><col style="width: 18%">'
    "</colgroup>"
)


def page_path(docs: fc.DocsConfig) -> str:
    """The page's path from the root: ``STREAMS.html`` in the board page's folder."""
    return posixpath.join(posixpath.dirname(docs.board), PAGE_NAME)


def _h(text: str) -> str:
    """A value as the page writes it: plain (``rb.plain_text``), then escaped for HTML, quotes included."""
    return html.escape(rb.plain_text(text), quote=True)


def _href(path: str, page_dir: str) -> str:
    """``path`` relative to ``page_dir`` (both from the root, with ``/``), each segment percent-encoded."""
    target = [part for part in path.split("/") if part]
    origin = [part for part in page_dir.split("/") if part]
    common = 0
    while common < min(len(target), len(origin)) and target[common] == origin[common]:
        common += 1
    parts = [".."] * (len(origin) - common) + target[common:]
    return "/".join(quote(part) for part in parts)


def _page_row(entry: Entry, page_dir: str, today: date, stalled_days: int) -> str:
    status = _h(entry.status)
    if is_stalled(entry, today, stalled_days):
        status += ' <span class="stalled">stalled</span>'
    title = entry.ticket.title or entry.id
    if entry.copy.branch is None:
        ticket = f'<a href="{_h(_href(entry.copy.path, page_dir))}">{_h(title)}</a>'
    else:  # the link would point into the local checkout, which may not hold the branch's copy at all (#536)
        ticket = f"{_h(title)} on {_h(entry.copy.branch)}"
    ticket += f'<br><span class="id">{_h(entry.id)}</span>'
    if entry.parent is not None:
        ticket += f'<br><span class="parent">in {_h(entry.parent_title or entry.parent)}</span>'
    where = waits = ""
    tail, more = _tail(entry)
    if entry.status in cd.IN_FLIGHT:
        where = "<br>".join(_h(line) for line in [tail, *(m for m in more if not m.startswith("Question: "))])
    if entry.status == "Ready" and entry.after:
        waits = _h(tail)
    question = entry.ticket.lines.get("Question", "").strip()
    if entry.status == "Blocked" and question:
        waits = _h(question)
    return f"<tr><td>{status}</td><td>{ticket}</td><td>{where}</td><td>{waits}</td></tr>"


def render_page(
    streams: Sequence[Stream],
    warnings: Sequence[str],
    *,
    default: str,
    branches: int,
    fetch: str,
    now: datetime,
    page_dir: str,
    stalled_days: int,
) -> str:
    """The streams page: one self-contained HTML file, ``PAGE_HEADER`` first, its style in one element, no script and
    no link but the title of each ticket shown from the default branch to its file, relative to ``page_dir`` (a copy
    from a pushed branch is its title and branch as text, #536); the view's content as cards and tables."""
    first = render_view([], [], default=default, branches=branches, fetch=fetch, now=now).split("\n")[0]
    today = now.astimezone(UTC).date()
    out = [
        PAGE_HEADER,
        "<!DOCTYPE html>",
        '<html lang="en">',
        '<head><meta charset="utf-8"><title>Work streams</title>',
        f"<style>\n{_STYLE}</style></head>",
        "<body>",
        "<h1>Work streams</h1>",
        f'<p class="first">{_h(first.removeprefix("Work streams, "))}</p>',
    ]
    if not any(s.entries for s in streams):
        out.append(f"<p>{_h(NO_STREAM)}</p>")
    for stream in streams:
        heading = f"@{stream.login}" + (f" (lane: {_value(stream.lane)})" if stream.lane else "")
        out.append(f'<section class="card"><h2>{_h(heading)}</h2>')
        out.append(f"<table>{PAGE_COLUMNS}")
        out.append("<thead><tr><th>Status</th><th>Ticket</th><th>Where it stopped</th><th>Waits on</th></tr>")
        out.append("</thead><tbody>")
        out += [_page_row(entry, page_dir, today, stalled_days) for entry in stream.entries]
        out.append("</tbody></table></section>")
    if warnings:
        out.append("<h2>Warnings</h2><ul>")
        out += [f"<li>{_h(warning)}</li>" for warning in warnings]
        out.append("</ul>")
    out += [f'<p class="last">{_h(LAST_LINE)}</p>', "</body>", "</html>"]
    return "\n".join(out) + "\n"


def write_streams_page(page: Path, text: str) -> None:
    """Write the page at ``page`` from a temporary file beside it. A file or a folder there that is not a generated
    page is refused before anything is written. Over a generated page or a link, the temporary file replaces it
    (``rb.write_page``, ``os.replace``): a link is replaced, never written through. Where nothing was, the temporary
    file is hard-linked into place, which fails if something has appeared there since the look, so a file made in
    between is refused, never overwritten. Raises ``StreamsError`` naming the path."""
    if page.is_dir() or (page.exists() and not _is_page(page)):
        raise StreamsError(f"cannot write {page}: it exists and is not a generated page")
    if os.path.lexists(page):
        try:
            rb.write_page(page, text)
        except rb.BoardError as e:
            raise StreamsError(str(e)) from e
        return
    temporary: Path | None = None
    try:
        page.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=page.parent, prefix=page.name + ".", suffix=".tmp")
        temporary = Path(name)
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        temporary.chmod(0o644)
        os.link(temporary, page)  # never overwrites: FileExistsError when something is there
    except FileExistsError as e:
        raise StreamsError(f"cannot write {page}: it exists and is not a generated page") from e
    except OSError as e:
        raise StreamsError(f"cannot write {page}: {type(e).__name__}: {e}") from e
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _is_page(page: Path) -> bool:
    try:
        return page.read_text(encoding="utf-8").split("\n", 1)[0].strip() == PAGE_HEADER
    except (OSError, UnicodeDecodeError):
        return False


# -------------------------------------------------------------------------
# the runner
#: Runs one command: its argument list and its standard input (``None``: none) give its exit code, its standard
#: output and its standard error, as bytes. Injectable, so the tests replace git.
Runner = Callable[[list[str], bytes | None], tuple[int, bytes, bytes]]
_SAID_MAX = 200


def run(argv: list[str], stdin: bytes | None) -> tuple[int, bytes, bytes]:
    """Run ``argv`` in a process group of its own, with ``stdin`` on its standard input, the environment plus
    ``GIT_TERMINAL_PROMPT=0`` and ``GCM_INTERACTIVE=never``, and give its exit code and its output as bytes.

    :raises TimeoutError: it did not finish in ``cd.GIT_TIMEOUT`` seconds; its whole process tree was ended first.
    :raises OSError: the program could not start (``FileNotFoundError`` when it is not installed)."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    process = pt.start(
        argv,
        stdin=subprocess.DEVNULL if stdin is None else subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    limit = cd.GIT_TIMEOUT
    try:
        out, said = process.communicate(input=stdin, timeout=limit)
    except subprocess.TimeoutExpired as e:
        pt.end(process)
        raise TimeoutError(f"{argv[0]} did not answer in {limit} s") from e
    return process.returncode, out, said


def _first_line(said: bytes) -> str:
    """The first line of what a command said on standard error, decoded leniently and cut short."""
    text = said.decode("utf-8", errors="replace").strip()
    return text.split("\n")[0].strip()[:_SAID_MAX]


def _git(run: Runner, root: Path, *args: str, stdin: bytes | None = None) -> bytes | None:
    """``git -C <root> <args>`` through ``run``, answered as the docs check answers git: its output on exit 0 (empty
    is an answer), ``None`` on exit 1 (absent), and a ``cd.BaseError`` for any other exit, a timeout or an
    ``OSError``."""
    try:
        code, out, said = run(["git", "-C", str(root), *args], stdin)
    except OSError as e:  # a TimeoutError is one
        raise cd.BaseError(f"git {args[0]} could not be run ({type(e).__name__}: {e})") from e
    if code == 0:
        return out
    if code == 1:
        return None
    raise cd.BaseError(f"git {' '.join(args)} failed (exit {code}): {_first_line(said)}")


# -------------------------------------------------------------------------
# the git reads
ROOT = Path(__file__).resolve().parents[1]
_LOG_FORMAT = "--format=%x01%H%x00%ct"
_REF_FORMAT = "--format=%(refname:short)%00%(objectname)%00%(symref)"
_ORIGIN = "origin/"


@dataclass(frozen=True)
class Settings:
    """What the view needs of ``framework.toml``: the documents' paths, the active ticket schema, ``stalled_days``."""

    docs: fc.DocsConfig
    schema: ts.TicketSchema
    stalled_days: int = fc.DEFAULT_STALLED_DAYS


@dataclass(frozen=True)
class Reading:
    """What git gave: the default's name, the pushed branches not merged into it, the fetch's form, every copy read,
    the warnings in the order they arose, and the ancestor question for ``choose_copies`` (asked of git when needed)."""

    default: str
    branches: int
    fetch: str
    blobs: tuple[Blob, ...]
    warnings: tuple[str, ...]
    is_ancestor: Callable[[str, str], bool]


def configuration(root: Path) -> Settings:
    """The settings of the ``framework.toml`` at ``root``, the defaults without one; a file that cannot be read or is
    refused is a ``StreamsError``."""
    path = root / "framework.toml"
    if not path.exists():
        _LOGGER.info(f"no framework.toml under {root}: the default paths apply")
        return Settings(fc.DocsConfig(), ts.TicketSchema())
    try:
        config = fc.load_framework(path)
        schema = cd.load_ticket_schema(path, config.modules, config.people)
    except fc.ConfigError as e:
        raise StreamsError(str(e)) from e
    except OSError as e:
        raise StreamsError(f"cannot read {path} ({type(e).__name__}: {e})") from e
    _LOGGER.info(f"read {path}: board directory {config.docs.board_dir}, stalled after {config.stalled_days} days")
    return Settings(config.docs, schema, config.stalled_days)


def _read(run: Runner, root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    """``_git``, where exit 1 is a failure too: these reads have no "absent" answer."""
    out = _git(run, root, *args, stdin=stdin)
    if out is None:
        raise cd.BaseError(f"git {' '.join(args[:2])} failed (exit 1)")
    return out


#: A record's first two fields in a ``git log --format=%x01%H%x00%ct -z`` answer: the mark and the hash (SHA-1 or
#: SHA-256), then the time. A path may hold the mark too, so a record starts only where both fields have this shape.
_LOG_HASH = re.compile(rb"\x01(?:[0-9a-f]{40}|[0-9a-f]{64})")
_LOG_TIME = re.compile(rb"[0-9]+")


def _paths_and_times(out: bytes) -> dict[str, tuple[str, int]]:
    """Each path a ``git log --format=%x01%H%x00%ct -z --name-only`` answer names, with the newest commit that touched
    it and that commit's time; on equal times, the one the log gives first. The answer is read field by field (each
    ends at a NUL, which no path holds): a record starts at a field of the mark and a hash followed by a field of
    digits, and its first name follows a line feed. A path that is itself the mark and a hash, followed by a path of
    digits, would be read as a record: git writes no such answer for a real board."""
    found: dict[str, tuple[str, int]] = {}
    fields = out.split(b"\0")
    commit: str | None = None
    when = 0
    first = False
    at = 0
    while at < len(fields):
        field = fields[at]
        if _LOG_HASH.fullmatch(field) and at + 1 < len(fields) and _LOG_TIME.fullmatch(fields[at + 1]):
            commit, when, first = field[1:].decode("ascii"), int(fields[at + 1]), True
            at += 2
            continue
        at += 1
        if not field:
            continue
        if commit is None:
            raise cd.BaseError(f"git log answered a record it does not explain: {field[:60]!r}")
        if first and field.startswith(b"\n"):
            field = field[1:]
        first = False
        if not field:
            continue
        path = field.decode("utf-8", errors="replace")
        if path not in found or when > found[path][1]:
            found[path] = (commit, when)
    return found


def _tree(out: bytes) -> dict[str, str]:
    """The files of a ``git ls-tree -r -z`` answer, each with its blob id; anything that is not a blob is left out."""
    files: dict[str, str] = {}
    for entry in out.split(b"\0"):
        if not entry:
            continue
        meta, tab, name = entry.partition(b"\t")
        fields = meta.split(b" ")
        if not tab or len(fields) != 3:
            raise cd.BaseError(f"git ls-tree answered an entry it does not explain: {entry[:60]!r}")
        if fields[1] == b"blob":
            files[name.decode("utf-8", errors="replace")] = fields[2].decode("ascii", errors="replace")
    return files


def _batch(out: bytes, wanted: list[bytes]) -> list[bytes | None]:
    """The objects a ``git cat-file --batch`` answer gives for the lines ``wanted``, in order: the bytes of a blob, or
    ``None`` for one that is missing or not a blob. An answer holding fewer records than lines is a ``BaseError``."""
    answers: list[bytes | None] = []
    at = 0
    for line in wanted:
        end = out.find(b"\n", at)
        if end < 0:
            break
        header = out[at:end]
        if header in (line + b" missing", line + b" ambiguous"):
            answers.append(None)
            at = end + 1
            continue
        fields = header.split(b" ")
        if len(fields) != 3 or not fields[2].isdigit():
            raise cd.BaseError(f"git cat-file --batch answered a header it does not explain: {header[:60]!r}")
        size = int(fields[2])
        data = out[end + 1 : end + 1 + size]
        if len(data) < size:
            break
        answers.append(data if fields[1] == b"blob" else None)
        at = end + 1 + size + 1
    if len(answers) < len(wanted):
        raise cd.BaseError(f"git cat-file --batch answered {len(answers)} of {len(wanted)} objects: a partial read")
    return answers


def _fetch(run: Runner, root: Path) -> str | None:
    """Fetch from origin; ``None`` when it worked, else the reason, for the warning."""
    try:
        code, _, said = run(["git", "-C", str(root), "fetch", "--prune", "--quiet", "origin"], None)
    except OSError as e:  # a TimeoutError is one
        return str(e) or type(e).__name__
    if code == 0:
        return None
    return _first_line(said) or f"exit {code}"


def _top(run: Runner, root: Path) -> None:
    """Step 1: ``root`` is the top of a git work tree, or a ``StreamsError``."""
    refusal = StreamsError(f"{root} is not the top of a git work tree")
    if not root.is_dir():
        raise refusal
    try:
        out = _git(run, root, "rev-parse", "--show-toplevel")
    except cd.BaseError as e:
        raise refusal from e
    if out is None or Path(out.decode("utf-8", errors="replace").strip()).resolve() != root.resolve():
        raise refusal


def _default(run: Runner, root: Path) -> str:
    """Step 3: the default branch on origin, from ``origin/HEAD``, else ``origin/main``."""
    out = _git(run, root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if out is not None and out.strip():
        return out.decode("utf-8", errors="replace").strip()
    if _git(run, root, "rev-parse", "--verify", "--quiet", "refs/remotes/origin/main") is None:
        raise StreamsError("no default branch on origin (no origin/HEAD and no origin/main)")
    return "origin/main"


def read_git(run: Runner, root: Path, board_dir: str, *, fetch: bool) -> Reading:
    """The copies of every ticket on the default branch and on the pushed branches not merged into it, read with the
    spec's nine git commands and no others (*The git reads*). Each step's time is logged at INFO (``-v``)."""
    spec = f"{board_dir.rstrip('/')}/"
    warnings: list[str] = []
    began = time.perf_counter()
    _top(run, root)
    state = NOT_FETCHED
    if fetch:
        reason = _fetch(run, root)
        state = FETCHED if reason is None else FETCH_FAILED
        if reason is not None:
            warnings.append(f"fetch failed: {reason}; shown from the local refs")
    _LOGGER.info(f"steps 1 and 2 (the work tree, the fetch: {state}): {time.perf_counter() - began:.2f} s")
    began = time.perf_counter()
    default = _default(run, root)
    files = _tree(_read(run, root, "ls-tree", "-r", "-z", default, "--", spec))
    times = _paths_and_times(
        _read(run, root, "log", _LOG_FORMAT, "-z", "--name-only", "--diff-merges=dense-combined", default, "--", spec)
    )
    refs = _read(run, root, "for-each-ref", f"--no-merged={default}", _REF_FORMAT, "refs/remotes/origin/")
    branches: list[tuple[str, str]] = []
    for line in refs.split(b"\n"):
        fields = line.split(b"\0")
        if len(fields) != 3 or fields[2]:
            continue  # a blank line, or a symbolic ref such as origin/HEAD
        name = fields[0].decode("utf-8", errors="replace")
        branches.append((name.removeprefix(_ORIGIN), fields[1].decode("ascii", errors="replace")))
    _LOGGER.info(
        f"steps 3 to 6 ({default}: {len(files)} files, {len(branches)} branches): {time.perf_counter() - began:.2f} s"
    )
    began = time.perf_counter()
    changed: list[tuple[str, str, str, str, int]] = []
    for branch, tip in branches:
        try:
            log = ("log", _LOG_FORMAT, "-z", "--name-only", "--diff-merges=dense-combined", f"{default}..{tip}")
            out = _git(run, root, *log, "--", spec)
            if out is None:
                raise cd.BaseError("exit 1")
            found = _paths_and_times(out)
        except cd.BaseError as e:
            _LOGGER.info(f"{branch}: {e}")
            warnings.append(f"{branch}: its log could not be read; left out")
            continue
        changed += [(branch, tip, path, commit, when) for path, (commit, when) in sorted(found.items())]
    _LOGGER.info(f"step 7 ({len(branches)} branch logs): {time.perf_counter() - began:.2f} s")
    began = time.perf_counter()
    wanted: list[tuple[str, str | None, str | None, str, int]] = []
    lines: list[bytes] = []
    for path, blob_id in files.items():
        if ticket_of_path(path, board_dir) is not None:
            commit, when = times.get(path, ("", 0))
            wanted.append((path, None, None, commit, when))
            lines.append(blob_id.encode("ascii"))
    for branch, tip, path, commit, when in changed:
        if ticket_of_path(path, board_dir) is None:
            continue
        if "\n" in path:  # cat-file --batch reads one object name a line
            warnings.append(f"{branch}: {path} cannot be read in one batch line; left out")
            continue
        wanted.append((path, branch, tip, commit, when))
        lines.append(f"{tip}:{path}".encode())
    blobs: list[Blob] = []
    if lines:
        answers = _batch(_read(run, root, "cat-file", "--batch", stdin=b"".join(x + b"\n" for x in lines)), lines)
        for (path, branch, tip, commit, when), data in zip(wanted, answers, strict=True):
            if data is not None:
                blobs.append(Blob(path, branch, tip, commit, when, data))
    _LOGGER.info(f"step 9 ({len(lines)} objects, {len(blobs)} copies): {time.perf_counter() - began:.2f} s")
    known: dict[tuple[str, str], bool] = {}

    def is_ancestor(a: str, b: str) -> bool:
        """Step 8, asked as ``choose_copies`` needs it: is tip ``a`` an ancestor of tip ``b``."""
        if (a, b) not in known:
            known[(a, b)] = _git(run, root, "merge-base", "--is-ancestor", a, b) is not None
        return known[(a, b)]

    return Reading(default, len(branches), state, tuple(blobs), tuple(warnings), is_ancestor)


# -------------------------------------------------------------------------
def _now() -> datetime:
    return datetime.now(UTC)


def _session_rel(root: Path, named: str) -> str:
    """``--session``'s file as a path from ``root``, with ``/``; an absolute path outside ``root`` is kept as given."""
    path = Path(named)
    if path.is_absolute():
        try:
            return path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return named
    return posixpath.normpath(path.as_posix())


def main(argv: list[str] | None = None, *, run: Runner = run, now: Callable[[], datetime] = _now) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=ROOT, help="the repository to read (default: this one)")
    parser.add_argument("--no-fetch", action="store_true", help="read the local refs; do not fetch from origin")
    parser.add_argument("--page", action="store_true", help="also write the streams page beside the board page")
    parser.add_argument("--brief", action="store_true", help="print the brief instead of the view (needs --me)")
    parser.add_argument("--me", metavar="LOGIN", help="whose brief")
    parser.add_argument("--lane", metavar="LANE", help="the lane the session starting works (default: the bare login)")
    parser.add_argument("--session", metavar="FILE", help="the session file of the session starting (left out)")
    parser.add_argument("-v", "--verbose", action="store_true", help="log what was read, with each step's time")
    args = parser.parse_args(argv)
    if args.brief and not args.me:
        parser.error("--brief needs --me LOGIN")
    if not args.brief and (args.me or args.session or args.lane is not None):
        parser.error("--me, --lane and --session go with --brief")
    if args.brief and args.page:
        parser.error("--page goes with the view, not --brief")
    for stream in (sys.stdout, sys.stderr):  # tickets hold any text; printing them must not crash a console
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
    lane: str | None = None
    if args.lane is not None:
        lane = args.lane.casefold()
        if lane == "none":
            print("streams: --lane none means the bare login: leave --lane out", file=sys.stderr)
            return 2
        if not fc.is_lane(lane):
            print(f"streams: --lane names '{args.lane}', which is not a lane's name", file=sys.stderr)
            return 2
    log_setup.configure(args.verbose)
    root: Path = args.root
    started = now()
    try:
        if not root.is_dir():
            raise StreamsError(f"{root} is not the top of a git work tree")
        settings = configuration(root)
        sessions: list[str] = []
        session: str | None = None
        lanes: dict[str, str | None] = {}
        if args.brief:
            sessions = journal_sessions(root, settings.docs.journal_dir)
            if args.session is not None:
                session = _session_rel(root, args.session)
                problem = session_problem(session, sessions)
                if problem is not None:
                    print(problem, file=sys.stderr)
                    return 2
            lanes = my_session_lanes(root, sessions, args.me, session)
        board_dir = settings.docs.board_dir
        reading = read_git(run, root, board_dir, fetch=not args.no_fetch)
        copies, chosen = choose_copies(reading.blobs, board_dir, settings.schema, reading.is_ancestor)
        streams, built = build_streams(copies, board_dir, settings.schema)
    except (StreamsError, cd.BaseError) as e:
        print(f"streams: cannot run: {e}", file=sys.stderr)
        return 1
    warnings = [*reading.warnings, *chosen, *built]
    if args.brief:
        text = render_brief(
            streams,
            me=args.me,
            sessions=sessions,
            session=session,
            now=started,
            stalled_days=settings.stalled_days,
            lanes=lanes,
            lane=lane,
        )
    else:
        text = render_view(
            streams, warnings, default=reading.default, branches=reading.branches, fetch=reading.fetch, now=started
        )
    print(text, end="")
    if args.page:
        page = root / page_path(settings.docs)
        made = render_page(
            streams,
            warnings,
            default=reading.default,
            branches=reading.branches,
            fetch=reading.fetch,
            now=started,
            page_dir=posixpath.dirname(page_path(settings.docs)),
            stalled_days=settings.stalled_days,
        )
        try:
            write_streams_page(page, made)
        except StreamsError as e:
            print(f"streams: {e}", file=sys.stderr)
            return 1
        _LOGGER.info(f"wrote {page}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
