"""
Framework: tests for tools/render_streams.py, the work streams computed from the default branch and the pushed branches.
Package: tests/test_render_streams

The git reads are the runner's, replaced by a fake in the tests that need them; the copies, the streams, the view and
the brief are pure functions over copies a test builds, so each rule of the spec is a test of its own.
"""

from __future__ import annotations

import logging
import os
import posixpath
import re
import subprocess
import sys
import tempfile
import time as clock
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import check_docs as cd  # noqa: E402
import framework_config as fc  # noqa: E402
import git_upstream  # noqa: E402
import process_watch as pw  # noqa: E402
import render_streams as rs  # noqa: E402
import ticket_schema as ts  # noqa: E402
from pins import proven  # noqa: E402

# Every input of these tests is a managed file and they read nothing a repository wrote: where the lock says
# those files are the release's, the release has run them (Docs/standards/testing.md).
pytestmark = proven("tests/test_render_streams.py", "tests/git_upstream.py", "tests/process_watch.py")

BOARD = "Docs/plan/board"
SCHEMA = ts.TicketSchema()


def ticket_text(
    title: str = "A ticket",
    *,
    section: str = "now",
    owner: str = "@dev-one",
    state: str = "In progress: the work",
    lines: str = "",
    body: str = "",
) -> str:
    """A ticket file's text: its title, its header lines (``lines`` added after ``State``) and its body."""
    header = f"**Section:** {section}\n**Owner:** {owner}\n**State:** {state}\n{lines}"
    return f"# {title}\n\n{header}\n{body}"


def blob(
    name: str,
    text: str | bytes,
    *,
    branch: str | None = None,
    tip: str | None = None,
    commit: str = "c0",
    time: int = 100,
) -> rs.Blob:
    """A ticket file as git holds it, at ``<board>/<name>``: on the default (``branch`` None) or on a branch."""
    data = text.encode("utf-8") if isinstance(text, str) else text
    if branch is not None and tip is None:
        tip = f"tip-{branch}"
    return rs.Blob(f"{BOARD}/{name}", branch, tip, commit, time, data)


def never(a: str, b: str) -> bool:
    """No tip is an ancestor of another: every branch is independent."""
    return False


def choose(*blobs: rs.Blob, schema: ts.TicketSchema = SCHEMA, is_ancestor=never) -> tuple[list[rs.Copy], list[str]]:
    return rs.choose_copies(list(blobs), BOARD, schema, is_ancestor)


# -------------------------------------------------------------------------
# paths and copies (test group 5)
def test_a_top_level_ticket_path_is_its_id_with_no_parent() -> None:
    assert rs.ticket_of_path(f"{BOARD}/2026-12-01-a-ticket.md", BOARD) == ("2026-12-01-a-ticket", None)


def test_a_child_path_is_its_id_and_its_folder_by_shape_only() -> None:
    folder = f"{BOARD}/2026-12-01-the-parent"
    assert rs.ticket_of_path(f"{folder}/2026-12-02-a-child.md", BOARD) == (
        "2026-12-02-a-child",
        "2026-12-01-the-parent",
    )
    assert rs.ticket_of_path(f"{folder}/ABC-001-step.md", BOARD) == ("ABC-001-step", "2026-12-01-the-parent")


def test_paths_that_are_not_tickets() -> None:
    for path in (
        f"{BOARD}/README.md",
        f"{BOARD}/2026-12-01-the-parent/deeper/2026-12-02-a-child.md",
        f"{BOARD}/notes/2026-12-02-a-child.md",
        f"{BOARD}/2026-12-01-a-ticket.txt",
        f"{BOARD}/2026-12-01-the-parent/notes.txt",
        "Docs/plan/2026-12-01-a-ticket.md",
        "Docs/plan/boardroom/2026-12-01-a-ticket.md",
    ):
        assert rs.ticket_of_path(path, BOARD) is None, path


def test_the_defaults_copy_alone_is_shown_with_no_warning() -> None:
    copies, warnings = choose(blob("2026-12-01-a.md", ticket_text(), commit="d1", time=50))
    assert [(c.id, c.branch, c.commit, c.time) for c in copies] == [("2026-12-01-a", None, "d1", 50)]
    assert copies[0].path == f"{BOARD}/2026-12-01-a.md"
    assert copies[0].where == "the default"
    assert warnings == []


def test_a_branch_copy_with_no_copy_on_the_default_is_shown() -> None:
    copies, warnings = choose(blob("2026-12-01-a.md", ticket_text(), branch="feat/a", time=50))
    assert [(c.branch, c.tip) for c in copies] == [("feat/a", "tip-feat/a")]
    assert warnings == []


def test_a_done_default_copy_is_shown_and_the_branches_are_not_warned_of() -> None:
    done = ticket_text(state="Landed in #12")
    copies, warnings = choose(
        blob("2026-12-01-a.md", done, time=50),
        blob("2026-12-01-a.md", ticket_text(), branch="feat/a", time=90),
        blob("2026-12-01-a.md", ticket_text(), branch="feat/b", time=95),
    )
    assert [c.branch for c in copies] == [None]
    assert warnings == []


def test_a_branch_copy_newer_than_the_defaults_is_shown() -> None:
    copies, _ = choose(
        blob("2026-12-01-a.md", ticket_text(), time=50),
        blob("2026-12-01-a.md", ticket_text(), branch="feat/a", time=51),
    )
    assert [c.branch for c in copies] == ["feat/a"]


def test_a_branch_copy_older_than_the_defaults_is_not_shown() -> None:
    """The owner's item 1: a stale branch cannot override a pick-up that landed on the default."""
    copies, _ = choose(
        blob("2026-12-01-a.md", ticket_text(), time=50),
        blob("2026-12-01-a.md", ticket_text(), branch="feat/a", time=49),
    )
    assert [c.branch for c in copies] == [None]


def test_a_branch_copy_as_old_as_the_defaults_is_not_newer() -> None:
    copies, _ = choose(
        blob("2026-12-01-a.md", ticket_text(), time=50),
        blob("2026-12-01-a.md", ticket_text(), branch="feat/a", time=50),
    )
    assert [c.branch for c in copies] == [None]


def test_equal_times_on_two_branches_are_settled_by_branch_name() -> None:
    copies, warnings = choose(
        blob("2026-12-01-a.md", ticket_text(), branch="feat/zeta", time=70),
        blob("2026-12-01-a.md", ticket_text(), branch="feat/alpha", time=70),
    )
    assert [c.branch for c in copies] == ["feat/alpha"]
    assert warnings == ["2026-12-01-a is changed on 2 branches; shown from feat/alpha, also on feat/zeta"]


def test_a_stack_of_branches_counts_once_as_its_newest() -> None:
    def stacked(a: str, b: str) -> bool:
        return (a, b) == ("tip-feat/a", "tip-feat/b")

    copies, warnings = choose(
        blob("2026-12-01-a.md", ticket_text(), branch="feat/a", time=80),
        blob("2026-12-01-a.md", ticket_text(), branch="feat/b", time=60),
        is_ancestor=stacked,
    )
    assert [c.branch for c in copies] == ["feat/b"]
    assert warnings == []


def test_two_branches_at_one_tip_count_once() -> None:
    copies, warnings = choose(
        blob("2026-12-01-a.md", ticket_text(), branch="feat/b", tip="t1", time=80),
        blob("2026-12-01-a.md", ticket_text(), branch="feat/a", tip="t1", time=80),
        is_ancestor=lambda a, b: a == b,
    )
    assert [c.branch for c in copies] == ["feat/a"]
    assert warnings == []


def test_three_independent_branches_are_one_warning_naming_the_shown_one_first() -> None:
    copies, warnings = choose(
        blob("2026-12-01-a.md", ticket_text(), time=10),
        blob("2026-12-01-a.md", ticket_text(), branch="fix/b", time=40),
        blob("2026-12-01-a.md", ticket_text(), branch="feat/c", time=90),
        blob("2026-12-01-a.md", ticket_text(), branch="feat/a", time=30),
    )
    assert [c.branch for c in copies] == ["feat/c"]
    assert warnings == ["2026-12-01-a is changed on 3 branches; shown from feat/c, also on feat/a, fix/b"]


def test_branches_older_than_the_default_are_still_warned_of_with_the_default_shown() -> None:
    copies, warnings = choose(
        blob("2026-12-01-a.md", ticket_text(), time=99),
        blob("2026-12-01-a.md", ticket_text(), branch="feat/b", time=40),
        blob("2026-12-01-a.md", ticket_text(), branch="feat/a", time=30),
    )
    assert [c.branch for c in copies] == [None]
    assert warnings == ["2026-12-01-a is changed on 2 branches; shown from the default, also on feat/a, feat/b"]


def test_a_readme_and_a_file_two_folders_down_are_not_tickets() -> None:
    copies, warnings = choose(
        blob("README.md", "# The board\n"),
        blob("2026-12-01-p/deeper/2026-12-02-c.md", ticket_text()),
        blob("2026-12-01-p/README.md", b"\xff not text"),
    )
    assert copies == []
    assert warnings == []


def test_a_child_is_named_by_its_parents_scheme_from_the_parents_chosen_copy() -> None:
    schema = ts.TicketSchema(
        kinds=(ts.TicketKind("build", "studio"),), child_ids=(ts.ChildIds("studio", "<PREFIX>-NNN-<slug>"),)
    )
    parent_plain = ticket_text("The parent", lines="**Kind:** feature\n")
    parent_build = ticket_text("The parent", lines="**Kind:** build\n")
    child = ticket_text("A step")
    # on the default the parent declares no module's kind; on the branch, newer, it declares one with a scheme
    copies, warnings = choose(
        blob("2026-12-01-p.md", parent_plain, time=10),
        blob("2026-12-01-p.md", parent_build, branch="feat/p", time=20),
        blob("2026-12-01-p/ABC-001-step.md", child, branch="feat/p", time=20),
        blob("2026-12-01-p/2026-12-02-dated.md", child, branch="feat/p", time=20),
        schema=schema,
    )
    assert sorted(c.id for c in copies) == ["2026-12-01-p", "ABC-001-step"]
    assert warnings == []
    # the parent's chosen copy is the default's, which declares no scheme: the dated name is the child
    copies, warnings = choose(
        blob("2026-12-01-p.md", parent_plain, time=30),
        blob("2026-12-01-p.md", parent_build, branch="feat/p", time=20),
        blob("2026-12-01-p/ABC-001-step.md", child, branch="feat/p", time=20),
        blob("2026-12-01-p/2026-12-02-dated.md", child, branch="feat/p", time=20),
        schema=schema,
    )
    assert sorted(c.id for c in copies) == ["2026-12-01-p", "2026-12-02-dated"]
    assert warnings == []


def test_a_child_in_a_folder_with_no_parent_copy_has_the_default_scheme() -> None:
    copies, _ = choose(
        blob("2026-12-01-p/2026-12-02-dated.md", ticket_text()),
        blob("2026-12-01-p/ABC-001-step.md", ticket_text()),
    )
    assert [c.id for c in copies] == ["2026-12-02-dated"]


def test_a_copy_not_utf8_is_left_out_with_a_warning() -> None:
    copies, warnings = choose(
        blob("2026-12-01-a.md", ticket_text(), time=10),
        blob("2026-12-01-a.md", b"# A ticket\n\xff\xfe\n", branch="feat/a", time=90),
    )
    assert [c.branch for c in copies] == [None]
    assert warnings == ["2026-12-01-a (from feat/a): not UTF-8; left out"]


def test_a_defaults_copy_not_utf8_leaves_the_branch_copy() -> None:
    copies, warnings = choose(
        blob("2026-12-01-a.md", b"\xc3\x28", time=99),
        blob("2026-12-01-a.md", ticket_text(), branch="feat/a", time=10),
    )
    assert [c.branch for c in copies] == ["feat/a"]
    assert warnings == ["2026-12-01-a (from the default): not UTF-8; left out"]


def test_a_byte_order_mark_is_removed() -> None:
    copies, warnings = choose(blob("2026-12-01-a.md", "﻿" + ticket_text("Marked")))
    assert copies[0].text.startswith("# Marked\n")
    assert warnings == []


def test_a_chosen_copy_with_a_problem_is_in_no_list_and_warned_of() -> None:
    copies, warnings = choose(
        blob("2026-12-01-a.md", "# A ticket\n\n**Owner:** @dev-one\n**State:** In progress\n"),
        blob("2026-12-01-b.md", ticket_text(), branch="feat/b"),
        blob("2026-12-01-b.md", ticket_text(), time=10),
    )
    assert [c.id for c in copies] == ["2026-12-01-b"]
    assert warnings == ["2026-12-01-a (from the default): no `**Section:**` line (gate, now, next, blocked or icebox)"]


def test_a_problem_on_a_branch_copy_names_the_branch() -> None:
    copies, warnings = choose(blob("2026-12-01-a.md", ticket_text(lines="**Colour:** red\n"), branch="feat/a"))
    assert copies == []
    assert len(warnings) == 1
    assert warnings[0].startswith("2026-12-01-a (from feat/a): unknown header line `Colour`")


# -------------------------------------------------------------------------
# the streams (test group 6)
def stopped_body(line: str = "`feat/a`, pushed", half: str = "nothing", next_: str = "answer the review") -> str:
    """A ticket body with a *Where it stopped* the check accepts, and a dated log line."""
    return (
        f"\n## Where it stopped\n\n- **Line:** {line}\n- **Half-built:** {half}\n- **Next:** {next_}\n\n"
        "## Activity log\n\n- 2026-12-10 10:00 | @dev-one | In progress | Started.\n"
    )


def streams_of(*blobs: rs.Blob, schema: ts.TicketSchema = SCHEMA) -> tuple[list[rs.Stream], list[str]]:
    copies, warnings = choose(*blobs, schema=schema)
    assert warnings == []
    return rs.build_streams(copies, BOARD, schema)


def shape(streams: list[rs.Stream]) -> list[tuple[str, str | None, list[tuple[str, str]]]]:
    return [(s.login, s.lane, [(e.status, e.id) for e in s.entries]) for s in streams]


def test_every_status_in_its_place_and_by_id_within_one() -> None:
    streams, warnings = streams_of(
        blob("2026-12-01-draft.md", ticket_text(section="next", state="Draft: an idea")),
        blob("2026-12-02-ready.md", ticket_text(section="next", state="Ready")),
        blob(
            "2026-12-03-blocked.md", ticket_text(section="blocked", state="Blocked: on a person", body=stopped_body())
        ),
        blob("2026-12-04-review.md", ticket_text(state="In review", body=stopped_body())),
        blob("2026-12-05-changes.md", ticket_text(state="Changes requested", body=stopped_body())),
        blob("2026-12-07-progress.md", ticket_text(state="In progress", body=stopped_body())),
        blob("2026-12-06-progress.md", ticket_text(state="In progress", body=stopped_body())),
    )
    assert shape(streams) == [
        (
            "dev-one",
            None,
            [
                ("In progress", "2026-12-06-progress"),
                ("In progress", "2026-12-07-progress"),
                ("Changes requested", "2026-12-05-changes"),
                ("In review", "2026-12-04-review"),
                ("Blocked", "2026-12-03-blocked"),
                ("Ready", "2026-12-02-ready"),
                ("Draft", "2026-12-01-draft"),
            ],
        )
    ]
    assert warnings == []


def test_in_no_stream_done_gate_parent_owner_none_and_no_status_counted() -> None:
    streams, warnings = streams_of(
        blob("2026-12-01-landed.md", ticket_text(state="Landed in #3")),
        blob("2026-12-02-gate.md", ticket_text(section="gate", state="Open: which way")),
        blob("2026-12-03-parent.md", ticket_text(state="In progress", body=stopped_body())),
        blob("2026-12-03-parent/2026-12-04-child.md", ticket_text(state="In progress", body=stopped_body())),
        blob("2026-12-05-nobody.md", ticket_text(section="gate", owner="none", state="Open")),
        blob(
            "2026-12-05-parked.md",
            ticket_text(
                section="icebox",
                owner="none",
                state="Draft",
                lines="**Cost:** 1 d\n**Verdict:** later\n**Raised:** [here](https://example.com/1)\n",
            ),
        ),
        blob("2026-12-06-old.md", ticket_text(state="Building it this week")),
        blob("2026-12-07-older.md", ticket_text(section="next", state="queued after the release")),
    )
    assert shape(streams) == [("dev-one", None, [("In progress", "2026-12-04-child")])]
    assert warnings == ["2 tickets open with no ticket status, in no stream (old free-text State)"]


def test_no_warning_when_every_open_ticket_has_a_status() -> None:
    _, warnings = streams_of(blob("2026-12-01-a.md", ticket_text(section="next", state="Ready")))
    assert warnings == []


def test_a_child_entry_carries_its_parents_id_and_title() -> None:
    streams, _ = streams_of(
        blob("2026-12-03-parent.md", ticket_text("The queue pipeline", state="In progress", body=stopped_body())),
        blob("2026-12-03-parent/2026-12-04-child.md", ticket_text(state="In progress")),
    )
    entry = streams[0].entries[0]
    assert (entry.parent, entry.parent_title) == ("2026-12-03-parent", "The queue pipeline")


def test_a_child_in_a_folder_with_no_parent_copy_is_titled_by_the_folder() -> None:
    streams, _ = streams_of(blob("2026-12-03-gone/2026-12-04-child.md", ticket_text(state="In progress")))
    entry = streams[0].entries[0]
    assert (entry.parent, entry.parent_title) == ("2026-12-03-gone", "2026-12-03-gone")


def test_a_ticket_in_flight_carries_its_accepted_section_and_none_otherwise() -> None:
    streams, _ = streams_of(
        blob("2026-12-01-kept.md", ticket_text(state="In progress", body=stopped_body(line="`feat/a`, pushed; #41"))),
        blob("2026-12-02-none.md", ticket_text(state="In progress")),
        blob("2026-12-03-refused.md", ticket_text(state="In progress", body=stopped_body(line="somewhere"))),
        blob("2026-12-04-ready.md", ticket_text(section="next", state="Ready", body=stopped_body())),
    )
    by_id = {e.id: e for e in streams[0].entries}
    kept = by_id["2026-12-01-kept"].stopped
    assert kept is not None and (kept.branch, kept.pushed, kept.pull_request) == ("feat/a", True, 41)
    assert by_id["2026-12-02-none"].stopped is None
    assert by_id["2026-12-03-refused"].stopped is None
    assert by_id["2026-12-04-ready"].stopped is None


def ready(name: str, depends: str = "", owner: str = "@dev-one") -> rs.Blob:
    lines = f"**Depends on:** {depends}\n" if depends else ""
    return blob(name, ticket_text(section="next", owner=owner, state="Ready", lines=lines))


def test_ready_tickets_in_the_order_of_their_dependencies_the_smallest_id_first() -> None:
    streams, warnings = streams_of(
        ready("2026-12-05-a.md", "[c](2026-12-07-c.md)"),
        ready("2026-12-06-b.md"),
        ready("2026-12-07-c.md"),
    )
    assert [e.id for e in streams[0].entries] == ["2026-12-06-b", "2026-12-07-c", "2026-12-05-a"]
    assert {e.id: e.after for e in streams[0].entries} == {
        "2026-12-05-a": ("2026-12-07-c",),
        "2026-12-06-b": (),
        "2026-12-07-c": (),
    }
    assert warnings == []


def test_a_landed_dependency_is_not_waited_after() -> None:
    streams, _ = streams_of(
        ready("2026-12-05-a.md", "[d](2026-12-01-d.md), [e](2026-12-02-e.md)"),
        blob("2026-12-01-d.md", ticket_text(state="Landed in #4")),
        blob("2026-12-02-e.md", ticket_text(state="In progress", owner="@dev-two")),
    )
    assert [(e.id, e.after) for e in streams[0].entries] == [("2026-12-05-a", ("2026-12-02-e",))]


def test_a_cycle_leaves_its_tickets_by_id_with_a_warning() -> None:
    streams, warnings = streams_of(
        ready("2026-12-05-x.md", "[y](2026-12-06-y.md)"),
        ready("2026-12-06-y.md", "[x](2026-12-05-x.md)"),
        ready("2026-12-09-z.md"),
    )
    assert [e.id for e in streams[0].entries] == ["2026-12-09-z", "2026-12-05-x", "2026-12-06-y"]
    assert warnings == ["Depends on forms a cycle among 2026-12-05-x, 2026-12-06-y"]


def test_a_dependency_on_another_holders_ticket_is_waited_after_and_not_ordered() -> None:
    streams, warnings = streams_of(
        ready("2026-12-05-a.md", "[b](2026-12-01-b.md)"),
        ready("2026-12-06-c.md"),
        ready("2026-12-01-b.md", owner="@dev-two"),
    )
    assert shape(streams) == [
        ("dev-one", None, [("Ready", "2026-12-05-a"), ("Ready", "2026-12-06-c")]),
        ("dev-two", None, [("Ready", "2026-12-01-b")]),
    ]
    assert streams[0].entries[0].after == ("2026-12-01-b",)
    assert warnings == []


def test_a_link_to_no_chosen_ticket_is_left_out_of_the_order_with_a_warning() -> None:
    long_name = "x" * 70 + ".md"
    streams, warnings = streams_of(
        ready("2026-12-05-a.md", f"[gone](2026-12-30-missing.md), [long]({long_name}), [web](https://example.com/t)"),
    )
    assert streams[0].entries[0].after == ()
    assert warnings == [
        "2026-12-05-a: Depends on 2026-12-30-missing.md names no ticket",
        f"2026-12-05-a: Depends on {long_name[:60]} names no ticket",
        "2026-12-05-a: Depends on https://example.com/t names no ticket",
    ]


def test_two_spellings_of_one_login_are_one_stream_shown_as_the_smallest_ids() -> None:
    streams, _ = streams_of(
        ready("2026-12-02-b.md", owner="@Dev-One"),
        ready("2026-12-01-a.md", owner="@dev-one"),
    )
    assert shape(streams) == [("dev-one", None, [("Ready", "2026-12-01-a"), ("Ready", "2026-12-02-b")])]
    streams, _ = streams_of(
        ready("2026-12-01-b.md", owner="@Dev-One"),
        ready("2026-12-02-a.md", owner="@dev-one"),
    )
    assert [s.login for s in streams] == ["Dev-One"]


LANES = ts.TicketSchema(fields=(ts.TicketField("Role", "studio", ("now", "next"), "text", (), True),))


def test_a_lane_is_a_stream_of_its_own() -> None:
    streams, _ = streams_of(
        blob("2026-12-01-a.md", ticket_text(section="next", state="Ready", lines="**Role:** builder\n")),
        blob("2026-12-02-b.md", ticket_text(section="next", state="Ready", lines="**Role:** \n")),
        blob("2026-12-03-c.md", ticket_text(section="next", state="Ready")),
        schema=LANES,
    )
    assert shape(streams) == [
        ("dev-one", None, [("Ready", "2026-12-02-b"), ("Ready", "2026-12-03-c")]),
        ("dev-one", "builder", [("Ready", "2026-12-01-a")]),
    ]


def test_with_no_lane_field_declared_the_line_is_no_lane() -> None:
    schema = ts.TicketSchema(fields=(ts.TicketField("Role", "studio", ("now", "next"), "text"),))
    streams, _ = streams_of(
        blob("2026-12-01-a.md", ticket_text(section="next", state="Ready", lines="**Role:** builder\n")),
        schema=schema,
    )
    assert shape(streams) == [("dev-one", None, [("Ready", "2026-12-01-a")])]


def test_the_holders_order_by_login_without_case_bare_stream_first_lanes_by_name() -> None:
    def role(name: str, owner: str, lane: str = "") -> rs.Blob:
        lines = f"**Role:** {lane}\n" if lane else ""
        return blob(name, ticket_text(section="next", owner=owner, state="Ready", lines=lines))

    streams, _ = streams_of(
        role("2026-12-01-a.md", "@carol"),
        role("2026-12-02-b.md", "@Alice", "reviewer"),
        role("2026-12-03-c.md", "@bob"),
        role("2026-12-04-d.md", "@Alice", "builder"),
        role("2026-12-05-e.md", "@Alice"),
        schema=LANES,
    )
    assert [(s.login, s.lane) for s in streams] == [
        ("Alice", None),
        ("Alice", "builder"),
        ("Alice", "reviewer"),
        ("bob", None),
        ("carol", None),
    ]


# -------------------------------------------------------------------------
# the view (test group 7)
MOCK_SCHEMA = ts.TicketSchema(
    fields=(ts.TicketField("Role", "studio", ("now", "next", "blocked", "icebox"), "text", (), True),)
)
MOCK_CLOCK = datetime(2026, 12, 12, 16, 40, tzinfo=UTC)
_RATE_LIMIT = stopped_body(
    line="`feat/rate-limit`, pushed; #41 (draft)",
    half="the limiter and its tests; the retry hint not written",
    next_="the retry hint, then its test",
)
_CACHE_CONFIG = stopped_body(line="`feat/config-cache`, pushed", next_="answer the review")
#: The mock's tickets, its parent, two free-text tickets and the second branch's copy of the config cache.
MOCK_TICKETS = (
    blob(
        "2026-12-01-rate-limit-the-api.md",
        ticket_text("Rate-limit the API", state="In progress", lines="**Pull request:** #41\n", body=_RATE_LIMIT),
        time=400,
    ),
    blob(
        "2026-12-02-log-the-refused-requests.md",
        ticket_text(
            "Log the refused requests",
            section="next",
            state="Ready",
            lines="**Depends on:** [the limit](2026-12-01-rate-limit-the-api.md)\n",
        ),
        time=400,
    ),
    blob(
        "2026-11-28-cache-the-config.md",
        ticket_text("Cache the config", state="In progress", lines="**Role:** builder\n", body=_CACHE_CONFIG),
        time=100,
    ),
    blob(
        "2026-11-28-cache-the-config.md",
        ticket_text(
            "Cache the config",
            state="In review",
            lines="**Pull request:** #39\n**Role:** builder\n",
            body=_CACHE_CONFIG,
        ),
        branch="feat/config-cache",
        time=300,
    ),
    blob(
        "2026-11-28-cache-the-config.md",
        ticket_text("Cache the config", state="In progress", lines="**Role:** builder\n", body=_CACHE_CONFIG),
        branch="fix/config-path",
        time=200,
    ),
    blob(
        "2026-12-04-cache-the-secrets.md",
        ticket_text("Cache the secrets", section="next", state="Draft", lines="**Role:** builder\n"),
        time=400,
    ),
    blob(
        "2026-12-05-the-queue-pipeline.md",
        ticket_text("The queue pipeline", owner="@dev-two", state="In progress", body=stopped_body()),
        time=400,
    ),
    blob(
        "2026-12-05-the-queue-pipeline/2026-12-06-move-the-consumer.md",
        ticket_text("Move the consumer", owner="@dev-two", state="In progress"),
        time=400,
    ),
    blob(
        "2026-11-30-move-to-the-new-queue.md",
        ticket_text(
            "Move to the new queue",
            section="blocked",
            owner="@dev-two",
            state="Blocked: on the queue's owner",
            lines="**Question:** @dev-three: which queue holds the retries?\n",
            body=stopped_body(line="`feat/new-queue`, pushed", next_="the queue's owner answers the ticket's Question"),
        ),
        time=400,
    ),
    blob("2026-11-20-tidy-the-logs.md", ticket_text("Tidy the logs", state="Tidying, slowly"), time=400),
    blob(
        "2026-11-21-sort-the-docs.md",
        ticket_text("Sort the docs", section="next", owner="@dev-two", state="after the release"),
        time=400,
    ),
)
#: The spec's mock (*The mock, for the owner's review*), copied whole, without its `$ make streams` line.
MOCK_VIEW = """\
Work streams, from origin/main and 6 pushed branches (fetched 16:40 UTC)

@dev-one
  In progress        2026-12-01-rate-limit-the-api        feat/rate-limit, pushed; #41 (draft)
                     Half-built: the limiter and its tests; the retry hint not written
                     Next: the retry hint, then its test
  Ready              2026-12-02-log-the-refused-requests  after 2026-12-01-rate-limit-the-api

@dev-one (lane: builder)
  In review          2026-11-28-cache-the-config          feat/config-cache, pushed; #39
                     Half-built: nothing
                     Next: answer the review
  Draft              2026-12-04-cache-the-secrets

@dev-two
  The queue pipeline (2026-12-05-the-queue-pipeline)
    In progress        2026-12-06-move-the-consumer         no Where it stopped
  Blocked            2026-11-30-move-to-the-new-queue     feat/new-queue, pushed
                     Half-built: nothing
                     Next: the queue's owner answers the ticket's Question
                     Question: @dev-three: which queue holds the retries?

Warnings
  2026-11-28-cache-the-config is changed on 2 branches; shown from feat/config-cache, also on fix/config-path
  2 tickets open with no ticket status, in no stream (old free-text State)
Not shown: unpushed or uncommitted work, and branches on a contributor's fork.
"""


def view_of(*blobs: rs.Blob, schema: ts.TicketSchema = SCHEMA, fetch: str | None = None, branches: int = 6) -> str:
    copies, chosen = rs.choose_copies(list(blobs), BOARD, schema, never)
    streams, built = rs.build_streams(copies, BOARD, schema)
    return rs.render_view(
        streams,
        chosen + built,
        default="origin/main",
        branches=branches,
        fetch=rs.FETCHED if fetch is None else fetch,
        now=MOCK_CLOCK,
    )


def test_the_view_is_the_mock_the_owner_approved() -> None:
    assert view_of(*MOCK_TICKETS, schema=MOCK_SCHEMA) == MOCK_VIEW


def ticket_lines(view: str) -> list[str]:
    """The view's lines between its first line's blank line and the closing lines."""
    lines = view.split("\n")
    return lines[2 : lines.index(rs.LAST_LINE) - 1]


def test_the_tails_of_a_ticket_in_flight() -> None:
    view = view_of(
        blob("2026-12-01-a.md", ticket_text(state="In progress", body=stopped_body(line="no branch yet"))),
        blob("2026-12-02-b.md", ticket_text(state="In review", body=stopped_body(line="`feat/b`, not pushed"))),
        blob(
            "2026-12-03-c.md",
            ticket_text(
                state="Changes requested",
                lines="**Pull request:** [#7](https://github.com/o/r/pull/7)\n",
                body=stopped_body(line="`feat/c`, pushed"),
            ),
        ),
        blob(
            "2026-12-04-d.md",
            ticket_text(section="blocked", state="Blocked: waiting", body=stopped_body(line="`feat/d`, pushed; #8")),
        ),
        blob(
            "2026-12-05-e.md", ticket_text(state="In progress", body=stopped_body(line="`feat/e`, pushed; #9 (draft)"))
        ),
    )
    assert ticket_lines(view) == [
        "@dev-one",
        "  In progress        2026-12-01-a  no branch yet",
        "                     Half-built: nothing",
        "                     Next: answer the review",
        "  In progress        2026-12-05-e  feat/e, pushed; #9 (draft)",
        "                     Half-built: nothing",
        "                     Next: answer the review",
        "  Changes requested  2026-12-03-c  feat/c, pushed; #7",
        "                     Half-built: nothing",
        "                     Next: answer the review",
        "  In review          2026-12-02-b  feat/b, not pushed",
        "                     Half-built: nothing",
        "                     Next: answer the review",
        "  Blocked            2026-12-04-d  feat/d, pushed; #8",
        "                     Half-built: nothing",
        "                     Next: answer the review",
    ]


def test_no_where_it_stopped_with_none_or_a_refused_section_and_no_continuation() -> None:
    view = view_of(
        blob("2026-12-01-a.md", ticket_text(state="In progress")),
        blob("2026-12-02-b.md", ticket_text(state="In review", body=stopped_body(line="feat/b pushed"))),
        blob(
            "2026-12-03-c.md",
            ticket_text(
                section="blocked",
                state="Blocked",
                lines="**Question:** @dev-two: which one?\n",
                body=stopped_body(half=""),
            ),
        ),
    )
    assert ticket_lines(view) == [
        "@dev-one",
        "  In progress        2026-12-01-a  no Where it stopped",
        "  In review          2026-12-02-b  no Where it stopped",
        "  Blocked            2026-12-03-c  no Where it stopped",
    ]


def test_the_tails_of_ready_and_draft() -> None:
    view = view_of(
        blob("2026-12-01-a.md", ticket_text(section="next", state="Ready")),
        blob(
            "2026-12-02-b.md",
            ticket_text(
                section="next", state="Ready", lines="**Depends on:** [a](2026-12-01-a.md), [c](2026-12-03-c.md)\n"
            ),
        ),
        blob("2026-12-03-c.md", ticket_text(section="next", owner="@dev-two", state="Ready")),
        blob("2026-12-04-d.md", ticket_text(section="next", state="Draft: an idea")),
    )
    assert ticket_lines(view) == [
        "@dev-one",
        "  Ready              2026-12-01-a",
        "  Ready              2026-12-02-b  after 2026-12-01-a, 2026-12-03-c",
        "  Draft              2026-12-04-d",
        "",
        "@dev-two",
        "  Ready              2026-12-03-c",
    ]


def test_the_first_lines_three_forms() -> None:
    one = blob("2026-12-01-a.md", ticket_text(section="next", state="Ready"))
    assert view_of(one, branches=2).split("\n")[0] == (
        "Work streams, from origin/main and 2 pushed branches (fetched 16:40 UTC)"
    )
    assert view_of(one, fetch=rs.NOT_FETCHED).split("\n")[0] == (
        "Work streams, from origin/main and 6 pushed branches (not fetched)"
    )
    assert view_of(one, fetch=rs.FETCH_FAILED).split("\n")[0] == (
        "Work streams, from origin/main and 6 pushed branches (fetch failed; local refs)"
    )


def test_one_pushed_branch_is_singular() -> None:
    one = blob("2026-12-01-a.md", ticket_text(section="next", state="Ready"))
    assert view_of(one, branches=1).split("\n")[0] == (
        "Work streams, from origin/main and 1 pushed branch (fetched 16:40 UTC)"
    )


def test_the_fetch_time_is_in_utc() -> None:
    clock = datetime(2026, 12, 12, 9, 5, tzinfo=timezone(timedelta(hours=-5)))
    view = rs.render_view([], [], default="origin/main", branches=0, fetch=rs.FETCHED, now=clock)
    assert view.split("\n")[0] == "Work streams, from origin/main and 0 pushed branches (fetched 14:05 UTC)"


def test_no_ticket_in_any_stream() -> None:
    view = rs.render_view([], [], default="origin/main", branches=0, fetch=rs.NOT_FETCHED, now=MOCK_CLOCK)
    assert view == (
        f"Work streams, from origin/main and 0 pushed branches (not fetched)\n\n{rs.NO_STREAM}\n\n{rs.LAST_LINE}\n"
    )
    assert rs.NO_STREAM == "No ticket is in a work stream."


def test_warnings_come_last_then_the_last_line_always() -> None:
    view = rs.render_view([], ["one", "two"], default="origin/main", branches=0, fetch=rs.NOT_FETCHED, now=MOCK_CLOCK)
    assert view.split("\n")[2:] == [rs.NO_STREAM, "", "Warnings", "  one", "  two", rs.LAST_LINE, ""]
    assert rs.LAST_LINE == "Not shown: unpushed or uncommitted work, and branches on a contributor's fork."


def test_a_long_value_is_cut_at_the_limit_with_its_dots() -> None:
    long = "a" * (rs.VALUE_MAX + 140)
    view = view_of(blob("2026-12-01-a.md", ticket_text(state="In progress", body=stopped_body(half=long))))
    half = next(line for line in view.split("\n") if "Half-built:" in line).strip()
    value = half.removeprefix("Half-built: ")
    assert len(value) == rs.VALUE_MAX
    assert value == "a" * (rs.VALUE_MAX - 3) + "..."
    short = "b" * rs.VALUE_MAX
    view = view_of(blob("2026-12-01-a.md", ticket_text(state="In progress", body=stopped_body(half=short))))
    assert f"Half-built: {short}" in view.split("\n")[4]


def test_control_and_format_characters_print_as_spaces() -> None:
    entry = rs.Entry(
        rs.Copy("2026-12-02-c", f"{BOARD}/2026-12-01-p/2026-12-02-c.md", "", None, None, "c", 1),
        cd.parse_ticket("x.md", ticket_text()),
        "Draft",
        parent="2026-12-01-p",
        parent_title="evil‮txt.exe and\nmore",
    )
    view = rs.render_view(
        [rs.Stream("dev-one", "lane two", (entry,))],
        ["a warning\nwith a line feed"],
        default="origin/main",
        branches=0,
        fetch=rs.NOT_FETCHED,
        now=MOCK_CLOCK,
    )
    assert view.split("\n")[2:5] == [
        "@dev-one (lane: lane two)",
        "  evil txt.exe and more (2026-12-01-p)",
        "    Draft              2026-12-02-c",
    ]
    assert "  a warning with a line feed" in view.split("\n")


# -------------------------------------------------------------------------
# the brief (test group 8)
JOURNAL = "Docs/journal"
NINE = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
START = datetime(2026, 12, 12, 16, 40, tzinfo=UTC)


def at(moment: datetime, minutes: int = 0) -> int:
    return int((moment + timedelta(minutes=minutes)).timestamp())


def session(login: str, day: str, hhmm: str) -> str:
    return f"{JOURNAL}/{day[:7]}/{day}-{login}-{hhmm}.md"


def logged(day: str) -> str:
    return stopped_body(half="the parser, half done").replace("2026-12-10", day)


def brief(
    *blobs: rs.Blob,
    sessions: tuple[str, ...] = (session("dev-one", "2026-12-12", "0900"),),
    current: str | None = None,
    now: datetime = START,
    stalled_days: int = fc.DEFAULT_STALLED_DAYS,
    schema: ts.TicketSchema = SCHEMA,
) -> str:
    copies, _ = rs.choose_copies(list(blobs), BOARD, schema, never)
    streams, _ = rs.build_streams(copies, BOARD, schema)
    return rs.render_brief(
        streams,
        me="dev-one",
        sessions=sessions,
        session=current,
        now=now,
        stalled_days=stalled_days,
        lanes=dict.fromkeys(sessions),
    )


def test_the_brief_is_silent_when_nothing_is_due() -> None:
    assert (
        brief(
            blob("2026-12-01-mine.md", ticket_text(section="next", state="Ready"), time=at(NINE, 60)),
            blob(
                "2026-12-02-theirs.md",
                ticket_text(owner="@dev-two", state="In review", body=stopped_body()),
                time=at(NINE, -60),
            ),
        )
        == ""
    )


def test_a_ticket_changed_in_another_stream_since_the_last_session() -> None:
    text = brief(
        blob(
            "2026-12-02-theirs.md",
            ticket_text(owner="@dev-two", state="In review", body=stopped_body()),
            time=at(NINE, 1),
        ),
        blob("2026-12-03-old.md", ticket_text(section="next", owner="@dev-two", state="Ready"), time=at(NINE)),
    )
    assert text == (
        "Work streams: 1 changed since your session of 2026-12-12 09:00 UTC, 0 stalled. `make streams` shows them.\n"
        "  changed  @dev-two  2026-12-02-theirs  In review\n"
    )


def test_a_stalled_ticket_in_any_stream() -> None:
    text = brief(
        blob("2026-12-01-mine.md", ticket_text(state="In progress", body=logged("2026-12-09")), time=at(NINE, -9000)),
    )
    assert text == (
        "Work streams: 0 changed since your session of 2026-12-12 09:00 UTC, 1 stalled. `make streams` shows them.\n"
        "  stalled  @dev-one  2026-12-01-mine  In progress, last 2026-12-09\n"
    )


def test_with_no_earlier_session_file_every_ticket_in_another_stream_counts_as_changed() -> None:
    text = brief(
        blob("2026-12-01-mine.md", ticket_text(section="next", state="Ready"), time=1),
        blob("2026-12-02-theirs.md", ticket_text(section="next", owner="@dev-two", state="Ready"), time=1),
        sessions=(session("dev-two", "2026-12-12", "0800"), f"{JOURNAL}/2026-10-13-session-01.md"),
    )
    assert text == (
        "Work streams: 1 changed (no earlier session of yours to compare with), 0 stalled. `make streams` shows them.\n"
        "  changed  @dev-two  2026-12-02-theirs  Ready\n"
    )


def test_the_current_session_file_is_left_out() -> None:
    newest = session("dev-one", "2026-12-12", "1500")
    ticket = blob(
        "2026-12-02-theirs.md", ticket_text(section="next", owner="@dev-two", state="Ready"), time=at(NINE, 60)
    )
    sessions = (session("dev-one", "2026-12-12", "0900"), newest)
    assert brief(ticket, sessions=sessions) == ""
    assert brief(ticket, sessions=sessions, current=newest).startswith(
        "Work streams: 1 changed since your session of 2026-12-12 09:00 UTC"
    )


def test_a_session_file_after_the_runs_start_is_left_out() -> None:
    ticket = blob(
        "2026-12-02-theirs.md", ticket_text(section="next", owner="@dev-two", state="Ready"), time=at(NINE, 60)
    )
    sessions = (session("dev-one", "2026-12-12", "0900"), session("dev-one", "2026-12-12", "1641"))
    assert brief(ticket, sessions=sessions).startswith("Work streams: 1 changed since your session of 2026-12-12 09:00")
    at_start = (session("dev-one", "2026-12-12", "0900"), session("dev-one", "2026-12-12", "1640"))
    assert brief(ticket, sessions=at_start) == ""


def test_another_logins_session_files_do_not_count() -> None:
    ticket = blob(
        "2026-12-02-theirs.md", ticket_text(section="next", owner="@dev-two", state="Ready"), time=at(NINE, 60)
    )
    sessions = (session("dev-one", "2026-12-12", "0900"), session("dev-two", "2026-12-12", "1200"))
    assert brief(ticket, sessions=sessions).startswith("Work streams: 1 changed since your session of 2026-12-12 09:00")


def test_a_session_file_whose_name_is_no_real_moment_is_passed_over() -> None:
    ticket = blob(
        "2026-12-02-theirs.md", ticket_text(section="next", owner="@dev-two", state="Ready"), time=at(NINE, 60)
    )
    sessions = (
        session("dev-one", "2026-12-12", "0900"),
        session("dev-one", "2026-12-12", "1099"),
        session("dev-one", "2026-12-12", "2460"),
        session("dev-one", "2026-02-30", "0900"),
    )
    assert brief(ticket, sessions=sessions).startswith("Work streams: 1 changed since your session of 2026-12-12 09:00")


def test_the_readers_lane_is_counted_as_anothers() -> None:
    text = brief(
        blob(
            "2026-12-01-a.md", ticket_text(section="next", state="Ready", lines="**Role:** builder\n"), time=at(NINE, 5)
        ),
        blob("2026-12-02-b.md", ticket_text(section="next", state="Ready"), time=at(NINE, 5)),
        schema=LANES,
    )
    assert text.split("\n")[1:] == ["  changed  @dev-one (lane: builder)  2026-12-01-a  Ready", ""]


def test_stalled_after_more_than_stalled_days_days() -> None:
    days = fc.DEFAULT_STALLED_DAYS
    log_day = date(2026, 12, 1)
    ticket = blob("2026-12-01-a.md", ticket_text(state="In progress", body=logged(log_day.isoformat())), time=1)
    on_the_day = datetime.combine(log_day + timedelta(days=days), time(23, 59), tzinfo=UTC)
    assert brief(ticket, now=on_the_day) == ""
    one_more = datetime.combine(log_day + timedelta(days=days + 1), time(0, 0), tzinfo=UTC)
    assert "  stalled  @dev-one  2026-12-01-a  In progress, last 2026-12-01" in brief(ticket, now=one_more)
    assert brief(ticket, now=one_more, stalled_days=days + 1) == ""


def test_with_no_dated_log_line_the_copys_commit_day_stands_in() -> None:
    body = "\n## Where it stopped\n\n- **Line:** no branch yet\n- **Half-built:** some\n- **Next:** more\n"
    committed = datetime(2026, 12, 3, 23, 30, tzinfo=UTC)
    ticket = blob("2026-12-01-a.md", ticket_text(state="In progress", body=body), time=at(committed))
    assert "In progress, last 2026-12-03" in brief(ticket, now=datetime(2026, 12, 6, 12, 0, tzinfo=UTC))
    assert brief(ticket, now=datetime(2026, 12, 5, 12, 0, tzinfo=UTC)) == ""


def test_a_ticket_with_nothing_half_built_is_never_stalled_and_one_with_no_section_is() -> None:
    quiet = blob("2026-12-01-a.md", ticket_text(state="In review", body=stopped_body(half="Nothing")), time=1)
    assert brief(quiet) == ""
    bare = blob("2026-12-02-b.md", ticket_text(state="Changes requested"), time=1)
    assert "  stalled  @dev-one  2026-12-02-b  Changes requested, last 1970-01-01" in brief(bare)
    ready = blob("2026-12-03-c.md", ticket_text(section="next", state="Ready", body=logged("2026-11-01")), time=1)
    assert brief(ready) == ""


def test_changed_and_stalled_lines_in_the_streams_order() -> None:
    text = brief(
        blob(
            "2026-12-05-z.md",
            ticket_text(owner="@dev-two", state="In progress", body=logged("2026-12-01")),
            time=at(NINE, 9),
        ),
        blob(
            "2026-12-04-y.md",
            ticket_text(owner="@ada", state="In progress", body=logged("2026-12-01")),
            time=at(NINE, 9),
        ),
    )
    assert text.split("\n")[1:] == [
        "  changed  @ada  2026-12-04-y  In progress",
        "  changed  @dev-two  2026-12-05-z  In progress",
        "  stalled  @ada  2026-12-04-y  In progress, last 2026-12-01",
        "  stalled  @dev-two  2026-12-05-z  In progress, last 2026-12-01",
        "",
    ]


def write(path: Path, text: str = "# x\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_the_session_files_are_listed_from_the_journals_month_folders(tmp_path: Path) -> None:
    write(tmp_path / JOURNAL / "2026-12" / "2026-12-12-dev-one-0900.md")
    write(tmp_path / JOURNAL / "2026-12" / "2026-11-30-dev-one-0900.md")  # misplaced: another month's folder
    write(tmp_path / JOURNAL / "2026-12" / "notes.md")
    write(tmp_path / JOURNAL / "2026-10-13-session-01.md")  # the old form names no login: not a session here
    write(tmp_path / JOURNAL / "2026-11-30-dev-one-0900.md")  # new form at the top: misplaced
    write(tmp_path / JOURNAL / "2026-11")  # a file where a month folder would be
    write(tmp_path / JOURNAL / "drafts" / "2026-12-12-dev-one-1000.md")
    assert rs.journal_sessions(tmp_path, JOURNAL) == [f"{JOURNAL}/2026-12/2026-12-12-dev-one-0900.md"]


def test_no_journal_folder_is_no_session_file(tmp_path: Path) -> None:
    assert rs.journal_sessions(tmp_path, JOURNAL) == []


def test_a_journal_folder_that_cannot_be_listed_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(tmp_path / JOURNAL / "2026-12" / "2026-12-12-dev-one-0900.md")
    real = os.listdir

    def refuse(path: object) -> list[str]:
        if str(path).endswith("2026-12"):
            raise PermissionError(13, "Permission denied")
        return real(path)  # type: ignore[arg-type]

    monkeypatch.setattr(rs.os, "listdir", refuse)
    with pytest.raises(rs.StreamsError, match="cannot list Docs/journal/2026-12"):
        rs.journal_sessions(tmp_path, JOURNAL)


def test_session_names_a_session_file_in_the_journal_or_is_refused() -> None:
    sessions = [session("dev-one", "2026-12-12", "0900")]
    assert rs.session_problem(sessions[0], sessions) is None
    for named in (f"{JOURNAL}/2026-12/2026-12-12-dev-one-1000.md", "README.md", f"{JOURNAL}/2026-10-13-session-01.md"):
        assert rs.session_problem(named, sessions) == (
            f"streams: --session names {named}, which is not a session file in the journal"
        )


# -------------------------------------------------------------------------
# the runner (test group 2)
def _alive(pid: int) -> bool:
    if os.name == "nt":
        listed = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True, text=True, check=False
        )
        return re.search(rf'"{pid}"', listed.stdout) is not None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:  # a child ended and not yet reaped by init still has an entry
        return "zombie" not in Path(f"/proc/{pid}/status").read_text(encoding="utf-8").split("State:")[1].split("\n")[0]
    except FileNotFoundError:  # reaped between the two reads: gone (issue 546)
        return False
    except (OSError, IndexError):
        return True


def test_alive_counts_a_process_reaped_between_its_two_reads_as_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    """On POSIX, ``_alive`` asks ``os.kill(pid, 0)`` and then reads ``/proc/<pid>/status``; a process reaped in
    between has no status file, and is gone (issue 546). The POSIX branch is run on every system with both faked."""

    class Gone:
        def __init__(self, *_: object) -> None:
            pass

        def read_text(self, **_: object) -> str:
            raise FileNotFoundError(2, "No such file or directory")

    here = sys.modules[__name__]
    monkeypatch.setattr(here, "os", type("PosixOs", (), {"name": "posix", "kill": staticmethod(lambda pid, sig: None)}))
    monkeypatch.setattr(here, "Path", Gone)
    assert _alive(4772) is False


def test_a_timeout_ends_the_child_and_its_grandchild(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The limit leaves the child time to start its grandchild under a loaded run, so there is a pid to read. One
    # started as the tree is ended is ended with it now (issue 520): tests/test_process_tree.py holds that case.
    monkeypatch.setattr(rs.cd, "GIT_TIMEOUT", 10)
    note = tmp_path / "pid"
    grandchild = "import time; time.sleep(120)"
    child = (
        "import subprocess, sys, time\n"
        f"p = subprocess.Popen([sys.executable, '-c', {grandchild!r}])\n"
        f"open({str(note)!r}, 'w').write(str(p.pid))\n"
        "time.sleep(120)\n"
    )
    began = clock.monotonic()
    with pytest.raises(TimeoutError, match="did not answer in 10 s"):
        rs.run([sys.executable, "-c", child], None)
    ended = clock.time()
    assert clock.monotonic() - began < 60
    pid = int(note.read_text())
    for _ in range(100):
        if not _alive(pid):
            break
        clock.sleep(0.1)
    assert not _alive(pid), pw.describe(pid, ended)


def test_the_child_is_told_never_to_prompt() -> None:
    code = "import os; print(os.environ.get('GIT_TERMINAL_PROMPT'), os.environ.get('GCM_INTERACTIVE'))"
    assert rs.run([sys.executable, "-c", code], None)[1].split() == [b"0", b"never"]


def test_standard_input_goes_in_as_bytes_and_the_output_comes_back_as_bytes() -> None:
    code = "import sys; data = sys.stdin.buffer.read(); sys.stdout.buffer.write(data[::-1]); sys.stderr.write('said')"
    assert rs.run([sys.executable, "-c", code], b"a\xff\x00b\n") == (0, b"\nb\x00\xffa", b"said")


def test_no_standard_input_is_an_empty_one_and_an_exit_code_is_returned() -> None:
    code = "import sys; sys.stdout.write(repr(sys.stdin.read())); sys.exit(3)"
    assert rs.run([sys.executable, "-c", code], None)[:2] == (3, b"''")


def test_a_program_that_is_not_there_raises_oserror() -> None:
    with pytest.raises(OSError):
        rs.run(["no-such-program-here"], None)


class FakeRun:
    """A runner that answers by argument list (a tuple) and records each argument list and standard input."""

    def __init__(self, answers: dict[tuple[str, ...], tuple[int, bytes, bytes] | BaseException]) -> None:
        self.answers = answers
        self.calls: list[tuple[list[str], bytes | None]] = []

    def __call__(self, argv: list[str], stdin: bytes | None) -> tuple[int, bytes, bytes]:
        self.calls.append((argv, stdin))
        answer = self.answers.get(tuple(argv))
        if answer is None:
            raise AssertionError(f"an unexpected command: {argv}")
        if isinstance(answer, BaseException):
            raise answer
        return answer


def test_git_runs_in_the_root_and_answers_as_the_docs_check_does(tmp_path: Path) -> None:
    root = str(tmp_path)
    fake = FakeRun(
        {
            ("git", "-C", root, "a"): (0, b"out\n", b""),
            ("git", "-C", root, "empty"): (0, b"", b""),
            ("git", "-C", root, "absent"): (1, b"", b""),
            ("git", "-C", root, "broken", "x"): (128, b"", b"fatal: no such thing\nmore\n"),
            ("git", "-C", root, "gone"): FileNotFoundError(2, "No such file"),
            ("git", "-C", root, "slow"): TimeoutError("git did not answer in 60 s"),
        }
    )
    assert rs._git(fake, tmp_path, "a", stdin=b"in\n") == b"out\n"
    assert fake.calls[-1] == (["git", "-C", root, "a"], b"in\n")
    assert rs._git(fake, tmp_path, "empty") == b""
    assert rs._git(fake, tmp_path, "absent") is None
    with pytest.raises(cd.BaseError, match=r"git broken x failed \(exit 128\): fatal: no such thing$"):
        rs._git(fake, tmp_path, "broken", "x")
    with pytest.raises(cd.BaseError, match="git gone could not be run"):
        rs._git(fake, tmp_path, "gone")
    with pytest.raises(cd.BaseError, match="did not answer"):
        rs._git(fake, tmp_path, "slow")


# -------------------------------------------------------------------------
# the configuration (test group 1)
FRAMEWORK = """\
[framework]
template_version = "0.1.0"

[modules]
core = "on"
journal = "on"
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
handoff_max_lines = 150

{extra}
"""


def test_with_no_framework_toml_the_defaults_apply(tmp_path: Path) -> None:
    settings = rs.configuration(tmp_path)
    assert settings == rs.Settings(fc.DocsConfig(), ts.TicketSchema(), fc.DEFAULT_STALLED_DAYS)


def test_the_board_dir_and_stalled_days_come_from_framework_toml(tmp_path: Path) -> None:
    extra = '[docs]\nboard_dir = "Plans/tickets"\n\n[streams]\nstalled_days = 5\n'
    (tmp_path / "framework.toml").write_text(FRAMEWORK.format(extra=extra), encoding="utf-8")
    settings = rs.configuration(tmp_path)
    assert (settings.docs.board_dir, settings.stalled_days) == ("Plans/tickets", 5)


def test_a_lane_field_applies_while_its_module_is_on(tmp_path: Path) -> None:
    field = '[[ticket_field]]\nname = "Role"\nmodule = "{module}"\nsections = ["now"]\nform = "text"\nlane = true\n'
    (tmp_path / "framework.toml").write_text(FRAMEWORK.format(extra=field.format(module="studio")), encoding="utf-8")
    lane = rs.configuration(tmp_path).schema.lane_field
    assert lane is not None and lane.name == "Role"
    (tmp_path / "framework.toml").write_text(FRAMEWORK.format(extra=field.format(module="tasking")), encoding="utf-8")
    assert rs.configuration(tmp_path).schema.lane_field is None


def test_a_framework_toml_refused_is_exit_1_and_no_git_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "framework.toml").write_text(FRAMEWORK.format(extra="[streams]\nstalled_days = 0\n"), encoding="utf-8")
    fake = FakeRun({})
    assert rs.main(["--root", str(tmp_path), "--no-fetch"], run=fake, now=lambda: MOCK_CLOCK) == 1
    assert fake.calls == []
    said = capsys.readouterr()
    assert said.out == ""
    assert said.err.startswith("streams: cannot run: ") and "stalled_days" in said.err


# -------------------------------------------------------------------------
# the reads, over a fake runner (test group 3)
LOG = ("log", "--format=%x01%H%x00%ct", "-z", "--name-only", "--diff-merges=dense-combined")
REFS = ("for-each-ref", "--no-merged=origin/main", "--format=%(refname:short)%00%(objectname)%00%(symref)")


def git_argv(root: Path, *args: str) -> tuple[str, ...]:
    return ("git", "-C", str(root), *args)


def batch_record(data: bytes, oid: str = "f" * 40) -> bytes:
    return f"{oid} blob {len(data)}\n".encode() + data + b"\n"


class Repo:
    """The nine commands' answers for a fake repository: the default's tickets and the pushed branches' changes, by
    file name under the board directory, each with its text and commit time; ``answers`` may then be changed."""

    def __init__(
        self,
        root: Path,
        default: dict[str, tuple[str, int]],
        branches: list[tuple[str, str, dict[str, tuple[str, int]]]] = (),  # type: ignore[assignment]
        board: str = BOARD,
    ) -> None:
        self.root, self.board = root, board
        spec = f"{board}/"
        out = b""
        tree = b""
        log = b""
        for number, (name, (text, when)) in enumerate(default.items()):
            oid = f"{number:040x}"
            tree += f"100644 blob {oid}\t{board}/{name}".encode() + b"\0"
            log += f"\x01{0xD0 + number:040x}\0{when}\0\n{board}/{name}\0".encode()
            if name[0].isdigit():  # a ticket's name; the README is listed and never asked for
                out += batch_record(text.encode())
        refs = b""
        self.answers: dict[tuple[str, ...], tuple[int, bytes, bytes] | BaseException] = {
            git_argv(root, "rev-parse", "--show-toplevel"): (0, str(root).encode() + b"\n", b""),
            git_argv(root, "fetch", "--prune", "--quiet", "origin"): (0, b"", b""),
            git_argv(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"): (
                0,
                b"origin/main\n",
                b"",
            ),
            git_argv(root, "ls-tree", "-r", "-z", "origin/main", "--", spec): (0, tree, b""),
            git_argv(root, *LOG, "origin/main", "--", spec): (0, log, b""),
        }
        for branch, tip, changes in branches:
            refs += f"origin/{branch}\0{tip}\0\n".encode()
            branch_log = b""
            for name, (text, when) in sorted(changes.items()):
                branch_log += f"\x01{branch.encode().hex()[:40]:0<40}\0{when}\0\n{board}/{name}\0".encode()
                out += batch_record(text.encode())
            self.answers[git_argv(root, *LOG, f"origin/main..{tip}", "--", spec)] = (0, branch_log, b"")
        refs = b"origin\0" + b"9" * 40 + b"\0refs/remotes/origin/main\n" + refs
        self.answers[git_argv(root, *REFS, "refs/remotes/origin/")] = (0, refs, b"")
        self.answers[git_argv(root, "cat-file", "--batch")] = (0, out, b"")
        tips = [tip for _, tip, _ in branches]
        for a in tips:
            for b in tips:
                if a != b:
                    self.answers[git_argv(root, "merge-base", "--is-ancestor", a, b)] = (1, b"", b"")
        self.fake = FakeRun(self.answers)

    def main(self, *args: str) -> int:
        return rs.main(["--root", str(self.root), *args], run=self.fake, now=lambda: MOCK_CLOCK)


def a_ticket(state: str = "In progress", owner: str = "@dev-one") -> str:
    return ticket_text(state=state, owner=owner, body=stopped_body())


def test_the_reads_are_the_specs_nine_commands_whole(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = Repo(
        tmp_path,
        {"2026-12-01-a.md": (a_ticket(), 100), "README.md": ("# The board\n", 90)},
        [
            ("feat/a", "1" * 40, {"2026-12-01-a.md": (a_ticket("In review"), 200)}),
            ("fix/b", "2" * 40, {"2026-12-01-a.md": (a_ticket("In review"), 150)}),
        ],
    )
    assert repo.main() == 0
    spec = f"{BOARD}/"
    expected = [
        (list(git_argv(tmp_path, "rev-parse", "--show-toplevel")), None),
        (list(git_argv(tmp_path, "fetch", "--prune", "--quiet", "origin")), None),
        (list(git_argv(tmp_path, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")), None),
        (list(git_argv(tmp_path, "ls-tree", "-r", "-z", "origin/main", "--", spec)), None),
        (list(git_argv(tmp_path, *LOG, "origin/main", "--", spec)), None),
        (list(git_argv(tmp_path, *REFS, "refs/remotes/origin/")), None),
        (list(git_argv(tmp_path, *LOG, f"origin/main..{'1' * 40}", "--", spec)), None),
        (list(git_argv(tmp_path, *LOG, f"origin/main..{'2' * 40}", "--", spec)), None),
        (
            list(git_argv(tmp_path, "cat-file", "--batch")),
            f"{0:040x}\n{'1' * 40}:{spec}2026-12-01-a.md\n{'2' * 40}:{spec}2026-12-01-a.md\n".encode(),
        ),
        (list(git_argv(tmp_path, "merge-base", "--is-ancestor", "1" * 40, "2" * 40)), None),
        (list(git_argv(tmp_path, "merge-base", "--is-ancestor", "2" * 40, "1" * 40)), None),
    ]
    assert repo.fake.calls == expected
    out = capsys.readouterr().out
    assert out.startswith("Work streams, from origin/main and 2 pushed branches (fetched 16:40 UTC)\n")
    assert "  2026-12-01-a is changed on 2 branches; shown from feat/a, also on fix/b\n" in out


def test_no_fetch_runs_no_fetch(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = Repo(tmp_path, {"2026-12-01-a.md": (a_ticket(), 100)})
    assert repo.main("--no-fetch") == 0
    assert all("fetch" not in argv for argv, _ in repo.fake.calls)
    assert "(not fetched)" in capsys.readouterr().out.split("\n")[0]


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ((1, b"", b"error: no remote\n"), "error: no remote"),
        ((128, b"", b"fatal: unable to access 'x'\nmore\n"), "fatal: unable to access 'x'"),
        ((128, b"", b""), "exit 128"),
        (TimeoutError("git did not answer in 60 s"), "git did not answer in 60 s"),
        (FileNotFoundError(2, "No such file or directory"), "[Errno 2] No such file or directory"),
    ],
)
def test_a_failed_fetch_is_a_warning_and_the_local_refs_are_shown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], answer: object, reason: str
) -> None:
    repo = Repo(tmp_path, {"2026-12-01-a.md": (a_ticket(), 100)})
    repo.answers[git_argv(tmp_path, "fetch", "--prune", "--quiet", "origin")] = answer  # type: ignore[assignment]
    assert repo.main() == 0
    out = capsys.readouterr().out
    assert out.split("\n")[0].endswith("(fetch failed; local refs)")
    assert f"  fetch failed: {reason}; shown from the local refs\n" in out


def test_no_default_branch_is_exit_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = Repo(tmp_path, {})
    repo.answers[git_argv(tmp_path, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")] = (1, b"", b"")
    repo.answers[git_argv(tmp_path, "rev-parse", "--verify", "--quiet", "refs/remotes/origin/main")] = (1, b"", b"")
    assert repo.main("--no-fetch") == 1
    said = capsys.readouterr()
    assert said.err == "streams: cannot run: no default branch on origin (no origin/HEAD and no origin/main)\n"
    assert said.out == ""


def test_origin_main_stands_in_for_a_missing_origin_head(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = Repo(tmp_path, {"2026-12-01-a.md": (a_ticket(), 100)})
    repo.answers[git_argv(tmp_path, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")] = (1, b"", b"")
    repo.answers[git_argv(tmp_path, "rev-parse", "--verify", "--quiet", "refs/remotes/origin/main")] = (0, b"x\n", b"")
    assert repo.main("--no-fetch") == 0
    assert capsys.readouterr().out.startswith("Work streams, from origin/main and 0 pushed branches")


def test_not_the_top_of_a_work_tree_is_exit_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = Repo(tmp_path, {})
    repo.answers[git_argv(tmp_path, "rev-parse", "--show-toplevel")] = (0, str(tmp_path.parent).encode(), b"")
    assert repo.main("--no-fetch") == 1
    assert capsys.readouterr().err == f"streams: cannot run: {tmp_path} is not the top of a git work tree\n"
    repo.answers[git_argv(tmp_path, "rev-parse", "--show-toplevel")] = (128, b"", b"fatal: not a git repository")
    assert repo.main("--no-fetch") == 1
    assert capsys.readouterr().err == f"streams: cannot run: {tmp_path} is not the top of a git work tree\n"


def test_a_root_that_is_not_a_folder_is_exit_1_with_no_git_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeRun({})
    missing = tmp_path / "nowhere"
    assert rs.main(["--root", str(missing)], run=fake, now=lambda: MOCK_CLOCK) == 1
    assert fake.calls == []
    assert capsys.readouterr().err == f"streams: cannot run: {missing} is not the top of a git work tree\n"


@pytest.mark.parametrize("step", ["ls-tree", "cat-file"])
def test_step_4_or_9_failing_is_exit_1(tmp_path: Path, capsys: pytest.CaptureFixture[str], step: str) -> None:
    repo = Repo(tmp_path, {"2026-12-01-a.md": (a_ticket(), 100)})
    key = next(k for k in repo.answers if k[3] == step)
    repo.answers[key] = (128, b"", b"fatal: bad object\n")
    assert repo.main("--no-fetch") == 1
    said = capsys.readouterr()
    assert said.out == ""
    assert said.err.startswith(f"streams: cannot run: git {step} ") and "(exit 128): fatal: bad object" in said.err


def test_a_branch_log_failing_is_a_warning_and_the_rest_is_shown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = Repo(
        tmp_path,
        {"2026-12-01-a.md": (a_ticket(), 100)},
        [
            ("feat/bad", "1" * 40, {}),
            ("feat/good", "2" * 40, {"2026-12-01-a.md": (a_ticket("In review"), 200)}),
        ],
    )
    repo.answers[git_argv(tmp_path, *LOG, f"origin/main..{'1' * 40}", "--", f"{BOARD}/")] = (128, b"", b"fatal")
    assert repo.main("--no-fetch") == 0
    out = capsys.readouterr().out
    assert "  In review          2026-12-01-a" in out
    assert "  feat/bad: its log could not be read; left out\n" in out


@pytest.mark.parametrize("answer", [b"", batch_record(b"# one\n")])
def test_a_partial_batch_read_is_exit_1(tmp_path: Path, capsys: pytest.CaptureFixture[str], answer: bytes) -> None:
    repo = Repo(tmp_path, {"2026-12-01-a.md": (a_ticket(), 100), "2026-12-02-b.md": (a_ticket(), 100)})
    repo.answers[git_argv(tmp_path, "cat-file", "--batch")] = (0, answer, b"")
    assert repo.main("--no-fetch") == 1
    assert "a partial read" in capsys.readouterr().err


def test_a_missing_object_is_no_copy(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tip = "1" * 40
    repo = Repo(
        tmp_path,
        {"2026-12-01-a.md": (a_ticket(), 100)},
        [("feat/gone", tip, {"2026-12-01-a.md": ("", 200)})],
    )
    first = batch_record(a_ticket().encode())
    repo.answers[git_argv(tmp_path, "cat-file", "--batch")] = (
        0,
        first + f"{tip}:{BOARD}/2026-12-01-a.md missing\n".encode(),
        b"",
    )
    assert repo.main("--no-fetch") == 0
    out = capsys.readouterr().out
    assert "  In progress        2026-12-01-a" in out
    assert "Warnings" not in out


def test_a_copy_not_utf8_from_git_is_a_warning(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = Repo(tmp_path, {"2026-12-01-a.md": (a_ticket(), 100)})
    repo.answers[git_argv(tmp_path, "cat-file", "--batch")] = (0, batch_record(b"# \xff\n"), b"")
    assert repo.main("--no-fetch") == 0
    assert "  2026-12-01-a (from the default): not UTF-8; left out\n" in capsys.readouterr().out


def test_empty_answers_from_steps_4_to_7_are_a_view_not_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = Repo(tmp_path, {}, [("feat/a", "1" * 40, {})])
    assert repo.main("--no-fetch") == 0
    assert all("cat-file" not in argv for argv, _ in repo.fake.calls)
    out = capsys.readouterr().out
    assert out.split("\n")[:3] == [
        "Work streams, from origin/main and 1 pushed branch (not fetched)",
        "",
        rs.NO_STREAM,
    ]


def test_brief_without_me_and_an_unknown_option_are_exit_2() -> None:
    for argv in (["--brief"], ["--colour"], ["--me", "ada"]):
        with pytest.raises(SystemExit) as raised:
            rs.main(argv, run=FakeRun({}))
        assert raised.value.code == 2


def test_session_naming_no_session_file_is_exit_2_and_nothing_else(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeRun({})
    named = "Docs/journal/2026-12/2026-12-12-dev-one-0900.md"
    argv = ["--root", str(tmp_path), "--brief", "--me", "dev-one", "--session", named]
    assert rs.main(argv, run=fake, now=lambda: MOCK_CLOCK) == 2
    assert fake.calls == []
    said = capsys.readouterr()
    assert (said.out, said.err) == (
        "",
        f"streams: --session names {named}, which is not a session file in the journal\n",
    )


def test_the_brief_from_the_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    named = "Docs/journal/2026-12/2026-12-12-dev-one-1500.md"
    for rel in ("Docs/journal/2026-12/2026-12-12-dev-one-0900.md", named):
        write(tmp_path / rel)
    theirs = ticket_text(section="next", owner="@dev-two", state="Ready")
    repo = Repo(tmp_path, {"2026-12-02-theirs.md": (theirs, at(NINE, 60))})
    assert repo.main("--no-fetch", "--brief", "--me", "dev-one", "--session", named) == 0
    assert capsys.readouterr().out == (
        "Work streams: 1 changed since your session of 2026-12-12 09:00 UTC, 0 stalled. `make streams` shows them.\n"
        "  changed  @dev-two  2026-12-02-theirs  Ready\n"
    )


# -------------------------------------------------------------------------
# the reads, over real git (test group 4)
class Origin:
    """A bare origin in ``tmp_path`` and a work clone of it, each commit at a time the test gives."""

    def __init__(self, base: Path, board: str = BOARD) -> None:
        self.base, self.board = base, board
        self.bare = base / "origin.git"
        self.work = base / "work"
        self.run("init", "--bare", "-q", "-b", "main", str(self.bare), cwd=base)
        self.run("clone", "-q", str(self.bare), str(self.work), cwd=base)
        self.run("checkout", "-q", "-b", "main")

    def run(self, *args: str, cwd: Path | None = None, when: int = 1_000) -> str:
        env = git_upstream.isolated_env() | {
            "GIT_AUTHOR_DATE": f"@{when} +0000",
            "GIT_COMMITTER_DATE": f"@{when} +0000",
        }
        done = subprocess.run(
            ["git", *args], cwd=cwd or self.work, env=env, capture_output=True, text=True, encoding="utf-8", check=False
        )
        if done.returncode != 0:
            raise AssertionError(f"git {' '.join(args)}: {done.stderr}")
        return done.stdout

    def commit(self, files: dict[str, str], when: int, message: str = "a change") -> None:
        for name, text in files.items():
            path = self.work / self.board / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
        self.run("add", "-A")
        self.run("commit", "-q", "-m", message, when=when)

    def commit_raw(self, name: str, data: bytes, when: int) -> None:
        """Commit a file at ``<board>/<name>`` through the index alone, so its name may hold what no file system
        takes (a control character, a line feed); the work tree never holds it, so make it a branch's last commit."""
        done = subprocess.run(
            ["git", "hash-object", "-w", "--stdin"],
            cwd=self.work,
            env=git_upstream.isolated_env(),
            input=data,
            capture_output=True,
            check=True,
        )
        blob = done.stdout.decode("ascii").strip()
        self.run(
            "-c", "core.protectNTFS=false", "update-index", "--add", "--cacheinfo", f"100644,{blob},{self.board}/{name}"
        )
        self.run("commit", "-q", "-m", "an odd name", when=when)

    def push(self, *branches: str) -> None:
        self.run("push", "-q", "origin", *branches)

    def clone(self, *, checkout: bool = True) -> Path:
        """A fresh clone, as a person's, with ``origin/HEAD``; with ``checkout`` false, its work tree is left empty (a
        name no file system takes cannot be checked out)."""
        target = self.base / f"clone{len(list(self.base.glob('clone*')))}"
        self.run("clone", "-q", *([] if checkout else ["--no-checkout"]), str(self.bare), str(target), cwd=self.base)
        return target


def view_from_git(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], root: Path) -> str:
    git_upstream.isolate(monkeypatch)
    assert rs.main(["--root", str(root), "--no-fetch"], now=lambda: MOCK_CLOCK) == 0
    return capsys.readouterr().out


def rows(view: str) -> list[str]:
    """The view's lines with each run of spaces made one, so a row reads the same whatever the id column's width."""
    return [" ".join(line.split()) for line in view.split("\n")]


def test_real_git_branches_merged_stacked_and_independent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    origin = Origin(tmp_path)
    origin.commit({"2026-12-01-a.md": a_ticket(), "2026-12-02-b.md": a_ticket(), "2026-12-03-c.md": a_ticket()}, 1_000)
    origin.push("main")
    # merged into the default: not read
    origin.run("checkout", "-q", "-b", "feat/merged")
    origin.commit({"2026-12-03-c.md": a_ticket("In review")}, 2_000)
    origin.run("checkout", "-q", "main")
    origin.run("merge", "-q", "--ff-only", "feat/merged")
    origin.push("main", "feat/merged")
    # stacked: B on A, both changing a
    origin.run("checkout", "-q", "-b", "feat/stack-a", "main")
    origin.commit({"2026-12-01-a.md": a_ticket("Changes requested")}, 3_000)
    origin.run("checkout", "-q", "-b", "feat/stack-b")
    origin.commit({"2026-12-01-a.md": a_ticket("Blocked")}, 3_500)
    # independent, both changing b
    origin.run("checkout", "-q", "-b", "feat/one", "main")
    origin.commit({"2026-12-02-b.md": a_ticket("In review")}, 4_000)
    origin.run("checkout", "-q", "-b", "feat/two", "main")
    origin.commit({"2026-12-02-b.md": a_ticket("Changes requested")}, 4_500)
    origin.push("feat/stack-a", "feat/stack-b", "feat/one", "feat/two")
    view = view_from_git(monkeypatch, capsys, origin.clone())
    assert view.startswith("Work streams, from origin/main and 4 pushed branches (not fetched)\n")
    lines = rows(view)
    assert sum(" 2026-12-01-a " in f"{line} " for line in lines) == 1
    assert "Blocked 2026-12-01-a feat/a, pushed" in lines
    assert "In review 2026-12-03-c feat/a, pushed" in lines
    assert "Changes requested 2026-12-02-b feat/a, pushed" in lines
    assert "2026-12-02-b is changed on 2 branches; shown from feat/two, also on feat/one" in lines
    assert "2026-12-01-a is changed" not in view


def test_real_git_merges_and_a_pick_up_landed_on_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    origin = Origin(tmp_path)
    origin.commit({"2026-12-01-a.md": a_ticket(), "2026-12-02-b.md": a_ticket(), "2026-12-03-c.md": a_ticket()}, 1_000)
    origin.push("main")
    # a: changed on a branch, then picked up on the default later: the default's copy shows
    origin.run("checkout", "-q", "-b", "feat/stale", "main")
    origin.commit({"2026-12-01-a.md": a_ticket("In review")}, 2_000)
    # b: changed on a branch, then on the default, then the branch merges the default resolving b: the merge counts
    origin.run("checkout", "-q", "-b", "feat/resolve", "main")
    origin.commit({"2026-12-02-b.md": a_ticket("In review")}, 2_100)
    # c: the default changes c; a third branch merges the default and only brings c in: not counted for c
    origin.run("checkout", "-q", "-b", "feat/bring", "main")
    origin.commit({"2026-12-09-other.md": a_ticket(owner="@dev-two")}, 2_200)
    origin.run("checkout", "-q", "main")
    origin.commit(
        {
            "2026-12-01-a.md": a_ticket("Changes requested"),
            "2026-12-02-b.md": a_ticket("Blocked"),
            "2026-12-03-c.md": a_ticket("Changes requested"),
        },
        3_000,
    )
    origin.run("checkout", "-q", "feat/resolve")
    merged = subprocess.run(
        ["git", "merge", "--no-commit", "main"],
        cwd=origin.work,
        env=git_upstream.isolated_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert merged.returncode == 1  # the conflict on b
    # resolved as neither side had it, so the merge differs from both parents for b (dense-combined lists it)
    origin.commit({"2026-12-02-b.md": a_ticket("In progress")}, 4_000, "merge main, b resolved")
    origin.run("checkout", "-q", "feat/bring")
    origin.run("merge", "-q", "--no-edit", "main", when=4_100)
    origin.push("main", "feat/stale", "feat/resolve", "feat/bring")
    view = view_from_git(monkeypatch, capsys, origin.clone())
    lines = rows(view)
    assert "Changes requested 2026-12-01-a feat/a, pushed" in lines  # the pick-up on the default
    assert "In progress 2026-12-02-b feat/a, pushed" in lines, view  # the resolving merge's time counts
    assert "Changes requested 2026-12-03-c feat/a, pushed" in lines  # brought in, not changed by the branch
    assert "Warnings" not in view


def test_real_git_paths_with_a_space_a_non_ascii_letter_and_a_leading_dash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    board = "-plans é/the board"
    origin = Origin(tmp_path, board=board)
    (origin.work / "framework.toml").write_text(
        FRAMEWORK.format(extra=f'[docs]\nboard_dir = "{board}"\n'), encoding="utf-8"
    )
    origin.commit({"2026-12-01-a.md": a_ticket()}, 1_000)
    origin.push("main")
    origin.run("checkout", "-q", "-b", "feat/x")
    origin.commit({"2026-12-01-a.md": a_ticket("In review")}, 2_000)
    origin.push("feat/x")
    view = view_from_git(monkeypatch, capsys, origin.clone())
    assert "In review 2026-12-01-a feat/a, pushed" in rows(view)


def test_real_git_reads_the_same_with_signatures_and_colour_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    origin = Origin(tmp_path)
    origin.commit({"2026-12-01-a.md": a_ticket(), "2026-12-02-b.md": a_ticket()}, 1_000)
    origin.push("main")
    origin.run("checkout", "-q", "-b", "feat/x")
    origin.commit({"2026-12-01-a.md": a_ticket("In review")}, 2_000)
    origin.push("feat/x")
    clone = origin.clone()
    plain = view_from_git(monkeypatch, capsys, clone)
    origin.run("config", "log.showSignature", "true", cwd=clone)
    origin.run("config", "color.ui", "always", cwd=clone)
    assert view_from_git(monkeypatch, capsys, clone) == plain
    assert "In review 2026-12-01-a feat/a, pushed" in rows(plain)


# -------------------------------------------------------------------------
# the page (the page's spec, its tests)
PAGE_DIR = "Docs/plan"
#: Every element the page writes; anything else in it came from a value.
PAGE_ELEMENTS = {
    "html", "head", "meta", "title", "style", "body", "h1", "h2", "p", "section", "table", "thead", "tbody", "tr",
    "th", "td", "a", "br", "span", "ul", "li", "colgroup", "col",
}  # fmt: skip


class PageParts(HTMLParser):
    """A page as a reader sees it: the elements, the links, each table row's cells (``<br>`` as a line feed) and the
    text of each heading, paragraph and list item."""

    def __init__(self, page: str) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[str] = []
        self.hrefs: list[str | None] = []
        self.rows: list[list[str]] = []
        self.blocks: list[tuple[str, str]] = []
        self._cell: list[str] | None = None
        self._block: tuple[str, list[str]] | None = None
        self.feed(page)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.elements.append(tag)
        if tag == "a":
            self.hrefs.append(dict(attrs).get("href"))
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            self._cell = []
        elif tag == "br" and self._cell is not None:
            self._cell.append("\n")
        elif tag in ("h1", "h2", "p", "li"):
            self._block = (tag, [])

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None:
            self.rows[-1].append("".join(self._cell))
            self._cell = None
        elif self._block is not None and tag == self._block[0]:
            self.blocks.append((tag, "".join(self._block[1])))
            self._block = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)
        if self._block is not None:
            self._block[1].append(data)


def page_of(
    *blobs: rs.Blob,
    schema: ts.TicketSchema = SCHEMA,
    board: str = BOARD,
    page_dir: str = PAGE_DIR,
    now: datetime = MOCK_CLOCK,
) -> str:
    copies, chosen = rs.choose_copies(list(blobs), board, schema, never)
    streams, built = rs.build_streams(copies, board, schema)
    return rs.render_page(
        streams,
        chosen + built,
        default="origin/main",
        branches=6,
        fetch=rs.FETCHED,
        now=now,
        page_dir=page_dir,
        stalled_days=2,
    )


def test_the_page_holds_the_views_content_as_cards_and_tables() -> None:
    page = page_of(*MOCK_TICKETS, schema=MOCK_SCHEMA)
    parts = PageParts(page)
    assert parts.blocks[:2] == [
        ("h1", "Work streams"),
        ("p", "from origin/main and 6 pushed branches (fetched 16:40 UTC)"),
    ]
    headings = [text for tag, text in parts.blocks if tag == "h2"]
    assert headings == ["@dev-one", "@dev-one (lane: builder)", "@dev-two", "Warnings"]
    columns = ["Status", "Ticket", "Where it stopped", "Waits on"]
    assert [row for row in parts.rows if row == columns] == [columns] * 3
    assert [row for row in parts.rows if row != columns] == [
        [
            "In progress",
            "Rate-limit the API\n2026-12-01-rate-limit-the-api",
            "feat/rate-limit, pushed; #41 (draft)\nHalf-built: the limiter and its tests; the retry hint not written\n"
            "Next: the retry hint, then its test",
            "",
        ],
        [
            "Ready",
            "Log the refused requests\n2026-12-02-log-the-refused-requests",
            "",
            "after 2026-12-01-rate-limit-the-api",
        ],
        [
            "In review",
            "Cache the config on feat/config-cache\n2026-11-28-cache-the-config",
            "feat/config-cache, pushed; #39\nHalf-built: nothing\nNext: answer the review",
            "",
        ],
        ["Draft", "Cache the secrets\n2026-12-04-cache-the-secrets", "", ""],
        [
            "In progress stalled",
            "Move the consumer\n2026-12-06-move-the-consumer\nin The queue pipeline",
            "no Where it stopped",
            "",
        ],
        [
            "Blocked",
            "Move to the new queue\n2026-11-30-move-to-the-new-queue",
            "feat/new-queue, pushed\nHalf-built: nothing\nNext: the queue's owner answers the ticket's Question",
            "@dev-three: which queue holds the retries?",
        ],
    ]
    assert [text for tag, text in parts.blocks if tag == "li"] == [
        "2026-11-28-cache-the-config is changed on 2 branches; shown from feat/config-cache, also on fix/config-path",
        "2 tickets open with no ticket status, in no stream (old free-text State)",
    ]
    assert parts.blocks[-1] == ("p", rs.LAST_LINE)


def test_stalled_follows_the_clock() -> None:
    logged_today = (
        MOCK_TICKETS[0].data.decode() + "\n## Activity log\n\n- 2026-12-12 09:00 | @dev-one | In progress | Went on.\n"
    )
    ticket = blob("2026-12-01-rate-limit-the-api.md", logged_today, time=400)
    assert PageParts(page_of(ticket)).rows[1][0] == "In progress"
    later = MOCK_CLOCK + timedelta(days=3)
    assert PageParts(page_of(ticket, now=later)).rows[1][0] == "In progress stalled"


def test_the_header_first_no_script_no_source_and_no_link_but_the_tickets() -> None:
    page = page_of(*MOCK_TICKETS, schema=MOCK_SCHEMA)
    assert page.split("\n")[0] == rs.PAGE_HEADER
    assert "<script" not in page.lower()
    assert "src=" not in page.lower()
    parts = PageParts(page)
    assert page.count("href") == len(parts.hrefs) == 5  # cache-the-config is shown from a branch: no link (#536)
    assert parts.hrefs == [
        "board/2026-12-01-rate-limit-the-api.md",
        "board/2026-12-02-log-the-refused-requests.md",
        "board/2026-12-04-cache-the-secrets.md",
        "board/2026-12-05-the-queue-pipeline/2026-12-06-move-the-consumer.md",
        "board/2026-11-30-move-to-the-new-queue.md",
    ]
    assert page.count("<style>") == 1


def test_every_card_has_the_same_fixed_columns() -> None:
    page = page_of(*MOCK_TICKETS, schema=MOCK_SCHEMA)
    assert "table { border-collapse: collapse; width: 100%; table-layout: fixed; }" in page
    tables = page.split("<table>")[1:]
    assert len(tables) == 3
    assert all(table.startswith(rs.PAGE_COLUMNS) for table in tables)
    assert rs.PAGE_COLUMNS.count("<col ") == 4


def test_values_are_escaped_and_the_page_holds_no_element_it_did_not_write() -> None:
    hostile = '"><img src=x>'
    page = page_of(
        blob(
            "2026-12-01-a.md", ticket_text("<script>alert(1)</script>", lines="**Role:** &amp;\n", body=stopped_body())
        ),
        blob(
            "2026-12-02-b.md",
            ticket_text("B", lines="**Role:** &amp;\n", body=stopped_body(), state="In review"),
            branch=hostile,
            time=200,
        ),
        blob("2026-12-02-b.md", ticket_text("B", lines="**Role:** &amp;\n", body=stopped_body())),
        schema=MOCK_SCHEMA,
    )
    parts = PageParts(page)
    assert set(parts.elements) <= PAGE_ELEMENTS
    assert "<img" not in page and "<script" not in page
    assert ("h2", "@dev-one (lane: &amp;)") in parts.blocks
    tickets = [row[1] for row in parts.rows[1:]]
    assert tickets == ["<script>alert(1)</script>\n2026-12-01-a", f"B on {hostile}\n2026-12-02-b"]


def test_a_right_to_left_override_and_a_line_feed_are_each_a_space() -> None:
    copies, _ = rs.choose_copies(
        [blob("2026-12-01-a.md", ticket_text("a‮b", body=stopped_body(next_="go on")))], BOARD, SCHEMA, never
    )
    streams, _ = rs.build_streams(copies, BOARD, SCHEMA)
    entry = streams[0].entries[0]
    fed = replace(entry, ticket=replace(entry.ticket, title="c\nd"))
    for stream, title in ((streams[0], "a b"), (rs.Stream("dev-one", None, (fed,)), "c d")):
        page = rs.render_page(
            [stream],
            ["one\ntwo"],
            default="origin/main",
            branches=0,
            fetch=rs.NOT_FETCHED,
            now=MOCK_CLOCK,
            page_dir=PAGE_DIR,
            stalled_days=2,
        )
        assert "‮" not in page and " " not in page
        parts = PageParts(page)
        assert parts.rows[1][1] == f"{title}\n2026-12-01-a"
        assert parts.rows[1][2].endswith("\nNext: go on")
        assert ("li", "one two") in parts.blocks


def test_a_board_dir_holding_a_space_is_linked_percent_encoded_from_the_pages_folder() -> None:
    board = "Docs/my plans/the board"
    ticket = rs.Blob(f"{board}/2026-12-01-a.md", None, None, "c0", 100, ticket_text(body=stopped_body()).encode())
    parts = PageParts(page_of(ticket, board=board))
    assert parts.hrefs == ["../my%20plans/the%20board/2026-12-01-a.md"]
    resolved = posixpath.normpath(posixpath.join(PAGE_DIR, unquote(parts.hrefs[0])))
    assert resolved == f"{board}/2026-12-01-a.md"


def test_a_copy_from_a_pushed_branch_is_plain_text_with_its_branch_and_only_the_default_s_copy_is_linked() -> None:
    # #536: the link is relative to the local checkout, where a ticket that exists only on a branch is not
    only_on_branch = blob("2026-12-02-b.md", ticket_text("B", body=stopped_body()), branch="feat/b", time=200)
    on_default = blob("2026-12-01-a.md", ticket_text("A", body=stopped_body()))
    newer_on_branch = blob("2026-12-03-c.md", ticket_text("C", body=stopped_body()), branch="feat/c", time=300)
    c_on_default = blob("2026-12-03-c.md", ticket_text("C", body=stopped_body()), time=100)
    page = page_of(only_on_branch, on_default, newer_on_branch, c_on_default)
    parts = PageParts(page)
    assert parts.hrefs == ["board/2026-12-01-a.md"]  # the default's copy alone
    tickets = sorted(row[1] for row in parts.rows[1:])
    assert tickets == ["A\n2026-12-01-a", "B on feat/b\n2026-12-02-b", "C on feat/c\n2026-12-03-c"]


def page_repo(tmp_path: Path, default: dict[str, tuple[str, int]] | None = None) -> tuple[Repo, Path]:
    tickets = {"2026-12-01-a.md": (a_ticket(), 100)} if default is None else default
    return Repo(tmp_path, tickets), tmp_path / PAGE_DIR / "STREAMS.html"


def test_page_writes_the_page_after_the_view_and_refreshes_its_own(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, page = page_repo(tmp_path)
    assert repo.main("--no-fetch") == 0
    assert not page.parent.exists()
    for _ in range(2):
        assert repo.main("--no-fetch", "--page") == 0
        assert capsys.readouterr().out.startswith(
            "Work streams, from origin/main and 0 pushed branches (not fetched)\n"
        )
        text = page.read_text(encoding="utf-8")
        assert text.startswith(rs.PAGE_HEADER + "\n")
        assert "2026-12-01-a" in text
    assert sorted(p.name for p in page.parent.iterdir()) == ["STREAMS.html"]


@pytest.mark.parametrize("kind", ["file", "folder"])
def test_a_file_or_folder_there_that_is_no_generated_page_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    repo, page = page_repo(tmp_path)
    page.parent.mkdir(parents=True)
    if kind == "file":
        page.write_bytes(b"mine\n")
    else:
        page.mkdir()
    assert repo.main("--no-fetch", "--page") == 1
    said = capsys.readouterr()
    assert said.out.startswith("Work streams, from origin/main")
    assert said.err == f"streams: cannot write {page}: it exists and is not a generated page\n"
    if kind == "file":
        assert page.read_bytes() == b"mine\n"
    else:
        assert list(page.iterdir()) == []
    assert sorted(p.name for p in page.parent.iterdir()) == ["STREAMS.html"]


def test_a_failed_replace_is_exit_1_with_no_partial_or_temporary_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, page = page_repo(tmp_path)
    page.parent.mkdir(parents=True)
    page.write_text(rs.PAGE_HEADER + "\nold\n", encoding="utf-8")  # a generated page: replaced, so os.replace

    def refuse(source: object, target: object) -> None:
        raise OSError("refused")

    monkeypatch.setattr(os, "replace", refuse)
    assert repo.main("--no-fetch", "--page") == 1
    said = capsys.readouterr()
    assert said.out.startswith("Work streams, from origin/main")
    assert said.err == f"streams: cannot write {page}: OSError: refused\n"
    assert sorted(p.name for p in page.parent.iterdir()) == ["STREAMS.html"]
    assert page.read_text(encoding="utf-8") == rs.PAGE_HEADER + "\nold\n"


@pytest.mark.parametrize("target", ["dangling", "a generated page"])
def test_a_link_at_the_path_is_replaced_never_written_through(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], target: str
) -> None:
    repo, page = page_repo(tmp_path)
    page.parent.mkdir(parents=True)
    elsewhere = tmp_path / "elsewhere.html"
    if target != "dangling":
        elsewhere.write_text(rs.PAGE_HEADER + "\nold\n", encoding="utf-8")
    try:
        page.symlink_to(elsewhere)
    except OSError as e:
        pytest.skip(f"no symbolic link can be made here: {e}")
    assert repo.main("--no-fetch", "--page") == 0
    assert not page.is_symlink()
    assert page.read_text(encoding="utf-8").startswith(rs.PAGE_HEADER + "\n")
    if target == "dangling":
        assert not elsewhere.exists()
    else:
        assert elsewhere.read_text(encoding="utf-8") == rs.PAGE_HEADER + "\nold\n"


def test_the_brief_writes_no_page_and_page_with_brief_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, page = page_repo(tmp_path)
    assert repo.main("--no-fetch", "--brief", "--me", "dev-one") == 0
    assert not page.parent.exists()
    with pytest.raises(SystemExit) as raised:
        repo.main("--no-fetch", "--brief", "--me", "dev-one", "--page")
    assert raised.value.code == 2
    assert not page.parent.exists()


def test_page_with_no_stream_says_so(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo, page = page_repo(tmp_path, {})
    assert repo.main("--no-fetch", "--page") == 0
    parts = PageParts(page.read_text(encoding="utf-8"))
    assert ("p", rs.NO_STREAM) in parts.blocks
    assert parts.rows == []


def test_page_path_follows_the_board_page() -> None:
    assert rs.page_path(fc.DocsConfig()) == "Docs/plan/STREAMS.html"
    assert rs.page_path(fc.DocsConfig(board="Docs/tracker/board.md")) == "Docs/tracker/STREAMS.html"


# -------------------------------------------------------------------------
# names git takes and a line of git's output cannot (the review's findings 1 and 2)
RECORD_HEAD = b"\x01" + b"a" * 40 + b"\x00100\x00"


def test_the_log_parser_takes_a_path_holding_the_record_mark() -> None:
    out = RECORD_HEAD + b"\nDocs/plan/board/x\x01y.md\x00Docs/plan/board/2026-12-01-a.md\x00"
    out += b"\x01" + b"b" * 40 + b"\x0090\x00\nDocs/plan/board/2026-12-01-a.md\x00"
    assert rs._paths_and_times(out) == {
        "Docs/plan/board/x\x01y.md": ("a" * 40, 100),
        "Docs/plan/board/2026-12-01-a.md": ("a" * 40, 100),
    }


@pytest.mark.parametrize(
    "out",
    [
        b"\x01nothex\x00100\x00\nDocs/plan/board/x.md\x00",
        b"\x01" + b"a" * 40 + b"\x00soon\x00\nDocs/plan/board/x.md\x00",
        b"Docs/plan/board/x.md\x00",
    ],
    ids=["a commit that is no hash", "a time that is no number", "a name before any record"],
)
def test_the_log_parser_refuses_a_record_it_cannot_explain(out: bytes) -> None:
    with pytest.raises(cd.BaseError, match="git log answered a record it does not explain"):
        rs._paths_and_times(out)


def test_real_git_a_path_holding_the_record_mark_on_the_default_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    origin = Origin(tmp_path)
    origin.commit({"2026-12-01-a.md": a_ticket()}, 1_000)
    origin.commit_raw("notes\x01x.txt", b"x\n", 2_000)
    origin.push("main")
    view = view_from_git(monkeypatch, capsys, origin.clone(checkout=False))
    assert "In progress 2026-12-01-a feat/a, pushed" in rows(view)


def test_real_git_a_path_holding_the_record_mark_on_a_branch_keeps_the_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    origin = Origin(tmp_path)
    origin.commit({"2026-12-01-a.md": a_ticket()}, 1_000)
    origin.push("main")
    origin.run("checkout", "-q", "-b", "feat/x")
    origin.commit({"2026-12-01-a.md": a_ticket("In review")}, 2_000)
    origin.commit_raw("notes\x01x.txt", b"x\n", 3_000)
    origin.run("checkout", "-q", "main")
    origin.push("feat/x")
    view = view_from_git(monkeypatch, capsys, origin.clone())
    assert "In review 2026-12-01-a feat/a, pushed" in rows(view)
    assert "could not be read" not in view


def test_real_git_a_branch_ticket_whose_path_holds_a_line_feed_is_left_out_with_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # framework.toml refuses a board directory holding a control character and a ticket's name cannot hold one, so
    # only a caller of read_git can ask for such a board: the warning is its defence, read here over real git.
    board = "the\nboard"
    origin = Origin(tmp_path, board=board)
    (origin.work / "README.md").write_text("# x\n", encoding="utf-8")
    origin.run("add", "README.md")
    origin.run("commit", "-q", "-m", "a start", when=1_000)
    origin.push("main")
    origin.run("checkout", "-q", "-b", "feat/x")
    origin.commit_raw("2026-12-01-a.md", a_ticket().encode(), 2_000)
    origin.run("checkout", "-q", "main")
    origin.push("feat/x")
    git_upstream.isolate(monkeypatch)
    reading = rs.read_git(rs.run, origin.clone(), board, fetch=False)
    assert reading.warnings == ("feat/x: the\nboard/2026-12-01-a.md cannot be read in one batch line; left out",)
    assert reading.blobs == ()


# -------------------------------------------------------------------------
# step 8 failing (the review's finding 3; the coordinator's decision: exit 1)
@pytest.mark.parametrize(
    "answer",
    [(128, b"", b"fatal: bad object\n"), TimeoutError("git did not answer in 60 s")],
    ids=["exit 128", "a timeout"],
)
def test_an_ancestry_question_that_fails_is_exit_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], answer: tuple[int, bytes, bytes] | BaseException
) -> None:
    repo = Repo(
        tmp_path,
        {"2026-12-01-a.md": (a_ticket(), 100)},
        [
            ("feat/a", "1" * 40, {"2026-12-01-a.md": (a_ticket("In review"), 200)}),
            ("fix/b", "2" * 40, {"2026-12-01-a.md": (a_ticket("In review"), 150)}),
        ],
    )
    for a, b in (("1" * 40, "2" * 40), ("2" * 40, "1" * 40)):
        repo.answers[git_argv(tmp_path, "merge-base", "--is-ancestor", a, b)] = answer
    assert repo.main("--no-fetch") == 1
    said = capsys.readouterr()
    assert said.out == ""
    assert said.err.startswith("streams: cannot run: git merge-base"), said.err


# -------------------------------------------------------------------------
# a file made between the look and the write (the review's finding 4)
def test_a_file_made_after_the_look_is_refused_never_overwritten(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, page = page_repo(tmp_path)
    real = tempfile.mkstemp

    def theirs_first(*args: object, **kwargs: object) -> tuple[int, str]:
        page.write_bytes(b"theirs\n")  # another program writes the path after the look, before the move
        return real(*args, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(tempfile, "mkstemp", theirs_first)
    assert repo.main("--no-fetch", "--page") == 1
    said = capsys.readouterr()
    assert said.out.startswith("Work streams, from origin/main")
    assert said.err == f"streams: cannot write {page}: it exists and is not a generated page\n"
    assert page.read_bytes() == b"theirs\n"
    assert sorted(p.name for p in page.parent.iterdir()) == ["STREAMS.html"]


def test_a_failed_first_write_leaves_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, page = page_repo(tmp_path)

    def refuse(source: object, target: object) -> None:
        raise OSError("refused")

    monkeypatch.setattr(os, "link", refuse)
    assert repo.main("--no-fetch", "--page") == 1
    assert capsys.readouterr().err == f"streams: cannot write {page}: OSError: refused\n"
    assert list(page.parent.iterdir()) == []


# -------------------------------------------------------------------------
# what the tool reads of the docs check and the board page (the review's finding 5)
def test_the_tool_reaches_no_private_name_of_another_module() -> None:
    source = Path(rs.__file__).read_text(encoding="utf-8")
    assert re.findall(r"\b(?:cd|rb|fc|ts)\._[A-Za-z]\w*", source) == []


def test_a_header_lines_links_resolve_from_the_ticket() -> None:
    text = "# A\n\n**Depends on:** see the header\n\n[the c]: sub/c.md\n"
    links, undefined = cd.header_line_links(
        "Docs/plan/board/2026-12-01-a.md",
        "[b](2026-12-02-b.md), [c][the c], [d][none], [x](https://example.org/x)",
        text,
    )
    assert links == [
        ("2026-12-02-b.md", "Docs/plan/board/2026-12-02-b.md"),
        ("https://example.org/x", None),
        ("sub/c.md", "Docs/plan/board/sub/c.md"),
    ]
    assert undefined == ["none"]


# -------------------------------------------------------------------------
# error paths the review found untested (finding 6)
def test_a_framework_toml_that_cannot_be_read_is_exit_1_and_no_git_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "framework.toml").write_text("", encoding="utf-8")

    def refuse(path: Path) -> object:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(rs.fc, "load_framework", refuse)
    fake = FakeRun({})
    assert rs.main(["--root", str(tmp_path), "--no-fetch"], run=fake, now=lambda: MOCK_CLOCK) == 1
    assert fake.calls == []
    assert capsys.readouterr().err == (
        f"streams: cannot run: cannot read {tmp_path / 'framework.toml'} (PermissionError: [Errno 13] Permission"
        " denied)\n"
    )


def test_a_journal_folder_that_cannot_be_listed_at_all_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / JOURNAL).mkdir(parents=True)
    real = os.listdir

    def refuse(path: object) -> list[str]:
        if str(path).replace("\\", "/").endswith(JOURNAL):
            raise PermissionError(13, "Permission denied")
        return real(path)  # type: ignore[arg-type]

    monkeypatch.setattr(rs.os, "listdir", refuse)
    with pytest.raises(rs.StreamsError, match="cannot list Docs/journal "):
        rs.journal_sessions(tmp_path, JOURNAL)


def month_link(tmp_path: Path, month: str, target: Path) -> None:
    """A month folder that is a symbolic link to ``target``, or the test skipped where no link can be made."""
    (tmp_path / JOURNAL).mkdir(parents=True, exist_ok=True)
    try:
        (tmp_path / JOURNAL / month).symlink_to(target, target_is_directory=True)
    except OSError as e:
        pytest.skip(f"no symbolic link can be made here (Windows needs developer mode or the privilege): {e}")


def test_a_month_folder_that_is_a_link_to_nothing_is_an_error(tmp_path: Path) -> None:
    write(tmp_path / JOURNAL / "2026-12" / "2026-12-12-dev-one-0900.md")
    month_link(tmp_path, "2026-11", tmp_path / "nowhere")
    with pytest.raises(rs.StreamsError, match="cannot list Docs/journal/2026-11"):
        rs.journal_sessions(tmp_path, JOURNAL)


def test_a_month_folder_that_is_a_link_to_itself_is_an_error(tmp_path: Path) -> None:
    write(tmp_path / JOURNAL / "2026-12" / "2026-12-12-dev-one-0900.md")
    month_link(tmp_path, "2026-11", tmp_path / JOURNAL / "2026-11")
    with pytest.raises(rs.StreamsError, match="cannot list Docs/journal/2026-11"):
        rs.journal_sessions(tmp_path, JOURNAL)


def test_a_month_folder_that_is_a_link_to_a_folder_is_read(tmp_path: Path) -> None:
    write(tmp_path / "elsewhere" / "2026-11-30-dev-one-0900.md")
    month_link(tmp_path, "2026-11", tmp_path / "elsewhere")
    assert rs.journal_sessions(tmp_path, JOURNAL) == ["Docs/journal/2026-11/2026-11-30-dev-one-0900.md"]


@pytest.mark.parametrize(
    "out",
    [b"100644 blob " + b"a" * 40 + b"\x00", b"100644 " + b"a" * 40 + b"\tDocs/plan/board/x.md\x00"],
    ids=["no tab", "two fields"],
)
def test_the_tree_parser_refuses_an_entry_it_cannot_explain(out: bytes) -> None:
    with pytest.raises(cd.BaseError, match="git ls-tree answered an entry it does not explain"):
        rs._tree(out)


# -------------------------------------------------------------------------
# the page's lane heading (the review's finding 7)
def test_the_pages_lane_heading_is_cut_as_the_views() -> None:
    page = rs.render_page(
        [rs.Stream("dev-one", "x" * 200, ())],
        [],
        default="origin/main",
        branches=0,
        fetch=rs.NOT_FETCHED,
        now=MOCK_CLOCK,
        page_dir=PAGE_DIR,
        stalled_days=2,
    )
    cut = "x" * (rs.VALUE_MAX - 3) + "..."
    assert ("h2", f"@dev-one (lane: {cut})") in PageParts(page).blocks


# -------------------------------------------------------------------------
# lanes on tickets: one stream a lane without case, and the brief's --lane
CORE = ts.with_core_lane(ts.TicketSchema(), [fc.Person("dev-one", "Dev", "owner", lanes=("builder",))])


def test_a_lane_names_one_stream_without_case_shown_as_first_spelled() -> None:
    streams, _ = streams_of(
        blob("2026-12-01-a.md", ticket_text(section="next", state="Ready", lines="**Role:** Builder\n")),
        blob("2026-12-02-b.md", ticket_text(section="next", state="Ready", lines="**Role:** builder\n")),
        schema=LANES,
    )
    assert shape(streams) == [("dev-one", "Builder", [("Ready", "2026-12-01-a"), ("Ready", "2026-12-02-b")])]


def test_the_templates_lane_field_places_a_ticket_in_its_lanes_stream() -> None:
    assert CORE.lane_field is ts.CORE_LANE_FIELD
    streams, _ = streams_of(
        blob("2026-12-01-a.md", ticket_text(section="next", state="Ready", lines="**Lane:** builder\n")),
        schema=CORE,
    )
    assert shape(streams) == [("dev-one", "builder", [("Ready", "2026-12-01-a")])]


def test_a_lane_stream_from_a_tickets_lane_line_with_no_agent_module_over_real_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    origin = Origin(tmp_path)
    laned = ticket_text(state="In progress", lines="**Lane:** builder\n", body=stopped_body())
    origin.commit({"2026-12-01-a.md": laned}, 1_000)
    origin.push("main")
    clone = origin.clone()
    roster = '[[people]]\nlogin = "dev-one"\nname = "Dev"\nrole = "owner"\nlanes = ["builder"]\n'
    (clone / "framework.toml").write_text(FRAMEWORK.format(extra=roster), encoding="utf-8")
    view = view_from_git(monkeypatch, capsys, clone)
    assert "@dev-one (lane: builder)" in view.split("\n")


def _two_streams(changed: int) -> list[rs.Stream]:
    """dev-one's bare stream and its builder stream, one ticket each, changed at ``changed``."""
    copies, _ = rs.choose_copies(
        [
            blob("2026-12-01-bare.md", ticket_text(section="next", state="Ready"), time=changed),
            blob(
                "2026-12-02-laned.md",
                ticket_text(section="next", state="Ready", lines="**Lane:** builder\n"),
                time=changed,
            ),
        ],
        BOARD,
        CORE,
        never,
    )
    return rs.build_streams(copies, BOARD, CORE)[0]


def _brief_of(streams: list[rs.Stream], lanes: dict[str, str | None], lane: str | None, *sessions: str) -> str:
    return rs.render_brief(
        streams,
        me="dev-one",
        sessions=sessions,
        session=None,
        now=START,
        stalled_days=fc.DEFAULT_STALLED_DAYS,
        lanes=lanes,
        lane=lane,
    )


def test_with_a_lane_its_stream_is_own_and_the_bare_login_is_others() -> None:
    streams = _two_streams(at(NINE, 60))
    with_lane = _brief_of(streams, {}, "builder")
    assert "  changed  @dev-one  2026-12-01-bare  Ready" in with_lane.split("\n")
    assert "2026-12-02-laned" not in with_lane
    without = _brief_of(streams, {}, None)
    assert "  changed  @dev-one (lane: builder)  2026-12-02-laned  Ready" in without.split("\n")
    assert "2026-12-01-bare" not in without


def test_a_lane_spelled_otherwise_on_its_tickets_is_still_the_own_stream() -> None:
    laned = blob(
        "2026-12-02-laned.md",
        ticket_text(section="next", state="Ready", lines="**Lane:** Builder\n"),
        time=at(NINE, 60),
    )
    copies, _ = rs.choose_copies([laned], BOARD, CORE, never)
    streams = rs.build_streams(copies, BOARD, CORE)[0]
    assert [s.lane for s in streams] == ["Builder"] and _brief_of(streams, {}, "builder") == ""


def test_since_is_the_newest_session_file_of_the_lane_asked_for() -> None:
    laned, bare = session("dev-one", "2026-12-12", "0900"), session("dev-one", "2026-12-12", "1200")
    theirs = blob(
        "2026-12-03-theirs.md", ticket_text(section="next", owner="@dev-two", state="Ready"), time=at(NINE, 60)
    )
    copies, _ = rs.choose_copies([theirs], BOARD, CORE, never)
    streams = rs.build_streams(copies, BOARD, CORE)[0]
    lanes = {laned: "builder", bare: None}
    with_lane = _brief_of(streams, lanes, "builder", laned, bare)
    assert with_lane.startswith("Work streams: 1 changed since your session of 2026-12-12 09:00 UTC")
    assert _brief_of(streams, lanes, None, laned, bare) == ""  # since the bare 12:00 file: nothing changed after it


def _lane_file(root: Path, rel: str, *lanes: str) -> None:
    write(root / rel, "# S\n\n**Status:** Living.\n" + "".join(f"**Lane:** {lane}\n" for lane in lanes))


def test_my_session_lanes_reads_each_of_my_files_first_lane_line(tmp_path: Path) -> None:
    root = tmp_path
    first, empty, odd, bare = (session("dev-one", "2026-12-12", hhmm) for hhmm in ("0800", "0900", "1000", "1100"))
    _lane_file(root, first, "Builder", "reviewer")
    _lane_file(root, empty, "")
    _lane_file(root, odd, "Main Lane")
    _lane_file(root, bare)
    assert rs.my_session_lanes(root, [first, empty, odd, bare], "Dev-One", None) == {
        first: "builder",
        empty: None,
        odd: "main lane",
        bare: None,
    }


def test_my_session_lanes_leaves_out_another_logins_files_the_session_file_and_a_file_gone(tmp_path: Path) -> None:
    mine, current, gone = (session("dev-one", "2026-12-12", hhmm) for hhmm in ("0800", "0900", "1000"))
    theirs = session("dev-two", "2026-12-12", "0800")
    _lane_file(tmp_path, mine, "builder")
    (tmp_path / current).mkdir(parents=True)  # unreadable, and never read: it is --session's
    (tmp_path / theirs).mkdir(parents=True)  # unreadable, and never read: another login's
    assert rs.my_session_lanes(tmp_path, [mine, current, gone, theirs], "dev-one", current) == {mine: "builder"}


@pytest.mark.parametrize("kind", ["directory", "not utf-8"])
def test_my_session_lanes_refuses_a_file_it_cannot_read(tmp_path: Path, kind: str) -> None:
    rel = session("dev-one", "2026-12-12", "0800")
    if kind == "directory":
        (tmp_path / rel).mkdir(parents=True)
    else:
        (tmp_path / rel).parent.mkdir(parents=True)
        (tmp_path / rel).write_bytes(b"\xff\xfe not utf-8")
    with pytest.raises(rs.StreamsError, match=f"^cannot read {re.escape(rel)} \\("):
        rs.my_session_lanes(tmp_path, [rel], "dev-one", None)


def test_my_session_lanes_refuses_a_session_file_that_is_a_link_to_nothing(tmp_path: Path) -> None:
    rel = session("dev-one", "2026-12-12", "0800")
    (tmp_path / rel).parent.mkdir(parents=True)
    try:
        (tmp_path / rel).symlink_to(tmp_path / "nowhere.md")
    except OSError as e:
        pytest.skip(f"no symbolic link can be made here (Windows needs developer mode or the privilege): {e}")
    with pytest.raises(rs.StreamsError, match=f"^cannot read {re.escape(rel)} \\(a link to nothing: "):
        rs.my_session_lanes(tmp_path, [rel], "dev-one", None)


def test_my_session_lanes_logs_how_many_files_it_read(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    mine, theirs = session("dev-one", "2026-12-12", "0800"), session("dev-two", "2026-12-12", "0800")
    _lane_file(tmp_path, mine, "builder")
    with caplog.at_level(logging.INFO, logger=rs._LOGGER.name):
        rs.my_session_lanes(tmp_path, [mine, theirs], "dev-one", None)
    assert "read the Lane line of 1 session file(s) of dev-one" in caplog.text


def _laned_repo(tmp_path: Path) -> Repo:
    bare = ticket_text(section="next", state="Ready")
    laned = ticket_text(section="next", state="Ready", lines="**Lane:** builder\n")
    roster = '[[people]]\nlogin = "dev-one"\nname = "Dev"\nrole = "owner"\nlanes = ["builder"]\n'
    (tmp_path / "framework.toml").write_text(FRAMEWORK.format(extra=roster), encoding="utf-8")
    return Repo(tmp_path, {"2026-12-01-bare.md": (bare, at(NINE, 60)), "2026-12-02-laned.md": (laned, at(NINE, 60))})


def test_the_brief_with_lane_from_the_command_reads_it_without_case(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _laned_repo(tmp_path)
    assert repo.main("--no-fetch", "--brief", "--me", "dev-one", "--lane", "Builder") == 0
    out = capsys.readouterr().out
    assert "2026-12-01-bare" in out and "2026-12-02-laned" not in out
    assert repo.main("--no-fetch", "--brief", "--me", "dev-one") == 0
    out = capsys.readouterr().out
    assert "2026-12-02-laned" in out and "2026-12-01-bare" not in out


def test_lane_without_brief_is_exit_2(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        rs.main(["--lane", "builder"], run=FakeRun({}))
    assert raised.value.code == 2 and "--me, --lane and --session go with --brief" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("value", "said"),
    [
        ("none", "streams: --lane none means the bare login: leave --lane out"),
        ("None", "streams: --lane none means the bare login: leave --lane out"),
        ("con", "streams: --lane names 'con', which is not a lane's name"),
        ("", "streams: --lane names '', which is not a lane's name"),
    ],
)
def test_lane_none_or_not_a_lanes_name_is_exit_2_and_nothing_else(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], value: str, said: str
) -> None:
    fake = FakeRun({})
    argv = ["--root", str(tmp_path), "--brief", "--me", "dev-one", "--lane", value]
    assert rs.main(argv, run=fake, now=lambda: MOCK_CLOCK) == 2
    assert fake.calls == []
    assert capsys.readouterr() == ("", said + "\n")


def test_a_session_file_the_brief_cannot_read_is_exit_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _laned_repo(tmp_path)
    rel = session("dev-one", "2026-12-12", "0900")
    (tmp_path / rel).mkdir(parents=True)
    assert repo.main("--no-fetch", "--brief", "--me", "dev-one") == 1
    assert capsys.readouterr().err.startswith(f"streams: cannot run: cannot read {rel} (")


def test_a_session_file_gone_since_it_was_listed_is_left_out_of_the_brief(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _laned_repo(tmp_path)
    gone = session("dev-one", "2026-12-12", "0900")
    monkeypatch.setattr(rs, "journal_sessions", lambda root, journal_dir: [gone])
    assert repo.main("--no-fetch", "--brief", "--me", "dev-one") == 0
    assert "(no earlier session of yours to compare with)" in capsys.readouterr().out
