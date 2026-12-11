"""
Framework: gather the rollup facts for a week of the journal, or for a range of days.
Package: tools/journal_rollup

    uv run python tools/journal_rollup.py                                  # this week so far: Saturday to today
    uv run python tools/journal_rollup.py --week 2026-12-02                # the week that day is in
    uv run python tools/journal_rollup.py --from 2026-11-01 --to 2026-11-30

A week runs from a Saturday to a Friday, in UTC days. The tool reads the session files dated in the period (with the
docs check's own readers, so the two cannot disagree about what a file says), the tickets their entries name, as they
are today, and the default branch's first-parent line and tags, and writes what it found to
``.temp/journal-rollup/<folder>/facts.json``. The ``journal-rollup`` skill drafts a report from that file; this tool
drafts nothing, and never reads or writes ``report.md``.

The facts are ordered by the work and count nothing: no total, no tally, no field keyed by a person. They can still
be counted by whoever opens them, so they are written only where git ignores them (the folder ignores itself, and
git is asked before the write) and they are not for sharing.

What cannot be read is named in ``could_not_read`` and the run goes on; what git could not say is one reason in
``default_branch.could_not_say`` and the journal's part is still written. A link is never followed.

Exit codes: 0 the facts are written, with or without a git part; 2 anything else, a refusal (an argument, a link in
the way, a path git tracks or does not ignore) or a failure (the configuration, the journal directory, the write),
each one line on standard error and nothing on standard output. ``--root PATH`` points it at another repository
(the default is the one this file is in); ``-v`` logs what it read, decided and wrote to standard error.
"""

from __future__ import annotations

import argparse
import json
import logging as _logging
import os
import re
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import check_docs as cd
import framework_config as fc
import log_setup

_MODULE_NAME = "tools.journal_rollup"
__version__ = "0.1.0"
__updated__ = "2026-12-08"
_LOGGER = _logging.getLogger(_MODULE_NAME)

ROOT = Path(__file__).resolve().parents[1]
#: The facts file's format. A reader that meets another number does not know this file.
FORMAT = 1
#: The longest range ``--from`` and ``--to`` may ask for, both days included.
RANGE_MAX_DAYS = 92
#: The bounds on what the facts hold of text someone else wrote: an entry's text, a commit's body, any one-line value.
ENTRY_TEXT_MAX = 20_000
COMMIT_BODY_MAX = 4_000
LINE_TEXT_MAX = 1_000
_GIT_TIMEOUT = 30
TEMP = ".temp"
FOLDER = "journal-rollup"
FACTS = "facts.json"
#: Why a link is in ``could_not_read``.
A_LINK = "a link, and a link is not followed"
#: Why the board is in ``could_not_read`` when it is kept as one page.
ONE_PAGE = "the board is one page, so there are no ticket files to read"
_DAY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_SHA_RE = re.compile(r"[0-9a-f]{40,64}")
_TIME_RE = re.compile(r"-?[0-9]{1,18}")
_GIT_AWAY = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


class Refused(Exception):
    """The run was refused; the text is the line's reason. ``main`` prints it and exits 2."""


class RollupError(Exception):
    """Something the tool could not read or write; ``main`` prints it and exits 2."""


class _Unreadable(Exception):
    """A file that is there and cannot be read as text; the text is why."""


class _CouldNotSay(Exception):
    """Git could not say what landed; the text is the one reason."""


@dataclass(frozen=True)
class Period:
    """The days gathered: ``first`` to ``last``, both included, in UTC."""

    first: date
    last: date
    week_ending: date | None  # the week's Friday; ``None`` for a range
    asked: tuple[date, date] | None  # ``--from`` and ``--to`` as asked; ``None`` for a week
    complete: bool
    folder: str  # the name of the folder the facts are written in


# -------------------------------------------------------------------------
# the period
def _day(flag: str, text: str) -> date:
    """``text`` as a day, or a refusal before it can reach a path: the shape in full, and a real date."""
    if _DAY_RE.fullmatch(text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            pass
    raise Refused(f"{flag} {text!r} is not a day; write it YYYY-MM-DD")


def period(today: date, week: str | None, first: str | None, last: str | None) -> Period:
    """The period the arguments ask for on ``today``: a pure function, with no clock and no file in it.

    :raises Refused: the arguments name no period (the reasons are the spec's table).
    """
    if week is not None and (first is not None or last is not None):
        raise Refused("--week is not given with --from or --to")
    if first is None and last is None:
        day = today if week is None else _day("--week", week)
        try:
            start = day - timedelta(days=(day.weekday() - 5) % 7)
            friday = start + timedelta(days=6)
        except OverflowError:  # a day the calendar cannot carry a week around
            raise Refused(f"--week {week!r} is not a day; write it YYYY-MM-DD") from None
        if start > today:
            raise Refused(f"{start} is after today, {today}")
        return Period(start, min(friday, today), friday, None, today >= friday, friday.isoformat())
    if first is None or last is None:
        raise Refused("--from and --to are given together")
    start, end = _day("--from", first), _day("--to", last)
    if start > end:
        raise Refused(f"--from {start} is after --to {end}")
    days = (end - start).days + 1
    if days > RANGE_MAX_DAYS:
        raise Refused(f"{days} days; a range is at most {RANGE_MAX_DAYS}")
    if start > today:
        raise Refused(f"{start} is after today, {today}")
    return Period(start, min(end, today), None, (start, end), today >= end, f"{start}_{end}")


# -------------------------------------------------------------------------
# reading text someone else wrote
def _why(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}"


def _bound(text: str, limit: int) -> tuple[str, bool]:
    """``text`` cut to its first ``limit`` characters, and whether it was cut."""
    return (text[:limit], True) if len(text) > limit else (text, False)


def _line(text: str | None) -> tuple[str | None, bool]:
    """A one-line value, bounded; ``None`` stays ``None``."""
    return (None, False) if text is None else _bound(text, LINE_TEXT_MAX)


def _read_text(path: Path) -> str:
    """The text of the file at ``path``, which is never followed if it is a link.

    :raises FileNotFoundError: there is nothing at ``path``.
    :raises _Unreadable: it is there and is a link, a directory, not a regular file, not UTF-8, or cannot be
        opened.
    """
    try:
        if fc.is_link(path):
            raise _Unreadable(A_LINK)
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            raise _Unreadable("a directory, not a file")
        if not stat.S_ISREG(mode):  # a named pipe would wait for a writer, a device for ever (#464)
            raise _Unreadable("not a regular file")
        return path.read_bytes().decode("utf-8-sig")
    except FileNotFoundError:
        raise
    except UnicodeDecodeError as e:
        raise _Unreadable(f"not UTF-8 at byte {e.start}") from e
    except OSError as e:
        raise _Unreadable(f"cannot be opened: {_why(e)}") from e


def _configuration(base: Path) -> fc.DocsConfig:
    path = base / "framework.toml"
    try:  # only a file known to be absent gives the default: one that cannot be looked at is not absent
        path.stat()
    except (FileNotFoundError, NotADirectoryError):
        _LOGGER.info(f"no framework.toml under {base}: the default journal and board directories apply")
        return fc.DocsConfig()
    except OSError as e:
        raise RollupError(f"cannot read {path}: {_why(e)}") from e
    try:
        docs = fc.load_framework(path).docs
    except fc.ConfigError as e:
        raise RollupError(f"cannot read {path}: {e}") from e
    _LOGGER.info(f"read {path}: journal directory {docs.journal_dir}, board directory {docs.board_dir}")
    return docs


# -------------------------------------------------------------------------
# the journal
def _linked_part(root: Path, rel: str) -> str | None:
    """The first folder on the way from ``root`` to ``rel`` that is a link, ``rel`` itself included, as its path
    from the root; ``None`` when none is. A link anywhere on the way leads out of the repository as surely as one at
    the end.

    :raises OSError: a part is there and cannot be read."""
    place = root
    for part in Path(rel).parts:
        place = place / part
        if fc.is_link(place):
            return place.relative_to(root).as_posix()
    return None


def _names(directory: Path) -> list[str]:
    return sorted(entry.name for entry in directory.iterdir())


def _session_places(root: Path, journal_dir: str, unread: list[dict[str, str]]) -> list[tuple[str, str]]:
    """``(folder, name)`` of every session-shaped name at the top of the journal directory and in its month
    folders. A month folder that is a link or cannot be listed is named in ``unread`` and passed over whole."""
    directory = root / journal_dir
    try:
        linked = _linked_part(root, journal_dir)
        if linked is not None:
            raise RollupError(
                f"cannot list the journal directory {directory}: {linked} is a link, and a link is not followed"
            )
        top = _names(directory)
    except OSError as e:
        raise RollupError(f"cannot list the journal directory {directory}: {_why(e)}") from e
    places = [("", name) for name in top]
    for folder in (name for name in top if cd.MONTH_DIR_RE.fullmatch(name)):
        what = f"{journal_dir}/{folder}"
        try:
            if fc.is_link(directory / folder):
                unread.append({"what": what, "why": A_LINK})
                continue
            places += [(folder, name) for name in _names(directory / folder)]
        except NotADirectoryError:
            continue  # a file with a month folder's name holds no session
        except OSError as e:
            unread.append({"what": what, "why": f"cannot be listed: {_why(e)}"})
    return [(folder, name) for folder, name in places if cd.journal_file_form(name) is not None]


def _board(values: tuple[str, ...]) -> tuple[dict[str, Any], bool]:
    """What an entry's ``**Board:**`` lines say, and whether any text of it was cut."""
    found: dict[str, Any] = {"kind": "absent", "tickets": [], "other": [], "reason": None, "value": None}
    if not values:
        return found, False
    cut = False
    if len(values) == 1:
        reason = cd.none_reason(values[0])
        if reason is not None:
            found["kind"] = "none"
            found["reason"], cut = _bound(reason, LINE_TEXT_MAX)
            return found, cut
        links, _ = cd.board_refs(values[0])
        if links:
            found["kind"] = "tickets"
            for _, destination in links:
                ticket = cd.ticket_id_shape(destination)
                if ticket is None or len(ticket) > LINE_TEXT_MAX:  # an id over the bound names no file
                    text, was_cut = _bound(destination, LINE_TEXT_MAX)
                    found["other"].append(text)
                    cut = cut or was_cut
                elif ticket not in found["tickets"]:
                    found["tickets"].append(ticket)
            return found, cut
    found["kind"] = "unread"  # more than one line, or one that names nothing
    found["value"], cut = _bound("\n".join(values), LINE_TEXT_MAX)
    return found, cut


def _entries(text: str) -> list[dict[str, Any]]:
    lines = cd.split_lines(text)
    found: list[dict[str, Any]] = []
    for entry in cd.journal_entries(text):
        title, title_cut = _bound(entry.title, LINE_TEXT_MAX)
        board, board_cut = _board(entry.board)
        after = entry.header_lines[-1] if entry.header_lines else entry.line
        body, body_cut = _bound("\n".join(lines[after : entry.last_line]).strip(), ENTRY_TEXT_MAX)
        found.append(
            {
                "title": title,
                "by": None if entry.by == "absent" else list(entry.logins),
                "by_read": entry.by,
                "board": board,
                "text": body,
                "cut": title_cut or board_cut or body_cut,
            }
        )
    return found


def _slices(intent: cd.Intent) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for piece, outcome in intent.slices:
        text, cut = _bound(piece, LINE_TEXT_MAX)
        said: str | None = None
        state = "open" if cd.is_open(outcome) else "text" if outcome else "none"
        if state == "text":
            said, outcome_cut = _bound(outcome, LINE_TEXT_MAX)
            cut = cut or outcome_cut
        found.append({"text": text, "outcome": {"state": state, "text": said}, "cut": cut})
    return found


def _session(rel: str, name: str, form: str, text: str) -> dict[str, Any]:
    intent = cd.session_intent(text)
    cut = False
    header: dict[str, str | None] = {}
    values = {"summary": cd.session_summary(text)}
    for key, line in (("building", "Building"), ("for_and_why", "For and why"), ("done_means", "Done means")):
        values[key] = next(iter(intent.all(line)), None)
    for key, value in values.items():
        header[key], was_cut = _line(value or None)  # an empty line says nothing: null, as no line does
        cut = cut or was_cut
    return {
        "day": name[:10],
        "session": rel,
        "form": form,
        "login": name[11:-3].rpartition("-")[0] if form == "new" else None,
        "summary": header["summary"],
        "intent": {key: header[key] for key in ("building", "for_and_why", "done_means")},
        "slices": _slices(intent),
        "entries": _entries(text),
        "cut": cut,
    }


def read_work(root: Path, docs: fc.DocsConfig, span: Period) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """The session files dated in ``span``, by day, then form (old first), then name; and what could not be read.

    :raises RollupError: the journal directory is missing, cannot be listed, or is a link.
    """
    unread: list[dict[str, str]] = []
    work: list[dict[str, Any]] = []
    for folder, name in _session_places(root, docs.journal_dir, unread):
        try:
            day = date.fromisoformat(name[:10])
        except ValueError:
            continue  # a name with a day that is not real is no session file
        if not span.first <= day <= span.last:
            continue
        rel = "/".join(part for part in (docs.journal_dir, folder, name) if part)
        try:
            text = _read_text(root / rel)
        except FileNotFoundError as e:
            unread.append({"what": rel, "why": f"cannot be opened: {_why(e)}"})
            continue
        except _Unreadable as e:
            unread.append({"what": rel, "why": str(e)})
            continue
        work.append(_session(rel, name, cd.journal_file_form(name) or "", text))
    work.sort(key=lambda item: (item["day"], item["form"] != "old", item["session"].rpartition("/")[2]))
    _LOGGER.info(f"read {len(work)} session file(s) dated {span.first} to {span.last}; {len(unread)} not read")
    return work, unread


# -------------------------------------------------------------------------
# the board
def _ticket(root: Path, board_dir: str, ticket: str, today: date, unread: list[dict[str, str]]) -> dict[str, Any]:
    found: dict[str, Any] = {"id": ticket, "read": False, "missing": False, "title": None, "section": None}
    found.update({"state": None, "as_of": today.isoformat(), "cut": False})
    rel = f"{board_dir}/{ticket}.md"
    try:
        parsed = cd.parse_ticket(rel, _read_text(root / rel))
    except FileNotFoundError:
        found["missing"] = True
        return found
    except _Unreadable as e:
        unread.append({"what": rel, "why": str(e)})
        return found
    found["read"] = True
    for key, value in (("title", parsed.title), ("section", parsed.section), ("state", parsed.state)):
        found[key], cut = _bound(value, LINE_TEXT_MAX)
        found["cut"] = found["cut"] or cut
    return found


def read_tickets(
    root: Path, docs: fc.DocsConfig, work: list[dict[str, Any]], today: date
) -> tuple[list[dict[str, Any]] | None, list[dict[str, str]]]:
    """Each ticket the period's entries name, once, in the order first named, as its file reads on ``today``; and
    what could not be read. ``None`` where the board is one page, or its directory cannot be listed: the two are told
    apart by the reason, and a directory that cannot be listed is never taken for a one-page board."""
    directory = root / docs.board_dir
    try:
        linked = _linked_part(root, docs.board_dir)
        if linked is not None:
            return None, [{"what": linked, "why": A_LINK}]
        names = _names(directory)
    except (FileNotFoundError, NotADirectoryError):
        names = []
    except OSError as e:
        return None, [{"what": docs.board_dir, "why": f"cannot be listed: {_why(e)}"}]
    if not any(cd.ticket_file_name(name) is not None for name in names):
        _LOGGER.info(f"no ticket file under {directory}: the board is one page")
        return None, [{"what": docs.board_dir, "why": ONE_PAGE}]
    named: list[str] = []
    for item in work:
        for entry in item["entries"]:
            named += [ticket for ticket in entry["board"]["tickets"] if ticket not in named]
    unread: list[dict[str, str]] = []
    tickets = [_ticket(root, docs.board_dir, ticket, today, unread) for ticket in named]
    _LOGGER.info(f"read {len(tickets)} named ticket(s) under {directory}; {len(unread)} not read")
    return tickets, unread


# -------------------------------------------------------------------------
# git
def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run git in ``root``, the one place it is run from: in the C locale, so its own words can be matched; without
    the variables that point it at another repository; with no replacement objects; and for at most the limit.
    Output that is not UTF-8 is decoded with replacement characters."""
    env = {name: value for name, value in os.environ.items() if name.upper() not in _GIT_AWAY}
    env.update({"LC_ALL": "C", "LANGUAGE": "C"})
    done = subprocess.run(
        ["git", "--no-replace-objects", *args],
        cwd=root,
        env=env,
        capture_output=True,
        timeout=_GIT_TIMEOUT,
        check=False,
    )
    # decoded here and not by ``text=True``, which reads a carriage return inside a commit's message as a line end
    out, err = (
        stream.decode("utf-8", "replace") if isinstance(stream, bytes) else stream or ""
        for stream in (done.stdout, done.stderr)
    )
    return subprocess.CompletedProcess(done.args, done.returncode, out, err)


def _first_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[0] if lines else "no message"


def _stamp(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _instants(span: Period) -> tuple[int, int]:
    """The period's first instant in UTC and the instant after its last day, as seconds."""
    first = datetime(span.first.year, span.first.month, span.first.day, tzinfo=UTC)
    after = span.last + timedelta(days=1)
    return int(first.timestamp()), int(datetime(after.year, after.month, after.day, tzinfo=UTC).timestamp())


def _commits(root: Path, ref: str, span: Period, unread: list[dict[str, str]]) -> list[dict[str, Any]]:
    """The commits on ``ref``'s first-parent line whose committer time is in ``span``, newest first.

    The whole line is read and the times are compared here. A date limit given to git stops its walk at the first
    older commit, so a commit dated in the period behind one dated before it would be lost."""
    log = _git(
        root,
        "log",
        "--first-parent",
        "-z",
        "--encoding=UTF-8",
        "--no-show-signature",
        "--format=%H%n%ct%n%P%n%s%n%b",
        ref,
        "--",
    )
    if log.returncode != 0:
        raise _CouldNotSay(f"git log failed: {_first_line(log.stderr)}")
    first, after = _instants(span)
    kept: list[tuple[int, dict[str, Any]]] = []
    for record in log.stdout.split("\0"):
        if not record.strip():
            continue
        fields = record.split("\n", 4)
        if len(fields) < 5 or not _SHA_RE.fullmatch(fields[0]) or not _TIME_RE.fullmatch(fields[1]):
            sha = f" ({fields[0]})" if _SHA_RE.fullmatch(fields[0]) else ""
            unread.append({"what": f"a commit on {ref}{sha}", "why": "its record in git's log does not parse"})
            continue
        when = int(fields[1])
        if not first <= when < after:
            continue
        merge = len(fields[2].split()) >= 2
        subject, subject_cut = _bound(fields[3], LINE_TEXT_MAX)
        body, body_cut = _bound(fields[4].strip("\n"), COMMIT_BODY_MAX)
        commit = {"sha": fields[0], "time": _stamp(when), "kind": "merge" if merge else "commit"}
        commit.update({"landed": "at this time" if merge else "not known", "subject": subject, "body": body})
        commit["cut"] = subject_cut or body_cut
        kept.append((when, commit))
    kept.sort(key=lambda pair: pair[0], reverse=True)  # stable: commits of one second keep the log's order
    return [commit for _, commit in kept]


def _tags(root: Path, span: Period, unread: list[dict[str, str]]) -> list[dict[str, Any]]:
    """The tags dated in ``span``, by time and then name: an annotated tag by its tagger's date, a lightweight one by
    its commit's. A tag with no date is named in ``unread``."""
    form = "%(refname)%00%(objecttype)%00%(taggerdate:unix)%00%(committerdate:unix)"
    refs = _git(root, "for-each-ref", f"--format={form}", "refs/tags")
    if refs.returncode != 0:
        raise _CouldNotSay(f"git for-each-ref failed: {_first_line(refs.stderr)}")
    first, after = _instants(span)
    kept: list[tuple[int, str, dict[str, Any]]] = []
    for record in refs.stdout.split("\n"):
        if not record:
            continue
        fields = record.split("\0")
        if len(fields) != 4:
            unread.append({"what": "a tag", "why": "its record in git's list does not parse"})
            continue
        name, kind, tagger, committer = fields
        name = name.removeprefix("refs/tags/")  # the short form of a tag named like a branch is not its name
        stamp = tagger if kind == "tag" else committer if kind == "commit" else ""
        if not _TIME_RE.fullmatch(stamp):
            why = "an annotated tag with no tagger" if kind == "tag" else "it is not on a commit"
            unread.append({"what": f"the tag {name[:LINE_TEXT_MAX]}", "why": f"it has no date: {why}"})
            continue
        when = int(stamp)
        if first <= when < after:
            text, cut = _bound(name, LINE_TEXT_MAX)
            item = {
                "name": text,
                "time": _stamp(when),
                "kind": "annotated" if kind == "tag" else "lightweight",
                "cut": cut,
            }
            kept.append((when, name, item))
    kept.sort(key=lambda triple: triple[:2])
    return [item for _, _, item in kept]


def _history(root: Path, span: Period, unread: list[dict[str, str]]) -> tuple[str, list[Any], list[Any]]:
    try:
        branch = fc.load_project(root / "project.json").default_branch
    except fc.ConfigError as e:
        raise _CouldNotSay(f"the default branch is not named: {e}") from e
    try:
        inside = _git(root, "rev-parse", "--is-inside-work-tree")
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            raise _CouldNotSay("not a git work tree")
        shallow = _git(root, "rev-parse", "--is-shallow-repository")
        if shallow.returncode != 0 or shallow.stdout.strip() != "false":
            raise _CouldNotSay("a shallow clone: its history is cut")
        for ref in (f"refs/remotes/origin/{branch}", f"refs/heads/{branch}"):
            if _git(root, "rev-parse", "--verify", "--quiet", ref).returncode == 0:
                break
        else:
            raise _CouldNotSay(f"no branch {branch}")
        return ref, _commits(root, ref, span, unread), _tags(root, span, unread)
    except subprocess.TimeoutExpired as e:
        raise _CouldNotSay(f"git did not answer within {_GIT_TIMEOUT} seconds") from e
    except OSError as e:
        raise _CouldNotSay("git not found") from e


def read_default_branch(root: Path, span: Period) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """What landed on the default branch in ``span``, or the one reason git could not say; and what could not be
    read. Where git could not say, the commits and the tags are empty lists and nothing is named as unread: the
    reason stands for the whole part."""
    unread: list[dict[str, str]] = []
    try:
        ref, commits, tags = _history(root, span, unread)
    except _CouldNotSay as e:
        _LOGGER.info(f"git could not say what landed: {e}")
        reason, _ = _bound(str(e), LINE_TEXT_MAX)
        return {"could_say": False, "could_not_say": reason, "ref": None, "commits": [], "tags": []}, []
    _LOGGER.info(f"read {ref}: {len(commits)} commit(s) and {len(tags)} tag(s) in the period")
    return {"could_say": True, "could_not_say": None, "ref": ref, "commits": commits, "tags": tags}, unread


# -------------------------------------------------------------------------
# the write
def _repository_at_or_above(root: Path, above: Path | None) -> Path | None:
    """The nearest folder, from ``root`` upwards and no higher than ``above``, that has a ``.git`` in it."""
    start = root.resolve()
    stop = above.resolve() if above is not None else None
    for folder in (start, *start.parents):
        if os.path.lexists(folder / ".git"):
            return folder
        if folder == stop:
            break
    return None


def write_check(root: Path, span: Period, above: Path | None = None) -> tuple[Path, bool]:
    """Where the facts are written, and whether nothing can track the file there (the root is in no repository).

    The folder is made, and made to ignore itself, before git is asked whether the path is ignored: it has to be,
    for git to have an answer. So a refusal that comes from git's answer leaves ``.temp/.gitignore`` and the empty
    folders behind. ``above`` bounds the search for a repository when git is not installed.

    :raises Refused: a link is in the way, the path is tracked or not ignored, or git could not say.
    :raises RollupError: the folder cannot be made, or the facts file's place is a directory.
    """
    rel = f"{TEMP}/{FOLDER}/{span.folder}/{FACTS}"
    path = root / rel
    try:
        for place in (root / TEMP, root / TEMP / FOLDER, path.parent, path, root / TEMP / ".gitignore"):
            if fc.is_link(place):
                where = place.relative_to(root).as_posix()
                raise Refused(f"{where} is a link; a rollup is written inside the repository")
        if path.is_dir():
            raise RollupError(f"cannot write {path}: it is a directory")
        path.parent.mkdir(parents=True, exist_ok=True)
        ignore = root / TEMP / ".gitignore"
        if not ignore.exists():
            try:
                with ignore.open("xb") as handle:  # never replaces: one made since the look is left as it is
                    handle.write(b"*\n")
                _LOGGER.info(f"wrote {ignore}: the transient folder ignores itself")
            except FileExistsError:
                pass
    except OSError as e:
        raise RollupError(f"cannot write {path}: {_why(e)}") from e
    try:
        ignored = _git(root, "check-ignore", "-q", "--", rel)
        if ignored.returncode == 1:
            listed = _git(root, "ls-files", "--error-unmatch", "--", rel)
    except subprocess.TimeoutExpired:
        raise Refused(f"git could not say whether {rel} is ignored: no answer within {_GIT_TIMEOUT} seconds") from None
    except OSError:
        found = _repository_at_or_above(root, above)
        if found is not None:
            raise Refused(
                f"git is not on PATH and this is a repository (.git at {found.as_posix()}), "
                f"so nothing can say whether {TEMP}/ is ignored"
            ) from None
        return path, True
    if ignored.returncode == 0:
        folder = rel.rpartition("/")[0] + "/"
        try:  # the skill's drafts are written beside the facts: the folder has to be ignored too (#464)
            beside = _git(root, "check-ignore", "-q", "--", folder)
        except (subprocess.TimeoutExpired, OSError):
            raise Refused(f"git could not say whether {folder} is ignored") from None
        if beside.returncode == 1:
            raise Refused(f"{folder} is not ignored by git; {TEMP}/.gitignore is there and does not ignore it")
        if beside.returncode != 0:
            raise Refused(f"git could not say whether {folder} is ignored: {_first_line(beside.stderr)}")
        return path, False
    if ignored.returncode == 1:
        if listed.returncode not in (0, 1):  # neither tracked nor not: git could not say
            raise Refused(f"git could not say whether {rel} is ignored: {_first_line(listed.stderr)}")
        if listed.returncode == 0:
            raise Refused(f"{rel} is tracked by git; a rollup is never a record. Untrack it: git rm --cached {rel}")
        raise Refused(f"{rel} is not ignored by git; {TEMP}/.gitignore is there and does not ignore it")
    if ignored.returncode == 128 and "not a git repository" in ignored.stderr.lower():
        return path, True
    raise Refused(f"git could not say whether {rel} is ignored: {_first_line(ignored.stderr)}")


def write_facts(path: Path, facts: dict[str, Any]) -> None:
    """Write ``facts`` as JSON to ``path``: to a temporary name beside it, then moved over it, so a reader never
    meets half a file.

    :raises RollupError: the file cannot be written or moved; the temporary file is removed.
    """
    text = json.dumps(facts, indent=2, ensure_ascii=False) + "\n"
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", dir=path.parent, prefix="facts.", suffix=".tmp", encoding="utf-8", newline="\n", delete=False
        ) as handle:
            temporary = handle.name
            handle.write(text)
        os.replace(temporary, path)
    except (OSError, ValueError) as e:  # ValueError: text that cannot be encoded
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)
        raise RollupError(f"cannot write {path}: {_why(e)}") from e
    _LOGGER.info(f"wrote {path}: {len(text)} characters")


# -------------------------------------------------------------------------
# the facts and the lines
def _facts(
    span: Period,
    today: date,
    work: list[dict[str, Any]],
    tickets: list[dict[str, Any]] | None,
    branch: dict[str, Any],
    unread: list[dict[str, str]],
) -> dict[str, Any]:
    asked = None if span.asked is None else {"from": span.asked[0].isoformat(), "to": span.asked[1].isoformat()}
    return {
        "format": FORMAT,
        "period": {
            "first": span.first.isoformat(),
            "last": span.last.isoformat(),
            "week_ending": None if span.week_ending is None else span.week_ending.isoformat(),
            "asked": asked,
            "complete": span.complete,
            "zone": "UTC",
        },
        "made": today.isoformat(),
        "work": work,
        "tickets": tickets,
        "default_branch": branch,
        "could_not_read": unread,
    }


def _count(number: int, one: str, many: str | None = None) -> str:
    return f"{number} {one if number == 1 else many or one + 's'}"


def summary_lines(facts: dict[str, Any], rel: str, untracked: bool) -> list[str]:
    """What a run prints once the facts are written. Every count is of the period, never of a person."""
    span, work, tickets = facts["period"], facts["work"], facts["tickets"]
    branch, unread = facts["default_branch"], facts["could_not_read"]
    head = f"journal rollup: {span['first']} to {span['last']} (UTC)"
    if span["week_ending"] is not None:
        head += f", the week ending Friday {span['week_ending']}"
        if not span["complete"]:
            head += "; the week is not over"
    journal = f"{_count(len(work), 'session file')}, {_count(sum(len(w['entries']) for w in work), 'entry', 'entries')}"
    bare = sum(1 for w in work if not any(w["intent"].values()))
    if bare:
        has = "has" if bare == 1 else "have"
        journal += f"; {bare} of the {_count(len(work), 'file')} {has} no intent lines"
    if tickets is None:
        one_page = any(item["why"] == ONE_PAGE for item in unread)
        board = "one page, so no ticket was read" if one_page else "could not be listed, so no ticket was read"
    else:
        board = f"{_count(len(tickets), 'ticket')} named, read as they are today"
        missing = sum(1 for ticket in tickets if ticket["missing"])
        board += f"; {missing} missing" if missing else ""
    if branch["could_say"]:
        commits = branch["commits"]
        merges = sum(1 for commit in commits if commit["kind"] == "merge")
        fetched = " as last fetched" if branch["ref"].startswith("refs/remotes/") else ""
        git = f"{branch['ref']}{fetched}; {_count(len(commits), 'commit')} on its first-parent line "
        git += f"({_count(merges, 'merge')}), {_count(len(branch['tags']), 'tag')}"
    else:
        git = f"could not say: {branch['could_not_say']}"
    lines = [head, f"  journal: {journal}", f"  board:   {board}", f"  git:     {git}"]
    lines.append(f"  could not read: {len(unread) or 'nothing'}")
    lines += [f"    {item['what']}: {item['why']}" for item in unread]
    lines.append(f"wrote {rel}")
    if untracked:
        lines.append(f"nothing can track {rel} here: this is not a git repository")
    return lines


def main(argv: list[str] | None = None, root: Path | None = None, today: date | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False
    )
    # no exclusive group and no required pair: the tool checks the arguments itself, so each refusal is its one line
    parser.add_argument("--week", metavar="DAY", default=None, help="the week this day is in (default: today's)")
    parser.add_argument("--from", metavar="DAY", dest="first", default=None, help="a range's first day, with --to")
    parser.add_argument("--to", metavar="DAY", dest="last", default=None, help="a range's last day, with --from")
    parser.add_argument("--root", type=Path, default=None, help="the repository to read (default: this one)")
    parser.add_argument("-v", "--verbose", action="store_true", help="log what was read, decided and written")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # a title may hold any character; reporting it must not crash
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
    log_setup.configure(args.verbose)
    base = args.root if args.root is not None else (root if root is not None else ROOT)
    day = today if today is not None else datetime.now(UTC).date()
    try:
        span = period(day, args.week, args.first, args.last)
        try:
            is_directory = stat.S_ISDIR(base.stat().st_mode)
        except (FileNotFoundError, NotADirectoryError):
            is_directory = False
        except OSError as e:
            raise RollupError(f"cannot read {base}: {_why(e)}") from e
        if not is_directory:
            raise RollupError(f"cannot read {base}: it is not a directory")
        docs = _configuration(base)
        path, untracked = write_check(base, span)
        # everything is gathered before the write, and the write is done before a line is printed
        work, unread = read_work(base, docs, span)
        tickets, more = read_tickets(base, docs, work, day)
        branch, last = read_default_branch(base, span)
        facts = _facts(span, day, work, tickets, branch, unread + more + last)
        write_facts(path, facts)
    except Refused as e:
        print(f"journal rollup: refused: {e}", file=sys.stderr)
        return 2
    except RollupError as e:
        print(f"journal rollup: {e}", file=sys.stderr)
        return 2
    for line in summary_lines(facts, path.relative_to(base).as_posix(), untracked):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
