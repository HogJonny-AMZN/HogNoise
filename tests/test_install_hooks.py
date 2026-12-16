"""
Framework: tests for tools/install_hooks.py (point a clone at .githooks/ and make the hooks executable).
Package: tests/test_install_hooks
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import install_hooks as ih  # noqa: E402
from pins import proven  # noqa: E402

# Every input of these tests is a managed file and they read nothing a repository wrote: where the lock says
# those files are the release's, the release has run them (Docs/standards/testing.md).
pytestmark = proven(
    "tests/test_install_hooks.py",
    "tests/test_tooling.py",
    ".githooks/pre-commit",
    ".githooks/commit-msg",
    ".githooks/pre-push",
)


def _git_repo(path: Path, *, hooks: bool = True) -> Path:
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    if hooks:
        (path / ".githooks").mkdir()
        for name in ih.HOOKS:
            (path / ".githooks" / name).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8", newline="\n")
    return path


def _hooks_path(path: Path) -> str:
    done = subprocess.run(
        ["git", "-C", str(path), "config", "--local", "--get", "core.hooksPath"], capture_output=True, text=True
    )
    return done.stdout.strip()


def test_the_hook_files_the_framework_ships_are_the_ones_the_installer_expects() -> None:
    for name in ih.HOOKS:
        assert (ROOT / ih.HOOKS_DIR / name).is_file(), name


def test_status_names_each_way_a_clone_can_be_not_ready(tmp_path: Path) -> None:
    assert ih.status(tmp_path) == "not-git"
    repo = _git_repo(tmp_path / "repo")
    assert ih.status(repo) == "not-configured"
    subprocess.run(["git", "-C", str(repo), "config", "--local", "core.hooksPath", "elsewhere"], check=True)
    assert ih.status(repo) == "not-configured"  # pointed at the wrong folder
    subprocess.run(["git", "-C", str(repo), "config", "--local", "core.hooksPath", ih.HOOKS_DIR], check=True)
    (repo / ".githooks" / "commit-msg").unlink()
    assert ih.status(repo) == "missing-files"


@pytest.mark.skipif(os.name == "nt", reason="Windows has no execute bit to lose")
def test_a_hook_without_the_execute_bit_is_named(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)
    subprocess.run(["git", "-C", str(repo), "config", "--local", "core.hooksPath", ih.HOOKS_DIR], check=True)
    for name in ih.HOOKS:
        (repo / ".githooks" / name).chmod(0o644)
    assert ih.status(repo) == "not-executable"


def test_install_points_the_clone_at_the_folder_and_reports_installed(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)
    assert ih.install(repo) == "installed"
    assert _hooks_path(repo) == ".githooks"
    assert ih.status(repo) == "installed"


@pytest.mark.skipif(os.name == "nt", reason="Windows has no execute bit")
def test_install_makes_the_hooks_executable(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)
    for name in ih.HOOKS:
        (repo / ".githooks" / name).chmod(0o644)
    ih.install(repo)
    assert all(os.access(repo / ".githooks" / name, os.X_OK) for name in ih.HOOKS)


def test_install_twice_changes_nothing_more(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)
    ih.install(repo)
    config = (repo / ".git" / "config").read_text(encoding="utf-8")
    assert ih.install(repo) == "installed"
    assert (repo / ".git" / "config").read_text(encoding="utf-8") == config


def test_install_refuses_what_it_cannot_install(tmp_path: Path) -> None:
    with pytest.raises(ih.HooksError, match="not a git checkout"):
        ih.install(tmp_path)
    repo = _git_repo(tmp_path / "repo", hooks=False)
    with pytest.raises(ih.HooksError, match="no pre-commit, commit-msg"):
        ih.install(repo)
    assert _hooks_path(repo) == ""  # and it changed nothing


def test_main_exit_codes(tmp_path: Path, capsys) -> None:
    repo = _git_repo(tmp_path / "repo")
    assert ih.main(["--check", "--root", str(repo)]) == 1  # not installed
    assert "hooks: not-configured" in capsys.readouterr().out
    assert _hooks_path(repo) == ""  # --check changed nothing
    assert ih.main(["--root", str(repo)]) == 0
    assert "hooks: installed" in capsys.readouterr().out
    assert ih.main(["--check", "--root", str(repo)]) == 0
    assert ih.main(["--check", "--root", str(tmp_path)]) == 2  # not a git checkout
    assert "not a git checkout" in capsys.readouterr().err
    assert ih.main(["--root", str(tmp_path)]) == 2


def test_git_that_cannot_run_is_reported_not_a_traceback(tmp_path: Path, capsys, monkeypatch) -> None:
    repo = _git_repo(tmp_path)

    def refuse(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(ih.subprocess, "run", refuse)
    assert ih.main(["--root", str(repo)]) == 2
    assert "cannot run git" in capsys.readouterr().err
    assert ih.main(["--check", "--root", str(repo)]) == 2  # git failing is not "no .git" and not "not configured"
    assert "cannot run git" in capsys.readouterr().err
    with pytest.raises(ih.HooksError, match="cannot run git"):
        ih.status(repo)


def test_a_git_that_fails_is_an_error_not_a_setup_state(tmp_path: Path, monkeypatch) -> None:
    repo = _git_repo(tmp_path)
    real_run = subprocess.run

    def broken(argv, **kwargs):
        if "--get" in argv:
            return subprocess.CompletedProcess(argv, 128, stdout="", stderr="fatal: bad config file")
        return real_run(argv, **kwargs)

    monkeypatch.setattr(ih.subprocess, "run", broken)
    with pytest.raises(ih.HooksError, match="bad config file"):
        ih.status(repo)


def test_a_setting_that_is_simply_not_set_is_not_configured_not_an_error(tmp_path: Path) -> None:
    assert ih.status(_git_repo(tmp_path)) == "not-configured"


def test_the_runner_reminder_survives_a_git_that_fails(tmp_path: Path, monkeypatch) -> None:
    import check

    repo = _git_repo(tmp_path)

    def refuse(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(ih.subprocess, "run", refuse)
    assert check.hooks_note(repo) == ""  # a reminder is never worth failing the run for


def test_a_failed_chmod_leaves_the_clone_unconfigured(tmp_path: Path, monkeypatch) -> None:
    repo = _git_repo(tmp_path)

    def refuse(self, mode):
        raise PermissionError("read-only checkout")

    monkeypatch.setattr(Path, "chmod", refuse)
    with pytest.raises(ih.HooksError):
        ih.install(repo)
    assert _hooks_path(repo) == ""  # not pointed at hooks that cannot run


# ---- Git LFS (#519): git-lfs's hooks chained, and a push that would skip git lfs pre-push named
LFS_ATTRIBUTES = "*.bin filter=lfs diff=lfs merge=lfs -text\n"
TEMPLATE_PRE_PUSH = '#!/bin/sh\nexec uv run python tools/check_push.py "$@"\n'


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True)
    return done.stdout


def _lfs_repo(path: Path, attributes: str = LFS_ATTRIBUTES) -> Path:
    """A repository whose ``.gitattributes`` routes ``*.bin`` through LFS, with the template's pre-push, all
    committed, so ``git status`` shows only what the installer leaves behind."""
    repo = _git_repo(path)
    (repo / ".githooks" / "pre-push").write_text(TEMPLATE_PRE_PUSH, encoding="utf-8", newline="\n")
    (repo / ".gitattributes").write_text(attributes, encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    # tracked executable, as a repository holds them: else install's chmod shows as a mode change where git sees one
    _git(repo, "update-index", "--chmod=+x", *(f"{ih.HOOKS_DIR}/{name}" for name in ih.HOOKS))
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-q", "-m", "start")
    return repo


def test_in_a_repository_that_uses_lfs_install_writes_git_lfs_s_hooks_and_git_status_shows_none(tmp_path: Path) -> None:
    from test_tooling import _lfs_hook_problem  # the hooks test's own reading of git-lfs's shape

    repo = _lfs_repo(tmp_path)
    assert ih.install(repo) == "installed"
    for name in ih.LFS_HOOKS:
        text = (repo / ".githooks" / name).read_bytes().decode("utf-8")
        assert _lfs_hook_problem(name, text) is None, name
        assert text.endswith(f'git lfs {name} "$@"\n')
    assert _git(repo, "status", "--porcelain", "--untracked-files=all") == ""
    assert ih.install(repo) == "installed"  # twice: nothing more is written to the exclude file
    exclude = Path(_git(repo, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude").strip())
    text = exclude.read_text(encoding="utf-8")
    assert all(text.count(f"/{ih.HOOKS_DIR}/{name}\n") == 1 for name in ih.LFS_HOOKS)


def _exclude(repo: Path) -> Path:
    return Path(_git(repo, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude").strip())


@pytest.mark.parametrize(
    "mine",
    [
        b"caf\xe9.tmp\n",  # Latin-1, not UTF-8
        b"\xff\xfe*.bak",  # no final line feed, and bytes UTF-8 never starts with
        b"/.githooks/post-merge\r\n",  # one of ours already, with a carriage return
        b"",
    ],
)
def test_an_exclude_file_in_any_encoding_is_kept_byte_for_byte_and_added_to(tmp_path: Path, mine: bytes) -> None:
    # #519's review: info/exclude is the person's file, and reading it as UTF-8 raised on anything else (ledger P-15)
    repo = _lfs_repo(tmp_path)
    exclude = _exclude(repo)
    exclude.write_bytes(mine)
    assert ih.install(repo) == "installed"
    after = exclude.read_bytes()
    assert after.startswith(mine)
    lines = after.replace(b"\r\n", b"\n").split(b"\n")
    for name in ih.LFS_HOOKS:
        assert lines.count(f"/{ih.HOOKS_DIR}/{name}".encode()) == 1, name
    assert _git(repo, "status", "--porcelain", "--untracked-files=all") == ""


def test_an_exclude_file_that_cannot_be_read_is_reported_not_a_traceback(tmp_path: Path, capsys) -> None:
    repo = _lfs_repo(tmp_path)
    exclude = _exclude(repo)
    exclude.unlink(missing_ok=True)
    exclude.mkdir(parents=True)  # there, and reading it fails
    assert ih.main(["--root", str(repo)]) == 2
    assert "info" in capsys.readouterr().err


def test_without_lfs_install_writes_no_git_lfs_hook(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)
    assert ih.install(repo) == "installed"
    assert not any((repo / ".githooks" / name).exists() for name in ih.LFS_HOOKS)


def test_install_keeps_a_git_lfs_hook_already_there(tmp_path: Path) -> None:
    repo = _lfs_repo(tmp_path)
    mine = '#!/bin/sh\ngit lfs post-merge "$@"\n'
    (repo / ".githooks" / "post-merge").write_text(mine, encoding="utf-8", newline="\n")
    ih.install(repo)
    assert (repo / ".githooks" / "post-merge").read_text(encoding="utf-8") == mine


def test_status_where_lfs_is_used_names_a_pre_push_that_does_not_run_git_lfs_pre_push(tmp_path: Path, capsys) -> None:
    repo = _lfs_repo(tmp_path)
    ih.install(repo)
    (repo / ".githooks" / "pre-push").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8", newline="\n")
    assert ih.status(repo) == "lfs-pre-push-missing"
    assert ih.main(["--check", "--root", str(repo)]) == 1
    out = capsys.readouterr().out
    assert "hooks: lfs-pre-push-missing" in out and "git lfs pre-push" in out and "without their objects" in out


@pytest.mark.parametrize("lfs", [True, False])
def test_git_lfs_s_own_pre_push_in_place_of_the_template_s_is_named_to_restore(
    tmp_path: Path, capsys, lfs: bool
) -> None:
    # #519's second review: the hooks test and updating.md refuse git-lfs's own pre-push (it drops the guard on the
    # default branch); status agrees, and says what to do, whether or not LFS is in use
    repo = _lfs_repo(tmp_path) if lfs else _git_repo(tmp_path)
    ih.install(repo)
    (repo / ".githooks" / "pre-push").write_text(ih.lfs_hook_text("pre-push"), encoding="utf-8", newline="\n")
    assert ih.status(repo) == "pre-push-replaced"
    assert ih.main(["--check", "--root", str(repo)]) == 1
    out = capsys.readouterr().out
    assert "git checkout -- .githooks/pre-push" in out and "default branch" in out


def test_the_reason_for_missing_git_lfs_hooks_agrees_with_how_many(tmp_path: Path) -> None:
    repo = _lfs_repo(tmp_path)
    ih.install(repo)
    (repo / ".githooks" / "post-merge").unlink()
    assert "git-lfs's post-merge hook is not in" in ih.reason("lfs-hooks-missing", repo)
    (repo / ".githooks" / "post-commit").unlink()
    assert "git-lfs's post-commit, post-merge hooks are not in" in ih.reason("lfs-hooks-missing", repo)


posix_only = pytest.mark.skipif(os.name == "nt", reason="Windows has no execute bit and no POSIX permissions")
not_root = pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root reads and writes anything")


@posix_only
def test_a_left_over_git_lfs_hook_without_the_execute_bit_is_no_loop_once_lfs_is_dropped(tmp_path: Path) -> None:
    # #519's second review: status counted a git-lfs hook's execute bit with LFS gone, install made it executable only
    # with LFS in use, so both said not-executable and the advice was make hooks, again. Git runs no hook that is not
    # executable, so with LFS gone a left-over is not counted, and is not made live either.
    repo = _git_repo(tmp_path)
    (repo / ".githooks" / "post-commit").write_text(ih.lfs_hook_text("post-commit"), encoding="utf-8", newline="\n")
    (repo / ".githooks" / "post-commit").chmod(0o644)
    assert ih.install(repo) == "installed"
    assert ih.status(repo) == "installed"
    assert not os.access(repo / ".githooks" / "post-commit", os.X_OK)


@posix_only
@not_root
def test_a_pre_push_that_cannot_be_read_is_named_exit_2(tmp_path: Path, capsys) -> None:
    repo = _lfs_repo(tmp_path)
    ih.install(repo)
    pre_push = repo / ".githooks" / "pre-push"
    pre_push.chmod(0o311)
    try:
        assert ih.main(["--check", "--root", str(repo)]) == 2
        assert "cannot read .githooks/pre-push" in capsys.readouterr().err
    finally:
        pre_push.chmod(0o755)


@posix_only
@not_root
def test_a_hooks_folder_that_cannot_be_written_is_named_exit_2(tmp_path: Path, capsys) -> None:
    repo = _lfs_repo(tmp_path)
    folder = repo / ".githooks"
    folder.chmod(0o555)
    try:
        assert ih.main(["--root", str(repo)]) == 2
        assert "cannot write git-lfs's hooks" in capsys.readouterr().err
    finally:
        folder.chmod(0o755)


def test_a_dangling_link_where_a_git_lfs_hook_goes_is_exit_2_not_a_traceback(tmp_path: Path, capsys) -> None:
    repo = _lfs_repo(tmp_path)
    try:
        (repo / ".githooks" / "post-merge").symlink_to(tmp_path / "nowhere")
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")
    assert ih.main(["--root", str(repo)]) == 2
    err = capsys.readouterr().err
    assert "cannot write git-lfs's hooks" in err and "Traceback" not in err


def test_git_that_cannot_say_where_the_exclude_file_is_stops_install_unconfigured(tmp_path: Path, monkeypatch) -> None:
    repo = _lfs_repo(tmp_path)
    real = ih._git

    def broken(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
        if args[:1] == ("rev-parse",):
            return subprocess.CompletedProcess(["git", *args], 128, "", "fatal: broken")
        return real(root, *args)

    monkeypatch.setattr(ih, "_git", broken)
    with pytest.raises(ih.HooksError, match="info/exclude"):
        ih.install(repo)
    assert _hooks_path(repo) == ""


def test_status_where_lfs_is_used_names_a_git_lfs_hook_that_is_missing(tmp_path: Path, capsys) -> None:
    repo = _lfs_repo(tmp_path)
    ih.install(repo)
    (repo / ".githooks" / "post-checkout").unlink()
    assert ih.status(repo) == "lfs-hooks-missing"
    assert ih.main(["--check", "--root", str(repo)]) == 1
    assert "post-checkout" in capsys.readouterr().out
    assert ih.main(["--root", str(repo)]) == 0  # install writes it again
    assert ih.status(repo) == "installed"


def test_without_lfs_a_pre_push_that_runs_no_git_lfs_is_still_installed(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)  # every hook is "exit 0"
    ih.install(repo)
    assert ih.status(repo) == "installed"
    assert ih.main(["--check", "--root", str(repo)]) == 0


def test_an_attributes_file_that_cannot_be_read_is_could_not_tell_not_no_lfs(tmp_path: Path, capsys) -> None:
    repo = _git_repo(tmp_path)
    (repo / ".gitattributes").mkdir()  # there, and reading it fails
    assert ih.install(repo) == "lfs-pre-push-missing"  # the push could skip git lfs pre-push: not "installed"
    assert not any((repo / ".githooks" / name).exists() for name in ih.LFS_HOOKS)  # nor written on a guess
    assert ih.main(["--check", "--root", str(repo)]) == 1
    assert "cannot be read" in capsys.readouterr().out
    (repo / ".githooks" / "pre-push").write_text(TEMPLATE_PRE_PUSH, encoding="utf-8", newline="\n")
    assert ih.status(repo) == "installed"  # the template's pre-push hands an unknown push to git lfs pre-push


def test_a_hook_that_cannot_be_made_executable_is_reported_not_a_traceback(tmp_path: Path, capsys, monkeypatch) -> None:
    repo = _git_repo(tmp_path)

    def refuse(self, mode):
        raise PermissionError("read-only checkout")

    monkeypatch.setattr(Path, "chmod", refuse)
    assert ih.main(["--root", str(repo)]) == 2
    err = capsys.readouterr().err
    assert "cannot make" in err and "read-only checkout" in err
