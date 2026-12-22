"""
Framework: tests for tools/review_policy.py (a pull request's review tier, the automated review asked for once, and
whether a review is posted and remedied).
Package: tests/test_review_policy

``tier`` runs the real git in a repository made in ``tmp_path``. ``request`` and ``remedied`` run against ``Forge``, a
fake runner holding the forge's answers as Python literals (trimmed from real pull requests, read-only), which
records every call, so "nothing was written" is asserted and not assumed.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import git_upstream as gu  # noqa: E402
import init as ini  # noqa: E402
import review_policy as rp  # noqa: E402
from pins import pins, proven  # noqa: E402

# Every input of these tests is a managed file and they read nothing a repository wrote: where the lock says
# those files are the release's, the release has run them (Docs/standards/testing.md).
pytestmark = proven(
    "tests/test_review_policy.py",
    "tests/git_upstream.py",
    ".agents/skills/deliberate-review/references/rubric.md",
)


# --------------------------------------------------------------------------- real git, in tmp_path
def git(repo: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    identity = ["-c", "user.name=Test Person", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false"]
    # automatic maintenance off: a commit can leave a detached ``git maintenance run --auto`` holding a lock in
    # ``.git`` after it returns, and ``gu.Shapes`` copies the folder (issue 545)
    quiet = ["-c", "maintenance.auto=false", "-c", "gc.auto=0"]
    done = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.autocrlf=false", "-c", "core.hooksPath=", *quiet, *identity, *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def write(repo: Path, relative: str, text: str | bytes) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8", newline="\n")


def lines(n: int, word: str = "x") -> str:
    return "".join(f"{word}{i} = {i}\n" for i in range(n))


def commit(repo: Path, message: str = "change") -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", message)


def commit_sha(repo: Path, message: str = "change") -> str:
    """``commit``, and the new commit's sha: one more git process, so only where a test reads it."""
    commit(repo, message)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture(scope="module")
def shapes(tmp_path_factory: pytest.TempPathFactory) -> gu.Shapes:
    """The repositories the fixtures below start from, built once a module in pytest's own folder and copied per
    test: each is several git processes, and on Windows a process costs tens of milliseconds."""
    return gu.Shapes(tmp_path_factory.mktemp("shapes"))


def _shaped(tmp_path: Path, shapes: gu.Shapes, key: str, *steps) -> Path:
    """A copy, in ``tmp_path/repo``, of the repository ``_first`` makes with ``steps`` then run on it in order."""

    def build(folder: Path) -> None:
        made = _first(folder / "repo")
        for step in steps:
            step(made)

    shapes.copy(key, build, tmp_path)
    return tmp_path / "repo"


@pytest.fixture
def repo(tmp_path: Path, shapes: gu.Shapes) -> Path:
    return _shaped(tmp_path, shapes, "repo")


def _first(made: Path) -> Path:
    """A repository with ``project.json`` and ``src/keep.py`` committed on ``main``, on a branch ``work`` from it."""
    made.mkdir()
    git(made, "init", "-q", "-b", "main")
    project = {
        "name": "x",
        "slug": "x",
        "owner": {"name": "Test Person", "email": "test@example.org"},
        "default_branch": "main",
        "signoff": False,
        "hygiene": [],
    }
    write(made, "project.json", json.dumps(project))
    write(made, "src/keep.py", "keep = 1\n")
    commit(made, "first")
    git(made, "switch", "-q", "-c", "work")
    return made


def tier(repo: Path, *extra: str, environ: dict[str, str] | None = None) -> tuple[int, str]:
    out: list[str] = []
    code = rp.main(["tier", "--base", "main", "--root", str(repo), *extra], environ=environ or {}, say=out.append)
    return code, "\n".join(out)


def tier_env(repo: Path, environ: dict[str, str]) -> tuple[int, str]:
    out: list[str] = []
    code = rp.main(["tier", "--root", str(repo)], environ=environ, say=out.append)
    return code, "\n".join(out)


# --------------------------------------------------------------------------- task 2: the two commits
def test_the_base_is_resolved_and_an_empty_change_is_none(repo: Path) -> None:
    assert tier(repo) == (0, "none: no code changed by hand")


def test_base_and_head_from_the_environment(repo: Path) -> None:
    base = git(repo, "rev-parse", "main")
    write(repo, "src/a.py", lines(5))
    head = commit_sha(repo)
    write(repo, "src/later.py", lines(500))  # after HEAD: not read
    commit(repo)
    assert tier_env(repo, {"BASE": base, "HEAD": head}) == (0, "ordinary: 5 changed lines of code")


@pytest.mark.parametrize(
    ("environ", "why"),
    [
        ({"BASE": "1" * 40}, "BASE and HEAD must both be set"),
        ({"HEAD": "1" * 40}, "HEAD is set without BASE"),
        ({"BASE": "main", "HEAD": "1" * 40}, "BASE and HEAD must both be set"),
        ({"HEAD": "not-a-hash"}, "HEAD is set without BASE"),
    ],
)
def test_a_half_or_malformed_environment_is_could_not_tell(repo: Path, environ: dict[str, str], why: str) -> None:
    git(repo, "update-ref", "refs/remotes/origin/main", "main")  # so the fallback base would resolve
    code, said = tier_env(repo, environ)
    assert code == 2 and said.startswith(f"could not tell: {why}")


@pytest.mark.parametrize("base", ["-x", "--output=evil", "no-such-branch", "1" * 40])
def test_a_base_that_does_not_resolve_is_could_not_tell(repo: Path, base: str) -> None:
    out: list[str] = []
    code = rp.main(["tier", f"--base={base}", "--root", str(repo)], environ={}, say=out.append)
    assert code == 2 and out[0].startswith("could not tell: ")


def test_no_merge_base_is_could_not_tell(repo: Path) -> None:
    git(repo, "switch", "-q", "--orphan", "alone")
    write(repo, "b.py", "b = 1\n")
    commit(repo)
    code, said = tier(repo)
    assert code == 2 and "merge base" in said


def test_a_base_that_moved_after_the_fork_changes_nothing(repo: Path) -> None:
    write(repo, "src/a.py", lines(5))
    commit(repo)
    git(repo, "switch", "-q", "main")
    write(repo, "src/big.py", lines(900))
    commit(repo)
    git(repo, "switch", "-q", "work")
    assert tier(repo) == (0, "ordinary: 5 changed lines of code")


def test_the_default_base_is_origin_of_the_default_branch(repo: Path) -> None:
    git(repo, "update-ref", "refs/remotes/origin/main", "main")
    write(repo, "src/a.py", lines(3))
    commit(repo)
    assert tier_env(repo, {}) == (0, "ordinary: 3 changed lines of code")


# --------------------------------------------------------------------------- uncommitted work (issue 545, item 1)
def test_uncommitted_work_is_warned_of_on_stderr_and_the_answer_is_unchanged(repo: Path, capsys) -> None:
    write(repo, "src/a.py", lines(3))
    commit(repo)
    write(repo, "src/staged.py", lines(300))
    git(repo, "add", "src/staged.py")  # in the index only
    write(repo, "src/keep.py", "keep = 2\n")  # changed in the working tree only
    write(repo, "tools/-new é.py", lines(3))  # untracked, with a name that is not plain
    code = rp.main(["tier", "--base", "main", "--root", str(repo)], environ={})
    out, err = capsys.readouterr()
    assert (code, out) == (0, "ordinary: 3 changed lines of code\n")
    assert err == "tier: 3 paths not committed; the answer covers commits only\n"


def test_one_uncommitted_path_is_named_in_the_singular(repo: Path, capsys) -> None:
    write(repo, "src/keep.py", "keep = 2\n")
    assert rp.main(["tier", "--base", "main", "--root", str(repo)], environ={}) == 0
    assert capsys.readouterr().err == "tier: 1 path not committed; the answer covers commits only\n"


def test_a_clean_tree_says_nothing_on_stderr_and_ignored_files_are_not_work(repo: Path, capsys) -> None:
    write(repo, "src/a.py", lines(3))
    commit(repo)
    write(repo, ".git/info/exclude", "*.log\n")
    write(repo, "run.log", "ignored\n")
    code = rp.main(["tier", "--base", "main", "--root", str(repo)], environ={})
    assert (code, capsys.readouterr()) == (0, ("ordinary: 3 changed lines of code\n", ""))


def test_commits_named_in_the_environment_are_not_warned_of_a_dirty_tree(repo: Path, capsys) -> None:
    base = git(repo, "rev-parse", "main")
    write(repo, "src/a.py", lines(5))
    head = commit_sha(repo)
    write(repo, "src/keep.py", "keep = 2\n")  # the answer is about BASE..HEAD, not this checkout
    assert rp.main(["tier", "--root", str(repo)], environ={"BASE": base, "HEAD": head}) == 0
    assert capsys.readouterr() == ("ordinary: 5 changed lines of code\n", "")


def test_a_tree_that_cannot_be_read_is_said_and_the_answer_is_unchanged(repo: Path, capsys) -> None:
    write(repo, "src/a.py", lines(3))
    commit(repo)

    def no_status(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if "status" in argv:
            return subprocess.CompletedProcess(argv, 128, b"", b"fatal: index file corrupt")
        return rp.run_ended(argv, **kwargs)

    code = rp.main(["tier", "--base", "main", "--root", str(repo)], run=no_status, environ={})
    out, err = capsys.readouterr()
    assert (code, out) == (0, "ordinary: 3 changed lines of code\n")
    assert err == (
        "tier: could not tell whether any path is not committed (fatal: index file corrupt);"
        " the answer covers commits only\n"
    )


@pytest.mark.parametrize(
    ("error", "why"),
    [(FileNotFoundError(2, "No such file", "git"), "No such file"), (subprocess.TimeoutExpired("git", 30), "30")],
)
def test_a_status_git_cannot_run_is_said_and_the_answer_is_unchanged(
    repo: Path, capsys, error: BaseException, why: str
) -> None:
    write(repo, "src/a.py", lines(3))
    commit(repo)

    def no_status(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if "status" in argv:
            raise error
        return rp.run_ended(argv, **kwargs)

    code = rp.main(["tier", "--base", "main", "--root", str(repo)], run=no_status, environ={})
    out, err = capsys.readouterr()
    assert (code, out) == (0, "ordinary: 3 changed lines of code\n")
    assert err.startswith("tier: could not tell whether any path is not committed (") and why in err
    assert err.endswith("); the answer covers commits only\n")


class Broken:
    """A runner that fails as git would fail, or cannot run it at all."""

    def __init__(self, error: BaseException | None = None, code: int = 128) -> None:
        self.error, self.code = error, code

    def __call__(self, argv: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        if self.error is not None:
            raise self.error
        return subprocess.CompletedProcess(argv, self.code, b"", b"fatal: broken")


@pytest.mark.parametrize(
    "run",
    [Broken(FileNotFoundError("git")), Broken(subprocess.TimeoutExpired("git", 30)), Broken(code=128)],
)
def test_git_missing_slow_or_failing_is_could_not_tell(repo: Path, run: Broken) -> None:
    out: list[str] = []
    code = rp.main(["tier", "--base", "main", "--root", str(repo)], run=run, environ={}, say=out.append)
    assert code == 2 and out[0].startswith("could not tell: ")


# --------------------------------------------------------------------------- task 3: the changes and the decision
def test_199_lines_are_ordinary_and_200_significant(repo: Path) -> None:
    write(repo, "src/a.py", lines(199))
    commit(repo)
    assert tier(repo) == (0, "ordinary: 199 changed lines of code")
    write(repo, "src/b.py", "b = 1\n")
    commit(repo)
    assert tier(repo) == (0, "significant: 200 changed lines of code outside tests")


@pytest.mark.parametrize("path", ["tools/x.py", "payload/tools/x.py"])
def test_a_new_tool_is_significant(repo: Path, path: str) -> None:
    write(repo, path, lines(3))
    commit(repo)
    assert tier(repo) == (0, f"significant: a new tool: {path}")


def test_a_new_file_in_a_tool_s_subfolder_is_ordinary(repo: Path) -> None:
    write(repo, "tools/sub/x.py", lines(3))
    commit(repo)
    assert tier(repo) == (0, "ordinary: 3 changed lines of code")


def test_both_hold_and_the_reason_names_the_count_first(repo: Path) -> None:
    write(repo, "tools/x.py", lines(250))
    commit(repo)
    assert tier(repo) == (0, "significant: 250 changed lines of code outside tests; a new tool: tools/x.py")


def test_a_renamed_tool_is_a_delete_and_an_add(repo: Path) -> None:
    git(repo, "switch", "-q", "main")
    write(repo, "tools/old.py", lines(3))
    commit(repo)
    git(repo, "switch", "-q", "work")
    git(repo, "merge", "-q", "main")
    git(repo, "mv", "tools/old.py", "tools/new.py")
    commit(repo)
    assert tier(repo) == (0, "significant: a new tool: tools/new.py")


def test_a_binary_file_counts_no_lines(repo: Path) -> None:
    write(repo, "src/blob.bin", bytes(range(256)))
    commit(repo)
    assert tier(repo) == (0, "ordinary: 0 changed lines of code")


def blob(repo: Path, text: str) -> str:
    write(repo, ".scratch", text)
    made = git(repo, "hash-object", "-w", ".scratch")
    (repo / ".scratch").unlink()
    return made


@pytest.mark.parametrize("mode", ["160000", "120000"])
def test_a_submodule_or_a_symbolic_link_changed_counts_one_and_one(repo: Path, mode: str) -> None:
    first, second = git(repo, "rev-parse", "HEAD"), git(repo, "rev-parse", "HEAD")
    if mode == "120000":
        first, second = blob(repo, "target-a"), blob(repo, "target-b")
    else:
        second = commit_sha(repo, "another commit to point at")
    git(repo, "switch", "-q", "main")
    git(repo, "update-index", "--add", "--cacheinfo", f"{mode},{first},vendor/x")
    git(repo, "commit", "-q", "-m", "add")
    git(repo, "switch", "-q", "work")
    git(repo, "reset", "-q", "--hard", "main")
    git(repo, "update-index", "--cacheinfo", f"{mode},{second},vendor/x")
    git(repo, "commit", "-q", "-m", "change")
    assert tier(repo) == (0, "ordinary: 2 changed lines of code")


def test_a_mode_change_is_code_with_no_lines(repo: Path) -> None:
    git(repo, "update-index", "--chmod=+x", "src/keep.py")
    git(repo, "commit", "-q", "-m", "mode")
    assert tier(repo) == (0, "ordinary: 0 changed lines of code")


def test_hostile_names_are_read_whole(repo: Path) -> None:
    write(repo, "src/a b.py", lines(5))
    write(repo, "src/-x.py", lines(5))
    write(repo, "src/été.py", lines(5))
    commit(repo)
    assert tier(repo) == (0, "ordinary: 15 changed lines of code")


def test_a_submodule_ignored_in_gitmodules_is_still_seen(repo: Path) -> None:
    sha = git(repo, "rev-parse", "HEAD")
    write(repo, ".gitmodules", '[submodule "sub"]\n\tpath = sub\n\turl = ./x\n\tignore = all\n')
    git(repo, "add", ".gitmodules")
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},sub")
    git(repo, "commit", "-q", "-m", "sub")
    code, said = tier(repo)
    assert code == 0 and said.startswith("ordinary: ")  # .gitmodules (4) and the submodule (1)
    assert said == "ordinary: 5 changed lines of code"


# --------------------------------------------------------------------------- task 4: rules 1 to 4
def test_only_markdown_is_none_but_an_upper_case_md_is_code(repo: Path) -> None:
    write(repo, "Docs/a.md", lines(300))
    commit(repo)
    assert tier(repo) == (0, "none: no code changed by hand")
    write(repo, "README.MD", lines(2))
    commit(repo)
    assert tier(repo) == (0, "ordinary: 2 changed lines of code")


@pytest.mark.parametrize("path", ["tests/x.py", "pkg/tests/data.json", "test_a.py", "src/a_test.py", "conftest.py"])
def test_only_tests_is_none(repo: Path, path: str) -> None:
    write(repo, path, lines(300))
    commit(repo)
    assert tier(repo) == (0, "none: no code changed by hand")


@pytest.mark.parametrize("path", ["framework.lock", "uv.lock"])
def test_the_locks_are_none(repo: Path, path: str) -> None:
    write(repo, path, lines(300))
    commit(repo)
    assert tier(repo) == (0, "none: no code changed by hand")


PYPROJECT = """[project]
name = "x"
version = "1.0.0"
dependencies = ["a"]

[project.optional-dependencies]
dev = ["b"]

[dependency-groups]
lint = ["c"]

[build-system]
requires = ["d"]

[tool.uv.sources]
a = { path = "a" }

[tool.ruff]
line-length = 100
"""


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('dependencies = ["a"]', 'dependencies = ["a", "z"]'),
        ('dev = ["b"]', 'dev = ["b", "z"]'),
        ('lint = ["c"]', 'lint = ["c", "z"]'),
        ('requires = ["d"]', 'requires = ["d", "z"]'),
        ('a = { path = "a" }', 'a = { path = "z" }'),
    ],
)
@pytest.mark.parametrize("folder", ["", "sub/"])
def test_a_pyproject_changed_only_in_its_dependencies_is_none(repo: Path, old: str, new: str, folder: str) -> None:
    git(repo, "switch", "-q", "main")
    write(repo, f"{folder}pyproject.toml", PYPROJECT)
    commit(repo)
    git(repo, "switch", "-q", "work")
    git(repo, "merge", "-q", "main")
    write(repo, f"{folder}pyproject.toml", PYPROJECT.replace(old, new))
    commit(repo)
    assert tier(repo) == (0, "none: no code changed by hand")


def test_a_pyproject_changed_elsewhere_or_unparseable_is_code(repo: Path) -> None:
    git(repo, "switch", "-q", "main")
    write(repo, "pyproject.toml", PYPROJECT)
    commit(repo)
    git(repo, "switch", "-q", "work")
    git(repo, "merge", "-q", "main")
    write(repo, "pyproject.toml", PYPROJECT.replace("line-length = 100", "line-length = 120"))
    commit(repo)
    assert tier(repo) == (0, "ordinary: 2 changed lines of code")
    write(repo, "pyproject.toml", PYPROJECT + "not = [valid\n")
    commit(repo)
    assert tier(repo) == (0, "ordinary: 1 changed lines of code")


# --------------------------------------------------------------------------- task 5: rules 5 and 6
MANIFEST = """[[rule]]
pattern = "tools/*.py"
module = "core"
kind = "managed"

[[rule]]
pattern = "Docs/seed/*.txt"
module = "core"
kind = "project-owned"
"""


def lock_of(files: dict[str, str], version: str) -> str:
    return json.dumps(
        {"template_version": version, "files": {p: ini.lock_hash(t.encode()) for p, t in files.items()}}, indent=2
    )


@pytest.fixture
def made(tmp_path: Path, shapes: gu.Shapes) -> Path:
    """A repository made from the template at 1.0.0, with a managed tool in its lock."""
    return _shaped(tmp_path, shapes, "made", _made)


def _made(repo: Path) -> Path:
    git(repo, "switch", "-q", "main")
    files = {"tools/m.py": lines(10), "tools/gone.py": lines(4)}
    for path, text in files.items():
        write(repo, path, text)
    write(repo, "framework.toml", '[framework]\ntemplate_version = "1.0.0"\nname = "x"\n')
    write(repo, "framework-manifest.toml", MANIFEST)
    write(repo, "framework.lock", lock_of(files, "1.0.0"))
    commit(repo, "made")
    git(repo, "switch", "-q", "work")
    git(repo, "merge", "-q", "main")
    return repo


def update(repo: Path, files: dict[str, str], *, extra: dict[str, str] | None = None) -> None:
    """Take a release 1.1.0 that brings ``files``; ``extra`` is written but not locked (a hand edit or a seed)."""
    for path, text in {**files, **(extra or {})}.items():
        write(repo, path, text)
    write(repo, "framework.toml", '[framework]\ntemplate_version = "1.1.0"\nname = "x"\n')
    write(repo, "framework.lock", lock_of(files, "1.1.0"))


def test_an_update_with_no_hand_edit_is_none(made: Path) -> None:
    update(made, {"tools/m.py": lines(300, "y"), "tools/gone.py": lines(4), "tools/new.py": lines(50)})
    commit(made)
    assert tier(made) == (0, "none: no code changed by hand")


def test_an_update_s_seed_and_deleted_managed_file_are_none(made: Path) -> None:
    (made / "tools/gone.py").unlink()
    update(made, {"tools/m.py": lines(10)}, extra={"Docs/seed/new.txt": lines(40)})
    commit(made)
    assert tier(made) == (0, "none: no code changed by hand")


def test_an_update_with_a_hand_edit_is_ordinary(made: Path) -> None:
    update(made, {"tools/m.py": lines(10), "tools/gone.py": lines(4)}, extra={"src/mine.py": lines(5)})
    commit(made)
    assert tier(made) == (0, "ordinary: 5 changed lines of code")


def test_a_managed_file_edited_with_its_lock_entry_outside_an_update_is_ordinary(made: Path) -> None:
    files = {"tools/m.py": lines(12), "tools/gone.py": lines(4)}
    write(made, "tools/m.py", files["tools/m.py"])
    write(made, "framework.lock", lock_of(files, "1.0.0"))
    commit(made)
    assert tier(made) == (0, "ordinary: 2 changed lines of code")


def test_a_base_that_took_an_update_after_the_fork_is_not_an_update(made: Path) -> None:
    write(made, "tools/m.py", lines(14))
    commit(made)
    git(made, "switch", "-q", "main")
    write(made, "framework.toml", '[framework]\ntemplate_version = "1.1.0"\nname = "x"\n')
    commit(made)
    git(made, "switch", "-q", "work")
    assert tier(made) == (0, "ordinary: 4 changed lines of code")


def test_an_update_with_a_lock_that_does_not_parse_is_could_not_tell(made: Path) -> None:
    update(made, {"tools/m.py": lines(10)})
    write(made, "framework.lock", "{not json")
    commit(made)
    code, said = tier(made)
    assert code == 2 and "framework.lock" in said


def test_an_update_with_no_lock_sets_nothing_aside_by_rule_5(made: Path) -> None:
    update(made, {"tools/m.py": lines(13)})
    (made / "framework.lock").unlink()
    commit(made)
    # tools/m.py's 3 lines, and framework.toml's version line (1 and 1): rule 5 is off without a lock
    assert tier(made) == (0, "ordinary: 5 changed lines of code")


@pytest.fixture
def template(tmp_path: Path, shapes: gu.Shapes) -> Path:
    """The template itself: a payload and its rendered copy at the root."""
    return _shaped(tmp_path, shapes, "template", _template)


def _template(repo: Path) -> Path:
    git(repo, "switch", "-q", "main")
    write(repo, "payload/framework-manifest.toml", MANIFEST)
    write(repo, "payload/framework.toml", '[framework]\ntemplate_version = "1.0.0"\n')
    write(repo, "framework.toml", '[framework]\ntemplate_version = "1.0.0"\n')
    write(repo, "pyproject.toml", '[project]\nname = "t"\nversion = "1.0.0"\n')
    commit(repo, "template")
    git(repo, "switch", "-q", "work")
    git(repo, "merge", "-q", "main")
    return repo


def test_the_template_s_root_copy_of_a_payload_file_is_counted_once(template: Path) -> None:
    write(template, "payload/tools/a.py", lines(150))
    write(template, "tools/a.py", lines(150))
    commit(template)
    assert tier(template) == (0, "significant: a new tool: payload/tools/a.py")


def test_a_root_file_that_differs_from_its_payload_copy_is_counted(template: Path) -> None:
    write(template, "payload/src/a.py", lines(3))
    write(template, "src/a.py", lines(4))
    commit(template)
    assert tier(template) == (0, "ordinary: 7 changed lines of code")


def test_a_release_s_version_lines_are_none(template: Path) -> None:
    write(template, "payload/framework.toml", '[framework]\ntemplate_version = "1.0.1"\n')
    write(template, "framework.toml", '[framework]\ntemplate_version = "1.0.1"\n')
    write(template, "pyproject.toml", '[project]\nname = "t"\nversion = "1.0.1"\n')
    commit(template)
    assert tier(template) == (0, "none: no code changed by hand")


def test_a_release_s_version_beside_another_key_counts_the_whole_file(template: Path) -> None:
    """#553, taken the issue's second way: a version line is set aside only when it is the file's only change.
    Beside another key the file counts as git counts it, the version's two lines with the key's one."""
    write(template, "framework.toml", '[framework]\ntemplate_version = "1.0.1"\nupstream = "acme/t"\n')
    commit(template)
    assert tier(template) == (0, "ordinary: 3 changed lines of code")


def test_another_key_with_no_version_moved_counts_as_git_counts_it(template: Path) -> None:
    write(template, "framework.toml", '[framework]\ntemplate_version = "1.0.0"\nupstream = "acme/t"\n')
    commit(template)
    assert tier(template) == (0, "ordinary: 1 changed lines of code")


def test_outside_the_template_a_framework_toml_counts_its_version_lines(repo: Path) -> None:
    """The release's version lines are set aside in the template only; a made repository's bump is rule 5's."""
    write(repo, "framework.toml", '[framework]\ntemplate_version = "1.0.0"\n')
    commit(repo, "base")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "work")
    git(repo, "switch", "-q", "work")
    write(repo, "framework.toml", '[framework]\ntemplate_version = "1.0.1"\nupstream = "acme/t"\n')
    commit(repo)
    assert tier(repo) == (0, "ordinary: 3 changed lines of code")


# --------------------------------------------------------------------------- what make adapters writes (issue 531)
DENIES = [
    f"{tool}({command})"
    for tool in ("Bash", "PowerShell")
    for command in ("gh pr merge *", "git push *--force*", "git push -f*", "git push * -f*", "git push * +*")
]


def settings(**more: object) -> str:
    return json.dumps(more, indent=2) + "\n"


@pytest.mark.parametrize(("shape", "folder"), [("repo", ""), ("template", ""), ("template", "payload/")])
def test_the_adapters_denies_in_a_new_settings_file_are_none(
    request: pytest.FixtureRequest, shape: str, folder: str, caplog: pytest.LogCaptureFixture
) -> None:
    repo = request.getfixturevalue(shape)  # the payload's own settings are generated only in the template
    caplog.set_level("INFO", logger="tools.review_policy")
    write(repo, f"{folder}.claude/settings.json", settings(permissions={"deny": DENIES}))
    commit(repo)
    assert tier(repo, "-v") == (0, "none: no code changed by hand")
    assert f"{folder}.claude/settings.json: what make adapters writes" in caplog.text


def test_the_adapters_denies_added_to_a_project_s_own_settings_are_none(repo: Path) -> None:
    own = {"permissions": {"allow": ["Bash(make check)"], "deny": ["Bash(rm -rf *)"]}, "hooks": {}}
    write(repo, ".claude/settings.json", settings(**own))
    commit(repo, "base")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "work")
    git(repo, "switch", "-q", "work")
    own["permissions"]["deny"] = ["Bash(rm -rf *)", *DENIES]
    write(repo, ".claude/settings.json", settings(**own))
    commit(repo)
    assert tier(repo) == (0, "none: no code changed by hand")


@pytest.mark.parametrize(
    "data",
    [
        {"permissions": {"deny": [*DENIES, "Bash(curl *)"]}},  # a deny of the project's own
        {"permissions": {"deny": DENIES, "allow": ["Bash(*)"]}},  # an allow written by hand
        {"permissions": {"deny": DENIES}, "hooks": {"PreToolUse": []}},
    ],
)
def test_a_settings_file_changed_beyond_the_adapters_denies_is_counted(repo: Path, data: dict) -> None:
    """The file is the project's as well: only the denies ``make adapters`` writes are set aside (P-72: an allow
    the author writes is not excused by sitting beside them)."""
    write(repo, ".claude/settings.json", settings(**data))
    commit(repo)
    code, said = tier(repo)
    assert code == 0 and said.startswith("ordinary: "), said


@pytest.mark.parametrize(
    "text",
    [
        "{not json\n",
        "[]\n",
        '{"permissions": []}\n',
        '{"permissions": {"deny": 1}}\n',
        # round 2 of the 0.16.1 review: a deny that is not a string is not one make adapters writes, and an
        # unhashable one stopped the tier with a TypeError
        '{"permissions": {"deny": [{"a": 1}]}}\n',
        '{"permissions": {"deny": [["x"]]}}\n',
        '{"context": {"fileName": [{"a": 1}]}}\n',
    ],
)
@pytest.mark.parametrize("path", [".claude/settings.json", ".gemini/settings.json"])
def test_a_settings_file_that_is_not_the_shape_it_takes_is_counted(repo: Path, text: str, path: str) -> None:
    write(repo, path, text)
    commit(repo)
    code, said = tier(repo)
    assert code == 0 and said.startswith("ordinary: "), said


@pytest.mark.parametrize("path", [".claude/settings.json", ".gemini/settings.json"])
def test_a_settings_file_nested_past_the_recursion_limit_is_counted(repo: Path, path: str) -> None:
    """Round 2 of the 0.16.1 review: 600 levels parse, but copying or comparing them overflowed, uncaught."""
    deep = '{"permissions": {"deny": []}, "x": ' + "[" * 600 + "]" * 600 + "}\n"
    write(repo, path, deep)
    commit(repo)
    code, said = tier(repo)
    assert code == 0 and said.startswith("ordinary: "), said


@pytest.mark.parametrize(
    ("path", "before", "after"),
    [
        (".claude/settings.json", {"permissions": {"deny": DENIES}}, {"permissions": {"deny": DENIES[1:]}}),
        (
            ".gemini/settings.json",
            {"context": {"fileName": ["AGENTS.md", "GEMINI.md"]}},
            {"context": {"fileName": ["GEMINI.md"]}},
        ),
    ],
)
def test_a_generated_entry_removed_by_hand_is_counted(repo: Path, path: str, before: dict, after: dict) -> None:
    """Round 2 of the 0.16.1 review: make adapters adds what it generates; one taken away is a hand's work."""
    write(repo, path, settings(**before))
    commit(repo, "base")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "work")
    git(repo, "switch", "-q", "work")
    write(repo, path, settings(**after))
    commit(repo)
    code, said = tier(repo)
    assert code == 0 and said.startswith("ordinary: "), said


def test_the_gemini_settings_naming_agents_md_is_none_and_another_setting_is_counted(repo: Path) -> None:
    write(repo, ".gemini/settings.json", settings(context={"fileName": ["AGENTS.md"]}))
    commit(repo)
    assert tier(repo) == (0, "none: no code changed by hand")
    write(repo, ".gemini/settings.json", settings(context={"fileName": ["AGENTS.md"]}, theme="dark"))
    commit(repo)
    code, said = tier(repo)
    assert code == 0 and said.startswith("ordinary: "), said


def test_a_skills_mirror_equal_to_its_source_is_counted_once(repo: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO", logger="tools.review_policy")
    write(repo, ".agents/skills/x/run.py", lines(3))
    write(repo, ".claude/skills/x/run.py", lines(3))
    commit(repo)
    assert tier(repo, "-v") == (0, "ordinary: 3 changed lines of code")
    assert ".claude/skills/x/run.py: what make adapters writes" in caplog.text


def test_a_skills_mirror_that_differs_from_its_source_is_counted(repo: Path) -> None:
    write(repo, ".agents/skills/x/run.py", lines(3))
    write(repo, ".claude/skills/x/run.py", lines(4))
    commit(repo)
    assert tier(repo) == (0, "ordinary: 7 changed lines of code")


def test_a_mirror_removed_with_its_source_is_counted_once(repo: Path) -> None:
    write(repo, ".agents/skills/x/run.py", lines(3))
    write(repo, ".claude/skills/x/run.py", lines(3))
    commit(repo, "base")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "work")
    git(repo, "switch", "-q", "work")
    git(repo, "rm", "-q", "-r", ".agents/skills/x", ".claude/skills/x")
    commit(repo)
    assert tier(repo) == (0, "ordinary: 3 changed lines of code")


# --------------------------------------------------------------------------- a fork takes a release (issue 505)
def _versions(repo: Path, version: str) -> None:
    for path in ("payload/framework.toml", "framework.toml"):
        write(repo, path, f'[framework]\ntemplate_version = "{version}"\n')
    write(repo, "pyproject.toml", f'[project]\nname = "t"\nversion = "{version}"\n')


@pytest.fixture
def fork(tmp_path: Path, shapes: gu.Shapes) -> Path:
    """A fork of the template at v1.0.0, with a file of its own; upstream, v1.1.0 adds a tool, changes one and
    removes one. The fork's branch has not taken v1.1.0 yet."""
    return _shaped(tmp_path, shapes, "fork", _template, _fork)


def _fork(template: Path) -> Path:
    git(template, "switch", "-q", "main")
    write(template, "payload/tools/kept.py", lines(5))
    write(template, "payload/tools/old.py", lines(5))
    commit(template, "v1.0.0")
    git(template, "tag", "v1.0.0")
    git(template, "switch", "-q", "-c", "upstream")
    write(template, "payload/tools/new.py", lines(300))
    write(template, "payload/tools/kept.py", lines(6))
    (template / "payload/tools/old.py").unlink()
    _versions(template, "1.1.0")
    commit(template, "v1.1.0")
    git(template, "tag", "v1.1.0")
    git(template, "switch", "-q", "main")
    write(template, "payload/src/mine.py", lines(3))
    commit(template, "the fork's own file")
    git(template, "switch", "-q", "work")
    git(template, "merge", "-q", "main")
    return template


def take(fork: Path, tag: str = "v1.1.0") -> None:
    git(fork, "merge", "-q", "--no-ff", "--no-edit", tag)


def test_a_fork_s_take_of_a_release_is_none(fork: Path) -> None:
    take(fork)
    assert tier(fork) == (0, "none: no code changed by hand")


def test_an_annotated_release_tag_is_taken_as_its_commit(fork: Path) -> None:
    git(fork, "tag", "-f", "-a", "-m", "the release", "v1.1.0", "v1.1.0^{commit}")  # as releasing.md makes them
    take(fork)
    assert tier(fork) == (0, "none: no code changed by hand")


def test_a_tag_on_the_pull_request_s_own_commit_is_not_a_release_taken(fork: Path) -> None:
    write(fork, "payload/tools/handmade.py", lines(300))
    _versions(fork, "1.2.0")
    commit(fork)
    git(fork, "tag", "v1.2.0")
    assert tier(fork) == (
        0,
        "significant: 300 changed lines of code outside tests; a new tool: payload/tools/handmade.py",
    )


def test_a_move_back_to_a_release_already_taken_counts_its_reverts(fork: Path) -> None:
    take(fork)
    git(fork, "switch", "-q", "main")
    git(fork, "merge", "-q", "work")
    git(fork, "switch", "-q", "work")
    write(fork, "payload/tools/kept.py", lines(5))
    write(fork, "payload/tools/old.py", lines(5))
    (fork / "payload/tools/new.py").unlink()
    _versions(fork, "1.0.0")
    commit(fork)
    assert tier(fork) == (
        0,
        "significant: 306 changed lines of code outside tests; a new tool: payload/tools/old.py",
    )


def test_a_fork_s_hand_edits_in_its_take_are_counted(fork: Path) -> None:
    take(fork)
    write(fork, "payload/tools/kept.py", lines(8))  # a conflict resolved by hand: not the release's copy
    (fork / "payload/src/mine.py").unlink()  # the fork's own file, never in a release
    commit(fork)
    assert tier(fork) == (0, "ordinary: 6 changed lines of code")


def test_a_take_whose_tag_is_not_here_counts_everything(fork: Path) -> None:
    take(fork)
    git(fork, "tag", "-d", "v1.1.0")
    assert tier(fork) == (
        0,
        "significant: 306 changed lines of code outside tests; a new tool: payload/tools/new.py",
    )


def test_a_removal_is_the_release_s_only_when_the_last_release_had_the_file(fork: Path) -> None:
    take(fork)
    git(fork, "tag", "-d", "v1.0.0")
    assert tier(fork) == (0, "ordinary: 5 changed lines of code")


def test_the_release_s_content_without_its_tag_in_the_history_is_counted(fork: Path) -> None:
    write(fork, "payload/tools/new.py", lines(300))  # the release's bytes, copied, not taken
    _versions(fork, "1.1.0")
    commit(fork)
    assert tier(fork) == (0, "significant: 300 changed lines of code outside tests; a new tool: payload/tools/new.py")


@pytest.mark.parametrize("version", ["1.1", "1.1.0-rc1", "-1.1.0", "1.1.0\n", "../1.1.0", "1.1.0 ", "01.1.0x"])
def test_a_version_that_is_not_a_release_number_names_no_tag(fork: Path, version: str) -> None:
    if not any(c in version for c in "\n /"):
        git(fork, "tag", f"v{version}", "v1.1.0")  # a tag of that name exists, and is still not read
    take(fork)
    write(fork, "framework.toml", f"[framework]\ntemplate_version = {json.dumps(version)}\n")
    commit(fork)
    code, said = tier(fork)
    assert code == 0 and said.startswith("significant: "), said


# --------------------------------------------------------------------------- the forge, as recorded answers
REPO = "repos/acme/widget"
SHA = "c" * 40
#: HogNoise PR 90's timeline: the account's automatic review shows as the person's request, about a second after
#: the pull request opened (read 2026-12-11).
REQUEST_EVENT = {
    "event": "review_requested",
    "actor": {"login": "HogJonny-AMZN"},
    "requested_reviewer": {"login": "Copilot"},
    "created_at": "2026-12-11T05:04:44Z",
}
#: This repository's PR 488's reviews (read 2026-12-11).
REVIEWS_488 = [
    {
        "state": "COMMENTED",
        "submitted_at": "2026-12-11T04:58:44Z",
        "user": {"login": "copilot-pull-request-reviewer[bot]"},
    },
    {"state": "COMMENTED", "submitted_at": "2026-12-11T05:03:47Z", "user": {"login": "HogJonny-AMZN"}},
]
#: PR 488's head's check runs (read 2026-12-11): a skipped one passes.
RUNS_488 = {
    "total_count": 4,
    "check_runs": [
        {"conclusion": "skipped", "name": "anything new", "status": "completed"},
        {"conclusion": "success", "name": "ubuntu-latest", "status": "completed"},
        {"conclusion": "success", "name": "commit messages", "status": "completed"},
        {"conclusion": "success", "name": "DCO", "status": "completed"},
    ],
}
#: PR 487's three review threads, each replied to and resolved (read 2026-12-11).
THREADS_487 = [
    {
        "path": "Docs/design/2026-12-10-modules-and-stages-are-declared-in-files-of-their-own.md",
        "line": None,
        "comments": {"totalCount": 2, "nodes": [{"url": f"https://github.com/acme/widget/pull/487#discussion_r{n}"}]},
    }
    for n in (4880536297, 4880536369, 4880536426)
]
ANSWERED = THREADS_487[0]
UNANSWERED = {"path": "src/a.py", "line": 7, "comments": {"totalCount": 1, "nodes": [{"url": "https://x/r1"}]}}

Answer = str | tuple[int, str, str] | BaseException


def http(status: int, body: object = None) -> tuple[int, str, str]:
    """What ``gh api --include`` gives for a status: the status line, then the body; non-2xx exits 1."""
    text = f"HTTP/2.0 {status} X\r\nContent-Type: application/json\r\n\r\n{json.dumps(body or {})}"
    return (0 if status < 300 else 1, text, "" if status < 300 else f"gh: X (HTTP {status})")


def page(nodes: list[dict], more: bool = False, cursor: str | None = "c1") -> str:
    threads = {"pageInfo": {"hasNextPage": more, "endCursor": cursor}, "nodes": nodes}
    return json.dumps({"data": {"repository": {"pullRequest": {"reviewThreads": threads}}}})


class Forge:
    """A runner that answers git's and gh's calls from ``answers``, and records every call. A git call other than
    the two that read the origin runs for real, unless ``git`` is given an answer: the repository is ``--root``."""

    def __init__(self, **answers: Answer | list[Answer] | None) -> None:
        self.answers: dict[str, Answer | list[Answer] | None] = {
            "origin": "https://github.com/acme/widget.git\n",
            "toplevel": "",  # filled by go()
            "git": None,  # real git
            "pr": json.dumps({"head": {"sha": SHA}, "body": ""}),
            "runs": json.dumps(RUNS_488),
            "timeline": "[]",
            "reviews": "[]",
            **answers,
        }
        self.calls: list[list[str]] = []

    @staticmethod
    def key(argv: list[str]) -> str:
        joined = " ".join(argv)
        if argv[0] == "git":
            if "get-url" in argv:
                return "origin"
            return "toplevel" if "--show-toplevel" in argv else "git"
        if "graphql" in argv:
            return "threads"
        for key, marker in (
            ("post", "copilot-code-review"),
            ("runs", "/check-runs"),
            ("timeline", "/timeline"),
            ("reviews", "/reviews"),
        ):
            if marker in joined:
                return key
        assert f"{REPO}/pulls/" in joined, joined
        return "pr"

    def sent(self, key: str) -> list[list[str]]:
        return [c for c in self.calls if self.key(c) == key]

    def __call__(self, argv: list[str], **kw: object) -> subprocess.CompletedProcess[bytes]:
        self.calls.append(argv)
        answer = self.answers[self.key(argv)]
        if answer is None:
            return rp.run_ended(argv, **kw)  # type: ignore[arg-type]
        if callable(answer):
            return answer(argv, **kw)
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(answer, BaseException):
            raise answer
        code, out, err = answer if isinstance(answer, tuple) else (0, answer, "")
        return subprocess.CompletedProcess(argv, code, out.encode(), err.encode())


def go(tmp_path: Path, forge: Forge, *argv: str) -> tuple[int, list[str]]:
    forge.answers["toplevel"] = f"{tmp_path}\n"
    out: list[str] = []
    code = rp.main([*argv, "--root", str(tmp_path)], run=forge, environ={}, say=out.append)
    return code, out


# --------------------------------------------------------------------------- task 6: request
def test_request_asks_once_when_the_checks_pass(tmp_path: Path) -> None:
    forge = Forge(post=http(201, {"state": "PENDING"}))
    assert go(tmp_path, forge, "request", "5") == (0, ["requested"])
    (post,) = forge.sent("post")
    assert "repos/acme/widget/pulls/5/copilot-code-review" in post
    assert "X-GitHub-Api-Version: 2026-03-10" in post and "--hostname" in post and "github.com" in post
    assert "POST" in post


def test_request_refused_for_quota_is_exit_0_naming_the_reason(tmp_path: Path) -> None:
    forge = Forge(post=http(422, {"message": "Unprocessable", "failure_reason": "no_quota"}))
    assert go(tmp_path, forge, "request", "5") == (0, ["refused: no_quota"])


@pytest.mark.parametrize(
    ("runs", "first"),
    [
        ({"total_count": 0, "check_runs": []}, "waiting: "),
        ({"total_count": 1, "check_runs": [{"name": "ci", "status": "in_progress", "conclusion": None}]}, "waiting: "),
        (
            {"total_count": 1, "check_runs": [{"name": "ci", "status": "completed", "conclusion": "failure"}]},
            "failed: ci",
        ),
    ],
)
def test_request_waits_for_the_checks_and_refuses_on_a_failed_one(tmp_path: Path, runs: dict, first: str) -> None:
    forge = Forge(runs=json.dumps(runs))
    code, out = go(tmp_path, forge, "request", "5")
    assert code == 1 and out[0].startswith(first) and not forge.sent("post")


def test_request_reads_every_page_of_the_checks(tmp_path: Path) -> None:
    failing = {"total_count": 1, "check_runs": [{"name": "late", "status": "completed", "conclusion": "failure"}]}
    forge = Forge(runs=json.dumps(RUNS_488) + json.dumps(failing))
    assert go(tmp_path, forge, "request", "5") == (1, ["failed: late"])
    assert all("--paginate" in c for c in forge.sent("runs"))


@pytest.mark.parametrize(
    ("answers", "said"),
    [
        ({"timeline": json.dumps([REQUEST_EVENT])}, "already: requested"),
        ({"reviews": json.dumps(REVIEWS_488)}, "already: reviewed"),
    ],
)
def test_request_never_asks_twice(tmp_path: Path, answers: dict, said: str) -> None:
    forge = Forge(**answers)
    assert go(tmp_path, forge, "request", "5") == (1, [said])
    assert not forge.sent("post")


def test_a_request_of_another_reviewer_is_not_already(tmp_path: Path) -> None:
    other = {**REQUEST_EVENT, "requested_reviewer": {"login": "someone"}}
    forge = Forge(timeline=json.dumps([other]), post=http(201))
    assert go(tmp_path, forge, "request", "5") == (0, ["requested"])


@pytest.mark.parametrize(
    "post",
    [
        http(409),
        http(403),
        http(429),
        http(503),
        http(422, {"message": "no reason given"}),
        (0, "not http at all", ""),
        subprocess.TimeoutExpired("gh", 30),
    ],
)
def test_request_could_not_tell_on_any_other_answer(tmp_path: Path, post: Answer) -> None:
    forge = Forge(post=post)
    code, out = go(tmp_path, forge, "request", "5")
    assert code == 2 and out[0].startswith("could not tell: ")
    assert len(forge.sent("post")) == 1  # a write is never sent twice


def test_request_retries_a_read_once(tmp_path: Path) -> None:
    forge = Forge(runs=[(1, "", "gh: Bad Gateway (HTTP 502)"), json.dumps(RUNS_488)], post=http(201))
    assert go(tmp_path, forge, "request", "5") == (0, ["requested"])
    assert len(forge.sent("runs")) == 2


@pytest.mark.parametrize(
    "answers",
    [
        {"runs": [(1, "", "gh: Bad Gateway (HTTP 502)"), (1, "", "gh: Bad Gateway (HTTP 502)")]},
        {"runs": "{not json"},
        {"pr": json.dumps({"head": {"sha": "not-a-sha"}})},
        # A host gh does not know is asked, and gh's refusal is could-not-tell (#565: the host is the origin's)
        {"origin": "https://gitlab.com/acme/widget.git\n", "pr": (1, "", "gh: Not Found (HTTP 404)")},
        {"origin": "file:///srv/git/acme/widget.git\n"},
    ],
)
def test_request_could_not_tell_when_a_read_fails_or_is_malformed(tmp_path: Path, answers: dict) -> None:
    forge = Forge(**answers)
    code, out = go(tmp_path, forge, "request", "5")
    assert code == 2 and out[0].startswith("could not tell: ") and not forge.sent("post")


def test_request_could_not_tell_without_gh(tmp_path: Path) -> None:
    forge = Forge(pr=FileNotFoundError("gh"))
    code, out = go(tmp_path, forge, "request", "5")
    assert code == 2 and out[0].startswith("could not tell: ")


# --------------------------------------------------------------------------- the origin's own host (issue 565)
ENTERPRISE_ORIGINS = [
    "https://ghe.example.com/acme/widget.git\n",
    "https://someone@GHE.Example.com/acme/widget\n",
    "git@ghe.example.com:acme/widget.git\n",
    "ssh://git@ghe.example.com/acme/widget.git\n",
]


def _hosts(forge: Forge) -> set[str]:
    """The ``--hostname`` of every gh call; a gh call without one is a test failure, since ``GH_HOST`` would pick."""
    found = set()
    for argv in forge.calls:
        if argv[0] == "gh":
            assert "--hostname" in argv, argv
            found.add(argv[argv.index("--hostname") + 1])
    return found


@pytest.mark.parametrize("origin", ENTERPRISE_ORIGINS)
def test_request_asks_the_forge_of_an_enterprise_origin_on_its_own_host(tmp_path: Path, origin: str) -> None:
    forge = Forge(origin=origin, post=http(201, {"state": "PENDING"}))
    assert go(tmp_path, forge, "request", "5") == (0, ["requested"])
    assert _hosts(forge) == {"ghe.example.com"} and len(forge.sent("post")) == 1


@pytest.mark.parametrize("origin", ENTERPRISE_ORIGINS)
def test_remedied_reads_the_forge_of_an_enterprise_origin_on_its_own_host(pulls: Pulls, origin: str) -> None:
    forge = Forge(origin=origin, pr=pull(pulls, "Tier: none"), threads=page([]))
    assert go(pulls.root, forge, "remedied", "5") == (0, ["remedied"])
    assert _hosts(forge) == {"ghe.example.com"}


def test_a_github_com_origin_is_still_read_on_github_com(tmp_path: Path) -> None:
    forge = Forge(post=http(201))
    assert go(tmp_path, forge, "request", "5") == (0, ["requested"])
    assert _hosts(forge) == {"github.com"}


def test_a_forge_with_no_automated_review_to_ask_is_could_not_tell_never_a_pass(tmp_path: Path) -> None:
    """A host whose forge has no automated reviewer answers the request endpoint with 404: the request is not
    a pass and not a refusal for quota; it says so, names the host, and is not sent again."""
    forge = Forge(origin=ENTERPRISE_ORIGINS[0], post=http(404, {"message": "Not Found"}))
    code, out = go(tmp_path, forge, "request", "5")
    assert code == 2 and out[0].startswith("could not tell: ")
    # a 404 is also a private repository answering a caller with no right to ask (round 2 of the 0.16.1 review)
    assert "ghe.example.com" in out[0]
    assert "no automated review to ask for here, or no right to ask for it (HTTP 404)" in out[0]
    assert len(forge.sent("post")) == 1


@pytest.mark.parametrize(
    "origin",
    [
        "",
        "https://ghe.example.com:8443/acme/widget.git",  # a port
        "ssh://git@ghe.example.com:2222/acme/widget.git",
        "git@ghe.example.com:22:acme/widget.git",
        "https://ghe.example.com/scm/acme/widget.git",  # an extra part in the path
        "https://ghe.example.com/acme/widget/extra",
        "https://ghe.example.com/acme",
        "https://ghe.example.com/acme/widget.git.git",
        "https://-ghe.example.com/acme/widget.git",  # a host gh would read as an option
        "git@-ghe.example.com:acme/widget.git",
        "ssh://git@--hostname=evil/acme/widget.git",
        "git@--jq=.x:acme/widget.git",
        "https://ghe_example.com/acme/widget.git",
        "https://ghe..example.com/acme/widget.git",
        "https://ghe.example.com./acme/widget.git",
        "https://ghe.example.com/-acme/widget.git",  # a leading - in the owner or the name
        "git@ghe.example.com:acme/-widget.git",
        "git@ghe.example.com:acme/--jq=.x",
        "https://ghe.example.com/acme/widget.git\nhttps://github.com/other/thing.git",
        "http://ghe.example.com/acme/widget.git",
        "file:///srv/git/acme/widget.git",
        "/srv/git/acme/widget.git",
        "https://ghe.example.com/acme/widget?x=1",
    ],
)
@pytest.mark.parametrize("command", ["request", "remedied"])
def test_an_origin_in_no_form_it_reads_is_could_not_tell_and_the_forge_is_not_asked(
    tmp_path: Path, origin: str, command: str
) -> None:
    forge = Forge(origin=origin + "\n", post=http(201))
    code, out = go(tmp_path, forge, command, "5")
    assert code == 2 and out[0].startswith("could not tell: origin ")
    assert all(argv[0] == "git" for argv in forge.calls)


@pytest.mark.parametrize("command", ["request", "remedied"])
@pytest.mark.parametrize(
    "answers",
    [
        {"origin": (2, "", "error: No such remote 'origin'")},
        {"origin": (0, "", "")},  # an exit zero with no answer
        {"origin": subprocess.TimeoutExpired("git", 30)},
        {"toplevel": (128, "", "fatal: not a git repository")},
    ],
)
def test_an_origin_git_cannot_give_is_could_not_tell_and_the_forge_is_not_asked(
    tmp_path: Path, answers: dict, command: str
) -> None:
    forge = Forge(origin=ENTERPRISE_ORIGINS[0], post=http(201))
    forge.answers.update(answers)
    out: list[str] = []
    if "toplevel" not in answers:
        forge.answers["toplevel"] = f"{tmp_path}\n"
    code = rp.main([command, "5", "--root", str(tmp_path)], run=forge, environ={}, say=out.append)
    assert code == 2 and out[0].startswith("could not tell: ")
    assert all(argv[0] == "git" for argv in forge.calls)


@pytest.mark.parametrize("origin", ENTERPRISE_ORIGINS)
@pytest.mark.parametrize("read", ["pr", "threads"])
def test_a_failed_read_from_an_enterprise_forge_is_could_not_tell_never_remedied(
    pulls: Pulls, origin: str, read: str
) -> None:
    failed = (1, "", "gh: Bad Gateway (HTTP 502)")
    answers = {"pr": pull(pulls, "Tier: none"), "threads": page([]), read: failed}
    forge = Forge(origin=origin, **answers)
    code, out = go(pulls.root, forge, "remedied", "5")
    assert code == 2 and out[0].startswith("could not tell: ") and "remedied" not in out


# --------------------------------------------------------------------------- task 7: remedied
TEMPLATE_COMMENT = "<!--\nWhich review runs: never delete this section.\n-->"


# The fixture's pull request template: four boxes, two of them the ones the tick checks read, and a comment whose
# parenthesis is removed with the comment.
TEMPLATE_TEXT = """## What changed

---

<!--
A box left unticked has its reason on its line: "(not run: no CI for this repository)".
-->

- [ ] `make check` passes locally, **run unpiped**: the commit it names is this pull request's head, or *Verified*
      says what changed since
- [ ] New terms: every word this coins (a module, type) has its glossary row (or says None)
- [ ] Review: `tools/review_policy.py tier` run, and `tools/review_policy.py remedied` passes
- [ ] Every two-way-door decision is in *Decisions*, and there are no more than 8
"""
CHECKLIST = TEMPLATE_TEXT.split("---\n", 1)[1]
FILLED = CHECKLIST.replace("- [ ] ", "- [x] ")


@dataclass(frozen=True)
class Pulls:
    """The fixture repository and its commits, as full hashes: a base holding the template, and four heads on it."""

    root: Path
    base: str
    docs: str  # a Markdown file changed: tier none
    code: str  # a new tools/x.py of 250 lines: significant
    bare: str  # the template deleted
    boxless: str  # the template with its boxes taken out


@pytest.fixture(scope="module")
def pulls(tmp_path_factory: pytest.TempPathFactory) -> Pulls:
    root = tmp_path_factory.mktemp("pulls")
    git(root, "init", "-q", "-b", "main")
    write(root, ".github/pull_request_template.md", TEMPLATE_TEXT)
    write(root, "README.md", "# A repository\n")
    base = commit_sha(root, "base")

    def head(change: Callable[[], None]) -> str:
        git(root, "checkout", "-q", "--detach", base)
        change()
        return commit_sha(root)

    docs = head(lambda: write(root, "README.md", "# A repository\n\nMore words.\n"))
    code = head(lambda: write(root, "tools/x.py", lines(250)))
    bare = head(lambda: (root / ".github/pull_request_template.md").unlink())
    boxless = head(lambda: write(root, ".github/pull_request_template.md", TEMPLATE_TEXT.split("- [ ]", 1)[0]))
    return Pulls(root, base, docs, code, bare, boxless)


def body(review: str | None, head: str = "", checklist: str | None = FILLED) -> str:
    """A pull request's body: *Verified* naming ``head``, *Review* holding ``review``, and ``checklist`` below the
    last rule (none when ``None``)."""
    text = "## What changed\n\nStuff.\n\n"
    if head:
        text += f"## Verified\n\n- `make check` at {head[:7]}: all stages passed.\n\n"
    if review is not None:
        text += f"## Review\n\n{review}\n\n"
    text += "## Not covered\n\nNothing.\n"
    return text if checklist is None else f"{text}\n---\n\n{checklist}"


def pull(pulls: Pulls, review: str | None, head: str | None = None, **parts: object) -> str:
    """The forge's answer for a pull request at ``head`` (the fixture's ``docs`` by default) on its base."""
    at = pulls.docs if head is None else head
    return json.dumps({"body": body(review, at, **parts), "head": {"sha": at}, "base": {"sha": pulls.base}})  # type: ignore[arg-type]


def remedied(
    pulls: Pulls, review: str | None, *threads: str, head: str | None = None, **parts: object
) -> tuple[int, list[str]]:
    forge = Forge(pr=pull(pulls, review, head, **parts), threads=list(threads) or [page([])])
    return go(pulls.root, forge, "remedied", "5")


def test_no_review_heading_is_no_tier(pulls: Pulls) -> None:
    assert remedied(pulls, None) == (1, ["no tier: *Review* names no tier"])


@pytest.mark.parametrize("review", [TEMPLATE_COMMENT, f"{TEMPLATE_COMMENT}\nTier: big (x)"])
def test_no_tier_line_or_a_word_that_is_not_a_tier_is_no_tier(pulls: Pulls, review: str) -> None:
    assert remedied(pulls, review) == (1, ["no tier: *Review* names no tier"])


def test_an_ordinary_tier_with_only_the_template_s_text_is_not_posted(pulls: Pulls) -> None:
    review = f"{TEMPLATE_COMMENT}\nTier: ordinary (5 changed lines of code)\nReviewers: deliberate review\n"
    assert remedied(pulls, review) == (1, ["not posted: *Review* has no review in it"])


def test_a_filled_review_is_remedied(pulls: Pulls) -> None:
    review = (
        f"{TEMPLATE_COMMENT}\nTier: significant (a new tool: tools/x.py)\nReviewers: deliberate review\n\n"
        "| Metric | Score |\n| --- | --- |\n| Design | 8 |\n\n1. A finding: fixed in abc1234.\n"
    )
    assert remedied(pulls, review, page([ANSWERED])) == (0, ["remedied"])


@pytest.mark.parametrize("who", ["owed", "no AI review"])
def test_an_owed_review_is_not_posted(pulls: Pulls, who: str) -> None:
    review = f"Tier: ordinary (5 changed lines of code)\nReviewers: {who}\n\nThe review comes later.\n"
    assert remedied(pulls, review) == (1, ["not posted: the review is owed"])


def test_the_none_tier_needs_nothing_more(pulls: Pulls) -> None:
    assert remedied(pulls, "Tier: none (no code changed by hand)\nReviewers: no AI review") == (0, ["remedied"])


@pytest.mark.parametrize(
    "line",
    [
        "Tier: `none` (no code changed by hand)",
        "`Tier: none` (no code changed by hand)",
        "`Tier: none (no code changed by hand)`",
        "Tier: ``none``",
    ],
)
def test_a_tier_written_in_code_is_read(pulls: Pulls, line: str) -> None:
    # Issue 510: the template's comment shows the line in code, which invites a backticked tier.
    assert remedied(pulls, f"{TEMPLATE_COMMENT}\n{line}\nReviewers: no AI review") == (0, ["remedied"])


def test_a_backticked_ordinary_tier_is_still_held_to_a_posted_review(pulls: Pulls) -> None:
    review = "`Tier: ordinary` (5 changed lines of code)\n`Reviewers:` deliberate review\n"
    assert remedied(pulls, review) == (1, ["not posted: *Review* has no review in it"])


@pytest.mark.parametrize("who", ["Reviewers: `owed`", "Reviewers: `no AI review`", "`Reviewers: owed`"])
def test_an_owed_review_in_code_is_not_posted(pulls: Pulls, who: str) -> None:
    # Before issue 510 a backticked "owed" was read as a reviewer's name, and the review counted as posted.
    review = f"Tier: ordinary (x)\n{who}\n\n| Metric | Score |\n| --- | --- |\n| Design | 8 |\n"
    assert remedied(pulls, review) == (1, ["not posted: the review is owed"])


def test_a_reviewers_label_in_code_with_a_review_is_posted(pulls: Pulls) -> None:
    review = "`Tier: significant` (x)\n`Reviewers:` deliberate review\n\n"
    review += "| Metric | Score |\n| --- | --- |\n| Design | 8 |\n"
    assert remedied(pulls, review) == (0, ["remedied"])


def test_a_raised_label_in_code_is_not_a_review(pulls: Pulls) -> None:
    review = "Tier: ordinary (x)\n`raised:` the owner asked\nReviewers: deliberate review\n"
    assert remedied(pulls, review) == (1, ["not posted: *Review* has no review in it"])


def test_a_word_in_backticks_that_is_not_a_tier_is_still_no_tier(pulls: Pulls) -> None:
    assert remedied(pulls, "Tier: `big` (x)") == (1, ["no tier: *Review* names no tier"])


@pytest.mark.parametrize(
    "line", ["Tier: **none** (no code changed by hand)", "**Tier:** none (x)", "**Tier: `none`**", "Tier: *none*"]
)
def test_a_tier_written_in_bold_is_read(pulls: Pulls, line: str) -> None:
    # Issue 515: emphasis, like code formatting, is read through.
    assert remedied(pulls, f"{line}\nReviewers: no AI review") == (0, ["remedied"])


def test_a_bold_significant_tier_is_still_held_to_a_posted_review(pulls: Pulls) -> None:
    review = "Tier: **significant** (x)\n**Reviewers:** owed\n\n| Metric | Score |\n| --- | --- |\n| Design | 8 |\n"
    assert remedied(pulls, review) == (1, ["not posted: the review is owed"])


def test_a_bold_reviewers_line_naming_a_reviewer_is_read_as_posted(pulls: Pulls) -> None:
    table = "| Metric | Score |\n| --- | --- |\n| Design | 8 |\n"
    review = f"Tier: **ordinary** (x)\n**Reviewers:** deliberate review\n\n{table}"
    assert remedied(pulls, review) == (0, ["remedied"])


def test_a_word_in_bold_that_is_not_a_tier_is_still_no_tier(pulls: Pulls) -> None:
    assert remedied(pulls, "Tier: **big** (x)") == (1, ["no tier: *Review* names no tier"])


def test_a_thread_with_no_reply_is_named(pulls: Pulls) -> None:
    assert remedied(pulls, "Tier: none (x)", page([ANSWERED, UNANSWERED])) == (
        1,
        ["no reply: src/a.py:7 https://x/r1"],
    )


def test_a_thread_replied_and_left_open_is_not_missing(pulls: Pulls) -> None:
    left_open = {**ANSWERED, "isResolved": False}
    assert remedied(pulls, "Tier: none (x)", page([left_open, *THREADS_487])) == (0, ["remedied"])


def test_every_page_of_threads_is_read_with_the_end_cursor_variable(pulls: Pulls) -> None:
    forge = Forge(
        pr=pull(pulls, "Tier: none (x)"),
        threads=page([ANSWERED], more=True) + "\n" + page([UNANSWERED]),
    )
    assert go(pulls.root, forge, "remedied", "5") == (1, ["no reply: src/a.py:7 https://x/r1"])
    (call,) = forge.sent("threads")
    assert "--paginate" in call and any("$endCursor" in a for a in call)


def test_a_read_that_times_out_once_is_asked_again(pulls: Pulls) -> None:
    forge = Forge(pr=pull(pulls, "Tier: none (x)"), threads=[subprocess.TimeoutExpired("gh", 30), page([])])
    assert go(pulls.root, forge, "remedied", "5") == (0, ["remedied"])
    assert len(forge.sent("threads")) == 2


def test_remedied_retries_a_read_once(pulls: Pulls) -> None:
    forge = Forge(pr=pull(pulls, "Tier: none (x)"), threads=[(1, "", "gh: X (HTTP 502)"), page([])])
    assert go(pulls.root, forge, "remedied", "5") == (0, ["remedied"])


@pytest.mark.parametrize(
    "threads",
    [
        [(1, "", "gh: X (HTTP 502)"), (1, "", "gh: X (HTTP 502)")],
        [subprocess.TimeoutExpired("gh", 30), subprocess.TimeoutExpired("gh", 30)],
        ["{not json"],
        [json.dumps({"errors": [{"message": "x"}]})],
        [json.dumps({"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": "x"}}}}})],
    ],
)
def test_remedied_could_not_tell_and_never_remedied(pulls: Pulls, threads: list) -> None:
    forge = Forge(pr=pull(pulls, "Tier: none (x)"), threads=threads)
    code, out = go(pulls.root, forge, "remedied", "5")
    assert code == 2 and out[0].startswith("could not tell: ")


def test_remedied_writes_nothing(pulls: Pulls) -> None:
    forge = Forge(pr=pull(pulls, "Tier: none (x)"), threads=page([ANSWERED]))
    go(pulls.root, forge, "remedied", "5")
    assert not any(a in ("POST", "-X", "--method") for c in forge.calls for a in c)


# --------------------------------------------------------------------------- remedied: the tier at the head
def test_a_tier_lower_than_the_head_s_is_low_tier(pulls: Pulls) -> None:
    reason = "250 changed lines of code outside tests; a new tool: tools/x.py"
    low = f"low tier: *Review* says none; at the head, {pulls.code[:7]}, it is significant: {reason}"
    assert remedied(pulls, "Tier: none (x)", head=pulls.code) == (1, [low])


def test_a_higher_tier_named_is_not_a_finding(pulls: Pulls) -> None:
    review = "Tier: ordinary (x)\nReviewers: deliberate review\n\n| Metric | Score |\n| --- | --- |\n| Design | 8 |\n"
    assert remedied(pulls, review) == (0, ["remedied"])


def test_none_named_where_none_is_worked_out_passes(pulls: Pulls) -> None:
    assert remedied(pulls, "Tier: none (no code changed by hand)") == (0, ["remedied"])


def test_a_commit_not_in_the_clone_is_could_not_tell(pulls: Pulls) -> None:
    missing = "d" * 40
    code, out = remedied(pulls, "Tier: none (x)", head=missing)
    assert (code, out) == (2, [f"could not tell: {missing} is not in this clone; fetch it"])


def test_a_base_not_in_the_clone_is_could_not_tell(pulls: Pulls) -> None:
    missing = "e" * 40
    pr = json.dumps({"body": body(NONE, pulls.docs), "head": {"sha": pulls.docs}, "base": {"sha": missing}})
    code, out = go(pulls.root, Forge(pr=pr, threads=page([])), "remedied", "5")
    assert (code, out) == (2, [f"could not tell: {missing} is not in this clone; fetch it"])


def test_a_commit_lookup_git_fails_is_could_not_tell_never_fetch_it(pulls: Pulls) -> None:
    def broken_lookup(argv: list[str], **kw: object) -> subprocess.CompletedProcess[bytes]:
        if "--quiet" in argv:
            return subprocess.CompletedProcess(argv, 128, b"", b"fatal: not a git repository")
        return rp.run_ended(argv, **kw)  # type: ignore[arg-type]

    forge = Forge(pr=pull(pulls, NONE), threads=page([]), git=broken_lookup)
    code, out = go(pulls.root, forge, "remedied", "5")
    assert code == 2 and len(out) == 1
    assert out[0].startswith(f"could not tell: git could not read the commit {pulls.docs}")
    assert "fetch it" not in out[0]


@pytest.mark.parametrize("pr", [{"head": {"sha": SHA}}, {"head": {"sha": "abc"}, "base": {"sha": SHA}}, {}])
def test_a_pull_request_with_no_base_is_could_not_tell(pulls: Pulls, pr: dict) -> None:
    forge = Forge(pr=json.dumps({"body": body("Tier: none (x)", SHA), **pr}), threads=page([]))
    code, out = go(pulls.root, forge, "remedied", "5")
    assert (code, out) == (2, ["could not tell: the pull request's head or base is not a commit hash"])


# --------------------------------------------------------------------------- remedied: the checklist
NONE = "Tier: none (x)"
SHIPPED = ROOT / ".github" / "pull_request_template.md"


def answer(pulls: Pulls, text: str, head: str | None = None) -> tuple[int, list[str]]:
    """``remedied`` on a body written out in full."""
    at = pulls.docs if head is None else head
    forge = Forge(pr=json.dumps({"body": text, "head": {"sha": at}, "base": {"sha": pulls.base}}), threads=page([]))
    return go(pulls.root, forge, "remedied", "5")


def test_a_description_with_every_box_ticked_is_remedied(pulls: Pulls) -> None:
    assert remedied(pulls, NONE) == (0, ["remedied"])


def test_a_description_with_no_box_is_no_checklist(pulls: Pulls) -> None:
    line = "no checklist: the description has none of the 4 boxes of .github/pull_request_template.md"
    assert remedied(pulls, NONE, checklist=None) == (1, [line])


def test_a_box_deleted_is_no_box(pulls: Pulls) -> None:
    left = "".join(line for line in FILLED.splitlines(keepends=True) if "New terms" not in line)
    assert remedied(pulls, NONE, checklist=left) == (1, ["no box: New terms"])


def test_a_box_unticked_with_no_reason_is_unticked(pulls: Pulls) -> None:
    checklist = FILLED.replace("- [x] New terms", "- [ ] New terms")
    assert remedied(pulls, NONE, checklist=checklist) == (1, ["unticked: New terms"])


@pytest.mark.parametrize(
    "change",
    [("glossary row (or says None)", "glossary row (or says None) ()"), ("(or says None)", "(Or Says None)")],
    ids=["empty", "the-template-s-own-in-another-case"],
)
def test_an_empty_or_recased_parenthesis_is_no_reason(pulls: Pulls, change: tuple[str, str]) -> None:
    checklist = FILLED.replace("- [x] New terms", "- [ ] New terms").replace(*change)
    assert remedied(pulls, NONE, checklist=checklist) == (1, ["unticked: New terms"])


def test_the_two_tick_labels_are_labels_of_the_shipped_template() -> None:
    labels = {box.label for box in rp._boxes(SHIPPED.read_text(encoding="utf-8"))}
    assert {rp.GATE_LABEL, rp.DECISIONS_LABEL} <= labels  # exact: _tick_findings compares them so


@pytest.mark.parametrize(
    "reason", ["(not done: next)", "(not run: no CI)", "(round 4 failed; the owner reviews at merge)"]
)
def test_a_reason_in_any_wording_passes(pulls: Pulls, reason: str) -> None:
    review = "Review: `tools/review_policy.py tier` run, and `tools/review_policy.py remedied` passes"
    checklist = FILLED.replace(f"- [x] {review}", f"- [ ] {review} {reason}")
    assert remedied(pulls, NONE, checklist=checklist) == (0, ["remedied"])


@pytest.mark.parametrize("template", [TEMPLATE_TEXT, SHIPPED.read_text(encoding="utf-8")], ids=["fixture", "shipped"])
def test_the_template_s_own_parentheses_are_not_a_reason(template: str) -> None:
    boxes = rp._boxes(template)
    checklist = template.split("\n---\n")[-1].replace("- [ ] ", "- [x] ").replace("- [x] New terms", "- [ ] New terms")
    assert rp._checklist_findings(f"## What changed\n\n---\n{checklist}", boxes) == ["unticked: New terms"]


def test_a_reason_after_the_label_still_matches(pulls: Pulls) -> None:
    checklist = FILLED.replace("- [x] New terms:", "- [ ] New terms (not done: nothing coined):")
    assert remedied(pulls, NONE, checklist=checklist) == (0, ["remedied"])


def test_a_reason_inside_the_label_is_no_box(pulls: Pulls) -> None:
    checklist = FILLED.replace("- [x] New terms:", "- [ ] New (not done: nothing coined) terms:")
    assert remedied(pulls, NONE, checklist=checklist) == (1, ["no box: New terms"])


def test_boxes_above_the_last_rule_are_not_the_checklist(pulls: Pulls) -> None:
    left = "".join(line for line in FILLED.splitlines(keepends=True) if "- [x] Review:" not in line)
    text = body(NONE, pulls.docs, checklist=left).replace("Stuff.\n", "Stuff.\n\n- [x] Review the plan\n", 1)
    assert answer(pulls, text) == (1, ["no box: Review"])


@pytest.mark.parametrize("which", ["bare", "boxless"])
def test_no_template_or_a_template_with_no_box_is_no_checklist_finding(pulls: Pulls, which: str) -> None:
    assert remedied(pulls, NONE, head=getattr(pulls, which), checklist=None) == (0, ["remedied"])


@pytest.mark.parametrize(
    ("verb", "path", "answer", "said"),
    [
        ("cat-file", None, (128, b""), "git could not read .github/pull_request_template.md"),
        (
            "ls-tree",
            ".github/pull_request_template.md",
            (128, b""),
            "git could not read .github/pull_request_template.md",
        ),
        ("ls-tree", ".github", (128, b""), "git could not read .github at"),
        (
            "ls-tree",
            ".github/pull_request_template.md",
            (0, b"truncated"),
            "git's ls-tree of .github/pull_request_template.md",
        ),
        ("ls-tree", ".github/pull_request_template.md", (0, b"100644 blob nothex\tx\0"), "git's ls-tree of"),
    ],
    ids=["cat-file-fails", "ls-tree-fails", "folder-ls-tree-fails", "ls-tree-truncated", "ls-tree-not-a-hash"],
)
def test_a_template_git_cannot_read_is_could_not_tell(
    pulls: Pulls, verb: str, path: str | None, answer: tuple[int, bytes], said: str
) -> None:
    def twisted(argv: list[str], **kw: object) -> subprocess.CompletedProcess[bytes]:
        if verb in argv and (path is None or argv[-1] == path):
            return subprocess.CompletedProcess(argv, answer[0], answer[1], b"fatal: broken")
        return rp.run_ended(argv, **kw)  # type: ignore[arg-type]

    posted = (
        "Tier: significant (x)\nReviewers: deliberate review\n\n| Metric | Score |\n| --- | --- |\n| Design | 8 |\n"
    )
    forge = Forge(pr=pull(pulls, posted), threads=page([]), git=twisted)
    code, out = go(pulls.root, forge, "remedied", "5")
    assert code == 2 and len(out) == 1 and out[0].startswith(f"could not tell: {said}")


@pytest.mark.parametrize("link", [".github/pull_request_template.md", ".github"], ids=["template", "folder"])
def test_a_template_through_a_symbolic_link_is_could_not_tell(tmp_path: Path, link: str) -> None:
    root = tmp_path / "linked"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    write(root, "docs/pull_request_template.md", TEMPLATE_TEXT)
    base = commit_sha(root, "base")
    target = tmp_path / "target"
    target.write_bytes(b"docs" if link == ".github" else b"../docs/pull_request_template.md")
    blob = git(root, "hash-object", "-w", "--", str(target))
    # the link is made in the index, so the test needs no right to make one on disk
    git(root, "update-index", "--add", "--cacheinfo", f"120000,{blob},{link}")
    git(root, "commit", "-q", "-m", "link")
    head = git(root, "rev-parse", "HEAD")
    pr = json.dumps({"body": body(NONE, head), "head": {"sha": head}, "base": {"sha": base}})
    code, out = go(root, Forge(pr=pr, threads=page([])), "remedied", "5")
    assert (code, out) == (2, [f"could not tell: {link} at {head[:12]} is a symbolic link"])


def test_a_template_that_is_not_utf8_is_could_not_tell(pulls: Pulls) -> None:
    def latin1_blobs(argv: list[str], **kw: object) -> subprocess.CompletedProcess[bytes]:
        if "cat-file" in argv:
            return subprocess.CompletedProcess(argv, 0, b"- [ ] caf\xe9 is not UTF-8\n", b"")
        return rp.run_ended(argv, **kw)  # type: ignore[arg-type]

    posted = (
        "Tier: significant (x)\nReviewers: deliberate review\n\n| Metric | Score |\n| --- | --- |\n| Design | 8 |\n"
    )
    forge = Forge(pr=pull(pulls, posted), threads=page([]), git=latin1_blobs)
    code, out = go(pulls.root, forge, "remedied", "5")
    assert (code, out[0]) == (
        2,
        f"could not tell: .github/pull_request_template.md at {pulls.docs[:12]} is not UTF-8 text",
    )


# --------------------------------------------------------------------------- remedied: the two tick checks
DECISIONS_HEAD = "## Decisions\n\n| Decision | Alternative | Why | Reverse cost |\n| --- | --- | --- | --- |\n"


def decided(text: str, rows: int, blank: bool = False) -> str:
    """``text`` with a *Decisions* table of ``rows`` rows, and a row of blank cells when ``blank``."""
    table = DECISIONS_HEAD + "".join(f"| d{i} | a | w | c |\n" for i in range(rows)) + ("| | | | |\n" if blank else "")
    return text.replace("## Not covered", f"{table}\n## Not covered", 1)


def test_a_ticked_gate_box_with_verified_not_naming_the_head_is_stale_gate(pulls: Pulls) -> None:
    line = f"stale gate: *Verified* does not name the head, {pulls.docs[:7]}"
    assert answer(pulls, body(NONE, pulls.base)) == (1, [line])


def test_verified_naming_the_head_on_any_line_passes(pulls: Pulls) -> None:
    text = body(NONE, pulls.base).replace(
        "all stages passed.\n", f"all stages passed.\n- The head, {pulls.docs[:7]}, adds a record only.\n", 1
    )
    assert answer(pulls, text) == (0, ["remedied"])


def test_an_unticked_gate_box_with_a_reason_is_not_checked(pulls: Pulls) -> None:
    checklist = FILLED.replace(
        "- [x] `make check` passes locally,", "- [ ] `make check` passes locally (not run: none),"
    )
    assert answer(pulls, body(NONE, "", checklist)) == (0, ["remedied"])


def test_nine_decisions_is_too_many(pulls: Pulls) -> None:
    text = decided(body(NONE, pulls.docs), 9)
    assert answer(pulls, text) == (1, ["too many decisions: *Decisions* has 9 rows, more than 8"])


def test_eight_decisions_and_a_blank_row_pass(pulls: Pulls) -> None:
    assert answer(pulls, decided(body(NONE, pulls.docs), 8, blank=True)) == (0, ["remedied"])


# --------------------------------------------------------------------------- the deliberate review's findings
class Twisted:
    """The real runner, except that the git call naming ``marker`` gives ``out`` and ``code`` instead."""

    def __init__(self, marker: str, out: bytes = b"", code: int = 0) -> None:
        self.marker, self.out, self.code = marker, out, code

    def __call__(self, argv: list[str], **kw: object) -> subprocess.CompletedProcess[bytes]:
        if self.marker in argv:
            return subprocess.CompletedProcess(argv, self.code, self.out, b"fatal: twisted")
        return rp.run_ended(argv, **kw)  # type: ignore[arg-type]


def twisted_tier(repo: Path, run: Twisted) -> tuple[int, str]:
    out: list[str] = []
    code = rp.main(["tier", "--base", "main", "--root", str(repo)], run=run, environ={}, say=out.append)
    return code, "\n".join(out)


@pytest.mark.parametrize(
    ("marker", "out", "code"),
    [
        ("--quiet", b"", 128),  # the tag's lookup fails
        ("--quiet", b"", 0),  # it succeeds with no answer
        ("--quiet", b"not a hash\n", 0),
        ("--is-ancestor", b"", 128),  # whether it is taken cannot be read
        ("--first-parent", b"", 128),  # nor whether the pull request made it
    ],
)
def test_a_release_tag_that_cannot_be_read_is_could_not_tell(fork: Path, marker: str, out: bytes, code: int) -> None:
    git(fork, "merge", "-q", "--no-ff", "--no-edit", "v1.1.0")
    said_code, said = twisted_tier(fork, Twisted(marker, out=out, code=code))
    assert said_code == 2 and said.startswith("could not tell: "), said


def test_cat_file_failing_on_a_path_that_exists_is_could_not_tell(template: Path) -> None:
    code, said = twisted_tier(template, Twisted("cat-file", code=128))
    assert code == 2 and said.startswith("could not tell: ")


@pytest.mark.parametrize(
    ("marker", "out"),
    [
        ("--numstat", b"1\t1\0"),  # not three fields
        ("--numstat", b"x\t1\tsrc/a.py\0"),  # a count that is not a number
        ("--name-status", b"M\0src/other.py\0"),  # a path numstat does not list
        ("--name-status", b"M\0"),  # not pairs
    ],
)
def test_git_output_not_of_the_shape_asked_for_is_could_not_tell(repo: Path, marker: str, out: bytes) -> None:
    write(repo, "src/a.py", lines(3))
    commit(repo)
    code, said = twisted_tier(repo, Twisted(marker, out))
    assert code == 2 and said.startswith("could not tell: git's ")


def test_project_json_that_cannot_be_read_is_could_not_tell(repo: Path) -> None:
    write(repo, "project.json", "{not json")
    code, said = tier_env(repo, {})
    assert code == 2 and "project.json" in said


def test_an_update_with_a_manifest_that_does_not_parse_is_could_not_tell(made: Path) -> None:
    update(made, {"tools/m.py": lines(10)})
    write(made, "framework-manifest.toml", "[[rule\n")
    commit(made)
    code, said = tier(made)
    assert code == 2 and "framework-manifest.toml" in said


def test_an_update_with_no_manifest_sets_nothing_aside_by_rule_5(made: Path) -> None:
    update(made, {"tools/m.py": lines(13)})
    (made / "framework-manifest.toml").unlink()
    commit(made)
    # tools/m.py's 3 lines, framework.toml's version line (1 and 1), and the manifest's deleted lines
    assert tier(made) == (0, f"ordinary: {5 + MANIFEST.count(chr(10))} changed lines of code")


def test_an_empty_answer_is_could_not_tell_never_remedied(pulls: Pulls) -> None:
    forge = Forge(pr=pull(pulls, "Tier: none (x)"), threads=[""])
    code, out = go(pulls.root, forge, "remedied", "5")
    assert code == 2 and out[0].startswith("could not tell: ")


@pytest.mark.parametrize("key", ["reviews", "timeline", "runs"])
def test_an_empty_answer_to_request_is_could_not_tell_and_nothing_is_asked(tmp_path: Path, key: str) -> None:
    forge = Forge(post=http(201), **{key: ""})
    code, out = go(tmp_path, forge, "request", "5")
    assert code == 2 and out[0].startswith("could not tell: ") and not forge.sent("post")


def test_a_body_that_is_not_text_is_could_not_tell(pulls: Pulls) -> None:
    forge = Forge(pr=json.dumps({"body": 5, "head": {"sha": SHA}}), threads=page([]))
    code, out = go(pulls.root, forge, "remedied", "5")
    assert code == 2 and out[0].startswith("could not tell: ")


def test_a_thread_with_no_comment_count_is_could_not_tell(pulls: Pulls) -> None:
    thread = {"path": "src/a.py", "line": 7, "comments": {"nodes": []}}
    code, out = remedied(pulls, "Tier: none (x)", page([thread]))
    assert code == 2 and out[0].startswith("could not tell: ")


@pytest.mark.parametrize("who", ["owed (the deliberate review runs next)", "Owed", "No AI review", "OWED."])
def test_an_owed_review_however_written_is_not_posted(pulls: Pulls, who: str) -> None:
    review = f"Tier: ordinary (5 changed lines of code)\nReviewers: {who}\n\nThe review comes later.\n"
    assert remedied(pulls, review) == (1, ["not posted: the review is owed"])


def test_an_ordinary_review_with_no_reviewers_line_is_owed(pulls: Pulls) -> None:
    review = "Tier: ordinary (5 changed lines of code)\n\n| Metric | Score |\n| --- | --- |\n| Design | 8 |\n"
    assert remedied(pulls, review) == (1, ["not posted: the review is owed"])


def test_what_the_forge_says_is_printed_without_control_characters(pulls: Pulls) -> None:
    thread = {**UNANSWERED, "path": "src/\x1b[2Ja.py"}
    code, out = remedied(pulls, "Tier: none (x)", page([thread]))
    assert code == 1 and "\x1b" not in out[0] and out[0].startswith("no reply: src/")


@pins(".agents/skills/deliberate-review/references/rubric.md")
def test_the_rubric_s_report_pasted_into_review_is_posted() -> None:
    rubric = (ROOT / ".agents/skills/deliberate-review/references/rubric.md").read_text(encoding="utf-8")
    report = rubric.split("## Output template", 1)[1].split("```", 2)[1]
    text = f"## Review\n\nTier: significant (x)\nReviewers: deliberate review\n{report}\n## Not covered\n\nNothing.\n"
    assert rp._review_findings(text) == []
