"""
Framework: documentation consistency checks, the mechanised half of the definition of done.
Package: tools/check_docs

Every check exists because a drift happened in one of the repositories the framework was extracted from: a renamed file
left links dangling, a document without a status read as live long after it was not, a journal entry was linked from
nowhere, a gate scanned zero files and passed. One check, one name; the names are the ones the definition of done
lists (``Docs/standards/definition-of-done.md``, "What the docs check catches") and a test compares the two.

Checks, in the order they run:

- **corpus**: at least one markdown file was scanned (every other check passes vacuously over nothing), and every
  file could be read; a markdown file is a name ending in ``.md`` in any case (``README.MD`` and ``a.b.Md`` are
  read, ``notes.md.txt`` is not)
- **control-char**: no invisible control character anywhere in a file, code included: a C0 control but tab and line
  feed, DEL, a C1 control, a bidirectional embedding, override or isolate, the line or paragraph separator, the
  zero-width space, or a byte-order mark after the start (invisible on the page; the trace of a shell that mangled a
  backslash, or a line that displays other than it reads)
- **conflict-marker**: no markdown file and no file git tracks holds a line git writes into a merge it could not
  finish (``<<<<<<<``, ``|||||||`` or ``>>>>>>>`` opening a line, alone or before a space, or ``=======`` alone on
  one), whatever the file's kind, code blocks included; git grep finds the tracked files to read (an untracked file
  such as a ``*.orig`` backup is not read, nor is LFS content, and a file with a NUL byte is binary and skipped), and a
  tracked file with a ``working-tree-encoding`` attribute is decoded from it and read (skipped when it is not in the
  working tree), and one in an encoding Python does not know is a finding; a file git grep names and the check cannot
  read is a finding, and a line from git grep it does not recognise stops the run (git runs untranslated, in the C
  locale); a ``=======`` that is a title's rule (directly under a line of text, as a markdown or
  reStructuredText heading's underline, or a reStructuredText over-and-under title's overline) is not a marker unless
  it is inside a conflict; a file whose ``conflict-marker-size`` attribute is any positive size other than 7 is read
  at that size, which is how a fixture opts out (a size below 7 is not searched for). Without git, the markdown files
  are read (#581)
- **links**: every relative markdown link, inline or reference-style, resolves to a file with that exact spelling (a
  case-insensitive disk says yes where Linux CI says no); code is skipped; a link may not climb above the root
- **fences**: a fenced code block that never closes (without this, the links and status checks go silently vacuous
  for the rest of that file)
- **status**: every document in a governed directory carries ``**Status:**`` in its first 12 lines and its first word
  is one of ``STATUS_WORDS`` (a closed set; ``Draft`` and ``Done`` are findings); a ``Superseded`` one says by what;
  a ``status_exempt`` entry that names no file is a finding, and one no check needs is a warning (below)
- **single-status**: a governed document declares its status once, because the check reads only the first 12 lines
  and a second declaration further down would hide
- **status-copy**: a status written beside a link to a governed document (after it, before it, or in a table cell) is
  the one on that document's own ``**Status:**`` line; a copy goes stale when the document moves; the journal and
  the per-login handoffs are exempt
- **journal-index**, **journal-day**: every ``YYYY-MM-DD-session-NN.md`` at the top of the journal directory is a row
  in the journal index (a ``YYYY-MM-DD-<login>-HHMM.md`` file needs none, and lives in its month folder ``YYYY-MM/``:
  one elsewhere, an old-form file in a month folder, a stray file there, or a month folder that is not a month is a
  finding); the day the handoff was last updated has a journal file of that date
  or later, and the day a per-login handoff was last updated has a new-form journal file of that login (any lane);
  a lane handoff's day has one of that lane (``**Lane:**``), unless the lane is retired or there is no roster
- **lane-handoff**: with ``checks.lane_rules_from`` a day and the journal module on, each live lane on a roster row
  with a new-form session file dated that day or later has its handoff ``<login>.<lane>.md``, dated on or after the
  lane's newest such file; so does the bare login, ``<login>.md``, when its row declares a lane, live or retired
- **journal-branch**: a branch whose commits change anything adds or edits a session file in those commits, so
  another session's file for the day does not stand in for it; a staged session file counts, so the commit that
  brings a late entry passes the hook; a branch only a bot wrote (``BOT_AUTHORS``) is exempt, and with no base, or
  before the first commit, it is silent
- **journal-author**: with a ``[[people]]`` roster, every new-form session file has a summary and every entry names
  its author, and every login named is on the roster; an entry is a ``###`` heading, so a ``##`` one is reported;
  from ``checks.lane_rules_from``'s day, a ``**Lane:**`` line is written once, names a lane, and is on its login's row
- **journal-intent**: with ``checks.journal_rules_from`` a day in ``framework.toml``, every new-form session
  file dated that day or later has the five intent lines in its header (``Building``, ``For and why``,
  ``Done means``, and a ``This session`` with its ``Outcome`` for each slice), filled and within the limit, and
  no outcome is left ``open`` once a later slice, or a later day's file of the same login and lane, has started;
  from that day an old-form file is ``journal-index``'s finding
- **adr-index**: every ``ADR-NNN-*.md`` or ``ADR-YYYY-MM-DD-<slug>.md`` is a row in the decisions index and every
  indexed one exists
- **adr-duplicate**: two ADR files with one ADR id (a number, or a date and slug); a dated name with an unreal day, no
  slug, or a slug that breaks the rule
- **board**: a hand-kept board exists and keeps its sections; a board in directory form (ticket files under
  ``board_dir``) has a title and the header lines its section needs on every ticket file, no header line below a
  ticket's body (nothing reads one there), nothing else in the directory, and no hand-kept page beside the tickets
- **landed-rows**: a landed ticket (a ticket file whose state starts with ``Landed``, or a struck-through row of a
  hand-kept board) names the pull request that landed it
- **board-state**: a ticket file's section agrees with its state: a landed ticket is in *Now*, a queued ticket is not,
  and an Icebox ticket never says it was pulled forward (a ticket is moved, not copied)
- **waits-on**: a ticket file's ``Waits on`` line links tickets on the board that are not done; a link to a done ticket
  means the wait is over and the ticket is decided again
- **ticket-ref**: a design, spec or plan names its ticket in a ``**Board:**`` header line, by the ticket's id (its file
  name) or ``none (reason)``; an ADR or a journal entry may, and is checked when it does
- **landed-docs**: a design, spec or plan whose tickets have all landed no longer says the work is open: its
  status is not ``Proposed``, its status paragraph holds none of ``OPEN_PHRASES`` and no branch after ``on``,
  and it has no unticked ``- [ ]`` item left without its ``(not done: reason)``
- **ticket-kept**: every ticket file on the base (the pull request's base in CI, the merge base with the default branch
  locally) is still in the tree under the same name; ``main`` reads the base with git, and says when there is none
- **ticket-status**, **ticket-depends**, **ticket-criteria**, **ticket-proof**, **ticket-question**, **ticket-log**,
  **ticket-parent**, **ticket-field** (the pipeline's best, ``Docs/plan/board/README.md``): a ticket's ``State`` opens
  with a ticket status that fits its section; its ``Depends on`` links tickets, forms no cycle and has landed before the
  work starts; a Landed ticket has no unticked acceptance criterion and names its ``Proof``; a ``Question`` names who
  answers, and a Blocked ticket asks one; an activity-log line on the base is never edited or removed (read with git,
  skipped with none); a child ticket lives in its parent's folder and links it back; a declared line
  (``[[ticket_field]]``, ``tools/ticket_schema.py``) holds its form and sections; from ``checks.lane_rules_from``'s day,
  a ticket's lane on the template's own ``Lane`` field is one of its owner's (a fork's own lane field off the row is a
  warning, ``lane_value_warnings``), and once a row declares a lane, a field named ``Lane`` without ``lane = true`` is a
  finding at ``framework.toml``. A ticket written before them, with
  none of the new lines, passes each but ``ticket-status``: from 0.18.0 its free-text ``State`` fails as a new one's
  does, and ``--ticket-status-list`` prints each such ticket, with the status it should open with
- **ticket-stopped**: with ``checks.stream_rules_from`` a day in ``framework.toml``, a ticket in flight (``IN_FLIGHT``)
  whose newest dated activity-log line is on or after it carries ``## Where it stopped`` before its log, with its
  ``Line``, ``Half-built`` and ``Next`` lines once each, in that order, filled, and ``Line`` in its form; a gate, a
  parent and a ticket with no dated log line are not held (``where_it_stopped`` reads the section)
- **deferral-ticket**: with ``checks.deferral_rules_from`` a day, a design, spec or plan (``terms_dirs``) git first
  added on that day or later, or has never seen, gives each top-level list item of a deferral section (a ``##`` or
  ``###`` heading that starts *Not in*, *Out of scope*, or *What ... does not do*) a link to a ticket file in
  ``board_dir`` or a forge issue (``/issues/<n>``), or the words ``No ticket:`` and a reason; such a section in
  prose, with no list, is reported once (#609). The day each document was added is read with git; without a work
  tree, a commit's history or git itself, it is skipped and says so
- **handoff**: the handoff exists, carries a real ``**Last updated:**`` date and is within ``handoff_max_lines``;
  a per-login handoff (``<handoff_people_dir>/<login>.md``, that person's session truth) is held to the same two rules,
  is named for a login that is on the roster when there is one, and nothing else lives in that directory but a lane
  handoff (``<login>.<lane>.md``), whose lane is on its login's row
- **adr-refs**: ADR relation headers (``Superseded by``/``Supersedes``, ``Extended by``/``Extends``) point both ways
- **glossary-row**, **terms**, **vocabulary**: every row of the glossary's retired table parses into one enforceable
  term, and a live term has one row (a second sense is told apart in parentheses after the term); every design, spec
  and plan carries a *Terms introduced* section whose terms have glossary rows; a retired term is used only on a line
  that names its replacement
- **orphan**: every governed document is linked from another document (an extension beside its base is reached
  through the base, as a session file is through the index)
- **extension-base**: a governed ``<name>-project.md`` has its base ``<name>.md`` beside it; the journal, the board
  and the per-login handoff directories are not read (there a name is a session, a ticket or a login)
- **nested-instructions**: no instruction file below the repository root (``instructions_allow`` for a deliberate one)

Where the checks look and what they leave alone is the ``[docs]`` table of ``framework.toml`` (see
``framework_config.DocsConfig``); the status words are not configurable, on purpose.

**The exemption list is read both ways.** ``status_exempt`` takes a document out of ``status`` and
``single-status``. An entry whose file is not in the corpus is a ``status`` finding, as ``terms_grandfathered``'s
is a ``terms`` one. An entry whose document no check would refuse is printed as a warning and does not fail the
run: while it stays, the document can lose its status line again with no finding. ``--exempt-report`` prints what
each entry holds back, grouped by reason, changes nothing and exits 0. The entry the framework's default supplies
is in the report and is never a finding or a warning: the repository did not write it.

**A session past midnight UTC is a warning** (``journal-midnight``, #315; ``journal_midnight``). Each of the branch's
own commits (the base to ``HEAD``, merges left out) that adds a ``###`` section to a session file dated before the
commit's committer day in UTC is printed as a warning, and the run's verdict does not change: the session went on past
midnight UTC and kept writing to the day before's file. Only a new section counts: the ``Continued in:`` line, a fix
inside a section, a reworded heading, a heading in fenced code or an HTML comment, and a file moved within the journal
folder with its lines largely unchanged do not. With no base, or a git that fails, one line says it could not tell; a
record it cannot read (a date no clock holds) is counted in one line, and never a crash.

**What counts as a link, and what does not.** Markdown is not regular, so this reads the shapes documents actually use
and says which it skips. Read: inline links and images (the destination may hold balanced parentheses, a ``<...>``
form, a ``?query`` and a ``#fragment``, and is percent-decoded), reference definitions (not footnotes), a leading
``/`` meaning the repository root. Skipped: fenced code (any indentation, in a block quote too), inline code spans and
HTML comments (they may span lines; an unclosed ``<!--`` is plain text), URLs (``scheme:`` of two or more letters,
or ``//``). Also read: ``href=`` and ``src=`` attributes, and a link whose text wraps across the lines of a paragraph.
**Not handled**, each a false positive or negative a person can avoid with a fence, the angle form or a one-line link:
an indented (four-space) code block outside a list, and a heading indented four spaces, which both read as prose; a code
span split across lines; a destination holding ``[`` or ``]`` outside the ``<...>`` form; a destination that wraps.

Run standalone (exit code 0 clean, 1 findings, 2 the configuration or the arguments are unusable)::

    uv run python tools/check_docs.py [-v] [root]
    uv run python tools/check_docs.py --ticket-status-list [root]   # each free-text State; no verdict, exit 0

``-v`` logs what the run read and decided (the root, whether ``framework.toml`` was found, the modules in force, the
file count and the findings per check) to standard error. ``tests/test_check_docs.py`` proves each check can fail, on
a fixture broken in exactly its rule.
"""

from __future__ import annotations

import bisect
import codecs
import logging as _logging
import os
import posixpath
import re
import stat
import subprocess
import sys
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from functools import cached_property
from pathlib import Path
from urllib.parse import unquote

import framework_config as fc
import log_setup
import ticket_schema as ts

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.check_docs"
__version__ = "0.14.0"
__updated__ = "2026-12-18"
_LOGGER = _logging.getLogger(_MODULE_NAME)

#: The closed set of document statuses. A reader must be able to tell a decision from a hypothesis and a live document
#: from a stale one, and a free-form word (``Adopted``, ``Draft``, ``Done``) is a third thing nobody can query.
STATUS_WORDS = ("Proposed", "Accepted", "Living", "Superseded", "Abandoned")
STATUS_WINDOW = 12
#: Directories no configuration can put back in the corpus: other checkouts and installed packages.
ALWAYS_EXCLUDED = (".git", ".venv", "node_modules", "__pycache__")
DERIVED_INDEX = "INDEX.md"  # in the journal directory: exactly this path is skipped, and not configurable
#: A destination longer than this is not a link; it also bounds the work done per link-looking run of characters.
_MAX_DESTINATION = 2000

#: A fence opens with three or more backticks or tildes at any indentation (a fence inside a list item is indented).
_FENCE_RE = re.compile(r"^(`{3,}|~{3,})(.*)$")  # applied after the block-quote prefix and indentation are removed
_QUOTE_PREFIX_RE = re.compile(r"^[ \t]*(?:>[ \t]?)*")
#: ``\[`` and ``\]`` are text, not link syntax; blanked (to two spaces) before links are read, wherever they sit.
_ESCAPED_BRACKET_RE = re.compile(r"\\[\[\]]")
#: A reference definition ``[label]: destination "title"``: nothing else may follow the destination, so
#: ``[Note]: this is important`` is prose; ``[^1]: text`` is a footnote, not a link.
_REFDEF_RE = re.compile(
    r"^ {0,3}\[(?!\^)(?P<label>[^\]]{1,999})\]:[ \t]*(?P<dest><[^>]*>|\S+)"
    r"(?:[ \t]+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?[ \t]*$"
)
#: A full or collapsed reference link, ``[text][label]`` or ``[label][]``.
_REF_LINK_RE = re.compile(r"\[(?P<text>[^\]]+)\]\[(?P<label>[^\]]*)\]")
#: ``href="..."`` and ``src='...'`` in inline HTML.
_HTML_ATTR_RE = re.compile(r"\b(?:href|src)[ \t]*=[ \t]*(?:\"([^\"]*)\"|'([^']*)')", re.IGNORECASE)
#: ``**Status:** word`` or ``**Status**: word``, optionally in a block quote or indented.
_STATUS_LINE_RE = re.compile(r"^[ \t]*(?:>[ \t]*)*\*\*Status(?::\*\*|\*\*:)[ \t]*(.*)$")
_LAST_UPDATED_RE = re.compile(r"^[ \t]*(?:>[ \t]*)*\*\*Last updated(?::\*\*|\*\*:)[ \t]*(\S*)", re.MULTILINE)
_SESSION_FILE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}-session-[0-9]{2}\.md\Z")  # ASCII digits, no trailing newline
# the new form: a login (1 to 39 letters, digits and single hyphens), then the session's start, HHMM, in UTC
NEW_SESSION_RE = re.compile(
    rf"[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}-(?P<login>{fc.LOGIN_PATTERN})-(?P<hhmm>[0-9]{{4}})\.md\Z"
)
_DATED_RE = re.compile(r"^([0-9]{4}-[0-9]{2}-[0-9]{2})-")
#: A month folder of the journal, ``YYYY-MM``; whether the month is real is the check's to say.
MONTH_DIR_RE = re.compile(r"[0-9]{4}-[0-9]{2}\Z")
#: An extension's file name: its base's name and ``-project`` (``python-project.md`` extends ``python.md``).
_EXTENSION_RE = re.compile(r"(?P<base>.+)-project\.md\Z")
#: A per-login handoff's file name: a login and ``.md``, nothing else (no README: ``readme`` is a login GitHub permits).
_LOGIN_FILE_RE = re.compile(rf"(?P<login>{fc.LOGIN_PATTERN})\.md\Z")
#: A lane handoff's file name: a login, a dot, a lane and ``.md`` (``people/<login>.<lane>.md``).
_LANE_FILE_RE = re.compile(rf"(?P<login>{fc.LOGIN_PATTERN})\.(?P<lane>{fc.LANE_PATTERN})\.md\Z")
#: Names Windows reserves as file stems, any case: a checkout there could not hold such a file.
_WINDOWS_RESERVED = frozenset(
    {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
)
_ADR_FILE_RE = re.compile(r"^adr-\d+", re.IGNORECASE)
#: The dated ADR form, ``ADR-YYYY-MM-DD-<slug>.md``: read before the numbered one, which its digits also match.
_ADR_DATED_RE = re.compile(r"^adr-([0-9]{4}-[0-9]{2}-[0-9]{2})(?:-(.*))?\.md\Z", re.IGNORECASE)
_ADR_NUMBER_RE = re.compile(r"^adr-([0-9]+)", re.IGNORECASE)
# A dated ADR's slug: lowercase letters, digits and single hyphens. Both ADR patterns run on a file name, which the
# operating system bounds (255 bytes), not on a line of text; neither can backtrack quadratically (disjoint pieces).
_SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_URL_RE = re.compile(r"^(?://|[A-Za-z][A-Za-z0-9+-]+:)")  # a scheme has two or more letters and no dot: not "a.md:3"
#: ``/pull/N`` or a bare ``#N`` that is not an anchor, an entity or a colour (the character before is not a word,
#: slash, dot or ampersand; the one after is not a word character or hyphen; at most five digits, so a six-digit hex
#: colour is not one).
_PR_REF_RE = re.compile(r"/pull/\d+|(?<![\w/.#&-])#\d{1,5}(?![\w-])|\bPRs?[ \t]*#\d{1,5}(?![\w-])")
_TERMS_HEADING_RE = re.compile(r"##[ \t]+Terms introduced[ \t]*#*", re.IGNORECASE)  # matched against a whole line
_NONE_RE = re.compile(r"none\b", re.IGNORECASE)  # the section's first words; anything may follow
_BOLD_RE = re.compile(r"\*\*([^*\n]+)\*\*")
#: A term in a glossary row's first cell and the sense it may give in parentheses after it: ``**Gate** (board)``.
_TERM_SENSE_RE = re.compile(r"\*\*([^*\n]+)\*\*(?:[ \t]*\(([^()\n]*)\))?")
#: ``**Superseded by:** [ADR-002](ADR-002-x.md)`` and its three siblings, optionally in a block quote.
_ADR_REF_RE = re.compile(
    r"^[ \t]*(?:>[ \t]*)*(?:[-*+][ \t]+)?\*\*(Superseded by|Supersedes|Extended by|Extends)(?::\*\*|\*\*:)(.*)$",
    re.IGNORECASE,
)
_ADR_INVERSE = {
    "Superseded by": "Supersedes",
    "Supersedes": "Superseded by",
    "Extended by": "Extends",
    "Extends": "Extended by",
}
_ADR_KIND = {kind.lower(): kind for kind in _ADR_INVERSE}  # the header's spelling, any case, to the canonical one
_INSTRUCTION_NAMES = ("CLAUDE.md", "CLAUDE.local.md", "GEMINI.md", "AGENTS.md")
#: A struck ticket may say it closed without a pull request, and must then give some reason after the words.
_NO_PR_RE = re.compile(r"\bno pull request\b\W*\w", re.IGNORECASE)
#: The board section whose tickets close by a person's decision, not by a pull request.
_DECISION_SECTION = "## Gates"
#: The first line of a rendered board page: a page without it beside ticket files is a hand-kept page, a second tracker.
BOARD_HEADER = "<!-- generated by tools/render_board.py; not committed; do not edit -->"
#: A ticket file's sections, in the page's order, and the heading each renders under (fixed in directory form).
BOARD_SECTIONS = ("gate", "now", "next", "blocked", "icebox")
BOARD_HEADINGS = {
    "gate": "## Gates",
    "now": "## Now",
    "next": "## Next",
    "blocked": "## Blocked",
    "icebox": "## Icebox",
}
#: ``YYYY-MM-DD-<slug>.md``: the day the ticket was written and a slug of lowercase letters, digits and single hyphens.
_TICKET_FILE_RE = re.compile(r"(?P<day>[0-9]{4}-[0-9]{2}-[0-9]{2})-(?P<slug>[a-z0-9]+(?:-[a-z0-9]+)*)\.md\Z")
TICKET_SLUG_MAX = 60
#: ``**Name:** value`` in a ticket file's header, the colon inside or outside the bold.
_TICKET_LINE_RE = re.compile(r"^\*\*(?P<name>[A-Za-z][A-Za-z ]*?)(?::\*\*|\*\*:)[ \t]*(?P<value>.*)$")
#: The lines the pipeline's best added (the design *Tickets take the pipeline's best*, 1): optional on every section but
#: a gate. A ticket that carries one of them, or one of ``NEW_TICKET_HEADINGS``, is written in the new form, and the
#: rules that read a missing line (``ticket-proof``, ``ticket-question``) hold it.
NEW_TICKET_NAMES = ("Kind", "Parent", "Depends on", "Pull request", "Proof", "Rules", "Tests", "Question")
TICKET_NAMES = (
    "Section",
    "Owner",
    "State",
    "Decider",
    "Cost",
    "Verdict",
    "Raised",
    "Waits on",
    "Was owned by",
    *NEW_TICKET_NAMES,
)
#: The body sections a ticket may carry: its checklist (``ticket-criteria``), where its work stopped
#: (``ticket-stopped``), and its history (``ticket-log``).
CRITERIA_HEADING = "## Acceptance criteria"
WHERE_HEADING = "## Where it stopped"
LOG_HEADING = "## Activity log"
NEW_TICKET_HEADINGS = (CRITERIA_HEADING, WHERE_HEADING, LOG_HEADING)
#: Which lines each section requires, allows, and refuses. A ticket pulled forward from the Icebox is moved, not copied,
#: so it keeps its ``Verdict``; a ``Waits on`` line is decided before a ticket reaches *Now*.
_TICKET_REQUIRED = {
    "gate": ("Section", "Owner", "State"),
    "now": ("Section", "Owner", "State"),
    "next": ("Section", "Owner", "State"),
    "blocked": ("Section", "Owner", "State"),
    "icebox": ("Section", "Owner", "State", "Cost", "Verdict", "Raised"),
}
_TICKET_ALLOWED = {
    "gate": ("Decider", "Raised", "Was owned by"),
    "now": ("Cost", "Verdict", "Raised", "Was owned by", *NEW_TICKET_NAMES),
    "next": ("Cost", "Verdict", "Raised", "Waits on", "Was owned by", *NEW_TICKET_NAMES),
    "blocked": ("Cost", "Verdict", "Raised", "Waits on", "Was owned by", *NEW_TICKET_NAMES),
    "icebox": ("Waits on", "Was owned by", *NEW_TICKET_NAMES),
}
#: The ticket statuses (1.1): the word a ``State`` opens with, and the sections each fits. A gate closes by a decision
#: and is outside the list (``ticket-status`` does not read a gate); ``Landed``'s section is ``board-state``'s finding.
TICKET_STATUSES = {
    "Draft": ("next", "icebox"),
    "Ready": ("next", "now"),
    "In progress": ("now",),
    "In review": ("now",),
    "Changes requested": ("now",),
    "Blocked": ("blocked",),
    "Landed": ("now",),
    "Closed": BOARD_SECTIONS,
    "Dropped": BOARD_SECTIONS,
}
_STATUS_RE = re.compile(
    r"^(?P<word>" + "|".join(word.replace(" ", r"[ \t]+") for word in TICKET_STATUSES) + r")(?![\w-])", re.IGNORECASE
)
#: The statuses of work that has started and is not done: a ticket in one of them has its dependencies landed.
STARTED_STATUSES = ("In progress", "In review", "Changes requested")
#: A ticket in flight: one whose work has started and is not done, which carries its *Where it stopped*.
IN_FLIGHT = ("In progress", "Changes requested", "In review", "Blocked")
#: The status a free-text ``State`` is told to open with, by section.
_STATUS_FOR_SECTION = {"now": "In progress", "next": "Ready", "blocked": "Blocked", "icebox": "Draft"}
#: The first word of a state, for ``board-state``: the section a ticket with that state belongs in, or must leave.
_STATE_WORD_RE = re.compile(r"^(?P<word>landed|queued|pulled forward)\b", re.IGNORECASE)
#: A done word, capitalised, opening a later clause of a state: it reads as the state, and is not one.
_LATE_DONE_RE = re.compile(r"[;.,:]\s+(?P<word>Landed|Closed|Dropped)\b")
#: A cost: a number or a range (digits, a decimal, ½ ¼ ¾, ``1 to 2``) and a unit, then optionally an explanation.
_COST_RE = re.compile(
    r"^(?:[0-9]+(?:\.[0-9]+)?|[½¼¾])(?:\s+to\s+(?:[0-9]+(?:\.[0-9]+)?|[½¼¾]))?\s+(?:h|d|w|hours?|days?|weeks?)"
    r"(?:\s*[:,(].*)?$"
)
#: A cost no one can give yet: ``unsized:`` and the reason, which may not be empty (#100).
_UNSIZED_RE = re.compile(r"^unsized:\s*\S")
_RAISED_LINK_RE = re.compile(r"^\[[^\]]+\]\([^)]+\)")
_RAISED_UNRECORDED_RE = re.compile(r"^unrecorded \(converted ([0-9]{4}-[0-9]{2}-[0-9]{2})\)$")
_DONE_RE = re.compile(r"^(?:landed|closed|dropped)\b", re.IGNORECASE)
_LOGIN_AT_RE = re.compile(rf"^@(?P<login>{fc.LOGIN_PATTERN})\Z")


@dataclass(frozen=True)
class Finding:
    """One documentation inconsistency."""

    check: str
    location: str
    detail: str

    def __str__(self) -> str:
        return f"[{self.check}] {self.location}: {self.detail}"


@dataclass(frozen=True)
class Context:
    """The corpus a run reads: the root, the ``[docs]`` configuration and every markdown file's text, read once."""

    root: Path
    docs: fc.DocsConfig
    handoff_max_lines: int
    modules: Mapping[str, str]
    files: tuple[str, ...]  # readable files, repository-relative POSIX paths, sorted
    texts: Mapping[str, str]  # path -> text with any byte-order mark removed
    unreadable: Mapping[str, str] = field(default_factory=dict)  # path -> why it could not be read
    instructions: tuple[str, ...] = ()  # instruction files below the root, found by their own walk
    people: tuple[fc.Person, ...] = ()  # the roster: empty means authorship is not checked
    base_tickets: frozenset[str] | None = None  # the ticket ids on the base; None: no base, ticket-kept is skipped
    #: The paths this branch's commits change against the base, and who wrote them; ``None``: not known, so
    #: ``journal-branch`` is silent.
    branch_changed: frozenset[str] | None = None
    branch_authors: frozenset[str] = frozenset()
    branch_staged: frozenset[str] = frozenset()  # the paths in the index: the commit being made
    #: What the modules declare for tickets, the declarations of modules that are off already left out.
    schema: ts.TicketSchema = ts.TicketSchema()
    #: Each ticket file's activity-log lines on the base, by path (a ticket with no log there is absent); ``None``: no
    #: base was read, so ``ticket-log`` is skipped.
    base_logs: Mapping[str, tuple[str, ...]] | None = None
    #: ``checks.journal_rules_from`` as ``framework.toml`` has it: a day, ``off``, or ``None`` (no key).
    journal_rules_from: str | None = None
    #: ``checks.stream_rules_from`` as ``framework.toml`` has it: a day, ``off``, or ``None`` (no key).
    stream_rules_from: str | None = None
    #: The tracked files in which git grep found a candidate line (``marker_candidates``), which ``conflict-marker``
    #: reads beside the markdown corpus; ``None``: git gave no answer, so it reads the markdown files only.
    marker_matched: tuple[str, ...] | None = None
    #: A file's ``conflict-marker-size`` where git's attributes give it one other than 7 (``marker_sizes``).
    marker_sizes: Mapping[str, int] = field(default_factory=dict)
    #: A tracked file's ``working-tree-encoding`` where git's attributes give it one (``marker_encodings``): its
    #: working-tree copy is in that encoding, which ``conflict-marker`` decodes, since git grep cannot see into it.
    marker_encodings: Mapping[str, str] = field(default_factory=dict)
    #: ``checks.lane_rules_from`` as ``framework.toml`` has it: a day, ``off``, or ``None`` (no key).
    lane_rules_from: str | None = None
    #: ``checks.deferral_rules_from`` as ``framework.toml`` has it: a day, ``off``, or ``None`` (no key).
    deferral_rules_from: str | None = None
    #: The UTC day git first added each design, spec and plan (``read_added_days``), by path; a document absent from
    #: it has never been committed, so it is new. ``None``: git was not read, or gave no answer, so
    #: ``deferral-ticket`` is skipped; ``main`` reads it, so a context built another way holds nothing.
    added_days: Mapping[str, str] | None = None
    _listings: dict[str, frozenset[str]] = field(default_factory=dict, compare=False, repr=False)

    def text(self, rel: str) -> str:
        return self.texts.get(rel, "")

    def has(self, rel: str) -> bool:
        """The file exists in the corpus, readable or not (an unreadable one is the ``corpus`` check's finding)."""
        return rel in self.texts or rel in self.unreadable

    def module_on(self, name: str) -> bool:
        return self.modules.get(name) == "on"

    @property
    def journal_rules_day(self) -> str | None:
        """The day from which a session file is held to the new name form and the intent lines, as
        ``YYYY-MM-DD`` (days in that form compare as text); ``None`` when the rules are silent: no key, ``off``,
        or the journal module off."""
        day = self.journal_rules_from
        if day is None or day == fc.JOURNAL_RULES_OFF or not self.module_on("journal"):
            return None
        return day

    @property
    def stream_rules_day(self) -> str | None:
        """The day from which ``ticket-stopped`` holds a ticket in flight, as ``YYYY-MM-DD``; ``None`` when it is
        silent: no key, or ``off``. No module condition: the board is the core's."""
        day = self.stream_rules_from
        return None if day is None or day == fc.STREAM_RULES_OFF else day

    @property
    def lane_rules_day(self) -> str | None:
        """The day from which ``lane-handoff`` holds a lane's handoff and ``journal-author`` reads the ``Lane`` line,
        as ``YYYY-MM-DD``; ``None`` when they are silent: no key, ``off``, or the journal module off (every rule it
        gates reads the journal)."""
        day = self.lane_rules_from
        if day is None or day == fc.LANE_RULES_OFF or not self.module_on("journal"):
            return None
        return day

    @property
    def deferral_rules_day(self) -> str | None:
        """The day from which ``deferral-ticket`` holds a design, spec or plan, as ``YYYY-MM-DD``; ``None`` when it
        is silent: no key, or ``off``. No module condition: designs, specs and plans are the core's."""
        day = self.deferral_rules_from
        return None if day is None or day == fc.DEFERRAL_RULES_OFF else day

    @cached_property
    def board_is_directory(self) -> bool:
        """The board is a directory of ticket files (at least one exists under ``board_dir``): the page is rendered, a
        link to it resolves unrendered, and the ticket rules apply. Decided once per run from the corpus."""
        return board_in_directory_form(self.files, self.docs)

    @cached_property
    def ticket_paths(self) -> tuple[str, ...]:
        """The ticket files of the corpus, children included (``ticket_files``), decided once per run."""
        return tuple(_ticket_paths(self))

    def listing(self, directory: Path) -> frozenset[str]:
        """The names in a directory, cached for the run (case-exact link resolution asks the same ones often)."""
        key = str(directory)
        if key not in self._listings:
            try:
                self._listings[key] = frozenset(entry.name for entry in directory.iterdir())
            except OSError:
                self._listings[key] = frozenset()
        return self._listings[key]


# -------------------------------------------------------------------------
# reading the corpus
def _walk_error_recorder(root: Path, errors: dict[str, str] | None) -> Callable[[OSError], None]:
    """The ``onerror`` for ``os.walk``: a directory that cannot be listed goes into ``errors`` (relative path to
    reason), where the ``corpus`` check reports it, instead of being skipped in silence."""

    def record(error: OSError) -> None:
        if errors is not None:
            where = str(error.filename)
            try:
                where = Path(where).relative_to(root).as_posix()
            except ValueError:
                pass
            errors[where] = f"{type(error).__name__}: {error}"

    return record


def markdown_paths(root: Path, exclude_parts: tuple[str, ...], errors: dict[str, str] | None = None) -> list[str]:
    """Every markdown file under ``root`` outside the excluded directories, as sorted relative POSIX paths. A markdown
    file is a name ending in ``.md`` in any case: ``README.MD`` is one, since a document the walk passed over would be
    governed by nothing.

    Excluded directories (the configured names and ``ALWAYS_EXCLUDED``, matched by name at any depth) are pruned while
    walking, not filtered afterwards: a virtual environment or a vendored tree can hold tens of thousands of files and
    the walk would otherwise visit them all. A directory that cannot be listed is recorded in ``errors`` (path to
    reason) instead of being skipped in silence: a scan that quietly missed a folder is the vacuous pass again.
    """
    skip = set(exclude_parts) | set(ALWAYS_EXCLUDED)

    found: list[str] = []
    for current, dirs, names in os.walk(root, onerror=_walk_error_recorder(root, errors)):
        dirs[:] = sorted(d for d in dirs if d not in skip)
        base = Path(current)
        found += [(base / name).relative_to(root).as_posix() for name in names if name.lower().endswith(".md")]
    return sorted(found)


def instruction_paths(root: Path, errors: dict[str, str] | None = None) -> tuple[str, ...]:
    """Every instruction file (``CLAUDE.md`` and its siblings) below the root, as sorted relative POSIX paths.

    This walk is **not** the documents' walk: ``exclude_parts`` keeps frozen spikes and scratch folders out of the
    consistency checks, but a harness started inside one still loads the instruction file there, and a vendored copy is
    the very case this exists for. Only what is not this repository's own content is skipped: ``ALWAYS_EXCLUDED``, a
    ``.worktrees`` folder and ``.claude/worktrees`` (each is another full checkout, root files and all). A
    directory that cannot be listed is recorded in ``errors``, as the documents' walk does: an incomplete scan of
    exactly the folders this exists to cover must not read as clean.
    """
    names = {name.lower() for name in _INSTRUCTION_NAMES}
    skip = set(ALWAYS_EXCLUDED) | {".worktrees"}
    found: list[str] = []
    for current, dirs, files in os.walk(root, onerror=_walk_error_recorder(root, errors)):
        here = Path(current)
        dirs[:] = sorted(d for d in dirs if d not in skip and not (here.name == ".claude" and d == "worktrees"))
        if here != root:
            found += [(here / name).relative_to(root).as_posix() for name in files if name.lower() in names]
    return tuple(sorted(found))


def load_context(root: Path) -> Context:
    """Read ``framework.toml`` under ``root`` (defaults if it has none) and every markdown file.

    Raises ``ConfigError`` when ``framework.toml`` is invalid.
    """
    root = Path(root)
    config_path = root / "framework.toml"
    if config_path.exists():
        config = fc.load_framework(config_path)
        docs, limit, modules, people = config.docs, config.handoff_max_lines, config.modules, config.people
        rules_from, stream_from = config.journal_rules_from, config.stream_rules_from
        lane_from, deferral_from = config.lane_rules_from, config.deferral_rules_from
        if rules_from is None:
            rules = "no journal rules day"
        else:
            rules = "journal rules off" if rules_from == fc.JOURNAL_RULES_OFF else f"journal rules from {rules_from}"
        _LOGGER.info(
            f"read {config_path}: handoff limit {limit}, journal {modules['journal']}, {rules}, "
            f"stream rules {stream_from or 'none'}, lane rules {lane_from or 'none'}, "
            f"{len(people)} on the roster"
        )
    else:
        docs, limit, modules = fc.DocsConfig(), fc.DEFAULT_HANDOFF_MAX_LINES, {"core": "on", "journal": "on"}
        people, rules_from, stream_from, lane_from, deferral_from = (), None, None, None, None
        _LOGGER.info(f"no framework.toml under {root}: the framework's defaults apply (handoff limit {limit})")
    texts: dict[str, str] = {}
    unreadable: dict[str, str] = {}
    derived = posixpath.join(docs.journal_dir, DERIVED_INDEX)  # rendered, git-ignored, never read: it cannot drift
    paths = [rel for rel in markdown_paths(root, docs.exclude_parts, unreadable) if rel != derived]
    if board_in_directory_form(paths, docs):  # then the board page is rendered too, and skipped the same way
        paths = [rel for rel in paths if rel != docs.board]
    instructions = instruction_paths(root, unreadable)
    for where in unreadable:
        _LOGGER.warning(f"skipped {where}: it could not be listed; the corpus check reports it")
    for rel in paths:
        try:
            texts[rel] = (root / rel).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            unreadable[rel] = f"{type(e).__name__}: {e}"
            _LOGGER.warning(f"skipped {rel}: it could not be read ({type(e).__name__}); the corpus check reports it")
    excluded = ", ".join((*docs.exclude_parts, *ALWAYS_EXCLUDED, derived))
    _LOGGER.info(f"read {len(texts)} markdown file(s) under {root}, excluding {excluded}")
    schema = load_ticket_schema(config_path, modules, people)
    return Context(
        root,
        docs,
        limit,
        modules,
        tuple(texts),
        texts,
        unreadable,
        instructions,
        people,
        schema=schema,
        journal_rules_from=rules_from,
        stream_rules_from=stream_from,
        lane_rules_from=lane_from,
        deferral_rules_from=deferral_from,
    )


def load_ticket_schema(config_path: Path, modules: Mapping[str, str], people: Sequence[fc.Person]) -> ts.TicketSchema:
    """The ticket declarations of the ``framework.toml`` at ``config_path`` that apply under ``modules``
    (``TicketSchema.active``), with the template's ``Lane`` field when ``people`` declares a lane and nothing else
    holds one (``ticket_schema.with_core_lane``); none when there is no file. Raises ``ConfigError``."""
    schema = ts.load_schema(config_path, reserved=TICKET_NAMES, sections=BOARD_SECTIONS).active(modules)
    return ts.with_core_lane(schema, people)


# -------------------------------------------------------------------------
# markdown helpers
def split_lines(text: str) -> list[str]:
    """The lines of ``text`` split on ``\\n``, ``\\r\\n`` and ``\\r`` only (``str.splitlines`` also splits on U+2028,
    form feed and others, which a document may legitimately contain and which would inflate a line count)."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def prose_lines(text: str) -> tuple[list[tuple[int, str]], int | None]:
    """The lines of a markdown document outside fenced code blocks, with their 1-based numbers, and the line a fence
    that never closed was opened on (``None`` when every fence closes).

    Line-oriented, as CommonMark reads fences: one opens with three or more backticks or tildes (at any indentation,
    after any block-quote markers; a backtick fence's opening line holds no further backtick, so an inline
    ```code``` span is not a fence) and closes with a fence of the same character at least as long and nothing else on
    the line; a fence of the other character inside stays code. An unclosed fence's lines are kept as prose so every
    check stays live for the rest of the file and ``check_fences`` can report the fence.
    """
    out: list[tuple[int, str]] = []
    held: list[tuple[int, str]] = []
    fence_char, fence_len, opened_at = "", 0, None
    for number, line in enumerate(split_lines(text), start=1):
        quote = _QUOTE_PREFIX_RE.match(line)
        inner = line[quote.end() :] if quote else line
        m = _FENCE_RE.match(inner)
        if not fence_char:
            if m and (m.group(1)[0] == "~" or "`" not in m.group(2)):
                fence_char, fence_len, opened_at = m.group(1)[0], len(m.group(1)), number
                held = []
                continue
            out.append((number, line))
        elif m and m.group(1)[0] == fence_char and len(m.group(1)) >= fence_len and not m.group(2).strip():
            fence_char = ""
        else:
            held.append((number, line))
    if fence_char:
        out.extend(held)
    return _without_comments(out), (opened_at if fence_char else None)


def prose(text: str) -> str:
    """The prose of a markdown document, fenced code and HTML comments removed; see ``prose_lines``."""
    return "\n".join(line for _, line in prose_lines(text)[0])


def _blank_comments(text: str) -> str:
    """``text`` with every HTML comment replaced by spaces (newlines kept, so line structure survives).

    A ``<!--`` inside an inline code span does not open a comment, and one that never closes is plain text: the
    first version let a document that merely mentioned the marker hide everything after it from the link check.
    """
    shadow = "\n".join(_blank_code_spans(line) for line in text.split("\n"))  # same length as text
    parts: list[str] = []
    i = 0
    while True:
        start = shadow.find("<!--", i)
        stop = shadow.find("-->", start + 4) if start >= 0 else -1
        if stop < 0:
            parts.append(text[i:])
            return "".join(parts)
        parts.append(text[i:start])
        parts.append(re.sub(r"[^\n]", " ", text[start : stop + 3]))
        i = stop + 3


def _without_comments(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """``lines`` with HTML comments blanked, keeping the line numbers (a comment may span lines)."""
    if not lines:
        return []
    blanked = _blank_comments("\n".join(line for _, line in lines)).split("\n")
    return [(number, text) for (number, _), text in zip(lines, blanked, strict=True)]


def _blank_code_spans(line: str) -> str:
    """``line`` with inline code spans (a backtick run to the next run of the same length) replaced by spaces.

    Linear: the next run of each length is found in one backwards pass, so a line of many backticks costs no more
    than a line of few.
    """
    runs = [(m.start(), m.end()) for m in re.finditer(r"`+", line)]
    if not runs:
        return line
    following: list[int | None] = [None] * len(runs)
    last_of_length: dict[int, int] = {}
    for index in range(len(runs) - 1, -1, -1):
        length = runs[index][1] - runs[index][0]
        following[index] = last_of_length.get(length)
        last_of_length[length] = index
    chars = list(line)
    index = 0
    while index < len(runs):
        closer = following[index]
        if closer is None:
            index += 1
            continue
        for position in range(runs[index][0], runs[closer][1]):
            chars[position] = " "
        index = closer + 1
    return "".join(chars)


def _destination_at(line: str, start: int) -> str | None:
    """The link destination that starts at ``start`` (just after ``](``), or ``None`` if there is none.

    It ends at whitespace, at a ``[`` or ``]``, or at the ``)`` that balances the opening one; the angle form
    ``<...>`` may hold anything but ``>``. Both stop before the next ``]`` or within ``_MAX_DESTINATION`` characters,
    so the work over a whole line is linear.
    """
    size = len(line)
    while start < size and line[start] in " \t":
        start += 1
    if start < size and line[start] == "<":
        stop = line.find(">", start + 1, start + 2 + _MAX_DESTINATION)  # bounded: linear on a hostile line
        return line[start + 1 : stop] if stop > 0 else None
    depth, stop = 0, start
    while stop < size and stop - start <= _MAX_DESTINATION:
        char = line[stop]
        if char in " \t[]":
            break
        if char == "(":
            depth += 1
        elif char == ")":
            if depth == 0:
                break
            depth -= 1
        stop += 1
    return line[start:stop] if stop > start else None


def _destinations(line: str, open_before: int = 0) -> tuple[list[str], int]:
    """The link destinations on one line, and the number of ``[`` still open at its end.

    A destination is whatever follows a ``](`` whose ``]`` closes a ``[`` that is open: opened earlier on this line,
    or ``open_before`` of them left open on earlier lines of the paragraph (link text that wraps). The brackets are
    matched in order, so a badge (``[![alt](img)](target)``) yields both its image and its target, and
    ``text](x.md)`` with no opener, or an opener the caller blanked as escaped (``\\[``, ``\\]``), yields nothing.
    """
    found: list[str] = []
    depth = open_before
    for bracket in re.finditer(r"[\[\]]", line):
        if bracket.group() == "[":
            depth += 1
            continue
        if depth > 0 and line.startswith("(", bracket.end()):
            destination = _destination_at(line, bracket.end() + 1)
            if destination is not None:
                found.append(destination)
        depth = max(0, depth - 1)
    return found, depth


def link_targets(text: str) -> list[str]:
    """Every link destination in the prose of ``text``, as a path: fragment and query removed, percent-decoded.

    Empty destinations (a bare ``#fragment``) and URLs are not paths and are dropped. See the module docstring for
    what is read and what is skipped.
    """
    raw: list[str] = []
    depth = 0  # brackets left open in this paragraph: link text may wrap across its lines
    for line in prose(text).split("\n"):
        if not line.strip():
            depth = 0
            continue
        code_free = _ESCAPED_BRACKET_RE.sub("  ", _blank_code_spans(line))
        definition = _REFDEF_RE.match(code_free)
        if definition:
            raw.append(definition.group("dest").strip("<>"))
        found, depth = _destinations(code_free, depth)
        raw += found
        raw += [m.group(1) or m.group(2) for m in _HTML_ATTR_RE.finditer(code_free)]
    targets: list[str] = []
    for item in raw:
        cleaned = unquote(item.strip().split("#")[0].split("?")[0].strip())
        if cleaned and not _URL_RE.match(cleaned):
            targets.append(cleaned)
    return targets


def _exists_exact(ctx: Context, base: Path, target: str) -> bool:
    """``target``, relative to ``base``, names something with exactly this spelling, inside the root.

    On a case-insensitive file system ``exists()`` says yes to ``docs/`` when the directory is ``Docs/``; CI on Linux
    says no. Each component is checked against its parent's listing. A ``..`` that would leave the root is a broken
    link: what lies beside the checkout differs per machine. A leading ``/`` means the root, as on GitHub.
    """
    if target.startswith("/"):
        base, target = ctx.root, target.lstrip("/")
    current = base
    for part in target.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if current == ctx.root:
                return False
            current = current.parent
            continue
        if part not in ctx.listing(current):
            return False
        current = current / part
    return current.exists()


def _in_dir(rel: str, directory: str) -> bool:
    return rel.startswith(directory.rstrip("/") + "/")


def _in_scope(rel: str, directory: str, recursive: bool) -> bool:
    """``rel`` is in ``directory`` (``""`` is the root), and directly in it unless ``recursive``."""
    if directory == "":
        return recursive or "/" not in rel
    if not rel.startswith(directory + "/"):
        return False
    return recursive or "/" not in rel[len(directory) + 1 :]


def _real_day(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _new_form_time(name: str) -> str | None:
    """The ``HHMM`` of a name in the new form's shape, or ``None`` if the name has another shape or a bad login."""
    match = NEW_SESSION_RE.match(name)
    if match is None or len(match.group("login")) > fc.LOGIN_MAX:
        return None
    return match.group("hhmm")


def _is_time(hhmm: str) -> bool:
    return int(hhmm[:2]) <= 23 and int(hhmm[2:]) <= 59


def journal_file_form(name: str) -> str | None:
    """``"old"`` for ``YYYY-MM-DD-session-NN.md``, ``"new"`` for ``YYYY-MM-DD-<login>-HHMM.md`` with a real time of day,
    else ``None``. The day is not judged here: a name with an impossible day still has a form. The two cannot be
    confused: the old one ends ``-session-`` and two digits, the new one a hyphen and four."""
    if _SESSION_FILE_RE.match(name):
        return "old"
    hhmm = _new_form_time(name)
    return "new" if hhmm is not None and _is_time(hhmm) else None


def _month_folder(rel: str, journal_dir: str) -> str | None:
    """The ``YYYY-MM`` folder ``rel`` sits directly in, when it sits in one of the journal directory; else ``None``."""
    parent = posixpath.dirname(rel)
    if posixpath.dirname(parent) != journal_dir:
        return None
    name = posixpath.basename(parent)
    return name if MONTH_DIR_RE.fullmatch(name) else None


def _real_month(name: str) -> bool:
    """A month folder's name names a month: ``01`` to ``12`` (the shape is the caller's to have matched)."""
    return 1 <= int(name[5:]) <= 12


def _journal_place(rel: str, journal_dir: str) -> str | None:
    """Where a session-shaped file sits: ``"top"`` (directly in the journal directory), ``"month"`` (directly in a
    month folder of it), or ``None`` (anywhere else, or not a session-shaped name)."""
    if journal_file_form(posixpath.basename(rel)) is None:
        return None
    if _in_scope(rel, journal_dir, False):
        return "top"
    return "month" if _month_folder(rel, journal_dir) is not None else None


def well_placed(rel: str, journal_dir: str) -> bool:
    """A session file where it belongs: an old-form file at the top, a new-form file in its own month folder."""
    place = _journal_place(rel, journal_dir)
    form = journal_file_form(posixpath.basename(rel))
    if place == "top":
        return form == "old"
    if place == "month":
        return form == "new" and _month_folder(rel, journal_dir) == posixpath.basename(rel)[:7]
    return False


def _session_files(ctx: Context) -> list[str]:
    """The session files in their places: old-form files at the top of the journal directory, new-form files in their
    month folders (the day in a name may not be real). A session-shaped file anywhere else is ``journal-index``'s."""
    return [rel for rel in ctx.files if well_placed(rel, ctx.docs.journal_dir)]


def _is_session_file(rel: str) -> bool:
    """A session file's shape, the suffix read in any case: ``2026-10-11-session-02.MD`` has it too, so that misnamed
    file is ``journal-index``'s one finding, not a status and an orphan finding as well."""
    name = posixpath.basename(rel)
    return name.lower().endswith(".md") and journal_file_form(name[: -len(".md")] + ".md") is not None


def _session_shaped_in_journal(ctx: Context, rel: str) -> bool:
    """A session-shaped file at the top of the journal, or anything directly in a month folder, well placed or not:
    exempt from ``status`` and ``orphan`` either way, so a misplaced or stray file gets ``journal-index``'s one finding,
    not three."""
    journal_dir = ctx.docs.journal_dir
    return (_is_session_file(rel) and _in_scope(rel, journal_dir, False)) or _month_folder(rel, journal_dir) is not None


def _governed(ctx: Context, rel: str) -> bool:
    """A document that must carry a status: inside a governed directory, not exempt, not a dated session file, not a
    ticket file (its state is its ``State:`` line)."""
    if rel in ctx.docs.status_exempt or _session_shaped_in_journal(ctx, rel):
        return False
    if _is_ticket_file(ctx, rel):
        return False
    return any(_in_dir(rel, d) for d in ctx.docs.governed_dirs)


def _status_of(line: str) -> tuple[str, str] | None:
    """The status word on a ``**Status:**`` line and the text after it, or ``None`` if the line is not one.

    The word is the leading run of letters, so ``**Status:** **Accepted**`` and ``Accepted: because...`` read as
    ``Accepted``; it must end at whitespace, punctuation or a dash, so ``Accepted-ish`` and ``Accepted2026`` are
    not ``Accepted``. An empty word means the line gave none.
    """
    match = _STATUS_LINE_RE.match(line)
    if match is None:
        return None
    rest = match.group(1).lstrip("*_ ")
    word = re.match(r"[A-Za-z]+", rest)
    if word is None:
        return (rest.split()[0] if rest.split() else ""), ""
    tail = rest[word.end() :]
    if tail and not re.match(r"[\s.,:;()*_\u2013\u2014]", tail):
        return rest.split()[0], ""
    return word.group(0), tail


# -------------------------------------------------------------------------
# the checks
def check_corpus(ctx: Context) -> list[Finding]:
    """A scan of nothing is a finding, not a pass; so is a file that could not be read."""
    findings = [
        Finding("corpus", rel, f"could not be read ({why}); every check passed vacuously over it")
        for rel, why in sorted(ctx.unreadable.items())
    ]
    if not ctx.files and not ctx.unreadable:
        findings.append(Finding("corpus", ".", "no markdown files found: every other check passed vacuously"))
    return findings


#: The control characters a reader is likeliest to recognise, by code point; the rest are named generically.
_CONTROL_NAMES = {
    0x00: "NUL",
    0x07: "bell",
    0x08: "backspace",
    0x0B: "vertical tab",
    0x0C: "form feed",
    0x1B: "escape",
    0x7F: "DEL",
    0x85: "next line",
    0x200B: "zero-width space",
    0x2028: "line separator",
    0x2029: "paragraph separator",
    0x202A: "left-to-right embedding",
    0x202B: "right-to-left embedding",
    0x202C: "pop directional formatting",
    0x202D: "left-to-right override",
    0x202E: "right-to-left override",
    0x2066: "left-to-right isolate",
    0x2067: "right-to-left isolate",
    0x2068: "first strong isolate",
    0x2069: "pop directional isolate",
    0xFEFF: "byte-order mark after the start of the file",
}

_BIDI_CONTROLS = frozenset(range(0x202A, 0x202F)) | frozenset(range(0x2066, 0x206A))

_C0_HINT = "often a shell heredoc that turned a backslash escape into the character, framework ledger 3"
_BIDI_HINT = "a bidirectional control reorders what follows, so the line displays other than it reads"
_SEPARATOR_HINT = (
    "str.splitlines() breaks the line there; often an escape written as the character, by a heredoc or an agent's file"
    " tools, framework ledger 3"
)
_OTHER_HINT = "it splits a word that a search or a check looks for"


def _invisible_hint(code: int) -> str | None:
    """Why ``code`` is a ``control-char`` finding, or ``None`` when it is not one. A C0 control but tab and line feed,
    DEL, a C1 control, a bidirectional embedding, override or isolate, the line and paragraph separators, the zero-width
    space, and a byte-order mark (which reading has already removed from the start of the file, so any left is inside
    it). The zero-width joiner and non-joiner, the direction marks and the word joiner are left alone: prose uses them
    (#159)."""
    if (code < 0x20 and code != 0x09) or code == 0x7F:
        return _C0_HINT
    if 0x80 <= code <= 0x9F:
        return _C0_HINT
    if code in _BIDI_CONTROLS:
        return _BIDI_HINT
    if code in (0x2028, 0x2029):
        return _SEPARATOR_HINT
    if code in (0x200B, 0xFEFF):
        return _OTHER_HINT
    return None


def check_control_chars(ctx: Context) -> list[Finding]:
    """An invisible control character anywhere in a file, code included (``_invisible_hint`` says which): invisible
    in an editor and on the page, and in a file an agent reads as instructions, able to make a line say other than it
    shows. One finding per character. A carriage return never reaches here, since reading translates it. Lines are
    counted by ``\\n`` alone, because ``str.splitlines`` also breaks at a form feed and would miscount."""
    findings: list[Finding] = []
    for rel in ctx.files:
        for number, line in enumerate(ctx.text(rel).split("\n"), start=1):
            for char in line:
                code = ord(char)
                hint = _invisible_hint(code)
                if hint is not None:
                    findings.append(
                        Finding(
                            "control-char",
                            f"{rel}:{number}",
                            f"U+{code:04X} {_CONTROL_NAMES.get(code, 'control character')}: invisible in an editor "
                            f"and on the page; remove it ({hint})",
                        )
                    )
    return findings


#: How many characters git writes in each marker: its default ``conflict-marker-size``. A file whose attributes set
#: another (``marker_sizes``) is read at its own, which is how a fixture that holds markers on purpose opts out.
CONFLICT_MARKER_SIZE = 7
#: A line that may be a marker at git's size or a larger one, as a POSIX extended expression for ``git grep``: a run of
#: seven of one marker's characters at the start of a line. It finds candidates; ``conflict_markers`` decides.
MARKER_GREP = "^(<{7}|[|]{7}|>{7}|={7})"
#: The same candidate line, for a markdown file of the corpus, whose text is already read (``sized_candidates``).
MARKER_RUN = re.compile(r"^(?:<{7}|\|{7}|>{7}|={7})", re.MULTILINE)
#: How much of a file is looked at for a NUL byte, as git decides whether it merges a file as text.
BINARY_SNIFF = 8000


def conflict_markers(text: str, *, size: int = CONFLICT_MARKER_SIZE) -> list[tuple[int, str]]:
    """The conflict-marker lines of ``text`` as git writes them at ``size`` (its ``conflict-marker-size``):
    ``(line number, marker)``, the marker its ``size`` characters. Ours (``<<<<<<<``), the base's (``|||||||``, the
    ``diff3`` style) and theirs (``>>>>>>>``) open their line, alone on it or followed by a space and a label; the
    separator (``=======``) is alone on its line. A separator that is a title's rule (``_title_rule``: an underline
    directly under a line of text, as a markdown heading or a reStructuredText title has, or the overline of a
    reStructuredText over-and-under title) is not a marker, unless a ``<<<<<<<`` or ``|||||||`` above it is still open
    (a ``>>>>>>>`` closes it). A markdown code fence is no exemption: git writes into a code block as anywhere, and a
    conflict may span a fence's end. Lines split as ``split_lines`` splits them, so a ``\\r\\n`` file reads the same."""
    lines = split_lines(text)
    openers = tuple(char * size for char in "<|>")
    separator = "=" * size
    found: list[tuple[int, str]] = []
    inside = False
    for number, line in enumerate(lines, start=1):
        if line.startswith(openers) and (len(line) == size or line[size] == " "):
            found.append((number, line[:size]))
            inside = line[0] != ">"
        elif line == separator and (inside or not _title_rule(lines, number - 1)):
            found.append((number, line))
    return found


def _title_rule(lines: list[str], index: int) -> bool:
    """Whether the separator at ``lines[index]`` is a title's rule: an underline, directly under a line of text (a
    markdown setext heading, a reStructuredText title), or an overline, whose next line is text and the one after it
    the same separator (a reStructuredText over-and-under title, as a package scaffold's ``HISTORY.rst`` opens with).
    Text is any line that is not blank."""
    if index and lines[index - 1].strip():
        return True
    below = lines[index + 1 : index + 3]
    return len(below) == 2 and bool(below[0].strip()) and below[1] == lines[index]


def _read_matched(path: Path, *, sniff: bool = True) -> tuple[bytes | None, str]:
    """The bytes of a file git named, or ``None`` and why it was skipped: ``link`` (not followed), ``not a regular
    file`` (a submodule's folder) or ``binary`` (a NUL byte in its first ``BINARY_SNIFF``, a heuristic like the one
    git uses to decide whether it merges a file as text, so no marker is looked for in it); only those bytes of a
    binary file are read, and ``sniff=False`` reads a file whole (one in a working-tree encoding, whose NUL bytes are
    text). Raises ``OSError`` when it cannot be read, its kind included: a file git named and the check cannot find
    (``FileNotFoundError``) was not looked at either, so it is no skip."""
    if fc.is_link(path):
        return None, "link"
    if not stat.S_ISREG(path.stat().st_mode):
        return None, "not a regular file"
    with path.open("rb") as handle:
        head = handle.read(BINARY_SNIFF)
        return (None, "binary") if sniff and b"\0" in head else (head + handle.read(), "")


#: The Unicode encodings by the names git takes (iconv's), upper-cased with each ``-`` and ``_`` taken out, as the
#: width of their code unit in bits and the byte order the name gives (``None``: it gives none). UCS-2 and UCS-4 are
#: among them, which Python does not know by those names.
UNICODE_ENCODINGS = {
    f"{family}{width}{order}": (bits, order.lower() or None)
    for family, width, bits in (("UCS", 2, 16), ("UCS", 4, 32), ("UTF", 16, 16), ("UTF", 32, 32))
    for order in ("", "LE", "BE")
}
#: The byte-order marks, by code unit width: the mark a file opens with says its order.
BYTE_ORDER_MARKS = {
    16: {b"\xff\xfe": "le", b"\xfe\xff": "be"},
    32: {b"\xff\xfe\x00\x00": "le", b"\x00\x00\xfe\xff": "be"},
}


def _decodings(data: bytes, encoding: str) -> tuple[str, ...]:
    """``data`` decoded from git's ``working-tree-encoding`` ``encoding``, as each reading it may have. git's own
    ``-BOM`` suffix (``UTF-16LE-BOM``) is the codec with a byte-order mark first, and a leading mark is no character of
    the text. A UCS or UTF name (``UNICODE_ENCODINGS``) keeps an order it names; with none, a mark decides, and with no
    mark both orders are readings: git writes these through its iconv, libiconv (which Git for Windows ships)
    big-endian with no mark, glibc in the host's order, so the order depends on the platform and neither is assumed.
    What does not decode is replaced (the markers are ASCII). Raises ``LookupError`` for an encoding Python does not
    know, and ``UnicodeError`` for one whose codec cannot replace (``idna``, ``undefined``)."""
    name = encoding[: -len("-BOM")] if encoding.upper().endswith("-BOM") else encoding
    unicode = UNICODE_ENCODINGS.get(name.upper().replace("-", "").replace("_", ""))
    if unicode is None:
        return (data.decode(codecs.lookup(name).name, errors="replace").removeprefix("\ufeff"),)
    bits, order = unicode
    if order is None:
        order = next((said for mark, said in BYTE_ORDER_MARKS[bits].items() if data.startswith(mark)), None)
    orders = (order,) if order is not None else ("le", "be")
    return tuple(data.decode(f"utf-{bits}-{each}", errors="replace").removeprefix("\ufeff") for each in orders)


def check_conflict_markers(ctx: Context) -> list[Finding]:
    """A line git writes into a merge it could not finish (``conflict_markers``): a ticket, a document or a module
    committed with one passes every other check (#581). It reads the markdown corpus, always, and beside it every
    tracked file in which git grep found a candidate line or could not read (``marker_candidates``), never an
    untracked file, such as the ``*.orig`` backup ``git mergetool`` leaves, nor LFS content; a file with a NUL byte is
    binary and skipped (``_read_matched``). A markdown file of the corpus is read as the corpus read it; a tracked file
    with a ``working-tree-encoding`` (``marker_encodings``), whose markers git grep cannot see, is decoded from it,
    in each reading it may have (``_decodings``), and read as its own bytes too when git grep matched them (an encoding
    git's iconv does not know leaves the file as it is); the findings of the readings are joined. Any other from
    disk, as UTF-8 with what does not decode replaced (the markers are ASCII). Each file is read at its own
    ``conflict-marker-size`` (``marker_sizes``): a fixture that holds git's markers on purpose sets one other than 7 in
    ``.gitattributes``, and its seven-character markers are then content; a size does not excuse a file in an encoding
    Python does not know, which is read before its size is. A text file whose first ``BINARY_SNIFF`` bytes hold a NUL
    is skipped as binary, even when git merged it as text. One finding per line; a file that
    cannot be read, or that git grep named and is not there, is a finding, since it was not looked at. A file only
    ``git ls-files`` named (``marker_encodings``) that is not in the working tree (deleted and not staged,
    skip-worktree, left out of a sparse checkout) is skipped: with no working-tree copy there is no marker."""
    findings: list[Finding] = []
    matched, encodings = ctx.marker_matched, ctx.marker_encodings
    corpus, more, encoded, sized = 0, 0, 0, 0
    skipped: dict[str, int] = {"binary": 0, "link": 0, "not a regular file": 0, "not in the working tree": 0}
    for rel in sorted({*ctx.files, *(matched or ()), *encodings}):
        if rel in ctx.unreadable:
            continue  # the corpus check reports it
        if rel in ctx.texts:
            texts, corpus = (ctx.texts[rel],), corpus + 1
        else:
            try:
                data, why = _read_matched(ctx.root / rel, sniff=rel not in encodings)
                as_bytes = () if data is None else (data.decode("utf-8", errors="replace"),)
                if data is not None and rel in encodings:
                    as_bytes = as_bytes if rel in (matched or ()) else ()
                    texts, encoded = (*_decodings(data, encodings[rel]), *as_bytes), encoded + 1
                elif data is not None:
                    texts, more = as_bytes, more + 1
            except (FileNotFoundError, NotADirectoryError):
                if rel in encodings and rel not in (matched or ()):
                    skipped["not in the working tree"] += 1
                    continue
                findings.append(
                    Finding("conflict-marker", rel, "could not be read, so not checked: not there, though git named it")
                )
                continue
            except OSError as e:
                findings.append(
                    Finding("conflict-marker", rel, f"could not be read, so not checked: {type(e).__name__}: {e}")
                )
                continue
            except (LookupError, UnicodeError):  # unknown, or a codec that cannot replace (idna, undefined)
                findings.append(
                    Finding(
                        "conflict-marker",
                        rel,
                        f"could not be read, so not checked: its working-tree-encoding {encodings[rel]} is not one "
                        "Python knows; name the encoding in .gitattributes by a name Python knows, such as UTF-16LE (a "
                        "conflict-marker-size does not opt it out)",
                    )
                )
                continue
            if data is None:
                skipped[why] += 1
                continue
        size = ctx.marker_sizes.get(rel, CONFLICT_MARKER_SIZE)
        sized += size != CONFLICT_MARKER_SIZE
        for number, marker in sorted({found for text in texts for found in conflict_markers(text, size=size)}):
            findings.append(
                Finding(
                    "conflict-marker",
                    f"{rel}:{number}",
                    f"a conflict marker (`{marker}`) as git writes it: the merge was not finished; resolve the "
                    "conflict and remove the line (a file that holds markers on purpose, such as a test fixture, "
                    "sets its own `conflict-marker-size` in .gitattributes)",
                )
            )
    asked = "no git list" if matched is None else f"git grep matched {len(matched)} file(s)"
    _LOGGER.info(
        f"conflict-marker: {asked}; searched {corpus + more + encoded}: {corpus} of the markdown corpus, {more} more "
        f"and {encoded} in a working-tree encoding; skipped {sum(skipped.values())} ({skipped['binary']} binary, "
        f"{skipped['link']} link(s), {skipped['not a regular file']} not a regular file, "
        f"{skipped['not in the working tree']} not in the working tree); {sized} at a conflict-marker-size of its own"
    )
    return findings


def check_links(ctx: Context) -> list[Finding]:
    """Every relative markdown link resolves to a file with that exact spelling; code is not prose."""
    findings: list[Finding] = []
    # in directory form the board page is rendered and git-ignored: a link to exactly that path resolves unrendered
    derived_board = ctx.docs.board if ctx.board_is_directory else None
    for rel in ctx.files:
        base = (ctx.root / rel).parent
        for target in link_targets(ctx.text(rel)):
            if derived_board is not None and _resolve(rel, target.split("#", 1)[0]) == derived_board:
                continue
            if not _exists_exact(ctx, base, target):
                findings.append(Finding("links", rel, f"broken link -> {target}"))
    return findings


def check_fences(ctx: Context) -> list[Finding]:
    """A fenced code block that never closes hides the rest of its file from every other check."""
    findings: list[Finding] = []
    for rel in ctx.files:
        unclosed = prose_lines(ctx.text(rel))[1]
        if unclosed is not None:
            findings.append(Finding("fences", rel, f"fence opened at line {unclosed} never closes"))
    return findings


def _document_status(ctx: Context, rel: str) -> tuple[str, str] | None:
    """The first ``**Status:**`` line among the first 12 prose lines of ``rel``, as ``_status_of`` reads it."""
    head = [line for number, line in prose_lines(ctx.text(rel))[0] if number <= STATUS_WINDOW]
    return next((s for s in map(_status_of, head) if s), None)


def _status_findings(ctx: Context) -> list[Finding]:
    """Governed documents declare ``**Status:** <word>`` in the first 12 lines; a Superseded one says by what."""
    findings: list[Finding] = []
    for rel in ctx.files:
        if not _governed(ctx, rel):
            continue
        status = _document_status(ctx, rel)
        if status is None:
            findings.append(Finding("status", rel, f"no `**Status:**` line in the first {STATUS_WINDOW} lines"))
            continue
        word, tail = status
        if word not in STATUS_WORDS:
            findings.append(Finding("status", rel, f"status {word!r} is not one of {'|'.join(STATUS_WORDS)}"))
        elif word == "Superseded" and not re.match(r"[\s.,:;()*_\u2013\u2014-]*by\**\s+\S", tail):
            findings.append(Finding("status", rel, "Superseded, but the line does not say by what"))
    return findings


def check_status(ctx: Context) -> list[Finding]:
    """``_status_findings``, and a ``status_exempt`` entry that names no file in the corpus.

    The list is only ever asked "is this document on you?", so an entry outlives a document that was moved, renamed
    or deleted and nothing says so. The same finding is given to an entry that never took anything out: a folder,
    a file that is not markdown, one under an excluded folder, a spelling that differs in case. An entry in a
    folder that could not be listed is not called missing (``_unreadable_at``): the ``corpus`` check reports the
    folder. The entry the framework's default supplies is passed over: a repository that has no such file did
    not write the entry and cannot remove it. An entry whose document needs no exemption is a warning and not a
    finding (``exemption_warnings``).
    """
    defaults = fc.DocsConfig().status_exempt
    return _status_findings(ctx) + [
        Finding("status", path, f"is in status_exempt but {_MISSING_ENTRY}")
        for path in ctx.docs.status_exempt
        if not ctx.has(path) and not _unreadable_at(ctx, path) and path not in defaults
    ]


_MISSING_ENTRY = "names no markdown file the check reads (the spelling is exact); remove it from the list"


def _unreadable_at(ctx: Context, path: str) -> bool:
    """``path`` could not be read, or lies in a folder that could not be listed: either way nothing is known of
    it, which is not the same as its not being there (testing.md, *Error paths*; project ledger P-45). The
    walk records a root it could not list as ``.``, and every path lies in that."""
    return "." in ctx.unreadable or path in ctx.unreadable or any(_in_dir(path, where) for where in ctx.unreadable)


@dataclass(frozen=True)
class Exemption:
    """One ``status_exempt`` entry, read as the checks would read its document if the entry were not there."""

    path: str
    #: ``missing``: no such file in the corpus. ``unreadable``: the file, or a folder it is in, could not be read,
    #: so nothing is known of it. ``unneeded``: no check would say anything new without the entry (the document
    #: has its status line, or was never governed). ``needed``: the entry holds back the findings in ``reasons``.
    state: str
    #: Each as ``<check>: <detail>``: ``status`` and ``single-status`` of the document itself, then, as
    #: ``status-copy: <where>: <detail>``, each copy of its status elsewhere that the entry keeps unread.
    reasons: tuple[str, ...] = ()
    default: bool = False  # the framework's default supplies the entry: reported, never asked to be removed


def status_exemptions(ctx: Context, *, every_reason: bool = True) -> list[Exemption]:
    """Each ``status_exempt`` entry in the list's order, with what it holds back.

    The checks that ask ``_governed`` of a document are run once more over the same corpus with an empty list, and
    their findings at an entry's path are that entry's reasons: the answer is the checks' own, so it cannot drift from
    them. ``status-copy`` asks ``_governed`` of a link's target, so its finding is at the linking document, and it
    is asked for one entry at a time with the others left in place, which is what removing that entry does: a
    finding that appears then is the entry's reason too, or the report would call an entry unneeded whose removal
    turns the run red somewhere else. (With the whole list emptied a table row that links two exempt documents
    has two governed links and is not read, so each of the two would look idle.) Only the documents that name
    the entry's file are read again for it. A file that exists and cannot be read
    is in no check's list of files, so no check refuses it; that is "could not tell" and never ``unneeded``, and
    the ``corpus`` check reports the file.

    ``status-copy`` is the slow one of the three. With ``every_reason`` false it is run only for an entry
    a repository wrote that would otherwise come out ``unneeded``, which is the one verdict it can change; each
    entry's state is then right and a ``needed`` entry's reasons may lack its copies. The report asks for every
    reason; the ordinary run, which prints only the warnings, does not.
    """
    entries = ctx.docs.status_exempt
    if not entries:
        return []
    bare = replace(ctx, docs=replace(ctx.docs, status_exempt=()))
    held: dict[str, list[str]] = {}
    for name, check in _EXEMPTED:
        for finding in sorted(check(bare), key=lambda f: (f.location, f.detail)):
            held.setdefault(finding.location, []).append(f"{name}: {finding.detail}")
    defaults = fc.DocsConfig().status_exempt
    undecided = [
        path
        for path in entries
        if path not in held and path not in defaults and ctx.has(path) and not _unreadable_at(ctx, path)
    ]
    for path in entries if every_reason else undecided:
        if not ctx.has(path):
            continue
        name = path.rsplit("/", 1)[-1]
        # as status-copy reads a target: decoded, so any spelling of the name in a link is found
        sources = tuple(rel for rel in ctx.files if name in ctx.text(rel) or name in unquote(ctx.text(rel)))
        alone = replace(ctx, docs=replace(ctx.docs, status_exempt=tuple(e for e in entries if e != path)))
        seen = {(finding.location, finding.detail) for finding in check_status_copy(ctx, sources)}
        for finding in sorted(check_status_copy(alone, sources), key=lambda f: (f.location, f.detail)):
            if (finding.location, finding.detail) not in seen:
                held.setdefault(path, []).append(f"status-copy: {finding.location}: {finding.detail}")
    found: list[Exemption] = []
    for path in entries:
        if _unreadable_at(ctx, path):
            state = "unreadable"
        elif not ctx.has(path):
            state = "missing"
        else:
            state = "needed" if path in held else "unneeded"
        found.append(Exemption(path, state, tuple(held.get(path, ())) if state == "needed" else (), path in defaults))
    return found


def exemption_warnings(ctx: Context) -> list[str]:
    """One line for each ``status_exempt`` entry that holds nothing back, the default's left out. A warning, not a
    finding: the owner's choice (#408), so that taking a release does not turn a passing gate red over a list to
    tidy."""
    return [
        f"status: warning: {entry.path}: its status_exempt entry holds no finding back, and while it stays the "
        "document can lose its status line with none; remove it from the list"
        for entry in status_exemptions(ctx, every_reason=False)
        if entry.state == "unneeded" and not entry.default
    ]


_REPORT_HEADINGS = {
    "missing": "names no markdown file the check reads: remove the entry",
    "unneeded": "holds no finding back: remove the entry",
    "unreadable": "cannot be read, so it was not checked",
}
#: The default's entry where nothing needs it: the repository did not write it, so it is not told to remove it.
_REPORT_DEFAULT = "the framework's default, with nothing to hold back here: nothing to do"


def exempt_report(ctx: Context) -> list[str]:
    """The lines ``--exempt-report`` prints: every ``status_exempt`` entry under what it holds back, the largest
    group first, so sixty documents that share one status word are seen as one decision. An entry with two reasons
    is listed under both."""
    entries = status_exemptions(ctx)
    lines = [f"status_exempt: {len(entries)} {'entry' if len(entries) == 1 else 'entries'}"]
    groups: dict[str, list[str]] = {}
    for entry in entries:
        idle = entry.default and entry.state in ("missing", "unneeded")
        shown = entry.path + ("  (the framework's default)" if entry.default and not idle else "")
        for reason in entry.reasons or (_REPORT_DEFAULT if idle else _REPORT_HEADINGS[entry.state],):
            groups.setdefault(reason, []).append(shown)
    for reason, paths in sorted(groups.items(), key=lambda group: (-len(group[1]), group[0])):
        lines.append(f"  {reason} ({len(paths)})")
        lines.extend(f"    {shown}" for shown in paths)
    return lines


def check_single_status(ctx: Context) -> list[Finding]:
    """A governed document declares its document status once.

    ``check_status`` reads only the first 12 lines, deliberately: a status must be where a reader lands. The same window
    hides a second one, which is how a document carried ``Superseded`` at line 3 and its old ``Living`` at line 16
    while every check passed. Only a second line using the governed words counts: a plan may carry a ``**Status:**``
    per section describing a category of work, and flagging those would make this check noise.
    """
    findings: list[Finding] = []
    for rel in ctx.files:
        if not _governed(ctx, rel):
            continue
        statuses = [s for _, line in prose_lines(ctx.text(rel))[0] if (s := _status_of(line))]
        governing = [word for word, _ in statuses if word in STATUS_WORDS]
        if len(governing) > 1:
            findings.append(
                Finding(
                    "single-status",
                    rel,
                    f"declares a document status {len(governing)} times ({', '.join(governing)}); a reader cannot "
                    f"tell which governs, and the status check reads only the first {STATUS_WINDOW} lines",
                )
            )
    return findings


#: The checks a ``status_exempt`` entry takes its own document out of (``status_exemptions``).
_EXEMPTED: tuple[tuple[str, Callable[[Context], list[Finding]]], ...] = (
    ("status", _status_findings),
    ("single-status", check_single_status),
)
#: The word ``status-copy`` puts before the document a copied status stands beside: ``status_exemptions`` finds an
#: entry's document in the finding by it, and a test holds the two together.
_COPY_BESIDE = "beside"

_STATUS_ALT = "|".join(STATUS_WORDS)
# An inline link: its text (one level of nested brackets), destination and title. The opening bracket is required, and
# escaped brackets are masked before the match (as ``link_targets`` reads them). Possessive throughout, so that a long
# run of spaces, brackets or padding is read once and not retried at every split.
_LINK = r"""\[(?:[^\[\]]++|\[[^\[\]]*+\])*+\]\(\s*+([^()\s]*+)(?:\s++"[^"]*+")?+\s*+\)"""
_COPY_AFTER_RE = re.compile(_LINK + r"\s*\((" + _STATUS_ALT + r")(?![\w-])([^()]*)\)")
_COPY_BEFORE_RE = re.compile(r"\((" + _STATUS_ALT + r")(?![\w-])([^()]*)\)\s*:\s*" + _LINK)
_STATUS_CELL_RE = re.compile(r"^[\s*_]*+(" + _STATUS_ALT + r")[\s*_]*+(?:\d{4}-\d{2}-\d{2})?+[\s*_]*+$")
_CELL_BAR_RE = re.compile(r"(?<!\\)\|")
_WORD_RE = re.compile(r"[A-Za-z]+")


def _names_a_second_status(rest: str) -> bool:
    """The text in a parenthesis, after its first status word, names another (``then Accepted``, ``was Proposed``)."""
    return any(word in STATUS_WORDS for word in _WORD_RE.findall(rest))


def check_status_copy(ctx: Context, only: Collection[str] | None = None) -> list[Finding]:
    """A status written beside a link to a governed document says what that document's own status line says.

    Three forms, nothing looser (a loose reading finds true text and teaches authors to ignore the check): after a link,
    ``[text](target) (Word``; before one, ``(Word): [text](target)`` (the first link only); and a table cell that is
    exactly a status word beside the one governed link of its row. A parenthesis that names a second status
    (``Proposed then Accepted``, ``Accepted, was Proposed``) is a history, not a copy. The target is resolved with its
    fragment removed and read as ``check_status`` reads it; a target that is not governed, does not resolve or has no
    status is another check's finding, not this one's. Every file inside the journal directory is history, not read;
    nor is a per-login handoff, which only its login writes (a lock by another login must not fail on it, #82).

    What is **not** read, because the forms are exact: a title in single quotes, a destination in ``<...>``, a
    reference-style link, a status on the next wrapped line, a status inside bold, and a status beside a link that
    starts a table row without its leading pipe. What it reads that is not a status: text after the word is ignored
    (the cost of that), so ``(Living with it)`` or ``(Proposed changes to X)`` beside a link is a copy to reword.

    ``only`` narrows the linking documents read to those named (``status_exemptions`` asks about one target at a
    time); the default reads every document.
    """
    findings: list[Finding] = []
    known = set(ctx.files)
    statuses: dict[str, str | None] = {}

    def status_of_target(rel: str, target: str) -> tuple[str, str] | None:
        cleaned = unquote(target.split("#")[0].split("?")[0].strip())
        if not cleaned or _URL_RE.match(cleaned):
            return None
        path = _resolve(rel, cleaned)
        if path not in known or not _governed(ctx, path):
            return None
        if path not in statuses:
            found = _document_status(ctx, path)
            statuses[path] = found[0] if found else None
        word = statuses[path]
        return (path, word) if word in STATUS_WORDS else None  # another word is the status check's finding

    def report(rel: str, number: int, said: str, target: tuple[str, str]) -> None:
        if said != target[1]:
            findings.append(
                Finding(
                    "status-copy",
                    f"{rel}:{number}",
                    f"says {said} {_COPY_BESIDE} {target[0]}, whose status is {target[1]}",
                )
            )

    for rel in ctx.files if only is None else only:
        if _in_dir(rel, ctx.docs.journal_dir) or _in_dir(rel, ctx.docs.handoff_people_dir):
            continue
        for number, raw in prose_lines(ctx.text(rel))[0]:
            line = _ESCAPED_BRACKET_RE.sub("  ", _blank_code_spans(raw))
            for m in _COPY_AFTER_RE.finditer(line):
                found = None if _names_a_second_status(m.group(3)) else status_of_target(rel, m.group(1))
                if found:
                    report(rel, number, m.group(2), found)
            for m in _COPY_BEFORE_RE.finditer(line):
                found = None if _names_a_second_status(m.group(2)) else status_of_target(rel, m.group(3))
                if found:
                    report(rel, number, m.group(1), found)
            if not line.lstrip().startswith("|"):
                continue
            cells = _CELL_BAR_RE.split(line.strip().strip("|"))
            saids = [m for m in map(_STATUS_CELL_RE.match, cells) if m]
            if not saids:
                continue
            # A status cell holds no link, so the row's governed documents are found once, over all of its cells.
            governed = {
                found
                for text in cells
                for target in re.findall(_LINK, text)
                if (found := status_of_target(rel, target))
            }
            if len(governed) == 1:  # the one governed document of the row, however many links name it
                for said in saids:
                    report(rel, number, said.group(1), next(iter(governed)))
    return findings


def _index_links(ctx: Context, index_rel: str) -> set[str]:
    """The repository-relative paths the index links to, each resolved against the index's own directory."""
    return {_resolve(index_rel, target) for target in link_targets(ctx.text(index_rel))}


def _check_index(
    ctx: Context,
    index_rel: str,
    directory: str,
    name_re: re.Pattern[str],
    recursive: bool,
    check: str,
    also_known: Callable[[str], bool] = lambda name: False,
) -> list[Finding]:
    """Every file in ``directory`` matching ``name_re`` is linked from the index, and every linked one exists.

    A row may also name a file that ``also_known`` accepts (a file that needs no row but may have one); it must exist.
    """
    members = {
        rel for rel in ctx.files if _in_scope(rel, directory, recursive) and name_re.match(posixpath.basename(rel))
    }
    if not members:
        return []
    if not ctx.has(index_rel):
        return [Finding(check, index_rel, "missing; every entry needs a row here")]
    linked = _index_links(ctx, index_rel)
    findings = [Finding(check, index_rel, f"no row links {posixpath.basename(m)}") for m in sorted(members - linked)]
    ghosts = {
        path
        for path in linked - members
        if _in_scope(path, directory, recursive)
        and (
            name_re.match(posixpath.basename(path))
            or (also_known(posixpath.basename(path)) and not ctx.has(path))  # a file that needs no row, but exists
        )
    }
    findings += [
        Finding(check, index_rel, f"row links {posixpath.basename(g)}, which does not exist") for g in sorted(ghosts)
    ]
    return findings


@dataclass(frozen=True)
class AdrId:
    """What names an ADR for the duplicate check: a number (``ADR-005`` and ``ADR-5`` are one id), or a day and a slug.
    The slug is lowercased for comparison and carried as written in ``raw_slug``, which the slug rule reads and equality
    ignores. Hashable: one id is one dictionary key."""

    kind: str  # "number" or "dated"
    number: int | None = None
    day: str | None = None
    slug: str | None = None
    raw_slug: str | None = field(default=None, compare=False)

    @property
    def shown(self) -> str:
        return f"ADR number {self.number}" if self.kind == "number" else f"ADR-{self.day}-{self.slug}"


def adr_id(name: str) -> AdrId | None:
    """The ``AdrId`` of a file name, or ``None`` for a name that is not an ADR's. A name is dated by its shape alone
    (``ADR-``, a day, then optionally a hyphen and a slug, ``.md``), read before the numbered form because its digits
    also match that one; the day and the slug are judged by ``adr-duplicate``, not here."""
    dated = _ADR_DATED_RE.match(name)
    if dated:
        raw = dated.group(2) or ""
        return AdrId("dated", day=dated.group(1), slug=raw.lower(), raw_slug=raw)
    numbered = _ADR_NUMBER_RE.match(name)
    if numbered:
        return AdrId("number", number=int(numbered.group(1)))
    return None


def _adr_files(ctx: Context) -> list[str]:
    """Every ADR file under the decisions index's directory, the index itself excluded."""
    index = ctx.docs.adr_index
    directory = posixpath.dirname(index)
    return sorted(
        rel
        for rel in ctx.files
        if rel != index and _in_scope(rel, directory, True) and _ADR_FILE_RE.match(posixpath.basename(rel))
    )


def check_adr_duplicate(ctx: Context) -> list[Finding]:
    """Two ADR files with one ADR id are a finding on each, naming the other: a numbered collision (two branches each
    added ``ADR-005-*.md`` with different slugs) merges cleanly and is found only here. A dated name whose day is not
    real, or whose slug is not lowercase letters, digits and single hyphens, is a finding too: the id would otherwise
    compare equal to nothing and the name would hide a typo."""
    findings: list[Finding] = []
    by_id: dict[AdrId, list[str]] = {}
    for rel in _adr_files(ctx):
        ident = adr_id(posixpath.basename(rel))
        if ident is None:  # _ADR_FILE_RE matched, so the numbered form read it; kept for a future form
            continue
        if ident.kind == "dated":
            if _real_day(ident.day or "") is None:
                findings.append(Finding("adr-duplicate", rel, f"the day {ident.day} in the name is not a real day"))
            if not ident.raw_slug:
                findings.append(
                    Finding("adr-duplicate", rel, "no slug after the day; a dated ADR is ADR-YYYY-MM-DD-<slug>.md")
                )
            elif not _SLUG_RE.fullmatch(ident.raw_slug):
                detail = f"the slug {ident.raw_slug!r} is not lowercase letters, digits and single hyphens"
                findings.append(Finding("adr-duplicate", rel, detail))
        by_id.setdefault(ident, []).append(rel)
    for ident, rels in by_id.items():
        if len(rels) < 2:
            continue
        if ident.kind == "number":
            why = f"ADR-{ident.number:03d} and ADR-{ident.number} are one number"
        else:
            why = "a date and slug compare without regard to case"
        for rel in rels:
            others = ", ".join(posixpath.basename(o) for o in rels if o != rel)
            findings.append(
                Finding("adr-duplicate", rel, f"shares {ident.shown} with {others} ({why}); one id, one ADR")
            )
    return findings


def check_adr_index(ctx: Context) -> list[Finding]:
    """Every ADR file (``ADR-<number>...``, any case, in the index's directory or below) is a row in the decisions
    index, and every indexed ADR exists."""
    index = ctx.docs.adr_index
    return _check_index(ctx, index, posixpath.dirname(index), _ADR_FILE_RE, True, "adr-index")


def check_journal_index(ctx: Context) -> list[Finding]:
    """Every old-form session file (``YYYY-MM-DD-session-NN.md``) is a row in the journal index and every indexed
    session exists; a row may also name a new-form file (``YYYY-MM-DD-<login>-HHMM.md``), which needs none. A file in
    the journal directory that starts with a date but is in neither form, or names a day that does not exist, is a
    finding, because no index row could require it. With ``checks.journal_rules_from`` a day, an old-form file dated
    that day or later is a finding too: from then a session file is in the new form."""
    if not ctx.module_on("journal"):
        return []
    directory = ctx.docs.journal_dir
    findings = _check_index(
        ctx,
        ctx.docs.journal_index,
        directory,
        _SESSION_FILE_RE,
        False,
        "journal-index",
        lambda name: journal_file_form(name) == "new",
    )
    forms = "YYYY-MM-DD-session-NN.md or YYYY-MM-DD-<login>-HHMM.md"
    for rel in ctx.files:
        name = posixpath.basename(rel)
        at_top = _in_scope(rel, directory, False)
        month = _month_folder(rel, directory)
        if (not at_top and month is None) or rel == ctx.docs.journal_index:
            continue
        dated = _DATED_RE.match(name)
        hhmm = _new_form_time(name)
        form = journal_file_form(name)
        if dated and form is None:
            if hhmm is not None:  # the new form's shape with a time of day that does not exist
                findings.append(
                    Finding("journal-index", rel, f"{hhmm} is not a time (00:00 to 23:59 UTC); name it {forms}")
                )
            else:
                findings.append(Finding("journal-index", rel, f"starts with a date but is not named {forms}"))
        elif dated and _real_day(dated.group(1)) is None:
            findings.append(Finding("journal-index", rel, f"{dated.group(1)} is not a real day"))
        elif form == "new" and at_top:
            findings.append(
                Finding(
                    "journal-index", rel, f"a new-form session file lives in its month folder: move it to {name[:7]}/"
                )
            )
        elif form == "new" and month is not None and month != name[:7]:
            findings.append(
                Finding("journal-index", rel, f"filed under {month}/ but dated {name[:10]}: move it to {name[:7]}/")
            )
        elif form == "old" and month is not None:
            findings.append(
                Finding(
                    "journal-index",
                    rel,
                    "an old-form session file stays at the top of the journal directory, never moved",
                )
            )
        elif form is None and month is not None:
            findings.append(
                Finding(
                    "journal-index",
                    rel,
                    "a month folder holds new-form session files only; anything else lives at the top",
                )
            )
    # the folders themselves: a month folder that is not a month, and anything nested below a month folder
    base = ctx.root / directory
    for name in sorted(ctx.listing(base)):
        if not (base / name).is_dir() or not MONTH_DIR_RE.fullmatch(name):
            continue  # a folder not named like a month is not the journal's business
        if not _real_month(name):
            findings.append(
                Finding("journal-index", posixpath.join(directory, name), f"{name} is not a month (01 to 12)")
            )
            continue
        for inner in sorted(ctx.listing(base / name)):
            rel = posixpath.join(directory, name, inner)
            if not (base / name / inner).is_dir() and not ctx.has(rel):  # a file the markdown corpus never sees
                findings.append(
                    Finding(
                        "journal-index",
                        rel,
                        "a month folder holds new-form session files only; nothing else, of any kind",
                    )
                )
                continue
            if (base / name / inner).is_dir():
                findings.append(
                    Finding(
                        "journal-index", posixpath.join(directory, name, inner), "nothing nests below a month folder"
                    )
                )
    start = ctx.journal_rules_day
    if start is not None:
        for rel in _session_files(ctx):
            name = posixpath.basename(rel)
            if journal_file_form(name) == "old" and _real_day(name[:10]) is not None and name[:10] >= start:
                findings.append(
                    Finding(
                        "journal-index",
                        rel,
                        f"a session file dated {start} or later is named YYYY-MM-DD-<login>-HHMM.md, in its month "
                        "folder (checks.journal_rules_from in framework.toml)",
                    )
                )
    return findings


def _last_updated(ctx: Context, rel: str | None = None) -> tuple[str, date | None] | None:
    """A handoff's ``Last updated`` token and its date (``None`` if it is not a real ``YYYY-MM-DD`` day); ``None`` if
    the file has no such line. ``rel`` is the shared handoff unless a per-login one is named."""
    match = _LAST_UPDATED_RE.search(prose(ctx.text(rel or ctx.docs.handoff)))
    if match is None:
        return None
    token = match.group(1).strip("*_.,;:")
    return token, (_real_day(token) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", token) else None)


def _people_files(ctx: Context) -> list[str]:
    """The markdown files directly inside the people directory, sorted: each is meant to be one login's handoff."""
    return sorted(rel for rel in ctx.files if _in_scope(rel, ctx.docs.handoff_people_dir, False))


def _extension_base(ctx: Context, rel: str) -> str | None:
    """The base ``rel``'s name claims, ``<dir>/<name>.md`` for a governed ``<dir>/<name>-project.md``, or ``None`` when
    ``rel`` is not an extension's name: outside the governed directories, or in the journal, the board or the per-login
    handoff directory, where a name is a session, a ticket or a login (a login may end in ``-project``). The match is
    case-exact, as the ``links`` check is: ``One-project.md`` claims ``One.md``."""
    docs = ctx.docs
    if not any(_in_dir(rel, d) for d in docs.governed_dirs):
        return None
    if any(_in_dir(rel, d) for d in (docs.journal_dir, docs.board_dir, docs.handoff_people_dir)):
        return None
    match = _EXTENSION_RE.fullmatch(posixpath.basename(rel))
    if match is None:
        return None
    return posixpath.join(posixpath.dirname(rel), match.group("base") + ".md")


def check_extension_base(ctx: Context) -> list[Finding]:
    """An extension sits beside the base it is named for.

    A project adds its rules to a managed standard in ``<name>-project.md`` beside ``<name>.md`` (the ledger's
    ``failure-modes-project.md`` is the seeded one). The base's sentence names that file, and nothing else reaches it:
    an extension with no base beside it, because the base's name was misspelled or the file was put in another folder,
    is a document no reader is led to and no release can tell from a stray one. The journal, the board and the per-login
    handoff directories are their own checks' (a login may end in ``-project``). A document that is not an extension and
    whose slug happens to end in ``-project`` is read as one: the detail says to rename it.
    """
    return [
        Finding(
            "extension-base",
            rel,
            f"extends {posixpath.basename(base)}, which is not beside it; name the base exactly, move this file next "
            "to it, or, if this is not an extension, rename it so its name does not end in -project",
        )
        for rel in sorted(ctx.files)
        if (base := _extension_base(ctx, rel)) is not None and not ctx.has(base)
    ]


def _handoff_owner(rel: str) -> tuple[str, str | None] | None:
    """Whose handoff a file in the people folder is: ``(login, None)`` for ``<login>.md``, ``(login, lane)`` for a lane
    handoff ``<login>.<lane>.md``, or ``None`` when the name is neither (a login longer than ``LOGIN_MAX``, or a lane
    that is not ``fc.is_lane``: upper-case, a name Windows reserves, or ``none``)."""
    name = posixpath.basename(rel)
    match = _LOGIN_FILE_RE.fullmatch(name)
    if match is not None:
        return (match.group("login"), None) if len(match.group("login")) <= fc.LOGIN_MAX else None
    match = _LANE_FILE_RE.fullmatch(name)
    if match is None or len(match.group("login")) > fc.LOGIN_MAX or not fc.is_lane(match.group("lane")):
        return None
    return match.group("login"), match.group("lane")


def _dated_people_handoffs(ctx: Context) -> list[tuple[str, str, str | None, str]]:
    """The handoffs in the people folder that are readable, named for a login or a lane and dated with a real day, as
    ``(path, login, lane or None, the Last updated token)``. Everything else in the directory is the ``handoff``
    check's or the corpus check's finding, so ``journal-day`` reads only these."""
    found: list[tuple[str, str, str | None, str]] = []
    for rel in _people_files(ctx):
        owner = _handoff_owner(rel)
        if owner is None or rel not in ctx.texts:
            continue
        updated = _last_updated(ctx, rel)
        if updated is not None and updated[1] is not None:
            found.append((rel, owner[0], owner[1], updated[0]))
    return found


def _session_day_and_login(rel: str) -> tuple[str, str | None] | None:
    """A session file's day and, for a new-form file, its login; ``None`` when the day in the name is not a real day
    (``journal-index`` says so; it must not satisfy a handoff's date by sorting above every real one)."""
    name = posixpath.basename(rel)
    if _real_day(name[:10]) is None:
        return None
    match = NEW_SESSION_RE.match(name)
    return name[:10], (match.group("login") if match else None)


def check_journal_day(ctx: Context) -> list[Finding]:
    """The day the handoff was last updated has a journal file: the newest session file's date is that date or later,
    and a dated handoff with no session file at all is a finding. A handoff with no usable date is ``handoff``'s."""
    if not ctx.module_on("journal"):
        return []
    findings: list[Finding] = []
    sessions = [found for rel in _session_files(ctx) if (found := _session_day_and_login(rel)) is not None]
    dates = sorted(day for day, _ in sessions)
    updated = _last_updated(ctx) if ctx.docs.handoff in ctx.texts else None
    if updated is None or updated[1] is None:
        pass  # no usable shared date: the handoff check's finding; the per-login files below are dated on their own
    elif not dates:
        findings.append(
            Finding("journal-day", ctx.docs.handoff, f"last updated {updated[0]} but there is no journal session file")
        )
    elif dates[-1] < updated[0]:
        findings.append(
            Finding(
                "journal-day",
                ctx.docs.handoff,
                f"last updated {updated[0]} but the newest journal file is {dates[-1]}; "
                "a new day starts a new session file",
            )
        )
    # a per-login handoff is held to every new-form file of its login, lanes included: it holds the context across the
    # person's lanes. A lane handoff is held to its lane's files; a retired lane's is not (retiring it rewrites its
    # Status on a day the lane did not work), nor is any lane handoff with no roster (``handoff`` reports the file).
    people = {person.login.casefold(): person for person in ctx.people}
    keyed: list[tuple[str, tuple[str, str | None]]] = []  # (day, key) of each new-form session file
    for rel in _session_files(ctx):
        found = _session_day_and_login(rel)
        if found is not None and found[1] is not None:
            keyed.append((found[0], _session_key(found[1], ctx.text(rel))))
    for rel, login, lane, own in _dated_people_handoffs(ctx):
        if lane is None:
            mine = sorted(day for day, (who, _) in keyed if who == login.casefold())
            none_yet = f"@{login} has no new-form journal file"
            newest = f"@{login}'s newest journal file is"
        else:
            person = people.get(login.casefold())
            if person is None or person.lane_status(lane) == "retired":
                continue
            mine = sorted(day for day, key in keyed if key == (login.casefold(), lane.casefold()))
            none_yet = f"@{login}'s lane {lane} has no new-form journal file"
            newest = f"the newest journal file of @{login}'s lane {lane} is"
        if not mine:
            findings.append(
                Finding(
                    "journal-day",
                    rel,
                    f"last updated {own} but {none_yet}; the session that writes a handoff writes its journal file",
                )
            )
        elif mine[-1] < own:
            findings.append(
                Finding(
                    "journal-day",
                    rel,
                    f"last updated {own} but {newest} {mine[-1]}; a new day starts a new session file",
                )
            )
    return findings


def check_lane_handoff(ctx: Context) -> list[Finding]:
    """With ``checks.lane_rules_from`` a day (``Context.lane_rules_day``), each session that works writes its handoff
    the day it works: a live lane's ``<login>.<lane>.md``, and the bare login's ``<login>.md`` once its row declares a
    lane, live or retired (the owner, 2026-12-15: "hold bare login only when lanes declared"). A handoff that is
    missing, or dated before the newest session file of its group that day or later, is a finding.

    Not held: a retired lane, a lane on no row (``journal-author``'s), a row with no lanes, a login off the roster, a
    repository with no roster, an unreadable session file or handoff (the corpus check's), and a handoff with no real
    ``Last updated`` day (``handoff``'s). Silent with no key, ``off``, or the journal module off.
    """
    start = ctx.lane_rules_day
    if start is None or not ctx.people:
        return []
    rows = {person.login.casefold(): person for person in ctx.people}
    newest: dict[tuple[str, str | None], tuple[str, str]] = {}  # key -> (day, rel), the later name on a tie
    for rel in _session_files(ctx):
        found = _session_day_and_login(rel)
        if found is None or found[1] is None or found[0] < start or rel not in ctx.texts:
            continue
        key = _session_key(found[1], ctx.text(rel))
        if key not in newest or (found[0], rel) > newest[key]:
            newest[key] = (found[0], rel)
    # an unreadable handoff exists: it is the corpus check's finding, never called missing here
    unreadable = [rel for rel in ctx.unreadable if _in_scope(rel, ctx.docs.handoff_people_dir, False)]
    handoffs = {
        (owner[0].casefold(), owner[1].casefold() if owner[1] else None): rel
        for rel in [*_people_files(ctx), *unreadable]
        if (owner := _handoff_owner(rel)) is not None
    }
    directory = ctx.docs.handoff_people_dir
    findings: list[Finding] = []
    for (login_key, lane), (day, rel) in sorted(newest.items(), key=lambda item: (item[0][0], item[0][1] or "")):
        person = rows.get(login_key)
        if person is None:
            continue
        if lane is not None:
            status = person.lane_status(lane)
            if status != "live":
                continue
            lane = next(name for name in person.lanes if name.casefold() == lane)  # spelled as the row spells it
            path = f"{directory}/{person.login}.{lane}.md"
            missing = (
                f"@{person.login}'s lane {lane} has a session file, {rel}, and no handoff: a lane's session writes "
                "its own handoff the day it works"
            )
            whose, when = f"@{person.login}'s lane {lane}", "the lane works"
        else:
            if not person.lanes and not person.retired_lanes:
                continue
            path = f"{directory}/{person.login}.md"
            missing = (
                f"@{person.login} has a session file, {rel}, with no lane, and no handoff: a session writes its own "
                "handoff the day it works"
            )
            whose, when = f"@{person.login} with no lane", "the session works"
        handoff = handoffs.get((login_key, lane))
        if handoff is None:
            findings.append(Finding("lane-handoff", path, missing))
            continue
        updated = _last_updated(ctx, handoff)
        if updated is None or updated[1] is None:
            continue  # no real day (the handoff check's finding), or unreadable (the corpus check's)
        if updated[0] < day:
            findings.append(
                Finding(
                    "lane-handoff",
                    handoff,
                    f"last updated {updated[0]}, before the newest session file of {whose}, {rel} ({day}): rewrite "
                    f"the handoff the day {when}",
                )
            )
    return findings


#: Commit authors whose branch needs no journal file: a bot holds no session. The ones whose own sign-off CI accepts
#: (``check_commit_msg.BOTS``; a test holds the two equal). An author's name is text anyone can write: forging one
#: skips a journal entry and nothing else, and the pull request shows the author.
BOT_AUTHORS = ("dependabot[bot]",)


def check_journal_branch(ctx: Context) -> list[Finding]:
    """A branch whose commits change anything adds or edits a journal session file in those commits (#303).

    ``journal-day`` asks that the day has a file, which another session's file satisfies; this asks that the branch
    brought one. A session file counts when it is in the tree and in its place (a deleted one or a stray file does
    not), whether a commit changed it or the index holds it: the pre-commit hook runs this before the commit
    exists, and a branch with a commit and no entry must be able to commit one. Staged work that is no session file
    changes nothing. Silent with the journal module off, with no base or no answer from git, on a branch with no
    commit of its own (the default branch included), and on a branch every commit of which a bot in
    ``BOT_AUTHORS`` wrote.
    """
    changed = ctx.branch_changed
    if not ctx.module_on("journal") or not changed:
        return []
    if ctx.branch_authors and ctx.branch_authors <= frozenset(BOT_AUTHORS):
        return []
    present = frozenset(ctx.files)
    if any(rel in present and well_placed(rel, ctx.docs.journal_dir) for rel in changed | ctx.branch_staged):
        return []
    return [
        Finding(
            "journal-branch",
            ctx.docs.journal_dir,
            f"this branch's commits change {len(changed)} file(s) and no journal session file: the session that does "
            "the work writes its own entry, and another session's file for the day does not stand in for it; add or "
            "append to one and commit it",
        )
    ]


# The authorship grammar. A journal file is text from outside the check, so a line is cut with string methods and a
# bounded length, never matched by a pattern that can backtrack on whitespace (a 4,000-space line stalled the gate).
_LINE_MAX = 1000
_BY_PREFIX, _AGENT_PREFIX, _SAID_BY_PREFIX, _SUMMARY_PREFIX = "**By:**", "**Agent:**", "**Said by:**", "**Summary:**"
_BY_LOGINS_RE = re.compile(rf"@{fc.LOGIN_PATTERN}(?:,[ \t]*@{fc.LOGIN_PATTERN})*")
_AT_LOGIN_RE = re.compile(rf"@({fc.LOGIN_PATTERN})")
_QUOTE_TAG_RE = re.compile(
    rf"(?:(?:[-*+]|[0-9]+[.)])[ \t]+)?@({fc.LOGIN_PATTERN}):"
)  # on a line with its indent removed
#: The longest value of a line in a session file's header: the summary's and each intent line's.
HEADER_LINE_MAX = 200
SUMMARY_MAX = HEADER_LINE_MAX
_CLOSING_HASHES_RE = re.compile(r"(?:^|[ \t])#+$")  # a heading's optional closing sequence (CommonMark)


def _entry_title(line: str) -> str | None:
    """The title of a ``###`` entry heading (up to three spaces of indent, as CommonMark allows), else ``None``. A
    ``###`` with nothing after it is a heading with the title ``""``, as CommonMark reads it."""
    bare = line.lstrip(" ")
    if len(line) - len(bare) > 3:
        return None
    if bare.rstrip(" \t") == "###":
        return ""
    if not bare.startswith(("### ", "###\t")):
        return None
    return bare[4:].strip().rstrip("#").strip() or bare[4:].strip()


def _level_two_title(line: str) -> str | None:
    """The title of a ``##`` heading (up to three spaces of indent), else ``None``. In a session file it is never an
    entry: ``journal-author`` reads ``###`` entries only, so what follows one would escape its checks (#180, #181).

    As CommonMark reads it: a bare ``##`` is a heading with an empty title, and a closing run of ``#`` counts only after
    a space (``## A ##`` is titled ``A``, ``## C#`` is titled ``C#``, ``## ##`` is empty)."""
    bare = line.lstrip(" ")
    rest = bare[2:]
    if len(line) - len(bare) > 3 or not bare.startswith("##") or (rest and rest[0] not in " \t"):
        return None
    title = rest.strip()
    closing = _CLOSING_HASHES_RE.search(title)
    return title[: closing.start()].strip() if closing else title


def _after(prefix: str, line: str) -> str | None:
    """What follows ``prefix`` on ``line`` (stripped), or ``None`` if the line does not start with it."""
    bare = line.strip()
    return bare[len(prefix) :].strip() if bare.startswith(prefix) else None


def _read_by(line: str) -> tuple[tuple[str, str], None] | tuple[None, str]:
    """``line`` read as a ``**By:** @login[, @login][ \u00b7 **Agent:** ...]`` line: ``((logins, agent), None)``, the
    agent ``""`` when there is no agent part, or ``(None, detail)`` saying which part is wrong, worded to follow
    ``entry '<title>'``.

    The ``\u00b7 **Agent:** ...`` part is left off when a person wrote the entry alone (issue 479); a ``\u00b7`` that is
    there still needs agent text after it, so a half-written line is a finding."""
    rest = _after(_BY_PREFIX, line)
    if rest is None:
        return None, " has no **By:** @login line as its first line"
    if len(rest) > _LINE_MAX:
        return None, f": its **By:** line is longer than {_LINE_MAX} characters"
    by, dot, tail = rest.partition("\u00b7")
    if not dot and _AGENT_PREFIX in by:
        return None, ": its **By:** line has **Agent:** with no \u00b7 before it"
    if not _BY_LOGINS_RE.fullmatch(by.strip()):
        return None, ": its **By:** line's logins are not @login[, @login]"
    agent = _after(_AGENT_PREFIX, tail) if dot else ""
    if not dot:
        return (by.strip(), ""), None
    if not agent:
        return None, (
            ": its **By:** line has a \u00b7 with no **Agent:** text after it"
            " (leave both off when a person wrote the entry alone)"
        )
    return (by.strip(), agent), None


def _by_line(line: str) -> tuple[str, str] | None:
    """The logins text and the agent text of a well-formed By line, else ``None`` (``_read_by`` says why)."""
    return _read_by(line)[0]


def session_summary(text: str) -> str | None:
    """The text of the ``**Summary:**`` line in a session file's header (before its first ``###`` entry, outside code
    fences), stripped; ``None`` if there is no such line. It may be empty or longer than ``SUMMARY_MAX``: the caller
    judges that. The index renderer and ``journal-author`` both read it here, so they cannot disagree."""
    for _, line in prose_lines(text)[0]:
        if _entry_title(line) is not None:
            return None
        found = _after(_SUMMARY_PREFIX, line)
        if found is not None:
            return found
    return None


_LANE_PREFIX = "**Lane:**"


def session_lanes(text: str) -> tuple[str, ...]:
    """Every ``**Lane:**`` value in a session file's header (before its first ``###`` entry, outside code fences and
    comments), stripped, in order; read as ``session_summary`` reads its line. Empty values are kept: the caller judges
    them."""
    found: list[str] = []
    for _, line in prose_lines(text)[0]:
        if _entry_title(line) is not None:
            break
        value = _after(_LANE_PREFIX, line)
        if value is not None:
            found.append(value)
    return tuple(found)


def file_lane(text: str) -> str | None:
    """The lane a session file works, the key the checks group it by: its first ``**Lane:**`` value, casefolded, or
    ``None`` (the bare login) when it has none or the value is empty."""
    lanes = session_lanes(text)
    return lanes[0].casefold() if lanes and lanes[0] else None


def _session_key(login: str, text: str) -> tuple[str, str | None]:
    """The key that ``journal-day``, ``journal-intent`` and ``lane-handoff`` group a session file by: its login,
    casefolded, and its lane (``file_lane``)."""
    return login.casefold(), file_lane(text)


#: The intent lines of a session file's header, in the order a file gives them: what is being built, for whom and why,
#: what done means, and then a ``This session`` and its ``Outcome`` for each slice.
INTENT_NAMES = ("Building", "For and why", "Done means", "This session", "Outcome")
_SLICE, _OUTCOME = "This session", "Outcome"
_OPEN = "open"


@dataclass(frozen=True)
class Intent:
    """The intent lines of one session file's header: ``(name, value)`` in the order written, values stripped. A value
    may be empty or longer than ``HEADER_LINE_MAX``, and a name may be there twice or not at all: the caller judges."""

    lines: tuple[tuple[str, str], ...]

    def all(self, name: str) -> tuple[str, ...]:
        """Every value given for ``name``, in order."""
        return tuple(value for found, value in self.lines if found == name)

    @property
    def slices(self) -> tuple[tuple[str, str], ...]:
        """``(slice, outcome)`` pairs in order. A ``This session`` line opens a pair; an ``Outcome`` line closes the
        open pair that has no outcome yet, and is in no pair otherwise; a pair never closed has the outcome ``""``."""
        pairs: list[tuple[str, str]] = []
        closed = True
        for name, value in self.lines:
            if name == _SLICE:
                pairs.append((value, ""))
                closed = False
            elif name == _OUTCOME and not closed:
                pairs[-1] = (pairs[-1][0], value)
                closed = True
        return tuple(pairs)


def session_intent(text: str) -> Intent:
    """The intent lines in a session file's header (before its first ``###`` entry, outside code fences and
    comments), read the way ``session_summary`` reads its line: a name is matched exactly, as ``**<name>:**`` at the
    start of a line. ``journal-intent`` and the index renderer both read them here, so they cannot disagree."""
    found: list[tuple[str, str]] = []
    for _, line in prose_lines(text)[0]:
        if _entry_title(line) is not None:
            break
        for name in INTENT_NAMES:
            value = _after(f"**{name}:**", line)
            if value is not None:
                found.append((name, value))
                break
    return Intent(tuple(found))


def is_open(outcome: str) -> bool:
    """An ``Outcome`` that is the one word ``open``, in any case: with anything else in it, it says more."""
    return outcome.strip().lower() == _OPEN


def _journal_intent_findings(intent: Intent) -> tuple[list[str], bool]:
    """What is wrong with one file's intent lines, as detail strings, and whether its last outcome is ``open`` with
    its pairs in order (the caller then looks for a later file of the same login and lane, ``_session_key``)."""
    problems: list[str] = []
    for name in INTENT_NAMES:
        values = intent.all(name)
        if not values:
            problems.append(f"no **{name}:** line before the first entry")
            continue
        if any(not value for value in values):
            problems.append(f"**{name}:** is empty")
        if any(len(value) > HEADER_LINE_MAX for value in values):
            problems.append(f"**{name}:** is longer than {HEADER_LINE_MAX} characters")
        if len(values) > 1 and name not in (_SLICE, _OUTCOME):
            problems.append(f"**{name}:** appears {len(values)} times: one answer each")
    order = [name for name, _ in intent.lines if name in (_SLICE, _OUTCOME)]
    if not order:
        return problems, False
    if order != [_SLICE, _OUTCOME] * (len(order) // 2):
        said = ", ".join(order)
        problems.append(f"**This session:** and **Outcome:** come in pairs, the slice first; found: {said}")
        return problems, False
    outcomes = [outcome for _, outcome in intent.slices]
    for number, outcome in enumerate(outcomes[:-1], start=1):
        if is_open(outcome):
            problems.append(f"the **Outcome:** of slice {number} is open, and a later slice was started")
    return problems, is_open(outcomes[-1])


def check_journal_intent(ctx: Context) -> list[Finding]:
    """With ``checks.journal_rules_from`` a day, every new session file (a new-form file in its month folder, dated
    that day or later) says what the session meant to do: the five intent lines in its header, each once filled and
    within ``HEADER_LINE_MAX``, the slices and their outcomes in pairs, and no outcome left ``open`` once a later
    slice, or a later day's file of the same login and lane (``_session_key``), has started. Silent with no day, with
    ``off``, or with the journal module off. It needs no roster.

    A file whose entries name tickets (``_tickets_named``) is held by the ticket rule instead of the login rule:
    ``_still_open_on_tickets`` says when its open outcome is a finding."""
    start = ctx.journal_rules_day
    if start is None:
        return []
    # the key is the login and the lane (_session_key): a lane's open outcome is closed by that lane's later file only
    days: dict[tuple[str, str | None], list[str]] = {}
    dated: list[tuple[str, str, str, str | None]] = []
    for rel in _session_files(ctx):
        day_and_login = _session_day_and_login(rel)
        if day_and_login is None or day_and_login[1] is None:
            continue
        day, login = day_and_login
        key = _session_key(login, ctx.text(rel))
        days.setdefault(key, []).append(day)
        dated.append((rel, day, login, key[1]))
    named = _tickets_named(ctx, [rel for rel, _, _, _ in dated])
    findings: list[Finding] = []
    held = 0
    for rel, day, login, lane in dated:
        if day < start:
            continue
        held += 1
        problems, still_open = _journal_intent_findings(session_intent(ctx.text(rel)))
        if still_open and named[rel]:
            problem = _still_open_on_tickets(ctx, rel, day, login, lane, dated, named)
            problems += [problem] if problem is not None else []
            still_open = False
        mine = days[(login.casefold(), lane)]
        later = min((other for other in mine if other > day), default=None) if still_open else None
        if later is not None:
            problems.append(
                f"**Outcome:** is still open, and {_whose(login, lane)} has a session file dated {later}: "
                "say whether it landed and what is left"
            )
        findings.extend(Finding("journal-intent", rel, problem) for problem in problems)
    _LOGGER.debug(f"journal-intent: held {held} new session file(s) to the intent lines")
    return findings


def _tickets_named(ctx: Context, rels: list[str]) -> dict[str, frozenset[str]]:
    """The ticket ids each session file in ``rels`` names: the ``Board:`` lines of its entries' headers, each link
    resolved against the tree's ticket files. ``none (reason)`` names none, and a link that reaches no ticket names
    nothing here (``ticket-ref`` reports it). A hand-kept board has no ticket ids, so every file names none."""
    tickets = set(ticket_files(ctx)) if ctx.board_is_directory else set()
    named: dict[str, frozenset[str]] = {}
    for rel in rels:
        ids: set[str] = set()
        for header in entry_headers(ctx.text(rel)) if tickets else ():
            for value in _board_values(header):
                links, _ = board_refs(value)
                ids.update(found for _, dest in links if (found := _ticket_id_of(rel, dest, tickets)) is not None)
        named[rel] = frozenset(ids)
    return named


def _whose(login: str, lane: str | None) -> str:
    """How a ``journal-intent`` detail names the author of a session file: ``@login``, and its lane when it has one."""
    return f"@{login}" if lane is None else f"@{login} (lane {lane})"


def _still_open_on_tickets(
    ctx: Context,
    rel: str,
    day: str,
    login: str,
    lane: str | None,
    dated: list[tuple[str, str, str, str | None]],
    named: dict[str, frozenset[str]],
) -> str | None:
    """Why the open outcome of ``rel`` (dated ``day``, by ``login`` in ``lane``), a file that names tickets, is a
    finding, or ``None``. The first case that holds: (1) a later-day file of the same login and lane names one of the
    same tickets; (2) one of its tickets is done in the tree, and the same login and lane has a session file dated
    after both ``day`` and the ticket's done day, its newest ``log_days`` day (a done ticket with no dated log line
    flags nothing here)."""
    own = sorted(
        (other_day, other)
        for other, other_day, who, their_lane in dated
        if who.casefold() == login.casefold() and their_lane == lane
    )
    for other_day, other in own:
        shared = sorted(named[rel] & named[other])
        if other_day > day and shared:
            return (
                f"**Outcome:** is still open, and {_whose(login, lane)}'s session file dated {other_day} names "
                f"{shared[0]} too: say whether it landed and what is left"
            )
    paths = {ticket_id(path): path for path in ticket_files(ctx)}
    for ticket_name in sorted(named[rel]):
        ticket = read_ticket(ctx, paths[ticket_name])
        done_days = log_days(ctx.text(ticket.rel))
        if not ticket.done or not done_days:
            continue
        after = max(day, max(done_days))
        later = next((other_day for other_day, _ in own if other_day > after), None)
        if later is not None:
            status = ticket.status or ticket.state.split()[0]
            return (
                f"**Outcome:** is still open, and {ticket_name} is {status}; {_whose(login, lane)} has a session "
                f"file dated {later}: say whether it landed and what is left"
            )
    return None


#: Said after a file name's or an entry's login that is not on the roster: a newcomer's first commit can meet this
#: finding (``pre-commit``) before the ``commit-msg`` hook's, so it tells them how to join too.
_JOIN_HINT = (
    "; if this is you and you are new here, from the repository's root: uv run python tools/roster_join.py, then "
    "stage framework.toml and commit again"
)


def _journal_author_findings(rel: str, text: str, roster: frozenset[str]) -> list[str]:
    """What is wrong with the authorship of one new-form session file, as detail strings (none: it is sound)."""
    problems: list[str] = []
    login = NEW_SESSION_RE.match(posixpath.basename(rel))
    if login is not None and login.group("login").lower() not in roster:
        problems.append(f"name's login '{login.group('login')}' is not on the roster{_JOIN_HINT}")
    lines = [line for _, line in prose_lines(text)[0]]
    first_entry = next((i for i, line in enumerate(lines) if _entry_title(line) is not None), len(lines))
    summary = session_summary(text)
    if summary is None:
        problems.append("no **Summary:** line before the first entry")
    elif not summary:
        problems.append("**Summary:** is empty")
    elif len(summary) > SUMMARY_MAX:
        problems.append(f"**Summary:** is longer than {SUMMARY_MAX} characters")
    for position in range(first_entry, len(lines)):
        title = _entry_title(lines[position])
        if title is None:
            continue
        first_two: list[str] = []  # the entry's first two non-blank lines: the By line and an optional Said by line
        for after in range(position + 1, len(lines)):  # by index: a slice would copy the rest of the file per entry
            line = lines[after]
            if _entry_title(line) is not None:
                break
            if line.strip():  # a higher-level heading is a non-blank line too, so it is never mistaken for a By line
                first_two.append(line)
                if len(first_two) == 2:
                    break
        by, fault = _read_by(first_two[0] if first_two else "")
        if by is None:
            problems.append(f"entry '{title}'{fault}")
            continue
        named = _AT_LOGIN_RE.findall(by[0])
        said = _after(_SAID_BY_PREFIX, first_two[1]) if len(first_two) > 1 else None
        if said is not None:
            named += _AT_LOGIN_RE.findall(
                said
            )  # the whole value: the login pattern is linear, a cut would hide a login
        problems += [
            f"entry '{title}': '@{n}' is not on the roster{_JOIN_HINT}" for n in named if n.lower() not in roster
        ]
    problems += [
        f"'{f'## {title}' if title else '##'}' is not an entry heading: an entry is a ### heading"
        for title in map(_level_two_title, lines)
        if title is not None
    ]
    for line in lines:
        tag = _QUOTE_TAG_RE.match(line.lstrip(" \t"))
        if tag is not None and tag.group(1).lower() not in roster:
            problems.append(f"'@{tag.group(1)}:' tags a quote with a login not on the roster")
    return problems


#: The longest value a ``Lane`` finding quotes whole; a longer one is cut to this and ``...``.
_LANE_QUOTE_MAX = 40
_LANE_NEAR_MISS = "**Lane**:"


def _lane_line_findings(login: str, text: str, person: fc.Person | None) -> list[str]:
    """What is wrong with the ``**Lane:**`` lines of one new-form session file by ``login``, as detail strings. Each
    value is judged: empty, not a lane's name (casefolded, as the key reads it), or not on ``person``'s row (a retired
    lane passes: its old files stay valid). ``person`` is ``None`` for a login off the roster, whose name the
    authorship findings already report."""
    problems: list[str] = []
    lanes = session_lanes(text)
    if len(lanes) > 1:
        problems.append(f"**Lane:** appears {len(lanes)} times: a session file works one lane")
    for value in lanes:
        if not value:
            problems.append("**Lane:** is empty: name the lane, or leave the line out for the bare login")
        elif value.casefold() in fc.RESERVED_LANES:
            problems.append(f"**Lane:** '{value}' means the bare login: leave the line out")
        elif value.casefold() in fc.WINDOWS_RESERVED:
            problems.append(
                f"**Lane:** '{value}' is a name Windows reserves, so no lane takes it: "
                "name the lane, or leave the line out"
            )
        elif not fc.is_lane(value.casefold()):
            shown = value if len(value) <= _LANE_QUOTE_MAX else value[:_LANE_QUOTE_MAX] + "..."
            problems.append(f"**Lane:** '{shown}' is not a lane's name: write the name alone, with no marks")
        elif person is not None and person.lane_status(value) is None:
            live = ", ".join(person.lanes) or "none"
            problems.append(f"**Lane:** '{value}' is not a lane of @{login} (lanes on its [[people]] row: {live})")
    for _, line in prose_lines(text)[0]:
        if _entry_title(line) is not None:
            break
        if _after(_LANE_NEAR_MISS, line) is not None:
            problems.append("**Lane**: is written with the colon inside the bold: **Lane:** <lane>")
    return problems


def check_journal_author(ctx: Context) -> list[Finding]:
    """Every entry of a new-form session file names its author, and every login it names is on the roster.

    Silent unless the journal module is on and the configuration has a ``[[people]]`` roster: a repository that has
    none pays nothing. Reads new-form files only (``YYYY-MM-DD-<login>-HHMM.md``); the old form's author is the owner.
    ``Agent:`` is never read beyond being present: an agent is a tool, not a person. From ``checks.lane_rules_from``'s
    day, a file's ``**Lane:**`` lines are judged too (``_lane_line_findings``).
    """
    if not ctx.module_on("journal") or not ctx.people:
        return []
    roster = frozenset(person.login.lower() for person in ctx.people)
    rows = {person.login.casefold(): person for person in ctx.people}
    lane_day = ctx.lane_rules_day
    findings: list[Finding] = []
    for rel in _session_files(ctx):
        if journal_file_form(posixpath.basename(rel)) != "new":
            continue
        findings += [Finding("journal-author", rel, d) for d in _journal_author_findings(rel, ctx.text(rel), roster)]
        dated = _session_day_and_login(rel)
        if lane_day is None or dated is None or dated[1] is None or dated[0] < lane_day:
            continue
        lane_problems = _lane_line_findings(dated[1], ctx.text(rel), rows.get(dated[1].casefold()))
        findings += [Finding("journal-author", rel, d) for d in lane_problems]
    return findings


def _heading_matches(line: str, name: str) -> bool:
    """``line`` is the heading ``name``, allowing closing ``#`` marks and trailing words (``## Gates (owner)``)."""
    heading = line.strip().rstrip("#").rstrip()
    if heading == name:
        return True
    return heading.startswith(name) and not heading[len(name)].isalnum()


def ticket_file_name(name: str) -> tuple[str, str] | None:
    """``(day, slug)`` of a ticket file's name, or ``None`` when the name has another shape; the day and the slug's
    length are judged by the ``board`` check, not here."""
    match = _TICKET_FILE_RE.fullmatch(name)
    return (match.group("day"), match.group("slug")) if match else None


def ticket_id(rel: str) -> str:
    """A ticket's id: its file name without ``.md``, a child's as a top-level ticket's (ids are unique on the board)."""
    name = posixpath.basename(rel)
    return name[: -len(".md")] if name.endswith(".md") else name


@dataclass(frozen=True)
class Ticket:
    """One ticket file as read: its title, its header lines, and what was wrong with its shape."""

    rel: str
    day: str
    slug: str
    title: str
    lines: dict[str, str]
    problems: tuple[str, ...] = ()
    #: Header-named lines (``**Waits on:** ...``) found below the header, in the body: the first of each name, in the
    #: order written, whether or not the header has the name too.
    below: dict[str, str] = field(default_factory=dict)
    #: The body's level-two headings, as written (``## Acceptance criteria``), in order.
    headings: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return ticket_id(self.rel)

    @property
    def section(self) -> str:
        return self.lines.get("Section", "").strip().lower()

    @property
    def owner(self) -> str:
        return self.lines.get("Owner", "").strip()

    @property
    def state(self) -> str:
        return self.lines.get("State", "").strip()

    @property
    def done(self) -> bool:
        return _DONE_RE.match(self.state) is not None

    @property
    def status(self) -> str | None:
        """The ticket status ``State`` opens with, spelled as ``TICKET_STATUSES`` spells it, or ``None``."""
        match = _STATUS_RE.match(self.state)
        if match is None:
            return None
        word = " ".join(match.group("word").split()).lower()
        return next(s for s in TICKET_STATUSES if s.lower() == word)

    @property
    def new_form(self) -> bool:
        """The ticket carries a line or a section the pipeline's best added, or a declared line: it was written after
        the change, so the rules that read a missing line hold it. A ticket with none of them passes every one."""
        added = set(NEW_TICKET_NAMES)
        if any(name in added or name not in TICKET_NAMES for name in self.lines):
            return True
        return any(_heading_matches(h, wanted) for h in self.headings for wanted in NEW_TICKET_HEADINGS)


def parse_ticket(
    rel: str, text: str, declared: Collection[str] = (), *, marker_size: int = CONFLICT_MARKER_SIZE
) -> Ticket:
    """Read a ticket file: the title is the first ``# `` heading, the header the run of ``**Name:** value`` lines
    directly after it (blank lines before the first allowed; the first blank line after it ends the header), and the
    body is the rest. A missing title, an unknown name and a name given twice are problems the ``board`` check reports;
    the rules per section are ``ticket_problems``'s. ``declared`` are the names the modules declare (``ticket_field``),
    known as the core names are. A line in the body that reads as a header line with a known name is kept in
    ``below``, so a check that reads one header line can still find it there (#294) and the ``board`` check can refuse
    it (#308); a line indented four spaces or a tab is code or a list's continuation, and is not kept. A conflict
    marker (``conflict_markers``, at the ticket file's ``marker_size``, its ``conflict-marker-size``) is a problem
    naming its line: a merge left unfinished in a ticket is not read as the ticket's text, so the board page lists it
    among its warnings (#581)."""
    name = posixpath.basename(rel)
    day, slug = ticket_file_name(name) or ("", "")
    known = (*TICKET_NAMES, *declared)
    lines = [line for _, line in prose_lines(text)[0]]
    title, problems, header = "", [], {}
    start = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
    if start is None:
        problems.append("no title: the first line is `# <the ticket>`")
        start = -1
    else:
        title = lines[start][2:].strip()
    rest = lines[start + 1 :]
    end = len(rest)
    for index, line in enumerate(rest):
        if not line.strip():
            if header:
                end = index
                break  # a blank line after the header ends it; the body follows
            continue
        match = _TICKET_LINE_RE.match(line.strip())
        if match is None:
            end = index
            break
        key = " ".join(match.group("name").split())
        canonical = next((n for n in known if n.lower() == key.lower()), None)
        if canonical is None:
            problems.append(
                f"unknown header line `{key}` (one of {', '.join(known)}); a typo would drop a required line"
            )
        elif canonical in header:
            problems.append(f"`{canonical}` is given twice")
        else:
            header[canonical] = match.group("value").strip()
    below: dict[str, str] = {}
    headings: list[str] = []
    for line in rest[end:]:
        if line.startswith("## "):
            headings.append(line.strip())
        if line.startswith(("    ", "\t")):
            continue  # indented code, or a list item's continuation: an example, not the ticket's data
        match = _TICKET_LINE_RE.match(line.strip())
        if match is None:
            continue
        key = " ".join(match.group("name").split())
        canonical = next((n for n in known if n.lower() == key.lower()), None)
        if canonical is not None:
            below.setdefault(canonical, match.group("value").strip())
    problems += [
        f"a conflict marker at line {number} (`{marker}`): the merge was not finished; resolve it"
        for number, marker in conflict_markers(text, size=marker_size)
    ]
    return Ticket(rel, day, slug, title, header, tuple(problems), below, tuple(headings))


def ticket_marker_size(root: Path, rel: str, text: str, run: GitRunner | None = None) -> int:
    """The ``conflict-marker-size`` to read the ticket file ``rel`` (its ``text``) at, for a reader with no
    ``Context`` (the board page): git is asked (``marker_sizes``) only when the text has a candidate line
    (``MARKER_RUN``), and a git that cannot answer (no work tree, a failure) leaves git's 7, at which the ticket's
    markers are found, never hidden."""
    if not MARKER_RUN.search(text):
        return CONFLICT_MARKER_SIZE
    try:
        return marker_sizes(root, (rel,), run_git if run is None else run).get(rel, CONFLICT_MARKER_SIZE)
    except BaseError as e:
        _LOGGER.warning(f"{rel}: its conflict-marker-size is git's 7, since git could not say ({e})")
        return CONFLICT_MARKER_SIZE


def _login_problem(value: str, what: str, logins: set[str], *, none_allowed: bool) -> str | None:
    """Why ``value`` is not an acceptable ``@login`` (or ``none``) for ``what``, or ``None``."""
    if value == "none":
        return None if none_allowed else f"`{what}` must be a login (@login), not none"
    match = _LOGIN_AT_RE.match(value)
    if match is None or len(match.group("login")) > fc.LOGIN_MAX:
        return f"`{what}` is {value!r}, not @login" + ("" if not none_allowed else " or none")
    if logins and match.group("login").lower() not in logins:
        return f"`{what}` names @{match.group('login')}, who is not on the roster ([[people]] in framework.toml)"
    return None


def ticket_problems(
    ticket: Ticket, logins: set[str], declared: Collection[str] = (), scheme: ts.ChildIds | None = None
) -> list[str]:
    """Everything wrong with a ticket file's name and header under the rules of its section, and any header line written
    below its body, which nothing reads (#308). A ``declared`` line's section is ``ticket-field``'s to judge, not this
    one's. ``scheme`` is a child's id scheme when its parent's module declares one; the name is held to it instead of
    ``YYYY-MM-DD-<slug>``."""
    problems = list(ticket.problems)
    for name in ticket.below:
        if name in ticket.lines:
            problems.append(
                f"`{name}` is given again below the body, where nothing reads it; remove the one in the body"
            )
        else:
            problems.append(
                f"`{name}` is below the body, where nothing reads it; move it up into the header, which "
                "ends at its first blank line or at a line that is not a header line (a header line wrapped onto "
                "two ends it)"
            )
    if scheme is not None:
        if scheme.regex.fullmatch(ticket.id) is None:
            problems.append(f"not a child ticket file: the name is its folder's scheme, `{scheme.pattern}`, and `.md`")
    elif not ticket.day:
        problems.append(
            "not a ticket file: the name is `YYYY-MM-DD-<slug>.md` (a real day; the slug lowercase letters, digits and "
            "single hyphens)"
        )
    else:
        if _real_day(ticket.day) is None:
            problems.append(f"the day {ticket.day} in the name is not a real day")
        if len(ticket.slug) > TICKET_SLUG_MAX:
            problems.append(f"the slug is {len(ticket.slug)} characters; the limit is {TICKET_SLUG_MAX}")
    section = ticket.section
    if "Section" not in ticket.lines:
        problems.append("no `**Section:**` line (gate, now, next, blocked or icebox)")
        return problems
    if section not in BOARD_SECTIONS:
        problems.append(f"`Section` is {ticket.lines['Section']!r}, not one of {', '.join(BOARD_SECTIONS)}")
        return problems
    done = bool(_DONE_RE.match(ticket.lines.get("State", "").strip()))
    for name in _TICKET_REQUIRED[section]:
        if name == "Cost" and done:  # a done ticket's cost is moot; one it keeps is still read below (#100)
            continue
        if name not in ticket.lines:
            article = "an" if section[0] in "aeiou" else "a"
            problems.append(f"no `**{name}:**` line, which {article} {section} ticket needs")
    for name in ticket.lines:
        if name in declared:
            continue
        if name not in _TICKET_REQUIRED[section] and name not in _TICKET_ALLOWED[section]:
            problems.append(f"`{name}` is not allowed on a {section} ticket")
    if "Owner" in ticket.lines:
        found = _login_problem(ticket.owner, "Owner", logins, none_allowed=section in ("gate", "icebox"))
        if found:
            problems.append(found)
    if "Decider" in ticket.lines and section == "gate":
        found = _login_problem(ticket.lines["Decider"].strip(), "Decider", logins, none_allowed=False)
        if found:
            problems.append(found)
    if "Was owned by" in ticket.lines:
        for part in [p.strip() for p in ticket.lines["Was owned by"].split(",") if p.strip()]:
            found = _login_problem(part, "Was owned by", logins, none_allowed=False)
            if found:
                problems.append(found)
    cost = ticket.lines.get("Cost", "").strip()
    if "Cost" in ticket.lines and not (_COST_RE.match(cost) or _UNSIZED_RE.match(cost)):
        problems.append(
            f"`Cost` is {ticket.lines['Cost']!r}; it needs a number or a range and a unit (`2 d`, `½ d`, `1 to 2 w`), "
            "then optionally an explanation, or `unsized: <reason>` when no one can size it yet"
        )
    if "Raised" in ticket.lines:
        raised = ticket.lines["Raised"].strip()
        unrecorded = _RAISED_UNRECORDED_RE.match(raised)
        if unrecorded:
            if _real_day(unrecorded.group(1)) is None:
                problems.append(f"`Raised` says converted on {unrecorded.group(1)}, which is not a real day")
        elif not _RAISED_LINK_RE.match(raised):
            problems.append(
                "`Raised` is not a markdown link to where the idea was said (or `unrecorded (converted YYYY-MM-DD)` "
                "on a converted ticket)"
            )
    if "State" in ticket.lines and not ticket.state:
        problems.append("`State` is empty")
    return problems


# ---- the board's folders: a parent ticket's children (1.3)
def _child_folder(rel: str, board_dir: str) -> str | None:
    """The parent id whose folder ``rel`` is directly in (``<board_dir>/<parent id>/<name>``), or ``None``."""
    if not _in_scope(rel, board_dir, True):
        return None
    parts = rel[len(board_dir) + 1 :].split("/")
    return parts[0] if len(parts) == 2 else None


def child_scheme(schema: ts.TicketSchema, parent_text: str | None) -> ts.ChildIds | None:
    """The id scheme of the children of a parent ticket whose text is ``parent_text``: its module's when the parent's
    ``Kind`` is one a module declares with a ``[[child_ids]]`` scheme, else ``None`` (the default scheme,
    ``YYYY-MM-DD-<slug>``).
    A folder with no parent ticket (``None``) has the default scheme."""
    if parent_text is None or not schema.child_ids:
        return None
    kind = parse_ticket("", parent_text, schema.field_names).lines.get("Kind", "")
    return schema.child_ids_for(kind) if kind else None


def is_child_name(name: str, scheme: ts.ChildIds | None) -> bool:
    """``name`` is a child ticket file's name under ``scheme`` (``None``: the default scheme)."""
    if name == "README.md" or not name.endswith(".md"):
        return False
    if scheme is None:
        return ticket_file_name(name) is not None
    return scheme.regex.fullmatch(name[: -len(".md")]) is not None


def _ticket_paths(ctx: Context) -> list[str]:
    board_dir = ctx.docs.board_dir
    top = [
        rel
        for rel in ctx.files
        if _in_scope(rel, board_dir, False) and ticket_file_name(posixpath.basename(rel)) is not None
    ]
    schemes: dict[str, ts.ChildIds | None] = {}
    children: list[str] = []
    for rel in ctx.files:
        parent = _child_folder(rel, board_dir)
        if parent is None:
            continue
        if parent not in schemes:
            parent_rel = posixpath.join(board_dir, f"{parent}.md")
            schemes[parent] = child_scheme(ctx.schema, ctx.texts.get(parent_rel))
        if is_child_name(posixpath.basename(rel), schemes[parent]):
            children.append(rel)
    return sorted(top + children)


def ticket_files(ctx: Context) -> list[str]:
    """The ticket files of the corpus: readable markdown files directly in the board directory whose name is a
    ticket's, and the child tickets in a parent's folder (``<board_dir>/<parent id>/``), named by its scheme."""
    return list(ctx.ticket_paths)


def read_ticket(ctx: Context, rel: str) -> Ticket:
    """``rel`` parsed with the lines the modules declare known."""
    return parse_ticket(
        rel, ctx.text(rel), ctx.schema.field_names, marker_size=ctx.marker_sizes.get(rel, CONFLICT_MARKER_SIZE)
    )


def _board_entries(ctx: Context) -> list[str]:
    """Everything in the board directory, listed from disk (the corpus is markdown, so a stray file of any kind is
    seen), as repository-relative paths, with the readable markdown files of the corpus added."""
    directory = ctx.docs.board_dir
    listed = {posixpath.join(directory, name) for name in ctx.listing(ctx.root / directory)}
    return sorted(listed | {rel for rel in ctx.files if _in_scope(rel, directory, False)})


def board_in_directory_form(files: tuple[str, ...] | list[str], docs: fc.DocsConfig) -> bool:
    """The board is a directory of ticket files when at least one ticket file exists; it is the hand-kept page
    otherwise."""
    return any(
        _in_scope(rel, docs.board_dir, False) and ticket_file_name(posixpath.basename(rel)) is not None for rel in files
    )


def _is_ticket_file(ctx: Context, rel: str) -> bool:
    """A file the ``board`` check owns once the board is a directory: any markdown file directly in the board
    directory but its README, or in a folder of it. A ticket file's status is its ``State:`` line and the rendered page
    reaches it; a stray file there is the board check's one finding, not a status and an orphan finding as well."""
    if _child_folder(rel, ctx.docs.board_dir) is not None:
        return ctx.board_is_directory
    if not _in_scope(rel, ctx.docs.board_dir, False) or posixpath.basename(rel) == "README.md":
        return False
    return ctx.board_is_directory


def _folder_findings(ctx: Context, rel: str, logins: set[str]) -> list[Finding]:
    """A folder in the board directory: a parent's folder (named for a ticket id) holds child ticket files only, each
    checked as a ticket is, by the folder's id scheme; any other folder is a finding. A folder named for a ticket with
    no ticket file is ``ticket-parent``'s finding, and its files are still read."""
    parent = posixpath.basename(rel)
    if ticket_file_name(f"{parent}.md") is None:
        return [
            Finding("board", rel, "a folder in the board directory; nothing lives there but ticket files and README.md")
        ]
    scheme = child_scheme(ctx.schema, ctx.texts.get(f"{rel}.md"))
    findings: list[Finding] = []
    declared = ctx.schema.field_names
    for name in sorted(ctx.listing(ctx.root / rel)):
        child = posixpath.join(rel, name)
        if (ctx.root / child).is_dir():
            findings.append(
                Finding("board", child, "a folder in a parent's folder; a child ticket has no children of its own")
            )
            continue
        if not is_child_name(name, scheme):
            wanted = f"`{scheme.pattern}.md`" if scheme is not None else "`YYYY-MM-DD-<slug>.md`"
            findings.append(
                Finding("board", child, f"not a child ticket file: a parent's folder holds its children only, {wanted}")
            )
            continue
        if child not in ctx.texts:
            continue  # unreadable: the corpus check's finding
        ticket = read_ticket(ctx, child)
        findings += [Finding("board", child, p) for p in ticket_problems(ticket, logins, declared, scheme)]
    return findings


def _check_ticket_files(ctx: Context) -> list[Finding]:
    """The directory form: every entry is a ticket file, a parent's folder or the README, every ticket file has what its
    section needs, ticket ids are unique on the board, and no hand-kept page sits beside the tickets."""
    findings: list[Finding] = []
    logins = {person.login.lower() for person in ctx.people}
    declared = ctx.schema.field_names
    for rel in _board_entries(ctx):
        name = posixpath.basename(rel)
        if (ctx.root / rel).is_dir():  # a parent's folder, or a stray one: the corpus never sees an empty one
            findings += _folder_findings(ctx, rel, logins)
            continue
        if name == "README.md":
            continue
        if ticket_file_name(name) is None:
            detail = (
                "not a ticket file (`YYYY-MM-DD-<slug>.md`: a real day; the slug lowercase letters, digits and single "
                "hyphens)"
            )
            if name.lower().endswith(".md") and ticket_file_name(name[: -len(".md")] + ".md") is not None:
                detail = "not a ticket file: the suffix is `.md` in lower case"
            elif name.lower().endswith(".md") and ticket_file_name(name.lower()) is not None:
                detail = "not a ticket file: the slug is lowercase letters, digits and single hyphens"
            findings.append(
                Finding(
                    "board",
                    rel,
                    detail + "; nothing else, file or folder, lives in the board directory but README.md and a "
                    "parent's folder",
                )
            )
            continue
        if rel not in ctx.texts:
            continue  # unreadable: the corpus check's finding
        ticket = read_ticket(ctx, rel)
        findings += [Finding("board", rel, problem) for problem in ticket_problems(ticket, logins, declared)]
    seen: dict[str, str] = {}
    for rel in ticket_files(ctx):
        first = seen.setdefault(ticket_id(rel), rel)
        if first != rel:
            findings.append(Finding("board", rel, f"its id is {first}'s too: a ticket id is unique on the board"))
    page = ctx.root / ctx.docs.board
    if page.is_file():
        try:
            first = page.read_text(encoding="utf-8-sig").split("\n", 1)[0].strip()
        except (OSError, UnicodeDecodeError) as e:
            detail = (
                f"the board page beside ticket files could not be read ({type(e).__name__}); the page is rendered by "
                "`make board` and git-ignored once the board is a directory: delete this one and render it again"
            )
            findings.append(Finding("board", ctx.docs.board, detail))
        else:
            if first != BOARD_HEADER:
                findings.append(
                    Finding(
                        "board",
                        ctx.docs.board,
                        "a hand-kept board page beside ticket files is two trackers: the page is rendered by "
                        "`make board` and git-ignored once the board is a directory; delete the page or the tickets",
                    )
                )
    return findings


def check_board(ctx: Context) -> list[Finding]:
    """A hand-kept board exists and keeps every section a reader looks for: a missing section is a tracker degrading. A
    board in directory form is held to the ticket-file rules instead (``_check_ticket_files``)."""
    if ctx.board_is_directory:
        return _check_ticket_files(ctx)
    if not ctx.has(ctx.docs.board):
        return [Finding("board", ctx.docs.board, "missing; the tracker lives here")]
    lines = [line for _, line in prose_lines(ctx.text(ctx.docs.board))[0]]
    return [
        Finding("board", ctx.docs.board, f"no {name!r} section")
        for name in ctx.docs.board_sections
        if not any(_heading_matches(line, name) for line in lines)
    ]


def check_landed_rows(ctx: Context) -> list[Finding]:
    """A landed ticket names the pull request that landed it: a ticket file whose state starts with ``Landed``, or a
    struck-through row of a hand-kept board.

    A landed ticket keeps its number and is never deleted, because the number is what survives: the branch is deleted
    on merge, so a ticket naming only a branch points at nothing a month later. The number does not exist until the
    push, so a ticket is written with a placeholder and nothing comes back to fill it in; a check that goes red is the
    only thing that does. Either spelling counts: a ``/pull/N`` link or a bare ``#N``.

    On a hand-kept board a landed ticket is a table row whose first cell starts with ``~~`` (bold or italic markers
    around it are ignored). Two things are not landed tickets and are not asked for a number: a ticket in the
    **Gates** section (a gate closes by a person's decision, not by a pull request), and a ticket that says it closed
    without one (the words ``no pull request`` and some reason after them). Run against HogShade's real board, the rule
    found seven struck rows: two were closed gates, four closed without a pull request, and one said it landed "on
    branch X" and named no number, which is the failure the rule exists for.

    **It cannot tell a reference from the one that landed the ticket**: a ticket citing an issue (``closes issue #12``)
    as evidence passes while its own number is missing. It narrows what a reviewer reads; it does not replace reading
    a landed ticket.
    """
    if ctx.board_is_directory:
        findings: list[Finding] = []
        for rel in ticket_files(ctx):
            if rel not in ctx.texts:
                continue
            ticket = read_ticket(ctx, rel)
            if ticket.section == "gate" or not ticket.state.lower().startswith("landed"):
                continue
            if _PR_REF_RE.search(ticket.state) or _NO_PR_RE.search(ticket.state):
                continue
            findings.append(
                Finding(
                    "landed-rows",
                    rel,
                    f'landed ticket "{ticket.title[:60]}" names no pull request; a landed ticket keeps its number (#N '
                    "or a /pull/N link) because the branch is deleted on merge",
                )
            )
        return findings
    if ctx.docs.board not in ctx.texts:
        return []
    findings: list[Finding] = []
    in_gates, gates_level = False, 0
    for number, line in prose_lines(ctx.text(ctx.docs.board))[0]:
        heading = re.match(r"(#{1,6})\s", line)
        if heading and _heading_matches(line, _DECISION_SECTION):
            in_gates, gates_level = True, len(heading.group(1))
        elif heading and in_gates and len(heading.group(1)) <= gates_level:
            in_gates = False  # a deeper heading (### Closed) stays inside the Gates section
        row = re.sub(r"^[ \t]*(?:>[ \t]*)*", "", line)  # a row inside a block quote is still a row
        if "|" not in row:
            continue
        first = re.sub(r"[*_]", "", row.strip().strip("|").split("|")[0]).strip().lstrip("[").strip()
        if not first.startswith("~~") or in_gates or _PR_REF_RE.search(line) or _NO_PR_RE.search(line):
            continue
        findings.append(
            Finding(
                "landed-rows",
                f"{ctx.docs.board}:{number}",
                f'struck row "{re.sub(r"[~`]", "", first)[:60]}" names no pull request; a landed ticket keeps its '
                "number (#N or a /pull/N link) because the branch is deleted on merge",
            )
        )
    return findings


def check_board_state(ctx: Context) -> list[Finding]:
    """A ticket file's section agrees with its state.

    A ticket's ``Section`` and its ``State`` are two lines, and moving work forward edits the state; nothing made the
    section follow. On the template's own board two tickets sat in *Next* for days saying they had landed, and three
    Icebox tickets said "Pulled forward: see the Now ticket", a second copy of a fact the *Now* ticket already held.
    Three rules, each read from the first word of the state (whatever its case): a landed ticket belongs in *Now* (a
    gate stays in the gates: it closes in place, by a person's decision, as ``landed-rows`` already allows); a queued
    ticket does not; an Icebox ticket never says it was pulled forward, because pulling an idea forward moves its
    ticket. And a state that is not done, with ``Landed``, ``Closed`` or ``Dropped`` opening a later clause, is a
    finding: a ticket is done only when its state starts with the word, so one written at the end leaves the ticket open
    on the page and to ``waits-on`` (the ticket id's state, 2026-11-05). A ticket with no known section is the ``board``
    check's to report, not this one's. A hand-kept board has no state lines.
    """
    if not ctx.board_is_directory:
        return []
    findings: list[Finding] = []
    for rel in ticket_files(ctx):
        if rel not in ctx.texts:
            continue
        ticket = read_ticket(ctx, rel)
        if ticket.section not in BOARD_SECTIONS:
            continue
        late = None if ticket.done else _LATE_DONE_RE.search(ticket.state)
        if late is not None:
            findings.append(
                Finding(
                    "board-state",
                    rel,
                    f'"{ticket.title[:60]}" says {late.group("word")} later in its state, but a ticket is done only '
                    "when its state starts with that word: move it to the front",
                )
            )
            continue
        match = _STATE_WORD_RE.match(ticket.state)
        if match is None:
            continue
        word, title = match.group("word").lower(), ticket.title[:60]
        if word == "landed" and ticket.section not in ("now", "gate"):  # a gate closes in place, by a decision
            detail = f'"{title}" says it landed, so the ticket belongs in now, not {ticket.section}: change its Section'
        elif word == "queued" and ticket.section == "now":
            detail = f'"{title}" says it is queued, so the ticket belongs in next, not now: change its Section'
        elif word == "pulled forward" and ticket.section == "icebox":
            detail = (
                f'"{title}" says it was pulled forward: move this ticket to now instead of keeping a copy (its '
                "Section, Owner and State; Cost, Verdict and Raised stay), and delete any second ticket written for it"
            )
        else:
            continue
        findings.append(Finding("board-state", rel, detail))
    return findings


def _reference_label(label: str) -> str:
    """A reference label as CommonMark matches it: case folded, runs of white space collapsed."""
    return " ".join(label.split()).casefold()


def _wait_destinations(value: str, ticket_text: str) -> tuple[list[str], list[str]]:
    """A ``Waits on`` line's destinations, and the reference labels on it that the ticket defines nowhere.

    Inline links are read by ``_destinations``; a full or collapsed reference (``[text][label]``, ``[label][]``) is
    resolved against the reference definitions in the ticket's own prose, as a renderer would.
    """
    line = _ESCAPED_BRACKET_RE.sub("  ", _blank_code_spans(value))
    destinations, _ = _destinations(line)
    definitions: dict[str, str] = {}
    for ticket_line in prose(ticket_text).split("\n"):
        definition = _REFDEF_RE.match(ticket_line)
        if definition:
            definitions.setdefault(_reference_label(definition.group("label")), definition.group("dest").strip("<>"))
    undefined: list[str] = []
    for reference in _REF_LINK_RE.finditer(line):
        label = reference.group("label") or reference.group("text")
        target = definitions.get(_reference_label(label))
        if target is None:
            undefined.append(label)
        else:
            destinations.append(target)
    return destinations, undefined


def header_line_links(rel: str, value: str, ticket_text: str) -> tuple[list[tuple[str, str | None]], list[str]]:
    """The links of a ticket's header line ``value`` (``Waits on``, ``Depends on``) in the ticket at ``rel``, read as
    ``waits-on`` reads its line: each destination as written with the repository-relative path it reaches (``None``
    for a URL), and the reference labels the ticket defines nowhere."""
    destinations, undefined = _wait_destinations(value, ticket_text)
    links: list[tuple[str, str | None]] = []
    for destination in destinations:
        path = unquote(destination.strip().split("#")[0].split("?")[0].strip())
        links.append((destination.strip(), None if _URL_RE.match(path) else _resolve(rel, path)))
    return links, undefined


def check_waits_on(ctx: Context) -> list[Finding]:
    """A ticket file's ``Waits on`` line links tickets on the board that are not done.

    A wait written as prose ("needed with increment 2") has nothing to notice when that work lands: on the template's
    own board five Icebox verdicts waited on work that had landed, one of them for three weeks. A ``Waits on`` line
    links the tickets it waits for, so a check can. Each link is resolved from the ticket file; one that reaches no
    ticket file in the board directory, a URL, or a line with no link at all, waits on nothing the board has. A link to
    a ticket that is done (landed, closed or dropped) means the wait is over: the ticket is decided again. Links are
    read as the ``links`` check reads them (``_destinations``: an angle destination, a title, a fragment,
    percent-encoding; a reference link resolved against the ticket's own definitions), so a link one check accepts the
    other does too. The line is read only where its section allows it; elsewhere the ``board`` check refuses it. A line
    written below the body is read too, and a finding on it says to move it into the header: a ticket that waits on
    landed work is the case this check exists for, wherever the line sits (#294).
    """
    if not ctx.board_is_directory:
        return []
    tickets = set(ticket_files(ctx))
    findings: list[Finding] = []
    for rel in sorted(tickets):
        if rel not in ctx.texts:
            continue
        ticket = read_ticket(ctx, rel)
        value, where = ticket.lines.get("Waits on"), ""
        if value is None and "Waits on" in ticket.below:
            value, where = ticket.below["Waits on"], " (the line is below the body; move it into the header)"
        if value is None or ticket.section not in BOARD_SECTIONS or "Waits on" not in _TICKET_ALLOWED[ticket.section]:
            continue
        found: list[str] = []
        destinations, undefined = _wait_destinations(value, ctx.text(rel))
        for label in undefined:
            found.append(f"waits on [{label[:60]}], which is nothing the board has")
        if not destinations and not undefined:
            found.append(f"waits on {value[:60]!r}, which links nothing the board has")
        for destination in destinations:
            path = unquote(destination.strip().split("#")[0].split("?")[0].strip())
            if _URL_RE.match(path):
                found.append(f"waits on {path[:60]}: a URL is not a ticket, so nothing the board has")
                continue
            target = _resolve(rel, path)
            if target not in tickets or target not in ctx.texts:
                found.append(f"waits on {path[:60]}, which is nothing the board has")
                continue
            awaited = read_ticket(ctx, target)
            if awaited.done:
                found.append(
                    f'waits on "{awaited.title[:60]}", which is done ({awaited.state[:40]}): decide this ticket again'
                )
        findings += [Finding("waits-on", rel, detail + where) for detail in found]
    return findings


# -------------------------------------------------------------------------
# the ticket id: a design, spec or plan names its ticket (``ticket-ref``); a ticket on the base is never gone
# (``ticket-kept``)
#: A heading of level two or deeper: the end of a file's header.
_HEADING_TWO_RE = re.compile(r" {0,3}#{2,6}(?:[ \t]|$)")
_BOARD_PREFIX = "**Board:**"
#: The old form, before the ticket id: a plain ``Board:`` line linking the board page.
_OLD_BOARD_RE = re.compile(r"Board:(?:\s|$)")
#: ``none`` and a reason in parentheses: an answer, as in the pull request template.
_NONE_REASON_RE = re.compile(r"none\s*\(.*\S.*\)", re.IGNORECASE)
#: One inline link on a ``Board:`` line: its text and its destination.
_BOARD_LINK_RE = re.compile(r"\[([^\]]*)\]\(\s*(?:<([^>\n]*)>|([^)\s]+))(?:\s+\"[^\"]*\"|\s+'[^']*')?\s*\)")
#: A setext underline of ``-``: with prose on the line above, a level-two heading.
_SETEXT_TWO_RE = re.compile(r" {0,3}-+[ \t]*$")
#: Any ATX heading, which ends an open journal entry header.
_ANY_HEADING_RE = re.compile(r" {0,3}#{1,6}(?:[ \t]|$)")
_NAME_A_TICKET = "say which ticket, or none (reason)"


def header_lines(text: str) -> list[tuple[int, str]]:
    """A file's header: its prose lines (fences and comments removed) before its first heading of level two or deeper.
    The ``ticket-ref`` check and the board page read ``**Board:**`` lines here and nowhere else in a file, so a line
    shown as an example in a body is not a reference."""
    out: list[tuple[int, str]] = []
    for number, line in prose_lines(text)[0]:
        if _HEADING_TWO_RE.match(line):
            break
        if _SETEXT_TWO_RE.match(line) and out and out[-1][1].strip():
            out.pop()  # the line above was the heading's text
            break
        out.append((number, line))
    return out


def _board_values(header: list[tuple[int, str]]) -> list[str]:
    return [found for _, line in header if (found := _after(_BOARD_PREFIX, line)) is not None]


@dataclass(frozen=True)
class JournalEntry:
    """One ``###`` entry of a session file, as read: where it is, its header, and who its ``**By:**`` line names."""

    title: str
    line: int  # the title's line number, from 1
    header: tuple[str, ...]  # the By line and the lines directly after it; () where there is no By line
    header_lines: tuple[int, ...]  # the line number of each line of ``header``
    logins: tuple[str, ...]  # without the @; () unless ``by`` is "read"
    by: str  # "read", "absent" (no By line) or "malformed"
    board: tuple[str, ...]  # the value of each **Board:** line in the header, as written
    last_line: int  # the last line before the next entry's title, or the file's last line


def journal_entries(text: str) -> list[JournalEntry]:
    """Every journal entry (a ``###`` section outside code fences and comments) of a session file, in order.

    An entry's header is its ``**By:**`` line and the lines directly after it, up to the first blank line or heading.
    Blank lines between the title and the ``By:`` line are allowed; an entry whose first line is not a ``By:`` line
    has no header, and ``by`` says ``"absent"``. A ``By:`` line the authorship grammar refuses is ``"malformed"`` and
    names nobody. ``entry_headers`` and the journal rollup both read entries here, so they cannot disagree."""
    found: list[tuple[str, int, list[tuple[int, str]]]] = []
    state = "body"
    for number, line in prose_lines(text)[0]:
        title = _entry_title(line)
        if title is not None:
            found.append((title, number, []))
            state = "seek"
            continue
        if state == "seek":
            if not line.strip():
                continue
            state = "body"
            if _after(_BY_PREFIX, line) is not None:
                found[-1][2].append((number, line))
                state = "open"
            continue
        if state == "open":
            if not line.strip() or _ANY_HEADING_RE.match(line):
                state = "body"
                continue
            found[-1][2].append((number, line))
    total = len(split_lines(text))
    entries: list[JournalEntry] = []
    for index, (title, number, header) in enumerate(found):
        read = _by_line(header[0][1]) if header else None
        entries.append(
            JournalEntry(
                title=title,
                line=number,
                header=tuple(line for _, line in header),
                header_lines=tuple(n for n, _ in header),
                logins=tuple(_AT_LOGIN_RE.findall(read[0])) if read else (),
                by="read" if read else "malformed" if header else "absent",
                board=tuple(_board_values(header)),
                last_line=found[index + 1][1] - 1 if index + 1 < len(found) else total,
            )
        )
    return entries


def entry_headers(text: str) -> list[list[tuple[int, str]]]:
    """The header of each journal entry (a ``###`` section): its ``**By:**`` line and the lines directly after it, up to
    the first blank line or heading. Blank lines between the heading and the ``By:`` line are allowed; an entry whose
    first line is not a ``By:`` line has no header (``journal-author`` reports it)."""
    return [list(zip(e.header_lines, e.header, strict=True)) for e in journal_entries(text) if e.header]


def none_reason(value: str) -> str | None:
    """The reason of a ``none (reason)`` value, stripped, or ``None`` when the value is not that answer: bare
    ``none``, empty parentheses, or anything else."""
    bare = value.strip()
    if not _NONE_REASON_RE.fullmatch(bare):
        return None
    return bare[bare.index("(") + 1 : -1].strip()


def ticket_id_shape(destination: str) -> str | None:
    """The ticket id a link's destination names by its shape alone, or ``None``.

    The last segment as written, with a ``#`` or ``?`` part taken off, must be a ticket file's name. A URL is not one,
    and neither is a destination with a ``%`` in it: nothing is unquoted, no path is resolved and no file is read, so
    the answer is a name and never a place. ``_ticket_id_of`` is the resolver for a finding, which wants the ticket
    to exist."""
    path = destination.strip().split("#")[0].split("?")[0].strip()
    if not path or "%" in path or _URL_RE.match(path):
        return None
    name = path.rsplit("/", 1)[-1]
    return name[: -len(".md")] if ticket_file_name(name) is not None else None


def board_refs(value: str) -> tuple[list[tuple[str, str]], list[str]]:
    """One ``**Board:**`` line's value read: its links as (text, destination), and what is wrong with it. ``none`` is an
    answer only with a reason in parentheses; a value that is neither links nor ``none`` names nothing."""
    bare = value.strip()
    if bare.lower().startswith("none"):
        return ([], []) if _NONE_REASON_RE.fullmatch(bare) else ([], [_NAME_A_TICKET])
    links = [(m.group(1), m.group(2) if m.group(2) is not None else m.group(3)) for m in _BOARD_LINK_RE.finditer(bare)]
    return (links, []) if links else ([], [_NAME_A_TICKET])


def _ticket_ref_headers(ctx: Context, rel: str, adrs: frozenset[str]) -> tuple[bool, list[list[tuple[int, str]]]]:
    """Whether ``rel`` must carry a ``**Board:**`` line, and the headers it may carry one in: a design, spec or plan
    (required, its file header), an ADR (optional, its file header), a journal session file (optional, each entry's
    header). Anything else carries none."""
    name = posixpath.basename(rel)
    if any(_in_dir(rel, d) for d in ctx.docs.terms_dirs) and name.lower() != "readme.md":
        return True, [header_lines(ctx.text(rel))]
    if rel in adrs:
        return False, [header_lines(ctx.text(rel))]
    if _in_scope(rel, ctx.docs.journal_dir, True) and journal_file_form(name) is not None:
        return False, entry_headers(ctx.text(rel))
    return False, []


def _ticket_id_of(rel: str, destination: str, tickets: set[str]) -> str | None:
    """The ticket id a ``Board:`` link names from ``rel``, or ``None`` when it reaches no ticket file."""
    path = unquote(destination.strip().split("#")[0].split("?")[0].strip())
    if not path or _URL_RE.match(path):
        return None
    target = _resolve(rel, path)
    return posixpath.basename(target)[: -len(".md")] if target in tickets else None


def check_ticket_ref(ctx: Context) -> list[Finding]:
    """A design, spec or plan names the ticket it serves in a ``**Board:**`` header line, and every such line names
    tickets that exist, by their id.

    A ticket id is a ticket file's name without ``.md``, kept for the ticket's life: the file is the id, so the link's
    text is the id in backticks and its target the ticket file. ``none (reason)`` is an answer; ``none`` alone, or a
    line naming nothing, is not. The line is required in a file under ``terms_dirs`` (an index, ``README.md``, is not
    asked) and optional in an ADR's header and in a journal entry's header, where it is checked the same way when
    present. Only headers are read, so a ``Board:`` in a body or a code block is not a reference. The old form, a plain
    ``Board:`` line linking the board page, is named so it is rewritten rather than reported as missing. A board kept as
    one page has no ticket ids, and the check stands down.
    """
    if not ctx.board_is_directory:
        return []
    tickets, adrs = set(ticket_files(ctx)), frozenset(_adr_files(ctx))
    linked_from: dict[str, set[str]] = {}  # a document, and the ticket ids whose files link it: the hint for choosing
    for ticket in tickets:
        for target in link_targets(ctx.text(ticket)):
            linked_from.setdefault(_resolve(ticket, target), set()).add(posixpath.basename(ticket)[: -len(".md")])
    findings: list[Finding] = []
    for rel in ctx.files:
        if rel not in ctx.texts:
            continue
        required, headers = _ticket_ref_headers(ctx, rel, adrs)
        for header in headers:
            values = _board_values(header)
            if not values:
                if required:
                    old = any(_OLD_BOARD_RE.match(line.strip()) for _, line in header)
                    detail = (
                        "write the ticket as **Board:** with its id"
                        if old
                        else "no `**Board:**` line: name its ticket, or say none (reason)"
                    )
                    if rel in linked_from:
                        detail += "; tickets whose files link it: " + ", ".join(
                            f"`{r}`" for r in sorted(linked_from[rel])
                        )
                    findings.append(Finding("ticket-ref", rel, detail))
                continue
            if len(values) > 1:
                findings.append(
                    Finding("ticket-ref", rel, "one `**Board:**` line, several tickets separated by commas")
                )
                continue
            links, problems = board_refs(values[0])
            findings += [Finding("ticket-ref", rel, problem) for problem in problems]
            for text, destination in links:
                ticket_id = _ticket_id_of(rel, destination, tickets)
                if ticket_id is None:
                    findings.append(Finding("ticket-ref", rel, f"names no ticket: {destination[:80]}"))
                elif text != f"`{ticket_id}`":
                    findings.append(Finding("ticket-ref", rel, f"link text is not the ticket's id: `{ticket_id}`"))
    return findings


def ticket_artifacts(ctx: Context) -> dict[str, list[str]]:
    """Each ticket id, and the files whose ``**Board:**`` header lines name it, sorted by path: the designs, specs,
    plans, ADRs and journal files about the ticket. Read with the same headers ``ticket-ref`` checks, so what the check
    validates is what the board page lists. A link that reaches no ticket is left out (``ticket-ref`` reports it)."""
    tickets, adrs = set(ticket_files(ctx)), frozenset(_adr_files(ctx))
    found: dict[str, list[str]] = {}
    for rel in ctx.files:
        if rel not in ctx.texts:
            continue
        for header in _ticket_ref_headers(ctx, rel, adrs)[1]:
            for value in _board_values(header):
                for _, destination in board_refs(value)[0]:
                    ticket_id = _ticket_id_of(rel, destination, tickets)
                    if ticket_id is not None and rel not in found.setdefault(ticket_id, []):
                        found[ticket_id].append(rel)
    return {ticket_id: sorted(paths) for ticket_id, paths in sorted(found.items())}


# ---- landed-docs (#297)
#: What a status paragraph says while the work is open. Once the ticket has landed, it says how the work landed.
OPEN_PHRASES = ("in review", "in progress", "being built")
_OPEN_PHRASE_RE = re.compile(
    r"(?<![\w-])(" + "|".join(phrase.replace(" ", r"\s+") for phrase in OPEN_PHRASES) + r")(?![\w-])", re.IGNORECASE
)
#: A branch named in backticks after ``on``: ``on the branch `x```, or ``on `feat/x``` (a name with a slash in it).
_ON_BRANCH_RE = re.compile(
    r"(?<![\w-])on\s+(?:(?:the\s+)?branch\s+`([^`\s]+)`|`([^`\s/]+/[^`\s]*[^`\s/])`)", re.IGNORECASE
)
#: How a status says the work landed: ``landed ... as #N`` (or ``PR #N``, ``pull request #N``, or either as a link),
#: with no full stop, ``#`` or ``on`` between the two and at most 120 characters. ``landed`` starts a word after a
#: blank or ``; , ( :``, so a quoted one and one inside a link's address are not read.
_LANDED_AS_RE = re.compile(
    r"(?<![^\s;,(:])landed(?![\w-])(?:(?!(?<![\w-])on(?![\w-]))[^.#]){0,120}?"
    r"(?<![\w-])as\s+\[?(?:PR\s+|pull\s+request\s+)?#\d",
    re.IGNORECASE,
)
#: A word in the two before ``landed`` that makes it no landing: ``not yet landed``, ``to be landed``, ``what landed``.
_NOT_LANDED = frozenset(
    {"not", "never", "cannot", "yet", "be", "to", "if", "once", "when", "until", "unless", "what", "which"}
)
#: A quotation, straight or curly, on up to 200 characters: what a status quotes is not what it says.
_QUOTED_RE = re.compile('"[^"]{0,200}"|\u201c[^\u201d]{0,200}\u201d')
_SENTENCE_END_RE = re.compile(r"\.(?=\s|\Z)")
#: A word before ``landed``, a contraction as one word (``hasn't``). Its own name: ``_WORD_RE`` is the status copy's.
_LANDING_WORD_RE = re.compile("[A-Za-z]+(?:['\u2019][A-Za-z]+)?")
#: A file's suffix, which a branch name does not end with: ``tools/check.py`` is a path, ``update/v0.11.5`` is not.
_FILE_SUFFIX_RE = re.compile(r"\.[A-Za-z][A-Za-z0-9]{0,4}\Z")
_UNTICKED_RE = re.compile(r"^[ \t]*(?:>[ \t]*)*[-*+][ \t]+\[ \](?:[ \t]|$)")
#: Any list item's first line, which ends the item before it.
_LIST_ITEM_RE = re.compile(r"^[ \t]*(?:>[ \t]*)*(?:[-*+]|\d+[.)])[ \t]")
#: In an unticked item, the reason it stays unticked: ``*(not done: the change was 40 lines)*``, on one line.
_NOT_DONE_RE = re.compile(r"\(not done:\s*[^\s)][^)]*\)", re.IGNORECASE)
_HISTORY_STATUSES = ("Superseded", "Abandoned")


def _status_paragraph(text: str) -> tuple[str, list[tuple[int, str]]] | None:
    """A document's status word and the lines of its status paragraph: the first ``**Status:**`` line among the first
    12 prose lines, and the lines after it up to a blank line, a heading or the next ``**Name:**`` header line."""
    lines = prose_lines(text)[0]
    for index, (number, line) in enumerate(lines):
        if number > STATUS_WINDOW:
            break
        status = _status_of(line)
        if status is None:
            continue
        paragraph = [(number, line)]
        for later_number, later in lines[index + 1 :]:
            bare = _QUOTE_PREFIX_RE.sub("", later, count=1).strip()
            if not bare or _ANY_HEADING_RE.match(bare) or _TICKET_LINE_RE.match(bare):
                break
            paragraph.append((later_number, later))
        return status[0], paragraph
    return None


def _unticked_items(lines: list[tuple[int, str]]) -> list[int]:
    """The line each unticked ``- [ ]`` item starts on, leaving out an item that says why: an item is its first
    line and the lines after it, up to a blank line, a heading or the next list item."""
    found: list[int] = []
    opened_at, excused = None, False
    for number, line in [*lines, (0, "")]:
        if opened_at is not None and (not line.strip() or _LIST_ITEM_RE.match(line) or _ANY_HEADING_RE.match(line)):
            if not excused:
                found.append(opened_at)
            opened_at = None
        if _UNTICKED_RE.match(line):
            opened_at, excused = number, False
        if opened_at is not None and _NOT_DONE_RE.search(line):
            excused = True
    return found


def _open_claims(paragraph: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """What a status paragraph says that is true only while the work is open: the line each claim starts on, and what
    to report. The paragraph is searched as one text, so a claim wrapped over two lines is still found.

    A branch named before its own sentence says ``landed ... as #N`` is how the work was built, not where to
    resume it (``built on `feat/x`; landed as #12``), and is no claim. A branch in another sentence is one, and
    so is one named after the landing, or before a landing that is not one (``not yet landed as #12``, ``to be
    landed as #12``, ``hasn't landed as #12``: ``_NOT_LANDED`` and any ``n't``; or one inside a quotation).
    Every open phrase stays a claim: a status that says both "in review" and
    "landed" contradicts itself. A sentence ends at a full stop before a blank, so ``v0.3.0`` ends none.
    """
    bare = [_QUOTE_PREFIX_RE.sub("", line, count=1) for _, line in paragraph]
    starts, offset = [], 0
    for line in bare:
        starts.append(offset)
        offset += len(line) + 1

    def line_of(position: int) -> int:
        return paragraph[max(i for i, start in enumerate(starts) if start <= position)][0]

    claims: list[tuple[int, str]] = []
    spans_blanked = "\n".join(_blank_code_spans(line) for line in bare)  # the same length, so positions agree
    sentence_ends = [end.start() for end in _SENTENCE_END_RE.finditer(spans_blanked)]
    landed_at: dict[int, int] = {}  # by sentence, where its last landing starts
    unquoted = _QUOTED_RE.sub(lambda quoted: " " * len(quoted.group()), spans_blanked)  # the same length again
    for said in _LANDED_AS_RE.finditer(unquoted):
        words = _LANDING_WORD_RE.findall(unquoted[max(0, said.start() - 40) : said.start()])
        before = [word.lower() for word in words[-2:]]
        if not any(word in _NOT_LANDED or word.endswith(("n't", "n\u2019t")) for word in before):
            landed_at[bisect.bisect_left(sentence_ends, said.start())] = said.start()
    for phrase in _OPEN_PHRASE_RE.finditer(spans_blanked):
        said = " ".join(phrase.group(1).split())
        claims.append((line_of(phrase.start()), f"the status says `{said}`"))
    for match in _ON_BRANCH_RE.finditer("\n".join(bare)):
        branch = match.group(1) or match.group(2)
        if match.start() < landed_at.get(bisect.bisect_left(sentence_ends, match.start()), -1):
            continue
        if match.group(1) or not _FILE_SUFFIX_RE.search(branch):
            claims.append((line_of(match.start()), f"the status names the branch `{branch}`, which a merge deletes"))
    return sorted(dict.fromkeys(claims))


def check_landed_docs(ctx: Context) -> list[Finding]:
    """A design, spec or plan whose ticket has landed no longer says the work is open.

    The ticket is fixed when work lands, and ``landed-rows`` and ``board-state`` hold it. The documents that name
    the ticket in their ``**Board:**`` line are a second copy of the same fact, and nothing compared the two: a plan
    said "in review" on a branch already deleted, its ticket said ``Landed``, and a reader following the ticket's link
    would have resumed work that had landed. For a document under ``terms_dirs`` whose tickets have **all** landed (a
    ticket file's ``State`` starts with ``Landed``), three things are findings:

    - its status is still ``Proposed``: the merge that landed the work accepted the document;
    - its status paragraph says one of ``OPEN_PHRASES``, or names a branch in backticks after ``on`` (``on the branch
      `x```, or ``on `feat/x``` where the name has a slash and no file suffix), unless the same sentence goes on
      to say ``landed ... as #N``: the branch is then how the work was built;
    - it has an unticked ``- [ ]`` item left, unless the item says why on one of its lines:
      ``*(not done: reason)*``. One finding counts them.

    A ``Superseded`` or ``Abandoned`` document is history and is not read. A document that names no ticket, or a ticket
    that does not exist (``ticket-ref`` reports that), is not judged, and neither is an ADR or a journal file, wherever
    ``terms_dirs`` points. A board
    kept as one page has no ticket ids, and the check stands down.

    **It reads a closed list of phrases**, so a status that says the work is open in other words passes. It narrows
    what a reviewer reads after a merge; it does not replace reading the status.
    """
    if not ctx.board_is_directory:
        return []
    tickets = set(ticket_files(ctx))
    landed = {
        posixpath.basename(rel)[: -len(".md")]
        for rel in tickets
        if rel in ctx.texts and read_ticket(ctx, rel).state.lower().startswith("landed")
    }
    adrs = frozenset(_adr_files(ctx))
    findings: list[Finding] = []
    for rel in ctx.files:
        if rel not in ctx.texts:
            continue
        if rel in adrs or _in_scope(rel, ctx.docs.journal_dir, True):
            continue  # a record, even where `terms_dirs` is set wide enough to hold it
        required, headers = _ticket_ref_headers(ctx, rel, adrs)
        if not required:
            continue
        named = [
            _ticket_id_of(rel, destination, tickets)
            for value in _board_values(headers[0])
            for _, destination in board_refs(value)[0]
        ]
        if not named or any(ticket_id not in landed for ticket_id in named):
            continue
        status = _status_paragraph(ctx.text(rel))
        if status is None or status[0] in _HISTORY_STATUSES:
            continue
        ids = ", ".join(f"`{ticket_id}`" for ticket_id in dict.fromkeys(named))
        its_tickets = f"its ticket {ids} is Landed" if len(set(named)) == 1 else f"its tickets {ids} are Landed"
        if status[0] == "Proposed":
            findings.append(
                Finding(
                    "landed-docs",
                    f"{rel}:{status[1][0][0]}",
                    f"the status is `Proposed`, but {its_tickets}: the merge accepted it, so say `Accepted` and how "
                    "the work landed",
                )
            )
        for number, claim in _open_claims(status[1]):
            findings.append(
                Finding("landed-docs", f"{rel}:{number}", f"{claim}, but {its_tickets}: say how the work landed")
            )
        unticked = _unticked_items(prose_lines(ctx.text(rel))[0])
        if unticked:
            findings.append(
                Finding(
                    "landed-docs",
                    rel,
                    f"{len(unticked)} unticked `- [ ]` (the first on line {unticked[0]}), but {its_tickets}: tick "
                    "each, or say in the item why not, as `*(not done: reason)*`",
                )
            )
    return findings


class BaseError(Exception):
    """What git should answer could not be read: a base that should exist, so the run cannot judge ``ticket-kept``,
    or git grep's search and the attributes ``conflict-marker`` reads by; either way the run must not skip it."""


@dataclass(frozen=True)
class Base:
    """The ticket ids on the base (``None``: no base, so ``ticket-kept`` is skipped), and which base it is, or why none;
    and what the branch's own commits change against it, with their authors (``changed`` is ``None`` when git gave no
    answer, so ``journal-branch`` is silent), and the paths staged in the index."""

    tickets: frozenset[str] | None
    note: str
    changed: frozenset[str] | None = None
    authors: frozenset[str] = frozenset()
    staged: frozenset[str] = frozenset()
    ref: str | None = None  # the commit or ref the base is, for a check that reads a file there (ticket-log)


#: Runs one git command, ``runner(argv)``, or ``runner(argv, stdin=data)`` to give it ``data`` on its standard input,
#: and returns its exit code, standard output and standard error; raises ``OSError`` when git cannot be run at all.
#: Since 0.18.0 a runner must take ``stdin=`` (``marker_sizes`` and ``marker_encodings`` pass it); every other call
#: passes ``argv`` alone.
GitRunner = Callable[..., tuple[int, str, str]]


def run_git(argv: list[str], *, stdin: bytes | None = None) -> tuple[int, str, str]:
    """Run git, with ``stdin`` on its standard input (an empty one when ``None``); a run that takes longer than
    ``GIT_TIMEOUT`` seconds raises ``TimeoutError``, an ``OSError``, as a git that cannot be run at all does. Its
    output is read as UTF-8 with ``\\r\\n`` made ``\\n`` and nothing else changed: a lone ``\\r`` stays, where Python's
    text mode would make it a line break and number a file's lines unlike git. git runs in the C locale with its
    tracing off (``GIT_ENV``), so what it writes is in the English the checks read, never a catalogue's translation,
    and its standard error holds no trace among the lines read from it."""
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith(GIT_ENV_DROPPED)} | GIT_ENV
    try:
        proc = subprocess.run(argv, capture_output=True, check=False, input=stdin or b"", timeout=GIT_TIMEOUT, env=env)
    except subprocess.TimeoutExpired as e:
        raise TimeoutError(f"git did not answer in {GIT_TIMEOUT} s: {' '.join(argv)}") from e
    out, err = (stream.decode("utf-8", errors="replace").replace("\r\n", "\n") for stream in (proc.stdout, proc.stderr))
    return proc.returncode, out, err


#: Seconds one git command may take before the docs check gives up on it.
GIT_TIMEOUT = 60
#: What ``run_git`` sets in git's environment, after taking out ``GIT_ENV_DROPPED``. ``LC_ALL=C``, so git's messages
#: are untranslated: a German git words ``error: failed to stat 'a.txt'`` as ``Fehler: ...``, and the check would not
#: know the file went unread. ``GIT_TRACE2``, ``GIT_TRACE2_PERF`` and ``GIT_TRACE2_EVENT`` at ``0``, which override a
#: ``trace2.normalTarget``, ``perfTarget`` or ``eventTarget`` in git's configuration, so no trace lands on the
#: standard error the check reads.
GIT_ENV = {"LC_ALL": "C", "GIT_TRACE2": "0", "GIT_TRACE2_PERF": "0", "GIT_TRACE2_EVENT": "0"}
#: The variables taken out of git's environment, by the start of their names: ``LANGUAGE``, which a translated git
#: reads before ``LC_ALL``, and every ``GIT_TRACE*`` (``GIT_TRACE``, ``GIT_TRACE_SETUP``, ``GIT_TRACE2_*`` and the
#: rest), each of which writes to the standard error when set.
GIT_ENV_DROPPED = ("LANGUAGE", "GIT_TRACE")


#: The settings ``marker_candidates`` gives git grep, so a person's own configuration cannot change what it reads:
#: names quoted (ASCII, each byte past it an octal escape), relative to the root, no submodule entered, no colour, and
#: outside a work tree an error, never a search of every file under the root.
MARKER_GREP_SETTINGS = (
    "core.quotePath=true",
    "grep.fullName=false",
    "grep.fallbackToNoIndex=false",
    "submodule.recurse=false",
    "color.grep=never",
)


#: What git grep searches: every file under the root but LFS content, which the hygiene check skips too: a texture or
#: a mesh, too large to read and never merged as text.
MARKER_GREP_PATHSPEC = (".", ":(exclude,attr:filter=lfs)")
#: A line git grep writes to its standard error for a file it could not read, and goes on: ``error:``, then a
#: message holding the file's name in single quotes (``error: failed to stat 'a.txt': Permission denied``).
GREP_UNREAD = re.compile(r"^error: .*?'(?P<path>.+?)'(?::|$)")


def marker_candidates(root: Path, run: GitRunner) -> tuple[tuple[str, ...] | None, str]:
    """The tracked files under ``root`` with a candidate line (``MARKER_GREP``), and those git grep could not read,
    sorted and relative to ``root``, and who answered; ``conflict-marker`` reads them. git grep searches the
    working-tree copy of each file in the index, so a new file is searched once it is staged (and CI reads what was
    committed); it never reads an untracked one (``*.orig``, a build's output), nor LFS content
    (``MARKER_GREP_PATHSPEC``). It searches binary files too, since a file whose attributes say ``-diff`` (a lockfile,
    often) is still merged as text; the check skips one with a NUL byte. A file git grep says it could not read
    (``GREP_UNREAD``) is a candidate, so the check's own read of it is a finding or a look, never a pass; an
    ``error:`` that names no file is a ``BaseError``. git names such a file from the top of the work tree, not from
    ``root``, so the prefix from the top to ``root`` (``_show_prefix``) is taken off it, and a file it names outside
    ``root`` (under another prefix, or climbing with ``..``) is a ``BaseError``. A ``warning:`` line is logged; any
    other line git grep writes is a ``BaseError``, since a file it could not read in words the check does not know
    would otherwise pass (``run_git`` runs git untranslated, a runner of its own may not). Exit 1 is git grep's "no line
    matched". No git installed and no work tree are absent answers: ``None`` and the reason, and the check reads the
    markdown files. Any other failure, a timeout included, is a ``BaseError``: a search git failed to make is not a
    tree with nothing in it. Names come quoted, so one that is not UTF-8 keeps its bytes (``fc.path_text``)."""
    settings = [word for setting in MARKER_GREP_SETTINGS for word in ("-c", setting)]
    argv = ["git", "-C", str(root), *settings, "grep", "-l", "-E", "-e", MARKER_GREP, "--", *MARKER_GREP_PATHSPEC]
    try:
        code, out, err = run(argv)
    except FileNotFoundError as e:
        return None, f"git could not be run ({type(e).__name__}: {e})"
    except OSError as e:
        raise BaseError(f"git grep failed in {root} ({type(e).__name__}: {e})") from e
    if code not in (0, 1):
        if "not a git repository" in err.lower():
            return None, f"{root} is not a git work tree"
        raise BaseError(f"git grep failed in {root} (exit {code}): {err.strip()[:200]}")
    unread: set[str] = set()
    for line in err.splitlines():
        if not line.strip():
            continue
        if line.startswith("warning:"):
            _LOGGER.warning(f"git grep in {root} said: {line.strip()[:200]}")
            continue
        if not line.startswith("error:"):
            raise BaseError(
                f"git grep in {root} wrote a line the check does not recognise, so a file may be unread: "
                f"{line.strip()[:200]}"
            )
        found = GREP_UNREAD.match(line)
        if found is None:
            raise BaseError(f"git grep failed in {root} on a file it does not name: {line.strip()[:200]}")
        unread.add(found.group("path"))
    if unread:
        prefix = _show_prefix(root, run)
        outside = sorted(path for path in unread if not path.startswith(prefix) or ".." in path.split("/"))
        if outside:
            raise BaseError(f"git grep could not read {outside[0]}, which is outside {root} (under {prefix})")
        unread = {path[len(prefix) :] for path in unread}
    for rel in sorted(unread):
        _LOGGER.warning(
            f"git grep could not read {rel} in {root}; the check tries to read it itself, and if it cannot either, "
            "that is a conflict-marker finding"
        )
    names = {fc.path_text(git_path_bytes(line)) for line in out.split("\n") if line} if code == 0 else set()
    return tuple(sorted(names | unread)), "git grep"


def _show_prefix(root: Path, run: GitRunner) -> str:
    """The path from the top of the work tree to ``root``, ending in ``/``, or empty at the top
    (``git rev-parse --show-prefix``). A failure is a ``BaseError``: a name git gave cannot be placed under ``root``
    without it."""
    argv = ["git", "-C", str(root), "rev-parse", "--show-prefix"]
    try:
        code, out, err = run(argv)
    except OSError as e:
        raise BaseError(f"git rev-parse --show-prefix failed in {root} ({type(e).__name__}: {e})") from e
    if code != 0:
        raise BaseError(f"git rev-parse --show-prefix failed in {root} (exit {code}): {err.strip()[:200]}")
    return out.rstrip("\n")


def sized_candidates(ctx: Context, matched: Collection[str] | None) -> tuple[str, ...]:
    """The files whose ``conflict-marker-size`` is worth asking git for: each file git grep matched, and each file of
    the markdown corpus with a candidate line, and each file in a working-tree encoding, which git grep cannot see
    into. A file with no run of seven marker characters at a line's start has no marker at git's size or a larger one,
    so its size changes nothing (and a size below 7 is not searched for)."""
    corpus = (rel for rel, text in ctx.texts.items() if MARKER_RUN.search(text))
    return tuple(sorted({*(matched or ()), *corpus, *ctx.marker_encodings}))


def marker_sizes(root: Path, paths: Collection[str], run: GitRunner) -> dict[str, int]:
    """Each of ``paths`` whose ``conflict-marker-size`` attribute is a size other than git's 7, from one
    ``git check-attr --stdin`` for all of them: a positive number is the size, and anything else (unspecified, set,
    unset, a word, a digit that is not ASCII) leaves git's default, as git reads it (``MARKER_SIZE_VALUE``: ``+9``
    and ``009`` are 9, ``12abc``, ``0`` and ``-3`` are 7). No path asks nothing. A failure is a ``BaseError``: a size
    not known is not git's default."""
    if not paths:
        return {}
    argv = ["git", "-C", str(root), "check-attr", "-z", "--stdin", "conflict-marker-size"]
    try:
        code, out, err = run(argv, stdin=b"".join(os.fsencode(path) + b"\0" for path in paths))
    except OSError as e:
        raise BaseError(f"git check-attr failed in {root} ({type(e).__name__}: {e})") from e
    if code != 0:
        raise BaseError(f"git check-attr failed in {root} (exit {code}): {err.strip()[:200]}")
    values = out.split("\0")[2::3]  # path, attribute, value, for each path in the order given
    if len(values) != len(paths):
        raise BaseError(f"git check-attr in {root} gave {len(values)} answer(s) for {len(paths)} path(s)")
    sizes = {path: int(value) for path, value in zip(paths, values, strict=True) if MARKER_SIZE_VALUE.match(value)}
    return {path: size for path, size in sizes.items() if size > 0 and size != CONFLICT_MARKER_SIZE}


#: A ``conflict-marker-size`` git reads as a number: ASCII digits, a sign and leading blanks allowed, nothing after.
#: git's merge, tried on each, wrote nine-character markers for ``+9``, ``009`` and a vertical tab or form feed then
#: ``9`` (the only blanks ``.gitattributes`` keeps in a value), and seven for ``12abc``, ``9`` then a vertical tab,
#: ``0`` and ``-3``.
MARKER_SIZE_VALUE = re.compile(r"\A[ \t\n\v\f\r]*[+-]?[0-9]+\Z")


#: What ``marker_encodings`` lists: each tracked file under the root with a ``working-tree-encoding`` attribute, LFS
#: content left out as git grep leaves it out (``MARKER_GREP_PATHSPEC``).
ENCODED_PATHSPEC = (".", ":(exclude,attr:!working-tree-encoding)", ":(exclude,attr:filter=lfs)")


def marker_encodings(root: Path, run: GitRunner) -> dict[str, str]:
    """Each tracked file under ``root`` whose ``working-tree-encoding`` attribute names an encoding, and that
    encoding, relative to ``root``. git keeps such a file as UTF-8 in the index and writes its working-tree copy, a
    merge's markers included, in the encoding: UTF-16 has a NUL byte in every ASCII character, so git grep finds no
    marker in it, and ``conflict-marker`` decodes and reads it whatever it holds. One ``git ls-files`` lists them and
    one ``git check-attr --stdin`` gives their encodings, asked only when there is one. A failure is a
    ``BaseError``."""
    argv = ["git", "-C", str(root), "-c", "core.quotePath=true", "ls-files", "--", *ENCODED_PATHSPEC]
    try:
        code, out, err = run(argv)
    except OSError as e:
        raise BaseError(f"git ls-files failed in {root} ({type(e).__name__}: {e})") from e
    if code != 0:
        raise BaseError(f"git ls-files failed in {root} (exit {code}): {err.strip()[:200]}")
    paths = sorted({fc.path_text(git_path_bytes(line)) for line in out.split("\n") if line})  # once if unmerged
    if not paths:
        return {}
    argv = ["git", "-C", str(root), "check-attr", "-z", "--stdin", "working-tree-encoding"]
    try:
        code, out, err = run(argv, stdin=b"".join(os.fsencode(path) + b"\0" for path in paths))
    except OSError as e:
        raise BaseError(f"git check-attr failed in {root} ({type(e).__name__}: {e})") from e
    if code != 0:
        raise BaseError(f"git check-attr failed in {root} (exit {code}): {err.strip()[:200]}")
    values = out.split("\0")[2::3]
    if len(values) != len(paths):
        raise BaseError(f"git check-attr in {root} gave {len(values)} answer(s) for {len(paths)} path(s)")
    return {
        path: value
        for path, value in zip(paths, values, strict=True)
        if value not in ("unspecified", "unset", "set", "")
    }


def _base_tickets(git: Callable[..., tuple[int, str, str]], base: str, board_dir: str) -> frozenset[str] | None:
    """The ticket ids in ``board_dir`` at ``base``, or ``None`` when git cannot list it. A base whose board directory is
    absent or holds no ticket file has no tickets: an empty set, not an error. A parent's folder (an entry named for a
    ticket id) is listed too, and every ``.md`` in it but a README is a child ticket: the base passed the checks, so
    its folders held children only."""
    code, out, _ = git("ls-tree", "--name-only", base, "--", f"{board_dir}/")
    if code != 0:
        return None
    names = [posixpath.basename(line.strip()) for line in out.splitlines() if line.strip()]
    found = {name[: -len(".md")] for name in names if ticket_file_name(name) is not None}
    for folder in (name for name in names if ticket_file_name(f"{name}.md") is not None):
        code, out, _ = git("ls-tree", "--name-only", base, "--", f"{board_dir}/{folder}/")
        if code != 0:
            return None
        children = [posixpath.basename(line.strip()) for line in out.splitlines() if line.strip()]
        found |= {name[: -len(".md")] for name in children if name.endswith(".md") and name != "README.md"}
    return frozenset(found)


def _answer(git: Callable[..., tuple[int, str, str]], *args: str) -> str | None:
    """A git query with three outcomes: its output (exit 0), ``None`` when the thing asked for is absent (exit 1, as
    ``--quiet`` queries and ``merge-base`` with no common ancestor answer), and a ``BaseError`` for anything else."""
    code, out, err = git(*args)
    if code == 0:
        return out.strip()
    if code == 1:
        return None
    raise BaseError(f"git {' '.join(args)} failed (exit {code}): {err.strip()[:200]}")


def _branch(
    git: Callable[..., tuple[int, str, str]], base: str
) -> tuple[frozenset[str] | None, frozenset[str], frozenset[str]]:
    """What the commits of ``HEAD`` change since it left ``base``, the author names of those commits, merges left
    out (a pull request's checkout on CI is a merge the forge made), and the paths staged in the index, deletions
    left out (the commit being made, when the pre-commit hook runs this). ``(None, no one, nothing)`` when git
    gives no answer about the commits; a git failure is a ``BaseError``. Unstaged work is not read."""
    paths = _answer(git, "diff", "--name-only", "-z", f"{base}...HEAD")
    names = _answer(git, "log", "--no-merges", "--format=%an", f"{base}..HEAD")
    if paths is None or names is None:
        return None, frozenset(), frozenset()
    # deletions left out: `git rm --cached` stages one and leaves the file in the tree, where it would count
    staged = _answer(git, "diff", "--cached", "--name-only", "--diff-filter=d", "-z") or ""
    return (
        frozenset(path for path in paths.split("\0") if path),
        frozenset(n for n in names.splitlines() if n),
        frozenset(path for path in staged.split("\0") if path),
    )


def read_base(root: Path, board_dir: str, env: Mapping[str, str], run: GitRunner) -> Base:
    """The base ``ticket-kept`` compares the tree with, and ``journal-branch`` reads the branch's own commits against.

    **In a pull request on CI** (``GITHUB_BASE_REF`` set and not empty, and the root is the checkout,
    ``GITHUB_WORKSPACE``) the base is ``origin/<that branch>``, decided from the environment before git is asked
    anything, and **any** git failure is a ``BaseError``: CI expected a base, and a skip would hide every rename (a
    shallow checkout is the usual cause, so the message says to fetch the history).

    **Elsewhere** the root must be the top of a git work tree, and the base is the merge base of ``HEAD`` and the
    default branch (``origin/HEAD``, else a branch ``main``); on the default branch itself that is ``HEAD``, so an
    uncommitted rename is still found. A repository a CI job builds inside the runner (the day-0 run's) is not the
    checkout and is read this way. No git installed, no work tree, a root below the top, no commit yet, no default
    branch and no common ancestor are absent answers: a ``Base`` with no tickets and the reason. Any other git failure,
    a timeout or a refusal included, is an error.
    """

    def git(*args: str) -> tuple[int, str, str]:
        return run(["git", "-C", str(root), *args])

    ref = env.get("GITHUB_BASE_REF", "").strip()
    workspace = env.get("GITHUB_WORKSPACE", "").strip()
    if ref and workspace and Path(workspace).resolve() == root.resolve():
        base = f"origin/{ref}"
        try:
            tickets = _base_tickets(git, base, board_dir)
            changed, authors, staged = (None, frozenset(), frozenset()) if tickets is None else _branch(git, base)
        except OSError as e:
            raise BaseError(f"git could not be run in the pull request's checkout ({type(e).__name__}: {e})") from e
        if tickets is None:
            raise BaseError(
                f"the pull request's base {base} cannot be read, so ticket-kept cannot run; a shallow checkout has no "
                "base: add `fetch-depth: 0` to the checkout step in .github/workflows/ci.yml"
            )
        return Base(tickets, f"against {base}", changed, authors, staged, base)
    try:
        code, out, err = git("rev-parse", "--show-toplevel")
        if code != 0:
            if "not a git repository" in err.lower():
                return Base(None, f"{root} is not a git work tree")
            raise BaseError(f"git rev-parse --show-toplevel failed in {root} (exit {code}): {err.strip()[:200]}")
        top = out.strip()
        if Path(top).resolve() != root.resolve():
            return Base(None, f"{root} is not the top of its work tree ({top})")
        if _answer(git, "rev-parse", "--verify", "--quiet", "HEAD") is None:
            return Base(None, "no commit yet")
        branch = _answer(git, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or None
        if branch is None and _answer(git, "rev-parse", "--verify", "--quiet", "main") is not None:
            branch = "main"
        if branch is None:
            return Base(None, "no default branch (no origin/HEAD and no branch main)")
        commit = _answer(git, "merge-base", "HEAD", branch)
        if not commit:
            return Base(None, f"HEAD and {branch} have no common ancestor")
        tickets = _base_tickets(git, commit, board_dir)
        changed, authors, staged = _branch(git, commit)
    except FileNotFoundError as e:  # git is not installed: a skip
        return Base(None, f"git could not be run ({type(e).__name__}: {e})")
    except OSError as e:  # a git that hangs or is refused: the lookup failed, so the gate must not pass quietly
        raise BaseError(f"git failed in {root} ({type(e).__name__}: {e})") from e
    if tickets is None:
        raise BaseError(f"git cannot list {board_dir} at {commit}, the merge base with {branch}")
    return Base(tickets, f"against the merge base with {branch}", changed, authors, staged, commit)


# ---- journal-midnight (#315): a warning, never a finding
MIDNIGHT = "journal-midnight"
#: The git log that lists the branch's own commits with their committer time and their journal diff, pinned so no
#: configuration of the person's changes its shape: no colour, no external diff or text conversion, no signature
#: lines, the ``a/`` and ``b/`` prefixes, paths unquoted where git allows it, renames paired (a moved file shows only
#: the lines it changed) and no context lines (an empty one, should ``GIT_DIFF_OPTS`` bring some, printed as a space).
_MIDNIGHT_LOG = (
    "-c",
    "core.quotepath=false",
    "-c",
    "diff.suppressBlankEmpty=false",
    "-c",
    "log.showSignature=false",
    "log",
    "--no-merges",
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--find-renames",
    "--no-relative",
    "--src-prefix=a/",
    "--dst-prefix=b/",
    "--unified=0",
    "--patch",
    "--format=%x00%H %ct",
)
_HUNK_RE = re.compile(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_C_ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}

#: Reads a file as it was at a commit (``<commit>`` or ``<commit>^``, and the path); ``None`` when it cannot be read.
BlobReader = Callable[[str, str], str | None]


@dataclass(frozen=True)
class Crossing:
    """A commit, made on a UTC day after its journal file's day, that adds sections to that file."""

    rel: str
    commit: str
    day: date
    file_day: date
    titles: tuple[str, ...]


def unquote_git_path(text: str) -> str:
    """A path as git wrote it in a diff header: as is, or, when git C-quoted it (a double quote, a backslash or a
    control character in the name, or any byte past ASCII where ``core.quotePath`` is on), unquoted, its octal escapes
    read as UTF-8 bytes."""
    if len(text) < 2 or not (text.startswith('"') and text.endswith('"')):
        return text
    return git_path_bytes(text).decode("utf-8", errors="replace")


def git_path_bytes(text: str) -> bytes:
    """The bytes of a path as git printed it, C-quoted or not (``unquote_git_path``): a name that is not UTF-8 is
    given back exactly, for ``fc.path_text``."""
    if len(text) < 2 or not (text.startswith('"') and text.endswith('"')):
        return text.encode("utf-8", errors="surrogateescape")
    body, out, i = text[1:-1], bytearray(), 0
    while i < len(body):
        char = body[i]
        if char != "\\" or i + 1 == len(body):
            out += char.encode("utf-8")
            i += 1
        elif body[i + 1] in _C_ESCAPES:
            out.append(_C_ESCAPES[body[i + 1]])
            i += 2
        elif body[i + 1 : i + 4].isdigit() and len(body[i + 1 : i + 4]) == 3:
            out.append(int(body[i + 1 : i + 4], 8) & 0xFF)
            i += 4
        else:
            out += char.encode("utf-8")
            i += 1
    return bytes(out)


def _session_file_day(rel: str, journal_dir: str) -> date | None:
    """The day in a session file's name, when ``rel`` is a session file in its place in the journal; else ``None``."""
    if not well_placed(rel, journal_dir):
        return None
    return _real_day(posixpath.basename(rel)[:10])


def _diff_path(header: str, prefix: str) -> str | None:
    """The path a ``---`` or ``+++`` line names (``prefix``, ``a/`` or ``b/``, removed), or ``None`` for ``/dev/null``
    or another prefix. git ends the line with a tab when the name holds a space, and quotes a name it must."""
    target = unquote_git_path(header[4:].removesuffix("\t"))
    return target[len(prefix) :] if target.startswith(prefix) else None


#: One session file's change in one commit: its added ``###`` titles with their line numbers in the new file, the line
#: numbers of the removed ones in the old file, and the old file's path (another one when the commit moved the file).
Sections = tuple[list[tuple[str, int]], list[int], str]


def _commit_sections(patch: list[str], journal_dir: str) -> dict[str, Sections]:
    """For one commit's patch lines, the ``Sections`` of each session file it changes, by the file's new path.

    A line is a header only between ``diff --git`` and the first ``@@``: every line of a hunk starts ``+``, ``-``, a
    space for a context line (the log asks for none, but ``GIT_DIFF_OPTS`` outranks it; an empty one may be bare) or
    ``\\`` for a missing newline, so content that reads ``++ b/x`` is a ``+++ b/x`` line inside a hunk, and is content.
    Each hunk's header gives the first line number on each side, and a context line counts on both.

    A file moved within the journal folder, its lines largely unchanged, is paired by git's rename detection: moved
    with nothing changed it has no ``+++`` line and no hunk, so no sections; moved and changed it shows only the lines
    it changed, and its ``---`` line names the old path. A move in from outside the folder (the log reads only the
    folder), or one that changes more than git's similarity threshold allows, reads as a new file, every section
    added."""
    found: dict[str, Sections] = {}
    rel: str | None = None
    source: str | None = None
    in_header = False
    old_at = new_at = 0
    for line in patch:
        if line.startswith("diff --git "):
            in_header, rel, source = True, None, None
            continue
        if line.startswith("@@"):
            hunk = _HUNK_RE.match(line)
            in_header = False
            old_at, new_at = (int(hunk.group(1)), int(hunk.group(2))) if hunk else (0, 0)
            continue
        if in_header:
            if line.startswith("--- "):
                source = _diff_path(line, "a/")
            elif line.startswith("+++ "):
                rel = _diff_path(line, "b/")
                if rel is not None and _session_file_day(rel, journal_dir) is None:
                    rel = None
            continue
        sign = line[:1]
        if sign in (" ", ""):  # context, only when GIT_DIFF_OPTS outranks --unified=0 (bare when empty): one each side
            old_at, new_at = old_at + 1, new_at + 1
            continue
        if sign not in ("+", "-"):
            continue
        number = new_at if sign == "+" else old_at
        if sign == "+":
            new_at += 1
        else:
            old_at += 1
        title = _entry_title(line[1:]) if rel is not None else None
        if title is None or rel is None:
            continue
        added, removed, _ = found.setdefault(rel, ([], [], source or rel))
        if sign == "+":
            added.append((title, number))
        else:
            removed.append(number)
    return found


def _outside_fences(text: str | None, numbers: list[int]) -> list[int] | None:
    """Those of ``numbers`` that are ``###`` headings in the prose of ``text`` (outside fenced code, and still a heading
    once HTML comments are blanked); ``None`` when the text could not be read. Lines are numbered as git numbers them,
    split on ``\\n`` alone: a lone ``\\r`` is read as a space, so it does not move the lines after it."""
    if text is None:
        return None
    by_newline = text.replace("\r\n", "\n").replace("\r", " ")
    prose_at = {number for number, line in prose_lines(by_newline)[0] if _entry_title(line) is not None}
    return [number for number in numbers if number in prose_at]


def midnight_scan(log: str, journal_dir: str, read: BlobReader | None = None) -> tuple[list[Crossing], int, int]:
    """The crossings in the output of ``git log`` run with ``_MIDNIGHT_LOG``, how many records could not be read,
    and how many candidates were judged: a session file, in a commit made on a later UTC day, with a heading added.

    A crossing is a commit, by its committer time in UTC, that adds more ``###`` sections to a session file than it
    removes, where the file's day is before the commit's. A reworded heading is one out and one in, and is no new
    section; any other line (the ``Continued in:`` line, a fix inside a section) is no section at all. With ``read``,
    a heading inside fenced code or a comment is no section either, judged on the file as it was on each side of the
    commit; a file that cannot be read there makes its record unreadable. Without it, fences are not judged.

    A record is unreadable when its first line is not a commit and a committer time, or the time is one no date holds
    (past year 9999, or past what the platform takes): it is counted, never a crash. A stated limit: a commit that
    adds one section and removes another nets to nothing, and is not warned. The day is the committer's, so an amend,
    rebase or cherry-pick after midnight UTC re-dates the commit, and its sections are warned."""
    crossings: list[Crossing] = []
    unreadable = candidates = 0
    for record in log.split("\0")[1:]:
        lines = record.split("\n")
        head = lines[0].split(" ")
        try:
            if len(head) != 2 or not head[0]:
                raise ValueError(f"not a commit and a time: {lines[0][:80]!r}")
            commit, day = head[0], datetime.fromtimestamp(int(head[1]), tz=UTC).date()
        except (OverflowError, OSError, ValueError):
            unreadable += 1
            continue
        found: list[Crossing] = []
        readable = True
        for rel, (added, removed, source) in sorted(_commit_sections(lines[1:], journal_dir).items()):
            file_day = _session_file_day(rel, journal_dir)
            if file_day is None or file_day >= day or not added:
                continue
            candidates += 1
            if read is not None:  # the counts are compared only once fenced lines are out: one may hide on either side
                kept = _outside_fences(read(commit, rel), [number for _, number in added])
                gone = _outside_fences(read(f"{commit}^", source), removed) if removed else []
                if kept is None or gone is None:
                    readable = False
                    break
                added = [(title, number) for title, number in added if number in kept]
                removed = gone
            if len(added) <= len(removed):
                continue
            found.append(Crossing(rel, commit, day, file_day, tuple(title for title, _ in added)))
        if readable:
            crossings.extend(found)
        else:
            unreadable += 1
    return crossings, unreadable, candidates


def midnight_crossings(log: str, journal_dir: str, read: BlobReader | None = None) -> list[Crossing]:
    """The crossings of ``midnight_scan``, the count of unreadable records left out."""
    return midnight_scan(log, journal_dir, read)[0]


def journal_midnight(ctx: Context, base: Base, run: GitRunner) -> list[str]:
    """Warnings for the branch's own commits that add a section to a journal file dated before the commit's UTC day
    (#315): a session that went on past midnight UTC and kept writing to the day before's file.

    A warning, never a finding: the run's verdict does not change, and nothing it reads can make it raise. Only the
    commits from the base to ``HEAD`` are read, merges left out, so lines already on the default branch are never
    asked about (they are never moved). Silent with the journal module off. With no base, or a git that cannot be run
    or fails, it prints one line saying it could not tell, and stands down; records it cannot read are counted in one
    line, and the rest are still read."""
    if not ctx.module_on("journal"):
        return []
    if base.ref is None:
        return [f"{MIDNIGHT}: skipped: could not tell: {base.note or 'no base'}"]
    try:
        argv = ["git", "-C", str(ctx.root), *_MIDNIGHT_LOG, f"{base.ref}..HEAD", "--", ctx.docs.journal_dir]
        code, out, err = run(argv)
    except OSError as e:
        return [f"{MIDNIGHT}: skipped: could not tell: git could not be run ({type(e).__name__}: {e})"]
    if code != 0:
        return [f"{MIDNIGHT}: skipped: could not tell: git log failed (exit {code}): {err.strip()[:200]}"]

    def read(rev: str, rel: str) -> str | None:
        try:
            code, text, _ = run(["git", "-C", str(ctx.root), "cat-file", "blob", f"{rev}:{rel}"])
        except OSError:
            return None
        return text if code == 0 else None

    log = out.replace("\r\n", "\n")
    crossings, unreadable, candidates = midnight_scan(log, ctx.docs.journal_dir, read)
    _LOGGER.info(
        f"{MIDNIGHT}: read {log.count(chr(0))} commit(s) from {base.ref}..HEAD: {candidates} candidate(s), "
        f"{len(crossings)} warned, {unreadable} unreadable"
    )
    lines = [
        f"{MIDNIGHT}: warning: {c.rel}: commit {c.commit[:12]} on {c.day.isoformat()} (UTC) adds the section "
        f"{', '.join(f'`{t}`' for t in c.titles)} to the file for {c.file_day.isoformat()}: a session that crosses "
        "midnight UTC closes the earlier file with `**Continued in:**` and opens `YYYY-MM-DD-<login>-HHMM.md` with "
        "`**Preceded by:**` (journal.md); lines already merged are never moved"
        for c in crossings
    ]
    if unreadable:
        lines.append(f"{MIDNIGHT}: could not tell: {unreadable} record(s) of the git log unreadable")
    return lines


def check_ticket_kept(ctx: Context) -> list[Finding]:
    """Every ticket file on the base is still in the tree under the same name.

    A ticket id never changes once the ticket is on the default branch: designs, specs, plans, pull requests and commit
    messages name it, and the ones outside the checkout cannot be fixed by a rename. The links in the checkout cannot
    prove it either: a rename with every link updated passes them. So the tree is compared with the base (``read_base``,
    run by ``main``): a ticket file there that is gone here, deleted or renamed, is a finding. A new ticket is not. With
    no base the check finds nothing, and ``main`` prints why.
    """
    if ctx.base_tickets is None:
        return []
    present = {posixpath.basename(rel)[: -len(".md")] for rel in ticket_files(ctx)}
    return [
        Finding(
            "ticket-kept",
            posixpath.join(ctx.docs.board_dir, f"{ticket_id}.md"),
            f"ticket `{ticket_id}` is on the base and gone: a ticket id never changes once on main",
        )
        for ticket_id in sorted(ctx.base_tickets - present)
    ]


def _handoff_rules(ctx: Context, rel: str) -> list[Finding]:
    """The two rules every handoff is held to: a real ``Last updated`` day, and the line limit."""
    findings: list[Finding] = []
    updated = _last_updated(ctx, rel)
    if updated is None:
        findings.append(
            Finding("handoff", rel, "no `**Last updated:** YYYY-MM-DD` line; the journal-day check needs it")
        )
    elif updated[1] is None:
        findings.append(Finding("handoff", rel, f"`Last updated` {updated[0]!r} is not a real day (YYYY-MM-DD)"))
    count = len(split_lines(ctx.text(rel)))
    if count > ctx.handoff_max_lines:
        findings.append(
            Finding(
                "handoff",
                rel,
                f"{count} lines; the limit is {ctx.handoff_max_lines} (`handoff_max_lines` in framework.toml). "
                "A handoff past its limit has become a log: history is the journal and git; cut it",
            )
        )
    return findings


def check_handoff(ctx: Context) -> list[Finding]:
    """The shared handoff exists, is dated with a real day, and has not grown into a log (``handoff_max_lines``). Each
    file in the people directory is one login's handoff, or one lane's (``<login>.<lane>.md``): named so and nothing
    else (no README), not a name Windows reserves, on the roster when there is one, a lane's on its login's row, and
    held to the same two rules as the shared file. A lane file's name is held whatever ``lane_rules_from`` says: a file
    name has no day."""
    rel = ctx.docs.handoff
    if not ctx.has(rel):
        return [Finding("handoff", rel, "missing; a new session reads this first")]
    findings: list[Finding] = []
    if rel in ctx.texts:  # unreadable: the corpus check reports it
        findings += _handoff_rules(ctx, rel)
    logins = {person.login.lower() for person in ctx.people}
    rows = {person.login.casefold(): person for person in ctx.people}
    directory = ctx.docs.handoff_people_dir
    # the corpus is markdown, so the directory itself is listed too: ada.txt or a folder is "something else" as well
    listed = {posixpath.join(directory, name) for name in ctx.listing(ctx.root / directory)}
    for person_rel in sorted(listed | set(_people_files(ctx))):
        owner = _handoff_owner(person_rel)
        if owner is None:
            findings.append(
                Finding(
                    "handoff",
                    person_rel,
                    f"not named for a login or a lane ({directory}/<login>.md or {directory}/<login>.<lane>.md: a "
                    f"login of 1 to {fc.LOGIN_MAX} letters, digits or single hyphens; a lane of 1 to {fc.LANE_MAX} "
                    "lower-case ones); nothing else lives there, not a README",
                )
            )
            continue
        login, lane = owner
        if login.lower() in _WINDOWS_RESERVED:
            findings.append(
                Finding(
                    "handoff", person_rel, f"{login!r} is a name Windows reserves; a checkout there could not hold it"
                )
            )
        if logins and login.lower() not in logins:
            findings.append(
                Finding("handoff", person_rel, f"@{login} is not on the roster ([[people]] in framework.toml)")
            )
        elif lane is not None and not logins:
            findings.append(
                Finding(
                    "handoff",
                    person_rel,
                    "a lane handoff needs a roster that declares its lane ([[people]] in framework.toml)",
                )
            )
        elif lane is not None and rows[login.casefold()].lane_status(lane) is None:
            findings.append(
                Finding(
                    "handoff",
                    person_rel,
                    f"the lane '{lane}' is not on @{login}'s row "
                    "(lanes or retired_lanes in [[people]], framework.toml)",
                )
            )
        if person_rel in ctx.texts:
            findings += _handoff_rules(ctx, person_rel)
    return findings


# -------------------------------------------------------------------------
# the checks that read the glossary, the ADR headers and the link graph
def _is_separator(text: str) -> bool:
    """A table's ``| --- | --- |`` row (the leading pipe is optional, as in GitHub's tables)."""
    return set(text) <= set("|-: \t") and "-" in text


def _table_rows(lines: list[tuple[int, str]]) -> list[tuple[int, list[str], bool]]:
    """The data rows of the markdown tables in ``lines`` as (line number, cells, is a header row).

    A row starts with a pipe (inside a block quote too); a header row is the one above a separator row, which is
    dropped. Cells are stripped and an escaped pipe (a backslash then a pipe) stays inside its cell.
    """
    rows: list[tuple[int, list[str], bool]] = []
    for index, (number, line) in enumerate(lines):
        text = line.strip().lstrip(">").strip()
        if not text.startswith("|") or _is_separator(text):
            continue
        following = lines[index + 1][1].strip().lstrip(">").strip() if index + 1 < len(lines) else ""
        header = "|" in following and _is_separator(following)
        cells = [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", text.strip("|"))]
        rows.append((number, cells, header))
    return rows


def _term_text(span: str) -> str:
    """A bold span as a term: no markup inside, no trailing colon (``**Plan:**`` names ``Plan``)."""
    text = re.sub(r"[*`]", "", span).strip().rstrip(":").strip()
    emphasised = re.fullmatch(r"_([^_]|[^_].*[^_])_", text)  # _Plan_, but not an identifier such as __init__
    return emphasised.group(1).strip() if emphasised else text


def _glossary_rows(ctx: Context) -> list[tuple[int, list[str], bool]]:
    if ctx.docs.glossary not in ctx.texts:
        return []
    return _table_rows(prose_lines(ctx.text(ctx.docs.glossary))[0])


def glossary_terms(ctx: Context) -> set[str]:
    """The glossary's current terms, lowercase: every bold span in the first cell of a row that is not retired.

    A row may define several (``**Spec**, **Plan**``); the first version of this check registered only the first span,
    so a document naming ``Plan`` failed against a row that held it.
    """
    terms: set[str] = set()
    for _, cells, header in _glossary_rows(ctx):
        if header or not cells or cells[0].lstrip("*_` ").startswith("~~"):
            continue
        terms.update(_term_text(m.group(1)).lower() for m in _BOLD_RE.finditer(cells[0]))
    return terms


def _plain(cell: str) -> str:
    """A table cell without markup: links reduced to their text, emphasis and code marks and a final stop gone."""
    cell = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", cell)
    return (
        " ".join(re.sub(r"[*`]", "", cell).split()).rstrip(".,").strip()
    )  # not "_": it is part of hog_rendering.camera


def _retired_row(cells: list[str]) -> tuple[str, str] | None:
    """(retired term, replacement) from a retired-table row ``| ~~term~~ | replacement | why |``, or ``None`` if the
    row does not parse into exactly one *enforceable* term.

    A replacement is a **name**: short, with no sentence in it (no ``;`` or ``:``, no full stop followed by a space, no
    "or", at most six words). A cell that explains ("RETIRED. Unreal's term; here it is ...") or offers alternatives can
    never be matched on a line, so every use of the retired term would be a finding nobody could clear; the explanation
    belongs in the *Why* column and each alternative in a row of its own. A replacement that appears inside the retired
    term (``Color Stack Window`` replaced by ``Color Stack``) is found on every line that has the term, so the row
    would enforce nothing: also not enforceable. Found by running this on real glossaries.
    """
    if len(cells) < 2 or len(cells[0]) > 200 or len(cells[1]) > 200:
        return None
    match = re.fullmatch(r"~~\s*(?:\*\*|`)?([^~]+?)(?:\*\*|`)?\s*~~", cells[0])
    old = " ".join(match.group(1).split()) if match else ""
    new = _plain(cells[1])
    nameable = bool(re.search(r"\w", new)) and len(new.split()) <= 6 and not re.search(r"[;:]|\.\s|\bor\b", new, re.I)
    if not (old and re.search(r"\w", old) and nameable) or _phrase_re(new).search(old):
        return None
    return old, new


def retired_terms(ctx: Context) -> dict[str, str]:
    """The retired vocabulary, read from the glossary so there is one list and not two: retired term to replacement."""
    found: dict[str, str] = {}
    for _, cells, header in _glossary_rows(ctx):
        if header or not cells or not cells[0].lstrip("*_` ").startswith("~~"):
            continue
        parsed = _retired_row(cells)
        if parsed:
            found[parsed[0]] = parsed[1]
    return found


def _term_key(term: str) -> str:
    """A retired term as the vocabulary check matches it: any case, a run of spaces or hyphens being one gap."""
    return " ".join(word for word in re.split(r"[\s-]+", term.lower()) if word)


def _live_term_findings(ctx: Context) -> list[Finding]:
    """A live term with a second row (#374): two rows for one term are two definitions, and a reader finds one.

    A term is the same when ``_term_key`` says so (any case, a hyphen for a space) and its sense, the words in
    parentheses after it, is the same or absent in both: ``**Gate** (board)`` beside ``**Gate** (workflow)`` is two
    senses told apart, and so is a bare ``**Gate**`` beside either. A plural is another word, since nothing here can
    tell ``Specs`` from a term of its own. A term a row holds twice is one definition, not two.
    """
    findings: list[Finding] = []
    first: dict[tuple[str, str], int] = {}
    for number, cells, header in _glossary_rows(ctx):
        if header or not cells or cells[0].lstrip("*_` ").startswith("~~"):
            continue
        named: dict[tuple[str, str], str] = {}
        for match in _TERM_SENSE_RE.finditer(cells[0]):
            term, sense = _term_text(match.group(1)), " ".join((match.group(2) or "").split())
            named.setdefault((_term_key(term), _term_key(sense)), f"{term!r} ({sense})" if sense else repr(term))
        for key, shown in named.items():
            if key in first:
                findings.append(
                    Finding(
                        "glossary-row",
                        f"{ctx.docs.glossary}:{number}",
                        f"{shown} has a row already, at line {first[key]}: a term has one row; change that row, or "
                        "if this is another sense say which in parentheses after the term, as in `**Gate** (board)`",
                    )
                )
            else:
                first[key] = number
    return findings


def check_glossary_row(ctx: Context) -> list[Finding]:
    """Every row of the glossary's retired table parses into one enforceable term and a replacement, once; and a
    live term has one row (``_live_term_findings``).

    A row the parser cannot read is a term nobody enforces and nobody can tell is unenforced, which is worse than not
    listing it. So the table is machine-valid by construction: one retired spelling per row, unqualified, with a
    replacement that is a name not found inside the term, and no term twice (the later row would silently replace
    the earlier). A rule that cannot take that shape belongs in prose below the table, where it reads as a human
    instruction and not as an apparently checked one.
    """
    findings: list[Finding] = []
    seen: set[str] = set()
    for number, cells, header in _glossary_rows(ctx):
        if header or not cells or not cells[0].lstrip("*_` ").startswith("~~"):
            continue
        where = f"{ctx.docs.glossary}:{number}"
        parsed = _retired_row(cells)
        if parsed is None:
            findings.append(
                Finding(
                    "glossary-row",
                    where,
                    "retired-table row does not parse into one enforceable term and a replacement that is a short "
                    "name not found inside the term (`| ~~term~~ | name | why |`), so nothing enforces it; give it its "
                    "own row, or state the rule in prose below the table",
                )
            )
        elif _term_key(parsed[0]) in seen:
            findings.append(Finding("glossary-row", where, f"{parsed[0]!r} is retired twice; keep one row"))
        else:
            seen.add(_term_key(parsed[0]))
    return sorted(findings + _live_term_findings(ctx), key=lambda f: int(f.location.rpartition(":")[2]))


def _terms_section(lines: list[tuple[int, str]]) -> list[str] | None:
    """The lines of the ``## Terms introduced`` section (to the next level one or two heading), or ``None``.

    A deeper heading (``### Detail``) stays inside the section; a setext heading (a line underlined with ``---``) is
    not read as one.
    """
    start = next((i for i, (_, line) in enumerate(lines) if _TERMS_HEADING_RE.fullmatch(line.strip())), None)
    if start is None:
        return None
    body: list[str] = []
    for _, line in lines[start + 1 :]:
        if re.match(r"#{1,2}\s", line):
            break
        body.append(line)
    return body


def _terms_problems(section: list[str], known: set[str]) -> list[str]:
    """What is wrong with a *Terms introduced* section: nothing listed and not ``None``, or a term with no row.

    ``None`` is the section's first words, in any list or quote marker and emphasis, followed by anything (``None.
    This uses only existing terms.``). A term is a bold span, with markup and a trailing colon stripped.
    """
    first = next((line for line in section if line.strip()), "")
    first = re.sub(r"[*_`]", "", re.sub(r"^[>\s]*(?:[-*+]\s+)?", "", first)).strip()
    if _NONE_RE.match(first):
        return []
    terms = [_term_text(m.group(1)) for m in _BOLD_RE.finditer("\n".join(section))]
    if not terms:
        return ["`Terms introduced` lists no `**Term**` and does not say None"]
    return [
        f"term {term!r} has no row in the glossary; add it before using it"
        for term in terms
        if term.lower() not in known
    ]


def check_terms(ctx: Context) -> list[Finding]:
    """A design, spec or plan carries a ``## Terms introduced`` section: ``None``, or each term in bold with a row.

    The word is added to the glossary in the same change, before the document or code that uses it: a word whose
    meaning only its author holds is retrieved by nobody else. **It holds only the terms an author lists**; a new name
    in code with no entry here is judgment. An index (``README.md``) in those directories introduces nothing and is
    not asked. The documents that predate the rule are listed in ``terms_grandfathered`` and **that list only
    shrinks**: a listed file that is gone, outside ``terms_dirs`` or now has a sound section is a finding that says to
    remove it.
    """
    known = glossary_terms(ctx)
    findings: list[Finding] = []
    grandfathered = set(ctx.docs.terms_grandfathered)
    for path in sorted(grandfathered):
        if not any(_in_dir(path, d) for d in ctx.docs.terms_dirs):
            findings.append(Finding("terms", path, "is in terms_grandfathered but outside terms_dirs; remove it"))
        elif not ctx.has(path):
            findings.append(
                Finding("terms", path, "is in terms_grandfathered but not in the corpus; remove it from the list")
            )
    for rel in ctx.files:
        if not any(_in_dir(rel, d) for d in ctx.docs.terms_dirs) or posixpath.basename(rel).lower() == "readme.md":
            continue
        section = _terms_section(prose_lines(ctx.text(rel))[0])
        problems = ["no `## Terms introduced` section: list the glossary terms this introduces, or say None"]
        if section is not None:
            problems = _terms_problems(section, known)
        if rel in grandfathered:
            if not problems:
                findings.append(Finding("terms", rel, "now has a sound section; remove it from terms_grandfathered"))
            continue
        findings += [Finding("terms", rel, problem) for problem in problems]
    return findings


def _phrase_re(term: str) -> re.Pattern[str]:
    """``term`` as a whole word or phrase: not inside a longer word or hyphenated name. Each gap between its words
    matches one run of spaces or hyphens (so ``Preserve Alpha`` also finds ``preserve-alpha``); a gap is built once,
    however many spaces or hyphens the glossary wrote, so the pattern cannot backtrack on a long run."""
    words = [word for word in re.split(r"[\s-]+", term.strip()) if word]
    return re.compile(r"(?<![\w-])" + r"[\s-]+".join(re.escape(word) for word in words) + r"(?![\w-])", re.IGNORECASE)


def check_vocabulary(ctx: Context) -> list[Finding]:
    """A retired term appears only on a line that also names its replacement.

    The rule is deliberately this and not "never": the documents whose job is to record what changed (the ledger, an
    ADR's outcome, the glossary's own table) must be able to name the old thing, and each of them names the new one on
    the same line because that is what a migration note is. So the allowances are few: ``retired_exempt_dirs`` (by
    default only the append-only journal; a project can add more, and each one is a place the check does not look), a
    document that is ``Superseded`` or ``Abandoned`` (its subject is the retired thing), and, for one term, a
    document whose header (first 12 lines) translates it on a single line naming both.

    **Its limit**: the match is per line, so a sentence wrapped between a retired term and its replacement reads as a
    bare use; reflowing the sentence fixes it. The replacement cell of the glossary row is matched as written, so it
    must be the name to use.
    """
    terms = retired_terms(ctx)
    if not terms:
        return []
    patterns = {old: (_phrase_re(old), _phrase_re(new)) for old, new in terms.items()}
    findings: list[Finding] = []
    for rel in ctx.files:
        if rel == ctx.docs.glossary or any(_in_dir(rel, d) for d in ctx.docs.retired_exempt_dirs):
            continue
        lines = prose_lines(ctx.text(rel))[0]
        header = [line for number, line in lines if number <= STATUS_WINDOW]
        status = next((s for s in map(_status_of, header) if s), None)
        if status and status[0] in ("Superseded", "Abandoned"):
            continue
        for old, (old_re, new_re) in patterns.items():
            if any(old_re.search(line) and new_re.search(line) for line in header):
                continue
            for number, line in lines:
                if old_re.search(line) and not new_re.search(line):
                    findings.append(
                        Finding(
                            "vocabulary",
                            f"{rel}:{number}",
                            f"uses retired {old!r} without naming {terms[old]!r}; say {terms[old]!r}, or name both "
                            "if the line records the change (glossary, retired terms)",
                        )
                    )
    return findings


def _resolve(rel: str, target: str) -> str:
    """The repository-relative path ``target`` names from the document ``rel`` (a leading ``/`` is the root)."""
    joined = target.lstrip("/") if target.startswith("/") else posixpath.join(posixpath.dirname(rel), target)
    return posixpath.normpath(joined)


def check_orphan(ctx: Context) -> list[Finding]:
    """Every document in a governed directory can be reached by links from the map.

    A document written and never wired in is invisible to the agents the corpus exists to serve. The map is every file
    outside the governed directories (the root README, the entry file) and the ``orphan_allow`` entry points; a
    document is reached if some chain of links leads to it from there, so two documents that link only to each other
    are still orphans. Links are resolved to paths (against the linking document's directory), not matched by file
    name, so two files with one name in different folders are told apart. Dated session files are the journal index's
    business (``journal-index``) and carry no weight here. An extension beside its base (``python-project.md`` beside
    ``python.md``) is reached through the base, whose sentence names it, as an implicit edge from the base: a base
    nothing links is still an orphan, and so is its extension, even if the two link each other. One without its base
    is ``extension-base``'s finding and an orphan both; one whose base is unreadable is ``corpus``'s alone. A link to a
    directory does not reach what is inside it: link the file.
    """
    graph = {rel: {_resolve(rel, target) for target in link_targets(ctx.text(rel))} for rel in ctx.files}
    unreadable_base: set[str] = set()
    for rel in ctx.files:
        base = _extension_base(ctx, rel)
        if base in graph:
            graph[base].add(rel)  # the base's sentence names its extension: an edge no link carries
        elif base is not None and base in ctx.unreadable:
            unreadable_base.add(rel)

    def is_session(rel: str) -> bool:
        return _session_shaped_in_journal(ctx, rel)

    people = set(_people_files(ctx))  # a per-login handoff is reached by its name, as a session file is
    documents = {
        rel
        for rel in ctx.files
        if any(_in_dir(rel, d) for d in ctx.docs.governed_dirs)
        and not is_session(rel)
        and rel not in people
        and not _is_ticket_file(ctx, rel)  # a ticket file is reached by the rendered page; its own links still count
        and rel not in unreadable_base  # the corpus check's finding, not a second one here
    }
    reached = {rel for rel in ctx.files if rel not in documents} | set(ctx.docs.orphan_allow)
    queue = list(reached)
    while queue:
        node = queue.pop()
        if is_session(node):
            continue  # a journal entry is reached through its index, but its own links wire nothing in
        for path in graph.get(node, ()):
            if path not in reached and path in graph:
                reached.add(path)
                queue.append(path)
    return [
        Finding(
            "orphan",
            rel,
            "no chain of links leads to it from the map (a file outside governed_dirs, or an orphan_allow entry "
            "point); link it from the map that fits, or from an index the map links",
        )
        for rel in sorted(documents - reached)
    ]


def _declared(ctx: Context, rel: str) -> list[tuple[int, str, str]]:
    """The relationship headers of one ADR: (line number, kind, the ADR path linked), in file order.

    A header is ``**Superseded by:** [ADR-002](ADR-002-x.md)`` (or ``**Superseded by**:``, any case, in a list item or a
    block quote), with the link on the same line. The status line ``**Status:** Superseded by [ADR-002](...)`` is the
    same relation and counts as ``Superseded by``.
    """
    found: list[tuple[int, str, str]] = []
    for number, line in prose_lines(ctx.text(rel))[0]:
        match = _ADR_REF_RE.match(line)
        if match:
            kind, rest = _ADR_KIND[match.group(1).lower()], match.group(2)
        else:
            status = _status_of(line)
            if not status or status[0] != "Superseded":
                continue
            kind, rest = "Superseded by", status[1]
        found += [(number, kind, _resolve(rel, target)) for target in link_targets(rest)]
    return found


def check_adr_refs(ctx: Context) -> list[Finding]:
    """ADR relationship headers point both ways, in every direction.

    ``Superseded by`` needs a ``Supersedes`` in the target that links back, and the reverse; ``Extends`` and
    ``Extended by`` likewise. One side alone leaves a reader who arrives at the other document unaware of the relation,
    and the first version of this check (in the repository it came from) covered only three of the four directions.
    The target must link back to **this** ADR with the **inverse** kind, not merely carry some line of that kind or link
    here with the same one. A link to a file that is not an ADR in the corpus is the ``links`` check's finding. The
    header format is documented in ``Docs/standards/definition-of-done.md``.
    """
    adrs = set(_adr_files(ctx))
    declared = {rel: _declared(ctx, rel) for rel in sorted(adrs)}  # once per ADR, not once per relation line
    findings: list[Finding] = []
    for rel, relations in declared.items():
        for number, kind, target in relations:
            if target not in adrs:
                if target in ctx.files:  # a missing file is the links check's finding
                    findings.append(
                        Finding(
                            "adr-refs",
                            f"{rel}:{number}",
                            f"declares `{kind}` {posixpath.basename(target)}, which is not an ADR; an ADR "
                            "relation links ADRs, and any other link belongs in the text",
                        )
                    )
                continue
            back = _ADR_INVERSE[kind]
            if not any(k == back and linked == rel for _, k, linked in declared[target]):
                findings.append(
                    Finding(
                        "adr-refs",
                        f"{rel}:{number}",
                        f"declares `{kind}` {posixpath.basename(target)}, but {target} has no `{back}` line "
                        "linking back",
                    )
                )
    return findings


# -------------------------------------------------------------------------
# the pipeline's best (the design *Tickets take the pipeline's best*, 1.1 to 1.6). A ticket written before the change
# has none of the new lines and passes every rule below but ``ticket-status``: each fails only on a line that exists,
# and a rule that reads a missing line (``ticket-proof``, ``ticket-question``) holds a ticket in the new form only
# (``Ticket.new_form``). A ``State`` that opens with no status fails on every ticket, from 0.18.0.
_LEVEL_ONE_OR_TWO_RE = re.compile(r" {0,3}#{1,2}(?:[ \t]|$)")
#: The roster logins a ``Question`` opens with, then a colon: who answers it.
_QUESTION_RE = re.compile(rf"^(?P<logins>@{fc.LOGIN_PATTERN}(?:,[ \t]*@{fc.LOGIN_PATTERN})*)[ \t]*:[ \t]*\S")


def question_of(ticket: Ticket) -> tuple[tuple[str, ...], str] | None:
    """Who a ticket's ``Question`` asks (their logins, as written) and the question after the colon; ``None`` when it
    has no ``Question`` or one that names no one (``ticket-question``'s finding)."""
    value = ticket.lines.get("Question", "").strip()
    match = _QUESTION_RE.match(value)
    if match is None:
        return None
    logins = tuple(part.strip()[1:] for part in match.group("logins").split(","))
    return logins, value[match.end("logins") :].lstrip(" \t")[1:].strip()


def section_lines(text: str, heading: str) -> list[tuple[int, str]] | None:
    """The prose lines of a ticket's body section ``heading`` (``## Activity log``), up to the next heading of level one
    or two, with their numbers; ``None`` when the ticket has no such section."""
    found: list[tuple[int, str]] | None = None
    for number, line in prose_lines(text)[0]:
        if found is None:
            if line.startswith("## ") and _heading_matches(line, heading):
                found = []
            continue
        if _LEVEL_ONE_OR_TWO_RE.match(line):
            break
        found.append((number, line))
    return found


def activity_log(text: str) -> tuple[str, ...] | None:
    """A ticket's activity-log lines, blank lines left out and trailing white space removed; ``None`` with no log."""
    lines = section_lines(text, LOG_HEADING)
    return None if lines is None else tuple(line.rstrip() for _, line in lines if line.strip())


def _ticket_links(ctx: Context, rel: str, value: str, what: str) -> tuple[list[str], list[str]]:
    """The ticket files a ``what`` line links from ``rel``, and what is wrong with the line: a link that reaches no
    ticket on the board, a URL, an undefined reference, or no link at all. Read as ``waits-on`` reads its line."""
    tickets = set(ticket_files(ctx))
    destinations, undefined = _wait_destinations(value, ctx.text(rel))
    problems = [f"{what} [{label[:60]}], which is nothing the board has" for label in undefined]
    if not destinations and not undefined:
        problems.append(f"{what} {value[:60]!r}, which links nothing the board has")
    targets: list[str] = []
    for destination in destinations:
        path = unquote(destination.strip().split("#")[0].split("?")[0].strip())
        if _URL_RE.match(path):
            problems.append(f"{what} {path[:60]}: a URL is not a ticket, so nothing the board has")
            continue
        target = _resolve(rel, path)
        if target not in tickets or target not in ctx.texts:
            problems.append(f"{what} {path[:60]}, which is nothing the board has")
            continue
        targets.append(target)
    return targets, problems


def _new_tickets(ctx: Context) -> list[Ticket]:
    """Every readable ticket file of a board in directory form, read; none for a hand-kept board."""
    if not ctx.board_is_directory:
        return []
    return [read_ticket(ctx, rel) for rel in ticket_files(ctx) if rel in ctx.texts]


def _free_text_detail(ticket: Ticket) -> str:
    word = _STATUS_FOR_SECTION.get(ticket.section, "Draft")
    # Now also holds tickets pulled forward and not started, so its word is only the section's default (#574).
    default = " (the Now section's default; `Ready` if nobody has started it)" if ticket.section == "now" else ""
    return (
        f"`State` opens with no ticket status ({ticket.state[:40]!r}): write one of {', '.join(TICKET_STATUSES)} "
        f"first, `{word}` here{default}, and the free text after it"
    )


def check_ticket_status(ctx: Context) -> list[Finding]:
    """A ticket's ``State`` opens with a ticket status that fits its section (``TICKET_STATUSES``).

    A gate is not read: it closes by a person's decision, in place. ``Landed`` outside *Now* is ``board-state``'s
    finding, not a second one here. A ``State`` that opens with no status fails, on a ticket written before the
    statuses as on one in the new form: until 0.18.0 the old ticket's was a warning (``free_text_states`` lists them).
    """
    findings: list[Finding] = []
    for ticket in _new_tickets(ctx):
        if ticket.section not in BOARD_SECTIONS or ticket.section == "gate" or not ticket.state:
            continue
        status = ticket.status
        if status is None:
            findings.append(Finding("ticket-status", ticket.rel, _free_text_detail(ticket)))
            continue
        if status != "Landed" and ticket.section not in TICKET_STATUSES[status]:
            fits = ", ".join(TICKET_STATUSES[status])
            findings.append(
                Finding(
                    "ticket-status",
                    ticket.rel,
                    f"`State` opens with {status}, which fits {fits}, not {ticket.section}: change the Section or the "
                    "status",
                )
            )
    return findings


def free_text_states(ctx: Context) -> list[str]:
    """One line for each ticket whose ``State`` opens with no ticket status, naming the status to write: the list the
    0.18.0 hand step works through (``TICKET_STATUS_LIST``). Each is also a ``ticket-status`` finding. A file or folder
    in the board directory that could not be read has a line too, and so does the directory when it, or a folder above
    it, could not be listed: an empty list means none is left, never that a ticket went unread (the ``corpus`` check's
    finding). The unread are read whatever the board's form, which is decided from the files that could be read."""
    board_dir = ctx.docs.board_dir
    free = [
        f"ticket-status: {ticket.rel}: {_free_text_detail(ticket)}"
        for ticket in _new_tickets(ctx)
        if ticket.section in BOARD_SECTIONS and ticket.section != "gate" and ticket.state and ticket.status is None
    ]
    unread = [rel for rel in sorted(ctx.unreadable) if _in_scope(rel, board_dir, True)]
    if not unread and _unreadable_at(ctx, board_dir):
        unread = [board_dir]
    return free + [f"ticket-status: {rel}: could not be read, so this list may be incomplete" for rel in unread]


#: The option that prints ``free_text_states``, one line a ticket, exit 0: no other check runs.
TICKET_STATUS_LIST = "--ticket-status-list"


def _cycles(graph: Mapping[str, list[str]]) -> list[list[str]]:
    """Each cycle of ``graph`` once, as the path from its least node back to it (``a -> b -> a``)."""
    found: dict[frozenset[str], list[str]] = {}
    state: dict[str, int] = {}  # 1: on the path; 2: done

    def visit(node: str, path: list[str]) -> None:
        state[node] = 1
        path.append(node)
        for nxt in graph.get(node, []):
            if state.get(nxt) == 1:
                cycle = path[path.index(nxt) :]
                start = cycle.index(min(cycle))
                ordered = cycle[start:] + cycle[:start]
                found.setdefault(frozenset(ordered), [*ordered, ordered[0]])
            elif nxt not in state:
                visit(nxt, path)
        path.pop()
        state[node] = 2

    for node in sorted(graph):
        if node not in state:
            visit(node, [])
    return sorted(found.values())


def check_ticket_depends(ctx: Context) -> list[Finding]:
    """A ticket's ``Depends on`` line links tickets on the board, the dependencies form no cycle, and a ticket that has
    started (``STARTED_STATUSES``) has every dependency Landed.

    ``Depends on`` is execution order: this cannot start before that has landed. It is not ``Waits on`` (a decision
    that changes when the other lands), and a ticket may carry both. Links are read as ``waits-on`` reads its line.
    """
    findings: list[Finding] = []
    graph: dict[str, list[str]] = {}
    for ticket in _new_tickets(ctx):
        value = ticket.lines.get("Depends on")
        if value is None:
            continue
        targets, problems = _ticket_links(ctx, ticket.rel, value, "depends on")
        findings += [Finding("ticket-depends", ticket.rel, problem) for problem in problems]
        graph[ticket.rel] = targets
        if ticket.status not in STARTED_STATUSES:
            continue
        for target in targets:
            awaited = read_ticket(ctx, target)
            if awaited.status != "Landed":
                findings.append(
                    Finding(
                        "ticket-depends",
                        ticket.rel,
                        f'is {ticket.status} before "{awaited.title[:60]}" landed ({awaited.state[:40]}): a dependency '
                        "is Landed before the work starts",
                    )
                )
    for cycle in _cycles(graph):
        shown = " -> ".join(f"`{ticket_id(rel)}`" for rel in cycle)
        findings.append(Finding("ticket-depends", cycle[0], f"`Depends on` forms a cycle: {shown}"))
    return findings


def check_ticket_criteria(ctx: Context) -> list[Finding]:
    """A Landed ticket has no unticked item in its ``## Acceptance criteria`` section; an item that says why it was not
    done, as ``(not done: reason)``, passes, as in a plan (``landed-docs``)."""
    findings: list[Finding] = []
    for ticket in _new_tickets(ctx):
        if ticket.status != "Landed":
            continue
        lines = section_lines(ctx.text(ticket.rel), CRITERIA_HEADING)
        for number in _unticked_items(lines or []):
            findings.append(
                Finding(
                    "ticket-criteria",
                    f"{ticket.rel}:{number}",
                    "a Landed ticket with an unticked acceptance criterion: tick it, say `(not done: reason)`, or "
                    "the ticket has not landed",
                )
            )
    return findings


def check_ticket_proof(ctx: Context) -> list[Finding]:
    """A Landed ticket in the new form names its proof of done in a ``Proof`` line: a test, a check, a document's
    status, a measurement."""
    return [
        Finding(
            "ticket-proof",
            ticket.rel,
            "a Landed ticket with no `**Proof:**` line: name the evidence that it is done (a test, a check, a status)",
        )
        for ticket in _new_tickets(ctx)
        if ticket.status == "Landed" and ticket.new_form and "Proof" not in ticket.lines
    ]


def check_ticket_question(ctx: Context) -> list[Finding]:
    """A ``Question`` line opens with the login of who answers (``@login: the question``), on the roster when there is
    one; a Blocked ticket in the new form carries one, because a block nobody is asked to lift stays."""
    logins = {person.login.lower() for person in ctx.people}
    findings: list[Finding] = []
    for ticket in _new_tickets(ctx):
        question = ticket.lines.get("Question")
        if question is None:
            if ticket.status == "Blocked" and ticket.new_form:
                findings.append(
                    Finding(
                        "ticket-question",
                        ticket.rel,
                        "a Blocked ticket with no `**Question:**` line: ask it, naming who answers (`@login: ...`)",
                    )
                )
            continue
        match = _QUESTION_RE.match(question.strip())
        if match is None:
            findings.append(
                Finding(
                    "ticket-question",
                    ticket.rel,
                    "`Question` names no one: open it with who answers and a colon (`@login: which layout?`)",
                )
            )
            continue
        named = [part.strip()[1:] for part in match.group("logins").split(",")]
        off = [login for login in named if logins and login.lower() not in logins]
        if off:
            findings.append(
                Finding(
                    "ticket-question",
                    ticket.rel,
                    f"`Question` asks @{off[0]}, who is not on the roster ([[people]] in framework.toml)",
                )
            )
    return findings


def _log_day(line: str) -> str | None:
    """The real day that opens an activity-log line, or ``None``."""
    match = _LOG_DAY_RE.match(line)
    return match.group(1) if match is not None and fc.is_day(match.group(1)) else None


def _log_time(line: str) -> str | None:
    """The ``HH:MM`` after an activity-log line's day, when it is a real time; ``None`` otherwise."""
    match = _LOG_TIME_RE.match(line)
    if match is None or int(match.group(2)) > 23 or int(match.group(3)) > 59:
        return None
    return f"{match.group(2)}:{match.group(3)}"


def _log_before(first: str, second: str) -> bool:
    """Whether activity-log line ``first`` is later than ``second`` by what both say: the day, then, on one day, the
    time when both have one. Each must have a real day (``_log_day``)."""
    day_one, day_two = _log_day(first), _log_day(second)
    assert day_one is not None and day_two is not None
    if day_one != day_two:
        return day_one > day_two
    time_one, time_two = _log_time(first), _log_time(second)
    return time_one is not None and time_two is not None and time_one > time_two


def log_fault(old: tuple[str, ...], new: tuple[str, ...]) -> str | None:
    """What is wrong with ``new`` as a later copy of the activity log ``old``, or ``None``.

    Every line of ``old`` is in ``new``, unedited and in its order (matched as early as it can be). A line ``new``
    adds after the last of them is free; one added among them, as when the base took a line while the branch added
    its own and the two were merged by time (issue 478), has a real day, no earlier than the nearest base line before
    it that has a day and no later than the nearest one after it; on that same day, its time is no earlier or later
    than theirs when both have one. A copy of a base line is a new line, placed by its day like any other."""
    at: list[int] = []
    for index, line in enumerate(old):
        start = at[-1] + 1 if at else 0
        found = next((i for i in range(start, len(new)) if new[i] == line), None)
        if found is None:
            return (
                f"activity-log line {index + 1} on the base was edited, removed or moved ({line[:80]!r}): the log is "
                "append-only, so a correction is a new line at its end"
            )
        at.append(found)
    kept = set(at)
    for i in range(at[-1] if at else 0):
        if i in kept:
            continue
        before = next((new[j] for j in reversed(at) if j < i and _log_day(new[j]) is not None), None)
        after = next((new[j] for j in at if j > i and _log_day(new[j]) is not None), None)
        if (
            _log_day(new[i]) is None
            or (before is not None and _log_before(before, new[i]))
            or (after is not None and _log_before(new[i], after))
        ):
            return (
                f"activity-log line {i + 1} ({new[i][:80]!r}) sits among the base's lines out of day order: the log "
                "is append-only, so a new line goes at its end, or among the base's lines by its day"
            )
    return None


def check_ticket_log(ctx: Context) -> list[Finding]:
    """A ticket's ``## Activity log`` is append-only: every line it has on the base (``ctx.base_logs``) is still there,
    unedited and in its order, and a new line comes after them or among them by its day (``log_fault``). With no base
    the check finds nothing, and ``main`` says why. A ticket gone from the tree is ``ticket-kept``'s finding."""
    if ctx.base_logs is None:
        return []
    findings: list[Finding] = []
    for rel, old in sorted(ctx.base_logs.items()):
        if rel not in ctx.texts:
            continue
        fault = log_fault(old, activity_log(ctx.text(rel)) or ())
        if fault is not None:
            findings.append(Finding("ticket-log", rel, fault))
    return findings


# ---- where it stopped (ticket-stopped)
#: A line of the *Where it stopped* section, ``- **Label:** value``, the colon inside or outside the bold (P-71); unlike
#: ``_TICKET_LINE_RE`` a label may hold a hyphen (``Half-built``).
_STOPPED_LINE_RE = re.compile(r"^[-*+][ \t]+\*\*(?P<label>[A-Za-z][A-Za-z -]*?)(?::\*\*|\*\*:)[ \t]*(?P<value>.*)$")
#: An activity-log line's day: the ``YYYY-MM-DD`` that opens it, after its list marker.
_LOG_DAY_RE = re.compile(r"^[-*+][ \t]+([0-9]{4}-[0-9]{2}-[0-9]{2})(?![0-9])")
#: An activity-log line's day and the ``HH:MM`` after it.
_LOG_TIME_RE = re.compile(r"^[-*+][ \t]+([0-9]{4}-[0-9]{2}-[0-9]{2})[ \t]+([0-9]{2}):([0-9]{2})(?![0-9])")
#: The section's labels, in their order, each with what to write when it is empty.
STOPPED_LABELS = ("Line", "Half-built", "Next")
_STOPPED_HINTS = {
    "Line": "the branch and whether it is pushed",
    "Half-built": "what exists and is not finished, or nothing",
    "Next": "the first step of whoever picks it up",
}
_PR_NUMBER = r"[1-9][0-9]{0,8}"
#: ``Line``'s forms (the ADR's): ``no branch yet``; `` `<branch>`, pushed `` or ``not pushed``; with ``pushed``, then
#: ``; #<n>`` or ``; [#<n>](<http or https URL ending /pull/<n>>)``, either optionally followed by `` (draft)``. The
#: words match in any case.
_NO_BRANCH_RE = re.compile(r"no[ \t]+branch[ \t]+yet", re.IGNORECASE)
_STOPPED_BRANCH_RE = re.compile(
    r"`(?P<branch>[^`]*)`[ \t]*,[ \t]*(?P<push>pushed|not[ \t]+pushed)"
    rf"(?:[ \t]*;[ \t]*(?:#(?P<number>{_PR_NUMBER})|\[#(?P<linked>{_PR_NUMBER})\]"
    rf"\(https?://[^\s()<>]+/pull/(?P<url>{_PR_NUMBER})\))(?P<draft>[ \t]+\(draft\))?)?",
    re.IGNORECASE,
)
#: The number a ``Pull request`` line names: its first ``#<n>`` or ``/pull/<n>``.
_PULL_REQUEST_NUMBER_RE = re.compile(r"#([0-9]+)|/pull/([0-9]+)")


@dataclass(frozen=True)
class Stopped:
    """A ticket's *Where it stopped*, read: the branch (``None``: no branch yet), whether it is pushed, the pull request
    (from the ticket's ``Pull request`` line, else from ``Line``), whether ``Line`` calls it a draft, and the two
    other values."""

    branch: str | None
    pushed: bool
    pull_request: int | None
    draft: bool
    half_built: str
    next: str


def log_days(text: str) -> list[str]:
    """The real days (``fc.is_day``) that open a ticket's activity-log lines, in the log's order; none with no log."""
    days: list[str] = []
    for line in activity_log(text) or ():
        match = _LOG_DAY_RE.match(line)
        if match is not None and fc.is_day(match.group(1)):
            days.append(match.group(1))
    return days


def _heading_number(text: str, heading: str) -> int | None:
    """The line number of the level-two heading ``heading`` in ``text``'s prose, or ``None``."""
    return next(
        (n for n, line in prose_lines(text)[0] if line.startswith("## ") and _heading_matches(line, heading)), None
    )


def _stopped_items(lines: list[tuple[int, str]]) -> tuple[list[tuple[str, str]], list[str]]:
    """The section's labelled lines, each ``(label, value)`` with its continuation lines joined to the value, and the
    details of the lines that are not one of ``STOPPED_LABELS``."""
    items: list[tuple[str, str]] = []
    details: list[str] = []
    for _, line in lines:
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        if items and (indent >= 2 or line.startswith("\t")):  # continues the item above
            label, value = items[-1]
            items[-1] = (label, f"{value.rstrip()} {line.strip()}".strip())
            continue
        match = _STOPPED_LINE_RE.match(line)
        if match is None or match.group("label") not in STOPPED_LABELS:
            details.append(f"a line that is not **Line:**, **Half-built:** or **Next:**: {line.strip()[:60]}")
            items.append(("", ""))  # a continuation below belongs to this line, not to the label above it
            continue
        items.append((match.group("label"), match.group("value")))
    return [(label, value) for label, value in items if label], details


def _pull_request_number(ticket: Ticket) -> int | None:
    match = _PULL_REQUEST_NUMBER_RE.search(ticket.lines.get("Pull request", ""))
    return None if match is None else int(match.group(1) or match.group(2))


def where_it_stopped(ticket: Ticket, text: str) -> tuple[Stopped | None, list[str]]:
    """``ticket``'s ``## Where it stopped`` section read from its ``text``, and the details of the ``ticket-stopped``
    findings it earns: an empty list is accepted. ``None`` when the section is missing, a label is missing, or ``Line``
    is out of form. One reader for the check, the view and the page."""
    lines = section_lines(text, WHERE_HEADING)
    if lines is None:
        status = ticket.status or ticket.state[:40]
        return None, [
            f"a ticket in flight ({status}) has no `{WHERE_HEADING}`: add it before `{LOG_HEADING}`, with its "
            "**Line:**, **Half-built:** and **Next:**"
        ]
    details: list[str] = []
    where_at, log_at = _heading_number(text, WHERE_HEADING), _heading_number(text, LOG_HEADING)
    if where_at is not None and log_at is not None and where_at > log_at:
        details.append(f"the `{WHERE_HEADING}` section comes after `{LOG_HEADING}`: move it above")
    items, others = _stopped_items(lines)
    details += others
    labels = [label for label, _ in items]
    values: dict[str, str] = {}
    for label, value in items:
        values.setdefault(label, value.strip())
    for label in STOPPED_LABELS:
        if labels.count(label) == 0:
            details.append(f"the `{WHERE_HEADING}` section has no **{label}:** line")
        elif labels.count(label) > 1:
            details.append(f"**{label}:** is given twice in `{WHERE_HEADING}`")
    firsts = list(dict.fromkeys(labels))
    if firsts != [label for label in STOPPED_LABELS if label in firsts]:
        details.append(
            f"the lines are **Line:**, **Half-built:**, **Next:**, in that order; found: {', '.join(labels)}"
        )
    for label in STOPPED_LABELS:
        if label in values and not values[label]:
            details.append(f"**{label}:** is empty: {_STOPPED_HINTS[label]}")
    line = values.get("Line", "")
    branch: str | None = None
    pushed = draft = False
    named: int | None = None
    in_form = bool(line) and _NO_BRANCH_RE.fullmatch(line) is not None
    if line and not in_form:
        match = _STOPPED_BRANCH_RE.fullmatch(line)
        if match is not None:
            branch = match.group("branch")
            pushed = match.group("push").lower() == "pushed"
            linked, url = match.group("linked"), match.group("url")
            number = match.group("number") or linked
            in_form = fc.is_branch_name(branch) and (number is None or pushed) and (linked is None or linked == url)
            named = int(number) if number is not None else None
            draft = match.group("draft") is not None
    if line and not in_form:
        details.append(f"**Line:** is {line[:60]}; write `<branch>`, pushed (or not pushed), or no branch yet")
    declared = _pull_request_number(ticket)
    if in_form and named is not None and declared is not None and named != declared:
        details.append(f"**Line:** names #{named}, and `Pull request` names #{declared}")
    if not in_form or any(label not in values for label in STOPPED_LABELS):
        return None, details
    pull_request = declared if declared is not None else named
    stopped = Stopped(branch, pushed, pull_request, draft, values["Half-built"], values["Next"])
    return stopped, details


def check_ticket_stopped(ctx: Context) -> list[Finding]:
    """With ``checks.stream_rules_from`` a day, a ticket in flight (``IN_FLIGHT``) whose newest activity-log day is on
    or after it carries a sound ``## Where it stopped`` before its log (``where_it_stopped``). A gate and a parent (a
    ticket whose folder holds children) are not held, nor a ticket with no dated log line; children are. Reads the
    working tree only: an unreadable ticket file is the ``corpus`` check's."""
    day = ctx.stream_rules_day
    if day is None or not ctx.board_is_directory:
        return []
    board_dir = ctx.docs.board_dir
    parents = {_child_folder(rel, board_dir) for rel in ticket_files(ctx)} - {None}
    findings: list[Finding] = []
    for ticket in _new_tickets(ctx):
        if ticket.section == "gate" or ticket.id in parents or ticket.status not in IN_FLIGHT:
            continue
        text = ctx.text(ticket.rel)
        days = log_days(text)
        if not days or max(days) < day:
            continue
        _, details = where_it_stopped(ticket, text)
        findings += [Finding("ticket-stopped", ticket.rel, detail) for detail in details]
    return findings


# ---- deferral-ticket (#609): deferred work is tied to the board
#: A deferral section's heading: ``##`` or ``###``, its text starting *Not in*, *Out of scope*, or
#: *What ... does not do* (whole words, case ignored). *What does not change* and *What this does not decide*
#: are not deferrals.
_DEFERRAL_TITLE_RE = re.compile(r"(?:not\s+in|out\s+of\s+scope|what(?:\s+\S+)*?\s+does\s+not\s+do)\b", re.IGNORECASE)
#: What a heading's text may open with before its words: emphasis markers and a section number (``10.``, ``2.3``),
#: in either order (``**10. Out of scope**``, ``10. *Out of scope*``).
_HEADING_PREFIX_RE = re.compile(r"^[*_]*(?:\d+(?:\.\d+)*\.?\s+)?[*_]*")
#: An ATX heading of any level, up to three spaces in, with its optional closing sequence: its level and text.
_ATX_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
#: A thematic break (``---``, ``* * *``, ``___``): a rule across the page, not a list item.
_THEMATIC_BREAK_RE = re.compile(r"^([-*_])(?:[ \t]*\1){2,}[ \t]*$")
#: A deferred item's first line: a bullet or an ordered marker at the margin, then a space or tab, or nothing.
_ITEM_RE = re.compile(r"^((?:[-*+]|\d{1,9}[.)]))(?:([ \t]+)(.*))?$")
#: A link to one forge issue: ``https://<host>/<path>/issues/<number>``, a comment's fragment allowed.
_ISSUE_URL_RE = re.compile(r"https?://\S+/issues/\d+(?:[/?#]\S*)?$")
#: A URL anywhere in an item's text, outside code spans (an autolink or a bare URL is a link on GitHub), and the
#: path that makes it one issue's: read apart, one URL at a time, so a text of many ``http://`` stays linear.
_URL_IN_TEXT_RE = re.compile(r"(?<![\w/])https?://[^\s<>()]+")
_ISSUE_PATH_RE = re.compile(r"/issues/\d+(?!\w)")
#: The words that answer for an item with no ticket, and its reason.
_NO_TICKET_RE = re.compile(r"No ticket:[ \t]*\S")
#: How many characters of an item, or of a heading, a finding quotes.
DEFERRAL_QUOTE = 60
DEFERRAL_UNTICKETED = (
    "deferred work names no ticket: link its board ticket or forge issue, or end it `No ticket: <reason>`"
)
DEFERRAL_PROSE = (
    "a deferral section written as prose: make each deferred item a list item at the margin, with its ticket or "
    "`No ticket:`"
)


@dataclass(frozen=True)
class Deferral:
    """One thing a deferral section holds: a top-level list item (``kind`` ``"item"``, its lines joined in
    ``text``) or, for a section with no list, the section itself (``"prose"``, its heading's text); ``line`` is
    where it starts."""

    kind: str
    line: int
    text: str


def deferrals(text: str) -> list[Deferral]:
    """The deferral sections of ``text`` read into their items, outside fenced code.

    A section starts at a ``##`` or ``###`` ATX heading ``_DEFERRAL_TITLE_RE`` matches, up to three spaces in, and
    runs to the next ATX heading of the same or a higher level; a deeper heading inside it does not end it. An
    underlined (setext) heading is not read as one.

    The reading is the workflow's own, not CommonMark's, so a writer can predict it (#609). An item is a line at the
    margin that starts with a list marker (``-``, ``*``, ``+``, or a number and ``.`` or ``)``) and a space or tab,
    or is the marker alone; a rule is no item. Its text is that line and every line after it up to the next item, a
    heading, a rule at the margin, a fenced block that opens at the margin, or a line at the margin after a blank line.
    So an indented line, a nested list, an indented fence and a line straight after the item's text are all the
    item's. A comment counts as a blank line, and a fence in the item as one too. A list indented from the margin is no
    item: it is the section's prose. A section with prose and no item is one ``"prose"`` deferral; an empty one is
    nothing.
    """
    raw = split_lines(text)
    found: list[Deferral] = []
    level: int | None = None  # the open section's heading level
    heading, heading_line, items, prose_seen = "", 0, 0, False
    item: list[str] | None = None
    texts: dict[int, list[str]] = {}  # each item's lines, by its place in ``found``, joined once at the end
    blank_before = False  # a blank line, a comment or a fence since the last line of text
    previous = 0  # the last line read: a gap after it is a fenced block ``prose_lines`` took out

    def close() -> None:
        if level is not None and items == 0 and prose_seen:
            found.append(Deferral("prose", heading_line, heading))

    for number, line in prose_lines(text)[0]:
        if number > previous + 1:  # a fenced block was taken out: one that opens at the margin ends the item
            if item is not None and not raw[previous][:1].isspace():
                item = None
            blank_before = True
        previous = number
        head = _ATX_HEADING_RE.match(line)
        if head:
            depth, title = len(head.group(1)), (head.group(2) or "").strip()
            if level is not None and depth <= level:
                close()
                level = None
            words = _HEADING_PREFIX_RE.sub("", title, count=1)
            if level is None and depth in (2, 3) and _DEFERRAL_TITLE_RE.match(words):
                level, heading, heading_line, items, prose_seen = depth, title, number, 0, False
            item, blank_before = None, False
            continue
        if level is None:
            continue
        if not line.strip():  # blank, or a comment's lines
            blank_before = True
            continue
        if _THEMATIC_BREAK_RE.match(line):  # at the margin, as both patterns are
            item = None
            continue
        marker = _ITEM_RE.match(line)
        if marker:
            item = [marker.group(3)] if marker.group(3) else []
            found.append(Deferral("item", number, ""))
            texts[len(found) - 1] = item
            items += 1
        elif item is not None and not (blank_before and not line[:1].isspace()):
            item.append(line.strip())
        else:
            item, prose_seen = None, True
        blank_before = False
    close()
    for at, parts in texts.items():
        found[at] = Deferral("item", found[at].line, " ".join(parts))
    return found


def deferral_tied(rel: str, item: str, doc_text: str, board_dir: str) -> bool:
    """The item links a ticket file in ``board_dir`` (its README is an index, not a ticket), inline or by a reference
    ``doc_text`` defines, or names one forge issue by its URL (a link, an autolink or bare), or carries ``No ticket:``
    and a reason; a link or URL in a code span is none."""
    code_free = _blank_code_spans(item)
    if _NO_TICKET_RE.search(code_free) or any(
        _ISSUE_PATH_RE.search(url.group(), url.group().index("//") + 3) for url in _URL_IN_TEXT_RE.finditer(code_free)
    ):
        return True
    links, _ = header_line_links(rel, item, doc_text)
    for destination, path in links:
        if path is None:
            if _ISSUE_URL_RE.match(destination):
                return True
        elif _in_dir(path, board_dir) and path.endswith(".md") and posixpath.basename(path).lower() != "readme.md":
            return True
    return False


def check_deferral_ticket(ctx: Context) -> list[Finding]:
    """With ``checks.deferral_rules_from`` a day, a design, spec or plan git first added on it or after, or has never
    seen, ties each deferred item to the board (``deferral_tied``), and writes a deferral section as a list. Silent
    with no day, and when git gave no answer (``added_days`` ``None``: ``main`` says why)."""
    day = ctx.deferral_rules_day
    if day is None or ctx.added_days is None:
        return []
    findings: list[Finding] = []
    for rel in ctx.files:
        name = posixpath.basename(rel).lower()
        if name == "readme.md" or not any(_in_dir(rel, d) for d in ctx.docs.terms_dirs):
            continue
        added = ctx.added_days.get(rel)
        if added is not None and added < day:
            continue
        text = ctx.text(rel)
        for deferral in deferrals(text):
            quoted = f"`{deferral.text[:DEFERRAL_QUOTE].strip()}`"
            if deferral.kind == "prose":
                findings.append(Finding("deferral-ticket", f"{rel}:{deferral.line}", f"{quoted} {DEFERRAL_PROSE}"))
            elif not deferral_tied(rel, deferral.text, text, ctx.docs.board_dir):
                findings.append(Finding("deferral-ticket", f"{rel}:{deferral.line}", f"{quoted} {DEFERRAL_UNTICKETED}"))
    return findings


#: The git log that names each file a commit added under the folders asked, with the commit's committer time: merges
#: diffed against their first parent (a file first added in a merge is otherwise never listed), renames not paired (a
#: renamed file is added under its new name), names relative to the root and NUL-separated (``-z`` writes them
#: unquoted, whatever ``core.quotepath`` says, and no colour reaches this format), no signature lines, and the root
#: commit's files listed whatever ``log.showRoot`` the machine sets.
_ADDED_LOG = (
    "-c",
    "log.showSignature=false",
    "-c",
    "log.showRoot=true",
    "log",
    "-z",
    "--diff-merges=first-parent",
    "--diff-filter=A",
    "--no-renames",
    "--relative",
    "--format=%x01%ct",
    "--name-only",
)


#: A commit's full object name, SHA-1 or SHA-256, as git writes it in ``MERGE_HEAD``.
_OBJECT_NAME_RE = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def _merge_heads(path: Path) -> list[str]:
    """The commits a merge not yet committed brings in: one per line of git's ``MERGE_HEAD`` file, every head of an
    octopus merge (``rev-parse MERGE_HEAD`` names only the first), and none when there is no such file. A file that
    cannot be read, or holds anything but commit names, is a ``BaseError``: what it brings in would read as new.
    """
    try:
        names = path.read_text(encoding="ascii").split()
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as e:
        raise BaseError(f"{path} could not be read ({type(e).__name__}: {e})") from e
    if not names or not all(_OBJECT_NAME_RE.fullmatch(name) for name in names):
        raise BaseError(f"{path} names no merge head the check can read: {' '.join(names)[:80]!r}")
    return names


def read_added_days(root: Path, dirs: tuple[str, ...], run: GitRunner) -> tuple[dict[str, str] | None, str]:
    """The UTC day git first added each file under ``dirs``, by root-relative path, and ``""``; or ``None`` and why
    not: no git, no work tree or a shallow clone. With no commit yet, nothing was added (``{}``). Any other git failure,
    a timeout or a refusal included, and output that is not in git log's shape (no record, or a record whose time no
    day holds), is a ``BaseError``: a document whose day is unknown would read as new. Stated limits: a file is dated
    by the earliest commit in the branch's history that adds it (``%ct``), with every merged head's history while a
    merge is not yet committed: a merged branch's own commit, a rename's commit, the commit that lands it by a squash,
    rebase or cherry-pick, and a file deleted and added back by its first add.
    """

    def git(*args: str) -> tuple[int, str, str]:
        return run(["git", "-C", str(root), *args])

    try:
        code, out, err = git("rev-parse", "--is-inside-work-tree")
        if code != 0 and "not a git repository" not in err.lower():
            raise BaseError(f"git rev-parse --is-inside-work-tree failed in {root} (exit {code}): {err.strip()[:200]}")
        if code != 0 or out.strip() == "false":  # outside a repository, or inside its .git folder
            return None, f"{root} is not a git work tree"
        if out.strip() != "true":
            raise BaseError(f"git rev-parse --is-inside-work-tree in {root} answered {out.strip()[:80]!r}")
        if _answer(git, "rev-parse", "--verify", "--quiet", "HEAD") is None:
            return {}, ""
        shallow = _answer(git, "rev-parse", "--is-shallow-repository")
        if shallow == "true":
            return None, "a shallow clone: history is cut, so the day each document was added is unknown"
        if shallow != "false":
            raise BaseError(f"git rev-parse --is-shallow-repository in {root} answered {(shallow or '')[:80]!r}")
        # a merge not yet committed (the commit hook's case): what it brings in is in the merged branches' history
        code, out, err = git("rev-parse", "--git-path", "MERGE_HEAD")
        if code != 0:
            raise BaseError(f"git rev-parse --git-path MERGE_HEAD failed in {root} (exit {code}): {err.strip()[:200]}")
        if not out.strip():
            raise BaseError(f"git rev-parse --git-path MERGE_HEAD in {root} answered no path")
        heads = _merge_heads(root / out.strip())
        code, out, err = git(*_ADDED_LOG, "HEAD", *heads, "--", *dirs)
    except FileNotFoundError as e:
        return None, f"git could not be run ({type(e).__name__}: {e})"
    except OSError as e:
        raise BaseError(f"git failed in {root} ({type(e).__name__}: {e})") from e
    if code != 0:
        raise BaseError(f"git log failed in {root} (exit {code}): {err.strip()[:200]}")
    days: dict[str, str] = {}
    if out.strip() and not out.startswith("\x01"):
        raise BaseError(f"git log wrote no record the check can read in {root}: {out[:80]!r}")
    for record in out.split("\x01")[1:]:  # the earliest add wins, whatever order a skewed clock gives the log
        stamp, *names = record.split("\0")
        try:
            day = datetime.fromtimestamp(int(stamp.strip()), UTC).date().isoformat()
        except (ValueError, OverflowError, OSError) as e:
            # could not tell which day: the documents it names would read as new, so the run stops instead
            raise BaseError(f"a record of git log that the check cannot read in {root}: {stamp[:40]!r}") from e
        for name in names:
            name = name.strip("\n")
            if name:
                days[name] = min(day, days.get(name, day))
    _LOGGER.info(f"read the add day of {len(days)} file(s) under {', '.join(dirs)}")
    return days, ""


def check_ticket_parent(ctx: Context) -> list[Finding]:
    """A child ticket's ``Parent`` line links its folder's ticket, a ticket outside a folder has no ``Parent``, and a
    folder named for a ticket id has that ticket beside it."""
    if not ctx.board_is_directory:
        return []
    board_dir = ctx.docs.board_dir
    findings: list[Finding] = []
    for rel in _board_entries(ctx):
        name = posixpath.basename(rel)
        if (ctx.root / rel).is_dir() and ticket_file_name(f"{name}.md") is not None and not ctx.has(f"{rel}.md"):
            findings.append(
                Finding(
                    "ticket-parent",
                    rel,
                    f"a parent's folder with no parent ticket: `{name}.md` is not on the board; write it, or move "
                    "the children out",
                )
            )
    for ticket in _new_tickets(ctx):
        parent = _child_folder(ticket.rel, board_dir)
        value = ticket.lines.get("Parent")
        if parent is None:
            if value is not None:
                findings.append(
                    Finding(
                        "ticket-parent",
                        ticket.rel,
                        f"a `Parent` line on a ticket outside a folder: a child lives in `{board_dir}/<parent id>/`",
                    )
                )
            continue
        if value is None:
            findings.append(
                Finding("ticket-parent", ticket.rel, f"a child ticket with no `Parent` line: it links `{parent}`")
            )
            continue
        targets, problems = _ticket_links(ctx, ticket.rel, value, "`Parent` is")
        expected = posixpath.join(board_dir, f"{parent}.md")
        if problems or targets != [expected]:
            findings.append(
                Finding(
                    "ticket-parent",
                    ticket.rel,
                    f"`Parent` does not link its folder's ticket: write [`{parent}`](../{parent}.md)",
                )
            )
    return findings


def check_ticket_field(ctx: Context) -> list[Finding]:
    """A declared line (``[[ticket_field]]``) is in a section its declaration names and holds its form; ``Kind`` is a
    core kind or a declared one; ``Pull request`` names one; ``Proof``, ``Rules`` and ``Tests`` are not empty. The
    template's own ``Lane`` (``ticket_schema.CORE_LANE_FIELD``) is a lane of the ticket's owner (``_lane_off_row``); a
    field named ``Lane`` that is not a lane field, once the roster declares a lane, is one finding at
    ``framework.toml`` (``_lane_not_a_lane``).

    A line nothing declares is refused by the ``board`` check, as before; so is a declared line whose module is off.
    """
    logins = {person.login.lower() for person in ctx.people}
    kinds = ctx.schema.kind_names
    findings: list[Finding] = []
    for ticket in _new_tickets(ctx):
        if ticket.section not in BOARD_SECTIONS:
            continue
        for name, value in ticket.lines.items():
            declared = ctx.schema.field(name)
            if declared is not None:
                if ticket.section not in declared.sections:
                    findings.append(
                        Finding(
                            "ticket-field",
                            ticket.rel,
                            f"`{name}` is not allowed on a {ticket.section} ticket: {declared.module} declares it for "
                            f"{', '.join(declared.sections)}",
                        )
                    )
                problem = ts.form_problem(declared, value, logins)
                if problem is not None:
                    findings.append(Finding("ticket-field", ticket.rel, problem))
            elif name in ("Proof", "Rules", "Tests") and not value.strip():
                findings.append(Finding("ticket-field", ticket.rel, f"`{name}` is empty: write it, or leave it out"))
        kind = ticket.lines.get("Kind")
        if kind is not None and kind.strip().lower() not in kinds:
            findings.append(
                Finding("ticket-field", ticket.rel, f"`Kind` is {kind.strip()[:40]!r}, not one of {', '.join(kinds)}")
            )
        pull = ticket.lines.get("Pull request")
        if pull is not None and not _PR_REF_RE.search(pull):
            findings.append(
                Finding("ticket-field", ticket.rel, "`Pull request` names no pull request (`#N` or a `/pull/N` link)")
            )
        off = _lane_off_row(ctx, ticket) if ctx.schema.lane_field is ts.CORE_LANE_FIELD else None
        if off is not None:
            value, person = off
            live = ", ".join(person.lanes) or "none"
            findings.append(
                Finding(
                    "ticket-field",
                    ticket.rel,
                    f"`Lane` is '{_lane_cut(value)}', not a lane of @{person.login} (lanes on its [[people]] row: "
                    f"{live})",
                )
            )
    return [*_lane_not_a_lane(ctx), *findings]


#: How much of a ticket's lane value a finding or a warning quotes before ``...``.
_LANE_VALUE_CUT = 40


def _lane_cut(value: str) -> str:
    """``value``, cut to ``_LANE_VALUE_CUT`` characters and ``...`` when longer."""
    return value if len(value) <= _LANE_VALUE_CUT else value[:_LANE_VALUE_CUT] + "..."


def _lane_not_a_lane(ctx: Context) -> list[Finding]:
    """One finding at ``framework.toml`` when the roster declares a lane and a field named ``Lane`` (any case) is
    declared without ``lane = true``: it keeps the template from declaring its own, so no ticket can carry a lane."""
    declared = ctx.schema.field(ts.CORE_LANE_FIELD.name)
    if not ts.roster_declares_lanes(ctx.people) or ctx.schema.lane_field is not None or declared is None:
        return []
    return [
        Finding(
            "ticket-field",
            "framework.toml",
            f"`{declared.name}` is declared by {declared.module} without lane = true, and the roster declares lanes, "
            "so no ticket can carry one: mark it lane = true ([[ticket_field]], form text or choice), or rename it",
        )
    ]


def _lane_off_row(ctx: Context, ticket: Ticket) -> tuple[str, fc.Person] | None:
    """The ticket's lane, stripped, and its owner's roster row, when the lane is not on that row; else ``None``.

    Held only when ``lane_rules_from`` is a day (``Context.lane_rules_day``), a row declares a lane, a lane field is
    declared, the ticket is in one of that field's sections, its line is there and not empty (an empty one is the
    form's finding), and its ``Owner`` is ``@login`` of a roster row (``none``, a missing or malformed ``Owner`` and a
    login off the roster are the ``board`` check's to judge). A retired lane is on the row."""
    field = ctx.schema.lane_field
    if ctx.lane_rules_day is None or field is None or not ts.roster_declares_lanes(ctx.people):
        return None
    if ticket.section not in field.sections:
        return None
    value = next((v for k, v in ticket.lines.items() if k.casefold() == field.name.casefold()), "").strip()
    if not value or not ticket.owner.startswith("@"):
        return None
    login = ticket.owner[1:].strip().lower()
    person = next((p for p in ctx.people if p.login.lower() == login), None)
    if person is None or person.lane_status(value) is not None:
        return None
    return value, person


def lane_value_warnings(ctx: Context) -> list[str]:
    """For a fork's own lane field (any but ``ticket_schema.CORE_LANE_FIELD``), one line for each distinct owner and
    value, both compared without case, that ``_lane_off_row`` finds off the owner's row: a warning, not a finding,
    until a release makes it one. In the order of each pair's first ticket's path, with that ticket's spelling."""
    if ctx.schema.lane_field is None or ctx.schema.lane_field is ts.CORE_LANE_FIELD:
        return []
    pairs: dict[tuple[str, str], tuple[str, str, fc.Person, int]] = {}
    for ticket in sorted(_new_tickets(ctx), key=lambda t: t.rel):
        off = _lane_off_row(ctx, ticket)
        if off is None:
            continue
        value, person = off
        key = (person.login.casefold(), value.casefold())
        rel, first, _, count = pairs.get(key, (ticket.rel, value, person, 0))
        pairs[key] = (rel, first, person, count + 1)
    return [
        f"ticket-field: warning: {rel}: @{person.login}'s lane '{_lane_cut(value)}' is on {count} ticket(s) and not on "
        f"@{person.login}'s row; add it to lanes or retired_lanes in [[people]] (it passes for now; a release that "
        "makes it fail says so in its notes)"
        for rel, value, person, count in pairs.values()
    ]


def read_base_logs(root: Path, ref: str, board_dir: str, run: GitRunner) -> dict[str, tuple[str, ...]]:
    """The activity-log lines of every ticket file under ``board_dir`` that has one at ``ref``, by path: one
    ``git grep`` finds the files, one ``git show`` reads each. None found is an empty mapping; a git failure is a
    ``BaseError``, as a base that cannot be read is for ``ticket-kept``."""

    def git(*args: str) -> tuple[int, str, str]:
        return run(["git", "-C", str(root), *args])

    try:
        code, out, err = git("grep", "-l", "-e", f"^{LOG_HEADING}", ref, "--", f"{board_dir}/")
        if code == 1:
            return {}
        if code != 0:
            raise BaseError(f"git grep for activity logs at {ref} failed (exit {code}): {err.strip()[:200]}")
        logs: dict[str, tuple[str, ...]] = {}
        for line in out.splitlines():
            path = line[len(ref) + 1 :] if line.startswith(f"{ref}:") else line
            if not path.endswith(".md"):
                continue
            code, text, err = git("show", f"{ref}:{path}")
            if code != 0:
                raise BaseError(f"git show {ref}:{path} failed (exit {code}): {err.strip()[:200]}")
            found = activity_log(text)
            if found:
                logs[path] = found
    except OSError as e:
        raise BaseError(f"git failed reading the activity logs at {ref} ({type(e).__name__}: {e})") from e
    _LOGGER.info(f"ticket-log: {len(logs)} ticket(s) with an activity log at {ref}")
    return logs


def check_nested_instructions(ctx: Context) -> list[Finding]:
    """Only the repository root may hold an instruction file (``CLAUDE.md``, ``CLAUDE.local.md``, ``GEMINI.md``,
    ``AGENTS.md``).

    Some harnesses load a nested one automatically as instructions: a vendored copy once injected another project's
    conventions into a repository, noticed by accident, which is why it is a check. It looks everywhere the documents
    walk does not (see ``instruction_paths``): a scratch folder or a spike is exactly where a stray one sits. A project
    that wants scoped instructions lists the file in ``instructions_allow`` and records the decision in an ADR.
    """
    allowed = set(ctx.docs.instructions_allow)
    return [
        Finding(
            "nested-instructions",
            rel,
            f"{posixpath.basename(rel)} below the root is loaded as instructions by some harnesses; rename it, or list "
            "it in instructions_allow with an ADR that says why",
        )
        for rel in ctx.instructions
        if rel not in allowed
    ]


Check = Callable[[Context], list[Finding]]


def check_named(name: str) -> tuple[str, Check]:
    """``name`` and its check. An unknown name raises ``KeyError``."""
    return name, CHECKS[name]


#: Check name -> function, in the order they run. A function emits findings under exactly its own name.
CHECKS: dict[str, Check] = {
    "corpus": check_corpus,
    "control-char": check_control_chars,
    "conflict-marker": check_conflict_markers,
    "links": check_links,
    "fences": check_fences,
    "status": check_status,
    "single-status": check_single_status,
    "status-copy": check_status_copy,
    "journal-index": check_journal_index,
    "journal-day": check_journal_day,
    "lane-handoff": check_lane_handoff,
    "journal-branch": check_journal_branch,
    "journal-author": check_journal_author,
    "journal-intent": check_journal_intent,
    "adr-index": check_adr_index,
    "adr-duplicate": check_adr_duplicate,
    "adr-refs": check_adr_refs,
    "board": check_board,
    "landed-rows": check_landed_rows,
    "board-state": check_board_state,
    "waits-on": check_waits_on,
    "ticket-ref": check_ticket_ref,
    "landed-docs": check_landed_docs,
    "ticket-kept": check_ticket_kept,
    "ticket-status": check_ticket_status,
    "ticket-depends": check_ticket_depends,
    "ticket-criteria": check_ticket_criteria,
    "ticket-proof": check_ticket_proof,
    "ticket-question": check_ticket_question,
    "ticket-log": check_ticket_log,
    "ticket-stopped": check_ticket_stopped,
    "ticket-parent": check_ticket_parent,
    "deferral-ticket": check_deferral_ticket,
    "ticket-field": check_ticket_field,
    "handoff": check_handoff,
    "glossary-row": check_glossary_row,
    "terms": check_terms,
    "vocabulary": check_vocabulary,
    "orphan": check_orphan,
    "extension-base": check_extension_base,
    "nested-instructions": check_nested_instructions,
}


def run(ctx: Context, checks: Mapping[str, Check] = CHECKS) -> list[Finding]:
    """Run every check over ``ctx``; findings come back in check order, sorted by location within a check."""
    findings: list[Finding] = []
    for name, check in checks.items():
        found = sorted(check(ctx), key=lambda f: (f.location, f.detail))
        _LOGGER.info(f"check {name}: {len(found)} finding(s) over {len(ctx.files)} file(s)")
        findings.extend(found)
    return findings


def main(argv: list[str] | None = None, *, env: Mapping[str, str] | None = None, git: GitRunner | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # a finding naming a non-ASCII file must not crash the report
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
    args = list(sys.argv[1:] if argv is None else argv)
    verbose = "-v" in args
    report = "--exempt-report" in args
    listing = TICKET_STATUS_LIST in args
    args = [a for a in args if a not in ("-v", "--exempt-report", TICKET_STATUS_LIST)]
    if len(args) > 1 or any(a.startswith("-") for a in args):
        print(f"usage: check_docs.py [-v] [--exempt-report] [{TICKET_STATUS_LIST}] [root]", file=sys.stderr)
        return 2
    log_setup.configure(verbose)
    root = Path(args[0]) if args else Path(__file__).resolve().parent.parent
    if not root.is_dir():
        print(f"docs check: cannot run: {root} is not a directory", file=sys.stderr)
        return 2
    try:
        ctx = load_context(root)
    except fc.ConfigError as e:
        print(f"docs check: cannot run: {e}", file=sys.stderr)
        return 2
    if report or listing:  # each reads and says what it found: no finding, no verdict, nothing written
        for line in exempt_report(ctx) if report else []:
            print(line)
        if listing:
            found = free_text_states(ctx)
            for line in found or ["ticket-status: no ticket opens its State with free text"]:
                print(line)
        return 0
    try:
        base = read_base(root, ctx.docs.board_dir, os.environ if env is None else env, run_git if git is None else git)
    except BaseError as e:
        if ctx.board_is_directory:
            print(f"docs check: cannot run: {e}", file=sys.stderr)
            return 2
        base = Base(None, "")  # a one-page board needs no `fetch-depth: 0`: no base read is no base
    if not ctx.board_is_directory and not base.tickets:
        # One page, and no ticket file on the base either: it was always one page, so ticket-kept has nothing to keep. A
        # base with tickets is still compared, so deleting every ticket file does not turn the check off.
        base = replace(base, tickets=None, note="the board is one page, so its tickets have no ids")
    if base.tickets is None:
        print(f"ticket-kept: skipped: {base.note}")
    else:
        _LOGGER.info(f"ticket-kept: {len(base.tickets)} ticket(s) on the base, {base.note}")
    base_logs: dict[str, tuple[str, ...]] | None = None
    if ctx.board_is_directory and base.tickets is not None and base.ref is not None:
        try:
            base_logs = read_base_logs(root, base.ref, ctx.docs.board_dir, run_git if git is None else git)
        except BaseError as e:
            print(f"docs check: cannot run: {e}", file=sys.stderr)
            return 2
    elif ctx.board_is_directory:
        print(f"ticket-log: skipped: {base.note or 'no base'}")
    if ctx.deferral_rules_day is not None:
        try:
            added, why = read_added_days(root, ctx.docs.terms_dirs, run_git if git is None else git)
        except BaseError as e:
            print(f"docs check: cannot run: {e}", file=sys.stderr)
            return 2
        if added is None:
            print(f"deferral-ticket: skipped: {why}")
        ctx = replace(ctx, added_days=added)
    try:
        matched, source = marker_candidates(root, run_git if git is None else git)
        encodings = {} if matched is None else marker_encodings(root, run_git if git is None else git)
        ctx = replace(ctx, marker_encodings=encodings)
        sizes = (
            {}
            if matched is None
            else marker_sizes(root, sized_candidates(ctx, matched), run_git if git is None else git)
        )
    except BaseError as e:
        print(f"docs check: cannot run: {e}", file=sys.stderr)
        return 2
    if matched is None:
        print(f"conflict-marker: reading the markdown files only: {source}")
    ctx = replace(
        ctx,
        base_tickets=base.tickets,
        branch_changed=base.changed,
        branch_authors=base.authors,
        branch_staged=base.staged,
        base_logs=base_logs,
        marker_matched=matched,
        marker_sizes=sizes,
    )
    findings = run(ctx)
    for finding in findings:
        print(finding)
    midnight = journal_midnight(ctx, base, run_git if git is None else git)
    for warning in (*exemption_warnings(ctx), *lane_value_warnings(ctx), *midnight):
        print(warning)
    if findings:
        print(f"docs check: {len(ctx.files)} files, {len(findings)} finding(s)")
        return 1
    print(f"docs check: {len(ctx.files)} files, no drift")
    return 0


if __name__ == "__main__":
    sys.exit(main())
