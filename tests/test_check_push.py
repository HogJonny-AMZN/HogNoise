"""
Framework: tests for tools/check_push.py (the pre-push guard: a push to the default branch is refused unless
ALLOW_DEFAULT_PUSH=1 is set for that command).
Package: tests/test_check_push
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check_push as cp  # noqa: E402
import framework_config as fc  # noqa: E402
from pins import proven  # noqa: E402

# Every input of these tests is a managed file and they read nothing a repository wrote: where the lock says
# those files are the release's, the release has run them (Docs/standards/testing.md).
pytestmark = proven("tests/test_check_push.py")

A = "a" * 40
B = "b" * 40
ZERO = "0" * 40


def _project_json(root: Path, branch: str = "main") -> Path:
    project = fc.ProjectConfig(
        name="Example",
        slug="example",
        owner=fc.Owner(name="Ada Example", email="ada@example.org"),
        default_branch=branch,
        signoff=True,
        hygiene=(),
    )
    (root / "project.json").write_text(fc.dump_project(project), encoding="utf-8")
    return root


def _line(remote_ref: str, local: str = A, remote: str = B, local_ref: str = "refs/heads/x") -> str:
    return f"{local_ref} {local} {remote_ref} {remote}\n"


def _main(root: Path, text: str, env: dict[str, str] | None = None, runner=None) -> tuple[int, str]:
    err = io.StringIO()
    code = cp.main(
        ["origin", "https://example.org/o/r.git", "--root", str(root)],
        stdin=io.StringIO(text),
        env={} if env is None else env,
        runner=runner or _no_lfs_runner,
        stderr=err,
    )
    return code, err.getvalue()


def _no_lfs_runner(argv: list[str], cwd: Path, text: str | None) -> subprocess.CompletedProcess[str] | None:
    """git answers ``ls-files`` with no ``.gitattributes``, so nothing routes through Git LFS."""
    return subprocess.CompletedProcess(argv, 0, "", "")


# ---- reading what git hands the hook
def test_each_line_git_hands_the_hook_is_read_as_four_fields() -> None:
    refs = cp.parse_refs(_line("refs/heads/main") + _line("refs/tags/v1", local_ref="refs/tags/v1"))
    assert [r.remote_ref for r in refs] == ["refs/heads/main", "refs/tags/v1"]
    assert refs[0].local_sha == A and refs[0].remote_sha == B


def test_no_lines_is_a_push_of_nothing() -> None:
    assert cp.parse_refs("") == []
    assert cp.parse_refs("\n") == []


@pytest.mark.parametrize(
    "text",
    ["refs/heads/x a b\n", "refs/heads/x a b c d\n", f"refs/heads/x {A} refs/heads/main not-a-sha\n"],
)
def test_a_line_that_is_not_four_fields_with_object_names_is_an_error_not_a_smaller_push(text: str) -> None:
    with pytest.raises(cp.PushError):
        cp.parse_refs(text)


def test_a_deletion_and_a_creation_are_told_apart_by_the_zero_object_name() -> None:
    deleted, created = cp.parse_refs(
        _line("refs/heads/main", local=ZERO, local_ref="(delete)") + _line("refs/heads/main", remote=ZERO)
    )
    assert deleted.deletes and not deleted.creates
    assert created.creates and not created.deletes
    sha256 = cp.parse_refs(_line("refs/heads/main", remote="0" * 64))[0]  # a SHA-256 repository
    assert sha256.creates


# ---- the decision
def test_a_push_to_the_default_branch_is_refused_and_the_refusal_says_how_to_allow_it() -> None:
    refusals = cp.refusals(cp.parse_refs(_line("refs/heads/main")), "main", {})
    assert len(refusals) == 1
    assert "main" in refusals[0] and "default branch" in refusals[0]


def test_a_push_to_any_other_branch_or_a_tag_goes() -> None:
    text = _line("refs/heads/topic") + _line("refs/heads/main-ish") + _line("refs/tags/main", local_ref="refs/tags/m")
    assert cp.refusals(cp.parse_refs(text), "main", {}) == []


def test_the_branch_compared_is_the_one_the_records_name_not_main() -> None:
    refs = cp.parse_refs(_line("refs/heads/main") + _line("refs/heads/trunk"))
    refused = cp.refusals(refs, "trunk", {})
    assert len(refused) == 1 and "trunk" in refused[0]


def test_allow_default_push_1_lets_the_push_go_and_nothing_else_does() -> None:
    refs = cp.parse_refs(_line("refs/heads/main"))
    assert cp.refusals(refs, "main", {"ALLOW_DEFAULT_PUSH": "1"}) == []
    for value in ("yes", "true", "0", " 1", "2"):
        refused = cp.refusals(refs, "main", {"ALLOW_DEFAULT_PUSH": value})
        assert len(refused) == 1, value
        assert f"ALLOW_DEFAULT_PUSH is {value!r}" in refused[0], value
    assert len(cp.refusals(refs, "main", {"ALLOW_DEFAULT_PUSH": ""})) == 1  # set but empty: not set


def test_the_first_push_that_creates_the_default_branch_goes() -> None:
    # init new's last steps end in `git push -u origin <default branch>`, to an empty remote
    assert cp.refusals(cp.parse_refs(_line("refs/heads/main", remote=ZERO)), "main", {}) == []


def test_deleting_the_default_branch_is_refused_too() -> None:
    refs = cp.parse_refs(_line("refs/heads/main", local=ZERO, local_ref="(delete)"))
    refused = cp.refusals(refs, "main", {})
    assert len(refused) == 1 and "deletes" in refused[0]


def test_one_refusal_per_ref_and_a_mixed_push_is_refused_whole() -> None:
    text = _line("refs/heads/topic") + _line("refs/heads/main") + _line("refs/heads/main", local_ref="refs/heads/y")
    assert len(cp.refusals(cp.parse_refs(text), "main", {})) == 2


# ---- main: what the hook does
def test_main_refuses_with_exit_1_and_prints_both_shells_spellings(tmp_path: Path) -> None:
    code, err = _main(_project_json(tmp_path), _line("refs/heads/main"))
    assert code == 1
    assert "ALLOW_DEFAULT_PUSH=1 git push" in err  # a POSIX shell, Git Bash
    assert '$env:ALLOW_DEFAULT_PUSH = "1"' in err  # PowerShell


def test_main_lets_a_branch_go_with_exit_0_and_says_nothing(tmp_path: Path) -> None:
    code, err = _main(_project_json(tmp_path), _line("refs/heads/topic"))
    assert (code, err) == (0, "")


def test_main_with_the_variable_goes_and_says_the_default_branch_was_pushed_on_purpose(tmp_path: Path) -> None:
    code, err = _main(_project_json(tmp_path), _line("refs/heads/main"), env={"ALLOW_DEFAULT_PUSH": "1"})
    assert code == 0 and "allowed by ALLOW_DEFAULT_PUSH=1" in err


def test_main_reads_the_default_branch_from_project_json(tmp_path: Path) -> None:
    root = _project_json(tmp_path, "develop")
    assert _main(root, _line("refs/heads/main"))[0] == 0
    assert _main(root, _line("refs/heads/develop"))[0] == 1


@pytest.mark.parametrize("broken", [None, "{not json", '{"name": "x"}'])
def test_records_that_cannot_say_which_branch_is_the_default_stop_the_push_with_exit_2(
    tmp_path: Path, broken: str | None
) -> None:
    if broken is not None:
        (tmp_path / "project.json").write_text(broken, encoding="utf-8")
    code, err = _main(tmp_path, _line("refs/heads/topic"))
    assert code == 2 and "project.json" in err and "ALLOW_DEFAULT_PUSH=1" in err


def test_unreadable_records_with_the_variable_set_let_the_push_go(tmp_path: Path) -> None:
    code, err = _main(tmp_path, _line("refs/heads/topic"), env={"ALLOW_DEFAULT_PUSH": "1"})
    assert code == 0 and "project.json" in err


def test_a_push_of_tags_only_does_not_need_the_records(tmp_path: Path) -> None:
    assert _main(tmp_path, _line("refs/tags/v1", local_ref="refs/tags/v1"))[0] == 0


def test_a_malformed_line_stops_the_push_with_exit_2(tmp_path: Path) -> None:
    code, err = _main(_project_json(tmp_path), "refs/heads/x a\n")
    assert code == 2 and "cannot run" in err


# ---- Git LFS: the template's pre-push hook runs git-lfs's where the repository uses it
class LfsRunner:
    """git with one ``.gitattributes``, in a folder (``git lfs track`` run there), that routes ``*.png`` through LFS;
    records the ``git lfs pre-push`` call. The root has none, so the folder's is found only through git's listing."""

    def __init__(self, lfs_code: int | None = 0, attributes: str = "*.png filter=lfs diff=lfs merge=lfs -text\n"):
        self.lfs_code = lfs_code
        self.attributes = attributes
        self.lfs_calls: list[tuple[list[str], str | None]] = []

    def __call__(self, argv: list[str], cwd: Path, text: str | None) -> subprocess.CompletedProcess[str] | None:
        if argv[:3] == ["git", "ls-files", "-z"]:
            (cwd / "assets").mkdir(exist_ok=True)
            (cwd / "assets" / ".gitattributes").write_text(self.attributes, encoding="utf-8")
            return subprocess.CompletedProcess(argv, 0, "assets/.gitattributes\0", "")
        if argv[:3] == ["git", "lfs", "pre-push"]:
            self.lfs_calls.append((argv, text))
            return None if self.lfs_code is None else subprocess.CompletedProcess(argv, self.lfs_code, "", "lfs: x")
        raise AssertionError(argv)


def test_where_lfs_is_used_git_lfs_pre_push_gets_the_same_arguments_and_lines(tmp_path: Path) -> None:
    runner = LfsRunner()
    text = _line("refs/heads/topic")
    code, _ = _main(_project_json(tmp_path), text, runner=runner)
    assert code == 0
    assert runner.lfs_calls == [(["git", "lfs", "pre-push", "origin", "https://example.org/o/r.git"], text)]


def test_git_lfs_failing_fails_the_push_with_its_exit_code(tmp_path: Path) -> None:
    code, err = _main(_project_json(tmp_path), _line("refs/heads/topic"), runner=LfsRunner(lfs_code=3))
    assert code == 3 and "lfs: x" in err


def test_git_lfs_missing_where_lfs_is_used_stops_the_push_as_git_lfs_s_own_hook_does(tmp_path: Path) -> None:
    code, err = _main(_project_json(tmp_path), _line("refs/heads/topic"), runner=LfsRunner(lfs_code=None))
    assert code == 2 and "git-lfs" in err and "not found" in err


def test_a_refused_push_never_reaches_git_lfs(tmp_path: Path) -> None:
    runner = LfsRunner()
    assert _main(_project_json(tmp_path), _line("refs/heads/main"), runner=runner)[0] == 1
    assert runner.lfs_calls == []


def test_a_commented_out_lfs_line_routes_nothing(tmp_path: Path) -> None:
    runner = LfsRunner(attributes="# *.png filter=lfs diff=lfs merge=lfs -text\n")
    assert _main(_project_json(tmp_path), _line("refs/heads/topic"), runner=runner)[0] == 0
    assert runner.lfs_calls == []


def test_git_that_cannot_list_the_attributes_files_still_reads_the_root_s(tmp_path: Path) -> None:
    (tmp_path / ".gitattributes").write_text("*.bin filter=lfs -text\n", encoding="utf-8")

    def runner(argv, cwd, text):
        if argv[:2] == ["git", "ls-files"]:
            return subprocess.CompletedProcess(argv, 128, "", "fatal: not a git repository")
        return subprocess.CompletedProcess(argv, 0, "", "")

    assert cp.lfs_answer(tmp_path, runner)[0] is True


class Recording:
    """git that lists ``names`` as the attributes files and answers ``git lfs pre-push`` with ``lfs`` (None: git-lfs
    is not installed); records every command."""

    def __init__(self, names: tuple[str, ...] = (".gitattributes",), lfs: int | None = 0):
        self.names, self.lfs = names, lfs
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], cwd: Path, text: str | None) -> subprocess.CompletedProcess[str] | None:
        self.calls.append(argv)
        if argv[:2] == ["git", "ls-files"]:
            return subprocess.CompletedProcess(argv, 0, "".join(f"{n}\0" for n in self.names), "")
        if argv[:3] == ["git", "lfs", "pre-push"]:
            return None if self.lfs is None else subprocess.CompletedProcess(argv, self.lfs, "", "")
        raise AssertionError(argv)

    def listed(self) -> bool:
        return any(argv[:2] == ["git", "ls-files"] for argv in self.calls)

    def handed(self) -> bool:
        return any(argv[:3] == ["git", "lfs", "pre-push"] for argv in self.calls)


def _unreadable(monkeypatch, *names: str) -> None:
    """``read_text`` raises for the files called ``names`` that exist, as a file with no read permission does."""
    real = Path.read_text

    def read_text(self: Path, *args, **kwargs) -> str:
        if self.name in names and self.is_file():
            raise PermissionError(13, "Permission denied", str(self))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)


def test_an_attributes_file_that_cannot_be_read_is_could_not_tell_not_no_lfs(tmp_path: Path, monkeypatch) -> None:
    """An unreadable ``.gitattributes`` may route a path through LFS; reading it as "no LFS" would let a push go
    without its objects (review D23)."""
    (tmp_path / ".gitattributes").write_text("*.png filter=lfs -text\n", encoding="utf-8")
    _unreadable(monkeypatch, ".gitattributes")
    assert cp.lfs_answer(tmp_path, Recording()) == (None, [".gitattributes"])  # could not tell, and why
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "lfs.attributes").write_text("*.bin filter=lfs -text\n", encoding="utf-8")
    routed = Recording(names=(".gitattributes", "sub/lfs.attributes"))
    assert cp.lfs_answer(tmp_path, routed)[0] is True  # another file that routes through LFS is a yes
    assert cp.lfs_answer(tmp_path / "sub", Recording(names=()))[0] is False  # no file at all is a no


def test_an_unreadable_attributes_file_hands_the_push_to_git_lfs_where_it_is_installed(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / ".gitattributes").write_text("*.png filter=lfs -text\n", encoding="utf-8")
    _project_json(tmp_path)
    _unreadable(monkeypatch, ".gitattributes")
    runner = Recording()
    code, err = _main(tmp_path, _line("refs/heads/topic"), runner=runner)
    assert code == 0 and runner.handed(), err
    assert ".gitattributes" in err and "cannot be read" in err


def test_an_unreadable_attributes_file_without_git_lfs_stops_the_push_naming_the_file(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / ".gitattributes").write_text("*.png filter=lfs -text\n", encoding="utf-8")
    _project_json(tmp_path)
    _unreadable(monkeypatch, ".gitattributes")
    code, err = _main(tmp_path, _line("refs/heads/topic"), runner=Recording(lfs=None))
    assert code == 2 and ".gitattributes" in err and "cannot be read" in err and "git-lfs" in err, err


def test_a_root_attributes_file_that_routes_through_lfs_needs_no_listing_of_the_others(tmp_path: Path) -> None:
    """The listing walks the working tree on every push; the root's file answers first when it can (review D23)."""
    (tmp_path / ".gitattributes").write_text("*.png filter=lfs -text\n", encoding="utf-8")
    runner = Recording()
    assert cp.lfs_answer(tmp_path, runner)[0] is True and not runner.listed()
    (tmp_path / ".gitattributes").write_text("*.txt text\n", encoding="utf-8")
    runner = Recording()
    assert cp.lfs_answer(tmp_path, runner)[0] is False and runner.listed()  # the others are still read when it does not


def test_the_check_reads_lfs_by_one_path() -> None:
    """``check()`` asks ``lfs_answer``; a second entry point only the tests called was a second path to keep."""
    assert not hasattr(cp, "uses_lfs")


# ---- the real thing: git runs the hook, hands it its arguments and lines, and honours its exit code
def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env, check=False)


@pytest.fixture
def pushing(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """A clone whose pre-push hook runs this tool, and a bare remote it pushes to; git's own settings left out."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "ALLOW_DEFAULT_PUSH"}
    env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
    remote, repo = tmp_path / "remote.git", tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True, env=env)
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, env=env)
    _project_json(repo)
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    python, tool = Path(sys.executable).as_posix(), (ROOT / "tools" / "check_push.py").as_posix()
    hook = f'#!/bin/sh\nexec "{python}" "{tool}" --root "{repo.as_posix()}" "$@"\n'
    (hooks / "pre-push").write_text(hook, encoding="utf-8", newline="\n")
    (hooks / "pre-push").chmod(0o755)
    for args in (
        ("config", "user.name", "Ada Example"),
        ("config", "user.email", "ada@example.org"),
        ("config", "core.hooksPath", hooks.as_posix()),
        ("remote", "add", "origin", remote.as_posix()),
        ("add", "project.json"),
        ("commit", "-q", "-m", "one"),
    ):
        assert _git(repo, *args, env=env).returncode == 0, args
    return repo, env


def test_git_runs_the_hook_on_a_real_push_and_refuses_the_second_push_to_the_default_branch(pushing) -> None:
    repo, env = pushing
    first = _git(repo, "push", "-q", "origin", "main", env=env)
    assert first.returncode == 0, first.stderr  # it creates the branch on an empty remote
    assert _git(repo, "commit", "-q", "--allow-empty", "-m", "two", env=env).returncode == 0
    second = _git(repo, "push", "-q", "origin", "main", env=env)
    assert second.returncode != 0 and "ALLOW_DEFAULT_PUSH" in second.stderr
    topic = _git(repo, "push", "-q", "origin", "main:refs/heads/topic", env=env)
    assert topic.returncode == 0, topic.stderr
    allowed = _git(repo, "push", "-q", "origin", "main", env={**env, "ALLOW_DEFAULT_PUSH": "1"})
    assert allowed.returncode == 0, allowed.stderr
    remote_main = _git(repo, "ls-remote", "origin", "refs/heads/main", env=env).stdout.split()[0]
    assert remote_main == _git(repo, "rev-parse", "HEAD", env=env).stdout.strip()


@pytest.mark.skipif(shutil.which("git-lfs") is None, reason="git-lfs is not installed on this machine")
def test_with_real_git_lfs_the_objects_are_pushed_through_the_template_s_hook(pushing) -> None:
    repo, env = pushing
    assert _git(repo, "lfs", "install", "--local", "--skip-repo", env=env).returncode == 0
    (repo / ".gitattributes").write_text("*.bin filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8")
    (repo / "asset.bin").write_bytes(b"\x00\x01 an asset " * 64)
    for args in (("add", ".gitattributes", "asset.bin"), ("commit", "-q", "-m", "an asset")):
        assert _git(repo, *args, env=env).returncode == 0, args
    pushed = _git(repo, "push", "origin", "main:refs/heads/topic", env=env)
    assert pushed.returncode == 0, pushed.stderr
    remote = repo.parent / "remote.git"
    objects = [p for p in (remote / "lfs" / "objects").rglob("*") if p.is_file()]
    assert len(objects) == 1  # git lfs pre-push ran, and uploaded the one object
