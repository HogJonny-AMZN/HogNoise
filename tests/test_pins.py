"""
Framework: tests for tests/pins.py's ``unchanged`` and ``proven`` (a test the release proved is not run again).
Package: tests/test_pins

``unchanged`` answers one question, whether the named files are the release's own bytes, and every way it cannot be
answered is a "no": each case here is a repository broken in exactly one way, beside a control in which the function
says yes. ``proven`` is the marker built on it. The lock is built with ``init.lock_hash``, as ``init`` writes it.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

import pins

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import framework_config as fc  # noqa: E402
import framework_sync as fs  # noqa: E402
import init as ini  # noqa: E402

FILES = {
    "tools/one.py": "print('one')\n",
    "tools/two.py": "print('two')\n",
    "tools/notes.txt": "not a tool\n",
    "tests/pins.py": "# the marker\n",
    "tests/test_slow.py": "def test_it() -> None: ...\n",
    "tests/helper.py": "# a helper\n",
    "scripts/extra.py": "print('not a tool')\n",
    "Docs/a.md": "# A\n",
}
ASKED = ["tests/test_slow.py", "tests/helper.py", "tools/one.py"]
PROVEN_FILES = ("tests/test_slow.py", "tests/helper.py")
# The test files that say they are proven at the release, each with what it names besides itself, and no others.
# Each was run under an audit hook first and opened nothing outside tools/ and tests/ but the managed files it
# names (Docs/standards/testing.md, "A test the release proved").
SAY_PROVEN: dict[str, tuple[str, ...]] = {
    "tests/test_check_commit_msg.py": (),
    "tests/test_check_hygiene.py": ("tests/test_log_setup.py",),
    "tests/test_check_push.py": (),
    "tests/test_doctor.py": (),
    "tests/test_framework_sync_update.py": ("tests/git_upstream.py",),
    "tests/test_framework_sync_upstream.py": ("tests/git_upstream.py",),
    "tests/test_git_upstream.py": ("tests/git_upstream.py",),
    "tests/test_init_adopt.py": (),
    "tests/test_install_hooks.py": (
        "tests/test_tooling.py",
        ".githooks/pre-commit",
        ".githooks/commit-msg",
        ".githooks/pre-push",
    ),
    "tests/test_journal_rollup.py": ("framework-manifest.toml",),
    "tests/test_log_setup.py": (),
    "tests/test_process_tree.py": ("tests/process_watch.py",),
    "tests/test_records_only.py": (),
    "tests/test_render_board.py": (),
    "tests/test_render_journal_index.py": ("tests/test_log_setup.py", "framework-manifest.toml"),
    "tests/test_render_process_map.py": (),
    "tests/test_render_streams.py": ("tests/git_upstream.py", "tests/process_watch.py"),
    "tests/test_required_checks.py": ("tests/process_watch.py",),
    "tests/test_review_policy.py": ("tests/git_upstream.py", ".agents/skills/deliberate-review/references/rubric.md"),
    "tests/test_roster_join.py": (),
    "tests/test_workspace_tests.py": (),
}


def _framework(version: str, overrides: tuple[str, ...]) -> str:
    modules = {name: "planned" for name in fc.MODULES}
    modules.update({"core": "on", "python-uv": "on", "devblog": "off"})
    data = {
        "framework": {"template_version": version},
        "modules": modules,
        "harnesses": {"enabled": []},
        "checks": {"handoff_max_lines": 150},
        "overrides": [{"target": target, "reason": "the project's own"} for target in overrides],
    }
    return fc.dump_framework(fc.parse_framework(data))


def _repo(tmp_path: Path, *, overrides: tuple[str, ...] = (), toml_version: str = "0.1.0") -> Path:
    """A repository whose lock, at 0.1.0, describes ``FILES`` exactly as they are written."""
    for rel, text in FILES.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    lock = {
        "template_version": "0.1.0",
        "initialised": "2026-10-15",
        "files": {rel: ini.lock_hash(text.encode("utf-8")) for rel, text in FILES.items()},
    }
    (tmp_path / "framework.lock").write_text(json.dumps(lock), encoding="utf-8")
    (tmp_path / "framework.toml").write_text(_framework(toml_version, overrides), encoding="utf-8")
    return tmp_path


# ---- unchanged: the control, and what does not matter
def test_unchanged_names_the_release_when_every_file_asked_about_is_as_locked(tmp_path: Path) -> None:
    """The control: the function can say yes, so each "no" below is that case's and not the fixture's."""
    assert pins.unchanged(_repo(tmp_path), ASKED) == "0.1.0"


def test_a_change_to_a_file_not_asked_about_does_not_matter(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "Docs/a.md").write_text("# mine\n", encoding="utf-8")
    (root / "tools/two.py").unlink()
    assert fs.check(root) != []
    assert pins.unchanged(root, ASKED) == "0.1.0"


def test_line_endings_alone_are_not_a_change(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "tools/one.py").write_bytes(FILES["tools/one.py"].replace("\n", "\r\n").encode("utf-8"))
    assert pins.unchanged(root, ASKED) == "0.1.0"


# ---- unchanged: every way the answer is no, one break each
def _no_configuration(root: Path) -> None:
    (root / "framework.toml").unlink()


def _a_configuration_that_does_not_load(root: Path) -> None:
    (root / "framework.toml").write_text("not = = toml", encoding="utf-8")


def _no_lock(root: Path) -> None:
    (root / "framework.lock").unlink()


def _a_lock_that_cannot_be_read(root: Path) -> None:
    (root / "framework.lock").write_text("{broken", encoding="utf-8")


def _a_lock_that_is_a_folder(root: Path) -> None:
    (root / "framework.lock").unlink()
    (root / "framework.lock").mkdir()


def _a_lock_that_lists_no_files(root: Path) -> None:
    lock = {"template_version": "0.1.0", "initialised": "2026-10-15", "files": {}}
    (root / "framework.lock").write_text(json.dumps(lock), encoding="utf-8")


def _an_edited_file(root: Path) -> None:
    (root / "tools/one.py").write_text(FILES["tools/one.py"] + "#\n", encoding="utf-8")


def _a_missing_file(root: Path) -> None:
    (root / "tests/helper.py").unlink()


def _a_folder_where_the_file_was(root: Path) -> None:
    (root / "tests/helper.py").unlink()
    (root / "tests/helper.py").mkdir()


BREAKS: list[Callable[[Path], None]] = [
    _no_configuration,
    _a_configuration_that_does_not_load,
    _no_lock,
    _a_lock_that_cannot_be_read,
    _a_lock_that_is_a_folder,
    _a_lock_that_lists_no_files,
    _an_edited_file,
    _a_missing_file,
    _a_folder_where_the_file_was,
]


@pytest.mark.parametrize("break_it", BREAKS, ids=[b.__name__.lstrip("_") for b in BREAKS])
def test_unchanged_says_no_for(break_it: Callable[[Path], None], tmp_path: Path) -> None:
    root = _repo(tmp_path)
    break_it(root)
    assert pins.unchanged(root, ASKED) is None


def test_unchanged_says_no_when_the_lock_and_the_configuration_name_different_versions(tmp_path: Path) -> None:
    assert pins.unchanged(_repo(tmp_path, toml_version="0.2.0"), ASKED) is None


def test_unchanged_says_no_for_a_file_the_lock_does_not_list(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "tests/test_ours.py").write_text("def test_it() -> None: ...\n", encoding="utf-8")
    assert pins.unchanged(root, [*ASKED, "tests/test_ours.py"]) is None


def test_unchanged_says_no_for_an_overridden_file_edited_or_not(tmp_path: Path) -> None:
    edited = _repo(tmp_path / "edited", overrides=("tools/one.py",))
    (edited / "tools/one.py").write_text("print('mine')\n", encoding="utf-8")
    assert fs.check(edited) == []  # the override is honoured: no finding, and still not the release's bytes
    assert pins.unchanged(edited, ASKED) is None
    stale = _repo(tmp_path / "stale", overrides=("tools/one.py",))
    assert pins.unchanged(stale, ASKED) is None


def test_unchanged_says_no_for_a_link_to_the_same_bytes(tmp_path: Path) -> None:
    """Said here, where the promise is made, and not only by the sync check's own tests."""
    root = _repo(tmp_path)
    kept = root / "kept.py"
    kept.write_bytes(FILES["tools/one.py"].encode("utf-8"))
    (root / "tools/one.py").unlink()
    try:
        (root / "tools/one.py").symlink_to(kept)
    except OSError as e:
        pytest.skip(f"this system cannot make a symlink here: {e}")
    assert pins.unchanged(root, ASKED) is None


def test_the_marker_raises_nothing_when_reading_the_lock_raises_a_value_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _repo(tmp_path)

    def fail(_root: Path) -> None:
        raise ValueError("a path the system cannot encode")

    monkeypatch.setattr(ini, "read_lock", fail)
    assert pins.proven(*PROVEN_FILES, root=root, environ={}).mark.args == (False,)


def test_the_marker_does_not_skip_when_only_the_first_read_of_the_lock_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The tools are listed from one read of the lock and compared after another. A first read that fails must
    not become "no tools to compare": here a tool is edited, and the later reads would all succeed."""
    root = _repo(tmp_path)
    (root / "tools/one.py").write_text(FILES["tools/one.py"] + "#\n", encoding="utf-8")
    real = ini.read_lock
    calls: list[Path] = []

    def fail_once(asked: Path) -> object:
        calls.append(asked)
        if len(calls) == 1:
            raise OSError("busy")
        return real(asked)

    monkeypatch.setattr(ini, "read_lock", fail_once)
    assert pins.proven(*PROVEN_FILES, root=root, environ={}).mark.args == (False,)
    assert calls, "the control: the marker read the lock through the replaced function"


def test_unchanged_says_no_when_nothing_was_asked(tmp_path: Path) -> None:
    assert pins.unchanged(_repo(tmp_path), []) is None


CANNOT_REPORT = [
    OSError("gone"),
    RuntimeError("a loop of links"),
    fc.ConfigError("x", "y", "z"),
    ValueError("a path the system cannot encode"),  # a lock key with a lone surrogate, where lstat encodes
]


@pytest.mark.parametrize("error", CANNOT_REPORT, ids=[type(e).__name__ for e in CANNOT_REPORT])
def test_unchanged_says_no_and_raises_nothing_when_the_report_cannot_be_made(
    error: Exception, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _repo(tmp_path)

    def fail(_root: Path) -> fs.Report:
        raise error

    monkeypatch.setattr(fs, "report", fail)
    assert pins.unchanged(root, ASKED) is None


# ---- proven
def test_proven_skips_with_the_release_and_the_way_to_run_it_in_the_reason(tmp_path: Path) -> None:
    mark = pins.proven(*PROVEN_FILES, root=_repo(tmp_path), environ={}).mark
    assert mark.args == (True,)
    reason = mark.kwargs["reason"]
    assert "match framework.lock at template 0.1.0" in reason and "FRAMEWORK_TESTS=all runs it" in reason
    assert reason.startswith("the release proved it: tools/ and ")
    assert "tests/test_slow.py, tests/helper.py" in reason


@pytest.mark.parametrize("value", ["all", "1", "no", " "])
def test_proven_runs_when_the_run_asks_for_everything_whatever_the_value(value: str, tmp_path: Path) -> None:
    root = _repo(tmp_path)
    assert pins.proven(*PROVEN_FILES, root=root, environ={"FRAMEWORK_TESTS": value}).mark.args == (False,)
    assert pins.proven(*PROVEN_FILES, root=root, environ={"FRAMEWORK_TESTS": ""}).mark.args == (True,)


def test_proven_reads_the_process_environment_when_given_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _repo(tmp_path)
    monkeypatch.delenv("FRAMEWORK_TESTS", raising=False)
    assert pins.proven(*PROVEN_FILES, root=root).mark.args == (True,)
    monkeypatch.setenv("FRAMEWORK_TESTS", "all")
    assert pins.proven(*PROVEN_FILES, root=root).mark.args == (False,)


@pytest.mark.parametrize("rel", ["tools/two.py", "tests/pins.py", "tests/helper.py"])
def test_proven_runs_when_a_tool_it_did_not_name_or_the_marker_itself_changed(rel: str, tmp_path: Path) -> None:
    """Every ``.py`` the lock lists under ``tools/`` is an input, and ``tests/pins.py`` is: the caller names neither."""
    root = _repo(tmp_path)
    (root / rel).write_text(FILES[rel] + "#\n", encoding="utf-8")
    assert pins.proven(*PROVEN_FILES, root=root, environ={}).mark.args == (False,)


def test_a_file_under_tools_that_is_no_python_and_a_python_file_elsewhere_are_not_inputs(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "tools/notes.txt").write_text("mine\n", encoding="utf-8")
    (root / "scripts/extra.py").write_text("print('mine')\n", encoding="utf-8")
    assert pins.proven(*PROVEN_FILES, root=root, environ={}).mark.args == (True,)


CANNOT_ANSWER = [_no_lock, _a_lock_that_cannot_be_read, _a_lock_that_is_a_folder, _no_configuration]


@pytest.mark.parametrize("break_it", CANNOT_ANSWER, ids=[b.__name__.lstrip("_") for b in CANNOT_ANSWER])
def test_proven_runs_and_raises_nothing_where_the_lock_cannot_answer(
    break_it: Callable[[Path], None], tmp_path: Path
) -> None:
    """The payload itself has no lock; a marker that raised there would fail the collection of a whole file."""
    root = _repo(tmp_path)
    break_it(root)
    assert pins.proven(*PROVEN_FILES, root=root, environ={}).mark.args == (False,)


def test_proven_refuses_a_test_that_names_no_file() -> None:
    with pytest.raises(ValueError, match="names no file"):
        pins.proven()


# ---- the rule, where a person reads it
@pins.pins("Docs/standards/testing.md")
def test_the_testing_standard_has_the_rule_and_the_way_to_run_everything() -> None:
    text = " ".join((ROOT / "Docs/standards/testing.md").read_text(encoding="utf-8").replace("**", "").split())
    for phrase in (
        "## A test the release proved",
        "Anything that cannot be told is a run.",
        "`FRAMEWORK_TESTS=all` runs everything",
        "What the lock cannot see is the machine",
        "A test may say so only when it reads nothing the repository wrote.",
    ):
        assert phrase in text, phrase


# ---- which tests say so
def _proven_names(path: Path) -> tuple[str, ...]:
    """The files a module's ``pytestmark = proven(...)`` names, in order; empty when it has none."""
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and [getattr(t, "id", None) for t in node.targets] == ["pytestmark"]:
            call = node.value
            assert isinstance(call, ast.Call) and getattr(call.func, "id", None) == "proven", path.name
            assert not call.keywords, path.name
            return tuple(ast.literal_eval(arg) for arg in call.args)
    return ()


def test_only_the_files_measured_to_read_nothing_a_repository_wrote_say_they_are_proven() -> None:
    """Among the test files the framework ships. A project's own test may say so of its own inputs, and a file the
    project overrode is its own text. Each names itself first, then exactly what ``SAY_PROVEN`` lists for it."""
    present = [f"tests/{p.name}" for p in sorted((ROOT / "tests").glob("test_*.py"))]
    ours = [rel for rel in pins.shipped(ROOT, present) if not fc.overridden(ROOT, rel)]
    said = [rel for rel in ours if re.search(r"^pytestmark = proven\(", (ROOT / rel).read_text("utf-8"), re.MULTILINE)]
    assert said == [rel for rel in sorted(SAY_PROVEN) if rel in ours]
    for rel in said:
        assert _proven_names(ROOT / rel) == (rel, *SAY_PROVEN[rel]), rel
