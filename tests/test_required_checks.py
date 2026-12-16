"""
Framework: tests for tools/required_checks.py (the ruleset that names the checks a merge requires).
Package: tests/test_required_checks

Every case runs over a ruleset file in ``tmp_path`` and a fake runner for ``git`` and ``gh``, injected into ``main``
as ``run``: no forge and no network. The live ruleset is ``required_checks_ruleset.json`` beside this file: a real
answer of the forge to a read of a ruleset by its id, unedited but for ``source`` and ``_links``, which are rewritten
to a made-up repository. The cases of the tool's own runner start a real child process, and nothing else does.
"""

from __future__ import annotations

import copy
import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import process_watch as pw  # noqa: E402
import required_checks as rc  # noqa: E402
from pins import proven  # noqa: E402

# Every input of these tests is a managed file and they read nothing a repository wrote: where the lock says
# those files are the release's, the release has run them (Docs/standards/testing.md).
pytestmark = proven("tests/test_required_checks.py", "tests/process_watch.py")

LIVE_TEXT = (Path(__file__).parent / "required_checks_ruleset.json").read_text(encoding="utf-8")
LIVE = json.loads(LIVE_TEXT)
NAME = "default branch: required checks"
FILE = {
    "name": NAME,
    "target": "branch",
    "enforcement": "active",
    "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
    "bypass_actors": [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "pull_request"}],
    "rules": [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {
            "type": "required_status_checks",
            "parameters": {
                "strict_required_status_checks_policy": False,
                "required_status_checks": [
                    {"context": "ubuntu-latest"},
                    {"context": "windows-latest"},
                    {"context": "commit messages"},
                ],
            },
        },
    ],
}
FILE_TEXT = json.dumps(FILE, indent=2) + "\n"
SHA = "a" * 40
PR_SHA = "b" * 40
OURS = {"headRepositoryOwner": {"login": "acme"}, "headRepository": {"name": "widget"}}  # this repository's branch
LEGS = "ubuntu-latest\nwindows-latest\ncommit messages\n"
LISTED = json.dumps({"id": 28882282, "name": NAME}) + "\n"
REPO_PATH = "repos/acme/widget"


def http(status: int, message: str = "Not Found") -> tuple[int, str, str]:
    """What ``gh api`` gives for a refusal: exit 1, the body on standard output, its own line on standard error."""
    return (1, json.dumps({"message": message}), f"gh: {message} (HTTP {status})\n")


class Forge:
    """A fake runner for ``git`` and ``gh``. Each answer is a string (exit 0 with that output), a ``(code, output,
    error)`` triple, an exception to raise, or a list of those, given one a call with the last one repeated."""

    def __init__(self, **answers: object) -> None:
        self.answers: dict[str, object] = {
            "origin": "https://github.com/acme/widget.git\n",
            "branch": "main\n",
            "list": LISTED,
            "ruleset": LIVE_TEXT,
            "default": "main\n",
            "pr": "[]\n",
            "commit": SHA + "\n",
            "runs": LEGS,
            "toplevel": None,  # None: the folder git was run in, as the top of its repository
            "post": LIVE_TEXT,
            "put": LIVE_TEXT,
            "branch_rules": "[]\n",
        }
        self.answers.update(answers)
        self.calls: list[tuple[list[str], dict]] = []

    def key(self, argv: list[str]) -> str:
        if argv[0] == "git":
            if "rev-parse" in argv:
                return "toplevel"
            return "origin" if "remote" in argv else "branch"
        if argv[:3] == ["gh", "pr", "list"]:
            return "pr"
        assert argv[:2] == ["gh", "api"], argv
        if "-X" in argv:
            return argv[argv.index("-X") + 1].lower()
        path = next(a for a in argv[2:] if a.startswith("repos/"))
        if path.endswith("/check-runs"):
            return "runs"
        if "/commits/" in path:
            return "commit"
        if "/rules/branches/" in path:
            return "branch_rules"
        if "/rulesets?" in path:
            return "list"
        if "/rulesets/" in path:
            return "ruleset"
        assert path == REPO_PATH, path
        return "default"

    def __call__(self, argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        self.calls.append((argv, kwargs))
        answer = self.answers[self.key(argv)]
        if answer is None:
            answer = argv[argv.index("-C") + 1] + "\n"
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(answer, BaseException):
            raise answer
        code, out, err = answer if isinstance(answer, tuple) else (0, answer, "")
        return subprocess.CompletedProcess(argv, code, out, err)

    def sent(self, key: str) -> list[tuple[list[str], dict]]:
        return [(argv, kwargs) for argv, kwargs in self.calls if self.key(argv) == key]

    def writes(self) -> list[tuple[list[str], dict]]:
        return self.sent("post") + self.sent("put")


class Terminal(io.StringIO):
    """Standard input that is a terminal and holds what a person typed."""

    def isatty(self) -> bool:
        return True


def repo(tmp_path: Path, text: str | bytes | None = FILE_TEXT) -> Path:
    """``tmp_path`` with the ruleset file written, unless ``None``."""
    if text is not None:
        path = tmp_path / rc.RULESET
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return tmp_path


def go(root: Path, forge: Forge, *argv: str, typed: str | None = None, tty: bool = True) -> int:
    stdin = None if typed is None else (Terminal(typed) if tty else io.StringIO(typed))
    return rc.main([*argv, "--root", str(root)], run=forge, stdin=stdin, which=lambda _: "/usr/bin/gh")


def changed(**parts: object) -> str:
    """The live ruleset with some top-level parts replaced, as the forge's text."""
    return json.dumps({**LIVE, **parts})


def with_checks(*contexts: str) -> str:
    """The file's text with these required contexts."""
    data = copy.deepcopy(FILE)
    data["rules"][2]["parameters"]["required_status_checks"] = [{"context": c} for c in contexts]
    return json.dumps(data, indent=2) + "\n"


# -------------------------------------------------------------------------
# the file (ledger P-16)
def test_no_file_is_exit_1_and_asks_the_forge_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    forge = Forge()
    assert go(repo(tmp_path, None), forge) == 1
    assert rc.RULESET in capsys.readouterr().out and forge.calls == []


@pytest.mark.parametrize(
    ("text", "fault"),
    [
        ("{not json", "not JSON"),
        ("[]", "not an object"),
        ('"text"', "not an object"),
        (json.dumps({**FILE, "name": ""}), "no name"),
        (json.dumps({k: v for k, v in FILE.items() if k != "name"}), "no name"),
        (json.dumps({**FILE, "name": 3}), "no name"),
        (json.dumps({**FILE, "rules": {"type": "deletion"}}), "rules is not a list"),
        (json.dumps({k: v for k, v in FILE.items() if k != "rules"}), "rules is not a list"),
        (json.dumps({**FILE, "rules": ["deletion"]}), "a rule that is not an object"),
        (json.dumps({**FILE, "rules": [{"type": "required_status_checks"}]}), "required checks cannot be read"),
        (
            json.dumps(
                {
                    **FILE,
                    "rules": [
                        {"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": 1}]}}
                    ],
                }
            ),
            "required checks cannot be read",
        ),
        (b"\xff\xfe\x00", "not UTF-8"),
        ("[" * 100_000, "not JSON"),
    ],
)
def test_a_file_that_cannot_be_used_is_exit_2_and_names_the_fault(
    text: str | bytes, fault: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge()
    for mode in ("--check", "--apply", "--print"):
        assert go(tmp_path if (tmp_path / rc.RULESET).exists() else repo(tmp_path, text), forge, mode) == 2
        assert fault in capsys.readouterr().err
    assert forge.calls == []


def test_a_folder_where_the_file_should_be_is_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / rc.RULESET).mkdir(parents=True)
    assert go(tmp_path, Forge()) == 2
    assert "not a file" in capsys.readouterr().err


def _link(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError) as e:
        pytest.skip(f"cannot make a symlink here: {e}")


def test_a_dangling_link_is_exit_2_and_not_an_absent_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "root"
    _link(root / rc.RULESET, tmp_path / "nowhere.json")
    assert go(root, Forge()) == 2
    assert "a link to nothing" in capsys.readouterr().err


def test_a_link_out_of_the_root_is_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "root"
    (tmp_path / "outside.json").write_text(FILE_TEXT, encoding="utf-8")
    _link(root / rc.RULESET, tmp_path / "outside.json")
    forge = Forge()
    assert go(root, forge) == 2
    assert "outside the repository" in capsys.readouterr().err and forge.calls == []


def test_a_link_to_a_file_inside_the_root_is_read(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "kept.json").write_text(FILE_TEXT, encoding="utf-8")
    _link(root / rc.RULESET, root / "kept.json")
    assert go(root, Forge()) == 0


def test_a_link_that_loops_is_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "root"
    _link(root / rc.RULESET, root / rc.RULESET)
    assert go(root, Forge()) == 2
    assert "cannot read" in capsys.readouterr().err


def test_a_file_that_cannot_be_read_is_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo(tmp_path)
    real = Path.read_bytes

    def refuse(self: Path) -> bytes:
        if self.name == "default-branch.json":
            raise PermissionError(13, "Permission denied", str(self))
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", refuse)
    assert go(root, Forge()) == 2
    assert "cannot read" in capsys.readouterr().err


def test_a_byte_order_mark_is_read_and_is_not_sent(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo(tmp_path, b"\xef\xbb\xbf" + FILE_TEXT.encode("utf-8"))
    assert go(root, Forge()) == 0
    forge = Forge(list="")
    assert go(root, forge, "--apply", "--yes") == 0
    assert forge.sent("post")[0][1]["input"] == FILE_TEXT


def test_root_names_the_repository_read(tmp_path: Path) -> None:
    elsewhere = repo(tmp_path / "elsewhere" / "deep")
    forge = Forge()
    assert go(elsewhere, forge) == 0
    assert forge.sent("origin")[0][0][:3] == ["git", "-C", str(elsewhere)]


# -------------------------------------------------------------------------
# the remote (ledger P-15)
@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/acme/widget",
        "https://github.com/acme/widget.git",
        "https://github.com/acme/widget/",
        "https://GitHub.com/acme/widget.git",
        "https://someone@github.com/acme/widget.git",
        "https://someone:s3cret@github.com/acme/widget.git",
        "https://x-access-token:ghs_abc@github.com/acme/widget",
        "https://example.org@github.com/acme/widget.git",
        "git@github.com:acme/widget.git",
        "git@github.com:acme/widget",
        "ssh://git@github.com/acme/widget.git",
        "ssh://git@github.com/acme/widget",
        "https://github.com/acme/widget.git\n",
        "https://github.com/acme/widget.git\r\n",
    ],
)
def test_the_three_forms_of_a_github_remote_are_parsed(url: str) -> None:
    assert rc.parse_remote(url) == ("acme", "widget")


@pytest.mark.parametrize(
    "url",
    [
        "",
        "\n",
        "https://github.com/acme/widget.git.git",
        "https://github.com:443/acme/widget.git",
        "ssh://git@github.com:22/acme/widget.git",
        "https://github.com/acme/widget/extra",
        "https://github.com/acme",
        "https://evilgithub.com/acme/widget.git",
        "https://github.com.example.org/acme/widget.git",
        "git@evilgithub.com:acme/widget.git",
        "https://example.org/github.com/acme/widget",
        "https://github.com:x@example.org/acme/widget.git",
        "https://github.com@example.org/acme/widget.git",
        "https://user:pass@github.com:443/acme/widget.git",
        "https://user@name:pass@github.com/acme/widget.git",
        "https://github.com/-acme/widget.git",
        "https://github.com/acme/-widget.git",
        "git@github.com:-acme/widget.git",
        "git@github.com:acme/--jq=.x",
        "https://github.com/acme/widget.git\nhttps://github.com/other/thing.git",
        "https://github.com/acme/wid get.git",
        "https://github.com/acme/..",
        "https://github.com/acme/widget?x=1",
        "https://github.com/acme/widget#x",
        "http://github.com/acme/widget.git",
        "file:///srv/git/acme/widget.git",
        "/srv/git/acme/widget.git",
        "git@github.com:acme/widget.git extra",
        # An enterprise server stays refused here: this tool writes rulesets on github.com alone (#473), while
        # review_policy.py reads such an origin's forge (#565)
        "https://ghe.example.com/acme/widget.git",
        "git@ghe.example.com:acme/widget.git",
        "ssh://git@ghe.example.com/acme/widget.git",
    ],
)
def test_an_address_in_no_such_form_is_refused_and_nothing_is_asked(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(rc.Stop) as stop:
        rc.parse_remote(url)
    assert stop.value.code == 2
    forge = Forge(origin=url)
    assert go(repo(tmp_path), forge) == 2
    assert "nothing can be checked here" in capsys.readouterr().err
    assert all(argv[0] == "git" for argv, _ in forge.calls)


@pytest.mark.parametrize(
    "origin",
    [(128, "", "fatal: not a git repository\n"), FileNotFoundError("git"), subprocess.TimeoutExpired(["git"], 30)],
)
def test_git_that_fails_or_cannot_run_is_exit_2(
    origin: object, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(origin=origin)
    assert go(repo(tmp_path), forge) == 2
    assert "origin" in capsys.readouterr().err and len(forge.calls) == 1


def test_a_user_in_the_address_is_never_printed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for origin in (
        "https://secret-token@github.com/acme/widget.git\n",
        "https://me:secret-token@github.com/acme/widget\n",
    ):
        forge = Forge(origin=origin, list=http(500, "Server Error"))
        assert go(repo(tmp_path), forge, "-v") == 2
        said = capsys.readouterr()
        assert "secret-token" not in said.out + said.err and "acme/widget" in said.err


# -------------------------------------------------------------------------
# gh
def test_gh_not_on_the_path_is_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    forge = Forge()
    assert rc.main(["--root", str(repo(tmp_path))], run=forge, stdin=None, which=lambda _: None) == 2
    assert "gh is not on the path" in capsys.readouterr().err
    assert all(argv[0] == "git" for argv, _ in forge.calls)


def test_every_gh_call_names_the_host_and_the_repository_and_never_prompts(tmp_path: Path) -> None:
    forge = Forge(branch="topic\n")
    assert go(repo(tmp_path), forge) == 0
    for argv, kwargs in forge.calls:
        if argv[0] != "gh":
            continue
        if argv[1] == "api":
            assert argv[argv.index("--hostname") + 1] == "github.com", argv
            assert any(a.startswith(REPO_PATH) for a in argv), argv
        else:
            assert argv[argv.index("-R") + 1] == "github.com/acme/widget", argv
        assert kwargs["env"]["GH_PROMPT_DISABLED"] == "1" and kwargs["timeout"] == rc.TIMEOUT
    assert "includes_parents=false" in forge.sent("list")[0][0][2]  # an organisation's ruleset is not listed


def test_not_signed_in_is_exit_2_with_what_gh_said(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    forge = Forge(list=(4, "", "To get started with GitHub CLI, please run:  gh auth login\n"))
    assert go(repo(tmp_path), forge) == 2
    assert "gh auth login" in capsys.readouterr().err and len(forge.sent("list")) == 1


@pytest.mark.parametrize("status", [401, 403, 404, 422, 500])
def test_a_refusal_is_exit_2_with_the_forges_words_and_is_never_read_as_absent(
    status: int, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(list=http(status, "The forge's own words"))
    assert go(repo(tmp_path), forge) == 2
    said = capsys.readouterr()
    assert f"gh: The forge's own words (HTTP {status})" in said.err
    assert "no ruleset named" not in said.out and "plan" not in said.err
    assert len(forge.sent("list")) == 1  # an answer from the forge is not asked for again


@pytest.mark.parametrize(
    ("message", "plan"),
    [
        ("Upgrade to GitHub Pro or make this repository public to enable this feature.", True),
        ("This feature is not available on your current PLAN.", True),
        ("Resource not accessible by personal access token", False),
        ("API rate limit exceeded", False),
    ],
)
def test_the_plan_sentence_is_added_only_when_the_forge_speaks_of_a_plan(
    message: str, plan: bool, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert go(repo(tmp_path), Forge(list=http(403, message))) == 2
    err = capsys.readouterr().err
    assert message in err
    assert ("may not offer rulesets" in err) is plan


@pytest.mark.parametrize(
    "first",
    [
        subprocess.TimeoutExpired(["gh"], 30),
        (1, "", "error connecting to api.github.com\ncheck your internet connection\n"),
        (1, "", 'Get "https://api.github.com/x": dial tcp: lookup api.github.com: no such host\n'),
    ],
)
def test_a_read_is_tried_once_more_after_a_timeout_or_a_network_error(first: object, tmp_path: Path) -> None:
    forge = Forge(list=[first, LISTED])
    assert go(repo(tmp_path), forge) == 0
    assert len(forge.sent("list")) == 2


def test_a_read_that_fails_twice_is_exit_2_and_is_not_tried_a_third_time(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(list=subprocess.TimeoutExpired(["gh"], 30))
    assert go(repo(tmp_path), forge) == 2
    assert len(forge.sent("list")) == 2 and "did not answer" in capsys.readouterr().err


def test_gh_that_cannot_start_is_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert go(repo(tmp_path), Forge(list=PermissionError(13, "Permission denied"))) == 2
    assert "cannot run gh" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("key", "answer"),
    [
        ("list", "not json\n"),
        ("list", '["a list"]\n'),
        ("list", json.dumps({"name": NAME}) + "\n"),
        ("list", json.dumps({"id": None, "name": NAME}) + "\n"),
        ("list", json.dumps({"id": True, "name": NAME}) + "\n"),
        ("list", json.dumps({"id": 7, "name": None}) + "\n"),
        ("list", http(500, "Server Error")),
        ("ruleset", "not json"),
        ("ruleset", "[]"),
        ("ruleset", json.dumps({k: v for k, v in LIVE.items() if k != "rules"})),
        ("ruleset", changed(rules="none")),
        ("ruleset", http(404)),  # gone between the list and the read
        ("default", http(404)),
        ("default", ""),
        ("default", "main\nother\n"),
        ("pr", http(502, "Bad Gateway")),
        ("pr", "not json"),
        ("pr", "{}"),
        ("pr", json.dumps([{"number": 7}])),
        ("pr", json.dumps([{"number": "7", "headRefOid": PR_SHA}])),
        ("pr", json.dumps([{"number": 7, "headRefOid": "main"}])),
        ("pr", json.dumps(["x"])),
        ("pr", json.dumps([{"number": 7, "headRefOid": PR_SHA, "headRepositoryOwner": "acme"}])),
        ("pr", json.dumps([{"number": 7, "headRefOid": PR_SHA, **OURS, "headRepository": None}])),
        ("commit", http(404)),
        ("commit", ""),
        ("commit", "not-a-sha\n"),
        ("runs", http(403, "Resource not accessible")),
    ],
)
def test_each_lookup_that_fails_or_answers_badly_is_could_not_ask_and_never_nothing_found(
    key: str, answer: object, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(branch="topic\n" if key == "pr" else "main\n", **{key: answer})
    assert go(repo(tmp_path), forge) == 2
    said = capsys.readouterr()
    assert "could not ask the forge" in said.err
    assert "in place" not in said.out and "no ruleset named" not in said.out and "no CI run" not in said.out


def test_git_that_cannot_name_the_branch_is_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert go(repo(tmp_path), Forge(branch=(128, "", "fatal: not a git repository\n"))) == 2
    assert "branch" in capsys.readouterr().err


def test_a_second_page_of_rulesets_and_of_check_runs_is_read(tmp_path: Path) -> None:
    # gh --paginate with --jq gives every page's lines one after another
    other = "".join(json.dumps({"id": n, "name": f"other {n}"}) + "\n" for n in range(1, 40))
    runs = "".join(f"extra {n}\n" for n in range(120)) + LEGS
    forge = Forge(list=other + LISTED, runs=runs)
    assert go(repo(tmp_path), forge) == 0
    assert "--paginate" in forge.sent("list")[0][0] and "--paginate" in forge.sent("runs")[0][0]
    assert forge.sent("ruleset")[0][0][2] == f"{REPO_PATH}/rulesets/28882282"


# -------------------------------------------------------------------------
# --check
def test_in_place_is_exit_0_and_one_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    forge = Forge()
    assert go(repo(tmp_path), forge) == 0
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and "in place" in out and "acme/widget" in out
    assert forge.writes() == [] and forge.sent("pr") == []  # on the default branch no pull request is asked for


def test_check_is_the_default_mode(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert go(repo(tmp_path), Forge(), "--check") == 0
    assert "in place" in capsys.readouterr().out


def test_absent_is_exit_1_and_names_apply(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    forge = Forge(list="")
    assert go(repo(tmp_path), forge) == 1
    out = capsys.readouterr().out
    assert f'no ruleset named "{NAME}" on acme/widget: nothing requires a CI leg before a merge' in out
    assert "tools/required_checks.py --apply" in out and "never an agent" in out
    assert forge.sent("ruleset") == [] and forge.sent("runs") != []  # every step runs


def test_another_rulesets_name_is_not_this_one(tmp_path: Path) -> None:
    listed = json.dumps({"id": 3, "name": NAME.upper()}) + "\n" + json.dumps({"id": 4, "name": NAME + " "}) + "\n"
    assert go(repo(tmp_path), Forge(list=listed)) == 1


def test_two_rulesets_of_one_name_is_exit_2_naming_their_ids(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    listed = LISTED + json.dumps({"id": 41, "name": NAME}) + "\n"
    forge = Forge(list=listed)
    assert go(repo(tmp_path), forge) == 2
    err = capsys.readouterr().err
    assert "28882282" in err and "41" in err and forge.sent("ruleset") == []


@pytest.mark.parametrize(
    ("live", "said"),
    [
        (changed(target="tag"), "target"),
        (changed(enforcement="disabled"), 'the file has "active"; the forge has "disabled"'),
        (changed(conditions={"ref_name": {"include": ["refs/heads/main"], "exclude": []}}), "conditions"),
        (changed(bypass_actors=[]), "bypass_actors"),
        (changed(rules=LIVE["rules"][1:]), "the file has the rule `deletion`; the forge does not"),
        (
            changed(rules=[*LIVE["rules"], {"type": "required_signatures"}]),
            "the forge has the rule `required_signatures`; the file does not",
        ),
    ],
)
def test_each_compared_part_differing_alone_is_exit_1_and_one_line(
    live: str, said: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert go(repo(tmp_path), Forge(ruleset=live)) == 1
    out = capsys.readouterr().out
    assert said in out and len(out.splitlines()) == 1 and "in place" not in out


def _live_checks(*contexts: str, **parameters: object) -> str:
    live = copy.deepcopy(LIVE)
    live["rules"][2]["parameters"]["required_status_checks"] = [{"context": c} for c in contexts]
    live["rules"][2]["parameters"].update(parameters)
    return json.dumps(live)


def test_a_required_check_on_one_side_only_is_said_in_words(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    live = _live_checks("ubuntu-latest", "commit messages", "macos-latest")
    assert go(repo(tmp_path), Forge(ruleset=live)) == 1
    out = capsys.readouterr().out.splitlines()
    assert out == [
        "check: the file requires `windows-latest`; the forge does not",
        "check: the forge requires `macos-latest`; the file does not",
    ]


def test_the_fields_the_forge_adds_are_ignored_at_depth_and_a_difference_beside_one_is_found(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    added = set(LIVE["rules"][2]["parameters"]) - set(FILE["rules"][2]["parameters"])
    assert added == set(rc.FORGE_ADDS_IN_PARAMETERS["required_status_checks"]) == {"do_not_enforce_on_create"}
    assert set(LIVE) - set(FILE) == rc.FORGE_ADDS  # what the real answer adds at the top, none of it compared
    assert not rc.FORGE_ADDS & set(rc.COMPARED)
    assert go(repo(tmp_path), Forge()) == 0
    capsys.readouterr()
    live = _live_checks("ubuntu-latest", "windows-latest", "commit messages", strict_required_status_checks_policy=True)
    assert go(repo(tmp_path), Forge(ruleset=live)) == 1
    assert "strict_required_status_checks_policy" in capsys.readouterr().out


def test_a_forge_added_field_the_file_sets_itself_is_compared(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = copy.deepcopy(FILE)
    data["rules"][2]["parameters"]["do_not_enforce_on_create"] = True
    assert go(repo(tmp_path, json.dumps(data)), Forge()) == 1
    assert "do_not_enforce_on_create" in capsys.readouterr().out


def test_the_same_rules_in_another_order_are_equal(tmp_path: Path) -> None:
    data = copy.deepcopy(FILE)
    data["rules"].reverse()
    data["rules"][0]["parameters"]["required_status_checks"].reverse()
    shuffled = {key: data[key] for key in reversed(list(data))}
    assert go(repo(tmp_path, json.dumps(shuffled)), Forge()) == 0


def test_an_answer_without_bypass_actors_is_compared_without_them_and_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    live = json.dumps({k: v for k, v in LIVE.items() if k != "bypass_actors"})
    assert go(repo(tmp_path), Forge(ruleset=live)) == 0
    out = capsys.readouterr().out
    assert "bypass_actors" in out and "not compared" in out and "in place" in out


def test_a_required_context_with_no_check_on_the_default_branch(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(runs="ubuntu-latest\ncommit messages\n")
    assert go(repo(tmp_path), forge) == 1
    assert (
        f"`windows-latest` is required and the default branch at {SHA[:7]} has no check of that name: "
        "with this ruleset on, such a commit cannot merge"
    ) in capsys.readouterr().out
    assert forge.sent("commit")[0][0][2] == f"{REPO_PATH}/commits/main"


def test_a_required_context_with_no_check_on_the_branchs_own_pull_request(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pr = json.dumps([{"number": 7, "headRefOid": PR_SHA, **OURS}])
    forge = Forge(branch="topic\n", pr=pr, runs="windows-latest\ncommit messages\n")
    assert go(repo(tmp_path), forge) == 1
    assert (
        f"`ubuntu-latest` is required and the pull request #7 at {PR_SHA[:7]} has no check" in capsys.readouterr().out
    )
    argv = forge.sent("pr")[0][0]
    assert argv[argv.index("--head") + 1] == "topic" and argv[argv.index("--state") + 1] == "open"
    assert forge.sent("commit") == [] and forge.sent("runs")[0][0][2] == f"{REPO_PATH}/commits/{PR_SHA}/check-runs"


def test_a_branch_with_no_open_pull_request_is_compared_with_the_default_branch(tmp_path: Path) -> None:
    forge = Forge(branch="topic\n", default="trunk/next\n")
    assert go(repo(tmp_path), forge) == 0
    assert len(forge.sent("pr")) == 1
    assert forge.sent("commit")[0][0][2] == f"{REPO_PATH}/commits/trunk%2Fnext"


def test_a_detached_head_asks_for_no_pull_request(tmp_path: Path) -> None:
    forge = Forge(branch="\n")
    assert go(repo(tmp_path), forge) == 0
    assert forge.sent("pr") == [] and len(forge.sent("commit")) == 1


def test_a_check_run_in_any_state_has_reported(tmp_path: Path) -> None:
    # gh gives the names; the call asks for every run's, with no filter on its status or its conclusion, so a
    # run that is queued, in progress, skipped or failed is among them
    forge = Forge()
    assert go(repo(tmp_path), forge) == 0
    argv = forge.sent("runs")[0][0]
    assert argv[argv.index("--jq") + 1] == ".check_runs[].name"
    assert not any("status" in a or "conclusion" in a or "filter" in a for a in argv)


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (
            lambda live: live["rules"][2]["parameters"]["required_status_checks"][0].update(id=99),
            "required_status_checks",
        ),
        (lambda live: live["conditions"].update(source="x"), "conditions differs"),
        (lambda live: live["rules"][0].update(parameters={"id": 1}), "the rule `deletion` differs"),
        (lambda live: live["bypass_actors"][0].update(node_id="x"), "bypass_actors differs"),
        (lambda live: live["rules"][2]["parameters"].update(strict_required_status_checks_policy=0), "strict"),
        (lambda live: live["bypass_actors"][0].update(actor_id=5.0), "bypass_actors differs"),
        (lambda live: live["bypass_actors"][0].update(actor_id="5"), "bypass_actors differs"),
        (lambda live: live["rules"].append({"type": "deletion"}), "rules differ"),
        (lambda live: live["rules"].append("deletion"), "rules differ"),
    ],
)
def test_a_name_the_forge_adds_elsewhere_or_a_value_of_another_type_is_a_difference(
    change: object, said: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    live = copy.deepcopy(LIVE)
    change(live)  # type: ignore[operator]
    assert go(repo(tmp_path), Forge(ruleset=json.dumps(live))) == 1
    assert said in capsys.readouterr().out


@pytest.mark.parametrize("part", ["target", "enforcement", "conditions", "bypass_actors"])
def test_a_file_without_a_compared_part_is_exit_2_and_never_sent(
    part: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = {k: v for k, v in FILE.items() if k != part}
    forge = Forge()
    assert go(repo(tmp_path, json.dumps(data)), forge, "--apply", "--yes") == 2
    assert f"has no {part}" in capsys.readouterr().err and forge.calls == []


def test_a_name_from_the_forge_is_printed_with_nothing_a_console_would_act_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forged = "x\x1b[2J\ncheck: the ruleset is in place"
    assert go(repo(tmp_path), Forge(ruleset=_live_checks("ubuntu-latest", "windows-latest", forged))) == 1
    out = capsys.readouterr().out
    assert "\x1b" not in out and "\\u001b[2J\\ncheck: the ruleset" in out
    assert not any(line.startswith("check: the ruleset") for line in out.splitlines())


def test_what_gh_and_git_said_is_printed_without_a_sign_in_or_a_control_character(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    said = "fatal: unable to access 'https://user:s3cret@github.com/acme/widget.git/': \x1b[31mrefused\x07\n"
    for forge in (Forge(list=(1, "", said)), Forge(origin=(128, "", said)), Forge(branch=(128, "", said))):
        assert go(repo(tmp_path), forge) == 2
        err = capsys.readouterr().err
        assert "s3cret" not in err and "\x1b" not in err and "\x07" not in err
        assert "https://***@github.com/acme/widget.git" in err and "refused" in err


@pytest.mark.parametrize("answer", [changed(id=7), changed(id="28882282"), changed(id=True)])
def test_a_ruleset_read_by_its_id_that_is_another_is_could_not_ask(
    answer: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert go(repo(tmp_path), Forge(ruleset=answer)) == 2
    said = capsys.readouterr()
    assert "could not ask the forge" in said.err and "in place" not in said.out


def test_an_update_answered_with_another_rulesets_id_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ruleset=changed(target="tag"), put=changed(id=999))
    assert go(repo(tmp_path), forge, "--apply", "--yes") == 2
    said = capsys.readouterr()
    assert "999" in said.err and "in place" not in said.out and len(forge.sent("ruleset")) == 1


def test_apply_does_not_tell_the_person_to_run_apply(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert go(repo(tmp_path), Forge(list=""), "--apply", "--yes") == 0
    assert "To make it" not in capsys.readouterr().out


def test_a_commit_with_no_check_runs_is_said_and_is_not_a_finding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert go(repo(tmp_path), Forge(runs="")) == 0
    out = capsys.readouterr().out
    assert f"no CI run on {SHA[:7]} yet: the legs were not compared" in out and "in place" in out


def test_a_file_that_requires_no_check_compares_no_legs(tmp_path: Path) -> None:
    data = {**FILE, "rules": FILE["rules"][:2]}
    forge = Forge(ruleset=changed(rules=LIVE["rules"][:2]))
    assert go(repo(tmp_path, json.dumps(data)), forge) == 0
    # No commit is read to compare legs; the default branch is still read, for its rules in force (0.15.4).
    assert forge.sent("runs") == [] and forge.sent("commit") == [] and forge.sent("pr") == []


def test_every_step_runs_and_each_finding_is_printed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    forge = Forge(ruleset=changed(enforcement="evaluate"), runs="ubuntu-latest\n")
    assert go(repo(tmp_path), forge) == 1
    out = capsys.readouterr().out
    assert "enforcement" in out and "`windows-latest` is required" in out and "`commit messages` is required" in out


def test_a_forge_added_field_is_passed_over_only_at_the_value_the_forge_gives_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # do_not_enforce_on_create is a setting: live true, where the file says nothing, is a ruleset that enforces less
    live = _live_checks("ubuntu-latest", "windows-latest", "commit messages", do_not_enforce_on_create=True)
    forge = Forge(ruleset=live)
    assert go(repo(tmp_path), forge) == 1
    assert "do_not_enforce_on_create" in capsys.readouterr().out
    assert go(repo(tmp_path), forge, "--apply", "--yes") == 1  # it is sent, and the fake still gives back the same
    assert len(forge.writes()) == 1


@pytest.mark.parametrize("reported", ["ubuntu-latest ", " ubuntu-latest", "ubuntu-latest\t", "Ubuntu-latest"])
def test_a_check_of_nearly_the_required_name_has_not_reported(
    reported: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(list="", runs=f"{reported}\nwindows-latest\ncommit messages\n")
    assert go(repo(tmp_path), forge) == 1
    assert "`ubuntu-latest` is required" in capsys.readouterr().out
    assert go(repo(tmp_path), forge, "--apply", "--yes") == 1
    assert forge.writes() == []


def test_check_run_names_in_crlf_lines_are_read(tmp_path: Path) -> None:
    assert go(repo(tmp_path), Forge(runs=LEGS.replace("\n", "\r\n"))) == 0


@pytest.mark.parametrize(
    "form", ["https://github.com/acme/{}", "git@github.com:acme/{}", "ssh://git@github.com/acme/{}"]
)
def test_a_name_of_a_hundred_characters_is_parsed_with_its_suffix_and_without(form: str) -> None:
    longest = "w" * 100
    assert rc.parse_remote(form.format(longest)) == ("acme", longest)
    assert rc.parse_remote(form.format(longest + ".git")) == ("acme", longest)
    for too_long in ("w" * 101, "w" * 101 + ".git"):
        with pytest.raises(rc.Stop):
            rc.parse_remote(form.format(too_long))


# -------------------------------------------------------------------------
# --apply
def test_apply_creates_when_absent_with_the_files_body_on_standard_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(list="")
    assert go(repo(tmp_path), forge, "--apply", typed="acme/widget\n") == 0
    ((argv, kwargs),) = forge.writes()
    assert argv[:4] == ["gh", "api", "-X", "POST"] and f"{REPO_PATH}/rulesets" in argv
    assert argv[argv.index("--input") + 1] == "-" and kwargs["input"] == FILE_TEXT
    assert argv[argv.index("--hostname") + 1] == "github.com"
    assert forge.sent("ruleset")[-1][0][2] == f"{REPO_PATH}/rulesets/28882282"  # read back by the answer's id
    out = capsys.readouterr().out
    assert FILE_TEXT.strip() in out and "acme/widget" in out and "in place" in out


def test_apply_updates_by_id_when_present_and_different(tmp_path: Path) -> None:
    forge = Forge(ruleset=[changed(enforcement="disabled"), LIVE_TEXT])
    assert go(repo(tmp_path), forge, "--apply", "--yes") == 0
    ((argv, kwargs),) = forge.writes()
    assert argv[:4] == ["gh", "api", "-X", "PUT"] and f"{REPO_PATH}/rulesets/28882282" in argv
    assert kwargs["input"] == FILE_TEXT


def test_apply_sends_nothing_when_the_ruleset_is_in_place(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    forge = Forge()
    assert go(repo(tmp_path), forge, "--apply", typed="") == 0
    assert forge.writes() == [] and "in place" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("typed", "tty"),
    [
        ("acme/wodget\n", True),
        ("\n", True),
        ("ACME/Widget\n", True),
        (" acme/widget\n", True),
        ("acme/widget extra\n", True),
        ("yes\n", True),
        ("", True),  # the end of input
        ("acme/widget\n", False),  # standard input is not a terminal
    ],
)
def test_without_the_repositorys_name_typed_exactly_nothing_is_sent(
    typed: str, tty: bool, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(list="")
    assert go(repo(tmp_path), forge, "--apply", typed=typed, tty=tty) == 1
    assert forge.writes() == [] and "nothing was sent" in capsys.readouterr().out


def test_no_standard_input_at_all_sends_nothing(tmp_path: Path) -> None:
    forge = Forge(list="")
    assert go(repo(tmp_path), forge, "--apply") == 1
    assert forge.writes() == []


class _Unreadable(Terminal):
    def readline(self, *args: object) -> str:
        raise OSError(5, "Input/output error")


def test_a_terminal_that_cannot_be_read_sends_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    closed = Terminal("acme/widget\n")
    closed.close()
    for number, stdin in enumerate((closed, _Unreadable("acme/widget\n"))):
        forge = Forge(list="")
        root = repo(tmp_path / str(number))
        assert rc.main(["--apply", "--root", str(root)], run=forge, stdin=stdin, which=lambda _: "gh") == 1
        assert forge.writes() == [] and "nothing was sent" in capsys.readouterr().out


def test_an_interrupted_call_ends_its_child_first(monkeypatch: pytest.MonkeyPatch) -> None:
    ended: list[int] = []
    real = subprocess.Popen.communicate

    def interrupt(self: subprocess.Popen, *args: object, **kwargs: object) -> tuple[str, str]:
        if not ended:
            raise KeyboardInterrupt
        return real(self, *args, **kwargs)

    def end(process: subprocess.Popen) -> None:
        ended.append(process.pid)
        process.kill()
        process.communicate()

    monkeypatch.setattr(subprocess.Popen, "communicate", interrupt)
    monkeypatch.setattr(rc.pt, "end", end)
    with pytest.raises(KeyboardInterrupt):
        rc.run_ended(
            [sys.executable, "-c", "import time; time.sleep(60)"], input=None, timeout=30, env=dict(os.environ)
        )
    assert len(ended) == 1


def test_a_folder_on_the_way_that_links_out_of_the_root_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside" / "rulesets"
    outside.mkdir(parents=True)
    (outside / "default-branch.json").write_text(FILE_TEXT, encoding="utf-8")
    _link(root / ".github", tmp_path / "outside")
    forge = Forge()
    assert go(root, forge) == 2
    assert "outside the repository" in capsys.readouterr().err and forge.calls == []


def test_yes_skips_the_question_and_reads_nothing(tmp_path: Path) -> None:
    forge = Forge(list="")
    assert go(repo(tmp_path), forge, "--apply", "--yes") == 0
    assert len(forge.writes()) == 1


def test_apply_stops_for_a_required_context_with_no_check_and_force_goes_past(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(list="", runs="ubuntu-latest\n")
    assert go(repo(tmp_path), forge, "--apply", "--yes") == 1
    out = capsys.readouterr().out
    assert forge.writes() == [] and "--force" in out and "nothing was sent" in out
    assert go(repo(tmp_path / "again"), forge, "--apply", "--yes", "--force") == 0
    assert len(forge.writes()) == 1


def test_force_and_yes_mean_nothing_without_apply(tmp_path: Path) -> None:
    for flag in ("--force", "--yes"):
        with pytest.raises(SystemExit) as stop:
            go(repo(tmp_path / flag.strip("-")), Forge(), flag)
        assert stop.value.code == 2


def test_apply_does_not_go_on_when_it_could_not_tell(tmp_path: Path) -> None:
    forge = Forge(runs=http(500, "Server Error"), list="")
    assert go(repo(tmp_path), forge, "--apply", "--yes", "--force") == 2
    assert forge.writes() == []


def test_a_write_is_not_retried_after_a_timeout(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    forge = Forge(list="", post=subprocess.TimeoutExpired(["gh"], 30))
    assert go(repo(tmp_path), forge, "--apply", "--yes") == 2
    assert len(forge.writes()) == 1
    assert "may have arrived" in capsys.readouterr().err


def test_a_write_is_not_retried_after_a_network_error(tmp_path: Path) -> None:
    forge = Forge(list="", post=(1, "", "error connecting to api.github.com\n"))
    assert go(repo(tmp_path), forge, "--apply", "--yes") == 2
    assert len(forge.writes()) == 1


@pytest.mark.parametrize(
    ("answers", "status", "words"),
    [
        ({"list": "", "post": http(422, "Name must be unique")}, 422, "Name must be unique"),
        ({"ruleset": changed(target="tag"), "put": http(404)}, 404, "Not Found"),
    ],
)
def test_a_refused_write_is_printed_as_it_came_and_is_exit_2(
    answers: dict[str, object], status: int, words: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(**answers)
    assert go(repo(tmp_path), forge, "--apply", "--yes") == 2
    assert f"gh: {words} (HTTP {status})" in capsys.readouterr().err and len(forge.writes()) == 1


@pytest.mark.parametrize("answer", ["not json", "[]", "{}", json.dumps({"id": "7"})])
def test_an_answer_to_the_write_with_no_id_is_could_not_ask(
    answer: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert go(repo(tmp_path), Forge(list="", post=answer), "--apply", "--yes") == 2
    assert "run --check" in capsys.readouterr().err


def test_the_read_back_failing_is_could_not_ask(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    forge = Forge(list="", ruleset=http(404))
    assert go(repo(tmp_path), forge, "--apply", "--yes") == 2
    assert "could not ask the forge" in capsys.readouterr().err


def test_read_back_and_still_different_is_exit_1_with_the_differences(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(list="", ruleset=changed(enforcement="disabled"))
    assert go(repo(tmp_path), forge, "--apply", "--yes") == 1
    out = capsys.readouterr().out
    assert "enforcement" in out and "accepted" in out and "in place" not in out


# -------------------------------------------------------------------------
# --print
def test_print_gives_the_file_as_it_is_and_where_the_forge_imports_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = FILE_TEXT.replace('"name": ', '"name":    ')  # its own spacing is kept
    forge = Forge()
    assert go(repo(tmp_path, text), forge, "--print") == 0
    out = capsys.readouterr().out
    assert out.startswith(text) and "Import a ruleset" in out and forge.calls == []


def test_print_without_the_file_is_exit_1_and_calls_nothing(tmp_path: Path) -> None:
    forge = Forge()
    assert go(repo(tmp_path, None), forge, "--print") == 1
    assert forge.calls == []


def test_only_one_mode_is_taken(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as stop:
        go(repo(tmp_path), Forge(), "--print", "--apply")
    assert stop.value.code == 2


# -------------------------------------------------------------------------
# the tool's own runner
def test_the_runner_gives_the_exit_code_and_both_streams_and_passes_the_input() -> None:
    code = "import sys; sys.stdout.write(sys.stdin.read().upper()); sys.stderr.write('said'); sys.exit(3)"
    done = rc.run_ended([sys.executable, "-c", code], input="typed", timeout=30, env=dict(os.environ))
    assert (done.returncode, done.stdout, done.stderr) == (3, "TYPED", "said")


def test_the_runner_gives_a_child_no_input_when_none_is_passed() -> None:
    code = "import sys; print(repr(sys.stdin.read()))"
    done = rc.run_ended([sys.executable, "-c", code], input=None, timeout=30, env=dict(os.environ))
    assert done.stdout.strip() == "''"


def test_a_program_that_is_not_there_raises() -> None:
    with pytest.raises(OSError):
        rc.run_ended(["no-such-program-here"], input=None, timeout=5, env=dict(os.environ))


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


def test_a_timeout_ends_the_child_of_the_child(tmp_path: Path) -> None:
    note = tmp_path / "pid"
    grandchild = "import time; time.sleep(120)"
    child = (
        "import subprocess, sys, time\n"
        f"p = subprocess.Popen([sys.executable, '-c', {grandchild!r}])\n"
        f"open({str(note)!r}, 'w').write(str(p.pid))\n"
        "time.sleep(120)\n"
    )
    began = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        rc.run_ended([sys.executable, "-c", child], input=None, timeout=5, env=dict(os.environ))
    ended = time.time()
    assert time.monotonic() - began < 60
    pid = int(note.read_text())
    for _ in range(100):
        if not _alive(pid):
            break
        time.sleep(0.1)
    assert not _alive(pid), _seen(pid, ended)


def _seen(pid: int, ended: float) -> str:
    """What the system says of ``pid``, for a failure's message: this test failed once on a CI runner, unexplained."""
    if os.name == "nt":
        return pw.describe(pid, ended)
    try:
        status = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
        said = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
    except OSError as e:
        return f"{pid}: {type(e).__name__}: {e}"
    kept = [line for line in status.splitlines() if line.split(":")[0] in ("Name", "State", "PPid", "NSpgid", "NSsid")]
    return f"{pid} (this test is {os.getpid()}): {' | '.join(kept)} | {said!r}"


# -------------------------------------------------------------------------
# the seed, in the template only
@pytest.mark.skipif(
    (ROOT / "project.json").exists(),
    reason="runs only against the template's payload: in a repository the ruleset file and the workflow are its own",
)
def test_the_seeded_ruleset_requires_the_seeded_workflows_legs() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    lines = [ln for ln in workflow.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    at = next(i for i, ln in enumerate(lines) if ln.strip() == "os:" and lines[i - 1].strip() == "matrix:")
    indent = len(lines[at]) - len(lines[at].lstrip())
    legs = []
    for line in lines[at + 1 :]:
        if len(line) - len(line.lstrip()) <= indent:
            break
        legs.append(line.strip().removeprefix("- ").strip())
    assert "name: ${{ matrix.os }}" in workflow and "    name: commit messages\n" in workflow
    assert sorted(legs) == ["ubuntu-latest", "windows-latest"]
    # a leg the matrix excludes on a pull request never reports there, and a required check that never reports
    # blocks every merge: the exclusion names it as the value of its expression when the run is not a nightly one
    excluded = re.findall(r"^\s*- os: \$\{\{ .* \|\| '([^']+)' \}\}\s*$", workflow, flags=re.MULTILINE)
    assert excluded == ["windows-latest"]
    on_a_pull_request = [leg for leg in legs if leg not in excluded]
    data = json.loads((ROOT / rc.RULESET).read_text(encoding="utf-8"))
    assert sorted(rc.required_contexts(data)) == sorted([*on_a_pull_request, "commit messages"])
    # but for its contexts, the seed is the file the fixture is the forge's answer to
    seeded = copy.deepcopy(FILE)
    seeded["rules"][2]["parameters"]["required_status_checks"] = [
        {"context": "ubuntu-latest"},
        {"context": "commit messages"},
    ]
    assert data == seeded


# -------------------------------------------------------------------------
# issue #464: what Copilot found in HogNoise's update to 0.15.2
def test_apply_with_no_check_runs_sends_nothing_unless_forced(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # No run is no name compared: a required check whose name is wrong would block every merge.
    forge = Forge(list="", runs="")
    assert go(repo(tmp_path), forge, "--apply", "--yes") == 1
    out = capsys.readouterr().out
    assert forge.writes() == [] and "nothing was sent" in out and "--force" in out
    assert go(repo(tmp_path / "again"), forge, "--apply", "--yes", "--force") == 0
    assert len(forge.writes()) == 1


def test_a_pull_request_from_another_owners_branch_of_the_same_name_is_not_read(tmp_path: Path) -> None:
    theirs = {"number": 9, "headRefOid": PR_SHA, "headRepositoryOwner": {"login": "someone"}}
    forge = Forge(branch="topic\n", pr=json.dumps([{**theirs, "headRepository": {"name": "widget"}}]))
    assert go(repo(tmp_path), forge) == 0
    assert forge.sent("runs")[0][0][2] == f"{REPO_PATH}/commits/{SHA}/check-runs"
    argv = forge.sent("pr")[0][0]
    asked = argv[argv.index("--json") + 1].split(",")
    assert "headRepositoryOwner" in asked and "headRepository" in asked and argv[argv.index("--limit") + 1] != "1"


def test_two_open_pull_requests_of_this_branch_are_exit_2_naming_both(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pulls = [{"number": n, "headRefOid": PR_SHA, **OURS} for n in (7, 8)]
    assert go(repo(tmp_path), Forge(branch="topic\n", pr=json.dumps(pulls))) == 2
    err = capsys.readouterr().err
    assert "#7" in err and "#8" in err


def test_a_root_inside_another_repository_is_exit_2_and_asks_the_forge_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(toplevel=str(tmp_path.parent) + "\n")
    assert go(repo(tmp_path), forge, "--apply", "--yes") == 2
    assert "top" in capsys.readouterr().err
    assert all(argv[0] == "git" for argv, _ in forge.calls)


def test_git_is_run_without_an_inherited_git_dir_or_work_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere" / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path / "elsewhere"))
    forge = Forge()
    assert go(repo(tmp_path), forge) == 0
    gits = [kwargs["env"] for argv, kwargs in forge.calls if argv[0] == "git"]
    assert gits and all("GIT_DIR" not in env and "GIT_WORK_TREE" not in env for env in gits)


# ---- an automated-review rule is refused, in the file and on the branch (0.15.4)
#: A ruleset's automated-review rule, as Job_Orchestrator's ruleset holds it (read 2026-12-11), its parameters trimmed.
REVIEW_RULE = {
    "type": "copilot_code_review",
    "parameters": {"review_on_push": False, "review_draft_pull_requests": False},
}
#: What the forge gives for a branch's rules in force, one of them that rule.
BRANCH_RULES = json.dumps(
    [{**REVIEW_RULE, "ruleset_source_type": "Repository", "ruleset_source": "acme/widget", "ruleset_id": 42}]
)


def with_review_rule() -> str:
    data = copy.deepcopy(FILE)
    data["rules"].append(REVIEW_RULE)
    return json.dumps(data, indent=2) + "\n"


def test_check_names_an_automated_review_rule_in_the_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert go(repo(tmp_path, with_review_rule()), Forge()) == 1
    assert rc.AUTOMATED_REVIEW_RULE in capsys.readouterr().out


def test_apply_refuses_an_automated_review_rule_and_sends_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge()
    assert go(repo(tmp_path, with_review_rule()), forge, "--apply", "--yes", "--force") == 1
    assert forge.writes() == []
    assert rc.AUTOMATED_REVIEW_RULE in capsys.readouterr().out


def test_print_gives_a_file_with_the_rule_as_it_is(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    text = with_review_rule()
    assert go(repo(tmp_path, text), Forge(), "--print") == 0
    assert capsys.readouterr().out.startswith(text)


def test_check_names_an_automated_review_rule_on_the_branch(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    forge = Forge(branch_rules=BRANCH_RULES)
    assert go(repo(tmp_path), forge) == 1
    out = capsys.readouterr().out
    assert rc.AUTOMATED_REVIEW_RULE in out and "acme/widget" in out and "42" in out
    (call,) = [argv for argv, _ in forge.sent("branch_rules")]
    assert "repos/acme/widget/rules/branches/main" in call


def test_the_branch_rules_are_read_on_every_page(tmp_path: Path) -> None:
    forge = Forge(branch_rules=json.dumps([{"type": "pull_request", "ruleset_id": 7}]) + BRANCH_RULES)
    assert go(repo(tmp_path), forge) == 1


def test_a_branch_with_no_automated_review_rule_is_unchanged(tmp_path: Path) -> None:
    forge = Forge(branch_rules=json.dumps([{"type": "pull_request", "ruleset_id": 7}]))
    assert go(repo(tmp_path), forge) == 0


def test_the_branch_rules_unreadable_is_could_not_tell(tmp_path: Path) -> None:
    assert go(repo(tmp_path), Forge(branch_rules=http(500, "Server Error"))) == 2
    assert go(repo(tmp_path), Forge(branch_rules="{not json")) == 2


def test_an_empty_answer_for_the_branch_rules_is_could_not_tell(tmp_path: Path) -> None:
    assert go(repo(tmp_path), Forge(branch_rules="")) == 2
