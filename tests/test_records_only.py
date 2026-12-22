"""
Framework: tests for tools/records_only.py (does a pull request change only records, so CI may skip the tests step).
Package: tests/test_records_only

The parser and the rule are tested on values. ``main`` runs over a ``framework.toml`` in ``tmp_path`` with a fake
runner standing in for git, which records its calls, so "git is not run" is asserted and not assumed. The last three
cases run the real git in ``tmp_path``, and read nothing outside it.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import framework_config as fc  # noqa: E402
import records_only as ro  # noqa: E402
from pins import proven  # noqa: E402

# Every input of these tests is a managed file and they read nothing a repository wrote: where the lock says
# those files are the release's, the release has run them (Docs/standards/testing.md).
pytestmark = proven("tests/test_records_only.py")

NUL = bytes([0])
ID_A = "a" * 40
ID_B = "b" * 40
BASE = "1" * 40
HEAD = "2" * 40
DIRS = ("Docs/journal", "Docs/plan", "Docs/handoffs")
FILE = "100644"
NONE = "000000"


def raw(status: str, *paths: str | bytes, old: str = FILE, new: str = FILE) -> bytes:
    """One entry of ``git diff --raw -z``, as git writes it."""
    head = f":{old} {new} {ID_A} {ID_B} {status}".encode("ascii")
    parts = [p if isinstance(p, bytes) else p.encode("utf-8") for p in paths]
    return head + NUL + b"".join(p + NUL for p in parts)


def added(path: str | bytes, new: str = FILE) -> bytes:
    return raw("A", path, old=NONE, new=new)


def entries(stream: bytes) -> list[ro.Entry]:
    found, reason = ro.parse_raw(stream)
    assert reason is None, reason
    return found


# --------------------------------------------------------------------------- the parser
def test_one_entry_is_read_with_its_modes_its_letter_and_its_path() -> None:
    assert entries(raw("M", "Docs/journal/a.md")) == [ro.Entry(FILE, FILE, "M", ("Docs/journal/a.md",))]


def test_several_entries_are_read_in_order() -> None:
    stream = raw("M", "Docs/journal/a.md") + added("Docs/plan/board/b.md") + raw("D", "x.py", new=NONE)
    assert [(e.status, e.paths) for e in entries(stream)] == [
        ("M", ("Docs/journal/a.md",)),
        ("A", ("Docs/plan/board/b.md",)),
        ("D", ("x.py",)),
    ]


@pytest.mark.parametrize("status", ["R100", "C100", "R087"])
def test_a_rename_and_a_copy_carry_two_paths(status: str) -> None:
    found = entries(raw(status, "Docs/journal/old.md", "Docs/journal/new.md"))
    assert found == [ro.Entry(FILE, FILE, status[0], ("Docs/journal/old.md", "Docs/journal/new.md"))]


@pytest.mark.parametrize("path", ["Docs/journal/a b.md", "Docs/journal/a\nb.md", "Docs/journal/-x.md", " lead.md"])
def test_a_path_with_a_space_a_newline_or_a_leading_dash_is_one_path(path: str) -> None:
    # nothing in the parser splits on whitespace: the NUL is the only separator
    assert entries(raw("M", path))[0].paths == (path,)


def test_an_empty_stream_is_no_entry_and_no_fault() -> None:
    assert ro.parse_raw(b"") == ([], None)


@pytest.mark.parametrize(
    "stream",
    [
        raw("M", "Docs/journal/a.md")[:-1],  # ends inside the path
        raw("M", "Docs/journal/a.md")[:20],  # ends inside the header
        f":{FILE} {FILE} {ID_A} {ID_B} M".encode("ascii") + NUL,  # an entry with no path
        f":{FILE} {FILE} {ID_A} {ID_B} M".encode("ascii") + NUL + NUL,  # an empty path
        raw("R100", "Docs/journal/old.md"),  # a rename with one path missing
        raw("R100", "Docs/journal/old.md") + raw("M", "Docs/journal/a.md"),  # ... and another entry after it
        raw("M", b"Docs/journal/" + bytes([0xFF, 0xFE]) + b".md"),  # a path that is not UTF-8
        b"Docs/journal/a.md" + NUL,  # a path with no header
        f":{FILE} {FILE} {ID_A} {ID_B} ".encode("ascii") + NUL + b"a.md" + NUL,  # no status letter
        f":{FILE}  {FILE} {ID_A} {ID_B} M".encode("ascii") + NUL + b"a.md" + NUL,  # two blanks, not one
        f":{FILE} {FILE} {ID_A} {ID_B} M".encode("ascii") + bytes([0xFF]) + NUL + b"a.md" + NUL,  # a header not ASCII
        NUL,
        raw("M100", "Docs/journal/a.md"),  # a score on a letter git writes none for
        raw("A1", "Docs/journal/a.md", old=NONE),
        raw("M extra", "Docs/journal/a.md"),  # more after the letter
        raw("R1000", "Docs/journal/a.md", "Docs/journal/b.md"),  # a score is at most three digits
        b"x" + raw("M", "Docs/journal/a.md"),  # more before the colon
    ],
)
def test_a_malformed_stream_gives_a_reason_and_raises_nothing(stream: bytes) -> None:
    found, reason = ro.parse_raw(stream)
    assert found == [] and reason


# --------------------------------------------------------------------------- the rule
def decide(stream: bytes, dirs: tuple[str, ...] = DIRS) -> ro.Verdict:
    return ro.decide(entries(stream), dirs)


@pytest.mark.parametrize(
    "stream",
    [
        raw("M", "Docs/journal/2026-12/2026-12-03-someone-0001.md"),
        added("Docs/plan/board/2026-12-03-a-row.md"),
        raw("M", "Docs/handoffs/CURRENT.md"),
    ],
)
def test_one_record_added_or_modified_is_records_only(stream: bytes) -> None:
    assert decide(stream) == ro.Verdict(True, 1, "")


def test_the_three_kinds_of_record_together_are_records_only() -> None:
    stream = raw("M", "Docs/journal/a.md") + added("Docs/plan/board/b.md") + raw("M", "Docs/handoffs/CURRENT.md")
    assert decide(stream) == ro.Verdict(True, 3, "")


def test_a_record_and_one_file_outside_is_not_and_names_that_file() -> None:
    verdict = decide(raw("M", "Docs/journal/a.md") + raw("M", "tools/check.py") + raw("M", "other.py"))
    assert verdict.records_only is False and verdict.count == 3
    assert verdict.reason == "'tools/check.py' is not under a records folder"  # the first entry that decided it


@pytest.mark.parametrize("path", ["Docs/journal/x.py", "Docs/plan/data.json", "Docs/handoffs/NOTES", "Docs/plan/a.md5"])
def test_a_file_that_is_not_markdown_under_a_records_folder_is_not_a_record(path: str) -> None:
    verdict = decide(raw("M", path))
    assert verdict.records_only is False and "is not a .md file" in verdict.reason


@pytest.mark.parametrize(
    ("stream", "word"),
    [
        (raw("D", "Docs/journal/a.md", new=NONE), "deleted"),
        (raw("R100", "Docs/journal/a.md", "Docs/journal/b.md"), "renamed"),
        (raw("C100", "Docs/journal/a.md", "Docs/journal/b.md"), "copied"),
        (raw("T", "Docs/journal/a.md", new="120000"), "type"),
        (raw("X", "Docs/journal/a.md"), "'X'"),
        (raw("U", "Docs/journal/a.md"), "'U'"),
    ],
)
def test_anything_but_an_added_or_modified_file_is_not_records_only(stream: bytes, word: str) -> None:
    verdict = decide(stream)
    assert verdict.records_only is False and word in verdict.reason, verdict.reason


@pytest.mark.parametrize(
    "stream",
    [
        added("Docs/journal/link.md", new="120000"),  # a symbolic link
        added("Docs/journal/sub.md", new="160000"),  # a submodule
        added("Docs/journal/run.md", new="100755"),  # an executable file
        raw("M", "Docs/journal/run.md", new="100755"),  # made executable
        raw("M", "Docs/journal/run.md", old="100755"),  # was executable
        raw("M", "Docs/journal/a.md", old=NONE),  # a modified file has an old mode
        raw("A", "Docs/journal/a.md"),  # an added one has none
    ],
)
def test_a_link_a_submodule_and_an_executable_file_are_not_records(stream: bytes) -> None:
    verdict = decide(stream)
    assert verdict.records_only is False and "ordinary file" in verdict.reason, verdict.reason


@pytest.mark.parametrize(
    "path",
    [
        "Docs/journalx/a.md",  # whole segments
        "docs/journal/a.md",  # exact case
        "payload/Docs/journal/a.md",
        "Docs/journal.md",
        "Docs/a.md",
        "a.md",
        "Docs/standards/python.md",
    ],
)
def test_a_markdown_file_outside_the_records_folders_is_not_a_record(path: str) -> None:
    verdict = decide(raw("M", path))
    assert verdict.records_only is False and verdict.reason == f"'{path}' is not under a records folder"


def test_another_folder_named_in_records_dirs_holds_records_and_the_default_ones_then_do_not() -> None:
    assert decide(raw("M", "notes/a.md"), ("notes",)).records_only is True
    assert decide(raw("M", "Docs/journal/a.md"), ("notes",)).records_only is False


def test_an_empty_records_dirs_turns_the_skip_off() -> None:
    verdict = decide(raw("M", "Docs/journal/a.md"), ())
    assert verdict.records_only is False and "records_dirs is empty" in verdict.reason


def test_no_entry_is_not_records_only() -> None:
    verdict = ro.decide([], DIRS)
    assert verdict == ro.Verdict(False, 0, "the diff names no file")


@pytest.mark.parametrize("path", ["Docs/journal/a b.md", "Docs/journal/a\nb.md", "Docs/journal/-x.md"])
def test_an_odd_name_under_a_records_folder_is_still_a_record(path: str) -> None:
    assert decide(raw("M", path)).records_only is True


def test_a_name_that_is_not_ascii_is_a_record_and_a_refused_one_is_printed_as_ascii() -> None:
    name = "Docs/journal/caf" + chr(0xE9) + ".md"
    assert decide(raw("M", name)).records_only is True
    reason = decide(raw("M", "caf" + chr(0xE9) + "\n::error::x.md")).reason
    assert reason.isascii() and "\n" not in reason and "is not under a records folder" in reason


# --------------------------------------------------------------------------- the run
def framework(tmp_path: Path, docs: str = "") -> Path:
    modules = "\n".join(f'{m} = "{"on" if m == "core" else "off"}"' for m in fc.MODULES if m not in fc.OPTIONAL_MODULES)
    text = f'[framework]\ntemplate_version = "0.12.1"\n\n[modules]\n{modules}\n\n[harnesses]\nenabled = []\n'
    text += "\n[checks]\nhandoff_max_lines = 150\n" + docs
    (tmp_path / "framework.toml").write_text(text, encoding="utf-8")
    return tmp_path


class Git:
    """A fake runner: answers every call with ``code`` and ``out``, or raises ``error``, and keeps the calls."""

    def __init__(self, out: bytes = b"", code: int = 0, error: BaseException | None = None, said: bytes = b"") -> None:
        self.out, self.code, self.error, self.said = out, code, error, said
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str]) -> tuple[int, bytes, bytes]:
        self.calls.append(argv)
        if self.error is not None:
            raise self.error
        return self.code, self.out, self.said


@pytest.fixture
def commits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BASE", BASE)
    monkeypatch.setenv("HEAD", HEAD)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)


def run(root: Path, git: Git, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = ro.main(["--root", str(root)], run=git)
    return code, capsys.readouterr().out


def test_a_records_only_diff_prints_true_with_its_count(tmp_path: Path, commits, capsys) -> None:
    git = Git(raw("M", "Docs/journal/a.md") + added("Docs/plan/board/b.md") + raw("M", "Docs/handoffs/CURRENT.md"))
    assert run(framework(tmp_path), git, capsys) == (0, "records only: true (3 paths)\n")
    asked = ["git", "-C", str(tmp_path), "diff", "--raw", "-z", "--no-abbrev", "--ignore-submodules=none"]
    # the branch against its merge base, then the base against what is checked out and tested
    assert git.calls == [[*asked, f"{BASE}...{HEAD}", "--"], [*asked, BASE, "HEAD", "--"]]


def test_one_record_is_one_path(tmp_path: Path, commits, capsys) -> None:
    assert run(framework(tmp_path), Git(raw("M", "Docs/journal/a.md")), capsys) == (0, "records only: true (1 path)\n")


def test_a_diff_with_code_prints_false_and_the_file_that_decided_it(tmp_path: Path, commits, capsys) -> None:
    git = Git(raw("M", "Docs/journal/a.md") + raw("M", "tools/check.py"))
    want = "records only: false: 'tools/check.py' is not under a records folder\n"
    assert run(framework(tmp_path), git, capsys) == (0, want)


def test_an_empty_diff_is_false(tmp_path: Path, commits, capsys) -> None:
    assert run(framework(tmp_path), Git(b""), capsys) == (0, "records only: false: the diff names no file\n")


def test_a_malformed_stream_is_false_never_an_exception(tmp_path: Path, commits, capsys) -> None:
    code, out = run(framework(tmp_path), Git(raw("M", "Docs/journal/a.md")[:-1]), capsys)
    assert code == 0 and out.startswith("records only: false: git's answer could not be read: ")


def test_the_printed_line_is_one_line_of_ascii_whatever_a_file_is_called(tmp_path: Path, commits, capsys) -> None:
    name = "x" + chr(0xE9) + "\n::error::boom.md"
    code, out = run(framework(tmp_path), Git(raw("M", name)), capsys)
    assert code == 0 and out.isascii() and out.count("\n") == 1 and out.endswith("is not under a records folder\n")


@pytest.mark.parametrize("name", ["BASE", "HEAD"])
@pytest.mark.parametrize("value", [None, "", "--output=x", "main", "1" * 39, "1" * 41, "g" * 40, "1" * 40 + "\n"])
def test_a_base_or_head_that_is_not_a_commit_id_is_false_and_git_is_not_run(
    tmp_path: Path, commits, capsys, monkeypatch: pytest.MonkeyPatch, name: str, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    git = Git(raw("M", "Docs/journal/a.md"))
    code, out = run(framework(tmp_path), git, capsys)
    assert code == 0 and out == f"records only: false: {name} is not a commit id\n"
    assert git.calls == []


def test_a_sha256_commit_id_is_accepted(tmp_path: Path, commits, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BASE", "A" * 64)
    assert run(framework(tmp_path), Git(raw("M", "Docs/journal/a.md")), capsys)[1] == "records only: true (1 path)\n"


@pytest.mark.parametrize(
    ("git", "reason"),
    [
        (Git(code=128), "git diff exited 128"),
        # a shallow checkout has no base: git's first line says so, as ASCII and one line, whatever it holds
        (Git(code=128, said=b"fatal: bad object 1111\nmore\n"), "git diff exited 128: 'fatal: bad object 1111'"),
        (Git(code=128, said=b"\n::error::x" + bytes([0xFF]) + b"\n"), "git diff exited 128: '::error::x\\ufffd'"),
        (Git(code=128, said=b"e" * 500), "git diff exited 128: '" + "e" * 200 + "'"),
        (Git(raw("M", "Docs/journal/a.md"), code=1), "git diff exited 1"),  # its output is not read
        (Git(error=FileNotFoundError("git")), "git is not installed"),
        (Git(error=subprocess.TimeoutExpired("git", 60)), "git did not answer in 60 seconds"),
        (Git(error=PermissionError("denied")), "git could not be run (PermissionError)"),
    ],
)
def test_each_way_git_fails_is_false_with_its_own_reason(
    tmp_path: Path, commits, capsys, git: Git, reason: str
) -> None:
    assert run(framework(tmp_path), git, capsys) == (0, f"records only: false: {reason}\n")


def test_records_dirs_names_the_folders(tmp_path: Path, commits, capsys) -> None:
    root = framework(tmp_path, '\n[docs]\nrecords_dirs = ["notes"]\n')
    assert run(root, Git(raw("M", "notes/a.md")), capsys)[1] == "records only: true (1 path)\n"
    assert "false" in run(root, Git(raw("M", "Docs/journal/a.md")), capsys)[1]


def test_an_empty_records_dirs_is_false_and_git_is_not_run(tmp_path: Path, commits, capsys) -> None:
    git = Git(raw("M", "Docs/journal/a.md"))
    code, out = run(framework(tmp_path, "\n[docs]\nrecords_dirs = []\n"), git, capsys)
    assert (code, out) == (0, "records only: false: records_dirs is empty, so nothing is a record\n")
    assert git.calls == []


@pytest.mark.parametrize("value", ['["."]', '["../x"]', '["/abs"]', '"Docs/journal"'])
def test_a_records_dirs_the_loader_refuses_is_false_with_exit_0(tmp_path: Path, commits, capsys, value: str) -> None:
    git = Git(raw("M", "Docs/journal/a.md"))
    code, out = run(framework(tmp_path, f"\n[docs]\nrecords_dirs = {value}\n"), git, capsys)
    assert code == 0 and out.startswith("records only: false: framework.toml could not be read") and git.calls == []


def test_a_missing_or_malformed_framework_file_is_false_with_exit_0(tmp_path: Path, commits, capsys) -> None:
    git = Git(raw("M", "Docs/journal/a.md"))
    assert run(tmp_path, git, capsys)[1].startswith("records only: false: framework.toml could not be read")
    (tmp_path / "framework.toml").write_text("[framework\n", encoding="utf-8")
    code, out = run(tmp_path, git, capsys)
    assert code == 0 and out.startswith("records only: false: framework.toml could not be read") and git.calls == []


def test_the_verdict_is_appended_to_the_github_output_file(
    tmp_path: Path, commits, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "out.txt"
    output.write_bytes(b"earlier=1\n")
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    assert run(framework(tmp_path), Git(raw("M", "Docs/journal/a.md")), capsys)[0] == 0
    assert run(framework(tmp_path), Git(raw("M", "x.py")), capsys)[0] == 0
    # the bytes, not the text: a line that ended in CR LF on Windows would be read back as LF and hide it
    assert output.read_bytes() == b"earlier=1\nrecords_only=true\nrecords_only=false\n"


def test_nothing_is_written_when_github_output_is_not_set_or_empty(
    tmp_path: Path, commits, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = sorted(p.name for p in tmp_path.iterdir())
    assert run(framework(tmp_path), Git(raw("M", "Docs/journal/a.md")), capsys)[0] == 0
    monkeypatch.setenv("GITHUB_OUTPUT", "")
    assert run(tmp_path, Git(raw("M", "Docs/journal/a.md")), capsys)[0] == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted({*before, "framework.toml"})


def test_a_github_output_that_cannot_be_written_is_exit_2(
    tmp_path: Path, commits, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "no-such-folder" / "out.txt"))
    code = ro.main(["--root", str(framework(tmp_path))], run=Git(raw("M", "Docs/journal/a.md")))
    captured = capsys.readouterr()
    assert code == 2 and captured.out == "records only: true (1 path)\n"
    assert "GITHUB_OUTPUT" in captured.err and "could not be written" in captured.err
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path))  # a folder
    assert ro.main(["--root", str(tmp_path)], run=Git(raw("M", "Docs/journal/a.md"))) == 2


def test_the_real_runner_gives_gits_exit_code_and_bytes(tmp_path: Path) -> None:
    code, out, said = ro.run_git(["git", "--version"])
    assert code == 0 and out.startswith(b"git version") and said == b""
    code, out, said = ro.run_git(["git", "-C", str(tmp_path), "diff", "--raw", "-z", f"{BASE}...{HEAD}"])
    assert code != 0 and said


# --------------------------------------------------------------------------- real git, in tmp_path
def git(repo: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    identity = ["-c", "user.name=Test Person", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false"]
    done = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.autocrlf=false", "-c", "core.hooksPath=", *identity, *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def write(repo: Path, relative: str, text: str) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    made = tmp_path / "repo"
    made.mkdir()
    framework(made)
    git(made, "init", "-q", "-b", "main")
    write(made, "Docs/journal/a.md", "one\n")
    write(made, "tools/x.py", "x = 1\n")
    git(made, "add", "-A")
    git(made, "commit", "-q", "-m", "first")
    git(made, "switch", "-q", "-c", "work")
    return made


def verdict_of(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], merged: bool = True
) -> str:
    """The tool's line for the branch ``work`` against ``main``, with the merge of the two checked out, as a pull
    request's job has it; ``merged`` false leaves the checkout where the test put it."""
    monkeypatch.setenv("BASE", git(repo, "rev-parse", "main"))
    monkeypatch.setenv("HEAD", git(repo, "rev-parse", "work"))
    if merged:
        git(repo, "switch", "-q", "--detach", "main")
        git(repo, "merge", "-q", "--no-ff", "-m", "the merge the job tests", "work")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        monkeypatch.delenv(
            name
        )  # the tool's own runner reads the environment: a hook's GIT_DIR names another repository
    assert ro.main(["--root", str(repo)]) == 0
    return capsys.readouterr().out


def test_real_git_a_branch_that_changes_one_record_is_records_only(repo: Path, monkeypatch, capsys) -> None:
    write(repo, "Docs/journal/a.md", "one\ntwo\n")
    write(repo, "Docs/plan/board/a ticket.md", "new\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "records")
    assert verdict_of(repo, monkeypatch, capsys) == "records only: true (2 paths)\n"


def test_real_git_a_branch_that_also_changes_code_is_not(repo: Path, monkeypatch, capsys) -> None:
    write(repo, "Docs/journal/a.md", "one\ntwo\n")
    write(repo, "tools/x.py", "x = 2\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "both")
    assert verdict_of(repo, monkeypatch, capsys) == "records only: false: 'tools/x.py' is not under a records folder\n"


def test_real_git_a_base_branch_that_moved_adds_nothing(repo: Path, monkeypatch, capsys) -> None:
    write(repo, "Docs/journal/a.md", "one\ntwo\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "a record")
    git(repo, "switch", "-q", "main")
    write(repo, "tools/y.py", "y = 1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "main moved on")
    assert verdict_of(repo, monkeypatch, capsys) == "records only: true (1 path)\n"  # the three dots: the merge base


def test_real_git_a_deleted_and_a_renamed_record_run_the_suite(repo: Path, monkeypatch, capsys) -> None:
    git(repo, "mv", "Docs/journal/a.md", "Docs/journal/b.md")
    git(repo, "commit", "-q", "-m", "renamed")
    out = verdict_of(repo, monkeypatch, capsys)
    assert out.startswith("records only: false: ") and ("renamed" in out or "deleted" in out), out


# --------------------------------------------------------------------------- the review's cases
def test_a_refused_path_is_shown_cut_to_200_characters(tmp_path: Path, commits, capsys) -> None:
    long_name = "x" * 5000 + ".py"
    code, out = run(framework(tmp_path), Git(raw("M", long_name)), capsys)
    assert code == 0 and out == f"records only: false: '{'x' * 200}...' is not under a records folder\n"


def test_a_framework_file_that_is_a_folder_or_not_utf8_is_false_with_exit_0(tmp_path: Path, commits, capsys) -> None:
    git = Git(raw("M", "Docs/journal/a.md"))
    (tmp_path / "framework.toml").mkdir()
    code, out = run(tmp_path, git, capsys)
    assert code == 0 and out.startswith("records only: false: framework.toml could not be read")
    (tmp_path / "framework.toml").rmdir()
    (tmp_path / "framework.toml").write_bytes(bytes([0xFF, 0xFE, 0x00]))
    code, out = run(tmp_path, git, capsys)
    assert code == 0 and out.startswith("records only: false: framework.toml could not be read") and git.calls == []


#: A stand-in for git that starts its own child, as git's wrapper on Windows starts git: the child beats a heartbeat
#: into a file, and the parent waits on it far longer than any limit.
_PARENT = """
import subprocess, sys, time
subprocess.Popen([sys.executable, sys.argv[1], sys.argv[2]])
time.sleep(45)
"""
_CHILD = """
import sys, time
ends = time.time() + 45  # by itself, so a runner that lost its limit fails this test and does not hang it
while time.time() < ends:
    open(sys.argv[1], "w").write(str(time.time()))
    time.sleep(0.1)
"""


def test_the_real_runner_stops_at_its_limit_and_ends_the_whole_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the review's probe: with the limit at 0.2 s a slow git came back after 3.5 s, because the kill reached git's
    # wrapper and not git. A runner with no limit at all comes back after the stand-ins' 45 s without raising.
    import time

    parent, child, beat = tmp_path / "parent.py", tmp_path / "child.py", tmp_path / "beat"
    parent.write_text(_PARENT, encoding="utf-8")
    child.write_text(_CHILD, encoding="utf-8")
    monkeypatch.setattr(ro, "GIT_TIMEOUT", 3)
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        ro.run_git([sys.executable, str(parent), str(child), str(beat)])
    assert time.monotonic() - started < 30, "the limit did not hold"
    assert beat.exists(), "the child never started, so the test proves nothing"
    time.sleep(0.5)  # a beat already in flight may land once
    stamp = beat.read_text(encoding="utf-8")
    time.sleep(1.0)  # ten beats, were it alive
    assert beat.read_text(encoding="utf-8") == stamp, "the child outlived the limit"


# --------------------------------------------------------------------------- the automated review's cases
@pytest.mark.parametrize(
    "name", ["Docs/journal/NOTES.MD", "Docs/journal/notes.Md", "Docs/plan/a.b.mD", "Docs/journal/.MD"]
)
def test_a_suffix_in_any_case_is_a_record_since_the_docs_check_reads_it(name: str) -> None:
    # check_docs reads a file ending in .md in any case, so the docs check judges this one as it judges a.md
    assert decide(raw("M", name)) == ro.Verdict(True, 1, "")
    assert decide(added(name)) == ro.Verdict(True, 1, "")


@pytest.mark.parametrize("name", ["Docs/journal/notes.MD.txt", "Docs/journal/notes.mdx", "Docs/plan/a.MD5"])
def test_a_name_that_only_holds_md_in_another_case_is_not_a_record(name: str) -> None:
    verdict = decide(raw("M", name))
    assert verdict.records_only is False and "is not a .md file" in verdict.reason


def test_real_git_a_record_added_with_an_upper_case_suffix_is_records_only(repo: Path, monkeypatch, capsys) -> None:
    write(repo, "Docs/journal/NOTES.MD", "notes\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "a record")
    assert verdict_of(repo, monkeypatch, capsys) == "records only: true (1 path)\n"


def test_real_git_a_case_only_rename_of_a_record_runs_the_suite(repo: Path, monkeypatch, capsys) -> None:
    # readme.md to README.MD: on a case-insensitive disk (Windows) git mv renames in place, and git records a rename
    write(repo, "Docs/journal/readme.md", "notes\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "a record")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "--ff-only", "work")
    git(repo, "switch", "-q", "work")
    git(repo, "mv", "Docs/journal/readme.md", "Docs/journal/README.MD")
    git(repo, "commit", "-q", "-m", "renamed in case only")
    assert git(repo, "ls-files", "Docs/journal") == "Docs/journal/README.MD\nDocs/journal/a.md"
    assert verdict_of(repo, monkeypatch, capsys) == "records only: false: 'Docs/journal/README.MD' is renamed\n"


class GitInTurn:
    """A fake runner that answers its first call with the first stream, its second with the second."""

    def __init__(self, *outs: bytes) -> None:
        self.outs, self.calls = list(outs), []

    def __call__(self, argv: list[str]) -> tuple[int, bytes, bytes]:
        self.calls.append(argv)
        return 0, self.outs[len(self.calls) - 1], b""


def test_a_checkout_that_differs_from_the_branch_decides(tmp_path: Path, commits, capsys) -> None:
    record = raw("M", "Docs/journal/a.md")
    git = GitInTurn(record, raw("M", "tests/data/a.md"))
    said = "records only: false: in the checkout the job tests, 'tests/data/a.md' is not under a records folder\n"
    assert run(framework(tmp_path), git, capsys) == (0, said)
    git = GitInTurn(record, b"")  # the base already holds the branch's change
    assert run(tmp_path, git, capsys) == (
        0,
        "records only: false: in the checkout the job tests, the diff names no file\n",
    )
    git = GitInTurn(raw("M", "tools/x.py"), record)  # the branch alone decides a false, and git is asked once
    assert run(tmp_path, git, capsys)[1].startswith("records only: false: 'tools/x.py'") and len(git.calls) == 1


def test_real_git_a_record_the_base_moved_under_the_tests_runs_the_suite(repo: Path, monkeypatch, capsys) -> None:
    # the branch edits a record; meanwhile the base renamed that record to a place a test reads. The branch's diff
    # is one record, and the merge the job tests carries the edit into the renamed file.
    write(repo, "Docs/journal/a.md", "one\n" + "kept\n" * 20)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "long enough for git to follow a rename")
    git(repo, "branch", "-f", "main")
    write(repo, "Docs/journal/a.md", "ONE\n" + "kept\n" * 20)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "a record")
    git(repo, "switch", "-q", "main")
    (repo / "tests/data").mkdir(parents=True)
    git(repo, "mv", "Docs/journal/a.md", "tests/data/a.md")
    git(repo, "commit", "-q", "-m", "the base moves the record")
    out = verdict_of(repo, monkeypatch, capsys)
    assert out.startswith("records only: false: in the checkout the job tests, "), out
    assert (repo / "tests/data/a.md").read_text(encoding="utf-8").startswith("ONE"), "git did not carry the edit"


def test_real_git_a_checkout_of_the_branch_itself_is_false_once_the_base_moved(repo: Path, monkeypatch, capsys) -> None:
    write(repo, "Docs/journal/a.md", "one\ntwo\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "a record")
    assert verdict_of(repo, monkeypatch, capsys, merged=False) == "records only: true (1 path)\n"
    git(repo, "switch", "-q", "main")
    write(repo, "tools/y.py", "y = 1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "main moved on")
    git(repo, "switch", "-q", "work")
    out = verdict_of(repo, monkeypatch, capsys, merged=False)
    assert out == "records only: false: in the checkout the job tests, 'tools/y.py' is deleted\n"


def test_real_git_a_submodule_set_to_ignore_all_is_still_seen(repo: Path, monkeypatch, capsys) -> None:
    # with ignore = all git leaves a moved submodule out of a diff unless it is told to ignore none
    first = git(repo, "rev-parse", "HEAD")
    write(repo, ".gitmodules", '[submodule "sub"]\n\tpath = sub\n\turl = ./sub\n\tignore = all\n')
    git(repo, "add", ".gitmodules")
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{first},sub")
    git(repo, "commit", "-q", "-m", "a submodule")
    git(repo, "branch", "-f", "main")
    second = git(repo, "rev-parse", "HEAD")
    write(repo, "Docs/journal/a.md", "one\ntwo\n")
    git(repo, "add", "Docs/journal/a.md")
    git(repo, "update-index", "--cacheinfo", f"160000,{second},sub")
    git(repo, "commit", "-q", "-m", "a record, and the submodule moved")
    out = verdict_of(repo, monkeypatch, capsys, merged=False)
    assert out.startswith("records only: false: 'sub' is not an ordinary file"), out


@pytest.mark.parametrize("name", ["Docs/journal/" + "#" + "#[error]x.py", "#" + "#[add-mask]tools/x.py"])
def test_a_log_command_marker_in_a_name_or_in_what_git_said_is_broken_up(
    tmp_path: Path, commits, capsys, name: str
) -> None:
    marker = "#" + "#["
    code, out = run(framework(tmp_path), Git(raw("M", name)), capsys)
    assert code == 0 and out.startswith("records only: false: ") and marker not in out and "x23[" in out
    code, out = run(tmp_path, Git(code=128, said=f"fatal: {name}".encode()), capsys)
    assert code == 0 and "git diff exited 128" in out and marker not in out


def test_a_program_that_is_not_installed_is_file_not_found() -> None:
    with pytest.raises(FileNotFoundError):
        ro.run_git(["definitely-not-a-program-xyz", "--version"])
