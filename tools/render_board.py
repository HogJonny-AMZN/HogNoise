"""
Framework: render the board page from the ticket files of a board in directory form.
Package: tools/render_board

    uv run python tools/render_board.py            # the same as --write: render the board page from <board_dir>
    uv run python tools/render_board.py --print    # the same text on standard output; writes nothing

``make board`` runs the first form; the command is the interface and the target is a convenience.

A board in directory form keeps one file per ticket under ``board_dir`` (``Docs/plan/board/``), named
``YYYY-MM-DD-<slug>.md``, each with a title and the header lines its section needs (``check_docs`` holds the rules). The
page is the configured board path (``Docs/plan/BOARD.md``): a section per board heading in the fixed order Gates, Now,
Next, Blocked, Icebox, each a table of the section's tickets (open tickets first, newest first by the file's day and
then its slug; done tickets after them, struck through; ``None.`` when there are none), then ``## By owner``, each
login's open tickets of every section but the Icebox, then ``## Artifacts``: under each ticket that one names, the
designs, specs, plans, ADRs and journal files whose ``**Board:**`` header line names its id
(``check_docs.ticket_artifacts``, the same reading the ``ticket-ref`` check validates). It is **derived and not
committed** (git-ignored, and the docs check skips exactly that path once ticket files exist), so a pull request that
adds a ticket never edits the page and the page cannot drift.

Every inline markdown link in a rendered field is rebased from the ticket file's directory to the page's, so a link that
resolves from a ticket resolves from the page; a reference-style link in a field does not resolve on the page (its
definition lives in the body, which is not rendered), so a field writes inline links. The roster is not read here: the
docs check holds a ticket's logins to it, and the page renders whatever the tickets say.

Exit codes: 0 written; 1 a ticket file failed the header rules (the page is still written, and the ticket is listed
under ``## Unreadable tickets``); 2 something could not be read or written (the configuration, the board directory, a
ticket file, the page), or the board is not in directory form (no ticket file under ``board_dir``: the board is
hand-kept and there is nothing to render). ``--root PATH`` points it at another repository (the default is the one this
file is in); ``-v`` logs what it read, decided and wrote to standard error.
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
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import check_docs as cd
import framework_config as fc
import log_setup

_MODULE_NAME = "tools.render_board"
__version__ = "0.3.0"
__updated__ = "2026-12-05"
_LOGGER = _logging.getLogger(_MODULE_NAME)

ROOT = Path(__file__).resolve().parents[1]
HEADER = cd.BOARD_HEADER
#: An inline markdown link: the text, the destination (bare, or in angle brackets, which may hold spaces), and anything
#: after a space inside the parentheses (a title).
_LINK_RE = re.compile(r"\[([^\]]*)\]\((?:<([^>\n]*)>|([^)\s]+))((?:\s[^)]*)?)\)")


class BoardError(Exception):
    """Something the tool could not read or write, or a board that is hand-kept; ``main`` reports it and exits 2."""


@dataclass(frozen=True)
class Rendered:
    """A ticket read for the page: the parsed ticket and the problems the rules found with it."""

    ticket: cd.Ticket
    problems: tuple[str, ...]

    @property
    def sort_key(self) -> tuple[str, str]:
        return (self.ticket.day, self.ticket.slug)


# -------------------------------------------------------------------------
# reading the tickets
def _configuration(base: Path) -> fc.DocsConfig:
    path = base / "framework.toml"
    if not path.exists():
        _LOGGER.info(f"no framework.toml under {base}: the default board paths apply")
        return fc.DocsConfig()
    try:
        config = fc.load_framework(path)
    except fc.ConfigError as e:
        raise BoardError(f"cannot read {path}: {e}") from e
    docs = config.docs
    if docs.board_sections != fc.DocsConfig().board_sections:
        _LOGGER.info(
            "board_sections is set in framework.toml; it applies to a hand-kept board only and is ignored here"
        )
    _LOGGER.info(f"read {path}: board directory {docs.board_dir}, page {docs.board}")
    return docs


def read_tickets(base: Path, docs: fc.DocsConfig) -> list[Rendered]:
    """Every ticket file under the board directory, parsed, with the problems the rules found; a file that is not a
    ticket file is left alone (the docs check's finding), and a ticket file that cannot be read stops the run."""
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
        try:
            text = (directory / name).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            raise BoardError(f"cannot read {directory / name}: {type(e).__name__}: {e}") from e
        rel = posixpath.join(docs.board_dir, name)
        ticket = cd.parse_ticket(rel, text)
        tickets.append(Rendered(ticket, tuple(cd.ticket_problems(ticket, set()))))
    _LOGGER.info(f"read {len(names)} entries in {directory}: {len(tickets)} ticket file(s)")
    if not tickets:
        raise BoardError(
            f"no ticket file under {docs.board_dir}: the board is hand-kept, and there is nothing to render"
        )
    return tickets


# -------------------------------------------------------------------------
# the page
def _plain(text: str) -> str:
    """``text`` with every control, format and line- or paragraph-separator character turned into a space, so a field
    cannot split a table row or reorder the text around it."""
    return "".join(" " if unicodedata.category(char) in ("Cc", "Cf", "Zl", "Zp") else char for char in text)


def _cell(text: str) -> str:
    """A field as a table cell: plain, pipes escaped, the markdown it carries (links, emphasis) kept."""
    return _plain(text).replace("|", "\\|").strip()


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
    members = [r for r in tickets if not r.problems and r.ticket.section == section]
    open_tickets = sorted((r for r in members if not r.ticket.done), key=lambda r: r.sort_key, reverse=True)
    done_tickets = sorted((r for r in members if r.ticket.done), key=lambda r: r.sort_key, reverse=True)
    return open_tickets + done_tickets


def render(tickets: list[Rendered], docs: fc.DocsConfig, artifacts: dict[str, list[str]] | None = None) -> str:
    """The page text for ``tickets``: the sections in order, the view by owner, each ticket's artifacts (``artifacts``:
    ticket id to the files naming it), then the unreadable tickets."""
    board_dir, page_dir = docs.board_dir, posixpath.dirname(docs.board)

    def rebase(text: str) -> str:
        return rebase_links(_cell(text), board_dir, page_dir)

    lines = [
        HEADER,
        "",
        "# The board",
        "",
        f"Rendered from the ticket files under `{board_dir}/` by `tools/render_board.py` (`make board`); not",
        "committed. A ticket is one file there: change the ticket, not this page. Open tickets first, newest first;",
        "done tickets struck.",
    ]
    for section in cd.BOARD_SECTIONS:
        lines += ["", cd.BOARD_HEADINGS[section], ""]
        members = _section_tickets(tickets, section)
        if not members:
            lines.append("None.")
            continue
        if section == "gate":
            lines += ["| Gate | Decider | State |", "| --- | --- | --- |"]
        elif section == "icebox":
            lines += ["| Idea | Owner | Cost | Verdict | State |", "| --- | --- | --- | --- | --- |"]
        else:
            lines += ["| Ticket | Owner | State |", "| --- | --- | --- |"]
        for r in members:
            ticket = r.ticket
            title = _title_link(r, page_dir)
            if ticket.done:
                title = f"~~{title}~~"
            state = rebase(ticket.state)
            if section == "gate":
                decider = _cell(ticket.lines.get("Decider", "")) or "the owner"
                lines.append(f"| {title} | {decider} | {state} |")
            elif section == "icebox":
                cost = rebase(ticket.lines.get("Cost", ""))
                verdict = rebase(ticket.lines.get("Verdict", ""))
                lines.append(f"| {title} | {_owner(ticket)} | {cost} | {verdict} | {state} |")
            else:
                lines.append(f"| {title} | {_owner(ticket)} | {state} |")
    lines += ["", "## By owner", ""]
    owners: dict[str, list[tuple[str, Rendered]]] = {}
    for r in tickets:
        ticket = r.ticket
        if r.problems or ticket.done or ticket.section == "icebox" or not ticket.owner.startswith("@"):
            continue
        owners.setdefault(ticket.owner.lower(), []).append((ticket.section, r))
    if not owners:
        lines.append("None.")
    for login in sorted(owners):
        newest = max((r for _, r in owners[login]), key=lambda r: r.sort_key)
        shown = newest.ticket.owner  # the newest ticket's spelling
        lines += [f"### {_cell(shown)}", ""]
        ordered = sorted(owners[login], key=lambda pair: (cd.BOARD_SECTIONS.index(pair[0]), pair[1].sort_key))
        for section, r in ordered:
            lines.append(f"- {cd.BOARD_HEADINGS[section][3:]}: {_title_link(r, page_dir)}: {rebase(r.ticket.state)}")
        lines.append("")
    lines += _artifact_lines(tickets, artifacts or {}, page_dir)
    unreadable = [r for r in tickets if r.problems]
    if unreadable:
        lines += ["## Unreadable tickets", ""]
        for r in sorted(unreadable, key=lambda r: r.ticket.rel):
            target = _href(r.ticket.rel, page_dir)
            lines.append(f"- [{posixpath.basename(r.ticket.rel)}]({target}): {'; '.join(_cell(p) for p in r.problems)}")
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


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


def _artifacts(base: Path) -> dict[str, list[str]]:
    """Each ticket id and the files naming it, read from the whole corpus as the docs check reads it."""
    try:
        ctx = cd.load_context(base)
    except fc.ConfigError as e:
        raise BoardError(f"cannot read the documents under {base}: {e}") from e
    if ctx.unreadable:  # a document left out would drop its ticket's artifacts from a page that looks complete
        rel, why = sorted(ctx.unreadable.items())[0]
        raise BoardError(f"cannot read {rel}: {why} ({len(ctx.unreadable)} unreadable; the docs check names each)")
    found = cd.ticket_artifacts(ctx)
    _LOGGER.info(f"read {len(ctx.files)} documents: {len(found)} ticket(s) named by a Board line")
    return found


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
        docs = _configuration(base)
        tickets = read_tickets(base, docs)
        text = render(tickets, docs, _artifacts(base))
        unreadable = [r for r in tickets if r.problems]
        findings = sys.stderr if args.show else sys.stdout  # --print's standard output is the page and nothing else
        for r in unreadable:
            for problem in r.problems:
                print(f"[board] {r.ticket.rel}: {problem}", file=findings)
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
            _LOGGER.info(f"wrote {docs.board}: {len(tickets)} ticket(s), {len(unreadable)} unreadable")
            print(f"board: wrote {docs.board} ({len(tickets)} tickets)")
        return 1 if unreadable else 0
    except BoardError as e:
        print(f"board: cannot run: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
