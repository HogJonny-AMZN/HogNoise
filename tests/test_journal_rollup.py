"""
Framework: tests for tools/journal_rollup.py, the tool that gathers the rollup facts for a period of the journal.
Package: tests/test_journal_rollup

The facts are what a person's report is drafted from, so the tests hold what is in them and what is not: the period
as a pure function of the day, each thing a session file says, what could not be read named and never dropped, git
asked the way that cannot lose a commit, a write that goes only where git ignores it, and no tally anywhere. Git is
run on real temporary repositories, isolated from the machine's own settings by the ``isolated_git`` fixture.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import init as ini  # noqa: E402
import journal_rollup as jr  # noqa: E402
from pins import proven  # noqa: E402

# Every input of these tests is a managed file and they read nothing a repository wrote: where the lock says
# those files are the release's, the release has run them (Docs/standards/testing.md).
pytestmark = proven("tests/test_journal_rollup.py", "framework-manifest.toml")

GIT = shutil.which("git")
needs_git = pytest.mark.skipif(GIT is None, reason="git is not installed")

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
"""
PROJECT = json.dumps(
    {
        "name": "Acme",
        "slug": "acme",
        "owner": {"name": "Ada", "email": "ada@example.org"},
        "default_branch": "main",
        "signoff": False,
        "hygiene": [],
    }
)
TODAY = "2026-12-08"  # a Tuesday: its week is Saturday 2026-12-05 to Friday 2026-12-11
WEEK = "2026-12-11"
FACTS = f".temp/journal-rollup/{WEEK}/facts.json"
NEW = "Docs/journal/2026-12/2026-12-08-ada-0900.md"
BOARD = "Docs/plan/board"
TICKET = "2026-12-01-a-ticket"


@pytest.fixture(autouse=True)
def isolated_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No machine's settings change an answer: an empty global configuration, no system one, identities given."""
    empty = tmp_path / "empty.gitconfig"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Ada")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "ada@example.org")
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(name, raising=False)


def make_repo(tmp_path: Path, files: dict[str, str | bytes] | None = None, *, project: bool = True) -> Path:
    """A root with ``framework.toml``, a ``project.json`` naming ``main``, and the files given."""
    root = tmp_path / "repo"
    given: dict[str, str | bytes] = {"framework.toml": FRAMEWORK, **(files or {})}
    if project:
        given["project.json"] = PROJECT
    for rel, content in given.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return root


def git(root: Path, *args: str, when: str | None = None) -> str:
    """Run git in ``root``, both dates set to ``when`` where given; what it printed, stripped."""
    env = None
    if when is not None:
        env = {**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    done = subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, (args, done.stderr)
    return done.stdout.strip()


def run(root: Path, *args: str, today: str = TODAY) -> tuple[int, str, str]:
    """``main`` on ``root`` with that day: its exit code, and what it printed on each stream."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = jr.main([*args, "--root", str(root)], today=date.fromisoformat(today))
    return code, out.getvalue(), err.getvalue()


def facts_of(root: Path, folder: str = WEEK) -> dict:
    return json.loads((root / ".temp/journal-rollup" / folder / "facts.json").read_text(encoding="utf-8"))


def week(today: str = TODAY) -> jr.Period:
    return jr.period(date.fromisoformat(today), None, None, None)


def session(*entries: str, head: str = "**Summary:** A day's work.\n") -> str:
    return "# Session\n\n**Status:** Living.\n" + head + "".join(entries)


def entry(title: str = "An entry", by: str | None = "**By:** @ada · **Agent:** x", body: str = "Prose.") -> str:
    return f"\n### {title}\n" + (f"{by}\n" if by else "") + f"\n{body}\n"


def ticket(title: str = "A ticket", section: str = "Now", state: str = "Started 2026-12-01") -> str:
    return f"# {title}\n\n**Section:** {section}\n**State:** {state}\n**Cost:** 1 d\n\nWhy.\n"


def link(path: Path, target: Path) -> None:
    """A symbolic link, or a skip where this account cannot make one."""
    try:
        path.symlink_to(target, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")


def junction(path: Path, target: Path) -> None:
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(path), str(target)], capture_output=True)
    assert done.returncode == 0, done.stderr


windows_only = pytest.mark.skipif(sys.platform != "win32", reason="a junction is a Windows thing")


def refuse(monkeypatch: pytest.MonkeyPatch, method: str, name: str, error: type[OSError] = PermissionError) -> None:
    """Make ``Path.<method>`` fail for the path whose last part is ``name``, and work for every other."""
    real = getattr(Path, method)

    def patched(self: Path, *args: object, **kwargs: object) -> object:
        if self.name == name:
            raise error(13, "refused by the test", str(self))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, method, patched)


def unread(facts: dict) -> dict[str, str]:
    return {item["what"]: item["why"] for item in facts["could_not_read"] if item["why"] != jr.ONE_PAGE}


# --------------------------------------------------------------------------- A 1 to A 3: the period
@pytest.mark.parametrize("offset", range(7))
def test_with_no_argument_the_week_runs_from_its_saturday_to_today(offset: int) -> None:
    today = date(2026, 12, 5) + timedelta(days=offset)
    found = jr.period(today, None, None, None)
    assert (found.first, found.last) == (date(2026, 12, 5), today)
    assert (found.week_ending, found.folder, found.asked) == (date(2026, 12, 11), WEEK, None)
    assert found.complete is (offset == 6)


def test_a_saturday_starts_a_new_week_of_one_day() -> None:
    found = jr.period(date(2026, 12, 12), None, None, None)
    assert (found.first, found.last, found.folder, found.complete) == (
        date(2026, 12, 12),
        date(2026, 12, 12),
        "2026-12-18",
        False,
    )


def test_week_with_a_day_of_a_past_week_gives_that_whole_week() -> None:
    found = jr.period(date(2026, 12, 8), "2026-12-02", None, None)
    assert (found.first, found.last, found.complete) == (date(2026, 11, 28), date(2026, 12, 4), True)
    assert found.folder == "2026-12-04"


def test_week_with_a_later_day_of_this_week_ends_today() -> None:
    found = jr.period(date(2026, 12, 8), "2026-12-10", None, None)
    assert (found.first, found.last, found.complete, found.folder) == (
        date(2026, 12, 5),
        date(2026, 12, 8),
        False,
        WEEK,
    )


def test_a_range_gives_its_two_days() -> None:
    found = jr.period(date(2026, 12, 8), None, "2026-11-01", "2026-11-30")
    assert (found.first, found.last, found.complete) == (date(2026, 11, 1), date(2026, 11, 30), True)
    assert (found.week_ending, found.asked) == (None, (date(2026, 11, 1), date(2026, 11, 30)))
    assert found.folder == "2026-11-01_2026-11-30"


def test_a_range_that_ends_after_today_gathers_to_today_and_keeps_its_name() -> None:
    found = jr.period(date(2026, 12, 8), None, "2026-12-01", "2026-12-20")
    assert (found.last, found.complete, found.folder) == (date(2026, 12, 8), False, "2026-12-01_2026-12-20")


# --------------------------------------------------------------------------- A 4: the refusals
NOT_A_DAY = "is not a day; write it YYYY-MM-DD"
LONGEST = date(2026, 12, 8) - timedelta(days=jr.RANGE_MAX_DAYS - 1)


@pytest.mark.parametrize(
    ("args", "why"),
    [
        (["--week", "12/08"], f"--week '12/08' {NOT_A_DAY}"),
        (["--week", "2026-02-30"], f"--week '2026-02-30' {NOT_A_DAY}"),
        (["--week", "2026-12-08\n"], f"--week '2026-12-08\\n' {NOT_A_DAY}"),
        (["--week", "../../2026-12-08"], f"--week '../../2026-12-08' {NOT_A_DAY}"),
        (["--week", "2026-12-08\\x"], f"--week '2026-12-08\\\\x' {NOT_A_DAY}"),
        (["--week", "0001-01-01"], f"--week '0001-01-01' {NOT_A_DAY}"),
        (["--week", "9999-12-31"], "9999-12-25 is after today, 2026-12-08"),
        (["--week", ""], f"--week '' {NOT_A_DAY}"),
        (["--from", "2026-12-0x", "--to", "2026-12-08"], f"--from '2026-12-0x' {NOT_A_DAY}"),
        (["--from", "2026-12-01", "--to", "tomorrow"], f"--to 'tomorrow' {NOT_A_DAY}"),
        (
            ["--week", "2026-12-08", "--from", "2026-12-01", "--to", "2026-12-02"],
            "--week is not given with --from or --to",
        ),
        (["--week", "2026-12-08", "--to", "2026-12-02"], "--week is not given with --from or --to"),
        (["--from", "2026-12-01"], "--from and --to are given together"),
        (["--to", "2026-12-01"], "--from and --to are given together"),
        (["--from", "2026-12-08", "--to", "2026-12-01"], "--from 2026-12-08 is after --to 2026-12-01"),
        (["--week", "2026-12-20"], "2026-12-19 is after today, 2026-12-08"),
        (["--from", "2026-12-09", "--to", "2026-12-10"], "2026-12-09 is after today, 2026-12-08"),
        (
            ["--from", str(LONGEST - timedelta(days=1)), "--to", "2026-12-08"],
            f"{jr.RANGE_MAX_DAYS + 1} days; a range is at most {jr.RANGE_MAX_DAYS}",
        ),
    ],
)
def test_each_refusal_of_an_argument_is_one_line_and_writes_nothing(tmp_path: Path, args: list[str], why: str) -> None:
    root = make_repo(tmp_path, {NEW: session(entry())})
    code, out, err = run(root, *args)
    assert (code, out, err) == (2, "", f"journal rollup: refused: {why}\n")
    assert not (root / ".temp").exists()


def test_the_longest_range_is_accepted(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {NEW: session(entry())})
    code, _, err = run(root, "--from", str(LONGEST), "--to", "2026-12-08")
    assert (code, err) == (0, "")
    assert facts_of(root, f"{LONGEST}_2026-12-08")["period"]["asked"] == {"from": str(LONGEST), "to": "2026-12-08"}


def test_an_unknown_flag_is_argparse_s_own_refusal(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        jr.main(["--weeks", "2", "--root", str(make_repo(tmp_path))])
    assert stopped.value.code == 2 and "usage:" in capsys.readouterr().err


def test_a_root_that_is_not_a_directory_is_exit_two(tmp_path: Path) -> None:
    code, out, err = run(tmp_path / "nowhere")
    assert (code, out) == (2, "") and err.startswith("journal rollup: cannot read ")


def test_a_framework_toml_that_cannot_be_read_is_exit_two_and_writes_nothing(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {"framework.toml": "not toml [", NEW: session(entry())})
    code, out, err = run(root)
    assert (code, out) == (2, "") and err.startswith("journal rollup: cannot read ") and "framework.toml" in err
    assert not (root / ".temp").exists()


# --------------------------------------------------------------------------- A 5 to A 7: which files, and their header
def test_a_session_file_s_day_decides_whether_it_is_in_the_period(tmp_path: Path) -> None:
    files = {
        "Docs/journal/2026-12/2026-12-04-ada-2359.md": session(entry()),
        "Docs/journal/2026-12/2026-12-05-ada-0000.md": session(entry()),
        "Docs/journal/2026-12-08-ada-1200.md": session(entry()),  # at the top of the journal directory
        "Docs/journal/2026-12/2026-12-11-ada-2359.md": session(entry()),
        "Docs/journal/2026-12/2026-12-12-ada-0000.md": session(entry()),
        "Docs/journal/2026-12/2026-13-45-ada-0900.md": session(entry()),  # a day that is not real
        "Docs/journal/2026-12/2026-12-08-notes.md": session(entry()),  # another name
        "Docs/journal/README.md": "# Journal\n",
    }
    root = make_repo(tmp_path, files)
    code, _, _ = run(root, "--week", "2026-12-08", today="2026-12-20")
    facts = facts_of(root)
    assert code == 0 and unread(facts) == {}
    assert [item["session"] for item in facts["work"]] == [
        "Docs/journal/2026-12/2026-12-05-ada-0000.md",
        "Docs/journal/2026-12-08-ada-1200.md",
        "Docs/journal/2026-12/2026-12-11-ada-2359.md",
    ]
    assert [item["day"] for item in facts["work"]] == ["2026-12-05", "2026-12-08", "2026-12-11"]


HEAD = (
    "**Summary:** The week's work.\n"
    "**Building:** A rollup.\n"
    "**Building:** A second answer.\n"
    "**For and why:**\n"
    "**This session:** Slice one.\n"
    "**Outcome:** Landed as a pull request.\n"
    "**This session:** Slice two.\n"
    "**Outcome:** Open\n"
    "**This session:** Slice three.\n"
    "**Outcome:**\n"
    "**This session:** Slice four.\n"
)


def test_a_new_form_file_gives_its_login_summary_intent_and_slices(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {"Docs/journal/2026-12/2026-12-08-bo-b-0900.md": session(entry(), head=HEAD)})
    run(root)
    (item,) = facts_of(root)["work"]
    assert (item["form"], item["login"], item["summary"], item["cut"]) == ("new", "bo-b", "The week's work.", False)
    assert item["intent"] == {"building": "A rollup.", "for_and_why": None, "done_means": None}
    assert item["slices"] == [
        {"text": "Slice one.", "outcome": {"state": "text", "text": "Landed as a pull request."}, "cut": False},
        {"text": "Slice two.", "outcome": {"state": "open", "text": None}, "cut": False},
        {"text": "Slice three.", "outcome": {"state": "none", "text": None}, "cut": False},
        {"text": "Slice four.", "outcome": {"state": "none", "text": None}, "cut": False},
    ]


def test_a_file_with_no_summary_or_an_empty_one_gives_null(tmp_path: Path) -> None:
    files = {
        "Docs/journal/2026-12/2026-12-07-ada-0900.md": session(entry(), head=""),
        NEW: session(entry(), head="**Summary:**\n"),
    }
    root = make_repo(tmp_path, files)
    run(root)
    assert [item["summary"] for item in facts_of(root)["work"]] == [None, None]


def test_an_old_form_file_has_no_login_and_sorts_before_a_new_one_of_its_day(tmp_path: Path) -> None:
    files = {
        NEW: session(entry("New")),
        "Docs/journal/2026-12-08-session-02.md": session(entry("Old two")),
        "Docs/journal/2026-12-08-session-01.md": session(entry("Old one")),
        "Docs/journal/2026-12/2026-12-07-ada-0900.md": session(entry("Earlier")),
    }
    root = make_repo(tmp_path, files)
    run(root)
    work = facts_of(root)["work"]
    assert [(item["form"], item["login"], item["entries"][0]["title"]) for item in work] == [
        ("new", "ada", "Earlier"),
        ("old", None, "Old one"),
        ("old", None, "Old two"),
        ("new", "ada", "New"),
    ]


# --------------------------------------------------------------------------- A 8: an entry
def entries_of(tmp_path: Path, *entries: str) -> list[dict]:
    root = make_repo(tmp_path, {NEW: session(*entries), f"{BOARD}/{TICKET}.md": ticket()})
    assert run(root)[0] == 0
    return facts_of(root)["work"][0]["entries"]


def test_an_entry_says_who_wrote_it_and_whether_that_line_was_read(tmp_path: Path) -> None:
    found = entries_of(
        tmp_path,
        entry("One"),
        entry("Two", by="**By:** @ada, @bo-b · **Agent:** x"),
        entry("Bad", by="**By:** ada"),
        entry("None", by=None),
    )
    assert [(e["title"], e["by"], e["by_read"]) for e in found] == [
        ("One", ["ada"], "read"),
        ("Two", ["ada", "bo-b"], "read"),
        ("Bad", [], "malformed"),
        ("None", None, "absent"),
    ]


def board_of(tmp_path: Path, *lines: str) -> dict:
    header = "\n".join(["**By:** @ada · **Agent:** x", *lines])
    (found,) = entries_of(tmp_path, entry(by=header))
    return found["board"]


def test_a_board_line_naming_tickets_gives_their_ids_and_the_rest_as_written(tmp_path: Path) -> None:
    line = f"**Board:** [`a`](../../plan/board/{TICKET}.md), [`a`]({TICKET}.md#part), [page](../../plan/BOARD.md)"
    assert board_of(tmp_path, line) == {
        "kind": "tickets",
        "tickets": [TICKET],
        "other": ["../../plan/BOARD.md"],
        "reason": None,
        "value": None,
    }


def test_a_board_line_of_none_gives_its_reason(tmp_path: Path) -> None:
    assert board_of(tmp_path, "**Board:** none (a nit)") == {
        "kind": "none",
        "tickets": [],
        "other": [],
        "reason": "a nit",
        "value": None,
    }


def test_an_entry_with_no_board_line_says_absent(tmp_path: Path) -> None:
    assert board_of(tmp_path) == {"kind": "absent", "tickets": [], "other": [], "reason": None, "value": None}


@pytest.mark.parametrize(
    ("lines", "value"),
    [
        (["**Board:** the rollup's ticket"], "the rollup's ticket"),
        (["**Board:** none"], "none"),
        (["**Board:** none (a nit)", f"**Board:** [`a`]({TICKET}.md)"], f"none (a nit)\n[`a`]({TICKET}.md)"),
    ],
)
def test_a_board_line_that_names_nothing_or_two_of_them_is_unread_and_kept(
    tmp_path: Path, lines: list[str], value: str
) -> None:
    assert board_of(tmp_path, *lines) == {"kind": "unread", "tickets": [], "other": [], "reason": None, "value": value}


def test_an_entry_s_text_is_its_body_with_a_code_fence_kept(tmp_path: Path) -> None:
    body = "First.\n\n```text\n### not a title\n**Board:** none (in a fence)\n```\n\nLast."
    one, two = entries_of(tmp_path, entry("One", body=body), entry("Two", by=None, body="No header."))
    assert one["text"] == body and one["cut"] is False
    assert two["text"] == "No header."


# --------------------------------------------------------------------------- A 9: the bounds, the journal's half
def test_an_entry_s_text_over_the_limit_is_cut_and_marked(tmp_path: Path) -> None:
    at, over = "x" * jr.ENTRY_TEXT_MAX, "y" * (jr.ENTRY_TEXT_MAX + 1)
    one, two = entries_of(tmp_path, entry("At", body=at), entry("Over", body=over))
    assert (one["text"], one["cut"]) == (at, False)
    assert (two["text"], two["cut"]) == (over[: jr.ENTRY_TEXT_MAX], True)


def test_a_title_over_the_limit_is_cut_and_marked(tmp_path: Path) -> None:
    at, over = "t" * jr.LINE_TEXT_MAX, "u" * (jr.LINE_TEXT_MAX + 1)
    one, two = entries_of(tmp_path, entry(at), entry(over))
    assert (one["title"], one["cut"]) == (at, False)
    assert (two["title"], two["cut"]) == (over[: jr.LINE_TEXT_MAX], True)


def test_a_summary_and_a_slice_over_the_limit_are_cut_and_marked(tmp_path: Path) -> None:
    long = "s" * (jr.LINE_TEXT_MAX + 1)
    head = (
        f"**Summary:** {long}\n**This session:** {long}\n**Outcome:** {long}\n**This session:** short\n**Outcome:** o\n"
    )
    root = make_repo(tmp_path, {NEW: session(entry(), head=head)})
    run(root)
    (item,) = facts_of(root)["work"]
    assert (item["summary"], item["cut"]) == (long[: jr.LINE_TEXT_MAX], True)
    assert [piece["cut"] for piece in item["slices"]] == [True, False]
    assert item["slices"][0]["outcome"]["text"] == long[: jr.LINE_TEXT_MAX]


# --------------------------------------------------------------------------- A 10: hostile journal text
def test_a_title_in_a_fence_is_no_entry_and_a_board_line_in_a_body_is_not_the_header_s(tmp_path: Path) -> None:
    body = "```\n### fenced\n```\n\n**Board:** none (in the body)"
    (found,) = entries_of(tmp_path, entry("Real", body=body))
    assert found["title"] == "Real" and found["board"]["kind"] == "absent"


def test_a_control_character_in_a_title_is_kept_and_the_file_is_valid_json(tmp_path: Path) -> None:
    (found,) = entries_of(tmp_path, entry("bell \x07 and \x1b escape ‮"))
    assert found["title"] == "bell \x07 and \x1b escape ‮"


def test_a_board_link_that_is_a_path_a_url_or_encoded_names_no_ticket_and_opens_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    encoded = TICKET.replace("-", "%2D")
    line = f"**Board:** [a](../../x.md), [b](https://example.com/{TICKET}.md), [c](../../plan/board/{encoded}.md)"
    root = make_repo(
        tmp_path,
        {
            NEW: session(entry(by=f"**By:** @ada · **Agent:** x\n{line}")),
            f"{BOARD}/{TICKET}.md": ticket(),
            "x.md": "x\n",
        },
    )
    opened: list[str] = []
    real = Path.read_bytes

    def recording(self: Path) -> bytes:
        opened.append(self.name)
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", recording)
    assert run(root)[0] == 0
    facts = facts_of(root)
    board = facts["work"][0]["entries"][0]["board"]
    assert (board["kind"], board["tickets"]) == ("tickets", [])
    assert board["other"] == ["../../x.md", f"https://example.com/{TICKET}.md", f"../../plan/board/{encoded}.md"]
    assert facts["tickets"] == [] and "x.md" not in opened and f"{TICKET}.md" not in opened


# --------------------------------------------------------------------------- A 11: what cannot be read
GOOD = "Docs/journal/2026-12/2026-12-07-ada-0900.md"
BAD = "Docs/journal/2026-12/2026-12-08-ada-1000.md"


def after_reading(root: Path) -> dict:
    """The facts of a run that must go on: the good file is in ``work`` whatever else could not be read."""
    code, _, err = run(root)
    assert (code, err) == (0, "")
    facts = facts_of(root)
    assert [item["session"] for item in facts["work"]] == [GOOD]
    return facts


def test_a_session_file_that_is_not_utf_8_is_named_and_the_run_goes_on(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {GOOD: session(entry()), BAD: b"# Session\n\xff\xfe not utf-8\n"})
    assert unread(after_reading(root)) == {BAD: "not UTF-8 at byte 10"}


def test_a_directory_with_a_session_file_s_name_is_named(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {GOOD: session(entry()), f"{BAD}/inside.md": "x\n"})
    assert unread(after_reading(root)) == {BAD: "a directory, not a file"}


def test_a_session_file_that_cannot_be_opened_is_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_repo(tmp_path, {GOOD: session(entry()), BAD: session(entry())})
    refuse(monkeypatch, "read_bytes", Path(BAD).name)
    (why,) = unread(after_reading(root)).values()
    assert why.startswith("cannot be opened: PermissionError")


def test_a_linked_session_file_is_named_and_not_followed(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {GOOD: session(entry()), "elsewhere.md": session(entry("Outside"))})
    link(root / BAD, root / "elsewhere.md")
    assert unread(after_reading(root)) == {BAD: jr.A_LINK}


def test_a_dangling_link_with_a_session_file_s_name_is_named(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {GOOD: session(entry())})
    link(root / BAD, root / "nowhere.md")
    assert unread(after_reading(root)) == {BAD: jr.A_LINK}


def test_a_linked_month_folder_is_named_whole(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {GOOD: session(entry()), "outside/2026-12-08-ada-1000.md": session(entry("Outside"))})
    link(root / "Docs/journal/2026-11", root / "outside")
    assert unread(after_reading(root)) == {"Docs/journal/2026-11": jr.A_LINK}


@windows_only
def test_a_month_folder_that_is_a_junction_is_named_whole(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {GOOD: session(entry()), "outside/2026-12-08-ada-1000.md": session(entry("Outside"))})
    junction(root / "Docs/journal/2026-11", root / "outside")
    assert unread(after_reading(root)) == {"Docs/journal/2026-11": jr.A_LINK}


def test_a_month_folder_that_cannot_be_listed_is_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_repo(
        tmp_path, {GOOD: session(entry()), "Docs/journal/2026-11/2026-11-30-ada-0900.md": session(entry())}
    )
    refuse(monkeypatch, "iterdir", "2026-11")
    ((what, why),) = unread(after_reading(root)).items()
    assert what == "Docs/journal/2026-11" and why.startswith("cannot be listed: PermissionError")


def test_a_file_with_a_month_folder_s_name_is_passed_over(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {GOOD: session(entry()), "Docs/journal/2026-11": "a file\n"})
    assert unread(after_reading(root)) == {}


# --------------------------------------------------------------------------- A 12: the journal directory
def test_a_missing_journal_directory_is_exit_two(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    code, out, err = run(root)
    assert (code, out) == (2, "") and err.startswith("journal rollup: cannot list the journal directory ")
    assert err.count("\n") == 1 and not (root / FACTS).exists()


def test_a_journal_directory_that_cannot_be_listed_is_exit_two(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_repo(tmp_path, {NEW: session(entry())})
    refuse(monkeypatch, "iterdir", "journal")
    code, out, err = run(root)
    assert (code, out) == (2, "") and err.startswith("journal rollup: cannot list the journal directory ")
    assert "PermissionError" in err


def test_a_journal_directory_that_is_a_link_is_exit_two(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {"outside/2026-12-08-ada-0900.md": session(entry())})
    (root / "Docs").mkdir()
    link(root / "Docs/journal", root / "outside")
    code, out, err = run(root)
    assert (code, out) == (2, "") and err.startswith("journal rollup: cannot list the journal directory ")
    assert "a link" in err


def test_an_empty_journal_directory_is_a_period_with_no_work(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    (root / "Docs/journal").mkdir(parents=True)
    code, _, err = run(root)
    assert (code, err) == (0, "") and facts_of(root)["work"] == []


# --------------------------------------------------------------------------- A 13: tickets
def board_line(*ids: str) -> str:
    return "**By:** @ada · **Agent:** x\n**Board:** " + ", ".join(f"[`{i}`](../../plan/board/{i}.md)" for i in ids)


def test_a_named_ticket_is_read_once_as_it_is_today_and_a_missing_one_is_said(tmp_path: Path) -> None:
    gone, second = "2026-12-02-gone", "2026-12-03-second"
    files = {
        NEW: session(
            entry(by=board_line(second, TICKET)), entry(by=board_line(TICKET, gone)), entry(by=board_line(TICKET))
        ),
        f"{BOARD}/{TICKET}.md": ticket("The ticket", "Now", "Started 2026-12-01: in flight"),
        f"{BOARD}/{second}.md": ticket("The second", "Icebox", ""),
        f"{BOARD}/2026-12-04-not-named.md": ticket(),
    }
    root = make_repo(tmp_path, files)
    run(root)
    facts = facts_of(root)
    base = {"as_of": TODAY, "cut": False}
    assert facts["tickets"] == [
        {"id": second, "read": True, "missing": False, "title": "The second", "section": "icebox", "state": "", **base},
        {
            "id": TICKET,
            "read": True,
            "missing": False,
            "title": "The ticket",
            "section": "now",
            "state": "Started 2026-12-01: in flight",
            **base,
        },
        {"id": gone, "read": False, "missing": True, "title": None, "section": None, "state": None, **base},
    ]
    assert unread(facts) == {}


def test_a_ticket_file_that_is_not_utf_8_is_not_read_and_is_named(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {NEW: session(entry(by=board_line(TICKET))), f"{BOARD}/{TICKET}.md": b"# T\n\xff\n"})
    run(root)
    facts = facts_of(root)
    (found,) = facts["tickets"]
    assert (found["read"], found["missing"], found["title"]) == (False, False, None)
    assert unread(facts) == {f"{BOARD}/{TICKET}.md": "not UTF-8 at byte 4"}


def test_a_ticket_file_that_cannot_be_opened_or_is_a_link_is_not_read_and_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = "2026-12-03-second"
    files = {
        NEW: session(entry(by=board_line(TICKET, other))),
        f"{BOARD}/{TICKET}.md": ticket(),
        "outside.md": ticket("Outside"),
    }
    root = make_repo(tmp_path, files)
    link(root / BOARD / f"{other}.md", root / "outside.md")
    refuse(monkeypatch, "read_bytes", f"{TICKET}.md")
    run(root)
    facts = facts_of(root)
    assert [(t["read"], t["missing"], t["title"]) for t in facts["tickets"]] == [(False, False, None)] * 2
    found = unread(facts)
    assert found[f"{BOARD}/{other}.md"] == jr.A_LINK
    assert found[f"{BOARD}/{TICKET}.md"].startswith("cannot be opened: PermissionError")


def test_a_board_directory_that_cannot_be_listed_is_named_and_is_not_called_one_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_repo(tmp_path, {NEW: session(entry(by=board_line(TICKET))), f"{BOARD}/{TICKET}.md": ticket()})
    refuse(monkeypatch, "iterdir", "board")
    code, out, _ = run(root)
    facts = facts_of(root)
    assert code == 0 and facts["tickets"] is None
    assert [item["what"] for item in facts["could_not_read"]] == [BOARD]
    assert facts["could_not_read"][0]["why"].startswith("cannot be listed: PermissionError")
    assert "  board:   could not be listed, so no ticket was read\n" in out


@pytest.mark.parametrize("files", [{}, {f"{BOARD}/README.md": "# The board\n"}])
def test_a_one_page_board_gives_no_tickets_and_says_so(tmp_path: Path, files: dict[str, str]) -> None:
    root = make_repo(tmp_path, {NEW: session(entry(by=board_line(TICKET))), "Docs/plan/BOARD.md": "# Board\n", **files})
    run(root)
    facts = facts_of(root)
    assert facts["tickets"] is None
    assert facts["could_not_read"] == [{"what": BOARD, "why": jr.ONE_PAGE}]


# --------------------------------------------------------------------------- git: a repository the test makes
A, B = "2026-12-05T00:00:00+00:00", "2026-12-12T00:00:00+00:00"  # the period's first instant, and the one after it
PAST = jr.Period(date(2026, 12, 5), date(2026, 12, 11), date(2026, 12, 11), None, True, WEEK)


def git_repo(tmp_path: Path, files: dict[str, str | bytes] | None = None, *, branch: str = "main") -> Path:
    root = make_repo(tmp_path, files)
    git(root, "init", "-q", "-b", branch)
    return root


def commit(root: Path, message: str, when: str) -> str:
    git(root, "commit", "-q", "--allow-empty", "--allow-empty-message", "--cleanup=verbatim", "-m", message, when=when)
    return git(root, "rev-parse", "HEAD")


def branch_of(root: Path, span: jr.Period = PAST) -> dict:
    found, unread_items = jr.read_default_branch(root, span)
    assert unread_items == []
    return found


@needs_git
def test_a_commit_is_in_the_period_by_its_committer_time_in_utc(tmp_path: Path) -> None:
    root = git_repo(tmp_path)
    before = commit(root, "the instant before the period", "2026-12-04T23:59:59+00:00")
    first = commit(root, "at the first instant", A)
    evening = commit(root, "18:30 at -06:00 the day before", "2026-12-04T18:30:00-06:00")
    last = commit(root, "the last instant", "2026-12-11T23:59:59+00:00")
    after = commit(root, "the instant after", B)
    found = branch_of(root)
    assert (found["could_say"], found["could_not_say"], found["ref"]) == (True, None, "refs/heads/main")
    assert [c["sha"] for c in found["commits"]] == [last, evening, first]
    assert [c["time"] for c in found["commits"]] == [
        "2026-12-11T23:59:59Z",
        "2026-12-05T00:30:00Z",
        "2026-12-05T00:00:00Z",
    ]
    assert before not in str(found) and after not in str(found)


@needs_git
def test_a_commit_dated_before_the_period_does_not_hide_an_older_one_dated_in_it(tmp_path: Path) -> None:
    root = git_repo(tmp_path)
    older = commit(root, "in the period, under an older date", "2026-12-06T10:00:00+00:00")
    commit(root, "dated before the period", "2026-11-20T10:00:00+00:00")
    tip = commit(root, "in the period", "2026-12-07T10:00:00+00:00")
    assert [c["sha"] for c in branch_of(root)["commits"]] == [tip, older]


@needs_git
def test_a_merge_landed_at_its_time_and_a_plain_commit_s_landing_is_not_known(tmp_path: Path) -> None:
    root = git_repo(tmp_path)
    plain = commit(root, "a plain commit", "2026-12-06T10:00:00+00:00")
    git(root, "checkout", "-q", "-b", "side")
    side = commit(root, "on the side branch", "2026-12-06T11:00:00+00:00")
    git(root, "checkout", "-q", "main")
    git(root, "merge", "-q", "--no-ff", "-m", "Merge the side branch", "side", when="2026-12-07T09:00:00+00:00")
    merge = git(root, "rev-parse", "HEAD")
    found = branch_of(root)["commits"]
    assert [(c["sha"], c["kind"], c["landed"]) for c in found] == [
        (merge, "merge", "at this time"),
        (plain, "commit", "not known"),
    ]
    assert side not in str(found)  # not on the first-parent line


@needs_git
def test_the_ref_is_the_remote_tracking_one_where_there_is_one(tmp_path: Path) -> None:
    root = git_repo(tmp_path)
    fetched = commit(root, "as last fetched", "2026-12-06T10:00:00+00:00")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    commit(root, "local only", "2026-12-07T10:00:00+00:00")
    found = branch_of(root)
    assert found["ref"] == "refs/remotes/origin/main" and [c["sha"] for c in found["commits"]] == [fetched]


HEX = "0123456789abcdef0123456789abcdef01234567"


@needs_git
def test_hostile_commit_text_parses_to_its_own_fields(tmp_path: Path) -> None:
    root = git_repo(tmp_path)
    body = f"A line.\n\n{HEX}\n1765000000\n\n\nmore after blank lines"
    commit(root, f"A subject\n\n{body}\n", "2026-12-06T10:00:00+00:00")
    commit(root, "No body", "2026-12-06T11:00:00+00:00")
    commit(root, "", "2026-12-06T12:00:00+00:00")
    commit(root, "café → 日本\n\nnaïve body\n", "2026-12-06T13:00:00+00:00")
    found = branch_of(root)["commits"]
    assert [(c["subject"], c["body"], c["cut"]) for c in found] == [
        ("café → 日本", "naïve body", False),
        ("", "", False),
        ("No body", "", False),
        ("A subject", body, False),
    ]
    assert all(len(c["sha"]) == 40 for c in found)


@needs_git
def test_a_commit_s_body_over_the_limit_is_cut_and_marked(tmp_path: Path) -> None:
    root = git_repo(tmp_path)
    at, over = "b" * jr.COMMIT_BODY_MAX, "c" * (jr.COMMIT_BODY_MAX + 1)
    commit(root, f"At\n\n{at}\n", "2026-12-06T10:00:00+00:00")
    commit(root, f"Over\n\n{over}\n", "2026-12-06T11:00:00+00:00")
    commit(root, "s" * (jr.LINE_TEXT_MAX + 1), "2026-12-06T12:00:00+00:00")
    long, two, one = branch_of(root)["commits"]
    assert (one["body"], one["cut"]) == (at, False)
    assert (two["body"], two["cut"]) == (over[: jr.COMMIT_BODY_MAX], True)
    assert (long["subject"], long["cut"]) == ("s" * jr.LINE_TEXT_MAX, True)


@needs_git
def test_tags_in_the_period_are_listed_with_their_kinds(tmp_path: Path) -> None:
    root = git_repo(tmp_path, {"a-file.txt": "blob\n"})
    commit(root, "before", "2026-11-20T10:00:00+00:00")
    git(root, "tag", "-a", "-m", "old", "v0.1.0", when="2026-11-20T11:00:00+00:00")
    commit(root, "in", "2026-12-06T10:00:00+00:00")
    git(root, "tag", "light")
    git(root, "tag", "-a", "-m", "new", "v0.2.0", when="2026-12-07T08:00:00+00:00")
    git(root, "tag", "on-a-blob", git(root, "hash-object", "-w", "a-file.txt"))
    found, unread_items = jr.read_default_branch(root, PAST)
    assert found["tags"] == [
        {"name": "light", "time": "2026-12-06T10:00:00Z", "kind": "lightweight", "cut": False},
        {"name": "v0.2.0", "time": "2026-12-07T08:00:00Z", "kind": "annotated", "cut": False},
    ]
    assert [item["what"] for item in unread_items] == ["the tag on-a-blob"]


@needs_git
def test_a_repository_with_no_tag_gives_an_empty_list(tmp_path: Path) -> None:
    root = git_repo(tmp_path)
    commit(root, "in", "2026-12-06T10:00:00+00:00")
    assert branch_of(root)["tags"] == []


# --------------------------------------------------------------------------- A 17: git's arguments are held
def recorded(monkeypatch: pytest.MonkeyPatch) -> list[tuple[list[str], dict[str, str]]]:
    calls: list[tuple[list[str], dict[str, str]]] = []
    real = subprocess.run

    def recording(cmd: list[str], **kwargs: object) -> object:
        calls.append((list(cmd), dict(kwargs.get("env") or {})))  # type: ignore[call-overload]
        return real(cmd, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(jr.subprocess, "run", recording)
    return calls


@needs_git
def test_every_git_command_is_pinned_and_none_limits_the_walk_by_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = git_repo(tmp_path)
    sha = commit(root, "naïve café → 日本", "2026-12-06T10:00:00+00:00")
    git(root, "config", "i18n.logOutputEncoding", "latin1")
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.setenv(name, str(tmp_path / "nowhere"))  # each would point git away from the root
    monkeypatch.setenv("LC_ALL", "de_DE.UTF-8")
    calls = recorded(monkeypatch)
    found = branch_of(root)
    path, untracked = jr.write_check(root, PAST)
    assert [(c["sha"], c["subject"]) for c in found["commits"]] == [(sha, "naïve café → 日本")]
    assert untracked is False and len(calls) >= 6
    for cmd, env in calls:
        assert cmd[:2] == ["git", "--no-replace-objects"], cmd
        assert (env["LC_ALL"], env["LANGUAGE"]) == ("C", "C")
        assert not {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"} & set(env)
        assert not any(arg.startswith(("--since", "--after", "--until", "--before")) for arg in cmd), cmd
    (log,) = [cmd for cmd, _ in calls if "log" in cmd]
    assert {"--first-parent", "-z", "--encoding=UTF-8", "--no-show-signature"} <= set(log)


# --------------------------------------------------------------------------- A 18: git could not say
def could_not_say(root: Path) -> str:
    found, unread_items = jr.read_default_branch(root, PAST)
    assert (found["could_say"], found["ref"], found["commits"], found["tags"]) == (False, None, [], [])
    assert unread_items == []
    return found["could_not_say"]


def answering(monkeypatch: pytest.MonkeyPatch, word: str, answer: object) -> None:
    """Git answers for itself, but for the command with ``word`` in it: that one gives ``answer`` (raised if it is an
    exception)."""
    real = subprocess.run

    def patched(cmd: list[str], **kwargs: object) -> object:
        if word in cmd:
            if isinstance(answer, BaseException):
                raise answer
            return answer
        return real(cmd, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(jr.subprocess, "run", patched)


def test_no_project_json_means_the_default_branch_is_not_named(tmp_path: Path) -> None:
    assert could_not_say(make_repo(tmp_path, project=False)).startswith("the default branch is not named: ")


def test_git_that_is_not_installed_is_git_not_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    answering(monkeypatch, "git", FileNotFoundError(2, "no git"))
    assert could_not_say(make_repo(tmp_path)) == "git not found"


@needs_git
def test_a_folder_that_is_no_work_tree_says_so(tmp_path: Path) -> None:
    assert could_not_say(make_repo(tmp_path)) == "not a git work tree"


@needs_git
def test_a_shallow_clone_gives_no_git_part(tmp_path: Path) -> None:
    origin = git_repo(tmp_path)
    commit(origin, "one", "2026-12-06T10:00:00+00:00")
    commit(origin, "two", "2026-12-07T10:00:00+00:00")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", "--depth", "1", origin.as_uri(), str(clone))
    (clone / "project.json").write_text(PROJECT, encoding="utf-8")
    assert could_not_say(clone) == "a shallow clone: its history is cut"


@needs_git
def test_a_repository_without_the_default_branch_says_no_branch(tmp_path: Path) -> None:
    root = git_repo(tmp_path, branch="other")
    commit(root, "one", "2026-12-06T10:00:00+00:00")
    assert could_not_say(root) == "no branch main"


def failed(text: str) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["git"], 128, "", text)


@needs_git
@pytest.mark.parametrize(
    ("word", "answer", "said"),
    [
        ("log", failed("fatal: bad object\nand more\n"), "git log failed: fatal: bad object"),
        ("log", failed(""), "git log failed: no message"),
        ("for-each-ref", failed("fatal: boom\n"), "git for-each-ref failed: fatal: boom"),
        ("log", subprocess.TimeoutExpired("git", 30), f"git did not answer within {jr._GIT_TIMEOUT} seconds"),
        ("for-each-ref", subprocess.TimeoutExpired("git", 30), f"git did not answer within {jr._GIT_TIMEOUT} seconds"),
    ],
)
def test_a_git_command_that_fails_or_does_not_answer_is_the_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, word: str, answer: object, said: str
) -> None:
    root = git_repo(tmp_path)
    commit(root, "one", "2026-12-06T10:00:00+00:00")
    answering(monkeypatch, word, answer)
    assert could_not_say(root) == said


@needs_git
def test_a_log_record_that_does_not_parse_is_named_and_the_rest_are_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = git_repo(tmp_path)
    commit(root, "one", "2026-12-06T10:00:00+00:00")
    at = int(datetime(2026, 12, 6, 10, tzinfo=UTC).timestamp())
    good = f"{HEX}\n{at}\n\nA subject\nA body\n"
    records = [good, f"{HEX[::-1]}\nnot-a-time\n\ns\nb\n", "three\nfields\nonly", ""]
    answering(monkeypatch, "log", subprocess.CompletedProcess(["git"], 0, "\0".join(records), ""))
    found, unread_items = jr.read_default_branch(root, PAST)
    assert [(c["sha"], c["subject"], c["body"]) for c in found["commits"]] == [(HEX, "A subject", "A body")]
    assert [item["what"] for item in unread_items] == [
        f"a commit on refs/heads/main ({HEX[::-1]})",
        "a commit on refs/heads/main",
    ]


@needs_git
def test_a_whole_run_where_git_could_not_say_still_writes_the_journal_s_part(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {NEW: session(entry())}, project=False)
    code, out, err = run(root)
    facts = facts_of(root)
    assert (code, err) == (0, "") and len(facts["work"]) == 1
    assert facts["default_branch"]["could_say"] is False
    assert "  git:     could not say: the default branch is not named: " in out


# --------------------------------------------------------------------------- A 19 to A 23: the write
def test_the_first_run_makes_the_folder_ignore_itself(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {NEW: session(entry())})
    assert run(root)[0] == 0
    assert (root / ".temp/.gitignore").read_bytes() == b"*\n"


def test_a_gitignore_already_in_the_folder_is_left_byte_for_byte(tmp_path: Path) -> None:
    mine = b"# mine\r\n*\r\n!keep.txt\r\n"
    root = make_repo(tmp_path, {NEW: session(entry()), ".temp/.gitignore": mine})
    assert run(root)[0] == 0
    assert (root / ".temp/.gitignore").read_bytes() == mine


@needs_git
def test_an_ignored_path_is_written(tmp_path: Path) -> None:
    root = git_repo(tmp_path)
    assert jr.write_check(root, PAST) == (root / FACTS, False)


@needs_git
def test_a_tracked_facts_file_is_refused_and_left_as_it_was(tmp_path: Path) -> None:
    root = git_repo(tmp_path, {NEW: session(entry()), FACTS: "an older run\n"})
    git(root, "add", "-f", FACTS)
    with pytest.raises(jr.Refused) as refused:
        jr.write_check(root, PAST)
    why = f"{FACTS} is tracked by git; a rollup is never a record. Untrack it: git rm --cached {FACTS}"
    assert str(refused.value) == why
    assert run(root) == (2, "", f"journal rollup: refused: {why}\n")
    assert (root / FACTS).read_bytes() == b"an older run\n"


@needs_git
def test_a_path_the_folder_s_own_gitignore_does_not_ignore_is_refused(tmp_path: Path) -> None:
    root = git_repo(tmp_path, {NEW: session(entry()), ".temp/.gitignore": "# ignores nothing\n", FACTS: "older\n"})
    why = f"{FACTS} is not ignored by git; .temp/.gitignore is there and does not ignore it"
    assert run(root) == (2, "", f"journal rollup: refused: {why}\n")
    assert (root / FACTS).read_bytes() == b"older\n"


@needs_git
def test_outside_a_repository_it_writes_and_says_nothing_can_track_it(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {NEW: session(entry())})
    assert jr.write_check(root, week()) == (root / FACTS, True)
    code, out, _ = run(root)
    assert code == 0 and out.endswith(f"wrote {FACTS}\nnothing can track {FACTS} here: this is not a git repository\n")


def no_git(monkeypatch: pytest.MonkeyPatch) -> None:
    answering(monkeypatch, "git", FileNotFoundError(2, "no git"))


def test_with_no_git_and_a_repository_above_it_refuses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_repo(tmp_path / "outer" / "inner")
    (tmp_path / "outer" / ".git").mkdir()
    no_git(monkeypatch)
    with pytest.raises(jr.Refused) as refused:
        jr.write_check(root, week(), above=tmp_path)
    where = (tmp_path / "outer").as_posix()
    assert str(refused.value) == (
        f"git is not on PATH and this is a repository (.git at {where}), so nothing can say whether .temp/ is ignored"
    )


def test_with_no_git_and_a_git_file_at_the_root_it_refuses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_repo(tmp_path, {".git": "gitdir: elsewhere\n"})  # a worktree's .git is a file
    no_git(monkeypatch)
    with pytest.raises(jr.Refused, match="git is not on PATH"):
        jr.write_check(root, week(), above=tmp_path)


def test_with_no_git_and_no_repository_up_to_the_bound_it_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_repo(tmp_path / "outer" / "inner")
    (tmp_path / ".git").mkdir()  # above the bound: the search never gets here
    no_git(monkeypatch)
    assert jr.write_check(root, week(), above=tmp_path / "outer") == (root / FACTS, True)


@needs_git
@pytest.mark.parametrize(
    ("answer", "said"),
    [
        (subprocess.CompletedProcess(["git"], 3, "", "something else\nmore\n"), "something else"),
        (subprocess.CompletedProcess(["git"], 128, "", "fatal: unsafe repository\n"), "fatal: unsafe repository"),
        (subprocess.TimeoutExpired("git", 30), f"no answer within {jr._GIT_TIMEOUT} seconds"),
    ],
)
def test_an_answer_from_git_that_is_no_answer_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: object, said: str
) -> None:
    root = git_repo(tmp_path, {NEW: session(entry()), FACTS: "older\n"})
    answering(monkeypatch, "check-ignore", answer)
    why = f"git could not say whether {FACTS} is ignored: {said}"
    assert run(root) == (2, "", f"journal rollup: refused: {why}\n")
    assert (root / FACTS).read_bytes() == b"older\n"


LINK_PLACES = [".temp", ".temp/journal-rollup", f".temp/journal-rollup/{WEEK}"]


def linked_place(tmp_path: Path, place: str, make: object) -> tuple[Path, Path]:
    root = make_repo(tmp_path, {NEW: session(entry())})
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / place).parent.mkdir(parents=True, exist_ok=True)
    make(root / place, outside)  # type: ignore[operator]
    return root, outside


@pytest.mark.parametrize("place", LINK_PLACES)
def test_a_symbolic_link_in_the_way_is_refused_and_nothing_is_written_through_it(tmp_path: Path, place: str) -> None:
    root, outside = linked_place(tmp_path, place, link)
    why = f"{place} is a link; a rollup is written inside the repository"
    assert run(root) == (2, "", f"journal rollup: refused: {why}\n")
    assert list(outside.iterdir()) == []


@windows_only
@pytest.mark.parametrize("place", LINK_PLACES)
def test_a_junction_in_the_way_is_refused_and_nothing_is_written_through_it(tmp_path: Path, place: str) -> None:
    root, outside = linked_place(tmp_path, place, junction)
    why = f"{place} is a link; a rollup is written inside the repository"
    assert run(root) == (2, "", f"journal rollup: refused: {why}\n")
    assert list(outside.iterdir()) == []


def test_a_facts_file_that_is_a_link_is_refused(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {NEW: session(entry()), "outside.json": "outside\n"})
    (root / FACTS).parent.mkdir(parents=True)
    link(root / FACTS, root / "outside.json")
    code, out, err = run(root)
    assert (code, out) == (2, "") and err == (
        f"journal rollup: refused: {FACTS} is a link; a rollup is written inside the repository\n"
    )
    assert (root / "outside.json").read_bytes() == b"outside\n"


def test_a_facts_file_that_is_a_directory_is_exit_two(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {NEW: session(entry()), f"{FACTS}/inside.txt": "x\n"})
    code, out, err = run(root)
    assert (code, out) == (2, "") and err.startswith("journal rollup: cannot write ") and err.count("\n") == 1


def test_a_temp_that_is_a_file_is_exit_two(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {NEW: session(entry()), ".temp": "a file\n"})
    code, out, err = run(root)
    assert (code, out) == (2, "") and err.startswith("journal rollup: cannot write ")


def test_a_write_that_fails_is_exit_two_prints_no_summary_and_leaves_no_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_repo(tmp_path, {NEW: session(entry()), FACTS: "older\n"})

    def refused(*args: object, **kwargs: object) -> None:
        raise PermissionError(13, "held open by another program")

    monkeypatch.setattr(jr.os, "replace", refused)
    code, out, err = run(root)
    assert (code, out) == (2, "") and err.startswith("journal rollup: cannot write ") and "PermissionError" in err
    assert err.count("\n") == 1
    assert [p.name for p in (root / FACTS).parent.iterdir()] == ["facts.json"]
    assert (root / FACTS).read_bytes() == b"older\n"


def test_a_second_run_replaces_the_facts_and_leaves_a_draft_beside_them(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {NEW: session(entry("First"))})
    assert run(root)[0] == 0
    draft = root / FACTS.replace("facts.json", "report.md")
    draft.write_bytes(b"# A draft a person edited\r\n")
    (root / NEW).write_text(session(entry("Second")), encoding="utf-8")
    assert run(root)[0] == 0
    assert facts_of(root)["work"][0]["entries"][0]["title"] == "Second"
    assert draft.read_bytes() == b"# A draft a person edited\r\n"
    assert sorted(p.name for p in draft.parent.iterdir()) == ["facts.json", "report.md"]


def test_the_facts_file_is_utf_8_with_plain_line_ends_and_non_ascii_kept(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {NEW: session(entry("café → 日本"))})
    run(root)
    raw = (root / FACTS).read_bytes()
    assert b"\r" not in raw and raw.endswith(b"}\n") and "café → 日本".encode() in raw
    assert raw.startswith(b'{\n  "format": 1,\n')


# --------------------------------------------------------------------------- A 24: the keys, and nothing tallied
EXPECTED_KEYS = {
    "facts": ["format", "period", "made", "work", "tickets", "default_branch", "could_not_read"],
    "period": ["first", "last", "week_ending", "asked", "complete", "zone"],
    "asked": ["from", "to"],
    "work": ["day", "session", "form", "login", "summary", "intent", "slices", "entries", "cut"],
    "intent": ["building", "for_and_why", "done_means"],
    "slices": ["text", "outcome", "cut"],
    "outcome": ["state", "text"],
    "entries": ["title", "by", "by_read", "board", "text", "cut"],
    "board": ["kind", "tickets", "other", "reason", "value"],
    "tickets": ["id", "read", "missing", "title", "section", "state", "as_of", "cut"],
    "default_branch": ["could_say", "could_not_say", "ref", "commits", "tags"],
    "commits": ["sha", "time", "kind", "landed", "subject", "body", "cut"],
    "tags": ["name", "time", "kind", "cut"],
    "could_not_read": ["what", "why"],
}
#: Lists of plain text: their items are values, with no keys of their own.
TEXT_LISTS = ("by", "other")


def keys_differ(value: object, kind: str, where: str = "facts") -> list[str]:
    """Each place under ``value`` whose keys are not exactly the spec's for its kind, in order."""
    if isinstance(value, list):
        return [d for index, item in enumerate(value) for d in keys_differ(item, kind, f"{where}[{index}]")]
    if not isinstance(value, dict):
        return []
    found = [] if list(value) == EXPECTED_KEYS[kind] else [f"{where}: {list(value)}"]
    for key, inner in value.items():
        if key in TEXT_LISTS or (kind == "board" and key == "tickets"):
            continue
        if isinstance(inner, dict | list):
            found += keys_differ(inner, key, f"{where}.{key}")
    return found


def numbers(value: object) -> list[object]:
    if isinstance(value, dict):
        return [n for inner in value.values() for n in numbers(inner)]
    if isinstance(value, list):
        return [n for inner in value for n in numbers(inner)]
    return [value] if isinstance(value, int | float) and not isinstance(value, bool) else []


def rich_repo(tmp_path: Path) -> Path:
    """A repository with one of everything: two logins, several files each, tickets, commits, a merge and a tag."""
    gone = "2026-12-02-gone"
    files = {
        "Docs/journal/2026-12/2026-12-05-ada-0900.md": session(entry(by=board_line(TICKET)), head=HEAD),
        "Docs/journal/2026-12/2026-12-06-ada-0900.md": session(entry(), entry("Two", by=None)),
        "Docs/journal/2026-12/2026-12-06-bo-b-0900.md": session(
            entry(by="**By:** @bo-b · **Agent:** x\n**Board:** none (a nit)")
        ),
        "Docs/journal/2026-12/2026-12-07-bo-b-0900.md": session(entry(by=board_line(gone, TICKET))),
        "Docs/journal/2026-12-08-session-01.md": session(
            entry(by="**By:** @ada, @bo-b · **Agent:** x\n**Board:** a word")
        ),
        "Docs/journal/2026-12/2026-12-08-ada-1000.md": b"\xff",
        f"{BOARD}/{TICKET}.md": ticket(),
    }
    root = git_repo(tmp_path, files)
    commit(root, "A plain commit\n\nWith a body.\n", "2026-12-06T10:00:00+00:00")
    git(root, "checkout", "-q", "-b", "side")
    commit(root, "On the side", "2026-12-06T11:00:00+00:00")
    git(root, "checkout", "-q", "main")
    git(
        root,
        "merge",
        "-q",
        "--no-ff",
        "-m",
        "Merge pull request #7 from ada/side",
        "side",
        when="2026-12-07T09:00:00+00:00",
    )
    git(root, "tag", "-a", "-m", "a release", "v1.0.0", when="2026-12-07T09:30:00+00:00")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return root


@needs_git
def test_the_keys_at_every_depth_are_the_spec_s_and_nothing_is_tallied(tmp_path: Path) -> None:
    root = rich_repo(tmp_path)
    for args in ([], ["--from", "2026-12-05", "--to", "2026-12-08"]):
        assert run(root, *args)[0] == 0
    week_facts, range_facts = facts_of(root), facts_of(root, "2026-12-05_2026-12-08")
    for facts in (week_facts, range_facts):
        assert keys_differ(facts, "facts") == []
        assert numbers(facts) == [1] and facts["format"] == jr.FORMAT == 1
    assert week_facts["period"]["asked"] is None and range_facts["period"]["week_ending"] is None
    # every kind of item was there to be checked, so an empty list did not pass for a right one
    assert len(week_facts["work"]) == 5 and len(week_facts["tickets"]) == 2 and len(week_facts["could_not_read"]) == 1
    assert len(week_facts["default_branch"]["commits"]) == 2 and len(week_facts["default_branch"]["tags"]) == 1
    assert any(item["slices"] for item in week_facts["work"])
    assert (week_facts["made"], week_facts["period"]["zone"]) == (TODAY, "UTC")


# --------------------------------------------------------------------------- A 25: the lines
@needs_git
def test_the_lines_of_a_week_not_over_with_a_remote_tracking_ref(tmp_path: Path) -> None:
    code, out, err = run(rich_repo(tmp_path))
    assert (code, err) == (0, "")
    assert out == (
        "journal rollup: 2026-12-05 to 2026-12-08 (UTC), the week ending Friday 2026-12-11; the week is not over\n"
        "  journal: 5 session files, 6 entries; 4 of the 5 files have no intent lines\n"
        "  board:   2 tickets named, read as they are today; 1 missing\n"
        "  git:     refs/remotes/origin/main as last fetched; 2 commits on its first-parent line (1 merge), 1 tag\n"
        "  could not read: 1\n"
        "    Docs/journal/2026-12/2026-12-08-ada-1000.md: not UTF-8 at byte 0\n"
        f"wrote {FACTS}\n"
    )


@needs_git
def test_the_lines_of_a_complete_week_with_a_local_ref_and_one_of_everything(tmp_path: Path) -> None:
    files = {
        NEW: session(entry(by=board_line(TICKET)), head="**Summary:** s\n**Building:** b\n"),
        f"{BOARD}/{TICKET}.md": ticket(),
    }
    root = git_repo(tmp_path, files)
    commit(root, "One commit", "2026-12-06T10:00:00+00:00")
    git(root, "tag", "one-tag")
    code, out, _ = run(root, "--week", "2026-12-08", today="2026-12-20")
    assert code == 0 and out == (
        "journal rollup: 2026-12-05 to 2026-12-11 (UTC), the week ending Friday 2026-12-11\n"
        "  journal: 1 session file, 1 entry\n"
        "  board:   1 ticket named, read as they are today\n"
        "  git:     refs/heads/main; 1 commit on its first-parent line (0 merges), 1 tag\n"
        "  could not read: nothing\n"
        f"wrote {FACTS}\n"
    )


@needs_git
def test_the_lines_of_a_range_where_git_could_not_say_and_the_board_is_one_page(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {NEW: session(entry(), head=""), "Docs/plan/BOARD.md": "# Board\n"})
    code, out, _ = run(root, "--from", "2026-12-01", "--to", "2026-12-20")
    where = ".temp/journal-rollup/2026-12-01_2026-12-20/facts.json"
    assert code == 0 and out == (
        "journal rollup: 2026-12-01 to 2026-12-08 (UTC)\n"
        "  journal: 1 session file, 1 entry; 1 of the 1 file has no intent lines\n"
        "  board:   one page, so no ticket was read\n"
        "  git:     could not say: not a git work tree\n"
        "  could not read: 1\n"
        f"    {BOARD}: {jr.ONE_PAGE}\n"
        f"wrote {where}\n"
        f"nothing can track {where} here: this is not a git repository\n"
    )


@needs_git
def test_the_lines_of_an_empty_period(tmp_path: Path) -> None:
    root = git_repo(tmp_path, {"Docs/journal/README.md": "# Journal\n", f"{BOARD}/{TICKET}.md": ticket()})
    commit(root, "Long ago", "2026-01-01T10:00:00+00:00")
    code, out, _ = run(root)
    assert code == 0 and out == (
        "journal rollup: 2026-12-05 to 2026-12-08 (UTC), the week ending Friday 2026-12-11; the week is not over\n"
        "  journal: 0 session files, 0 entries\n"
        "  board:   0 tickets named, read as they are today\n"
        "  git:     refs/heads/main; 0 commits on its first-parent line (0 merges), 0 tags\n"
        "  could not read: nothing\n"
        f"wrote {FACTS}\n"
    )
    facts = facts_of(root)
    assert (facts["work"], facts["tickets"], facts["could_not_read"]) == ([], [], [])


def test_the_tool_and_its_test_belong_to_the_journal_module() -> None:
    rules = ini.load_manifest(ROOT / "framework-manifest.toml")
    for rel in ("tools/journal_rollup.py", "tests/test_journal_rollup.py"):
        rule = ini.classify(rules, rel)
        assert rule is not None and (rule.module, rule.kind) == ("journal", "managed"), rel


# --------------------------------------------------------------------------- what the deliberate review found
@needs_git
def test_a_carriage_return_in_a_commit_s_message_stays_in_its_own_field(tmp_path: Path) -> None:
    root = git_repo(tmp_path)
    commit(root, "sub\rject\n\nbo\rdy one\r\nbody two\n", "2026-12-06T10:00:00+00:00")
    (found,) = branch_of(root)["commits"]
    assert (found["subject"], found["body"]) == ("sub\rject", "bo\rdy one\r\nbody two")


@needs_git
def test_the_reason_git_could_not_say_is_bounded(tmp_path: Path) -> None:
    long = "b" * (jr.LINE_TEXT_MAX + 1)
    root = git_repo(tmp_path)
    (root / "project.json").write_text(PROJECT.replace('"main"', f'"{long}"'), encoding="utf-8")
    commit(root, "one", "2026-12-06T10:00:00+00:00")
    said = could_not_say(root)
    assert said == f"no branch {long}"[: jr.LINE_TEXT_MAX] and len(said) == jr.LINE_TEXT_MAX


def test_a_gitignore_made_between_the_look_and_the_write_is_not_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = b"# made a moment ago\n*\n"
    root = make_repo(tmp_path, {NEW: session(entry()), ".temp/.gitignore": mine})
    real = Path.exists
    monkeypatch.setattr(Path, "exists", lambda self: False if self.name == ".gitignore" else real(self))
    assert run(root)[0] == 0
    assert (root / ".temp/.gitignore").read_bytes() == mine


def test_a_gitignore_in_the_folder_that_is_a_link_is_refused(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {NEW: session(entry()), "outside.txt": "outside\n"})
    (root / ".temp").mkdir()
    link(root / ".temp/.gitignore", root / "outside.txt")
    why = ".temp/.gitignore is a link; a rollup is written inside the repository"
    assert run(root) == (2, "", f"journal rollup: refused: {why}\n")
    assert (root / "outside.txt").read_bytes() == b"outside\n"


def test_a_journal_directory_under_a_linked_folder_is_exit_two(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {"outside/journal/2026-12/2026-12-08-ada-0900.md": session(entry("Outside"))})
    link(root / "Docs", root / "outside")
    code, out, err = run(root)
    assert (code, out) == (2, "") and err.startswith("journal rollup: cannot list the journal directory ")
    assert "Docs is a link" in err


def test_a_board_directory_that_is_a_link_or_under_one_is_named_and_not_read(tmp_path: Path) -> None:
    for number, place in enumerate(("Docs/plan/board", "Docs/plan")):
        root = make_repo(tmp_path / str(number), {NEW: session(entry(by=board_line(TICKET)))})
        outside = root / "outside"
        (outside / "board").mkdir(parents=True)
        (outside / "board" / f"{TICKET}.md").write_text(ticket("Outside"), encoding="utf-8")
        (outside / f"{TICKET}.md").write_text(ticket("Outside"), encoding="utf-8")
        (root / place).parent.mkdir(parents=True, exist_ok=True)
        link(root / place, outside)
        code, out, _ = run(root)
        facts = facts_of(root)
        assert code == 0 and facts["tickets"] is None
        assert facts["could_not_read"] == [{"what": place, "why": jr.A_LINK}]
        assert "  board:   could not be listed, so no ticket was read\n" in out and "Outside" not in str(facts)


def test_a_session_file_gone_between_the_listing_and_the_read_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_repo(tmp_path, {GOOD: session(entry()), BAD: session(entry())})
    refuse(monkeypatch, "read_bytes", Path(BAD).name, FileNotFoundError)
    (why,) = unread(after_reading(root)).values()
    assert why.startswith("cannot be opened: FileNotFoundError")


def test_a_range_may_name_the_calendar_s_first_day(tmp_path: Path) -> None:
    found = jr.period(date(2026, 12, 8), None, "0001-01-01", "0001-01-02")
    assert (found.first, found.last, found.complete) == (date(1, 1, 1), date(1, 1, 2), True)
    root = make_repo(tmp_path, {NEW: session(entry())})
    assert run(root, "--from", "0001-01-01", "--to", "0001-01-02")[0] == 0


@needs_git
@pytest.mark.parametrize(
    ("word", "answer", "said"),
    [
        ("--is-inside-work-tree", subprocess.TimeoutExpired("git", 30), "git did not answer within 30 seconds"),
        ("--is-inside-work-tree", subprocess.CompletedProcess(["git"], 0, "", ""), "not a git work tree"),
        ("--is-shallow-repository", subprocess.TimeoutExpired("git", 30), "git did not answer within 30 seconds"),
        ("--is-shallow-repository", failed("fatal: unknown option\n"), "a shallow clone: its history is cut"),
        (
            "--is-shallow-repository",
            subprocess.CompletedProcess(["git"], 0, "", ""),
            "a shallow clone: its history is cut",
        ),
        ("--verify", subprocess.TimeoutExpired("git", 30), "git did not answer within 30 seconds"),
    ],
)
def test_each_question_before_the_log_has_its_reason_when_it_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, word: str, answer: object, said: str
) -> None:
    root = git_repo(tmp_path)
    commit(root, "one", "2026-12-06T10:00:00+00:00")
    answering(monkeypatch, word, answer)
    assert could_not_say(root) == said.replace("30", str(jr._GIT_TIMEOUT))


@needs_git
def test_a_tag_record_that_does_not_parse_and_a_tag_with_no_tagger_are_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = git_repo(tmp_path)
    commit(root, "one", "2026-12-06T10:00:00+00:00")
    at = int(datetime(2026, 12, 6, 10, tzinfo=UTC).timestamp())
    records = [f"refs/tags/good\0commit\0\0{at}", "refs/tags/two\0fields", f"refs/tags/old-style\0tag\0\0{at}", ""]
    answering(monkeypatch, "for-each-ref", subprocess.CompletedProcess(["git"], 0, "\n".join(records), ""))
    found, unread_items = jr.read_default_branch(root, PAST)
    assert [t["name"] for t in found["tags"]] == ["good"]
    assert unread_items == [
        {"what": "a tag", "why": "its record in git's list does not parse"},
        {"what": "the tag old-style", "why": "it has no date: an annotated tag with no tagger"},
    ]


@needs_git
def test_a_tag_named_like_a_branch_keeps_its_own_name(tmp_path: Path) -> None:
    root = git_repo(tmp_path)
    commit(root, "one", "2026-12-06T10:00:00+00:00")
    git(root, "tag", "main")
    git(root, "tag", "heads/main")
    assert [t["name"] for t in branch_of(root)["tags"]] == ["heads/main", "main"]


@needs_git
@pytest.mark.parametrize(
    ("answer", "said"),
    [
        (subprocess.CompletedProcess(["git"], 128, "", "fatal: index file corrupt\n"), "fatal: index file corrupt"),
        (subprocess.TimeoutExpired("git", 30), f"no answer within {jr._GIT_TIMEOUT} seconds"),
    ],
)
def test_a_tracked_question_git_cannot_answer_is_refused_and_never_read_as_not_tracked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: object, said: str
) -> None:
    root = git_repo(tmp_path, {NEW: session(entry()), ".temp/.gitignore": "# ignores nothing\n", FACTS: "older\n"})
    answering(monkeypatch, "ls-files", answer)
    why = f"git could not say whether {FACTS} is ignored: {said}"
    assert run(root) == (2, "", f"journal rollup: refused: {why}\n")
    assert (root / FACTS).read_bytes() == b"older\n"


def test_a_temporary_file_that_cannot_be_made_is_exit_two(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_repo(tmp_path, {NEW: session(entry())})

    def refused(*args: object, **kwargs: object) -> None:
        raise PermissionError(13, "the folder cannot be written")

    monkeypatch.setattr(jr.tempfile, "NamedTemporaryFile", refused)
    code, out, err = run(root)
    assert (code, out) == (2, "") and err.startswith("journal rollup: cannot write ") and "PermissionError" in err
    assert list((root / FACTS).parent.iterdir()) == []


# --------------------------------------------------------------------------- the automated review's two findings
def test_a_framework_toml_that_cannot_be_looked_at_is_exit_two_and_never_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_repo(tmp_path, {NEW: session(entry())})
    refuse(monkeypatch, "stat", "framework.toml")
    code, out, err = run(root)
    assert (code, out) == (2, "") and err.startswith("journal rollup: cannot read ")
    assert "framework.toml" in err and "PermissionError" in err and err.count("\n") == 1
    assert not (root / ".temp").exists()


def test_a_root_that_cannot_be_looked_at_is_exit_two(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_repo(tmp_path / "the-root", {NEW: session(entry())})
    refuse(monkeypatch, "stat", root.name)
    code, out, err = run(root)
    assert (code, out) == (2, "") and err.startswith("journal rollup: cannot read ")
    assert "PermissionError" in err and err.count("\n") == 1
    assert not (root / ".temp").exists()


def test_a_ticket_id_over_the_limit_names_no_ticket_and_is_cut_and_marked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    day = "2026-12-01-"
    longest = day + "a" * (jr.LINE_TEXT_MAX - len(day))
    over = longest + "a"
    assert (len(longest), len(over)) == (jr.LINE_TEXT_MAX, jr.LINE_TEXT_MAX + 1)
    line = f"**Board:** [fits]({longest}.md), [over](../../plan/board/{over}.md)"
    root = make_repo(tmp_path, {NEW: session(entry(by=f"**By:** @ada · **Agent:** x\n{line}"))})
    opened: list[str] = []
    real = Path.read_bytes

    def recording(self: Path) -> bytes:
        opened.append(self.name)
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", recording)
    assert run(root)[0] == 0
    facts = facts_of(root)
    (found,) = facts["work"][0]["entries"]
    assert found["board"]["tickets"] == [longest]  # the limit itself is still a ticket's id
    assert found["board"]["other"] == [f"../../plan/board/{over}.md"[: jr.LINE_TEXT_MAX]]
    assert found["cut"] is True
    assert f"{over}.md" not in opened
    assert over not in json.dumps(facts)


# -------------------------------------------------------------------------
# issue #464: what Copilot found in HogNoise's update to 0.15.2
@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="a named pipe is a POSIX thing")
def test_a_named_pipe_with_a_session_file_s_name_is_named_and_never_waited_on(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {GOOD: session(entry())})
    os.mkfifo(root / BAD)
    assert unread(after_reading(root)) == {BAD: "not a regular file"}


@needs_git
def test_a_gitignore_that_ignores_only_the_facts_file_is_refused(tmp_path: Path) -> None:
    """The drafts and temporary files the skill writes beside ``facts.json`` would be tracked."""
    root = git_repo(tmp_path, {NEW: session(entry()), ".temp/.gitignore": "facts.json\n"})
    with pytest.raises(jr.Refused) as refused:
        jr.write_check(root, PAST)
    folder = FACTS.rpartition("/")[0]
    assert str(refused.value) == f"{folder}/ is not ignored by git; .temp/.gitignore is there and does not ignore it"
