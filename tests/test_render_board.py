"""
Framework: tests for tools/render_board.py, the board page renderer for a board in directory form.
Package: tests/test_render_board

The page is derived and git-ignored, so the tests prove what it is made of (the five sections in order, open tickets
before done ones and newest first, the view by owner, the unreadable tickets), that a link resolves from the page as it
did from the ticket, that a failure never leaves half a page, and that the docs check neither needs the page nor trips
on it.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check_docs as cd  # noqa: E402
import render_board as rb  # noqa: E402
from pins import proven  # noqa: E402

# Every input of these tests is a managed file and they read nothing a repository wrote: where the lock says
# those files are the release's, the release has run them (Docs/standards/testing.md).
pytestmark = proven("tests/test_render_board.py")

TOOL = ROOT / "tools" / "render_board.py"
BOARD_DIR = "Docs/plan/board"
PAGE = "Docs/plan/BOARD.md"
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


def ticket(section: str, title: str, owner: str = "@ada", state: str = "Open", extra: str = "", body: str = "") -> str:
    return f"# {title}\n\n**Section:** {section}\n**Owner:** {owner}\n**State:** {state}\n{extra}\n{body}"


ICEBOX = "**Cost:** 2 d\n**Verdict:** Good\n**Raised:** [said](../../README.md)\n"


def tickets() -> dict[str, str]:
    """A board with every section, an owner in two cases, a done ticket and an Icebox ticket."""
    return {
        f"{BOARD_DIR}/2026-10-01-first-gate.md": ticket("gate", "G1", "none", "Open", "**Decider:** @ada\n"),
        f"{BOARD_DIR}/2026-10-02-build-it.md": ticket(
            "now", "Build it", "@ada", "Started, see [the design](../../design/x.md)"
        ),
        f"{BOARD_DIR}/2026-10-06-newer.md": ticket("now", "Newer", "@Bo-B", "Open"),
        f"{BOARD_DIR}/2026-10-03-then-this.md": ticket("next", "Then this", "@bo-b", "Ready: queued"),
        f"{BOARD_DIR}/2026-10-04-stuck.md": ticket("blocked", "Stuck", "@ada", "Blocked: waiting on G1"),
        f"{BOARD_DIR}/2026-10-05-an-idea.md": ticket("icebox", "An idea", "none", "Draft: iceboxed", ICEBOX),
        f"{BOARD_DIR}/2026-09-30-done-thing.md": ticket("now", "Done thing", "@ada", "Landed 2026-10-01 as #12"),
    }


def checked_corpus() -> dict[str, str]:
    """``corpus()`` with a status opening each *Now* ticket's ``State``: the docs check fails a free-text one (0.18.0),
    and ``corpus()`` keeps two, which the page shows under *No status*."""
    files = corpus()
    for name in ("2026-10-02-build-it", "2026-10-06-newer"):
        rel = f"{BOARD_DIR}/{name}.md"
        files[rel] = files[rel].replace("**State:** ", "**State:** In progress: ", 1)
    return files


def corpus() -> dict[str, str]:
    """A corpus in directory form, with the page absent; the docs check passes ``checked_corpus()``, not this, whose two
    *Now* tickets open with free text so the page has a *No status* column."""
    return {
        "README.md": "# Project\n\nSee [the docs](Docs/README.md).\n",
        "Docs/README.md": (
            "# Map\n\n**Status:** Living.\n\n[handoff](handoffs/CURRENT.md) [board](plan/BOARD.md) "
            "[journal](journal/README.md) [decisions](decisions/README.md) [design](design/x.md)\n"
        ),
        "Docs/handoffs/CURRENT.md": (
            "# Handoff\n\n**Status:** Living.\n**Last updated:** 2026-10-11: day 0.\n\nState.\n"
        ),
        "Docs/journal/README.md": (
            "# Journal\n\n**Status:** Living.\n\n| 2026-10-11 | [S](2026-10-11-session-01.md) | x |\n"
        ),
        "Docs/journal/2026-10-11-session-01.md": "# Session 01\n\nWork.\n",
        "Docs/decisions/README.md": "# Decisions\n\n| ADR | Title |\n| --- | --- |\n",
        "Docs/design/x.md": (
            "# A design\n\n**Status:** Accepted.\n"
            "**Board:** [`2026-10-02-build-it`](../plan/board/2026-10-02-build-it.md)\n\n"
            "Text.\n\n## Terms introduced\n\nNone.\n"
        ),
        **tickets(),
    }


def make_repo(tmp: Path, files: dict[str, str], *, extra: str = "") -> Path:
    for rel, text in {**files, "framework.toml": FRAMEWORK.format(extra=extra)}.items():
        path = tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return tmp


def render_in(tmp: Path, *args: str) -> tuple[int, str]:
    code = rb.main([*args], root=tmp)
    page = tmp / PAGE
    return code, page.read_text(encoding="utf-8") if page.exists() else ""


# --------------------------------------------------------------------------- the page
def test_the_page_has_the_five_sections_in_order_with_tables_and_none_where_empty(tmp_path: Path) -> None:
    files = corpus()
    del files[f"{BOARD_DIR}/2026-10-03-then-this.md"]
    code, text = render_in(make_repo(tmp_path, files))
    assert code == 0 and text.startswith(cd.BOARD_HEADER + "\n")
    positions = [text.index(h) for h in ("## Gates", "## Now", "## Next", "## Blocked", "## Icebox", "## By owner")]
    assert positions == sorted(positions)
    next_section = text.split("## Next", 1)[1].split("## Blocked", 1)[0]
    assert "None." in next_section and "| Ticket |" not in next_section
    assert "| G1 | @ada | Open |" not in text and "| [G1](board/2026-10-01-first-gate.md) | @ada | Open |" in text


def test_open_tickets_come_first_newest_first_and_done_tickets_are_struck_after_them(tmp_path: Path) -> None:
    _, text = render_in(make_repo(tmp_path, corpus()))
    now = text.split("## Now", 1)[1].split("## Next", 1)[0]
    newer, build, done = (now.index(s) for s in ("[Newer]", "[Build it]", "~~[Done thing]"))
    assert newer < build < done
    assert "~~[Done thing](board/2026-09-30-done-thing.md)~~ | @ada | Landed 2026-10-01 as #12" in now


def test_a_done_ticket_newer_than_every_open_ticket_still_comes_after_them(tmp_path: Path) -> None:
    files = corpus()
    files[f"{BOARD_DIR}/2026-10-09-landed-late.md"] = ticket("now", "Landed late", "@ada", "Landed 2026-10-09 as #13")
    _, text = render_in(make_repo(tmp_path, files))
    now = text.split("## Now", 1)[1].split("## Next", 1)[0]
    newer, build, late, done = (now.index(s) for s in ("[Newer]", "[Build it]", "~~[Landed late]", "~~[Done thing]"))
    assert newer < build < late < done  # open tickets first, then the done tickets, each group newest first


def test_the_icebox_table_carries_cost_and_verdict_and_the_owner_none(tmp_path: Path) -> None:
    _, text = render_in(make_repo(tmp_path, corpus()))
    icebox = text.split("## Icebox", 1)[1].split("## By owner", 1)[0]
    assert "| Idea | Owner | Cost | Verdict | State |" in icebox
    assert "| [An idea](board/2026-10-05-an-idea.md) | none | 2 d | Good | Draft: iceboxed |" in icebox


def test_by_owner_lists_each_logins_open_tickets_ignoring_case_without_the_icebox_or_done_ones(tmp_path: Path) -> None:
    _, text = render_in(make_repo(tmp_path, corpus()))
    view = text.split("## By owner", 1)[1]
    assert view.index("### @ada") < view.index("### @Bo-B")
    assert view.count("### @") == 2  # @Bo-B and @bo-b are one owner
    bo = view.split("### @Bo-B", 1)[1]
    assert "Now: [Newer]" in bo and "Next: [Then this]" in bo and bo.index("Now:") < bo.index("Next:")
    assert "Done thing" not in view and "An idea" not in view and "[G1]" not in view  # done, Icebox, gate tickets


def test_a_gate_without_a_decider_renders_the_owner_as_its_decider(tmp_path: Path) -> None:
    files = corpus()
    files[f"{BOARD_DIR}/2026-10-01-first-gate.md"] = ticket("gate", "G1", "none", "Open")
    _, text = render_in(make_repo(tmp_path, files))
    assert "| [G1](board/2026-10-01-first-gate.md) | the owner | Open |" in text


def test_an_icebox_ticket_with_an_owner_stays_out_of_the_by_owner_view(tmp_path: Path) -> None:
    """The view is each person's work, and an Icebox ticket is not work: it is excluded by section, not by its owner."""
    files = corpus()
    files[f"{BOARD_DIR}/2026-10-05-an-idea.md"] = ticket("icebox", "An idea", "@ada", "Iceboxed", ICEBOX)
    _, text = render_in(make_repo(tmp_path, files))
    view = text.split("## By owner", 1)[1]
    assert "An idea" not in view and "An idea" in text.split("## Icebox", 1)[1].split("## By owner", 1)[0]


def test_a_link_in_a_rendered_field_is_rebased_so_it_resolves_from_the_page_too(tmp_path: Path) -> None:
    root = make_repo(tmp_path, corpus())
    _, text = render_in(root)
    assert "[the design](../design/x.md)" in text and "../../design/x.md" not in text
    assert (root / "Docs/plan" / "../design/x.md").resolve() == (root / "Docs/design/x.md").resolve()
    assert rb.rebase_links("[a](https://x.example/p) [b](#here) [c](/root.md)", BOARD_DIR, "Docs/plan") == (
        "[a](https://x.example/p) [b](#here) [c](/root.md)"
    )
    assert rb.rebase_links("[d](../../a.md#frag)", BOARD_DIR, "Docs/plan") == "[d](../a.md#frag)"


def test_a_ticket_that_fails_the_rules_is_in_the_warnings_block_and_the_run_exits_one(tmp_path: Path, capsys) -> None:
    files = corpus()
    files[f"{BOARD_DIR}/2026-10-07-bad.md"] = "# Bad\n\n**Section:** now\n**State:** Open\n"
    code, text = render_in(make_repo(tmp_path, files))
    assert code == 1 and "## Warnings" in text and "2026-10-07-bad.md" in text and "Owner" in text
    assert "[board] Docs/plan/board/2026-10-07-bad.md" in capsys.readouterr().out
    assert "[Bad]" not in text  # listed by its file, never in a section
    assert text.index("## Warnings") < text.index("## Waiting on you") < text.index("## Gates")  # seen first


def test_a_ticket_with_its_own_conflict_marker_size_is_rendered_not_warned(tmp_path: Path) -> None:
    """The page reads a ticket at the size git's attributes give it, as the docs check does (#581)."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    files = corpus()
    conflict = f"{'<' * 7} HEAD\nours\n{'=' * 7}\ntheirs\n{'>' * 7} fix/other\n"
    files[f"{BOARD_DIR}/2026-10-06-newer.md"] = ticket("now", "Newer", "@Bo-B", "Open", body=conflict)
    files[".gitattributes"] = f"{BOARD_DIR}/2026-10-06-newer.md conflict-marker-size=32\n"
    root = make_repo(tmp_path, files)
    subprocess.run(["git", "-C", str(root), "init", "-q", "-b", "main"], check=True, capture_output=True)
    code, text = render_in(root)
    assert code == 0 and "[Newer]" in text


def test_a_ticket_with_a_conflict_marker_is_in_the_warnings_block_naming_the_line(tmp_path: Path) -> None:
    """A merge left unfinished in a ticket (#581): the page names the file and the line, and does not render it."""
    files = corpus()
    conflict = f"{'<' * 7} HEAD\nours\n{'=' * 7}\ntheirs\n{'>' * 7} fix/other\n"
    files[f"{BOARD_DIR}/2026-10-06-newer.md"] = ticket("now", "Newer", "@Bo-B", "Open", body=conflict)
    code, text = render_in(make_repo(tmp_path, files))
    warnings = text.split("## Warnings", 1)[1].split("## Waiting on you", 1)[0]
    assert code == 1 and "2026-10-06-newer.md" in warnings
    assert "a conflict marker at line 7" in warnings and "line 9" in warnings and "line 11" in warnings
    assert "[Newer]" not in text


def test_the_page_is_the_same_text_every_time(tmp_path: Path) -> None:
    root = make_repo(tmp_path, corpus())
    _, first = render_in(root)
    _, second = render_in(root)
    assert first == second


def test_a_field_with_pipes_and_control_characters_cannot_break_the_table(tmp_path: Path) -> None:
    files = corpus()
    files[f"{BOARD_DIR}/2026-10-06-newer.md"] = ticket("now", "A | title", "@ada", "Open and | more")
    _, text = render_in(make_repo(tmp_path, files))
    assert "[A \\| title](board/2026-10-06-newer.md) | @ada | Open and \\| more |" in text


def test_print_writes_the_page_text_to_standard_output_and_no_file(tmp_path: Path, capsys) -> None:
    root = make_repo(tmp_path, corpus())
    code = rb.main(["--print"], root=root)
    assert code == 0 and not (root / PAGE).exists()
    assert capsys.readouterr().out.startswith(cd.BOARD_HEADER)


def test_the_board_directory_and_the_page_come_from_the_configuration(tmp_path: Path) -> None:
    files = {k.replace(BOARD_DIR, "Docs/tickets"): v for k, v in corpus().items()}
    extra = '[docs]\nboard_dir = "Docs/tickets"\nboard = "Docs/plan/VIEW.md"\n'
    root = make_repo(tmp_path, files, extra=extra)
    assert rb.main([], root=root) == 0
    text = (root / "Docs/plan/VIEW.md").read_text(encoding="utf-8")
    assert "[Build it](../tickets/2026-10-02-build-it.md)" in text


def test_a_hand_kept_page_beside_tickets_is_never_rendered_over(tmp_path: Path, capsys) -> None:
    """The two-trackers condition the docs check rejects: rendering first would destroy the page and its notes."""
    root = make_repo(tmp_path, corpus())
    hand_kept = (
        "# The Board\n\n**Status:** Living.\n\n## Now\n\n| Ticket | State |\n| --- | --- |\n| Not yet | Open |\n"
    )
    (root / PAGE).write_text(hand_kept, encoding="utf-8")
    assert rb.main([], root=root) == 2
    assert (root / PAGE).read_text(encoding="utf-8") == hand_kept
    assert "two trackers" in capsys.readouterr().err
    assert rb.main(["--print"], root=root) == 0  # printing writes nothing, so it is allowed
    (root / PAGE).write_text(cd.BOARD_HEADER + "\n\nold render\n", encoding="utf-8")
    assert rb.main([], root=root) == 0  # a rendered page is replaced
    assert "old render" not in (root / PAGE).read_text(encoding="utf-8")


def test_an_angle_bracket_destination_is_rebased_with_its_brackets_kept(tmp_path: Path) -> None:
    files = corpus()
    files[f"{BOARD_DIR}/2026-10-06-newer.md"] = ticket(
        "now", "Newer", "@ada", "See [d](<../../design/x.md>) and [u](<https://x.example/a b>)"
    )
    _, text = render_in(make_repo(tmp_path, files))
    assert "[d](<../design/x.md>)" in text and "[u](<https://x.example/a b>)" in text
    assert rb.rebase_links("[s](<../../a b.md#f> 'title')", BOARD_DIR, "Docs/plan") == "[s](<../a b.md#f> 'title')"


def test_a_hand_kept_board_has_nothing_to_render_and_exits_two(tmp_path: Path, capsys) -> None:
    files = {k: v for k, v in corpus().items() if not k.startswith(BOARD_DIR)}
    files[PAGE] = "# The Board\n\n**Status:** Living.\n\n## Gates\n\nNone.\n"
    (tmp_path / BOARD_DIR).mkdir(parents=True)
    assert rb.main([], root=make_repo(tmp_path, files)) == 2
    assert "hand-kept" in capsys.readouterr().err


def test_a_missing_board_directory_and_a_bad_root_exit_two(tmp_path: Path, capsys) -> None:
    files = {k: v for k, v in corpus().items() if not k.startswith(BOARD_DIR)}
    assert rb.main([], root=make_repo(tmp_path, files)) == 2
    err = capsys.readouterr().err
    # no board directory is the usual hand-kept board: the same message as an empty one, not a traceback's words
    assert "hand-kept" in err and "FileNotFoundError" not in err, err
    assert rb.main([], root=tmp_path / "nowhere") == 2


def test_a_board_directory_that_cannot_be_listed_is_unreadable_not_hand_kept(
    tmp_path: Path, capsys, monkeypatch
) -> None:
    """Missing is hand-kept; a directory that is there and cannot be read is an error that says so (ledger P-16)."""
    repo = make_repo(tmp_path, corpus())
    real_iterdir = Path.iterdir

    def refuse(self: Path):  # noqa: ANN202 - Path.iterdir's own shape
        if self.name == Path(BOARD_DIR).name:
            raise PermissionError(13, "Permission denied", str(self))
        return real_iterdir(self)

    monkeypatch.setattr(Path, "iterdir", refuse)
    assert rb.main([], root=repo) == 2
    err = capsys.readouterr().err
    assert "cannot list the board directory" in err and "PermissionError" in err and "hand-kept" not in err, err


def test_a_board_path_that_is_a_file_is_not_a_hand_kept_board(tmp_path: Path, capsys) -> None:
    files = {k: v for k, v in corpus().items() if not k.startswith(BOARD_DIR)}
    files[BOARD_DIR] = "a file where the board directory goes\n"
    assert rb.main([], root=make_repo(tmp_path, files)) == 2
    err = capsys.readouterr().err
    assert "cannot list the board directory" in err and "hand-kept" not in err, err


def test_a_ticket_file_that_cannot_be_read_is_a_warning_and_the_rest_of_the_board_renders(
    tmp_path: Path, capsys
) -> None:
    """The page renders past a bad file (the design's section 3); the docs check still fails on it."""
    root = make_repo(tmp_path, corpus())
    (root / BOARD_DIR / "2026-10-08-bytes.md").write_bytes(b"\xff\xfe not utf-8")
    code, text = render_in(root)
    assert code == 1
    warnings = text.split("## Warnings", 1)[1].split("## Waiting on you", 1)[0]
    assert "[2026-10-08-bytes.md](board/2026-10-08-bytes.md): cannot be read: UnicodeDecodeError" in warnings
    assert "[Build it](board/2026-10-02-build-it.md)" in text.split("## Now", 1)[1]  # the rest is there
    out = capsys.readouterr().out
    assert "[board] Docs/plan/board/2026-10-08-bytes.md: cannot be read" in out
    assert "board: wrote Docs/plan/BOARD.md" in out
    assert cd.main([str(root)]) == 1  # the docs check is still strict
    assert "Docs/plan/board/2026-10-08-bytes.md" in capsys.readouterr().out


def test_a_document_that_cannot_be_read_is_a_warning_that_the_artifacts_may_be_incomplete(
    tmp_path: Path, capsys
) -> None:
    """The docs check records an undecodable document instead of raising; the page says it may miss its ticket."""
    root = make_repo(tmp_path, corpus())
    (root / "Docs/design/y.md").write_bytes(b"# Y\n\n\xff\xfe not utf-8\n")
    code, text = render_in(root)
    assert code == 1
    warnings = text.split("## Warnings", 1)[1].split("## Waiting on you", 1)[0]
    assert "*Artifacts* may be missing a ticket's files: 1 document could not be read" in warnings
    assert "`Docs/design/y.md`" in warnings and "## Artifacts" in text
    assert "[board] Docs/design/y.md: cannot be read" in capsys.readouterr().out


def test_a_parents_folder_that_cannot_be_listed_is_a_warning_not_the_end_of_the_page(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    root = make_repo(tmp_path, {**corpus(), **family()})
    folder = root / FEATURE_DIR
    real = Path.iterdir

    def iterdir(self: Path):
        if self == folder:
            raise PermissionError(13, "Permission denied")
        return real(self)

    monkeypatch.setattr(Path, "iterdir", iterdir)
    code, text = render_in(root)
    assert code == 1
    warnings = text.split("## Warnings", 1)[1].split("## Waiting on you", 1)[0]
    assert "2026-10-07-the-feature" in warnings and "cannot be listed" in warnings
    assert "[The feature](board/2026-10-07-the-feature.md)" in text.split("## Now", 1)[1]


def test_a_page_that_cannot_be_written_exits_two_and_leaves_nothing_behind(tmp_path: Path, capsys) -> None:
    root = make_repo(tmp_path, corpus())
    (root / PAGE).mkdir()  # a directory where the page goes
    assert rb.main([], root=root) == 2
    assert "cannot write" in capsys.readouterr().err
    assert [p.name for p in (root / "Docs/plan").iterdir() if p.name.startswith("BOARD.md.")] == []


def test_the_command_line_exits_with_the_same_codes(tmp_path: Path) -> None:
    root = make_repo(tmp_path, corpus())
    done = subprocess.run([sys.executable, str(TOOL), "--root", str(root)], capture_output=True, text=True)
    assert done.returncode == 0 and "board: wrote Docs/plan/BOARD.md" in done.stdout
    bad = subprocess.run([sys.executable, str(TOOL), "--root", str(root / "nowhere")], capture_output=True, text=True)
    assert bad.returncode == 2


# --------------------------------------------------------------------------- the docs check and the page
def test_the_docs_check_passes_with_the_page_absent_rendered_and_hand_edited(tmp_path: Path) -> None:
    root = make_repo(tmp_path, checked_corpus())
    assert cd.run(cd.load_context(root)) == []  # absent: the links to it resolve anyway
    assert rb.main([], root=root) == 0
    assert cd.run(cd.load_context(root)) == []  # rendered: skipped
    page = root / PAGE
    page.write_text(page.read_text(encoding="utf-8") + "\n[broken](nowhere.md)\n", encoding="utf-8")
    assert cd.run(cd.load_context(root)) == []  # hand-edited but still the rendered page: skipped, never read
    page.write_text("# The Board\n\n**Status:** Living.\n\n## Gates\n\nNone.\n", encoding="utf-8")
    found = cd.run(cd.load_context(root))
    assert [f.check for f in found] == ["board"] and "two trackers" in found[0].detail


# --------------------------------------------------------------------------- each ticket's artifacts
BUILD = "2026-10-02-build-it"


def _board_line(prefix: str) -> str:
    return f"**Board:** [`{BUILD}`]({prefix}plan/board/{BUILD}.md)"


def test_each_ticket_lists_the_files_that_name_it_one_of_each_kind(tmp_path: Path) -> None:
    files = corpus()
    files["Docs/superpowers/specs/s.md"] = (
        f"# S\n\n**Status:** Accepted.\n{_board_line('../../')}\n\n## Terms introduced\n\nNone.\n"
    )
    files["Docs/superpowers/plans/p.md"] = (
        f"# P\n\n**Status:** Accepted.\n{_board_line('../../')}\n\n## Terms introduced\n\nNone.\n"
    )
    files["Docs/decisions/ADR-001-one.md"] = f"# ADR\n\n**Status:** Accepted.\n{_board_line('../')}\n\nText.\n"
    files["Docs/journal/2026-10-11-session-01.md"] = (
        f"# Session 01\n\n### Work\n**By:** @ada · **Agent:** none\n{_board_line('../')}\n\nWork.\n"
    )
    code, text = render_in(make_repo(tmp_path, files))
    assert code == 0
    section = text.split("## Artifacts", 1)[1]
    assert section.startswith("\n\n### [Build it](board/2026-10-02-build-it.md)\n")
    for rel in (
        "Docs/decisions/ADR-001-one.md",
        "Docs/design/x.md",
        "Docs/journal/2026-10-11-session-01.md",
        "Docs/superpowers/plans/p.md",
        "Docs/superpowers/specs/s.md",
    ):
        assert f"- [`{rel}`](../{Path(rel).relative_to('Docs').as_posix()})" in section, section
    listed = [line for line in section.splitlines() if line.startswith("- ")]
    assert listed == sorted(listed) and len(listed) == 5


def test_an_artifact_link_is_percent_encoded_and_still_resolves(tmp_path: Path, capsys) -> None:
    """A space in a file name breaks the link, and a ``#`` becomes a fragment."""
    files = corpus()
    files["Docs/superpowers/specs/my spec #1.md"] = (
        f"# S\n\n**Status:** Accepted.\n{_board_line('../../')}\n\n## Terms introduced\n\nNone.\n"
    )
    repo = make_repo(tmp_path, files)
    code, text = render_in(repo)
    assert code == 0
    assert "(../superpowers/specs/my%20spec%20%231.md)" in text, text
    capsys.readouterr()
    cd.main([str(repo)], env={}, git=lambda argv: (128, "", "fatal: not a git repository"))
    assert "BOARD.md" not in capsys.readouterr().out


def test_a_board_line_in_a_body_is_not_an_artifact_and_a_ticket_named_nowhere_is_not_listed(tmp_path: Path) -> None:
    files = corpus()
    files["Docs/design/x.md"] = (
        "# A design\n\n**Status:** Accepted.\n**Board:** none (a test)\n\n## Body\n\n"
        f"{_board_line('../')}\n\n## Terms introduced\n\nNone.\n"
    )
    code, text = render_in(make_repo(tmp_path, files))
    assert code == 0
    assert text.split("## Artifacts", 1)[1].strip().startswith("None.")
    assert "### [Then this]" not in text


# --------------------------------------------------------------------------- a parent and its children (1.3)
FEATURE_DIR = f"{BOARD_DIR}/2026-10-07-the-feature"
PARENT_LINE = "**Parent:** [`2026-10-07-the-feature`](../2026-10-07-the-feature.md)\n"


def family() -> dict[str, str]:
    return {
        f"{BOARD_DIR}/2026-10-07-the-feature.md": ticket("now", "The feature", "@ada", "In progress: building"),
        f"{FEATURE_DIR}/2026-10-08-jump.md": ticket(
            "now", "Jump", "@ada", "In progress, see [the design](../../../design/x.md)", PARENT_LINE
        ),
        f"{FEATURE_DIR}/2026-10-09-run.md": ticket("now", "Run", "@Bo-B", "In progress", PARENT_LINE),
        f"{FEATURE_DIR}/2026-10-10-swim.md": ticket(
            "now", "Swim", "@ada", "Landed as #20", PARENT_LINE + "**Proof:** the run\n"
        ),
    }


def test_a_parent_is_listed_once_with_its_childrens_counts_and_a_link_to_their_list(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {**checked_corpus(), **family()})
    assert cd.run(cd.load_context(root)) == []  # the docs check passes the family too
    code, text = render_in(root)
    assert code == 0, text
    now = text.split("## Now", 1)[1].split("## Next", 1)[0]
    assert "[The feature]" in now and "Jump" not in now and "Swim" not in now
    assert "([3 children](#children-2026-10-07-the-feature): 2 In progress, 1 Landed)" in now
    by_owner = text.split("## By owner", 1)[1].split("## Children", 1)[0]
    assert "Jump" not in by_owner and "Run" not in by_owner
    children = text.split("## Children", 1)[1].split("## Artifacts", 1)[0]
    assert '<a id="children-2026-10-07-the-feature"></a>[The feature](board/2026-10-07-the-feature.md)' in children
    assert "| [Jump](board/2026-10-07-the-feature/2026-10-08-jump.md) | @ada | now |" in children
    assert "[the design](../design/x.md)" in children  # a child's link is rebased from its own folder
    assert children.index("Run") < children.index("Swim")  # open first, then done
    assert "~~[Swim]" in children


def test_a_board_with_no_children_has_no_children_section(tmp_path: Path) -> None:
    code, text = render_in(make_repo(tmp_path, corpus()))
    assert code == 0 and "## Children" not in text


def test_the_children_of_a_parent_with_a_problem_say_their_parent_is_in_the_warnings(tmp_path: Path) -> None:
    """The parent is there, and not rendered: "no parent ticket" would send a person looking for a file that exists
    (review D23)."""
    files = {**corpus(), **family()}
    files[f"{BOARD_DIR}/2026-10-07-the-feature.md"] = "# The feature\n\n**Section:** now\n**State:** In progress\n"
    code, text = render_in(make_repo(tmp_path, files))
    assert code == 1, text
    assert "[2026-10-07-the-feature.md](board/2026-10-07-the-feature.md)" in text.split("## Waiting on you", 1)[0]
    children = text.split("## Children", 1)[1].split("## Artifacts", 1)[0]
    assert "`2026-10-07-the-feature` (its ticket has a problem: see *Warnings*)" in children, children
    assert "no parent ticket" not in children and "[Jump]" in children


# --------------------------------------------------------------------------- waiting on you (section 3)
def test_a_lane_line_renders_without_a_problem_when_its_owners_row_declares_a_lane(tmp_path: Path) -> None:
    files = corpus()
    files[f"{BOARD_DIR}/2026-10-07-laned.md"] = ticket("now", "Laned", "@ada", "Open", "**Lane:** builder\n")
    roster = PEOPLE.replace('role = "owner"\n', 'role = "owner"\nlanes = ["builder"]\n', 1)
    code, text = render_in(make_repo(tmp_path, files, extra=roster))
    assert code == 0 and "## Warnings" not in text and "[Laned]" in text


def test_a_lane_line_is_undeclared_as_before_when_no_row_declares_a_lane(tmp_path: Path, capsys) -> None:
    files = corpus()
    files[f"{BOARD_DIR}/2026-10-07-laned.md"] = ticket("now", "Laned", "@ada", "Open", "**Lane:** builder\n")
    code, text = render_in(make_repo(tmp_path, files, extra=PEOPLE))
    assert code == 1 and "## Warnings" in text and "[Laned]" not in text
    assert "[board] Docs/plan/board/2026-10-07-laned.md" in capsys.readouterr().out


PEOPLE = (
    '[[people]]\nlogin = "ada"\nname = "Ada"\nrole = "owner"\n\n'
    '[[people]]\nlogin = "Bo-B"\nname = "Bo"\nrole = "contributor"\n\n'
    '[[people]]\nlogin = "cy"\nname = "Cy"\nrole = "contributor"\n'
)


def inbox_board() -> dict[str, str]:
    """One of each thing that waits on a person, and one of each that looks like it and does not."""
    question = "**Question:** @Bo-B: which of the two layouts?\n"
    return {
        **corpus(),
        f"{BOARD_DIR}/2026-10-07-no-decider.md": ticket("gate", "G2", "none", "Open"),
        f"{BOARD_DIR}/2026-10-08-decided.md": ticket("gate", "G3", "none", "Closed 2026-10-08", "**Decider:** @ada\n"),
        f"{BOARD_DIR}/2026-10-04-stuck.md": ticket("blocked", "Stuck", "@ada", "Blocked: the layout", question),
        f"{BOARD_DIR}/2026-10-09-review-me.md": ticket(
            "now", "Review me", "@Bo-B", "In review: [#5](https://h/o/r/pull/5)"
        ),
        f"{BOARD_DIR}/2026-10-10-proposed.md": ticket("next", "Proposed", "@Bo-B", "Draft: an approach"),
        f"{BOARD_DIR}/2026-10-11-parked.md": ticket("icebox", "Parked", "none", "Draft: parked", ICEBOX),
        f"{BOARD_DIR}/2026-10-12-reviewed.md": ticket("now", "Reviewed", "@cy", "Changes requested: two findings"),
    }


def _inbox(text: str, login: str) -> str:
    block = text.split("## Waiting on you", 1)[1].split("## Gates", 1)[0]
    return block.split(f"### @{login}\n", 1)[1].split("###", 1)[0]


def test_waiting_on_you_lists_per_person_what_they_decide_answer_review_and_approve(tmp_path: Path) -> None:
    code, text = render_in(make_repo(tmp_path, inbox_board(), extra=PEOPLE))
    assert code == 0, text
    assert text.index("## Waiting on you") < text.index("## Gates")
    ada, bob, cy = (_inbox(text, login) for login in ("ada", "Bo-B", "cy"))
    assert "- Gate to decide: [G1](board/2026-10-01-first-gate.md): Open" in ada
    assert "- Gate to decide: [G2](board/2026-10-07-no-decider.md): Open (no `Decider`: the roster's owners)" in ada
    assert "- Draft to approve: [Proposed](board/2026-10-10-proposed.md): Draft: an approach" in ada
    assert "G3" not in text.split("## Gates", 1)[0]  # a closed gate waits on nobody
    assert "Parked" not in text.split("## Gates", 1)[0]  # an Icebox Draft is parked, not waiting
    assert "- Question for you: [Stuck](board/2026-10-04-stuck.md): which of the two layouts?" in bob
    assert (
        "- In review, yours: [Review me](board/2026-10-09-review-me.md): In review: [#5](https://h/o/r/pull/5)" in bob
    )
    assert "Gate" not in bob and "Draft" not in bob and "Stuck" not in ada
    assert cy.strip() == "Nothing waiting."  # changes requested is the owner's to act on, not a wait on a person


def test_waiting_on_you_counts_each_item_once_in_the_order_gates_answers_reviews_drafts(tmp_path: Path) -> None:
    files = inbox_board()
    files[f"{BOARD_DIR}/2026-10-13-ask-ada.md"] = ticket(
        "blocked", "Ask Ada", "@Bo-B", "Blocked: a name", "**Question:** @ada, @Bo-B: which name?\n"
    )
    _, text = render_in(make_repo(tmp_path, files, extra=PEOPLE))
    ada, bob = _inbox(text, "ada"), _inbox(text, "Bo-B")
    assert ada.count("[Ask Ada]") == 1 and bob.count("[Ask Ada]") == 1  # a question to two people waits on both
    kinds = [line.split(":", 1)[0] for line in ada.strip().splitlines()]
    assert kinds == ["- Gate to decide", "- Gate to decide", "- Question for you", "- Draft to approve"], kinds
    assert [line.split(":", 1)[0] for line in bob.strip().splitlines()] == [
        "- Question for you",
        "- Question for you",
        "- In review, yours",
    ]


def test_the_inbox_kinds_are_named_and_in_the_inbox_order() -> None:
    """Each kind is a name the inbox code matches by, never a position in ``INBOX_KINDS``, so reordering the tuple
    reorders the inbox and changes nothing else."""
    assert rb.INBOX_KINDS == (rb.GATE_KIND, rb.QUESTION_KIND, rb.REVIEW_KIND, rb.DRAFT_KIND)
    assert (rb.GATE_KIND, rb.DRAFT_KIND) == ("Gate to decide", "Draft to approve")


def test_a_child_blocked_on_a_person_is_in_their_inbox_though_not_in_the_sections(tmp_path: Path) -> None:
    files = {**inbox_board(), **family()}
    files[f"{FEATURE_DIR}/2026-10-14-ask.md"] = ticket(
        "blocked", "Ask", "@Bo-B", "Blocked: a colour", PARENT_LINE + "**Question:** @cy: which colour?\n"
    )
    root = make_repo(tmp_path, files, extra=PEOPLE)
    code, text = render_in(root)
    assert code == 0, text
    assert "- Question for you: [Ask](board/2026-10-07-the-feature/2026-10-14-ask.md): which colour?" in _inbox(
        text, "cy"
    )
    assert "[Ask](" not in text.split("## Gates", 1)[1].split("## Children", 1)[0]


def test_a_ticket_with_a_problem_waits_on_nobody_and_a_board_without_a_roster_says_so(tmp_path: Path) -> None:
    files = inbox_board()
    files[f"{BOARD_DIR}/2026-10-09-review-me.md"] = "# Review me\n\n**Section:** now\n**State:** In review\n"
    _, text = render_in(make_repo(tmp_path, files, extra=PEOPLE))
    assert "Review me" not in text.split("## Waiting on you", 1)[1].split("## Gates", 1)[0]
    _, bare = render_in(make_repo(tmp_path / "bare", corpus()))
    block = bare.split("## Waiting on you", 1)[1].split("## Gates", 1)[0]
    assert "No roster" in block and "[[people]]" in block


def _unrouted(text: str) -> str:
    block = text.split("## Waiting on you", 1)[1].split("## Gates", 1)[0]
    return block.split("### Waiting on no one on the roster\n", 1)[1]


def test_what_waits_on_no_one_on_the_roster_is_listed_as_unrouted_not_dropped(tmp_path: Path) -> None:
    """A gate whose Decider is off the roster, a question to someone off it, and a ticket in review whose owner is off
    it would wait on nobody and be seen by nobody (review D23)."""
    files = inbox_board()
    files[f"{BOARD_DIR}/2026-10-13-outsider.md"] = ticket("gate", "G4", "none", "Open", "**Decider:** @zed\n")
    files[f"{BOARD_DIR}/2026-10-14-ask-zed.md"] = ticket(
        "blocked", "Ask Zed", "@ada", "Blocked: a name", "**Question:** @zed: which name?\n"
    )
    files[f"{BOARD_DIR}/2026-10-15-orphan.md"] = ticket(
        "now", "Orphan", "@zed", "In review: [#6](https://h/o/r/pull/6)"
    )
    root = make_repo(tmp_path, files, extra=PEOPLE)
    _, text = render_in(root)
    unrouted = _unrouted(text)
    assert "- Gate to decide: [G4](board/2026-10-13-outsider.md): Open (waits on @zed, not on the roster)" in unrouted
    assert "- Question for you: [Ask Zed](board/2026-10-14-ask-zed.md): which name? (waits on @zed" in unrouted
    assert "- In review, yours: [Orphan](board/2026-10-15-orphan.md): In review: " in unrouted
    assert unrouted.count("\n- ") == 3  # each once
    assert "G4" not in _inbox(text, "ada") and "Orphan" not in _inbox(text, "ada")


def test_a_ticket_in_review_whose_owner_is_no_login_is_unrouted_with_the_reason(tmp_path: Path) -> None:
    root = make_repo(tmp_path, inbox_board(), extra=PEOPLE)
    docs = rb.fc.DocsConfig()
    read = rb.read_tickets(root, docs)
    review = next(r for r in read if r.ticket.title == "Review me")
    lines = {**review.ticket.lines, "Owner": "none"}
    read[read.index(review)] = rb.Rendered(replace(review.ticket, lines=lines), ())
    page = rb.render(read, docs, people=(rb.fc.Person("ada", "Ada", "owner", ()),))
    assert "[Review me](board/2026-10-09-review-me.md): In review: " in _unrouted(page)
    assert "(waits on its owner, and its `Owner` names no login)" in _unrouted(page)


def test_a_roster_with_no_owner_lists_the_owners_items_as_unrouted(tmp_path: Path) -> None:
    """``framework_config`` refuses such a roster; ``render`` is given one anyway, and must not drop the items."""
    root = make_repo(tmp_path, inbox_board(), extra=PEOPLE)
    docs = rb.fc.DocsConfig()
    page = rb.render(rb.read_tickets(root, docs), docs, people=(rb.fc.Person("Bo-B", "Bo", "contributor", ()),))
    unrouted = _unrouted(page)
    assert "[G2](board/2026-10-07-no-decider.md)" in unrouted and "[Proposed](board/2026-10-10-proposed.md)" in unrouted
    assert "the roster's owners, and it has none" in unrouted


def test_a_board_where_everything_reaches_someone_has_no_unrouted_list(tmp_path: Path) -> None:
    _, text = render_in(make_repo(tmp_path, inbox_board(), extra=PEOPLE))
    assert "Waiting on no one" not in text


def test_a_question_on_a_ticket_that_is_not_blocked_is_still_a_question_for_its_person(tmp_path: Path) -> None:
    """The label says what it selects: any open ticket whose Question asks them, Blocked or not (review D23)."""
    files = inbox_board()
    files[f"{BOARD_DIR}/2026-10-16-asks.md"] = ticket(
        "now", "Asks", "@ada", "In progress: halfway", "**Question:** @cy: which colour?\n"
    )
    _, text = render_in(make_repo(tmp_path, files, extra=PEOPLE))
    assert "- Question for you: [Asks](board/2026-10-16-asks.md): which colour?" in _inbox(text, "cy")
    assert "Blocked on your answer" not in text


# --------------------------------------------------------------------------- status columns for Now (section 3)
def _columns(text: str) -> list[list[str]]:
    now = text.split("## Now", 1)[1].split("## Next", 1)[0]
    rows = [line for line in now.splitlines() if line.startswith("|")]
    table = rows[: next(i for i, row in enumerate(rows) if row.startswith("| Ticket |"))]
    return [[cell.strip() for cell in row.strip("|").split(" | ")] for row in table]


def test_now_opens_with_a_column_per_ticket_status_and_the_open_tickets_under_them(tmp_path: Path) -> None:
    files = inbox_board()
    files[f"{BOARD_DIR}/2026-10-02-build-it.md"] = ticket("now", "Build it", "@ada", "In progress: halfway")
    files[f"{BOARD_DIR}/2026-10-15-ready.md"] = ticket("now", "Ready one", "@cy", "Ready: when the gate closes")
    files[f"{BOARD_DIR}/2026-10-16-also.md"] = ticket("now", "Also going", "@ada", "In progress: started")
    _, text = render_in(make_repo(tmp_path, files, extra=PEOPLE))
    header, rule, *rows = _columns(text)
    assert header == ["Ready", "In progress", "In review", "Changes requested", "No status"]
    assert rule == ["---"] * 5
    assert rows[0] == [
        "[Ready one](board/2026-10-15-ready.md) @cy",
        "[Also going](board/2026-10-16-also.md) @ada",
        "[Review me](board/2026-10-09-review-me.md) @Bo-B",
        "[Reviewed](board/2026-10-12-reviewed.md) @cy",
        "[Newer](board/2026-10-06-newer.md) @Bo-B",
    ]
    assert rows[1] == ["", "[Build it](board/2026-10-02-build-it.md) @ada", "", "", ""]  # newest first in a column
    assert len(rows) == 2 and "Done thing" not in " ".join(" ".join(r) for r in rows)  # done work is not in the flow
    assert "| [Build it](board/2026-10-02-build-it.md) | @ada | In progress: halfway |" in text  # the table stays


def test_now_has_no_status_columns_while_no_ticket_there_opens_with_a_status(tmp_path: Path) -> None:
    _, text = render_in(make_repo(tmp_path, corpus()))
    now = text.split("## Now", 1)[1].split("## Next", 1)[0]
    assert "| Ready |" not in now and "| Ticket | Owner | State |" in now
