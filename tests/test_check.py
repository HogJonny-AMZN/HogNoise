"""
Framework: tests for tools/check.py (the check runner: every check CI runs, in one command, in CI's order).
Package: tests/test_check

The stage list follows the modules of framework.toml; every stage runs even after one fails; a stage that cannot be
started
is a failed stage, not a traceback; and ``--list`` is the oracle the CI parity test reads.
"""

from __future__ import annotations

import errno
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import IO, Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check  # noqa: E402
import framework_config as fc  # noqa: E402

# Fixed text, not the repository's own framework.toml: this file is managed, and a project owns that one.
FRAMEWORK_TOML = """[framework]
template_version = "0.1.0"

[modules]
core = "on"
journal = "on"
ux = "planned"
python-uv = "on"
tasking = "planned"
hygiene = "on"
graph = "on"
harness-adapters = "on"
specimens = "planned"
lanes = "off"
branch-ownership = "off"
devblog = "off"
process-map = "off"

[harnesses]
enabled = []

[checks]
handoff_max_lines = 150
"""
ALL_NAMES = ["lint", "format", "docs", "hygiene", "log-format", "graph", "adapters", "sync", "tests"]


def _repo(tmp_path: Path, **modules: str) -> Path:
    """A directory holding the payload's framework.toml with the given modules set (``python_uv`` is ``python-uv``)."""
    text = FRAMEWORK_TOML
    for module, state in modules.items():
        name = module.replace("_", "-")
        line = next(ln for ln in text.splitlines() if ln.startswith(f"{name} = "))
        text = text.replace(line, f'{name} = "{state}"')
    (tmp_path / "framework.toml").write_text(text, encoding="utf-8")
    return tmp_path


def _fake_run(codes: dict[str, int], calls: list):
    """A stand-in for subprocess.run: the return code is chosen by the stage's name, found from the argv."""

    def run(argv, cwd=None, check=False, **kwargs):
        calls.append((tuple(argv), cwd))
        for name, stage in ((s.name, s) for s in check_module.ALL_STAGES):
            if _static(argv) == stage.argv:
                return SimpleNamespace(returncode=codes.get(name, 0))
        raise AssertionError(f"an argv that is no stage ran: {argv}")

    return run


check_module = check


def _static(argv) -> tuple[str, ...]:
    """An argv as the stage list has it: without the temp folder a run adds for the tests (#385)."""
    argv = tuple(argv)
    return argv[: argv.index(check.BASETEMP)] if check.BASETEMP in argv else argv


@pytest.fixture(autouse=True)
def _own_temp_root(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every test here makes its stage folders under a root of its own, so none is left in the machine's temp. The
    root is the system's temp folder too, here and in a process a test starts, as the clean-up cleans up only that."""
    own = tmp_path_factory.mktemp("temproot")
    monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", str(own))
    for name in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(name, str(own))
    monkeypatch.setattr(tempfile, "tempdir", str(own))
    return own


# ---- the stage list follows the modules
def test_the_payloads_stages_are_the_documented_ones_in_order(tmp_path: Path) -> None:
    assert [s.name for s in check.stages(_repo(tmp_path))] == ALL_NAMES


@pytest.mark.parametrize(
    ("module", "gone"),
    [
        ("hygiene", ["hygiene"]),
        ("graph", ["graph"]),
        ("harness_adapters", ["adapters"]),
        ("python_uv", ["log-format", "tests"]),
    ],
)
def test_a_module_that_is_off_takes_its_stages_with_it(tmp_path: Path, module: str, gone: list[str]) -> None:
    names = [s.name for s in check.stages(_repo(tmp_path, **{module: "off"}))]
    assert names == [n for n in ALL_NAMES if n not in gone]


def test_the_process_map_stage_runs_only_while_its_module_is_on_and_right_after_the_graph(tmp_path: Path) -> None:
    assert "process-map" not in [s.name for s in check.stages(_repo(tmp_path))]
    names = [s.name for s in check.stages(_repo(tmp_path, process_map="on"))]
    after_graph = ALL_NAMES.index("graph") + 1
    assert names == [*ALL_NAMES[:after_graph], "process-map", *ALL_NAMES[after_graph:]]
    assert next(s for s in check.ALL_STAGES if s.name == "process-map").fast


def test_a_framework_toml_that_does_not_name_the_process_map_runs_without_its_stage(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    text = (root / "framework.toml").read_text(encoding="utf-8")
    (root / "framework.toml").write_text(text.replace('process-map = "off"\n', ""), encoding="utf-8")
    assert "process-map" not in (root / "framework.toml").read_text(encoding="utf-8")
    assert [s.name for s in check.stages(root)] == ALL_NAMES


def test_the_payload_stage_is_the_template_s_own_last_and_never_fast(tmp_path: Path) -> None:
    """The template's root runs the payload's own suite (ledger P-22); a repository made from it never names the
    module, so it reads as off there and the stage list is unchanged."""
    root = _repo(tmp_path)
    assert "payload-suite" not in (root / "framework.toml").read_text(encoding="utf-8")
    assert [s.name for s in check.stages(root)] == ALL_NAMES
    text = (root / "framework.toml").read_text(encoding="utf-8")
    (root / "framework.toml").write_text(text.replace("[harnesses]", 'payload-suite = "on"\n\n[harnesses]'), "utf-8")
    assert [s.name for s in check.stages(root)] == [*ALL_NAMES, "payload"]
    stage = next(s for s in check.ALL_STAGES if s.name == "payload")
    assert stage.module == "payload-suite" and not stage.fast
    assert "payload" not in [s.name for s in check.stages(root, fast=True)]


def test_a_module_that_is_planned_runs_nothing(tmp_path: Path) -> None:
    assert "graph" not in [s.name for s in check.stages(_repo(tmp_path, graph="planned"))]


def test_fast_drops_exactly_the_tests(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    assert [s.name for s in check.stages(root, fast=True)] == [n for n in ALL_NAMES if n != "tests"]
    assert [s.name for s in check.stages(root) if not s.fast] == ["tests"]


def test_every_stage_is_a_uv_run_argv_and_names_a_real_module() -> None:
    for stage in check.ALL_STAGES:
        assert stage.argv[:2] == ("uv", "run"), stage.name
        assert stage.module in fc.MODULES, stage.name
        assert stage.why and stage.name == stage.name.strip()
    assert len({s.name for s in check.ALL_STAGES}) == len(check.ALL_STAGES)


def test_every_script_a_stage_runs_exists() -> None:
    """The payload ships every stage's script; a made repository, only those of the modules it has on."""
    made = (ROOT / "project.json").exists()
    modules = fc.load_framework(ROOT / "framework.toml").modules
    for stage in check.ALL_STAGES:
        if made and modules[stage.module] != "on":
            continue
        for arg in stage.argv:
            if arg.startswith("tools/"):
                assert (ROOT / arg).is_file(), (stage.name, arg)


def test_the_stage_list_is_read_from_the_root_it_is_given(tmp_path: Path) -> None:
    (tmp_path / "framework.toml").write_text("this is not toml = = =", encoding="utf-8")
    with pytest.raises(fc.ConfigError):
        check.stages(tmp_path)


# ---- the command line
def test_list_prints_each_stage_and_its_command_and_runs_nothing(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(check.subprocess, "run", lambda *a, **k: pytest.fail("--list ran a command"))
    assert check.main(["--list", "--root", str(_repo(tmp_path))]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [ln.split("\t")[0] for ln in lines] == ALL_NAMES
    assert lines[0] == "lint\tuv run ruff check ."
    assert lines[-1] == "tests\tuv run pytest -q"


def test_only_runs_the_named_stages_in_the_runners_order(tmp_path: Path, capsys) -> None:
    root = _repo(tmp_path)
    assert check.main(["--list", "--only", "tests", "lint", "--root", str(root)]) == 0
    assert [ln.split("\t")[0] for ln in capsys.readouterr().out.splitlines()] == ["lint", "tests"]


def test_only_a_stage_that_is_not_here_is_unusable_and_names_the_stages(tmp_path: Path, capsys) -> None:
    root = _repo(tmp_path, hygiene="off")
    assert check.main(["--only", "hygiene", "--root", str(root)]) == 2
    err = capsys.readouterr().err
    assert "no such stage here: hygiene" in err and "lint, format, docs" in err


def test_a_missing_or_invalid_framework_toml_is_unusable_not_a_traceback(tmp_path: Path, capsys) -> None:
    assert check.main(["--root", str(tmp_path)]) == 2
    assert "cannot run" in capsys.readouterr().err
    assert check.main(["--root", str(tmp_path / "nowhere")]) == 2
    assert "is not a directory" in capsys.readouterr().err


def test_a_run_with_no_stage_to_run_is_unusable_never_a_pass(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(check, "ALL_STAGES", ())
    assert check.main(["--root", str(_repo(tmp_path))]) == 2
    assert "nothing was checked" in capsys.readouterr().err


# ---- running
def test_a_clean_run_runs_every_stage_in_the_root_and_exits_0(tmp_path: Path, capsys, monkeypatch) -> None:
    root = _repo(tmp_path)
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _fake_run({}, calls))
    monkeypatch.setenv("CI", "1")
    assert check.main(["--root", str(root)]) == 0
    assert [_static(argv) for argv, _ in calls] == [s.argv for s in check.stages(root)]
    assert {str(cwd) for _, cwd in calls} == {str(root.resolve())}
    out = capsys.readouterr().out
    assert f"All {len(ALL_NAMES)} stages passed" in out and out.count("PASS") == len(ALL_NAMES) and "FAIL" not in out


def test_every_fast_stage_runs_after_one_fails_and_the_summary_names_it(tmp_path: Path, capsys, monkeypatch) -> None:
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _fake_run({"format": 1, "graph": 3}, calls))
    monkeypatch.setenv("CI", "1")
    assert check.main(["--root", str(_repo(tmp_path)), "--keep-going"]) == 1
    assert len(calls) == len(ALL_NAMES)  # nothing stopped at the first failure
    out = capsys.readouterr().out
    assert "FAILED: format, graph" in out
    assert out.count("FAIL ") == 2 and out.count("PASS") == len(ALL_NAMES) - 2 and "SKIP" not in out


def test_a_slow_stage_is_not_started_once_a_fast_one_has_failed(tmp_path: Path, capsys, monkeypatch) -> None:
    """The tests take minutes and the docs check a second: its finding is not left under their output (#372)."""
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _fake_run({"docs": 1}, calls))
    monkeypatch.setenv("CI", "1")
    assert check.main(["--root", str(_repo(tmp_path))]) == 1
    ran = [_static(argv) for argv, _ in calls]
    slow = [s.argv for s in check.stages(tmp_path) if not s.fast]
    assert slow and not set(ran) & set(slow)
    assert ran == [s.argv for s in check.stages(tmp_path) if s.fast]  # every fast stage still ran, after the failure
    out = capsys.readouterr().out
    skipped = next(ln for ln in out.splitlines() if ln.startswith("  SKIP  tests"))
    assert "not run" in skipped and "--keep-going" in skipped
    assert "FAILED: docs" in out and "not run: tests" in out
    assert out.count("PASS") == len(ALL_NAMES) - 2 and "stages passed" not in out


def test_a_slow_stage_runs_when_every_fast_one_passed_and_its_failure_is_the_runs(
    tmp_path: Path, capsys, monkeypatch
) -> None:
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _fake_run({"tests": 1}, calls))
    monkeypatch.setenv("CI", "1")
    assert check.main(["--root", str(_repo(tmp_path))]) == 1
    assert len(calls) == len(ALL_NAMES)
    out = capsys.readouterr().out
    assert "FAILED: tests" in out and "SKIP" not in out and "not run" not in out


def test_a_slow_stage_named_alone_runs_whatever_else_would_have_failed(tmp_path: Path, capsys, monkeypatch) -> None:
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _fake_run({"docs": 1}, calls))
    monkeypatch.setenv("CI", "1")
    assert check.main(["--root", str(_repo(tmp_path)), "--only", "tests"]) == 0
    assert len(calls) == 1 and "All 1 stages passed" in capsys.readouterr().out


def test_the_summary_says_how_to_run_each_failed_stage_alone(tmp_path: Path, capsys, monkeypatch) -> None:
    """A summary line names the stage; the finding is above it, and this is the command that shows it again."""
    monkeypatch.setattr(check.subprocess, "run", _fake_run({"docs": 1, "sync": 1}, []))
    monkeypatch.setenv("CI", "1")
    root = _repo(tmp_path)
    assert check.main(["--root", str(root)]) == 1
    lines = capsys.readouterr().out.splitlines()
    again = [ln for ln in lines if "--only" in ln and "tools/check.py" in ln]
    assert [ln.split("--only ")[1].split()[0] for ln in again] == ["docs", "sync"]
    assert all("uv run python tools/check.py" in ln for ln in again)
    assert lines.index(again[0]) > next(i for i, ln in enumerate(lines) if ln.startswith("FAILED:"))


def test_a_stage_that_is_not_fast_and_fails_does_not_stop_the_one_after_it(tmp_path: Path, capsys, monkeypatch) -> None:
    """Only a fast stage's failure spares the rest: with the tests failing and every fast stage passing, the template's
    payload stage still runs, and nothing says a fast stage failed."""
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _fake_run({"tests": 1}, calls))
    monkeypatch.setenv("CI", "1")
    root = _repo(tmp_path)
    text = (root / "framework.toml").read_text(encoding="utf-8")
    (root / "framework.toml").write_text(text.replace("[harnesses]", 'payload-suite = "on"\n\n[harnesses]'), "utf-8")
    not_fast = [s for s in check.stages(root) if not s.fast]
    assert [s.name for s in not_fast] == ["tests", "payload"]
    assert check.main(["--root", str(root)]) == 1
    assert [_static(argv) for argv, _ in calls][-2:] == [s.argv for s in not_fast]
    out = capsys.readouterr().out
    assert "FAILED: tests" in out and "SKIP" not in out and "not run" not in out


def test_the_command_for_a_failed_stage_keeps_the_root_it_was_given(tmp_path: Path, capsys, monkeypatch) -> None:
    """Run on another repository with ``--root``, the command names that root, or it would check this one."""
    monkeypatch.setattr(check.subprocess, "run", _fake_run({"docs": 1}, []))
    monkeypatch.setenv("CI", "1")
    (tmp_path / "a repo").mkdir()
    root = _repo(tmp_path / "a repo")
    assert check.main(["--root", str(root)]) == 1
    again = next(ln for ln in capsys.readouterr().out.splitlines() if "--only docs" in ln)
    assert f'--root "{root.resolve()}"' in again


def test_the_command_for_a_failed_stage_names_no_root_in_the_runners_own_repository(capsys, monkeypatch) -> None:
    monkeypatch.setattr(check.subprocess, "run", lambda argv, **kwargs: SimpleNamespace(returncode=1))
    monkeypatch.setenv("CI", "1")
    assert check.main(["--only", "lint"]) == 1
    again = next(ln for ln in capsys.readouterr().out.splitlines() if "--only lint" in ln)
    assert again.strip() == "to run lint alone: uv run python tools/check.py --only lint"


def test_a_clean_run_says_nothing_about_running_a_stage_alone(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(check.subprocess, "run", _fake_run({}, []))
    monkeypatch.setenv("CI", "1")
    assert check.main(["--root", str(_repo(tmp_path))]) == 0
    out = capsys.readouterr().out
    assert "--only" not in out and "SKIP" not in out


def test_a_stage_that_cannot_be_started_is_a_failed_stage_with_its_reason(tmp_path: Path, capsys, monkeypatch) -> None:
    def refuse(argv, **kwargs):
        raise FileNotFoundError("uv")

    monkeypatch.setattr(check.subprocess, "run", refuse)
    monkeypatch.setenv("CI", "1")
    assert check.main(["--root", str(_repo(tmp_path)), "--only", "lint"]) == 1
    captured = capsys.readouterr()
    assert "could not start 'uv'" in captured.err and "FAILED: lint" in captured.out


def test_the_summary_line_gives_each_stages_reason(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(check.subprocess, "run", _fake_run({}, []))
    monkeypatch.setenv("CI", "1")
    check.main(["--root", str(_repo(tmp_path)), "--only", "docs"])
    assert next(s.why for s in check.ALL_STAGES if s.name == "docs") in capsys.readouterr().out


def test_verbose_logs_the_decision_and_quiet_does_not(tmp_path: Path) -> None:
    """In a process of its own: logging is configured once per process, so an in-process pair of runs proves nothing."""
    base = [sys.executable, str(ROOT / "tools" / "check.py"), "--list", "--root", str(_repo(tmp_path))]
    quiet = subprocess.run(base, capture_output=True, text=True, check=False)
    loud = subprocess.run([*base, "-v"], capture_output=True, text=True, check=False)
    assert quiet.returncode == loud.returncode == 0
    assert quiet.stderr == "" and "stages for" in loud.stderr


# ---- the argv as typed
@pytest.mark.parametrize(
    ("argv", "typed"),
    [
        (("uv", "run", "ruff", "check", "."), "uv run ruff check ."),
        (("uv", "run", "pytest", "-m", "not gpu and not gui"), 'uv run pytest -m "not gpu and not gui"'),
    ],
)
def test_shell_form_quotes_an_argument_with_a_space(argv: tuple[str, ...], typed: str) -> None:
    assert check.shell_form(argv) == typed


# ---- the hooks reminder
def test_the_reminder_appears_only_in_an_uninstalled_git_checkout_outside_ci(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("CI", raising=False)
    assert check.hooks_note(tmp_path) == ""  # not a git checkout
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert "make hooks" in check.hooks_note(tmp_path)
    monkeypatch.setenv("CI", "true")
    assert check.hooks_note(tmp_path) == ""


def test_the_reminder_for_a_pre_push_that_skips_git_lfs_says_what_fixes_it(tmp_path: Path, monkeypatch) -> None:
    # #519's review: make hooks does not restore a pre-push, so "not installed; run: make hooks" would loop
    import install_hooks

    monkeypatch.delenv("CI", raising=False)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.setattr(install_hooks, "status", lambda root: "lfs-pre-push-missing")
    note = check.hooks_note(tmp_path)
    assert "git lfs pre-push" in note and "restore the template's" in note
    assert "not installed" not in note and "run: make hooks" not in note


# ---- review fixes: an empty list, an interrupt, and the order of output on a pipe
def test_list_with_no_stage_is_unusable_like_a_run_with_none(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(check, "ALL_STAGES", ())
    assert check.main(["--list", "--root", str(_repo(tmp_path))]) == 2
    assert capsys.readouterr().out == ""


def test_an_interrupt_ends_the_run_with_130_not_a_traceback(tmp_path: Path, capsys, monkeypatch) -> None:
    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(check.subprocess, "run", interrupt)
    monkeypatch.setenv("CI", "1")
    assert check.main(["--root", str(_repo(tmp_path)), "--only", "lint"]) == 130
    assert "interrupted" in capsys.readouterr().err


def test_a_stages_header_is_flushed_before_its_output_can_arrive(tmp_path: Path, monkeypatch) -> None:
    """On a pipe, an unflushed header comes out after the child's output: the log then names the wrong stage."""
    flushed: list[bool] = []

    def record(*args, flush=False, **kwargs):
        if args and str(args[0]).lstrip().startswith(("===", "uv ")):
            flushed.append(flush)

    monkeypatch.setattr(check, "print", record, raising=False)
    monkeypatch.setattr(check.subprocess, "run", _fake_run({}, []))
    check.run_stage(check.ALL_STAGES[0], tmp_path)
    assert flushed == [True, True]


# ---- the tests stage has a temp folder of its own (#385)
def _tests_stage() -> check.Stage:
    return next(s for s in check.ALL_STAGES if s.name == "tests")


def _report(argv) -> Path:
    argv = tuple(argv)
    return Path(argv[argv.index(check.RESULT_REPORT) + 1])


def _basetemp(argv) -> Path:
    argv = tuple(argv)
    return Path(argv[argv.index(check.BASETEMP) + 1])


def _recording(calls: list, code: int = 0, leave: bool = True, report: bool = True):
    """A stand-in for subprocess.run that leaves a file where pytest would, when the argv names a base temp, and
    writes the result report a pytest whose session finished writes, when the argv asks for one."""

    def run(argv, cwd=None, check=False, **kwargs):
        calls.append(tuple(argv))
        if leave and check_module.BASETEMP in argv:
            _basetemp(argv).mkdir()
            (_basetemp(argv) / "left-by-a-test.txt").write_text("x", encoding="utf-8")
        if report and check_module.RESULT_REPORT in argv:
            _report(argv).write_text("<testsuites/>", encoding="utf-8")
        return SimpleNamespace(returncode=code)

    return run


def test_the_tests_stage_runs_with_a_temp_folder_of_its_own_under_the_temp_root(
    tmp_path: Path, monkeypatch, _own_temp_root: Path
) -> None:
    """With none, every pytest of one user on one machine shares ``pytest-of-<user>`` and races on its
    ``pytest-current`` link: the stage fails with every test passed."""
    stage, calls, made = _tests_stage(), [], []

    def run(argv, cwd=None, check=False, **kwargs):
        calls.append(tuple(argv))
        made.append(_basetemp(argv).parent.is_dir() and not _basetemp(argv).exists())
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(check.subprocess, "run", run)
    assert check.run_stage(stage, tmp_path)[0] is True
    assert calls[0][: len(stage.argv)] == stage.argv and calls[0][len(stage.argv)] == check.BASETEMP
    assert len(calls[0]) == len(stage.argv) + 4  # the base temp, and the result report beside it (#579)
    assert _report(calls[0]).parent == _basetemp(calls[0]).parent
    assert _basetemp(calls[0]).parent.parent == _own_temp_root
    assert made == [True]  # the folder is there before the command starts; pytest makes the base temp inside it


def test_the_stage_list_keeps_the_command_ci_runs() -> None:
    """The folder is added when the stage runs: the list is what the CI parity test compares with the workflow."""
    assert _tests_stage().argv == ("uv", "run", "pytest", "-q")
    assert [s.name for s in check.ALL_STAGES if s.own_temp] == ["tests"]


def test_no_other_stage_is_given_a_temp_folder(tmp_path: Path, monkeypatch, _own_temp_root: Path) -> None:
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _recording(calls))
    for stage in check.ALL_STAGES:
        check.run_stage(stage, tmp_path)
    assert [check.BASETEMP in argv for argv in calls] == [s.own_temp for s in check.ALL_STAGES]
    assert list(_own_temp_root.iterdir()) == []


def test_two_runs_do_not_share_a_folder(tmp_path: Path, monkeypatch) -> None:
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _recording(calls))
    check.run_stage(_tests_stage(), tmp_path)
    check.run_stage(_tests_stage(), tmp_path)
    assert _basetemp(calls[0]) != _basetemp(calls[1])


def test_two_processes_do_not_share_a_folder(_own_temp_root: Path) -> None:
    """Two gates at once is the case: each asks in its own process, with the same temp root."""
    script = (
        "import sys; sys.path.insert(0, sys.argv[1]); import check; a = check.make_own_temp('tests'); input(); print(a)"
    )
    argv = [sys.executable, "-c", script, str(ROOT / "tools")]
    kwargs = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "text": True}
    first = subprocess.Popen(argv, **kwargs)  # noqa: S603
    second = subprocess.Popen(argv, **kwargs)  # noqa: S603
    made = [Path(p.communicate("\n", timeout=60)[0].strip()) for p in (first, second)]  # both alive while both made
    assert first.returncode == 0 and second.returncode == 0
    assert made[0] != made[1] and all(m.is_dir() and m.parent == _own_temp_root for m in made)


def test_a_passed_stage_leaves_nothing_behind(tmp_path: Path, monkeypatch, capsys, _own_temp_root: Path) -> None:
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _recording(calls))
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    assert list(_own_temp_root.iterdir()) == []
    assert "kept" not in capsys.readouterr().out


def test_a_failed_stage_keeps_its_folder_and_says_where(
    tmp_path: Path, monkeypatch, capsys, _own_temp_root: Path
) -> None:
    """What a failing test left is the evidence; pytest's own three kept runs are gone with the shared root."""
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _recording(calls, code=1))
    assert check.run_stage(_tests_stage(), tmp_path)[0] is False
    folder = _basetemp(calls[0]).parent
    assert (folder / "t" / "left-by-a-test.txt").is_file()
    assert str(folder) in capsys.readouterr().out


@pytest.mark.parametrize("code", [1, 2, 3, -9])
def test_a_failed_stage_with_no_result_report_says_pytest_stopped_before_its_session_finished(
    tmp_path: Path, monkeypatch, capsys, _own_temp_root: Path, code: int
) -> None:
    """A worker that died left the gate a bare FAIL with no test named (#579): pytest wrote no report, so it said
    nothing about why. The gate says what it can tell."""
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _recording(calls, code=code, report=False))
    assert check.run_stage(_tests_stage(), tmp_path)[0] is False
    err = capsys.readouterr().err
    assert "pytest wrote no result" in err and "before its session finished" in err, err


@pytest.mark.parametrize(("code", "report"), [(1, True), (0, True), (0, False), (4, False)])
def test_a_stage_with_its_result_report_or_that_passed_says_nothing_more(
    tmp_path: Path, monkeypatch, capsys, _own_temp_root: Path, code: int, report: bool
) -> None:
    """The control: failed tests are named by pytest itself, a passed run is not second-guessed, and a usage
    error (4) prints its own reason."""
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _recording(calls, code=code, report=report))
    assert check.run_stage(_tests_stage(), tmp_path)[0] is (code == 0)
    assert "wrote no result" not in capsys.readouterr().err


@pytest.mark.parametrize(("body", "told"), [("assert 1 == 2", False), ("os._exit(1)", True)])
def test_with_real_pytest_a_run_that_dies_writes_no_report_and_one_that_fails_does(
    tmp_path: Path, capsys, _own_temp_root: Path, body: str, told: bool
) -> None:
    """The contract the message rests on, against pytest itself: its report is written when its session
    finishes, so a run that fails writes one and a run that dies before then does not."""
    work = tmp_path / "work"
    work.mkdir()
    (work / "test_it.py").write_text(f"import os\n\n\ndef test_it():\n    {body}\n", encoding="utf-8")
    argv = (sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:xdist", "test_it.py")
    stage = check.Stage("tests", argv, "probe", "core", fast=False, own_temp=True)
    assert check.run_stage(stage, work)[0] is False
    assert ("wrote no result" in capsys.readouterr().err) is told


def test_an_interrupted_stage_leaves_nothing_behind(tmp_path: Path, monkeypatch, _own_temp_root: Path) -> None:
    def interrupt(argv, **kwargs):
        _basetemp(argv).mkdir()
        raise KeyboardInterrupt

    monkeypatch.setattr(check.subprocess, "run", interrupt)
    with pytest.raises(KeyboardInterrupt):
        check.run_stage(_tests_stage(), tmp_path)
    assert list(_own_temp_root.iterdir()) == []


def test_a_stage_that_cannot_start_leaves_no_folder(tmp_path: Path, monkeypatch, capsys, _own_temp_root: Path) -> None:
    def refuse(argv, **kwargs):
        raise FileNotFoundError(2, "No such file or directory", "uv")

    monkeypatch.setattr(check.subprocess, "run", refuse)
    assert check.run_stage(_tests_stage(), tmp_path)[0] is False
    assert list(_own_temp_root.iterdir()) == []
    assert "could not start" in capsys.readouterr().err


@pytest.mark.parametrize("fault", ["missing", "a file"])
def test_a_temp_root_that_cannot_hold_a_folder_is_a_failed_stage_with_its_reason(
    tmp_path: Path, monkeypatch, capsys, fault: str
) -> None:
    """Not a traceback, and not a run in the shared root after all: the race would be back without a word."""
    bad = tmp_path / "temproot"
    if fault == "a file":
        bad.write_text("not a folder", encoding="utf-8")
    monkeypatch.setenv(check.TEMPROOT_ENV, str(bad))
    monkeypatch.setattr(check.subprocess, "run", lambda *a, **k: pytest.fail("the command was started"))
    passed, _ = check.run_stage(_tests_stage(), tmp_path)
    err = capsys.readouterr().err
    assert passed is False and "could not make a temp folder" in err and str(bad) in err


@pytest.mark.parametrize("value", [None, ""])
def test_without_a_temp_root_of_its_own_the_folder_is_under_the_systems(
    tmp_path: Path, monkeypatch, value: str | None
) -> None:
    system = tmp_path / "system-temp"
    system.mkdir()
    if value is None:
        monkeypatch.delenv(check.TEMPROOT_ENV, raising=False)
    else:
        monkeypatch.setenv(check.TEMPROOT_ENV, value)
    monkeypatch.setattr(check.tempfile, "gettempdir", lambda: str(system))
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _recording(calls, leave=False))
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    assert _basetemp(calls[0]).parent.parent == system


def test_a_folder_that_cannot_be_removed_is_a_note_and_the_stage_still_passed(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    def locked(path, *args, **kwargs):
        raise PermissionError(13, "Access is denied", str(path))

    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _recording(calls))
    monkeypatch.setattr(check.shutil, "rmtree", locked)
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    assert "could not remove" in capsys.readouterr().err


def test_the_command_printed_is_the_command_run(tmp_path: Path, monkeypatch, capsys) -> None:
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _recording(calls))
    check.run_stage(_tests_stage(), tmp_path)
    assert check.shell_form(calls[0]) in capsys.readouterr().out


def test_list_prints_the_tests_stage_without_a_folder(tmp_path: Path, capsys, _own_temp_root: Path) -> None:
    assert check.main(["--root", str(_repo(tmp_path)), "--list"]) == 0
    assert check.BASETEMP not in capsys.readouterr().out
    assert list(_own_temp_root.iterdir()) == []


def test_a_read_only_file_does_not_keep_a_passed_runs_folder(
    tmp_path: Path, monkeypatch, capsys, _own_temp_root: Path
) -> None:
    """git writes its objects read-only, and Windows will not delete a read-only file: the first full gate with a
    folder of its own left it behind after every passed run (#385)."""

    def run(argv, cwd=None, check=False, **kwargs):
        objects = _basetemp(argv) / "repo" / ".git" / "objects"
        objects.mkdir(parents=True)
        (objects / "1c5083").write_text("x", encoding="utf-8")
        (objects / "1c5083").chmod(stat.S_IREAD)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(check.subprocess, "run", run)
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    assert list(_own_temp_root.iterdir()) == []
    assert "could not remove" not in capsys.readouterr().err


def _rmtree_reporting(func, error: OSError):
    """A stand-in for shutil.rmtree that meets one failure and hands it to the caller's handler, as rmtree does."""

    def rmtree(path, **kwargs):
        if "onexc" in kwargs:
            kwargs["onexc"](func, str(path), error)
        else:
            kwargs["onerror"](func, str(path), (type(error), error, None))

    return rmtree


@pytest.mark.parametrize("func", [os.open, os.scandir, os.lstat, os.close])
def test_a_removal_failure_that_is_not_a_delete_is_a_note_never_a_crash(
    tmp_path: Path, monkeypatch, capsys, func
) -> None:
    """rmtree reports a folder it cannot open with ``os.open`` as the function: calling that again with the name
    alone raises ``TypeError``, which is no ``OSError``, and a gate whose tests passed died on its own cleanup."""
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _recording(calls))
    monkeypatch.setattr(check.shutil, "rmtree", _rmtree_reporting(func, PermissionError(13, "Permission denied")))
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    assert "could not remove" in capsys.readouterr().err


@pytest.mark.skipif(
    sys.platform == "win32" or getattr(os, "geteuid", lambda: 1)() == 0,
    reason="a folder without the read bit is still listed on Windows, and by root",
)
def test_an_unreadable_folder_left_by_the_run_is_a_note_never_a_crash(
    tmp_path: Path, monkeypatch, capsys, _own_temp_root: Path
) -> None:
    def run(argv, cwd=None, check=False, **kwargs):
        closed = _basetemp(argv) / "closed"
        closed.mkdir(parents=True)
        (closed / "inside.txt").write_text("x", encoding="utf-8")
        closed.chmod(0)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(check.subprocess, "run", run)
    try:
        assert check.run_stage(_tests_stage(), tmp_path)[0] is True
        assert "could not remove" in capsys.readouterr().err
    finally:
        for closed in _own_temp_root.glob("*/t/closed"):
            closed.chmod(0o700)


def test_a_machine_with_no_usable_temp_folder_is_a_failed_stage_with_its_reason(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The refusal once asked for the temp root again to name it, and the second asking raised outside any handler."""

    def none_usable() -> str:
        raise FileNotFoundError(2, "No usable temporary directory found in ['/tmp', '/var/tmp', '/usr/tmp']")

    monkeypatch.delenv(check.TEMPROOT_ENV, raising=False)
    monkeypatch.setattr(check.tempfile, "gettempdir", none_usable)
    monkeypatch.setattr(check.subprocess, "run", lambda *a, **k: pytest.fail("the command was started"))
    passed, _ = check.run_stage(_tests_stage(), tmp_path)
    err = capsys.readouterr().err
    assert passed is False and "could not make a temp folder" in err and "No usable temporary directory" in err


# ---- a failed run's kept folder goes when a later run of its stage starts, once it is old
DAY = 86400.0


def _date(path: Path, days: float) -> None:
    """Date ``path`` ``days`` ago; a negative number dates it ahead of this machine's clock."""
    stamp = time.time() - days * DAY
    os.utime(path, (stamp, stamp))


def _kept(label: str = "tests", *, days: float = check.KEPT_DAYS + 1, lock: bool = False) -> Path:
    """A folder as a failed run of ``label`` keeps it: made by the gate's own call, with a file a test left in its base
    temp and the result report, dated ``days`` ago. ``lock``: made by a gate that marks its folder in use, and since
    released, as a run that ended leaves it; without, as a gate from before the mark left it."""
    folder = check.make_own_temp(label)
    check.release_own_temp(folder)  # the run that made it has ended
    if not lock:
        (folder / check.LOCK_NAME).unlink()
    (folder / "t").mkdir()
    (folder / "t" / "left-by-a-test.txt").write_text("x", encoding="utf-8")
    (folder / check.RESULT_NAME).write_text("<testsuites/>", encoding="utf-8")
    _date(folder, days)
    return folder


def _link_folder(link: Path, target: Path, kind: str = "link") -> None:
    """A link to a folder. ``kind`` "link": a symbolic link, or on Windows without the privilege to make one, a
    junction. "junction": a Windows junction, always, which a look that does not follow links reports as a folder
    (a symbolic link it reports as a link); the test is skipped elsewhere, which has none."""
    if kind == "junction":
        if sys.platform != "win32":
            pytest.skip("a junction is Windows' own; a symbolic link is the case elsewhere")
        import _winapi  # Windows only: a junction needs no privilege

        _winapi.CreateJunction(str(target), str(link))
        return
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
        import _winapi

        _winapi.CreateJunction(str(target), str(link))


#: Both kinds of link to a folder, for a guard that must refuse each: on Windows a junction reads as a folder.
LINK_KINDS = pytest.mark.parametrize("kind", ["link", "junction"])


def test_a_kept_folder_older_than_the_limit_goes_when_the_stage_next_runs(
    tmp_path: Path, monkeypatch, capsys, _own_temp_root: Path
) -> None:
    """A failed run keeps its folder as evidence, and nothing ever removed it: they piled up in the temp root."""
    before, marked = _kept(), _kept(lock=True)  # from a gate before the mark, and from one with it
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _recording(calls))
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    assert not before.exists() and not marked.exists()
    assert list(_own_temp_root.iterdir()) == []
    out = capsys.readouterr().out
    assert f"removed 2 folders kept by failed runs more than {check.KEPT_DAYS} days ago" in out, out


@pytest.mark.parametrize("days", [check.KEPT_DAYS - 0.5, -1.0, -365.0], ids=["younger", "a day ahead", "a year ahead"])
def test_a_kept_folder_younger_than_the_limit_or_dated_ahead_of_the_clock_stays(
    tmp_path: Path, monkeypatch, capsys, days: float
) -> None:
    """A clock that was set back, or a folder from a machine whose clock ran ahead, is not old: it stays."""
    young = _kept(days=days)
    monkeypatch.setattr(check.subprocess, "run", _recording([]))
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    assert (young / "t" / "left-by-a-test.txt").is_file()
    assert "removed" not in capsys.readouterr().out


def test_a_folder_another_gate_holds_is_never_removed_however_old_or_whatever_the_clock(
    monkeypatch, capsys, _own_temp_root: Path
) -> None:
    """Two gates at once: the other's folder is in use for as long as its run holds it. Its age, and a clock that
    jumped ahead, decide nothing; the control releases it, and then it goes. It is passed over in silence: on
    Windows an attempt would also be refused, since the other holds a file in it open, and say so."""
    script = (
        "import sys; sys.path.insert(0, sys.argv[1]); import check; f = check.make_own_temp('tests');"
        " print(f, flush=True); input(); check.release_own_temp(f)"
    )
    argv = [sys.executable, "-c", script, str(ROOT / "tools")]
    other = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)  # noqa: S603
    real_rename, renamed = os.rename, []

    def rename(src, dst, **kwargs):
        renamed.append(Path(src))
        return real_rename(src, dst, **kwargs)

    monkeypatch.setattr(check.os, "rename", rename)  # Windows would refuse it; elsewhere it would move a live folder
    try:
        held = Path(other.stdout.readline().strip())
        _date(held, 30)
        assert check.sweep_kept("tests") == []
        assert held not in renamed  # asked about first, never tried
        assert check.sweep_kept("tests", now=time.time() + 365 * DAY) == []
        assert held.is_dir()
        assert capsys.readouterr().err == ""  # no note at all: not an attempt refused, not a lock it could not ask
    finally:
        other.communicate("\n", timeout=60)
    assert other.returncode == 0
    assert check.sweep_kept("tests") == [held] and not held.exists()


def test_a_run_holds_its_own_folder_while_its_command_runs_and_lets_it_go_after(
    tmp_path: Path, monkeypatch, _own_temp_root: Path
) -> None:
    seen: list = []

    def run(argv, cwd=None, check=False, **kwargs):
        seen.append(check_module.in_use(_basetemp(argv).parent))
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr(check.subprocess, "run", run)
    assert check.run_stage(_tests_stage(), tmp_path)[0] is False
    kept = next(_own_temp_root.iterdir())  # failed: kept
    assert seen == [True] and check.in_use(kept) is False


def test_the_folder_a_run_was_given_is_never_one_it_removes(_own_temp_root: Path) -> None:
    own = _kept()
    assert check.sweep_kept("tests", keep=own) == [] and own.is_dir()


def test_another_user_s_kept_folder_stays(monkeypatch, _own_temp_root: Path) -> None:
    """A shared ``/tmp`` holds every user's folders; the gate removes only its own user's."""
    theirs = _kept()
    owner = os.lstat(theirs).st_uid
    monkeypatch.setattr(check.os, "getuid", lambda: owner + 1, raising=False)  # none on Windows: as if there were
    assert check.sweep_kept("tests") == [] and theirs.is_dir()
    monkeypatch.setattr(check.os, "getuid", lambda: owner, raising=False)  # the control: its own user's goes
    assert check.sweep_kept("tests") == [theirs]


def test_only_the_gate_s_own_folders_are_ever_removed(tmp_path: Path, _own_temp_root: Path) -> None:
    """A name the gate does not make, another stage's folder, a file, and a folder holding what no run leaves are
    not the tests stage's: every one stays, however old, with what it holds."""
    root = _own_temp_root
    names = [
        "check-tests-abc",  # mkdtemp's eight letters, and no fewer
        "check-tests-abcdefghi",
        "check-tests-ABCDEFGH",
        "check-tests-abc.efgh",
        "check-tests-abcdefgh.removed",  # only the clean-up's own suffix
        "xcheck-tests-abcdefgh",
        "check-testsx-abcdefgh",
        "check-payload-abcdefgh",  # another stage's: its own run removes it
        "pytest-of-someone",
    ]
    for name in names:
        (root / name / "t").mkdir(parents=True)
        (root / name / "t" / "kept.txt").write_text("x", encoding="utf-8")
    (root / "check-tests-afilexyz").write_text("a file, not a folder", encoding="utf-8")
    extra = _kept()  # the gate's name, holding what no run leaves
    (extra / "notes.txt").write_text("a person's", encoding="utf-8")
    flat = _kept()  # the gate's name, with a file where a run leaves its base temp
    shutil.rmtree(flat / "t")
    (flat / "t").write_text("not a folder", encoding="utf-8")
    for path in root.iterdir():
        _date(path, 30)
    assert check.sweep_kept("tests") == []
    for name in names:
        assert (root / name / "t" / "kept.txt").is_file(), name
    assert (root / "check-tests-afilexyz").is_file() and (extra / "notes.txt").is_file() and (flat / "t").is_file()


def test_a_link_in_a_kept_folder_goes_with_it_and_what_it_leads_to_stays(tmp_path: Path, _own_temp_root: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "precious.txt").write_text("not the gate's", encoding="utf-8")
    kept = _kept()
    _link_folder(kept / "t" / "link", outside)
    _date(kept, check.KEPT_DAYS + 1)
    assert check.sweep_kept("tests") == [kept] and not kept.exists()
    assert (outside / "precious.txt").read_text(encoding="utf-8") == "not the gate's"


@LINK_KINDS
@pytest.mark.parametrize("name", ["check-tests-linkabcd", "check-tests-linkabcd.removing"])
def test_a_kept_folder_that_is_itself_a_link_stays_and_what_it_leads_to_stays(
    tmp_path: Path, _own_temp_root: Path, capsys, name: str, kind: str
) -> None:
    """Passed over in silence where it is, never renamed: a link is not a folder a run kept."""
    outside = tmp_path / "outside"
    (outside / "t").mkdir(parents=True)
    (outside / "t" / "precious.txt").write_text("not the gate's", encoding="utf-8")
    link = _own_temp_root / name
    _link_folder(link, outside, kind)
    assert check.sweep_kept("tests", now=time.time() + 365 * DAY) == []  # every date is old to this clock
    assert os.path.lexists(link) and (outside / "t" / "precious.txt").is_file()
    assert sorted(p.name for p in _own_temp_root.iterdir()) == [name]
    assert sorted(p.name for p in outside.iterdir()) == ["t"]
    assert capsys.readouterr().err == ""


def test_a_plain_file_named_as_a_kept_folder_stays_and_is_no_note(_own_temp_root: Path, capsys) -> None:
    """Only a folder is a run's: a file with the name is passed over in silence, never taken for one unreadable."""
    plain = _own_temp_root / "check-tests-abcdefgh"
    plain.write_text("not a folder", encoding="utf-8")
    _date(plain, check.KEPT_DAYS + 1)
    assert check.sweep_kept("tests") == []
    assert plain.read_text(encoding="utf-8") == "not a folder"
    assert capsys.readouterr().err == ""


def test_a_temp_root_other_than_the_system_s_is_never_cleaned_up_and_says_so(
    tmp_path: Path, monkeypatch, capsys, _own_temp_root: Path
) -> None:
    """Under a folder ``PYTEST_DEBUG_TEMPROOT`` names, which others could write in, a subfolder swapped for a junction
    while rmtree walks it would have what it leads to removed: only the system's temp folder is cleaned up. The
    control: the same folder, once it is the system's, goes."""
    kept = _kept()
    elsewhere = tmp_path / "system-temp"
    elsewhere.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(elsewhere))
    assert check.sweep_kept("tests") == [] and (kept / "t" / "left-by-a-test.txt").is_file()
    out = capsys.readouterr().out
    assert f"kept folders are not cleaned up under {_own_temp_root}" in out, out
    monkeypatch.setattr(tempfile, "tempdir", str(_own_temp_root))
    assert check.sweep_kept("tests") == [kept] and not kept.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows' paths ignore letter case")
def test_the_system_s_temp_folder_named_in_other_letters_is_still_cleaned_up(
    monkeypatch, capsys, _own_temp_root: Path
) -> None:
    """Windows' paths ignore letter case: the system's temp folder named in other letters is still that folder."""
    kept = _kept()
    monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", str(_own_temp_root).swapcase())
    assert check.sweep_kept("tests") != [] and not kept.exists()
    assert "not cleaned up" not in capsys.readouterr().out


@pytest.mark.parametrize("root", ["a file", "missing"])
def test_a_temp_root_the_clean_up_cannot_list_is_a_note_never_none_found(
    tmp_path: Path, monkeypatch, capsys, root: str
) -> None:
    """Could not look is not found nothing: a root that is a file, or is gone, is said, and nothing is removed."""
    path = tmp_path / root.replace(" ", "-")
    if root == "a file":
        path.write_text("not a folder", encoding="utf-8")
    monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", str(path))
    monkeypatch.setattr(tempfile, "tempdir", str(path))
    assert check.sweep_kept("tests") == []
    err = capsys.readouterr().err
    assert "could not look for folders failed runs kept" in err, err


def test_a_removal_never_changes_what_a_link_leads_to(tmp_path: Path, monkeypatch, capsys) -> None:
    """Clearing the read-only bit is how a read-only file is removed; through a link it would clear it on the
    folder the link leads to, outside the temp root."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "precious.txt").write_text("x", encoding="utf-8")
    folder = tmp_path / "check-tests-abcdefgh"
    folder.mkdir()
    link = folder / "link"
    _link_folder(link, outside)
    outside.chmod(stat.S_IREAD | stat.S_IEXEC)
    before = os.stat(outside)

    def rmtree(path, **kwargs):  # rmtree meets the link and hands its failure to the handler, as on Windows
        error = PermissionError(13, "Access is denied", str(link))
        handler = kwargs.get("onexc") or kwargs["onerror"]
        handler(os.unlink, str(link), error if "onexc" in kwargs else (PermissionError, error, None))

    monkeypatch.setattr(check.shutil, "rmtree", rmtree)
    try:
        check.drop_own_temp(folder, keep=False)
        after = os.stat(outside)
        assert (after.st_mode, getattr(after, "st_file_attributes", 0)) == (
            before.st_mode,
            getattr(before, "st_file_attributes", 0),
        )
        assert not os.path.lexists(link) and (outside / "precious.txt").is_file()
    finally:
        outside.chmod(stat.S_IREAD | stat.S_IWRITE | stat.S_IEXEC)


@pytest.mark.skipif(sys.platform != "win32", reason="Linux and macOS remove a file another process holds open")
def test_a_kept_folder_with_a_file_held_open_is_a_note_and_the_stage_still_passed(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    kept = _kept()
    monkeypatch.setattr(check.subprocess, "run", _recording([]))
    with open(kept / "t" / "left-by-a-test.txt", encoding="utf-8"):
        assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    err = capsys.readouterr().err
    assert f"could not remove an old kept folder {kept}" in err, err
    assert (kept / "t" / "left-by-a-test.txt").is_file()


def test_a_renamed_folder_that_cannot_be_removed_is_a_note_and_is_finished_later(monkeypatch, capsys) -> None:
    # every platform: the held-open test above meets a refused rename on Windows, never a refused removal after it
    kept = _kept()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    real, refusing = check._remove_tree, [True]

    def remove_tree(folder: Path, **kwargs) -> OSError | None:
        return OSError(errno.EACCES, "refused") if refusing[0] else real(folder, **kwargs)

    monkeypatch.setattr(check, "_remove_tree", remove_tree)  # not undone here: the fixture's temp root shares it
    assert check.sweep_kept("tests") == []
    assert f"could not remove an old kept folder {gone}: [Errno {errno.EACCES}] refused" in capsys.readouterr().err
    assert gone.is_dir() and not check.in_use(gone)
    refusing[0] = False
    assert check.sweep_kept("tests") == [gone] and not gone.exists()


def _held_here(folder: Path) -> IO[bytes]:
    """``folder``'s lock, taken by this process on a handle of its own, as another gate's clean-up would hold it."""
    handle = open(folder / check.LOCK_NAME, "a+b")  # noqa: SIM115  (closed by the caller)
    check._lock(handle)
    return handle


def test_a_folder_held_between_its_look_and_its_rename_is_passed_over_in_silence(monkeypatch, capsys) -> None:
    """Another gate can take a folder between this one's look and its rename: on Windows the rename is then refused,
    and the folder is asked about again, not tried for a second and then a note."""
    kept = _kept(lock=True)
    real_in_use, handles = check.in_use, []

    def in_use(folder: Path, say=check._say) -> bool:
        free = real_in_use(folder, say)
        if not handles:
            handles.append(_held_here(folder))  # taken just after the first look
        return free

    monkeypatch.setattr(check, "in_use", in_use)
    try:
        assert check.sweep_kept("tests") == []
        assert capsys.readouterr().err == ""
        assert kept.is_dir() or kept.with_name(kept.name + check.GONE_SUFFIX).is_dir()
    finally:
        for handle in handles:
            handle.close()


def test_a_rename_refused_for_an_instant_is_tried_again(monkeypatch, capsys) -> None:
    """Another gate's look at a folder holds it open for an instant, and Windows refuses a rename meanwhile."""
    kept = _kept()
    real_rename, refusals = os.rename, [2]

    def rename(src, dst, **kwargs):
        if Path(src) == kept and refusals[0]:
            refusals[0] -= 1
            raise PermissionError(errno.EACCES, "Access is denied", str(src))
        return real_rename(src, dst, **kwargs)

    paused: list[float] = []
    monkeypatch.setattr(check.os, "rename", rename)
    monkeypatch.setattr(check.time, "sleep", paused.append)  # the pauses counted, not waited
    assert check.sweep_kept("tests") == [kept] and not kept.exists()
    assert refusals == [0] and capsys.readouterr().err == ""
    assert paused == [check.SHARED_PAUSE] * 2  # one after each refusal


def test_a_folder_refused_for_an_instant_at_its_last_step_is_tried_again(monkeypatch, capsys) -> None:
    kept = _kept()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    real_rmdir, refusals = os.rmdir, [1]

    def rmdir(path, **kwargs):
        if Path(path) == gone and refusals[0]:
            refusals[0] -= 1
            raise PermissionError(errno.EACCES, "Access is denied", str(path))
        return real_rmdir(path, **kwargs)

    paused: list[float] = []
    monkeypatch.setattr(check.os, "rmdir", rmdir)
    monkeypatch.setattr(check.time, "sleep", paused.append)  # the pauses counted, not waited
    assert check.sweep_kept("tests") == [kept] and not gone.exists()
    assert refusals == [0] and capsys.readouterr().err == ""
    assert paused == [check.SHARED_PAUSE]  # one after the refusal


def test_a_folder_another_clean_up_takes_over_at_its_last_step_is_left_to_it_in_silence(monkeypatch, capsys) -> None:
    """Between this clean-up giving its lock back and removing the lock file, another can take the lock, and then
    the last step is refused: the other finishes it, and this one says nothing."""
    kept = _kept()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    real, handles = check._remove_last, []

    def remove_last(folder: Path) -> bool:
        if handles:
            return real(folder)
        handles.append(_held_here(folder))  # the other clean-up's claim
        raise OSError(errno.EACCES, "refused")

    monkeypatch.setattr(check, "_remove_last", remove_last)
    try:
        assert check.sweep_kept("tests") == []
        assert capsys.readouterr().err == ""
    finally:
        for handle in handles:
            handle.close()
    assert check.sweep_kept("tests") == [gone] and not gone.exists()


def test_a_folder_another_clean_up_removed_first_at_the_last_step_is_not_counted(monkeypatch, capsys) -> None:
    """Two clean-ups can both reach a folder's last step; the one whose removal finds it gone did not remove it, and
    does not count it: each folder is counted once, by the gate that removed it."""
    kept = _kept()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    real_rmdir = os.rmdir

    def rmdir(path, **kwargs):
        real_rmdir(path, **kwargs)
        if Path(path) == gone:  # the other clean-up's removal, just before this one's
            raise FileNotFoundError(errno.ENOENT, "No such file or directory", str(path))

    monkeypatch.setattr(check.os, "rmdir", rmdir)
    assert check.sweep_kept("tests") == [] and not gone.exists()
    captured = capsys.readouterr()
    assert captured.err == "" and "removed" not in captured.out


def test_a_folder_removed_by_another_while_this_one_holds_its_claim_is_no_note(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """On POSIX a lock file can be unlinked while it is locked: a clean-up that claimed a folder an instant before
    another's last step removed it holds a lock on a file that is gone, and finds the folder gone. It says nothing."""
    kept = _kept()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    elsewhere = _held_here(tmp_path)  # stands for the claim's handle, on a file the other's unlink took away
    real = check._remove_tree

    def remove_tree(folder: Path, **kwargs) -> OSError | None:
        assert real(folder) is None  # the other clean-up's removal, all of it
        return FileNotFoundError(errno.ENOENT, "No such file or directory", str(folder))

    monkeypatch.setattr(check, "_claim", lambda folder, say, *args: elsewhere)
    monkeypatch.setattr(check, "_remove_tree", remove_tree)
    try:
        assert check.sweep_kept("tests") == [] and not gone.exists()
    finally:
        elsewhere.close()
    assert capsys.readouterr().err == ""


def _refusing_while(monkeypatch, where: str, path: Path, refusals: list[int], code: int = errno.EACCES) -> list[int]:
    """Refuse ``path``'s look (``lstat``) or its lock file's opening (``a+b``) with EACCES, as Windows refuses a file
    or folder whose delete is pending: ``refusals[0]`` more times, then pass it on; a count of each refusal made.
    ``code``: the look's error, for a refusal that is not a pending delete."""
    made = [0]
    if where == "its look":
        real_lstat = os.lstat

        def lstat(name, *args, **kwargs):
            if Path(name) == path and refusals[0]:
                refusals[0] -= 1
                made[0] += 1
                raise OSError(code, "Access is denied" if code == errno.EACCES else os.strerror(code), str(name))
            return real_lstat(name, *args, **kwargs)

        monkeypatch.setattr(check.os, "lstat", lstat)
    else:
        real_open = open

        def opening(file, *args, **kwargs):
            if Path(file) == path / check.LOCK_NAME and refusals[0]:
                refusals[0] -= 1
                made[0] += 1
                raise PermissionError(errno.EACCES, "Permission denied", str(file))
            return real_open(file, *args, **kwargs)

        monkeypatch.setattr(check, "open", opening, raising=False)
    return made


@pytest.mark.parametrize("where", ["its look", "its lock file"])
def test_a_renamed_folder_refused_while_its_delete_is_pending_is_looked_at_again(
    monkeypatch, capsys, where: str
) -> None:
    """On Windows a folder another clean-up is removing, or its lock file, is refused to everyone until its delete
    ends; then it is gone. Refused for an instant, it is looked at again, and taken for what it is then."""
    kept = _kept()
    gone = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
    made = _refusing_while(monkeypatch, where, gone, [2])
    assert check.sweep_kept("tests") == [gone] and not gone.exists()
    assert made == [2] and capsys.readouterr().err == ""


@pytest.mark.parametrize("where", ["its look", "its lock file"])
def test_a_renamed_folder_whose_pending_delete_ends_with_it_gone_is_no_note(monkeypatch, capsys, where: str) -> None:
    kept = _kept()
    gone = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
    refusals = [1]
    made = _refusing_while(monkeypatch, where, gone, refusals)
    real_sleep = time.sleep

    def sleep(seconds: float) -> None:  # the other clean-up's delete ends while this one pauses
        if made[0] and gone.exists():
            shutil.rmtree(gone)
        real_sleep(seconds)

    monkeypatch.setattr(check.time, "sleep", sleep)
    assert check.sweep_kept("tests") == [] and not gone.exists()
    assert made == [1] and capsys.readouterr().err == ""


@pytest.mark.parametrize("where", ["its look", "its lock file"])
def test_a_renamed_folder_refused_for_longer_than_a_pending_delete_is_a_note(monkeypatch, capsys, where: str) -> None:
    """Looked at again for about a second, each look ``SHARED_PAUSE`` after the last: a pending delete ends in that
    time, and a refusal that outlasts it is something else."""
    kept = _kept()
    gone = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
    paused: list[float] = []
    monkeypatch.setattr(check.time, "sleep", paused.append)  # the pauses counted, not waited
    made = _refusing_while(monkeypatch, where, gone, [10**6])
    assert check.sweep_kept("tests") == [] and gone.is_dir()
    said = "could not read" if where == "its look" else "could not tell whether"
    assert f"{said} {gone}" in capsys.readouterr().err
    assert made == [check.SHARED_RETRIES]
    assert paused == [check.SHARED_PAUSE] * (check.SHARED_RETRIES - 1)
    assert sum(paused) == pytest.approx(1.0, abs=0.1)  # about a second, as tooling.md says


def test_a_folder_not_renamed_that_cannot_be_read_is_a_note_at_once(monkeypatch, capsys) -> None:
    """Only a renamed folder can be another clean-up's pending delete; any other refusal is said the first time."""
    kept = _kept()
    made = _refusing_while(monkeypatch, "its look", kept, [10**6])
    assert check.sweep_kept("tests") == [] and kept.is_dir()
    assert f"could not read {kept}" in capsys.readouterr().err and made == [1]


def test_a_renamed_folder_whose_look_fails_for_another_reason_is_a_note_at_once(monkeypatch, capsys) -> None:
    """A pending delete is refused (EACCES); any other error at a renamed folder is something else, said at once."""
    kept = _kept()
    gone = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
    monkeypatch.setattr(check.time, "sleep", lambda seconds: None)
    made = _refusing_while(monkeypatch, "its look", gone, [10**6], code=errno.EIO)
    assert check.sweep_kept("tests") == [] and gone.is_dir()
    assert f"could not read {gone}" in capsys.readouterr().err and made == [1]


def test_a_renamed_folder_s_lock_that_cannot_be_taken_for_another_reason_is_a_note(monkeypatch, capsys) -> None:
    kept = _kept(lock=True)
    gone = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))

    def lock(handle) -> None:
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(check, "_lock", lock)
    assert check.sweep_kept("tests") == [] and gone.is_dir()
    assert f"could not tell whether {gone} is in use" in capsys.readouterr().err


def test_a_renamed_folder_gone_at_its_claim_s_first_look_is_no_note(monkeypatch, capsys) -> None:
    """Another clean-up finished it between this one's look and its claim: passed over in silence, and not counted."""
    kept = _kept(lock=True)
    gone = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
    real = check._changed_from
    looks = [0]

    def changed_from(folder, looked, handle=None):
        looks[0] += 1
        if looks[0] == 1:  # the claim's first look: another clean-up's last step has just removed it
            shutil.rmtree(folder)
        return real(folder, looked, handle)

    monkeypatch.setattr(check, "_changed_from", changed_from)
    assert check.sweep_kept("tests") == [] and not gone.exists()
    assert capsys.readouterr().err == "" and looks[0] == 1


def _unlinking_lock_file(monkeypatch, gone: Path, first: Callable[[str], None]) -> list[int]:
    """A stand-in for ``os.unlink`` whose first unlink of ``gone``'s lock file calls ``first`` with its name, which
    raises; every other unlink is the real one. A count of the lock file's unlinks."""
    real = os.unlink
    calls = [0]

    def unlink(name, *args, **kwargs):
        if Path(name) == gone / check.LOCK_NAME:
            calls[0] += 1
            if calls[0] == 1:
                first(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(check.os, "unlink", unlink)
    return calls


@pytest.mark.skipif(check._AT_FD, reason="POSIX removes the lock file through the folder's descriptor")
def test_a_lock_file_whose_unlink_another_gate_s_look_refuses_for_an_instant_is_tried_again(
    monkeypatch, capsys
) -> None:
    """On Windows the lock file goes by its name, last; another gate looking at it refuses the unlink until it
    closes the file, which is waited out, and the folder still goes and is counted."""
    kept = _kept(lock=True)
    gone = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
    monkeypatch.setattr(check.time, "sleep", lambda seconds: None)

    def refuse(name: str) -> None:
        raise PermissionError(errno.EACCES, "Access is denied", name)

    calls = _unlinking_lock_file(monkeypatch, gone, refuse)
    assert check.sweep_kept("tests") == [gone] and not gone.exists()
    assert capsys.readouterr().err == "" and calls[0] == 2


@pytest.mark.skipif(check._AT_FD, reason="POSIX removes the lock file through the folder's descriptor")
def test_a_lock_file_another_clean_up_removed_first_is_no_note_and_the_folder_still_goes(monkeypatch, capsys) -> None:
    kept = _kept(lock=True)
    gone = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
    real = os.unlink

    def removed_first(name: str) -> None:
        real(name)
        raise FileNotFoundError(errno.ENOENT, "The system cannot find the file specified", name)

    calls = _unlinking_lock_file(monkeypatch, gone, removed_first)
    assert check.sweep_kept("tests") == [gone] and not gone.exists()
    assert capsys.readouterr().err == "" and calls[0] == 1


def test_a_renamed_folder_gone_before_its_lock_file_is_opened_is_no_note(monkeypatch, capsys) -> None:
    kept = _kept(lock=True)
    gone = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
    real_open = open

    def opening(file, *args, **kwargs):
        if Path(file) == gone / check.LOCK_NAME:  # another clean-up's removal ended just before
            raise FileNotFoundError(errno.ENOENT, "No such file or directory", str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(check, "open", opening, raising=False)
    assert check.sweep_kept("tests") == []
    assert capsys.readouterr().err == ""


def _unlink_link(link: Path) -> None:
    """Remove a link ``_link_folder`` made, never what it leads to: a junction or a Windows folder link is removed
    as a folder, a POSIX link as a file. One already gone (the code under test removed it) is left so."""
    if not os.path.lexists(link):
        return
    if sys.platform == "win32":
        os.rmdir(link)
    else:
        os.unlink(link)


def _victim(tmp_path: Path) -> Path:
    """A folder outside every kept folder, what a link swapped in leads to: none of it may change."""
    victim = tmp_path / "victim"
    (victim / "t").mkdir(parents=True)
    (victim / "precious.txt").write_text("keep me", encoding="utf-8")
    (victim / "t" / "also-precious.txt").write_text("keep me", encoding="utf-8")
    return victim


def _untouched(victim: Path) -> bool:
    return sorted(p.relative_to(victim).as_posix() for p in victim.rglob("*")) == [
        "precious.txt",
        "t",
        "t/also-precious.txt",
    ]


def test_a_renamed_folder_swapped_for_a_link_before_its_claim_is_a_note_and_what_it_leads_to_stays(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Another process replaces an old renamed folder with a link, in the instant after the clean-up looked at it:
    the removal would go through the link and delete what it leads to. The folder claimed is the one looked at, or
    nothing is removed, nothing is counted, and it says so."""
    victim = _victim(tmp_path)
    kept = _kept()
    gone = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
    real_claim = check._claim

    def swapping(folder: Path, say, *args, **kwargs):
        shutil.rmtree(folder)
        _link_folder(folder, victim)
        return real_claim(folder, say, *args, **kwargs)

    monkeypatch.setattr(check, "_claim", swapping)
    try:
        assert check.sweep_kept("tests") == []
        captured = capsys.readouterr()
        assert f"could not remove an old kept folder {gone}" in captured.err, captured.err
        assert "removed" not in captured.out
        assert _untouched(victim)
    finally:
        _unlink_link(gone)


@pytest.mark.parametrize("what", ["the folder", "its lock file"])
def test_a_renamed_folder_replaced_after_its_lock_file_is_opened_is_a_note(
    tmp_path: Path, monkeypatch, capsys, what: str
) -> None:
    """Looked at again once its lock is held: the folder must still be the one looked at, and the lock file held the
    one in it. Anything else (a stand-in here: another folder, for the folder or for its lock file) is not removed or
    counted."""
    kept = _kept()
    gone = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
    other = tmp_path / "other"
    other.mkdir()
    replaced = gone if what == "the folder" else gone / check.LOCK_NAME
    stand_in = other
    real_lock, real_lstat = check._lock, os.lstat

    def lstat(name, *args, **kwargs):
        return real_lstat(stand_in if Path(name) == replaced else name, *args, **kwargs)

    def lock(handle) -> None:
        real_lock(handle)
        monkeypatch.setattr(check.os, "lstat", lstat)  # replaced once the lock file is open and locked

    monkeypatch.setattr(check, "_lock", lock)
    assert check.sweep_kept("tests") == []
    monkeypatch.setattr(check.os, "lstat", real_lstat)
    monkeypatch.setattr(check, "_lock", real_lock)
    captured = capsys.readouterr()
    assert f"could not remove an old kept folder {gone}" in captured.err, captured.err
    assert (gone / "t" / "left-by-a-test.txt").is_file() and "removed" not in captured.out


def _gone_once_locked(monkeypatch, missing: set[Path], stand_in: Path | None = None) -> None:
    """Once the claim's lock is taken, make a look (``lstat``) at each path in ``missing`` find it gone, or, given a
    ``stand_in``, find that instead: what another clean-up's last step, or a third's claim, leaves on POSIX."""
    real_lock, real_lstat = check._lock, os.lstat

    def lstat(name, *args, **kwargs):
        if Path(name) in missing:
            if stand_in is None:
                raise FileNotFoundError(errno.ENOENT, "No such file or directory", str(name))
            name = stand_in
        return real_lstat(name, *args, **kwargs)

    def lock(handle) -> None:
        real_lock(handle)
        monkeypatch.setattr(check.os, "lstat", lstat)

    monkeypatch.setattr(check, "_lock", lock)


@pytest.mark.parametrize("what", ["the folder and its lock file", "its lock file"])
def test_a_renamed_folder_another_clean_up_finishes_once_this_one_holds_its_lock_is_no_note(
    monkeypatch, capsys, what: str
) -> None:
    """On POSIX a lock file can be unlinked while it is locked: another clean-up's last step can unlink the one this
    clean-up has just locked, and remove the folder. Found gone when it is looked at again, it is passed over in
    silence, not counted, and the claim is given back."""
    kept = _kept(lock=True)
    gone = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
    missing = {gone / check.LOCK_NAME} | ({gone} if what == "the folder and its lock file" else set())
    real_lstat, real_lock = os.lstat, check._lock
    _gone_once_locked(monkeypatch, missing)
    removed = check.sweep_kept("tests")
    monkeypatch.setattr(check.os, "lstat", real_lstat)
    monkeypatch.setattr(check, "_lock", real_lock)
    assert removed == [] and capsys.readouterr().err == ""
    assert not check.in_use(gone)


def test_a_renamed_folder_whose_lock_file_a_third_clean_up_made_again_is_passed_over_in_silence(
    tmp_path: Path, monkeypatch, capsys, caplog
) -> None:
    """On POSIX, after another clean-up's last step unlinks the lock file and before it removes the folder, a third
    can make the lock file again and claim it. A lock file that is not the one held, but a plain file in the folder
    looked at, is that claim: the folder is passed over, logged at debug, and left to it."""
    kept = _kept(lock=True)
    gone = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
    made_again = tmp_path / check.LOCK_NAME
    made_again.write_text("", encoding="utf-8")
    caplog.set_level(logging.DEBUG, logger=check._MODULE_NAME)
    real_lstat, real_lock = os.lstat, check._lock
    _gone_once_locked(monkeypatch, {gone / check.LOCK_NAME}, made_again)
    removed = check.sweep_kept("tests")
    monkeypatch.setattr(check.os, "lstat", real_lstat)
    monkeypatch.setattr(check, "_lock", real_lock)
    captured = capsys.readouterr()
    assert removed == [] and captured.err == "" and "removed" not in captured.out
    assert (gone / "t" / "left-by-a-test.txt").is_file() and not check.in_use(gone)
    assert any(f"{gone} stays: its lock file was made again" in r.getMessage() for r in caplog.records)


def test_a_renamed_folder_swapped_for_a_link_once_its_claim_is_given_back_is_a_note_and_what_it_leads_to_stays(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The last step removes the lock file and the folder by name, once the claim is given back: a folder swapped for
    a link by then would have the lock file the link leads to removed, on POSIX even a live gate's. The folder is
    looked at again first, and what the link leads to, its lock file included, stays."""
    victim = _victim(tmp_path)
    (victim / check.LOCK_NAME).write_text("", encoding="utf-8")
    kept = _kept()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    moved = tmp_path / "moved"
    real, swapped = check._give_back, []

    def give_back(handle, folder: Path) -> None:
        real(handle, folder)
        if folder == gone and not swapped:
            swapped.append(folder)
            os.rename(folder, moved)
            _link_folder(folder, victim)

    monkeypatch.setattr(check, "_give_back", give_back)
    try:
        assert check.sweep_kept("tests") == []
        captured = capsys.readouterr()
        assert f"could not remove an old kept folder {gone}: it is not the folder" in captured.err, captured.err
        assert "removed" not in captured.out and swapped
        assert (victim / check.LOCK_NAME).is_file()
        assert (victim / "precious.txt").is_file() and (victim / "t" / "also-precious.txt").is_file()
    finally:
        _unlink_link(gone)


def test_a_folder_swapped_for_a_link_after_its_last_look_has_no_lock_file_removed_where_the_link_leads(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The look before the last step cannot close the instant after it. The lock file went while the claim pinned the
    folder, so the last step removes only the folder by its name, and never the lock file a link swapped in then
    leads to. (A link is refused by ``rmdir`` on POSIX; on Windows a junction there is itself removed.)"""
    victim = _victim(tmp_path)
    (victim / check.LOCK_NAME).write_text("someone else's", encoding="utf-8")
    kept = _kept()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    moved = tmp_path / "moved"
    real = check._remove_last

    def remove_last(folder: Path) -> bool:
        os.rename(folder, moved)
        _link_folder(folder, victim)
        return real(folder)

    monkeypatch.setattr(check, "_remove_last", remove_last)
    try:
        check.sweep_kept("tests")
        assert (victim / check.LOCK_NAME).read_text(encoding="utf-8") == "someone else's"
        assert (victim / "precious.txt").is_file() and (victim / "t" / "also-precious.txt").is_file()
        assert list(moved.iterdir()) == []  # its lock file went while the claim held it
    finally:
        _unlink_link(gone)


def test_a_folder_another_gate_renamed_first_is_passed_over_in_silence(tmp_path: Path, monkeypatch, capsys) -> None:
    """Two gates can rename one old folder at once: the second rename finds it gone, and that is no note."""
    kept = _kept()
    real_rename = os.rename

    def rename(src, dst, **kwargs):
        if Path(src) == kept:
            real_rename(src, tmp_path / "theirs", **kwargs)  # the other gate's clean-up, just before
            raise FileNotFoundError(errno.ENOENT, "The system cannot find the file specified", str(src))
        return real_rename(src, dst, **kwargs)

    monkeypatch.setattr(check.os, "rename", rename)
    assert check.sweep_kept("tests") == []
    captured = capsys.readouterr()
    assert captured.err == "" and "removed" not in captured.out


@pytest.mark.parametrize("look", ["the claim's", "the folder's first"])
def test_a_folder_gone_an_instant_after_a_look_found_it_is_never_taken_for_a_link(
    tmp_path: Path, monkeypatch, look: str
) -> None:
    """Another gate's last step can remove a folder in the instant after a look found it. What that look saw decides:
    the folder is never looked at a second time to ask whether it is a link, which a folder gone by then would be
    taken for (CI's three-gate test: "it is not the folder that was looked at", the folder removed and counted)."""
    folder = tmp_path / "check-tests-abcdefgh.removing"
    folder.mkdir()
    looked = os.lstat(folder)
    real, looks = os.lstat, []

    def lstat(name, *args, **kwargs):
        looks.append(name)
        if len(looks) > 1:  # removed by another gate just after the first look
            raise FileNotFoundError(errno.ENOENT, "No such file or directory", str(name))
        return real(name, *args, **kwargs)

    monkeypatch.setattr(check.os, "lstat", lstat)
    if look == "the claim's":
        assert check._changed_from(folder, looked) is None
    else:  # judged by the look that found it; gone by its listing, it is passed over in silence (sweep_kept)
        assert check._why_it_stays(folder, None)[0] is None


def test_a_claimed_folder_s_lock_file_is_removed_after_everything_else_in_it(monkeypatch) -> None:
    """The lock file keeps another clean-up from the folder while its removal runs: removed before the rest (on Windows
    it can be, held, since a claim shares delete), another could claim the folder and remove it at the same time."""
    kept = _kept(lock=True)
    real, unlinked = os.unlink, []

    def unlink(path, *args, **kwargs):
        unlinked.append(Path(path).name)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(check.os, "unlink", unlink)
    assert check.sweep_kept("tests") == [kept]
    assert unlinked[-1] == check.LOCK_NAME and unlinked.count(check.LOCK_NAME) == 1, unlinked
    assert {check.RESULT_NAME, "left-by-a-test.txt"} <= set(unlinked[:-1])


def test_a_folder_another_clean_up_removed_once_this_one_gave_its_claim_back_is_no_note(monkeypatch, capsys) -> None:
    """Between giving the claim back and the last step, another clean-up can take the folder and remove it: the look
    before the last step finds it gone, and it is passed over in silence, counted by the other."""
    kept = _kept()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    real = check._give_back

    def give_back(handle, folder: Path) -> None:
        real(handle, folder)
        if folder == gone:
            shutil.rmtree(folder)  # the other clean-up's removal, all of it

    monkeypatch.setattr(check, "_give_back", give_back)
    assert check.sweep_kept("tests") == [] and not gone.exists()
    captured = capsys.readouterr()
    assert captured.err == "" and "removed" not in captured.out


@pytest.mark.skipif(sys.platform == "win32", reason="Windows opens the lock file by its path; see tooling.md")
def test_on_posix_a_folder_swapped_between_the_claim_s_two_looks_makes_no_lock_file_where_the_link_leads(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The claim's lock file is opened through a descriptor of the folder looked at, never through a link, so a
    folder swapped for one between the claim's first look and its opening makes nothing where the link leads."""
    victim = _victim(tmp_path)
    kept = _kept()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    moved = tmp_path / "moved"
    real, swapped = check._changed_from, []

    def changed_from(folder: Path, *args, **kwargs):
        changed = real(folder, *args, **kwargs)
        if folder == gone and not swapped:
            swapped.append(folder)
            os.rename(folder, moved)
            _link_folder(folder, victim)
        return changed

    monkeypatch.setattr(check, "_changed_from", changed_from)
    try:
        assert check.sweep_kept("tests") == []
        captured = capsys.readouterr()
        assert f"could not tell whether {gone} is in use" in captured.err, captured.err
        assert "removed" not in captured.out and swapped
        assert _untouched(victim) and (moved / "t" / "left-by-a-test.txt").is_file()
    finally:
        _unlink_link(gone)


@pytest.mark.skipif(sys.platform != "win32", reason="the pin is Windows'; POSIX removes through the folder's own fd")
def test_a_claimed_folder_cannot_be_moved_while_its_removal_runs(monkeypatch) -> None:
    """On Windows the lock file held open pins the folder: it cannot be renamed, so it cannot be swapped for a link,
    until the claim is given back."""
    kept = _kept()
    real, refused = check._remove_tree, []

    def trying(folder: Path, **kwargs) -> OSError | None:
        try:
            os.rename(folder, folder.with_name("moved"))
        except OSError as e:
            refused.append(e)
        else:
            os.rename(folder.with_name("moved"), folder)
        return real(folder, **kwargs)

    monkeypatch.setattr(check, "_remove_tree", trying)
    assert check.sweep_kept("tests") == [kept]
    assert len(refused) == 1 and isinstance(refused[0], PermissionError)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX renames a folder whose file is open; Windows refuses")
def test_on_posix_a_folder_swapped_after_its_claim_is_never_removed_through(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """On POSIX a folder can be renamed while its lock file is held: the removal opens the folder itself, never
    through a link, and removes only from the folder it opened, the one looked at."""
    victim = _victim(tmp_path)
    kept = _kept()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    moved = tmp_path / "moved"
    real = check._remove_tree

    def swapping(folder: Path, **kwargs) -> OSError | None:
        os.rename(folder, moved)
        _link_folder(folder, victim)
        return real(folder, **kwargs)

    monkeypatch.setattr(check, "_remove_tree", swapping)
    try:
        assert check.sweep_kept("tests") == []
        assert f"could not remove an old kept folder {gone}" in capsys.readouterr().err
        assert _untouched(victim) and (moved / "t" / "left-by-a-test.txt").is_file()
    finally:
        _unlink_link(gone)


def _swap_for_a_real_folder(folder: Path, moved: Path) -> Path:
    """Move ``folder`` away and make a real folder in its place, holding a file that is not the gate's."""
    os.rename(folder, moved)
    folder.mkdir()
    precious = folder / "precious.txt"
    precious.write_text("keep me", encoding="utf-8")
    return precious


POSIX_AT_FD = pytest.mark.skipif(not check._AT_FD, reason="POSIX removes and opens through the folder's descriptor")


@POSIX_AT_FD
def test_on_posix_a_folder_swapped_for_another_real_folder_after_its_claim_is_never_removed_from(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Not only a link: another real folder put in the place of the one claimed is not the one looked at, and
    nothing in it is removed."""
    kept = _kept()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    moved = tmp_path / "moved"
    real, made = check._remove_tree, []

    def swapping(folder: Path, **kwargs) -> OSError | None:
        made.append(_swap_for_a_real_folder(folder, moved))
        return real(folder, **kwargs)

    monkeypatch.setattr(check, "_remove_tree", swapping)
    assert check.sweep_kept("tests") == []
    assert f"could not remove an old kept folder {gone}" in capsys.readouterr().err
    assert made and made[0].read_text(encoding="utf-8") == "keep me"
    assert (moved / "t" / "left-by-a-test.txt").is_file()


@POSIX_AT_FD
def test_on_posix_a_folder_swapped_for_another_real_folder_before_its_lock_file_is_opened_gets_none(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The lock file is opened in the folder looked at, or not at all: none is made in a real folder put in its
    place between the claim's first look and the opening."""
    kept = _kept()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    moved = tmp_path / "moved"
    real, made = check._changed_from, []

    def changed_from(folder: Path, *args, **kwargs):
        changed = real(folder, *args, **kwargs)
        if folder == gone and not made:
            made.append(_swap_for_a_real_folder(folder, moved))
        return changed

    monkeypatch.setattr(check, "_changed_from", changed_from)
    assert check.sweep_kept("tests") == []
    assert f"could not tell whether {gone} is in use" in capsys.readouterr().err
    assert made and sorted(p.name for p in gone.iterdir()) == ["precious.txt"]
    assert (moved / "t" / "left-by-a-test.txt").is_file()


@POSIX_AT_FD
def test_on_posix_a_lock_file_swapped_for_a_link_is_never_opened_through(tmp_path: Path, monkeypatch, capsys) -> None:
    """The lock file is opened without following a link: one put in its place makes nothing where it leads."""
    kept = _kept(lock=True)
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    target = tmp_path / "made-through-the-link"
    real, swapped = check._changed_from, []

    def changed_from(folder: Path, *args, **kwargs):
        changed = real(folder, *args, **kwargs)
        if folder == gone and not swapped:
            swapped.append(folder)
            (folder / check.LOCK_NAME).unlink()
            (folder / check.LOCK_NAME).symlink_to(target)
        return changed

    monkeypatch.setattr(check, "_changed_from", changed_from)
    assert check.sweep_kept("tests") == []
    assert f"could not tell whether {gone} is in use" in capsys.readouterr().err
    assert swapped and not os.path.lexists(target)


def _unlinking_at(monkeypatch, name: str, then: Callable[[str, int], None]) -> list[str]:
    """A stand-in for ``os.unlink`` whose first unlink of ``name`` through a folder's descriptor calls ``then`` with
    it and the descriptor; every other unlink is the real one. The names it met."""
    real = os.unlink
    met: list[str] = []

    def unlink(path, *args, dir_fd=None, **kwargs):
        if dir_fd is not None and path == name and not met:
            met.append(path)
            then(path, dir_fd)
        return real(path, *args, dir_fd=dir_fd, **kwargs)

    monkeypatch.setattr(check.os, "unlink", unlink)
    return met


def _gone_first(path: str, dir_fd: int) -> None:
    os.unlink(path, dir_fd=dir_fd)  # another clean-up came first
    raise FileNotFoundError(errno.ENOENT, "No such file or directory", path)


@POSIX_AT_FD
@pytest.mark.parametrize("name", [check.RESULT_NAME, check.LOCK_NAME])
def test_on_posix_a_name_another_clean_up_removed_first_is_no_note_and_the_folder_goes(
    monkeypatch, capsys, name: str
) -> None:
    """A file gone between the listing and its unlink, or the lock file gone at the last step: gone already is what
    was wanted, no note, and the folder still goes."""
    kept = _kept(lock=True)
    met = _unlinking_at(monkeypatch, name, _gone_first)
    assert check.sweep_kept("tests") == [kept] and not kept.exists()
    assert met == [name] and capsys.readouterr().err == ""


@POSIX_AT_FD
def test_on_posix_the_lock_file_stays_while_anything_else_in_the_folder_could_not_be_removed(
    monkeypatch, capsys
) -> None:
    """The lock file goes last, and only when all else went: a folder left half-removed keeps its claim's lock file,
    so the next run's clean-up still claims it before it removes the rest."""
    kept = _kept(lock=True)
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)

    def refuse(path: str, dir_fd: int) -> None:
        raise PermissionError(errno.EACCES, "Permission denied", path)

    _unlinking_at(monkeypatch, check.RESULT_NAME, refuse)
    assert check.sweep_kept("tests") == []
    assert f"{check.RESULT_NAME}" in capsys.readouterr().err
    assert (gone / check.LOCK_NAME).is_file() and (gone / check.RESULT_NAME).is_file()


@LINK_KINDS
def test_a_kept_folder_holding_a_dangling_link_and_a_link_to_itself_goes_and_no_note(
    tmp_path: Path, capsys, kind: str
) -> None:
    """A link that leads nowhere, and one that leads back up to the kept folder, are removed as links: no loop is
    walked and nothing is said."""
    kept = _kept()
    nowhere = tmp_path / "nowhere"
    nowhere.mkdir()
    _link_folder(kept / "t" / "dangling", nowhere, kind)
    nowhere.rmdir()
    _link_folder(kept / "t" / "loop", kept, kind)
    _date(kept, check.KEPT_DAYS + 1)
    assert check.sweep_kept("tests") == [kept] and not kept.exists()
    assert capsys.readouterr().err == ""


@LINK_KINDS
def test_a_dangling_link_named_as_a_kept_folder_stays_and_is_no_note(
    tmp_path: Path, _own_temp_root: Path, capsys, kind: str
) -> None:
    nowhere = tmp_path / "nowhere"
    nowhere.mkdir()
    link = _own_temp_root / "check-tests-dangling"
    _link_folder(link, nowhere, kind)
    nowhere.rmdir()
    try:
        assert check.sweep_kept("tests", now=time.time() + 365 * DAY) == []
        assert os.path.lexists(link) and capsys.readouterr().err == ""
    finally:
        _unlink_link(link)


def test_a_folder_the_link_count_cannot_list_counts_none_of_its_names(tmp_path: Path, monkeypatch) -> None:
    """A subfolder that cannot be listed is passed over: a file with a name there counts as linked from outside,
    the safe way to be wrong (it is left, never made writable)."""
    folder = tmp_path / "check-tests-abcdefgh"
    (folder / "sub").mkdir(parents=True)
    (folder / "a.txt").write_text("x", encoding="utf-8")
    os.link(folder / "a.txt", folder / "sub" / "b.txt")
    key = (os.lstat(folder / "a.txt").st_dev, os.lstat(folder / "a.txt").st_ino)
    assert check._links_inside(folder)[key] == 2
    real = os.scandir

    def scandir(path="."):
        if Path(path) == folder / "sub":
            raise PermissionError(errno.EACCES, "Access is denied", str(path))
        return real(path)

    monkeypatch.setattr(check.os, "scandir", scandir)
    assert check._links_inside(folder)[key] == 1


def test_a_mark_that_cannot_be_given_back_is_logged_at_debug(monkeypatch, caplog, _own_temp_root: Path) -> None:
    """Closing the file gives the lock back all the same: nothing for a person to act on."""
    folder = check.make_own_temp("tests")

    def unlock(handle) -> None:
        raise OSError(errno.EBADF, "Bad file descriptor")

    monkeypatch.setattr(check, "_unlock", unlock)
    caplog.set_level(logging.DEBUG, logger=check._MODULE_NAME)
    check.release_own_temp(folder)
    said = [r for r in caplog.records if "could not unlock" in r.getMessage()]
    assert said and all(r.levelno == logging.DEBUG for r in said)
    assert not check.in_use(folder)


def test_a_read_only_file_does_not_keep_an_old_kept_folder(tmp_path: Path, monkeypatch, capsys) -> None:
    kept = _kept()
    objects = kept / "t" / "repo" / ".git" / "objects"
    objects.mkdir(parents=True)
    (objects / "1c5083").write_text("x", encoding="utf-8")
    (objects / "1c5083").chmod(stat.S_IREAD)
    _date(kept, check.KEPT_DAYS + 1)
    assert check.sweep_kept("tests") == [kept] and not kept.exists()
    assert "could not remove" not in capsys.readouterr().err


@pytest.mark.skipif(
    sys.platform == "win32" or getattr(os, "geteuid", lambda: 1)() == 0,
    reason="Windows deletes a file in a folder without its write bit, and so does root",
)
def test_a_kept_folder_whose_files_cannot_be_removed_is_a_note_and_the_stage_still_passed(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    kept = _kept()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)  # renamed before it is removed
    (kept / "t").chmod(stat.S_IREAD | stat.S_IEXEC)
    _date(kept, check.KEPT_DAYS + 1)
    monkeypatch.setattr(check.subprocess, "run", _recording([]))
    try:
        assert check.run_stage(_tests_stage(), tmp_path)[0] is True
        err = capsys.readouterr().err
        assert f"could not remove an old kept folder {gone}" in err, err
        assert str(gone / "t" / "left-by-a-test.txt") in err, err  # the file named by its whole path
        assert (gone / "t" / "left-by-a-test.txt").is_file()
    finally:
        for folder in (kept, gone):
            if folder.exists():
                (folder / "t").chmod(0o700)


@pytest.mark.parametrize("where", ["the temp root", "a kept folder"])
def test_a_folder_the_clean_up_cannot_list_is_a_note_and_the_stage_still_passed(
    tmp_path: Path, monkeypatch, capsys, _own_temp_root: Path, where: str
) -> None:
    kept = _kept()
    refused = _own_temp_root if where == "the temp root" else kept
    real = os.scandir

    def scandir(path="."):
        if isinstance(path, (str, os.PathLike)) and Path(path) == refused:
            raise PermissionError(13, "Access is denied", str(path))
        return real(path)

    monkeypatch.setattr(check.os, "scandir", scandir)
    monkeypatch.setattr(check.subprocess, "run", _recording([]))
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    assert "Access is denied" in capsys.readouterr().err and kept.is_dir()


@pytest.mark.parametrize(("error", "told"), [(FileNotFoundError, False), (PermissionError, True)])
def test_a_kept_folder_gone_since_it_was_listed_is_passed_over_and_one_that_cannot_be_read_is_a_note(
    monkeypatch, capsys, error: type[OSError], told: bool
) -> None:
    """Gone is another gate's clean-up that came first; cannot be read is not gone."""
    kept = _kept()
    real = os.lstat

    def lstat(path, *args, **kwargs):
        if isinstance(path, (str, os.PathLike)) and Path(path) == kept:
            raise error(2 if error is FileNotFoundError else 13, "refused", str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(check.os, "lstat", lstat)
    assert check.sweep_kept("tests") == [] and kept.is_dir()
    assert (str(kept) in capsys.readouterr().err) is told


def test_a_folder_whose_use_cannot_be_told_stays_and_is_a_note(monkeypatch, capsys) -> None:
    """A lock that cannot be asked about (a file system with none) is not a free one."""
    kept = _kept(lock=True)

    def no_locks(handle) -> None:
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(check, "_lock", no_locks)
    assert check.sweep_kept("tests") == [] and kept.is_dir()
    assert f"could not tell whether {kept} is in use" in capsys.readouterr().err


def test_a_run_that_cannot_mark_its_folder_in_use_says_so_and_still_runs(
    tmp_path: Path, monkeypatch, capsys, _own_temp_root: Path
) -> None:
    def no_locks(handle) -> None:
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(check, "_lock", no_locks)
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _recording(calls))
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    assert calls and list(_own_temp_root.iterdir()) == []
    assert "could not mark" in capsys.readouterr().err


def test_a_file_already_gone_when_it_is_removed_is_no_note(tmp_path: Path, monkeypatch, capsys) -> None:
    """Two gates' clean-ups can meet in one old folder: what the other removed first is not a failure."""
    folder = tmp_path / "check-tests-abcdefgh"
    folder.mkdir()
    monkeypatch.setattr(check.shutil, "rmtree", _rmtree_reporting(os.unlink, FileNotFoundError(2, "gone")))
    check.drop_own_temp(folder, keep=False)
    assert "could not remove" not in capsys.readouterr().err


def test_a_removal_cut_short_is_finished_by_a_later_run_whatever_its_date(_own_temp_root: Path) -> None:
    """The removal moves the folder's date to now; renamed first, the folder still says it was being removed."""
    cut = _kept()
    cut = cut.rename(cut.with_name(cut.name + check.GONE_SUFFIX))
    (cut / check.RESULT_NAME).unlink()  # what the removal had done before it stopped
    assert check.sweep_kept("tests") == [cut] and not cut.exists()


def test_an_old_kept_folder_is_renamed_before_it_is_removed(monkeypatch, _own_temp_root: Path) -> None:
    kept, seen = _kept(), []
    real = check._remove_tree

    def recording(folder: Path, **kwargs):
        seen.append(folder)
        return real(folder, **kwargs)

    monkeypatch.setattr(check, "_remove_tree", recording)
    assert check.sweep_kept("tests") == [kept]
    assert seen == [kept.with_name(kept.name + check.GONE_SUFFIX)] and not kept.exists()


def test_the_clean_up_runs_beside_the_stage_s_command(tmp_path: Path, monkeypatch) -> None:
    kept, started = _kept(), threading.Event()
    real = check._remove_tree

    def remove(folder: Path, **kwargs):
        if folder.name.endswith(check.GONE_SUFFIX):
            started.set()
        return real(folder, **kwargs)

    def run(argv, cwd=None, check=False, **kwargs):
        assert started.wait(30), "the clean-up had not started while the command ran"
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(check_module, "_remove_tree", remove)
    monkeypatch.setattr(check_module.subprocess, "run", run)
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    assert not kept.exists()


def test_a_slow_clean_up_does_not_hold_the_stage_up_and_says_it_goes_on(
    tmp_path: Path, monkeypatch, capsys, _own_temp_root: Path
) -> None:
    """Removing what a suite that makes repositories left can take minutes a folder."""
    kept, release = _kept(), threading.Event()
    real = check._remove_tree

    def slow(folder: Path, **kwargs):
        if folder.name.endswith(check.GONE_SUFFIX):
            release.wait(30)
        return real(folder, **kwargs)

    monkeypatch.setattr(check, "_remove_tree", slow)
    monkeypatch.setattr(check, "SWEEP_WAIT", 0.2)
    monkeypatch.setattr(check.subprocess, "run", _recording([]))
    try:
        assert check.run_stage(_tests_stage(), tmp_path)[0] is True
        assert "goes on" in capsys.readouterr().err
    finally:
        release.set()
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    for _ in range(300):
        if not gone.exists():
            break
        time.sleep(0.1)
    assert not gone.exists() and not kept.exists()


def _open_refusing(monkeypatch, mode: str) -> None:
    """Make the module's ``open`` refuse a lock file in ``mode``, as a folder whose permissions forbid it does."""
    real = open

    def refusing(file, *args, **kwargs):
        given = args[0] if args else kwargs.get("mode", "r")
        if Path(file).name == check.LOCK_NAME and given == mode:
            raise PermissionError(13, "Access is denied", str(file))
        return real(file, *args, **kwargs)

    monkeypatch.setattr(check, "open", refusing, raising=False)


def _sweep_thread() -> threading.Thread | None:
    """The clean-up's thread, while it runs."""
    return next((t for t in threading.enumerate() if t.name == "sweep-tests"), None)


def _until_the_sweep_ends() -> None:
    worker = _sweep_thread()
    if worker is not None:
        worker.join(30)
        assert not worker.is_alive(), "the clean-up was still running after 30s"


@pytest.mark.parametrize(("renamed", "mode"), [(False, "rb"), (True, "a+b")], ids=["kept", "renamed"])
def test_a_lock_file_that_cannot_be_opened_keeps_its_folder_and_is_a_note(
    monkeypatch, capsys, renamed: bool, mode: str
) -> None:
    """A lock the clean-up cannot open is not a free one: the folder is not removed, and it says why. A renamed
    folder's lock is the one its removal takes, and is asked for the same way."""
    kept = _kept(lock=True)
    if renamed:
        kept = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
    _open_refusing(monkeypatch, mode)
    assert check.sweep_kept("tests") == [] and kept.is_dir()
    assert f"could not tell whether {kept} is in use" in capsys.readouterr().err


def test_a_run_whose_lock_file_cannot_be_made_says_so_and_still_runs(
    tmp_path: Path, monkeypatch, capsys, _own_temp_root: Path
) -> None:
    _open_refusing(monkeypatch, "xb")
    calls: list = []
    monkeypatch.setattr(check.subprocess, "run", _recording(calls))
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    assert calls and list(_own_temp_root.iterdir()) == []
    assert "could not mark" in capsys.readouterr().err


def test_a_folder_is_held_from_the_moment_it_is_made(_own_temp_root: Path) -> None:
    """Between being made and its command starting, a folder is empty and dated now; to a gate whose clock is eight
    days ahead it would be an old kept folder, unless it is held from the start."""
    fresh = check.make_own_temp("tests")
    try:
        assert check.sweep_kept("tests", now=time.time() + 8 * DAY) == [] and fresh.is_dir()
    finally:
        check.release_own_temp(fresh)
    assert check.sweep_kept("tests", now=time.time() + 8 * DAY) == [fresh]  # the control: released, it goes


@pytest.mark.parametrize("form", ["relative", "relative through ..", "absolute through .."])
def test_a_temp_root_however_written_never_removes_the_run_s_own_folder(
    tmp_path: Path, monkeypatch, capsys, form: str
) -> None:
    """``PYTEST_DEBUG_TEMPROOT`` may be relative, or hold ``..``, which ``mkdtemp`` takes out of the folder it names:
    the folder the run was given is the same folder however the root is written. The root is the system's temp
    folder, so the clean-up runs: an older folder beside the run's own goes, the control that it did."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "rel").mkdir()
    written = {
        "relative": "rel",
        "relative through ..": os.path.join("rel", "..", "rel"),
        "absolute through ..": str(tmp_path / "rel" / ".." / "rel"),
    }[form]
    monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", written)
    monkeypatch.setattr(tempfile, "tempdir", os.path.abspath(written))
    other = check.make_own_temp("tests")
    check.release_own_temp(other)
    _date(other, check.KEPT_DAYS + 1)
    own = check.make_own_temp("tests")
    check.release_own_temp(own)  # held, it would stay for that reason alone
    _date(own, check.KEPT_DAYS + 1)
    assert check.sweep_kept("tests", keep=own) == [other] and own.is_dir() and not other.exists()
    assert "not cleaned up" not in capsys.readouterr().out


def test_a_note_the_clean_up_makes_after_the_wait_is_logged_as_a_warning(
    tmp_path: Path, monkeypatch, capsys, caplog
) -> None:
    """The stage has printed what the clean-up said by then; a note made later still reaches standard error,
    through the log, which prints a warning without ``-v``."""
    kept, release = _kept(), threading.Event()
    real = check._remove_tree

    def slow_and_failing(folder: Path, **kwargs):
        if not folder.name.endswith(check.GONE_SUFFIX):
            return real(folder, **kwargs)  # the run's own folder
        release.wait(30)
        return PermissionError(13, "Access is denied", str(folder))

    monkeypatch.setattr(check, "_remove_tree", slow_and_failing)
    monkeypatch.setattr(check, "SWEEP_WAIT", 0.2)
    monkeypatch.setattr(check.subprocess, "run", _recording([]))
    caplog.set_level(logging.WARNING, logger=check._MODULE_NAME)
    try:
        assert check.run_stage(_tests_stage(), tmp_path)[0] is True
        assert "goes on" in capsys.readouterr().err
    finally:
        release.set()
    _until_the_sweep_ends()
    warned = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("could not remove an old kept folder" in m and kept.name in m for m in warned), warned


def test_a_note_made_before_the_wait_ends_is_printed_once_after_the_command(
    tmp_path: Path, monkeypatch, capsys, caplog
) -> None:
    """The control: in time, a note is printed after the command's output, and not logged a second time."""
    _kept()
    real = check._remove_tree

    def failing(folder: Path, **kwargs):
        if folder.name.endswith(check.GONE_SUFFIX):
            return PermissionError(13, "Access is denied", str(folder))
        return real(folder, **kwargs)

    monkeypatch.setattr(check, "_remove_tree", failing)
    monkeypatch.setattr(check.subprocess, "run", _recording([]))
    caplog.set_level(logging.WARNING, logger=check._MODULE_NAME)
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    assert capsys.readouterr().err.count("could not remove an old kept folder") == 1
    assert not [r for r in caplog.records if r.levelno == logging.WARNING]


def test_each_folder_the_clean_up_removes_is_logged_at_debug(caplog) -> None:
    """At debug, not info: the clean-up runs beside the command, and ``-v`` would print info among its output."""
    kept = _kept()
    caplog.set_level(logging.DEBUG, logger=check._MODULE_NAME)
    assert check.sweep_kept("tests") == [kept]
    gone = kept.with_name(kept.name + check.GONE_SUFFIX)
    assert [r.levelno for r in caplog.records if r.getMessage() == f"removed {gone}"] == [logging.DEBUG]
    assert not [r for r in caplog.records if r.levelno >= logging.INFO]


def test_a_fault_in_the_clean_up_logs_its_traceback_at_debug(tmp_path: Path, monkeypatch, caplog) -> None:
    _kept()

    def faulty(folder, now):
        raise ValueError("a fault no one foresaw")

    monkeypatch.setattr(check, "_why_it_stays", faulty)
    monkeypatch.setattr(check.subprocess, "run", _recording([]))
    caplog.set_level(logging.DEBUG, logger=check._MODULE_NAME)
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    traced = [r for r in caplog.records if r.exc_info]
    assert traced and all(r.levelno == logging.DEBUG for r in traced)


#: One gate's clean-up, in a process of its own, started at a given moment. It says how late it reached the start
#: (negative: it waited for it) before it begins, then how many folders it removed and each note it made.
_SWEEPER = """
import sys, time
sys.path.insert(0, sys.argv[1])
import check
start = float(sys.argv[2])
print(f"late={time.time() - start:.3f}", flush=True)
while time.time() < start:
    time.sleep(0.001)
notes = []
removed = check.sweep_kept("tests", say=lambda text, error: notes.append(text) if error else None)
print(f"removed={len(removed)}", flush=True)
for note in notes:
    print("NOTE", note.strip(), flush=True)
"""
#: How long the clean-ups that meet may take in all, from their start: idle, they end in well under a second.
_AT_ONCE_DEADLINE = 45.0


def _sweep_at_once(processes: int) -> list[str]:
    """Run ``processes`` gates' clean-ups over this test's temp root at the same moment; what each printed.

    Skipped, with the reason, when one reached the start late or never: they did not meet, and a pass would prove
    nothing. Every process is ended before this returns, whatever happened."""
    start = time.time() + 3.0  # all started and imported before it, on a machine that is not overloaded
    deadline = time.monotonic() + 3.0 + _AT_ONCE_DEADLINE
    argv = [sys.executable, "-c", _SWEEPER, str(ROOT / "tools"), str(start)]
    piped: dict[str, Any] = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT, "text": True}
    procs: list[subprocess.Popen[str]] = []
    outs: dict[int, str] = {}
    try:
        for _ in range(processes):
            procs.append(subprocess.Popen(argv, **piped))  # noqa: S603
        for n, proc in enumerate(procs):
            outs[n] = proc.communicate(timeout=max(0.0, deadline - time.monotonic()))[0]
    except subprocess.TimeoutExpired:
        pass
    finally:
        for n, proc in enumerate(procs):
            if proc.poll() is None:
                proc.kill()
            if n not in outs:
                outs[n] = proc.communicate()[0] or ""
    said = [outs[n] for n in range(len(procs))]
    lates = [re.search(r"^late=(-?[\d.]+)$", out, re.MULTILINE) for out in said]
    missed = [
        f"{n}: {'never' if m is None else m[1] + 's late'}" for n, m in enumerate(lates) if m is None or float(m[1]) > 0
    ]
    if missed:
        pytest.skip(f"the clean-ups did not meet: {', '.join(missed)} reaching the start (an overloaded machine)")
    assert all(proc.returncode == 0 for proc in procs), f"not all ended in {_AT_ONCE_DEADLINE:.0f}s, or well: {said}"
    return said


def _read_only_kept(count: int, *, renamed: bool) -> list[Path]:
    """Old kept folders whose base temps hold read-only files, as git's objects are; renamed, as a removal cut short
    leaves one."""
    folders = []
    for _ in range(count):
        kept = _kept()
        for i in range(40):
            (kept / "t" / f"object{i}").write_text("x", encoding="utf-8")
            (kept / "t" / f"object{i}").chmod(stat.S_IREAD)
        if renamed:
            kept = kept.rename(kept.with_name(kept.name + check.GONE_SUFFIX))
        _date(kept, check.KEPT_DAYS + 1)
        folders.append(kept)
    return folders


@pytest.mark.parametrize(
    ("old", "renamed", "gates"),
    [(0, 1, 2), (20, 0, 3), (10, 10, 3)],
    ids=["two gates, one renamed folder", "three gates, twenty old folders", "three gates, ten of twenty renamed"],
)
def test_gates_cleaning_up_at_once_remove_each_folder_once_and_say_nothing(
    _own_temp_root: Path, old: int, renamed: int, gates: int
) -> None:
    """Gates' clean-ups meet over the same folders. On Windows a second delete of a file is refused while the first
    is pending, a rename while another looks, and a folder or lock file whose delete is pending to everyone: each
    folder is removed by one of them, which holds its lock while it does and alone counts it, and none has anything
    to say."""
    folders = _read_only_kept(old, renamed=False) + _read_only_kept(renamed, renamed=True)
    outs = _sweep_at_once(gates)
    # each message starts with what failed: a report that keeps only its first line still says which, and why
    notes = [line for out in outs for line in out.splitlines() if line.startswith("NOTE")]
    assert not notes, f"notes: {notes}; all said: {outs}"
    left = [folder.name for folder in folders if os.path.lexists(folder)]
    assert not left, f"left: {left}; all said: {outs}"
    assert list(_own_temp_root.iterdir()) == [], f"in the root: {sorted(os.listdir(_own_temp_root))}; all said: {outs}"
    counts = [int(m[1]) for out in outs for m in [re.search(r"^removed=(\d+)$", out, re.MULTILINE)] if m]
    assert len(counts) == gates and sum(counts) == len(folders), f"counts: {counts} of {len(folders)}; all said: {outs}"


@pytest.mark.parametrize("when", ["before the handler looks", "between the look and the retry"])
def test_a_file_gone_when_the_handler_looks_or_retries_is_no_note(
    tmp_path: Path, monkeypatch, capsys, when: str
) -> None:
    """The handler's own catches, with a stand-in: a file removed by something else after its delete was refused.
    Two gates' clean-ups never meet in one folder now (the test above); these remain for anything else that does."""
    folder = tmp_path / "check-tests-abcdefgh"
    folder.mkdir()
    other = folder / "removed-by-the-other.txt"
    if when == "between the look and the retry":
        other.write_text("x", encoding="utf-8")
        real = os.chmod

        def chmod_then_the_other_removes_it(path, mode, **kwargs):
            real(path, mode, **kwargs)
            os.unlink(path)

        monkeypatch.setattr(check.os, "chmod", chmod_then_the_other_removes_it)
    monkeypatch.setattr(check.shutil, "rmtree", _rmtree_meeting(other))
    check.drop_own_temp(folder, keep=False)
    assert "could not remove" not in capsys.readouterr().err


def test_a_fault_in_the_clean_up_is_a_note_after_the_command_never_a_traceback(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A fault that is not an ``OSError`` would end the thread with a traceback printed among the command's
    output; it is a note, after it, and the stage's verdict is its command's."""
    _kept()
    uncaught: list = []
    monkeypatch.setattr(threading, "excepthook", uncaught.append)

    def faulty(folder, now):
        raise ValueError("a fault no one foresaw")

    monkeypatch.setattr(check, "_why_it_stays", faulty)
    monkeypatch.setattr(check.subprocess, "run", _recording([]))
    assert check.run_stage(_tests_stage(), tmp_path)[0] is True
    _until_the_sweep_ends()
    err = capsys.readouterr().err
    assert uncaught == [] and "a fault no one foresaw" in err and "Traceback" not in err, err


def test_the_clean_up_thread_never_keeps_the_gate_running(monkeypatch, _own_temp_root: Path) -> None:
    """A clean-up still going when the gate ends stops with it: a later run finishes what it renamed."""
    _kept()
    release = threading.Event()
    real = check._remove_tree

    def slow(folder: Path, **kwargs):
        if folder.name.endswith(check.GONE_SUFFIX):
            release.wait(30)
        return real(folder, **kwargs)

    monkeypatch.setattr(check, "_remove_tree", slow)
    monkeypatch.setattr(check, "SWEEP_WAIT", 0.01)
    own = check.make_own_temp("tests")
    try:
        finish = check.sweep_in_background("tests", own)
        worker = _sweep_thread()
        assert worker is not None and worker.daemon
        finish()
    finally:
        release.set()
        _until_the_sweep_ends()
        check.drop_own_temp(own, keep=False)


def test_a_renamed_folder_holding_what_no_run_leaves_stays(_own_temp_root: Path) -> None:
    """A renamed folder is removed whatever its date; what it holds is then the last check on it."""
    renamed = _own_temp_root / ("check-tests-abcdefgh" + check.GONE_SUFFIX)
    (renamed / "t").mkdir(parents=True)
    (renamed / "notes.txt").write_text("a person's", encoding="utf-8")
    assert check.sweep_kept("tests") == [] and (renamed / "notes.txt").is_file()


@LINK_KINDS
def test_a_kept_folder_whose_base_temp_is_a_link_stays(tmp_path: Path, _own_temp_root: Path, kind: str) -> None:
    """A run leaves its base temp as a folder; one that is a link, of either kind, was not left by a run."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "precious.txt").write_text("not the gate's", encoding="utf-8")
    kept = _kept()
    shutil.rmtree(kept / "t")
    _link_folder(kept / "t", outside, kind)
    _date(kept, check.KEPT_DAYS + 1)
    assert check.sweep_kept("tests") == [] and kept.is_dir() and os.path.lexists(kept / "t")
    assert (outside / "precious.txt").is_file()


@LINK_KINDS
def test_a_link_beside_the_spared_lock_file_is_removed_and_what_it_leads_to_stays(tmp_path: Path, kind: str) -> None:
    """The removal that spares the lock file takes each other name in turn: a link of either kind is removed as a
    link, never handed to rmtree as a folder (which refuses one), and what it leads to stays."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "precious.txt").write_text("not the gate's", encoding="utf-8")
    folder = tmp_path / "check-tests-abcdefgh"
    (folder / "t").mkdir(parents=True)
    (folder / check.LOCK_NAME).write_bytes(b"")
    _link_folder(folder / "via", outside, kind)
    assert check._remove_tree(folder, spare=check.LOCK_NAME) is None
    assert not os.path.lexists(folder / "via") and not (folder / "t").exists()
    assert (outside / "precious.txt").read_text(encoding="utf-8") == "not the gate's"


def test_a_read_only_file_beside_the_spared_lock_file_is_made_writable_and_removed(tmp_path: Path, capsys) -> None:
    """Windows will not delete a read-only file: one beside the lock file the removal spares, a run's own report
    left read-only, is made writable and removed like one deeper down, and the removal is no note."""
    folder = tmp_path / "check-tests-abcdefgh"
    (folder / "t").mkdir(parents=True)
    (folder / check.LOCK_NAME).write_bytes(b"")
    report = folder / check.RESULT_NAME
    report.write_text("<testsuites/>", encoding="utf-8")
    report.chmod(stat.S_IREAD)
    try:
        assert check._remove_tree(folder, spare=check.LOCK_NAME) is None
        assert not report.exists() and (folder / check.LOCK_NAME).is_file()
        assert capsys.readouterr().err == ""
    finally:
        if report.exists():
            report.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_a_path_that_cannot_be_looked_at_is_taken_for_a_link() -> None:
    """Never changed through: a path whose look fails is treated as a link, the safe way to be wrong; the control,
    a plain file, is not one."""
    missing = Path(check.__file__).with_name("no-such-file-here")
    assert check._is_link(missing) is True
    assert check._is_link(check.__file__) is False


def _rmtree_meeting(path: Path):
    """A stand-in for shutil.rmtree whose delete of ``path`` is refused, as Windows refuses a read-only file."""

    def rmtree(folder, **kwargs):
        error = PermissionError(13, "Access is denied", str(path))
        handler = kwargs.get("onexc") or kwargs["onerror"]
        handler(os.unlink, str(path), error if "onexc" in kwargs else (PermissionError, error, None))

    return rmtree


def test_a_read_only_file_with_a_hard_link_outside_the_folder_is_not_changed_and_is_a_note(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A hard link shares its file's mode: clearing the read-only bit through one inside the folder would clear it
    on the link outside too."""
    outside = tmp_path / "outside.txt"
    outside.write_text("not the gate's", encoding="utf-8")
    folder = tmp_path / "check-tests-abcdefgh"
    folder.mkdir()
    inside = folder / "linked.txt"
    os.link(outside, inside)
    outside.chmod(stat.S_IREAD)
    before = os.stat(outside).st_mode
    monkeypatch.setattr(check.shutil, "rmtree", _rmtree_meeting(inside))
    try:
        check.drop_own_temp(folder, keep=False)
        assert os.stat(outside).st_mode == before
        err = capsys.readouterr().err
        assert f"could not remove {folder}" in err and "hard link" in err, err
    finally:
        outside.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_a_hard_link_outside_reached_through_a_junction_in_the_folder_is_still_outside(tmp_path: Path, capsys) -> None:
    """The count of a file's names never follows a link to a folder: through a junction in the kept folder, the name
    outside would be counted as inside, and the clean-up would clear the read-only bit it shares with the file outside.
    A junction, as a look that does not follow links reports it as a folder on Windows; a symbolic link elsewhere."""
    away = tmp_path / "away"
    away.mkdir()
    outside = away / "outside.txt"
    outside.write_text("not the gate's", encoding="utf-8")
    folder = tmp_path / "check-tests-abcdefgh"
    (folder / "t").mkdir(parents=True)
    os.link(outside, folder / "t" / "hard.txt")
    if sys.platform == "win32":
        import _winapi  # Windows only: the junction, not the symbolic link _link_folder tries first

        _winapi.CreateJunction(str(away), str(folder / "t" / "via"))
    else:
        (folder / "t" / "via").symlink_to(away, target_is_directory=True)
    outside.chmod(stat.S_IREAD)
    before = os.stat(outside).st_mode
    try:
        check.drop_own_temp(folder, keep=False)
        assert os.stat(outside).st_mode == before
        assert outside.read_text(encoding="utf-8") == "not the gate's"
        if sys.platform == "win32":  # on POSIX a read-only file is deleted without its mode changed: nothing stays
            err = capsys.readouterr().err
            assert f"could not remove {folder}" in err and "hard link" in err, err
            assert (folder / "t" / "hard.txt").is_file()
    finally:
        outside.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_a_read_only_file_whose_hard_links_are_all_in_the_folder_is_removed(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The control, and git's case: a clone made from a repository beside it links their read-only objects."""
    folder = tmp_path / "check-tests-abcdefgh"
    (folder / "a").mkdir(parents=True)
    first, second = folder / "a" / "object", folder / "clone-object"
    first.write_text("x", encoding="utf-8")
    os.link(first, second)
    first.chmod(stat.S_IREAD)
    monkeypatch.setattr(check.shutil, "rmtree", _rmtree_meeting(first))
    check.drop_own_temp(folder, keep=False)
    assert not first.exists() and second.is_file()  # the stand-in removes one; the real rmtree removes the rest
    assert "could not remove" not in capsys.readouterr().err


def test_a_file_with_a_hard_link_outside_is_left_and_the_rest_of_the_folder_goes(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The file left is named once; everything else in the folder is removed. On Windows the file stays, read-only;
    on POSIX a read-only file is deleted without its mode changed, so nothing stays."""
    outside = tmp_path / "outside.txt"
    outside.write_text("not the gate's", encoding="utf-8")
    folder = tmp_path / "check-tests-abcdefgh"
    (folder / "t" / "repo").mkdir(parents=True)
    linked = folder / "t" / "repo" / "linked-object"
    os.link(outside, linked)
    outside.chmod(stat.S_IREAD)
    others = [folder / "t" / f"other{i}.txt" for i in range(5)] + [folder / check.RESULT_NAME]
    for other in others:
        other.write_text("x", encoding="utf-8")
    before = os.stat(outside).st_mode
    try:
        check.drop_own_temp(folder, keep=False)
        assert os.stat(outside).st_mode == before
        assert not any(other.exists() for other in others)
        err = capsys.readouterr().err
        if sys.platform == "win32":
            assert linked.is_file() and err.count("hard link outside") == 1, err
            assert "left 1 read-only file(s)" in err and str(linked) in err, err
        else:
            assert not folder.exists() and err == "", err
    finally:
        outside.chmod(stat.S_IREAD | stat.S_IWRITE)
        if linked.exists():
            linked.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_a_folder_s_own_link_count_is_never_taken_for_a_hard_link(tmp_path: Path, monkeypatch, capsys) -> None:
    """On POSIX a folder's link count is two and more (``.`` and each subfolder's ``..``): a folder the handler is
    handed is made writable and removed, never left as a file with a link outside."""
    folder = tmp_path / "check-tests-abcdefgh"
    sub = folder / "sub"
    sub.mkdir(parents=True)
    real = os.lstat

    def lstat(path, *args, **kwargs):
        st = real(path, *args, **kwargs)
        if Path(path) == sub:
            return SimpleNamespace(st_mode=st.st_mode, st_nlink=3, st_dev=st.st_dev, st_ino=st.st_ino)
        return st

    def rmtree(path, **kwargs):  # rmtree meets the subfolder's removal refused once, as a folder without write
        error = PermissionError(13, "Access is denied", str(sub))
        handler = kwargs.get("onexc") or kwargs["onerror"]
        handler(os.rmdir, str(sub), error if "onexc" in kwargs else (PermissionError, error, None))

    monkeypatch.setattr(check.os, "lstat", lstat)
    monkeypatch.setattr(check.shutil, "rmtree", rmtree)
    check.drop_own_temp(folder, keep=False)
    assert not sub.exists() and "hard link" not in capsys.readouterr().err


# ---- the verdict names the tree it was measured on (#419)
OID = "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"
CLEAN = f"# branch.oid {OID}\n# branch.head main\n"
ONE_CHANGED = CLEAN + "1 .M N... 100644 100644 100644 a b one.py\n"


def _git_says(
    status: str | None = CLEAN,
    changed: tuple[str, ...] = (),
    code: int = 0,
    raises: BaseException | None = None,
    fail: str = "status",
    calls: list | None = None,
):
    """A stand-in for subprocess.run: git's status, and its list of changed paths; ``fail`` names which one fails."""

    def run(argv, **kwargs):
        if calls is not None:
            calls.append((tuple(argv), kwargs))
        failing = argv[1] == fail
        if failing and raises is not None:
            raise raises
        out = status if argv[1] == "status" else "".join(name + chr(0) for name in changed)
        if argv[1] == "ls-files" and "encoding" not in kwargs:  # asked for bytes: a name's own bytes
            out = out.encode("utf-8", "surrogatepass")
        return SimpleNamespace(returncode=code if failing else 0, stdout=out, stderr="fatal: it broke\nmore\n")

    return run


def _checkout(tmp_path: Path) -> Path:
    (tmp_path / ".git").mkdir()
    return tmp_path


def _label(tree: check.Tree | None) -> str | None:
    return None if tree is None else tree.label


def test_a_folder_that_is_no_checkout_has_no_tree_and_git_is_not_asked(tmp_path: Path) -> None:
    assert check.tree_state(tmp_path, run=lambda *a, **k: pytest.fail("git was run")) is None


def test_a_clean_checkout_is_named_by_its_commit_and_only_status_is_asked(tmp_path: Path) -> None:
    calls: list = []
    assert _label(check.tree_state(_checkout(tmp_path), run=_git_says(calls=calls))) == "1a2b3c4 (clean)"
    assert [argv[:2] for argv, _ in calls] == [("git", "status")]
    kwargs = calls[0][1]
    assert kwargs["cwd"] == tmp_path and kwargs["timeout"] == check.GIT_TIMEOUT and kwargs["check"] is False
    # never the machine's encoding: a name it cannot decode would raise and end the gate (the review of #424)
    assert kwargs["encoding"] == "utf-8" and kwargs["errors"] == "replace" and "text" not in kwargs


def test_the_status_asked_for_ignores_settings_that_hide_paths(tmp_path: Path) -> None:
    """``status.showUntrackedFiles=no`` and a submodule's ``ignore`` would report a tree the stages do not read."""
    calls: list = []
    check.tree_state(_checkout(tmp_path), run=_git_says(calls=calls))
    argv = calls[0][0]
    assert "--porcelain=v2" in argv and "--branch" in argv
    assert "--untracked-files=all" in argv and "--ignore-submodules=none" in argv


@pytest.mark.parametrize(
    ("entries", "words"),
    [
        ("1 .M N... 100644 100644 100644 a b one.py\n", "dirty: 1 path"),
        ("1 .M N... 100644 100644 100644 a b one.py\n? new.md\n", "dirty: 2 paths"),
        ("u UU N... 1 1 1 1 a b c both.py\n2 R. N... 1 1 1 a b R100 new\told\n? x\n", "dirty: 3 paths"),
    ],
)
def test_a_changed_or_untracked_path_makes_the_tree_dirty_and_is_counted(
    tmp_path: Path, entries: str, words: str
) -> None:
    tree = check.tree_state(_checkout(tmp_path), run=_git_says(CLEAN + entries))
    assert _label(tree) == f"1a2b3c4 ({words})"


def test_a_checkout_with_no_commit_yet_says_so(tmp_path: Path) -> None:
    said = "# branch.oid (initial)\n# branch.head main\n? framework.toml\n"
    assert _label(check.tree_state(_checkout(tmp_path), run=_git_says(said))) == "no commit yet (dirty: 1 path)"


@pytest.mark.parametrize("fail", ["status", "ls-files"])
@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ({"raises": FileNotFoundError(2, "no git")}, "git is not installed"),
        ({"raises": subprocess.TimeoutExpired("git", 30)}, f"git did not answer in {check.GIT_TIMEOUT} seconds"),
        ({"raises": PermissionError(13, "denied")}, "git could not be run (PermissionError)"),
        ({"code": 128}, "git {fail} exited 128: fatal: it broke"),
    ],
)
def test_git_failing_to_answer_either_question_is_an_unknown_tree_with_its_reason_never_a_clean_one(
    tmp_path: Path, answer: dict, reason: str, fail: str
) -> None:
    """Three outcomes: no checkout (``None``), a tree, and "could not tell", which is neither of the others."""
    tree = check.tree_state(_checkout(tmp_path), run=_git_says(ONE_CHANGED, ("one.py",), fail=fail, **answer))
    assert _label(tree) == f"an unknown tree ({reason.format(fail=fail)})"


@pytest.mark.parametrize("status", ["", "# branch.head main\n? x\n", "# branch.oid not-a-hash\n", None])
def test_a_status_that_names_no_commit_is_an_unknown_tree(tmp_path: Path, status: str | None) -> None:
    tree = check.tree_state(_checkout(tmp_path), run=_git_says(status))
    assert _label(tree) == "an unknown tree (git status named no commit)"


def test_a_second_edit_to_a_file_that_was_already_dirty_is_another_tree_with_the_same_label(tmp_path: Path) -> None:
    """The count and the commit do not move, so the label cannot show it (the automated review of #422)."""
    root = _checkout(tmp_path)
    (root / "one.py").write_text("a\n", encoding="utf-8")
    run = _git_says(ONE_CHANGED, ("one.py",))
    before = check.tree_state(root, run=run)
    assert before == check.tree_state(root, run=run)  # nothing moved: the same tree
    (root / "one.py").write_text("a longer second edit\n", encoding="utf-8")
    after = check.tree_state(root, run=run)
    assert before is not None and after is not None
    assert after.label == before.label == "1a2b3c4 (dirty: 1 path)" and after != before


def test_one_untracked_file_swapped_for_another_is_another_tree(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    for name in ("a.py", "b.py"):
        (root / name).write_text("x\n", encoding="utf-8")
    before = check.tree_state(root, run=_git_says(CLEAN + "? a.py\n", ("a.py",)))
    after = check.tree_state(root, run=_git_says(CLEAN + "? b.py\n", ("b.py",)))
    assert before is not None and after is not None and after.label == before.label and after != before


def test_a_changed_path_that_is_gone_or_cannot_be_named_is_compared_as_that_not_a_crash(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    gone = check.tree_state(root, run=_git_says(ONE_CHANGED, ("one.py", "bad" + chr(0xD800) + ".py")))
    assert _label(gone) == "1a2b3c4 (dirty: 1 path)"
    (root / "one.py").write_text("back\n", encoding="utf-8")
    assert gone != check.tree_state(root, run=_git_says(ONE_CHANGED, ("one.py", "bad" + chr(0xD800) + ".py")))


def _real_git(root: Path, *args: str) -> None:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


def test_a_real_checkout_answers_in_the_form_the_verdict_prints(tmp_path: Path) -> None:
    """Real git, so the form of its answers is not only the form this file's stand-ins give them."""
    _real_git(tmp_path, "init", "-q", ".")
    assert _label(check.tree_state(tmp_path)) == "no commit yet (clean)"
    (tmp_path / "a file.txt").write_text("x\n", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_text("x\n", encoding="utf-8")
    before = check.tree_state(tmp_path)
    assert _label(before) == "no commit yet (dirty: 2 paths)"  # each file in an untracked folder, not the folder
    (tmp_path / "sub" / "b.txt").write_text("another, longer\n", encoding="utf-8")
    after = check.tree_state(tmp_path)
    assert _label(after) == _label(before) and after != before


def test_a_second_edit_inside_an_already_dirty_submodule_is_another_tree(tmp_path: Path) -> None:
    """#470: the submodule's status line and git's file list are the same after a second edit inside it, so the
    print folds in the submodule's own status and its files' size and mtime."""
    inner, outer = tmp_path / "inner", tmp_path / "outer"
    for repo in (inner, outer):
        repo.mkdir()
        _real_git(repo, "init", "-q", ".")
        _real_git(repo, "config", "user.name", "t")
        _real_git(repo, "config", "user.email", "t@example.org")
    (inner / "f.txt").write_text("one\n", encoding="utf-8")
    _real_git(inner, "add", "f.txt")
    _real_git(inner, "commit", "-q", "-m", "one")
    _real_git(outer, "-c", "protocol.file.allow=always", "submodule", "add", "-q", inner.as_posix(), "sub")
    _real_git(outer, "commit", "-q", "-m", "the submodule")
    assert _label(check.tree_state(outer)).endswith("(clean)")
    (outer / "sub" / "f.txt").write_text("two\n", encoding="utf-8")
    first = check.tree_state(outer)
    assert _label(first).endswith("(dirty: 1 path)")
    (outer / "sub" / "f.txt").write_text("three, and longer\n", encoding="utf-8")
    second = check.tree_state(outer)
    assert _label(second) == _label(first) and second != first
    (outer / "sub" / "new.txt").write_text("x\n", encoding="utf-8")  # untracked inside it: the line is S.MU now
    third = check.tree_state(outer)
    (outer / "sub" / "new.txt").write_text("x, longer\n", encoding="utf-8")
    assert check.tree_state(outer) != third
    assert check.tree_state(outer) == check.tree_state(outer)  # nothing moved: the same tree


def test_a_submodule_whose_name_git_would_quote_is_read_and_its_second_edit_seen(tmp_path: Path) -> None:
    """#470's review: without -z git C-quotes a name outside ASCII (``"s\\303\\274b"``), and the quoted text is no
    folder, so the tree was unknown, for the wrong reason, where the old code labelled it."""
    name = "s" + chr(0xFC) + "b"
    inner, outer = tmp_path / "inner", tmp_path / "outer"
    for repo in (inner, outer):
        repo.mkdir()
        _real_git(repo, "init", "-q", ".")
        _real_git(repo, "config", "user.name", "t")
        _real_git(repo, "config", "user.email", "t@example.org")
    (inner / "f.txt").write_text("one\n", encoding="utf-8")
    _real_git(inner, "add", "f.txt")
    _real_git(inner, "commit", "-q", "-m", "one")
    _real_git(outer, "-c", "protocol.file.allow=always", "submodule", "add", "-q", inner.as_posix(), name)
    _real_git(outer, "commit", "-q", "-m", "the submodule")
    (outer / name / "f.txt").write_text("two\n", encoding="utf-8")
    first = check.tree_state(outer)
    assert _label(first).endswith("(dirty: 1 path)")
    (outer / name / "f.txt").write_text("three, and longer\n", encoding="utf-8")
    second = check.tree_state(outer)
    assert _label(second) == _label(first) and second != first


def test_a_second_edit_inside_a_nested_submodule_is_another_tree(tmp_path: Path) -> None:
    """#470's second review: the fold recurses, so an edit two submodules down, under paths with a space, is seen
    each time. Without the recursion the outer print holds only the middle one's status, which says the same."""
    deep, mid, outer = tmp_path / "deep", tmp_path / "mid", tmp_path / "outer"
    for repo in (deep, mid, outer):
        repo.mkdir()
        _real_git(repo, "init", "-q", ".")
        _real_git(repo, "config", "user.name", "t")
        _real_git(repo, "config", "user.email", "t@example.org")
    (deep / "f.txt").write_text("one\n", encoding="utf-8")
    _real_git(deep, "add", "f.txt")
    _real_git(deep, "commit", "-q", "-m", "one")
    _real_git(mid, "-c", "protocol.file.allow=always", "submodule", "add", "-q", deep.as_posix(), "deep dir")
    _real_git(mid, "commit", "-q", "-m", "the deep one")
    _real_git(outer, "-c", "protocol.file.allow=always", "submodule", "add", "-q", mid.as_posix(), "mid sub")
    _real_git(outer, "-c", "protocol.file.allow=always", "submodule", "update", "-q", "--init", "--recursive")
    _real_git(outer, "commit", "-q", "-m", "the middle one")
    assert _label(check.tree_state(outer)).endswith("(clean)")
    edited = outer / "mid sub" / "deep dir" / "f.txt"
    edited.write_text("two\n", encoding="utf-8")
    first = check.tree_state(outer)
    assert _label(first).endswith("(dirty: 1 path)")
    edited.write_text("three, and longer\n", encoding="utf-8")
    second = check.tree_state(outer)
    assert _label(second) == _label(first) and second != first


def test_a_submodule_folder_that_is_not_there_is_named_not_taken_for_a_missing_git(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    status = CLEAN + "1 .M S.M. 160000 160000 160000 a a gone\n"
    records = "1 .M S.M. 160000 160000 160000 a a gone\0"

    def run(argv, **kwargs):
        if kwargs["cwd"] != root:
            return subprocess.run(argv, **kwargs)  # the real thing: the folder is not there
        out = (records if "-z" in argv else status) if argv[1] == "status" else ""
        if "encoding" not in kwargs:  # asked for bytes
            out = out.encode()
        return SimpleNamespace(returncode=0, stdout=out, stderr="")

    label = _label(check.tree_state(root, run=run))
    assert label.startswith("an unknown tree (") and "gone" in label and "not there" in label, label
    assert "git is not installed" not in label and "could not be run" not in label


@pytest.mark.parametrize("raises", [None, subprocess.TimeoutExpired("git", 30)])
def test_a_dirty_submodule_git_cannot_read_is_an_unknown_tree_never_a_clean_one(tmp_path: Path, raises) -> None:
    root = _checkout(tmp_path)
    status = CLEAN + "1 .M S.M. 160000 160000 160000 a a sub\n"
    outer = _git_says(status)
    (root / "sub").mkdir()  # there: its git is what fails

    def run(argv, **kwargs):
        if kwargs["cwd"] == root / "sub":  # the submodule's own git fails, or does not answer
            if raises is not None:
                raise raises
            return SimpleNamespace(returncode=128, stdout="", stderr="fatal: not a git repository\n")
        if "-z" in argv:  # the NUL-separated status the submodules' names are read from
            return SimpleNamespace(returncode=0, stdout=b"1 .M S.M. 160000 160000 160000 a a sub\0", stderr=b"")
        return outer(argv, **kwargs)

    assert _label(check.tree_state(root, run=run)).startswith("an unknown tree (git ")


def test_a_repository_set_to_hide_untracked_files_is_still_dirty(tmp_path: Path) -> None:
    _real_git(tmp_path, "init", "-q", ".")
    _real_git(tmp_path, "config", "status.showUntrackedFiles", "no")
    (tmp_path / "new_test.py").write_text("x\n", encoding="utf-8")
    assert _label(check.tree_state(tmp_path)) == "no commit yet (dirty: 1 path)"


def test_a_file_name_that_is_not_ascii_is_read_and_compared_on_any_machine(tmp_path: Path) -> None:
    """Real git and a name outside ASCII: the reading does not raise, and an edit to that file is seen."""
    _real_git(tmp_path, "init", "-q", ".")
    name = "caf" + chr(0xE9) + " " + chr(0x4E2D) + ".txt"
    (tmp_path / name).write_text("x\n", encoding="utf-8")
    before = check.tree_state(tmp_path)
    assert _label(before) == "no commit yet (dirty: 1 path)"
    (tmp_path / name).write_text("a longer edit\n", encoding="utf-8")
    assert check.tree_state(tmp_path) != before


def _states(monkeypatch: pytest.MonkeyPatch, *states: check.Tree | None) -> None:
    answers = list(states)
    monkeypatch.setattr(check, "tree_state", lambda root: answers.pop(0))


def test_a_passing_verdict_names_the_tree_it_was_measured_on(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(check.subprocess, "run", _fake_run({}, []))
    monkeypatch.setenv("CI", "1")
    _states(monkeypatch, check.Tree("1a2b3c4 (clean)"), check.Tree("1a2b3c4 (clean)"))
    assert check.main(["--root", str(_repo(tmp_path))]) == 0
    out = capsys.readouterr().out
    assert f"All {len(ALL_NAMES)} stages passed at 1a2b3c4 (clean)   (" in out
    assert "changed during the run" not in out


def test_a_failing_verdict_names_the_tree_too(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(check.subprocess, "run", _fake_run({"docs": 1}, []))
    monkeypatch.setenv("CI", "1")
    tree = check.Tree("1a2b3c4 (dirty: 2 paths)", ("s", ()))
    _states(monkeypatch, tree, tree)
    assert check.main(["--root", str(_repo(tmp_path))]) == 1
    out = capsys.readouterr().out
    assert "FAILED: docs; not run: tests at 1a2b3c4 (dirty: 2 paths)   (" in out
    assert "changed during the run" not in out


def test_a_folder_that_is_no_checkout_gets_the_verdict_it_always_had(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(check.subprocess, "run", _fake_run({}, []))
    monkeypatch.setenv("CI", "1")
    assert check.main(["--root", str(_repo(tmp_path))]) == 0  # the real tree_state: tmp_path has no .git
    assert f"All {len(ALL_NAMES)} stages passed   (" in capsys.readouterr().out


def test_a_tree_git_could_not_name_is_said_in_the_verdict_and_does_not_fail_the_run(
    tmp_path: Path, capsys, monkeypatch
) -> None:
    monkeypatch.setattr(check.subprocess, "run", _fake_run({}, []))
    monkeypatch.setenv("CI", "1")
    unknown = check.Tree("an unknown tree (git is not installed)")
    _states(monkeypatch, unknown, unknown)
    assert check.main(["--root", str(_repo(tmp_path))]) == 0
    assert f"stages passed at {unknown.label}   (" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("1a2b3c4 (clean)", "1a2b3c4 (dirty: 1 path)"),
        ("1a2b3c4 (clean)", "9f8e7d6 (clean)"),
        ("1a2b3c4 (clean)", "an unknown tree (git did not answer in 30 seconds)"),
    ],
)
def test_a_tree_that_changed_during_the_run_is_said_and_the_verdict_names_both(
    tmp_path: Path, capsys, monkeypatch, before: str, after: str
) -> None:
    """Framework ledger 41: a proof run while its inputs were edited is a proof of neither tree."""
    monkeypatch.setattr(check.subprocess, "run", _fake_run({}, []))
    monkeypatch.setenv("CI", "1")
    _states(monkeypatch, check.Tree(before), check.Tree(after))
    assert check.main(["--root", str(_repo(tmp_path))]) == 0
    out = capsys.readouterr().out
    assert f"stages passed at {before}, then {after}   (" in out
    assert "note: the tree changed during the run, so this is the result of neither: run it again" in out


def test_a_tree_whose_contents_changed_under_the_same_label_is_said(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(check.subprocess, "run", _fake_run({}, []))
    monkeypatch.setenv("CI", "1")
    label = "1a2b3c4 (dirty: 1 path)"
    _states(monkeypatch, check.Tree(label, ("s", (("one.py", 2, 1),))), check.Tree(label, ("s", (("one.py", 9, 2),))))
    assert check.main(["--root", str(_repo(tmp_path))]) == 0
    out = capsys.readouterr().out
    assert f"stages passed at {label}   (" in out
    assert "note: the tree changed during the run (the same paths, with other contents), so this is the result" in out


def test_a_checkout_that_appeared_or_went_during_the_run_is_said(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(check.subprocess, "run", _fake_run({}, []))
    monkeypatch.setenv("CI", "1")
    _states(monkeypatch, None, check.Tree("no commit yet (clean)"))
    assert check.main(["--root", str(_repo(tmp_path))]) == 0
    out = capsys.readouterr().out
    assert "stages passed at no checkout, then no commit yet (clean)   (" in out and "changed during the run" in out


def test_list_does_not_ask_which_tree(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(check, "tree_state", lambda root: pytest.fail("asked"))
    assert check.main(["--list", "--root", str(_repo(tmp_path))]) == 0


# -------------------------------------------------------------------------
# issue #464 (fault 7) and issue #461 (finding 1)
@pytest.mark.skipif(sys.platform != "linux", reason="only Linux keeps a file name that is not UTF-8 as its bytes")
def test_a_file_name_that_is_not_utf8_is_read_by_its_bytes_and_an_edit_to_it_is_seen(tmp_path: Path) -> None:
    """Decoded with replacement, the name is another name, ``lstat`` finds nothing, and a second edit goes unseen."""
    _real_git(tmp_path, "init", "-q", ".")
    name = os.fsdecode(b"caf\xe9.txt")
    (tmp_path / name).write_text("x\n", encoding="utf-8")
    before = check.tree_state(tmp_path)
    (tmp_path / name).write_text("another, longer\n", encoding="utf-8")
    after = check.tree_state(tmp_path)
    assert _label(after) == _label(before) == "no commit yet (dirty: 1 path)" and after != before


@pytest.mark.parametrize("depth", ["the root", "a folder below it"])
def test_a_temp_root_inside_a_repository_is_refused_naming_it(tmp_path: Path, monkeypatch, depth: str) -> None:
    """A fixture that runs git without its own ``git init`` would find that repository (#461)."""
    checkout = tmp_path / "checkout"
    (checkout / ".git").mkdir(parents=True)
    inside = checkout if depth == "the root" else checkout / "tmp" / "deeper"
    inside.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv(check.TEMPROOT_ENV, str(inside))
    with pytest.raises(OSError) as refused:
        check.make_own_temp("tests")
    assert str(inside) in str(refused.value) and "repository" in str(refused.value)
    assert sorted(p.name for p in inside.iterdir()) == ([".git"] if depth == "the root" else [])


def test_a_temp_root_linked_into_a_repository_is_refused(tmp_path: Path, monkeypatch) -> None:
    """git runs in the folder the link leads to, so the guard reads where it leads (#467's review)."""
    checkout = tmp_path / "checkout"
    (checkout / ".git").mkdir(parents=True)
    (checkout / "scratch").mkdir()
    alias = tmp_path / "outside" / "alias"
    alias.parent.mkdir()
    try:
        alias.symlink_to(checkout / "scratch", target_is_directory=True)
    except OSError as e:  # Windows without the privilege to make a link
        pytest.skip(f"cannot make a link here: {e}")
    monkeypatch.setenv(check.TEMPROOT_ENV, str(alias))
    with pytest.raises(OSError, match="repository"):
        check.make_own_temp("tests")
    assert list((checkout / "scratch").iterdir()) == []


def test_a_temp_root_linked_out_of_a_repository_is_refused_as_well(tmp_path: Path, monkeypatch) -> None:
    """Its path is inside a checkout, and a tool given that path finds the checkout's .git above it."""
    checkout = tmp_path / "checkout"
    (checkout / ".git").mkdir(parents=True)
    (tmp_path / "outside").mkdir()
    alias = checkout / "alias"
    try:
        alias.symlink_to(tmp_path / "outside", target_is_directory=True)
    except OSError as e:
        pytest.skip(f"cannot make a link here: {e}")
    monkeypatch.setenv(check.TEMPROOT_ENV, str(alias))
    with pytest.raises(OSError, match="repository"):
        check.make_own_temp("tests")


def test_the_systems_temp_inside_a_repository_is_refused_too(tmp_path: Path, monkeypatch) -> None:
    checkout = tmp_path / "checkout"
    (checkout / ".git").mkdir(parents=True)
    (checkout / "temp").mkdir()
    monkeypatch.delenv(check.TEMPROOT_ENV, raising=False)
    monkeypatch.setattr(check.tempfile, "gettempdir", lambda: str(checkout / "temp"))
    with pytest.raises(OSError, match="repository"):
        check.make_own_temp("tests")
