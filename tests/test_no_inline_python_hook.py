"""
Framework: tests for .claude/hooks/no_inline_python.py (refuse Python with no script file; let every other command run).
Package: tests/test_no_inline_python_hook
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude" / "hooks" / "no_inline_python.py"
RUN_WITH_UV = ROOT / ".claude" / "hooks" / "run_with_uv.sh"
_spec = importlib.util.spec_from_file_location("no_inline_python", HOOK)
hook = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hook)

REFUSED = [
    'python -c "print(1)"',
    "python3 -c 'import sys'",
    'uv run python -c "import your_project_name"',
    'uv run python -I -c "pass"',
    'uv run --extra docs python -c "import yaml"',
    "python -Ic 'pass'",
    "python - <<'EOF'\nprint(1)\nEOF",
    "uv run python - </dev/null",
    "python <<EOF\nprint(1)\nEOF",
    "cat probe.py | python",
    "cat probe.py | uv run python -",
    "cd /d/repo && python -c 'x'",
    "echo hi; python",
    "py -c 1",
    "C:/Python314/python.exe -c 1",
    "$(python -c 'print(1)')",
    "FOO=1 python -c 1",
    "python -W ignore -c 1",
    "@'\nprint(1)\n'@ | python -",
    # a redirection straight after the interpreter
    "python<<'EOF'\nprint(1)\nEOF",
    "python</dev/null",
    # a quoted interpreter or a quoted option is still run
    '"python" -c "pass"',
    'python "-c" "pass"',
    '"C:/Program Files/Python314/python.exe" -c 1',
    '& "C:\\Program Files\\Python314\\python.exe" -c 1',
    # an option's attached value is not a switch
    'python -Ximporttime -c "pass"',
    # an output redirection is not a script
    "python > out.txt",
    "python 2>&1",
    'python 2>/dev/null -c "pass"',
    # a shell's -c script is a command of its own
    "bash -c \"python -c 'print(1)'\"",
    "pwsh -NoProfile -Command \"python -c 'print(1)'\"",
    "env -i PATH=/usr/bin python -c 1",
    "x=$(uv run --no-project --quiet python -c 1)",
    # a substitution inside double quotes still runs
    "echo \"$(python -c 'print(1)')\"",
    'x="$(python -c 1)"',
    'echo "a $(echo b; python -) c"',
    # uv's own options before run, and the wrappers that time or reprioritise a command
    "uv --quiet run python -c 1",
    "uv --directory sub run python -c 1",
    "timeout 10 python -c 1",
    "timeout -s KILL 10 python -",
    "nice -n 5 python -c 1",
    # #241: xargs, sudo and cmd /c, with their options
    "xargs python -c 1",
    "xargs -n 1 -P 4 python -c 1",
    "sudo python -c 1",
    "sudo -u root -E python -",
    "sudo -- python -c 1",
    "cmd /c python -c 1",
    "cmd.exe /d /c python -c 1",
    "CMD /C uv run python -c 1",
    # Copilot's review of #248: bare GNU long options with an optional value, a short cluster, cmd's one-string line
    "xargs --replace python -c 1",
    "xargs --eof python -c 1",
    "xargs --max-lines python -c 1",
    "sudo -Eu root python -c 1",
    'cmd /c "C:/Program Files/Python314/python.exe" -c 1',
    'cmd /c "python -c 1"',
    'cmd /c "echo x & python -c 1"',
    # a downstream review: a substitution in a heredoc body may span lines
    "cat <<EOF\n$(\npython -c 'print(1)'\n)\nEOF",
    # Copilot's review: a quoted ")" does not close a substitution; backquotes run inside double quotes; an unquoted
    # heredoc's body runs its substitutions; a quoted assignment value is still an assignment
    "echo \"$(printf ')'; python -c 'print(1)')\"",
    "echo \"`python -c 'print(1)'`\"",
    "cat <<EOF\n$(python -c 'print(1)')\nEOF",
    "cat <<EOF\n`python -c 1`\nEOF",
    'FOO="a b" python -c 1',
    "FOO='a b' python -c 1",
    # #316: an escape outside quotes is consumed, so the quotes after it pair as Bash pairs them; env's long
    # options and a shell's options take their value as a separate word
    "printf '%s\\n' 'it'\\''s'; python -c 'print(1)'",
    "echo a\\ b; python -c 1",
    "env --unset PYTHONPATH python -c 1",
    "env --chdir /tmp python -c 1",
    "bash -O extglob -c 'python -c 1'",
    "bash +O extglob -c 'python -c 1'",
    "bash -o pipefail -c 'python -c 1'",
    "bash -euo pipefail -c 'python -c 1'",
    "bash --rcfile /dev/null -c 'python -c 1'",
    "bash --init-file /dev/null -c 'python -c 1'",
    # the fresh-eyes review of #316: a Windows path in Bash keeps its backslashes (the escape's negative control);
    # a backslash inside the command word or before a dash is removed as Bash removes it; a shell reads all its
    # options before the script, whatever their order; env -S carries a command; env's and time's other values
    "C:\\Python314\\python.exe -c 1",
    "py\\thon -c 1",
    "\\p\\y\\t\\h\\o\\n -c 1",
    "python \\-c 1",
    "echo a\\\\; python -c 1",
    "bash -co pipefail 'python -c 1'",
    "bash -c -o pipefail 'python -c 1'",
    "bash -oc pipefail 'python -c 1'",
    "bash -ox pipefail -c 'python -c 1'",
    "env -S 'python -c 1'",
    "env -S python -c 1",
    "env --split-string 'python -c 1'",
    "env --split-string='python -c 1'",
    "env -P /usr/bin python -c 1",
    "env --argv0 x python -c 1",
    "/usr/bin/time -o out.txt python -c 1",
    "/usr/bin/time -f %e python -c 1",
    # Copilot's review of #318: env -S splits its value into words and keeps the boundaries of the words after it
    "env -S 'bash -c' 'exec python -c 1'",
    "env -S'python -c 1'",
    "env -S 'python\\_-c\\_1'",
]

ALLOWED = [
    "uv run python tools/check_docs.py",
    "uv run python C:/scratch/probe.py --flag",
    "python -m pytest",
    "uv run pytest -q",
    "python --version",
    "python -V",
    "python -I tools/check.py",
    "python -W ignore script.py",
    'git commit -s -m "never run python -c or python - again"',
    "grep -n 'python -c' Docs/standards/failure-modes.md",
    "which python",
    "ls",
    "uv run ruff check .",
    "python script.py < input.txt",
    # a runner's own command is not Python, whatever its arguments say
    "uv run pytest -k python",
    "uv run which python",
    "command -v python",
    # an attached value is not a switch
    "python -Wonce script.py",
    "python -mcompileall .",
    # an output redirection after the script
    "python script.py > out.txt",
    "python script.py 2>&1",
    # a heredoc's body is data, not a command
    "cat <<'EOF' > notes.md\npython -c 1\nEOF",
    'echo "python -c 1"',
    "uv run --python 3.12 python tools/check_docs.py",
    "uv run -- python tools/check_docs.py",
    "uv run -m pytest -q",
    "python tools/check.py  # not python -c",
    "C:\\Python314\\python.exe tools\\check.py",
    "py -3.12 tools/check.py",
    "bash tools/run.sh",
    # a substitution that runs a file; a single-quoted one is text, not run
    'echo "$(uv run python tools/check.py)"',
    "echo '$(python -c 1)'",
    'echo "unterminated $(python tools/check.py"',
    # the same wrappers around a file
    "uv --quiet run python tools/check.py",
    "timeout 10 uv run python tools/check.py",
    "nice -n 5 python tools/check.py",
    "xargs -n 1 python tools/check.py",
    "sudo -u root python tools/check.py",
    "cmd /c python tools/check.py",
    "cmd /c dir",
    # sudo's queries run nothing; cmd's quoted text is text
    "sudo -l python -c 1",
    "sudo --list python -c 1",
    'cmd /c echo "literal & python -c 1"',
    # a downstream review: a heredoc's delimiter runs nothing, and an escaped one makes the body data
    'cat <<"$(python -c 1)"\nplain data\n$(python -c 1)\n',
    "cat <<\\EOF\n$(python -c 'print(1)')\nEOF",
    "xargs grep -l python",
    # the Windows launcher's queries list interpreters
    "py -0p",
    "py --list",
    # text the lexer cannot close is let through, not crashed on
    "echo 'unterminated",
    'echo "unterminated',
    "cat <<EOF",
    # Copilot's review: a substitution is part of its word, so it can name the script; an unquoted heredoc's body is
    # still data, and a quoted delimiter's body runs nothing; a quoted word that looks like an assignment is a command
    "python $(printf '%s' tools/check.py)",
    "python `printf '%s' tools/check.py`",
    "cat <<EOF\npython -c 1\nEOF",
    "cat <<'EOF'\n$(python -c 1)\nEOF",
    'cat <<"EOF"\n`python -c 1`\nEOF',
    'echo "a \\`python -c 1\\` b"',
    '"FOO=1" tools/run.sh',
    # #316: an escaped separator or substitution is text; a shell option's value is not its script
    "echo text\\; python -c 1",
    "echo \\$\\(python -c 1\\)",
    "echo \\`python -c 1\\`",
    "bash -o pipefail script.sh",
    "env --unset PYTHONPATH python tools/check.py",
    "env --unset=PYTHONPATH python tools/check.py",
    "echo a\\&\\& python -c 1",
    "echo a \\| python -c 1",
    "bash -co pipefail 'python tools/check.py'",
    "env -S 'python tools/check.py'",
    # an option with nothing after it runs nothing
    "bash -o",
    "bash -c",
    "bash --rcfile",
    "env -S",
    # Copilot's review of #318: an argument after env -S's value is one word, and an escaped character in a
    # heredoc's delimiter makes its body data
    "env -S echo 'hello; python -c 1'",
    "cat <<E\\ OF\\n$(python -c 1)\\nE OF",
]


@pytest.mark.parametrize("command", REFUSED)
def test_a_command_running_python_without_a_file_is_refused(command: str) -> None:
    assert hook.verdict(command) is not None


@pytest.mark.parametrize("command", ALLOWED)
def test_a_command_running_a_file_or_no_python_is_allowed(command: str) -> None:
    assert hook.verdict(command) is None


# PowerShell's backquote is its escape character, not a substitution: an escaped character is text, and one before
# a newline continues the line (issue #241's false positive)
POWERSHELL_REFUSED = [
    'Write-Host "x`ty"; python -c 1',
    "python `\n  -c 1",
    'pwsh -Command "Write-Host x`ty; python -c 1"',
    # #316: a backslash is not PowerShell's escape, so it neither closes a quote early nor continues a line
    'Write-Host "C:\\"; python -c 1',
    "Write-Host C:\\\npython -c 1",
]

POWERSHELL_ALLOWED = [
    "uv run python `\n  tools/check.py",
    "uv run python `\r\n  tools/check.py",
    'Write-Host "a`nb"; uv run python tools/check.py',
    'Write-Host "a`"b python -c 1"',
    "Write-Host done`; python -c 1",
    # Copilot's review of #248: cmd reads a backquote as text
    "cmd /c 'echo `python -c 1`'",
    'Write-Host "C:\\"; uv run python tools/check.py',
    "C:\\Python314\\python.exe tools\\check.py",
]


@pytest.mark.parametrize("command", POWERSHELL_REFUSED)
def test_a_powershell_command_running_python_without_a_file_is_refused(command: str) -> None:
    assert hook.verdict(command, powershell=True) is not None


@pytest.mark.parametrize("command", POWERSHELL_ALLOWED)
def test_a_powershell_command_running_a_file_or_no_python_is_allowed(command: str) -> None:
    assert hook.verdict(command, powershell=True) is None


def _run(payload: str) -> subprocess.CompletedProcess:
    done = subprocess.run([sys.executable, str(HOOK)], input=payload.encode("utf-8"), capture_output=True, timeout=30)
    return subprocess.CompletedProcess(done.args, done.returncode, done.stdout.decode(), done.stderr.decode("utf-8"))


def test_the_hook_refuses_with_exit_2_and_advice() -> None:
    done = _run(json.dumps({"tool_name": "Bash", "tool_input": {"command": 'python -c "1"'}}))
    assert done.returncode == 2
    assert "entry 48" in done.stderr and "Write tool" in done.stderr
    # Named, so a repository that keeps its own ledger can still find it (a downstream test of 0.11.0).
    assert "the template's failure-modes ledger" in done.stderr
    assert "An interpreter started with nothing to read" in done.stderr


def test_the_hook_allows_with_exit_0_and_says_nothing() -> None:
    done = _run(json.dumps({"tool_name": "PowerShell", "tool_input": {"command": "uv run python tools/check.py"}}))
    assert done.returncode == 0
    assert done.stderr == ""


@pytest.mark.parametrize(("tool", "code"), [("PowerShell", 0), ("Bash", 2)])
def test_the_hook_reads_a_backquote_the_way_the_tool_s_shell_does(tool: str, code: int) -> None:
    command = "echo `python -c 1`"  # Bash runs the substitution; to PowerShell it is text with two escapes
    assert _run(json.dumps({"tool_name": tool, "tool_input": {"command": command}})).returncode == code


def test_a_command_in_utf_8_is_read_as_utf_8_whatever_the_console_s_code_page() -> None:
    done = _run(json.dumps({"tool_input": {"command": "echo 'café œ' && python -c 1"}}, ensure_ascii=False))
    assert done.returncode == 2


@pytest.mark.parametrize(
    "payload",
    [
        "",
        "not json",
        "[1]",
        json.dumps({"tool_input": {}}),
        json.dumps({"tool_input": None}),
        json.dumps({"tool_input": "python -c 1"}),
        json.dumps({"tool_input": ["python -c 1"]}),
        json.dumps({"tool_input": {"command": 3}}),
        "[" * 100_000 + "]" * 100_000,
    ],
    ids=[
        "empty",
        "not-json",
        "a-list",
        "no-command",
        "null-input",
        "string-input",
        "list-input",
        "int-command",
        "deep",
    ],
)
def test_a_payload_it_cannot_read_is_allowed_and_never_crashes(payload: str) -> None:
    done = _run(payload)
    assert done.returncode == 0, done.stderr
    assert done.stderr == ""


def _wired(settings: dict, *, no_config: bool = False) -> bool:
    """Whether a ``PreToolUse`` entry on the shell tools runs this hook, however the rest of the file is laid out.

    With ``no_config``, a uv floor must not refuse the entry: a ``uv run`` must skip uv's configuration
    (``--no-config``), and a command that does not start with ``uv``, such as the seed's ``bash … run_with_uv.sh``,
    passes, since the script skips it itself.
    """
    for entry in (settings.get("hooks") or {}).get("PreToolUse") or []:
        if not {"Bash", "PowerShell"} <= set((entry.get("matcher") or "").split("|")):
            continue
        for hook in entry.get("hooks") or []:
            command = hook.get("command", "") if isinstance(hook, dict) else ""
            if not isinstance(command, str) or ".claude/hooks/no_inline_python.py" not in command:
                continue
            if not no_config or _uv_run_skips_its_configuration(command):
                return True
    return False


def _uv_run_skips_its_configuration(command: str) -> bool:
    """Whether ``--no-config`` is one of ``uv run``'s own options in ``command``, before what it runs.

    A command that does not start with ``uv run`` is not refused by a uv floor, so it passes.
    """
    try:
        words = shlex.split(command)
    except ValueError:
        return False
    if words[:2] != ["uv", "run"]:
        return words[:1] != ["uv"]
    options = []
    for word in words[2:]:
        if not word.startswith("-"):
            break
        options.append(word)
    return "--no-config" in options


def test_the_hook_is_wired_where_its_harness_is_enabled() -> None:
    # Ledger entry 27: a shipped hook nothing runs holds nothing. The settings file is the project's own (entry 28), so
    # this reads it as JSON and looks only for the one entry, wherever the project put it among its own settings.
    sys.path.insert(0, str(ROOT / "tools"))
    import framework_config as fc

    if "claude" not in fc.load_framework(ROOT / "framework.toml").harnesses:
        pytest.skip("the harness this hook is for is not enabled in framework.toml")
    settings = ROOT / ".claude" / "settings.json"
    assert settings.is_file(), "no .claude/settings.json: wire the hook (compatibility-matrix.md, entry 48)"
    assert _wired(json.loads(settings.read_text(encoding="utf-8"))), (
        ".claude/settings.json does not run .claude/hooks/no_inline_python.py on Bash|PowerShell: add the entry "
        "compatibility-matrix.md shows (ledger entry 48)"
    )
    # A uv floor in the project's own pyproject.toml refuses every `uv run` below it, the hook's too, unless the
    # hook's command skips uv's configuration (updating.md, 0.11.0). Read from the project's file, not the seed (P-30).
    project = ROOT / "pyproject.toml"
    floor = project.is_file() and tomllib.loads(project.read_text(encoding="utf-8")).get("tool", {}).get("uv", {})
    if floor and floor.get("required-version"):
        assert _wired(json.loads(settings.read_text(encoding="utf-8")), no_config=True), (
            "pyproject.toml sets [tool.uv] required-version, and the hook's command lacks --no-config: a uv below the "
            "floor refuses the hook and every shell call with it (compatibility-matrix.md shows the command)"
        )


@pytest.mark.skipif(not (ROOT / "payload").is_dir(), reason="the template's own: the matrix and the seed agree")
def test_the_matrix_shows_the_entry_the_seed_carries() -> None:
    matrix = (ROOT / "Docs/standards/compatibility-matrix.md").read_text(encoding="utf-8")
    block = matrix.split('```json\n  "PreToolUse": ', 1)[1].split("\n  ```", 1)[0]
    seed = json.loads((ROOT / "payload/.claude/settings.json").read_text(encoding="utf-8"))
    assert json.loads(block) == seed["hooks"]["PreToolUse"]


@pytest.mark.skipif(not (ROOT / "payload").is_dir(), reason="the template's own: the seed's command")
def test_the_seed_s_hook_command_runs_run_with_uv() -> None:
    # The hook runs before every shell call, and `[tool.uv] required-version` makes a uv below it refuse even
    # `--no-project`: `run_with_uv.sh` asks uv for a Python with `--no-config` (the fake uv's tests below hold that),
    # and it finds a uv the harness's path does not reach. That it runs under an old uv was proved by hand (0.11.0's
    # spec).
    seed = json.loads((ROOT / "payload/.claude/settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for entry in seed["hooks"]["PreToolUse"] for h in entry["hooks"]]
    hooks = "$CLAUDE_PROJECT_DIR/.claude/hooks"
    assert commands == [f'bash "{hooks}/run_with_uv.sh" "{hooks}/no_inline_python.py"']


def test_the_wiring_check_can_say_no() -> None:
    assert not _wired({})
    plain = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash|PowerShell",
                    "hooks": [{"command": 'uv run python "$D/.claude/hooks/no_inline_python.py"'}],
                }
            ]
        }
    }
    assert _wired(plain) and not _wired(plain, no_config=True)
    script = '"$D/.claude/hooks/no_inline_python.py"'
    elsewhere = {  # --no-config on another hook of the entry (Copilot's review of #246)
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash|PowerShell",
                    "hooks": [{"command": f"uv run python {script}"}, {"command": "uv run --no-config other.py"}],
                }
            ]
        }
    }
    assert _wired(elsewhere) and not _wired(elsewhere, no_config=True)
    after = {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Bash|PowerShell", "hooks": [{"command": f"uv run python {script} --no-config"}]}
            ]
        }
    }
    assert not _wired(after, no_config=True)
    right = {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Bash|PowerShell", "hooks": [{"command": f"uv run --no-config --quiet python {script}"}]}
            ]
        }
    }
    assert _wired(right, no_config=True)
    through = {  # the seed's form: run_with_uv.sh asks uv with --no-config itself
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash|PowerShell",
                    "hooks": [{"command": f'bash "$D/.claude/hooks/run_with_uv.sh" {script}'}],
                }
            ]
        }
    }
    assert _wired(through, no_config=True)
    assert not _wired({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"command": "x"}]}]}})
    assert _wired(
        {
            "hooks": {
                "PreToolUse": [
                    {
                        "matcher": "Bash|PowerShell",
                        "hooks": [{"command": 'uv run python "$D/.claude/hooks/no_inline_python.py"'}],
                    }
                ]
            }
        }
    )


# ---- run_with_uv.sh: the hook runs under a uv the harness's path does not reach (the ticket
# 2026-12-15-the-inline-python-hook-runs-without-uv)


def _posix_bash() -> str | None:
    """A bash that runs a POSIX script: Git's own on Windows (never WSL's, another system), else the system's."""
    if sys.platform != "win32":
        return shutil.which("bash")
    git = shutil.which("git")
    if git is None:
        return None
    for top in Path(git).resolve().parents[:3]:
        for candidate in (top / "bin" / "bash.exe", top / "usr" / "bin" / "bash.exe"):
            if candidate.is_file():
                return str(candidate)
    return None


BASH = _posix_bash()
needs_bash = pytest.mark.skipif(BASH is None, reason="needs a POSIX bash (Git's own on Windows) to run run_with_uv.sh")

#: A stand-in for uv. It answers only ``python find`` with the flags the script must pass, with ``answer`` (by
#: default the Python beside it), or failing as uv does with no Python; it reads stdin, so a script that does not keep
#: the hook's input from it loses that input.
_FAKE_UV = """#!/bin/bash
read -r ignored
if [ "$*" != "python find --no-config --no-project" ]; then echo "{name}: not a find: $*" >&2; exit 3; fi
if [ {find_code} -ne 0 ]; then
  {failing_answer}
  printf "{error}" >&2
  exit {find_code}
fi
{answer}
"""
_THE_PYTHON_BESIDE_IT = 'echo "${0%/uv}/python"'
#: uv's error with no Python: several lines (a hint after a blank one), here ending \r\n, so only the first goes in
#: the message, without its \r.
_NO_PYTHON = "error: No interpreter found for any Python\\r\\n\\r\\nhint: a hint on another line\\r\\n"
#: A stand-in for the Python uv finds: says whose it is, its arguments and the line it read, and exits as told.
_FAKE_PYTHON = '#!/bin/bash\nread -r line\necho "{name}: $* <<$line>>"\nexit {code}\n'


def _fake_uv(
    folder: Path,
    name: str,
    code: int = 0,
    find_code: int = 0,
    answer: str = _THE_PYTHON_BESIDE_IT,
    failing_answer: str = ":",
    error: str = _NO_PYTHON,
) -> Path:
    """A fake uv and the Python beside it in ``folder``. With ``find_code``, its find fails: it runs
    ``failing_answer`` (by default it prints nothing), writes ``error`` to stderr and exits with that code."""
    folder.mkdir(parents=True, exist_ok=True)
    fields = {"name": name, "code": code, "find_code": find_code, "answer": answer}
    fields |= {"failing_answer": failing_answer, "error": error}
    for file, text in (("uv", _FAKE_UV), ("python", _FAKE_PYTHON)):
        (folder / file).write_text(text.format(**fields), encoding="utf-8", newline="\n")
        (folder / file).chmod(0o755)
    return folder


def _launch(
    *,
    path: list[Path],
    home: Path,
    install_dir: Path | None = None,
    profile: Path | None = None,
    hook: str = "the/hook.py",
    hook_file: bool = True,
) -> subprocess.CompletedProcess:
    """``run_with_uv.sh``, run as the harness runs it: with only ``path`` on the path, so no real uv is found.

    It runs in the folder that holds ``home``, where ``hook`` is made as a file unless ``hook_file`` is false.
    """
    folder = home.parent
    if hook_file and hook:
        (folder / hook).parent.mkdir(parents=True, exist_ok=True)
        (folder / hook).write_text("# a hook the fake Python never reads\n", encoding="utf-8")
    env = {"PATH": os.pathsep.join(str(p) for p in path), "HOME": str(home)}
    if install_dir is not None:
        env["UV_INSTALL_DIR"] = str(install_dir)
    if profile is not None:
        env["USERPROFILE"] = str(profile)
    if "SYSTEMROOT" in os.environ:  # Windows starts no program without it
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    done = subprocess.run(  # bytes, so Windows' text mode does not turn the line's end into \r\n
        [str(BASH), str(RUN_WITH_UV), hook, "--flag"],  # str(): run only under needs_bash
        input=b'{"tool_input": {}}\n',
        capture_output=True,
        cwd=folder,
        env=env,
        timeout=60,
        check=False,
    )
    return subprocess.CompletedProcess(done.args, done.returncode, done.stdout.decode(), done.stderr.decode())


@needs_bash
def test_run_with_uv_runs_the_uv_on_the_path_first(tmp_path: Path) -> None:
    on_path = _fake_uv(tmp_path / "on-path", "path-uv")
    home = tmp_path / "home"
    _fake_uv(home / ".local" / "bin", "home-uv")
    done = _launch(path=[on_path], home=home, install_dir=_fake_uv(tmp_path / "install", "install-uv"))
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == ('path-uv: the/hook.py --flag <<{"tool_input": {}}>>')


@needs_bash
def test_run_with_uv_finds_uv_in_uv_install_dir_when_the_path_has_none(tmp_path: Path) -> None:
    home = tmp_path / "home"
    _fake_uv(home / ".local" / "bin", "home-uv")
    install_dir = _fake_uv(tmp_path / "install", "install-uv")
    done = _launch(path=[tmp_path / "empty"], home=home, install_dir=install_dir)
    assert done.stdout.startswith("install-uv: the/hook.py --flag <<{"), (done.stdout, done.stderr)


@needs_bash
def test_run_with_uv_finds_uv_in_the_installers_default_folder(tmp_path: Path) -> None:
    home = tmp_path / "home"
    _fake_uv(home / ".local" / "bin", "home-uv")
    done = _launch(path=[tmp_path / "empty"], home=home)
    assert done.stdout.startswith("home-uv: the/hook.py --flag <<{"), (done.stdout, done.stderr)


@needs_bash
def test_run_with_uv_finds_uv_under_userprofile_when_home_is_elsewhere(tmp_path: Path) -> None:
    # On Windows the installer puts uv in %USERPROFILE%\.local\bin, and a HOME set to another folder (a network
    # drive) does not point there.
    profile = tmp_path / "profile"
    _fake_uv(profile / ".local" / "bin", "profile-uv")
    done = _launch(path=[tmp_path / "empty"], home=tmp_path / "home", profile=profile)
    assert done.stdout.startswith("profile-uv: the/hook.py --flag <<{"), (done.stdout, done.stderr)


def _not_runnable(uv: Path, kind: str) -> None:
    uv.parent.mkdir(parents=True, exist_ok=True)
    if kind == "a folder":
        uv.mkdir()
    elif kind == "a file that is not a program":
        uv.write_text("not a program\n", encoding="utf-8")
        uv.chmod(0o644)
    else:
        try:
            uv.symlink_to(uv.parent / "gone")
        except OSError:  # Windows without the right to make one
            pytest.skip("cannot make a symbolic link here")


@needs_bash
@pytest.mark.parametrize("kind", ["a folder", "a file that is not a program", "a link to nothing"])
def test_run_with_uv_looks_past_a_uv_it_cannot_run(tmp_path: Path, kind: str) -> None:
    install_dir = tmp_path / "install"
    _not_runnable(install_dir / "uv", kind)
    home = tmp_path / "home"
    _fake_uv(home / ".local" / "bin", "home-uv")
    done = _launch(path=[tmp_path / "empty"], home=home, install_dir=install_dir)
    assert done.returncode == 0, (kind, done.stderr)
    assert done.stdout.startswith("home-uv: the/hook.py --flag <<{"), (kind, done.stdout, done.stderr)


@needs_bash
def test_run_with_uv_looks_past_a_uv_on_the_path_it_cannot_run(tmp_path: Path) -> None:
    # bash's `command -v` answers with a file it cannot run when the path has nothing better.
    on_path = tmp_path / "on-path"
    _not_runnable(on_path / "uv", "a file that is not a program")
    home = tmp_path / "home"
    _fake_uv(home / ".local" / "bin", "home-uv")
    done = _launch(path=[on_path], home=home)
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("home-uv: the/hook.py --flag <<{"), (done.stdout, done.stderr)


@needs_bash
@pytest.mark.parametrize(
    ("failing_answer", "kind"), [(":", "printing nothing"), (_THE_PYTHON_BESIDE_IT, "printing a Python anyway")]
)
def test_when_uv_finds_no_python_run_with_uv_says_so_and_does_not_block(
    tmp_path: Path, failing_answer: str, kind: str
) -> None:
    # uv's own failure exits 2, the harness's refusal: passed on, it would refuse every shell call until a Python is
    # there, the `uv sync` that brings one included. A find that fails gives no Python, whatever it printed.
    home = tmp_path / "home"
    _fake_uv(home / ".local" / "bin", "home-uv", find_code=2, failing_answer=failing_answer)
    done = _launch(path=[tmp_path / "empty"], home=home)
    assert done.returncode == 1, (kind, done.stdout, done.stderr)
    assert done.stdout == "", kind  # the fake Python never ran
    assert done.stderr.count("\n") == 1, (kind, done.stderr)
    assert "hook.py did not run" in done.stderr and "no Python" in done.stderr and "unchecked" in done.stderr
    assert "uv sync" in done.stderr
    assert "(uv: error: No interpreter found for any Python)" in done.stderr  # uv's own reason, so another cause shows


@needs_bash
def test_when_uv_fails_with_no_reason_the_line_says_so(tmp_path: Path) -> None:
    home = tmp_path / "home"
    _fake_uv(home / ".local" / "bin", "home-uv", find_code=1, error="")
    done = _launch(path=[tmp_path / "empty"], home=home)
    assert done.returncode == 1, (done.stdout, done.stderr)
    assert done.stderr.count("\n") == 1, done.stderr
    assert "(uv: no reason given)" in done.stderr, done.stderr


@needs_bash
@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        (":", "nothing"),
        ('echo "${0%/uv}/no-such-python"', "a path to nothing"),
        ('mkdir -p "${0%/uv}/a-folder"; echo "${0%/uv}/a-folder"', "a folder"),
    ],
)
def test_when_uv_s_answer_is_no_python_run_with_uv_says_so_and_does_not_block(
    tmp_path: Path, answer: str, kind: str
) -> None:
    home = tmp_path / "home"
    _fake_uv(home / ".local" / "bin", "home-uv", answer=answer)  # uv exits 0
    done = _launch(path=[tmp_path / "empty"], home=home)
    assert done.returncode == 1, (kind, done.stdout, done.stderr)
    assert done.stdout == ""
    assert done.stderr.count("\n") == 1, (kind, done.stderr)
    assert done.stderr.startswith("hook.py did not run:") and "no Python" in done.stderr, (kind, done.stderr)


@needs_bash
def test_run_with_uv_runs_a_python_uv_names_with_a_carriage_return(tmp_path: Path) -> None:
    # A line ending \r\n: the \r is not part of the path. Git Bash's command substitution drops it by itself (probed),
    # so this holds the script's own strip only where bash does not, on Linux and macOS.
    home = tmp_path / "home"
    _fake_uv(home / ".local" / "bin", "home-uv", answer='printf "%s\\r\\n" "${0%/uv}/python"')
    done = _launch(path=[tmp_path / "empty"], home=home)
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("home-uv: the/hook.py --flag <<{"), (done.stdout, done.stderr)


@needs_bash
def test_run_with_uv_runs_the_first_line_of_an_answer_of_two(tmp_path: Path) -> None:
    home = tmp_path / "home"
    _fake_uv(home / ".local" / "bin", "home-uv", answer='echo "${0%/uv}/python"; echo "a second line"')
    done = _launch(path=[tmp_path / "empty"], home=home)
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("home-uv: the/hook.py --flag <<{"), (done.stdout, done.stderr)


@needs_bash
def test_when_uv_names_a_python_it_cannot_run_run_with_uv_says_so_and_does_not_block(tmp_path: Path) -> None:
    home = tmp_path / "home"
    answer = 'f="${0%/uv}/not-a-program"; echo "not a program" > "$f"; chmod 644 "$f"; echo "$f"'
    _fake_uv(home / ".local" / "bin", "home-uv", answer=answer)
    done = _launch(path=[tmp_path / "empty"], home=home)
    assert done.returncode == 1, (done.stdout, done.stderr)
    assert done.stderr.count("\n") == 1, done.stderr
    assert "(uv named " in done.stderr and "not-a-program, which it cannot run)" in done.stderr, done.stderr


@needs_bash
@pytest.mark.parametrize(
    ("hook", "kind"), [("the/gone.py", "a path to nothing"), ("the/a-folder", "a folder"), ("", "no hook named")]
)
def test_with_no_hook_file_run_with_uv_says_so_and_runs_no_python(tmp_path: Path, hook: str, kind: str) -> None:
    # Python's own exit for a file it cannot open is 2, the harness's refusal of every call; and a Python started
    # with no file runs its stdin, the harness's JSON, as a program. Bash opens a folder for reading (probed).
    if kind == "a folder":
        (tmp_path / hook).mkdir(parents=True)
    home = tmp_path / "home"
    _fake_uv(home / ".local" / "bin", "home-uv")
    done = _launch(path=[tmp_path / "empty"], home=home, hook=hook, hook_file=False)
    assert done.returncode == 1, (kind, done.stdout, done.stderr)
    assert done.stdout == "", kind  # the fake Python never ran
    assert done.stderr.count("\n") == 1, (kind, done.stderr)
    name = hook.rpartition("/")[2] or "the hook"
    assert done.stderr.startswith(f"{name} did not run:"), (kind, done.stderr)
    assert "unchecked" in done.stderr, (kind, done.stderr)
    assert (f"{hook} is not a file it can read" if hook else "no hook named") in done.stderr, (kind, done.stderr)


def _unreadable(file: Path) -> None:
    """Take reading ``file`` away from this account: ``chmod`` on POSIX, a deny entry on Windows (``_readable``
    gives it back, so the test's folder can be removed). Where the hook's bash still opens it, as Git's bash on the
    forge's Windows runner does past a deny entry (issue 634), reading is given back and the test skips."""
    if os.name == "nt":
        subprocess.run(["icacls", str(file), "/deny", f"{os.environ['USERNAME']}:(R)"], capture_output=True, check=True)
    elif os.geteuid() == 0:
        pytest.skip("root reads any file")
    else:
        file.chmod(0)
    # The hook's own test is bash's open, so this asks bash: on the forge's Windows runner Python's open is refused and
    # Git's bash still opens the file (issue 634), so asking Python would not tell what the hook will be told.
    if BASH is not None:
        opens = subprocess.run([BASH, "-c", ': <"$1"', "_", str(file)], capture_output=True).returncode == 0
    else:
        try:
            file.open("rb").close()
        except OSError:
            opens = False
        else:
            opens = True
    if not opens:
        return
    _readable(file)
    pytest.skip("the hook's bash still reads a file whose read was taken away (Git's bash past a deny entry)")


def _readable(file: Path) -> None:
    if os.name == "nt":
        subprocess.run(["icacls", str(file), "/remove:d", os.environ["USERNAME"]], capture_output=True, check=False)
    else:
        file.chmod(0o644)


def test_a_file_this_account_still_reads_after_its_read_is_taken_away_skips_the_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Issue 634: an administrator on the forge's Windows runner reads past the deny entry; a deny that does not hold
    # proves nothing about the hook, so the test that needs it skips, and says why.
    held = tmp_path / "held.py"
    held.write_text("# still readable\n", encoding="utf-8")
    monkeypatch.setattr(subprocess, "run", lambda argv, **_: subprocess.CompletedProcess(argv, 0))
    monkeypatch.setattr(Path, "chmod", lambda self, mode: None)
    if os.name != "nt" and os.geteuid() == 0:
        pytest.skip("root reads any file")
    with pytest.raises(pytest.skip.Exception, match="still reads"):
        _unreadable(held)


@needs_bash
def test_a_file_bash_still_opens_skips_the_test_though_python_cannot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # What the forge's Windows runner showed (issue 634): Python's open refused, Git's bash's open allowed. The hook
    # asks bash, so the take-away is judged by bash. Here the read is really taken away, and bash is made to say yes.
    if os.name != "nt" and os.geteuid() == 0:
        pytest.skip("root reads any file")
    held = tmp_path / "held.py"
    held.write_text("# bash reads it\n", encoding="utf-8")
    real = subprocess.run

    def bash_opens(argv, **kwargs):
        if argv[0] == str(BASH):
            return subprocess.CompletedProcess(argv, 0)
        return real(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", bash_opens)
    try:
        with pytest.raises(pytest.skip.Exception, match="still reads"):
            _unreadable(held)
    finally:
        _readable(held)


@needs_bash
def test_with_a_hook_file_it_cannot_read_run_with_uv_says_so_and_runs_no_python(tmp_path: Path) -> None:
    # Python's own exit for a file it cannot read is 2, as for one that is not there.
    home = tmp_path / "home"
    _fake_uv(home / ".local" / "bin", "home-uv")
    locked = tmp_path / "the" / "locked.py"
    locked.parent.mkdir()
    locked.write_text("# a hook nobody may read\n", encoding="utf-8")
    _unreadable(locked)
    try:
        done = _launch(path=[tmp_path / "empty"], home=home, hook="the/locked.py", hook_file=False)
    finally:
        _readable(locked)
    assert done.returncode == 1, (done.stdout, done.stderr)
    assert done.stdout == ""  # the fake Python never ran
    assert done.stderr.count("\n") == 1, done.stderr
    assert done.stderr.startswith("locked.py did not run: the/locked.py is not a file it can read"), done.stderr


@needs_bash
def test_the_line_names_a_hook_given_by_a_windows_path(tmp_path: Path) -> None:
    hook = r"C:\project\.claude\hooks\no_inline_python.py"
    done = _launch(path=[tmp_path / "empty"], home=tmp_path / "home", hook=hook, hook_file=False)
    assert done.returncode == 1
    assert done.stderr.startswith("no_inline_python.py did not run:"), done.stderr


@needs_bash
def test_run_with_uv_keeps_the_hooks_exit_code(tmp_path: Path) -> None:
    refusing = _fake_uv(tmp_path / "on-path", "path-uv", code=2)  # 2 is the hook's refusal: it must reach the harness
    assert _launch(path=[refusing], home=tmp_path / "home").returncode == 2


@needs_bash
def test_with_no_uv_anywhere_run_with_uv_says_so_and_does_not_block(tmp_path: Path) -> None:
    done = _launch(path=[tmp_path / "empty"], home=tmp_path / "home", install_dir=tmp_path / "nowhere")
    assert done.returncode == 1  # the harness's non-blocking error: never 2, which would refuse every shell call
    assert done.stdout == ""
    assert done.stderr.count("\n") == 1, done.stderr
    assert "hook.py did not run" in done.stderr and "unchecked" in done.stderr
    assert "Set up this machine" in done.stderr


@needs_bash
@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv to run the real hook through run_with_uv.sh")
def test_run_with_uv_runs_the_real_hook_which_still_refuses() -> None:
    def launched(command: str) -> int:
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
        return subprocess.run(
            [str(BASH), str(RUN_WITH_UV), str(HOOK)],
            input=payload,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        ).returncode

    assert launched("python -c 1") == 2
    assert launched("uv run python tools/check.py") == 0


def test_run_with_uv_is_lf_and_runs_the_python_uv_finds() -> None:
    # `--no-config`: a uv floor in pyproject.toml cannot refuse the find (the fake uv holds the flags as well).
    text = RUN_WITH_UV.read_bytes()
    assert b"\r" not in text, "a carriage return stops bash on Linux and macOS reading it"
    assert b'"$uv" python find --no-config --no-project' in text
    assert b'exec "$python" "$@"' in text


def test_a_command_nested_past_the_recursion_limit_fails_open(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    def too_deep(command: str, powershell: bool = False) -> str:
        raise RecursionError

    monkeypatch.setattr(hook, "verdict", too_deep)
    payload = json.dumps({"tool_input": {"command": "python -c 1"}}).encode("utf-8")
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(payload), encoding="utf-8"))
    assert hook.main() == 0
    assert capsys.readouterr().err == ""
