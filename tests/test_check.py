"""
Framework: tests for tools/check.py (the check runner: every check CI runs, in one command, in CI's order).
Package: tests/test_check

The stage list follows the modules of framework.toml; every stage runs even after one fails; a stage that cannot be
started
is a failed stage, not a traceback; and ``--list`` is the oracle the CI parity test reads.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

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
    """Every test here makes its stage folders under a root of its own, so none is left in the machine's temp."""
    own = tmp_path_factory.mktemp("temproot")
    monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", str(own))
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
