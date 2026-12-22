"""
Framework: tests for tools/check_docs.py (the unified docs check).
Package: tests/test_check_docs

Acceptance 4: every check can fail. Each test below starts from a small corpus that passes every check, breaks exactly
one rule, and requires the finding under that rule's name and nothing else; the same corpus unbroken passes. A check
that was only ever shown passing has not been shown to work (ledger entry 6).
"""

from __future__ import annotations

import ast
import dataclasses
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import check_docs as cd  # noqa: E402
import framework_config as fc  # noqa: E402
import git_upstream as gu  # noqa: E402
import init as ini  # noqa: E402
import ticket_schema as ts  # noqa: E402
from pins import pins  # noqa: E402

TODAY = "2026-10-11"

FRAMEWORK_TOML = """\
[framework]
template_version = "0.1.0"

[modules]
core = "on"
journal = "{journal}"
ux = "planned"
python-uv = "on"
tasking = "planned"
hygiene = "planned"
graph = "planned"
harness-adapters = "planned"
specimens = "planned"
lanes = "off"
branch-ownership = "off"
devblog = "off"

[harnesses]
enabled = []

[checks]
handoff_max_lines = {limit}
{extra}
"""


def _doc(status: str = "Living", body: str = "Text.\n") -> str:
    return f"# Title\n\n**Status:** {status}. A document.\n\n{body}"


def base_files() -> dict[str, str]:
    """A corpus every check passes: each document is linked from another, each index lists its files."""
    return {
        "README.md": "# Project\n\nSee [the docs](Docs/README.md).\n",
        "Docs/README.md": _doc(
            body=(
                "[handoff](handoffs/CURRENT.md) [board](plan/BOARD.md) [journal](journal/README.md)"
                " [decisions](decisions/README.md) [spec](standards/one.md)\n"
            ),
        ),
        "Docs/handoffs/CURRENT.md": f"# Handoff\n\n**Status:** Living.\n**Last updated:** {TODAY}: day 0.\n\nState.\n",
        "Docs/journal/README.md": _doc(body=f"| {TODAY} | [Session 01]({TODAY}-session-01.md) | start |\n"),
        f"Docs/journal/{TODAY}-session-01.md": "# Session 01\n\nWork.\n",
        "Docs/decisions/README.md": "# Decisions\n\n| ADR | Title |\n| --- | --- |\n| [1](ADR-001-first.md) | One |\n",
        "Docs/decisions/ADR-001-first.md": _doc("Accepted"),
        "Docs/plan/BOARD.md": _doc(
            body=(
                "## Gates\n\nNone.\n\n## Now\n\n| Row | State |\n| --- | --- |\n"
                "| ~~**Done thing**~~ | Merged as #12 |\n| Open thing | Started |\n\n"
                "## Next\n\nNone.\n\n## Blocked\n\nNone.\n\n## Icebox\n\nNone.\n"
            )
        ),
        "Docs/standards/one.md": _doc("Accepted"),
    }


def write_repo(tmp: Path, files: dict[str, str], *, framework: str | None = None) -> Path:
    for rel, text in files.items():
        path = tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    if framework is not None:
        (tmp / "framework.toml").write_text(framework, encoding="utf-8", newline="\n")
    return tmp


def toml(*, journal: str = "on", limit: int = 150, extra: str = "") -> str:
    return FRAMEWORK_TOML.format(journal=journal, limit=limit, extra=extra)


def findings_of(root: Path) -> list[cd.Finding]:
    return cd.run(cd.load_context(root))


def broken(tmp: Path, expected: str, mutate, *, also: tuple[str, ...] = ()) -> list[cd.Finding]:
    """The base corpus, changed by ``mutate(files)``; the findings must come from ``expected`` (plus ``also``, for a
    break that is two rules at once, such as an index row linking a file that does not exist) and nothing else.
    Returns only the findings of ``expected``."""
    files = base_files()
    mutate(files)
    found = findings_of(write_repo(tmp, files))
    assert found, f"no finding at all; the {expected} check did not fire"
    assert {f.check for f in found} == {expected, *also}, [str(f) for f in found]
    return [f for f in found if f.check == expected]


def test_the_base_corpus_passes_every_check(tmp_path: Path) -> None:
    assert findings_of(write_repo(tmp_path, base_files())) == []


def test_every_check_fires_on_one_corpus_and_emits_only_its_own_name(tmp_path: Path) -> None:
    """One corpus broken once per rule: each registered function must find something, under its registered name only.
    A check that never fires, or reports under another check's name, fails here."""
    files = base_files()
    files["Docs/handoffs/CURRENT.md"] = "# H\n\n**Status:** Living.\n**Last updated:** 2026-10-12: x\n" + "line\n" * 200
    files["Docs/README.md"] += "[gone](nowhere.md)\n"  # links
    files["Docs/fenced.md"] = _doc(body="```\nnever closed\n")  # fences
    files["Docs/handoffs/CURRENT.md"] += f"a backspace{chr(8)}\n"  # control-char
    files["Docs/handoffs/CURRENT.md"] += f"\n{'>' * 7} fix/other\n"  # conflict-marker
    files["Docs/standards/one.md"] = _doc("Draft")  # status
    files["Docs/twice.md"] = _doc() + "\n" * 20 + "**Status:** Living.\n"  # single-status
    files["Docs/journal/2026-10-11-session-02.md"] = "# S2\n"  # journal-index (unindexed)
    files["Docs/decisions/ADR-002-second.md"] = _doc("Accepted")  # adr-index (unindexed)
    files["Docs/decisions/ADR-1-dup.md"] = _doc("Accepted")  # adr-duplicate (one id with ADR-001)
    files["Docs/decisions/README.md"] += "| [1b](ADR-1-dup.md) | Dup |\n"
    files["Docs/plan/BOARD.md"] = (
        files["Docs/plan/BOARD.md"].replace("## Blocked", "## Stuck").replace("Merged as #12", "no number")
    )  # board and landed-rows
    for name in ("fenced.md", "twice.md"):
        files["Docs/README.md"] += f"[{name}]({name})\n"
    files["Docs/glossary.md"] = GLOSSARY + "| ~~one~~ and ~~two~~ | both | Two in one row. |\n"  # glossary-row
    files["Docs/README.md"] += "[glossary](glossary.md)\n"
    files["Docs/notes.md"] = _doc(body="We still say oldword.\n")  # vocabulary
    files["Docs/README.md"] += "[notes](notes.md)\n"
    files["Docs/superpowers/specs/s.md"] = spec("No terms section.\n")  # terms
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    files["Docs/lonely.md"] = _doc()  # orphan
    files["Docs/standards/zzz-project.md"] = _doc()  # extension-base (no zzz.md beside it)
    files["Docs/decisions/ADR-003-third.md"] = _doc(
        "Accepted", "**Superseded by:** [x](ADR-004-fourth.md)\n"
    )  # adr-refs
    files["Docs/decisions/ADR-004-fourth.md"] = _doc("Accepted")
    files["Docs/decisions/README.md"] += "| [3](ADR-003-third.md) | T |\n| [4](ADR-004-fourth.md) | F |\n"
    files["Docs/README.md"] += "[the first ADR](decisions/ADR-001-first.md) (Proposed)\n"  # status-copy
    files["Docs/sub/AGENTS.md"] = _doc()  # nested-instructions
    files["Docs/README.md"] += "[sub](sub/AGENTS.md)\n"
    files["Docs/journal/2026-10/2026-10-11-zed-0930.md"] = GOOD_SESSION  # journal-author (zed is not on the roster)
    rules = 'journal_rules_from = "2026-10-11"\n'  # journal-intent (that file has no intent lines)
    write_repo(tmp_path, files, framework=toml(extra=rules + ROSTER))
    (tmp_path / "Docs" / "bad.md").write_bytes(b"\xff\xfe not utf-8")  # corpus
    ctx = cd.load_context(tmp_path)
    ctx = dataclasses.replace(ctx, branch_changed=frozenset({"src/thing.py"}))  # journal-branch
    # The checks that read ticket files see nothing on a hand-kept board, so they get a directory-form board instead
    tickets = directory_board()
    tickets[f"{BOARD_DIR}/2026-10-08-landed-in-next.md"] = _ticket("next", "L", "@ada", "Landed as #74")  # board-state
    tickets[f"{BOARD_DIR}/2026-10-09-waiting.md"] = _ticket(
        "icebox",
        "W",
        "none",
        "Draft: iceboxed",
        ICEBOX_LINES + "**Waits on:** [Done thing](2026-09-30-done-thing.md)\n",
    )  # waits-on
    with_design(tickets, None)  # ticket-ref
    tickets["Docs/superpowers/plans/p.md"] = _landed_doc("Accepted. Built 2026-10-01, in review.")  # landed-docs
    tickets["Docs/superpowers/specs/later.md"] = spec("## Not in scope\n\n- Curves.\n")  # deferral-ticket
    tickets["Docs/README.md"] += "[later](superpowers/specs/later.md)\n"
    tickets["Docs/README.md"] += "[p](superpowers/plans/p.md)\n"
    tickets[f"{BOARD_DIR}/2026-10-10-free.md"] = _ticket("now", "F", "@ada", "Started", "**Kind:** task\n")  # status
    tickets[f"{BOARD_DIR}/2026-10-11-dep.md"] = _ticket(
        "now", "D", "@ada", "In progress", "**Depends on:** [b](2026-10-02-build-it.md)\n"
    )  # ticket-depends: build-it has not landed
    tickets[f"{BOARD_DIR}/2026-10-12-crit.md"] = _ticket(
        "now", "C", "@ada", "Landed as #80", "**Proof:** x\n", "## Acceptance criteria\n\n- [ ] not yet\n"
    )  # ticket-criteria
    tickets[f"{BOARD_DIR}/2026-10-13-proof.md"] = _ticket("now", "P", "@ada", "Landed as #81", "**Kind:** task\n")
    tickets[f"{BOARD_DIR}/2026-10-14-ask.md"] = _ticket("blocked", "A", "@ada", "Blocked: x", "**Kind:** task\n")
    tickets[f"{BOARD_DIR}/2026-10-15-kid.md"] = _ticket(
        "now", "K", "@ada", "Ready", "**Parent:** [p](2026-10-14-ask.md)\n"
    )  # ticket-parent: a Parent line outside a folder
    tickets[f"{BOARD_DIR}/2026-10-16-odd.md"] = _ticket("now", "O", "@ada", "Ready", "**Kind:** spaceship\n")  # field
    tickets[f"{BOARD_DIR}/2026-10-17-flying.md"] = _ticket(
        "now", "Y", "@ada", "In progress", body="## Activity log\n\n- 2026-10-17 09:00 | @ada | In progress | Go.\n"
    )  # ticket-stopped: in flight, logged on the key's day, no Where it stopped
    directory_ctx = cd.load_context(write_repo(tmp_path / "directory", tickets))
    directory_ctx = dataclasses.replace(
        directory_ctx,
        base_tickets=frozenset({"2026-10-01-gone"}),  # ticket-kept
        base_logs={f"{BOARD_DIR}/2026-10-02-build-it.md": ("- a line since removed",)},  # ticket-log
        stream_rules_from="2026-10-17",  # ticket-stopped
        deferral_rules_from="2026-10-17",  # deferral-ticket
        added_days={},  # git has seen no document, so each is new
    )
    # lane-handoff reads a roster with lanes and the key: a corpus of its own, a lane with a session file and no handoff
    lane_files = base_files()
    lane_files[_session_at(TODAY, "1000")] = _lane_session("builder")
    lane_framework = toml(extra=LANE_FROM_TODAY + _roster_with('"builder"'))
    lane_ctx = cd.load_context(write_repo(tmp_path / "lanes", lane_files, framework=lane_framework))
    assert list(cd.CHECKS) == list(dict.fromkeys(cd.CHECKS))
    for name, check in cd.CHECKS.items():
        on_tickets = name in (
            "board-state",
            "waits-on",
            "ticket-ref",
            "ticket-kept",
            "landed-docs",
            "ticket-stopped",
            "deferral-ticket",
            *NEW_RULES,
        )
        found = check(lane_ctx if name == "lane-handoff" else directory_ctx if on_tickets else ctx)
        assert found, f"{name} found nothing on a corpus broken for it"
        assert {f.check for f in found} == {name}, [str(f) for f in found]


# --------------------------------------------------------------------------- finding names
def test_run_runs_each_check_once_in_the_order_of_the_table(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("INFO", logger="tools.check_docs"):
        found = cd.run(cd.load_context(write_repo(tmp_path, base_files())))
    ran = [m.split(":")[0].removeprefix("check ") for m in caplog.messages if m.startswith("check ")]
    assert found == [] and ran == list(cd.CHECKS)


@pytest.mark.parametrize("old", ["row-ref", "row-kept"])
def test_the_names_retired_in_0_13_0_are_no_longer_answered(old: str, caplog: pytest.LogCaptureFixture) -> None:
    # 0.13.0 answered them for one release, with a warning; 0.14.0 looks a name up by one spelling again.
    assert type(cd.CHECKS) is dict and not hasattr(cd, "RETIRED_CHECKS")
    with caplog.at_level("WARNING", logger="tools.check_docs"):
        assert old not in cd.CHECKS and cd.CHECKS.get(old) is None
        with pytest.raises(KeyError):
            cd.CHECKS[old]
        with pytest.raises(KeyError):
            cd.check_named(old)
    assert caplog.records == []


def test_a_current_finding_name_is_answered_without_a_warning_and_an_unknown_one_is_refused(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level("WARNING", logger="tools.check_docs"):
        assert cd.check_named("ticket-ref") == ("ticket-ref", cd.check_ticket_ref)
        assert "no-such-check" not in cd.CHECKS and cd.CHECKS.get("no-such-check") is None
        with pytest.raises(KeyError):
            cd.CHECKS["no-such-check"]
        with pytest.raises(KeyError):
            cd.check_named("no-such-check")
    assert caplog.records == []


# --------------------------------------------------------------------------- corpus
def test_an_empty_corpus_is_a_finding_not_a_pass(tmp_path: Path) -> None:
    found = findings_of(tmp_path)
    assert [f.check for f in found].count("corpus") == 1 and "vacuously" in found[0].detail


def test_a_file_that_cannot_be_decoded_is_a_finding(tmp_path: Path) -> None:
    write_repo(tmp_path, base_files())
    (tmp_path / "Docs" / "bad.md").write_bytes(b"# Title\n\n**Status:** Living\n\n\xff\xfe broken bytes\n")
    found = findings_of(tmp_path)
    assert [f.location for f in found if f.check == "corpus"] == ["Docs/bad.md"]


def test_an_excluded_directory_is_pruned_not_scanned(tmp_path: Path) -> None:
    files = base_files()
    files[".venv/lib/pkg/README.md"] = "[gone](missing.md)\n"
    files["Spikes/one/NOTES.md"] = "[gone](missing.md)\n"
    assert findings_of(write_repo(tmp_path, files)) == []


def test_the_exclusions_come_from_the_docs_table(tmp_path: Path) -> None:
    files = base_files()
    files["vendor/README.md"] = "[gone](missing.md)\n"
    root = write_repo(tmp_path, files, framework=toml(extra='[docs]\nexclude_parts = [".git", "vendor"]\n'))
    assert findings_of(root) == []
    (root / "framework.toml").write_text(toml(), encoding="utf-8")
    assert [f.check for f in findings_of(root)] == ["links"]


@pytest.mark.parametrize("name", ["guide/README.MD", "Notes.Md", "notes.mD", "a.b.MD"])
def test_a_document_whose_suffix_is_not_lower_case_is_read(tmp_path: Path, name: str) -> None:
    """A suffix is matched in any case: ``README.MD`` is a document, judged as ``README.md`` would be, and a dot in
    the stem (``a.b.MD``) does not hide it."""
    files = base_files()
    files[name] = "# Notes\n\n[gone](missing.md)\n"
    found = findings_of(write_repo(tmp_path, files))
    assert [(f.check, f.location) for f in found] == [("links", name)], [str(f) for f in found]


@pytest.mark.parametrize("name", ["notes.md.txt", "notes.mdx", "notes.MD5", "notesmd", "notes.MD.bak"])
def test_a_name_that_only_holds_md_is_not_a_document(tmp_path: Path, name: str) -> None:
    """Only the last suffix counts: ``notes.md.txt`` and ``notes.mdx`` are not markdown, whatever their case."""
    root = write_repo(tmp_path, base_files())
    (root / name).write_text("# Notes\n\n[gone](missing.md)\n", encoding="utf-8")
    assert findings_of(root) == []


def test_the_walk_lists_a_suffix_in_any_case_and_nothing_else(tmp_path: Path) -> None:
    """A name that is only the suffix (``.md``, ``.MD``) is read, as it was before the case was widened: the rule is
    the name's ending, not ``Path.suffix``, which is empty for both. ``.md`` sits in a folder of its own, since a
    case-insensitive disk cannot hold it beside ``.MD``."""
    (tmp_path / "sub").mkdir()
    for name in ("a.md", "B.MD", "c.Md", "d.e.mD", "f.md.txt", "g.mdx", "h.txt", ".MD", "sub/.md"):
        (tmp_path / name).write_text("x\n", encoding="utf-8")
    assert cd.markdown_paths(tmp_path, ()) == [".MD", "B.MD", "a.md", "c.Md", "d.e.mD", "sub/.md"]


def test_a_case_only_rename_keeps_the_document_read(tmp_path: Path) -> None:
    """``readme.md`` renamed in place to ``README.MD``, as a case-insensitive disk (Windows, macOS) does it: the file
    stays in the corpus under its new name, its findings with it, instead of dropping out of every check."""
    files = base_files()
    files["guide/readme.md"] = "# Notes\n\n[gone](missing.md)\n"
    root = write_repo(tmp_path, files)
    assert [(f.check, f.location) for f in findings_of(root)] == [("links", "guide/readme.md")]
    os.rename(root / "guide/readme.md", root / "guide/README.MD")  # one step: on such a disk it is the same file
    assert [entry.name for entry in (root / "guide").iterdir()] == ["README.MD"]
    assert [(f.check, f.location) for f in findings_of(root)] == [("links", "guide/README.MD")]


def test_a_governed_document_whose_suffix_is_not_lower_case_needs_its_status_and_a_link(tmp_path: Path) -> None:
    """What a repository holding ``Docs/standards/Two.MD`` sees once its suffix is read: the rules every document
    in a governed directory is held to, and the same fixes (a status line, a link from the map)."""
    files = base_files()
    files["Docs/standards/Two.MD"] = "# Two\n\nNo status.\n"
    found = findings_of(write_repo(tmp_path, files))
    assert sorted((f.check, f.location) for f in found) == [
        ("orphan", "Docs/standards/Two.MD"),
        ("status", "Docs/standards/Two.MD"),
    ], [str(f) for f in found]
    files["Docs/standards/Two.MD"] = _doc("Accepted")
    files["Docs/README.md"] += "[two](standards/Two.MD)\n"
    assert findings_of(write_repo(tmp_path, files)) == []


def test_a_session_shaped_name_whose_suffix_is_not_lower_case_is_one_journal_finding(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/journal/2026-10-11-session-02.MD"] = "# Session 02\n\nWork.\n"
    found = findings_of(write_repo(tmp_path, files))
    assert [(f.check, f.location) for f in found] == [("journal-index", "Docs/journal/2026-10-11-session-02.MD")], [
        str(f) for f in found
    ]


def test_a_handoff_whose_suffix_is_not_lower_case_is_still_the_one_handoff_finding(tmp_path: Path) -> None:
    files = base_files()
    _with_ada(files)
    files[f"{PEOPLE}/bo.MD"] = _person()
    found = findings_of(write_repo(tmp_path, files))
    assert [(f.check, f.location) for f in found] == [("handoff", f"{PEOPLE}/bo.MD")], [str(f) for f in found]


def test_a_file_in_the_board_directory_whose_suffix_is_not_lower_case_is_still_the_one_board_finding(
    tmp_path: Path,
) -> None:
    files = directory_board()
    files[f"{BOARD_DIR}/2026-10-06-loud.MD"] = _ticket("next", "Loud", "@ada", "Queued")
    found = findings_of(write_repo(tmp_path, files))
    assert [(f.check, f.location) for f in found] == [("board", f"{BOARD_DIR}/2026-10-06-loud.MD")], [
        str(f) for f in found
    ]
    # the slug is a good one: the finding names the suffix, the thing to change
    assert found[0].detail.startswith("not a ticket file: the suffix is `.md` in lower case;"), found[0].detail


def test_an_adr_whose_suffix_is_not_lower_case_is_an_adr_the_index_must_list(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/decisions/ADR-002-loud.MD"] = _doc("Accepted")
    found = findings_of(write_repo(tmp_path, files))
    assert sorted((f.check, f.location, f.detail) for f in found if f.check == "adr-index") == [
        ("adr-index", "Docs/decisions/README.md", "no row links ADR-002-loud.MD")
    ], [str(f) for f in found]
    files["Docs/decisions/README.md"] += "| [2](ADR-002-loud.MD) | Two |\n"
    assert findings_of(write_repo(tmp_path, files)) == []


def test_a_document_whose_suffix_is_not_lower_case_can_be_exempted_by_its_spelling(tmp_path: Path) -> None:
    """The other answer to the findings above: a ``status_exempt`` and an ``orphan_allow`` entry, each spelled as the
    file is. Before the suffix was read in any case, the exemption named no file in the corpus, a finding itself."""
    files = base_files()
    files["Docs/standards/Two.MD"] = "# Two\n\nNo status.\n"
    exempt = (
        '[docs]\nstatus_exempt = ["Docs/decisions/README.md", "Docs/standards/Two.MD"]\n'
        'orphan_allow = ["Docs/README.md", "Docs/standards/Two.MD"]\n'
    )
    assert findings_of(write_repo(tmp_path, files, framework=toml(extra=exempt))) == []


# --------------------------------------------------------------------------- links
def test_a_broken_link_is_found(tmp_path: Path) -> None:
    found = broken(tmp_path, "links", lambda f: f.update({"Docs/README.md": f["Docs/README.md"] + "[x](nowhere.md)\n"}))
    assert "nowhere.md" in found[0].detail and found[0].location == "Docs/README.md"


def test_a_link_with_the_wrong_case_is_found_even_on_a_case_insensitive_disk(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/Thing.md"] = _doc()
    files["Docs/README.md"] += "[a](Docs/thing.md) [b](thing.md)\n"
    found = findings_of(write_repo(tmp_path, files))
    assert sorted(f.check for f in found) == ["links", "links", "orphan"], [str(f) for f in found]
    assert sorted(f.detail for f in found if f.check == "links") == [
        "broken link -> Docs/thing.md",
        "broken link -> thing.md",
    ]  # and nothing links to Thing.md, which is how a wrong-case link also strands its target
    files["Docs/README.md"] = files["Docs/README.md"].replace("[a](Docs/thing.md) [b](thing.md)", "[a](Thing.md)")
    assert findings_of(write_repo(tmp_path / "exact", files)) == []  # the control: the exact spelling resolves


def test_a_link_may_not_climb_above_the_root(tmp_path: Path) -> None:
    outside = tmp_path / "outside.md"
    outside.write_text("beside the checkout\n", encoding="utf-8")
    root = tmp_path / "repo"
    files = base_files()
    files["Docs/README.md"] += "[up](../../outside.md)\n"
    write_repo(root, files)
    found = [f for f in findings_of(root) if f.check == "links"]
    assert len(found) == 1 and "outside.md" in found[0].detail


def test_a_reference_style_link_is_checked(tmp_path: Path) -> None:
    broken(tmp_path, "links", lambda f: f.update({"Docs/README.md": f["Docs/README.md"] + "[ref]: gone.md\n"}))


def test_a_percent_escaped_link_to_a_file_with_a_space_resolves(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/My Doc.md"] = _doc()
    files["Docs/README.md"] += '[ok](My%20Doc.md) [angle](<My Doc.md> "title")\n'
    assert findings_of(write_repo(tmp_path, files)) == []


def test_links_in_fences_urls_and_fragments_are_not_paths(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/README.md"] += (
        "[web](https://example.org/x.md) [mail](mailto:a@b.c) [frag](#section) [here](README.md#top)\n"
        "```\n[inside](nowhere.md)\n```\n"
    )
    assert findings_of(write_repo(tmp_path, files)) == []


# --------------------------------------------------------------------------- control-char
# The characters are built with chr(), so this file stays clean (#128).
@pytest.mark.parametrize("code", [0x08, 0x00, 0x0B, 0x0C, 0x1B, 0x1F, 0x7F])
def test_a_control_character_is_a_finding_naming_the_file_the_line_and_the_code_point(
    tmp_path: Path, code: int
) -> None:
    def mutate(files: dict[str, str]) -> None:
        files["Docs/standards/one.md"] += f"A clean line.\nA word{chr(code)}with a control in it.\n"

    found = broken(tmp_path, "control-char", mutate)
    assert [(f.location, f"U+{code:04X}" in f.detail) for f in found] == [("Docs/standards/one.md:7", True)]


def test_each_control_character_is_its_own_finding(tmp_path: Path) -> None:
    def mutate(files: dict[str, str]) -> None:
        files["Docs/README.md"] += f"two{chr(8)}{chr(8)} here\n```\nin code{chr(0x7F)} too\n```\n"

    found = broken(tmp_path, "control-char", mutate)
    assert [f.detail.split(" ")[0] for f in found] == ["U+0008", "U+0008", "U+007F"]


# C1 controls, the bidirectional embeddings, overrides and isolates, the zero-width space, and a byte-order mark
# after the start of a file (#159)
@pytest.mark.parametrize("code", [0x80, 0x85, 0x9F, 0x202A, 0x202D, 0x202E, 0x2066, 0x2069, 0x200B, 0xFEFF])
def test_an_invisible_character_beyond_c0_is_a_finding_naming_its_code_point(tmp_path: Path, code: int) -> None:
    def mutate(files: dict[str, str]) -> None:
        files["Docs/standards/one.md"] += f"A clean line.\nA word{chr(code)}with it inside.\n"

    found = broken(tmp_path, "control-char", mutate)
    assert [(f.location, f.detail.split(" ")[0]) for f in found] == [("Docs/standards/one.md:7", f"U+{code:04X}")]


# The line and paragraph separators: an editor shows nothing, str.splitlines() breaks the line there, and an agent's
# file tools wrote one where a backslash escape was meant (2026-11-09)
@pytest.mark.parametrize("code", [0x2028, 0x2029])
def test_a_line_or_paragraph_separator_is_a_finding_that_says_it_breaks_a_line(tmp_path: Path, code: int) -> None:
    def mutate(files: dict[str, str]) -> None:
        files["Docs/standards/one.md"] += f"A clean line.\nThe escape `{chr(code)}` written as the character.\n"

    found = broken(tmp_path, "control-char", mutate)
    assert [(f.location, f.detail.split(" ")[0]) for f in found] == [("Docs/standards/one.md:7", f"U+{code:04X}")]
    assert "separator" in found[0].detail and "breaks the line" in found[0].detail


def test_a_bidirectional_override_says_the_text_can_display_other_than_it_reads(tmp_path: Path) -> None:
    def mutate(files: dict[str, str]) -> None:
        files["Docs/standards/one.md"] += f"Never {chr(0x202E)}egrem{chr(0x202C)} without asking.\n"

    found = broken(tmp_path, "control-char", mutate)
    assert sorted(f.detail.split(" ")[0] for f in found) == ["U+202C", "U+202E"]
    assert all("displays other than it reads" in f.detail for f in found)


def test_joiners_marks_and_a_leading_byte_order_mark_are_not_findings(tmp_path: Path) -> None:
    """U+200C and U+200D join scripts and emoji, U+200E and U+200F mark direction in right-to-left text, and U+2060
    joins words: each has a use in prose. A byte-order mark that starts a file is read as the encoding's, not text."""
    files = base_files()
    files["Docs/standards/one.md"] += (
        f"zwnj{chr(0x200C)}zwj{chr(0x200D)}lrm{chr(0x200E)}rlm{chr(0x200F)}wj{chr(0x2060)} "
        f"and a family {chr(0x1F468)}{chr(0x200D)}{chr(0x1F469)}\n"
    )
    root = write_repo(tmp_path, files)
    readme = root / "Docs" / "README.md"
    readme.write_bytes(b"\xef\xbb\xbf" + readme.read_bytes())
    assert findings_of(root) == []


def test_a_tab_a_crlf_file_and_text_beyond_ascii_are_not_control_characters(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/standards/one.md"] += f"a{chr(9)}tab, an é, a ½ and a — dash, a non-breaking{chr(0xA0)}space\n"
    root = write_repo(tmp_path, files)
    crlf = _doc().replace("\n", "\r\n").encode("utf-8")
    (root / "Docs" / "crlf.md").write_bytes(crlf + b"lone\rcarriage return\r\n")
    (root / "Docs" / "README.md").write_text(files["Docs/README.md"] + "[crlf](crlf.md)\n", encoding="utf-8")
    assert findings_of(root) == []


def test_an_unreadable_file_is_the_corpus_finding_not_a_control_character_pass(tmp_path: Path) -> None:
    """A file that cannot be decoded is never read for control characters: the corpus check reports it instead."""
    write_repo(tmp_path, base_files())
    (tmp_path / "Docs" / "bad.md").write_bytes(b"# T\n\n\xff\x08\n")
    assert {f.check for f in findings_of(tmp_path)} == {"corpus"}


# --------------------------------------------------------------------------- conflict-marker
# The markers are built from their character, so no line of this file opens with one (#581).
OURS, BASE, THEIRS, SEPARATOR = "<" * 7, "|" * 7, ">" * 7, "=" * 7


def _conflict(*, diff3: bool = False) -> str:
    """A conflict as git writes it into a file it could not merge, with the base's side when ``diff3``."""
    base = f"{BASE} 1d8f2b9\nthe base's line\n" if diff3 else ""
    return f"{OURS} HEAD\nour line\n{base}{SEPARATOR}\ntheir line\n{THEIRS} fix/other\n"


def _matched(tmp: Path, files: dict[str, str], extra: dict[str, bytes]) -> cd.Context:
    """The base corpus and ``extra``'s files on disk, ``extra``'s listed as the files git grep matched."""
    root = write_repo(tmp, files)
    for rel, data in extra.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(data)
    ctx = cd.load_context(root)
    return dataclasses.replace(ctx, marker_matched=tuple(sorted(extra)))


@pytest.mark.parametrize(
    ("line", "marker"),
    [(f"{OURS} HEAD", OURS), (f"{BASE} merged common ancestors", BASE), (f"{THEIRS} fix/other", THEIRS)],
)
def test_a_conflict_marker_line_is_a_finding_naming_the_file_the_line_and_the_marker(
    tmp_path: Path, line: str, marker: str
) -> None:
    def mutate(files: dict[str, str]) -> None:
        files["Docs/standards/one.md"] += f"\n{line}\nText after it.\n"

    found = broken(tmp_path, "conflict-marker", mutate)
    assert [f.location for f in found] == ["Docs/standards/one.md:7"]
    assert f"`{marker}`" in found[0].detail and "resolve" in found[0].detail


def test_a_separator_line_on_its_own_is_a_finding(tmp_path: Path) -> None:
    """The ``=======`` a resolution left behind, with no text above it: a markdown file reads it as a paragraph."""

    def mutate(files: dict[str, str]) -> None:
        files["Docs/standards/one.md"] += f"\n{SEPARATOR}\nTheir line.\n"

    found = broken(tmp_path, "conflict-marker", mutate)
    assert [(f.location, f"`{SEPARATOR}`" in f.detail) for f in found] == [("Docs/standards/one.md:7", True)]


@pytest.mark.parametrize("diff3", [False, True])
def test_each_marker_line_of_a_conflict_is_its_own_finding(tmp_path: Path, diff3: bool) -> None:
    """Inside a conflict the separator follows a line of text and is still a marker: it is not an underline there."""

    def mutate(files: dict[str, str]) -> None:
        files["Docs/standards/one.md"] += _conflict(diff3=diff3)

    found = sorted(broken(tmp_path, "conflict-marker", mutate), key=lambda f: int(f.location.split(":")[1]))
    lines = (6, 8, 10, 12) if diff3 else (6, 8, 10)
    markers = [OURS, BASE, SEPARATOR, THEIRS] if diff3 else [OURS, SEPARATOR, THEIRS]
    assert [f.location for f in found] == [f"Docs/standards/one.md:{n}" for n in lines]
    assert [next(m for m in (OURS, BASE, SEPARATOR, THEIRS) if f"`{m}`" in f.detail) for f in found] == markers


def test_a_conflict_marker_in_a_python_file_git_lists_is_a_finding(tmp_path: Path) -> None:
    """Markers land in any file, not only the documents: a file git lists is read whatever its kind."""
    ctx = _matched(tmp_path, base_files(), {"src/thing.py": ("x = 1\n" + _conflict()).encode()})
    found = [f for f in cd.run(ctx) if f.check == "conflict-marker"]
    assert [f.location for f in found] == ["src/thing.py:2", "src/thing.py:4", "src/thing.py:6"]
    assert [f.check for f in cd.run(ctx)] == ["conflict-marker"] * 3


def test_a_crlf_file_is_read_by_its_lines(tmp_path: Path) -> None:
    ctx = _matched(tmp_path, base_files(), {"src/win.toml": _conflict().replace("\n", "\r\n").encode()})
    assert [f.location for f in cd.run(ctx)] == ["src/win.toml:1", "src/win.toml:3", "src/win.toml:5"]


def test_a_setext_underline_is_a_heading_not_a_conflict_marker(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/standards/one.md"] += f"\nA heading\n{SEPARATOR}\n\nText.\n"
    ctx = _matched(tmp_path, files, {"Docs/notes.txt": f"Summary\n{SEPARATOR}\n\nText.\n".encode()})
    assert cd.run(ctx) == []


@pytest.mark.parametrize(
    "text",
    [f"{SEPARATOR}\nHistory\n{SEPARATOR}\n", f"Intro.\n\n{SEPARATOR}\nCredits\n{SEPARATOR}"],
    ids=["at-the-start", "after-a-paragraph-no-final-newline"],
)
def test_a_restructuredtext_over_and_under_title_is_not_a_conflict_marker(tmp_path: Path, text: str) -> None:
    """The overline of an over-and-under title, as a Python package's scaffold writes ``HISTORY.rst``, has no text
    above it: the title under it and the same rule under that make it a title, not a separator."""
    assert cd.conflict_markers(text) == []
    ctx = _matched(tmp_path, base_files(), {"HISTORY.rst": text.encode()})
    assert cd.run(ctx) == []


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        (f"{SEPARATOR}\nHistory\n\n{SEPARATOR}\n", [1, 4]),  # a blank line breaks the title: two lone separators
        (f"{SEPARATOR}\nHistory\n{SEPARATOR}=\n", [1]),  # the rule under it is not the same separator
        (f"{SEPARATOR}\nHistory\n", [1]),  # no rule under the title
        (f"{SEPARATOR}\n\n{SEPARATOR}\n", [1, 3]),  # no title between the rules
        (f"{OURS} HEAD\n{SEPARATOR}\nours\n{SEPARATOR}\n{THEIRS} b\n", [1, 2, 4, 5]),  # inside a conflict: markers
    ],
)
def test_a_separator_that_only_looks_like_a_title_rule_is_still_a_marker(text: str, flagged: list[int]) -> None:
    assert [number for number, _ in cd.conflict_markers(text)] == flagged


FENCE = "`" * 3

#: A conflict git wrote across a code fence's end: two branches edited the end of a block and the paragraph after it.
SPANS_A_FENCE = (
    f"# Usage\n\n{FENCE}python\nx = 1\n{OURS} HEAD\ny = 2\n{FENCE}\nOurs para\n{SEPARATOR}\ny = 3\n{FENCE}\n"
    f"Theirs para\n{THEIRS} other\n\n## More\n\n{FENCE}bash\nmake check\n{FENCE}\n"
)
#: A conflict git wrote wholly inside one code block.
INSIDE_A_FENCE = f"# Usage\n\n{FENCE}python\n{OURS} HEAD\nx = 3\n{SEPARATOR}\nx = 2\n{THEIRS} other\n{FENCE}\n"


@pytest.mark.parametrize(
    ("text", "lines"), [(SPANS_A_FENCE, [5, 9, 13]), (INSIDE_A_FENCE, [4, 6, 8])], ids=["spans", "inside"]
)
def test_a_conflict_in_or_across_a_code_fence_is_found(tmp_path: Path, text: str, lines: list[int]) -> None:
    """A fence is no exemption: git writes markers into a code block as it writes them anywhere, and a fence's lines
    are not a conflict's, so one that spans a fence's end was passed whole. ``conflict-marker-size`` is the opt-out."""
    assert [number for number, _ in cd.conflict_markers(text)] == lines
    problems = cd.parse_ticket("Docs/plan/board/2026-12-01-t.md", text).problems
    assert [p.split(" (")[0] for p in problems if "conflict marker" in p] == [
        f"a conflict marker at line {n}" for n in lines
    ]
    files = base_files()
    files["Docs/standards/one.md"] += text
    found = findings_of(write_repo(tmp_path, files))
    assert len(found) == 3 and {f.check for f in found} == {"conflict-marker"}


def test_a_fence_in_a_file_that_is_not_markdown_hides_nothing(tmp_path: Path) -> None:
    ctx = _matched(tmp_path, base_files(), {"src/notes.py": f'"""\n```\n"""\n{OURS} HEAD\n'.encode()})
    assert [f.location for f in cd.run(ctx)] == ["src/notes.py:4"]


@pytest.mark.parametrize(
    "line",
    [f"{OURS}HEAD", f"{OURS}< HEAD", f" {OURS} HEAD", f"{SEPARATOR}=", f"{SEPARATOR} ", f"x {THEIRS} y", f"{BASE}\t"],
)
def test_a_line_that_only_looks_like_a_marker_is_not_one(tmp_path: Path, line: str) -> None:
    """Git writes seven characters, then a space and a label or the end of the line, and the separator alone."""
    files = base_files()
    files["Docs/standards/one.md"] += f"\n{line}\n"
    assert findings_of(write_repo(tmp_path, files)) == []


@pytest.mark.parametrize(("char", "marker"), [("<", OURS), ("|", BASE), (">", THEIRS)])
def test_an_opener_with_no_label_is_a_marker(char: str, marker: str) -> None:
    """git writes an opener with no label when it was given none (``git merge-file`` with an empty one)."""
    assert cd.conflict_markers(f"Text.\n\n{char * 7}\nmore\n") == [(3, marker)]
    assert cd.conflict_markers(f"Text.\n\n{char * 7}\r\nmore\n") == [(3, marker)]


def test_an_unlabelled_conflict_holds_its_separator_inside() -> None:
    assert [n for n, _ in cd.conflict_markers(f"{OURS}\nTitle\n{SEPARATOR}\nb\n{THEIRS}\n")] == [1, 3, 5]


def test_a_file_that_is_not_utf_8_is_still_read_for_markers(tmp_path: Path) -> None:
    ctx = _matched(tmp_path, base_files(), {"src/latin.txt": b"caf\xe9\n" + _conflict().encode()})
    assert [f.location for f in cd.run(ctx)] == ["src/latin.txt:2", "src/latin.txt:4", "src/latin.txt:6"]


def test_a_file_git_grep_named_that_is_not_there_is_a_finding(tmp_path: Path) -> None:
    """git grep named it, so it was there to search or there to fail on: a name the check then cannot find (a path
    read against the wrong folder, or a file deleted in between) is a file nobody looked at, never a pass."""
    ctx = _matched(tmp_path, base_files(), {"src/gone.py": b"x = 1\n"})
    (tmp_path / "src" / "gone.py").unlink()
    found = cd.run(ctx)
    assert [(f.check, f.location) for f in found] == [("conflict-marker", "src/gone.py")]
    assert "could not be read, so not checked" in found[0].detail and "not there" in found[0].detail


def test_a_matched_file_that_cannot_be_read_is_a_finding_not_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unreadable file is not a clean one (testing.md, *Error paths*): the check says it could not look. The read
    itself is refused, so the check's own reading code is what is tested."""
    ctx = _matched(tmp_path, base_files(), {"src/locked.py": b"x = 1\n"})
    real_open = Path.open

    def refuse(self: Path, *args: object, **kwargs: object) -> object:
        if self.name == "locked.py":
            raise PermissionError(13, "Permission denied", str(self))
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", refuse)
    found = cd.run(ctx)
    assert [(f.check, f.location) for f in found] == [("conflict-marker", "src/locked.py")]
    assert "could not be read" in found[0].detail and "PermissionError" in found[0].detail


def test_a_matched_link_is_not_followed(tmp_path: Path) -> None:
    root = write_repo(tmp_path / "repo", base_files())
    outside = write_repo(tmp_path / "outside", {"conflicted.txt": _conflict()})
    try:
        (root / "linked.txt").symlink_to(outside / "conflicted.txt")
    except OSError as e:  # Windows without the privilege to make one
        pytest.skip(f"cannot make a symbolic link here: {e}")
    ctx = dataclasses.replace(cd.load_context(root), marker_matched=("linked.txt",))
    assert cd.run(ctx) == []


def test_a_matched_file_that_is_a_link_is_skipped_as_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Where a link cannot be made (Windows without the privilege), the check is told the file is one."""
    ctx = _matched(tmp_path, base_files(), {"linked.txt": _conflict().encode()})
    monkeypatch.setattr(cd.fc, "is_link", lambda path: path.name == "linked.txt")
    with caplog.at_level("INFO", logger="tools.check_docs"):
        assert cd.run(ctx) == []
    assert any(
        "skipped 1 (0 binary, 1 link(s), 0 not a regular file, 0 not in the working tree)" in m for m in caplog.messages
    )


def test_without_git_the_markdown_files_are_read(tmp_path: Path) -> None:
    """No list from git: the corpus is still read, and a file that is not markdown is not seen."""
    files = base_files()
    files["Docs/standards/one.md"] += _conflict()
    root = write_repo(tmp_path, files)
    (root / "src").mkdir()
    (root / "src" / "thing.py").write_text(_conflict(), encoding="utf-8")
    ctx = cd.load_context(root)
    assert ctx.marker_matched is None
    assert {f.location.split(":")[0] for f in cd.run(ctx)} == {"Docs/standards/one.md"}


def test_the_markdown_is_read_when_git_grep_matched_nothing(tmp_path: Path) -> None:
    """git's list is added to the corpus, never put in its place: an empty one still leaves the markdown read."""
    files = base_files()
    files["Docs/standards/one.md"] += _conflict()
    ctx = dataclasses.replace(cd.load_context(write_repo(tmp_path, files)), marker_matched=())
    assert {f.location for f in cd.run(ctx)} == {f"Docs/standards/one.md:{n}" for n in (6, 8, 10)}


def test_the_command_in_a_work_tree_git_grep_found_nothing_in_still_reads_the_markdown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = base_files()
    files["Docs/standards/one.md"] += _conflict()
    root = write_repo(tmp_path, files)
    assert cd.main([str(root)], env={}, git=FakeGit(_work_tree(root))) == 1
    out = capsys.readouterr().out
    assert "[conflict-marker] Docs/standards/one.md:6: " in out and "reading the markdown files only" not in out


def test_the_check_logs_how_many_files_it_searched_matched_and_skipped(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    files = {"src/a.py": b"x = 1\n", "src/bin.dat": b"\0x\n", "Docs/x.md": b"x\n", "loc.txt": "x\n".encode("utf-16")}
    ctx = _matched(tmp_path, base_files(), files)
    (tmp_path / "vendor" / "lib").mkdir(parents=True)  # a submodule's folder: git lists it, and it is no file
    assert ctx.marker_matched is not None
    matched = tuple(rel for rel in (*ctx.marker_matched, "vendor/lib") if rel != "loc.txt")
    ctx = dataclasses.replace(
        ctx, marker_matched=matched, marker_sizes={"src/a.py": 9}, marker_encodings={"loc.txt": "UTF-16"}
    )
    with caplog.at_level("INFO", logger="tools.check_docs"):
        assert cd.check_conflict_markers(ctx) == []
    corpus = len(ctx.files)
    assert (
        f"conflict-marker: git grep matched 4 file(s); searched {corpus + 2}: {corpus} of the markdown corpus, 1 "
        "more and 1 in a working-tree encoding; skipped 2 (1 binary, 0 link(s), 1 not a regular file, 0 not in the "
        "working tree); 1 at a conflict-marker-size of its own"
    ) in caplog.messages
    caplog.clear()
    with caplog.at_level("INFO", logger="tools.check_docs"):
        cd.check_conflict_markers(dataclasses.replace(ctx, marker_matched=None, marker_sizes={}, marker_encodings={}))
    assert any(m.startswith(f"conflict-marker: no git list; searched {corpus}: ") for m in caplog.messages)


def _subcommand(argv: list[str]) -> str:
    """The git subcommand ``argv`` runs: the first word after ``-C <root>`` and any ``-c <setting>`` pairs."""
    words = argv[3:]
    while words[:1] == ["-c"]:
        words = words[2:]
    return words[0]


GitAnswer = tuple[int, str, str] | Exception


def _git_answers(
    answers: dict[str, GitAnswer], seen: list[tuple[list[str], bytes | None]] | None = None
) -> Callable[..., tuple[int, str, str]]:
    """A git runner that answers each subcommand from ``answers``, and records what it was asked in ``seen``."""

    def run(argv: list[str], *, stdin: bytes | None = None) -> tuple[int, str, str]:
        if seen is not None:
            seen.append((argv, stdin))
        answer = answers[_subcommand(argv)]
        if isinstance(answer, Exception):
            raise answer
        return answer

    return run


def test_marker_candidates_reads_git_grep_s_names_and_asks_for_tracked_text_only(tmp_path: Path) -> None:
    seen: list[tuple[list[str], bytes | None]] = []
    run = _git_answers({"grep": (0, 'src/thing.py\nREADME.md\n"a \\"quoted\\"\\tname.txt"\n', "")}, seen)
    names = ("README.md", 'a "quoted"\tname.txt', "src/thing.py")
    assert cd.marker_candidates(tmp_path, run) == (names, "git grep")
    argv = seen[0][0]
    assert _subcommand(argv) == "grep" and {"-l", "-E", "core.quotePath=true", "submodule.recurse=false"} <= {*argv}
    assert argv[-3:] == ["--", ".", ":(exclude,attr:filter=lfs)"]  # LFS content is not searched
    assert not {"--untracked", "--others", "--no-index", "-z", "-I"} & {*argv}  # tracked files, named in ASCII


def test_marker_candidates_keeps_a_name_that_is_not_utf_8_byte_for_byte(tmp_path: Path) -> None:
    """git quotes a byte past ASCII as an octal escape; the name is read back to its bytes, not replaced."""
    run = _git_answers({"grep": (0, '"caf\\351.txt"\n"\\346\\227\\245.md"\n', "")})
    names, _ = cd.marker_candidates(tmp_path, run)
    assert names is not None
    assert {n.encode("utf-8", "surrogateescape") for n in names} == {b"caf\xe9.txt", "\u65e5.md".encode()}


DENIED = "error: failed to stat 'a.txt': Permission denied\n"


@pytest.mark.parametrize(
    ("answer", "names"), [((0, "b.txt\n", DENIED * 2), ("a.txt", "b.txt")), ((1, "", DENIED), ("a.txt",))]
)
def test_a_file_git_grep_could_not_read_is_among_its_candidates(
    tmp_path: Path, answer: tuple[int, str, str], names: tuple[str, ...]
) -> None:
    """git grep says so on its standard error and carries on: the file it could not read is handed to the check,
    whose own read of it is then a finding, never a pass."""
    assert cd.marker_candidates(tmp_path, _git_answers({"grep": answer, "rev-parse": (0, "\n", "")})) == (
        names,
        "git grep",
    )


def test_an_unread_path_is_made_relative_to_the_root_when_the_root_is_a_subfolder(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """git grep's ``-l`` names are relative to the root it ran in, and its ``error:`` names relative to the top of the
    work tree: the prefix git gives (``rev-parse --show-prefix``) is taken off, asked only when there is an error."""
    err = "error: failed to stat 'sub/deep/locked.txt': Permission denied\n"
    run = _git_answers({"grep": (0, "ok.txt\n", err), "rev-parse": (0, "sub/\n", "")})
    with caplog.at_level("WARNING", logger="tools.check_docs"):
        assert cd.marker_candidates(tmp_path, run) == (("deep/locked.txt", "ok.txt"), "git grep")
    assert any("deep/locked.txt" in m and "conflict-marker finding" in m for m in caplog.messages)


@pytest.mark.parametrize(
    ("err", "prefix", "said"),
    [
        ("error: failed to stat 'other/x.txt': Permission denied\n", (0, "sub/\n", ""), "outside"),
        ("error: failed to stat '../x.txt': Permission denied\n", (0, "\n", ""), "outside"),
        ("error: failed to stat 'sub/../../x.txt': Permission denied\n", (0, "sub/\n", ""), "outside"),
        ("error: failed to stat 'sub/x.txt': Permission denied\n", (128, "", "fatal: odd\n"), "rev-parse"),
    ],
)
def test_an_unread_path_that_cannot_be_placed_under_the_root_stops_the_run(
    tmp_path: Path, err: str, prefix: tuple[int, str, str], said: str
) -> None:
    run = _git_answers({"grep": (0, "", err), "rev-parse": prefix})
    with pytest.raises(cd.BaseError, match=said):
        cd.marker_candidates(tmp_path, run)


def _deny_read(path: Path) -> Callable[[], None]:
    """Refuse reading ``path`` to this user, or skip: icacls on Windows, the mode elsewhere (root reads it anyway)."""
    if sys.platform == "win32":
        user = os.environ.get("USERNAME", "")
        done = subprocess.run(["icacls", str(path), "/deny", f"{user}:(R)"], capture_output=True, check=False)
        if done.returncode != 0:
            pytest.skip(f"icacls could not deny reading: {done.stderr!r}")

        def undo() -> None:
            subprocess.run(["icacls", str(path), "/remove:d", user], capture_output=True, check=False)

    else:
        path.chmod(0)

        def undo() -> None:
            path.chmod(0o644)

    try:
        path.read_bytes()
    except OSError:
        return undo
    undo()
    pytest.skip("this user reads the file whatever its permissions say")


def test_a_file_git_grep_cannot_read_under_a_subfolder_root_is_a_finding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _needs_git()
    files = {rel: text.encode() for rel, text in base_files().items()}
    root = _git_repo(tmp_path, {**{f"sub/{rel}": data for rel, data in files.items()}, "sub/deep/locked.txt": b"x\n"})
    assert cd.main([str(root / "sub")], env={"GITHUB_BASE_REF": ""}) == 0
    undo = _deny_read(root / "sub" / "deep" / "locked.txt")
    try:
        assert cd.main([str(root / "sub")], env={"GITHUB_BASE_REF": ""}) == 1
    finally:
        undo()
    found = [line for line in capsys.readouterr().out.splitlines() if line.startswith("[")]
    assert len(found) == 1 and found[0].startswith(
        "[conflict-marker] deep/locked.txt: could not be read, so not checked"
    )


@pytest.mark.parametrize("err", ["error: something went wrong\n", "error: no quotes, a.txt: denied\n"])
def test_a_git_grep_error_that_names_no_file_stops_the_run(tmp_path: Path, err: str) -> None:
    with pytest.raises(cd.BaseError, match="git grep"):
        cd.marker_candidates(tmp_path, _git_answers({"grep": (0, "b.txt\n", err)}))


def test_a_matched_file_whose_kind_cannot_be_read_is_a_finding_not_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """git grep's "failed to stat": a file whose stat is refused is not a file that is gone."""
    ctx = _matched(tmp_path, base_files(), {"src/locked.py": b"x = 1\n"})
    real_stat = Path.stat

    def refuse(self: Path, *args: object, **kwargs: object) -> object:
        if self.name == "locked.py":
            raise PermissionError(13, "Permission denied", str(self))
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", refuse)
    found = [f for f in cd.run(ctx) if f.check == "conflict-marker"]
    assert [f.location for f in found] == ["src/locked.py"] and "could not be read" in found[0].detail


@pytest.mark.parametrize(
    "err",
    [
        "Fehler: Konnte 'a.txt' nicht lesen: Permission denied\n",  # git's de catalogue
        "erreur : \u00e9chec du stat de 'a.txt': Permission denied\n",  # and its fr one
        "fatal: odd, though the exit was 0\n",
        "something else\n",
    ],
)
def test_a_git_grep_line_the_check_does_not_know_stops_the_run(tmp_path: Path, err: str) -> None:
    """git runs in the C locale, so its lines are English; one the check does not recognise may be a file it could
    not read in other words, so it is never only logged."""
    with pytest.raises(cd.BaseError, match="does not recognise"):
        cd.marker_candidates(tmp_path, _git_answers({"grep": (0, "b.txt\n", err)}))


def test_a_git_grep_warning_is_logged_and_the_run_goes_on(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    err = "warning: unable to access 'x/.gitattributes': Permission denied\n"
    with caplog.at_level("WARNING", logger="tools.check_docs"):
        assert cd.marker_candidates(tmp_path, _git_answers({"grep": (0, "b.txt\n", err)})) == (("b.txt",), "git grep")
    assert any("unable to access" in m for m in caplog.messages)


def test_run_git_runs_git_in_the_c_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    """A translated git words its errors in its catalogue's language: ``LC_ALL=C`` and no ``LANGUAGE`` keep them in
    the English the check reads."""
    seen: dict[str, str] = {}

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        seen.update(kwargs["env"])  # type: ignore[arg-type]
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setenv("LANGUAGE", "de")
    monkeypatch.setenv("LC_ALL", "de_DE.UTF-8")
    monkeypatch.setenv("LANG", "fr_FR.UTF-8")
    monkeypatch.setattr(cd.subprocess, "run", fake_run)
    assert cd.run_git(["git", "--version"]) == (0, "", "")
    assert seen["LC_ALL"] == "C" and "LANGUAGE" not in seen and "PATH" in {key.upper() for key in seen}


def test_run_git_turns_git_tracing_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """git writes its traces to standard error, where git grep's own lines are read: every ``GIT_TRACE*`` variable is
    taken out, and ``GIT_TRACE2``, ``GIT_TRACE2_PERF`` and ``GIT_TRACE2_EVENT`` are ``0``, which overrides a
    ``trace2.*Target`` setting in git's configuration."""
    seen: dict[str, str] = {}

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        seen.update(kwargs["env"])  # type: ignore[arg-type]
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    for name in ("GIT_TRACE", "GIT_TRACE_SETUP", "GIT_TRACE_PERFORMANCE", "GIT_TRACE2", "GIT_TRACE2_EVENT"):
        monkeypatch.setenv(name, "1")
    monkeypatch.setattr(cd.subprocess, "run", fake_run)
    cd.run_git(["git", "--version"])
    traces = {key.upper(): value for key, value in seen.items() if key.upper().startswith("GIT_TRACE")}
    assert traces == {"GIT_TRACE2": "0", "GIT_TRACE2_PERF": "0", "GIT_TRACE2_EVENT": "0"}


def test_a_git_that_traces_by_its_environment_or_its_configuration_still_runs_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _needs_git()
    root = _git_repo(tmp_path / "repo", {rel: text.encode() for rel, text in base_files().items()})
    config = tmp_path / "gitconfig"
    config.write_text("[trace2]\n\tnormalTarget = 2\n\tperfTarget = 2\n\teventTarget = 2\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_TRACE", "1")
    monkeypatch.setenv("GIT_TRACE_SETUP", "2")
    assert cd.main([str(root)], env={"GITHUB_BASE_REF": ""}) == 0, capsys.readouterr()


def test_marker_candidates_that_matched_nothing_is_an_empty_list_not_a_failure(tmp_path: Path) -> None:
    """git grep's exit 1 is its answer "no line matched"."""
    assert cd.marker_candidates(tmp_path, _git_answers({"grep": (1, "", "")})) == ((), "git grep")


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        (FileNotFoundError(2, "No such file", "git"), "git could not be run"),
        ((128, "", "fatal: not a git repository (or any of the parent directories): .git\n"), "not a git work tree"),
    ],
)
def test_marker_candidates_is_none_with_the_reason_when_there_is_no_git_to_ask(
    tmp_path: Path, answer: GitAnswer, said: str
) -> None:
    paths, note = cd.marker_candidates(tmp_path, _git_answers({"grep": answer}))
    assert paths is None and said in note


@pytest.mark.parametrize(
    "answer",
    [
        (128, "", "fatal: detected dubious ownership in repository at '/w'\n"),
        (128, "", "fatal: index file corrupt\n"),
        (129, "", "error: unknown option\n"),
        (2, "", ""),
        TimeoutError("git did not answer"),
        PermissionError(13, "Permission denied", "git"),
    ],
)
def test_marker_candidates_raises_when_git_fails_rather_than_reading_nothing(tmp_path: Path, answer: GitAnswer) -> None:
    """A git that fails is never "nothing matched": the check would pass over a tree it did not read."""
    with pytest.raises(cd.BaseError, match="git grep"):
        cd.marker_candidates(tmp_path, _git_answers({"grep": answer}))


def _needs_git() -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")


def _git_repo(root: Path, files: dict[str, bytes], *, untracked: dict[str, bytes] | None = None) -> Path:
    """A git work tree at ``root`` with ``files`` committed and ``untracked`` written beside them, never added."""
    for rel, data in {**files, **(untracked or {})}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(data)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "--", *files)
    _git(root, "-c", "user.name=Ada", "-c", "user.email=ada@example.com", "commit", "-q", "-m", "the files")
    return root


def test_git_grep_finds_the_tracked_files_with_a_candidate_line_and_nothing_else(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The search is git's, over the working-tree copies of the files in the index: an untracked file is never read,
    though ``git mergetool`` leaves its ``*.orig`` backup full of markers, and a new file is read once it is staged.
    A file whose attributes say ``-diff`` (a lockfile, often) is still merged as text, so it is read; a file with a
    NUL byte, which git merges as binary, is matched and then skipped. LFS content is not searched."""
    _needs_git()
    conflict = _conflict().encode()
    root = _git_repo(
        tmp_path,
        {
            "src/thing.py": b"x = 1\n" + conflict,
            "src/clean.py": b"x = 1\n",
            "Docs/notes.rst": f"Notes\n{SEPARATOR}\n".encode(),  # a candidate line: the check judges it, not git
            "art/icon.png": b"\x89PNG\r\n\x1a\n\x00" + conflict,  # a NUL byte: taken as binary
            "art/table.dat": conflict,  # no NUL byte: the attributes' word does not hide what is on disk
            "package-lock.json": b"{\n" + conflict + b"}\n",  # -diff, and git still merges it as text
            ".gitattributes": b"*.dat binary\npackage-lock.json -diff\n",
        },
        untracked={"src/thing.py.orig": conflict, "notes.txt": conflict},
    )
    (root / "src" / "new.py").write_bytes(conflict)
    _git(root, "add", "src/new.py")
    (root / "art" / "model.bin").write_bytes(conflict)  # committed below, then given to LFS by the attributes
    _git(root, "add", "art/model.bin")
    (root / ".gitattributes").write_bytes(b"*.dat binary\npackage-lock.json -diff\nart/model.bin filter=lfs\n")
    matched, source = cd.marker_candidates(root, cd.run_git)
    assert source == "git grep" and matched == (
        "Docs/notes.rst",
        "art/icon.png",
        "art/table.dat",
        "package-lock.json",
        "src/new.py",
        "src/thing.py",
    )
    ctx = dataclasses.replace(cd.load_context(root), marker_matched=matched)
    with caplog.at_level("INFO", logger="tools.check_docs"):
        found = cd.check_conflict_markers(ctx)
    assert sorted({f.location.split(":")[0] for f in found}) == [
        "art/table.dat",
        "package-lock.json",
        "src/new.py",
        "src/thing.py",
    ]
    assert any("1 binary" in m for m in caplog.messages)
    (root / "src" / "thing.py").unlink()  # deleted, the deletion not staged: nothing on disk for git to search
    assert "src/thing.py" not in (cd.marker_candidates(root, cd.run_git)[0] or ())


def test_the_command_reads_what_git_grep_matched_and_says_when_it_reads_only_the_markdown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _needs_git()
    files = {**base_files(), "src/thing.py": "x = 1\n" + _conflict(), ".gitignore": "build/\n"}
    root = _git_repo(
        tmp_path / "repo",
        {rel: text.encode() for rel, text in files.items()},
        untracked={"build/out.txt": _conflict().encode(), "src/thing.py.orig": _conflict().encode()},
    )
    assert cd.main([str(root)], env={"GITHUB_BASE_REF": ""}) == 1
    out = capsys.readouterr().out
    assert "[conflict-marker] src/thing.py:2: " in out and "build/out.txt" not in out and ".orig" not in out
    assert "reading the markdown files only" not in out
    plain = write_repo(tmp_path / "plain", base_files())
    assert cd.main([str(plain)], env={"GITHUB_BASE_REF": ""}) == 0
    assert "conflict-marker: reading the markdown files only: " in capsys.readouterr().out


@pytest.mark.skipif(sys.platform == "win32", reason="a file name that is not UTF-8 cannot be made on Windows")
def test_a_file_whose_name_is_not_utf_8_is_read_and_named(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _needs_git()
    root = _git_repo(tmp_path, {rel: text.encode() for rel, text in base_files().items()})
    name = os.fsdecode(b"caf\xe9.txt")
    (root / name).write_bytes(_conflict().encode())
    _git(root, "add", "--", name)
    assert cd.main([str(root)], env={"GITHUB_BASE_REF": ""}) == 1
    assert "[conflict-marker] caf\\udce9.txt:1: " in capsys.readouterr().out


# ---- working-tree-encoding: a file git keeps as UTF-8 and writes out in another encoding
def test_a_file_in_a_working_tree_encoding_is_decoded_and_read(tmp_path: Path) -> None:
    """git merges such a file in its UTF-8 form and writes the result, markers included, back in the file's own
    encoding: UTF-16 has a NUL byte in every ASCII character, so the search cannot see it and the check reads it."""
    data = _conflict().replace("\n", "\r\n").encode("utf-16")  # a byte-order mark, then little-endian
    ctx = _matched(tmp_path, base_files(), {"loc.txt": data, "odd.txt": b"x\n"})
    ctx = dataclasses.replace(
        ctx,
        marker_matched=(),
        marker_encodings={"loc.txt": "UTF-16LE-BOM", "odd.txt": "NOPE-9"},
        marker_sizes={"odd.txt": 32},  # a size is no way out of a file that cannot be read
    )
    found = cd.run(ctx)
    assert [f.location for f in found] == ["loc.txt:1", "loc.txt:3", "loc.txt:5", "odd.txt"]
    detail = found[3].detail
    assert "could not be read, so not checked" in detail and "NOPE-9" in detail
    assert "such as UTF-16LE" in detail and "a conflict-marker-size does not opt it out" in detail


def _git_writes(root: Path, encoding: str, text: str) -> bytes:
    """The bytes git writes into the working tree for ``text`` under ``working-tree-encoding=<encoding>``: a UTF-8 blob,
    as the index holds it, checked out. Skips when this git writes the UTF-8 unchanged (its iconv refused the name)."""
    _needs_git()
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "main")
    (root / ".gitattributes").write_text(f"a.txt -text working-tree-encoding={encoding}\n", encoding="utf-8")
    blob = (
        subprocess.run(
            ["git", "-C", str(root), "hash-object", "-w", "--stdin"],
            input=text.encode(),
            capture_output=True,
            check=True,
        )
        .stdout.decode()
        .strip()
    )
    _git(root, "update-index", "--add", "--cacheinfo", f"100644,{blob},a.txt")
    _git(root, "checkout", "--", "a.txt")
    data = (root / "a.txt").read_bytes()
    if data == text.encode():
        pytest.skip(f"this git writes {encoding} as UTF-8: its iconv does not know the name")
    return data


@pytest.mark.parametrize(
    "name",
    [
        "UCS-2",
        "UCS-2LE",
        "UCS-2BE",
        "UCS-4",
        "UCS-4LE",
        "UCS-4BE",
        "UTF-16",
        "UTF-16LE",
        "UTF-16BE",
        "UTF-32",
        "UTF-32LE",
        "UTF-32BE",
        "UTF-16LE-BOM",
        "utf-16le",
    ],
)
def test_a_conflict_as_git_writes_it_in_a_unicode_encoding_is_found(tmp_path: Path, name: str) -> None:
    """git writes UCS-2 and UCS-4 through its iconv: libiconv, which Git for Windows ships, big-endian with no
    byte-order mark, and glibc in the host's order. With no order in the name and no mark in the data, both orders
    are read and their findings joined, so neither platform's file passes."""
    data = _git_writes(tmp_path / "git", name, _conflict())
    ctx = _matched(tmp_path / "tree", base_files(), {"a.txt": data})
    ctx = dataclasses.replace(ctx, marker_matched=(), marker_encodings={"a.txt": name})
    assert [f.location for f in cd.run(ctx)] == ["a.txt:1", "a.txt:3", "a.txt:5"]


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("UCS-2", _conflict().encode("utf-16-le")),  # as glibc writes it on a little-endian host: no mark
        ("UTF-16", "\ufeff".encode("utf-16-le") + _conflict().encode("utf-16-le")),  # a mark decides the order
    ],
    ids=["no mark, little-endian", "a mark"],
)
def test_a_unicode_file_is_read_in_the_order_its_mark_says_or_in_both(tmp_path: Path, name: str, data: bytes) -> None:
    ctx = _matched(tmp_path, base_files(), {"a.txt": data})
    ctx = dataclasses.replace(ctx, marker_matched=(), marker_encodings={"a.txt": name})
    assert [f.location for f in cd.run(ctx)] == ["a.txt:1", "a.txt:3", "a.txt:5"]  # once each, never twice
    readings = cd._decodings(data, name)
    if name == "UTF-16":
        assert readings == (_conflict(),)  # the mark says little-endian, and only that order is read
    else:
        assert readings == (_conflict(), data.decode("utf-16-be", errors="replace"))  # no mark: both orders


def test_an_encoded_file_git_grep_matched_is_read_as_its_bytes_too(tmp_path: Path) -> None:
    """A name this git's iconv does not know leaves the file as UTF-8 on disk, and git grep matches it: its own bytes
    are read beside the decoding, so its markers are not lost in a wrong one."""
    ctx = _matched(tmp_path, base_files(), {"a.txt": _conflict().encode()})
    ctx = dataclasses.replace(ctx, marker_matched=("a.txt",), marker_encodings={"a.txt": "UTF-16"})
    assert [f.location for f in cd.run(ctx)] == ["a.txt:1", "a.txt:3", "a.txt:5"]


def test_an_encoding_python_does_not_know_is_still_a_lookup_error() -> None:
    with pytest.raises(LookupError):
        cd._decodings(b"x", "EBCDIC-INT1")


@pytest.mark.parametrize("name", ["idna", "undefined"])
def test_an_encoding_python_knows_but_cannot_read_with_replacement_is_a_finding(tmp_path: Path, name: str) -> None:
    """``idna`` and ``undefined`` are codecs Python knows that refuse ``errors="replace"`` (a ``UnicodeError``): the
    file cannot be read, so it is the same finding as an encoding Python does not know, never a crash."""
    ctx = _matched(tmp_path, base_files(), {"a.txt": b"x\n"})
    ctx = dataclasses.replace(ctx, marker_matched=(), marker_encodings={"a.txt": name})
    found = cd.run(ctx)
    assert [f.location for f in found] == ["a.txt"]
    assert "could not be read, so not checked" in found[0].detail and name in found[0].detail
    assert "such as UTF-16LE" in found[0].detail


def test_an_encoded_file_only_ls_files_named_that_is_not_in_the_tree_is_a_counted_skip(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """``git ls-files`` lists the index, so it names a file deleted and not staged, one marked skip-worktree or
    assume-unchanged and removed, and one a sparse checkout leaves out: with no working-tree copy there is no marker.
    One git grep named and that is not there is still a finding."""
    ctx = _matched(tmp_path, base_files(), {})
    ctx = dataclasses.replace(
        ctx, marker_matched=("named.u16",), marker_encodings={"a.u16": "UTF-16", "named.u16": "UTF-16"}
    )
    with caplog.at_level("INFO", logger="tools.check_docs"):
        found = cd.check_conflict_markers(ctx)
    assert [f.location for f in found] == ["named.u16"] and "not there" in found[0].detail
    assert any("1 not in the working tree" in m for m in caplog.messages)


def _encoded_repo(root: Path) -> Path:
    """A work tree whose ``loc/a.u16`` is UTF-16 by its attribute, beside the markdown the docs check needs."""
    files = {rel: text.encode() for rel, text in base_files().items()}
    files |= {".gitattributes": b"*.u16 working-tree-encoding=UTF-16LE-BOM\n", "loc/a.u16": "a\n".encode("utf-16")}
    return _git_repo(root, files)


@pytest.mark.parametrize("how", ["deleted, not staged", "skip-worktree", "assume-unchanged", "sparse checkout"])
def test_an_encoded_file_missing_from_the_working_tree_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], how: str
) -> None:
    _needs_git()
    root = _encoded_repo(tmp_path)
    if how == "sparse checkout":
        _git(root, "sparse-checkout", "set", "--no-cone", "/*", "!/loc/")
    else:
        if how != "deleted, not staged":
            _git(root, "update-index", f"--{how}", "loc/a.u16")
        (root / "loc" / "a.u16").unlink()
    assert not (root / "loc" / "a.u16").exists()
    assert cd.main([str(root)], env={"GITHUB_BASE_REF": ""}) == 0, capsys.readouterr().out


def test_a_file_in_a_working_tree_encoding_is_asked_its_size(tmp_path: Path) -> None:
    """git grep cannot see into it, so it is asked for its ``conflict-marker-size`` whatever it holds."""
    ctx = dataclasses.replace(_matched(tmp_path, base_files(), {}), marker_encodings={"loc.txt": "UTF-16"})
    assert "loc.txt" in cd.sized_candidates(ctx, ())


def test_marker_encodings_lists_the_files_with_the_attribute_and_asks_their_encoding(tmp_path: Path) -> None:
    seen: list[tuple[list[str], bytes | None]] = []
    attr = "loc/a.txt\0working-tree-encoding\0UTF-16LE-BOM\0loc/b.txt\0working-tree-encoding\0unset\0"
    run = _git_answers({"ls-files": (0, 'loc/a.txt\n"loc/b\\303\\251.txt"\n', ""), "check-attr": (0, attr, "")}, seen)
    assert cd.marker_encodings(tmp_path, run) == {"loc/a.txt": "UTF-16LE-BOM"}
    ls, check = seen
    assert ls[0][-4:] == ["--", ".", ":(exclude,attr:!working-tree-encoding)", ":(exclude,attr:filter=lfs)"]
    assert check[1] == "loc/a.txt\0loc/b\u00e9.txt\0".encode()


def test_marker_encodings_asks_nothing_more_when_no_file_has_the_attribute(tmp_path: Path) -> None:
    assert cd.marker_encodings(tmp_path, _git_answers({"ls-files": (0, "", "")})) == {}


@pytest.mark.parametrize("answer", [(128, "", "fatal: odd\n"), TimeoutError("git did not answer")])
def test_marker_encodings_raises_when_git_fails(tmp_path: Path, answer: GitAnswer) -> None:
    with pytest.raises(cd.BaseError, match="ls-files"):
        cd.marker_encodings(tmp_path, _git_answers({"ls-files": answer}))


def test_a_real_conflict_in_a_utf_16_file_is_found(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A merge git makes itself: the conflict is in the working tree, UTF-16, and committed."""
    _needs_git()
    enc = lambda s: s.replace("\n", "\r\n").encode("utf-16")  # noqa: E731 - the file's own form
    files = {rel: text.encode() for rel, text in base_files().items()}
    files |= {
        ".gitattributes": b"*.txt text working-tree-encoding=UTF-16LE-BOM eol=crlf\n",
        "loc.txt": enc("a\nb\nc\n"),
    }
    root = _git_repo(tmp_path, files)
    who = ("-c", "user.name=Ada", "-c", "user.email=ada@example.com")
    _git(root, "checkout", "-q", "-b", "theirs")
    (root / "loc.txt").write_bytes(enc("a\nT\nc\n"))
    _git(root, *who, "commit", "-q", "-am", "theirs")
    _git(root, "checkout", "-q", "main")
    (root / "loc.txt").write_bytes(enc("a\nO\nc\n"))
    _git(root, *who, "commit", "-q", "-am", "ours")
    subprocess.run(["git", "-C", str(root), *who, "merge", "theirs"], capture_output=True, check=False)
    _git(root, "add", "-A")
    _git(root, *who, "commit", "-q", "-m", "the markers, committed")
    assert cd.main([str(root)], env={"GITHUB_BASE_REF": ""}) == 1
    out = capsys.readouterr().out
    assert [line.split(": ")[0] for line in out.splitlines() if line.startswith("[conflict-marker]")] == [
        f"[conflict-marker] loc.txt:{n}" for n in (2, 4, 6)
    ]


# ---- conflict-marker-size: git's own attribute, the way a fixture opts out
def test_a_marker_at_another_size_is_read_at_that_size() -> None:
    big = f"{'<' * 32} HEAD\nours\n{'=' * 32}\ntheirs\n{'>' * 32} fix/other\n"
    assert cd.conflict_markers(_conflict() + big, size=32) == [
        (6, "<" * 32),
        (8, "=" * 32),
        (10, ">" * 32),
    ]
    assert [number for number, _ in cd.conflict_markers(_conflict() + big)] == [1, 3, 5]


def test_marker_sizes_asks_git_once_for_every_path_on_its_standard_input(tmp_path: Path) -> None:
    seen: list[tuple[list[str], bytes | None]] = []
    paths = ("a.txt", "fix/x.txt", "b.md", "c.md", "d.txt", "e.txt")
    values = ("unspecified", "32", "set", "7", "0", "unset")
    out = "".join(f"{p}\0conflict-marker-size\0{v}\0" for p, v in zip(paths, values, strict=True))
    run = _git_answers({"check-attr": (0, out, "")}, seen)
    assert cd.marker_sizes(tmp_path, paths, run) == {"fix/x.txt": 32}
    [(argv, stdin)] = seen
    assert {"-z", "--stdin", "conflict-marker-size"} <= {*argv}
    assert stdin == b"a.txt\0fix/x.txt\0b.md\0c.md\0d.txt\0e.txt\0"


@pytest.mark.parametrize(
    ("value", "size"),
    [
        ("+9", 9),
        ("009", 9),
        ("\v9", 9),
        ("\f9", 9),
        ("9\v", None),
        ("12abc", None),
        ("\u00b2", None),
        ("\u0661\u0662", None),
        ("0", None),
        ("-3", None),
    ],
)
def test_a_size_is_read_as_git_reads_it(tmp_path: Path, value: str, size: int | None) -> None:
    """git's own merge, tried value by value: ``+9``, ``009`` and a leading vertical tab or form feed (the only blanks
    ``.gitattributes`` keeps in a value) write nine-character markers, and ``12abc``, a trailing vertical tab, ``0``
    and ``-3`` its default seven. A digit that is not ASCII is no number to git."""
    run = _git_answers({"check-attr": (0, f"a.txt\0conflict-marker-size\0{value}\0", "")})
    assert cd.marker_sizes(tmp_path, ("a.txt",), run) == ({} if size is None else {"a.txt": size})


def test_marker_sizes_does_not_ask_git_about_no_path(tmp_path: Path) -> None:
    assert cd.marker_sizes(tmp_path, (), _git_answers({})) == {}


@pytest.mark.parametrize(
    "answer",
    [
        (128, "", "fatal: detected dubious ownership in repository at '/w'\n"),
        (0, "a.txt\0conflict-marker-size\0unspecified\0", ""),  # one answer for two paths
        TimeoutError("git did not answer"),
    ],
)
def test_marker_sizes_raises_when_git_fails(tmp_path: Path, answer: GitAnswer) -> None:
    with pytest.raises(cd.BaseError, match="check-attr"):
        cd.marker_sizes(tmp_path, ("a.txt", "b.txt"), _git_answers({"check-attr": answer}))


def test_a_fixture_opts_out_with_git_s_conflict_marker_size(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A test fixture that holds git's markers on purpose sets ``conflict-marker-size`` in ``.gitattributes``: it is
    read at its own size, so its seven-character markers are content and a conflict git writes into it is still one."""
    _needs_git()
    files = {rel: text.encode() for rel, text in base_files().items()}
    files |= {
        ".gitattributes": b"tests/fixtures/** conflict-marker-size=32\n",
        "tests/fixtures/merge.txt": _conflict().encode(),
        "tests/fixtures/merge.md": _conflict().encode(),  # markdown: read from the corpus, and opted out the same way
        "src/thing.py": _conflict().encode(),  # the control: no attribute
    }
    root = _git_repo(tmp_path, files, untracked={"tests/fixtures/draft.md": _conflict().encode()})  # not yet added
    assert cd.main([str(root)], env={"GITHUB_BASE_REF": ""}) == 1
    out = capsys.readouterr().out
    assert "[conflict-marker] src/thing.py:1: " in out and "[conflict-marker] tests/fixtures" not in out
    big = f"{'<' * 32} HEAD\nours\n{'=' * 32}\ntheirs\n{'>' * 32} fix/other\n"
    (root / "tests" / "fixtures" / "merge.txt").write_bytes(big.encode())  # a conflict at the fixture's own size
    assert cd.main([str(root)], env={"GITHUB_BASE_REF": ""}) == 1
    out = capsys.readouterr().out
    assert [line.split(": ")[0] for line in out.splitlines() if "[conflict-marker] tests/fixtures" in line] == [
        f"[conflict-marker] tests/fixtures/merge.txt:{n}" for n in (1, 3, 5)
    ]


def test_a_ticket_with_a_conflict_marker_is_refused_by_the_parser_naming_the_line() -> None:
    text = _ticket("now", "Build it", "@ada", "In progress", body=f"## Notes\n\n{_conflict()}")
    problems = cd.parse_ticket("Docs/plan/board/2026-10-02-build-it.md", text).problems
    assert [p for p in problems if "conflict marker" in p] == [
        f"a conflict marker at line {n} (`{m}`): the merge was not finished; resolve it"
        for n, m in ((9, OURS), (11, SEPARATOR), (13, THEIRS))
    ]


def test_a_ticket_is_read_at_its_own_conflict_marker_size() -> None:
    """The attribute is the one opt-out, for a ticket as for any file: seven-character markers are content at 32, and
    a conflict git writes at 32 is still refused."""
    text = _ticket("now", "Build it", "@ada", "In progress", body=f"## Notes\n\n{_conflict()}")
    rel = "Docs/plan/board/2026-10-02-build-it.md"
    assert not [p for p in cd.parse_ticket(rel, text, marker_size=32).problems if "conflict marker" in p]
    big = _ticket("now", "Build it", "@ada", "In progress", body=f"{'<' * 32} HEAD\nours\n{'=' * 32}\n")
    assert [p.split(" (")[0] for p in cd.parse_ticket(rel, big, marker_size=32).problems if "conflict" in p] == [
        "a conflict marker at line 7",
        "a conflict marker at line 9",
    ]


def test_a_ticket_with_its_own_size_in_gitattributes_passes_the_board_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _needs_git()
    files = directory_board()
    files[f"{BOARD_DIR}/2026-10-02-build-it.md"] = _ticket(
        "now", "Build it", "@ada", "In progress: started", body=_conflict()
    )
    files[".gitattributes"] = f"{BOARD_DIR}/2026-10-02-build-it.md conflict-marker-size=32\n"
    root = _git_repo(tmp_path, {rel: text.encode() for rel, text in files.items()})
    assert cd.main([str(root)], env={"GITHUB_BASE_REF": ""}) == 0, capsys.readouterr().out
    assert (
        cd.ticket_marker_size(root, f"{BOARD_DIR}/2026-10-02-build-it.md", files[f"{BOARD_DIR}/2026-10-02-build-it.md"])
        == 32
    )
    assert cd.ticket_marker_size(root, f"{BOARD_DIR}/2026-10-02-build-it.md", "no candidate line\n") == 7


def test_a_ticket_marker_size_git_cannot_answer_is_gits_seven(tmp_path: Path) -> None:
    """Outside a work tree, or with git failing, the ticket is read at 7: its markers are found, never hidden."""
    assert cd.ticket_marker_size(tmp_path, "t.md", _conflict(), _git_answers({"check-attr": (128, "", "fatal")})) == 7


def test_a_ticket_with_a_conflict_marker_is_a_board_finding_too(tmp_path: Path) -> None:
    def mutate(files: dict[str, str]) -> None:
        files[f"{BOARD_DIR}/2026-10-02-build-it.md"] = _ticket(
            "now", "Build it", "@ada", "In progress: started", body=_conflict()
        )

    files = directory_board()
    mutate(files)
    found = findings_of(write_repo(tmp_path, files))
    assert {f.check for f in found} == {"conflict-marker", "board"}
    board = [f for f in found if f.check == "board"]
    assert len(board) == 3 and all(f.location == f"{BOARD_DIR}/2026-10-02-build-it.md" for f in board)
    assert all("conflict marker" in f.detail for f in board)


# --------------------------------------------------------------------------- fences
def test_an_unclosed_fence_is_found_and_the_rest_of_the_file_stays_checked(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/README.md"] += "```\ncode that never ends\n[after](gone.md)\n"
    found = findings_of(write_repo(tmp_path, files))
    assert {f.check for f in found} == {"fences", "links"}
    assert any("never closes" in f.detail for f in found if f.check == "fences")


def test_a_longer_fence_can_contain_a_shorter_one(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/README.md"] += "````\n```\n[inside](gone.md)\n```\n````\n"
    assert findings_of(write_repo(tmp_path, files)) == []


# --------------------------------------------------------------------------- status
@pytest.mark.parametrize("word", cd.STATUS_WORDS)
def test_every_word_of_the_closed_set_is_accepted(tmp_path: Path, word: str) -> None:
    files = base_files()
    files["Docs/standards/one.md"] = _doc(word + (" by [the new one](two.md)" if word == "Superseded" else ""))
    files["Docs/standards/two.md"] = _doc("Accepted")
    files["Docs/README.md"] += "[two](standards/two.md)\n"
    assert findings_of(write_repo(tmp_path, files)) == []


@pytest.mark.parametrize("word", ["Draft", "Adopted", "Done", "Active", "living", "Final"])
def test_a_free_form_status_word_is_a_finding(tmp_path: Path, word: str) -> None:
    found = broken(tmp_path, "status", lambda f: f.update({"Docs/standards/one.md": _doc(word)}))
    assert found[0].location == "Docs/standards/one.md" and word in found[0].detail


def test_a_missing_status_is_a_finding(tmp_path: Path) -> None:
    broken(tmp_path, "status", lambda f: f.update({"Docs/standards/one.md": "# Title\n\nNo status here.\n"}))


def test_a_status_after_the_twelfth_line_is_not_in_the_window(tmp_path: Path) -> None:
    late = "# Title\n" + "\n" * 12 + "**Status:** Living.\n"
    found = broken(tmp_path, "status", lambda f: f.update({"Docs/standards/one.md": late}))
    assert "first 12 lines" in found[0].detail
    ok = "# Title\n" + "\n" * 9 + "**Status:** Living.\n"  # line 11
    files = base_files()
    files["Docs/standards/one.md"] = ok
    assert findings_of(write_repo(tmp_path / "ok", files)) == []


def test_a_status_inside_a_fence_does_not_count(tmp_path: Path) -> None:
    quoted = "# Title\n\n```\n**Status:** Living.\n```\n"
    broken(tmp_path, "status", lambda f: f.update({"Docs/standards/one.md": quoted}))


def test_superseded_must_say_by_what(tmp_path: Path) -> None:
    found = broken(tmp_path, "status", lambda f: f.update({"Docs/standards/one.md": _doc("Superseded")}))
    assert "by what" in found[0].detail
    files = base_files()
    files["Docs/standards/one.md"] = "# T\n\n**Status:** Superseded by\n"
    assert [f.check for f in findings_of(write_repo(tmp_path / "bare", files))] == ["status"]


def test_session_files_and_exempt_files_need_no_status(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/other/NOTES.md"] = "# Notes\n"  # governed, no status: the control for the exemptions below
    found = findings_of(write_repo(tmp_path, files))
    assert {f.location for f in found} == {"Docs/other/NOTES.md"}  # the one governed file without a status
    assert {f.check for f in found} == {"status", "orphan"}
    # the session file and the decisions index in base_files() carry no status and are not findings


def test_a_document_outside_the_governed_directories_needs_no_status(tmp_path: Path) -> None:
    files = base_files()
    files["notes/loose.md"] = "# Loose\n"
    assert findings_of(write_repo(tmp_path, files)) == []


# --------------------------------------------------------------------------- single-status
def test_two_document_statuses_in_one_file_are_a_finding(tmp_path: Path) -> None:
    doubled = _doc("Superseded by [two](two.md)") + "\n" * 20 + "**Status:** Living.\n"
    files = base_files()
    files["Docs/standards/one.md"] = doubled
    files["Docs/standards/two.md"] = _doc("Accepted")
    files["Docs/README.md"] += "[two](standards/two.md)\n"
    found = findings_of(write_repo(tmp_path, files))
    assert [f.check for f in found] == ["single-status"] and "2 times" in found[0].detail


def test_a_per_section_status_in_other_words_is_not_a_second_document_status(tmp_path: Path) -> None:
    sectioned = _doc("Living", "## A\n\n**Status:** Deferred.\n\n## B\n\n**Status:** Keep and update.\n")
    files = base_files()
    files["Docs/standards/one.md"] = sectioned
    assert findings_of(write_repo(tmp_path, files)) == []


# --------------------------------------------------------------------------- journal
def test_a_session_file_with_no_row_is_a_finding(tmp_path: Path) -> None:
    found = broken(tmp_path, "journal-index", lambda f: f.update({"Docs/journal/2026-10-11-session-02.md": "# S2\n"}))
    assert "session-02" in found[0].detail


def test_an_index_row_for_a_session_that_does_not_exist_is_found(tmp_path: Path) -> None:
    def ghost(f: dict[str, str]) -> None:
        f["Docs/journal/README.md"] += "| 2026-10-12 | [Session 01](2026-10-12-session-01.md) | gone |\n"

    found = broken(tmp_path, "journal-index", ghost, also=("links",))
    assert "2026-10-12-session-01.md, which does not exist" in found[0].detail


def test_a_handoff_dated_after_the_newest_session_file_is_a_finding(tmp_path: Path) -> None:
    def later(f: dict[str, str]) -> None:
        f["Docs/handoffs/CURRENT.md"] = f["Docs/handoffs/CURRENT.md"].replace(TODAY, "2026-10-12")

    found = broken(tmp_path, "journal-day", later)
    assert "2026-10-12" in found[0].detail and "new day" in found[0].detail


def test_a_handoff_dated_the_same_day_or_before_the_newest_session_passes(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/handoffs/CURRENT.md"] = files["Docs/handoffs/CURRENT.md"].replace(TODAY, "2026-10-09")
    assert findings_of(write_repo(tmp_path, files)) == []


def test_a_dated_handoff_with_no_session_file_at_all_is_a_finding(tmp_path: Path) -> None:
    def none(f: dict[str, str]) -> None:
        del f[f"Docs/journal/{TODAY}-session-01.md"]
        f["Docs/journal/README.md"] = _doc()

    found = broken(tmp_path, "journal-day", none)
    assert "no journal session file" in found[0].detail


def test_the_journal_checks_stand_down_when_the_journal_module_is_off(tmp_path: Path) -> None:
    files = base_files()
    del files[f"Docs/journal/{TODAY}-session-01.md"]
    files["Docs/journal/README.md"] = _doc()
    write_repo(tmp_path, files, framework=toml(journal="off"))
    assert findings_of(tmp_path) == []
    (tmp_path / "framework.toml").write_text(toml(journal="on"), encoding="utf-8")
    assert {f.check for f in findings_of(tmp_path)} == {"journal-day"}


# --------------------------------------------------------------------------- adr-index
def test_an_adr_with_no_index_row_is_a_finding(tmp_path: Path) -> None:
    found = broken(
        tmp_path,
        "adr-index",
        lambda f: f.update({"Docs/decisions/ADR-002-second.md": _doc("Accepted")}),
        also=("orphan",),
    )
    assert "ADR-002-second.md" in found[0].detail


def test_an_index_row_for_a_missing_adr_is_found_and_a_fragment_does_not_hide_a_row(tmp_path: Path) -> None:
    def ghost(f: dict[str, str]) -> None:
        f["Docs/decisions/README.md"] += "| [3](ADR-003-ghost.md) | Ghost |\n"

    assert "ADR-003-ghost.md, which does not exist" in broken(tmp_path, "adr-index", ghost, also=("links",))[0].detail
    files = base_files()
    files["Docs/decisions/README.md"] = files["Docs/decisions/README.md"].replace(
        "(ADR-001-first.md)", "(ADR-001-first.md#why)"
    )
    assert findings_of(write_repo(tmp_path / "frag", files)) == []


def test_a_missing_decisions_index_is_a_finding_when_adrs_exist(tmp_path: Path) -> None:
    def drop(f: dict[str, str]) -> None:
        del f["Docs/decisions/README.md"]
        f["Docs/README.md"] = f["Docs/README.md"].replace(" [decisions](decisions/README.md)", "")

    found = broken(tmp_path, "adr-index", drop, also=("orphan",))  # the ADR lost the index that linked it
    assert "missing" in found[0].detail


# --------------------------------------------------------------------------- board
def test_a_missing_board_section_is_a_finding(tmp_path: Path) -> None:
    found = broken(
        tmp_path,
        "board",
        lambda f: f.update({"Docs/plan/BOARD.md": f["Docs/plan/BOARD.md"].replace("## Blocked", "## Stuck")}),
    )
    assert "## Blocked" in found[0].detail


def test_a_section_name_in_prose_is_not_a_section(tmp_path: Path) -> None:
    def prose_only(f: dict[str, str]) -> None:
        f["Docs/plan/BOARD.md"] = f["Docs/plan/BOARD.md"].replace("## Icebox\n", "Where the ## Icebox lives.\n")

    assert "## Icebox" in broken(tmp_path, "board", prose_only)[0].detail


def test_a_missing_board_is_a_finding(tmp_path: Path) -> None:
    def drop(f: dict[str, str]) -> None:
        del f["Docs/plan/BOARD.md"]
        f["Docs/README.md"] = f["Docs/README.md"].replace(" [board](plan/BOARD.md)", "")

    assert "missing" in broken(tmp_path, "board", drop)[0].detail


def test_the_board_sections_come_from_the_docs_table(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/plan/BOARD.md"] = _doc(body="## Gates\n\nNone.\n")
    root = write_repo(tmp_path, files, framework=toml(extra='[docs]\nboard_sections = ["## Gates"]\n'))
    assert findings_of(root) == []


# --------------------------------------------------------------------------- landed-rows
def test_a_struck_row_with_no_pull_request_is_a_finding(tmp_path: Path) -> None:
    def struck(f: dict[str, str]) -> None:
        f["Docs/plan/BOARD.md"] = f["Docs/plan/BOARD.md"].replace(
            "| Open thing | Started |", "| ~~**Landed thing**~~ | PR number to follow on push |"
        )

    found = broken(tmp_path, "landed-rows", struck)
    board_line = base_files()["Docs/plan/BOARD.md"].splitlines().index("| Open thing | Started |") + 1
    assert "Landed thing" in found[0].detail
    assert found[0].location == f"Docs/plan/BOARD.md:{board_line}"  # the finding points at the row's own line


@pytest.mark.parametrize("ref", ["Merged as #12", "[#12](https://github.com/o/r/pull/12)", "https://x/pull/7"])
def test_a_struck_row_naming_its_pull_request_passes_in_either_spelling(tmp_path: Path, ref: str) -> None:
    files = base_files()
    files["Docs/plan/BOARD.md"] = files["Docs/plan/BOARD.md"].replace("Merged as #12", ref)
    assert findings_of(write_repo(tmp_path, files)) == []


def test_a_row_that_is_not_struck_needs_no_pull_request(tmp_path: Path) -> None:
    files = base_files()  # "Open thing | Started" is in the base board
    assert findings_of(write_repo(tmp_path, files)) == []


# --------------------------------------------------------------------------- handoff
def test_the_limit_is_exact_a_file_of_that_many_lines_passes_and_one_more_fails(tmp_path: Path) -> None:
    head = f"# Handoff\n\n**Status:** Living.\n**Last updated:** {TODAY}: x.\n"
    files = base_files()
    files["Docs/handoffs/CURRENT.md"] = head + "line\n" * (150 - 4)  # exactly 150 lines
    assert len(files["Docs/handoffs/CURRENT.md"].splitlines()) == 150
    assert findings_of(write_repo(tmp_path / "at", files)) == []
    files["Docs/handoffs/CURRENT.md"] += "one more\n"
    found = findings_of(write_repo(tmp_path / "over", files))
    assert [f.check for f in found] == ["handoff"]
    assert "151 lines" in found[0].detail and "limit is 150" in found[0].detail


def test_the_limit_is_read_from_framework_toml(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/handoffs/CURRENT.md"] += "line\n" * 30
    root = write_repo(tmp_path, files, framework=toml(limit=20))
    # a limit other than the default needs an override with a reason, so the loader refuses this file first
    with pytest.raises(fc.ConfigError):
        cd.load_context(root)
    reason = '[[overrides]]\ntarget = "handoff_max_lines"\nreason = "a long-running project"\n'
    (root / "framework.toml").write_text(toml(limit=20, extra=reason), encoding="utf-8")
    found = findings_of(root)
    assert [f.check for f in found] == ["handoff"] and "limit is 20" in found[0].detail
    (root / "framework.toml").write_text(toml(limit=60, extra=reason), encoding="utf-8")
    assert findings_of(root) == []


def test_crlf_line_endings_count_the_same(tmp_path: Path) -> None:
    files = base_files()
    write_repo(tmp_path, files)
    path = tmp_path / "Docs/handoffs/CURRENT.md"
    path.write_bytes(path.read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8"))
    assert findings_of(tmp_path) == []


def test_a_handoff_without_a_date_or_with_an_impossible_one_is_a_finding(tmp_path: Path) -> None:
    undated = broken(
        tmp_path / "a", "handoff", lambda f: f.update({"Docs/handoffs/CURRENT.md": "# H\n\n**Status:** Living.\n"})
    )
    assert "Last updated" in undated[0].detail
    impossible = broken(
        tmp_path / "b",
        "handoff",
        lambda f: f.update(
            {"Docs/handoffs/CURRENT.md": "# H\n\n**Status:** Living.\n**Last updated:** 2026-13-45: x\n"}
        ),
    )
    assert "not a real day" in impossible[0].detail


def test_a_missing_handoff_is_a_finding(tmp_path: Path) -> None:
    def drop(f: dict[str, str]) -> None:
        del f["Docs/handoffs/CURRENT.md"]
        f["Docs/README.md"] = f["Docs/README.md"].replace("[handoff](handoffs/CURRENT.md) ", "")

    assert "missing" in broken(tmp_path, "handoff", drop)[0].detail


# --------------------------------------------------------------------------- the command line
def test_main_exits_0_clean_1_on_findings_and_2_on_a_bad_configuration(tmp_path: Path, capsys) -> None:
    write_repo(tmp_path, base_files())
    assert cd.main([str(tmp_path)]) == 0
    assert "no drift" in capsys.readouterr().out
    (tmp_path / "Docs/README.md").write_text(_doc(body="[x](nowhere.md)\n"), encoding="utf-8")
    assert cd.main([str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "[links] Docs/README.md" in out and "finding(s)" in out
    (tmp_path / "framework.toml").write_text("this is not toml = = =", encoding="utf-8")
    assert cd.main([str(tmp_path)]) == 2
    assert "cannot run" in capsys.readouterr().err
    assert cd.main(["a", "b"]) == 2


# --------------------------------------------------------------------------- a repository made from the payload
ANSWERS = {
    "name": "Example Project",
    "slug": "example-project",
    "owner": {"name": "Ada Example", "email": "ada@example.org"},
    "default_branch": "main",
    "signoff": True,
    "hygiene": [],
}


#: Fixed answers to init's ``<command> --version`` (never the machine's own commands): none answers, so the payload's
#: list is kept; or one harness answers, so the other is left out with its generated files.
def _answering(*names: str):
    def probe(argv: list[str], cwd: Path):
        import init as ini

        return ini.RunResult(0, f"{argv[0]} 1.0") if argv[0] in names else None

    return probe


MACHINES = {"none answers": _answering(), "claude only": _answering("claude"), "copilot only": _answering("copilot")}


@pytest.mark.skipif(
    (ROOT / "project.json").exists(),
    reason="runs only against the template's payload, not in a repository made from it",
)
@pytest.mark.parametrize("machine", MACHINES)
def test_the_docs_check_is_clean_on_a_repository_made_from_the_payload(tmp_path: Path, machine: str) -> None:
    """Plan task 5's moved verification: the seed passes the checker that enforces it, whichever harnesses the
    machine has (a harness left out leaves no file a check could miss), and so does the harness layer."""
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps(ANSWERS), encoding="utf-8")
    target = tmp_path / "proj"
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    assert ini.main(argv, source=ROOT, today=TODAY, probe=MACHINES[machine]) == 0
    import sync_adapters

    assert [str(f) for f in sync_adapters.run_checks(target)] == []
    ctx = cd.load_context(target)
    assert len(ctx.files) > 10  # a made repository has documents; an empty scan would pass vacuously
    assert [str(f) for f in cd.run(ctx)] == []
    assert cd.main([str(target)]) == 0
    extension = target / "Docs/standards/python-project.md"
    extension.write_text(_doc(body="Our rules.\n"), encoding="utf-8")  # nothing links it
    assert cd.main([str(target)]) == 0
    extension.rename(target / "Docs/standards/pythn-project.md")
    found = cd.run(cd.load_context(target))
    assert [(f.check, f.location) for f in found] == [
        ("orphan", "Docs/standards/pythn-project.md"),
        ("extension-base", "Docs/standards/pythn-project.md"),
    ]


# --------------------------------------------------------------------------- the definition of done names the checks
def documented_check_names() -> tuple[set[str], set[str]]:
    """The backticked names in the first column of the definition of done's table of docs checks: those documented as
    implemented, and those on a row marked *Planned*."""
    text = (ROOT / "Docs/standards/definition-of-done.md").read_text(encoding="utf-8")
    section = text.split("### What the docs check catches", 1)[1].split("\n## ", 1)[0]
    implemented: set[str] = set()
    planned: set[str] = set()
    for line in section.splitlines():
        if line.startswith("| `"):
            names = re.findall(r"`([a-z-]+)`", line.split("|")[1])
            (planned if line.split("|")[2].lstrip().startswith("**Planned") else implemented).update(names)
    return implemented, planned


@pins("Docs/standards/definition-of-done.md")
def test_the_definition_of_done_lists_exactly_the_checks_the_checker_runs() -> None:
    implemented, planned = documented_check_names()
    assert implemented, "the table was not found; the parser or the document changed"
    assert set(cd.CHECKS) == implemented, (
        f"run but not documented: {sorted(set(cd.CHECKS) - implemented)}; "
        f"documented as implemented but not run: {sorted(implemented - set(cd.CHECKS))}"
    )
    assert not planned & set(cd.CHECKS), f"run, but still marked Planned: {sorted(planned & set(cd.CHECKS))}"


# --------------------------------------------------------------------------- what is and is not a link (review round 1)
def _readme_with(tmp: Path, extra: str, **more: str) -> list[cd.Finding]:
    files = base_files()
    files["Docs/README.md"] += extra
    files["Docs/img.svg"] = "<svg/>"  # a target for the image half of a badge
    files.update(more)
    return findings_of(write_repo(tmp, files))


@pytest.mark.parametrize(
    "text",
    [
        "Write `[text](gone.md)` for a link.\n",  # an inline code span
        "Write ``[a](gone.md) with ` inside`` for a link.\n",  # a longer run closes a longer run
        "<!-- [x](gone.md) -->\n",  # an HTML comment
        "<!--\n[x](gone.md)\n-->\n",  # across lines
        "[^1]: See the spec for details.\n",  # a footnote definition is not a reference definition
        "A footnote[^1] here.\n",
        "\\[x\\](gone.md)\n",  # escaped brackets
        "- item\n\n    ```\n    [x](gone.md)\n    ```\n",  # a fence inside a list item, indented four spaces
        "> ```\n> [x](gone.md)\n> ```\n",  # a fence inside a block quote
        "~~~\n[x](gone.md)\n~~~\n",  # a tilde fence
        "```text\n~~~\n[x](gone.md)\n```\n",  # the other fence character inside stays code
        "```not a fence``` but a line that starts with three backticks, then [ok](README.md).\n",
        "[web](//example.com/x) [rooted](/README.md)\n",  # protocol-relative; a leading slash is the root
        "[x](README.md?plain=1)\n",  # a query string is not part of the path
    ],
)
def test_text_that_is_not_a_link_is_not_checked(tmp_path: Path, text: str) -> None:
    assert _readme_with(tmp_path, text) == [], text


@pytest.mark.parametrize(
    ("text", "target"),
    [
        ("[x](a(1).md)\n", "a(1).md"),  # balanced parentheses: the path is a(1).md, which does not exist
        ("[![badge](img.svg)](gone.md)", "gone.md"),  # a badge: the outer link is not hidden by the inner image
        ("[a [b]](gone.md)\n", "gone.md"),
        ("[x](gone.md (title))\n", "gone.md"),
        ("[x](missing.py:42)\n", "missing.py:42"),  # a colon after an extension is not a URL scheme
        (
            "[x](/Docs/nowhere.md)\n",
            "/Docs/nowhere.md",
        ),  # a leading slash means the repository root, not the file's dir
        ("[x](gone.md?plain=1#top)\n", "gone.md"),
        ("[x]: gone.md\n", "gone.md"),
    ],
)
def test_a_broken_link_in_every_shape_documents_use_is_found(tmp_path: Path, text: str, target: str) -> None:
    found = _readme_with(tmp_path, text)
    assert [(f.check, f.detail) for f in found] == [("links", f"broken link -> {target}")], [str(f) for f in found]


def test_a_root_relative_link_does_not_resolve_from_the_documents_own_directory(tmp_path: Path) -> None:
    # Docs/thing.md exists, README.md at the root does not link it: "/thing.md" is the root's thing.md, which is absent.
    found = _readme_with(tmp_path, "[x](/thing.md)\n", **{"Docs/thing.md": _doc()})
    assert [f.detail for f in found if f.check == "links"] == ["broken link -> /thing.md"]


def test_a_link_with_parentheses_in_its_path_resolves_when_the_file_exists(tmp_path: Path) -> None:
    assert _readme_with(tmp_path, "[x](a(1).md) [y](<a(1).md>)\n", **{"Docs/a(1).md": _doc()}) == []


def test_a_backslash_in_a_link_is_not_a_separator(tmp_path: Path) -> None:
    found = _readme_with(tmp_path, "[x](Docs" + chr(92) + "README.md)\n")
    assert [f.check for f in found] == ["links"]


def test_a_hostile_file_does_not_stall_the_check(tmp_path: Path) -> None:
    """The first version used a regular expression that took 21 seconds on 80 KB of ``[a](`` and 7 on ``[a](<``."""
    import time

    hostile = "[a](" * 20000 + "\n" + "[a](<" * 10000 + "\n" + "[" * 40000 + "\n" + "`" * 3000 + "a`" * 3000 + "\n"
    started = time.perf_counter()
    _readme_with(tmp_path, hostile)
    assert time.perf_counter() - started < 30.0


# --------------------------------------------------------------------------- line structure and encodings
def test_a_byte_order_mark_does_not_hide_a_status_on_the_first_line(tmp_path: Path) -> None:
    files = base_files()
    write_repo(tmp_path, files)
    path = tmp_path / "Docs/standards/one.md"
    path.write_bytes("﻿**Status:** Living.\n\n# T\n".encode())
    assert findings_of(tmp_path) == []


def test_the_status_window_is_exactly_twelve_lines(tmp_path: Path) -> None:
    def spec(status_line: int) -> str:
        return "\n".join("**Status:** Living." if n == status_line else "x" for n in range(1, 16)) + "\n"

    for line, ok in ((11, True), (12, True), (13, False)):
        files = base_files()
        files["Docs/standards/one.md"] = spec(line)
        found = findings_of(write_repo(tmp_path / f"at{line}", files))
        assert (found == []) is ok, (line, [str(f) for f in found])


@pytest.mark.parametrize(
    "status_line",
    [
        "> **Status:** Accepted",
        "**Status**: Accepted",
        "  **Status:** Accepted",
        "**Status:** **Accepted**",
        "**Status:** Accepted: because it was",
        "**Status:** Accepted" + chr(0x2014) + "ok",
    ],
)
def test_sound_status_lines_in_other_markdown_shapes_pass(tmp_path: Path, status_line: str) -> None:
    files = base_files()
    files["Docs/standards/one.md"] = f"# T\n\n{status_line}\n"
    assert findings_of(write_repo(tmp_path, files)) == []


@pytest.mark.parametrize("status_line", ["**Status:** accepted", "**Status:**", "**Status:** 2026", "Status: Accepted"])
def test_unsound_status_lines_are_findings(tmp_path: Path, status_line: str) -> None:
    files = base_files()
    files["Docs/standards/one.md"] = f"# T\n\n{status_line}\n"
    assert {f.check for f in findings_of(write_repo(tmp_path, files))} == {"status"}


def test_line_separators_inside_a_line_do_not_count_as_lines(tmp_path: Path) -> None:
    files = base_files()
    head = f"# H\n\n**Status:** Living.\n**Last updated:** {TODAY}: x.\n"
    files["Docs/handoffs/CURRENT.md"] = head + ("a" + chr(0x2028) + "b" + chr(0x0C) + "c\n") * 140  # 144 lines, 3 each
    found = findings_of(write_repo(tmp_path, files))
    # The handoff is within its limit; the separators and form feeds are control characters (#128), two on each line
    assert {f.check for f in found} == {"control-char"}
    assert sorted(f.location for f in found) == sorted(
        f"Docs/handoffs/CURRENT.md:{n}" for n in range(5, 145) for _ in range(2)
    )


def test_a_finding_in_the_board_points_at_the_physical_line_even_after_a_line_separator(tmp_path: Path) -> None:
    files = base_files()
    board = files["Docs/plan/BOARD.md"].replace(
        "| Open thing | Started |", "A" + chr(0x2028) + "B\n| ~~**Late**~~ | none |"
    )
    files["Docs/plan/BOARD.md"] = board
    found = findings_of(write_repo(tmp_path, files))
    line = board.split("\n").index("| ~~**Late**~~ | none |") + 1
    # the separator is a finding of its own, on the line before
    assert [(f.check, f.location) for f in found] == [
        ("control-char", f"Docs/plan/BOARD.md:{line - 1}"),
        (next(f.check for f in found if f.check != "control-char"), f"Docs/plan/BOARD.md:{line}"),
    ]


def test_findings_come_back_sorted_by_location_then_detail(tmp_path: Path) -> None:
    found = _readme_with(
        tmp_path, "[z](zzz.md) [a](aaa.md) [o](other.md)\n", **{"Docs/other.md": _doc(body="[m](mmm.md)\n")}
    )
    assert [(f.location, f.detail) for f in found] == [
        ("Docs/README.md", "broken link -> aaa.md"),
        ("Docs/README.md", "broken link -> zzz.md"),
        ("Docs/other.md", "broken link -> mmm.md"),
    ]


def test_an_unreadable_file_is_one_finding_and_not_several(tmp_path: Path) -> None:
    files = base_files()
    write_repo(tmp_path, files)
    (tmp_path / "Docs" / "handoffs" / "CURRENT.md").write_bytes(b"\xff\xfe**Status:** Living")
    found = findings_of(write_repo(tmp_path, {}))
    assert [(f.check, f.location) for f in found] == [("corpus", "Docs/handoffs/CURRENT.md")]


# --------------------------------------------------------------------------- the pruning is real
def test_an_excluded_directory_is_never_entered(tmp_path: Path, monkeypatch) -> None:
    write_repo(tmp_path, base_files())
    (tmp_path / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / ".venv" / "lib" / "x.md").write_text("x", encoding="utf-8")
    visited: list[str] = []
    real_walk = cd.os.walk

    def spying_walk(top, **kwargs):
        for current, dirs, names in real_walk(top, **kwargs):
            visited.append(Path(current).relative_to(top).as_posix())
            yield current, dirs, names

    monkeypatch.setattr(cd.os, "walk", spying_walk)
    cd.load_context(tmp_path)
    assert visited and not [v for v in visited if v.startswith(".venv")], visited


# --------------------------------------------------------------------------- the index checks
def test_an_index_link_in_any_relative_form_counts(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/journal/README.md"] = _doc(body=f"[s](./{TODAY}-session-01.md)\n")
    assert findings_of(write_repo(tmp_path / "dot", files)) == []
    files["Docs/journal/README.md"] = _doc(body=f"[s](../journal/{TODAY}-session-01.md)\n")
    assert findings_of(write_repo(tmp_path / "up", files)) == []
    files["Docs/journal/README.md"] = _doc(body=f"[s](/Docs/journal/{TODAY}-session-01.md)\n")
    assert findings_of(write_repo(tmp_path / "root", files)) == []


def test_an_index_in_another_directory_resolves_its_rows_against_itself(tmp_path: Path) -> None:
    files = base_files()
    del files["Docs/journal/README.md"]
    files["Docs/journal.md"] = _doc(body=f"[s](journal/{TODAY}-session-01.md)\n")
    files["Docs/README.md"] = files["Docs/README.md"].replace("journal/README.md", "journal.md")
    root = write_repo(tmp_path, files, framework=toml(extra='[docs]\njournal_index = "Docs/journal.md"\n'))
    assert findings_of(root) == []
    (root / "Docs/journal.md").write_text(_doc(body="nothing\n"), encoding="utf-8")
    assert [f.check for f in findings_of(root)] == ["journal-index"]


def test_an_index_at_the_repository_root_still_checks_its_members(tmp_path: Path) -> None:
    files = base_files()
    del files["Docs/decisions/README.md"]
    files["ADRS.md"] = "# ADRs\n\n[one](Docs/decisions/ADR-001-first.md)\n"
    files["Docs/README.md"] = files["Docs/README.md"].replace(" [decisions](decisions/README.md)", "")
    root = write_repo(tmp_path, files, framework=toml(extra='[docs]\nadr_index = "ADRS.md"\n'))
    # the index's directory is the root, so every ADR below the root is a member and ADR-001 is listed
    assert findings_of(root) == []
    (root / "Docs/decisions/ADR-002-two.md").write_text(_doc("Accepted"), encoding="utf-8")
    assert sorted(f.check for f in findings_of(root)) == ["adr-index", "orphan"]


@pytest.mark.parametrize("name", ["ADR-0002-x.md", "adr-003-x.md", "ADR-004.md", "sub/ADR-005-x.md"])
def test_an_adr_named_a_little_differently_still_needs_its_index_row(tmp_path: Path, name: str) -> None:
    found = broken(
        tmp_path, "adr-index", lambda f: f.update({f"Docs/decisions/{name}": _doc("Accepted")}), also=("orphan",)
    )
    assert name.rsplit("/", 1)[-1] in found[0].detail


def test_a_dated_file_in_the_journal_that_is_not_a_session_file_is_a_finding(tmp_path: Path) -> None:
    def misnamed(f: dict[str, str]) -> None:
        f["Docs/journal/2026-10-12-session-1.md"] = "# x\n"

    # it is not a session file by name, so it is also an ordinary governed document with no status
    found = broken(tmp_path, "journal-index", misnamed, also=("status", "orphan"))
    assert "not named YYYY-MM-DD-session-NN.md" in found[0].detail


def test_a_session_file_naming_an_impossible_day_is_a_finding_and_never_the_newest(tmp_path: Path) -> None:
    def impossible(f: dict[str, str]) -> None:
        f["Docs/journal/2026-99-99-session-01.md"] = "# x\n"
        f["Docs/journal/README.md"] += "[x](2026-99-99-session-01.md)\n"
        f["Docs/handoffs/CURRENT.md"] = f["Docs/handoffs/CURRENT.md"].replace(TODAY, "2026-12-01")

    found = broken(tmp_path, "journal-day", impossible, also=("journal-index",))
    assert "2026-12-01" in found[0].detail and "newest journal file is 2026-10-11" in found[0].detail


# --------------------------------------------------------------------------- the board and the handoff
@pytest.mark.parametrize("heading", ["## Gates (owner only)", "## Gates ##", "## Gates "])
def test_a_board_heading_with_trailing_words_or_closing_marks_is_still_that_section(
    tmp_path: Path, heading: str
) -> None:
    files = base_files()
    files["Docs/plan/BOARD.md"] = files["Docs/plan/BOARD.md"].replace("## Gates\n", heading + "\n")
    assert findings_of(write_repo(tmp_path, files)) == []


def test_a_heading_that_only_begins_with_the_section_name_is_not_it(tmp_path: Path) -> None:
    found = broken(
        tmp_path,
        "board",
        lambda f: f.update({"Docs/plan/BOARD.md": f["Docs/plan/BOARD.md"].replace("## Now", "## Nowhere")}),
    )
    assert "## Now" in found[0].detail


@pytest.mark.parametrize(
    "row",
    [
        "| **~~Landed~~** | merged |",  # bold around the strike
        "| _~~Landed~~_ | merged |",
        "~~Landed~~ | merged",  # no leading pipe
        "| ~~Landed~~ | see [d](BOARD.md#2026-10-11) |",  # an anchor is not a pull request
        "| ~~Landed~~ | colour #123456 |",  # nor is a hex colour
        "| ~~Landed~~ | &#123; |",  # nor an entity
    ],
)
def test_a_struck_row_is_found_however_it_is_written_and_whatever_unrelated_number_it_holds(
    tmp_path: Path, row: str
) -> None:
    def add(f: dict[str, str]) -> None:
        f["Docs/plan/BOARD.md"] = f["Docs/plan/BOARD.md"].replace("| Open thing | Started |", row)

    assert broken(tmp_path, "landed-rows", add)


def test_a_struck_line_that_is_not_in_a_table_is_not_a_landed_row(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/plan/BOARD.md"] += "\n~~Struck prose~~ with no table around it and no number.\n"
    assert findings_of(write_repo(tmp_path, files)) == []


def test_only_a_cell_that_starts_with_the_strike_makes_a_row_landed(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/plan/BOARD.md"] = files["Docs/plan/BOARD.md"].replace(
        "| Open thing | Started |", "| old ~~name~~ new | Started |"
    )
    assert findings_of(write_repo(tmp_path, files)) == []


@pytest.mark.parametrize("token", ["2026-10-11T10:00", "tomorrow", "2026-1-5", "20261011"])
def test_a_last_updated_that_is_not_a_plain_day_is_a_finding(tmp_path: Path, token: str) -> None:
    def odd(f: dict[str, str]) -> None:
        f["Docs/handoffs/CURRENT.md"] = f"# H\n\n**Status:** Living.\n**Last updated:** {token}\n"

    assert "not a real day" in broken(tmp_path, "handoff", odd)[0].detail


def test_a_date_on_the_line_after_last_updated_is_not_its_date(tmp_path: Path) -> None:
    def next_line(f: dict[str, str]) -> None:
        f["Docs/handoffs/CURRENT.md"] = f"# H\n\n**Status:** Living.\n**Last updated:**\n{TODAY}\n"

    assert broken(tmp_path, "handoff", next_line)


# --------------------------------------------------------------------------- the command line, again
def test_main_exits_2_for_a_root_that_is_not_a_directory_or_an_unknown_flag(tmp_path: Path, capsys) -> None:
    assert cd.main([str(tmp_path / "nowhere")]) == 2
    assert "not a directory" in capsys.readouterr().err
    write_repo(tmp_path, base_files())
    assert cd.main(["--bogus"]) == 2
    assert "usage" in capsys.readouterr().err


def test_a_verbose_run_leaves_a_record_of_what_it_read_and_decided(tmp_path: Path, caplog) -> None:
    write_repo(tmp_path, base_files(), framework=toml(limit=150))
    with caplog.at_level("INFO", logger="tools.check_docs"):
        assert cd.main(["-v", str(tmp_path)]) == 0
    text = caplog.text
    assert "framework.toml" in text and "handoff limit 150" in text and "markdown file(s)" in text
    assert "check handoff: 0 finding(s)" in text


def test_a_run_without_framework_toml_says_it_took_the_defaults(tmp_path: Path, caplog) -> None:
    write_repo(tmp_path, base_files())
    with caplog.at_level("INFO", logger="tools.check_docs"):
        cd.load_context(tmp_path)
    assert "no framework.toml" in caplog.text and "defaults apply" in caplog.text


def test_an_unreadable_file_is_logged_as_a_warning(tmp_path: Path, caplog) -> None:
    write_repo(tmp_path, base_files())
    (tmp_path / "Docs" / "bad.md").write_bytes(b"\xff\xfe")
    with caplog.at_level("WARNING", logger="tools.check_docs"):
        cd.load_context(tmp_path)
    assert "skipped Docs/bad.md" in caplog.text


# --------------------------------------------------------------------------- what a struck row is not asked for
def _board_with(tmp: Path, gates_row: str, now_row: str) -> list[cd.Finding]:
    files = base_files()
    board = files["Docs/plan/BOARD.md"]
    board = board.replace("## Gates\n\nNone.", f"## Gates\n\n| Gate | State |\n| --- | --- |\n{gates_row}\n")
    board = board.replace("| Open thing | Started |", now_row)
    files["Docs/plan/BOARD.md"] = board
    return findings_of(write_repo(tmp, files))


def test_a_gate_closed_by_decision_is_not_a_landed_row(tmp_path: Path) -> None:
    found = _board_with(
        tmp_path, "| ~~**G1 · the name**~~ | CLOSED 2026-10-01 by the owner |", "| Open thing | Started |"
    )
    assert found == []


def test_a_struck_row_after_the_gates_section_is_asked_for_its_number_again(tmp_path: Path) -> None:
    found = _board_with(tmp_path, "| ~~**G1**~~ | CLOSED |", "| ~~**Landed**~~ | Done |")
    assert [f.check for f in found] == ["landed-rows"] and "Landed" in found[0].detail


def test_a_row_may_say_it_closed_without_a_pull_request(tmp_path: Path) -> None:
    said = "| ~~**Spike**~~ | Closed with no pull request: the question was answered in the journal |"
    assert _board_with(tmp_path / "said", "| G | open |", said) == []
    silent = "| ~~**Spike**~~ | Closed: the question was answered in the journal |"
    assert [f.check for f in _board_with(tmp_path / "silent", "| G | open |", silent)] == ["landed-rows"]


def test_a_row_that_landed_on_a_branch_and_names_no_number_is_the_failure_the_rule_exists_for(tmp_path: Path) -> None:
    branch = "| ~~**Journal per day**~~ | Landed the same evening (`docs/journal-per-day`) |"
    assert [f.check for f in _board_with(tmp_path, "| G | open |", branch)] == ["landed-rows"]


# --------------------------------------------------------------------------- review round 2
def _links_found(tmp: Path, text: str, **more: str) -> list[str]:
    return [f.detail.removeprefix("broken link -> ") for f in _readme_with(tmp, text, **more) if f.check == "links"]


def test_a_code_span_that_mentions_a_comment_marker_hides_nothing_after_it(tmp_path: Path) -> None:
    # a later "-->" would close a comment that was never opened, if the marker inside the code span counted
    text = "`<!--` opens a comment.\n\n[x](gone.md)\n\nand `-->` closes it\n"
    assert _links_found(tmp_path, text) == ["gone.md"]


def test_an_unclosed_comment_marker_is_plain_text(tmp_path: Path) -> None:
    assert _links_found(tmp_path, "Write <!-- in html\n[x](gone.md)\n") == ["gone.md"]


def test_a_link_after_a_multi_line_comment_is_still_found_and_one_inside_is_not(tmp_path: Path) -> None:
    text = "<!--\n[inside](hidden.md)\n-->\n[after](gone.md)\n"
    assert _links_found(tmp_path, text) == ["gone.md"]


def test_a_status_a_heading_and_a_date_inside_a_comment_do_not_count(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/standards/one.md"] = "# T\n\n<!--\n**Status:** Living.\n-->\n"
    files["Docs/plan/BOARD.md"] = files["Docs/plan/BOARD.md"].replace("## Icebox\n", "<!--\n## Icebox\n-->\n")
    files["Docs/handoffs/CURRENT.md"] = "# H\n\n**Status:** Living.\n<!--\n**Last updated:** 2026-10-11\n-->\n"
    found = findings_of(write_repo(tmp_path, files))
    assert sorted(f.check for f in found) == ["board", "handoff", "status"], [str(f) for f in found]


@pytest.mark.parametrize(
    "text",
    [
        "[Note]: this is important\n",
        "[TODO]: fix this later\n",
        "[1]: Smith, J. (2020)\n",
        "    [a]: gone.md\n",
        "[^1]: Note.\n",
    ],
)
def test_prose_that_starts_like_a_reference_definition_is_not_one(tmp_path: Path, text: str) -> None:
    assert _links_found(tmp_path, text) == []


@pytest.mark.parametrize(
    ("text", "target"),
    [('[a]: gone.md "A title"\n', "gone.md"), ("[a]: <b c.md>\n", "b c.md"), ("[a]: gone.md (note)\n", "gone.md")],
)
def test_a_real_reference_definition_with_a_title_is_checked(tmp_path: Path, text: str, target: str) -> None:
    assert _links_found(tmp_path, text) == [target]


def test_link_text_that_wraps_across_lines_is_checked(tmp_path: Path) -> None:
    assert _links_found(tmp_path, "see [a long link\ntext](gone.md)\n") == ["gone.md"]
    assert _links_found(tmp_path / "blank", "text](gone.md)\n") == []  # no bracket was opened in this paragraph
    assert _links_found(tmp_path / "reset", "[open\n\ntext](gone.md)\n") == []  # a blank line ends the paragraph


def test_a_closing_bracket_with_no_opening_one_is_not_a_link(tmp_path: Path) -> None:
    assert _links_found(tmp_path, "just text](gone.md) and more\n") == []


def test_html_href_and_src_attributes_are_checked(tmp_path: Path) -> None:
    text = (
        '<a href="gone.md">x</a> <img src=\'gone.png\'> <a href="https://example.org/x.md">y</a> '
        '`<a href="in-code.md">`\n'
    )
    assert _links_found(tmp_path, text) == ["gone.md", "gone.png"]


def test_a_finding_naming_a_non_ascii_file_is_printed_whatever_the_stream_encoding(tmp_path: Path) -> None:
    import os
    import subprocess

    files = base_files()
    files["Docs/README.md"] += "[x](g" + chr(0xF6) + "n" + chr(0xE8) + ".md)\n"
    write_repo(tmp_path, files)
    env = {**os.environ, "PYTHONIOENCODING": "ascii"}
    result = subprocess.run(
        [sys.executable, cd.__file__, str(tmp_path)], capture_output=True, text=True, env=env, check=False
    )
    assert result.returncode == 1, result.stderr
    assert "finding(s)" in result.stdout and "g" + chr(92) + "xf6n" in result.stdout


def test_a_directory_that_cannot_be_listed_is_a_finding_not_a_silent_skip(tmp_path: Path, monkeypatch) -> None:
    write_repo(tmp_path, base_files())
    real_walk = cd.os.walk

    calls: list[str] = []

    def denying_walk(top, onerror=None, **kwargs):
        calls.append(str(top))
        if len(calls) == 1 and onerror is not None:  # the documents' walk is the first call
            onerror(PermissionError(13, "Permission denied", str(Path(top) / "Docs" / "locked")))
        yield from real_walk(top, **kwargs)

    monkeypatch.setattr(cd.os, "walk", denying_walk)
    found = cd.run(cd.load_context(tmp_path))
    assert [(f.check, f.location) for f in found] == [("corpus", "Docs/locked")]
    assert "PermissionError" in found[0].detail


def test_a_hostile_megabyte_does_not_stall_the_check(tmp_path: Path) -> None:
    import time

    hostile = "[a](<" * 600000 + "\n" + "](" * 200000 + "\n" + "[a](" * 200000 + "\n"
    started = time.perf_counter()
    _readme_with(tmp_path, hostile)
    assert time.perf_counter() - started < 30.0


# --- the exclusions
def test_the_configured_exclusions_add_to_the_ones_nothing_can_remove(tmp_path: Path) -> None:
    files = base_files()
    files[".venv/lib/README.md"] = "[gone](missing.md)\n"
    files["vendor/README.md"] = "[gone](missing.md)\n"
    files["node_modules/pkg/README.md"] = "[gone](missing.md)\n"
    root = write_repo(tmp_path, files, framework=toml(extra='[docs]\nexclude_parts = ["vendor"]\n'))
    assert findings_of(root) == []


# --- sessions, statuses and the governed set
def test_a_session_named_file_below_the_journal_directory_is_an_ordinary_governed_document(tmp_path: Path) -> None:
    found = broken(
        tmp_path,
        "status",
        lambda f: f.update({"Docs/journal/sub/2026-10-12-session-01.md": "# x\n"}),
        also=("orphan",),
    )
    assert found[0].location == "Docs/journal/sub/2026-10-12-session-01.md"


def test_a_directory_whose_name_starts_like_a_governed_one_is_not_governed(tmp_path: Path) -> None:
    files = base_files()
    files["Docs2/x.md"] = "# no status needed\n"
    assert findings_of(write_repo(tmp_path, files)) == []


@pytest.mark.parametrize(
    "status_line", ["**Status:** Accepted-ish", "**Status:** Accepted2026", "**Status:** Living-ish"]
)
def test_a_word_that_merely_begins_with_a_status_word_is_not_that_status(tmp_path: Path, status_line: str) -> None:
    files = base_files()
    files["Docs/standards/one.md"] = f"# T\n\n{status_line}\n"
    assert {f.check for f in findings_of(write_repo(tmp_path, files))} == {"status"}


def test_free_text_after_a_status_word_is_allowed_but_superseded_must_say_by_what_next(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/standards/one.md"] = "# T\n\n**Status:** Living, was Proposed.\n"
    assert findings_of(write_repo(tmp_path / "ok", files)) == []
    for tail in ("Superseded; was written by Bob.", "Superseded standby x"):
        files["Docs/standards/one.md"] = f"# T\n\n**Status:** {tail}\n"
        found = findings_of(write_repo(tmp_path / tail[:12].replace(" ", "_").replace(";", ""), files))
        assert {f.check for f in found} == {"status"}, tail


@pytest.mark.parametrize(
    "line",
    [
        "**Last updated**: 2026-10-11",
        "> **Last updated:** 2026-10-11",
        "**Last updated:** **2026-10-11**",
        "**Last updated:** _2026-10-11_",
    ],
)
def test_last_updated_is_read_in_the_same_shapes_as_status(tmp_path: Path, line: str) -> None:
    files = base_files()
    files["Docs/handoffs/CURRENT.md"] = f"# H\n\n**Status:** Living.\n{line}\n"
    assert findings_of(write_repo(tmp_path, files)) == []


def test_a_status_example_inside_a_fence_is_not_a_second_status(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/standards/one.md"] = _doc("Accepted") + "\n```\n**Status:** Living.\n```\n"
    assert findings_of(write_repo(tmp_path, files)) == []


def test_a_closing_fence_with_text_after_it_does_not_close(tmp_path: Path) -> None:
    text = "```\n[x](gone.md)\n``` trailing text\n[y](gone2.md)\n```\n"
    assert _links_found(tmp_path, text) == []


def test_a_board_heading_inside_a_fence_is_not_a_section(tmp_path: Path) -> None:
    def fenced(f: dict[str, str]) -> None:
        f["Docs/plan/BOARD.md"] = f["Docs/plan/BOARD.md"].replace("## Blocked\n", "```\n## Blocked\n```\n")

    assert "## Blocked" in broken(tmp_path, "board", fenced)[0].detail


def test_a_windows_drive_path_is_a_path_not_a_url_scheme(tmp_path: Path) -> None:
    assert _links_found(tmp_path, "[x](C:/x.md)\n") == ["C:/x.md"]


def test_the_journal_index_stands_down_when_the_journal_module_is_off(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/journal/2026-10-12-session-01.md"] = "# unindexed\n"
    root = write_repo(tmp_path, files, framework=toml(journal="off"))
    assert [f for f in findings_of(root) if f.check == "journal-index"] == []
    (root / "framework.toml").write_text(toml(journal="on"), encoding="utf-8")
    assert [f.check for f in findings_of(root) if f.check == "journal-index"] == ["journal-index"]


def test_an_index_row_may_link_other_existing_files_without_being_a_ghost(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/journal/README.md"] += "[the board](../plan/BOARD.md) [adrs](../decisions/ADR-001-first.md)\n"
    assert findings_of(write_repo(tmp_path, files)) == []


# --- the board's gates
def test_a_struck_row_under_a_sub_heading_of_gates_is_still_in_the_gates(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/plan/BOARD.md"] = files["Docs/plan/BOARD.md"].replace(
        "## Gates\n\nNone.", "## Gates\n\n### Closed\n\n| ~~G1~~ | decided |"
    )
    assert findings_of(write_repo(tmp_path, files)) == []


def test_closed_without_a_pull_request_needs_a_reason_after_the_words(tmp_path: Path) -> None:
    bare = "| ~~**Spike**~~ | no pull request |"
    assert [f.check for f in _board_with(tmp_path, "| G | open |", bare)] == ["landed-rows"]


@pytest.mark.parametrize("row", ["| [~~Linked~~](BOARD.md) | none |", "> | ~~Quoted~~ | none |"])
def test_a_struck_first_cell_is_found_inside_a_link_or_a_block_quote(tmp_path: Path, row: str) -> None:
    assert [f.check for f in _board_with(tmp_path, "| G | open |", row)] == ["landed-rows"]


def test_a_pull_request_written_as_pr_hash_number_counts(tmp_path: Path) -> None:
    assert _board_with(tmp_path, "| G | open |", "| ~~**Done**~~ | landed in PR#12 |") == []


# --------------------------------------------------------------------------- Copilot's review of the pull request
def test_an_escaped_opening_bracket_makes_the_rest_plain_text(tmp_path: Path) -> None:
    assert _links_found(tmp_path, "\\[x](gone.md)\n") == []
    assert _links_found(tmp_path / "close", "\\[x\\](gone.md)\n") == []  # both escaped, the case that already worked
    assert _links_found(tmp_path / "real", "[x](gone.md) and \\[y](also-text.md)\n") == ["gone.md"]


def test_an_escaped_opener_does_not_leave_link_text_open_on_the_next_line(tmp_path: Path) -> None:
    assert _links_found(tmp_path, "an escaped \\[bracket\ntext](gone.md)\n") == []
    assert _links_found(tmp_path / "real", "a real [bracket\ntext](gone.md)\n") == ["gone.md"]  # the control


def test_an_escaped_bracket_does_not_start_a_reference_definition(tmp_path: Path) -> None:
    assert _links_found(tmp_path, "\\[a]: gone.md\n") == []


# --------------------------------------------------------------------------- part 2: glossary, ADRs and the link graph
GLOSSARY = """# Glossary

**Status:** Living.

| Term | Meaning |
| --- | --- |
| **Spec**, **Plan** | One increment's deliverable and its tasks. |
| **Gate** (board) | A decision only the owner can make. |

## Retired terms

| ~~Retired~~ | Use | Why |
| --- | --- | --- |
| ~~oldword~~ | `newword` | Renamed. |
| ~~**Bold Old**~~ | New Thing | Renamed. |
| ~~`ticked`~~ | done | Renamed. |
| ~~preserve alpha~~ | keep alpha | Renamed. |

Prose below the table may name a retired word only beside its replacement: oldword, then newword.
Never write oldword on a line of its own.
"""


def with_glossary(files: dict[str, str], text: str = GLOSSARY) -> dict[str, str]:
    files["Docs/glossary.md"] = text
    files["Docs/README.md"] += "[glossary](glossary.md)\n"
    return files


SPEC_OK = "## Terms introduced\n\nNone.\n"


def spec(body: str = SPEC_OK, status: str = "Accepted") -> str:
    return f"# Spec\n\n**Status:** {status}.\n\n{body}"


def checks_of(tmp: Path, files: dict[str, str], **kw: str) -> list[cd.Finding]:
    return findings_of(write_repo(tmp, files, **kw))


# ---- terms
def test_a_spec_without_a_terms_section_is_a_finding(tmp_path: Path) -> None:
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/s.md"] = spec("No section here.\n")
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    found = checks_of(tmp_path, files)
    assert [(f.check, f.location) for f in found] == [("terms", "Docs/superpowers/specs/s.md")]
    assert "no `## Terms introduced` section" in found[0].detail


@pytest.mark.parametrize("body", ["None.", "None", "**None**", "_none_"])
def test_none_in_any_emphasis_satisfies_the_section(tmp_path: Path, body: str) -> None:
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/s.md"] = spec(f"## Terms introduced\n\n{body}\n")
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    assert checks_of(tmp_path, files) == []


@pytest.mark.parametrize(
    "body", ["- None", "> None.", "None. This spec uses only existing terms.", "**None** so far", "NONE"]
)
def test_none_followed_by_words_or_inside_a_list_or_quote_still_says_none(tmp_path: Path, body: str) -> None:
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/s.md"] = spec(f"## Terms introduced\n\n{body}\n")
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    assert checks_of(tmp_path, files) == []


@pytest.mark.parametrize("body", ["Nothing new here.\n", "Some words but no term.\n", "Nonexistent terms.\n"])
def test_prose_that_does_not_start_with_the_word_none_and_lists_no_term_is_a_finding(tmp_path: Path, body: str) -> None:
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/s.md"] = spec("## Terms introduced\n\n" + body)
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    found = checks_of(tmp_path, files)
    assert [f.check for f in found] == ["terms"] and "lists no" in found[0].detail


@pytest.mark.parametrize("item", ["- **Plan:** a thing", "- **`Plan`**", "- **Plan** : a thing", "- ** Plan **"])
def test_a_listed_term_with_a_colon_or_markup_inside_the_bold_is_still_that_term(tmp_path: Path, item: str) -> None:
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/s.md"] = spec(f"## Terms introduced\n\n{item}\n")
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    assert checks_of(tmp_path, files) == []


def test_a_glossary_table_inside_a_block_quote_and_one_without_a_leading_pipe_separator_are_read(
    tmp_path: Path,
) -> None:
    quoted = "\n".join("> " + line for line in GLOSSARY.splitlines()) + "\n"
    files = with_glossary(base_files(), quoted)
    files["Docs/superpowers/specs/s.md"] = spec("## Terms introduced\n\n- **Plan**\n")
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    assert checks_of(tmp_path / "quoted", files) == []
    bare_separator = GLOSSARY.replace("| --- | --- | --- |", "--- | --- | ---").replace("| --- | --- |", "--- | ---")
    files = with_glossary(base_files(), bare_separator)
    files["Docs/notes.md"] = _doc(body="A Retired item only.\n")
    files["Docs/README.md"] += "[n](notes.md)\n"
    assert checks_of(tmp_path / "bare", files) == []  # the header row is a header, not a retired term "Retired"


def test_an_escaped_pipe_stays_inside_its_cell(tmp_path: Path) -> None:
    files = with_glossary(base_files(), GLOSSARY + "| ~~a\\|b~~ | c\\|d | Pipes. |\n")
    ctx = cd.load_context(write_repo(tmp_path, files))
    assert cd.retired_terms(ctx)["a|b"] == "c|d"


def test_the_section_name_has_to_be_the_whole_heading(tmp_path: Path) -> None:
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/s.md"] = spec("## Terms introducedness\n\nNone.\n")
    files["Docs/superpowers/specs/t.md"] = spec("## terms Introduced\n\nNone.\n")  # any case
    files["Docs/README.md"] += "[s](superpowers/specs/s.md) [t](superpowers/specs/t.md)\n"
    found = checks_of(tmp_path, files)
    assert [(f.check, f.location) for f in found] == [("terms", "Docs/superpowers/specs/s.md")]


def test_a_sub_heading_stays_inside_the_section_and_an_index_is_not_asked(tmp_path: Path) -> None:
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/s.md"] = spec(
        "## Terms introduced\n\n- **Plan**\n\n### Detail\n\n**Unknown** here.\n"
    )
    files["Docs/superpowers/specs/README.md"] = spec("An index of the specs.\n")
    files["Docs/README.md"] += "[s](superpowers/specs/s.md) [i](superpowers/specs/README.md)\n"
    found = checks_of(tmp_path, files)
    assert [(f.check, f.location) for f in found] == [("terms", "Docs/superpowers/specs/s.md")]
    assert "'Unknown'" in found[0].detail


def test_every_term_in_a_row_that_defines_several_is_known_and_case_does_not_matter(tmp_path: Path) -> None:
    """The first version registered only a cell's first bold span: ``Plan`` failed against ``**Spec**, **Plan**``."""
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/s.md"] = spec("## Terms introduced\n\n- **Plan**\n- **spec**\n- **Gate**\n")
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    assert checks_of(tmp_path, files) == []


def test_a_term_with_no_glossary_row_is_named_in_the_finding(tmp_path: Path) -> None:
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/s.md"] = spec("## Terms introduced\n\n- **Plan**\n- **Frobnicator**\n")
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    found = checks_of(tmp_path, files)
    assert [f.check for f in found] == ["terms"] and "'Frobnicator'" in found[0].detail


def test_a_retired_term_is_not_a_known_term(tmp_path: Path) -> None:
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/s.md"] = spec("## Terms introduced\n\n- **oldword**\n")
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    found = checks_of(tmp_path, files)
    # the retired word is unknown to `terms`, and the spec that lists it also uses it without its replacement
    assert sorted(f.check for f in found) == ["terms", "vocabulary"]
    assert "'oldword'" in next(f for f in found if f.check == "terms").detail


def test_without_a_glossary_every_listed_term_is_unknown(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/superpowers/specs/s.md"] = spec("## Terms introduced\n\n- **Plan**\n")
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    assert [f.check for f in checks_of(tmp_path, files)] == ["terms"]


def test_the_section_is_a_level_two_heading_ending_at_the_next_one(tmp_path: Path) -> None:
    files = with_glossary(base_files())
    files["Docs/README.md"] += "[s](superpowers/specs/s.md) [t](superpowers/specs/t.md)\n"
    files["Docs/superpowers/specs/s.md"] = spec(
        "## Terms introduced\n\n- **Plan**\n\n## Next\n\n**Unknown** is outside it.\n"
    )
    files["Docs/superpowers/specs/t.md"] = spec("### Terms introduced\n\nNone.\n")  # level three: not the section
    found = checks_of(tmp_path, files)
    assert [(f.check, f.location) for f in found] == [("terms", "Docs/superpowers/specs/t.md")]


def test_a_section_inside_a_fence_is_not_a_section(tmp_path: Path) -> None:
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/s.md"] = spec("```\n## Terms introduced\n\nNone.\n```\n")
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    assert [f.check for f in checks_of(tmp_path, files)] == ["terms"]


def test_only_the_configured_directories_need_the_section(tmp_path: Path) -> None:
    files = with_glossary(base_files())
    files["Docs/superpowers/plans/p.md"] = spec("No section.\n")
    files["Docs/design/d.md"] = spec("No section.\n")
    files["Docs/README.md"] += "[p](superpowers/plans/p.md) [d](design/d.md)\n"
    assert sorted(f.location for f in checks_of(tmp_path / "default", files)) == [
        "Docs/design/d.md",
        "Docs/superpowers/plans/p.md",
    ]
    root = write_repo(tmp_path / "narrow", files, framework=toml(extra='[docs]\nterms_dirs = ["Docs/design"]\n'))
    assert [f.location for f in findings_of(root)] == ["Docs/design/d.md"]


def test_the_grandfathered_list_only_shrinks(tmp_path: Path) -> None:
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/old.md"] = spec("No section.\n")
    files["Docs/superpowers/specs/fixed.md"] = spec()
    files["Docs/README.md"] += "[a](superpowers/specs/old.md) [b](superpowers/specs/fixed.md)\n"
    listed = '[docs]\nterms_grandfathered = ["Docs/superpowers/specs/old.md"]\n'
    assert findings_of(write_repo(tmp_path / "ok", files, framework=toml(extra=listed))) == []
    both = '[docs]\nterms_grandfathered = ["Docs/superpowers/specs/old.md", "Docs/superpowers/specs/fixed.md"]\n'
    found = findings_of(write_repo(tmp_path / "earned", files, framework=toml(extra=both)))
    assert [(f.check, f.location) for f in found] == [("terms", "Docs/superpowers/specs/fixed.md")]
    assert "remove it from terms_grandfathered" in found[0].detail
    gone = '[docs]\nterms_grandfathered = ["Docs/superpowers/specs/old.md", "Docs/superpowers/specs/missing.md"]\n'
    found = findings_of(write_repo(tmp_path / "gone", files, framework=toml(extra=gone)))
    assert [(f.check, f.location) for f in found] == [("terms", "Docs/superpowers/specs/missing.md")]


# ---- vocabulary and glossary-row
def vocab(tmp: Path, doc: str, *, pad: bool = True, **more: str) -> list[cd.Finding]:
    """``doc`` below a status line; padded past the 12-line header so the header translation cannot hide a bare use."""
    files = with_glossary(base_files())
    filler = "filler line\n" * 10 if pad else ""
    files["Docs/notes.md"] = f"# N\n\n**Status:** Living.\n\n{filler}{doc}"
    files["Docs/README.md"] += "[n](notes.md)\n"
    files.update(more)
    return checks_of(tmp, files)


def test_a_retired_term_without_its_replacement_on_the_line_is_a_finding(tmp_path: Path) -> None:
    found = vocab(tmp_path, "We still say oldword here.\n")
    assert [(f.check, f.location) for f in found] == [
        ("vocabulary", "Docs/notes.md:15")
    ]  # 4 lines, 10 filler, then the text
    assert "'oldword'" in found[0].detail and "'newword'" in found[0].detail


def test_a_line_that_names_both_is_recording_the_change(tmp_path: Path) -> None:
    assert vocab(tmp_path, "oldword became newword in this release.\n") == []
    assert [f.check for f in vocab(tmp_path / "split", "oldword became\nnewword in this release.\n")] == ["vocabulary"]


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("Oldword at a sentence start.", True),
        ("the OLDWORD constant", True),
        ("oldword.", True),
        ("(oldword)", True),
        ("oldwords are different", False),
        ("a preoldword prefix", False),
        ("the oldword-thing is a different name", False),
        ("the thing-oldword is a different name", False),
        ("Preserve-Alpha on the card", True),
        ("preserve  alpha on the card", True),
        ("preservealpha on the card", False),
        ("`ticked` in code", True),
        ("Bold Old as a heading", True),
    ],
)
def test_the_match_is_the_whole_word_or_phrase_in_any_case(tmp_path: Path, text: str, flagged: bool) -> None:
    assert bool(vocab(tmp_path, text + "\n")) is flagged, text


def test_only_the_journal_the_glossary_and_ended_documents_may_name_a_retired_term_by_default(tmp_path: Path) -> None:
    """The live handoff, an accepted ADR and a spec are not exempt: a new one must use the current word."""
    bare = "oldword everywhere.\n"
    ended = {
        "Docs/journal/2026-10-11-session-01.md": bare,
        "Docs/old.md": _doc("Superseded by [notes](notes.md)", bare),
        "Docs/gone.md": _doc("Abandoned", bare),
    }
    live = {
        "Docs/decisions/ADR-001-first.md": _doc("Accepted", bare),
        "Docs/handoffs/CURRENT.md": f"# H\n\n**Status:** Living.\n**Last updated:** {TODAY}\n\n{bare}",
        "Docs/superpowers/specs/s.md": spec(bare + SPEC_OK),
    }
    linked = "[o](old.md) [g](gone.md) [s](superpowers/specs/s.md)\n"
    found = vocab(tmp_path, "Fine.\n" + linked, **ended, **live)
    assert sorted(f.location.rsplit(":", 1)[0] for f in found if f.check == "vocabulary") == sorted(live)
    assert not [f for f in found if f.check != "vocabulary"], [str(f) for f in found]


def test_a_project_can_add_directories_to_the_exempt_list(tmp_path: Path) -> None:
    files = with_glossary(base_files())
    files["Docs/handoffs/CURRENT.md"] += "\noldword everywhere.\n"
    assert [f.check for f in checks_of(tmp_path / "default", files)] == ["vocabulary"]
    both = '[docs]\nretired_exempt_dirs = ["Docs/journal", "Docs/handoffs"]\n'
    assert checks_of(tmp_path / "extended", files, framework=toml(extra=both)) == []


def test_a_header_line_that_translates_the_term_exempts_that_document_for_that_term_only(tmp_path: Path) -> None:
    head = "> Where this says oldword, read newword.\n\n"
    found = vocab(tmp_path, head + "oldword here. preserve alpha there.\n", pad=False)
    assert [f.check for f in found] == ["vocabulary"] and "preserve alpha" in found[0].detail
    only_old = vocab(tmp_path / "old", "> This mentions oldword.\n\noldword later.\n", pad=False)
    assert [f.check for f in only_old] == ["vocabulary", "vocabulary"]


def test_a_retired_term_in_a_fence_or_a_comment_is_not_a_use(tmp_path: Path) -> None:
    assert vocab(tmp_path, "```\noldword\n```\n<!-- oldword -->\n") == []


def test_the_retired_tables_header_row_is_not_a_term(tmp_path: Path) -> None:
    assert vocab(tmp_path, "A Retired item only.\n") == []


def test_the_replacement_is_read_without_its_markup() -> None:
    ctx = cd.Context(
        Path("."),
        fc.DocsConfig(),
        150,
        {"core": "on"},
        ("Docs/glossary.md",),
        {"Docs/glossary.md": GLOSSARY},
    )
    assert cd.retired_terms(ctx) == {
        "oldword": "newword",
        "Bold Old": "New Thing",
        "ticked": "done",
        "preserve alpha": "keep alpha",
    }
    assert cd.glossary_terms(ctx) == {"spec", "plan", "gate"}


@pytest.mark.parametrize(
    "row",
    [
        "| ~~one~~ and ~~two~~ | both | Two terms in one row. |",
        "| ~~X~~ as the standards | Y | Qualified. |",
        "| ~~empty~~ |  | No replacement. |",
        "| ~~alone~~ |",
        "| ~~dash~~ | — | Nothing to name. |",
        "| ~~prose~~ | RETIRED. Unreal's term; here it is a Material Prime. | The cell explains. |",
        "| ~~long~~ | one two three four five six seven | Too many words for a name. |",
        "| ~~~~ | Y | Empty term. |",
    ],
)
def test_a_retired_row_that_parses_into_no_enforceable_term_is_a_finding(tmp_path: Path, row: str) -> None:
    files = with_glossary(base_files(), GLOSSARY + row + "\n")
    found = checks_of(tmp_path, files)
    assert [(f.check, f.location) for f in found] == [
        ("glossary-row", f"Docs/glossary.md:{GLOSSARY.count(chr(10)) + 1}")
    ]


def test_good_retired_rows_are_not_findings_and_no_glossary_is_silent(tmp_path: Path) -> None:
    assert vocab(tmp_path, "Plain text.\n") == []
    assert checks_of(tmp_path / "none", base_files()) == []


# ---- orphan
def test_a_governed_document_nothing_links_to_is_an_orphan(tmp_path: Path) -> None:
    found = broken(tmp_path, "orphan", lambda f: f.update({"Docs/lonely.md": _doc()}))
    assert found[0].location == "Docs/lonely.md"


def test_one_link_from_any_other_document_is_enough_and_a_self_link_is_not(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/lonely.md"] = _doc(body="[me](lonely.md) [also me](./lonely.md#top)\n")
    assert [f.check for f in checks_of(tmp_path / "self", files)] == ["orphan"]
    files["Docs/other.md"] = _doc(body="[to it](lonely.md)\n")
    files["Docs/README.md"] += "[o](other.md)\n"
    assert checks_of(tmp_path / "linked", files) == []


def test_links_are_resolved_to_paths_so_a_shared_file_name_does_not_hide_an_orphan(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/a/x.md"] = _doc()
    files["Docs/b/x.md"] = _doc()
    files["Docs/README.md"] += "[a](a/x.md)\n"
    found = checks_of(tmp_path, files)
    assert [(f.check, f.location) for f in found] == [("orphan", "Docs/b/x.md")]


def test_a_relative_or_root_absolute_link_from_another_folder_counts(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/deep/x.md"] = _doc()
    files["Docs/deep/y.md"] = _doc()
    files["Docs/plan/extra.md"] = _doc(body="[x](../deep/x.md) [y](/Docs/deep/y.md)\n")
    files["Docs/README.md"] += "[e](plan/extra.md)\n"
    assert checks_of(tmp_path, files) == []


def test_the_map_itself_and_the_configured_entry_points_are_allowed(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/entry.md"] = _doc()
    root = write_repo(
        tmp_path, files, framework=toml(extra='[docs]\norphan_allow = ["Docs/README.md", "Docs/entry.md"]\n')
    )
    assert findings_of(root) == []
    (root / "framework.toml").write_text(toml(), encoding="utf-8")
    assert [f.location for f in findings_of(root)] == ["Docs/entry.md"]


def test_documents_outside_the_governed_directories_and_dated_sessions_are_not_orphans(tmp_path: Path) -> None:
    files = base_files()
    files["notes/loose.md"] = "# Loose\n"
    files["Docs/journal/2026-10-12-session-01.md"] = "# S\n"  # the journal index's business
    found = checks_of(tmp_path, files)
    assert {f.check for f in found} == {"journal-index"}


# ---- adr-refs
def adrs(extra_a: str = "", extra_b: str = "") -> dict[str, str]:
    files = base_files()
    files["Docs/decisions/ADR-002-two.md"] = _doc("Accepted", extra_b + "\n")
    files["Docs/decisions/ADR-001-first.md"] = _doc("Accepted", extra_a + "\n")
    files["Docs/decisions/README.md"] += "| [2](ADR-002-two.md) | Two |\n"
    return files


def test_both_sides_of_a_supersede_relation_pass(tmp_path: Path) -> None:
    files = adrs("**Superseded by:** [ADR-002](ADR-002-two.md)", "**Supersedes:** [ADR-001](ADR-001-first.md)")
    assert checks_of(tmp_path, files) == []


@pytest.mark.parametrize(
    ("forward", "back"),
    [
        ("Superseded by", "Supersedes"),
        ("Supersedes", "Superseded by"),
        ("Extends", "Extended by"),
        ("Extended by", "Extends"),
    ],
)
def test_a_one_sided_relation_is_a_finding_in_every_direction(tmp_path: Path, forward: str, back: str) -> None:
    files = adrs(f"**{forward}:** [ADR-002](ADR-002-two.md)", "")
    found = checks_of(tmp_path / "one", files)
    assert [(f.check, f.location) for f in found] == [("adr-refs", "Docs/decisions/ADR-001-first.md:5")]
    assert f"`{forward}`" in found[0].detail and f"`{back}`" in found[0].detail
    both = adrs(f"**{forward}:** [ADR-002](ADR-002-two.md)", f"**{back}:** [ADR-001](ADR-001-first.md)")
    assert checks_of(tmp_path / "both", both) == []


def test_the_other_side_must_link_back_to_this_adr_and_not_merely_to_one(tmp_path: Path) -> None:
    files = adrs("**Superseded by:** [ADR-002](ADR-002-two.md)", "**Supersedes:** [somewhere else](ADR-003-three.md)")
    files["Docs/decisions/ADR-003-three.md"] = _doc("Accepted", "**Superseded by:** [ADR-002](ADR-002-two.md)\n")
    files["Docs/decisions/README.md"] += "| [3](ADR-003-three.md) | Three |\n"
    found = checks_of(tmp_path, files)
    assert [f.location for f in found] == ["Docs/decisions/ADR-001-first.md:5"]


def test_a_relation_to_a_file_that_is_not_an_adr_belongs_to_the_links_check(tmp_path: Path) -> None:
    """A file that does not exist is the links check's; one that exists but is not an ADR is this check's."""
    files = adrs("**Extends:** [the board](../plan/BOARD.md) [gone](ADR-009-gone.md)", "")
    found = checks_of(tmp_path, files)
    assert {f.check for f in found} == {"links", "adr-refs"}
    refs = [f for f in found if f.check == "adr-refs"]
    assert len(refs) == 1 and "BOARD.md" in refs[0].detail and "not an ADR" in refs[0].detail
    only_board = adrs("**Extends:** [the board](../plan/BOARD.md)", "")
    assert [f.check for f in checks_of(tmp_path / "alone", only_board)] == ["adr-refs"]


def test_a_relation_in_a_block_quote_is_read_and_one_in_a_fence_is_not(tmp_path: Path) -> None:
    quoted = adrs("> **Superseded by:** [ADR-002](ADR-002-two.md)", "")
    assert [f.check for f in checks_of(tmp_path / "q", quoted)] == ["adr-refs"]
    fenced = adrs("```\n**Superseded by:** [ADR-002](ADR-002-two.md)\n```", "")
    assert checks_of(tmp_path / "f", fenced) == []


# ---- nested-instructions
@pytest.mark.parametrize("name", ["CLAUDE.md", "AGENTS.md", "GEMINI.md", "agents.md"])
def test_an_instruction_file_below_the_root_is_a_finding(tmp_path: Path, name: str) -> None:
    def nested(f: dict[str, str]) -> None:
        f[f"Docs/sub/{name}"] = _doc()
        f["Docs/README.md"] += f"[n](sub/{name})\n"

    found = broken(tmp_path, "nested-instructions", nested)
    assert found[0].location == f"Docs/sub/{name}"


def test_the_root_ones_and_the_allowed_ones_are_fine(tmp_path: Path) -> None:
    files = base_files()
    files["AGENTS.md"] = "# Agents\n"
    files["CLAUDE.md"] = "@AGENTS.md\n"
    files["Docs/sub/AGENTS.md"] = _doc()
    files["Docs/README.md"] += "[n](sub/AGENTS.md)\n"
    root = write_repo(tmp_path, files, framework=toml(extra='[docs]\ninstructions_allow = ["Docs/sub/AGENTS.md"]\n'))
    assert findings_of(root) == []
    (root / "framework.toml").write_text(toml(), encoding="utf-8")
    assert [f.location for f in findings_of(root)] == ["Docs/sub/AGENTS.md"]


# ---- the ledger names the checks that hold its classes
HELD = {
    10: {"status", "single-status", "handoff", "journal-day"},
    11: {"corpus", "fences"},
    18: {"journal-index", "journal-day", "journal-branch"},
    19: {"nested-instructions"},
    20: {"terms", "glossary-row", "vocabulary"},
    26: {"links"},
    27: {"orphan"},
    32: {"status-copy", "landed-docs"},
    34: {"board-state", "waits-on"},
}


def ledger_mechanised() -> dict[int, set[str]]:
    text = (ROOT / "Docs/standards/failure-modes.md").read_text(encoding="utf-8").split("## How to add an entry")[0]
    found: dict[int, set[str]] = {}
    parts = re.split(r"^### (\d+) · ", text, flags=re.MULTILINE)
    for number, body in zip(parts[1::2], parts[2::2], strict=True):
        match = re.search(r"^\*\*Mechanised by:\*\* (.+?)(?:\n\n|\Z)", body, re.MULTILINE | re.DOTALL)
        if match:
            found[int(number)] = set(re.findall(r"`([a-z-]+)`", match.group(1)))
    return found


@pins("Docs/standards/failure-modes.md")
def test_the_ledger_entries_a_docs_check_holds_name_it() -> None:
    assert ledger_mechanised() == HELD


def test_every_check_a_ledger_entry_names_exists() -> None:
    named = set().union(*ledger_mechanised().values())
    assert named <= set(cd.CHECKS), sorted(named - set(cd.CHECKS))


def test_underscores_in_a_replacement_name_survive_the_markup_strip() -> None:
    glossary = (
        "| ~~Retired~~ | Use | Why |\n| --- | --- | --- |\n| ~~old.camera~~ | `hog_rendering.camera` | Moved. |\n"
    )
    ctx = cd.Context(
        Path("."), fc.DocsConfig(), 150, {"core": "on"}, ("Docs/glossary.md",), {"Docs/glossary.md": glossary}
    )
    assert cd.retired_terms(ctx) == {"old.camera": "hog_rendering.camera"}


# --------------------------------------------------------------------------- review of part 2
@pytest.mark.parametrize(
    "row",
    [
        "| ~~Color Stack Window~~ | Color Stack | The replacement is found inside the term. |",
        "| ~~old~~ | old | The same word. |",
        "| ~~old~~ | OLD | The same word in another case. |",
        "| ~~old~~ | **old** | The same word in markup. |",
        "| ~~old~~ | new or fresh | Alternatives. |",
        "| ~~old~~ | x; y | Semicolon. |",
        "| ~~old~~ | x: y | Colon. |",
        "| ~~old~~ | x. y | Full stop. |",
        "| ~~old~~ | one two three four five six seven | Seven words. |",
    ],
)
def test_a_replacement_that_could_never_clear_the_finding_is_refused(tmp_path: Path, row: str) -> None:
    found = checks_of(tmp_path, with_glossary(base_files(), GLOSSARY + row + "\n"))
    assert [f.check for f in found] == ["glossary-row"], row


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("[new](x.md)", "new"),
        ("new.", "new"),
        ("**`new`**", "new"),
        ("hog_rendering.camera", "hog_rendering.camera"),
        ("a  b   c", "a b c"),
    ],
)
def test_a_replacement_is_read_as_the_name_it_shows(cell: str, expected: str) -> None:
    assert cd._retired_row(["~~old~~", cell, "why"]) == ("old", expected)


def test_a_term_retired_twice_is_a_finding_on_the_second_row(tmp_path: Path) -> None:
    files = with_glossary(base_files(), GLOSSARY + "| ~~OLDWORD~~ | other | Again. |\n")
    found = checks_of(tmp_path, files)
    assert [(f.check, f.location) for f in found] == [
        ("glossary-row", f"Docs/glossary.md:{GLOSSARY.count(chr(10)) + 1}")
    ]
    assert "retired twice" in found[0].detail


def test_a_long_run_of_spaces_or_hyphens_in_a_term_does_not_stall_the_check(tmp_path: Path) -> None:
    import time

    glossary = GLOSSARY + "| ~~a" + " " * 40000 + "b~~ | c | Many spaces. |\n| ~~x - - y~~ | z | Hyphens. |\n"
    started = time.perf_counter()
    checks_of(tmp_path, with_glossary(base_files(), glossary))
    # the line starts with the pattern's first word and never ends it: the long gap is scanned and given back
    assert cd._phrase_re("x - - y").search("x" + "-" * 60000 + "\n") is None
    assert cd._phrase_re("x   y").search("x" + " " * 60000 + "\n") is None
    assert time.perf_counter() - started < 30.0


def test_a_retired_table_inside_a_fence_is_not_enforced(tmp_path: Path) -> None:
    fenced = (
        "# G\n\n**Status:** Living.\n\n```\n| ~~Retired~~ | Use | Why |\n| --- | --- | --- |\n"
        "| ~~oldword~~ | newword | x |\n```\n"
    )
    files = with_glossary(base_files(), fenced)
    files["Docs/notes.md"] = _doc(body="We say oldword.\n" * 1)
    files["Docs/README.md"] += "[n](notes.md)\n"
    assert checks_of(tmp_path, files) == []


@pytest.mark.parametrize("cell", ["x; y", "x: y", "x. y"])
def test_each_sentence_mark_alone_makes_a_replacement_unnameable(cell: str) -> None:
    assert cd._retired_row(["~~old~~", cell, "why"]) is None


def test_the_header_window_for_the_ended_status_is_the_first_twelve_lines(tmp_path: Path) -> None:
    late = "# N\n" + "\n" * 12 + "**Status:** Abandoned.\n\noldword here.\n"
    found = vocab(tmp_path, "Fine.\n", **{"Docs/late.md": late})
    assert "vocabulary" in {f.check for f in found if f.location.startswith("Docs/late.md")}


# ---- nested-instructions looks where the documents do not
@pytest.mark.parametrize(
    "where",
    ["Spikes/x/CLAUDE.md", ".temp/GEMINI.md", ".claude/CLAUDE.md", "vendor/AGENTS.md", "Docs/sub/CLAUDE.local.md"],
)
def test_an_instruction_file_is_found_in_folders_the_documents_walk_skips(tmp_path: Path, where: str) -> None:
    files = base_files()
    files[where] = "# not a document\n"
    found = [f for f in checks_of(tmp_path, files) if f.check == "nested-instructions"]
    assert [f.location for f in found] == [where]


@pytest.mark.parametrize(
    "where",
    [
        ".git/x/AGENTS.md",
        ".venv/lib/CLAUDE.md",
        "node_modules/p/AGENTS.md",
        ".worktrees/b/AGENTS.md",
        ".claude/worktrees/b/CLAUDE.md",
    ],
)
def test_other_checkouts_and_installed_packages_are_not_this_repositorys_instruction_files(
    tmp_path: Path, where: str
) -> None:
    files = base_files()
    files[where] = "# a copy\n"
    assert [f for f in checks_of(tmp_path, files) if f.check == "nested-instructions"] == []


def test_the_root_instruction_files_are_never_nested(tmp_path: Path) -> None:
    files = base_files()
    files.update(
        {"AGENTS.md": "# a\n", "CLAUDE.md": "@AGENTS.md\n", "GEMINI.md": "@AGENTS.md\n", "CLAUDE.local.md": "x\n"}
    )
    assert checks_of(tmp_path, files) == []


# ---- orphan is reachability
def test_two_documents_that_link_only_to_each_other_are_still_orphans(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/island/a.md"] = _doc(body="[b](b.md)\n")
    files["Docs/island/b.md"] = _doc(body="[a](a.md)\n")
    found = checks_of(tmp_path, files)
    assert [(f.check, f.location) for f in found] == [("orphan", "Docs/island/a.md"), ("orphan", "Docs/island/b.md")]


def test_a_chain_from_the_map_reaches_every_document_on_it(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/chain/a.md"] = _doc(body="[b](b.md)\n")
    files["Docs/chain/b.md"] = _doc(body="[c](c.md)\n")
    files["Docs/chain/c.md"] = _doc()
    files["Docs/README.md"] += "[a](chain/a.md)\n"
    assert checks_of(tmp_path, files) == []


def test_a_document_outside_the_governed_directories_is_part_of_the_map(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/extra.md"] = _doc()
    files["tools/NOTES.md"] = "# Notes\n\n[extra](../Docs/extra.md)\n"
    assert checks_of(tmp_path, files) == []


def test_a_session_files_links_do_not_wire_a_document_in(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/extra.md"] = _doc()
    files[f"Docs/journal/{TODAY}-session-01.md"] = "# S\n\n[extra](../extra.md)\n"
    assert [f.check for f in checks_of(tmp_path, files)] == ["orphan"]


def test_a_link_to_a_directory_does_not_reach_what_is_inside_it(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/sub/README.md"] = _doc()
    files["Docs/README.md"] += "[dir](sub/)\n"
    assert [(f.check, f.location) for f in checks_of(tmp_path, files)] == [("orphan", "Docs/sub/README.md")]


# ---- adr-refs
def test_a_back_link_of_the_wrong_kind_does_not_count(tmp_path: Path) -> None:
    files = adrs("**Superseded by:** [ADR-002](ADR-002-two.md)", "**Superseded by:** [ADR-001](ADR-001-first.md)")
    found = [f for f in checks_of(tmp_path, files) if f.check == "adr-refs"]
    assert sorted(f.location for f in found) == [
        "Docs/decisions/ADR-001-first.md:5",
        "Docs/decisions/ADR-002-two.md:5",
    ]


def test_several_links_on_one_relation_line_are_each_checked(tmp_path: Path) -> None:
    files = adrs(
        "**Extends:** [two](ADR-002-two.md) [three](ADR-003-three.md)", "**Extended by:** [one](ADR-001-first.md)"
    )
    files["Docs/decisions/ADR-003-three.md"] = _doc("Accepted")
    files["Docs/decisions/README.md"] += "| [3](ADR-003-three.md) | Three |\n"
    found = [f for f in checks_of(tmp_path, files) if f.check == "adr-refs"]
    assert len(found) == 1 and "ADR-003-three.md" in found[0].detail


def test_adrs_in_a_sub_directory_are_checked_too(tmp_path: Path) -> None:
    files = adrs()
    files["Docs/decisions/sub/ADR-005-five.md"] = _doc("Accepted", "**Extends:** [one](../ADR-001-first.md)\n")
    files["Docs/decisions/README.md"] += "| [5](sub/ADR-005-five.md) | Five |\n"
    found = [f for f in checks_of(tmp_path, files) if f.check == "adr-refs"]
    assert [f.location for f in found] == ["Docs/decisions/sub/ADR-005-five.md:5"]


@pytest.mark.parametrize(
    "line",
    [
        "**Superseded by**: [ADR-002](ADR-002-two.md)",
        "**superseded by:** [ADR-002](ADR-002-two.md)",
        "- **Superseded by:** [ADR-002](ADR-002-two.md)",
        "> - **Superseded by:** [ADR-002](ADR-002-two.md)",
        "**Status:** Superseded by [ADR-002](ADR-002-two.md)",
    ],
)
def test_the_relation_line_is_read_in_every_shape_and_the_status_form_counts(tmp_path: Path, line: str) -> None:
    files = adrs(line, "")
    found = [f for f in checks_of(tmp_path, files) if f.check == "adr-refs"]
    assert len(found) == 1 and "`Superseded by`" in found[0].detail, line
    both = adrs(line, "**Supersedes:** [ADR-001](ADR-001-first.md)")
    assert [f for f in checks_of(tmp_path / "both", both) if f.check == "adr-refs"] == []


def test_a_wide_adr_does_not_make_the_check_quadratic(tmp_path: Path) -> None:
    import time

    relations = "\n".join("**Extends:** [two](ADR-002-two.md)" for _ in range(2000))
    files = adrs(relations, "**Extended by:** [one](ADR-001-first.md)\n" + "filler line\n" * 5000)
    started = time.perf_counter()
    assert [f for f in checks_of(tmp_path, files) if f.check == "adr-refs"] == []
    assert time.perf_counter() - started < 30.0


# ---- the other configuration
def test_a_grandfathered_path_that_cannot_shrink_is_a_finding(tmp_path: Path) -> None:
    files = with_glossary(base_files())
    listed = '[docs]\nterms_grandfathered = ["Docs/notes.md"]\n'  # outside terms_dirs: dead
    files["Docs/notes.md"] = _doc()
    files["Docs/README.md"] += "[n](notes.md)\n"
    found = checks_of(tmp_path, files, framework=toml(extra=listed))
    assert [(f.check, f.location) for f in found] == [("terms", "Docs/notes.md")]
    assert "outside terms_dirs" in found[0].detail


def test_an_unreadable_grandfathered_file_is_not_called_missing(tmp_path: Path) -> None:
    files = with_glossary(base_files())
    root = write_repo(tmp_path, files, framework=toml(extra='[docs]\nterms_grandfathered = ["Docs/design/old.md"]\n'))
    (root / "Docs/design").mkdir(parents=True)
    (root / "Docs/design/old.md").write_bytes(b"\xff\xfe")
    found = [f for f in findings_of(root) if f.check == "terms"]
    assert found == []  # the corpus check reports it; terms must not also say it is gone


# ---- the ledger is read as a paragraph
def test_a_mechanised_by_paragraph_is_read_across_its_wrapped_lines() -> None:
    sample = (
        "### 1 · A\n\n**Because:** x\n**Mechanised by:** `links`, and\n`corpus` on the next line.\n\n"
        "### 2 · B\n\nplain\n"
    )
    parts = re.split(r"^### (\d+) · ", sample, flags=re.MULTILINE)
    found = {}
    for number, body in zip(parts[1::2], parts[2::2], strict=True):
        match = re.search(r"^\*\*Mechanised by:\*\* (.+?)(?:\n\n|\Z)", body, re.MULTILINE | re.DOTALL)
        if match:
            found[int(number)] = set(re.findall(r"`([a-z-]+)`", match.group(1)))
    assert found == {1: {"links", "corpus"}}


def test_table_rows_drops_the_separator_and_marks_the_header() -> None:
    rows = cd._table_rows([(1, "| a | b |"), (2, "| --- | :-: |"), (3, "| c | d |"), (4, "e | f")])
    assert rows == [(1, ["a", "b"], True), (3, ["c", "d"], False)]
    bare = cd._table_rows([(1, "| a | b |"), (2, "--- | ---"), (3, "| c | d |")])
    assert [header for _, _, header in bare] == [True, False]


def test_a_retired_cell_longer_than_a_name_is_refused_before_it_is_parsed() -> None:
    assert cd._retired_row(["~~" + "a" * 250 + "~~", "new", "why"]) is None
    assert cd._retired_row(["~~old~~", "n" * 250, "why"]) is None
    assert cd._retired_row(["~~" + "a" * 150 + "~~", "new", "why"]) is not None


# --------------------------------------------------------------------------- Copilot's review of part 2
def test_a_directory_the_instruction_walk_cannot_list_is_a_finding(tmp_path: Path, monkeypatch) -> None:
    write_repo(tmp_path, base_files())
    real_walk = cd.os.walk
    calls: list[str] = []

    def denying_walk(top, onerror=None, **kwargs):
        calls.append(str(top))
        # the documents' walk is the first call and the instruction walk the second: fail only the second, so the
        # finding can only have come from the instruction walk's own error handling
        if len(calls) == 2 and onerror is not None:
            onerror(PermissionError(13, "Permission denied", str(Path(top) / "Spikes" / "locked")))
        yield from real_walk(top, **kwargs)

    monkeypatch.setattr(cd.os, "walk", denying_walk)
    found = cd.run(cd.load_context(tmp_path))
    assert len(calls) == 2
    assert [(f.check, f.location) for f in found if f.check == "corpus"] == [("corpus", "Spikes/locked")]


@pytest.mark.parametrize("span", ["**_Plan_**", "**_Plan_:**", "**`Plan`**", "** Plan **", "**Plan:**"])
def test_underscore_emphasis_and_other_markup_inside_a_bold_term_are_stripped(tmp_path: Path, span: str) -> None:
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/s.md"] = spec(f"## Terms introduced\n\n- {span}\n")
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    assert checks_of(tmp_path, files) == []


def test_an_identifier_with_underscores_keeps_them_as_a_term() -> None:
    assert cd._term_text("**__init__**") == "__init__"
    assert cd._term_text("**hog_rendering**") == "hog_rendering"
    assert cd._term_text("**_Plan_**") == "Plan"
    assert cd._term_text("**_a_**") == "a"


@pytest.mark.parametrize(
    "second", ["| ~~Foo-Bar~~ | other | Same term, hyphen. |", "| ~~foo   bar~~ | other | Same term, spaces. |"]
)
def test_a_term_retired_twice_in_another_spelling_is_still_twice(tmp_path: Path, second: str) -> None:
    files = with_glossary(base_files(), GLOSSARY + "| ~~foo bar~~ | one | First. |\n" + second + "\n")
    found = checks_of(tmp_path, files)
    assert [f.check for f in found] == ["glossary-row"] and "retired twice" in found[0].detail


# ---- glossary-row: a live term has one row (#374)
_GATE_ROW = "| **Gate** (board) | A decision only the owner can make. |\n"


def _with_rows(*rows: str) -> str:
    """The test glossary with ``rows`` added to its table of live terms, below the last one."""
    assert GLOSSARY.count(_GATE_ROW) == 1
    return GLOSSARY.replace(_GATE_ROW, _GATE_ROW + "".join(f"{row}\n" for row in rows))


def _line_of(text: str, row: str, nth: int = 1) -> int:
    """The line number of the ``nth`` line of ``text`` that is exactly ``row``."""
    return [n for n, line in enumerate(text.split("\n"), 1) if line == row][nth - 1]


def _glossary_findings(tmp: Path, text: str) -> list[cd.Finding]:
    return checks_of(tmp, with_glossary(base_files(), text))


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("| **Finding** | One fault a review reports. |", "| **Finding** | What a check prints. |"),
        ("| **Finding** | One fault a review reports. |", "| **finding** | Another case. |"),
        ("| **Board Row** | One. |", "| **board-row** | A hyphen for the space. |"),
        ("| **Lane** (board) | One. |", "| **Lane** (Board) | The same sense. |"),
        ("| **Finding**, **Probe** | Two in a row. |", "| **Probe** | One of them again. |"),
        ("| **_Finding_:** | Marked up. |", "| **Finding** | Plain. |"),
    ],
)
def test_a_live_term_with_two_rows_is_a_finding_at_the_second(tmp_path: Path, first: str, second: str) -> None:
    text = _with_rows(first, "| **Between** | Another term. |", second)
    found = _glossary_findings(tmp_path, text)
    assert [(f.check, f.location) for f in found] == [("glossary-row", f"Docs/glossary.md:{_line_of(text, second)}")]
    assert f"line {_line_of(text, first)}" in found[0].detail, found[0].detail


def test_the_row_a_seeded_term_already_has_is_named(tmp_path: Path) -> None:
    """The fault as it happened: a design added a row for a term the glossary held further up."""
    text = _with_rows("| **Plan** | The tasks, again. |")
    (found,) = _glossary_findings(tmp_path, text)
    assert found.check == "glossary-row" and "'Plan'" in found.detail
    held = next(n for n, line in enumerate(text.split("\n"), 1) if line.startswith("| **Spec**, **Plan** |"))
    assert f"line {held}" in found.detail, found.detail


def test_three_rows_for_one_term_are_two_findings_naming_the_first(tmp_path: Path) -> None:
    row = "| **Finding** | Again. |"
    text = _with_rows(row, row, row)
    found = _glossary_findings(tmp_path, text)
    assert [f.location for f in found] == [f"Docs/glossary.md:{_line_of(text, row, n)}" for n in (2, 3)]
    assert all(f"line {_line_of(text, row)}" in f.detail for f in found)


@pytest.mark.parametrize(
    "rows",
    [
        ("| **Gate** (workflow) | A second sense, said in parentheses. |",),
        ("| **Gate** | The word with no sense given. |",),
        ("| **Finding** | One. |", "| **Findings** | A plural is another word to a check. |"),
        ("| **Finding**, **finding** | One row is one definition. |",),
        ("| **Finding** | One. |", "| ~~Finding~~ | Fault | Retired below is the retired table's business. |"),
        ("| Finding | Not bold, so not a term. |", "| Finding | Twice. |"),
    ],
)
def test_rows_that_are_not_one_term_twice_are_left_alone(tmp_path: Path, rows: tuple[str, ...]) -> None:
    assert _glossary_findings(tmp_path, _with_rows(*rows)) == []


def test_a_bold_header_row_in_each_of_two_tables_is_not_a_term(tmp_path: Path) -> None:
    table = "\n| **Term** | **Meaning** |\n| --- | --- |\n| **{}** | A term. |\n"
    text = "# Glossary\n\n**Status:** Living.\n" + table.format("One") + "\n## More\n" + table.format("Two")
    assert _glossary_findings(tmp_path, text) == []


def test_a_row_inside_a_fence_is_an_example_and_not_a_second_row(tmp_path: Path) -> None:
    text = _with_rows("| **Finding** | One. |") + "\n```markdown\n| **Finding** | How a row is written. |\n```\n"
    assert _glossary_findings(tmp_path, text) == []


@pytest.mark.parametrize(
    ("second", "twice"),
    [
        ("| **Lane** (board | A sense never closed is no sense: the bare term. |", False),
        ("| **Lane** ((board)) | Nested parentheses are not a sense either. |", False),
        ("| **Lane**   (  board  ) | Spaces around and inside the sense are not part of it. |", True),
        ("| **Lane** (board) (again) | The first parentheses are the sense. |", True),
        ("| **Lane** (board\\|x) | An escaped pipe stays in the cell, so this is another sense. |", False),
        ("> | **Lane** (board) | A row inside a block quote is a row. |", True),
        ("| **Lane** () | Empty parentheses give no sense. |", False),
    ],
)
def test_a_sense_written_oddly_is_read_one_way(tmp_path: Path, second: str, twice: bool) -> None:
    text = _with_rows("| **Lane** (board) | One. |", second)
    found = _glossary_findings(tmp_path, text)
    assert [f.check for f in found] == (["glossary-row"] if twice else []), found


def test_a_first_cell_with_a_thousand_terms_is_read_once_each(tmp_path: Path) -> None:
    cell = ", ".join(f"**T{n}** (" for n in range(1000))
    found = _glossary_findings(tmp_path, _with_rows(f"| {cell} | Many. |", "| **T999** | Again. |"))
    assert [f.check for f in found] == ["glossary-row"] and "'T999'" in found[0].detail


def test_a_repository_with_no_glossary_has_no_row_to_find_twice(tmp_path: Path) -> None:
    assert cd.check_glossary_row(cd.load_context(write_repo(tmp_path, base_files()))) == []


def test_a_terms_section_in_the_middle_of_a_document_is_accepted(tmp_path: Path) -> None:
    """By design: findings sections are appended to a spec after its terms (HogShade's rule: wherever it sits)."""
    files = with_glossary(base_files())
    files["Docs/superpowers/specs/s.md"] = spec("## Terms introduced\n\nNone.\n\n## What the build found\n\nText.\n")
    files["Docs/README.md"] += "[s](superpowers/specs/s.md)\n"
    assert checks_of(tmp_path, files) == []


# --------------------------------------------------------------------------- journal: the two file-name forms
NEW_FORM = "Docs/journal/2026-10/2026-10-11-ada-lovelace-0930.md"


@pytest.mark.parametrize(
    ("name", "form"),
    [
        ("2026-10-11-session-01.md", "old"),
        ("2026-10-11-ada-0930.md", "new"),
        ("2026-10-11-HogJonny-AMZN-2359.md", "new"),
        ("2026-10-11-a-0000.md", "new"),
        ("2026-10-11-session-0101.md", "new"),  # a login that happens to be 'session'
        ("2026-10-11-" + "a" * 39 + "-0930.md", "new"),
        ("2026-10-11-" + "a" * 40 + "-0930.md", None),
        ("2026-10-11-ada-2460.md", None),
        ("2026-10-11-ada-2400.md", None),
        ("2026-10-11-ada-0960.md", None),
        ("2026-10-11-ada-930.md", None),
        ("2026-10-11-ada.md", None),
        ("2026-10-11--ada-0930.md", None),
        ("2026-10-11-ada--b-0930.md", None),
        ("2026-10-11-ada-b--0930.md", None),
        ("2026-10-11-a_b-0930.md", None),
        ("2026-10-11-session-1.md", None),
        ("2026-10-11-ada-0930.txt", None),
        ("notes.md", None),
    ],
)
def test_a_journal_file_name_is_the_old_form_the_new_form_or_neither(name: str, form: str | None) -> None:
    assert cd.journal_file_form(name) == form


def test_a_new_form_session_file_needs_no_row_no_status_and_no_link(tmp_path: Path) -> None:
    files = base_files()
    files[NEW_FORM] = "# Session, 2026-10-11\n\nWork.\n"
    assert findings_of(write_repo(tmp_path, files)) == []


def test_a_row_for_a_new_form_file_that_exists_is_allowed_and_for_one_that_does_not_is_found(tmp_path: Path) -> None:
    files = base_files()
    files[NEW_FORM] = "# Session\n"
    files["Docs/journal/README.md"] += "| 2026-10-11 | [Ada](2026-10/2026-10-11-ada-lovelace-0930.md) | x |\n"
    assert findings_of(write_repo(tmp_path / "ok", files)) == []

    def ghost(f: dict[str, str]) -> None:
        f["Docs/journal/README.md"] += "| 2026-10-11 | [Ada](2026-10-11-ada-lovelace-1030.md) | gone |\n"

    found = broken(tmp_path / "ghost", "journal-index", ghost, also=("links",))
    assert "2026-10-11-ada-lovelace-1030.md, which does not exist" in found[0].detail


def test_the_handoff_day_is_satisfied_by_a_new_form_file(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/handoffs/CURRENT.md"] = files["Docs/handoffs/CURRENT.md"].replace(TODAY, "2026-10-12")
    files["Docs/journal/2026-10/2026-10-12-ada-0900.md"] = "# S\n"
    assert findings_of(write_repo(tmp_path, files)) == []


def test_a_handoff_dated_after_the_newest_new_form_file_is_a_finding(tmp_path: Path) -> None:
    def later(f: dict[str, str]) -> None:
        f["Docs/handoffs/CURRENT.md"] = f["Docs/handoffs/CURRENT.md"].replace(TODAY, "2026-10-13")
        f["Docs/journal/2026-10/2026-10-12-ada-0900.md"] = "# S\n"

    found = broken(tmp_path, "journal-day", later)
    assert "newest journal file is 2026-10-12" in found[0].detail


@pytest.mark.parametrize(
    ("name", "detail"),
    [
        ("2026-10-12-ada-2460.md", "2460 is not a time"),
        ("2026-10-12-ada-0960.md", "0960 is not a time"),
        ("2026-10-12-ada.md", "YYYY-MM-DD-<login>-HHMM.md"),
        ("2026-10-12--ada-0930.md", "YYYY-MM-DD-<login>-HHMM.md"),
        ("2026-10-12-" + "a" * 40 + "-0930.md", "YYYY-MM-DD-<login>-HHMM.md"),
    ],
)
def test_a_dated_file_that_is_neither_form_is_a_finding_naming_both_forms(
    tmp_path: Path, name: str, detail: str
) -> None:
    def misnamed(f: dict[str, str]) -> None:
        f[f"Docs/journal/{name}"] = "# x\n"

    found = broken(tmp_path, "journal-index", misnamed, also=("status", "orphan"))
    assert detail in found[0].detail and "YYYY-MM-DD-session-NN.md" in found[0].detail


def test_a_new_form_file_naming_an_impossible_day_is_a_finding_and_never_the_newest(tmp_path: Path) -> None:
    def impossible(f: dict[str, str]) -> None:
        f["Docs/journal/2026-02/2026-02-30-ada-0930.md"] = "# x\n"
        f["Docs/handoffs/CURRENT.md"] = f["Docs/handoffs/CURRENT.md"].replace(TODAY, "2026-12-01")

    found = broken(tmp_path, "journal-day", impossible, also=("journal-index",))
    assert "newest journal file is 2026-10-11" in found[0].detail


# --------------------------------------------------------------------------- journal-author, and the derived page
ROSTER = (
    '[[people]]\nlogin = "ada"\nname = "Ada"\nrole = "owner"\n\n'
    '[[people]]\nlogin = "Bo-B"\nname = "Bo"\nrole = "contributor"\n'
)
AUTHORED = "Docs/journal/2026-10/2026-10-11-ada-0930.md"
GOOD_SESSION = """\
# Session, 2026-10-11

**Status:** Living (append-only within the session).
**Summary:** Decided the thing.

### A heading
**By:** @ada · **Agent:** Claude Code, Opus
**Said by:** @Bo-B

@bo-b: "a quote"

### A pairing
**By:** @ada, @bo-b · **Agent:** none

Prose.
"""


def author_findings(tmp: Path, session: str | None, *, roster: str = ROSTER, journal: str = "on", name: str = AUTHORED):
    files = base_files()
    if session is not None:
        files[name] = session
    write_repo(tmp, files, framework=toml(journal=journal, extra=roster))
    return [f for f in findings_of(tmp) if f.check == "journal-author"], findings_of(tmp)


def test_a_well_formed_new_form_file_passes_every_check(tmp_path: Path) -> None:
    ours, everything = author_findings(tmp_path, GOOD_SESSION)
    assert ours == [] and everything == []


def test_without_a_roster_journal_author_is_silent_whatever_the_file_says(tmp_path: Path) -> None:
    bad = GOOD_SESSION.replace("@ada, @bo-b", "@nobody").replace("**Summary:** Decided the thing.\n", "")
    ours, everything = author_findings(tmp_path, bad, roster="")
    assert ours == [] and everything == []


def test_with_the_journal_module_off_journal_author_is_silent(tmp_path: Path) -> None:
    ours, _ = author_findings(tmp_path, GOOD_SESSION.replace("@ada, @bo-b", "@nobody"), journal="off")
    assert ours == []


def test_an_old_form_file_is_never_checked_for_authorship(tmp_path: Path) -> None:
    files = base_files()
    files[f"Docs/journal/{TODAY}-session-01.md"] = '# S\n\n### Heading\nNo author at all, @nobody: "x"\n'
    write_repo(tmp_path, files, framework=toml(extra=ROSTER))
    assert [f for f in findings_of(tmp_path) if f.check == "journal-author"] == []


@pytest.mark.parametrize(
    ("session", "name", "detail"),
    [
        (GOOD_SESSION, "Docs/journal/2026-10/2026-10-11-zed-0930.md", "login 'zed' is not on the roster"),
        (GOOD_SESSION.replace("**Summary:** Decided the thing.\n", ""), AUTHORED, "no **Summary:** line"),
        (GOOD_SESSION.replace("Decided the thing.", ""), AUTHORED, "**Summary:** is empty"),
        (GOOD_SESSION.replace("Decided the thing.", "x" * 201), AUTHORED, "longer than 200 characters"),
        (
            GOOD_SESSION.replace("### A heading\n", "### A heading\n\nA line before the By line.\n"),
            AUTHORED,
            "entry 'A heading' has no **By:**",
        ),
        (
            GOOD_SESSION.replace("**By:** @ada · **Agent:** Claude Code, Opus", "**By:** @ada ·"),
            AUTHORED,
            "entry 'A heading': its **By:** line has a · with no **Agent:** text after it",
        ),
        (
            GOOD_SESSION.replace("**Agent:** Claude Code, Opus", "**Agent:**"),
            AUTHORED,
            "entry 'A heading': its **By:** line has a · with no **Agent:** text after it",
        ),
        (
            GOOD_SESSION.replace("**By:** @ada · **Agent:** Claude Code, Opus", "**By:** @ada · Claude Code"),
            AUTHORED,
            "entry 'A heading': its **By:** line has a · with no **Agent:** text after it",
        ),
        (
            GOOD_SESSION.replace("**By:** @ada · **Agent:** Claude Code, Opus", "**By:** ada and Bo"),
            AUTHORED,
            "entry 'A heading': its **By:** line's logins are not @login[, @login]",
        ),
        (
            GOOD_SESSION.replace("**By:** @ada · **Agent:** Claude Code, Opus", "**By:** @ada **Agent:** x"),
            AUTHORED,
            "entry 'A heading': its **By:** line has **Agent:** with no · before it",
        ),
        (
            GOOD_SESSION.replace("**By:** @ada · **Agent:** Claude Code, Opus", "**By:** @ada • **Agent:** x"),
            AUTHORED,
            "entry 'A heading': its **By:** line has **Agent:** with no · before it",
        ),
        (
            GOOD_SESSION.replace("**By:** @ada · **Agent:** Claude Code, Opus", "**By:** @ada " + "x" * cd._LINE_MAX),
            AUTHORED,
            f"entry 'A heading': its **By:** line is longer than {cd._LINE_MAX} characters",
        ),
        (GOOD_SESSION.replace("**By:** @ada ·", "**By:** @zed ·"), AUTHORED, "entry 'A heading': '@zed' is not on"),
        (GOOD_SESSION.replace("@ada, @bo-b", "@ada, @zed"), AUTHORED, "entry 'A pairing': '@zed' is not on"),
        (GOOD_SESSION.replace("**Said by:** @Bo-B", "**Said by:** @zed"), AUTHORED, "'@zed' is not on the roster"),
        (GOOD_SESSION.replace('@bo-b: "a quote"', '@zed: "a quote"'), AUTHORED, "'@zed:' tags a quote"),
        (GOOD_SESSION.replace('@bo-b: "a quote"', '- @zed: "a quote"'), AUTHORED, "'@zed:' tags a quote"),
        (GOOD_SESSION.replace("### A pairing", "## A pairing"), AUTHORED, "'## A pairing' is not an entry heading"),
        (GOOD_SESSION.replace("### A pairing", "  ## A pairing ##"), AUTHORED, "'## A pairing' is not an entry"),
        (GOOD_SESSION.replace("### A pairing", "##"), AUTHORED, "'##' is not an entry heading"),  # an empty heading
        (GOOD_SESSION.replace("### A pairing", "   ##  "), AUTHORED, "'##' is not an entry heading"),
        (GOOD_SESSION.replace("### A pairing", " ## ##"), AUTHORED, "'##' is not an entry heading"),
    ],
)
def test_each_journal_author_finding_fires_alone(tmp_path: Path, session: str, name: str, detail: str) -> None:
    files = base_files()
    files[name] = session
    write_repo(tmp_path, files, framework=toml(extra=ROSTER))
    found = findings_of(tmp_path)
    assert {f.check for f in found} == {"journal-author"}, [str(f) for f in found]
    assert any(detail in f.detail for f in found), [str(f) for f in found]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("**By:** @ada · **Agent:** Claude Code, Opus", "**By:** @ada"),  # a person wrote it alone (issue 479)
        ("**By:** @ada, @bo-b · **Agent:** none", "**By:** @ada, @bo-b"),  # a pairing, no agent
        ("**By:** @ada · **Agent:** Claude Code, Opus", "**By:** @ada  "),  # trailing blanks
    ],
)
def test_a_by_line_with_no_agent_part_is_clean_and_read(tmp_path: Path, old: str, new: str) -> None:
    session = GOOD_SESSION.replace(old, new)
    assert new in session
    ours, _ = author_findings(tmp_path, session)
    assert ours == []
    assert all(entry.by == "read" and entry.logins for entry in cd.journal_entries(session))


def test_a_login_is_compared_ignoring_case_and_a_file_may_have_no_entries(tmp_path: Path) -> None:
    session = GOOD_SESSION.replace("@bo-b", "@BO-B").replace("**By:** @ada", "**By:** @ADA")
    ours, _ = author_findings(tmp_path / "case", session, name="Docs/journal/2026-10/2026-10-11-ADA-0930.md")
    assert ours == []
    header_only = "# Session\n\n**Status:** Living.\n**Summary:** It crossed midnight.\n**Preceded by:** [x](a.md).\n"
    ours, _ = author_findings(tmp_path / "bare", header_only)
    assert ours == []


@pytest.mark.parametrize(
    ("session", "name"),
    [
        (GOOD_SESSION, "Docs/journal/2026-10/2026-10-11-zed-0930.md"),  # the file name's login
        (GOOD_SESSION.replace("**By:** @ada ·", "**By:** @zed ·"), AUTHORED),  # an entry's login
    ],
)
def test_a_login_not_on_the_roster_names_roster_join(tmp_path: Path, session: str, name: str) -> None:
    ours, _ = author_findings(tmp_path, session, name=name)
    (finding,) = [f for f in ours if "is not on the roster" in f.detail]
    assert "uv run python tools/roster_join.py" in finding.detail


def test_a_login_in_a_code_fence_or_an_at_sign_in_prose_is_not_read(tmp_path: Path) -> None:
    fence = "\n```\n### Not an entry\n## Nor this\n@zed: nope\n```\n"
    session = GOOD_SESSION + fence + "\nSee @types/node: and @param: here.\n"
    ours, _ = author_findings(tmp_path, session)
    assert ours == []


def test_a_file_whose_entries_are_all_under_a_level_two_heading_is_a_finding(tmp_path: Path) -> None:
    """#180 and #181 each wrote an entry under ``##``: with no ``###`` entry the file has no entry to check at all, and
    the gate passed it. A ``####`` inside an entry is the entry's own section, and is not one."""
    header = "# Session\n\n**Status:** Living.\n**Summary:** One thing.\n\n"
    ours, _ = author_findings(tmp_path / "two", header + "## An entry\nNo author line, @zed named.\n")
    assert [f.detail for f in ours] == ["'## An entry' is not an entry heading: an entry is a ### heading"]
    ours, _ = author_findings(tmp_path / "empty", header + "##\nNo author line, @zed named.\n")
    assert [f.detail for f in ours] == ["'##' is not an entry heading: an entry is a ### heading"]
    not_headings = header + "    ##\n\n##x\n"  # four spaces is a code block; no space after the marks is text
    ours, _ = author_findings(tmp_path / "text", not_headings)
    assert ours == []
    deeper = GOOD_SESSION.replace("Prose.\n", "Prose.\n\n#### A part of the entry\n\nMore.\n")
    ours, _ = author_findings(tmp_path / "four", deeper)
    assert ours == []


def test_the_derived_index_page_is_not_read_by_the_docs_check(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/journal/INDEX.md"] = "# Journal\n\nno status header, and [gone](missing.md) and nothing links here\n"
    write_repo(tmp_path, files, framework=toml(extra=ROSTER))
    assert findings_of(tmp_path) == []
    assert "Docs/journal/INDEX.md" not in cd.load_context(tmp_path).files


def test_only_that_one_path_is_skipped(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/journal/OTHER.md"] = "# x\n"
    files["Docs/INDEX.md"] = "# x\n"
    write_repo(tmp_path, files)
    checks = {f.check for f in findings_of(tmp_path)}
    assert checks == {"status", "orphan"}


# --------------------------------------------------------------------------- journal-author: from the deliberate review
def _author_problems(session: str) -> list[str]:
    return cd._journal_author_findings(AUTHORED, session, frozenset({"ada", "bo-b"}))


@pytest.mark.parametrize(
    "hostile",
    [
        "### a" + " " * 100_000 + "x\n**By:** @ada · **Agent:** x\n",
        "### A\n**By:**" + " " * 100_000 + "\n",
        "### A\n**By:** @ada" + " · " * 50_000 + "\n",
        "**Summary:**" + " " * 100_000 + "\n### A\n**By:** @ada · **Agent:** x\n",
        "### A\n**By:** @ada · **Agent:** x\n**Said by:**" + " @ada" * 50_000 + "\n",
    ],
)
def test_a_whitespace_heavy_line_cannot_stall_the_check(hostile: str) -> None:
    import time

    # #344: 100,000 where it was 4,000, and 30 s where it was 2: a quadratic reading takes minutes here and this
    # one a fraction of a second, so a loaded machine cannot fail it and a regression cannot pass it
    started = time.perf_counter()
    _author_problems("**Summary:** s\n" + hostile)
    assert time.perf_counter() - started < 30.0


def test_the_entry_scan_is_linear_in_the_number_of_entries() -> None:
    import time

    session = "**Summary:** s\n" + "### A\n**By:** @ada · **Agent:** x\n\nProse.\n" * 60_000
    started = time.perf_counter()
    assert _author_problems(session) == []
    assert time.perf_counter() - started < 60.0  # #344: ten times the entries, thirty times the bound


def test_a_summary_of_exactly_two_hundred_characters_passes_and_two_hundred_and_one_does_not() -> None:
    assert _author_problems("**Summary:** " + "x" * 200 + "\n") == []
    assert any("longer than 200" in p for p in _author_problems("**Summary:** " + "x" * 201 + "\n"))


def test_an_entry_ends_at_a_heading_of_a_higher_level() -> None:
    session = "**Summary:** s\n### One\n\n## A section\n**By:** @ada · **Agent:** x\n"
    assert any("entry 'One' has no **By:**" in p for p in _author_problems(session))


def test_text_after_the_logins_in_a_by_line_is_a_finding() -> None:
    session = "**Summary:** s\n### One\n**By:** @ada and @bo-b · **Agent:** x\n"
    assert any("entry 'One': its **By:** line's logins are not" in p for p in _author_problems(session))


def test_a_summary_after_the_first_entry_does_not_count() -> None:
    session = "### One\n**By:** @ada · **Agent:** x\n**Summary:** too late\n"
    assert any("no **Summary:** line" in p for p in _author_problems(session))


def test_an_entry_heading_indented_up_to_three_spaces_is_an_entry_and_four_is_code() -> None:
    assert any("entry 'One'" in p for p in _author_problems("**Summary:** s\n   ### One\nNo by line.\n"))
    assert _author_problems("**Summary:** s\n    ### One\nNo by line.\n") == []


def test_the_derived_page_skipped_is_the_one_in_the_configured_journal_directory(tmp_path: Path) -> None:
    files = base_files()
    files["Notes/log/INDEX.md"] = "# no status\n"
    files["Docs/journal/INDEX.md"] = "# no status either\n"
    write_repo(tmp_path, files, framework=toml(extra='[docs]\njournal_dir = "Notes/log"\n'))
    seen = cd.load_context(tmp_path).files
    assert "Notes/log/INDEX.md" not in seen and "Docs/journal/INDEX.md" in seen


@pytest.mark.parametrize(
    "name",
    ["2026-10-11-ada-٠٩٣٠.md", "2026-10-11-ada-0930.md\n", "2026-10-11-session-0١.md"],
)
def test_a_journal_file_name_takes_ascii_digits_and_nothing_after_the_extension(name: str) -> None:
    assert cd.journal_file_form(name) is None


def test_a_tab_after_the_hashes_makes_an_entry_heading_too() -> None:
    assert any("entry 'One'" in p for p in _author_problems("**Summary:** s\n###\tOne\nNo by line.\n"))
    assert _author_problems("**Summary:** s\n###\tOne\n**By:** @ada · **Agent:** x\n") == []


@pytest.mark.parametrize("heading", ["###", "   ###", "###  ", "###\t"])
def test_a_level_three_heading_with_no_title_is_an_entry_heading_too(heading: str) -> None:
    below = f"**Building:** above\n{heading}\n**Done means:** below\n"
    assert cd.session_intent(below).lines == (("Building", "above"),)
    assert cd.session_summary(f"{heading}\n**Summary:** too late\n") is None
    assert any("has no **By:**" in p for p in _author_problems(f"**Summary:** s\n{heading}\nNo by line.\n"))
    assert cd.entry_headers(f"{heading}\n**By:** @ada · **Agent:** x\n") == [[(2, "**By:** @ada · **Agent:** x")]]


@pytest.mark.parametrize("line", ["####", "###x", "###-", "    ###"])
def test_more_hashes_a_word_against_them_or_a_code_indent_is_not_an_entry_heading(line: str) -> None:
    assert cd.session_intent(f"{line}\n**Building:** b\n").lines == (("Building", "b"),)


def test_every_login_in_a_long_said_by_line_is_read() -> None:
    session = "**Summary:** s\n### One\n**By:** @ada · **Agent:** x\n**Said by:** @ada," + " " * 1500 + "@zed\n"
    assert any("'@zed' is not on the roster" in p for p in _author_problems(session))


def test_a_quote_tag_after_a_very_long_indent_is_still_read() -> None:
    assert any("'@zed:' tags a quote" in p for p in _author_problems("**Summary:** s\n" + " " * 1500 + "@zed: hi\n"))


def _best_times(run_small: Callable[[], object], run_large: Callable[[], object], runs: int = 5) -> tuple[float, float]:
    """The fastest of ``runs`` timings of each, taken alternately: a shared runner that stalls once (issue #120, a 4x
    input once took 10x on Windows) stalls one sample, and the best of several alternating samples is the work."""
    import time

    best = [float("inf"), float("inf")]
    for _ in range(runs):
        for slot, run in enumerate((run_small, run_large)):
            started = time.perf_counter()
            run()
            best[slot] = min(best[slot], time.perf_counter() - started)
    return best[0], best[1]


#: How many times the growth measure is taken before work is said to grow faster than its input.
GROWTH_ATTEMPTS = 3


def _within_growth_limit(small: float, large: float) -> bool:
    """Whether ``large`` seconds, for four times the input of ``small``, is under the limit: eight times, and
    0.05s that a very short run is allowed for the clock. Linear work reads four and quadratic sixteen."""
    return large < 8 * small + 0.05


def _grows_in_proportion(
    run_small: Callable[[], object], run_large: Callable[[], object], runs: int = 5
) -> tuple[bool, str]:
    """Whether ``run_large``, on four times the input, takes about four times as long and not sixteen; and what was
    measured. The measure is taken up to ``GROWTH_ATTEMPTS`` times and one that fits is enough.

    One measure is not enough on a busy machine. With more processes than cores, the long run's best sample is
    held back more often than the short run's, and the ratio rises: on 2026-12-08, 48 processes on 24 cores
    failed 8 of 144 single measures of a scan whose ratio alone is 4.2 (the worst read 30). The limit itself
    has its own test below, on numbers, and a timed control."""
    said = []
    for _ in range(GROWTH_ATTEMPTS):
        small, large = _best_times(run_small, run_large, runs)
        said.append(f"{small:.3f}s and {large:.3f}s")
        if _within_growth_limit(small, large):
            return True, said[-1]
    return False, "; ".join(said)


def _sessions(entries: int) -> str:
    return "**Summary:** s\n" + "### A\n**By:** @ada · **Agent:** x\n\nProse.\n" * entries


def test_the_entry_scan_grows_in_proportion_to_the_number_of_entries() -> None:
    small_text, large_text = _sessions(4000), _sessions(16000)
    assert _author_problems(small_text) == [] and _author_problems(large_text) == []
    # four times the entries: about four times the time; quadratic growth would be sixteen
    fits, said = _grows_in_proportion(lambda: _author_problems(small_text), lambda: _author_problems(large_text))
    assert fits, f"for 4,000 and 16,000 entries, each attempt: {said}"


def test_the_growth_limit_passes_four_times_and_fails_sixteen() -> None:
    """The limit on numbers, so that no clock is in it: four times the input taking four times as long is within
    it, and sixteen times as long is not, for a short run and for a long one."""
    for small in (0.1, 1.0, 10.0):
        assert _within_growth_limit(small, 4.2 * small), small
        assert not _within_growth_limit(small, 16 * small), small
    assert _within_growth_limit(0.001, 0.05)  # a run too short to time: the 0.05s allowance is what passes it


def test_the_growth_measure_fails_work_that_grows_with_the_square() -> None:
    """The timed control: the measure, with its attempts, fails a scan whose work grows with the square of its
    input.

    The large input is eight times the small and not four, so the work is sixty-four times and not sixteen. A
    control passes when no attempt fits, so each further attempt is a further chance for one slow small sample
    to make it fail: at 800 and 3,200 the limit's 0.05s left it 1.6 times to spare, and it failed once in the
    gate on 2026-12-08. At 400 and 3,200 the small run has to read seven times its time for that."""

    def quadratic(n: int) -> int:
        return sum(1 for _ in range(n) for _ in range(n))

    fits, said = _grows_in_proportion(lambda: quadratic(400), lambda: quadratic(3200), runs=3)
    assert not fits, f"for 400 and 3,200: {said}: the limit would pass it"


# --------------------------------------------------------------------------- ADR ids and adr-duplicate (dated ADRs)
def _dated_adr_corpus(files: dict[str, str], name: str, *, index: bool = True) -> None:
    """A dated ADR beside ``ADR-001``; indexed unless told not to (an unindexed one is ``adr-index``'s)."""
    files[f"Docs/decisions/{name}"] = _doc("Accepted")
    if index:
        files["Docs/decisions/README.md"] += f"| [{name}]({name}) | Dated |\n"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("ADR-005-x.md", cd.AdrId("number", number=5)),
        ("adr-5-y.md", cd.AdrId("number", number=5)),
        ("ADR-2026-10-29-records-for-a-team.md", cd.AdrId("dated", day="2026-10-29", slug="records-for-a-team")),
        ("ADR-2026-10-29-Mixed-Case.md", cd.AdrId("dated", day="2026-10-29", slug="mixed-case")),
        ("ADR-2026-02-30-x.md", cd.AdrId("dated", day="2026-02-30", slug="x")),  # the day is judged by the check
        ("ADR-2026-10-29.md", cd.AdrId("dated", day="2026-10-29", slug="")),  # dated by shape; no slug is the check's
        ("ADR-2026-10-29-.md", cd.AdrId("dated", day="2026-10-29", slug="")),
        ("notes.md", None),
        ("ADR-.md", None),
    ],
)
def test_an_adr_id_is_read_from_either_name_form(name: str, expected: cd.AdrId | None) -> None:
    assert cd.adr_id(name) == expected


def test_an_adr_id_keeps_the_slug_as_written_and_ignores_it_for_equality() -> None:
    mixed, lower = cd.adr_id("ADR-2026-10-29-Mixed-Case.md"), cd.adr_id("ADR-2026-10-29-mixed-case.md")
    assert mixed == lower and hash(mixed) == hash(lower)
    assert mixed is not None and mixed.raw_slug == "Mixed-Case"
    assert cd.adr_id("ADR-005-x.md") != cd.adr_id("ADR-2026-10-29-x.md")


def test_a_dated_adr_is_indexed_and_related_like_a_numbered_one(tmp_path: Path) -> None:
    files = base_files()
    name = "ADR-2026-10-29-records-for-a-team.md"
    files["Docs/decisions/ADR-001-first.md"] = _doc("Accepted", f"**Extended by:** [new]({name})\n")
    files[f"Docs/decisions/{name}"] = _doc("Accepted", "**Extends:** [one](ADR-001-first.md)\n")
    files["Docs/decisions/README.md"] += f"| [{name}]({name}) | Dated |\n"
    assert findings_of(write_repo(tmp_path, files)) == []


def test_two_numbered_adrs_with_one_number_are_a_finding_on_both(tmp_path: Path) -> None:
    def mutate(files: dict[str, str]) -> None:
        files["Docs/decisions/ADR-1-other.md"] = _doc("Accepted")  # ADR-001 and ADR-1 are one id
        files["Docs/decisions/README.md"] += "| [1b](ADR-1-other.md) | Other |\n"

    found = broken(tmp_path, "adr-duplicate", mutate)
    assert {f.location for f in found} == {"Docs/decisions/ADR-001-first.md", "Docs/decisions/ADR-1-other.md"}
    assert all("ADR number 1" in f.detail and "ADR-001 and ADR-1 are one number" in f.detail for f in found), [
        str(f) for f in found
    ]


def test_two_dated_adrs_with_one_date_and_slug_anywhere_below_the_index_are_a_finding(tmp_path: Path) -> None:
    """The second file sits in a sub-directory: a case-insensitive disk cannot hold two names that differ only in case,
    so the case-only pair is proved on a hand-built corpus in the next test, not on disk."""

    def mutate(files: dict[str, str]) -> None:
        _dated_adr_corpus(files, "ADR-2026-10-29-x.md")
        files["Docs/decisions/old/ADR-2026-10-29-x.md"] = _doc("Accepted")
        files["Docs/decisions/README.md"] += "| [old](old/ADR-2026-10-29-x.md) | Old |\n"

    found = broken(tmp_path, "adr-duplicate", mutate)
    assert len(found) == 2 and all("2026-10-29-x" in f.detail for f in found), [str(f) for f in found]


def test_two_dated_adrs_differing_only_in_case_are_one_id_on_a_hand_built_corpus(tmp_path: Path) -> None:
    """No disk: a Context with both names, which Windows and macOS could not hold side by side."""
    files = ("Docs/decisions/ADR-2026-10-29-X.md", "Docs/decisions/ADR-2026-10-29-x.md", "Docs/decisions/README.md")
    ctx = cd.Context(tmp_path, fc.DocsConfig(), 150, {}, files, {rel: _doc("Accepted") for rel in files})
    found = cd.check_adr_duplicate(ctx)
    duplicates = [f for f in found if "shares" in f.detail]
    assert {f.location for f in duplicates} == set(files[:2]), [str(f) for f in found]
    assert all("without regard to case" in f.detail for f in duplicates)
    assert [f.location for f in found if "is not lowercase" in f.detail] == [files[0]]  # the upper-case slug, too


def test_a_dated_name_with_no_slug_is_a_finding_not_a_numbered_adr(tmp_path: Path) -> None:
    found = broken(tmp_path, "adr-duplicate", lambda files: _dated_adr_corpus(files, "ADR-2026-10-29.md"))
    assert len(found) == 1 and "no slug" in found[0].detail, [str(f) for f in found]


def test_a_dated_adr_whose_day_is_not_real_is_a_finding(tmp_path: Path) -> None:
    found = broken(tmp_path, "adr-duplicate", lambda files: _dated_adr_corpus(files, "ADR-2026-02-30-x.md"))
    assert len(found) == 1 and "2026-02-30" in found[0].detail and "day" in found[0].detail


@pytest.mark.parametrize("name", ["ADR-2026-10-29-Bad_Slug.md", "ADR-2026-10-29-a--b.md", "ADR-2026-10-29-Mixed.md"])
def test_a_dated_adr_whose_slug_breaks_the_rule_is_a_finding(tmp_path: Path, name: str) -> None:
    found = broken(tmp_path, "adr-duplicate", lambda files: _dated_adr_corpus(files, name))
    assert len(found) == 1 and "slug" in found[0].detail, [str(f) for f in found]


def test_a_numbered_adr_is_never_held_to_the_slug_rule(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/decisions/ADR-002-Has_Caps.md"] = _doc("Accepted")
    files["Docs/decisions/README.md"] += "| [2](ADR-002-Has_Caps.md) | Two |\n"
    assert findings_of(write_repo(tmp_path, files)) == []


# --------------------------------------------------------------------------- status-copy
def _with_line(line: str, *, extra: dict[str, str] | None = None, into: str = "Docs/README.md") -> dict[str, str]:
    """The base corpus with ``line`` appended to a document, and any extra files (the targets a line points at)."""
    files = base_files()
    files[into] += line + "\n"
    files.update(extra or {})
    return files


def _copies(tmp: Path, files: dict[str, str]) -> list[cd.Finding]:
    found = findings_of(write_repo(tmp, files))
    assert {f.check for f in found} <= {"status-copy"}, [str(f) for f in found]
    return found


TWO = {"Docs/standards/two.md": _doc("Accepted")}


def test_a_status_after_a_link_that_differs_from_the_documents_own_is_a_finding(tmp_path: Path) -> None:
    found = _copies(tmp_path, _with_line("Next: [the spec](standards/one.md) (Proposed)"))
    assert len(found) == 1 and found[0].check == "status-copy"
    assert found[0].location.startswith("Docs/README.md:")
    assert "says Proposed beside Docs/standards/one.md, whose status is Accepted" in found[0].detail


def test_the_finding_names_the_line_it_is_on(tmp_path: Path) -> None:
    files = _with_line("Next: [the spec](standards/one.md) (Proposed)")
    line = files["Docs/README.md"].split("\n").index("Next: [the spec](standards/one.md) (Proposed)") + 1
    assert [f.location for f in _copies(tmp_path, files)] == [f"Docs/README.md:{line}"]


@pytest.mark.parametrize(
    "line",
    [
        "Next: [the spec](standards/one.md) (Accepted)",
        "Next: [the spec](standards/one.md) (Accepted 2026-10-22)",
        "Next: [the spec](standards/one.md) (was Proposed)",
        "Next: [the spec](standards/one.md) (Proposed then Accepted)",
        "Next: [the spec](standards/one.md) (Accepted, was Proposed)",
        "Next: [the spec](standards/one.md) (Draft)",
        "Next: [the spec](standards/one.md) (accepted)",
        "Next: [the spec](standards/one.md) Proposed",
        "Next: [the spec](standards/one.md) - (Proposed)",
        "Next: [the spec](standards/one.md), the second (Proposed) draft",
        "Next: [the spec](standards/one.md) `(Proposed)`",
        "Next: [the spec](standards/one.md) (Acceptedish)",
    ],
)
def test_a_status_beside_a_link_that_is_not_a_disagreeing_copy_is_not_read(tmp_path: Path, line: str) -> None:
    assert _copies(tmp_path, _with_line(line)) == []


def test_a_date_after_the_word_is_part_of_the_copy(tmp_path: Path) -> None:
    found = _copies(tmp_path, _with_line("Next: [the spec](standards/one.md) (Proposed 2026-10-22)"))
    assert len(found) == 1 and "says Proposed" in found[0].detail


def test_text_after_the_word_is_ignored_unless_it_names_a_second_status(tmp_path: Path) -> None:
    assert len(_copies(tmp_path, _with_line("[a](standards/one.md) (Proposed, the owner's merge accepts it)"))) == 1
    assert _copies(tmp_path, _with_line("[a](standards/one.md) (Proposed, then Living)")) == []


def test_a_fragment_on_the_target_is_not_part_of_the_path(tmp_path: Path) -> None:
    found = _copies(tmp_path, _with_line("[the spec](standards/one.md#top) (Proposed)"))
    assert len(found) == 1 and "Docs/standards/one.md," in found[0].detail


def test_the_line_that_began_this_work_is_a_finding_by_its_text(tmp_path: Path) -> None:
    line = "increment 2 (Proposed): [spec](standards/one.md) and [plan](standards/two.md)"
    found = _copies(tmp_path, _with_line(line, extra=TWO))
    assert len(found) == 1 and "says Proposed beside Docs/standards/one.md" in found[0].detail


def test_a_status_before_a_link_reads_the_first_link_only(tmp_path: Path) -> None:
    first_agrees = "increment (Accepted): [a](standards/one.md) and [b](standards/two.md)"
    second_disagrees = {"Docs/standards/two.md": _doc("Living")}
    assert _copies(tmp_path, _with_line(first_agrees, extra=second_disagrees)) == []


def test_a_status_before_a_link_that_agrees_is_not_a_finding(tmp_path: Path) -> None:
    assert _copies(tmp_path, _with_line("increment (Accepted): [a](standards/one.md)")) == []


def test_a_status_before_a_link_needs_only_whitespace_between(tmp_path: Path) -> None:
    assert _copies(tmp_path, _with_line("increment (Proposed): see [a](standards/one.md)")) == []
    assert len(_copies(tmp_path, _with_line("increment (Proposed):   [a](standards/one.md)"))) == 1


def _index_row(cell: str, *, extra_link: str = "") -> dict[str, str]:
    files = base_files()
    files["Docs/decisions/README.md"] = files["Docs/decisions/README.md"].replace(
        "| [1](ADR-001-first.md) | One |", f"| [1](ADR-001-first.md){extra_link} | One | {cell} |"
    )
    return files


@pytest.mark.parametrize(
    "cell", ["Proposed", "**Proposed**", "_Proposed_", "Proposed 2026-10-22", "**Proposed** 2026-10-22"]
)
def test_a_status_cell_beside_one_governed_link_that_differs_is_a_finding(tmp_path: Path, cell: str) -> None:
    found = _copies(tmp_path, _index_row(cell))
    assert len(found) == 1 and found[0].location.startswith("Docs/decisions/README.md:")
    assert "says Proposed beside Docs/decisions/ADR-001-first.md, whose status is Accepted" in found[0].detail


@pytest.mark.parametrize(
    "cell", ["Accepted", "**Accepted**", "Accepted 2026-10-22", "Proposed in 2026", "Draft", "was Proposed"]
)
def test_a_status_cell_that_agrees_or_is_not_exactly_a_status_is_not_read(tmp_path: Path, cell: str) -> None:
    assert _copies(tmp_path, _index_row(cell)) == []


def test_a_row_with_two_governed_links_is_skipped(tmp_path: Path) -> None:
    files = _index_row("Proposed", extra_link=" and [two](../standards/one.md)")
    assert _copies(tmp_path, files) == []


def test_a_row_with_two_links_to_one_document_is_still_one_link(tmp_path: Path) -> None:
    assert len(_copies(tmp_path, _index_row("Proposed", extra_link=" [again](ADR-001-first.md)"))) == 1


def test_a_status_cell_in_a_row_with_no_governed_link_is_not_read(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/README.md"] += "| [outside](../README.md) | Proposed |\n| plain | Proposed |\n"
    assert _copies(tmp_path, files) == []


@pytest.mark.parametrize(
    "fenced", ["```\n[a](standards/one.md) (Proposed)\n```", "~~~\n| [a](standards/one.md) | Proposed |\n~~~"]
)
def test_a_copy_inside_a_code_fence_is_not_read(tmp_path: Path, fenced: str) -> None:
    assert _copies(tmp_path, _with_line(fenced)) == []


def test_a_target_that_is_not_governed_has_no_status_to_copy(tmp_path: Path) -> None:
    files = _with_line("[readme](../README.md) (Proposed)")
    assert _copies(tmp_path, files) == []


def test_a_link_that_does_not_resolve_is_the_links_check_alone(tmp_path: Path) -> None:
    files = _with_line("[gone](standards/missing.md) (Proposed)")
    assert {f.check for f in findings_of(write_repo(tmp_path, files))} == {"links"}


def test_a_target_with_no_status_is_the_status_check_alone(tmp_path: Path) -> None:
    files = _with_line("[bare](standards/bare.md) (Proposed)", extra={"Docs/standards/bare.md": "# Bare\n\nText.\n"})
    files["Docs/README.md"] += "[bare](standards/bare.md)\n"
    assert {f.check for f in findings_of(write_repo(tmp_path, files))} == {"status"}


def test_every_file_inside_the_journal_directory_is_exempt(tmp_path: Path) -> None:
    files = _with_line("[the spec](../standards/one.md) (Proposed)", into="Docs/journal/README.md")
    assert _copies(tmp_path, files) == []


def test_a_copy_in_a_new_form_session_file_is_exempt_too(tmp_path: Path) -> None:
    session = "# S\n\n[the spec](../../standards/one.md) (Proposed)\n"
    files = base_files()
    files["Docs/journal/2026-10/2026-10-11-ada-0900.md"] = session
    assert _copies(tmp_path, files) == []


def test_a_copy_is_read_wherever_the_document_lives_outside_the_journal(tmp_path: Path) -> None:
    files = _with_line("", extra={"Docs/standards/two.md": _doc("Accepted", "[the spec](one.md) (Proposed)\n")})
    files["Docs/README.md"] += "[two](standards/two.md)\n"
    found = _copies(tmp_path, files)
    assert [f.location.split(":")[0] for f in found] == ["Docs/standards/two.md"]


def test_the_journal_directory_is_the_configured_one(tmp_path: Path) -> None:
    """The same copy fires with the default journal directory and is exempt once the configuration moves the journal."""
    copy = {"Docs/notes/two.md": _doc("Living", "[the spec](../standards/one.md) (Proposed)\n")}
    files = {**base_files(), **copy}
    files["Docs/README.md"] += "[two](notes/two.md)\n"

    def mine(root: Path) -> list[cd.Finding]:
        return [f for f in findings_of(root) if f.check == "status-copy"]

    assert len(mine(write_repo(tmp_path / "default", files))) == 1  # the positive control
    moved = write_repo(tmp_path / "moved", files, framework=toml(extra='[docs]\njournal_dir = "Docs/notes"\n'))
    assert mine(moved) == []


def test_a_per_login_handoff_is_not_read_for_status_copies_but_the_handoff_still_is(tmp_path: Path) -> None:
    """A per-login handoff is that login's view, written by that login alone: a lock by another login must not fail the
    gate on it (#82). The project's handoff, which any session writes, is still read."""
    stale = "[the spec](../../standards/one.md) (Proposed)\n"
    files = base_files()
    _with_ada(files)
    files[f"{PEOPLE}/ada.md"] += stale
    assert [f for f in findings_of(write_repo(tmp_path / "people", files)) if f.check == "status-copy"] == []
    files = base_files()
    files["Docs/handoffs/CURRENT.md"] += "[the spec](../standards/one.md) (Proposed)\n"
    found = [f for f in findings_of(write_repo(tmp_path / "handoff", files)) if f.check == "status-copy"]
    assert [f.location.split(":")[0] for f in found] == ["Docs/handoffs/CURRENT.md"]


def test_the_per_login_handoff_directory_is_the_configured_one(tmp_path: Path) -> None:
    """Moved by the configuration, the old folder is read again and the new one is not."""
    files = base_files()
    files["Docs/people/ada.md"] = _person(body="[the spec](../standards/one.md) (Proposed)\n")
    files["Docs/README.md"] += "[ada](people/ada.md)\n"

    def mine(root: Path) -> list[cd.Finding]:
        return [f for f in findings_of(root) if f.check == "status-copy"]

    assert len(mine(write_repo(tmp_path / "default", files))) == 1  # the positive control
    moved = write_repo(tmp_path / "moved", files, framework=toml(extra='[docs]\nhandoff_people_dir = "Docs/people"\n'))
    assert mine(moved) == []


def _scaling(build) -> tuple[float, float]:
    """Seconds to read ``build(n)`` for n and 4n, each the best of two runs, through the check alone."""
    import time

    def seconds(n: int) -> float:
        files = base_files()
        files["Docs/README.md"] += build(n) + "\n"
        ctx = cd.load_context(write_repo(Path(tempfile.mkdtemp()), files))
        best = float("inf")
        for _ in range(2):
            started = time.perf_counter()
            cd.check_status_copy(ctx)
            best = min(best, time.perf_counter() - started)
        return best

    return seconds(1000), seconds(4000)


@pytest.mark.parametrize(
    "build",
    [
        lambda n: "](" * n,
        lambda n: "](" + " " * (10 * n) + "x",
        lambda n: "(Proposed): [" * n,
        lambda n: "(Proposed " * n,
        lambda n: "[x](standards/one.md) " * n,
        lambda n: "| [x](standards/one.md) |" + " Proposed |" * n,
        lambda n: "| [x](standards/one.md) | Proposed" + " " * (10 * n) + "x |",
        lambda n: "| [x](standards/one.md) | " + "*_ " * (5 * n) + "Proposed" + "*_ " * (5 * n) + "x |",
        lambda n: "[" * n + "a",
        lambda n: "[a" * n,
    ],
    ids=[
        "destinations",
        "spaces-in-a-destination",
        "status-before-brackets",
        "open-statuses",
        "many-links",
        "table-cells",
        "a-padded-status-cell",
        "a-status-cell-padded-with-markup",
        "opening-brackets",
        "unclosed-link-texts",
    ],
)
def test_the_cost_of_a_line_grows_with_its_length_not_with_its_square(build) -> None:
    small, large = _scaling(build)  # four times the input: about four times the time, not sixteen
    assert large < 8 * small + 0.05, f"{small:.3f}s for 1,000, {large:.3f}s for 4,000"


def test_a_copy_beside_each_of_several_links_is_a_finding_for_each(tmp_path: Path) -> None:
    line = "[a](standards/one.md) (Proposed) and [b](standards/two.md) (Draft) and [c](standards/two.md) (Living)"
    assert len(_copies(tmp_path, _with_line(line, extra=TWO))) == 2


@pytest.mark.parametrize(
    "line",
    [
        r"\[the spec](standards/one.md) (Proposed)",
        "the spec](standards/one.md) (Proposed)",
        r"(Proposed): \[the spec](standards/one.md)",
        r"| \[a](standards/one.md) | Proposed |",
        "| a](standards/one.md) | Proposed |",
        r"\[the spec\](standards/one.md) (Proposed)",
    ],
)
def test_text_that_is_not_a_link_has_no_status_to_copy(tmp_path: Path, line: str) -> None:
    """An escaped or missing opening bracket makes the text literal, as ``link_targets`` reads it."""
    assert _copies(tmp_path, _with_line(line)) == []


def test_a_link_text_with_brackets_inside_it_is_still_a_link(tmp_path: Path) -> None:
    assert len(_copies(tmp_path, _with_line("[the [spec] text](standards/one.md) (Proposed)"))) == 1
    assert (
        len(_copies(tmp_path, _with_line(r"[the [spec] text](standards/one.md) (Proposed) and \[x](two.md) (Draft)")))
        == 1
    )


# --------------------------------------------------------------------------- the handoff split: per-login handoffs
PEOPLE = "Docs/handoffs/people"


def _person(day: str = TODAY, body: str = "Mine.\n", status: bool = True) -> str:
    head = "# Ada's handoff\n\n" + ("**Status:** Living.\n" if status else "") + f"**Last updated:** {day}: x.\n\n"
    return head + body


def _with_ada(files: dict[str, str], day: str = TODAY, status: bool = True) -> None:
    """Ada's per-login handoff and a new-form journal file of hers dated TODAY."""
    files[f"{PEOPLE}/ada.md"] = _person(day, status=status)
    files[AUTHORED] = GOOD_SESSION


def test_a_per_login_handoff_with_its_logins_journal_file_passes_with_and_without_a_roster(tmp_path: Path) -> None:
    files = base_files()
    _with_ada(files)
    assert findings_of(write_repo(tmp_path, files)) == []
    assert findings_of(write_repo(tmp_path, files, framework=toml(extra=ROSTER))) == []


def test_a_per_login_handoff_for_a_login_off_the_roster_is_a_finding(tmp_path: Path) -> None:
    files = base_files()
    files[f"{PEOPLE}/zed.md"] = _person()
    files["Docs/journal/2026-10/2026-10-11-zed-0900.md"] = GOOD_SESSION.replace("@ada", "@zed")
    found = findings_of(write_repo(tmp_path, files, framework=toml(extra=ROSTER)))
    assert [f.check for f in found if f.check == "handoff"] == ["handoff"]
    assert "zed" in next(f.detail for f in found if f.check == "handoff") and "roster" in str(found)
    assert {f.check for f in found} <= {"handoff", "journal-author"}  # zed's journal file is journal-author's


def test_a_readme_under_people_is_read_as_the_login_readme_which_the_roster_then_refuses(tmp_path: Path) -> None:
    """``readme`` is a login GitHub permits, so the file is its handoff: off the roster, and with no journal file."""
    files = base_files()
    files[f"{PEOPLE}/README.md"] = _person()
    found = findings_of(write_repo(tmp_path, files, framework=toml(extra=ROSTER)))
    assert {f.check for f in found} == {"handoff", "journal-day"}, [str(f) for f in found]
    assert "roster" in next(f.detail for f in found if f.check == "handoff")


@pytest.mark.parametrize("name", ["notes and more.md", "-dash.md", "two--hyphens.md", "a.b.c.md", "a" * 40 + ".md"])
def test_a_file_under_people_that_is_not_named_for_a_login_is_a_finding(tmp_path: Path, name: str) -> None:
    found = broken(tmp_path, "handoff", lambda f: f.__setitem__(f"{PEOPLE}/{name}", _person()))
    assert len(found) == 1 and "login" in found[0].detail and found[0].location == f"{PEOPLE}/{name}"


@pytest.mark.parametrize("stem", ["con", "CON", "prn", "aux", "nul", "com1", "lpt9"])
def test_a_per_login_handoff_whose_name_windows_reserves_is_a_finding(tmp_path: Path, stem: str) -> None:
    """On a hand-built corpus, not on disk: Windows may refuse or misread a file named for a device, which is the
    very reason for the rule (the disk version of this test did pass on Windows 11 and on both CI runners)."""
    files = {**base_files(), f"{PEOPLE}/{stem}.md": _person()}
    ctx = cd.Context(tmp_path, fc.DocsConfig(), 150, {"core": "on", "journal": "on"}, tuple(sorted(files)), files)
    found = [f for f in cd.check_handoff(ctx) if f.location == f"{PEOPLE}/{stem}.md"]
    assert len(found) == 1 and "Windows" in found[0].detail, [str(f) for f in found]


def test_a_file_under_people_that_is_not_markdown_is_still_a_finding(tmp_path: Path) -> None:
    """The corpus is markdown, so the directory itself is listed: ``ada.txt`` or ``ada.MD`` is not ``<login>.md``."""
    files = base_files()
    _with_ada(files)
    root = write_repo(tmp_path, files)
    (root / PEOPLE / "ada.txt").write_text("not a handoff\n", encoding="utf-8")
    found = findings_of(root)
    assert [f.check for f in found] == ["handoff"] and found[0].location == f"{PEOPLE}/ada.txt", [str(f) for f in found]


def test_a_per_login_handoff_is_checked_even_when_the_shared_handoff_has_no_usable_date(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/handoffs/CURRENT.md"] = "# Handoff\n\n**Status:** Living.\n\nNo date line.\n"
    files[f"{PEOPLE}/ada.md"] = _person()  # dated, and ada has no journal file
    found = findings_of(write_repo(tmp_path, files))
    assert {(f.check, f.location) for f in found} == {
        ("handoff", "Docs/handoffs/CURRENT.md"),
        ("journal-day", f"{PEOPLE}/ada.md"),
    }, [str(f) for f in found]


def test_a_per_login_handoff_dated_after_its_logins_newest_file_is_a_finding_whoever_else_wrote(
    tmp_path: Path,
) -> None:
    def later(f: dict[str, str]) -> None:
        _with_ada(f, "2026-10-12")
        f["Docs/journal/2026-10/2026-10-12-Bo-B-0900.md"] = GOOD_SESSION.replace("@ada", "@Bo-B")  # someone else, newer

    found = broken(tmp_path, "journal-day", later)
    assert len(found) == 1 and found[0].location == f"{PEOPLE}/ada.md"
    assert "@ada" in found[0].detail and "2026-10-11" in found[0].detail


@pytest.mark.parametrize(("file_login", "journal_login"), [("bo-b", "BO-B"), ("Bo-B", "bo-b"), ("BO-B", "Bo-B")])
def test_a_per_login_handoff_and_its_logins_files_compare_ignoring_case_as_the_roster_does(
    tmp_path: Path, file_login: str, journal_login: str
) -> None:
    files = base_files()
    files[f"{PEOPLE}/{file_login}.md"] = _person()  # the roster says Bo-B
    files[f"Docs/journal/2026-10/2026-10-11-{journal_login}-0900.md"] = GOOD_SESSION.replace("@ada", "@Bo-B")
    assert findings_of(write_repo(tmp_path, files, framework=toml(extra=ROSTER))) == []


def test_a_journal_file_named_for_an_unreal_day_does_not_satisfy_a_per_login_handoff(tmp_path: Path) -> None:
    """``2026-13-01`` sorts above every real day; it is journal-index's finding and must not quietly pass the date."""

    def unreal(f: dict[str, str]) -> None:
        _with_ada(f, "2026-10-12")
        f["Docs/journal/2026-13/2026-13-01-ada-0900.md"] = GOOD_SESSION

    found = broken(tmp_path, "journal-day", unreal, also=("journal-index",))
    assert len(found) == 1 and found[0].location == f"{PEOPLE}/ada.md" and "2026-10-11" in found[0].detail


def test_a_per_login_handoff_whose_login_has_no_journal_file_is_a_finding_even_on_a_first_session(
    tmp_path: Path,
) -> None:
    def alone(f: dict[str, str]) -> None:
        f[f"{PEOPLE}/ada.md"] = _person()

    found = broken(tmp_path, "journal-day", alone)
    assert len(found) == 1 and "@ada" in found[0].detail and "no new-form journal file" in found[0].detail


def test_a_per_login_handoff_is_held_to_the_date_line_and_the_limit_like_the_shared_one(tmp_path: Path) -> None:
    def broken_both(f: dict[str, str]) -> None:
        f[f"{PEOPLE}/ada.md"] = "# Ada\n\n**Status:** Living.\n\n" + "line\n" * 200
        f[AUTHORED] = GOOD_SESSION

    found = broken(tmp_path, "handoff", broken_both)
    details = " ".join(f.detail for f in found)
    assert len(found) == 2 and "Last updated" in details and "limit" in details


def test_a_per_login_handoff_needs_no_incoming_link_but_does_need_a_status(tmp_path: Path) -> None:
    files = base_files()
    _with_ada(files)
    assert findings_of(write_repo(tmp_path, files)) == []  # nothing links it: not an orphan
    found = broken(tmp_path, "status", lambda f: _with_ada(f, status=False))
    assert [f.location for f in found] == [f"{PEOPLE}/ada.md"]


def test_the_people_directory_is_the_configured_one(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/people/ada.md"] = _person()
    files[AUTHORED] = GOOD_SESSION
    files[f"{PEOPLE}/zed.md"] = _person()  # the default place is now an ordinary governed folder: linked, so no orphan
    files["Docs/README.md"] += "[zed](handoffs/people/zed.md)\n"
    extra = ROSTER + '\n[docs]\nhandoff_people_dir = "Docs/people"\n'
    assert findings_of(write_repo(tmp_path, files, framework=toml(extra=extra))) == []


# --------------------------------------------------------------------------- the board as a directory of ticket files
BOARD_DIR = "Docs/plan/board"


def _ticket(
    section: str, title: str = "A ticket", owner: str = "@ada", state: str = "Open", extra: str = "", body: str = ""
) -> str:
    return f"# {title}\n\n**Section:** {section}\n**Owner:** {owner}\n**State:** {state}\n{extra}\n{body}"


ICEBOX_LINES = "**Cost:** 2 d\n**Verdict:** Good\n**Raised:** [said](../../README.md)\n"


def directory_board() -> dict[str, str]:
    """The base corpus with the board in directory form: one ticket per section, no hand-kept page."""
    files = base_files()
    del files["Docs/plan/BOARD.md"]
    files[f"{BOARD_DIR}/2026-10-01-first-gate.md"] = _ticket("gate", "G1", "none", "Open", "**Decider:** @ada\n")
    files[f"{BOARD_DIR}/2026-10-02-build-it.md"] = _ticket("now", "Build it", "@ada", "In progress: started")
    files[f"{BOARD_DIR}/2026-10-03-then-this.md"] = _ticket("next", "Then this", "@Bo-B", "Ready: queued")
    files[f"{BOARD_DIR}/2026-10-04-stuck.md"] = _ticket("blocked", "Stuck", "@ada", "Blocked: waiting on G1")
    files[f"{BOARD_DIR}/2026-10-05-an-idea.md"] = _ticket("icebox", "An idea", "none", "Draft: iceboxed", ICEBOX_LINES)
    files[f"{BOARD_DIR}/2026-09-30-done-thing.md"] = _ticket("now", "Done thing", "@ada", "Landed 2026-10-01 as #12")
    return files


#: ``directory_board()``'s tickets that are not a gate or landed, each with a free-text ``State``: how a ticket
#: written before the ticket statuses reads, which fails ``ticket-status`` from 0.18.0.
FREE_TEXT_STATES = {
    "2026-10-02-build-it": "Started",
    "2026-10-03-then-this": "Queued",
    "2026-10-04-stuck": "Waiting on G1",
    "2026-10-05-an-idea": "Iceboxed",
}


def free_text_board() -> dict[str, str]:
    """``directory_board()`` with ``FREE_TEXT_STATES``: its tickets as they were written before the statuses."""
    files = directory_board()
    for name, state in FREE_TEXT_STATES.items():
        rel = f"{BOARD_DIR}/{name}.md"
        files[rel] = re.sub(r"(?m)^\*\*State:\*\* .*$", f"**State:** {state}", files[rel], count=1)
    return files


def broken_dir(tmp: Path, expected: str, mutate, *, also: tuple[str, ...] = ()) -> list[cd.Finding]:
    """``broken`` for the directory form: the corpus starts from ``directory_board()``, with no hand-kept page."""
    files = directory_board()
    mutate(files)
    found = findings_of(write_repo(tmp, files))
    assert found, f"no finding at all; the {expected} check did not fire"
    assert {f.check for f in found} == {expected, *also}, [str(f) for f in found]
    return [f for f in found if f.check == expected]


def test_a_board_in_directory_form_passes_with_the_page_absent(tmp_path: Path) -> None:
    assert findings_of(write_repo(tmp_path, directory_board())) == []


def test_a_board_in_directory_form_passes_with_a_roster_naming_its_logins(tmp_path: Path) -> None:
    files = directory_board()
    files[AUTHORED] = GOOD_SESSION  # the handoff's day needs a session file either way
    assert findings_of(write_repo(tmp_path, files, framework=toml(extra=ROSTER))) == []


def test_a_rendered_page_is_skipped_and_a_hand_kept_page_beside_ticket_files_is_two_trackers(tmp_path: Path) -> None:
    files = directory_board()
    files["Docs/plan/BOARD.md"] = cd.BOARD_HEADER + "\n\n# The board\n\nAnything, even a broken [link](nowhere.md).\n"
    assert findings_of(write_repo(tmp_path, files)) == []
    found = broken_dir(
        tmp_path, "board", lambda f: f.update(directory_board()) or f.__setitem__("Docs/plan/BOARD.md", _doc())
    )
    assert len(found) == 1 and "two trackers" in found[0].detail and found[0].location == "Docs/plan/BOARD.md"


def test_a_link_to_the_board_page_resolves_in_directory_form_whether_or_not_it_is_rendered(tmp_path: Path) -> None:
    files = directory_board()
    files["Docs/notes.md"] = _doc(
        body="See [the board](plan/BOARD.md) and [a ticket](plan/board/2026-10-02-build-it.md).\n"
    )
    files["Docs/README.md"] += "[notes](notes.md)\n"
    assert findings_of(write_repo(tmp_path, files)) == []
    files["Docs/notes.md"] = _doc(body="See [the board](plan/board.md).\n")  # another spelling is still a broken link
    assert [f.check for f in findings_of(write_repo(tmp_path, files))] == ["links"]


def test_a_hand_kept_board_is_checked_as_before_and_board_sections_applies_to_it_only(tmp_path: Path) -> None:
    assert findings_of(write_repo(tmp_path / "hand", base_files())) == []  # the base corpus is the hand-kept form
    files = directory_board()
    root = write_repo(tmp_path / "tickets", files, framework=toml(extra='[docs]\nboard_sections = ["## Gates"]\n'))
    assert findings_of(root) == []  # the sections rule is not applied to ticket files


@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("notes.md", "not a ticket file"),
        ("2026-10-07-Build-It.md", "slug"),  # a day no ticket uses: on a case-insensitive disk it would be one file
        ("2026-10-02-build--it.md", "slug"),
        ("2026-13-02-build-it.md", "day"),
        ("2026-10-02-" + "a" * 61 + ".md", "slug"),
        ("build-it.md", "not a ticket file"),
    ],
)
def test_a_file_in_the_board_directory_that_is_not_a_ticket_file_is_a_finding(
    tmp_path: Path, name: str, why: str
) -> None:
    def stray(f: dict[str, str]) -> None:
        f.update(directory_board())
        f[f"{BOARD_DIR}/{name}"] = _ticket("now", state="In progress")

    found = broken_dir(tmp_path, "board", stray)
    assert len(found) == 1 and found[0].location == f"{BOARD_DIR}/{name}" and why in found[0].detail


@pytest.mark.parametrize("name", ["2026-10-29-extra.md", "README.md", "old"])
def test_a_folder_in_the_board_directory_is_a_finding_whatever_its_name(tmp_path: Path, name: str) -> None:
    """A folder named like a ticket is not in the corpus, so without this rule it passed in silence and `make board`
    then failed trying to read it as a ticket."""
    root = write_repo(tmp_path, directory_board())
    (root / BOARD_DIR / name).mkdir()
    found = findings_of(root)
    assert [(f.check, f.location) for f in found] == [("board", f"{BOARD_DIR}/{name}")], [str(f) for f in found]
    assert "folder" in found[0].detail


def test_a_readme_in_the_board_directory_is_allowed(tmp_path: Path) -> None:
    files = directory_board()
    files[f"{BOARD_DIR}/README.md"] = _doc(body="How the tickets work.\n")
    files["Docs/README.md"] += "[tickets](plan/board/README.md)\n"
    assert findings_of(write_repo(tmp_path, files)) == []


def test_a_non_markdown_file_in_the_board_directory_is_a_finding(tmp_path: Path) -> None:
    root = write_repo(tmp_path, directory_board())
    (root / BOARD_DIR / "tickets.csv").write_text("a,b\n", encoding="utf-8")
    found = findings_of(root)
    assert [(f.check, f.location) for f in found] == [("board", f"{BOARD_DIR}/tickets.csv")]


@pytest.mark.parametrize(
    ("section", "text", "word"),
    [
        ("now", "# T\n\n**Owner:** @ada\n**State:** In progress\n", "Section"),
        ("now", "# T\n\n**Section:** now\n**State:** In progress\n", "Owner"),
        ("now", "# T\n\n**Section:** now\n**Owner:** @ada\n", "State"),
        ("now", "# T\n\n**Section:** done\n**Owner:** @ada\n**State:** In progress\n", "Section"),
        ("now", "# T\n\n**Section:** now\n**Owner:** none\n**State:** In progress\n", "Owner"),
        ("now", "# T\n\n**Section:** now\n**Owner:** @ada\n**State:** In progress\n**Decider:** @ada\n", "Decider"),
        (
            "now",
            "# T\n\n**Section:** now\n**Owner:** @ada\n**State:** In progress\n"
            "**Waits on:** [B](2026-10-02-build-it.md)\n",
            "Waits on",
        ),
        ("now", "# T\n\n**Section:** now\n**Owner:** @ada\n**State:** In progress\n**Costs:** 2 d\n", "Costs"),
        ("now", "# T\n\n**Section:** now\n**Owner:** @ada\n**State:** In progress\n**State:** Twice\n", "twice"),
        ("now", "**Section:** now\n**Owner:** @ada\n**State:** In progress\n", "title"),
        ("gate", "# T\n\n**Section:** gate\n**Owner:** none\n**State:** Open\n**Cost:** 2 d\n", "Cost"),
        ("gate", "# T\n\n**Section:** gate\n**Owner:** none\n**State:** Open\n**Decider:** none\n", "Decider"),
        (
            "icebox",
            "# T\n\n**Section:** icebox\n**Owner:** none\n**State:** Draft: iceboxed\n**Verdict:** Good\n"
            "**Raised:** [x](../../README.md)\n",
            "Cost",
        ),
        (
            "icebox",
            "# T\n\n**Section:** icebox\n**Owner:** none\n**State:** Draft: iceboxed\n**Cost:** 2 d\n"
            "**Raised:** [x](../../README.md)\n",
            "Verdict",
        ),
        (
            "icebox",
            "# T\n\n**Section:** icebox\n**Owner:** none\n**State:** Draft: iceboxed\n**Cost:** 2 d\n"
            "**Verdict:** Good\n",
            "Raised",
        ),
        (
            "icebox",
            "# T\n\n**Section:** icebox\n**Owner:** @me\n**State:** Draft: iceboxed\n**Cost:** 2 d\n**Verdict:** Good\n"
            "**Raised:** [x](../../README.md)\n**Owner:** none\n",
            "twice",
        ),
    ],
)
def test_a_ticket_file_missing_a_required_line_or_carrying_a_wrong_one_is_a_finding(
    tmp_path: Path, section: str, text: str, word: str
) -> None:
    def bad(f: dict[str, str]) -> None:
        f.update(directory_board())
        f[f"{BOARD_DIR}/2026-10-09-bad-row.md"] = text

    found = broken_dir(tmp_path, "board", bad)
    assert len(found) == 1 and word in found[0].detail and found[0].location == f"{BOARD_DIR}/2026-10-09-bad-row.md"


@pytest.mark.parametrize(
    "cost",
    [
        "2 d",
        "½ d",
        "0.5 d",
        "1 to 2 d",
        "2 to 4 d, in parts: a step (0.5 d)",
        "3 to 5 d (a design lock first)",
        "4.5 d: month folders 0.5 d",
        "1 w",
        "3 h",
        "2 days",
        "1 to 2 weeks",
    ],
)
def test_every_cost_form_on_the_board_today_parses(tmp_path: Path, cost: str) -> None:
    files = directory_board()
    files[f"{BOARD_DIR}/2026-10-05-an-idea.md"] = _ticket(
        "icebox",
        "An idea",
        "none",
        "Draft: iceboxed",
        f"**Cost:** {cost}\n**Verdict:** Good\n**Raised:** [x](../../README.md)\n",
    )
    assert findings_of(write_repo(tmp_path, files)) == []


def _icebox_ticket(state: str = "Draft: iceboxed", cost: str | None = "2 d") -> str:
    cost_line = "" if cost is None else f"**Cost:** {cost}\n"
    return _ticket(
        "icebox", "An idea", "none", state, f"{cost_line}**Verdict:** Good\n**Raised:** [x](../../README.md)\n"
    )


@pytest.mark.parametrize("cost", ["unsized: a design first", "unsized: after the command bus (HogShade, 2026-11-03)"])
def test_unsized_with_its_reason_is_a_cost(tmp_path: Path, cost: str) -> None:
    files = directory_board()
    files[f"{BOARD_DIR}/2026-10-05-an-idea.md"] = _icebox_ticket(cost=cost)
    assert findings_of(write_repo(tmp_path, files)) == []


@pytest.mark.parametrize("cost", ["unsized", "unsized:", "unsized:   ", "Unsized: no", "unsized - later"])
def test_unsized_without_a_reason_or_in_another_form_is_a_finding(tmp_path: Path, cost: str) -> None:
    def bad(f: dict[str, str]) -> None:
        f.update(directory_board())
        f[f"{BOARD_DIR}/2026-10-05-an-idea.md"] = _icebox_ticket(cost=cost)

    found = broken_dir(tmp_path, "board", bad)
    assert len(found) == 1 and "unsized: <reason>" in found[0].detail


@pytest.mark.parametrize("state", ["Closed: the idea went into another ticket", "Dropped 2026-11-01: not needed"])
def test_a_done_icebox_ticket_needs_no_cost(tmp_path: Path, state: str) -> None:
    files = directory_board()
    files[f"{BOARD_DIR}/2026-10-05-an-idea.md"] = _icebox_ticket(state, cost=None)
    assert findings_of(write_repo(tmp_path, files)) == []


def test_an_open_icebox_ticket_without_a_cost_is_still_a_finding(tmp_path: Path) -> None:
    def bad(f: dict[str, str]) -> None:
        f.update(directory_board())
        f[f"{BOARD_DIR}/2026-10-05-an-idea.md"] = _icebox_ticket(cost=None)

    found = broken_dir(tmp_path, "board", bad)
    assert len(found) == 1 and "no `**Cost:**` line" in found[0].detail


def test_a_done_icebox_ticket_with_a_bad_cost_is_still_a_finding(tmp_path: Path) -> None:
    """A done ticket may leave its cost out; one it keeps is still read, so a malformed one is not hidden."""

    def bad(f: dict[str, str]) -> None:
        f.update(directory_board())
        f[f"{BOARD_DIR}/2026-10-05-an-idea.md"] = _icebox_ticket("Closed: elsewhere", cost="soon")

    found = broken_dir(tmp_path, "board", bad)
    assert len(found) == 1 and "Cost" in found[0].detail


@pytest.mark.parametrize("cost", ["soon", "2", "d 2", "two days", "2 d3", ""])
def test_a_cost_without_a_number_and_a_unit_is_a_finding(tmp_path: Path, cost: str) -> None:
    def bad(f: dict[str, str]) -> None:
        f.update(directory_board())
        f[f"{BOARD_DIR}/2026-10-05-an-idea.md"] = _ticket(
            "icebox",
            "An idea",
            "none",
            "Draft: iceboxed",
            f"**Cost:** {cost}\n**Verdict:** Good\n**Raised:** [x](../../README.md)\n",
        )

    found = broken_dir(tmp_path, "board", bad)
    assert len(found) == 1 and "Cost" in found[0].detail


@pytest.mark.parametrize(
    ("raised", "ok"),
    [
        ("[said](../../README.md)", True),
        ("unrecorded (converted 2026-10-29)", True),
        ("unrecorded", False),
        ("unrecorded (converted 2026-13-01)", False),
        ("the owner said so", False),
    ],
)
def test_raised_is_a_link_or_the_unrecorded_form_with_a_real_day(tmp_path: Path, raised: str, ok: bool) -> None:
    files = directory_board()
    files[f"{BOARD_DIR}/2026-10-05-an-idea.md"] = _ticket(
        "icebox", "An idea", "none", "Draft: iceboxed", f"**Cost:** 2 d\n**Verdict:** Good\n**Raised:** {raised}\n"
    )
    found = findings_of(write_repo(tmp_path, files))
    assert ([(f.check, "Raised" in f.detail) for f in found] == []) is ok, [str(f) for f in found]


@pytest.mark.parametrize(
    ("state", "finding"),
    [
        ("Landed 2026-10-01 as #12", False),
        ("landed as https://github.com/o/r/pull/12", False),
        ("Landed on branch feat/x", True),
        ("Landed; no pull request: merged by hand on the forge", False),
        ("Closed 2026-10-01 by the owner", False),
        ("Dropped: superseded", False),
    ],
)
def test_a_landed_ticket_file_names_its_pull_request(tmp_path: Path, state: str, finding: bool) -> None:
    files = directory_board()
    files[f"{BOARD_DIR}/2026-09-30-done-thing.md"] = _ticket("now", "Done thing", "@ada", state)
    found = findings_of(write_repo(tmp_path, files))
    assert ([f.check for f in found] == ["landed-rows"]) is finding, [str(f) for f in found]


# --------------------------------------------------------------------------- board tickets stay true
BAD_TICKET = f"{BOARD_DIR}/2026-10-09-bad-row.md"


def _with_ticket(tmp: Path, section: str, state: str, extra: str = "") -> list[cd.Finding]:
    """The directory board with one more ticket; its findings."""
    files = directory_board()
    owner = "none" if section in ("gate", "icebox") else "@ada"
    lines = (ICEBOX_LINES if section == "icebox" else "") + extra
    files[BAD_TICKET] = _ticket(section, "The ticket", owner, state, lines)
    return findings_of(write_repo(tmp, files))


def _besides_free_text(found: list[cd.Finding], section: str, state: str) -> list[cd.Finding]:
    """``found`` without ``BAD_TICKET``'s ``ticket-status`` finding for a ``State`` that opens with free text, which
    ``board-state``'s words are read from (``queued``, ``pulled forward``, a done word later on): from 0.18.0 such a
    ``State`` fails ``ticket-status`` too, so it is asserted here, once, and the rest is the test's."""
    free = section != "gate" and cd.parse_ticket(BAD_TICKET, _ticket(section, state=state)).status is None
    status = [f for f in found if f.check == "ticket-status" and f.location == BAD_TICKET]
    assert len(status) == (1 if free else 0), [str(f) for f in found]
    assert all("no ticket status" in f.detail for f in status), [str(f) for f in status]
    return [f for f in found if f not in status]


@pytest.mark.parametrize("section", ["now", "next", "blocked"])
def test_a_moved_ticket_may_keep_its_verdict(tmp_path: Path, section: str) -> None:
    state = {"now": "In progress: started", "next": "Ready: queued", "blocked": "Blocked: waiting"}[section]
    assert _with_ticket(tmp_path, section, state, "**Verdict:** Good\n") == []


@pytest.mark.parametrize("section", ["next", "blocked", "icebox"])
def test_a_waits_on_line_linking_an_open_ticket_is_allowed(tmp_path: Path, section: str) -> None:
    state = {"next": "Ready: queued", "blocked": "Blocked: waiting", "icebox": "Draft: iceboxed"}[section]
    assert _with_ticket(tmp_path, section, state, "**Waits on:** [Build it](2026-10-02-build-it.md)\n") == []


@pytest.mark.parametrize(("section", "state"), [("now", "In progress: started"), ("gate", "Open")])
def test_a_waits_on_line_is_refused_on_now_and_on_a_gate(tmp_path: Path, section: str, state: str) -> None:
    found = _with_ticket(tmp_path, section, state, "**Waits on:** [Build it](2026-10-02-build-it.md)\n")
    assert [(f.check, f.location) for f in found] == [("board", BAD_TICKET)], [str(f) for f in found]
    assert "Waits on" in found[0].detail


@pytest.mark.parametrize(
    ("section", "state", "words"),
    [
        ("next", "Landed 2026-10-30 as #74", "belongs in now"),
        ("blocked", "landed as #3", "belongs in now"),  # the word is matched whatever its case
        ("icebox", "Landed 2026-10-01 as #12", "belongs in now"),
        ("now", "Queued", "belongs in next"),
        ("icebox", "Pulled forward: see the Now ticket", "move this ticket"),
    ],
)
def test_a_ticket_whose_section_contradicts_its_state_is_a_finding(
    tmp_path: Path, section: str, state: str, words: str
) -> None:
    found = _besides_free_text(_with_ticket(tmp_path, section, state), section, state)
    assert [(f.check, f.location) for f in found] == [("board-state", BAD_TICKET)], [str(f) for f in found]
    assert words in found[0].detail


@pytest.mark.parametrize(
    ("section", "state"),
    [
        ("now", "Landed 2026-10-01 as #12"),
        ("gate", "Closed 2026-10-01 by the owner"),
        ("next", "Dropped: superseded"),
        ("icebox", "Dropped: superseded"),
        ("icebox", "Draft: iceboxed"),
        ("next", "Ready: queued"),
        ("now", "Pulled forward by the owner 2026-11-03; building"),  # moved, so its state may say so
        ("gate", "Landed on a decision"),  # a gate closes in place, by a person's decision
        ("next", "Started; landed in part as #74"),  # only the first word is the state's kind
    ],
)
def test_a_ticket_whose_section_agrees_with_its_state_is_not(tmp_path: Path, section: str, state: str) -> None:
    assert _besides_free_text(_with_ticket(tmp_path, section, state), section, state) == []


@pytest.mark.parametrize(
    "state",
    [
        "Pulled forward 2026-11-05; the design locked by #114; Landed 2026-11-05 as #116",  # #117's ticket, as written
        "Started. Closed 2026-11-01 by the owner",
        "Started, Dropped: superseded",
        "Building: Landed in part as #74",
    ],
)
def test_a_done_word_that_opens_a_later_clause_of_the_state_is_a_finding(tmp_path: Path, state: str) -> None:
    """A ticket is done only when its state starts with the word: later on, the ticket still reads as open."""
    found = _besides_free_text(_with_ticket(tmp_path, "now", state), "now", state)
    assert [(f.check, f.location) for f in found] == [("board-state", BAD_TICKET)], [str(f) for f in found]
    assert "starts with" in found[0].detail


@pytest.mark.parametrize(
    "state",
    [
        "Started; landed in part as #74",  # lower case: prose, not a state word
        "Second in the sequence, after the ticket id, which landed",
        "Landed 2026-11-05 as #116; Pulled forward earlier",  # done already: the first word decides
        "Started; the Landed tickets are read by waits-on",  # capitalised, but not opening a clause
    ],
)
def test_a_done_word_in_prose_or_after_a_done_state_is_not_a_finding(tmp_path: Path, state: str) -> None:
    assert _besides_free_text(_with_ticket(tmp_path, "now", state), "now", state) == []


@pytest.mark.parametrize(
    ("section", "state", "extra"),
    [
        ("done", "Landed as #3", ""),  # an unknown section: the board check's, not board-state's
        (
            "now",
            "In progress: started",
            "**Waits on:** [Done thing](2026-09-30-done-thing.md)\n",
        ),  # refused on now: not read
    ],
)
def test_a_ticket_the_board_check_refuses_gets_that_finding_alone(
    tmp_path: Path, section: str, state: str, extra: str
) -> None:
    found = _with_ticket(tmp_path, section, state, extra)
    assert [(f.check, f.location) for f in found] == [("board", BAD_TICKET)], [str(f) for f in found]


def _waiting(tmp: Path, line: str, also: dict[str, str] | None = None) -> list[cd.Finding]:
    files = directory_board()
    files.update(also or {})
    files[BAD_TICKET] = _ticket("icebox", "The ticket", "none", "Draft: iceboxed", ICEBOX_LINES + line)
    return findings_of(write_repo(tmp, files))


@pytest.mark.parametrize(
    "line",
    [
        "**Waits on:** [Build it](2026-10-02-build-it.md)\n",
        "**Waits on:** [Build it](2026-10-02-build-it.md), [Then this](2026-10-03-then-this.md)\n",
        "**Waits on:** [Build it](./2026-10-02-build-it.md)\n",
        # the link forms the links check reads: an angle destination, a title, a fragment, percent-encoding
        "**Waits on:** [Build it](<2026-10-02-build-it.md>)\n",
        '**Waits on:** [Build it](2026-10-02-build-it.md "the build")\n',
        "**Waits on:** [Build it](2026-10-02-build-it.md#part)\n",
        "**Waits on:** [Build it](2026-10-02-build%2Dit.md)\n",
    ],
)
def test_a_wait_on_open_tickets_is_not_a_finding(tmp_path: Path, line: str) -> None:
    assert _waiting(tmp_path, line) == []


@pytest.mark.parametrize(
    ("line", "words"),
    [
        ("**Waits on:** [Done thing](2026-09-30-done-thing.md)\n", "which is done"),
        ("**Waits on:** [Build it](2026-10-02-build-it.md), [Done thing](2026-09-30-done-thing.md)\n", "which is done"),
        ("**Waits on:** [Gone](2026-10-08-gone.md)\n", "nothing the board has"),
        ("**Waits on:** [The README](../../README.md)\n", "nothing the board has"),
        ("**Waits on:** increment 2\n", "nothing the board has"),
        ("**Waits on:** [Done thing](<2026-09-30-done-thing.md>)\n", "which is done"),
        ("**Waits on:** [A pull request](https://github.com/example/proj/pull/1)\n", "a URL is not a ticket"),
    ],
)
def test_a_wait_on_done_work_or_on_nothing_is_a_finding(tmp_path: Path, line: str, words: str) -> None:
    found = [f for f in _waiting(tmp_path, line) if f.check != "links"]  # a link to no file is a broken link as well
    assert [(f.check, f.location) for f in found] == [("waits-on", BAD_TICKET)], [str(f) for f in found]
    assert words in found[0].detail


def _waiting_with_body(tmp: Path, line: str, body: str) -> list[cd.Finding]:
    """A waiting ticket whose prose carries reference definitions."""
    files = directory_board()
    files[BAD_TICKET] = _ticket("icebox", "The ticket", "none", "Draft: iceboxed", ICEBOX_LINES + line) + body
    return findings_of(write_repo(tmp, files))


DEFS = "\n[build]: 2026-10-02-build-it.md\n[Done Thing]: 2026-09-30-done-thing.md\n[gone]: 2026-10-08-gone.md\n"


@pytest.mark.parametrize(
    "line",
    [
        "**Waits on:** [Build it][build]\n",  # a full reference
        "**Waits on:** [build][]\n",  # a collapsed reference
        "**Waits on:** [Build it][BUILD]\n",  # a label matches whatever its case
    ],
)
def test_a_reference_style_wait_on_an_open_ticket_is_not_a_finding(tmp_path: Path, line: str) -> None:
    found = [f for f in _waiting_with_body(tmp_path, line, DEFS) if f.check != "links"]  # [gone] is a broken link
    assert found == [], [str(f) for f in found]


@pytest.mark.parametrize(
    ("line", "words"),
    [
        ("**Waits on:** [Build it](2026-10-02-build-it.md), [Done][done thing]\n", "which is done"),  # mixed forms
        ("**Waits on:** [Done][Done  thing]\n", "which is done"),  # whitespace in a label is collapsed
        ("**Waits on:** [Gone][gone]\n", "nothing the board has"),
        ("**Waits on:** [Nowhere][undefined]\n", "nothing the board has"),  # a label with no definition
    ],
)
def test_a_reference_style_wait_on_done_work_or_on_nothing_is_a_finding(tmp_path: Path, line: str, words: str) -> None:
    found = [f for f in _waiting_with_body(tmp_path, line, DEFS) if f.check != "links"]
    assert [(f.check, f.location) for f in found] == [("waits-on", BAD_TICKET)], [str(f) for f in found]
    assert words in found[0].detail


DONE_BELOW = "\nThe body.\n\n**Waits on:** [Done thing](2026-09-30-done-thing.md)\n"


def test_a_wait_on_done_work_written_below_the_body_is_a_finding_that_says_to_move_it(tmp_path: Path) -> None:
    found = _waiting_with_body(tmp_path, "", DONE_BELOW)
    assert [(f.check, f.location) for f in found] == [("board", BAD_TICKET), ("waits-on", BAD_TICKET)], [
        str(f) for f in found
    ]
    waits = found[1]
    assert "which is done" in waits.detail and "move it into the header" in waits.detail


def test_a_wait_on_an_open_ticket_written_below_the_body_is_not_a_finding(tmp_path: Path) -> None:
    body = "\nThe body.\n\n**Waits on:** [Build it](2026-10-02-build-it.md)\n"
    found = _waiting_with_body(tmp_path, "", body)
    assert [(f.check, f.location) for f in found] == [("board", BAD_TICKET)], [
        str(f) for f in found
    ]  # #308's, not a wait


def test_a_header_wait_is_read_and_a_second_below_the_body_is_not(tmp_path: Path) -> None:
    found = _waiting_with_body(tmp_path, "**Waits on:** [Build it](2026-10-02-build-it.md)\n", DONE_BELOW)
    # the header is the ticket's data, so waits-on reads only it; the second line is #308's finding, not a wait
    assert [(f.check, f.location) for f in found] == [("board", BAD_TICKET)], [str(f) for f in found]
    assert "`Waits on`" in found[0].detail and "again" in found[0].detail


def test_a_wait_line_inside_a_code_block_in_the_body_is_not_read(tmp_path: Path) -> None:
    body = "\nAn example:\n\n```markdown\n**Waits on:** [Done thing](2026-09-30-done-thing.md)\n```\n"
    assert _waiting_with_body(tmp_path, "", body) == []


@pytest.mark.parametrize("indent", ["    ", "\t"])
def test_a_wait_line_in_indented_code_in_the_body_is_not_read(tmp_path: Path, indent: str) -> None:
    body = f"\nAn example:\n\n{indent}**Waits on:** [Done thing](2026-09-30-done-thing.md)\n"
    assert _waiting_with_body(tmp_path, "", body) == []


def test_a_header_named_line_in_the_body_is_kept_below_and_out_of_the_header() -> None:
    ticket = cd.parse_ticket(
        BAD_TICKET, _ticket("icebox", "The ticket", "none", "Draft: iceboxed", ICEBOX_LINES) + DONE_BELOW
    )
    assert "Waits on" not in ticket.lines and ticket.problems == ()
    assert ticket.below == {"Waits on": "[Done thing](2026-09-30-done-thing.md)"}


def _board_only(tmp: Path, body: str) -> list[cd.Finding]:
    """The board findings on an Icebox ticket with ``body`` after its header."""
    return [f for f in _waiting_with_body(tmp, "", body) if f.check == "board"]


@pytest.mark.parametrize("name", cd.TICKET_NAMES)
def test_each_header_line_written_below_the_body_is_a_board_finding_that_names_it(tmp_path: Path, name: str) -> None:
    found = _board_only(tmp_path, f"\nThe body.\n\n**{name}:** a value\n")
    assert [f.location for f in found] == [BAD_TICKET], [str(f) for f in found]
    assert f"`{name}`" in found[0].detail and "below the body" in found[0].detail


def test_a_header_line_below_the_body_is_named_whatever_its_case_and_spacing(tmp_path: Path) -> None:
    found = _board_only(tmp_path, "\nThe body.\n\n**waits   ON:** [Build it](2026-10-02-build-it.md)\n")
    assert len(found) == 1 and "`Waits on`" in found[0].detail, [str(f) for f in found]


def test_a_header_line_wrapped_onto_two_ends_the_header_and_the_finding_says_so(tmp_path: Path) -> None:
    files = directory_board()
    files[BAD_TICKET] = _ticket(
        "icebox",
        "The ticket",
        "none",
        "Draft: iceboxed",
        "**Cost:** 2 d, and\nmore of it\n**Verdict:** Good\n**Raised:** [said](../../README.md)\n",
    )
    found = [f for f in findings_of(write_repo(tmp_path, files)) if f.check == "board"]
    details = " | ".join(f.detail for f in found)
    assert "`Verdict` is below the body" in details and "`Raised` is below the body" in details, details
    assert "wrapped" in details


def test_a_header_line_the_header_has_written_again_below_the_body_is_a_board_finding(tmp_path: Path) -> None:
    found = _board_only(tmp_path, "\nThe body.\n\n**Cost:** 5 d\n")  # the Icebox ticket's header has a Cost
    assert len(found) == 1 and "`Cost`" in found[0].detail and "again" in found[0].detail, [str(f) for f in found]


def test_two_header_lines_below_the_body_are_two_findings_one_for_each(tmp_path: Path) -> None:
    found = _board_only(tmp_path, "\nThe body.\n\n**State:** Started\n\nMore.\n\n**Owner:** @ada\n")
    assert sorted(("`State`" in f.detail, "`Owner`" in f.detail) for f in found) == [(False, True), (True, False)]


def test_a_header_name_written_twice_below_the_body_is_one_finding(tmp_path: Path) -> None:
    found = _board_only(tmp_path, "\nThe body.\n\n**State:** Started\n\n**State:** Landed\n")
    assert len(found) == 1, [str(f) for f in found]


@pytest.mark.parametrize(
    "body",
    [
        "\nAn example:\n\n```markdown\n**State:** Started\n```\n",  # fenced code
        "\nAn example:\n\n~~~\n**Cost:** 5 d\n~~~\n",  # a tilde fence
        "\nAn example:\n\n    **State:** Started\n",  # indented code
        "\nAn example:\n\n\t**State:** Started\n",  # indented with a tab
        "\nThe body.\n\n**Note:** bold prose with a name no header has\n",
        "\nThe body says **State:** inline, mid-sentence.\n",
    ],
)
def test_a_header_like_line_in_code_or_prose_in_the_body_is_not_a_board_finding(tmp_path: Path, body: str) -> None:
    assert _waiting_with_body(tmp_path, "", body) == []


def test_a_header_line_below_the_body_is_kept_even_when_the_header_has_it_and_the_header_is_unchanged() -> None:
    ticket = cd.parse_ticket(
        BAD_TICKET,
        _ticket("icebox", "The ticket", "none", "Draft: iceboxed", ICEBOX_LINES) + "\nThe body.\n\n**Cost:** 5 d\n",
    )
    assert ticket.lines["Cost"] == "2 d" and ticket.problems == ()
    assert ticket.below == {"Cost": "5 d"}


@pytest.mark.parametrize("state", ["Closed 2026-10-01 by the owner", "Dropped: superseded"])
def test_a_wait_on_a_closed_or_dropped_ticket_is_a_wait_on_done_work(tmp_path: Path, state: str) -> None:
    also = {f"{BOARD_DIR}/2026-10-08-other.md": _ticket("next", "Other", "@ada", state)}
    found = _waiting(tmp_path, "**Waits on:** [Other](2026-10-08-other.md)\n", also)
    assert [f.check for f in found] == ["waits-on"] and "Other" in found[0].detail, [str(f) for f in found]


def test_an_empty_state_line_is_a_finding(tmp_path: Path) -> None:
    def empty(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-02-build-it.md"] = "# Build it\n\n**Section:** now\n**Owner:** @ada\n**State:**\n"

    found = broken_dir(tmp_path, "board", empty)
    assert len(found) == 1 and "State` is empty" in found[0].detail


def test_a_board_page_that_cannot_be_read_beside_tickets_says_so_rather_than_calling_it_hand_kept(
    tmp_path: Path,
) -> None:
    root = write_repo(tmp_path, directory_board())
    (root / "Docs/plan/BOARD.md").write_bytes(b"\xff\xfe not utf-8")
    found = findings_of(root)
    assert [(f.check, f.location) for f in found] == [("board", "Docs/plan/BOARD.md")], [str(f) for f in found]
    assert "could not be read" in found[0].detail and "hand-kept" not in found[0].detail


def test_cost_raised_and_was_owned_by_are_allowed_on_a_now_ticket(tmp_path: Path) -> None:
    files = directory_board()
    files[f"{BOARD_DIR}/2026-10-02-build-it.md"] = _ticket(
        "now",
        "Build it",
        "@ada",
        "In progress: started",
        "**Cost:** 1 to 2 d\n**Raised:** [x](../../README.md)\n**Was owned by:** @Bo-B\n",
    )
    files[AUTHORED] = GOOD_SESSION
    assert findings_of(write_repo(tmp_path, files, framework=toml(extra=ROSTER))) == []


def test_a_gate_ticket_that_closed_is_never_asked_for_a_pull_request(tmp_path: Path) -> None:
    files = directory_board()
    files[f"{BOARD_DIR}/2026-10-01-first-gate.md"] = _ticket(
        "gate", "G1", "none", "Landed on a decision", "**Decider:** @ada\n"
    )
    assert findings_of(write_repo(tmp_path, files)) == []


@pytest.mark.parametrize("line", ["**Owner:** @zed", "**Decider:** @zed", "**Was owned by:** @ada, @zed"])
def test_a_login_on_a_ticket_must_be_on_the_roster_when_there_is_one(tmp_path: Path, line: str) -> None:
    files = directory_board()
    files[AUTHORED] = GOOD_SESSION
    section = "gate" if "Decider" in line else "now"
    if line.startswith("**Owner"):
        files[f"{BOARD_DIR}/2026-10-02-build-it.md"] = _ticket("now", "Build it", "@zed", "In progress: started")
    else:
        files[f"{BOARD_DIR}/2026-10-02-build-it.md"] = _ticket(
            section, "Build it", "none" if section == "gate" else "@ada", "In progress: started", line + "\n"
        )
    found = findings_of(write_repo(tmp_path / "roster", files, framework=toml(extra=ROSTER)))
    assert [f.check for f in found] == ["board"] and "zed" in found[0].detail and "roster" in found[0].detail
    assert findings_of(write_repo(tmp_path / "none", files)) == []  # without a roster, any login passes


def test_a_ticket_file_needs_no_status_and_no_incoming_link_but_its_own_links_count(tmp_path: Path) -> None:
    files = directory_board()
    files["Docs/only-from-a-row.md"] = _doc()  # linked from nowhere but a ticket's body
    files[f"{BOARD_DIR}/2026-10-02-build-it.md"] = _ticket(
        "now", "Build it", "@ada", "In progress: started", body="See [it](../../only-from-a-row.md).\n"
    )
    assert findings_of(write_repo(tmp_path, files)) == []
    found = broken_dir(
        tmp_path, "orphan", lambda f: f.update(directory_board()) or f.__setitem__("Docs/only-from-a-row.md", _doc())
    )
    assert [f.location for f in found] == ["Docs/only-from-a-row.md"]


def test_the_board_directory_is_the_configured_one(tmp_path: Path) -> None:
    files = directory_board()
    tickets = {k.replace(BOARD_DIR, "Docs/tickets"): v for k, v in files.items() if k.startswith(BOARD_DIR)}
    files = {k: v for k, v in files.items() if not k.startswith(BOARD_DIR)} | tickets
    assert findings_of(write_repo(tmp_path, files, framework=toml(extra='[docs]\nboard_dir = "Docs/tickets"\n'))) == []


def test_parse_ticket_reads_the_title_and_header_and_stops_at_the_body() -> None:
    text = "# A title\n\n**Section:** now\n**Owner:** @ada\n**State:** Open\n\n**Not a header:** prose\n"
    ticket = cd.parse_ticket("Docs/plan/board/2026-10-02-build-it.md", text)
    assert ticket.title == "A title" and ticket.lines == {"Section": "now", "Owner": "@ada", "State": "Open"}
    assert ticket.day == "2026-10-02" and ticket.slug == "build-it" and ticket.problems == ()
    assert cd.parse_ticket(
        "Docs/plan/board/2026-10-02-x.md", "# T\n\n**Section:** now\n**State:** Landed as #1\n**Owner:** @a\n"
    ).done


# --------------------------------------------------------------------------- the journal under month folders
MONTHLY = "Docs/journal/2026-10/2026-10-11-ada-0930.md"


@pytest.mark.parametrize(
    ("rel", "word"),
    [
        ("Docs/journal/2026-10-11-ada-0930.md", "lives in its month folder"),  # new form at the top
        ("Docs/journal/2026-11/2026-10-11-ada-0930.md", "filed under 2026-11/"),  # the wrong month
        ("Docs/journal/2026-10/2026-10-11-session-02.md", "old-form"),  # an old-form file in a month folder
        ("Docs/journal/2026-10/notes.md", "only"),  # a stray file in a month folder
    ],
)
def test_a_session_file_out_of_its_place_is_a_journal_index_finding(tmp_path: Path, rel: str, word: str) -> None:
    found = broken(tmp_path, "journal-index", lambda f: f.__setitem__(rel, GOOD_SESSION))
    assert [f.location for f in found] == [rel] and word in found[0].detail, [str(f) for f in found]


def test_a_new_form_file_in_its_month_folder_is_a_session_file_for_every_check(tmp_path: Path) -> None:
    files = base_files()
    files[MONTHLY] = GOOD_SESSION  # no incoming link, no Status line: a session file needs neither
    files["Docs/handoffs/CURRENT.md"] = files["Docs/handoffs/CURRENT.md"].replace(TODAY, "2026-10-11")
    assert findings_of(write_repo(tmp_path, files, framework=toml(extra=ROSTER))) == []
    files["Docs/handoffs/CURRENT.md"] = files["Docs/handoffs/CURRENT.md"].replace("2026-10-11", "2026-10-12")
    found = findings_of(write_repo(tmp_path / "later", files, framework=toml(extra=ROSTER)))
    assert [f.check for f in found] == ["journal-day"] and "2026-10-11" in found[0].detail  # counted by journal-day
    files[MONTHLY] = GOOD_SESSION.replace("@ada", "@zed")
    found = findings_of(write_repo(tmp_path / "zed", files, framework=toml(extra=ROSTER)))
    assert "journal-author" in {f.check for f in found}  # checked by journal-author


def test_a_month_folder_that_is_not_a_month_and_a_folder_inside_one_are_findings(tmp_path: Path) -> None:
    root = write_repo(tmp_path, base_files())
    (root / "Docs/journal/2026-13").mkdir()
    (root / "Docs/journal/2026-10/deeper").mkdir(parents=True)
    (root / "Docs/journal/attic").mkdir()  # not named like a month: left alone
    found = findings_of(root)
    assert sorted(f.location for f in found) == ["Docs/journal/2026-10/deeper", "Docs/journal/2026-13"]
    assert all(f.check == "journal-index" for f in found)


def test_a_new_form_file_two_folders_down_is_an_ordinary_document(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/journal/2026-10/deeper/2026-10-11-ada-0930.md"] = GOOD_SESSION
    found = findings_of(write_repo(tmp_path, files))
    assert {f.check for f in found} >= {"journal-index", "orphan"}  # the folder, and a document nothing links


def test_links_across_a_month_boundary_are_ordinary_relative_links(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/journal/2026-10/2026-10-30-ada-0900.md"] = GOOD_SESSION
    files["Docs/journal/2026-11/2026-11-01-ada-0900.md"] = GOOD_SESSION.replace(
        "**Summary:** Decided the thing.",
        "**Summary:** Decided the thing.\n**Preceded by:** [x](../2026-10/2026-10-30-ada-0900.md) and "
        f"[y](../{TODAY}-session-01.md).",
    )
    files["Docs/handoffs/CURRENT.md"] = files["Docs/handoffs/CURRENT.md"].replace(TODAY, "2026-11-01")
    assert findings_of(write_repo(tmp_path, files)) == []
    files["Docs/journal/2026-11/2026-11-01-ada-0900.md"] = files["Docs/journal/2026-11/2026-11-01-ada-0900.md"].replace(
        "../2026-10/2026-10-30-ada-0900.md", "2026-10-30-ada-0900.md"
    )
    assert [f.check for f in findings_of(write_repo(tmp_path / "broken", files))] == ["links"]


def test_an_unreal_day_at_the_top_is_one_finding_and_a_misplaced_file_is_skipped_by_journal_author(
    tmp_path: Path,
) -> None:
    """Two behaviours the review named: the ladder reports the unreal day before the placement, once; a misplaced
    new-form file is journal-index's alone, not journal-author's as well."""
    found = broken(
        tmp_path / "day", "journal-index", lambda f: f.__setitem__("Docs/journal/2026-02-30-ada-0930.md", "# x\n")
    )
    assert len(found) == 1 and "not a real day" in found[0].detail
    files = base_files()
    files["Docs/journal/2026-10-11-zed-0930.md"] = GOOD_SESSION.replace("@ada", "@zed")  # off the roster, misplaced
    found = findings_of(write_repo(tmp_path / "zed", files, framework=toml(extra=ROSTER)))
    assert [f.check for f in found] == ["journal-index"], [str(f) for f in found]


@pytest.mark.parametrize(
    "rel",
    ["Docs/journal/2026-10-12-ada-0900.md", "Docs/journal/2026-11/2026-10-12-ada-0900.md"],
    ids=["top", "wrong-month"],
)
def test_a_misplaced_new_form_file_does_not_count_for_the_handoffs_day(tmp_path: Path, rel: str) -> None:
    """Out of its place it is journal-index's finding and nothing else's evidence: the handoff dated to it still needs a
    session file where one belongs."""
    files = base_files()
    files[rel] = GOOD_SESSION
    files["Docs/handoffs/CURRENT.md"] = files["Docs/handoffs/CURRENT.md"].replace(TODAY, "2026-10-12")
    found = findings_of(write_repo(tmp_path, files))
    assert sorted(f.check for f in found) == ["journal-day", "journal-index"], [str(f) for f in found]


@pytest.mark.parametrize("name", ["notes.txt", "notes.MD", "image.png"])
def test_a_file_of_any_kind_but_a_session_file_in_a_month_folder_is_a_finding(tmp_path: Path, name: str) -> None:
    """The markdown corpus never sees a `.txt`; the month folder is listed from disk, as the board directory is."""
    files = base_files()
    files[MONTHLY] = GOOD_SESSION
    files["Docs/handoffs/CURRENT.md"] = files["Docs/handoffs/CURRENT.md"].replace(TODAY, "2026-10-11")
    root = write_repo(tmp_path, files)
    (root / "Docs/journal/2026-10" / name).write_text("stray\n", encoding="utf-8")
    found = findings_of(root)
    assert [(f.check, f.location) for f in found] == [("journal-index", f"Docs/journal/2026-10/{name}")], [
        str(f) for f in found
    ]


# --------------------------------------------------------------------------- extension-base: beside its base
def test_an_extension_beside_its_base_passes_and_needs_no_incoming_link(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/standards/one-project.md"] = _doc(body="Our rules.\n")  # nothing links it: reached through one.md
    assert checks_of(tmp_path, files) == []


@pytest.mark.parametrize(
    ("name", "base"),
    [
        ("Docs/standards/two-project.md", "two.md"),  # no base at all
        ("Docs/standards/oen-project.md", "oen.md"),  # misspelled: one.md is beside it, oen.md is not
        ("Docs/plan/one-project.md", "one.md"),  # the base is in another folder
        ("Docs/standards/one-project-project.md", "one-project.md"),  # an extension's name claims the nearest base
        ("Docs/notes/2026-10-29-new-project.md", "2026-10-29-new.md"),  # a slug that happens to end in -project
    ],
)
def test_an_extension_without_its_base_beside_it_is_a_finding_and_still_an_orphan(
    tmp_path: Path, name: str, base: str
) -> None:
    found = broken(tmp_path, "extension-base", lambda f: f.update({name: _doc()}), also=("orphan",))
    assert [(f.location, f.detail.split(",")[0]) for f in found] == [(name, f"extends {base}")]
    assert (
        "rename it so its name does not end in -project" in found[0].detail
    )  # the exit for a slug that is no extension


def test_the_match_is_case_exact_as_the_links_check_is(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/standards/One-project.md"] = _doc()  # claims One.md, which is not one.md
    found = broken(tmp_path, "extension-base", lambda f: f.update(files), also=("orphan",))
    assert found[0].detail.startswith("extends One.md")


def test_the_ledger_pair_passes_and_a_linked_extension_is_still_held_to_its_base(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/standards/failure-modes.md"] = _doc(body="[ours](failure-modes-project.md)\n")
    files["Docs/standards/failure-modes-project.md"] = _doc()
    files["Docs/README.md"] += "[ledger](standards/failure-modes.md)\n"
    assert checks_of(tmp_path / "pair", files) == []
    files["Docs/standards/x-project.md"] = _doc()
    files["Docs/README.md"] += "[x](standards/x-project.md)\n"  # linked, so not an orphan; still without its base
    found = checks_of(tmp_path / "linked", files)
    assert [(f.check, f.location) for f in found] == [("extension-base", "Docs/standards/x-project.md")]


def test_a_base_and_its_extension_that_link_only_each_other_are_both_orphans(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/standards/two.md"] = _doc(body="[ours](two-project.md)\n")  # nothing links two.md
    files["Docs/standards/two-project.md"] = _doc(body="[base](two.md)\n")
    found = checks_of(tmp_path, files)
    assert [(f.check, f.location) for f in found] == [
        ("orphan", "Docs/standards/two-project.md"),
        ("orphan", "Docs/standards/two.md"),
    ]


def test_an_extension_whose_base_cannot_be_read_is_the_corpus_checks_finding_not_this_ones(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/standards/one-project.md"] = _doc()
    root = write_repo(tmp_path, files)
    (root / "Docs/standards/one.md").write_bytes(b"\xff\xfe not utf-8")
    assert [f.check for f in findings_of(root)] == ["corpus"]


def test_a_login_ending_in_project_a_ticket_file_and_a_journal_file_are_not_extensions(tmp_path: Path) -> None:
    files = directory_board()
    files[f"{PEOPLE}/ada-project.md"] = _person()
    files["Docs/journal/2026-10/2026-10-11-ada-project-0930.md"] = GOOD_SESSION
    files[f"{BOARD_DIR}/2026-10-06-the-project.md"] = _ticket("next", "The project", "@ada", "Ready: queued")
    roster = ROSTER + '\n[[people]]\nlogin = "ada-project"\nname = "Ada P"\nrole = "owner"\n'
    assert checks_of(tmp_path / "clean", files, framework=toml(extra=roster)) == []
    files["Docs/journal/2026-10/notes-project.md"] = "stray\n"  # the journal's finding, not an extension's
    found = checks_of(tmp_path / "stray", files, framework=toml(extra=roster))
    assert [f.check for f in found] == ["journal-index"]


def test_a_document_outside_the_governed_directories_is_not_held_to_a_base(tmp_path: Path) -> None:
    files = base_files()
    files["notes/loose-project.md"] = "# Loose\n"
    assert checks_of(tmp_path, files) == []


# --------------------------------------------------------------------------- the ticket id: ticket-ref and ticket-kept
TICKET_ID = "2026-10-02-build-it"
DESIGN = "Docs/design/d.md"


def _board(*ids: str, prefix: str = "../plan/board/") -> str:
    return "**Board:** " + ", ".join(f"[`{i}`]({prefix}{i}.md)" for i in ids)


def _design(board: str | None, body: str = "") -> str:
    line = f"{board}\n" if board is not None else ""
    return f"# A design\n\n**Status:** Accepted.\n{line}\nDate: 2026-10-11.\n\n{body}## Terms introduced\n\nNone.\n"


def with_design(files: dict[str, str], board: str | None, rel: str = DESIGN, body: str = "") -> dict[str, str]:
    files[rel] = _design(board, body)
    files["Docs/README.md"] += f"[d]({posixpath.relpath(rel, 'Docs')})\n"
    return files


# ---- the shared readers
def test_a_file_header_is_its_lines_before_the_first_level_two_heading_outside_fences() -> None:
    text = "# T\n\n**Status:** Living.\n```\n**Board:** fenced\n```\n**Board:** x\n\n## Body\n\n**Board:** body\n"
    assert [line for _, line in cd.header_lines(text)] == ["# T", "", "**Status:** Living.", "**Board:** x", ""]


def test_an_entry_header_is_its_by_line_to_the_first_blank_line() -> None:
    text = (
        "# Session\n\n**Summary:** s\n\n### One\n**By:** @ada · **Agent:** none\n**Said by:** @ada\n**Board:** a\n\n"
        "Body.\n**Board:** body\n\n### Two\n\n**By:** @ada · **Agent:** none\n\n**Board:** after the blank\n"
    )
    headers = [[line for _, line in header] for header in cd.entry_headers(text)]
    assert headers == [
        ["**By:** @ada · **Agent:** none", "**Said by:** @ada", "**Board:** a"],
        ["**By:** @ada · **Agent:** none"],
    ]


@pytest.mark.parametrize(
    ("value", "links", "problems"),
    [
        ("[`a`](a.md)", [("`a`", "a.md")], []),
        ("[`a`](a.md), [`b`](b.md)", [("`a`", "a.md"), ("`b`", "b.md")], []),
        ("none (the first design, before the board)", [], []),
        ("none", [], ["say which ticket, or none (reason)"]),
        ("none ()", [], ["say which ticket, or none (reason)"]),
        ("the build ticket", [], ["say which ticket, or none (reason)"]),
    ],
)
def test_a_board_line_is_links_or_none_with_a_reason(value: str, links: list, problems: list) -> None:
    assert cd.board_refs(value) == (links, problems)


# ---- ticket-ref
def test_a_design_naming_its_ticket_by_id_passes(tmp_path: Path) -> None:
    assert checks_of(tmp_path, with_design(directory_board(), _board(TICKET_ID))) == []


def test_a_design_naming_two_tickets_or_none_with_a_reason_passes(tmp_path: Path) -> None:
    files = with_design(directory_board(), _board(TICKET_ID, "2026-10-03-then-this"))
    with_design(files, "**Board:** none (before the board)", "Docs/superpowers/plans/p.md")
    assert checks_of(tmp_path, files) == []


def test_a_design_spec_or_plan_with_no_board_line_is_a_finding(tmp_path: Path) -> None:
    for rel in (DESIGN, "Docs/superpowers/specs/s.md", "Docs/superpowers/plans/p.md"):
        found = broken_dir(tmp_path / posixpath.basename(rel), "ticket-ref", lambda f, r=rel: with_design(f, None, r))
        assert [(f.location, f.detail) for f in found] == [
            (rel, "no `**Board:**` line: name its ticket, or say none (reason)")
        ]


def _link_from_tickets(files: dict[str, str], *ids: str, target: str = "../../design/d.md") -> dict[str, str]:
    for ticket_id in ids:
        files[f"{BOARD_DIR}/{ticket_id}.md"] += f"\nLinks: [the design]({target})\n"
    return files


def test_a_missing_board_line_names_the_tickets_whose_files_link_the_document(tmp_path: Path) -> None:
    """#150: choosing a ticket by hand was most of an update's cost; the tickets that already link the document are
    named."""

    def mutate(f: dict[str, str]) -> None:
        with_design(f, None)
        _link_from_tickets(f, "2026-10-03-then-this", TICKET_ID)
        _link_from_tickets(f, "2026-10-04-stuck", target="../../design/d.md#a-section")  # a fragment is the same file

    found = broken_dir(tmp_path, "ticket-ref", mutate)
    assert [f.detail for f in found] == [
        "no `**Board:**` line: name its ticket, or say none (reason); tickets whose files link it: "
        "`2026-10-02-build-it`, `2026-10-03-then-this`, `2026-10-04-stuck`"
    ]


def test_the_old_board_line_names_the_linking_tickets_too(tmp_path: Path) -> None:
    def mutate(f: dict[str, str]) -> None:
        with_design(f, "Board: [the board](../README.md).")
        _link_from_tickets(f, TICKET_ID)

    found = broken_dir(tmp_path, "ticket-ref", mutate)
    assert [f.detail for f in found] == [
        f"write the ticket as **Board:** with its id; tickets whose files link it: `{TICKET_ID}`"
    ]


def test_a_link_in_a_tickets_code_block_or_to_another_file_is_not_a_hint(tmp_path: Path) -> None:
    def mutate(f: dict[str, str]) -> None:
        with_design(f, None)
        f[f"{BOARD_DIR}/{TICKET_ID}.md"] += "\n```\n[the design](../../design/d.md)\n```\n"
        _link_from_tickets(f, "2026-10-03-then-this", target="../../design/d.md.bak")
        _link_from_tickets(f, "2026-10-04-stuck", target="../../design/other/d.md")

    found = broken_dir(tmp_path, "ticket-ref", mutate, also=("links",))
    assert [f.detail for f in found] == ["no `**Board:**` line: name its ticket, or say none (reason)"]


def test_an_index_in_those_directories_needs_no_board_line(tmp_path: Path) -> None:
    files = directory_board()
    files["Docs/design/README.md"] = _doc(body="The designs.\n")
    files["Docs/README.md"] += "[designs](design/README.md)\n"
    assert checks_of(tmp_path, files) == []


def test_the_old_plain_board_line_is_a_finding_that_says_how_to_rewrite_it(tmp_path: Path) -> None:
    found = broken_dir(tmp_path, "ticket-ref", lambda f: with_design(f, "Board: [the board](../README.md)."))
    assert [f.detail for f in found] == ["write the ticket as **Board:** with its id"]


def test_a_board_link_to_no_ticket_file_is_a_finding(tmp_path: Path) -> None:
    found = broken_dir(tmp_path, "ticket-ref", lambda f: with_design(f, _board("2026-10-09-gone")), also=("links",))
    assert [f.detail for f in found] == ["names no ticket: ../plan/board/2026-10-09-gone.md"]


def test_a_board_link_to_a_file_that_is_not_a_ticket_is_a_finding(tmp_path: Path) -> None:
    found = broken_dir(tmp_path, "ticket-ref", lambda f: with_design(f, "**Board:** [`one`](../standards/one.md)"))
    assert [f.detail for f in found] == ["names no ticket: ../standards/one.md"]


def test_a_board_link_whose_text_is_not_the_id_is_a_finding(tmp_path: Path) -> None:
    for text in ("Build it", TICKET_ID, "`2026-10-02-build`"):
        line = f"**Board:** [{text}](../plan/board/{TICKET_ID}.md)"
        found = broken_dir(tmp_path / str(len(text)), "ticket-ref", lambda f, ln=line: with_design(f, ln))
        assert [f.detail for f in found] == [f"link text is not the ticket's id: `{TICKET_ID}`"]


def test_none_without_a_reason_or_a_line_naming_nothing_is_a_finding(tmp_path: Path) -> None:
    for value in ("none", "the build ticket"):
        found = broken_dir(
            tmp_path / str(len(value)), "ticket-ref", lambda f, v=value: with_design(f, f"**Board:** {v}")
        )
        assert [f.detail for f in found] == ["say which ticket, or none (reason)"]


def test_two_board_lines_in_one_header_are_a_finding(tmp_path: Path) -> None:
    found = broken_dir(tmp_path, "ticket-ref", lambda f: with_design(f, _board(TICKET_ID) + "\n" + _board(TICKET_ID)))
    assert [f.detail for f in found] == ["one `**Board:**` line, several tickets separated by commas"]


def test_a_board_line_in_a_body_or_a_fence_is_not_read(tmp_path: Path) -> None:
    body = "## Example\n\n**Board:** none\n\n```\n**Board:** [`x`](nowhere.md)\n```\n\n"
    assert checks_of(tmp_path, with_design(directory_board(), _board(TICKET_ID), body=body)) == []


ADR = "Docs/decisions/ADR-001-first.md"


def _adr(board: str) -> str:
    return f"# Title\n\n**Status:** Accepted. A document.\n{board}\n\nText.\n"


def test_an_adr_may_carry_a_board_line_and_it_is_checked(tmp_path: Path) -> None:
    assert checks_of(tmp_path / "absent", directory_board()) == []  # the base corpus's ADR has no line: optional there
    files = directory_board()
    files[ADR] = _adr(_board(TICKET_ID))
    assert checks_of(tmp_path / "good", files) == []
    found = broken_dir(tmp_path / "bad", "ticket-ref", lambda f: f.__setitem__(ADR, _adr("**Board:** none")))
    assert [(f.location, f.detail) for f in found] == [(ADR, "say which ticket, or none (reason)")]


SESSION = f"Docs/journal/{TODAY}-session-01.md"


def _session(board: str) -> str:
    return f"# Session 01\n\n### Work\n**By:** @ada · **Agent:** none\n{board}\n\nWork.\n"


def test_a_journal_entry_may_carry_a_board_line_in_its_header(tmp_path: Path) -> None:
    files = directory_board()
    files[SESSION] = _session(_board(TICKET_ID))
    assert checks_of(tmp_path / "good", files) == []
    found = broken_dir(tmp_path / "bad", "ticket-ref", lambda f: f.__setitem__(SESSION, _session("**Board:** none")))
    assert [(f.location, f.detail) for f in found] == [(SESSION, "say which ticket, or none (reason)")]


def test_a_hand_kept_board_has_no_ids_and_ticket_ref_stands_down(tmp_path: Path) -> None:
    assert checks_of(tmp_path, with_design(base_files(), None)) == []


# ---- the base, and ticket-kept
class FakeGit:
    """A runner for ``read_base``: ``answers`` maps the git arguments after ``git -C <root>`` to (exit, output)."""

    def __init__(
        self,
        answers: dict[tuple[str, ...], tuple[int, str]],
        *,
        missing: bool = False,
        raises: OSError | None = None,
    ) -> None:
        self.answers, self.missing, self.raises = answers, missing, raises

    def __call__(self, argv: list[str], *, stdin: bytes | None = None) -> tuple[int, str, str]:
        if self.missing:
            raise FileNotFoundError("git")
        if self.raises is not None:
            raise self.raises
        assert argv[:2] == ["git", "-C"], argv
        key = tuple(argv[3:])
        if key not in self.answers and key == TOPLEVEL:  # an empty runner is a directory that is no repository
            return 128, "", "fatal: not a git repository (or any of the parent directories): .git"
        if key not in self.answers and _subcommand(argv) == "grep":  # conflict-marker's search (#581)
            if TOPLEVEL in self.answers:
                return 1, "", ""  # a work tree in which no tracked file matched: the markdown is still read
            return 128, "", "fatal: not a git repository (or any of the parent directories): .git"
        if key not in self.answers and _subcommand(argv) == "ls-files":  # no file has a working-tree-encoding
            if TOPLEVEL in self.answers:
                return 0, "", ""
            return 128, "", "fatal: not a git repository (or any of the parent directories): .git"
        if key not in self.answers and _subcommand(argv) == "check-attr":  # every path at git's default size
            names = [name for name in (stdin or b"").split(b"\0") if name]
            return 0, "".join(f"{name.decode()}\0conflict-marker-size\0unspecified\0" for name in names), ""
        code, out = self.answers.get(key, (1, ""))  # anything else unanswered is absent, as a --quiet query is
        return code, out, "" if code == 0 else f"fatal: {' '.join(key)}"


TOPLEVEL = ("rev-parse", "--show-toplevel")


def _work_tree(root: Path, extra: dict[str, tuple[int, str]] | None = None) -> dict[tuple[str, ...], tuple[int, str]]:
    answers = {
        TOPLEVEL: (0, f"{root.resolve().as_posix()}\n"),
        ("rev-parse", "--verify", "--quiet", "HEAD"): (0, "a1\n"),
    }
    for key, value in (extra or {}).items():
        answers[tuple(key.split("|"))] = value
    return answers


LS = f"{BOARD_DIR}/2026-10-02-build-it.md\n{BOARD_DIR}/README.md\n{BOARD_DIR}/2026-10-03-then-this.md\n"
CI_LS = f"ls-tree|--name-only|origin/main|--|{BOARD_DIR}/"


def _ci(workspace: Path) -> dict[str, str]:
    """The environment of a pull request's job on CI whose checkout is ``workspace``."""
    return {"GITHUB_BASE_REF": "main", "GITHUB_WORKSPACE": str(workspace)}


def test_in_ci_the_base_is_origin_and_the_base_ref(tmp_path: Path) -> None:
    base = cd.read_base(tmp_path, BOARD_DIR, _ci(tmp_path), FakeGit(_work_tree(tmp_path, {CI_LS: (0, LS)})))
    assert base.tickets == frozenset({"2026-10-02-build-it", "2026-10-03-then-this"})
    assert "origin/main" in base.note


def test_in_ci_a_base_git_cannot_read_stops_the_run_and_says_to_fetch_it(tmp_path: Path) -> None:
    with pytest.raises(cd.BaseError, match="fetch-depth: 0"):
        cd.read_base(tmp_path, BOARD_DIR, _ci(tmp_path), FakeGit(_work_tree(tmp_path)))


def test_locally_the_base_is_the_merge_base_with_the_default_branch(tmp_path: Path) -> None:
    answers = _work_tree(
        tmp_path,
        {
            "symbolic-ref|--quiet|--short|refs/remotes/origin/HEAD": (0, "origin/main\n"),
            "merge-base|HEAD|origin/main": (0, "abc123\n"),
            f"ls-tree|--name-only|abc123|--|{BOARD_DIR}/": (0, LS),
        },
    )
    base = cd.read_base(tmp_path, BOARD_DIR, {}, FakeGit(answers))
    assert base.tickets == frozenset({"2026-10-02-build-it", "2026-10-03-then-this"})


def test_locally_with_no_origin_head_the_branch_main_is_the_default(tmp_path: Path) -> None:
    answers = _work_tree(
        tmp_path,
        {
            "rev-parse|--verify|--quiet|main": (0, "def456\n"),
            "merge-base|HEAD|main": (0, "def456\n"),
            f"ls-tree|--name-only|def456|--|{BOARD_DIR}/": (0, ""),
        },
    )
    base = cd.read_base(tmp_path, BOARD_DIR, {"GITHUB_BASE_REF": ""}, FakeGit(answers))  # empty: not a pull request
    assert base.tickets == frozenset()  # a base from before the board's directory form has no tickets: not an error


@pytest.mark.parametrize("case", ["git missing", "not a work tree", "not the top", "no default branch"])
def test_with_no_base_ticket_kept_is_skipped_and_says_why(tmp_path: Path, case: str) -> None:
    git, why = {
        "git missing": (FakeGit({}, missing=True), "git could not be run"),
        "not a work tree": (FakeGit({}), "not a git work tree"),
        "not the top": (FakeGit(_work_tree(tmp_path.parent)), "not the top of its work tree"),
        "no default branch": (FakeGit(_work_tree(tmp_path)), "no default branch"),
    }[case]
    base = cd.read_base(tmp_path, BOARD_DIR, {}, git)
    assert base.tickets is None and why in base.note


def _kept(tmp: Path, base_tickets: frozenset[str] | None) -> list[cd.Finding]:
    ctx = cd.load_context(write_repo(tmp, directory_board()))
    return cd.check_ticket_kept(dataclasses.replace(ctx, base_tickets=base_tickets))


def test_a_ticket_on_the_base_still_in_the_tree_or_a_new_ticket_passes(tmp_path: Path) -> None:
    assert _kept(tmp_path, frozenset({"2026-10-02-build-it"})) == []
    assert _kept(tmp_path / "none", None) == []


def test_a_ticket_on_the_base_gone_from_the_tree_is_a_finding(tmp_path: Path) -> None:
    found = _kept(tmp_path, frozenset({"2026-10-02-build-it", "2026-10-01-renamed-since"}))
    assert [(f.check, f.location, f.detail) for f in found] == [
        (
            "ticket-kept",
            f"{BOARD_DIR}/2026-10-01-renamed-since.md",
            "ticket `2026-10-01-renamed-since` is on the base and gone: a ticket id never changes once on main",
        )
    ]


def test_main_prints_the_skip_and_stops_on_a_base_it_cannot_read(tmp_path: Path, capsys) -> None:
    write_repo(tmp_path, directory_board())
    assert cd.main([str(tmp_path)], env={}, git=FakeGit({})) == 0
    assert "ticket-kept: skipped: " in capsys.readouterr().out
    assert cd.main([str(tmp_path)], env=_ci(tmp_path), git=FakeGit(_work_tree(tmp_path))) == 2
    assert "fetch-depth: 0" in capsys.readouterr().err


def test_main_finds_a_renamed_ticket_against_the_base(tmp_path: Path, capsys) -> None:
    write_repo(tmp_path, directory_board())
    git = FakeGit(_work_tree(tmp_path, {CI_LS: (0, f"{BOARD_DIR}/2026-10-01-the-old-name.md\n")}))
    assert cd.main([str(tmp_path)], env=_ci(tmp_path), git=git) == 1
    assert "[ticket-kept] Docs/plan/board/2026-10-01-the-old-name.md" in capsys.readouterr().out


def test_ticket_artifacts_lists_every_kind_naming_a_ticket_and_nothing_from_a_body(tmp_path: Path) -> None:
    files = with_design(directory_board(), _board(TICKET_ID))
    body = "## B\n\n" + _board("2026-10-03-then-this") + "\n\n"
    with_design(files, _board(TICKET_ID, prefix="../../plan/board/"), "Docs/superpowers/specs/s.md", body=body)
    files[ADR] = _adr(_board(TICKET_ID))
    files[SESSION] = _session(_board(TICKET_ID))
    artifacts = cd.ticket_artifacts(cd.load_context(write_repo(tmp_path, files)))
    assert artifacts == {TICKET_ID: [ADR, DESIGN, SESSION, "Docs/superpowers/specs/s.md"]}


def test_in_ci_a_repository_other_than_the_checkout_is_read_as_a_local_one(tmp_path: Path) -> None:
    """A job that builds a repository inside the runner (the day-0 run) has GITHUB_BASE_REF set too, but no origin."""
    made = tmp_path / "made"
    made.mkdir()
    answers = _work_tree(made, {"rev-parse|--verify|--quiet|main": (0, "a1\n"), "merge-base|HEAD|main": (0, "a1\n")})
    answers[("ls-tree", "--name-only", "a1", "--", f"{BOARD_DIR}/")] = (0, "")
    base = cd.read_base(made, BOARD_DIR, _ci(tmp_path), FakeGit(answers))
    assert base.tickets == frozenset() and "merge base with main" in base.note


@pytest.mark.parametrize("case", ["git missing", "not a work tree", "git fails"])
def test_in_ci_any_git_failure_stops_the_run_instead_of_skipping(tmp_path: Path, case: str) -> None:
    git = {
        "git missing": FakeGit({}, missing=True),
        "not a work tree": FakeGit({}),
        "git fails": FakeGit(_work_tree(tmp_path, {CI_LS: (128, "")})),
    }[case]
    with pytest.raises(cd.BaseError):
        cd.read_base(tmp_path, BOARD_DIR, _ci(tmp_path), git)


@pytest.mark.parametrize(
    ("extra", "outcome"),
    [
        ({"rev-parse|--verify|--quiet|HEAD": (1, "")}, "no commit yet"),
        ({"rev-parse|--verify|--quiet|main": (0, "a1\n"), "merge-base|HEAD|main": (1, "")}, "no common ancestor"),
        ({"rev-parse|--verify|--quiet|main": (0, "a1\n"), "merge-base|HEAD|main": (128, "")}, "error"),
        ({"symbolic-ref|--quiet|--short|refs/remotes/origin/HEAD": (128, "")}, "error"),
        ({"rev-parse|--verify|--quiet|main": (0, "a1\n"), "merge-base|HEAD|main": (0, "b2\n")}, "error"),  # ls-tree
    ],
)
def test_locally_an_absent_answer_skips_and_any_other_git_failure_is_an_error(
    tmp_path: Path, extra: dict[str, tuple[int, str]], outcome: str
) -> None:
    git = FakeGit(_work_tree(tmp_path, extra))
    if outcome == "error":
        with pytest.raises(cd.BaseError):
            cd.read_base(tmp_path, BOARD_DIR, {}, git)
    else:
        base = cd.read_base(tmp_path, BOARD_DIR, {}, git)
        assert base.tickets is None and outcome in base.note


def test_a_one_page_board_with_no_readable_base_is_skipped_even_in_ci(tmp_path: Path, capsys) -> None:
    """A shallow checkout of a board that was always one page: no `fetch-depth: 0`, and no exit 2."""
    write_repo(tmp_path, base_files())
    assert cd.main([str(tmp_path)], env=_ci(tmp_path), git=FakeGit(_work_tree(tmp_path))) == 0
    assert "ticket-kept: skipped: the board is one page" in capsys.readouterr().out


def test_a_one_page_board_whose_base_has_tickets_is_a_ticket_kept_finding(tmp_path: Path, capsys) -> None:
    """Deleting every ticket file must not turn the check off: the base still has them."""
    write_repo(tmp_path, base_files())
    git = FakeGit(_work_tree(tmp_path, {CI_LS: (0, f"{BOARD_DIR}/2026-10-01-the-old-name.md\n")}))
    assert cd.main([str(tmp_path)], env=_ci(tmp_path), git=git) == 1
    assert "[ticket-kept] Docs/plan/board/2026-10-01-the-old-name.md" in capsys.readouterr().out


@pytest.mark.parametrize("error", [TimeoutError("git did not answer"), PermissionError("denied")])
def test_locally_a_git_that_fails_to_run_other_than_missing_is_an_error(tmp_path: Path, error: OSError) -> None:
    with pytest.raises(cd.BaseError):
        cd.read_base(tmp_path, BOARD_DIR, {}, FakeGit({}, raises=error))


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_with_real_git_a_ticket_renamed_on_a_branch_is_found(tmp_path: Path, capsys) -> None:
    write_repo(tmp_path, directory_board())

    def git(*args: str) -> None:
        cmd = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.org", *args]
        subprocess.run(cmd, check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-q", "-m", "tickets")
    git("checkout", "-q", "-b", "work")
    assert cd.main([str(tmp_path)], env={}) == 0
    assert "ticket-kept: skipped" not in capsys.readouterr().out
    git("mv", f"{BOARD_DIR}/2026-10-03-then-this.md", f"{BOARD_DIR}/2026-10-03-then-that.md")
    git("commit", "-q", "-m", "rename")
    assert cd.main([str(tmp_path)], env={}) == 1
    assert f"[ticket-kept] {BOARD_DIR}/2026-10-03-then-this.md" in capsys.readouterr().out


# ---- journal-branch (#303): the branch's own commits touch a journal file
CODE = "src/thing.py"
DIFF = "diff|--name-only|-z|{base}...HEAD"
AUTHORS = "log|--no-merges|--format=%an|{base}..HEAD"
STAGED = "diff|--cached|--name-only|--diff-filter=d|-z"  # a staged deletion is not a staged entry
BOT = "dependabot[bot]"


def _branch(tmp: Path, changed: set[str] | None, authors: set[str] = frozenset({"Ada"}), **kw: str) -> list[cd.Finding]:
    files = base_files()
    assert SESSION in files  # the corpus has one session file, which a branch may or may not have written
    ctx = cd.load_context(write_repo(tmp, files, framework=toml(**kw)))
    changed = None if changed is None else frozenset(changed)
    ctx = dataclasses.replace(ctx, branch_changed=changed, branch_authors=frozenset(authors))
    return cd.check_journal_branch(ctx)


def test_a_branch_whose_commits_touch_no_journal_file_is_a_finding(tmp_path: Path) -> None:
    found = _branch(tmp_path, {CODE, "README.md"})
    assert [(f.check, f.location) for f in found] == [("journal-branch", "Docs/journal")]
    assert "2 file(s)" in found[0].detail and "another session's" in found[0].detail


def test_a_branch_that_adds_or_edits_a_session_file_passes(tmp_path: Path) -> None:
    assert _branch(tmp_path, {CODE, SESSION}) == []


@pytest.mark.parametrize(
    "changed",
    [
        {CODE, "Docs/journal/README.md"},  # the index is not a session file
        {CODE, "Docs/journal/2026-10-01-session-01.md"},  # deleted on the branch: not in the tree
        {CODE, "Docs/journal/notes.md"},
        {CODE, "Docs/elsewhere/2026-10-11-session-01.md"},  # session-shaped, outside the journal
    ],
    ids=["index-only", "deleted-session", "stray-file", "outside-the-journal"],
)
def test_only_a_session_file_in_the_tree_and_in_its_place_counts(tmp_path: Path, changed: set[str]) -> None:
    assert len(_branch(tmp_path, changed)) == 1


@pytest.mark.parametrize("changed", [None, set()], ids=["no-base", "no-commits"])
def test_with_no_base_or_no_commits_journal_branch_is_silent(tmp_path: Path, changed: set[str] | None) -> None:
    assert _branch(tmp_path, changed) == []


def test_with_the_journal_module_off_journal_branch_is_silent(tmp_path: Path) -> None:
    assert _branch(tmp_path, {CODE}, journal="off") == []


def test_a_branch_only_a_bot_wrote_needs_no_journal_file(tmp_path: Path) -> None:
    assert _branch(tmp_path, {"uv.lock"}, {BOT}) == []


@pytest.mark.parametrize("authors", [{BOT, "Ada"}, {"Dependabot"}, {"dependabot[bot] "}, set()])
def test_a_person_on_the_branch_or_a_name_like_a_bots_is_held_to_it(tmp_path: Path, authors: set[str]) -> None:
    assert len(_branch(tmp_path, {"uv.lock"}, authors)) == 1


def test_the_bots_exempt_from_the_journal_are_the_ones_whose_signoff_ci_accepts() -> None:
    import check_commit_msg as ccm

    assert cd.BOT_AUTHORS == ccm.BOTS


def test_in_ci_the_base_carries_what_the_branch_changed_and_who_wrote_it(tmp_path: Path) -> None:
    answers = _work_tree(
        tmp_path,
        {
            CI_LS: (0, LS),
            DIFF.format(base="origin/main"): (0, f"{CODE}\0Docs/a b.md\0"),
            AUTHORS.format(base="origin/main"): (0, "Ada Example\nAda Example\ndependabot[bot]\n"),
        },
    )
    base = cd.read_base(tmp_path, BOARD_DIR, _ci(tmp_path), FakeGit(answers))
    assert base.changed == frozenset({CODE, "Docs/a b.md"})
    assert base.authors == frozenset({"Ada Example", BOT})


def test_locally_the_branch_is_read_against_the_merge_base(tmp_path: Path) -> None:
    answers = _work_tree(
        tmp_path,
        {
            "symbolic-ref|--quiet|--short|refs/remotes/origin/HEAD": (0, "origin/main\n"),
            "merge-base|HEAD|origin/main": (0, "abc123\n"),
            f"ls-tree|--name-only|abc123|--|{BOARD_DIR}/": (0, LS),
            DIFF.format(base="abc123"): (0, ""),
            AUTHORS.format(base="abc123"): (0, ""),
        },
    )
    base = cd.read_base(tmp_path, BOARD_DIR, {}, FakeGit(answers))
    assert base.changed == frozenset() and base.authors == frozenset()  # on the default branch: nothing of its own


@pytest.mark.parametrize(
    ("staged", "found"),
    [
        ({SESSION}, 0),  # the commit being made brings the entry: the hook lets it through
        ({CODE}, 1),  # staged code is not an entry
        ({"Docs/journal/stray.md"}, 1),  # nor is a staged file that is not a session file in its place
        ({"Docs/journal/2026-01/2026-01-01-gone-0000.md"}, 1),  # nor a staged deletion: it is not in the tree
        (set(), 1),
    ],
)
def test_a_staged_session_file_answers_a_branch_whose_commits_brought_none(
    tmp_path: Path, staged: set[str], found: int
) -> None:
    # A branch with one commit and no entry could never commit one: the hook judged the commits alone (0.12.0).
    ctx = cd.load_context(write_repo(tmp_path, base_files()))
    ctx = dataclasses.replace(
        ctx, branch_changed=frozenset({CODE}), branch_authors=frozenset({"Ada"}), branch_staged=frozenset(staged)
    )
    assert len(cd.check_journal_branch(ctx)) == found


def test_staged_work_alone_is_not_a_branch_with_commits(tmp_path: Path) -> None:
    ctx = cd.load_context(write_repo(tmp_path, base_files()))
    ctx = dataclasses.replace(ctx, branch_changed=frozenset(), branch_staged=frozenset({CODE}))
    assert cd.check_journal_branch(ctx) == []  # quiet until the first commit, as before


def test_the_base_carries_what_is_staged(tmp_path: Path) -> None:
    local = {
        "symbolic-ref|--quiet|--short|refs/remotes/origin/HEAD": (0, "origin/main\n"),
        "merge-base|HEAD|origin/main": (0, "abc123\n"),
        f"ls-tree|--name-only|abc123|--|{BOARD_DIR}/": (0, LS),
        DIFF.format(base="abc123"): (0, f"{CODE}\0"),
        AUTHORS.format(base="abc123"): (0, "Ada\n"),
    }
    answers = _work_tree(tmp_path, {**local, STAGED: (0, "Docs/a b.md\0x.py\0")})
    assert cd.read_base(tmp_path, BOARD_DIR, {}, FakeGit(answers)).staged == frozenset({"Docs/a b.md", "x.py"})
    # git gave no answer about the index: nothing is staged, and the commits are judged as they are
    base = cd.read_base(tmp_path, BOARD_DIR, {}, FakeGit(_work_tree(tmp_path, local)))
    assert base.staged == frozenset() and base.changed == frozenset({CODE})


def test_a_git_that_fails_on_the_index_stops_the_run(tmp_path: Path) -> None:
    answers = _work_tree(
        tmp_path,
        {
            CI_LS: (0, LS),
            DIFF.format(base="origin/main"): (0, ""),
            AUTHORS.format(base="origin/main"): (0, ""),
            STAGED: (128, ""),
        },
    )
    with pytest.raises(cd.BaseError, match="--cached"):
        cd.read_base(tmp_path, BOARD_DIR, _ci(tmp_path), FakeGit(answers))


def test_a_branch_git_cannot_describe_is_unknown_not_empty(tmp_path: Path) -> None:
    base = cd.read_base(tmp_path, BOARD_DIR, _ci(tmp_path), FakeGit(_work_tree(tmp_path, {CI_LS: (0, LS)})))
    assert base.changed is None  # the diff gave no answer: journal-branch is silent, never satisfied by a guess


def test_with_no_base_the_branch_is_unknown(tmp_path: Path) -> None:
    assert cd.read_base(tmp_path, BOARD_DIR, {}, FakeGit({})).changed is None


def test_a_git_that_fails_on_the_branch_stops_the_run(tmp_path: Path) -> None:
    answers = _work_tree(tmp_path, {CI_LS: (0, LS), DIFF.format(base="origin/main"): (128, "")})
    with pytest.raises(cd.BaseError, match="diff"):
        cd.read_base(tmp_path, BOARD_DIR, _ci(tmp_path), FakeGit(answers))


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_with_real_git_a_branch_with_no_journal_file_is_found_and_one_with_it_passes(tmp_path: Path, capsys) -> None:
    write_repo(tmp_path, base_files())

    def git(*args: str) -> None:
        cmd = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.org", *args]
        subprocess.run(cmd, check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    assert cd.main([str(tmp_path)], env={}) == 0  # on the default branch: no commits of its own
    git("checkout", "-q", "-b", "work")
    (tmp_path / "notes with a space.txt").write_text("x\n", encoding="utf-8")
    assert cd.main([str(tmp_path)], env={}) == 0  # not committed yet: the journal is written before the commit
    git("add", "-A")
    git("commit", "-q", "-m", "work")
    capsys.readouterr()
    assert cd.main([str(tmp_path)], env={}) == 1
    assert "[journal-branch] Docs/journal: this branch's commits change 1 file(s)" in capsys.readouterr().out
    session = tmp_path / SESSION
    session.write_text(session.read_text(encoding="utf-8") + "\nMore, from this branch.\n", encoding="utf-8")
    git("rm", "-q", "--cached", SESSION)
    assert cd.main([str(tmp_path)], env={}) == 1  # staged for deletion, its copy still in the tree: no entry
    git("reset", "-q", "--", SESSION)
    assert cd.main([str(tmp_path)], env={}) == 1  # written and not staged: the commit would not bring it
    git("add", SESSION)
    assert cd.main([str(tmp_path)], env={}) == 0  # staged: what the pre-commit hook sees of the commit being made
    git("commit", "-q", "-m", "journal")
    assert cd.main([str(tmp_path)], env={}) == 0


@pytest.mark.parametrize(
    ("value", "links", "problems"),
    [
        ("[`a`](<a b.md>)", [("`a`", "a b.md")], []),
        ('[`a`](a.md "the ticket")', [("`a`", "a.md")], []),
        ("none (a (nested) reason)", [], []),
    ],
)
def test_a_board_line_reads_angle_destinations_titles_and_nested_reasons(
    value: str, links: list, problems: list
) -> None:
    assert cd.board_refs(value) == (links, problems)


def test_a_setext_heading_ends_a_file_header_and_any_heading_ends_an_entry_header() -> None:
    text = "# T\n\n**Status:** Living.\n\nBody\n----\n\n**Board:** body\n"
    assert [line for _, line in cd.header_lines(text)] == ["# T", "", "**Status:** Living.", ""]
    entry = "# S\n\n### One\n**By:** @ada · **Agent:** none\n## Day two\n**Board:** body\n"
    assert [[line for _, line in h] for h in cd.entry_headers(entry)] == [["**By:** @ada · **Agent:** none"]]


# --------------------------------------------------------------------------- landed-docs (#297)
LANDED_ID = "2026-09-30-done-thing"
OPEN_ID = "2026-10-02-build-it"
PLAN = "Docs/superpowers/plans/p.md"


def _landed_doc(status: str = "Accepted.", body: str = "", board: str | None = None) -> str:
    """A plan whose ``**Board:**`` line names the landed ticket unless ``board`` says otherwise."""
    line = _board(LANDED_ID, prefix="../../plan/board/") if board is None else board
    return f"# A plan\n\n**Status:** {status}\n{line}\n\nDate: 2026-10-11.\n\n{body}## Terms introduced\n\nNone.\n"


def landed_docs(tmp: Path, text: str, *, tickets: dict[str, str] | None = None) -> list[cd.Finding]:
    """Every finding on the directory-form corpus with ``text`` as its one plan; anything but landed-docs fails."""
    files = directory_board()
    files.update(tickets or {})
    files[PLAN] = text
    files["Docs/README.md"] += "[p](superpowers/plans/p.md)\n"
    found = findings_of(write_repo(tmp, files))
    assert {f.check for f in found} <= {"landed-docs"}, [str(f) for f in found]
    return found


def test_a_plan_whose_ticket_landed_and_says_nothing_open_passes(tmp_path: Path) -> None:
    assert landed_docs(tmp_path, _landed_doc("Accepted. Landed 2026-10-01 as #12.", "- [x] task one\n\n")) == []


@pytest.mark.parametrize("phrase", ["in review", "In Review", "in progress", "being built", "in  review"])
def test_a_status_that_says_the_work_is_open_after_its_ticket_landed_is_a_finding(tmp_path: Path, phrase: str) -> None:
    found = landed_docs(tmp_path, _landed_doc(f"Accepted. Built 2026-10-01, {phrase}: tasks 1 to 7 done."))
    assert [f.location for f in found] == [f"{PLAN}:3"]
    said = " ".join(phrase.split())  # reported with single spaces, however it was wrapped
    assert f"`{said}`" in found[0].detail and f"`{LANDED_ID}`" in found[0].detail and "Landed" in found[0].detail


def test_the_phrase_is_found_on_a_later_line_of_the_status_paragraph(tmp_path: Path) -> None:
    found = landed_docs(tmp_path, _landed_doc("Accepted. Built 2026-10-01,\nstill in review."))
    assert [f.location for f in found] == [f"{PLAN}:4"]


def test_the_status_paragraph_ends_at_the_next_header_line_and_at_a_blank_line(tmp_path: Path) -> None:
    board = _board(LANDED_ID, prefix="../../plan/board/")
    text = (
        f"# A plan\n\n**Status:** Accepted.\n{board}\n**Reviewed:** it was in review for a day.\n\n"
        "The work was in progress for a week, on `feat/thing`.\n\n## Terms introduced\n\nNone.\n"
    )
    assert landed_docs(tmp_path, text) == []


@pytest.mark.parametrize(
    "words",
    ["on `feat/c3b-2-render-cross-check`", "on the branch `c3b`", "on branch `c3b`", "on `template-update/v0.11.5`"],
)
def test_a_status_that_names_the_branch_after_its_ticket_landed_is_a_finding(tmp_path: Path, words: str) -> None:
    found = landed_docs(tmp_path, _landed_doc(f"Accepted. Built 2026-10-01 {words}."))
    assert [f.location for f in found] == [f"{PLAN}:3"]
    assert "branch" in found[0].detail and words.split("`")[1] in found[0].detail


@pytest.mark.parametrize(
    "words",
    ["on `main`", "on `tools/check_docs.py`", "on `Docs/plan/`", "`feat/thing` was its branch", "based on feat/thing"],
)
def test_what_is_not_a_branch_after_on_is_not_a_finding(tmp_path: Path, words: str) -> None:
    assert landed_docs(tmp_path, _landed_doc(f"Accepted. Built 2026-10-01 {words}.")) == []


@pytest.mark.parametrize(
    "status",
    [
        "Accepted. Built 2026-10-01 on `feat/thing`; landed 2026-10-02 as #12.",
        "Accepted; built on the branch `c3b`, landed as [#12](https://example.org/pull/12) and tagged `v0.3.0`.",
        "Accepted by the merge of #11; built 2026-10-01 on `feat/thing`, its notes at the end; landed\n2026-10-02 as [#12](https://example.org/pull/12).",
        "Accepted. Built on `feat/thing`, LANDED as #12.",
        "Accepted. Built on `feat/thing`; landed as [PR #12](https://example.org/pull/12).",
        "Accepted. Built on `feat/thing` and landed as PR #12.",
        "Accepted. Built on `feat/thing`, then landed as pull request #12.",
        'Accepted. Built on `feat/thing` ("the renderer"); landed as #12.',  # a quotation that closes before it
        "Accepted. Built on `feat/thing`; it's landed as #12.",  # a contraction that is no negation
    ],
)
def test_a_branch_named_before_the_status_says_it_landed_as_a_number_is_history(tmp_path: Path, status: str) -> None:
    # #346: "built on `x`; landed as #N" says how the work landed, which is what the finding asks for
    assert landed_docs(tmp_path, _landed_doc(status)) == []


@pytest.mark.parametrize(
    ("status", "said"),
    [
        ("Accepted. Built on `feat/thing`; landed.", "feat/thing"),  # no number
        ("Accepted. Built on `feat/thing`; landed 2026-10-02.", "feat/thing"),
        ("Accepted. Landed as #12; the rest continues on `feat/more`.", "feat/more"),  # named after it landed
        ("Accepted. Built on `feat/thing`. Not landed. Filed as #9.", "feat/thing"),  # another sentence's number
        ("Accepted. Built on `feat/thing`; `landed as #12` is what it will say.", "feat/thing"),  # in a code span
        ("Accepted. Built on `feat/thing`; landed as number 12.", "feat/thing"),
        ("Accepted. Built on `feat/thing`; unlanded as #12.", "feat/thing"),
        # the fresh review's: the landing is another sentence's, or is not a landing
        ("Accepted. Step 2 continues on `feat/more`. Step 1 landed as #12.", "feat/more"),
        ("Accepted. Open on the branch `wip`. Unrelated: the design landed as #3.", "wip"),
        ("Accepted. Built on `feat/thing`; not landed as #12.", "feat/thing"),
        ("Accepted. Built on `feat/thing`; it has not yet landed as #12.", "feat/thing"),
        ("Accepted. Work is on `feat/thing`; to be landed as #12.", "feat/thing"),
        ("Accepted. Work is on `feat/thing` and will be landed as #12 next week.", "feat/thing"),
        ("Accepted. Work is on `feat/thing`; never landed as #12, which was closed.", "feat/thing"),
        ("Accepted. Resume on `feat/thing`: what landed as #12 was reverted in #13.", "feat/thing"),
        ("Accepted. Still open on `feat/thing`, unlike the spec, which landed as #12.", "feat/thing"),
        ("Accepted. Built on `feat/thing` <!-- landed as #12 -->.", "feat/thing"),
        ('Accepted. Built on `feat/thing`; "landed as #12" is what it should say.', "feat/thing"),
        ("Accepted. Built on `feat/thing`; see [why](https://example.org/landed as #12).", "feat/thing"),
        ("Accepted. Built on `feat/thing`; landed on the board as #7 of the queue.", "feat/thing"),
        ("Accepted. Built on `feat/thing`; if landed as #12 it closes.", "feat/thing"),
        # Copilot's, on the pull request: a quotation with a subject, and a contraction
        ('Accepted. Work on `feat/thing`; "Work landed as #12" is the desired status.', "feat/thing"),
        (
            "Accepted. Work on `feat/thing`; " + chr(0x201C) + "Work landed as #12" + chr(0x201D) + " is the aim.",
            "feat/thing",
        ),
        ("Accepted. Built on `feat/thing`; it hasn't landed as #12.", "feat/thing"),
        ("Accepted. Built on `feat/thing`; it hasn" + chr(0x2019) + "t landed as #12.", "feat/thing"),
        ("Accepted. Built on `feat/thing`; it wasn't landed as #12.", "feat/thing"),
        ("Accepted. Built on `feat/thing`; it cannot have landed as #12.", "feat/thing"),
    ],
)
def test_a_branch_is_still_a_finding_where_the_status_does_not_say_it_landed_as_a_number_after_it(
    tmp_path: Path, status: str, said: str
) -> None:
    found = landed_docs(tmp_path, _landed_doc(status))
    assert len(found) == 1 and f"`{said}`" in found[0].detail, [str(f) for f in found]


def test_each_branch_is_judged_by_its_own_sentence(tmp_path: Path) -> None:
    status = "Accepted. Built on `feat/a`; landed as #12. Follow-up on `feat/b`. That also landed as #13."
    found = landed_docs(tmp_path, _landed_doc(status))
    assert len(found) == 1 and "`feat/b`" in found[0].detail, [str(f) for f in found]


def test_a_status_that_says_it_landed_and_is_in_review_is_still_a_finding(tmp_path: Path) -> None:
    found = landed_docs(tmp_path, _landed_doc("Accepted. Built on `feat/thing`, in review; landed as #12."))
    assert len(found) == 1 and "`in review`" in found[0].detail


def test_a_long_status_of_landed_words_is_read_in_linear_time(tmp_path: Path) -> None:
    import time

    status = "Accepted. Built on `feat/thing`; " + "landed as " * 40_000
    started = time.perf_counter()
    assert len(landed_docs(tmp_path, _landed_doc(status))) == 1
    assert time.perf_counter() - started < 60.0


def test_one_status_line_with_a_phrase_and_a_branch_is_two_findings(tmp_path: Path) -> None:
    found = landed_docs(tmp_path, _landed_doc("Accepted. Built on `feat/thing`, in review."))
    assert len(found) == 2 and {f.location for f in found} == {f"{PLAN}:3"}


def test_a_plan_whose_ticket_has_not_landed_may_say_it_is_open(tmp_path: Path) -> None:
    board = _board(OPEN_ID, prefix="../../plan/board/")
    text = _landed_doc("Accepted. Built on `feat/thing`, in review.", "- [ ] task one\n\n", board)
    assert landed_docs(tmp_path, text) == []


def test_a_document_for_several_tickets_is_judged_once_every_ticket_has_landed(tmp_path: Path) -> None:
    text = _landed_doc("Accepted. In review.", board=_board(LANDED_ID, OPEN_ID, prefix="../../plan/board/"))
    assert landed_docs(tmp_path / "half", text) == []
    landed = {f"{BOARD_DIR}/{OPEN_ID}.md": _ticket("now", "Build it", "@ada", "Landed 2026-10-12 as #13")}
    found = landed_docs(tmp_path / "both", text, tickets=landed)
    assert len(found) == 1 and f"`{LANDED_ID}`" in found[0].detail and f"`{OPEN_ID}`" in found[0].detail


def test_a_document_that_names_no_ticket_is_not_judged(tmp_path: Path) -> None:
    text = _landed_doc("Accepted. In review.", "- [ ] task\n\n", "**Board:** none (a standing note)")
    assert landed_docs(tmp_path, text) == []


@pytest.mark.parametrize("status", ["Superseded by [d](../../README.md), in review.", "Abandoned while in review."])
def test_a_superseded_or_abandoned_document_keeps_its_history(tmp_path: Path, status: str) -> None:
    assert landed_docs(tmp_path, _landed_doc(status, "- [ ] never done\n\n")) == []


def test_unticked_boxes_after_the_ticket_landed_are_one_finding_that_counts_them(tmp_path: Path) -> None:
    body = "- [x] one\n- [ ] two\n  - [ ] two and a half\n> * [ ] quoted\n- [X] four\n\n"
    found = landed_docs(tmp_path, _landed_doc("Accepted. Landed as #12.", body))
    assert [f.location for f in found] == [PLAN]
    assert "3 unticked" in found[0].detail and "line 9" in found[0].detail and f"`{LANDED_ID}`" in found[0].detail
    assert "(not done: " in found[0].detail


def test_an_unticked_box_that_says_why_and_one_in_a_fence_are_not_findings(tmp_path: Path) -> None:
    body = (
        "- [ ] the review *(not done: the change was 40 lines)*\n- [ ] ported (Not done: no second forge)\n\n"
        "```\n- [ ] an example\n```\n\nWrite `- [ ]` for a task.\n\n"
    )
    assert landed_docs(tmp_path, _landed_doc("Accepted. Landed as #12.", body)) == []


def test_the_reason_may_be_on_a_later_line_of_the_item_and_not_past_its_end(tmp_path: Path) -> None:
    wrapped = "- [ ] 8. the real read, by hand, a long task\n      that wraps *(not done: it needs the instance)*\n\n"
    assert landed_docs(tmp_path / "in", _landed_doc("Accepted. Landed as #12.", wrapped)) == []
    for n, after in enumerate(
        ("- [ ] one\n- [x] two (not done: x)\n\n", "- [ ] one\n\n(not done: x)\n\n", "- [ ] one\n1. (not done: x)\n\n")
    ):
        found = landed_docs(tmp_path / f"past{n}", _landed_doc("Accepted. Landed as #12.", after))
        assert len(found) == 1 and "1 unticked" in found[0].detail, after


def test_a_proposed_document_whose_ticket_landed_is_a_finding(tmp_path: Path) -> None:
    found = landed_docs(tmp_path, _landed_doc("Proposed (with its spec)."))
    assert [f.location for f in found] == [f"{PLAN}:3"]
    assert "`Proposed`" in found[0].detail and "`Accepted`" in found[0].detail and f"`{LANDED_ID}`" in found[0].detail


def test_a_proposed_document_whose_ticket_is_open_is_not_a_finding(tmp_path: Path) -> None:
    board = _board(OPEN_ID, prefix="../../plan/board/")
    assert landed_docs(tmp_path, _landed_doc("Proposed.", board=board)) == []


def test_not_done_with_no_reason_does_not_excuse_a_box(tmp_path: Path) -> None:
    found = landed_docs(tmp_path, _landed_doc("Accepted. Landed as #12.", "- [ ] the review (not done: )\n\n"))
    assert len(found) == 1 and "1 unticked" in found[0].detail


def test_a_ticket_reference_that_reaches_no_ticket_is_left_to_ticket_ref(tmp_path: Path) -> None:
    files = directory_board()
    files[PLAN] = _landed_doc("Accepted. In review.", board="**Board:** [`gone`](../../plan/board/gone.md)")
    files["Docs/README.md"] += "[p](superpowers/plans/p.md)\n"
    found = findings_of(write_repo(tmp_path, files))
    assert {f.check for f in found} == {"ticket-ref", "links"} or {f.check for f in found} == {"ticket-ref"}


def test_an_adr_and_a_journal_entry_that_name_a_landed_ticket_are_not_judged(tmp_path: Path) -> None:
    files = directory_board()
    board = _board(LANDED_ID, prefix="../plan/board/")
    files["Docs/decisions/ADR-001-first.md"] = f"# ADR\n\n**Status:** Accepted, in review.\n{board}\n\n- [ ] x\n"
    assert findings_of(write_repo(tmp_path, files)) == []


def test_a_hand_kept_board_has_no_ticket_ids_so_the_check_stands_down(tmp_path: Path) -> None:
    files = with_glossary(base_files())
    files[PLAN] = "# P\n\n**Status:** Accepted, in review.\n\n- [ ] x\n\n## Terms introduced\n\nNone.\n"
    files["Docs/README.md"] += "[p](superpowers/plans/p.md)\n"
    ctx = cd.load_context(write_repo(tmp_path, files))
    assert cd.check_landed_docs(ctx) == []


def test_a_plan_with_no_status_line_is_left_to_the_status_check(tmp_path: Path) -> None:
    board = _board(LANDED_ID, prefix="../../plan/board/")
    files = directory_board()
    files[PLAN] = f"# P\n\n{board}\n\nIn review.\n\n## Terms introduced\n\nNone.\n"
    ctx = cd.load_context(write_repo(tmp_path, files))
    assert cd.check_landed_docs(ctx) == []


def test_a_document_that_could_not_be_read_is_passed_over(tmp_path: Path) -> None:
    files = directory_board()
    root = write_repo(tmp_path, files)
    (root / PLAN).parent.mkdir(parents=True, exist_ok=True)
    (root / PLAN).write_bytes(b"# P\n\n**Status:** Accepted, in review \xff\xfe\n")
    ctx = cd.load_context(root)
    assert cd.check_landed_docs(ctx) == []
    assert "corpus" in {f.check for f in cd.run(ctx)}


@pytest.mark.parametrize(
    ("status", "line", "said"),
    [
        ("Accepted. Built 2026-10-01, still in\nreview.", 3, "`in review`"),
        ("Accepted. Built 2026-10-01 on\n`feat/thing`.", 3, "`feat/thing`"),
        ("Accepted. Built 2026-10-01 on the\nbranch `c3b`.", 3, "`c3b`"),
        ("Accepted.\nLanded, then being\nbuilt again.", 4, "`being built`"),
    ],
)
def test_a_claim_wrapped_over_two_lines_is_found_on_the_line_it_starts(
    tmp_path: Path, status: str, line: int, said: str
) -> None:
    found = landed_docs(tmp_path, _landed_doc(status))
    assert [f.location for f in found] == [f"{PLAN}:{line}"] and said in found[0].detail


def test_a_wrapped_claim_in_a_block_quote_is_found(tmp_path: Path) -> None:
    board = _board(LANDED_ID, prefix="../../plan/board/")
    text = f"# A plan\n\n> **Status:** Accepted, in\n> review.\n\n{board}\n\n## Terms introduced\n\nNone.\n"
    found = landed_docs(tmp_path, text)
    assert [f.location for f in found] == [f"{PLAN}:3"]


def test_records_are_not_judged_when_terms_dirs_is_wide_enough_to_hold_them(tmp_path: Path) -> None:
    files = directory_board()
    board = _board(LANDED_ID, prefix="../plan/board/")
    files["Docs/decisions/ADR-001-first.md"] = f"# ADR\n\n**Status:** Proposed, in review.\n{board}\n\n- [ ] x\n"
    session = "Docs/journal/2026-10/2026-10-11-ada-0930.md"
    month = _board(LANDED_ID, prefix="../../plan/board/")
    files[session] = f"# Session\n\n**Status:** Proposed, in review.\n{month}\n\n- [ ] x\n"
    top = _board(LANDED_ID, prefix="plan/board/")
    files["Docs/notes.md"] = f"# N\n\n**Status:** Proposed.\n{top}\n"
    root = write_repo(tmp_path, files, framework=toml(extra='[docs]\nterms_dirs = ["Docs"]\n'))
    found = cd.check_landed_docs(cd.load_context(root))
    assert [f.location for f in found] == ["Docs/notes.md:3"]


# --------------------------------------------------------------------------- status_exempt, read the other way round
DEFAULT_EXEMPT = fc.DocsConfig().status_exempt[0]


def exempting(*paths: str) -> str:
    """A ``framework.toml`` whose ``status_exempt`` is the framework's default entry and ``paths``."""
    listed = ", ".join(f'"{p}"' for p in (DEFAULT_EXEMPT, *paths))
    return toml(extra=f"[docs]\nstatus_exempt = [{listed}]\n")


def linked(files: dict[str, str], **docs: str) -> dict[str, str]:
    """``files`` with each ``Docs/<name>.md`` added and linked from the docs map, so only its status is in question."""
    for name, body in docs.items():
        files[f"Docs/{name}.md"] = body
        files["Docs/README.md"] += f"[{name}]({name}.md)\n"
    return files


def test_the_base_corpus_needs_its_default_exemption(tmp_path: Path) -> None:
    # The control for every test below: the default entry's document has no status line, so the entry is needed.
    ctx = cd.load_context(write_repo(tmp_path, base_files(), framework=exempting()))
    assert [(e.path, e.state, e.default) for e in cd.status_exemptions(ctx)] == [(DEFAULT_EXEMPT, "needed", True)]
    assert cd.run(ctx) == [] and cd.exemption_warnings(ctx) == []


def test_a_status_exempt_entry_that_names_no_file_is_a_finding(tmp_path: Path) -> None:
    found = checks_of(tmp_path, base_files(), framework=exempting("Docs/gone.md"))
    assert [(f.check, f.location) for f in found] == [("status", "Docs/gone.md")]
    assert found[0].detail == (
        "is in status_exempt but names no markdown file the check reads (the spelling is exact); remove it from the "
        "list"
    )


@pytest.mark.parametrize(
    "entry",
    [
        "docs/standards/one.md",  # the file is there under another spelling: it was never exempt by this one
        "Docs/standards",  # a folder
        "Docs/notes.txt",  # not markdown
    ],
)
def test_an_entry_that_never_took_anything_out_is_the_same_finding(tmp_path: Path, entry: str) -> None:
    files = {**base_files(), "Docs/notes.txt": "plain\n"}
    found = checks_of(tmp_path, files, framework=exempting(entry))
    assert [(f.check, f.location) for f in found] == [("status", entry)]


def test_an_unreadable_exempt_file_is_not_called_missing(tmp_path: Path) -> None:
    root = write_repo(tmp_path, linked(base_files(), old="x"), framework=exempting("Docs/old.md"))
    (root / "Docs/old.md").write_bytes(b"\xff\xfe")
    ctx = cd.load_context(root)
    assert [f for f in cd.run(ctx) if f.check == "status"] == []  # the corpus check reports it
    assert cd.exemption_warnings(ctx) == []  # and what cannot be read is not called unneeded either
    assert [e.state for e in cd.status_exemptions(ctx) if e.path == "Docs/old.md"] == ["unreadable"]
    assert "  cannot be read, so it was not checked (1)" in cd.exempt_report(ctx)


def test_an_entry_in_a_folder_that_cannot_be_listed_is_not_called_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = linked(base_files())
    files["Docs/locked/old.md"] = "# Old\n\nNo status.\n"
    files["Docs/README.md"] += "[old](locked/old.md)\n"
    root = write_repo(tmp_path, files, framework=exempting("Docs/locked/old.md"))
    control = cd.load_context(root)
    assert [e.state for e in cd.status_exemptions(control) if e.path == "Docs/locked/old.md"] == ["needed"]
    real = os.scandir

    def refusing(where="."):
        if str(where).replace("\\", "/").endswith("Docs/locked"):
            raise PermissionError(13, "Permission denied", str(where))
        return real(where)

    monkeypatch.setattr(os, "scandir", refusing)
    ctx = cd.load_context(root)
    assert "Docs/locked" in ctx.unreadable and not ctx.has("Docs/locked/old.md")  # the folder, not the file
    assert [e.state for e in cd.status_exemptions(ctx) if e.path == "Docs/locked/old.md"] == ["unreadable"]
    assert [f for f in cd.check_status(ctx) if f.location == "Docs/locked/old.md"] == []
    assert cd.exemption_warnings(ctx) == []


def test_an_entry_that_keeps_a_wrong_copy_of_the_status_unread_is_needed_and_says_where(tmp_path: Path) -> None:
    # The document has its line, so `status` asks nothing of it; but the entry also stops `status-copy` reading what
    # other documents say its status is, and removing the entry would turn the run red there.
    one = "Docs/standards/one.md"
    wrong = base_files()
    wrong["Docs/README.md"] += "[one](standards/one.md) (Proposed)\n"
    ctx = cd.load_context(write_repo(tmp_path / "wrong", wrong, framework=exempting(one)))
    assert cd.run(ctx) == [] and cd.exemption_warnings(ctx) == []
    (entry,) = [e for e in cd.status_exemptions(ctx) if e.path == one]
    assert entry.state == "needed" and len(entry.reasons) == 1, entry
    assert (
        entry.reasons[0].startswith("status-copy: Docs/README.md:") and f"{cd._COPY_BESIDE} {one}, " in entry.reasons[0]
    )
    bare = findings_of(write_repo(tmp_path / "bare", wrong, framework=exempting()))
    assert [f"{f.check}: {f.location}: {f.detail}" for f in bare] == list(entry.reasons)  # the report said exactly this
    # the ordinary run reads the copies only for an entry it would otherwise warn of, and reaches the same verdict
    quick = {e.path: e.state for e in cd.status_exemptions(ctx, every_reason=False)}
    assert quick == {e.path: e.state for e in cd.status_exemptions(ctx)}
    # the control: a copy that agrees holds nothing back, and a wrong copy of another document is not this entry's
    right = base_files()
    right["Docs/README.md"] += "[one](standards/one.md) (Accepted)\n"
    agreed = cd.load_context(write_repo(tmp_path / "right", right, framework=exempting(one)))
    assert [e.state for e in cd.status_exemptions(agreed) if e.path == one] == ["unneeded"]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("# Old\n\nNo status here.\n", "status: no `**Status:**` line"),
        ("# Old\n\n**Status:** Approved.\n", "status: status 'Approved' is not one of"),
        ("# Old\n\n**Status:** Superseded.\n", "status: Superseded, but the line does not say by what"),
        ("# Old\n\n**Status:** Living.\n" + "\n" * 14 + "**Status:** Accepted.\n", "single-status: declares"),
    ],
)
def test_an_entry_a_check_still_needs_is_neither_a_finding_nor_a_warning(
    tmp_path: Path, body: str, reason: str
) -> None:
    root = write_repo(tmp_path, linked(base_files(), old=body), framework=exempting("Docs/old.md"))
    ctx = cd.load_context(root)
    assert cd.run(ctx) == [] and cd.exemption_warnings(ctx) == []
    (entry,) = [e for e in cd.status_exemptions(ctx) if e.path == "Docs/old.md"]
    assert entry.state == "needed" and len(entry.reasons) == 1 and entry.reasons[0].startswith(reason), entry
    # the same document without its entry is refused for that reason: the entry is what holds it back
    bare = write_repo(tmp_path / "bare", linked(base_files(), old=body), framework=exempting())
    assert [f"{f.check}: {f.detail}".startswith(reason) for f in findings_of(bare)] == [True]


@pytest.mark.parametrize(
    "entry",
    [
        "Docs/standards/one.md",  # governed, and it has its status line: the entry holds nothing back
        "README.md",  # outside every governed directory: it was never asked for a status
        f"Docs/journal/{TODAY}-session-01.md",  # a session file: exempt by what it is
    ],
)
def test_an_entry_that_holds_nothing_back_is_a_warning_and_the_run_still_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], entry: str
) -> None:
    root = write_repo(tmp_path, base_files(), framework=exempting(entry))
    ctx = cd.load_context(root)
    assert cd.run(ctx) == []
    assert [e.state for e in cd.status_exemptions(ctx) if e.path == entry] == ["unneeded"]
    assert cd.main([str(root)]) == 0
    out = capsys.readouterr().out
    assert f"status: warning: {entry}: " in out and "status_exempt" in out and "no drift" in out
    assert out.count("warning") == 1  # the default entry, which a check needs, is not warned about


def test_a_document_that_loses_its_line_again_after_its_entry_is_removed_is_refused(tmp_path: Path) -> None:
    # What the warning is for (#408): while the entry stays, the document can lose its status with no finding.
    lost = {"Docs/standards/one.md": "# One\n\nNo status any more.\n"}
    kept = write_repo(tmp_path / "kept", {**base_files(), **lost}, framework=exempting("Docs/standards/one.md"))
    assert findings_of(kept) == []
    removed = write_repo(tmp_path / "removed", {**base_files(), **lost}, framework=exempting())
    assert [(f.check, f.location) for f in findings_of(removed)] == [("status", "Docs/standards/one.md")]


def test_the_default_entry_is_never_reported_as_missing_or_unneeded(tmp_path: Path) -> None:
    # A repository did not write the default, so it is not told to remove it: with no decisions index at all...
    ctx = cd.load_context(write_repo(tmp_path / "a", base_files()))
    gone = dataclasses.replace(
        ctx,
        files=tuple(f for f in ctx.files if f != DEFAULT_EXEMPT),
        texts={k: v for k, v in ctx.texts.items() if k != DEFAULT_EXEMPT},
    )
    assert [e.state for e in cd.status_exemptions(gone)] == ["missing"]
    assert cd.check_status(gone) == [] and cd.exemption_warnings(gone) == []
    assert cd.exempt_report(gone) == [
        "status_exempt: 1 entry",
        "  the framework's default, with nothing to hold back here: nothing to do (1)",
        f"    {DEFAULT_EXEMPT}",
    ]
    # ...and with an index that carries a status line of its own.
    files = base_files()
    files[DEFAULT_EXEMPT] = files[DEFAULT_EXEMPT].replace("# Decisions\n", "# Decisions\n\n**Status:** Living.\n")
    has = cd.load_context(write_repo(tmp_path / "b", files))
    assert [e.state for e in cd.status_exemptions(has)] == ["unneeded"]
    assert cd.run(has) == [] and cd.exemption_warnings(has) == []
    assert cd.exempt_report(has) == [
        "status_exempt: 1 entry",
        "  the framework's default, with nothing to hold back here: nothing to do (1)",
        f"    {DEFAULT_EXEMPT}",
    ]  # not "remove"


def test_the_ordinary_run_does_not_read_the_copies_when_no_entry_depends_on_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Measured: two extra passes of status-copy over every document cost a second on a repository of some hundred.
    # An entry is asked for with two passes over the documents that name its file, and only when it has to be.
    calls: list[int] = []
    real = cd.check_status_copy
    monkeypatch.setattr(cd, "check_status_copy", lambda ctx, only=None: calls.append(1) or real(ctx, only))
    needed = cd.load_context(
        write_repo(tmp_path / "a", linked(base_files(), old="# O\n"), framework=exempting("Docs/old.md"))
    )
    assert cd.exemption_warnings(needed) == [] and calls == []
    idle = cd.load_context(write_repo(tmp_path / "b", base_files(), framework=exempting("Docs/standards/one.md")))
    assert len(cd.exemption_warnings(idle)) == 1 and len(calls) == 2
    del calls[:]
    assert cd.exempt_report(needed) and len(calls) == 4  # the report gives every reason: two entries, two each


def test_an_empty_exemption_list_has_nothing_to_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    files = base_files()
    files[DEFAULT_EXEMPT] = files[DEFAULT_EXEMPT].replace("# Decisions\n", "# Decisions\n\n**Status:** Living.\n")
    root = write_repo(tmp_path, files, framework=toml(extra="[docs]\nstatus_exempt = []\n"))
    ctx = cd.load_context(root)
    assert cd.status_exemptions(ctx) == [] and cd.run(ctx) == [] and cd.exemption_warnings(ctx) == []
    assert cd.main(["--exempt-report", str(root)]) == 0
    assert capsys.readouterr().out.splitlines() == ["status_exempt: 0 entries"]


def test_the_exempt_report_says_what_each_entry_holds_back_grouped_by_reason(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = linked(
        base_files(),
        a="# A\n\n**Status:** Approved.\n",
        b="# B\n\n**Status:** Approved by the owner.\n",
        c="# C\n\n**Status:** Draft.\n",
        d="# D\n\nNothing.\n",
    )
    entries = ("Docs/a.md", "Docs/b.md", "Docs/c.md", "Docs/d.md", "Docs/gone.md", "Docs/standards/one.md")
    root = write_repo(tmp_path, files, framework=exempting(*entries))
    before = (root / "framework.toml").read_bytes()
    assert cd.main([str(root)]) == 1  # the entry that names no file is a finding of the ordinary run
    ordinary = capsys.readouterr().out
    assert "[status] Docs/gone.md: " in ordinary and "status: warning: Docs/standards/one.md: " in ordinary
    assert cd.main(["--exempt-report", str(root)]) == 0  # the report changes no verdict and has none of its own
    out = capsys.readouterr().out.splitlines()
    assert (root / "framework.toml").read_bytes() == before
    words = "|".join(cd.STATUS_WORDS)
    window = cd.STATUS_WINDOW
    assert out == [
        "status_exempt: 7 entries",
        f"  status: no `**Status:**` line in the first {window} lines (2)",
        f"    {DEFAULT_EXEMPT}  (the framework's default)",
        "    Docs/d.md",
        f"  status: status 'Approved' is not one of {words} (2)",
        "    Docs/a.md",
        "    Docs/b.md",
        "  holds no finding back: remove the entry (1)",
        "    Docs/standards/one.md",
        "  names no markdown file the check reads: remove the entry (1)",
        "    Docs/gone.md",
        f"  status: status 'Draft' is not one of {words} (1)",
        "    Docs/c.md",
    ]


def test_the_exempt_report_cannot_run_on_a_bad_configuration_and_takes_the_flag_in_any_place(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = write_repo(tmp_path, base_files(), framework=exempting())
    assert cd.main([str(root), "--exempt-report"]) == 0
    assert cd.main(["-v", "--exempt-report", str(root)]) == 0
    assert capsys.readouterr().out.count("status_exempt: 1 entry\n") == 2
    assert cd.main(["--exempt-report", "--no-such-flag", str(root)]) == 2
    assert "--exempt-report" in capsys.readouterr().err  # the usage line names the flag
    (root / "framework.toml").write_text("this is not toml = = =", encoding="utf-8")
    assert cd.main(["--exempt-report", str(root)]) == 2
    assert "cannot run" in capsys.readouterr().err


def test_an_entry_is_not_called_missing_when_the_root_itself_cannot_be_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The walk records the root as ".", which is no prefix of any path: every entry would be "missing", with the
    # advice to remove entries nobody could look at.
    old = "Docs/standards/old.md"
    files = linked(base_files())
    files[old] = "# Old\n\nNo status.\n"
    files["Docs/README.md"] += "[old](standards/old.md)\n"
    root = write_repo(tmp_path, files, framework=exempting(old))
    real = os.scandir

    def refusing(where="."):
        if Path(where).resolve() == root.resolve():
            raise PermissionError(13, "Permission denied", str(where))
        return real(where)

    monkeypatch.setattr(os, "scandir", refusing)
    ctx = cd.load_context(root)
    assert "." in ctx.unreadable and not ctx.has(old)
    assert [e.state for e in cd.status_exemptions(ctx) if e.path == old] == ["unreadable"]
    assert not [f for f in cd.check_status(ctx) if "status_exempt" in f.detail]
    assert cd.exemption_warnings(ctx) == []


def test_two_entries_that_share_a_table_row_are_each_read_with_the_other_still_exempt(tmp_path: Path) -> None:
    # status-copy reads a table cell beside the ONE governed link of its row. With the whole list emptied the row has
    # two governed links and is not read, so both entries looked idle; but removing either alone leaves one governed
    # link, and the run goes red. Each entry is asked for with the others in place, which is what removing it does.
    one, two = "Docs/standards/one.md", "Docs/standards/two.md"
    files = base_files()
    files[two] = files[one].replace("One", "Two")
    files["Docs/README.md"] += "[two](standards/two.md)\n\n| Documents | Status |\n| --- | --- |\n"
    files["Docs/README.md"] += "| [one](standards/one.md) [two](standards/two.md) | Proposed |\n"
    ctx = cd.load_context(write_repo(tmp_path / "both", files, framework=exempting(one, two)))
    assert cd.run(ctx) == [] and cd.exemption_warnings(ctx) == []
    states = {e.path: e for e in cd.status_exemptions(ctx)}
    assert states[one].state == states[two].state == "needed"
    quick = {e.path: e.state for e in cd.status_exemptions(ctx, every_reason=False)}
    assert quick[one] == quick[two] == "needed"
    for removed, kept in ((one, two), (two, one)):
        alone = findings_of(write_repo(tmp_path / removed.rsplit("/", 1)[1], files, framework=exempting(kept)))
        told = [f"{f.check}: {f.location}: {f.detail}" for f in alone]
        assert told and told == list(states[removed].reasons), (removed, told)
    # the control: with both removed the row has two governed links and is not read, as before
    assert findings_of(write_repo(tmp_path / "neither", files, framework=exempting())) == []


def test_a_copy_is_found_when_the_link_to_the_entry_is_percent_encoded(tmp_path: Path) -> None:
    # Only documents that name the entry's file are read again for it; a link may spell that name encoded.
    spaced = "Docs/standards/my one.md"
    files = base_files()
    files[spaced] = files["Docs/standards/one.md"]
    files["Docs/README.md"] += "[mine](standards/my%20one.md) (Proposed)\n"
    ctx = cd.load_context(write_repo(tmp_path, files, framework=exempting(spaced)))
    assert [e.state for e in cd.status_exemptions(ctx, every_reason=False) if e.path == spaced] == ["needed"]


def test_a_copy_is_found_when_the_link_encodes_a_character_nothing_requires_encoding(tmp_path: Path) -> None:
    # status-copy decodes a link's target, so %6Fne.md is one.md to it; the filter must not look for the two
    # spellings it would write itself, or the entry is called unneeded and removing it turns the run red.
    one = "Docs/standards/one.md"
    files = base_files()
    # in a document that names the file no other way: the index's own link would have it read anyway
    files["Docs/handoffs/CURRENT.md"] += "[again](../standards/%6Fne.md) (Proposed)\n"
    assert "one.md" not in files["Docs/handoffs/CURRENT.md"]
    ctx = cd.load_context(write_repo(tmp_path / "exempt", files, framework=exempting(one)))
    assert cd.run(ctx) == [] and cd.exemption_warnings(ctx) == []
    for every in (True, False):
        assert [e.state for e in cd.status_exemptions(ctx, every_reason=every) if e.path == one] == ["needed"]
    # the control: without the entry the copy is a finding, so "needed" is the checks' own answer
    alone = findings_of(write_repo(tmp_path / "alone", files, framework=exempting()))
    assert [f.check for f in alone] == ["status-copy"], alone


# --------------------------------------------------------------------------- the pipeline's best: the ticket gains
# (the design *Tickets take the pipeline's best*, 1.1 to 1.6). Each rule below has a test that breaks exactly it on the
# directory-form corpus, and a ticket with none of the new lines passes every one of them.
FEATURE = f"{BOARD_DIR}/2026-10-06-the-feature.md"
FEATURE_DIR = f"{BOARD_DIR}/2026-10-06-the-feature"
NEW_RULES = (
    "ticket-status",
    "ticket-depends",
    "ticket-criteria",
    "ticket-proof",
    "ticket-question",
    "ticket-log",
    "ticket-parent",
    "ticket-field",
)
TICKET_LAYER = """
[[ticket_field]]
name = "Attempts"
module = "ai-studio"
sections = ["now", "blocked"]
form = "integer"

[[ticket_field]]
name = "Lane"
module = "ai-studio"
sections = ["now"]
form = "choice"
choices = ["art", "code"]

[[ticket_kind]]
name = "feature-epic"
module = "ai-studio"

[[child_ids]]
module = "ai-studio"
pattern = "<PREFIX>-NNN-<slug>"
"""


def tickets_broken(
    tmp: Path,
    expected: str,
    mutate: Callable[[dict[str, str]], None],
    *,
    framework: str | None = None,
    also: tuple[str, ...] = (),
) -> list[cd.Finding]:
    """``broken_dir`` with a ``framework.toml``: the findings come from ``expected`` (and ``also``, for a break that is
    two rules at once) alone; returns ``expected``'s."""
    files = directory_board()
    if framework is not None and "[[people]]" in framework:
        files[AUTHORED] = GOOD_SESSION  # a roster holds the journal to it
    mutate(files)
    found = findings_of(write_repo(tmp, files, framework=framework))
    assert found, f"no finding at all; the {expected} check did not fire"
    assert {f.check for f in found} == {expected, *also}, [str(f) for f in found]
    return [f for f in found if f.check == expected]


def passes(tmp: Path, mutate: Callable[[dict[str, str]], None], *, framework: str | None = None) -> None:
    files = directory_board()
    if framework is not None and "[[people]]" in framework:
        files[AUTHORED] = GOOD_SESSION
    mutate(files)
    found = findings_of(write_repo(tmp, files, framework=framework))
    assert found == [], [str(f) for f in found]


def test_a_ticket_with_every_new_line_and_section_passes(tmp_path: Path) -> None:
    def full(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-07-full.md"] = _ticket(
            "now",
            "Full",
            "@ada",
            "Landed as #90: every line",
            "**Kind:** feature\n**Depends on:** [`2026-09-30-done-thing`](2026-09-30-done-thing.md)\n"
            "**Pull request:** [#90](https://github.com/o/r/pull/90)\n**Proof:** `tests/test_x.py::test_y`\n"
            "**Rules:** `PY-LOG-002`\n**Tests:** `TC-012`, `TC-013`\n**Question:** @ada: none left?\n",
            "## Acceptance criteria\n\n- [x] it works\n\n"
            "## Activity log\n\n- 2026-10-07 14:05 | @ada | Landed | Done.\n",
        )

    passes(tmp_path, full, framework=toml(extra=ROSTER))


def test_a_free_text_state_on_an_old_ticket_is_a_ticket_status_finding_that_names_the_word(tmp_path: Path) -> None:
    """0.18.0 ends the grace of 0.16.0's 1.1: a ticket written before the statuses, with none of the new lines, fails on
    a `State` that opens with free text, as a ticket in the new form does, and the finding names the status to write.
    Every other rule that reads a missing line still passes it."""
    found = findings_of(write_repo(tmp_path, free_text_board()))
    assert [f for f in found if f.check in NEW_RULES and f.check != "ticket-status"] == [], [str(f) for f in found]
    status = {f.location.rsplit("/", 1)[-1]: f.detail for f in found if f.check == "ticket-status"}
    assert set(status) == {f"{name}.md" for name in FREE_TEXT_STATES}, status  # not the gate, not the landed ticket
    assert "`In progress` here" in status["2026-10-02-build-it.md"]
    assert "`Ready` here" in status["2026-10-03-then-this.md"]
    assert "`Draft` here" in status["2026-10-05-an-idea.md"]


def test_a_now_ticket_s_suggested_word_says_it_is_the_section_s_default_and_ready_if_nobody_started_it(
    tmp_path: Path,
) -> None:
    """#574: *Now* also holds tickets pulled forward and not started; `In progress` is only the section's default."""
    found = [f for f in findings_of(write_repo(tmp_path, free_text_board())) if f.check == "ticket-status"]
    now = [f.detail for f in found if f.location.endswith("2026-10-02-build-it.md")]
    assert len(now) == 1 and "the Now section's default; `Ready` if nobody has started it" in now[0], now
    others = [f.detail for f in found if not f.location.endswith("2026-10-02-build-it.md")]
    assert others and not any("section's default" in d for d in others), others


#: The ordinary run's count line pointed at the list with these words; it is gone.
TICKET_STATUS_LIST_HINT = f"tools/check_docs.py {cd.TICKET_STATUS_LIST}"


def test_the_ordinary_run_fails_on_each_free_text_state_and_prints_no_warning_or_count(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """0.18.0: the grace's warning, and the count line that folded it (the owner, 2026-12-07), are gone; each ticket is
    its own finding, and nothing says it passes for now."""
    root = write_repo(tmp_path, free_text_board())
    assert cd.main([str(root)], env={}, git=FakeGit({})) == 1
    out = capsys.readouterr().out
    assert out.count(f"[ticket-status] {BOARD_DIR}/") == len(FREE_TEXT_STATES), out
    assert "ticket-status: warning" not in out and "passes for now" not in out, out
    assert "says so in its notes" not in out and TICKET_STATUS_LIST_HINT not in out, out


def test_the_ticket_status_list_names_each_free_text_ticket_and_its_word_and_runs_no_other_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The 0.18.0 hand step's list: one line a ticket, the status to write in it, exit 0, and no verdict."""
    root = write_repo(tmp_path, free_text_board())
    assert cd.main([cd.TICKET_STATUS_LIST, str(root)], env={}, git=FakeGit({})) == 0
    listed = capsys.readouterr().out.splitlines()
    assert len(listed) == len(FREE_TEXT_STATES), listed
    assert all(line.startswith(f"ticket-status: {BOARD_DIR}/") for line in listed), listed
    assert not any("warning" in line or "passes for now" in line for line in listed), listed
    idea = next(line for line in listed if "2026-10-05-an-idea.md" in line)
    assert "`Draft` here" in idea and "'Iceboxed'" in idea, idea


#: The line ``--ticket-status-list`` gives a path in the board directory that could not be read, or the directory.
UNREAD_LINE = "ticket-status: {rel}: could not be read, so this list may be incomplete"
#: The hand step's stop line: no ticket is left to give a status.
NONE_LEFT = "ticket-status: no ticket opens its State with free text"


def _listed(root: Path, capsys: pytest.CaptureFixture[str]) -> list[str]:
    capsys.readouterr()
    assert cd.main([cd.TICKET_STATUS_LIST, str(root)], env={}, git=FakeGit({})) == 0
    return capsys.readouterr().out.splitlines()


def _refuse_listing(monkeypatch: pytest.MonkeyPatch, root: Path, rel: str) -> None:
    """``os.scandir`` refuses ``root / rel``, as a folder this account may not list does."""
    real, target = os.scandir, os.path.normcase(os.path.abspath(root / rel))

    def refusing(where: str | os.PathLike[str] = ".") -> object:
        if os.path.normcase(os.path.abspath(os.fspath(where))) == target:
            raise PermissionError(13, "Permission denied", os.fspath(where))
        return real(where)

    monkeypatch.setattr(os, "scandir", refusing)


UNREADABLE_TICKET = b"# X\n\n**Section:** now\n**Owner:** @ada\n**State:** Started \xff\n"


def test_the_ticket_status_list_names_a_ticket_it_cannot_read_and_never_says_none_is_left(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Round 1 of #629's review: the list read only the tickets it could read, so with one left that it could not, it
    said none was left, the hand step's stop line, while the ordinary run failed."""
    root = write_repo(tmp_path, directory_board())
    unread = f"{BOARD_DIR}/2026-10-11-bytes.md"
    (root / unread).write_bytes(UNREADABLE_TICKET)
    assert _listed(root, capsys) == [UNREAD_LINE.format(rel=unread)]


def test_the_ticket_status_list_names_a_board_whose_only_ticket_it_cannot_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Round 2: with no ticket file it could read, the board read as hand-kept, and the list said none was left."""
    files = {rel: text for rel, text in directory_board().items() if not rel.startswith(f"{BOARD_DIR}/")}
    root = write_repo(tmp_path, files)
    unread = f"{BOARD_DIR}/2026-10-11-bytes.md"
    (root / BOARD_DIR).mkdir(parents=True)
    (root / unread).write_bytes(UNREADABLE_TICKET)
    assert _listed(root, capsys) == [UNREAD_LINE.format(rel=unread)]


@pytest.mark.parametrize("refused", [BOARD_DIR, "Docs/plan"])  # the board directory, and a folder above it
def test_the_ticket_status_list_names_a_board_directory_it_cannot_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], refused: str
) -> None:
    """Round 2: a board directory this account cannot list was skipped, and the list said none was left."""
    root = write_repo(tmp_path, free_text_board())
    _refuse_listing(monkeypatch, root, refused)
    listed = _listed(root, capsys)
    assert UNREAD_LINE.format(rel=BOARD_DIR) in listed and NONE_LEFT not in listed, listed


def test_the_ticket_status_list_names_a_parent_s_folder_it_cannot_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A child ticket lives in its parent's folder, one level down: a folder there that cannot be listed has a line."""
    files = directory_board()
    folder = f"{BOARD_DIR}/2026-10-02-build-it"
    files[f"{folder}/2026-10-20-child.md"] = _ticket("now", "Child", "@ada", "In progress")
    root = write_repo(tmp_path, files)
    _refuse_listing(monkeypatch, root, folder)
    assert _listed(root, capsys) == [UNREAD_LINE.format(rel=folder)]


def test_the_ticket_status_list_names_a_child_ticket_it_cannot_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Round 3: a child ticket lives a level down, in its parent's folder; one that cannot be read has its line, so the
    list reads the board directory's whole tree, not only what is directly in it."""
    files = directory_board()
    files[f"{BOARD_DIR}/2026-10-02-build-it/2026-10-21-sibling.md"] = _ticket("now", "Sibling", "@ada", "In progress")
    root = write_repo(tmp_path, files)
    child = f"{BOARD_DIR}/2026-10-02-build-it/2026-10-20-child.md"
    (root / child).write_bytes(UNREADABLE_TICKET)
    assert _listed(root, capsys) == [UNREAD_LINE.format(rel=child)]


def test_once_every_ticket_opens_with_a_status_the_list_says_so_and_the_run_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The hand step's end: each ticket given its status (``directory_board()`` has them), the list says none left."""
    root = write_repo(tmp_path, directory_board())
    assert _listed(root, capsys) == [NONE_LEFT]
    assert cd.main([str(root)], env={}, git=FakeGit({})) == 0
    assert "ticket-status" not in capsys.readouterr().out


# ---- ticket-status
def test_a_free_text_state_on_a_ticket_in_the_new_form_is_a_ticket_status_finding(tmp_path: Path) -> None:
    def free(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-02-build-it.md"] = _ticket("now", "Build it", "@ada", "Started", "**Kind:** task\n")

    found = tickets_broken(tmp_path, "ticket-status", free)
    assert len(found) == 1 and "no ticket status" in found[0].detail and "`In progress` here" in found[0].detail
    assert "the Now section's default; `Ready` if nobody has started it" in found[0].detail  # #574, the finding too


@pytest.mark.parametrize(
    ("section", "state"),
    [("now", "Draft: an idea"), ("icebox", "In progress"), ("next", "Blocked on G1"), ("now", "In review")],
)
def test_a_status_that_does_not_fit_its_section_is_a_finding(tmp_path: Path, section: str, state: str) -> None:
    ok = state == "In review"  # the control: In review fits now

    def put(f: dict[str, str]) -> None:
        extra = ICEBOX_LINES if section == "icebox" else ""
        f[f"{BOARD_DIR}/2026-10-07-placed.md"] = _ticket(section, "Placed", "@ada", state, extra)

    if ok:
        passes(tmp_path, put)
        return
    found = tickets_broken(tmp_path, "ticket-status", put)
    assert len(found) == 1 and f"not {section}" in found[0].detail


@pytest.mark.parametrize("status", list(cd.TICKET_STATUSES))
def test_every_status_passes_in_every_section_it_fits(tmp_path: Path, status: str) -> None:
    for section in cd.TICKET_STATUSES[status]:
        if section == "gate":
            continue
        state = f"{status} as #5: fine" if status == "Landed" else f"{status}: fine"

        def put(f: dict[str, str], section: str = section, state: str = state) -> None:
            extra = ICEBOX_LINES if section == "icebox" else ""
            f[f"{BOARD_DIR}/2026-10-07-placed.md"] = _ticket(section, "Placed", "@ada", state, extra)

        passes(tmp_path / section, put)


def test_landed_outside_now_is_board_states_finding_not_a_second_one(tmp_path: Path) -> None:
    def landed(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-07-early.md"] = _ticket("next", "Early", "@ada", "Landed as #3")

    found = findings_of(write_repo(tmp_path, {**directory_board(), **_with(landed)}))
    assert [f.check for f in found] == ["board-state"], [str(f) for f in found]


def _with(mutate: Callable[[dict[str, str]], None]) -> dict[str, str]:
    files: dict[str, str] = {}
    mutate(files)
    return files


def test_a_gate_is_not_read_by_ticket_status(tmp_path: Path) -> None:
    def gate(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-01-first-gate.md"] = _ticket("gate", "G1", "none", "Draft, open", "**Decider:** @ada\n")

    passes(tmp_path, gate)


# ---- ticket-depends
def test_a_dependency_that_is_not_on_the_board_is_a_finding(tmp_path: Path) -> None:
    def missing(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-07-later.md"] = _ticket(
            "next", "Later", "@ada", "Ready", "**Depends on:** [the readme](../../../README.md)\n"
        )  # a file, and no ticket: a link to no file at all would be the links check's finding too

    found = tickets_broken(tmp_path, "ticket-depends", missing)
    assert len(found) == 1 and "nothing the board has" in found[0].detail


def test_dependencies_that_form_a_cycle_are_one_finding(tmp_path: Path) -> None:
    def cycle(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-07-a.md"] = _ticket(
            "next", "A", "@ada", "Ready", "**Depends on:** [b](2026-10-08-b.md)\n"
        )
        f[f"{BOARD_DIR}/2026-10-08-b.md"] = _ticket(
            "next", "B", "@ada", "Ready", "**Depends on:** [a](2026-10-07-a.md)\n"
        )

    found = tickets_broken(tmp_path, "ticket-depends", cycle)
    assert len(found) == 1 and "cycle" in found[0].detail, [str(f) for f in found]
    assert "`2026-10-07-a` -> `2026-10-08-b` -> `2026-10-07-a`" in found[0].detail


def test_a_ticket_that_depends_on_itself_is_a_cycle(tmp_path: Path) -> None:
    def itself(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-07-a.md"] = _ticket(
            "next", "A", "@ada", "Ready", "**Depends on:** [a](2026-10-07-a.md)\n"
        )

    assert "cycle" in tickets_broken(tmp_path, "ticket-depends", itself)[0].detail


def test_in_progress_before_a_dependency_landed_is_a_finding_and_after_it_passes(tmp_path: Path) -> None:
    def early(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-07-after.md"] = _ticket(
            "now", "After", "@ada", "In progress", "**Depends on:** [it](2026-10-02-build-it.md)\n"
        )

    found = tickets_broken(tmp_path / "early", "ticket-depends", early)
    assert len(found) == 1 and "before" in found[0].detail and "Build it" in found[0].detail

    def landed(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-07-after.md"] = _ticket(
            "now", "After", "@ada", "In progress", "**Depends on:** [done](2026-09-30-done-thing.md)\n"
        )

    passes(tmp_path / "landed", landed)

    def ready(f: dict[str, str]) -> None:  # not started: waiting for a dependency is what Ready means
        f[f"{BOARD_DIR}/2026-10-07-after.md"] = _ticket(
            "next", "After", "@ada", "Ready", "**Depends on:** [it](2026-10-02-build-it.md)\n"
        )

    passes(tmp_path / "ready", ready)


# ---- ticket-criteria
def test_a_landed_ticket_with_an_unticked_criterion_is_a_finding(tmp_path: Path) -> None:
    def unticked(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-07-shipped.md"] = _ticket(
            "now",
            "Shipped",
            "@ada",
            "Landed as #7",
            "**Proof:** the run\n",
            "## Acceptance criteria\n\n- [x] one\n- [ ] two\n",
        )

    found = tickets_broken(tmp_path, "ticket-criteria", unticked)
    assert len(found) == 1 and found[0].location == f"{BOARD_DIR}/2026-10-07-shipped.md:11"


def test_criteria_ticked_excused_or_on_an_open_ticket_pass(tmp_path: Path) -> None:
    def fine(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-07-shipped.md"] = _ticket(
            "now",
            "Shipped",
            "@ada",
            "Landed as #7",
            "**Proof:** the run\n",
            "## Acceptance criteria\n\n- [x] one\n- [ ] two *(not done: moved to #8)*\n",
        )
        f[f"{BOARD_DIR}/2026-10-08-open.md"] = _ticket(
            "now", "Open", "@ada", "In progress", "", "## Acceptance criteria\n\n- [ ] two\n"
        )

    passes(tmp_path, fine)


# ---- ticket-proof
def test_a_landed_ticket_in_the_new_form_without_proof_is_a_finding(tmp_path: Path) -> None:
    def unproven(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-07-shipped.md"] = _ticket("now", "Shipped", "@ada", "Landed as #7", "**Kind:** bug\n")

    found = tickets_broken(tmp_path, "ticket-proof", unproven)
    assert len(found) == 1 and "Proof" in found[0].detail


def test_a_landed_ticket_with_a_proof_line_or_in_the_old_form_passes(tmp_path: Path) -> None:
    def proven(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-07-shipped.md"] = _ticket(
            "now", "Shipped", "@ada", "Landed as #7", "**Kind:** bug\n**Proof:** `tests/test_x.py`\n"
        )

    passes(tmp_path, proven)  # and 2026-09-30-done-thing, Landed with no new line, passes too


# ---- ticket-question
def test_a_blocked_ticket_in_the_new_form_without_a_question_is_a_finding(tmp_path: Path) -> None:
    def silent(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-04-stuck.md"] = _ticket("blocked", "Stuck", "@ada", "Blocked on G1", "**Kind:** task\n")

    found = tickets_broken(tmp_path, "ticket-question", silent)
    assert len(found) == 1 and "no `**Question:**`" in found[0].detail


@pytest.mark.parametrize(
    ("question", "why"),
    [("which layout?", "names no one"), ("@zed: which layout?", "not on the roster"), ("@ada", "names no one")],
)
def test_a_question_must_name_who_answers_on_the_roster(tmp_path: Path, question: str, why: str) -> None:
    def ask(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-04-stuck.md"] = _ticket(
            "blocked", "Stuck", "@ada", "Blocked on G1", f"**Question:** {question}\n"
        )

    found = tickets_broken(tmp_path, "ticket-question", ask, framework=toml(extra=ROSTER))
    assert len(found) == 1 and why in found[0].detail


def test_a_question_naming_people_on_the_roster_passes(tmp_path: Path) -> None:
    def ask(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-04-stuck.md"] = _ticket(
            "blocked", "Stuck", "@ada", "Blocked on G1", "**Question:** @ada, @Bo-B: which layout?\n"
        )

    passes(tmp_path, ask, framework=toml(extra=ROSTER))


# ---- ticket-log
LOGGED = f"{BOARD_DIR}/2026-10-02-build-it.md"
LOG_LINES = ("- 2026-10-02 09:00 | @ada | In progress | Started.", "- 2026-10-03 10:00 | @ada | In progress | Half.")


def _logged(lines: tuple[str, ...]) -> str:
    return _ticket("now", "Build it", "@ada", "In progress", "", "## Activity log\n\n" + "\n".join(lines) + "\n")


def _log_findings(tmp: Path, now: tuple[str, ...]) -> list[cd.Finding]:
    files = directory_board()
    files[LOGGED] = _logged(now)
    ctx = cd.load_context(write_repo(tmp, files))
    return cd.run(dataclasses.replace(ctx, base_logs={LOGGED: LOG_LINES}))


@pytest.mark.parametrize(
    "now",
    [
        (LOG_LINES[0], "- 2026-10-03 10:00 | @ada | In progress | Half, edited."),  # edited
        (LOG_LINES[1],),  # removed
        (),  # the whole log removed
        (LOG_LINES[1], LOG_LINES[0]),  # the base's lines reordered
        (LOG_LINES[0], "- 2026-10-09 08:00 | @ada | Ready | Later, put between.", LOG_LINES[1]),  # out of time
        (LOG_LINES[0], "- no day | @ada | Ready | Put between.", LOG_LINES[1]),  # no day to place it by
        (
            LOG_LINES[0],
            "- 2026-10-03 | @ada | Ready | x.",
            LOG_LINES[1].replace("Half.", "Half!"),
        ),  # interleaved, edited
    ],
)
def test_an_activity_log_line_on_the_base_edited_or_removed_is_a_finding(tmp_path: Path, now: tuple[str, ...]) -> None:
    found = _log_findings(tmp_path, now)
    assert [f.check for f in found] == ["ticket-log"], [str(f) for f in found]
    assert found[0].location == LOGGED and "append-only" in found[0].detail


@pytest.mark.parametrize(
    "now",
    [
        (*LOG_LINES, "- 2026-10-04 11:00 | @ada | In review | Opened #9."),  # appended
        (*LOG_LINES, "- no day, appended | @ada | In review | x."),  # appended lines need no day
        # The base took a review's line while the branch appended its own: resolved in time order (issue 478).
        (LOG_LINES[0], "- 2026-10-02 15:00 | @bob | In progress | The branch's.", LOG_LINES[1]),
        (LOG_LINES[0], "- 2026-10-03 08:00 | @bob | In progress | Same day as the next.", LOG_LINES[1]),
        ("- 2026-10-01 08:00 | @bob | Ready | Before the base's first, by its day.", *LOG_LINES),
    ],
)
def test_an_activity_log_with_lines_appended_or_interleaved_by_day_passes(tmp_path: Path, now: tuple[str, ...]) -> None:
    assert _log_findings(tmp_path, now) == []


def test_the_finding_names_the_base_line_that_is_missing_or_the_line_out_of_time(tmp_path: Path) -> None:
    moved = _log_findings(tmp_path, (LOG_LINES[1], LOG_LINES[0]))
    assert "activity-log line 2 on the base was edited, removed or moved" in moved[0].detail
    late = "- 2026-10-09 08:00 | @ada | Ready | Later, put between."
    out = _log_findings(tmp_path, (LOG_LINES[0], late, LOG_LINES[1]))
    assert f"activity-log line 2 ({late[:80]!r}) sits among the base's lines out of day order" in out[0].detail


A_DAY, NO_DAY, B_DAY = (
    "- 2026-10-02 09:00 | @ada | In progress | Started.",
    "- (moved from the old board) | @ada | Ready | No day.",
    "- 2026-10-04 10:00 | @ada | In progress | Half.",
)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # a day that is no day is no place among the base's lines
        (LOG_LINES, (LOG_LINES[0], "- 2026-13-45 09:00 | @bob | x | Bad date.", LOG_LINES[1])),
        # bounded by the nearest base line that has a day, past a neighbour that has none, on either side
        ((A_DAY, NO_DAY, B_DAY), (A_DAY, NO_DAY, "- 2026-10-01 09:00 | @bob | x | Before A.", B_DAY)),
        ((A_DAY, NO_DAY, B_DAY), (A_DAY, "- 2026-10-05 09:00 | @bob | x | After B.", NO_DAY, B_DAY)),
        # within one day the time decides, when both lines have one
        (LOG_LINES, (LOG_LINES[0], "- 2026-10-03 23:59 | @bob | x | Late that day.", LOG_LINES[1])),
        (LOG_LINES, (LOG_LINES[0], "- 2026-10-02 08:59 | @bob | x | Early that day.", LOG_LINES[1])),
    ],
    ids=[
        "bad date",
        "before the dated line behind",
        "after the dated line ahead",
        "same day, later",
        "same day, earlier",
    ],
)
def test_a_line_among_the_bases_out_of_order_by_its_nearest_dated_neighbours_is_a_fault(
    old: tuple[str, ...], new: tuple[str, ...]
) -> None:
    fault = cd.log_fault(tuple(old), new)
    assert fault is not None and "out of day order" in fault, fault


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # a copy of a base line is a new line: every base line is still there, unedited and in order
        (LOG_LINES, (LOG_LINES[0], LOG_LINES[0], LOG_LINES[1])),
        (LOG_LINES, (*LOG_LINES, LOG_LINES[1])),
        # a dayless base neighbour is passed over, and the line fits between the dated ones
        ((A_DAY, NO_DAY, B_DAY), (A_DAY, NO_DAY, "- 2026-10-03 09:00 | @bob | x | Between.", B_DAY)),
        # the same day with no time on one side cannot be ordered further, so it fits
        (LOG_LINES, (LOG_LINES[0], "- 2026-10-03 | @bob | x | That day.", LOG_LINES[1])),
        (LOG_LINES, (LOG_LINES[0], "- 2026-10-03 10:00 | @bob | x | The same minute.", LOG_LINES[1])),
        # an impossible time is no time: the line is ordered by its day alone, so before 10:00 that day it fits
        (LOG_LINES, (LOG_LINES[0], "- 2026-10-03 25:99 | @bob | x | No such time.", LOG_LINES[1])),
    ],
    ids=[
        "a copy between",
        "a copy appended",
        "past a dayless neighbour",
        "no time",
        "the same minute",
        "an impossible time is no time",
    ],
)
def test_a_line_among_the_bases_in_order_by_its_nearest_dated_neighbours_passes(
    old: tuple[str, ...], new: tuple[str, ...]
) -> None:
    assert cd.log_fault(tuple(old), new) is None


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True)


def test_ticket_log_reads_the_default_branch_with_git_and_skips_with_none(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    files = directory_board()
    files[LOGGED] = _logged(LOG_LINES)
    root = write_repo(tmp_path / "repo", files)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "-c", "user.name=Ada", "-c", "user.email=ada@example.com", "add", "-A")
    _git(root, "-c", "user.name=Ada", "-c", "user.email=ada@example.com", "commit", "-q", "-m", "tickets")
    env = {"GITHUB_BASE_REF": ""}
    assert cd.main([str(root)], env=env) == 0
    (root / LOGGED).write_text(_logged((LOG_LINES[0],)), encoding="utf-8", newline="\n")
    assert cd.main([str(root)], env=env) == 1
    assert f"[ticket-log] {LOGGED}: activity-log line 2 on the base" in capsys.readouterr().out
    plain = write_repo(tmp_path / "plain", files)  # no git repository: skipped, and said
    assert cd.main([str(plain)], env=env) == 0
    assert "ticket-log: skipped: " in capsys.readouterr().out


# ---- ticket-parent
def _family(f: dict[str, str], parent_line: str | None = "[`2026-10-06-the-feature`](../2026-10-06-the-feature.md)"):
    f[FEATURE] = _ticket("now", "The feature", "@ada", "In progress", "**Kind:** feature\n")
    extra = f"**Parent:** {parent_line}\n" if parent_line is not None else ""
    f[f"{FEATURE_DIR}/2026-10-07-a-child.md"] = _ticket("now", "A child", "@ada", "In progress", extra)
    f[f"{FEATURE_DIR}/2026-10-08-another.md"] = _ticket(
        "next", "Another", "@Bo-B", "Ready", "**Parent:** [`2026-10-06-the-feature`](../2026-10-06-the-feature.md)\n"
    )


def test_a_parent_and_its_children_in_its_folder_pass(tmp_path: Path) -> None:
    passes(tmp_path, _family)


@pytest.mark.parametrize(
    ("parent_line", "why"),
    [
        (None, "no `Parent` line"),
        ("[`2026-10-02-build-it`](../2026-10-02-build-it.md)", "does not link its folder's ticket"),
        ("the feature", "does not link its folder's ticket"),
    ],
)
def test_a_childs_parent_line_must_link_its_folders_ticket(tmp_path: Path, parent_line: str | None, why: str) -> None:
    found = tickets_broken(tmp_path, "ticket-parent", lambda f: _family(f, parent_line))
    assert len(found) == 1 and why in found[0].detail and found[0].location == f"{FEATURE_DIR}/2026-10-07-a-child.md"


def test_a_folder_named_for_a_ticket_that_is_not_there_is_a_finding(tmp_path: Path) -> None:
    def orphaned(f: dict[str, str]) -> None:
        _family(f)
        del f[FEATURE]

    found = tickets_broken(tmp_path, "ticket-parent", orphaned, also=("links",))  # each Parent link is broken too
    assert any(f.location == FEATURE_DIR and "no parent ticket" in f.detail for f in found), [str(f) for f in found]


def test_a_parent_line_on_a_ticket_outside_a_folder_is_a_finding(tmp_path: Path) -> None:
    def stray(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-07-loose.md"] = _ticket(
            "now", "Loose", "@ada", "In progress", "**Parent:** [`2026-10-02-build-it`](2026-10-02-build-it.md)\n"
        )

    found = tickets_broken(tmp_path, "ticket-parent", stray)
    assert len(found) == 1 and "outside a folder" in found[0].detail


def test_a_parents_folder_holds_child_tickets_only(tmp_path: Path) -> None:
    def junk(f: dict[str, str]) -> None:
        _family(f)
        f[f"{FEATURE_DIR}/notes.md"] = "# Notes\n"

    found = broken_dir(tmp_path, "board", lambda f: (f.update(directory_board()), junk(f)))
    assert [f.location for f in found] == [f"{FEATURE_DIR}/notes.md"] and "child ticket" in found[0].detail


def test_two_tickets_with_one_id_are_a_finding(tmp_path: Path) -> None:
    def twice(f: dict[str, str]) -> None:
        _family(f)
        f[f"{FEATURE_DIR}/2026-10-02-build-it.md"] = _ticket(
            "now",
            "Again",
            "@ada",
            "In progress",
            "**Parent:** [`2026-10-06-the-feature`](../2026-10-06-the-feature.md)\n",
        )

    found = broken_dir(tmp_path, "board", lambda f: (f.update(directory_board()), twice(f)))
    assert len(found) == 1 and "unique on the board" in found[0].detail


def test_a_child_is_a_ticket_to_the_other_checks(tmp_path: Path) -> None:
    """A design names a child by its id, a ticket waits on a child, and a child gone from the base is ticket-kept's."""

    def named(f: dict[str, str]) -> None:
        _family(f)
        with_design(f, "**Board:** [`2026-10-07-a-child`](../plan/board/2026-10-06-the-feature/2026-10-07-a-child.md)")
        f[f"{BOARD_DIR}/2026-10-03-then-this.md"] = _ticket(
            "next",
            "Then this",
            "@Bo-B",
            "Ready: queued",
            "**Waits on:** [a child](2026-10-06-the-feature/2026-10-07-a-child.md)\n",
        )

    passes(tmp_path / "named", named)
    files = directory_board()
    _family(files)
    ctx = cd.load_context(write_repo(tmp_path / "kept", files))
    assert "2026-10-07-a-child" in {cd.ticket_id(rel) for rel in cd.ticket_files(ctx)}
    gone = dataclasses.replace(ctx, base_tickets=frozenset({"2026-10-09-gone-child", "2026-10-07-a-child"}))
    assert [f.detail.split("`")[1] for f in cd.check_ticket_kept(gone)] == ["2026-10-09-gone-child"]


def test_the_base_lists_the_children_in_a_parents_folder(tmp_path: Path) -> None:
    answers = _work_tree(
        tmp_path,
        {
            "rev-parse|--verify|--quiet|main": (0, "a1\n"),
            "merge-base|HEAD|main": (0, "abc123\n"),
            f"ls-tree|--name-only|abc123|--|{BOARD_DIR}/": (0, f"{FEATURE}\n{FEATURE_DIR}\n"),
            f"ls-tree|--name-only|abc123|--|{FEATURE_DIR}/": (0, f"{FEATURE_DIR}/2026-10-07-a-child.md\n"),
        },
    )
    base = cd.read_base(tmp_path, BOARD_DIR, {}, FakeGit(answers))
    assert base.tickets == frozenset({"2026-10-06-the-feature", "2026-10-07-a-child"}) and base.ref == "abc123"


# ---- ticket-field, and the declarations
def test_declared_lines_kinds_and_a_child_scheme_pass(tmp_path: Path) -> None:
    def layered(f: dict[str, str]) -> None:
        f[FEATURE] = _ticket("now", "The feature", "@ada", "In progress", "**Kind:** feature-epic\n**Attempts:** 2\n")
        f[f"{FEATURE_DIR}/JUMP-001-the-jump.md"] = _ticket(
            "now",
            "The jump",
            "@ada",
            "In review",
            "**Parent:** [`2026-10-06-the-feature`](../2026-10-06-the-feature.md)\n**Lane:** code\n**Attempts:** 0\n",
        )

    passes(tmp_path, layered, framework=toml(extra=TICKET_LAYER))


@pytest.mark.parametrize(
    ("line", "section", "why"),
    [
        ("**Attempts:** many", "now", "not a integer"),
        ("**Lane:** sound", "now", "not one of art, code"),
        ("**Lane:** art", "next", "not allowed on a next ticket"),
        ("**Kind:** spaceship", "now", "`Kind` is 'spaceship'"),
        ("**Pull request:** soon", "now", "names no pull request"),
        ("**Proof:**", "now", "`Proof` is empty"),
    ],
)
def test_a_line_out_of_its_form_or_section_is_a_ticket_field_finding(
    tmp_path: Path, line: str, section: str, why: str
) -> None:
    def put(f: dict[str, str]) -> None:
        state = "Ready" if section == "next" else "In progress"
        f[f"{BOARD_DIR}/2026-10-07-fielded.md"] = _ticket(section, "Fielded", "@ada", state, line + "\n")

    found = tickets_broken(tmp_path, "ticket-field", put, framework=toml(extra=TICKET_LAYER))
    assert len(found) == 1 and why in found[0].detail, [str(f) for f in found]


def test_an_undeclared_line_and_a_line_of_a_module_that_is_off_are_refused_as_before(tmp_path: Path) -> None:
    def attempts(f: dict[str, str]) -> None:
        f[f"{BOARD_DIR}/2026-10-07-fielded.md"] = _ticket("now", "F", "@ada", "In progress", "**Attempts:** 2\n")

    found = broken_dir(tmp_path / "undeclared", "board", lambda f: (f.update(directory_board()), attempts(f)))
    assert "unknown header line `Attempts`" in found[0].detail
    off = TICKET_LAYER.replace('module = "ai-studio"', 'module = "devblog"')  # a template module, and it is off
    found = tickets_broken(tmp_path / "off", "board", attempts, framework=toml(extra=off))
    assert "unknown header line `Attempts`" in found[0].detail
    on = toml(extra=off).replace('devblog = "off"', 'devblog = "on"')
    passes(tmp_path / "on", attempts, framework=on)


def test_a_child_named_by_the_default_scheme_in_a_folder_whose_module_declares_another_is_a_finding(
    tmp_path: Path,
) -> None:
    def misnamed(f: dict[str, str]) -> None:
        f[FEATURE] = _ticket("now", "The feature", "@ada", "In progress", "**Kind:** feature-epic\n")
        f[f"{FEATURE_DIR}/2026-10-07-a-child.md"] = _ticket(
            "now",
            "A child",
            "@ada",
            "In progress",
            "**Parent:** [`2026-10-06-the-feature`](../2026-10-06-the-feature.md)\n",
        )

    found = tickets_broken(tmp_path, "board", misnamed, framework=toml(extra=TICKET_LAYER))
    assert len(found) == 1 and "<PREFIX>-NNN-<slug>" in found[0].detail


@pytest.mark.parametrize(
    ("declaration", "field"),
    [
        ('[[ticket_field]]\nname = "Cost"\nmodule = "x"\nsections = ["now"]\nform = "text"\n', "ticket_field[0].name"),
        (
            '[[ticket_field]]\nname = "N"\nmodule = "x"\nsections = ["now"]\nform = "choice"\n',
            "ticket_field[0].choices",
        ),
        (
            '[[ticket_field]]\nname = "N"\nmodule = "x"\nsections = ["later"]\nform = "text"\n',
            "ticket_field[0].sections",
        ),
        ('[[ticket_field]]\nname = "N"\nmodule = "x"\nsections = ["now"]\nform = "date"\n', "ticket_field[0].form"),
        ('[[ticket_kind]]\nname = "bug"\nmodule = "x"\n', "ticket_kind[0].name"),
        ('[[child_ids]]\nmodule = "x"\npattern = "fixed"\n', "child_ids[0].pattern"),
        ('[[child_ids]]\nmodule = "x"\npattern = "<PREFIX>.<slug>"\n', "child_ids[0].pattern"),
    ],
)
def test_a_declaration_that_breaks_its_rules_stops_the_run_naming_the_field(
    tmp_path: Path, declaration: str, field: str
) -> None:
    root = write_repo(tmp_path, directory_board(), framework=toml(extra=declaration))
    with pytest.raises(fc.ConfigError) as caught:
        cd.load_context(root)
    assert caught.value.field == field
    assert cd.main([str(root)], env={}, git=FakeGit({})) == 2


def test_the_declarations_live_in_framework_toml_beside_the_roster(tmp_path: Path) -> None:
    config = fc.parse_framework_text(toml(extra=TICKET_LAYER))  # framework_config lets the three tables through
    assert config.template_version == "0.1.0"
    schema = cd.load_ticket_schema(
        write_repo(tmp_path, {}, framework=toml(extra=TICKET_LAYER)) / "framework.toml", SCHEMA_MODULES, ()
    )
    assert schema.field_names == ("Attempts", "Lane") and "feature-epic" in schema.kind_names
    assert schema.child_ids_for("feature-epic").regex.fullmatch("JUMP-001-the-jump")
    assert schema.child_ids_for("feature") is None


# --------------------------------------------------------------------------- a lane field ([[ticket_field]] lane)
def _lane_field(name: str = "Role", form: str = "text", lane: str = "true", module: str = "ai-studio") -> str:
    extra = '\nchoices = ["art", "code"]' if form == "choice" else ""
    return (
        f'[[ticket_field]]\nname = "{name}"\nmodule = "{module}"\nsections = ["now"]\nform = "{form}"{extra}\n'
        f"lane = {lane}\n"
    )


@pytest.mark.parametrize(
    ("declaration", "field", "message"),
    [
        (_lane_field(lane='"yes"'), "ticket_field[0].lane", "must be true or false"),
        (_lane_field(lane="1"), "ticket_field[0].lane", "must be true or false"),
        (
            _lane_field(form="integer"),
            "ticket_field[0].lane",
            "a lane field holds a role's name: form text or choice",
        ),
        (
            _lane_field(form="login"),
            "ticket_field[0].lane",
            "a lane field holds a role's name: form text or choice",
        ),
        (
            _lane_field() + "\n" + _lane_field(name="Track", form="choice"),
            "ticket_field[1].lane",
            "'Track' is a second lane field; 'Role' is one already, and a repository has at most one",
        ),
    ],
    ids=["a string", "a number", "form integer", "form login", "two lane fields"],
)
def test_a_lane_declaration_that_breaks_its_rules_stops_the_run_naming_the_field(
    tmp_path: Path, declaration: str, field: str, message: str
) -> None:
    root = write_repo(tmp_path, directory_board(), framework=toml(extra=declaration))
    with pytest.raises(fc.ConfigError) as caught:
        cd.load_context(root)
    assert caught.value.field == field and caught.value.args[1] == message
    assert cd.main([str(root)], env={}, git=FakeGit({})) == 2


@pytest.mark.parametrize("form", ["text", "choice"])
def test_the_lane_field_is_the_one_declared_lane_true(tmp_path: Path, form: str) -> None:
    extra = TICKET_LAYER + "\n" + _lane_field(form=form) + "\n" + _lane_field(name="Track", lane="false")
    schema = cd.load_ticket_schema(
        write_repo(tmp_path, {}, framework=toml(extra=extra)) / "framework.toml", SCHEMA_MODULES, ()
    )
    assert schema.lane_field is not None and schema.lane_field.name == "Role" and schema.lane_field.lane is True
    assert schema.field("Track").lane is False and schema.field("Attempts").lane is False


def test_with_no_lane_declared_or_its_module_off_there_is_no_lane_field(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    plain = cd.load_ticket_schema(
        write_repo(tmp_path / "a", {}, framework=toml(extra=TICKET_LAYER)) / "framework.toml", SCHEMA_MODULES, ()
    )
    assert plain.lane_field is None
    off = _lane_field(module="devblog")  # a template module, and it is off in toml()
    path = write_repo(tmp_path / "b", {}, framework=toml(extra=off)) / "framework.toml"
    on = cd.load_ticket_schema(path, {**SCHEMA_MODULES, "devblog": "on"}, ())
    assert on.lane_field is not None and on.lane_field.name == "Role"
    assert cd.load_ticket_schema(path, {**SCHEMA_MODULES, "devblog": "off"}, ()).lane_field is None


# --------------------------------------------------------------------------- the template's Lane field
SCHEMA_MODULES = {"core": "on", "journal": "on", "devblog": "off"}
ADA_PLAIN = fc.Person("ada", "Ada", "owner")
ADA_BUILDER = fc.Person("ada", "Ada", "owner", lanes=("builder",))
ADA_OLD = fc.Person("ada", "Ada", "owner", retired_lanes=("old",))


def _core_schema(
    tmp_path: Path, extra: str, people: tuple[fc.Person, ...], modules: dict[str, str] = SCHEMA_MODULES
) -> ts.TicketSchema:
    return cd.load_ticket_schema(
        write_repo(tmp_path, {}, framework=toml(extra=extra)) / "framework.toml", modules, people
    )


@pytest.mark.parametrize("person", [ADA_BUILDER, ADA_OLD], ids=["live", "retired"])
def test_a_row_declaring_a_lane_with_no_lane_field_gives_the_templates_lane_field(
    tmp_path: Path, person: fc.Person
) -> None:
    schema = _core_schema(tmp_path, "", (fc.Person("bob", "Bob", "contributor"), person))
    assert schema.lane_field is ts.CORE_LANE_FIELD
    assert ts.CORE_LANE_FIELD == ts.TicketField("Lane", "core", ("now", "next", "blocked"), "text", (), True)


def test_with_no_row_declaring_a_lane_the_template_declares_no_lane_field(tmp_path: Path) -> None:
    schema = _core_schema(tmp_path, "", (ADA_PLAIN,))
    assert schema.lane_field is None and schema.field("Lane") is None


def test_a_forks_lane_field_is_the_lane_field_and_the_template_adds_none(tmp_path: Path) -> None:
    schema = _core_schema(tmp_path, _lane_field(), (ADA_BUILDER,))
    assert schema.lane_field is not None and schema.lane_field.name == "Role" and schema.field("Lane") is None


@pytest.mark.parametrize("name", ["Lane", "lane"])
def test_a_forks_field_named_lane_without_lane_true_leaves_no_lane_field(tmp_path: Path, name: str) -> None:
    schema = _core_schema(tmp_path, _lane_field(name=name, form="integer", lane="false"), (ADA_BUILDER,))
    assert schema.lane_field is None and schema.field("Lane").name == name


def test_a_forks_lane_field_whose_module_is_off_gives_way_to_the_templates(tmp_path: Path) -> None:
    schema = _core_schema(tmp_path, _lane_field(module="devblog"), (ADA_BUILDER,))
    assert schema.lane_field is ts.CORE_LANE_FIELD and schema.field("Role") is None


# --------------------------------------------------------------------------- where it stopped (ticket-stopped)
STOP_DAY = "2026-10-10"
STOP_RULES = f'stream_rules_from = "{STOP_DAY}"\n'
IN_FLIGHT_REL = f"{BOARD_DIR}/2026-10-07-in-flight.md"
STOP_LOG = f"- {STOP_DAY} 09:00 | @ada | In progress | Started.\n"
GOOD_STOPPED = "- **Line:** `feat/x`, pushed\n- **Half-built:** nothing\n- **Next:** write the first test\n"
NO_SECTION = (
    "a ticket in flight ({status}) has no `## Where it stopped`: add it before `## Activity log`, with its **Line:**, "
    "**Half-built:** and **Next:**"
)
STOPPED_HINTS = {
    "Line": "the branch and whether it is pushed",
    "Half-built": "what exists and is not finished, or nothing",
    "Next": "the first step of whoever picks it up",
}
_SECTION_OF = {"In progress": "now", "Changes requested": "now", "In review": "now", "Blocked": "blocked"}


def _in_flight(
    stopped: str | None = GOOD_STOPPED,
    *,
    status: str = "In progress",
    section: str | None = None,
    log: str | None = STOP_LOG,
    extra: str = "",
    heading: str = "## Where it stopped",
    after_log: bool = False,
) -> str:
    """A ticket with ``status``, its *Where it stopped* holding ``stopped`` (``None``: no section) and its log ``log``
    (``None``: no log)."""
    if status == "Blocked" and "Question" not in extra:
        extra += "**Question:** @ada: which of the two?\n"
    where = "" if stopped is None else f"{heading}\n\n{stopped}\n"
    logged = "" if log is None else f"## Activity log\n\n{log}\n"
    body = "Prose.\n\n" + (logged + where if after_log else where + logged)
    return _ticket(section or _SECTION_OF.get(status, "now"), "In flight", "@ada", f"{status}: the work", extra, body)


def _stopped(tmp: Path, *tickets: tuple[str, str], rules: str = STOP_RULES) -> list[str]:
    """The details of the ``ticket-stopped`` findings over the directory board with ``tickets`` added."""
    files = directory_board()
    files.update(dict(tickets))
    found = findings_of(write_repo(tmp, files, framework=toml(extra=rules)))
    return [f.detail for f in found if f.check == "ticket-stopped"]


def _one(tmp: Path, text: str, rules: str = STOP_RULES) -> list[str]:
    return _stopped(tmp, (IN_FLIGHT_REL, text), rules=rules)


@pytest.mark.parametrize("status", ["In progress", "Changes requested", "In review", "Blocked"])
def test_ticket_stopped_holds_a_ticket_in_flight_with_no_section(tmp_path: Path, status: str) -> None:
    assert _one(tmp_path, _in_flight(None, status=status)) == [NO_SECTION.format(status=status)]


@pytest.mark.parametrize("status", ["In progress", "Changes requested", "In review", "Blocked"])
def test_ticket_stopped_passes_a_ticket_in_flight_with_its_section(tmp_path: Path, status: str) -> None:
    def add(f: dict[str, str]) -> None:
        f[IN_FLIGHT_REL] = _in_flight(status=status)

    passes(tmp_path, add, framework=toml(extra=STOP_RULES))


def test_ticket_stopped_refuses_the_section_after_the_log(tmp_path: Path) -> None:
    assert _one(tmp_path, _in_flight(after_log=True)) == [
        "the `## Where it stopped` section comes after `## Activity log`: move it above"
    ]


@pytest.mark.parametrize("label", ["Line", "Half-built", "Next"])
def test_ticket_stopped_names_a_missing_label(tmp_path: Path, label: str) -> None:
    lines = "".join(line + "\n" for line in GOOD_STOPPED.splitlines() if f"**{label}:**" not in line)
    assert _one(tmp_path, _in_flight(lines)) == [f"the `## Where it stopped` section has no **{label}:** line"]


@pytest.mark.parametrize("label", ["Line", "Half-built", "Next"])
def test_ticket_stopped_names_a_label_given_twice(tmp_path: Path, label: str) -> None:
    twice = next(line for line in GOOD_STOPPED.splitlines() if f"**{label}:**" in line)
    assert _one(tmp_path, _in_flight(GOOD_STOPPED + twice + "\n")) == [
        f"**{label}:** is given twice in `## Where it stopped`"
    ]


def test_ticket_stopped_names_the_labels_out_of_order_as_written(tmp_path: Path) -> None:
    line, half, nxt = GOOD_STOPPED.splitlines()
    assert _one(tmp_path, _in_flight(f"{nxt}\n{line}\n{half}\n")) == [
        "the lines are **Line:**, **Half-built:**, **Next:**, in that order; found: Next, Line, Half-built"
    ]


@pytest.mark.parametrize("label", ["Line", "Half-built", "Next"])
def test_ticket_stopped_names_an_empty_label_with_its_hint(tmp_path: Path, label: str) -> None:
    emptied = "".join(
        (f"- **{label}:**\n" if f"**{label}:**" in line else line + "\n") for line in GOOD_STOPPED.splitlines()
    )
    assert _one(tmp_path, _in_flight(emptied)) == [f"**{label}:** is empty: {STOPPED_HINTS[label]}"]


def test_ticket_stopped_names_another_line_by_its_first_60_characters(tmp_path: Path) -> None:
    other = "- a note about the work that goes on for longer than sixty characters, to be cut"
    assert _one(tmp_path, _in_flight(GOOD_STOPPED + other + "\n")) == [
        f"a line that is not **Line:**, **Half-built:** or **Next:**: {other[:60]}"
    ]


def test_ticket_stopped_names_a_line_out_of_form(tmp_path: Path) -> None:
    text = _in_flight(GOOD_STOPPED.replace("`feat/x`, pushed", "on my branch, somewhere"))
    assert _one(tmp_path, text) == [
        "**Line:** is on my branch, somewhere; write `<branch>`, pushed (or not pushed), or no branch yet"
    ]


def test_ticket_stopped_names_a_pull_request_the_pull_request_line_contradicts(tmp_path: Path) -> None:
    text = _in_flight(
        GOOD_STOPPED.replace("`feat/x`, pushed", "`feat/x`, pushed; #41"),
        extra="**Pull request:** [#42](https://github.com/o/r/pull/42)\n",
    )
    assert _one(tmp_path, text) == ["**Line:** names #41, and `Pull request` names #42"]


@pytest.mark.parametrize(
    "line",
    [
        "no branch yet",
        "No Branch Yet",
        "`feat/x`, pushed",
        "`feat/x`, not pushed",
        "`feat/x`, NOT PUSHED",
        "`feat/x`, pushed; #41",
        "`feat/x`, pushed; #41 (draft)",
        "`feat/x`, pushed; [#41](https://github.com/o/r/pull/41)",
        "`feat/x`, pushed; [#41](http://forge.example/o/r/pull/41) (Draft)",
        "`feat/rate-limit`, pushed; #41 (draft)",  # the ADR's own example, its placeholders filled
        "`feat/x`, pushed; #123456789",
    ],
)
def test_ticket_stopped_passes_every_line_form(tmp_path: Path, line: str) -> None:
    assert _one(tmp_path, _in_flight(GOOD_STOPPED.replace("`feat/x`, pushed", line))) == []


def test_ticket_stopped_is_held_on_the_key_s_day_and_silent_the_day_before(tmp_path: Path) -> None:
    assert _one(tmp_path / "on", _in_flight(None)) == [NO_SECTION.format(status="In progress")]
    before = STOP_LOG.replace(STOP_DAY, "2026-10-09")
    assert _one(tmp_path / "before", _in_flight(None, log=before)) == []


def test_ticket_stopped_reads_the_newest_log_day(tmp_path: Path) -> None:
    log = "- 2026-10-01 09:00 | @ada | In progress | Started.\n" + STOP_LOG
    assert _one(tmp_path, _in_flight(None, log=log)) == [NO_SECTION.format(status="In progress")]


@pytest.mark.parametrize("rules", ["", 'stream_rules_from = "off"\n'], ids=["no key", "off"])
def test_ticket_stopped_is_silent_with_no_key_or_off(tmp_path: Path, rules: str) -> None:
    assert _one(tmp_path, _in_flight(None), rules=rules) == []


def test_ticket_stopped_runs_with_the_journal_module_off(tmp_path: Path) -> None:
    files = directory_board()
    files[IN_FLIGHT_REL] = _in_flight(None)
    found = findings_of(write_repo(tmp_path, files, framework=toml(journal="off", extra=STOP_RULES)))
    assert [f.detail for f in found if f.check == "ticket-stopped"] == [NO_SECTION.format(status="In progress")]


@pytest.mark.parametrize(
    ("status", "section"),
    [("Draft", "next"), ("Ready", "now"), ("Landed", "now"), ("Closed", "now"), ("In progress", "gate")],
)
def test_ticket_stopped_is_silent_for_a_ticket_not_in_flight_and_for_a_gate(
    tmp_path: Path, status: str, section: str
) -> None:
    assert _one(tmp_path, _in_flight(None, status=status, section=section)) == []


def test_ticket_stopped_is_silent_for_a_parent_and_holds_its_child(tmp_path: Path) -> None:
    parent_id = "2026-10-07-in-flight"
    child = _in_flight(None, extra=f"**Parent:** [`{parent_id}`](../{parent_id}.md)\n")
    found = _stopped(
        tmp_path, (IN_FLIGHT_REL, _in_flight(None)), (f"{BOARD_DIR}/{parent_id}/2026-10-08-a-child.md", child)
    )
    assert found == [NO_SECTION.format(status="In progress")]


@pytest.mark.parametrize(
    "log",
    [None, "- an undated line | @ada | Started.\n", "- 2026-13-01 09:00 | @ada | In progress | Started.\n"],
    ids=["no log", "undated", "no such day"],
)
def test_ticket_stopped_is_silent_with_no_dated_log_line(tmp_path: Path, log: str | None) -> None:
    assert _one(tmp_path, _in_flight(None, log=log)) == []


def test_a_ticket_that_gains_where_it_stopped_is_in_the_new_form() -> None:
    text = _ticket("now", "T", "@ada", "Started", body="## Where it stopped\n\n" + GOOD_STOPPED)
    assert cd.parse_ticket(IN_FLIGHT_REL, text).new_form
    assert not cd.parse_ticket(IN_FLIGHT_REL, _ticket("now", "T", "@ada", "Started", body="Prose.\n")).new_form
    assert cd.NEW_TICKET_HEADINGS == (cd.CRITERIA_HEADING, cd.WHERE_HEADING, cd.LOG_HEADING)


def test_an_unreadable_ticket_file_earns_no_where_it_stopped_finding(tmp_path: Path) -> None:
    files = directory_board()
    root = write_repo(tmp_path, files, framework=toml(extra=STOP_RULES))
    (root / IN_FLIGHT_REL).write_bytes(_in_flight(None).encode("utf-8") + b"\xff\xfe not UTF-8\n")
    found = findings_of(root)
    assert any(f.check == "corpus" and f.location == IN_FLIGHT_REL for f in found), [str(f) for f in found]
    assert [f for f in found if f.check == "ticket-stopped"] == []


# ---- the hostile inputs (P-15)
def test_ticket_stopped_does_not_read_the_three_lines_inside_a_fence(tmp_path: Path) -> None:
    fenced = f"```markdown\n{GOOD_STOPPED}```\n"
    assert sorted(_one(tmp_path, _in_flight(fenced))) == sorted(
        f"the `## Where it stopped` section has no **{label}:** line" for label in ("Line", "Half-built", "Next")
    )


def test_ticket_stopped_does_not_read_the_heading_inside_a_fence(tmp_path: Path) -> None:
    fenced = _in_flight(None).replace("Prose.\n", f"Prose.\n\n```markdown\n## Where it stopped\n\n{GOOD_STOPPED}```\n")
    assert _one(tmp_path, fenced) == [NO_SECTION.format(status="In progress")]


def test_ticket_stopped_reads_a_heading_with_words_after_it(tmp_path: Path) -> None:
    assert _one(tmp_path, _in_flight(heading="## Where it stopped (draft)")) == []


def test_ticket_stopped_reads_crlf_as_lf(tmp_path: Path) -> None:
    assert _one(tmp_path, _in_flight().replace("\n", "\r\n")) == []
    assert _one(tmp_path / "missing", _in_flight(None).replace("\n", "\r\n")) == [
        NO_SECTION.format(status="In progress")
    ]


def test_ticket_stopped_reads_a_label_with_only_spaces_after_it_as_empty(tmp_path: Path) -> None:
    text = _in_flight(GOOD_STOPPED.replace("- **Next:** write the first test", "- **Next:**    "))
    assert _one(tmp_path, text) == [f"**Next:** is empty: {STOPPED_HINTS['Next']}"]


def test_ticket_stopped_does_not_read_a_label_in_a_code_span(tmp_path: Path) -> None:
    text = _in_flight(GOOD_STOPPED.replace("- **Next:** write the first test", "- `**Next:**` do it"))
    assert sorted(_one(tmp_path, text)) == sorted(
        [
            "a line that is not **Line:**, **Half-built:** or **Next:**: - `**Next:**` do it",
            "the `## Where it stopped` section has no **Next:** line",
        ]
    )


@pytest.mark.parametrize(
    "line",
    [
        "`feat/a b`, pushed",
        "`-x`, pushed",
        "`HEAD`, pushed",
        "`a..b`, pushed",
        "`x.lock`, pushed",
        "`feat/x`, pushed; #0",
        "`feat/x`, pushed; #1234567890",
        "`feat/x`, pushed; [#41](https://h/o/r/pull/42)",
        "`feat/x`, not pushed; #41",
        "`feat/x`, not pushed (draft)",
        "`feat/x`, pushed; [#41](ftp://h/o/r/pull/41)",
        "feat/x, pushed",
        "``, pushed",
    ],
)
def test_ticket_stopped_refuses_each_line_out_of_form(tmp_path: Path, line: str) -> None:
    text = _in_flight(GOOD_STOPPED.replace("`feat/x`, pushed", line))
    assert _one(tmp_path, text) == [
        f"**Line:** is {line[:60]}; write `<branch>`, pushed (or not pushed), or no branch yet"
    ]


def test_ticket_stopped_does_not_read_a_lower_case_label(tmp_path: Path) -> None:
    text = _in_flight(GOOD_STOPPED.replace("- **Line:**", "- **line:**"))
    assert sorted(_one(tmp_path, text)) == sorted(
        [
            "a line that is not **Line:**, **Half-built:** or **Next:**: - **line:** `feat/x`, pushed",
            "the `## Where it stopped` section has no **Line:** line",
        ]
    )


def test_ticket_stopped_passes_a_right_to_left_override_inside_a_value(tmp_path: Path) -> None:
    text = _in_flight(GOOD_STOPPED.replace("write the first test", "write the " + chr(0x202E) + "first test"))
    assert _one(tmp_path, text) == []


# ---- the reader, for the check, the view and the page
def test_where_it_stopped_reads_the_three_lines_and_takes_the_pull_request_from_its_own_line() -> None:
    stopped_lines = (
        "- **Line:** `feat/rate-limit`, pushed; #41 (draft)\n"
        "- **Half-built:** the limiter counts requests;\n"
        "  its reset is not written\n"
        "- **Next:** write the reset's test\n"
    )
    text = _in_flight(stopped_lines, extra="**Pull request:** [#41](https://github.com/o/r/pull/41)\n")
    ticket = cd.parse_ticket(IN_FLIGHT_REL, text)
    stopped, details = cd.where_it_stopped(ticket, text)
    assert details == []
    assert stopped == cd.Stopped(
        "feat/rate-limit",
        True,
        41,
        True,
        "the limiter counts requests; its reset is not written",
        "write the reset's test",
    )


def test_where_it_stopped_reads_no_branch_yet_and_a_pull_request_line_alone() -> None:
    stopped_lines = GOOD_STOPPED.replace("`feat/x`, pushed", "no branch yet")
    text = _in_flight(stopped_lines, extra="**Pull request:** [#7](https://github.com/o/r/pull/7)\n")
    stopped, details = cd.where_it_stopped(cd.parse_ticket(IN_FLIGHT_REL, text), text)
    assert details == [] and stopped == cd.Stopped(None, False, 7, False, "nothing", "write the first test")


def test_where_it_stopped_is_none_with_no_section() -> None:
    text = _in_flight(None)
    stopped, details = cd.where_it_stopped(cd.parse_ticket(IN_FLIGHT_REL, text), text)
    assert stopped is None and details == [NO_SECTION.format(status="In progress")]


@pytest.mark.parametrize(
    ("log", "days"),
    [
        (None, []),
        ("- 2026-10-01 09:00 | @a | Ready | R.\n- 2026-10-03 | @a | In progress | S.\n", ["2026-10-01", "2026-10-03"]),
        ("* 2026-10-01 x\n+ 2026-10-02 y\n", ["2026-10-01", "2026-10-02"]),
        ("- 2026-13-01 09:00 | @a | x\n- 2026-02-30 x\n", []),
        ("- 2026-10-011 x\n- an undated line\n-2026-10-01 x\n  - 2026-10-01 x\n", []),
    ],
    ids=["no log", "two days", "other markers", "no such day", "not a day opening a line"],
)
def test_log_days_are_the_real_days_that_open_an_activity_log_line(log: str | None, days: list[str]) -> None:
    text = "# T\n\n**Section:** now\n\n" + ("" if log is None else f"## Activity log\n\n{log}")
    assert cd.log_days(text) == days


def test_ticket_stopped_reads_the_stream_rules_day_with_no_module_condition(tmp_path: Path) -> None:
    for journal in ("on", "off"):
        root = write_repo(tmp_path / journal, directory_board(), framework=toml(journal=journal, extra=STOP_RULES))
        assert cd.load_context(root).stream_rules_day == STOP_DAY
    off = write_repo(tmp_path / "off-key", directory_board(), framework=toml(extra='stream_rules_from = "off"\n'))
    assert cd.load_context(off).stream_rules_day is None
    none = write_repo(tmp_path / "no-key", directory_board(), framework=toml())
    assert cd.load_context(none).stream_rules_day is None


@pins("Docs/plan/board/README.md")
def test_the_board_readme_s_example_ticket_passes_where_it_stopped() -> None:
    if not (ROOT / BOARD_DIR).is_dir():  # #591: a folder that is there without its README still fails, below
        pytest.skip(f"the board is one page: no {BOARD_DIR}/ folder, so no README with an example ticket")
    text = (ROOT / BOARD_DIR / "README.md").read_text(encoding="utf-8")
    example = text.split("```markdown\n", 1)[1].split("\n```", 1)[0]
    example = "\n".join(line.split("  <-", 1)[0].rstrip() for line in example.split("\n")) + "\n"
    ticket = cd.parse_ticket(f"{BOARD_DIR}/2026-12-06-the-thing.md", example)
    stopped, details = cd.where_it_stopped(ticket, example)
    assert details == [] and stopped is not None
    assert cd.WHERE_HEADING in example and example.index(cd.WHERE_HEADING) < example.index(cd.LOG_HEADING)


def test_the_board_readme_s_example_is_skipped_where_the_board_is_one_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # #591: a repository whose board is one page kept by hand has no board folder, and the test failed reading it
    (tmp_path / "Docs" / "plan").mkdir(parents=True)
    (tmp_path / "Docs" / "plan" / "BOARD.md").write_text("# Board\n", encoding="utf-8")
    monkeypatch.setitem(globals(), "ROOT", tmp_path)
    with pytest.raises(pytest.skip.Exception, match="the board is one page"):
        test_the_board_readme_s_example_ticket_passes_where_it_stopped()


def test_the_board_readme_s_example_still_fails_where_a_board_folder_has_no_readme(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a skip is not a failure, and pytest.raises lets one through (framework ledger 59; round 2's review)
    (tmp_path / BOARD_DIR).mkdir(parents=True)
    monkeypatch.setitem(globals(), "ROOT", tmp_path)
    try:
        test_the_board_readme_s_example_ticket_passes_where_it_stopped()
    except pytest.skip.Exception as e:
        pytest.fail(f"skipped where a board folder has no README: {e}")
    except FileNotFoundError:
        return
    pytest.fail("passed where a board folder has no README")


# --------------------------------------------------------------------------- the intent lines (journal-intent)
RULES_DAY = "2026-10-10"
RULES = f'journal_rules_from = "{RULES_DAY}"\n'
INTENT_FILE = "Docs/journal/2026-10/2026-10-11-ada-0930.md"
SOUND = {
    "Building": "A linter for texture sets.",
    "For and why": "Artists, who find a bad set only at import.",
    "Done means": "A set with a missing map is named before it is imported.",
    "This session": "The check for a missing map.",
    "Outcome": "open",
}


def header(*lines: tuple[str, str]) -> str:
    """A session file whose header holds ``lines`` (name, value) in that order, then one entry."""
    body = "".join(f"**{name}:** {value}".rstrip() + "\n" for name, value in lines)
    top = "# Session\n\n**Status:** Living.\n**Summary:** S.\n"
    return f"{top}{body}\n### An entry\n**By:** @ada · **Agent:** none\n\nP.\n"


def sound(**changed: str | None) -> str:
    """The sound header with some values changed; ``None`` leaves that line out. Keys use ``_`` for a space."""
    values = {**SOUND, **{key.replace("_", " "): value for key, value in changed.items()}}
    return header(*[(name, value) for name, value in values.items() if value is not None])


def intent_findings(tmp: Path, files: dict[str, str], *, extra: str = RULES, journal: str = "on") -> list[str]:
    write_repo(tmp, {**base_files(), **files}, framework=toml(journal=journal, extra=extra))
    return [f"{f.location}: {f.detail}" for f in findings_of(tmp) if f.check == "journal-intent"]


def in_order(*details: str) -> list[str]:
    """The findings of ``INTENT_FILE`` with these details, in the order the runner reports them (sorted)."""
    return sorted(f"{INTENT_FILE}: {detail}" for detail in details)


def test_the_reader_gives_the_lines_in_the_order_written_and_stops_at_the_first_entry() -> None:
    text = header(("Building", "B"), ("This session", " one "), ("Outcome", "open"), ("Done means", ""))
    text += "**Building:** below the first entry\n"
    intent = cd.session_intent(text)
    assert intent.lines == (("Building", "B"), ("This session", "one"), ("Outcome", "open"), ("Done means", ""))
    assert intent.all("Building") == ("B",) and intent.all("For and why") == ()
    assert intent.slices == (("one", "open"),)


def test_the_reader_passes_over_a_fence_and_a_comment() -> None:
    hidden = "```markdown\n**Building:** in a fence\n```\n<!-- **Building:** in a comment -->\n"
    text = "# S\n\n" + hidden + "**Building:** real\n\n### E\n"
    assert cd.session_intent(text).lines == (("Building", "real"),)


def test_the_reader_matches_a_name_exactly() -> None:
    text = "# S\n**building:** a\n**Building**: b\n** Building:** c\n**Buildings:** d\nBuilding: e\n  **Building:** f\n"
    assert cd.session_intent(text).lines == (("Building", "f"),)


@pytest.mark.parametrize(
    ("order", "slices"),
    [
        ("", ()),
        ("TO", (("t1", "o1"),)),
        ("TOTO", (("t1", "o1"), ("t2", "o2"))),
        ("TOO", (("t1", "o1"),)),  # the second outcome closes nothing
        ("OT", (("t1", ""),)),  # an outcome before any slice is in no pair
        ("TT", (("t1", ""), ("t2", ""))),
        ("T", (("t1", ""),)),
        ("O", ()),
    ],
)
def test_the_slices_of_a_header(order: str, slices: tuple[tuple[str, str], ...]) -> None:
    counts = {"T": 0, "O": 0}
    lines = []
    for letter in order:
        counts[letter] += 1
        lines.append(("This session", f"t{counts[letter]}") if letter == "T" else ("Outcome", f"o{counts[letter]}"))
    assert cd.session_intent(header(*lines)).slices == slices


def test_the_limit_of_a_header_line_is_the_summarys() -> None:
    assert cd.HEADER_LINE_MAX == cd.SUMMARY_MAX == 200


def test_a_sound_new_session_file_has_no_finding(tmp_path: Path) -> None:
    assert intent_findings(tmp_path, {INTENT_FILE: sound()}) == []


@pytest.mark.parametrize("extra", ["", 'journal_rules_from = "off"\n'])
def test_with_no_day_or_off_nothing_is_found_and_no_other_check_changes(extra: str, tmp_path: Path) -> None:
    files = {**base_files(), INTENT_FILE: header(("Outcome", "open")), "Docs/journal/2026-10-12-session-01.md": "# S\n"}
    files["Docs/journal/README.md"] += "| 2026-10-12 | [S](2026-10-12-session-01.md) | s |\n"
    with_key = findings_of(write_repo(tmp_path / "a", files, framework=toml(extra=extra)))
    without = findings_of(write_repo(tmp_path / "b", files, framework=toml()))
    assert [str(f) for f in with_key] == [str(f) for f in without]
    assert not [f for f in with_key if f.check == "journal-intent"]
    # the control: the same files with a day are refused, so the silence above is the key's
    assert intent_findings(tmp_path / "c", files)


def test_with_the_journal_module_off_nothing_is_found(tmp_path: Path) -> None:
    assert intent_findings(tmp_path, {INTENT_FILE: header()}, journal="off") == []


@pytest.mark.parametrize("name", list(SOUND))
def test_each_line_missing_is_a_finding(name: str, tmp_path: Path) -> None:
    found = intent_findings(tmp_path, {INTENT_FILE: sound(**{name.replace(" ", "_"): None})})
    assert f"{INTENT_FILE}: no **{name}:** line before the first entry" in found
    assert len(found) == (2 if name in ("This session", "Outcome") else 1), found  # the pair is broken too


@pytest.mark.parametrize("name", list(SOUND))
def test_each_line_empty_is_a_finding(name: str, tmp_path: Path) -> None:
    found = intent_findings(tmp_path, {INTENT_FILE: sound(**{name.replace(" ", "_"): ""})})
    assert found == [f"{INTENT_FILE}: **{name}:** is empty"]


@pytest.mark.parametrize("name", list(SOUND))
def test_each_line_is_held_to_the_limit(name: str, tmp_path: Path) -> None:
    key = name.replace(" ", "_")
    at = intent_findings(tmp_path / "at", {INTENT_FILE: sound(**{key: "x" * cd.HEADER_LINE_MAX})})
    over = intent_findings(tmp_path / "over", {INTENT_FILE: sound(**{key: "x" * (cd.HEADER_LINE_MAX + 1)})})
    assert at == []
    assert over == [f"{INTENT_FILE}: **{name}:** is longer than {cd.HEADER_LINE_MAX} characters"]


@pytest.mark.parametrize("name", ["Building", "For and why", "Done means"])
def test_a_line_that_has_one_answer_appears_once(name: str, tmp_path: Path) -> None:
    lines = [*SOUND.items(), (name, "another"), (name, "")]
    found = intent_findings(tmp_path, {INTENT_FILE: header(*lines)})
    assert found == in_order(f"**{name}:** is empty", f"**{name}:** appears 3 times: one answer each")


def test_a_fault_is_reported_once_for_a_name_however_many_lines_have_it(tmp_path: Path) -> None:
    lines = [("Building", ""), ("Building", ""), *list(SOUND.items())[1:]]
    found = intent_findings(tmp_path, {INTENT_FILE: header(*lines)})
    assert found == in_order("**Building:** is empty", "**Building:** appears 2 times: one answer each")


PAIRS = "**This session:** and **Outcome:** come in pairs, the slice first; found: "


@pytest.mark.parametrize(
    ("order", "said"),
    [
        ("OT", "Outcome, This session"),
        ("TTO", "This session, This session, Outcome"),
        ("TOT", "This session, Outcome, This session"),
        ("TOO", "This session, Outcome, Outcome"),
    ],
)
def test_the_pairs_out_of_order_are_one_finding(order: str, said: str, tmp_path: Path) -> None:
    pairs = [("This session", "a slice") if letter == "T" else ("Outcome", "open") for letter in order]
    found = intent_findings(tmp_path, {INTENT_FILE: header(*list(SOUND.items())[:3], *pairs)})
    assert found == [f"{INTENT_FILE}: {PAIRS}{said}"]  # and no finding for the open outcomes: the pairs cannot be told


def test_a_file_with_neither_line_is_told_so_twice_and_not_about_pairs(tmp_path: Path) -> None:
    found = intent_findings(tmp_path, {INTENT_FILE: sound(This_session=None, Outcome=None)})
    assert found == in_order(
        "no **This session:** line before the first entry", "no **Outcome:** line before the first entry"
    )


def two_slices(first: str, second: str) -> str:
    slices = [("This session", "one"), ("Outcome", first), ("This session", "two"), ("Outcome", second)]
    return header(*list(SOUND.items())[:3], *slices)


@pytest.mark.parametrize("word", ["open", "Open", "OPEN", " open "])
def test_an_earlier_outcome_still_open_is_a_finding(word: str, tmp_path: Path) -> None:
    found = intent_findings(tmp_path, {INTENT_FILE: two_slices(word, "landed")})
    assert found == [f"{INTENT_FILE}: the **Outcome:** of slice 1 is open, and a later slice was started"]


@pytest.mark.parametrize("words", ["open.", "*open*", "open: waiting on review", "reopened", "landed"])
def test_an_outcome_with_anything_else_in_it_is_not_open(words: str, tmp_path: Path) -> None:
    later = {"Docs/journal/2026-10/2026-10-12-ada-0900.md": sound(Outcome="landed")}
    assert intent_findings(tmp_path, {INTENT_FILE: two_slices(words, words), **later}) == []


STILL = (
    "**Outcome:** is still open, and @{login} has a session file dated {day}: say whether it landed and what is left"
)


def test_a_last_outcome_open_is_a_finding_once_the_same_login_has_a_later_day(tmp_path: Path) -> None:
    files = {
        INTENT_FILE: sound(),
        "Docs/journal/2026-10/2026-10-13-ada-0900.md": sound(Outcome="landed"),
        "Docs/journal/2026-10/2026-10-12-ADA-0900.md": sound(Outcome="landed"),  # the same login, in another case
    }
    assert intent_findings(tmp_path, files) == [f"{INTENT_FILE}: {STILL.format(login='ada', day='2026-10-12')}"]


def test_a_last_outcome_open_is_no_finding_without_a_later_day_of_that_login(tmp_path: Path) -> None:
    files = {
        INTENT_FILE: sound(),
        "Docs/journal/2026-10/2026-10-11-ada-1500.md": sound(),  # the same day, later: two sessions may be open
        "Docs/journal/2026-10/2026-10-12-bob-0900.md": sound(),  # another login
        "Docs/journal/2026-10/2026-10-10-ada-0900.md": sound(Outcome="landed"),  # an earlier day
        "Docs/journal/2026-10-12-ada-0900.md": sound(),  # misplaced: journal-index's, and not a later file here
    }
    assert intent_findings(tmp_path, files) == []


def test_a_file_dated_before_the_day_is_not_read_but_counts_as_a_later_one(tmp_path: Path) -> None:
    before = "Docs/journal/2026-10/2026-10-09-ada-0900.md"
    assert intent_findings(tmp_path / "a", {before: header()}) == []
    # a file dated before the rules' day is never a *later* file than one the rules read, so the other direction:
    rules = 'journal_rules_from = "2026-10-11"\n'
    files = {INTENT_FILE: sound(), "Docs/journal/2026-10/2026-10-12-ada-0900.md": header()}
    found = intent_findings(tmp_path / "b", files, extra=rules)
    assert f"{INTENT_FILE}: {STILL.format(login='ada', day='2026-10-12')}" in found


def test_a_file_dated_on_the_day_is_read(tmp_path: Path) -> None:
    on = "Docs/journal/2026-10/2026-10-10-ada-0900.md"
    assert intent_findings(tmp_path, {on: sound(Building=None)}) == [
        f"{on}: no **Building:** line before the first entry"
    ]


def test_what_the_reader_passes_over_is_not_a_line(tmp_path: Path) -> None:
    hidden = "```markdown\n**Building:** fenced\n```\n<!-- **For and why:** commented -->\n"
    text = sound(Building=None, For_and_why=None, Done_means=None).replace(
        "**Summary:** S.\n", "**Summary:** S.\n" + hidden
    )
    text += "**Done means:** below the first entry\n"
    found = intent_findings(tmp_path, {INTENT_FILE: text})
    assert found == in_order(*[f"no **{name}:** line before the first entry" for name in list(SOUND)[:3]])


def test_an_old_form_file_dated_on_or_after_the_day_is_journal_indexs_and_not_intents(tmp_path: Path) -> None:
    files = base_files()
    for day in ("2026-10-09", "2026-10-10", "2026-10-12"):
        files[f"Docs/journal/{day}-session-01.md"] = "# S\n"
        files["Docs/journal/README.md"] += f"| {day} | [S]({day}-session-01.md) | s |\n"
    del files[f"Docs/journal/{TODAY}-session-01.md"]
    files["Docs/journal/README.md"] = files["Docs/journal/README.md"].replace(
        f"| {TODAY} | [Session 01]({TODAY}-session-01.md) | start |\n", ""
    )
    files["Docs/handoffs/CURRENT.md"] = files["Docs/handoffs/CURRENT.md"].replace(TODAY, "2026-10-09")
    found = findings_of(write_repo(tmp_path / "on", files, framework=toml(extra=RULES)))
    said = (
        f"a session file dated {RULES_DAY} or later is named YYYY-MM-DD-<login>-HHMM.md, in its month folder "
        "(checks.journal_rules_from in framework.toml)"
    )
    assert [str(f) for f in found] == [
        f"[journal-index] Docs/journal/2026-10-10-session-01.md: {said}",
        f"[journal-index] Docs/journal/2026-10-12-session-01.md: {said}",
    ]
    assert findings_of(write_repo(tmp_path / "off", files, framework=toml())) == []


def test_an_old_form_file_with_a_day_that_is_not_real_gets_the_existing_finding_alone(tmp_path: Path) -> None:
    files = base_files()
    files["Docs/journal/2026-99-99-session-01.md"] = "# x\n"
    files["Docs/journal/README.md"] += "[x](2026-99-99-session-01.md)\n"
    # the day is after the seed's own old-form file, and before 2026-99-99 as text: only a real day is compared
    rules = 'journal_rules_from = "2026-10-12"\n'
    found = [f.detail for f in findings_of(write_repo(tmp_path, files, framework=toml(extra=rules)))]
    assert found == ["2026-99-99 is not a real day"]


# ---- the ticket rule: a file whose entries name tickets (the work-streams build)
INTENT_LANDED_ID = "2026-10-06-landed-one"
BUILD_ID = "2026-10-02-build-it"
THEN_ID = "2026-10-03-then-this"
CASE_1 = (
    "**Outcome:** is still open, and @{login}'s session file dated {day} names {id} too: say whether it landed and "
    "what is left"
)
CASE_2 = (
    "**Outcome:** is still open, and {id} is {status}; @{login} has a session file dated {day}: say whether it landed "
    "and what is left"
)


def on_board(*ids: str, outcome: str = "open", by: str = "ada", where: str = "header") -> str:
    """A sound session file whose one entry names ``ids`` in a ``Board:`` line: in its ``header``, its ``body``, a
    ``fence`` in the body, or after a ``blank`` line below the header (then the body's, and not read)."""
    board = "**Board:** " + ", ".join(f"[`{i}`](../../plan/board/{i}.md)" if i[:4].isdigit() else i for i in ids)
    by_line = f"**By:** @{by} · **Agent:** none\n"
    text = sound(Outcome=outcome).replace("**By:** @ada · **Agent:** none\n", by_line)
    if where == "header":
        return text.replace(by_line, by_line + board + "\n")
    if where == "blank":
        return text.replace(by_line, by_line + "\n" + board + "\n")
    if where == "fence":
        return text.replace("\nP.\n", f"\nP.\n\n```markdown\n{board}\n```\n")
    return text.replace("\nP.\n", f"\nP.\n\n{board}\n")


def _landed(log: str | None = "- 2026-10-12 10:00 | @bob | Landed | Done.\n", status: str = "Landed as #9") -> str:
    body = "" if log is None else f"## Activity log\n\n{log}"
    lines = "**Pull request:** [#9](https://github.com/o/r/pull/9)\n**Proof:** `tests/test_x.py`\n"
    return _ticket("now", "Landed one", "@bob", status, lines, body)


def ticket_intent(tmp: Path, files: dict[str, str], *, board: str = "directory") -> list[str]:
    """The ``journal-intent`` findings over a board in directory form, with ``INTENT_LANDED_ID`` added, or a hand-kept
    one."""
    base = directory_board() if board == "directory" else base_files()
    if board == "directory":
        base[f"{BOARD_DIR}/{INTENT_LANDED_ID}.md"] = _landed()
    write_repo(tmp, {**base, **files}, framework=toml(extra=RULES))
    return [f"{f.location}: {f.detail}" for f in findings_of(tmp) if f.check == "journal-intent"]


def _day_file(day: str, login: str = "ada", hhmm: str = "0900") -> str:
    return f"Docs/journal/{day[:7]}/{day}-{login}-{hhmm}.md"


def test_journal_intent_a_file_with_no_board_line_keeps_the_login_rule(tmp_path: Path) -> None:
    files = {INTENT_FILE: sound(), _day_file("2026-10-12"): on_board(THEN_ID, outcome="landed")}
    assert ticket_intent(tmp_path, files) == [f"{INTENT_FILE}: {STILL.format(login='ada', day='2026-10-12')}"]


def test_journal_intent_two_same_day_files_on_different_tickets_are_silent(tmp_path: Path) -> None:
    files = {INTENT_FILE: on_board(BUILD_ID), _day_file("2026-10-11", hhmm="1500"): on_board(THEN_ID)}
    assert ticket_intent(tmp_path, files) == []


def test_journal_intent_a_later_day_file_on_another_ticket_is_silent(tmp_path: Path) -> None:
    files = {INTENT_FILE: on_board(BUILD_ID), _day_file("2026-10-12"): on_board(THEN_ID, outcome="landed")}
    assert ticket_intent(tmp_path, files) == []


def test_journal_intent_a_later_day_file_on_the_same_ticket_is_case_1(tmp_path: Path) -> None:
    files = {
        INTENT_FILE: on_board(BUILD_ID, THEN_ID),
        _day_file("2026-10-13"): on_board(THEN_ID, outcome="landed"),
        _day_file("2026-10-12"): on_board(BUILD_ID, outcome="landed"),
    }
    assert ticket_intent(tmp_path, files) == [
        f"{INTENT_FILE}: {CASE_1.format(login='ada', day='2026-10-12', id=BUILD_ID)}"
    ]


def test_journal_intent_a_landed_ticket_and_a_later_file_on_its_done_day_is_silent(tmp_path: Path) -> None:
    files = {INTENT_FILE: on_board(INTENT_LANDED_ID), _day_file("2026-10-12"): on_board(THEN_ID, outcome="landed")}
    assert ticket_intent(tmp_path, files) == []


def test_journal_intent_a_landed_ticket_and_a_later_file_after_its_done_day_is_case_2(tmp_path: Path) -> None:
    files = {INTENT_FILE: on_board(INTENT_LANDED_ID), _day_file("2026-10-13"): sound(Outcome="landed")}
    assert ticket_intent(tmp_path, files) == [
        f"{INTENT_FILE}: {CASE_2.format(id=INTENT_LANDED_ID, status='Landed', login='ada', day='2026-10-13')}"
    ]


def test_journal_intent_case_2_names_a_closed_ticket_by_its_status(tmp_path: Path) -> None:
    files = {
        INTENT_FILE: on_board(INTENT_LANDED_ID),
        _day_file("2026-10-13"): sound(Outcome="landed"),
        f"{BOARD_DIR}/{INTENT_LANDED_ID}.md": _landed(status="Closed: not needed"),
    }
    assert ticket_intent(tmp_path, files) == [
        f"{INTENT_FILE}: {CASE_2.format(id=INTENT_LANDED_ID, status='Closed', login='ada', day='2026-10-13')}"
    ]


def test_journal_intent_another_login_s_open_file_naming_a_landed_ticket_is_silent(tmp_path: Path) -> None:
    bob = _day_file("2026-10-11", "bob")
    files = {
        bob: on_board(INTENT_LANDED_ID, by="bob"),
        _day_file("2026-10-13"): on_board(INTENT_LANDED_ID, outcome="landed"),
    }
    assert ticket_intent(tmp_path, files) == []


def test_journal_intent_a_done_ticket_with_no_dated_log_line_flags_nothing_by_case_2(tmp_path: Path) -> None:
    files = {
        INTENT_FILE: on_board(INTENT_LANDED_ID),
        _day_file("2026-10-13"): sound(Outcome="landed"),
        f"{BOARD_DIR}/{INTENT_LANDED_ID}.md": _landed(log="- undated | @bob | Landed | Done.\n"),
    }
    assert ticket_intent(tmp_path, files) == []


@pytest.mark.parametrize(
    "named",
    ["2026-10-30-nothing", "none (a small patch)"],
    ids=["a link to no ticket", "none (reason)"],
)
def test_journal_intent_a_board_line_that_names_no_ticket_keeps_the_login_rule(tmp_path: Path, named: str) -> None:
    files = {INTENT_FILE: on_board(named), _day_file("2026-10-12"): on_board(BUILD_ID, outcome="landed")}
    assert ticket_intent(tmp_path, files) == [f"{INTENT_FILE}: {STILL.format(login='ada', day='2026-10-12')}"]


@pytest.mark.parametrize("where", ["body", "fence", "blank"])
def test_journal_intent_a_board_line_outside_an_entry_header_is_not_read(tmp_path: Path, where: str) -> None:
    files = {INTENT_FILE: on_board(BUILD_ID, where=where), _day_file("2026-10-12"): on_board(THEN_ID, outcome="landed")}
    assert ticket_intent(tmp_path, files) == [f"{INTENT_FILE}: {STILL.format(login='ada', day='2026-10-12')}"]


def test_journal_intent_on_a_hand_kept_board_keeps_the_login_rule(tmp_path: Path) -> None:
    files = {INTENT_FILE: on_board(BUILD_ID), _day_file("2026-10-12"): on_board(THEN_ID, outcome="landed")}
    found = ticket_intent(tmp_path, files, board="hand-kept")
    assert found == [f"{INTENT_FILE}: {STILL.format(login='ada', day='2026-10-12')}"]


def test_journal_intent_is_a_check_the_runner_knows() -> None:
    assert "journal-intent" in cd.CHECKS


def test_a_later_file_that_cannot_be_decoded_is_the_corpus_finding_and_not_a_later_file(tmp_path: Path) -> None:
    later = "Docs/journal/2026-10/2026-10-12-ada-0900.md"
    files = {INTENT_FILE: sound(), later: sound(Outcome="landed")}
    assert intent_findings(tmp_path / "read", files) == in_order(STILL.format(login="ada", day="2026-10-12"))
    root = write_repo(tmp_path / "unread", {**base_files(), **files}, framework=toml(extra=RULES))
    (root / later).write_bytes(b"\xff\xfe not utf-8")
    found = findings_of(root)
    assert [f.location for f in found if f.check == "corpus"] == [later]  # the run is red for it, never silent
    assert [str(f) for f in found if f.check == "journal-intent"] == []  # and it is not counted as a later file


def test_a_file_that_cannot_be_decoded_is_the_corpus_finding_and_is_not_judged(tmp_path: Path) -> None:
    assert len(intent_findings(tmp_path / "read", {INTENT_FILE: header()})) == len(cd.INTENT_NAMES)
    root = write_repo(tmp_path / "unread", {**base_files(), INTENT_FILE: header()}, framework=toml(extra=RULES))
    (root / INTENT_FILE).write_bytes(b"\xff\xfe not utf-8")
    found = findings_of(root)
    assert [f.location for f in found if f.check == "corpus"] == [INTENT_FILE]
    assert [str(f) for f in found if f.check == "journal-intent"] == []


@pytest.mark.parametrize("word", ["OPEN", "Open", " open "])
def test_a_last_outcome_open_in_any_case_is_a_finding_once_there_is_a_later_day(word: str, tmp_path: Path) -> None:
    files = {INTENT_FILE: sound(Outcome=word), "Docs/journal/2026-10/2026-10-12-ada-0900.md": sound(Outcome="landed")}
    assert intent_findings(tmp_path, files) == in_order(STILL.format(login="ada", day="2026-10-12"))


@pytest.mark.parametrize(
    ("extra", "said"),
    [
        (RULES, f"journal rules from {RULES_DAY}"),
        ('journal_rules_from = "off"\n', "journal rules off"),
        ("", "no journal rules day"),
    ],
)
def test_the_log_says_which_day_the_journal_rules_run_from(
    extra: str, said: str, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = write_repo(tmp_path, {**base_files(), INTENT_FILE: header()}, framework=toml(extra=extra))
    with caplog.at_level("DEBUG", logger="tools.check_docs"):
        cd.run(cd.load_context(root))
    read = [m for m in caplog.messages if m.startswith("read ") and "framework.toml" in m]
    assert len(read) == 1 and said in read[0]
    held = [m for m in caplog.messages if m.startswith("journal-intent: held")]
    assert held == (["journal-intent: held 1 new session file(s) to the intent lines"] if extra == RULES else [])


# -------------------------------------------------------------------------
# the readers the journal rollup uses: one entry at a time, a ``none`` and its reason, a ticket id by its shape
ENTRIES_TEXT = (
    "# Session\n"
    "**Summary:** s\n"
    "\n"
    "### One\n"
    "\n"
    "**By:** @ada · **Agent:** x\n"
    "**Board:** none (a nit)\n"
    "**Board:** [`t`](../../plan/board/2026-01-01-t.md)\n"
    "\n"
    "Body one.\n"
    "```text\n"
    "### not an entry\n"
    "```\n"
    "### Two\n"
    "No by line.\n"
    "**Board:** none (in a body)\n"
    "###   Three  \n"
    "**By:** ada\n"
    "**Said by:** @bob\n"
    "\n"
    "tail\n"
)


def test_entry_headers_gives_what_it_gave_before_the_entry_reader() -> None:
    # captured from entry_headers as it was before journal_entries, over this text
    assert cd.entry_headers(ENTRIES_TEXT) == [
        [
            (6, "**By:** @ada · **Agent:** x"),
            (7, "**Board:** none (a nit)"),
            (8, "**Board:** [`t`](../../plan/board/2026-01-01-t.md)"),
        ],
        [(18, "**By:** ada"), (19, "**Said by:** @bob")],
    ]


def test_journal_entries_gives_each_entry_its_title_lines_and_header() -> None:
    one, two, three = cd.journal_entries(ENTRIES_TEXT)
    assert (one.title, one.line, one.last_line) == ("One", 4, 13)
    assert (two.title, two.line, two.last_line) == ("Two", 14, 16)
    assert (three.title, three.line, three.last_line) == ("Three", 17, 21)
    assert one.header == (
        "**By:** @ada · **Agent:** x",
        "**Board:** none (a nit)",
        "**Board:** [`t`](../../plan/board/2026-01-01-t.md)",
    )
    assert one.header_lines == (6, 7, 8)
    assert (two.header, two.header_lines) == ((), ())
    assert three.header_lines == (18, 19)


def test_journal_entries_says_whether_the_by_line_was_read() -> None:
    one, two, three = cd.journal_entries(ENTRIES_TEXT)
    assert (one.by, one.logins) == ("read", ("ada",))
    assert (two.by, two.logins) == ("absent", ())
    assert (three.by, three.logins) == ("malformed", ())
    (both,) = cd.journal_entries("### Pair\n**By:** @ada, @bob-2 · **Agent:** x\n")
    assert (both.by, both.logins) == ("read", ("ada", "bob-2"))


def test_journal_entries_gives_every_board_line_of_the_header_and_none_of_the_body() -> None:
    one, two, three = cd.journal_entries(ENTRIES_TEXT)
    assert one.board == ("none (a nit)", "[`t`](../../plan/board/2026-01-01-t.md)")
    assert two.board == ()
    assert three.board == ()


def test_journal_entries_of_a_file_with_no_entry_is_empty_and_a_last_entry_ends_at_the_last_line() -> None:
    assert cd.journal_entries("# Session\n**Summary:** s\n") == []
    assert cd.journal_entries("") == []
    (only,) = cd.journal_entries("### A\n\n\n")
    assert (only.line, only.last_line) == (1, 3)


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("none (a nit)", "a nit"),
        ("  None (  a small patch ) ", "a small patch"),
        ("none ()", None),
        ("none (   )", None),
        ("none", None),
        ("none, really", None),
        ("[`t`](2026-01-01-t.md)", None),
        ("", None),
    ],
)
def test_none_reason_is_the_text_in_the_parentheses(value: str, reason: str | None) -> None:
    assert cd.none_reason(value) == reason


@pytest.mark.parametrize(
    ("destination", "ticket"),
    [
        ("2026-01-01-a-ticket.md", "2026-01-01-a-ticket"),
        ("../../plan/board/2026-01-01-a-ticket.md", "2026-01-01-a-ticket"),
        ("board/2026-01-01-a-ticket.md#the-part", "2026-01-01-a-ticket"),
        ("2026-01-01-a-ticket.md?plain=1", "2026-01-01-a-ticket"),
        ("https://example.com/board/2026-01-01-a-ticket.md", None),
        ("//example.com/2026-01-01-a-ticket.md", None),
        ("board/2026-01-01-a%2Dticket.md", None),
        ("%2E%2E/2026-01-01-a-ticket.md", None),
        ("BOARD.md", None),
        ("../../x.md", None),
        ("board\\2026-01-01-a-ticket.md", None),
        ("2026-01-01-a-ticket.md/", None),
        ("", None),
    ],
)
def test_ticket_id_shape_reads_a_name_and_never_a_path(destination: str, ticket: str | None) -> None:
    assert cd.ticket_id_shape(destination) == ticket


def test_is_open_is_the_one_word_in_any_case() -> None:
    assert cd.is_open(" Open ") and not cd.is_open("open, with a note") and not cd.is_open("")


@pytest.mark.parametrize("module", fc.RETIRED_MODULES)
def test_a_declaration_of_a_retired_module_never_applies(module: str) -> None:
    """A ticket field, a kind or a child-id scheme a retired module declares never applies, whatever its line says;
    an installed layer's still applies while it is declared."""
    import ticket_schema

    assert not ticket_schema.applies(module, {module: "on"})
    assert not ticket_schema.applies(module, {})
    assert ticket_schema.applies("ai-studio", {})


# ---- journal-midnight (#315): a branch's commit adds a section to a journal file dated before its UTC day; a warning
MIDNIGHT_FILE = "Docs/journal/2026-10/2026-10-04-ada-2200.md"
MIDNIGHT_TEXT = "# 2026-10-04, ada\n\n**Summary:** Evening.\n\n### The first entry\n\n**By:** @ada\n\nSome wrok done.\n"


def _midnight_commit(root: Path, when: str, message: str = "work") -> None:
    """Stage everything and commit it with ``when`` (ISO 8601, with its offset) as the committer's and author's date."""
    env = {**os.environ, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}
    # automatic maintenance off: a detached ``git maintenance run --auto`` could hold a lock in ``.git`` while
    # ``_midnight_repo`` copies the folder (issue 545)
    quiet = ("-c", "maintenance.auto=false", "-c", "gc.auto=0")
    for args in (("add", "-A"), ("commit", "-q", "-m", message)):
        subprocess.run(
            ["git", *quiet, "-c", "user.name=Ada", "-c", "user.email=ada@example.com", "-C", str(root), *args],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )


_MIDNIGHT_SHAPES: list[gu.Shapes] = []


@pytest.fixture(autouse=True, scope="module")
def _midnight_shapes(tmp_path_factory: pytest.TempPathFactory):
    """Where ``_midnight_repo``'s repository is built, once a module: pytest's own folder, so nothing is left behind."""
    _MIDNIGHT_SHAPES.append(gu.Shapes(tmp_path_factory.mktemp("midnight")))
    yield
    _MIDNIGHT_SHAPES.clear()


def _build_midnight(folder: Path) -> None:
    files = base_files()
    files[MIDNIGHT_FILE] = MIDNIGHT_TEXT
    root = write_repo(folder / "repo", files)
    _git(root, "init", "-q", "-b", "main")
    _midnight_commit(root, "2026-10-04T22:00:00+00:00", "the evening")
    _git(root, "checkout", "-q", "-b", "work")


def _midnight_repo(tmp_path: Path) -> Path:
    """A repository whose default branch has the evening's journal file, and a branch ``work`` checked out on it: a
    copy, in ``tmp_path/repo``, of one built once a module (``gu.Shapes``), as four git processes are not run again."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    _MIDNIGHT_SHAPES[0].copy("midnight", _build_midnight, tmp_path)
    return tmp_path / "repo"


def _midnight(root: Path) -> list[str]:
    base = cd.read_base(root, "Docs/plan/board", {"GITHUB_BASE_REF": ""}, cd.run_git)
    return cd.journal_midnight(cd.load_context(root), base, cd.run_git)


def _append(root: Path, text: str, rel: str = MIDNIGHT_FILE) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    path.write_text(old + text, encoding="utf-8", newline="\n")


@pytest.mark.parametrize(
    "when",
    [
        "2026-10-05T00:30:00+00:00",  # half past midnight UTC
        "2026-10-04T19:30:00-05:00",  # the same moment, an evening west of UTC: still the next UTC day
    ],
)
def test_a_section_added_after_midnight_utc_to_the_day_befores_file_is_warned(tmp_path: Path, when: str) -> None:
    root = _midnight_repo(tmp_path)
    _append(root, "\n### After midnight\n\n**By:** @ada\n\nMore.\n")
    _midnight_commit(root, when)
    out = _midnight(root)
    assert len(out) == 1, out
    assert out[0].startswith(f"journal-midnight: warning: {MIDNIGHT_FILE}: commit ")
    assert "on 2026-10-05 (UTC) adds the section `After midnight` to the file for 2026-10-04" in out[0]
    assert "`**Continued in:**`" in out[0] and "`**Preceded by:**`" in out[0]


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ("continued", "the Continued in: line the rule itself asks for"),
        ("typo", "a fix inside a section that is there already"),
        ("retitled", "a heading reworded: one section out, one in"),
        ("before", "a section added before midnight UTC"),
        ("new-day", "a section in the new day's own file"),
        ("readme", "a file in the journal that is no session file"),
    ],
)
def test_what_is_not_a_new_section_after_midnight_is_not_warned(tmp_path: Path, change: str, why: str) -> None:
    root = _midnight_repo(tmp_path)
    path = root / MIDNIGHT_FILE
    when = "2026-10-05T00:30:00+00:00"
    if change == "continued":
        _append(root, "\n**Continued in:** [the next day](2026-10-05-ada-0030.md)\n")
    elif change == "typo":
        path.write_text(MIDNIGHT_TEXT.replace("wrok", "work"), encoding="utf-8", newline="\n")
    elif change == "retitled":
        path.write_text(
            MIDNIGHT_TEXT.replace("The first entry", "The first entry, renamed"), encoding="utf-8", newline="\n"
        )
    elif change == "before":
        _append(root, "\n### Before midnight\n\nMore.\n")
        when = "2026-10-04T23:50:00+00:00"
    elif change == "new-day":
        _append(
            root, "# 2026-10-05, ada\n\n### After midnight\n\nMore.\n", "Docs/journal/2026-10/2026-10-05-ada-0030.md"
        )
    else:
        _append(root, "\n### A heading in the journal's README\n", "Docs/journal/README.md")
    _midnight_commit(root, when)
    assert _midnight(root) == [], why


def test_a_heading_shaped_line_in_a_diffs_content_is_not_read_as_its_header(tmp_path: Path) -> None:
    """An added line ``++ b/<an older file>`` shows in the diff as ``+++ b/...``: it is content, and the file the
    section goes to is still the one the diff's header named."""
    root = _midnight_repo(tmp_path)
    _append(
        root,
        "++ b/Docs/journal/2026-10/2026-10-01-ada-0000.md\n### Today's own\n",
        "Docs/journal/2026-10/2026-10-05-ada-0030.md",
    )
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    assert _midnight(root) == []


def test_journal_midnight_reads_only_the_branchs_own_commits_and_not_merges(tmp_path: Path) -> None:
    root = _midnight_repo(tmp_path)
    _git(root, "checkout", "-q", "main")  # the default branch's late section is not this branch's to answer
    _append(root, "\n### Late, on main\n")
    _midnight_commit(root, "2026-10-05T01:00:00+00:00", "late on main")
    _git(root, "checkout", "-q", "work")
    env = {
        **os.environ,
        "GIT_COMMITTER_DATE": "2026-10-05T02:00:00+00:00",
        "GIT_AUTHOR_DATE": "2026-10-05T02:00:00+00:00",
    }
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Ada",
            "-c",
            "user.email=ada@example.com",
            "-C",
            str(root),
            "merge",
            "-q",
            "--no-ff",
            "-m",
            "merge main",
            "main",
        ],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    assert _midnight(root) == []


def test_journal_midnight_says_it_could_not_tell_and_stands_down(tmp_path: Path) -> None:
    plain = write_repo(tmp_path / "plain", base_files())  # no git repository
    out = cd.journal_midnight(cd.load_context(plain), cd.Base(None, f"{plain} is not a git work tree"), cd.run_git)
    assert out == [f"journal-midnight: skipped: could not tell: {plain} is not a git work tree"]

    root = _midnight_repo(tmp_path)
    base = cd.read_base(root, "Docs/plan/board", {"GITHUB_BASE_REF": ""}, cd.run_git)

    def refused(argv: list[str]) -> tuple[int, str, str]:
        return 128, "", "fatal: refused"

    out = cd.journal_midnight(cd.load_context(root), base, refused)
    assert len(out) == 1 and out[0].startswith("journal-midnight: skipped: could not tell: git log failed (exit 128)")

    def missing(argv: list[str]) -> tuple[int, str, str]:
        raise FileNotFoundError("git")

    out = cd.journal_midnight(cd.load_context(root), base, missing)
    assert len(out) == 1 and out[0].startswith("journal-midnight: skipped: could not tell: git could not be run")


def test_journal_midnight_is_silent_with_the_journal_module_off(tmp_path: Path) -> None:
    root = _midnight_repo(tmp_path)
    (root / "framework.toml").write_text(toml(journal="off"), encoding="utf-8", newline="\n")
    _append(root, "\n### After midnight\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    assert _midnight(root) == []


def test_the_docs_check_prints_the_midnight_warning_and_still_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _midnight_repo(tmp_path)
    _append(root, "\n### After midnight\n\n**By:** @ada\n\nMore.\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    assert cd.main([str(root)], env={"GITHUB_BASE_REF": ""}) == 0
    out = capsys.readouterr().out
    assert f"journal-midnight: warning: {MIDNIGHT_FILE}: commit " in out and "no drift" in out


def _midnight_repo_in(tmp_path: Path, journal_dir: str, text: str = MIDNIGHT_TEXT) -> tuple[Path, str]:
    """``_midnight_repo`` with the journal in ``journal_dir`` (named in ``framework.toml``); returns the root and the
    evening's file."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    rel = f"{journal_dir}/2026-10/2026-10-04-ada-2200.md"
    files = base_files()
    files[rel] = text
    root = write_repo(tmp_path / "repo", files, framework=toml(extra=f'[docs]\njournal_dir = "{journal_dir}"\n'))
    _git(root, "init", "-q", "-b", "main")
    _midnight_commit(root, "2026-10-04T22:00:00+00:00", "the evening")
    _git(root, "checkout", "-q", "-b", "work")
    return root, rel


@pytest.mark.parametrize("journal_dir", ["Docs/my journal", "Docs/jöurnal"])
def test_a_journal_whose_path_git_writes_with_a_tab_or_unquoted_is_read(tmp_path: Path, journal_dir: str) -> None:
    """git ends a ``+++`` line with a tab when the path holds a space; a non-ASCII path is written unquoted (the log
    pins ``core.quotepath=false``). Either way the section after midnight is warned."""
    root, rel = _midnight_repo_in(tmp_path, journal_dir)
    _append(root, "\n### After midnight\n\nMore.\n", rel)
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    out = _midnight(root)
    assert len(out) == 1 and out[0].startswith(f"journal-midnight: warning: {rel}: commit "), out


def test_a_path_git_quotes_is_unquoted() -> None:
    """A path git C-quotes (octal bytes, escaped quotes and backslashes) is read as the path it names."""
    rel = "Docs/journal/2026-10/2026-10-04-ada-2200.md"
    quoted = '"b/Docs/j\\303\\266urnal/2026-10/2026-10-04-ada-2200.md"'
    patch = [
        "diff --git a/x b/x",
        f"--- {quoted.replace('b/', 'a/', 1)}",
        f"+++ {quoted}",
        "@@ -11,0 +12,2 @@",
        "+",
        "+### After midnight",
    ]
    log = "\0" + "abc123 1791160200\n" + "\n".join(patch) + "\n"  # 2026-10-05 00:30 UTC
    crossings = cd.midnight_crossings(log, "Docs/jöurnal")
    assert [(c.rel, c.titles) for c in crossings] == [(rel.replace("journal", "jöurnal"), ("After midnight",))]
    assert cd.unquote_git_path('"a\\"b\\\\c\\td"') == 'a"b\\c\td'
    assert cd.unquote_git_path("plain/path.md") == "plain/path.md"


@pytest.mark.parametrize(
    ("text", "added"),
    [
        (MIDNIGHT_TEXT, "\n```markdown\n### Not a section, an example\n```\n"),  # a fence the commit adds
        (MIDNIGHT_TEXT + "\n```text\nA line.\n```\n", None),  # a heading put inside a fence the file already has
    ],
)
def test_a_heading_inside_a_fence_is_not_a_section(tmp_path: Path, text: str, added: str | None) -> None:
    root, rel = _midnight_repo_in(tmp_path, "Docs/journal", text)
    path = root / rel
    if added is not None:
        _append(root, added, rel)
    else:
        path.write_text(text.replace("A line.\n", "A line.\n### Inside the fence\n"), encoding="utf-8", newline="\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    assert _midnight(root) == []


def _fake_git(log: str) -> Callable[[list[str]], tuple[int, str, str]]:
    """A git that answers the midnight log with ``log``, and a file at any commit with the evening's file plus a
    section at line 11, outside any fence."""

    def run(argv: list[str]) -> tuple[int, str, str]:
        return (0, log, "") if "log" in argv else (0, MIDNIGHT_TEXT + "\n### A section\n", "")

    return run


@pytest.mark.parametrize(
    "record",
    [
        "abc123 253402300800",  # 10000-01-01: past what a datetime holds
        "abc123 99999999999999999999",  # past what the platform's time functions take
        "abc123 -99999999999999",  # far before the epoch
        "garbage",  # no timestamp at all
        "abc123 12x",  # not a number
    ],
)
def test_a_record_that_cannot_be_read_is_could_not_tell_and_never_a_crash(tmp_path: Path, record: str) -> None:
    root = _midnight_repo(tmp_path)
    base = cd.read_base(root, "Docs/plan/board", {"GITHUB_BASE_REF": ""}, cd.run_git)
    patch = f"diff --git a/x b/x\n--- a/{MIDNIGHT_FILE}\n+++ b/{MIDNIGHT_FILE}\n@@ -9,0 +10,2 @@\n+\n+### A section\n"
    good = "\0" + "def456 1791160200\n" + patch  # a readable record beside it is still read
    out = cd.journal_midnight(cd.load_context(root), base, _fake_git("\0" + record + "\n" + patch + good))
    assert out[-1] == "journal-midnight: could not tell: 1 record(s) of the git log unreadable", out
    assert len(out) == 2 and out[0].startswith(f"journal-midnight: warning: {MIDNIGHT_FILE}: commit def456 "), out


def test_the_docs_check_survives_a_commit_dated_past_year_9999(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _midnight_repo(tmp_path)
    _append(root, "\n### Far in the future\n")
    _midnight_commit(root, "@253402300800 +0000")
    assert cd.main([str(root)], env={"GITHUB_BASE_REF": ""}) == 0
    assert "journal-midnight: could not tell: 1 record(s) of the git log unreadable" in capsys.readouterr().out


def _cat_file_failing(
    fail: Callable[[list[str]], tuple[int, str, str]], times: int | None = None
) -> Callable[[list[str]], tuple[int, str, str]]:
    """A git that answers from the real git, except the first ``times`` ``cat-file`` calls (all, when ``None``), which
    ``fail`` answers."""
    seen: list[list[str]] = []

    def run(argv: list[str]) -> tuple[int, str, str]:
        if "cat-file" in argv:
            seen.append(argv)
            if times is None or len(seen) <= times:
                return fail(argv)
        return cd.run_git(argv)

    return run


def _cat_file_exits_128(argv: list[str]) -> tuple[int, str, str]:
    return 128, "", "fatal: bad object"


def _cat_file_times_out(argv: list[str]) -> tuple[int, str, str]:
    raise TimeoutError("git did not answer in 60 s")


def _cat_file_cannot_run(argv: list[str]) -> tuple[int, str, str]:
    raise PermissionError("git")


@pytest.mark.parametrize(
    "fail", [_cat_file_exits_128, _cat_file_times_out, _cat_file_cannot_run], ids=["exit-128", "timeout", "oserror"]
)
def test_a_file_git_cannot_read_is_could_not_tell_and_no_warning(
    tmp_path: Path, fail: Callable[[list[str]], tuple[int, str, str]]
) -> None:
    root = _midnight_repo(tmp_path)
    _append(root, "\n### After midnight\n\nMore.\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    base = cd.read_base(root, "Docs/plan/board", {"GITHUB_BASE_REF": ""}, cd.run_git)
    out = cd.journal_midnight(cd.load_context(root), base, _cat_file_failing(fail))
    assert out == ["journal-midnight: could not tell: 1 record(s) of the git log unreadable"]


def test_a_read_that_fails_once_leaves_the_other_commit_warned(tmp_path: Path) -> None:
    """git log lists the newest commit first, so the read that fails is the second section's."""
    root = _midnight_repo(tmp_path)
    _append(root, "\n### First after midnight\n\nMore.\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    _append(root, "\n### Second after midnight\n\nMore.\n")
    _midnight_commit(root, "2026-10-05T00:40:00+00:00")
    base = cd.read_base(root, "Docs/plan/board", {"GITHUB_BASE_REF": ""}, cd.run_git)
    out = cd.journal_midnight(cd.load_context(root), base, _cat_file_failing(_cat_file_exits_128, times=1))
    assert len(out) == 2, out
    assert out[0].startswith(f"journal-midnight: warning: {MIDNIGHT_FILE}: commit "), out
    assert "`First after midnight`" in out[0], out
    assert out[1] == "journal-midnight: could not tell: 1 record(s) of the git log unreadable"


def test_a_section_added_while_a_fenced_example_is_removed_is_warned(tmp_path: Path) -> None:
    """The fenced example was never a section, so taking it out does not cancel the real one put in."""
    root, rel = _midnight_repo_in(tmp_path, "Docs/journal", MIDNIGHT_TEXT + "\n```markdown\n### An example\n```\n")
    (root / rel).write_text(MIDNIGHT_TEXT + "\n### After midnight\n\nMore.\n", encoding="utf-8", newline="\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    out = _midnight(root)
    assert len(out) == 1 and "adds the section `After midnight` to" in out[0], out


def test_a_heading_inside_an_html_comment_is_not_a_section(tmp_path: Path) -> None:
    root = _midnight_repo(tmp_path)
    _append(root, "\n<!--\n### Commented out\n-->\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    assert _midnight(root) == []


def test_a_section_added_while_a_commented_heading_is_removed_is_warned(tmp_path: Path) -> None:
    root, rel = _midnight_repo_in(tmp_path, "Docs/journal", MIDNIGHT_TEXT + "\n<!--\n### An old note\n-->\n")
    (root / rel).write_text(MIDNIGHT_TEXT + "\n### After midnight\n\nMore.\n", encoding="utf-8", newline="\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    out = _midnight(root)
    assert len(out) == 1 and "adds the section `After midnight` to" in out[0], out


MIDNIGHT_MOVED = "Docs/journal/2026-10/2026-10-04-ada-2201.md"


def test_a_session_file_moved_after_midnight_is_not_warned(tmp_path: Path) -> None:
    """A move with ``git mv`` adds no section: git reads it as a rename, not as a new file of the same lines."""
    root = _midnight_repo(tmp_path)
    _git(root, "mv", MIDNIGHT_FILE, MIDNIGHT_MOVED)
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    assert _midnight(root) == []


def test_a_moved_session_file_with_a_new_section_is_warned_for_that_section_only(tmp_path: Path) -> None:
    root = _midnight_repo(tmp_path)
    _git(root, "mv", MIDNIGHT_FILE, MIDNIGHT_MOVED)
    _append(root, "\n### After midnight\n\nMore.\n", MIDNIGHT_MOVED)
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    out = _midnight(root)
    assert len(out) == 1 and out[0].startswith(f"journal-midnight: warning: {MIDNIGHT_MOVED}: commit "), out
    assert "adds the section `After midnight` to" in out[0], out


def test_a_heading_a_moved_file_lost_is_judged_on_the_file_at_its_old_path(tmp_path: Path) -> None:
    """A reworded heading in a moved file is read on the parent at the old path: a read at the new path, where the
    parent has nothing, would make the record unreadable."""
    root = _midnight_repo(tmp_path)
    _git(root, "mv", MIDNIGHT_FILE, MIDNIGHT_MOVED)
    text = MIDNIGHT_TEXT.replace("The first entry", "The first entry, renamed")
    (root / MIDNIGHT_MOVED).write_text(text + "\n### After midnight\n\nMore.\n", encoding="utf-8", newline="\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    out = _midnight(root)
    assert len(out) == 1 and out[0].startswith(f"journal-midnight: warning: {MIDNIGHT_MOVED}: commit "), out


def test_a_lone_carriage_return_does_not_shift_the_lines_judged(tmp_path: Path) -> None:
    """git numbers lines by ``\\n`` alone; a lone ``\\r`` earlier in the file must not move the section after a
    closing fence onto the fence's number."""
    text = MIDNIGHT_TEXT + "a\rb\n\n```\ncode\n```\n"
    root, rel = _midnight_repo_in(tmp_path, "Docs/journal", text)
    (root / rel).write_bytes((text + "### After midnight\n").encode("utf-8"))
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    out = _midnight(root)
    assert len(out) == 1 and "adds the section `After midnight` to" in out[0], out


def test_run_git_keeps_a_lone_carriage_return(tmp_path: Path) -> None:
    root = _midnight_repo(tmp_path)
    (root / MIDNIGHT_FILE).write_bytes(b"a\rb\r\nc\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    code, text, _ = cd.run_git(["git", "-C", str(root), "cat-file", "blob", f"HEAD:{MIDNIGHT_FILE}"])
    assert (code, text) == (0, "a\rb\nc\n")


def test_journal_midnight_logs_what_it_read(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root = _midnight_repo(tmp_path)
    _append(root, "\n### After midnight\n\nMore.\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    _append(root, "\nA fix inside the section.\n")
    _midnight_commit(root, "2026-10-05T00:40:00+00:00")
    base = cd.read_base(root, "Docs/plan/board", {"GITHUB_BASE_REF": ""}, cd.run_git)
    with caplog.at_level("INFO", logger="tools.check_docs"):
        cd.journal_midnight(cd.load_context(root), base, cd.run_git)
    assert f"journal-midnight: read 2 commit(s) from {base.ref}..HEAD: 1 candidate(s), 1 warned, 0 unreadable" in (
        caplog.text
    )


def test_context_lines_a_git_diff_opts_asks_for_keep_the_line_numbers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``GIT_DIFF_OPTS`` outranks the log's ``--unified=0``: the hunks then carry context lines, which still count on
    both sides, so the section is judged at its own line."""
    root = _midnight_repo(tmp_path)
    _append(root, "\n### After midnight\n\nMore.\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    monkeypatch.setenv("GIT_DIFF_OPTS", "--unified=5")
    out = _midnight(root)
    assert len(out) == 1 and "adds the section `After midnight` to" in out[0], out


def test_an_empty_context_line_git_prints_bare_keeps_the_line_numbers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With ``diff.suppressBlankEmpty`` git prints an empty context line as an empty line, not a space. The log pins
    the setting off, and the parser counts a bare empty line inside a hunk as context either way."""
    root = _midnight_repo(tmp_path)
    _git(root, "config", "diff.suppressBlankEmpty", "true")
    _append(root, "\n### After midnight\n\nMore.\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    monkeypatch.setenv("GIT_DIFF_OPTS", "--unified=8")
    out = _midnight(root)
    assert len(out) == 1 and "adds the section `After midnight` to" in out[0], out
    patch = [  # the same change as git prints it with the setting on: the empty context lines are bare
        "diff --git a/x b/x",
        f"--- a/{MIDNIGHT_FILE}",
        f"+++ b/{MIDNIGHT_FILE}",
        "@@ -1,9 +1,13 @@",
        " # 2026-10-04, ada",
        "",
        " **Summary:** Evening.",
        "",
        " ### The first entry",
        "",
        " **By:** @ada",
        "",
        " Some wrok done.",
        "+",
        "+### After midnight",
        "+",
        "+More.",
    ]
    log = "\0" + "abc123 1791160200\n\n" + "\n".join(patch) + "\n"  # 2026-10-05 00:30 UTC

    def read(rev: str, rel: str) -> str | None:
        return MIDNIGHT_TEXT + "\n### After midnight\n\nMore.\n"

    crossings = cd.midnight_crossings(log, "Docs/journal", read)
    assert [c.titles for c in crossings] == [("After midnight",)]


def test_a_parent_file_git_cannot_read_is_could_not_tell_and_no_warning(tmp_path: Path) -> None:
    """A commit that both adds and removes a heading reads the file on each side; the parent's read failing alone
    makes the record unreadable, never a warning on half the evidence."""
    root = _midnight_repo(tmp_path)
    text = MIDNIGHT_TEXT.replace("The first entry", "The first entry, renamed")
    (root / MIDNIGHT_FILE).write_text(text + "\n### After midnight\n\nMore.\n", encoding="utf-8", newline="\n")
    _midnight_commit(root, "2026-10-05T00:30:00+00:00")
    base = cd.read_base(root, "Docs/plan/board", {"GITHUB_BASE_REF": ""}, cd.run_git)
    seen: list[str] = []

    def run(argv: list[str]) -> tuple[int, str, str]:
        if "cat-file" in argv:
            seen.append(argv[-1])
            if "^:" in argv[-1]:
                return 128, "", "fatal: bad object"
        return cd.run_git(argv)

    out = cd.journal_midnight(cd.load_context(root), base, run)
    assert out == ["journal-midnight: could not tell: 1 record(s) of the git log unreadable"]
    assert len(seen) == 2 and sum("^:" in rev for rev in seen) == 1, seen


# --------------------------------------------------------------------------- lanes
LANE_DAY = "2026-12-16"
LANE_RULES = f'lane_rules_from = "{LANE_DAY}"\n'


def test_the_lane_rules_day_is_silent_with_no_key_with_off_and_with_the_journal_module_off(tmp_path: Path) -> None:
    on = write_repo(tmp_path / "on", base_files(), framework=toml(extra=LANE_RULES))
    assert cd.load_context(on).lane_rules_from == LANE_DAY and cd.load_context(on).lane_rules_day == LANE_DAY
    journal_off = write_repo(tmp_path / "journal-off", base_files(), framework=toml(journal="off", extra=LANE_RULES))
    assert cd.load_context(journal_off).lane_rules_day is None
    off = write_repo(tmp_path / "off", base_files(), framework=toml(extra='lane_rules_from = "off"\n'))
    assert cd.load_context(off).lane_rules_day is None
    none = write_repo(tmp_path / "none", base_files(), framework=toml())
    assert cd.load_context(none).lane_rules_from is None and cd.load_context(none).lane_rules_day is None


def _roster_with(lanes: str = "", retired: str = "") -> str:
    """``ROSTER`` with ada's row given ``lanes = [...]`` and ``retired_lanes = [...]`` (TOML array bodies)."""
    row = '[[people]]\nlogin = "ada"\nname = "Ada"\nrole = "owner"\n'
    extra = (f"lanes = [{lanes}]\n" if lanes else "") + (f"retired_lanes = [{retired}]\n" if retired else "")
    assert ROSTER.count(row) == 1
    return ROSTER.replace(row, row + extra)


def _lane_session(lane: str | None, login: str = "ada") -> str:
    """``GOOD_SESSION`` by ``login``, with a ``**Lane:**`` line after its status when ``lane`` is given."""
    text = GOOD_SESSION.replace("@ada", f"@{login}")
    if lane is None:
        return text
    status = "**Status:** Living (append-only within the session).\n"
    return text.replace(status, status + f"**Lane:** {lane}\n")


def _session_at(day: str, hhmm: str, login: str = "ada") -> str:
    return f"Docs/journal/{day[:7]}/{day}-{login}-{hhmm}.md"


NOT_NAMED = (
    "not named for a login or a lane (Docs/handoffs/people/<login>.md or Docs/handoffs/people/<login>.<lane>.md: a "
    f"login of 1 to {fc.LOGIN_MAX} letters, digits or single hyphens; a lane of 1 to {fc.LANE_MAX} lower-case ones); "
    "nothing else lives there, not a README"
)


@pytest.mark.parametrize(("lanes", "retired"), [('"builder"', ""), ("", '"builder"')], ids=["live", "retired"])
def test_a_lane_handoff_on_its_logins_row_passes_live_or_retired(tmp_path: Path, lanes: str, retired: str) -> None:
    files = base_files()
    files[f"{PEOPLE}/ada.builder.md"] = _person()
    files[_session_at(TODAY, "1000")] = _lane_session("builder")
    root = write_repo(tmp_path, files, framework=toml(extra=_roster_with(lanes, retired)))
    assert findings_of(root) == []


def test_a_lane_handoff_whose_lane_is_on_no_list_of_the_row_is_a_finding(tmp_path: Path) -> None:
    files = base_files()
    files[f"{PEOPLE}/ada.builder.md"] = _person()
    files[_session_at(TODAY, "1000")] = _lane_session("builder")
    found = findings_of(write_repo(tmp_path, files, framework=toml(extra=_roster_with('"main"'))))
    assert [(f.check, f.location, f.detail) for f in found] == [
        (
            "handoff",
            f"{PEOPLE}/ada.builder.md",
            "the lane 'builder' is not on @ada's row (lanes or retired_lanes in [[people]], framework.toml)",
        )
    ]


def test_a_lane_handoff_with_no_roster_is_a_finding(tmp_path: Path) -> None:
    files = base_files()
    files[f"{PEOPLE}/ada.builder.md"] = _person()
    files[_session_at(TODAY, "1000")] = _lane_session("builder")
    found = findings_of(write_repo(tmp_path, files))
    assert [(f.check, f.location, f.detail) for f in found] == [
        (
            "handoff",
            f"{PEOPLE}/ada.builder.md",
            "a lane handoff needs a roster that declares its lane ([[people]] in framework.toml)",
        )
    ]


@pytest.mark.parametrize("name", ["ada.Builder.md", "ada.b.c.md", "ada..md", "ada.con.md", "ada.none.md", "ada.-x.md"])
def test_a_people_file_that_is_neither_a_login_nor_a_lane_handoff_is_not_named(tmp_path: Path, name: str) -> None:
    files = base_files()
    files[f"{PEOPLE}/{name}"] = _person()
    found = findings_of(write_repo(tmp_path, files, framework=toml(extra=_roster_with('"builder"'))))
    assert [(f.check, f.location, f.detail) for f in found] == [("handoff", f"{PEOPLE}/{name}", NOT_NAMED)]


def test_a_sub_folder_in_the_people_folder_is_not_named_at_the_folder(tmp_path: Path) -> None:
    files = base_files()
    files[f"{PEOPLE}/ada/builder.md"] = _person()
    found = [f for f in findings_of(write_repo(tmp_path, files)) if f.check == "handoff"]
    assert [(f.location, f.detail) for f in found] == [(f"{PEOPLE}/ada", NOT_NAMED)]


def test_a_lane_handoff_of_a_login_off_the_roster_is_one_finding(tmp_path: Path) -> None:
    files = base_files()
    files[f"{PEOPLE}/zed.builder.md"] = _person()
    found = [f for f in findings_of(write_repo(tmp_path, files, framework=toml(extra=ROSTER))) if f.check == "handoff"]
    assert [(f.location, f.detail) for f in found] == [
        (f"{PEOPLE}/zed.builder.md", "@zed is not on the roster ([[people]] in framework.toml)")
    ]


def test_a_lane_handoff_is_held_to_the_date_line_and_the_limit(tmp_path: Path) -> None:
    files = base_files()
    files[f"{PEOPLE}/ada.builder.md"] = "# Ada, builder\n\n**Status:** Living.\n\n" + "line\n" * 200
    files[_session_at(TODAY, "1000")] = _lane_session("builder")
    found = [
        f
        for f in findings_of(write_repo(tmp_path, files, framework=toml(extra=_roster_with('"builder"'))))
        if f.location == f"{PEOPLE}/ada.builder.md"
    ]
    details = " ".join(f.detail for f in found)
    assert {f.check for f in found} == {"handoff"} and len(found) == 2
    assert "Last updated" in details and "limit" in details


def _journal_day(tmp: Path, files: dict[str, str], roster: str | None) -> list[cd.Finding]:
    found = findings_of(write_repo(tmp, files, framework=toml(extra=roster) if roster is not None else None))
    return [f for f in found if f.check == "journal-day"]


def test_a_lane_handoff_dated_after_its_lanes_newest_file_is_a_finding(tmp_path: Path) -> None:
    files = base_files()
    files[f"{PEOPLE}/ada.builder.md"] = _person("2026-10-12")
    files[_session_at("2026-10-11", "1000")] = _lane_session("builder")
    files[_session_at("2026-10-12", "1000")] = _lane_session(None)  # the bare login, later: not this lane's
    files[_session_at("2026-10-12", "1100")] = _lane_session("main")  # another lane, later: not this lane's
    found = _journal_day(tmp_path, files, _roster_with('"builder", "main"'))
    assert [(f.location, f.detail) for f in found] == [
        (
            f"{PEOPLE}/ada.builder.md",
            "last updated 2026-10-12 but the newest journal file of @ada's lane builder is 2026-10-11; a new day "
            "starts a new session file",
        )
    ]


def test_a_lane_handoff_dated_its_lanes_newest_day_passes(tmp_path: Path) -> None:
    files = base_files()
    files[f"{PEOPLE}/ada.builder.md"] = _person("2026-10-12")
    files[_session_at("2026-10-12", "1000")] = _lane_session("Builder")  # the lane compares casefolded
    assert _journal_day(tmp_path, files, _roster_with('"builder"')) == []


def test_a_lane_handoff_whose_lane_has_no_file_is_a_finding(tmp_path: Path) -> None:
    files = base_files()
    files[f"{PEOPLE}/ada.builder.md"] = _person()
    files[AUTHORED] = _lane_session(None)
    found = _journal_day(tmp_path, files, _roster_with('"builder"'))
    assert [(f.location, f.detail) for f in found] == [
        (
            f"{PEOPLE}/ada.builder.md",
            f"last updated {TODAY} but @ada's lane builder has no new-form journal file; the session that writes a "
            "handoff writes its journal file",
        )
    ]


def test_a_retired_lanes_handoff_is_not_held_to_a_day(tmp_path: Path) -> None:
    files = base_files()
    files[f"{PEOPLE}/ada.builder.md"] = _person("2026-10-20")  # retired after its lane last worked
    files[_session_at(TODAY, "1000")] = _lane_session("builder")
    assert _journal_day(tmp_path, files, _roster_with("", '"builder"')) == []


def test_with_no_roster_a_lane_handoff_is_not_held_to_a_day(tmp_path: Path) -> None:
    files = base_files()
    files[f"{PEOPLE}/ada.builder.md"] = _person("2026-10-20")
    assert _journal_day(tmp_path, files, None) == []


def test_the_per_login_handoff_counts_every_file_of_its_login_lanes_included(tmp_path: Path) -> None:
    files = base_files()
    files[f"{PEOPLE}/ada.md"] = _person("2026-10-12")
    files[_session_at("2026-10-12", "1000")] = _lane_session("builder")
    assert _journal_day(tmp_path, files, _roster_with('"builder"')) == []


# ---- the Lane line: read, and judged by journal-author from the key's day
LANE_FROM_TODAY = f'lane_rules_from = "{TODAY}"\n'  # AUTHORED is dated TODAY
STATUS_LINE = "**Status:** Living (append-only within the session).\n"
NOT_A_NAME = "**Lane:** '{value}' is not a lane's name: write the name alone, with no marks"
EMPTY_LANE = "**Lane:** is empty: name the lane, or leave the line out for the bare login"
NONE_LANE = "**Lane:** '{value}' means the bare login: leave the line out"
WINDOWS_LANE = (
    "**Lane:** '{value}' is a name Windows reserves, so no lane takes it: name the lane, or leave the line out"
)
NEAR_MISS = "**Lane**: is written with the colon inside the bold: **Lane:** <lane>"


def _with_header_line(line: str, text: str = GOOD_SESSION) -> str:
    assert text.count(STATUS_LINE) == 1
    return text.replace(STATUS_LINE, STATUS_LINE + line)


def lane_author(tmp: Path, session: str, *, lanes: str = '"builder"', retired: str = "", key: str = LANE_FROM_TODAY):
    found, _ = author_findings(tmp, session, roster=key + _roster_with(lanes, retired))
    return [f.detail for f in found]


@pytest.mark.parametrize(
    ("line", "read", "details"),
    [
        ("**Lane:** builder\n", ("builder",), []),
        ("**Lane:** Builder\n", ("Builder",), []),
        ("**Lane:** `builder`\n", ("`builder`",), [NOT_A_NAME.format(value="`builder`")]),
        ("**Lane:** *builder*\n", ("*builder*",), [NOT_A_NAME.format(value="*builder*")]),
        ("**Lane**: builder\n", (), [NEAR_MISS]),
        ("**Lane:**\n", ("",), [EMPTY_LANE]),
        ("**Lane:** " + "x" * 2000 + "\n", ("x" * 2000,), [NOT_A_NAME.format(value="x" * 40 + "...")]),
        ("**Lane:** con\n", ("con",), [WINDOWS_LANE.format(value="con")]),
        ("**Lane:** none\n", ("none",), [NONE_LANE.format(value="none")]),
        ("**Lane:** None\n", ("None",), [NONE_LANE.format(value="None")]),
    ],
    ids=["plain", "capital", "code", "emphasis", "colon-outside", "empty", "long", "reserved", "none", "None"],
)
def test_the_lane_lines_hostile_and_near_miss_forms_are_read_and_judged(
    tmp_path: Path, line: str, read: tuple[str, ...], details: list[str]
) -> None:
    session = _with_header_line(line)
    assert cd.session_lanes(session) == read
    assert cd.file_lane(session) == (read[0].casefold() if read and read[0] else None)
    assert lane_author(tmp_path, session) == details


@pytest.mark.parametrize(
    "session",
    [
        GOOD_SESSION.replace("### A heading\n", "```\n**Lane:** nobody\n```\n\n### A heading\n"),
        GOOD_SESSION.replace("### A heading\n", "<!--\n**Lane:** nobody\n-->\n\n### A heading\n"),
        GOOD_SESSION.replace("### A pairing\n", "**Lane:** nobody\n\n### A pairing\n"),
    ],
    ids=["fence", "comment", "after-the-first-entry"],
)
def test_a_lane_line_in_a_fence_a_comment_or_after_the_first_entry_is_not_read(tmp_path: Path, session: str) -> None:
    assert cd.session_lanes(session) == () and cd.file_lane(session) is None
    assert lane_author(tmp_path, session) == []


def test_two_lane_lines_are_a_finding_and_the_first_keys_the_file(tmp_path: Path) -> None:
    session = _with_header_line("**Lane:** builder\n**Lane:** main\n")
    assert cd.file_lane(session) == "builder"
    assert lane_author(tmp_path, session, lanes='"builder", "main"') == [
        "**Lane:** appears 2 times: a session file works one lane"
    ]


@pytest.mark.parametrize(
    ("lanes", "retired", "details"),
    [
        ('"builder"', "", []),
        ("", '"main"', []),  # a retired lane's old files stay valid
        ('"builder"', "", ["**Lane:** 'main' is not a lane of @ada (lanes on its [[people]] row: builder)"]),
        (
            '"builder", "docs"',
            "",
            ["**Lane:** 'main' is not a lane of @ada (lanes on its [[people]] row: builder, docs)"],
        ),
        ("", "", ["**Lane:** 'main' is not a lane of @ada (lanes on its [[people]] row: none)"]),
    ],
    ids=["live", "retired", "undeclared", "undeclared-two-live", "no-lanes"],
)
def test_a_lane_not_on_its_logins_row_is_a_finding_and_a_retired_one_passes(
    tmp_path: Path, lanes: str, retired: str, details: list[str]
) -> None:
    lane = "builder" if lanes == '"builder"' and not details else "main"
    assert lane_author(tmp_path, _with_header_line(f"**Lane:** {lane}\n"), lanes=lanes, retired=retired) == details


def test_a_lane_line_with_crlf_endings_is_read(tmp_path: Path) -> None:
    session = _with_header_line("**Lane:** main\n").replace("\n", "\r\n")
    assert cd.session_lanes(session) == ("main",)
    assert lane_author(tmp_path, session) == [
        "**Lane:** 'main' is not a lane of @ada (lanes on its [[people]] row: builder)"
    ]


@pytest.mark.parametrize(
    "key", ['lane_rules_from = "2026-10-12"\n', 'lane_rules_from = "off"\n', ""], ids=["after", "off", "absent"]
)
def test_the_lane_line_is_not_judged_before_the_key_s_day_with_off_or_with_no_key(tmp_path: Path, key: str) -> None:
    assert lane_author(tmp_path, _with_header_line("**Lane:** nobody\n"), key=key) == []


# ---- the open-Outcome key: the same login and the same lane
def laned(text: str, lane: str | None) -> str:
    """A ``sound()`` session file with a ``**Lane:**`` line after its status, or as it is for the bare login."""
    return text if lane is None else text.replace("**Status:** Living.\n", f"**Status:** Living.\n**Lane:** {lane}\n")


STILL_LANE = (
    "**Outcome:** is still open, and @{login} (lane {lane}) has a session file dated {day}: say whether it landed "
    "and what is left"
)


@pytest.mark.parametrize(
    ("open_lane", "later_lane", "flagged"),
    [
        ("builder", "builder", True),
        ("builder", "Builder", True),
        ("builder", None, False),
        ("builder", "main", False),
        (None, "builder", False),
        (None, None, True),
    ],
    ids=["same-lane", "same-lane-capital", "bare-later", "other-lane", "lane-later-on-bare", "bare-bare"],
)
def test_an_open_outcome_is_flagged_only_by_a_later_day_of_the_same_login_and_lane(
    tmp_path: Path, open_lane: str | None, later_lane: str | None, flagged: bool
) -> None:
    files = {
        INTENT_FILE: laned(sound(), open_lane),
        "Docs/journal/2026-10/2026-10-12-ada-0900.md": laned(sound(Outcome="landed"), later_lane),
    }
    if not flagged:
        want = []
    elif open_lane is None:
        want = [f"{INTENT_FILE}: {STILL.format(login='ada', day='2026-10-12')}"]
    else:
        want = [f"{INTENT_FILE}: {STILL_LANE.format(login='ada', lane=open_lane, day='2026-10-12')}"]
    assert intent_findings(tmp_path, files) == want


def test_the_ticket_rule_does_not_join_a_lane_file_and_a_bare_file_naming_one_ticket(tmp_path: Path) -> None:
    files = {
        INTENT_FILE: laned(on_board(BUILD_ID), "builder"),
        _day_file("2026-10-12"): on_board(BUILD_ID, outcome="landed"),  # the bare login, later, the same ticket
    }
    assert ticket_intent(tmp_path, files) == []
    files[_day_file("2026-10-12")] = laned(on_board(BUILD_ID, outcome="landed"), "builder")  # the same lane: flagged
    assert ticket_intent(tmp_path, files) == [
        f"{INTENT_FILE}: **Outcome:** is still open, and @ada (lane builder)'s session file dated 2026-10-12 names "
        f"{BUILD_ID} too: say whether it landed and what is left"
    ]


# ---- the check lane-handoff
LANE_FILE = _session_at(TODAY, "1000")  # ada's session file of the day the key starts
BARE_FILE = AUTHORED  # ada's, the same day, with no Lane line
NO_LANE_HANDOFF = (
    "@ada's lane builder has a session file, {rel}, and no handoff: a lane's session writes its own handoff the day "
    "it works"
)
NO_BARE_HANDOFF = (
    "@ada has a session file, {rel}, with no lane, and no handoff: a session writes its own handoff the day it works"
)
STALE_LANE = (
    "last updated {token}, before the newest session file of @ada's lane builder, {rel} ({day}): rewrite the handoff "
    "the day the lane works"
)
STALE_BARE = (
    "last updated {token}, before the newest session file of @ada with no lane, {rel} ({day}): rewrite the handoff "
    "the day the session works"
)


def lane_handoff(
    tmp: Path,
    files: dict[str, str],
    *,
    lanes: str = '"builder"',
    retired: str = "",
    key: str = LANE_FROM_TODAY,
    roster: bool = True,
    journal: str = "on",
) -> list[tuple[str, str]]:
    """The ``lane-handoff`` findings over the base corpus with ``files``, as ``(location, detail)``."""
    extra = key + (_roster_with(lanes, retired) if roster else "")
    root = write_repo(tmp, {**base_files(), **files}, framework=toml(journal=journal, extra=extra))
    return [(f.location, f.detail) for f in cd.check_lane_handoff(cd.load_context(root))]


def test_lane_handoff_is_registered_after_journal_day() -> None:
    names = list(cd.CHECKS)
    assert names[names.index("journal-day") + 1] == "lane-handoff"


def test_a_lane_with_a_session_file_and_no_handoff_is_a_finding_at_the_missing_path(tmp_path: Path) -> None:
    assert lane_handoff(tmp_path, {LANE_FILE: _lane_session("builder")}) == [
        (f"{PEOPLE}/ada.builder.md", NO_LANE_HANDOFF.format(rel=LANE_FILE))
    ]


@pytest.mark.parametrize(("updated", "stale"), [("2026-10-10", True), (TODAY, False), ("2026-10-12", False)])
def test_a_lane_handoff_dated_before_its_lanes_newest_file_is_a_finding(
    tmp_path: Path, updated: str, stale: bool
) -> None:
    files = {LANE_FILE: _lane_session("builder"), f"{PEOPLE}/ada.builder.md": _person(updated)}
    want = [(f"{PEOPLE}/ada.builder.md", STALE_LANE.format(token=updated, rel=LANE_FILE, day=TODAY))] if stale else []
    assert lane_handoff(tmp_path, files) == want


def test_a_retired_lane_and_a_lane_on_no_row_are_not_held(tmp_path: Path) -> None:
    files = {LANE_FILE: _lane_session("builder")}
    assert lane_handoff(tmp_path / "retired", files, lanes="", retired='"builder"') == []
    assert lane_handoff(tmp_path / "undeclared", files, lanes='"main"') == []


@pytest.mark.parametrize(("lanes", "retired"), [('"builder"', ""), ("", '"old"')], ids=["live", "retired-only"])
@pytest.mark.parametrize(("updated", "verdict"), [(None, "none"), ("2026-10-10", "stale"), (TODAY, "pass")])
def test_with_lanes_on_the_row_the_bare_login_is_held_to_its_own_handoff(
    tmp_path: Path, lanes: str, retired: str, updated: str | None, verdict: str
) -> None:
    files = {BARE_FILE: _lane_session(None)}
    if updated is not None:
        files[f"{PEOPLE}/ada.md"] = _person(updated)
    want = {
        "none": [(f"{PEOPLE}/ada.md", NO_BARE_HANDOFF.format(rel=BARE_FILE))],
        "stale": [(f"{PEOPLE}/ada.md", STALE_BARE.format(token="2026-10-10", rel=BARE_FILE, day=TODAY))],
        "pass": [],
    }[verdict]
    assert lane_handoff(tmp_path, files, lanes=lanes, retired=retired) == want


def test_the_bare_login_is_not_held_with_no_lanes_off_the_roster_or_with_no_roster(tmp_path: Path) -> None:
    assert lane_handoff(tmp_path / "no-lanes", {BARE_FILE: _lane_session(None)}, lanes="") == []
    zed = {_session_at(TODAY, "1100", "zed"): _lane_session(None, "zed")}
    assert lane_handoff(tmp_path / "off-roster", zed) == []
    assert lane_handoff(tmp_path / "no-roster", {BARE_FILE: _lane_session(None)}, roster=False) == []


def test_a_lane_written_in_capitals_is_its_lane(tmp_path: Path) -> None:
    files = {LANE_FILE: _lane_session("Builder"), f"{PEOPLE}/ada.builder.md": _person()}
    assert lane_handoff(tmp_path, files) == []


def test_a_session_file_dated_before_the_key_is_not_held(tmp_path: Path) -> None:
    files = {_session_at("2026-10-10", "1000"): _lane_session("builder")}
    assert lane_handoff(tmp_path, files) == []


@pytest.mark.parametrize(
    ("key", "journal"),
    [("", "on"), ('lane_rules_from = "off"\n', "on"), (LANE_FROM_TODAY, "off")],
    ids=["absent", "off", "journal-off"],
)
def test_lane_handoff_is_silent_with_no_key_with_off_and_with_the_journal_module_off(
    tmp_path: Path, key: str, journal: str
) -> None:
    files = {LANE_FILE: _lane_session("builder"), BARE_FILE: _lane_session(None)}
    assert lane_handoff(tmp_path, files, key=key, journal=journal) == []


def test_the_login_compares_ignoring_case_and_the_path_is_written_as_the_roster_writes_it(tmp_path: Path) -> None:
    roster = LANE_FROM_TODAY + _roster_with('"builder"').replace('login = "ada"', 'login = "Ada"')
    files = {**base_files(), BARE_FILE: _lane_session(None)}  # the file name says ada
    root = write_repo(tmp_path / "missing", files, framework=toml(extra=roster))
    found = [(f.location, f.detail) for f in cd.check_lane_handoff(cd.load_context(root))]
    assert found == [(f"{PEOPLE}/Ada.md", NO_BARE_HANDOFF.replace("@ada", "@Ada").format(rel=BARE_FILE))]
    root = write_repo(tmp_path / "there", {**files, f"{PEOPLE}/Ada.md": _person()}, framework=toml(extra=roster))
    assert cd.check_lane_handoff(cd.load_context(root)) == []


def test_a_handoff_with_no_real_day_is_left_to_the_handoff_check(tmp_path: Path) -> None:
    files = {
        LANE_FILE: _lane_session("builder"),
        f"{PEOPLE}/ada.builder.md": _person("2026-02-30"),
    }  # unreal, and before the file
    assert lane_handoff(tmp_path, files) == []


def test_an_unreadable_session_file_is_left_to_the_corpus_check(tmp_path: Path) -> None:
    root = write_repo(tmp_path, base_files(), framework=toml(extra=LANE_FROM_TODAY + _roster_with('"builder"')))
    (root / BARE_FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / BARE_FILE).write_bytes(b"\xff\xfe not utf-8")
    ctx = cd.load_context(root)
    assert BARE_FILE in ctx.unreadable and BARE_FILE not in ctx.texts
    assert cd.check_lane_handoff(ctx) == []
    # load_context lists readable files only; a context built by hand may list it, and its text is not read as empty
    listed = dataclasses.replace(ctx, files=tuple(sorted({*ctx.files, BARE_FILE})))
    assert cd.check_lane_handoff(listed) == []


@pytest.mark.parametrize("handoff", ["Docs/handoffs/people/ada.builder.md", "Docs/handoffs/people/ada.md"])
def test_an_unreadable_handoff_is_left_to_the_corpus_check_not_called_missing(tmp_path: Path, handoff: str) -> None:
    """The file exists: the corpus check names it, and ``lane-handoff`` does not say there is none."""
    files = base_files()
    files[_session_at(TODAY, "0900")] = _lane_session("builder")
    files[_session_at(TODAY, "1000")] = _lane_session(None)
    root = write_repo(tmp_path, files, framework=toml(extra=LANE_FROM_TODAY + _roster_with('"builder"')))
    other = "ada.md" if handoff.endswith("builder.md") else "ada.builder.md"
    (root / handoff).parent.mkdir(parents=True, exist_ok=True)
    (root / handoff).write_bytes(b"\xff\xfe not utf-8")
    (root / f"Docs/handoffs/people/{other}").write_text(_person(TODAY), encoding="utf-8")
    ctx = cd.load_context(root)
    assert handoff in ctx.unreadable
    assert cd.check_lane_handoff(ctx) == []


# --------------------------------------------------------------------------- deferral-ticket (#609)
DEFER_DAY = "2026-10-10"
DEFER_RULES = f'deferral_rules_from = "{DEFER_DAY}"\n'
DEFER_REL = "Docs/design/2026-10-10-a-design.md"
TICKET_LINK = "[the ticket](../plan/board/2026-10-05-an-idea.md)"
ISSUE_LINK = "[#42](https://github.com/someone/somewhere/issues/42)"
UNTICKETED = "deferred work names no ticket: link its board ticket or forge issue, or end it `No ticket: <reason>`"
PROSE = (
    "a deferral section written as prose: make each deferred item a list item at the margin, with its ticket or "
    "`No ticket:`"
)


def _deferred(
    tmp: Path,
    body: str,
    *,
    rel: str = DEFER_REL,
    rules: str = DEFER_RULES,
    added: dict[str, str] | None = None,
    unread: bool = False,
) -> list[str]:
    """``deferral-ticket``'s findings, as ``location detail``, over a directory board with ``rel`` holding ``body``;
    ``added`` is what git says each file's add day is (default: git has seen none, so every document is new), and
    ``unread`` is git giving no answer."""
    files = directory_board()
    files[rel] = f"# A document\n\n**Status:** Proposed.\n\n{body}"
    ctx = cd.load_context(write_repo(tmp, files, framework=toml(extra=rules)))
    ctx = dataclasses.replace(ctx, added_days=None if unread else (added or {}))
    return [f"{f.location} {f.detail}" for f in cd.check_deferral_ticket(ctx)]


def _section(*items: str, heading: str = "## Not in scope") -> str:
    return "Intro.\n\n" + heading + "\n\n" + "".join(f"{item}\n" for item in items) + "\n## Next\n\nMore.\n"


def test_deferral_ticket_names_an_item_with_no_ticket_by_its_line_and_its_first_words(tmp_path: Path) -> None:
    body = _section("- Animation, which needs a timeline we do not have yet and will not have for a while")
    assert _deferred(tmp_path, body) == [
        f"{DEFER_REL}:9 `Animation, which needs a timeline we do not have yet and wil` {UNTICKETED}"  # 60 characters
    ]


@pytest.mark.parametrize(
    "item",
    [
        f"- Curves: {TICKET_LINK}.",
        f"- Curves: {ISSUE_LINK}.",
        "- Curves. No ticket: smaller than a ticket when it arrives.",
        f"- Curves,\n  which wait on {TICKET_LINK}",  # on a continuation line
        f"- Curves\n  - its sub-part: {ISSUE_LINK}",  # in a nested item
        f"1. Curves: {TICKET_LINK}.",
        f"* Curves: {TICKET_LINK}.",
        f"+ Curves: {TICKET_LINK}.",
        "- Curves: [it](/Docs/plan/board/2026-10-05-an-idea.md).",  # from the root
        "- Curves: [it](https://github.com/someone/somewhere/issues/42#issuecomment-1).",
        "- Curves: [it][t].\n\n[t]: ../plan/board/2026-10-05-an-idea.md",  # reference-style
        "- Curves: [it][t].\n\n[t]: https://github.com/o/r/issues/3#issuecomment-1",  # a reference to a comment
        f"1) Curves: {TICKET_LINK}.",
        "- Curves: <https://github.com/someone/somewhere/issues/42>.",  # an autolink
        "- Curves: https://github.com/someone/somewhere/issues/42",  # a bare URL, which GitHub links
        "- Curves: [the\n  ticket](../plan/board/2026-10-05-an-idea.md).",  # link text that wraps
    ],
)
def test_deferral_ticket_passes_an_item_that_links_a_ticket_or_an_issue_or_says_why_not(
    tmp_path: Path, item: str
) -> None:
    assert _deferred(tmp_path, _section(item)) == []


@pytest.mark.parametrize(
    "item",
    [
        "- Curves: #42.",  # a bare number is no link
        "- Curves: [the board](../plan/BOARD.md).",  # the page, not a ticket
        "- Curves: [elsewhere](../standards/workflow.md).",
        "- Curves: [a pull](https://github.com/someone/somewhere/pull/42).",
        "- Curves: [issues](https://github.com/someone/somewhere/issues).",  # the list, not an issue
        "- Curves. No ticket:",  # no reason
        "- Curves. No ticket:   ",
        "- Curves. no ticket: lower case is not the words.",
        "- Curves: `[it](../plan/board/2026-10-05-an-idea.md)`.",  # in a code span: not a link
        "- Curves: [it](../plan/board/README.md).",  # the board's index, not a ticket
        "- Curves: [it](../plan/board/2026-10-05-an-idea.txt).",  # in the board, but no ticket file
        "- Curves: https://github.com/o/r/issues/3abc",  # no whole issue number
        "- Curves: seehttps://github.com/o/r/issues/3",  # glued to a word: no URL
        "- Curves: https:///issues/3",  # no host
        "- Curves: x/https://github.com/o/r/issues/3",  # after a slash: part of a path, no URL
        "- Curves: https://github.com/o/r<b>/issues/3",  # a URL ends at a tag
    ],
)
def test_deferral_ticket_refuses_what_only_looks_like_a_ticket(tmp_path: Path, item: str) -> None:
    assert _deferred(tmp_path, _section(item)) == [f"{DEFER_REL}:9 `{item[2:62].strip()}` {UNTICKETED}"]


@pytest.mark.parametrize(
    "heading",
    [
        "## Not in scope",
        "## Not in this increment",
        "## Not in this plan",
        "## Out of scope",
        "## What it does not do",
        "## What this does not do",
        "## What this does not do yet, and why",
        "### What phase 1 does not do",
        "## What does not do",
        "## 10. Out of scope",
        "### 2.3 Not in this plan",
        "## 8. Out of scope / follow-ups",
        "## *Not in scope*",
        "## **Out of scope**",
        "## _Not in this increment_",
        "## **10. Out of scope**",
        "## not in SCOPE",
        "## Out of scope ##",  # a closing sequence
        "## 10. *Out of scope*",  # a number, then emphasis
        "### 2.3 _Not in scope_",
    ],
)
def test_deferral_ticket_reads_every_heading_the_pattern_names(tmp_path: Path, heading: str) -> None:
    assert _deferred(tmp_path, _section("- Curves.", heading=heading)) == [f"{DEFER_REL}:9 `Curves.` {UNTICKETED}"]


@pytest.mark.parametrize(
    "heading",
    [
        "## Notes",
        "## Nothing in scope",
        "# Not in scope",
        "#### Not in scope",
        "## In scope",
        "##Not in scope",
        "## Not intended for",
        "## What does not change",
        "## What this does not decide",
        "### Not covered by this build",  # not the pattern's words
        "## Things not in scope",  # the words, but not at the start
    ],
)
def test_deferral_ticket_leaves_other_headings_alone(tmp_path: Path, heading: str) -> None:
    assert _deferred(tmp_path, _section("- Curves.", heading=heading)) == []


def test_deferral_ticket_reads_to_the_next_heading_of_its_level_and_through_deeper_ones(tmp_path: Path) -> None:
    body = "## Not in scope\n\n- One.\n\n### Later\n\n- Two.\n\n## Next\n\n- Three.\n"
    assert _deferred(tmp_path, body) == [
        f"{DEFER_REL}:7 `One.` {UNTICKETED}",
        f"{DEFER_REL}:11 `Two.` {UNTICKETED}",
    ]


def test_deferral_ticket_ends_a_third_level_section_at_a_second_level_heading(tmp_path: Path) -> None:
    body = "### Not in scope\n\n- One.\n\n## Next\n\n- Two.\n"
    assert _deferred(tmp_path, body) == [f"{DEFER_REL}:7 `One.` {UNTICKETED}"]


def test_deferral_ticket_reports_a_prose_section_once_and_an_empty_one_never(tmp_path: Path) -> None:
    prose = "## Out of scope\n\nAnimation and curves, both later.\nAnd instancers.\n\n## Next\n\nX.\n"
    assert _deferred(tmp_path / "prose", prose) == [f"{DEFER_REL}:5 `Out of scope` {PROSE}"]
    assert _deferred(tmp_path / "empty", "## Out of scope\n\n## Next\n\nX.\n") == []
    assert _deferred(tmp_path / "last", "## Out of scope\n") == []
    ending = "## Out of scope\n\nSome prose.\n"  # the document's last section is closed too
    assert _deferred(tmp_path / "ending", ending) == [f"{DEFER_REL}:5 `Out of scope` {PROSE}"]
    closed = "## Out of scope ##\n\nSome prose.\n"  # the closing sequence is not the heading's text
    assert _deferred(tmp_path / "closed", closed) == [f"{DEFER_REL}:5 `Out of scope` {PROSE}"]


def test_deferral_ticket_refuses_a_reference_to_what_only_looks_like_an_issue(tmp_path: Path) -> None:
    body = _section("- Curves [it][r].\n\n[r]: https://github.com/o/r/issues/3abc")
    assert _deferred(tmp_path, body) == [f"{DEFER_REL}:9 `Curves [it][r].` {UNTICKETED}"]


def test_deferral_ticket_skips_fenced_code_both_as_heading_and_as_item(tmp_path: Path) -> None:
    fenced_heading = "```markdown\n## Not in scope\n\n- Curves.\n```\n"
    assert _deferred(tmp_path / "heading", fenced_heading) == []
    fenced_item = "## Not in scope\n\n```text\n- Curves.\n```\n\n- Instancers. No ticket: never.\n"
    assert _deferred(tmp_path / "item", fenced_item) == []


def test_deferral_ticket_reads_designs_specs_and_plans_and_nothing_else(tmp_path: Path) -> None:
    body = _section("- Curves.")
    for rel in ("Docs/superpowers/specs/s.md", "Docs/superpowers/plans/p.md", "Docs/design/sub/d.md"):
        assert _deferred(tmp_path / posixpath.basename(rel), body, rel=rel) == [f"{rel}:9 `Curves.` {UNTICKETED}"]
    for rel in ("Docs/design/README.md", "Docs/standards/x.md", "Docs/notes.md"):
        assert _deferred(tmp_path / rel.replace("/", "_"), body, rel=rel) == []


def test_deferral_ticket_holds_a_document_git_added_on_the_day_or_never_saw_and_not_one_before(
    tmp_path: Path,
) -> None:
    body = _section("- Curves.")
    held = [f"{DEFER_REL}:9 `Curves.` {UNTICKETED}"]
    assert _deferred(tmp_path / "on", body, added={DEFER_REL: DEFER_DAY}) == held
    assert _deferred(tmp_path / "after", body, added={DEFER_REL: "2026-11-01"}) == held
    assert _deferred(tmp_path / "unseen", body, added={"Docs/design/other.md": "2026-01-01"}) == held
    assert _deferred(tmp_path / "before", body, added={DEFER_REL: "2026-10-09"}) == []


@pytest.mark.parametrize("rules", ["", 'deferral_rules_from = "off"\n'], ids=["no key", "off"])
def test_deferral_ticket_is_silent_with_no_key_or_off(tmp_path: Path, rules: str) -> None:
    assert _deferred(tmp_path, _section("- Curves."), rules=rules) == []


def test_deferral_ticket_is_silent_when_git_gave_no_answer(tmp_path: Path) -> None:
    assert _deferred(tmp_path, _section("- Curves."), unread=True) == []


def test_deferral_ticket_reads_a_crlf_document_by_the_same_lines(tmp_path: Path) -> None:
    files = directory_board()
    files[DEFER_REL] = "# D\r\n\r\n**Status:** Proposed.\r\n\r\n## Not in scope\r\n\r\n- Curves.\r\n"
    root = write_repo(tmp_path, files, framework=toml(extra=DEFER_RULES))
    ctx = dataclasses.replace(cd.load_context(root), added_days={})
    assert [f"{f.location} {f.detail}" for f in cd.check_deferral_ticket(ctx)] == [
        f"{DEFER_REL}:7 `Curves.` {UNTICKETED}"
    ]


# ---- the add days, from git
def _dated_commit(root: Path, day: str, *paths: str) -> None:
    _git(root, "add", "--", *paths)
    env = {**os.environ, "GIT_COMMITTER_DATE": f"{day}T23:30:00-05:00", "GIT_AUTHOR_DATE": f"{day}T12:00:00+00:00"}
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "x"],
        check=True,
        capture_output=True,
        env=env,
    )


def test_added_days_are_the_utc_day_of_the_oldest_commit_that_added_each_document(tmp_path: Path) -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    files = directory_board()
    files["Docs/design/2026-10-01-old.md"] = _doc()
    files["Docs/superpowers/specs/ünïcode spec.md"] = _doc()
    root = write_repo(tmp_path, files)
    _git(root, "init", "-q", "-b", "main")
    _dated_commit(root, "2026-10-01", "Docs/design/2026-10-01-old.md")
    _dated_commit(root, "2026-10-03", "Docs/superpowers/specs/ünïcode spec.md")
    _git(root, "rm", "-q", "--cached", "Docs/design/2026-10-01-old.md")
    _dated_commit(root, "2026-10-05")  # deleted from the index: the file stays in the tree
    _dated_commit(root, "2026-10-07", "Docs/design/2026-10-01-old.md")  # added again: the oldest add wins
    (root / "Docs" / "superpowers" / "plans").mkdir(parents=True, exist_ok=True)
    (root / "Docs" / "superpowers" / "plans" / "new.md").write_text(_doc(), encoding="utf-8")  # never committed
    days, note = cd.read_added_days(root, fc.DocsConfig().terms_dirs, cd.run_git)
    # 23:30 at UTC-5 is 04:30 the next day in UTC
    assert days == {
        "Docs/design/2026-10-01-old.md": "2026-10-02",
        "Docs/superpowers/specs/ünïcode spec.md": "2026-10-04",
    }
    assert note == ""


def test_added_days_name_documents_from_the_root_given_when_it_is_below_the_repository_s_top(tmp_path: Path) -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    design = tmp_path / "sub" / "Docs" / "design"
    design.mkdir(parents=True)
    (design / "a.md").write_text(_doc(), encoding="utf-8")
    _git(tmp_path, "init", "-q", "-b", "main")
    _dated_commit(tmp_path, "2026-10-01", "sub/Docs/design/a.md")
    days, note = cd.read_added_days(tmp_path / "sub", fc.DocsConfig().terms_dirs, cd.run_git)
    assert (days, note) == ({"Docs/design/a.md": "2026-10-02"}, "")


def test_a_merge_in_progress_below_the_repository_s_top_reads_merge_heads_from_the_root_given(tmp_path: Path) -> None:
    """Below the top, git names ``MERGE_HEAD`` relative to the root given (``../.git/MERGE_HEAD``), not to the top."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    design = tmp_path / "sub" / "Docs" / "design"
    design.mkdir(parents=True)
    for name in ("base.md", "side.md"):
        (design / name).write_text(_doc(), encoding="utf-8")
    _git(tmp_path, "init", "-q", "-b", "main")
    _dated_commit(tmp_path, "2026-10-01", "sub/Docs/design/base.md")
    _git(tmp_path, "checkout", "-q", "-b", "side")
    _dated_commit(tmp_path, "2026-10-03", "sub/Docs/design/side.md")
    _git(tmp_path, "checkout", "-q", "main")
    who = ("-c", "user.name=t", "-c", "user.email=t@example.com")
    _git(tmp_path, *who, "merge", "-q", "--no-ff", "--no-commit", "side")
    days, note = cd.read_added_days(tmp_path / "sub", fc.DocsConfig().terms_dirs, cd.run_git)
    assert (days, note) == ({"Docs/design/base.md": "2026-10-02", "Docs/design/side.md": "2026-10-04"}, "")


def test_a_renamed_document_takes_its_rename_s_day(tmp_path: Path) -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    root = write_repo(tmp_path, {"Docs/design/a.md": _doc()})
    _git(root, "init", "-q", "-b", "main")
    _dated_commit(root, "2026-10-01", "Docs/design/a.md")
    _git(root, "mv", "Docs/design/a.md", "Docs/design/b.md")
    _dated_commit(root, "2026-10-05")
    days, _ = cd.read_added_days(root, fc.DocsConfig().terms_dirs, cd.run_git)
    assert days is not None and days.get("Docs/design/b.md") == "2026-10-06", days


def test_a_document_first_added_in_a_merge_takes_the_merge_s_day(tmp_path: Path) -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    root = write_repo(tmp_path, {"Docs/design/base.md": _doc(), "Docs/design/side.md": _doc()})
    _git(root, "init", "-q", "-b", "main")
    _dated_commit(root, "2026-10-01", "Docs/design/base.md")
    _git(root, "checkout", "-q", "-b", "side")
    _dated_commit(root, "2026-10-03", "Docs/design/side.md")
    _git(root, "checkout", "-q", "main")
    (root / "Docs" / "design" / "base.md").write_text(_doc(body="Changed.\n"), encoding="utf-8")
    _dated_commit(root, "2026-10-05", "Docs/design/base.md")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "merge", "-q", "--no-ff", "--no-commit", "side")
    (root / "Docs" / "design" / "merged.md").write_text(_doc(), encoding="utf-8")  # written in the merge itself
    _dated_commit(root, "2026-10-09", "Docs/design/merged.md")
    days, _ = cd.read_added_days(root, fc.DocsConfig().terms_dirs, cd.run_git)
    assert days == {
        "Docs/design/base.md": "2026-10-02",
        "Docs/design/side.md": "2026-10-04",
        "Docs/design/merged.md": "2026-10-10",
    }


def test_a_document_a_merge_in_progress_brings_in_takes_its_own_commit_s_day(tmp_path: Path) -> None:
    """The commit hook runs before a merge is committed: a document the merged branch added is staged but not yet in
    HEAD's history, and read as never seen it would be held, so the hook would refuse the merge."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    root = write_repo(tmp_path, {"Docs/design/base.md": _doc(), "Docs/design/side.md": _doc()})
    _git(root, "init", "-q", "-b", "main")
    _dated_commit(root, "2026-10-01", "Docs/design/base.md")
    _git(root, "checkout", "-q", "-b", "side")
    _dated_commit(root, "2026-10-03", "Docs/design/side.md")
    _git(root, "checkout", "-q", "main")
    (root / "Docs" / "design" / "main.md").write_text(_doc(), encoding="utf-8")  # only on HEAD's side
    _dated_commit(root, "2026-10-05", "Docs/design/main.md")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "merge", "-q", "--no-ff", "--no-commit", "side")
    days, _ = cd.read_added_days(root, fc.DocsConfig().terms_dirs, cd.run_git)
    assert days == {
        "Docs/design/base.md": "2026-10-02",
        "Docs/design/side.md": "2026-10-04",
        "Docs/design/main.md": "2026-10-06",
    }


def test_an_octopus_merge_in_progress_dates_what_every_head_brings_in(tmp_path: Path) -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    root = write_repo(tmp_path, {"Docs/design/base.md": _doc(), "Docs/design/a.md": _doc(), "Docs/design/b.md": _doc()})
    _git(root, "init", "-q", "-b", "main")
    _dated_commit(root, "2026-10-01", "Docs/design/base.md")
    for branch, day in (("a", "2026-10-03"), ("b", "2026-10-05")):
        _git(root, "checkout", "-q", "-b", branch, "main")
        _dated_commit(root, day, f"Docs/design/{branch}.md")
    _git(root, "checkout", "-q", "main")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "merge", "-q", "--no-commit", "a", "b")
    assert len((root / ".git" / "MERGE_HEAD").read_text(encoding="ascii").split()) == 2  # the fixture is an octopus
    days, _ = cd.read_added_days(root, fc.DocsConfig().terms_dirs, cd.run_git)
    assert days == {
        "Docs/design/base.md": "2026-10-02",
        "Docs/design/a.md": "2026-10-04",
        "Docs/design/b.md": "2026-10-06",
    }


def test_a_merge_in_progress_in_a_linked_worktree_reads_the_worktree_s_own_merge_heads(tmp_path: Path) -> None:
    """In a linked worktree ``.git`` is a file, and the merge's heads are under the main repository's ``.git``, which
    only ``git rev-parse --git-path`` names."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    root = write_repo(tmp_path / "main", {"Docs/design/base.md": _doc(), "Docs/design/side.md": _doc()})
    _git(root, "init", "-q", "-b", "main")
    _dated_commit(root, "2026-10-01", "Docs/design/base.md")
    _git(root, "checkout", "-q", "-b", "side")
    _dated_commit(root, "2026-10-03", "Docs/design/side.md")
    _git(root, "checkout", "-q", "main")
    linked = tmp_path / "linked"
    _git(root, "worktree", "add", "-q", "-b", "work", str(linked), "main")
    _git(linked, "-c", "user.name=t", "-c", "user.email=t@example.com", "merge", "-q", "--no-ff", "--no-commit", "side")
    assert (linked / ".git").is_file()  # the fixture is a linked worktree
    days, _ = cd.read_added_days(linked, fc.DocsConfig().terms_dirs, cd.run_git)
    assert days == {"Docs/design/base.md": "2026-10-02", "Docs/design/side.md": "2026-10-04"}


def test_a_git_that_names_no_merge_head_path_stops_the_run(tmp_path: Path) -> None:
    def run(argv: list[str]) -> tuple[int, str, str]:
        if "--is-inside-work-tree" in argv:
            return 0, "true\n", ""
        if "--is-shallow-repository" in argv:
            return 0, "false\n", ""
        if "--git-path" in argv:
            return 0, "\n", ""
        return 0, "abc\n", ""

    with pytest.raises(cd.BaseError, match="answered no path"):
        cd.read_added_days(tmp_path, fc.DocsConfig().terms_dirs, run)


def test_merge_heads_are_none_with_no_file_and_every_line_of_one(tmp_path: Path) -> None:
    assert cd._merge_heads(tmp_path / "MERGE_HEAD") == []
    one, two = "a" * 40, "b" * 64  # SHA-1 and SHA-256 names
    (tmp_path / "MERGE_HEAD").write_text(f"{one}\n{two}\n", encoding="ascii")
    assert cd._merge_heads(tmp_path / "MERGE_HEAD") == [one, two]


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"\n",
        b"not-a-commit\n",
        b"a" * 40 + b"\nnot-a-commit\n",
        b"a" * 39 + b"\n",
        b"a" * 41 + b"\n",
        b"A" * 40 + b"\n",
        b"\xff" * 40,
        None,
    ],
    ids=["empty", "blank", "a word", "one good one bad", "short", "long", "upper case", "not ascii", "a folder"],
)
def test_a_merge_head_file_the_check_cannot_read_stops_the_run(tmp_path: Path, content: bytes | None) -> None:
    path = tmp_path / "MERGE_HEAD"
    if content is None:
        path.mkdir()
    else:
        path.write_bytes(content)
    with pytest.raises(cd.BaseError):
        cd._merge_heads(path)


def test_added_days_say_why_not_for_no_work_tree_no_commit_and_a_shallow_clone(tmp_path: Path) -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    loose = write_repo(tmp_path / "loose", {"a.md": "x\n"})
    assert cd.read_added_days(loose, fc.DocsConfig().terms_dirs, cd.run_git) == (
        None,
        f"{loose} is not a git work tree",
    )
    empty = write_repo(tmp_path / "empty", {"a.md": "x\n"})
    _git(empty, "init", "-q", "-b", "main")
    assert cd.read_added_days(empty, fc.DocsConfig().terms_dirs, cd.run_git) == ({}, "")  # nothing committed: all new
    full = write_repo(tmp_path / "full", {"Docs/design/d.md": _doc()})
    _git(full, "init", "-q", "-b", "main")
    _dated_commit(full, "2026-10-01", "Docs/design/d.md")
    (full / "Docs" / "design" / "d.md").write_text(_doc("Living", "Changed.\n"), encoding="utf-8")
    _dated_commit(full, "2026-10-02", "Docs/design/d.md")
    (full / "Docs" / "design" / "d.md").write_text(_doc("Living", "Changed again.\n"), encoding="utf-8")
    _dated_commit(full, "2026-10-03", "Docs/design/d.md")
    shallow = tmp_path / "shallow"
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", f"file://{full.as_posix()}", str(shallow)],
        check=True,
        capture_output=True,
    )
    days, note = cd.read_added_days(shallow, fc.DocsConfig().terms_dirs, cd.run_git)
    assert days is None and note == "a shallow clone: history is cut, so the day each document was added is unknown"


def test_added_days_are_none_with_no_git(tmp_path: Path) -> None:
    def missing(argv: list[str]) -> tuple[int, str, str]:
        raise FileNotFoundError("git")

    days, note = cd.read_added_days(tmp_path, fc.DocsConfig().terms_dirs, missing)
    assert days is None and note.startswith("git could not be run (FileNotFoundError")


@pytest.mark.parametrize("failing", ["--is-inside-work-tree", "HEAD", "--is-shallow-repository", "MERGE_HEAD", "log"])
def test_a_git_that_fails_otherwise_stops_the_run(tmp_path: Path, failing: str) -> None:
    def run(argv: list[str]) -> tuple[int, str, str]:
        if failing in argv:
            return 128, "", "fatal: something broke"
        if "--is-inside-work-tree" in argv:
            return 0, "true\n", ""
        if "--is-shallow-repository" in argv:
            return 0, "false\n", ""
        return 0, "abc\n", ""

    with pytest.raises(cd.BaseError, match="something broke"):
        cd.read_added_days(tmp_path, fc.DocsConfig().terms_dirs, run)


@pytest.mark.parametrize("stamp", ["garbage", "", "12x", "99999999999999999999", "-99999999999999"])
def test_a_record_with_a_time_no_day_holds_stops_the_run_and_never_crashes(tmp_path: Path, stamp: str) -> None:
    log = f"\x01{stamp}\n\0Docs/design/bad.md\0\x011791160200\n\0Docs/design/good.md\0"

    def run(argv: list[str]) -> tuple[int, str, str]:
        if "--is-inside-work-tree" in argv:
            return 0, "true\n", ""
        if "--is-shallow-repository" in argv:
            return 0, "false\n", ""
        if "log" in argv:
            return 0, log, ""
        return 0, "abc\n", ""

    with pytest.raises(cd.BaseError, match="a record of git log that the check cannot read"):
        cd.read_added_days(tmp_path, fc.DocsConfig().terms_dirs, run)


def test_main_says_when_deferral_ticket_could_not_read_git(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = write_repo(tmp_path, base_files(), framework=toml(extra=DEFER_RULES))

    def run(argv: list[str]) -> tuple[int, str, str]:
        return 128, "", "fatal: not a git repository (or any of the parent directories): .git"

    cd.main([str(root)], env={}, git=run)
    assert f"deferral-ticket: skipped: {root} is not a git work tree" in capsys.readouterr().out


def test_main_never_reads_add_days_with_no_deferral_rules_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = write_repo(tmp_path, base_files(), framework=toml())
    asked: list[list[str]] = []

    def run(argv: list[str]) -> tuple[int, str, str]:
        asked.append(argv)
        return 128, "", "fatal: not a git repository (or any of the parent directories): .git"

    cd.main([str(root)], env={}, git=run)
    assert "deferral-ticket" not in capsys.readouterr().out
    assert not [argv for argv in asked if "--diff-filter=A" in argv]


def test_main_runs_deferral_ticket_over_git_s_add_days_and_reports_its_finding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    files = directory_board()
    files[DEFER_REL] = f"# A document\n\n**Status:** Proposed.\n\n{_section('- Curves, untracked.')}"
    root = write_repo(tmp_path, files, framework=toml(extra=DEFER_RULES))
    _git(root, "init", "-q", "-b", "main")
    _dated_commit(root, "2026-10-12", ".")
    code = cd.main([str(root)], env={})
    out = capsys.readouterr().out
    assert f"{DEFER_REL}:9" in out and UNTICKETED in out, out
    assert code == 1


def test_main_stops_with_exit_2_when_git_log_fails_and_never_skips_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = write_repo(tmp_path, base_files(), framework=toml(extra=DEFER_RULES))

    def run(argv: list[str]) -> tuple[int, str, str]:
        if "--is-inside-work-tree" in argv:
            return 0, "true\n", ""
        if "--is-shallow-repository" in argv:
            return 0, "false\n", ""
        if "--diff-filter=A" in argv:
            return 128, "", "fatal: the add-day log broke"
        if "--git-path" in argv:
            return 0, ".git/MERGE_HEAD\n", ""  # no merge in progress: git names a file that is not there
        if "--verify" in argv:
            return 0, "abc\n", ""
        return 128, "", "fatal: not a git repository (or any of the parent directories): .git"

    code = cd.main([str(root)], env={}, git=run)
    captured = capsys.readouterr()
    assert "the add-day log broke" in captured.err and "deferral-ticket: skipped" not in captured.out
    assert code == 2


def test_a_document_listed_twice_takes_its_earliest_add_day(tmp_path: Path) -> None:
    def stamp(day: str) -> int:
        return int(datetime.fromisoformat(f"{day}T12:00:00+00:00").timestamp())

    log = f"\x01{stamp('2026-10-01')}\n\0{DEFER_REL}\0\x01{stamp('2026-10-20')}\n\0{DEFER_REL}\0"

    def run(argv: list[str]) -> tuple[int, str, str]:
        if "--is-inside-work-tree" in argv:
            return 0, "true\n", ""
        if "--is-shallow-repository" in argv:
            return 0, "false\n", ""
        if "--diff-filter=A" in argv:
            return 0, log, ""
        return 0, "abc\n", ""

    assert cd.read_added_days(tmp_path, ("Docs/design",), run) == ({DEFER_REL: "2026-10-01"}, "")


def test_the_add_day_log_is_read_with_signatures_off(tmp_path: Path) -> None:
    seen: list[list[str]] = []

    def run(argv: list[str]) -> tuple[int, str, str]:
        seen.append(argv)
        if "--is-inside-work-tree" in argv:
            return 0, "true\n", ""
        if "--is-shallow-repository" in argv:
            return 0, "false\n", ""
        if "--git-path" in argv:
            return 0, ".git/MERGE_HEAD\n", ""  # no merge in progress: git names a file that is not there
        return 0, "abc\n" if "--verify" in argv else "", ""

    cd.read_added_days(tmp_path, fc.DocsConfig().terms_dirs, run)
    (log,) = [argv for argv in seen if "--diff-filter=A" in argv]
    at = log.index("log.showSignature=false")
    assert log[at - 1] == "-c" and at < log.index("log")


def test_a_git_that_says_not_a_repository_in_any_case_gives_no_add_days(tmp_path: Path) -> None:
    def run(argv: list[str]) -> tuple[int, str, str]:
        return 128, "", "fatal: Not a Git repository (or any of the parent directories): .git\n"

    days, why = cd.read_added_days(tmp_path, fc.DocsConfig().terms_dirs, run)
    assert days is None and "not a git work tree" in why


# ---- the key
@pytest.mark.parametrize("value", ['"2026-10-10"', '"off"'])
def test_deferral_rules_from_reads_a_day_or_off(tmp_path: Path, value: str) -> None:
    config = fc.parse_framework_text(toml(extra=f"deferral_rules_from = {value}\n"))
    assert config.deferral_rules_from == value.strip('"')
    assert fc.parse_framework_text(fc.dump_framework(config)).deferral_rules_from == value.strip('"')


@pytest.mark.parametrize("value", ['"2026-02-30"', '"soon"', "2026-10-10", '""', "1"])
def test_deferral_rules_from_refuses_anything_else(value: str) -> None:
    with pytest.raises(fc.ConfigError, match=r"checks\.deferral_rules_from.*must be a quoted day"):
        fc.parse_framework_text(toml(extra=f"deferral_rules_from = {value}\n"))


def _answering_git(tmp: Path, log: str = "", raise_at: str | None = None, error: type[OSError] = TimeoutError):
    """A git that answers as a work tree with history, ``log`` for the log, and raises ``error`` at ``raise_at``."""

    def run(argv: list[str]) -> tuple[int, str, str]:
        if raise_at is not None and raise_at in argv:
            raise error(f"git {raise_at} did not answer")
        if "--is-inside-work-tree" in argv:
            return 0, "true\n", ""
        if "--is-shallow-repository" in argv:
            return 0, "false\n", ""
        if "log" in argv:
            return 0, log, ""
        return 0, "abc\n", ""

    return run


@pytest.mark.parametrize("log", ["not a log at all\0Docs/design/a.md\0", "Docs/design/a.md\0"])
def test_git_log_output_with_no_record_in_it_stops_the_run(tmp_path: Path, log: str) -> None:
    with pytest.raises(cd.BaseError, match="git log wrote no record the check can read"):
        cd.read_added_days(tmp_path, fc.DocsConfig().terms_dirs, _answering_git(tmp_path, log))


def test_git_log_with_nothing_added_is_an_empty_answer(tmp_path: Path) -> None:
    assert cd.read_added_days(tmp_path, fc.DocsConfig().terms_dirs, _answering_git(tmp_path, "")) == ({}, "")


@pytest.mark.parametrize("raise_at", ["--is-inside-work-tree", "HEAD", "--is-shallow-repository", "--git-path", "log"])
@pytest.mark.parametrize("error", [TimeoutError, PermissionError], ids=["timeout", "refused"])
def test_a_git_that_times_out_or_is_refused_stops_the_run_and_is_never_a_skip(
    tmp_path: Path, raise_at: str, error: type[OSError]
) -> None:
    with pytest.raises(cd.BaseError, match="did not answer"):
        cd.read_added_days(tmp_path, fc.DocsConfig().terms_dirs, _answering_git(tmp_path, "", raise_at, error))


def test_a_context_not_built_by_main_holds_nothing_until_git_is_read(tmp_path: Path) -> None:
    files = directory_board()
    files[DEFER_REL] = f"# A document\n\n**Status:** Proposed.\n\n{_section('- Curves.')}"
    ctx = cd.load_context(write_repo(tmp_path, files, framework=toml(extra=DEFER_RULES)))
    assert ctx.added_days is None and cd.check_deferral_ticket(ctx) == []


@pytest.mark.parametrize("rule", ["- - -", "* * *", "***", "___", "-----"])
def test_deferral_ticket_reads_a_thematic_break_as_no_item(tmp_path: Path, rule: str) -> None:
    body = _section("- Curves. No ticket: never.", rule, "- Instancers. No ticket: never.")
    assert _deferred(tmp_path, body) == []


def test_an_unreadable_design_earns_no_deferral_finding_and_is_left_to_the_corpus_check(tmp_path: Path) -> None:
    files = directory_board()
    root = write_repo(tmp_path, files, framework=toml(extra=DEFER_RULES))
    (root / "Docs" / "design").mkdir(parents=True, exist_ok=True)
    (root / DEFER_REL).write_bytes(b"\xff\xfe## Not in scope\n\n- Curves.\n")
    ctx = dataclasses.replace(cd.load_context(root), added_days={})
    assert DEFER_REL in ctx.unreadable and cd.check_deferral_ticket(ctx) == []


@pytest.mark.parametrize("answer", ["", "maybe\n"], ids=["empty", "neither"])
def test_a_work_tree_answer_that_is_neither_true_nor_false_stops_the_run(tmp_path: Path, answer: str) -> None:
    def run(argv: list[str]) -> tuple[int, str, str]:
        return (0, answer, "") if "--is-inside-work-tree" in argv else (0, "", "")

    with pytest.raises(cd.BaseError, match="--is-inside-work-tree"):
        cd.read_added_days(tmp_path, fc.DocsConfig().terms_dirs, run)


def test_a_work_tree_answer_of_false_is_a_skip(tmp_path: Path) -> None:
    def run(argv: list[str]) -> tuple[int, str, str]:
        return (0, "false\n", "") if "--is-inside-work-tree" in argv else (0, "", "")

    assert cd.read_added_days(tmp_path, fc.DocsConfig().terms_dirs, run) == (None, f"{tmp_path} is not a git work tree")


@pytest.mark.parametrize("answer", ["", "maybe\n"], ids=["empty", "neither"])
def test_a_shallow_answer_that_is_neither_true_nor_false_stops_the_run(tmp_path: Path, answer: str) -> None:
    def run(argv: list[str]) -> tuple[int, str, str]:
        if "--is-inside-work-tree" in argv:
            return 0, "true\n", ""
        if "--is-shallow-repository" in argv:
            return 0, answer, ""
        return 0, "abc\n", ""

    with pytest.raises(cd.BaseError, match="--is-shallow-repository"):
        cd.read_added_days(tmp_path, fc.DocsConfig().terms_dirs, run)


def test_no_module_level_name_of_check_docs_is_assigned_twice() -> None:
    tree = ast.parse(Path(cd.__file__).read_text(encoding="utf-8"))
    names = [
        target.id
        for node in tree.body
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
        if isinstance(target, ast.Name)
    ]
    assert sorted({name for name in names if names.count(name) > 1}) == []


@pytest.mark.parametrize("underline", ["-----", "====="])
def test_an_underlined_title_is_no_heading_so_the_section_runs_on_and_none_opens(
    tmp_path: Path, underline: str
) -> None:
    runs_on = f"Intro.\n\n## Not in scope\n\n- Curves. No ticket: never.\n\nLater\n{underline}\n\n- Instancers.\n"
    assert _deferred(tmp_path / "on", runs_on) == [f"{DEFER_REL}:14 `Instancers.` {UNTICKETED}"]
    opens = f"Intro.\n\nNot in scope\n{underline}\n\n- Curves.\n\n## Next\n\nMore.\n"
    assert _deferred(tmp_path / "none", opens) == []


@pytest.mark.parametrize(
    "between",
    [
        "Some text\n```\ncode\n```\n---\n",
        "Some text\n~~~\ncode\n~~~\n---\n",
        "> a note\n---\n",
        "| x |\n|---|\n| y |\n---\n",
        "<br>\n---\n",
        "Some text\n\n    code\n---\n",
    ],
    ids=["backtick-fence", "tilde-fence", "blockquote", "table", "html", "indented-code"],
)
def test_a_rule_after_any_block_keeps_the_section_open(tmp_path: Path, between: str) -> None:
    body = f"## Not in scope\n\n- Curves. No ticket: never.\n\n{between}\n- Instancers.\n"
    findings = _deferred(tmp_path, body)
    assert len(findings) == 1 and f"`Instancers.` {UNTICKETED}" in findings[0], findings


def test_a_title_above_a_fence_and_a_rule_opens_no_section(tmp_path: Path) -> None:
    body = "## Design\n\nNot in this release; the reader is:\n```\nx\n```\n---\n\n- Curves.\n"
    assert _deferred(tmp_path, body) == []


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("- Curves.\n- Animation. No ticket: later.\n", ["Curves."]),
        ("1. Curves.\n2) Animation.\n* Rigs.\n+ Hair.\n", ["Curves.", "Animation.", "Rigs.", "Hair."]),
        ("-\tCurves.\n", ["Curves."]),
        ("-\n- Animation. No ticket: later.\n", [""]),
        # a list marker needs a space after it, and the list starts at the margin
        ("-Curves.\n", "prose"),
        ("  - Curves.\n", "prose"),
        ("\t- Curves.\n", "prose"),
        # what follows the first line is the item's: a line with no blank before it, an indented one, a nested list
        ("- Curves\nNo ticket: later.\n", []),
        ("- Curves\n\n  No ticket: later.\n", []),
        ("- Curves\n\n\tNo ticket: later.\n", []),
        ("- Curves\n  - No ticket: in the list under it.\n", []),
        ("- Curves\n  ```\n  x\n  ```\n  No ticket: after an indented fence.\n", []),
        ("- Curves\n<details>No ticket: in a tag.</details>\n", []),
        # an item ends at a line at the margin after a blank line, a rule, a fence or a comment at the margin
        ("- Curves\n\nNo ticket: a paragraph after the list.\n", ["Curves"]),
        ("- Curves\n---\nNo ticket: after a rule.\n", ["Curves"]),
        ("- Curves\n  ---\n  No ticket: after a rule in the item.\n", []),
        ("- Curves\n```\nx\n```\nNo ticket: after a fence.\n", ["Curves"]),
        ("- Curves\n  ```\n  x\n  ```\nNo ticket: after a fence in the item.\n", ["Curves"]),
        ("- Curves\n<!-- a note -->\nNo ticket: after a comment.\n", ["Curves"]),
        ("- Curves\n```\nx\n```\n  No ticket: indented, after a fence at the margin.\n", ["Curves"]),
        ("- Curves\n### Sub\nNo ticket: under a deeper heading.\n", ["Curves"]),
        # a heading closes the section wherever it is indented, up to three spaces
        ("- Curves. No ticket: later.\n  ## Detail\n- Animation.\n", []),
        # four spaces in is no heading: the line is the item's
        ("- Curves\n    ## Next\n  No ticket: later.\n", []),
        # a heading of any level is no prose, and ends the item
        ("#### Detail\n", []),
        # an indented line after a rule, or after a paragraph that ended the item, is not the item's
        ("- Curves\n---\n  No ticket: indented, after a rule.\n", ["Curves"]),
        ("- Curves\n\nA paragraph.\n  No ticket: indented, after the paragraph.\n", ["Curves"]),
        # two dashes are no rule, and ten digits no list marker
        ("- Curves\n--\nNo ticket: after two dashes.\n", []),
        ("1234567890. Curves.\n", "prose"),
    ],
    ids=[
        "margin-items",
        "every-marker",
        "tab-after-marker",
        "empty-item",
        "no-space",
        "indented-list",
        "tabbed-list",
        "line-with-no-blank",
        "indented-after-blank",
        "tab-after-blank",
        "nested-list",
        "indented-fence",
        "tag-on-a-line",
        "margin-after-blank",
        "rule",
        "indented-rule",
        "margin-fence",
        "fence-closing-the-item",
        "margin-comment",
        "indented-after-a-margin-fence",
        "deeper-heading",
        "indented-heading",
        "four-spaces-is-no-heading",
        "deepest-heading",
        "indented-after-a-rule",
        "indented-after-a-paragraph",
        "two-dashes",
        "ten-digits",
    ],
)
def test_an_item_is_a_list_line_at_the_margin_and_runs_to_the_next_break(
    tmp_path: Path, body: str, expected: object
) -> None:
    """The deferral section's reading, as the workflow states it: not CommonMark's, but one a writer can predict."""
    findings = _deferred(tmp_path, f"## Not in scope\n\n{body}\n## Next\n\nMore.\n")
    if expected == "prose":
        assert findings == [f"{DEFER_REL}:5 `Not in scope` {PROSE}"]
    else:
        assert [f.split("`")[1] for f in findings] == expected, findings


def test_a_deferral_heading_inside_an_open_section_neither_reopens_nor_resets_it(tmp_path: Path) -> None:
    body = "## Not in scope\n\n- A. No ticket: x.\n\n### Out of scope\n\nProse.\n\n### Later\n\n- B.\n"
    assert _deferred(tmp_path, body) == [f"{DEFER_REL}:15 `B.` {UNTICKETED}"]


def test_an_item_of_forty_thousand_lines_is_read_in_linear_time() -> None:
    text = "## Not in scope\n\n- Curves\n" + "  and more\n" * 40_000
    began = time.monotonic()
    (found,) = cd.deferrals(text)
    assert time.monotonic() - began < 5, "the reader is not linear in an item's lines"
    assert found.text.count("and more") == 40_000


@pytest.mark.parametrize(
    "item",
    ["- Curves `No ticket: later`.", "- Curves `https://github.com/o/r/issues/3`."],
    ids=["no-ticket", "issue-url"],
)
def test_a_tie_inside_a_code_span_is_no_tie(tmp_path: Path, item: str) -> None:
    (finding,) = _deferred(tmp_path, _section(item))
    assert finding.startswith(f"{DEFER_REL}:9 `Curves `") and finding.endswith(UNTICKETED), finding


def test_an_issue_linked_by_a_reference_definition_ties_its_item(tmp_path: Path) -> None:
    body = _section("- Curves, [the issue][r].", "", "[r]: https://github.com/o/r/issues/3")
    assert _deferred(tmp_path, body) == []


def test_a_url_search_over_hostile_text_is_linear() -> None:
    text = "Curves http://" + "x.http://" * 20_000
    began = time.monotonic()
    assert not cd.deferral_tied(DEFER_REL, text, "", "Docs/plan/board")
    assert time.monotonic() - began < 1, "the issue-URL search is not linear"


def test_an_autolink_on_an_item_s_lazy_line_is_still_the_item_s(tmp_path: Path) -> None:
    body = "## Not in scope\n\n- Curves, see\n<https://github.com/o/r/issues/3>\n"
    assert _deferred(tmp_path, body) == []


@pytest.mark.parametrize("block", ["```\nx\n```\n", "<!-- a note -->\n"], ids=["fence", "comment"])
def test_a_block_at_the_margin_ends_an_item_and_one_indented_to_it_stays_its(tmp_path: Path, block: str) -> None:
    ended = f"## Not in scope\n\n- Curves.\n{block}See No ticket: never.\n"
    assert _deferred(tmp_path / "ended", ended) == [f"{DEFER_REL}:7 `Curves.` {UNTICKETED}"]
    indented = "".join(f"  {part}\n" for part in block.splitlines())
    kept = f"## Not in scope\n\n- Curves.\n{indented}  No ticket: never.\n"
    assert _deferred(tmp_path / "kept", kept) == []


def test_an_item_s_lazy_line_and_a_rule_under_it_make_no_heading(tmp_path: Path) -> None:
    body = "## Not in scope\n\n- Curves. No ticket: never.\nwrapped on\n---\n\n- Instancers. No ticket: never.\n"
    assert _deferred(tmp_path, body) == []


def test_the_root_commit_s_documents_keep_their_day_whatever_log_show_root_says(tmp_path: Path) -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    root = write_repo(tmp_path, {"Docs/design/base.md": _doc()})
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "log.showRoot", "false")
    _dated_commit(root, "2026-10-01", "Docs/design/base.md")
    days, _ = cd.read_added_days(root, fc.DocsConfig().terms_dirs, cd.run_git)
    assert days == {"Docs/design/base.md": "2026-10-02"}


# --------------------------------------------------------------------------- a ticket's lane (ticket-field)
VALUE_ROW = _roster_with('"builder"', '"old"')  # ada: builder, and old retired; Bo-B declares none
LANED = f"{BOARD_DIR}/2026-10-07-laned.md"
NOT_A_LANE = (
    "`{name}` is declared by ai-studio without lane = true, and the roster declares lanes, so no ticket can carry one: "
    "mark it lane = true ([[ticket_field]], form text or choice), or rename it"
)


def _off_row(value: str, login: str = "ada", lanes: str = "builder") -> str:
    return f"`Lane` is '{value}', not a lane of @{login} (lanes on its [[people]] row: {lanes})"


def _laned(
    tmp_path: Path,
    line: str,
    *,
    owner: str = "@ada",
    section: str = "now",
    extra: str = LANE_RULES + VALUE_ROW,
    journal: str = "on",
) -> list[cd.Finding]:
    files = directory_board()
    lines = ICEBOX_LINES if section == "icebox" else ""
    state = "Draft" if section == "icebox" else "In progress"
    files[LANED] = _ticket(section, "Laned", owner, state, lines + line)
    return findings_of(write_repo(tmp_path, files, framework=toml(journal=journal, extra=extra)))


@pytest.mark.parametrize(
    "line",
    ["", "**Lane:** builder\n", "**Lane:** Builder\n", "**Lane:** old\n"],
    ids=["none", "live", "case", "retired"],
)
def test_a_lane_on_its_owners_row_passes(tmp_path: Path, line: str) -> None:
    assert _laned(tmp_path, line) == []


@pytest.mark.parametrize(
    ("value", "shown"),
    [("nobody", "nobody"), ("`builder`", "`builder`"), ("x" * 45, "x" * 40 + "...")],
    ids=["off the row", "backticked", "cut"],
)
def test_a_lane_off_its_owners_row_is_one_ticket_field_finding(tmp_path: Path, value: str, shown: str) -> None:
    found = _laned(tmp_path, f"**Lane:** {value}\n")
    assert [(f.check, f.location, f.detail) for f in found] == [("ticket-field", LANED, _off_row(shown))]


def test_the_templates_lane_off_the_row_is_a_finding_and_never_a_warning(tmp_path: Path) -> None:
    files = directory_board()
    files[LANED] = _ticket("now", "Laned", "@ada", "In progress", "**Lane:** nobody\n")
    ctx = cd.load_context(write_repo(tmp_path, files, framework=toml(extra=LANE_RULES + VALUE_ROW)))
    assert ctx.schema.lane_field is ts.CORE_LANE_FIELD and cd.lane_value_warnings(ctx) == []


def test_an_owner_whose_row_declares_no_lane_is_held_with_none(tmp_path: Path) -> None:
    found = _laned(tmp_path, "**Lane:** builder\n", owner="@Bo-B")
    assert [(f.check, f.location, f.detail) for f in found] == [
        ("ticket-field", LANED, _off_row("builder", "Bo-B", "none"))
    ]


def test_an_empty_lane_is_only_the_forms_finding(tmp_path: Path) -> None:
    found = _laned(tmp_path, "**Lane:**\n")
    assert len(found) == 1 and found[0].check == "ticket-field" and "empty" in found[0].detail, [str(f) for f in found]


@pytest.mark.parametrize(
    "owner",
    ["none", "ada", "xada", "@carol"],
    ids=["none", "no at", "no at, a login after one letter", "off the roster"],
)
def test_an_owner_not_on_the_roster_gives_nothing_from_the_lane_rule(tmp_path: Path, owner: str) -> None:
    found = _laned(tmp_path, "**Lane:** nobody\n", owner=owner)
    assert not any(f.detail.startswith("`Lane` is ") for f in found), [str(f) for f in found]


def test_a_lane_on_an_icebox_ticket_is_the_sections_finding(tmp_path: Path) -> None:
    found = _laned(tmp_path, "**Lane:** nobody\n", section="icebox")
    assert [f.check for f in found] == ["ticket-field"] and "not allowed on a icebox ticket" in found[0].detail


@pytest.mark.parametrize(
    ("extra", "journal"),
    [(VALUE_ROW, "on"), ('lane_rules_from = "off"\n' + VALUE_ROW, "on"), (LANE_RULES + VALUE_ROW, "off")],
    ids=["no key", "off", "journal off"],
)
def test_without_the_key_a_lane_off_the_row_gives_nothing(tmp_path: Path, extra: str, journal: str) -> None:
    assert _laned(tmp_path, "**Lane:** nobody\n", extra=extra, journal=journal) == []


def test_with_no_row_declaring_a_lane_a_lane_line_is_undeclared_as_before(tmp_path: Path) -> None:
    found = _laned(tmp_path, "**Lane:** builder\n", extra=LANE_RULES + ROSTER)
    assert [(f.check, f.location) for f in found] == [("board", LANED)], [str(f) for f in found]


@pytest.mark.parametrize("key", [LANE_RULES, ""], ids=["with the key", "without it"])
@pytest.mark.parametrize("name", ["Lane", "lane"])
def test_a_field_named_lane_without_lane_true_is_one_finding_at_framework_toml(
    tmp_path: Path, name: str, key: str
) -> None:
    extra = key + VALUE_ROW + _lane_field(name=name, form="integer", lane="false")
    found = findings_of(write_repo(tmp_path, directory_board(), framework=toml(extra=extra)))
    assert [(f.check, f.location, f.detail) for f in found] == [
        ("ticket-field", "framework.toml", NOT_A_LANE.format(name=name))
    ]


def test_a_field_named_lane_without_lane_true_is_no_finding_when_no_row_declares_a_lane(tmp_path: Path) -> None:
    extra = LANE_RULES + ROSTER + _lane_field(name="Lane", form="integer", lane="false")
    assert findings_of(write_repo(tmp_path, directory_board(), framework=toml(extra=extra))) == []


ROLE_FIELD = _lane_field()  # a fork's text field Role, lane = true, in Now
ROLE_WARNING = (
    "ticket-field: warning: {rel}: @ada's lane '{value}' is on {n} ticket(s) and not on @ada's row; add it to lanes or "
    "retired_lanes in [[people]] (it passes for now; a release that makes it fail says so in its notes)"
)


def _roled(tmp_path: Path, values: list[str], *, roster: str = VALUE_ROW) -> Path:
    files = directory_board()
    for i, value in enumerate(values):
        files[f"{BOARD_DIR}/2026-10-{7 + i:02d}-roled.md"] = _ticket(
            "now", "Roled", "@ada", "In progress", f"**Role:** {value}\n"
        )
    return write_repo(tmp_path, files, framework=toml(extra=LANE_RULES + roster + ROLE_FIELD))


def test_a_forks_lane_value_on_the_row_passes_with_no_warning(tmp_path: Path) -> None:
    root = _roled(tmp_path, ["builder"])
    assert findings_of(root) == [] and cd.lane_value_warnings(cd.load_context(root)) == []


def test_a_forks_lane_value_off_the_row_is_one_warning_and_no_finding(tmp_path: Path, capsys) -> None:
    root = _roled(tmp_path, ["nobody"])
    assert findings_of(root) == []
    warning = ROLE_WARNING.format(rel=f"{BOARD_DIR}/2026-10-07-roled.md", value="nobody", n=1)
    assert cd.lane_value_warnings(cd.load_context(root)) == [warning]
    assert cd.main([str(root)], env={}, git=FakeGit({})) == 0
    out = capsys.readouterr().out.splitlines()
    assert out.count(warning) == 1
    assert cd.main([str(root), cd.TICKET_STATUS_LIST], env={}, git=FakeGit({})) == 0
    assert warning not in capsys.readouterr().out


def test_one_warning_per_owner_and_value_counting_its_tickets_without_case(tmp_path: Path) -> None:
    root = _roled(tmp_path, ["Nobody", "nobody", "NOBODY", "art"])
    warnings = cd.lane_value_warnings(cd.load_context(root))
    assert warnings == [
        ROLE_WARNING.format(rel=f"{BOARD_DIR}/2026-10-07-roled.md", value="Nobody", n=3),
        ROLE_WARNING.format(rel=f"{BOARD_DIR}/2026-10-10-roled.md", value="art", n=1),
    ]


def test_one_value_off_two_owners_rows_is_a_warning_for_each_owner(tmp_path: Path) -> None:
    root = _roled(tmp_path, ["nobody"])
    other = f"{BOARD_DIR}/2026-10-08-roled.md"
    (root / other).write_text(
        _ticket("now", "Roled", "@Bo-B", "In progress", "**Role:** nobody\n"), encoding="utf-8", newline="\n"
    )
    warnings = cd.lane_value_warnings(cd.load_context(root))
    bob = ROLE_WARNING.format(rel=other, value="nobody", n=1).replace("@ada", "@Bo-B")
    assert warnings == [ROLE_WARNING.format(rel=f"{BOARD_DIR}/2026-10-07-roled.md", value="nobody", n=1), bob]


def test_a_forks_lane_value_is_not_warned_of_when_no_row_declares_a_lane(tmp_path: Path) -> None:
    root = _roled(tmp_path, ["nobody"], roster=ROSTER)
    assert findings_of(root) == [] and cd.lane_value_warnings(cd.load_context(root)) == []
