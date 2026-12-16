"""
Framework: tests for tools/doctor.py (is this machine ready to work in the repository: git, uv, the forge's CLI, the
hooks, the enabled harnesses' CLIs and each module's own checks, one PASS, WARN or FAIL line each).
Package: tests/test_doctor

No test runs a real tool: every command goes through a fake probe that answers from a table, and the hooks' state is
handed in, so the answers do not depend on what this machine has installed.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import doctor  # noqa: E402
import framework_config as fc  # noqa: E402
from pins import proven  # noqa: E402

# Every input of these tests is a managed file and they read nothing a repository wrote: where the lock says
# those files are the release's, the release has run them (Docs/standards/testing.md).
pytestmark = proven("tests/test_doctor.py")

FRAMEWORK = """[framework]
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

[harnesses]
enabled = [{names}]

[checks]
handoff_max_lines = 150
{extra}"""

PYPROJECT = '[project]\nname = "x"\nversion = "0.1.0"\n\n[tool.uv]\nrequired-version = ">=0.12.22"\n'

#: What a ready machine answers, by the command's first words.
READY = {
    "git --version": (0, "git version 2.56.1.windows.2"),
    "uv --version": (0, "uv 0.13.9 (6b2d39dcc 2026-11-17 x86_64-pc-windows-msvc)"),
    "git remote get-url origin": (0, "https://github.com/acme/widgets.git"),
    "gh auth status --hostname github.com": (0, "github.com\n  Logged in to github.com account ada"),
    "claude --version": (0, "2.1.300 (Claude Code)"),
    "copilot --version": (0, "1.0.90"),
}


class Probe:
    """Answers each command from ``answers`` (a missing key: the program is not installed); records the calls."""

    def __init__(self) -> None:
        self.answers: dict[str, tuple[int, str] | None] = dict(READY)
        self.calls: list[tuple[str, Path]] = []

    def set(self, command: str, answer: tuple[int, str] | None) -> Probe:
        self.answers[command] = answer
        return self

    def __call__(self, argv: list[str], cwd: Path) -> doctor.Answer | None:
        text = " ".join(argv)
        self.calls.append((text, cwd))
        answer = self.answers.get(text)
        return None if answer is None else doctor.Answer(*answer)


def _root(tmp_path: Path, names: str = '"claude", "copilot"', extra: str = "", pyproject: str = PYPROJECT) -> Path:
    (tmp_path / "framework.toml").write_text(FRAMEWORK.format(names=names, extra=extra), encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    return tmp_path


def _lines(root: Path, probe: Probe | None = None, hooks: str = "installed") -> list[doctor.Line]:
    return doctor.diagnose(root, probe or Probe(), hooks_status=lambda _root: hooks)


def _by_name(lines: list[doctor.Line]) -> dict[str, doctor.Line]:
    return {line.name: line for line in lines}


# ---- a ready machine
def test_a_ready_machine_is_one_pass_line_per_check_in_order(tmp_path: Path) -> None:
    lines = _lines(_root(tmp_path))
    assert [line.name for line in lines] == ["git", "uv", "forge", "hooks", "harness claude", "harness copilot"]
    assert {line.level for line in lines} == {"PASS"}
    found = _by_name(lines)
    assert found["git"].detail == "git 2.56.1"
    assert "0.13.9" in found["uv"].detail and "0.12.22" in found["uv"].detail
    assert "github.com" in found["forge"].detail


def test_each_line_prints_its_level_its_name_and_its_detail() -> None:
    assert str(doctor.Line("WARN", "forge", "gh is not on the path")) == "WARN  forge: gh is not on the path"


def test_main_prints_every_line_and_a_count_and_exits_0_without_a_fail(tmp_path: Path) -> None:
    out = io.StringIO()
    code = doctor.main(["--root", str(_root(tmp_path))], probe=Probe(), hooks_status=lambda _r: "installed", out=out)
    text = out.getvalue().splitlines()
    assert code == 0
    assert text[0].startswith("PASS  git: ") and text[-1] == "doctor: 6 PASS, 0 WARN, 0 FAIL"


def _main(root: Path, probe: Probe) -> tuple[int, list[str]]:
    out = io.StringIO()
    code = doctor.main(["--root", str(root)], probe=probe, hooks_status=lambda _r: "installed", out=out)
    return code, out.getvalue().splitlines()


def test_main_exits_1_on_a_fail_and_0_on_a_warn_alone(tmp_path: Path) -> None:
    root = _root(tmp_path)
    code, lines = _main(root, Probe().set("gh auth status --hostname github.com", None))
    assert code == 0 and lines[-1] == "doctor: 5 PASS, 1 WARN, 0 FAIL"
    code, lines = _main(root, Probe().set("git --version", None))
    assert code == 1 and lines[-1] == "doctor: 5 PASS, 0 WARN, 1 FAIL"


# ---- git
def test_git_missing_or_failing_is_a_fail_and_a_version_it_cannot_read_is_a_warn(tmp_path: Path) -> None:
    root = _root(tmp_path)
    missing = _by_name(_lines(root, Probe().set("git --version", None)))["git"]
    assert missing.level == "FAIL" and "not on the path" in missing.detail
    failing = _by_name(_lines(root, Probe().set("git --version", (1, "boom"))))["git"]
    assert failing.level == "FAIL" and "boom" in failing.detail
    odd = _by_name(_lines(root, Probe().set("git --version", (0, "something else"))))["git"]
    assert odd.level == "WARN" and "something else" in odd.detail


# ---- uv and the template's floor
@pytest.mark.parametrize(
    ("answer", "level"),
    [
        ((0, "uv 0.12.22"), "PASS"),  # at the floor
        ((0, "uv 0.13.0 (abc 2026-11-01)"), "PASS"),
        ((0, "uv 0.12.21"), "FAIL"),  # one below
        ((0, "uv 0.9.30"), "FAIL"),  # compared as numbers, not text
        ((0, "uv nonsense"), "WARN"),
        ((2, "error"), "FAIL"),
        (None, "FAIL"),
    ],
)
def test_uv_is_held_to_the_floor_pyproject_names(tmp_path: Path, answer, level: str) -> None:
    line = _by_name(_lines(_root(tmp_path), Probe().set("uv --version", answer)))["uv"]
    assert line.level == level, line
    if level == "FAIL" and answer and answer[0] == 0:
        assert "0.12.22" in line.detail and "uv self update" in line.detail


@pytest.mark.parametrize(
    "pyproject", ["", '[project]\nname = "x"\n', '[tool.uv]\nrequired-version = "~=0.12"\n', "not = = toml"]
)
def test_a_floor_that_cannot_be_read_is_a_warn_naming_the_version_found(tmp_path: Path, pyproject: str) -> None:
    line = _by_name(_lines(_root(tmp_path, pyproject=pyproject)))["uv"]
    assert line.level == "WARN" and "0.13.9" in line.detail and "pyproject.toml" in line.detail


# ---- the forge's CLI, signed in to the repository's host
@pytest.mark.parametrize(
    ("url", "host"),
    [
        ("https://github.com/acme/widgets.git", "github.com"),
        ("https://ada@github.example.org/acme/widgets", "github.example.org"),
        ("git@github.com:acme/widgets.git", "github.com"),
        ("ssh://git@ghe.example.org:2222/acme/widgets.git", "ghe.example.org"),
    ],
)
def test_the_host_is_read_from_the_origin_remote(url: str, host: str) -> None:
    assert doctor.remote_host(url) == host


@pytest.mark.parametrize("url", ["/srv/git/widgets.git", "C:/repos/widgets.git", "file:///srv/widgets.git", "../x"])
def test_a_remote_on_a_disk_has_no_host(url: str) -> None:
    assert doctor.remote_host(url) is None


def test_the_sign_in_is_asked_for_the_remote_s_own_host(tmp_path: Path) -> None:
    probe = Probe().set("git remote get-url origin", (0, "git@ghe.example.org:acme/widgets.git"))
    probe.set("gh auth status --hostname ghe.example.org", (0, "Logged in"))
    line = _by_name(_lines(_root(tmp_path), probe))["forge"]
    assert line.level == "PASS" and "ghe.example.org" in line.detail
    assert "gh auth status --hostname ghe.example.org" in [c for c, _ in probe.calls]


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (("gh auth status --hostname github.com", (1, "You are not logged into any GitHub hosts.")), "gh auth login"),
        (("gh auth status --hostname github.com", None), "not on the path"),
        (("git remote get-url origin", (2, "error: No such remote 'origin'")), "no remote named origin"),
        (("git remote get-url origin", (0, "/srv/git/widgets.git")), "not on a forge"),
    ],
)
def test_the_forge_line_is_a_warn_with_what_to_do(tmp_path: Path, change, says: str) -> None:
    line = _by_name(_lines(_root(tmp_path), Probe().set(*change)))["forge"]
    assert line.level == "WARN" and says in line.detail, line


# ---- the hooks
@pytest.mark.parametrize(
    ("state", "level"),
    [
        ("installed", "PASS"),
        ("not-configured", "FAIL"),
        ("missing-files", "FAIL"),
        ("not-executable", "FAIL"),
        ("not-git", "WARN"),
    ],
)
def test_the_hooks_line_follows_the_installer_s_status(tmp_path: Path, state: str, level: str) -> None:
    line = _by_name(_lines(_root(tmp_path), hooks=state))["hooks"]
    assert line.level == level
    if level == "FAIL":
        assert "make hooks" in line.detail


def test_a_pre_push_that_skips_git_lfs_is_told_what_fixes_it_not_make_hooks(tmp_path: Path) -> None:
    # #519's review: make hooks does not restore a pre-push, so "run make hooks" would send the person round in a loop
    line = _by_name(_lines(_root(tmp_path), hooks="lfs-pre-push-missing"))["hooks"]
    assert line.level == "FAIL"
    assert "git lfs pre-push" in line.detail and "restore the template's" in line.detail
    assert "run make hooks" not in line.detail
    missing = _by_name(_lines(_root(tmp_path), hooks="lfs-hooks-missing"))["hooks"]
    assert missing.level == "FAIL" and "make hooks" in missing.detail and "git-lfs" in missing.detail


def test_hooks_that_git_cannot_report_are_a_fail_not_a_traceback(tmp_path: Path) -> None:
    import install_hooks

    def broken(_root: Path) -> str:
        raise install_hooks.HooksError("git config failed: boom")

    lines = doctor.diagnose(_root(tmp_path), Probe(), hooks_status=broken)
    line = _by_name(lines)["hooks"]
    assert line.level == "FAIL" and "boom" in line.detail


# ---- the enabled harnesses' CLIs
def test_the_cli_table_covers_every_harness_the_framework_knows() -> None:
    assert list(doctor.HARNESS_CLIS) == list(fc.HARNESSES)


def test_only_the_enabled_harnesses_are_asked_and_a_missing_cli_is_a_warn(tmp_path: Path) -> None:
    probe = Probe().set("claude --version", None)
    lines = _by_name(_lines(_root(tmp_path, names='"claude"'), probe))
    assert "harness copilot" not in lines
    assert lines["harness claude"].level == "WARN" and "claude" in lines["harness claude"].detail
    assert not any(c.startswith("copilot") for c, _ in probe.calls)


def test_no_enabled_harness_is_no_harness_line(tmp_path: Path) -> None:
    assert not any(line.name.startswith("harness") for line in _lines(_root(tmp_path, names="")))


# ---- each module's own checks, declared as data
def _check(
    name: str = "engine", module: str = "ai-studio", command: str = '["python", "framework/doctor.py"]', extra: str = ""
) -> str:
    return f'\n[[doctor_check]]\nname = "{name}"\nmodule = "{module}"\ncommand = {command}\n{extra}'


def test_a_declared_check_runs_its_command_in_the_root_and_passes_on_exit_0(tmp_path: Path) -> None:
    root = _root(tmp_path, extra=_check())
    probe = Probe().set("python framework/doctor.py", (0, "[ok  ] studio.toml\nAll required checks pass."))
    line = _by_name(_lines(root, probe))["ai-studio: engine"]
    assert line.level == "PASS" and line.detail == "All required checks pass."
    assert ("python framework/doctor.py", root) in probe.calls


def test_a_declared_check_that_fails_is_a_fail_or_the_warn_it_asks_for(tmp_path: Path) -> None:
    root = _root(tmp_path, extra=_check() + _check("art", extra='level = "warn"\n'))
    probe = Probe().set("python framework/doctor.py", (1, "[FAIL] agent folders\n1 required check(s) failed."))
    found = _by_name(_lines(root, probe))
    engine, art = found["ai-studio: engine"], found["ai-studio: art"]
    assert engine.level == "FAIL" and engine.detail == "exit 1: 1 required check(s) failed."
    assert art.level == "WARN"


def test_a_declared_check_whose_command_cannot_start_says_so_at_its_level(tmp_path: Path) -> None:
    line = _by_name(_lines(_root(tmp_path, extra=_check())))["ai-studio: engine"]
    assert line.level == "FAIL" and "could not start python" in line.detail


@pytest.mark.parametrize("module", fc.RETIRED_MODULES)
def test_a_check_of_a_retired_module_is_not_run(tmp_path: Path, module: str) -> None:
    """A retired module is no installed layer: its check never runs."""
    root = _root(tmp_path, extra=_check(module=module) + _check("graph", module="graph"))
    probe = Probe().set("python framework/doctor.py", (0, "ok"))
    names = [line.name for line in _lines(root, probe)]
    assert f"{module}: engine" not in names and "graph: graph" in names


def test_a_check_of_a_template_module_that_is_off_is_not_run(tmp_path: Path) -> None:
    root = _root(tmp_path, extra=_check(module="devblog") + _check("graph", module="graph"))
    probe = Probe().set("python framework/doctor.py", (0, "ok"))
    names = [line.name for line in _lines(root, probe)]
    assert "devblog: engine" not in names and "graph: graph" in names


@pytest.mark.parametrize(
    ("extra", "field"),
    [
        (_check(command='"python framework/doctor.py"'), "doctor_check[0].command"),  # a string, not a list
        (_check(command="[]"), "doctor_check[0].command"),
        (_check(command='["python", 3]'), "doctor_check[0].command"),
        (_check(extra='level = "maybe"\n'), "doctor_check[0].level"),
        (_check(extra='colour = "red"\n'), "doctor_check[0]"),
        ('\n[[doctor_check]]\nname = "x"\nmodule = "ai-studio"\n', "doctor_check[0]"),  # no command
        (_check(module="Not A Module"), "doctor_check[0].module"),
        (_check() + _check(), "doctor_check[1].name"),  # one name per module, once
    ],
)
def test_a_declaration_that_breaks_the_schema_is_refused_naming_the_field(
    tmp_path: Path, extra: str, field: str
) -> None:
    import tomllib

    data = tomllib.loads(FRAMEWORK.format(names="", extra=extra))
    with pytest.raises(fc.ConfigError) as caught:
        doctor.parse_module_checks(data)
    assert caught.value.field == field


def test_a_doctor_check_that_is_not_a_list_of_tables_is_refused_naming_the_table() -> None:
    with pytest.raises(fc.ConfigError) as caught:
        doctor.parse_module_checks({"doctor_check": "x"})
    assert caught.value.field == "doctor_check"


def test_framework_config_lets_the_table_through_and_leaves_it_to_doctor(tmp_path: Path) -> None:
    root = _root(tmp_path, extra=_check())
    fc.load_framework(root / "framework.toml")  # no refusal: the table is doctor's


def test_a_refused_declaration_is_one_fail_line_and_the_rest_still_run(tmp_path: Path) -> None:
    lines = _lines(_root(tmp_path, extra=_check(command="[]")))
    assert [line.name for line in lines][:4] == ["git", "uv", "forge", "hooks"]
    (bad,) = [line for line in lines if line.name == "module checks"]
    assert bad.level == "FAIL" and "doctor_check[0].command" in bad.detail


def test_an_unreadable_framework_toml_is_a_fail_and_the_machine_checks_still_run(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "framework.toml").write_text("not = = toml", encoding="utf-8")
    lines = _lines(root)
    assert [line.name for line in lines] == ["git", "uv", "forge", "hooks", "framework.toml"]
    assert lines[-1].level == "FAIL"


def test_the_real_runner_answers_none_for_a_program_that_is_not_there(tmp_path: Path) -> None:
    assert doctor.run(["a-program-that-is-not-installed-anywhere-x9"], tmp_path) is None


#: The limit the timing tests give the runner, and what they allow past it for starting and ending the tree.
LIMIT, MARGIN = 2, 8
#: A child that outlives the limit, holding the runner's pipes, under a command that hangs: what a ``--version``
#: wrapper can leave behind. Both are plain Python sleeps, so the case runs the same on every system.
HELD = (
    "import subprocess, sys, time;"
    "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(40)']);"
    "time.sleep(60)"
)


@pytest.mark.parametrize(
    "script", [HELD, "import time; time.sleep(60)"], ids=["a child holds the pipes", "a plain hang"]
)
def test_the_real_runner_keeps_its_time_limit(tmp_path: Path, monkeypatch, script: str) -> None:
    """The limit holds when the command leaves a child holding its pipes: the whole tree is ended (process_tree)."""
    import time

    monkeypatch.setattr(doctor, "TIMEOUT", LIMIT)
    started = time.perf_counter()
    answer = doctor.run([sys.executable, "-c", script], tmp_path)
    took = time.perf_counter() - started
    assert answer == doctor.Answer(124, f"timed out after {LIMIT}s")
    assert took < LIMIT + MARGIN, f"returned after {took:.1f}s, limit {LIMIT}s"


def test_the_real_runner_reads_no_input(tmp_path: Path) -> None:
    """A command that reads its input gets none (end of input at once), so it cannot wait on the terminal."""
    answer = doctor.run([sys.executable, "-c", "import sys; print(repr(sys.stdin.read()))"], tmp_path)
    assert answer == doctor.Answer(0, "''")


def test_the_real_runner_answers_none_for_an_argument_the_system_refuses(tmp_path: Path) -> None:
    """A NUL in an argument cannot be passed to any system (ValueError): the command is not started."""
    assert doctor.run([sys.executable, "--version\0"], tmp_path) is None


def test_an_interrupted_runner_ends_the_tree_and_lets_the_interrupt_through(tmp_path: Path, monkeypatch) -> None:
    """An interrupt while waiting (a BaseException) ends every process the command started, then goes on up."""
    ended = []

    class Waiting:
        def communicate(self, timeout: float) -> tuple[str, str]:
            raise KeyboardInterrupt

    monkeypatch.setattr(doctor.pt, "start", lambda argv, **kwargs: Waiting())
    monkeypatch.setattr(doctor.pt, "end", ended.append)
    with pytest.raises(KeyboardInterrupt):
        doctor.run(["anything"], tmp_path)
    assert len(ended) == 1 and isinstance(ended[0], Waiting)


def test_the_help_says_doctor_runs_the_repositorys_declared_commands() -> None:
    """A clone's ``[[doctor_check]]`` commands run on the machine as written: the help says so, and says to run it
    only in a clone you trust (review D23)."""
    text = " ".join((doctor.__doc__ or "").split())
    assert "It runs the repository's declared commands" in text and "only in a clone you trust" in text
