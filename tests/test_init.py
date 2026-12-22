"""
Framework: tests for tools/init.py (the initialiser: `init new`) and for the payload manifest.
Package: tests/test_init
"""

from __future__ import annotations

import ast
import dataclasses
import datetime
import hashlib
import io
import json
import re
import subprocess
import sys
import tokenize
import types
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import framework_config as fc  # noqa: E402
import init as ini  # noqa: E402

# The checks that read the template's own payload do not apply in a repository made from it (init writes project.json).
IN_A_MADE_REPOSITORY = (ROOT / "project.json").exists()
only_in_the_template = pytest.mark.skipif(
    IN_A_MADE_REPOSITORY, reason="runs only against the template's payload, not in a repository made from it"
)

ANSWERS = {
    "name": "Example Project",
    "slug": "example-project",
    "owner": {"name": "Ada Example", "email": "ada@example.org"},
    "default_branch": "main",
    "signoff": True,
    "hygiene": [],
}

MANIFEST = """
[[rule]]
pattern = "tools/*.py"
module = "core"
kind = "managed"

[[rule]]
pattern = "AGENTS.md"
module = "core"
kind = "parametrised"

[[rule]]
pattern = "pyproject.toml"
module = "python-uv"
kind = "project-owned"

[[rule]]
pattern = "README.md"
module = "core"
kind = "project-owned"

[[rule]]
pattern = "framework.toml"
module = "core"
kind = "project-owned"

[[rule]]
pattern = "framework-manifest.toml"
module = "core"
kind = "managed"

[[rule]]
pattern = "ux/*"
module = "ux"
kind = "managed"

[[rule]]
pattern = "devblog/*"
module = "devblog"
kind = "managed"
"""


def _no_harness(argv: list[str], cwd: Path) -> None:
    """init's harness probe answered by no command, as on a machine with none: the payload's list is kept. A test
    never runs the machine's own harness commands."""
    return None


def _framework_text(**states: str) -> str:
    modules = {name: "planned" for name in fc.MODULES}
    modules.update({"core": "on", "python-uv": "on", "devblog": "off"})
    modules.update(states)
    data = {
        "framework": {"template_version": "0.1.0"},
        "modules": modules,
        "harnesses": {"enabled": []},
        "checks": {"handoff_max_lines": 150},
        "overrides": [],
    }
    return fc.dump_framework(fc.parse_framework(data))


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


@pytest.fixture
def source(tmp_path: Path) -> Path:
    """A small synthetic payload: one file of every class and module state."""
    src = tmp_path / "payload"
    _write(src, "framework-manifest.toml", MANIFEST)
    _write(src, "framework.toml", _framework_text())
    _write(src, "tools/one.py", "print('managed one')\n")
    _write(src, "tools/two.py", "print('managed two')\n")
    _write(src, "AGENTS.md", "# {{name}}\n\nBy {{owner_name}} <{{owner_email}}>; slug your-project-name.\n")
    _write(src, "pyproject.toml", '[project]\nname = "your-project-name"\n')
    _write(src, "README.md", "# {{name}}\n\nBranch {{default_branch}}, slug {{slug}}.\n")
    _write(src, "ux/mock.md", "planned module file\n")
    _write(src, "devblog/lane.md", "off module file\n")
    return src


@pytest.fixture
def answers(tmp_path: Path) -> Path:
    path = tmp_path / "answers.json"
    path.write_text(json.dumps(ANSWERS), encoding="utf-8")
    return path


def _snapshot(root: Path, skip_logs: bool = True) -> dict[str, bytes]:
    result: dict[str, bytes] = {}
    if not root.exists():
        return result
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_file() and not (skip_logs and rel.startswith("logs/")):
            result[rel] = path.read_bytes()
    return result


def _run(source: Path, target: Path, answers: Path, *extra: str, runner=None) -> int:
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks", *extra]
    return ini.main(argv, source=source, runner=runner, probe=_no_harness)


class _Runner:
    """A fake subprocess runner: records its calls and answers by a substring of the command."""

    def __init__(self, codes: dict[str, int] | None = None, output: str = "") -> None:
        self.codes = codes or {}
        self.output = output
        self.calls: list[tuple[list[str], Path]] = []

    def __call__(self, argv: list[str], cwd: Path) -> ini.RunResult:
        self.calls.append((argv, cwd))
        for key, code in self.codes.items():
            if key in " ".join(argv):
                return ini.RunResult(code, self.output)
        return ini.RunResult(0, "")


def _last_record(target: Path) -> str:
    return sorted((target / "logs").glob("init-*.log"))[-1].read_text(encoding="utf-8")


# --------------------------------------------------------------------------- the manifest
@only_in_the_template
def test_the_real_payload_manifest_has_no_unregistered_file_and_no_dead_rule() -> None:
    assert ini.check_manifest(ROOT) == []


@only_in_the_template
def test_the_adopt_import_scan_names_every_managed_python_file_of_the_real_payload() -> None:
    """``init adopt`` refuses to keep a differing ``.py`` file whose module its import scan cannot name; here every one
    the template ships is named, no two share a name, and none imports by a form the scan reads no further."""
    import init_adopt as ad

    rules = ini.load_manifest(ROOT / "framework-manifest.toml")
    managed = []
    for rel in ini.discover(ROOT):
        rule = ini.classify(rules, rel)
        if rel.endswith(".py") and rule is not None and rule.kind in ("managed", "parametrised"):
            managed.append(rel)
    assert len(managed) > 50  # the tools and their tests
    named, unnamed = ad.module_names(managed)
    assert unnamed == {} and sorted(named) == sorted(managed)
    stems = [Path(rel).stem for rel in managed]
    assert sorted({s for s in stems if stems.count(s) > 1}) == []
    forms = []
    for rel in managed:
        for node in ast.walk(ast.parse((ROOT / rel).read_bytes(), filename=rel)):
            if isinstance(node, ast.ImportFrom) and (node.level or (node.module or "").split(".")[0] == "tools"):
                forms.append(f"{rel}: from {'.' * node.level}{node.module or ''} import")
            elif isinstance(node, ast.Import):
                forms += [f"{rel}: import {a.name}" for a in node.names if a.name.startswith("tools.")]
    assert forms == []


def _loaded_by_path(tree: ast.Module) -> list[str]:
    """The ``.py`` paths a file hands to ``spec_from_file_location`` or ``run_path``, written as string constants there
    or in a module-level name it passes: the strings in source order, joined with ``/``."""
    bound = {
        target.id: node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        index = {"spec_from_file_location": 1, "run_path": 0}.get(name)
        if index is None or len(node.args) <= index:
            continue
        arg = node.args[index]
        arg = bound.get(arg.id, arg) if isinstance(arg, ast.Name) else arg
        strings = sorted(
            (n for n in ast.walk(arg) if isinstance(n, ast.Constant) and isinstance(n.value, str)),
            key=lambda n: (n.lineno, n.col_offset),
        )
        joined = "/".join(n.value for n in strings)
        if joined.endswith(".py"):
            found.append(joined)
    return found


@only_in_the_template
def test_the_adopt_import_scan_reaches_every_managed_file_the_real_payload_loads_by_its_path() -> None:
    """A hook or an example that a test loads by its path is imported by nothing; the scan reaches it through the path
    written there, so a differing one is refused, not kept with the test failing."""
    import init_adopt as ad

    rules = ini.load_manifest(ROOT / "framework-manifest.toml")
    managed = []
    for rel in ini.discover(ROOT):
        rule = ini.classify(rules, rel)
        if rel.endswith(".py") and rule is not None and rule.kind in ("managed", "parametrised"):
            managed.append(rel)
    loaded, reached = set(), set()
    for rel in managed:
        data = (ROOT / rel).read_bytes()
        _, paths = ad.references(rel, data)
        reached |= ad.path_matches(paths, managed) - {rel}
        for written in _loaded_by_path(ast.parse(data, filename=rel)):
            loaded |= {m for m in managed if m == written or m.endswith("/" + written)}
    hook_and_example = {".claude/hooks/no_inline_python.py", "Docs/standards/examples/tool_root_logging.py"}
    assert hook_and_example <= loaded and hook_and_example <= reached
    assert sorted(loaded - reached) == []


def test_check_manifest_finds_an_unregistered_file_and_a_dead_rule(source: Path) -> None:
    _write(source, "stray.txt", "nobody registered me\n")
    problems = ini.check_manifest(source)
    assert any("stray.txt" in p and "no rule" in p for p in problems)
    (source / "tools" / "one.py").unlink()
    (source / "tools" / "two.py").unlink()
    assert any("tools/*.py" in p and "matches no file" in p for p in ini.check_manifest(source))


def test_the_manifest_is_validated(tmp_path: Path) -> None:
    head = '[[rule]]\npattern = "x"\nmodule = "core"\nkind = "managed"\n'
    for bad in (
        '[[rule]]\npattern = "x"\nmodule = "core"\nkind = "weird"\n',
        '[[rule]]\npattern = "x"\nmodule = "nope"\nkind = "managed"\n',
        '[[rule]]\nmodule = "core"\nkind = "managed"\n',
        '[[rule]]\npattern = "/abs"\nmodule = "core"\nkind = "managed"\n',
        '[[rule]]\npattern = "../up"\nmodule = "core"\nkind = "managed"\n',
        '[[rule]]\npattern = "a\\\\b"\nmodule = "core"\nkind = "managed"\n',
        '[[rule]]\npattern = ""\nmodule = "core"\nkind = "managed"\n',
        head + "extra = 1\n",
        'stray = 1\n[[rule]]\npattern = "x"\nmodule = "core"\nkind = "managed"\n',
        "not = [valid",
    ):
        path = tmp_path / "m.toml"
        path.write_text(bad, encoding="utf-8")
        with pytest.raises(ini.ManifestError):
            ini.load_manifest(path)
    with pytest.raises(ini.ManifestError):
        ini.load_manifest(tmp_path / "missing.toml")


def test_junk_is_skipped_at_the_root_only_and_caches_anywhere(source: Path) -> None:
    for rel in ("logs/x.log", ".venv/lib.py", ".git/config", "tools/__pycache__/a.pyc", "tools/.ruff_cache/x"):
        _write(source, rel, "junk\n")
    _write(source, "packages/python/a/.mypy_cache/x.json", "a type checker's cache, written by an editor (#394)\n")
    _write(source, "tools/logs/real.py", "a payload directory that happens to be called logs\n")
    found = ini.discover(source)
    assert "tools/logs/real.py" in found
    skipped = ("logs/", ".venv/", ".git/")
    assert not any(p.startswith(skipped) or "__pycache__" in p or ".ruff_cache" in p for p in found)
    assert not any(".mypy_cache" in p for p in found)


# --------------------------------------------------------------------------- init new
def test_new_writes_each_class_and_skips_modules_that_are_not_on(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    snap = _snapshot(target)
    assert set(snap) == {
        "tools/one.py",
        "tools/two.py",
        "AGENTS.md",
        "pyproject.toml",
        "README.md",
        "framework.toml",
        "framework-manifest.toml",
        "project.json",
        "framework.lock",
    }
    assert snap["tools/one.py"] == b"print('managed one')\n"  # managed: verbatim
    assert snap["AGENTS.md"] == b"# Example Project\n\nBy Ada Example <ada@example.org>; slug example-project.\n"
    assert b'name = "example-project"' in snap["pyproject.toml"]  # the runnable token in a seed
    assert snap["README.md"] == b"# Example Project\n\nBranch main, slug example-project.\n"
    assert fc.load_project(target / "project.json").slug == "example-project"
    assert fc.load_framework(target / "framework.toml").modules["python-uv"] == "on"


def test_the_lock_records_the_version_and_a_line_ending_independent_hash(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    (source / "tools" / "one.py").write_bytes(b"print('a')\r\nprint('b')\r\n")  # a CRLF working copy
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    lock = json.loads((target / "framework.lock").read_text(encoding="utf-8"))
    assert lock["template_version"] == "0.1.0"
    assert lock["files"]["tools/one.py"] == hashlib.sha256(b"print('a')\nprint('b')\n").hexdigest()
    assert (target / "tools" / "one.py").read_bytes() == b"print('a')\nprint('b')\n"  # written with LF
    assert set(lock["files"]) == {"tools/one.py", "tools/two.py", "AGENTS.md", "framework-manifest.toml"}


def test_a_crlf_checkout_of_the_target_is_not_a_difference(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    path = target / "tools" / "one.py"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))  # autocrlf on a Windows checkout
    assert _run(source, target, answers) == 0


def test_a_second_run_changes_no_tracked_file(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    first = _snapshot(target)
    assert _run(source, target, answers) == 0
    assert _snapshot(target) == first
    assert len(list((target / "logs").glob("init-*.log"))) == 2  # the record is excluded from the assertion


def test_seeds_the_project_edits_do_not_make_later_runs_refuse(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    (target / "pyproject.toml").write_text('[project]\nname = "example-project"\ndependencies = ["pytest-cov"]\n')
    (target / "README.md").write_text("rewritten\n")
    assert _run(source, target, answers) == 0  # what `uv add` does on day one
    assert "pytest-cov" in (target / "pyproject.toml").read_text()


def test_dry_run_writes_nothing_and_prints_the_plan(source: Path, answers: Path, tmp_path: Path, capsys) -> None:
    target = tmp_path / "proj"
    assert _run(source, target, answers, "--dry-run") == 0
    assert not target.exists()
    out = capsys.readouterr().out
    assert "tools/one.py" in out and "create" in out
    assert "ux/mock.md" in out and "module ux is planned" in out  # a skipped file is listed with the reason
    assert "dry run" in out.lower()


def test_dry_run_over_a_finished_target_writes_no_record_either(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    before = _snapshot(target, skip_logs=False)
    assert _run(source, target, answers, "--dry-run") == 0
    assert _snapshot(target, skip_logs=False) == before


def test_a_real_run_leaves_a_record_saying_what_it_decided(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    text = _last_record(target)
    assert "tools/one.py" in text and "create" in text and "example-project" in text
    assert "ux/mock.md" in text and "planned" in text  # skipped modules are recorded with the reason
    assert "devblog/lane.md" in text and "off" in text
    assert "wrote framework.lock" in text and text.rstrip().endswith("exit 0")


def test_refused_answers_exit_one_naming_the_field_and_write_nothing(source: Path, tmp_path: Path, capsys) -> None:
    path = tmp_path / "answers.json"
    path.write_text(json.dumps(dict(ANSWERS, slug="Not A Slug")), encoding="utf-8")
    target = tmp_path / "proj"
    assert _run(source, target, path) == 1
    assert "slug" in capsys.readouterr().err
    assert not target.exists()


def test_a_missing_answers_file_exits_one(source: Path, tmp_path: Path, capsys) -> None:
    assert _run(source, tmp_path / "proj", tmp_path / "nope.json") == 1
    assert "nope.json" in capsys.readouterr().err


def test_a_collision_with_an_unrelated_file_is_refused_before_any_write(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    target = tmp_path / "proj"
    _write(target, "tools/one.py", "somebody else's file\n")
    _write(target, "untouched.txt", "keep\n")
    before = _snapshot(target)
    assert _run(source, target, answers) == 1
    assert "tools/one.py" in capsys.readouterr().err
    assert _snapshot(target) == before


def test_a_file_where_a_directory_belongs_is_refused_before_any_write(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    target = tmp_path / "proj"
    _write(target, "tools", "a file named tools\n")
    before = _snapshot(target)
    assert _run(source, target, answers) == 1
    err = capsys.readouterr().err
    assert "tools" in err and "not a directory" in err
    assert _snapshot(target) == before  # nothing else was written first


def test_project_owned_files_are_never_overwritten(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "proj"
    _write(target, "README.md", "my own readme\n")
    assert _run(source, target, answers) == 0
    assert (target / "README.md").read_text(encoding="utf-8") == "my own readme\n"


def test_a_locally_edited_managed_file_is_refused_unless_overridden(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    (target / "tools" / "one.py").write_text("print('edited here')\n", encoding="utf-8")
    assert _run(source, target, answers) == 1
    err = capsys.readouterr().err
    assert "tools/one.py" in err and "differs from the lock" in err
    config = fc.load_framework(target / "framework.toml")
    overridden = fc.FrameworkConfig(
        config.template_version,
        config.modules,
        config.harnesses,
        config.handoff_max_lines,
        (fc.Override("tools/one.py", "pinned to a fork"),),
    )
    (target / "framework.toml").write_text(fc.dump_framework(overridden), encoding="utf-8")
    assert _run(source, target, answers) == 0
    assert (target / "tools" / "one.py").read_text(encoding="utf-8") == "print('edited here')\n"
    (target / "tools" / "one.py").unlink()  # an overridden file that was deleted is recreated, not left missing
    assert _run(source, target, answers) == 0
    assert (target / "tools" / "one.py").read_bytes() == b"print('managed one')\n"


def test_a_changed_payload_file_updates_an_unmodified_managed_file(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    (source / "tools" / "one.py").write_text("print('v2')\n", encoding="utf-8")
    assert _run(source, target, answers) == 0
    assert (target / "tools" / "one.py").read_text(encoding="utf-8") == "print('v2')\n"
    lock = json.loads((target / "framework.lock").read_text(encoding="utf-8"))
    assert lock["files"]["tools/one.py"] == hashlib.sha256(b"print('v2')\n").hexdigest()


def test_a_different_template_version_is_refused(source: Path, answers: Path, tmp_path: Path, capsys) -> None:
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    (source / "framework.toml").write_text(_framework_text().replace("0.1.0", "0.2.0"), encoding="utf-8")
    assert _run(source, target, answers) == 1
    err = capsys.readouterr().err
    assert "0.2.0" in err and "0.1.0" in err


def test_a_corrupt_lock_is_refused_with_a_remedy(source: Path, answers: Path, tmp_path: Path, capsys) -> None:
    target = tmp_path / "proj"
    for bad in ("{not json", "[]", '{"template_version": 3, "files": {}}', '{"template_version": "0.1.0"}'):
        _write(target, "framework.lock", bad)
        assert _run(source, target, answers) == 1
        err = capsys.readouterr().err
        assert "framework.lock" in err and "delete it" in err


def test_changed_answers_over_an_existing_project_are_refused(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    other = tmp_path / "other.json"
    other.write_text(json.dumps(dict(ANSWERS, slug="another-project")), encoding="utf-8")
    assert _run(source, target, other) == 1
    assert "project.json" in capsys.readouterr().err


def test_a_repository_cannot_be_initialised_from_itself_or_into_its_own_payload(
    source: Path, answers: Path, capsys
) -> None:
    assert _run(source, source, answers) == 1
    assert "itself" in capsys.readouterr().err
    assert _run(source, source / "out", answers) == 1
    assert "inside the payload" in capsys.readouterr().err
    assert not (source / "out").exists()


def test_the_payload_may_sit_inside_the_target_for_self_hosting(source: Path, answers: Path, tmp_path: Path) -> None:
    """The template initialises its own root: the payload is a subdirectory of the target."""
    root = tmp_path / "template"
    payload = root / "payload"
    root.mkdir()
    source.rename(payload)
    _write(root, "README.md", "the template's own readme\n")
    assert _run(payload, root, answers) == 0
    assert (root / "README.md").read_text(encoding="utf-8") == "the template's own readme\n"
    assert (root / "tools" / "one.py").exists() and (root / "framework.lock").exists()
    first = _snapshot(root)
    assert _run(payload, root, answers) == 0
    assert _snapshot(root) == first


def test_the_target_must_be_a_directory(source: Path, answers: Path, tmp_path: Path) -> None:
    a_file = tmp_path / "file.txt"
    a_file.write_text("x", encoding="utf-8")
    assert _run(source, a_file, answers) == 1


def test_modules_a_project_turned_on_arrive_and_off_ones_do_not(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "proj"
    _write(target, "framework.toml", _framework_text(ux="on"))  # the project chose ux on before init
    assert _run(source, target, answers) == 0
    assert (target / "ux" / "mock.md").exists() and not (target / "devblog").exists()


def test_a_module_turned_off_after_init_leaves_its_files_and_the_plan_says_so(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    target = tmp_path / "proj"
    _write(target, "framework.toml", _framework_text(ux="on"))
    assert _run(source, target, answers) == 0
    _write(target, "framework.toml", _framework_text(ux="off"))
    assert _run(source, target, answers) == 0
    assert (target / "ux" / "mock.md").exists()
    assert "orphan" in _last_record(target) and "ux/mock.md" in _last_record(target)
    _write(target, "framework.toml", _framework_text(ux="on"))  # and turning it back on is clean again
    assert _run(source, target, answers) == 0


def test_a_module_turned_back_on_over_an_edited_orphan_is_refused_as_unrecorded(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    target = tmp_path / "proj"
    _write(target, "framework.toml", _framework_text(ux="on"))
    assert _run(source, target, answers) == 0
    _write(target, "framework.toml", _framework_text(ux="off"))
    assert _run(source, target, answers) == 0  # the lock drops ux/mock.md; the file stays
    (target / "ux" / "mock.md").write_text("edited while the module was off\n", encoding="utf-8")
    _write(target, "framework.toml", _framework_text(ux="on"))
    assert _run(source, target, answers) == 1
    assert "not recorded in framework.lock" in capsys.readouterr().err


def test_a_file_removed_from_the_payload_is_reported_not_deleted(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    (source / "tools" / "two.py").unlink()
    assert _run(source, target, answers) == 0
    assert (target / "tools" / "two.py").exists()
    lock = json.loads((target / "framework.lock").read_text(encoding="utf-8"))
    assert "tools/two.py" not in lock["files"]
    assert "orphan" in _last_record(target)


# --------------------------------------------------------------------------- tokens
def test_a_value_that_looks_like_a_token_is_not_expanded_again(source: Path, tmp_path: Path) -> None:
    tricky = dict(ANSWERS, name="Ex {{slug}} and {{owner_email}}")
    path = tmp_path / "answers.json"
    path.write_text(json.dumps(tricky), encoding="utf-8")
    target = tmp_path / "proj"
    assert _run(source, target, path) == 0
    assert (target / "README.md").read_text(encoding="utf-8").startswith("# Ex {{slug}} and {{owner_email}}\n")
    assert fc.load_project(target / "project.json").name == "Ex {{slug}} and {{owner_email}}"


def test_an_unknown_token_in_a_template_is_refused(source: Path, answers: Path, tmp_path: Path, capsys) -> None:
    _write(source, "README.md", "# {{name}} {{nmae}}\n")
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 1
    assert "{{nmae}}" in capsys.readouterr().err
    assert not target.exists()


def test_backslashes_and_regex_characters_in_values_are_inserted_literally(source: Path, tmp_path: Path) -> None:
    tricky = dict(ANSWERS, name=r"C:\path\1 (a|b)*[x] $1 \g[0]")
    path = tmp_path / "answers.json"
    path.write_text(json.dumps(tricky), encoding="utf-8")
    target = tmp_path / "proj"
    assert _run(source, target, path) == 0
    assert (target / "README.md").read_text(encoding="utf-8").startswith(r"# C:\path\1 (a|b)*[x] $1 \g[0]")


def _with_rule(source: Path, pattern: str) -> None:
    """Register ``pattern`` as a project-owned core file in the synthetic payload's manifest."""
    rule = f'\n[[rule]]\npattern = "{pattern}"\nmodule = "core"\nkind = "project-owned"\n'
    _write(source, "framework-manifest.toml", MANIFEST + rule)


def test_today_is_a_token_in_content_and_in_paths_and_the_lock_keeps_it(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    _write(source, "journal/{{today}}-session-01.md", "# Session 01 - {{today}}\n")
    _with_rule(source, "journal/*")
    target = tmp_path / "proj"
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    assert ini.main(argv, source=source, today="2026-10-10") == 0
    seeded = target / "journal" / "2026-10-10-session-01.md"
    assert seeded.read_text(encoding="utf-8") == "# Session 01 - 2026-10-10\n"
    lock = json.loads((target / "framework.lock").read_text(encoding="utf-8"))
    assert lock["initialised"] == "2026-10-10"
    first = _snapshot(target)
    # a re-run on another day neither seeds a second dated file nor changes the lock
    assert ini.main(argv, source=source, today="2026-11-02") == 0
    assert _snapshot(target) == first
    assert not (target / "journal" / "2026-11-02-session-01.md").exists()


class _LocalBehindUtc(datetime.datetime):
    """A clock at 2026-01-02 01:00 UTC whose local date is still 2026-01-01 (an evening in the Americas)."""

    @classmethod
    def now(cls, tz=None):  # noqa: ANN001, ANN206 - the signature datetime.now has
        return cls(2026, 1, 2, 1, 0, tzinfo=tz) if tz is not None else cls(2026, 1, 1, 19, 0)


class _LocalDate(datetime.date):
    @classmethod
    def today(cls):  # noqa: ANN206 - the signature date.today has
        return cls(2026, 1, 1)


def test_the_default_day_is_the_utc_day_and_a_bad_recorded_day_is_a_corrupt_lock(
    source: Path, answers: Path, tmp_path: Path, capsys, monkeypatch
) -> None:
    """Every record date is the UTC day (ADR-004, ledger P-11; issue #119), never the machine's local date."""
    clock = types.SimpleNamespace(date=_LocalDate, datetime=_LocalBehindUtc, UTC=datetime.UTC)
    monkeypatch.setattr(ini, "_dt", clock)
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    lock = json.loads((target / "framework.lock").read_text(encoding="utf-8"))
    assert lock["initialised"] == "2026-01-02"
    monkeypatch.undo()
    lock["initialised"] = "yesterday"
    (target / "framework.lock").write_text(json.dumps(lock), encoding="utf-8")
    assert _run(source, target, answers) == 1
    assert "initialised" in capsys.readouterr().err


def test_an_unknown_token_in_a_payload_path_is_refused(source: Path, answers: Path, tmp_path: Path, capsys) -> None:
    _write(source, "notes/{{tdoay}}.md", "x\n")
    _with_rule(source, "notes/*")
    assert _run(source, tmp_path / "proj", answers) == 1
    assert "{{tdoay}}" in capsys.readouterr().err


def test_a_value_token_in_a_payload_path_is_refused_so_a_path_cannot_escape(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    _write(source, "docs/{{owner_name}}.md", "x\n")
    _with_rule(source, "docs/*")
    tricky = dict(ANSWERS, owner={"name": "..\\..\\escape", "email": "ada@example.org"})
    path = tmp_path / "answers.json"
    path.write_text(json.dumps(tricky), encoding="utf-8")
    assert _run(source, tmp_path / "proj", path) == 1
    assert "only {{today}} may appear in a payload path" in capsys.readouterr().err
    assert not (tmp_path / "escape.md").exists() and not (tmp_path / "proj").exists()


def test_a_token_in_a_managed_files_path_or_in_a_directory_name_is_refused(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    _write(source, "tools/x-{{today}}.py", "x = 1\n")  # managed by the tools/*.py rule
    assert _run(source, tmp_path / "a", answers) == 1
    assert "never in a managed file" in capsys.readouterr().err
    (source / "tools" / "x-{{today}}.py").unlink()
    _write(source, "{{today}}/note.md", "x\n")
    _with_rule(source, "*/note.md")
    assert _run(source, tmp_path / "b", answers) == 1
    assert "in the file name only" in capsys.readouterr().err


def test_an_impossible_day_is_refused_wherever_it_comes_from(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    argv = ["new", "--answers", str(answers), "--target", str(tmp_path / "a"), "--no-sync", "--no-checks"]
    assert ini.main(argv, source=source, today="2026-13-45") == 1
    assert "today" in capsys.readouterr().err and not (tmp_path / "a").exists()
    target = tmp_path / "b"
    assert _run(source, target, answers) == 0
    lock = json.loads((target / "framework.lock").read_text(encoding="utf-8"))
    lock["initialised"] = "2026-13-45"
    (target / "framework.lock").write_text(json.dumps(lock), encoding="utf-8")
    assert _run(source, target, answers) == 1
    assert "initialised" in capsys.readouterr().err


def test_a_lost_or_older_lock_cannot_seed_a_second_dated_file(source: Path, answers: Path, tmp_path: Path) -> None:
    _write(source, "journal/{{today}}-session-01.md", "# Session 01 - {{today}}\n")
    _with_rule(source, "journal/*")
    target = tmp_path / "proj"
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    assert ini.main(argv, source=source, today="2026-10-10") == 0
    lock = json.loads((target / "framework.lock").read_text(encoding="utf-8"))
    del lock["initialised"]  # an older lock without the field
    (target / "framework.lock").write_text(json.dumps(lock), encoding="utf-8")
    assert ini.main(argv, source=source, today="2026-11-02") == 0
    recovered = json.loads((target / "framework.lock").read_text(encoding="utf-8"))
    assert recovered["initialised"] == "2026-10-10"  # the day in the retained file's name, not the day of this run
    (target / "framework.lock").unlink()  # the documented recovery: delete a bad lock
    assert ini.main(argv, source=source, today="2026-12-01") == 0
    assert [p.name for p in (target / "journal").iterdir()] == ["2026-10-10-session-01.md"]
    recovered = json.loads((target / "framework.lock").read_text(encoding="utf-8"))
    assert recovered["initialised"] == "2026-10-10"
    assert "initialised 2026-10-10" in _last_record(target)


def test_a_dated_file_under_another_day_than_the_lock_still_blocks_a_second_seed(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    _write(source, "journal/{{today}}-session-01.md", "# Session 01 - {{today}}\n")
    _with_rule(source, "journal/*")
    target = tmp_path / "proj"
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    assert ini.main(argv, source=source, today="2026-10-10") == 0
    (target / "journal" / "2026-10-10-session-01.md").rename(target / "journal" / "2026-10-09-session-01.md")
    assert ini.main(argv, source=source, today="2026-11-02") == 0  # the lock says 2026-10-10; the file says 2026-10-09
    assert [p.name for p in (target / "journal").iterdir()] == ["2026-10-09-session-01.md"]
    assert "earlier dated file" in _last_record(target)


def test_the_earliest_of_several_dated_seeds_gives_the_recovered_day(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    _write(source, "journal/{{today}}-session-01.md", "# Session 01 - {{today}}\n")
    _with_rule(source, "journal/*")
    target = tmp_path / "proj"
    _write(target, "journal/2026-09-03-session-01.md", "older\n")
    _write(target, "journal/2026-08-30-session-01.md", "oldest\n")
    _write(target, "journal/2026-09-03-session-02.md", "not the seeded shape\n")
    _write(target, "journal/2026-00-10-session-01.md", "an impossible day sorts first but is not a day\n")
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    assert ini.main(argv, source=source, today="2026-12-01") == 0
    assert json.loads((target / "framework.lock").read_text(encoding="utf-8"))["initialised"] == "2026-08-30"


def test_malformed_braces_in_a_payload_path_are_refused(source: Path, answers: Path, tmp_path: Path, capsys) -> None:
    for index, name in enumerate(["{{today.foo}}.md", "x}}.md", "{{today}}{{.md", "{today}}.md"]):
        for leftover in (source / "notes").glob("*") if (source / "notes").exists() else []:
            leftover.unlink()
        _write(source, f"notes/{name}", "x\n")
        _with_rule(source, "notes/*")
        assert _run(source, tmp_path / f"p{index}", answers) == 1, name
        assert "only {{today}} may appear in a payload path" in capsys.readouterr().err
        assert not (tmp_path / f"p{index}").exists()


def test_the_template_version_is_a_token_and_the_record_names_the_day(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    _write(source, "README.md", "# {{name}}\n\nMade from template {{template_version}}.\n")
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    assert (target / "README.md").read_text(encoding="utf-8").endswith("Made from template 0.1.0.\n")
    assert f"initialised {ini._dt.datetime.now(ini._dt.UTC).date().isoformat()}" in _last_record(target)


def test_init_new_needs_the_journal_when_the_payload_seeds_one(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    rule = '\n[[rule]]\npattern = "journal/*"\nmodule = "journal"\nkind = "project-owned"\n'
    _write(source, "framework-manifest.toml", MANIFEST + rule)
    _write(source, "journal/README.md", "# Journal\n")
    for state in ("off", "planned"):
        _write(source, "framework.toml", _framework_text(journal=state))
        assert _run(source, tmp_path / state, answers) == 1
        assert "modules.journal" in capsys.readouterr().err and not (tmp_path / state).exists()
    _write(source, "framework.toml", _framework_text(journal="on"))
    assert _run(source, tmp_path / "on", answers) == 0
    assert (tmp_path / "on" / "journal" / "README.md").exists()


# --------------------------------------------------------------------------- the end of a run, and failures
def test_sync_and_the_checks_run_in_the_target_and_a_failure_exits_two(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    _write(source, "tools/check.py", "# the gate\n")
    target = tmp_path / "proj"
    ok = _Runner()
    args = ["new", "--answers", str(answers), "--target", str(target)]
    assert ini.main(args, source=source, runner=ok) == 0
    assert [c[0][:2] for c in ok.calls] == [["uv", "sync"], ["uv", "run"]]
    assert all(c[1] == target for c in ok.calls) and "tools/check.py" in " ".join(ok.calls[1][0])

    failing_check = _Runner({"check.py": 1}, output="line one\nFAILED: the gate said no\n")
    assert ini.main(args, source=source, runner=failing_check) == 2
    record = _last_record(target)
    assert "tools/check.py exited 1" in record and "FAILED: the gate said no" in record  # the output is in the record

    failing_sync = _Runner({"sync": 1}, output="resolution failed\n")
    assert ini.main(args, source=source, runner=failing_sync) == 2
    assert len(failing_sync.calls) == 1  # the checks do not run on a repository that did not sync
    record = _last_record(target)
    assert "the gate was not run: uv sync failed" in record and "resolution failed" in record


def test_without_a_gate_script_there_is_nothing_to_run_and_the_record_says_so(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    runner = _Runner()
    target = tmp_path / "proj"
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync"]
    assert ini.main(argv, source=source, runner=runner, probe=_no_harness) == 0
    assert runner.calls == []
    assert "no tools/check.py" in _last_record(target)


def test_a_missing_uv_is_reported_as_such(tmp_path: Path) -> None:
    result = ini._default_runner(["definitely-not-a-program-xyz"], tmp_path)
    assert result.code == 127 and "could not start" in result.output and "PATH" in result.output


def test_the_default_runner_returns_what_the_command_printed(tmp_path: Path, capsys) -> None:
    result = ini._default_runner([sys.executable, "-c", "print('hello from the child')"], tmp_path)
    assert result.code == 0 and "hello from the child" in result.output
    assert "hello from the child" in capsys.readouterr().out


def test_a_failure_while_writing_exits_two_leaves_a_record_and_no_lock_and_a_rerun_recovers(
    source: Path, answers: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    target = tmp_path / "proj"
    real = ini.write_atomic
    calls = {"n": 0}

    def flaky(dest: Path, data: bytes, **kwargs) -> None:
        calls["n"] += 1
        if calls["n"] == 3:
            raise PermissionError("denied")
        real(dest, data, **kwargs)

    monkeypatch.setattr(ini, "write_atomic", flaky)
    assert _run(source, target, answers) == 2
    assert "denied" in capsys.readouterr().err
    assert not (target / "framework.lock").exists()  # the lock is written last
    assert not list(target.rglob("*.init-tmp"))
    text = _last_record(target)
    assert "FAILED while writing" in text and "denied" in text and text.rstrip().endswith("exit 2")
    monkeypatch.setattr(ini, "write_atomic", real)
    assert _run(source, target, answers) == 0  # a re-run recovers
    assert (target / "framework.lock").exists()


@pytest.mark.parametrize("name", ["framework.lock", "project.json", "logs"])
def test_the_wrong_kind_of_path_where_a_generated_file_or_the_record_goes_is_refused_before_any_write(
    source: Path, answers: Path, tmp_path: Path, capsys, name: str
) -> None:
    """A directory named like a generated file, or a plain file named logs (the record's directory)."""
    target = tmp_path / "proj"
    target.mkdir()
    if name == "logs":
        (target / name).write_text("a file, not a directory", encoding="utf-8")
    else:
        (target / name).mkdir()
    before = sorted(p.relative_to(target).as_posix() for p in target.rglob("*"))
    assert _run(source, target, answers) == 1
    assert name in capsys.readouterr().err
    assert sorted(p.relative_to(target).as_posix() for p in target.rglob("*")) == before  # nothing else was written


def test_a_lock_with_a_malformed_entry_is_a_corrupt_lock_not_an_edited_file(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    target = tmp_path / "proj"
    good = "a" * 64
    for entry in ("null", "123", '"short"', f'"{"A" * 64}"', f'"{good}x"', "[]"):
        _write(target, "framework.lock", f'{{"template_version": "0.1.0", "files": {{"tools/one.py": {entry}}}}}')
        assert _run(source, target, answers) == 1
        err = capsys.readouterr().err
        assert "framework.lock" in err and "SHA-256" in err and "differs from the lock" not in err


def test_a_temporary_file_never_clobbers_an_unrelated_file_and_names_are_unique(tmp_path: Path) -> None:
    dest = tmp_path / "out.txt"
    unrelated = tmp_path / "out.txt.init-tmp"  # the old fixed temporary name
    unrelated.write_text("somebody else's file", encoding="utf-8")
    ini.write_atomic(dest, b"data")
    assert dest.read_bytes() == b"data" and unrelated.read_text(encoding="utf-8") == "somebody else's file"
    seen = set()
    real_mkstemp = ini.tempfile.mkstemp

    def spy(*args, **kwargs):
        descriptor, name = real_mkstemp(*args, **kwargs)
        seen.add(name)
        return descriptor, name

    ini.tempfile.mkstemp = spy
    try:
        for _ in range(5):
            ini.write_atomic(dest, b"again")
    finally:
        ini.tempfile.mkstemp = real_mkstemp
    assert len(seen) == 5 and not [p for p in tmp_path.iterdir() if p.name not in ("out.txt", "out.txt.init-tmp")]


def test_a_record_that_cannot_be_written_does_not_replace_the_outcome(
    source: Path, answers: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    def refuse(target: Path, lines: list[str]) -> Path:
        raise PermissionError("logs is read-only")

    monkeypatch.setattr(ini, "_record", refuse)
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0  # the repository was written; the missing record is a warning
    assert "record could not be written" in capsys.readouterr().err
    assert (target / "framework.lock").exists()
    failing = _Runner({"sync": 1})
    argv = ["new", "--answers", str(answers), "--target", str(tmp_path / "proj2"), "--no-checks"]
    assert ini.main(argv, source=source, runner=failing) == 2  # a real failure is still exit 2


def test_an_atomic_write_leaves_no_temporary_file_and_replaces_in_place(tmp_path: Path, monkeypatch) -> None:
    dest = tmp_path / "a" / "b.txt"
    ini.write_atomic(dest, b"one")
    ini.write_atomic(dest, b"two")
    assert dest.read_bytes() == b"two" and not list(tmp_path.rglob("*.init-tmp"))

    def boom(src, dst):
        raise OSError("replace failed")

    monkeypatch.setattr(ini.os, "replace", boom)
    with pytest.raises(OSError):
        ini.write_atomic(dest, b"three")
    assert dest.read_bytes() == b"two" and not list(tmp_path.rglob("*.init-tmp"))


# ---- #475's part 1: on Windows, a file held for a moment (an indexer, an antivirus) refuses the rename


def _refusing_replace(monkeypatch, refusals: int, error: type[OSError] = PermissionError) -> dict[str, list]:
    """``os.replace`` refuses ``refusals`` times with ``error``, then renames; the calls and the waits are counted."""
    real = ini.os.replace
    seen: dict[str, list] = {"calls": [], "waits": []}

    def replace(src, dst):
        seen["calls"].append(dst)
        if len(seen["calls"]) <= refusals:
            raise error(13, "Access is denied", str(dst))
        real(src, dst)

    monkeypatch.setattr(ini.os, "replace", replace)
    monkeypatch.setattr(ini, "_sleep", seen["waits"].append)
    return seen


def test_on_windows_a_refused_rename_is_tried_again_until_it_succeeds(tmp_path: Path, monkeypatch) -> None:
    dest = tmp_path / "out.txt"
    dest.write_bytes(b"old")
    monkeypatch.setattr(ini, "_RETRY_REPLACE", True)
    seen = _refusing_replace(monkeypatch, refusals=ini._REPLACE_ATTEMPTS - 1)
    ini.write_atomic(dest, b"new")
    assert dest.read_bytes() == b"new" and not list(tmp_path.rglob("*.init-tmp"))
    assert len(seen["calls"]) == ini._REPLACE_ATTEMPTS
    first = ini._REPLACE_FIRST_WAIT
    assert seen["waits"] == [first * 2**i for i in range(ini._REPLACE_ATTEMPTS - 1)]  # doubled after each refusal
    assert sum(seen["waits"]) < 1  # the comment's bound: under a second of waiting in all


def test_on_windows_a_rename_refused_every_time_raises_its_error_and_leaves_the_old_file(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    dest = tmp_path / "out.txt"
    dest.write_bytes(b"old")
    monkeypatch.setattr(ini, "_RETRY_REPLACE", True)
    seen = _refusing_replace(monkeypatch, refusals=ini._REPLACE_ATTEMPTS)
    with caplog.at_level("WARNING", logger=ini._MODULE_NAME), pytest.raises(PermissionError, match="Access is denied"):
        ini.write_atomic(dest, b"new")
    assert len(seen["calls"]) == ini._REPLACE_ATTEMPTS  # never more than the limit
    assert f"still refused after {ini._REPLACE_ATTEMPTS} tries" in caplog.text  # the giving up is said
    assert dest.read_bytes() == b"old" and not list(tmp_path.rglob("*.init-tmp"))


def test_off_windows_a_refused_rename_is_a_refusal_at_once(tmp_path: Path, monkeypatch) -> None:
    dest = tmp_path / "out.txt"
    monkeypatch.setattr(ini, "_RETRY_REPLACE", False)
    seen = _refusing_replace(monkeypatch, refusals=1)
    with pytest.raises(PermissionError):
        ini.write_atomic(dest, b"new")
    assert len(seen["calls"]) == 1 and seen["waits"] == [] and not dest.exists()


def test_on_windows_only_a_permission_error_is_tried_again(tmp_path: Path, monkeypatch) -> None:
    dest = tmp_path / "out.txt"
    monkeypatch.setattr(ini, "_RETRY_REPLACE", True)
    seen = _refusing_replace(monkeypatch, refusals=1, error=FileNotFoundError)
    with pytest.raises(FileNotFoundError):
        ini.write_atomic(dest, b"new")
    assert len(seen["calls"]) == 1 and seen["waits"] == []


@pytest.mark.skipif(sys.platform != "win32", reason="a file held open refuses a rename over it only on Windows")
@pytest.mark.parametrize("released", [True, False])
def test_on_windows_a_file_held_open_is_replaced_once_its_holder_lets_go(
    tmp_path: Path, monkeypatch, released: bool
) -> None:
    """The real refusal, no ``os.replace`` stand-in: the holder lets go at the first wait, or never (the control)."""
    dest = tmp_path / "out.txt"
    dest.write_bytes(b"old")
    holder = open(dest, "rb")  # noqa: SIM115 - held across the write on purpose
    waits: list[float] = []

    def wait(seconds: float) -> None:
        waits.append(seconds)
        if released:
            holder.close()

    monkeypatch.setattr(ini, "_sleep", wait)
    try:
        if released:
            ini.write_atomic(dest, b"new")
            assert dest.read_bytes() == b"new" and len(waits) == 1
        else:
            with pytest.raises(PermissionError):
                ini.write_atomic(dest, b"new")
            assert len(waits) == ini._REPLACE_ATTEMPTS - 1
    finally:
        holder.close()
    assert not list(tmp_path.rglob("*.init-tmp"))
    if not released:
        assert dest.read_bytes() == b"old"


# ---- #585: a failed rename's error is the one raised, and its temporary file is removed, whatever the cleanup meets


def test_a_read_only_destination_s_refused_rename_raises_its_own_error_and_leaves_no_temporary_file(
    tmp_path: Path, monkeypatch
) -> None:
    """The temporary file takes the destination's mode, so on Windows it was read-only too, and its ``unlink`` raised a
    second error that hid the rename's and left the file behind."""
    dest = tmp_path / "out.txt"
    dest.write_bytes(b"old")
    dest.chmod(0o444)
    monkeypatch.setattr(ini, "_RETRY_REPLACE", False)

    def refused(src, dst):
        raise PermissionError(13, "the rename was refused", str(dst))

    monkeypatch.setattr(ini.os, "replace", refused)
    try:
        with pytest.raises(PermissionError, match="the rename was refused"):
            ini.write_atomic(dest, b"new")
        assert not list(tmp_path.rglob("*.init-tmp"))
        assert dest.read_bytes() == b"old"
    finally:
        dest.chmod(0o644)


def test_a_temporary_file_that_cannot_be_removed_is_logged_and_the_first_error_is_still_raised(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    dest = tmp_path / "out.txt"
    dest.write_bytes(b"old")
    dest.chmod(0o444)  # the temporary file takes this mode: read-only and held
    monkeypatch.setattr(ini, "_RETRY_REPLACE", False)

    def refused(src, dst):
        raise PermissionError(13, "the rename was refused", str(dst))

    def held(self, missing_ok=False):
        raise PermissionError(32, "the temporary file is held", str(self))

    monkeypatch.setattr(ini.os, "replace", refused)
    monkeypatch.setattr(ini.Path, "unlink", held)
    try:
        with caplog.at_level("WARNING", logger=ini._MODULE_NAME), pytest.raises(PermissionError) as raised:
            ini.write_atomic(dest, b"new")
        assert "the rename was refused" in str(raised.value)
        assert "could not be removed" in caplog.text and "the temporary file is held" in caplog.text
        (leftover,) = tmp_path.glob("*.init-tmp")
        assert ini.os.access(leftover, ini.os.W_OK)  # left writable, so the rollback's own removal can succeed
    finally:
        monkeypatch.undo()
        dest.chmod(0o644)
        for leftover in tmp_path.glob("*.init-tmp"):
            leftover.unlink()


@pytest.mark.parametrize("create_only", [True, False])
def test_a_temporary_file_left_after_a_written_file_fails_the_write_and_only_then(
    tmp_path: Path, monkeypatch, create_only: bool
) -> None:
    """With nothing in flight the removal's failure is the write's, as before #585: a stray temporary file
    (create_only's hard link to the new file) is never left behind a warning (round 1). A plain write renames its
    temporary file away, so nothing is left and the same refusal is never met (round 2: the twin)."""
    dest = tmp_path / "out.txt"
    real = ini.Path.unlink

    def held_while_there(self, missing_ok=False):
        if self.name.endswith(".init-tmp") and self.exists():
            raise PermissionError(32, "the temporary file is held", str(self))
        real(self, missing_ok=missing_ok)

    monkeypatch.setattr(ini.Path, "unlink", held_while_there)
    if create_only:
        with pytest.raises(ini.PublishedError, match="the temporary file is held") as raised:  # #588: says it wrote
            ini.write_atomic(dest, b"new", create_only=True)
        assert isinstance(raised.value.__cause__, PermissionError)
    else:
        ini.write_atomic(dest, b"new")
    assert dest.read_bytes() == b"new"  # the file was published either way
    monkeypatch.undo()
    assert len(list(tmp_path.glob("*.init-tmp"))) == (1 if create_only else 0)


def test_on_windows_a_create_only_rename_refused_is_never_tried_again_so_a_file_made_since_is_kept(
    tmp_path: Path, monkeypatch
) -> None:
    """Where links are not available, create_only checks the name is free and renames: a refusal there most likely
    means a file appeared since and is held, and trying again would replace it (round 1's review)."""
    dest = tmp_path / "out.txt"
    monkeypatch.setattr(ini, "_RETRY_REPLACE", True)

    def no_link(src, dst):
        raise OSError("links are not available here")

    real = ini.os.replace
    calls: list[str] = []
    waits: list[float] = []

    def appears_and_is_held(src, dst):
        calls.append(str(dst))
        if len(calls) == 1:
            Path(dst).write_bytes(b"somebody's file, made after the plan")
            raise PermissionError(13, "Access is denied", str(dst))
        real(src, dst)

    monkeypatch.setattr(ini.os, "link", no_link)
    monkeypatch.setattr(ini.os, "replace", appears_and_is_held)
    monkeypatch.setattr(ini, "_sleep", waits.append)
    with pytest.raises(PermissionError):
        ini.write_atomic(dest, b"new", create_only=True)
    assert dest.read_bytes() == b"somebody's file, made after the plan"
    assert len(calls) == 1 and waits == [] and not list(tmp_path.rglob("*.init-tmp"))


# --------------------------------------------------------------------------- the owner's login and the roster
def _with_login(tmp_path: Path, login: str = "ada") -> Path:
    path = tmp_path / "answers-login.json"
    path.write_text(json.dumps({**ANSWERS, "owner": {**ANSWERS["owner"], "login": login}}), encoding="utf-8")
    return path


def test_a_login_seeds_the_owner_on_the_roster_of_a_new_framework_toml(source: Path, tmp_path: Path) -> None:
    target = tmp_path / "made"
    assert _run(source, target, _with_login(tmp_path)) == 0
    text = (target / "framework.toml").read_text(encoding="utf-8")
    assert text.endswith(
        '\n[[people]]\nlogin = "ada"\nname = "Ada Example"\nrole = "owner"\nemails = ["ada@example.org"]\n'
    )
    config = fc.load_framework(target / "framework.toml")
    assert [(p.login, p.name, p.role, p.emails) for p in config.people] == [
        ("ada", "Ada Example", "owner", ("ada@example.org",))
    ]
    assert json.loads((target / "project.json").read_text(encoding="utf-8"))["owner"]["login"] == "ada"
    assert "framework.toml" not in json.loads((target / "framework.lock").read_text(encoding="utf-8"))["files"]
    record = next((target / "logs").glob("init-*.log")).read_text(encoding="utf-8")
    assert "the owner, @ada, seeded on the roster" in record


def test_without_a_login_there_is_no_roster_and_the_record_says_so(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "made"
    assert _run(source, target, answers) == 0
    assert "[[people]]" not in (target / "framework.toml").read_text(encoding="utf-8")
    assert "login" not in json.loads((target / "project.json").read_text(encoding="utf-8"))["owner"]
    record = next((target / "logs").glob("init-*.log")).read_text(encoding="utf-8")
    assert "no login: no roster" in record


def test_an_existing_framework_toml_is_kept_and_no_roster_is_seeded(source: Path, tmp_path: Path) -> None:
    target = tmp_path / "made"
    target.mkdir()
    (target / "framework.toml").write_text(_framework_text(), encoding="utf-8")
    before = (target / "framework.toml").read_bytes()
    assert _run(source, target, _with_login(tmp_path)) == 0
    assert (target / "framework.toml").read_bytes() == before
    record = next((target / "logs").glob("init-*.log")).read_text(encoding="utf-8")
    assert "keep" in record and "no roster seeded (add the owner's row by hand)" in record


def test_a_rerun_with_a_login_changes_nothing(source: Path, tmp_path: Path) -> None:
    target, answers = tmp_path / "made", _with_login(tmp_path)
    assert _run(source, target, answers) == 0
    before = _snapshot(target)
    assert _run(source, target, answers) == 0
    assert _snapshot(target) == before
    record = _last_record(target)
    assert "framework.toml kept; @ada is on its roster" in record
    assert "by hand" not in record  # the row is there: nothing to add


def _with_roster(*logins: str) -> str:
    rows = [fc.dump_person(fc.Person(login, login.title(), "owner", ())) for login in logins]
    return _framework_text() + "".join("\n" + row for row in rows)


@pytest.mark.parametrize(
    ("answers_login", "roster", "expected"),
    [
        (None, ("bob",), "framework.toml kept; its roster is its own"),
        (
            "ada",
            ("bob",),
            "framework.toml kept; its roster is its own (@ada is not on it: add the owner's row by hand)",
        ),
        ("ada", ("Ada", "bob"), "framework.toml kept; @ada is on its roster"),  # logins compare ignoring case
        (None, (), "no login: no roster"),
    ],
)
def test_a_kept_framework_toml_is_described_by_its_own_roster(
    source: Path, answers: Path, tmp_path: Path, answers_login, roster, expected: str
) -> None:
    target = tmp_path / "made"
    target.mkdir()
    (target / "framework.toml").write_text(_with_roster(*roster), encoding="utf-8")
    before = (target / "framework.toml").read_bytes()
    assert _run(source, target, _with_login(tmp_path, answers_login) if answers_login else answers) == 0
    assert (target / "framework.toml").read_bytes() == before
    record = _last_record(target)
    assert expected in record
    if roster:
        assert "no login: no roster" not in record  # a roster is there, login or not


def test_the_plan_seeds_no_roster_unless_asked(source: Path, tmp_path: Path) -> None:
    """``adopt`` and the sync check call ``plan_new`` without asking: a login in their answers seeds nothing."""
    project = fc.load_answers(_with_login(tmp_path))
    plan = ini.plan_new(source, tmp_path / "made", project, "2026-10-16")
    assert b"[[people]]" not in plan.contents["framework.toml"]
    seeded = ini.plan_new(source, tmp_path / "made", project, "2026-10-16", seed_roster=True)
    assert b"[[people]]" in seeded.contents["framework.toml"]


# --------------------------------------------------------------------------- prompts
def test_prompts_build_the_answers_with_defaults() -> None:
    replies = iter(["Example Project", "", "Ada Example", "ada@example.org", "", "", "", "acme, internal"])
    asked: list[str] = []

    def ask(prompt: str) -> str:
        asked.append(prompt)
        return next(replies)

    project = ini.prompt_answers(ask, lambda text: None)
    assert project.slug == "example-project" and project.default_branch == "main" and project.signoff is True
    assert project.hygiene == ("acme", "internal")
    assert project.owner.login is None  # empty: no login, no roster
    assert len(asked) == 8
    assert asked[4] == "Owner's GitHub login (empty: no roster): "  # after the email, with no default


def test_a_prompt_reasks_until_the_answer_is_valid() -> None:
    replies = iter(
        ["Example", "Bad Slug", "example", "Ada", "not-an-email", "ada@example.org", "-bad-", "ada", "", "n", ""]
    )
    said: list[str] = []
    project = ini.prompt_answers(lambda prompt: next(replies), said.append)
    assert project.slug == "example" and project.owner.email == "ada@example.org" and project.signoff is False
    assert project.owner.login == "ada"
    assert any("slug" in line for line in said) and any("owner.email" in line for line in said)
    assert any("owner.login" in line for line in said)


def test_a_mistyped_signoff_answer_is_reasked_not_read_as_no() -> None:
    replies = iter(["Example", "", "Ada", "ada@example.org", "", "", "yse", "Y", ""])
    said: list[str] = []
    project = ini.prompt_answers(lambda prompt: next(replies), said.append)
    assert project.signoff is True and any("answer y or n" in line for line in said)
    for reply, expected in (("yes", True), ("TRUE", True), ("no", False), ("False", False)):
        assert ini._yes_no(reply) is expected


def test_input_ending_during_the_questions_exits_one(source: Path, tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)

    def eof(prompt: str) -> str:
        raise EOFError

    args = ini.argparse.Namespace(
        answers=None, target=str(tmp_path / "proj"), dry_run=False, no_sync=True, no_checks=True
    )
    assert ini.run_new(args, source, _Runner(), print, lambda t: print(t, file=sys.stderr), eof) == 1
    assert "not answered" in capsys.readouterr().err
    assert not (tmp_path / "proj").exists()


def test_without_answers_and_without_a_terminal_it_exits_one(source: Path, tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert ini.main(["new", "--target", str(tmp_path / "proj"), "--no-sync", "--no-checks"], source=source) == 1
    assert "--answers" in capsys.readouterr().err


def test_a_broken_payload_is_reported_as_a_template_bug(source: Path, answers: Path, tmp_path: Path, capsys) -> None:
    (source / "framework-manifest.toml").write_text("not = [valid", encoding="utf-8")
    assert _run(source, tmp_path / "proj", answers) == 1
    assert "template bug" in capsys.readouterr().err


def test_target_is_required_and_a_bare_command_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as caught:
        ini.main([])
    assert caught.value.code != 0
    with pytest.raises(SystemExit) as caught:
        ini.main(["new", "--no-sync"])
    assert caught.value.code != 0


# --------------------------------------------------------------------------- the real payload
@only_in_the_template
def test_the_real_payload_initialises_a_repository_and_is_stable(answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "proj"
    assert _run(ROOT, target, answers) == 0
    snap = _snapshot(target)
    root_lines = snap["pyproject.toml"].decode("utf-8").splitlines()
    assert "[tool.uv.workspace]" in root_lines and "[project]" not in root_lines  # a virtual root
    app = "apps/example-project"
    assert b'name = "example-project"' in snap[f"{app}/pyproject.toml"]
    assert b'example-project = "example_project.cli:main"' in snap[f"{app}/pyproject.toml"]
    assert f"{app}/src/example_project/cli.py" in snap
    assert "packages/python/example-project-core/src/example_project_core/__init__.py" in snap
    assert b'"example_project_core", "example_project"' in snap["framework.toml"]  # [layers] names the real packages
    assert "launchers/example-project.sh" in snap and "launchers/example-project.cmd" in snap
    assert "src/core/__init__.py" not in snap  # no root src/
    rules = ini.load_manifest(ROOT / ini.MANIFEST_NAME)
    for rel, data in snap.items():  # acceptance 3: no placeholder left in a path, or in a file init renders
        assert "your-project-name" not in rel and "your_project_name" not in rel, rel
        rule = ini.classify(rules, rel)
        if rule is not None and rule.kind != "managed":  # a managed file is copied as it is, and may name them
            assert b"your-project-name" not in data and b"your_project_name" not in data, rel
    assert "tools/init.py" in snap and "tools/framework_config.py" in snap and "tests/test_init.py" in snap
    assert _run(ROOT, target, answers) == 0
    assert _snapshot(target) == snap


@only_in_the_template
def test_the_made_members_name_the_owner_as_their_author_and_pass_the_boundary_check(
    answers: Path, tmp_path: Path
) -> None:
    import boundaries as bd

    target = tmp_path / "proj"
    assert _run(ROOT, target, answers) == 0
    members = fc.workspace_members(target)
    assert [m.path for m in members] == ["apps/example-project", "packages/python/example-project-core"]
    assert all(m.authors == (fc.Author("Ada Example", "ada@example.org"),) for m in members)
    assert [str(f) for f in bd.scan_workspace(target, fc.load_framework(target / "framework.toml").layers)] == []


@only_in_the_template
def test_an_owner_name_with_a_quote_and_a_backslash_gives_manifests_that_load(tmp_path: Path) -> None:
    name = 'Ada "A" Back\\slash'
    path = tmp_path / "answers-quoted.json"
    path.write_text(json.dumps({**ANSWERS, "owner": {**ANSWERS["owner"], "name": name}}), encoding="utf-8")
    target = tmp_path / "proj"
    assert _run(ROOT, target, path) == 0
    for member in fc.workspace_members(target):  # each manifest parsed as TOML: a raw quote would not load
        assert member.authors == (fc.Author(name, "ada@example.org"),), member.path


def test_the_toml_render_escapes_a_token_for_a_double_quoted_string() -> None:
    values = {"owner_name": 'A "q" \\ b', "slug": "acme", "package": "acme"}
    rendered = ini._render_text('name = "{{owner_name}}"\nyour-project-name = 1\n', values, toml=True)
    assert rendered == 'name = "A \\"q\\" \\\\ b"\nacme = 1\n'
    assert ini._render_text('"{{owner_name}}"', values, python=True) == '"A \\"q\\" \\\\ b"'  # a .py string
    assert ini._render_text('"{{owner_name}}"', values) == '"A "q" \\ b"'  # elsewhere: as it is


def _misplaced_tokens(text: str) -> list[str]:
    """The ``{{token}}``s of a TOML text that are outside a double-quoted (basic) string and outside a comment.

    A small scanner over the whole text, so a string that spans lines keeps its state (issue #141). A basic string,
    one-line or multi-line (three double quotes), honours its backslash escapes and is where the escape ``init``
    applies is right. A literal string, one-line or multi-line (three single quotes), has no escapes, so a token in
    one is misplaced. A ``#`` outside a string starts a comment, which is prose, to the end of its line."""
    token = re.compile(r"\{\{\w+\}\}")
    misplaced: list[str] = []
    index, state = 0, "code"  # code | comment | basic | ml_basic | literal | ml_literal
    closers = {"basic": '"', "ml_basic": '"""', "literal": "'", "ml_literal": "'''"}
    while index < len(text):
        if state == "comment":
            index = text.find("\n", index)
            if index < 0:
                break
            state = "code"
            continue
        if state in ("basic", "ml_basic") and text[index] == "\\":
            index += 2
            continue
        if state != "code" and text.startswith(closers[state], index):
            index += len(closers[state])
            if state in ("ml_basic", "ml_literal"):  # up to two more quotes are content, not a new string's opening
                for _ in range(2):
                    if text.startswith(closers[state][0], index):
                        index += 1
            state = "code"
            continue
        found = token.match(text, index)
        if found:
            if state not in ("basic", "ml_basic"):
                misplaced.append(found.group(0))
            index = found.end()
            continue
        if state == "code":
            for opener, inside in (('"""', "ml_basic"), ("'''", "ml_literal"), ('"', "basic"), ("'", "literal")):
                if text.startswith(opener, index):
                    state = inside
                    index += len(opener)
                    break
            else:
                state = "comment" if text[index] == "#" else "code"
                index += 1
            continue
        index += 1
    return misplaced


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('name = "{{owner_name}}"', []),
        ('authors = [{ name = "{{owner_name}}", email = "{{owner_email}}" }]', []),
        ("# the tokens: {{slug}}, {{owner_name}}", []),
        ('x = "a" # {{slug}}', []),
        ("x = {{slug}}", ["{{slug}}"]),
        ("x = '{{owner_name}}'", ["{{owner_name}}"]),  # a literal string: the escape would be wrong there
        ('x = "a \\" b" {{slug}}', ["{{slug}}"]),  # an escaped quote does not end the string
        ("your-project-name = 1", []),  # a placeholder may be a bare key
        # issue #141: a multi-line literal, and a token on a later line of a multi-line string
        ("x = '''don't \"{{owner_name}}\"'''", ["{{owner_name}}"]),
        ("x = '''\nfirst\n{{owner_name}}\n'''", ["{{owner_name}}"]),
        ('x = """\nfirst\n{{owner_name}}\n"""', []),  # a multi-line basic string escapes like a one-line one
        ('x = """a\nb"""\ny = {{slug}}', ["{{slug}}"]),  # the string ended; the next line is code again
        ("# a comment\nx = {{slug}}", ["{{slug}}"]),  # a comment ends at its line
        ('x = """a""""\ny = {{slug}}', ["{{slug}}"]),  # a quote before the closing three is content
        ('x = """a"""""\ny = "{{slug}}"', []),  # two quotes before it, then a basic string
    ],
)
def test_the_placement_scanner_reads_toml_strings_and_comments(text: str, expected: list[str]) -> None:
    assert _misplaced_tokens(text) == expected


def _misplaced_python_tokens(text: str) -> list[str]:
    """The ``{{token}}``s of a Python text that are outside a double-quoted, non-raw string literal, read with Python's
    own tokenizer: only there is the escape ``init`` applies to a ``.py`` file right (issue #127)."""
    token = re.compile(r"\{\{\w+\}\}")
    placed: list[tuple[int, int, int, int]] = []
    for item in tokenize.generate_tokens(io.StringIO(text).readline):
        prefix = re.match(r"[A-Za-z]*", item.string).group(0).lower()
        # an ordinary str only: raw keeps the escape, bytes take ASCII only, an f-string reads a brace as a field
        if item.type == tokenize.STRING and prefix in ("", "u") and item.string[len(prefix)] == '"':
            placed.append((*item.start, *item.end))
    lines = text.splitlines(keepends=True)
    misplaced = []
    for number, line in enumerate(lines, start=1):
        for found in token.finditer(line):
            at = (number, found.start())
            inside = any((r0, c0) <= at and (number, found.end()) <= (r1, c1) for r0, c0, r1, c1 in placed)
            if not inside:
                misplaced.append(found.group(0))
    return misplaced


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('"""{{name}}: the command line.\n"""\n', []),
        ('x = "{{name}}"\n', []),
        ("x = '{{name}}'\n", ["{{name}}"]),  # single quotes: the escape adds \" that a '-string does not need
        ('x = r"{{name}}"\n', ["{{name}}"]),  # raw: the escape would be kept literally
        ("# {{name}}\n", ["{{name}}"]),  # a comment: the escape would show
        ('"""first\n{{name}}\n"""\n', []),  # a later line of a docstring
        # Copilot on #144: a bytes literal takes ASCII only (Cafe with an accent is a SyntaxError there), and an
        # f-string reads a brace in the name as a field
        ('x = b"{{name}}"\n', ["{{name}}"]),
        ('x = f"{{name}}"\n', ["{{name}}"]),
        ('x = u"{{name}}"\n', []),
    ],
)
def test_the_python_placement_scanner_reads_string_literals(text: str, expected: list[str]) -> None:
    assert _misplaced_python_tokens(text) == expected


@only_in_the_template
def test_a_token_in_a_payload_python_file_sits_inside_a_double_quoted_string() -> None:
    """A ``.py`` file ``init`` renders (every kind but managed) keeps its tokens where the escape is right."""
    rules = ini.load_manifest(ROOT / ini.MANIFEST_NAME)
    misplaced = []
    for py_file in sorted(ROOT.rglob("*.py")):
        rel = py_file.relative_to(ROOT).as_posix()
        if any(part in (".venv", "node_modules") or part.startswith(".") for part in rel.split("/")):
            continue
        rule = ini.classify(rules, rel)
        if rule is None or rule.kind == "managed":
            continue
        found = _misplaced_python_tokens(py_file.read_text(encoding="utf-8"))
        if found:
            misplaced.append(f"{rel}: {', '.join(found)}")
    assert misplaced == []


@only_in_the_template
def test_a_token_in_a_payload_toml_file_sits_inside_a_double_quoted_string() -> None:
    """The escape is right only there; comments are prose, and the placeholders may be bare keys."""
    misplaced = []
    for toml_file in sorted(ROOT.rglob("*.toml")):
        if any(part in (".venv", "node_modules") or part.startswith(".") for part in toml_file.relative_to(ROOT).parts):
            continue
        found = _misplaced_tokens(toml_file.read_text(encoding="utf-8"))
        if found:
            misplaced.append(f"{toml_file.relative_to(ROOT).as_posix()}: {', '.join(found)}")
    assert misplaced == []


def test_init_new_also_needs_the_python_uv_module_the_entry_file_links_to(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    for state in ("off", "planned"):
        _write(source, "framework.toml", _framework_text(**{"python-uv": state}))
        assert _run(source, tmp_path / state, answers) == 1
        assert "modules.python-uv" in capsys.readouterr().err and not (tmp_path / state).exists()


# ---- what the sync check shares with init
def test_lock_hash_is_the_hash_the_lock_records_whatever_the_line_endings() -> None:
    assert ini.lock_hash(b"a\r\nb\r\n") == ini.lock_hash(b"a\nb\n") == ini.file_hash(b"a\nb\n")
    assert ini.lock_hash(b"a\nb\n") != ini.lock_hash(b"a\nc\n")


def test_lock_hash_leaves_a_binary_file_alone() -> None:
    raw = b"\x00\x01\r\n\xff"
    assert ini.lock_hash(raw) == ini.file_hash(raw)


def test_read_lock_is_none_without_a_lock_and_the_locked_hashes_with_one(tmp_path: Path) -> None:
    assert ini.read_lock(tmp_path) is None
    digest = ini.lock_hash(b"x")
    (tmp_path / "framework.lock").write_text(
        json.dumps({"template_version": "1.2.3", "initialised": "2026-10-15", "files": {"a.md": digest}}),
        encoding="utf-8",
    )
    assert ini.read_lock(tmp_path) == ("1.2.3", {"a.md": digest}, "2026-10-15")


def test_read_lock_refuses_one_it_cannot_read(tmp_path: Path) -> None:
    (tmp_path / "framework.lock").write_text("{not json", encoding="utf-8")
    with pytest.raises(fc.ConfigError, match="cannot be read"):
        ini.read_lock(tmp_path)


def test_parse_lock_reads_text_as_read_lock_reads_the_file(tmp_path: Path) -> None:
    """A lock read from git, as ``review_policy.py`` reads it, gives what the file on disk gives."""
    text = json.dumps({"template_version": "1.2.3", "files": {"a.md": ini.lock_hash(b"x")}})
    (tmp_path / "framework.lock").write_text(text, encoding="utf-8")
    assert ini.parse_lock(text, "HEAD:framework.lock") == ini.read_lock(tmp_path)
    with pytest.raises(fc.ConfigError, match="HEAD:framework.lock"):
        ini.parse_lock("{not json", "HEAD:framework.lock")
    with pytest.raises(fc.ConfigError):
        ini.parse_lock(json.dumps({"template_version": "1", "files": {"../a": "0" * 64}}), "x")


def test_parse_manifest_reads_text_as_load_manifest_reads_the_file(tmp_path: Path) -> None:
    text = '[[rule]]\npattern = "a/*.md"\nmodule = "core"\nkind = "project-owned"\n'
    path = tmp_path / "m.toml"
    path.write_text(text, encoding="utf-8")
    assert ini.parse_manifest(text, "HEAD:m.toml") == ini.load_manifest(path)
    with pytest.raises(ini.ManifestError, match="HEAD:m.toml"):
        ini.parse_manifest(text.replace("project-owned", "weird"), "HEAD:m.toml")
    with pytest.raises(ini.ManifestError):
        ini.parse_manifest("not = [valid", "HEAD:m.toml")


# ---- Copilot's review: create_only is one step, and a symlink is never replaced by it
def test_create_only_writes_a_new_file_and_leaves_no_temporary(tmp_path: Path) -> None:
    dest = tmp_path / "sub" / "new.txt"
    ini.write_atomic(dest, b"one", create_only=True)
    assert dest.read_bytes() == b"one"
    assert [p.name for p in dest.parent.iterdir()] == ["new.txt"]


def test_create_only_refuses_an_existing_file_and_leaves_it_and_no_temporary(tmp_path: Path) -> None:
    dest = tmp_path / "there.txt"
    dest.write_bytes(b"mine")
    with pytest.raises(FileExistsError, match="appeared after the plan was made"):
        ini.write_atomic(dest, b"theirs", create_only=True)
    assert dest.read_bytes() == b"mine"
    assert [p.name for p in tmp_path.iterdir()] == ["there.txt"]


def test_create_only_refuses_a_symlink_even_to_nowhere(tmp_path: Path) -> None:
    dest = tmp_path / "link.txt"
    try:
        dest.symlink_to(tmp_path / "nowhere.txt")
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")
    with pytest.raises(FileExistsError):
        ini.write_atomic(dest, b"data", create_only=True)
    assert dest.is_symlink()
    assert not (tmp_path / "nowhere.txt").exists()
    assert [p.name for p in tmp_path.iterdir()] == ["link.txt"]


def test_create_only_does_not_replace_a_file_that_appears_between_the_check_and_the_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dest = tmp_path / "race.txt"
    real = ini.os.link

    def appears_first(src, dst, *args, **kwargs):
        Path(dst).write_bytes(b"made in between")
        return real(src, dst, *args, **kwargs)

    monkeypatch.setattr(ini.os, "link", appears_first)
    with pytest.raises(FileExistsError):
        ini.write_atomic(dest, b"mine", create_only=True)
    assert dest.read_bytes() == b"made in between"
    assert [p.name for p in tmp_path.iterdir()] == ["race.txt"]


def test_where_hard_links_are_not_available_create_only_still_refuses_what_exists_and_creates_what_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_links(*args, **kwargs):
        raise OSError(1, "Operation not permitted")

    monkeypatch.setattr(ini.os, "link", no_links)
    fresh = tmp_path / "fresh.txt"
    ini.write_atomic(fresh, b"data", create_only=True)
    assert fresh.read_bytes() == b"data"
    taken = tmp_path / "taken.txt"
    taken.write_bytes(b"mine")
    with pytest.raises(FileExistsError):
        ini.write_atomic(taken, b"theirs", create_only=True)
    assert taken.read_bytes() == b"mine"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["fresh.txt", "taken.txt"]


def test_a_symlink_to_nowhere_where_the_payload_has_a_file_is_a_refusal_not_a_create(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    target = tmp_path / "proj"
    (target / "tools").mkdir(parents=True)
    try:
        (target / "tools" / "one.py").symlink_to(target / "tools" / "missing.py")
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")
    plan = ini.plan_new(source, target, fc.load_answers(answers), "2026-10-16")
    assert any("tools/one.py: is a symlink to nowhere" in r for r in plan.refusals)


# --------------------------------------------------------------------------- the board seeds are conditional
BOARD_MANIFEST = (
    MANIFEST
    + """
[[rule]]
pattern = "Docs/plan/*"
module = "core"
kind = "project-owned"
"""
)
BOARD_SEEDS = {
    "Docs/plan/board/README.md": "# Tickets\n\n**Status:** Living.\n",
    "Docs/plan/board/{{today}}-first-gate.md": "# G1\n\n**Section:** gate\n**Owner:** none\n**State:** Open\n",
}


@pytest.fixture
def board_source(tmp_path: Path) -> Path:
    src = tmp_path / "payload-board"
    _write(src, "framework-manifest.toml", BOARD_MANIFEST)
    _write(src, "framework.toml", _framework_text())
    _write(src, "tools/one.py", "print('managed one')\n")
    _write(src, "AGENTS.md", "# {{name}}\n")
    _write(src, "framework-manifest.toml", BOARD_MANIFEST)
    for rel, text in BOARD_SEEDS.items():
        _write(src, rel, text)
    return src


def test_a_fresh_repository_is_seeded_the_board_tickets_and_a_rerun_seeds_none_again(
    board_source: Path, answers: Path, tmp_path: Path
) -> None:
    target = tmp_path / "proj"
    assert _run(board_source, target, answers) == 0
    tickets = sorted(p.name for p in (target / "Docs/plan/board").iterdir())
    assert tickets == ["2026-10-16-first-gate.md", "README.md"] or len(tickets) == 2 and "README.md" in tickets
    before = _snapshot(target)
    assert _run(board_source, target, answers) == 0
    assert _snapshot(target) == before


@pytest.mark.parametrize(
    "existing",
    ["Docs/plan/BOARD.md", "Docs/plan/board/2026-01-01-mine.md"],
    ids=["a-hand-kept-page", "a-ticket-file-of-its-own"],
)
def test_a_repository_with_a_board_in_either_form_is_seeded_no_board_tickets(
    board_source: Path, answers: Path, tmp_path: Path, existing: str
) -> None:
    """A hand-kept page beside seeded tickets would be two trackers; a repository's own tickets need no examples."""
    target = tmp_path / "proj"
    _write(target, existing, "# Mine\n\n**Section:** now\n**Owner:** @ada\n**State:** Open\n")
    assert _run(board_source, target, answers) == 0
    assert not (target / "Docs/plan/board/README.md").exists()
    assert not list((target / "Docs/plan").glob("board/*-first-gate.md"))
    assert (target / existing).read_text(encoding="utf-8").startswith("# Mine")
    assert (target / "tools/one.py").is_file()  # the rest of the payload is seeded as ever


@pytest.mark.parametrize(
    "name",
    ["2026-10-02-build-it.md", "2026-13-02-build-it.md", "2026-10-02-Build-It.md", "build-it.md", "README.md", "a.txt"],
)
def test_init_counts_as_a_ticket_file_exactly_what_the_docs_check_does(name: str) -> None:
    """``init`` keeps its own copy of the ticket-file name rule; a drift would change what it counts as a board."""
    import check_docs as cd

    assert (ini._TICKET_SEED_RE.fullmatch(name) is not None) == (cd.ticket_file_name(name) is not None), name


def test_a_target_that_keeps_its_tickets_elsewhere_is_still_seeded_no_board_tickets(
    board_source: Path, answers: Path, tmp_path: Path
) -> None:
    """The seeds live where the payload keeps its tickets; the board the target has is wherever its configuration
    says."""
    target = tmp_path / "proj"
    assert _run(board_source, target, answers) == 0
    for seeded in (target / "Docs/plan/board").iterdir():
        seeded.unlink()
    (target / "Docs/plan/board").rmdir()
    toml = target / "framework.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + '\n[docs]\nboard_dir = "Docs/tickets"\n', encoding="utf-8")
    _write(target, "Docs/tickets/2026-01-01-mine.md", "# Mine\n\n**Section:** now\n**Owner:** @ada\n**State:** Open\n")
    assert _run(board_source, target, answers) == 0
    assert not (target / "Docs/plan/board").exists()


# --------------------------------------------------------------------------- the layout's placeholders
def _member_payload(source: Path) -> None:
    """A project-owned member whose folders and text carry both placeholders."""
    rule = (
        '\n[[rule]]\npattern = "apps/*"\nmodule = "core"\nkind = "project-owned"\n'
        '\n[[rule]]\npattern = "packages/*"\nmodule = "core"\nkind = "project-owned"\n'
    )
    _write(source, "framework-manifest.toml", MANIFEST + rule)
    _write(
        source,
        "apps/your-project-name/pyproject.toml",
        '[project]\nname = "your-project-name"\ndependencies = ["your-project-name-core"]\n'
        '[project.scripts]\nyour-project-name = "your_project_name.cli:main"\n',
    )
    _write(
        source,
        "apps/your-project-name/src/your_project_name/cli.py",
        '"""{{name}}: the command line.\nPackage: your_project_name/cli\n"""\n\n'
        'from your_project_name_core import Task\n\n_MODULE_NAME = "your_project_name.cli"\n',
    )
    _write(source, "packages/python/your-project-name-core/src/your_project_name_core/__init__.py", "x = 1\n")


def test_the_placeholders_name_folders_and_files_and_render_in_text(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    _member_payload(source)
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    app = target / "apps" / "example-project"
    assert (app / "src" / "example_project" / "cli.py").is_file()
    assert (target / "packages/python/example-project-core/src/example_project_core/__init__.py").is_file()
    cli = (app / "src" / "example_project" / "cli.py").read_text(encoding="utf-8")
    assert "from example_project_core import Task" in cli and '_MODULE_NAME = "example_project.cli"' in cli
    assert "Package: example_project/cli" in cli and cli.startswith('"""Example Project: the command line.')
    manifest = (app / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "example-project"' in manifest and '"example-project-core"' in manifest
    assert 'example-project = "example_project.cli:main"' in manifest


@pytest.mark.parametrize("name", ["Back\\ Slash", 'Say "hi"', 'Ends in a quote"', "Two \\\\ and \\n"])
def test_a_python_seed_escapes_a_token_for_the_string_it_sits_in(source: Path, tmp_path: Path, name: str) -> None:
    """A name with a backslash or a quote renders into a docstring that compiles without a warning and reads back as
    the name (issue #127): the value is escaped for a double-quoted string, as in a ``.toml`` file."""
    _member_payload(source)
    path = tmp_path / "answers.json"
    path.write_text(json.dumps(dict(ANSWERS, name=name)), encoding="utf-8")
    target = tmp_path / "proj"
    assert _run(source, target, path) == 0
    cli = target / "apps" / "example-project" / "src" / "example_project" / "cli.py"
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # an invalid escape is a SyntaxWarning today and an error later
        tree = ast.parse(cli.read_text(encoding="utf-8"), filename=str(cli))
    assert ast.get_docstring(tree, clean=False) == f"{name}: the command line.\nPackage: example_project/cli\n"


def test_no_placeholder_is_left_in_any_path_or_file(source: Path, answers: Path, tmp_path: Path) -> None:
    _member_payload(source)
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    for rel, data in _snapshot(target).items():
        for placeholder in ("your-project-name", "your_project_name"):
            assert placeholder not in rel, rel
            assert placeholder.encode() not in data, rel


def test_the_package_token_is_the_slugs_import_name(source: Path, answers: Path, tmp_path: Path) -> None:
    _write(source, "README.md", "# {{name}}\n\nimport {{package}}\n")
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    assert "import example_project" in (target / "README.md").read_text(encoding="utf-8")


def test_a_placeholder_in_a_managed_files_path_is_refused(source: Path, answers: Path, tmp_path: Path, capsys) -> None:
    _write(source, "tools/your_project_name.py", "x = 1\n")  # managed by the tools/*.py rule
    assert _run(source, tmp_path / "proj", answers) == 1
    assert "never in a managed file" in capsys.readouterr().err


def test_a_slug_whose_import_name_is_a_keyword_is_refused(source: Path, tmp_path: Path, capsys) -> None:
    path = tmp_path / "answers.json"
    path.write_text(json.dumps(dict(ANSWERS, slug="class")), encoding="utf-8")
    assert _run(source, tmp_path / "proj", path) == 1
    assert "slug" in capsys.readouterr().err and not (tmp_path / "proj").exists()


@only_in_the_template
@pytest.mark.parametrize("slug", ["a", "a-very-long-project-slug-for-a-check"])
def test_the_specimens_are_formatted_whatever_the_slugs_length(slug: str, tmp_path: Path) -> None:
    """The formatter wraps by length, and the placeholders are longer or shorter than a real slug: a line it wrapped in
    the payload must stay wrapped (or stay joined) when rendered, or a new repository fails its own format check."""
    package = fc.import_name(slug)
    for top in ("apps", "packages"):
        for source in sorted((ROOT / top).rglob("*.py")):
            if "__pycache__" in source.parts:
                continue
            rel = source.relative_to(ROOT).as_posix().replace("your-project-name", slug)
            out = tmp_path / rel.replace("your_project_name", package)
            out.parent.mkdir(parents=True, exist_ok=True)
            body = source.read_text(encoding="utf-8").replace("your-project-name", slug)
            out.write_text(body.replace("your_project_name", package), encoding="utf-8")
    ran = subprocess.run(
        [sys.executable, "-m", "ruff", "format", "--check", "--config", str(ROOT / "pyproject.toml"), str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr


@only_in_the_template
def test_the_specimens_docstrings_fit_the_line_whatever_the_names_length(tmp_path: Path) -> None:
    """The formatter does not wrap a docstring, so a line that holds the project's names must fit with long ones, or a
    new repository fails its own lint on day 0 (#368). The slug is made up and as long as the format test's (a slug
    has no stated limit); the name is as long as a name may be."""
    slug, name = "a-very-long-project-slug-for-a-check", ("A Very Long Project Name " * 4)[: fc._NAME_MAX]
    assert len(name) == fc._NAME_MAX == 80
    package = fc.import_name(slug)
    for top in ("apps", "packages"):
        for source in sorted((ROOT / top).rglob("*.py")):
            if "__pycache__" in source.parts:
                continue
            rel = source.relative_to(ROOT).as_posix().replace("your-project-name", slug)
            out = tmp_path / rel.replace("your_project_name", package)
            out.parent.mkdir(parents=True, exist_ok=True)
            body = source.read_text(encoding="utf-8").replace("your-project-name", slug).replace("{{name}}", name)
            out.write_text(body.replace("your_project_name", package), encoding="utf-8")
    ran = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--select",
            "E501",
            "--config",
            str(ROOT / "pyproject.toml"),
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr


# --------------------------------------------------------------------------- what the console says at the end (#373)
def _closing(capsys) -> list[str]:
    return capsys.readouterr().out.splitlines()


#: The last step, as a person reads it: what --apply needs, and the step on a forge it cannot speak to (#473).
APPLY_STEP = (
    "on github.com: uv run python tools/required_checks.py --apply; "
    "on another forge, import .github/rulesets/default-branch.json by hand"
)


def _steps(lines: list[str]) -> list[str]:
    """The numbered steps of the closing lines, without their numbers and notes."""
    return [re.sub(r"^\s*[0-9]+\. ", "", ln).split("   ")[0].strip() for ln in lines if re.match(r"\s*[0-9]+\. ", ln)]


def test_a_new_repository_is_told_what_ran_and_the_git_steps_in_order(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    _write(source, "tools/check.py", "# the gate\n")
    target = tmp_path / "proj"
    assert ini.main(["new", "--answers", str(answers), "--target", str(target)], source=source, runner=_Runner()) == 0
    lines = _closing(capsys)
    assert "  uv sync: passed" in lines and "  the gate: passed" in lines
    assert _steps(lines) == [
        "git init -b main",
        "make hooks",
        "git add -A",
        "git commit -s",
        "git remote add origin <the repository's URL>",
        "git push -u origin main",
        APPLY_STEP,
    ]


def test_a_new_repository_with_a_launcher_is_told_to_record_it_executable(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    # Issue 474: Windows records no executable bit at `git add -A`, and the first gate fails on launcher-mode.
    _write(source, "tools/check.py", "# the gate\n")
    _write(
        source,
        "framework-manifest.toml",
        MANIFEST + '\n[[rule]]\npattern = "launchers/*"\nmodule = "core"\nkind = "project-owned"\n',
    )
    _write(source, "launchers/your-project-name.sh", 'exec uv run your-project-name "$@"\n')
    target = tmp_path / "proj"
    assert ini.main(["new", "--answers", str(answers), "--target", str(target)], source=source, runner=_Runner()) == 0
    steps = _steps(_closing(capsys))
    assert steps[steps.index("git add -A") + 1] == 'git add --chmod=+x -- "launchers/*.sh"'


def test_a_failed_sync_says_so_on_the_console_and_what_to_run_first(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    _write(source, "tools/check.py", "# the gate\n")
    args = ["new", "--answers", str(answers), "--target", str(tmp_path / "proj")]
    assert ini.main(args, source=source, runner=_Runner({"sync": 1}, output="resolution failed\n")) == 2
    lines = _closing(capsys)
    assert "  uv sync: FAILED" in lines and "  the gate: not run" in lines
    steps = _steps(lines)
    assert steps[0] == "uv sync, then make check, until both pass" and steps[1] == "git init -b main"


def test_a_failed_gate_says_so_on_the_console(source: Path, answers: Path, tmp_path: Path, capsys) -> None:
    _write(source, "tools/check.py", "# the gate\n")
    args = ["new", "--answers", str(answers), "--target", str(tmp_path / "proj")]
    assert ini.main(args, source=source, runner=_Runner({"check.py": 1}, output="FAILED: docs\n")) == 2
    lines = _closing(capsys)
    assert "  uv sync: passed" in lines and "  the gate: FAILED" in lines
    assert _steps(lines)[0] == "uv sync, then make check, until both pass"


def test_skipped_steps_are_named_as_skipped_and_asked_for(source: Path, answers: Path, tmp_path: Path, capsys) -> None:
    assert _run(source, tmp_path / "proj", answers) == 0  # --no-sync --no-checks
    lines = _closing(capsys)
    assert "  uv sync: skipped" in lines and "  the gate: skipped" in lines
    assert _steps(lines)[0] == "uv sync, then make check, until both pass"


SHA = "0123456789abcdef0123456789abcdef01234567"


def _git(target: Path, head: str | None = "ref: refs/heads/main\n") -> Path:
    """A ``.git`` folder in ``target`` with the given ``HEAD`` (None: no HEAD file), and nothing else."""
    git = target / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    if head is not None:
        (git / "HEAD").write_text(head, encoding="utf-8")
    return git


def _new(source: Path, answers: Path, target: Path) -> int:
    _write(source, "tools/check.py", "# the gate\n")
    return ini.main(["new", "--answers", str(answers), "--target", str(target)], source=source, runner=_Runner())


def test_no_git_folder_is_no_repository(tmp_path: Path) -> None:
    assert ini.git_state(tmp_path) == ("none", None)


def test_an_empty_repository_is_empty_and_names_its_unborn_branch(tmp_path: Path) -> None:
    _git(tmp_path, "ref: refs/heads/master\n")
    assert ini.git_state(tmp_path) == ("empty", "master")


def test_a_branch_file_is_a_history(tmp_path: Path) -> None:
    git = _git(tmp_path, "ref: refs/heads/feat/x\n")
    (git / "refs" / "heads" / "feat").mkdir()
    (git / "refs" / "heads" / "feat" / "x").write_text(SHA + "\n", encoding="utf-8")
    assert ini.git_state(tmp_path) == ("commits", "feat/x")


def test_a_packed_ref_is_a_history_and_a_header_alone_is_not(tmp_path: Path) -> None:
    git = _git(tmp_path)
    (git / "packed-refs").write_text("# pack-refs with: peeled fully-peeled sorted\n", encoding="utf-8")
    assert ini.git_state(tmp_path) == ("empty", "main")
    (git / "packed-refs").write_text(
        f"# pack-refs with: peeled\n{SHA} refs/heads/other\n^{SHA}\n{SHA} refs/heads/main\n", encoding="utf-8"
    )
    assert ini.git_state(tmp_path) == ("commits", "main")


@pytest.mark.parametrize("blank", [" ", "\t", "  \t ", "\x0c"])
def test_a_line_of_only_whitespace_in_packed_refs_is_passed_over(tmp_path: Path, blank: str) -> None:
    # Git writes no such line, but the file is text a person or another tool can leave one in, and reading it
    # raised IndexError before the branch's own line was reached.
    git = _git(tmp_path)
    (git / "packed-refs").write_text(f"# pack-refs with: peeled\n{blank}\n", encoding="utf-8")
    assert ini.git_state(tmp_path) == ("empty", "main")
    (git / "packed-refs").write_text(f"{blank}\n{SHA} refs/heads/main\n{blank}\n", encoding="utf-8")
    assert ini.git_state(tmp_path) == ("commits", "main")


@pytest.mark.parametrize(
    "line",
    [
        "refs/heads/main",  # no commit id before it
        f"{SHA} refs/heads/main extra",  # a third field
        f" # {SHA} refs/heads/main",  # a comment someone indented
        f"^{SHA} refs/heads/main",  # a peeled line is about the tag above it
        f"{SHA} refs/heads/mainline",  # another branch that starts the same
    ],
)
def test_a_packed_refs_line_that_is_not_this_branchs_is_not_its_history(tmp_path: Path, line: str) -> None:
    git = _git(tmp_path)
    (git / "packed-refs").write_text(line + "\n", encoding="utf-8")
    assert ini.git_state(tmp_path) == ("empty", "main")


def test_packed_refs_with_windows_line_endings_is_read(tmp_path: Path) -> None:
    git = _git(tmp_path)
    (git / "packed-refs").write_bytes(f"# pack-refs with: peeled\r\n{SHA} refs/heads/main\r\n".encode())
    assert ini.git_state(tmp_path) == ("commits", "main")


def test_another_branchs_ref_is_not_this_branchs_history(tmp_path: Path) -> None:
    git = _git(tmp_path)
    (git / "refs" / "heads" / "other").write_text(SHA + "\n", encoding="utf-8")
    assert ini.git_state(tmp_path) == ("empty", "main")


def test_a_detached_head_is_a_history(tmp_path: Path) -> None:
    _git(tmp_path, SHA + "\n")
    assert ini.git_state(tmp_path) == ("commits", None)


def test_a_worktrees_pointer_is_followed_to_its_history_or_its_lack_of_one(tmp_path: Path) -> None:
    main = tmp_path / "main"
    main.mkdir()
    git = _git(main)
    private = git / "worktrees" / "wt"
    private.mkdir(parents=True)
    (private / "HEAD").write_text("ref: refs/heads/feat\n", encoding="utf-8")
    (private / "commondir").write_text("../..\n", encoding="utf-8")
    tree = tmp_path / "wt"
    tree.mkdir()
    (tree / ".git").write_text("gitdir: ../main/.git/worktrees/wt\n", encoding="utf-8")
    assert ini.git_state(tree) == ("empty", "feat")
    (git / "refs" / "heads" / "feat").write_text(SHA + "\n", encoding="utf-8")
    assert ini.git_state(tree) == ("commits", "feat")


@pytest.mark.parametrize(
    "head",
    [
        None,
        "",
        "ref:\n",
        "ref: refs/heads/../../../etc/passwd\n",
        "ref: refs/tags/v1\n",
        "ref: /absolute\n",
        "ref: refs/heads/a b\n",
        "not a sha\n",
        "0123\n",
        "\x00\x01\x02",
    ],
)
def test_a_head_that_is_not_a_head_is_an_empty_repository_with_no_branch(head: str | None, tmp_path: Path) -> None:
    """``HEAD`` is text someone else wrote: what cannot be read as a branch or a commit id is no history, and no
    path made from it is opened."""
    _git(tmp_path, head)
    assert ini.git_state(tmp_path) == ("empty", None)


def test_bytes_that_are_not_text_are_no_history(tmp_path: Path) -> None:
    git = _git(tmp_path, None)
    (git / "HEAD").write_bytes(b"\xff\xfe ref: refs/heads/main")
    assert ini.git_state(tmp_path) == ("empty", None)


@pytest.mark.parametrize("pointer", ["gitdir: nowhere/at/all\n", "gitdir:\n", "something else\n", ""])
def test_a_pointer_that_leads_nowhere_is_an_empty_repository(pointer: str, tmp_path: Path) -> None:
    (tmp_path / ".git").write_text(pointer, encoding="utf-8")
    assert ini.git_state(tmp_path) == ("empty", None)


def test_a_git_folder_that_cannot_be_read_is_an_empty_repository(tmp_path: Path, monkeypatch) -> None:
    """A history that cannot be read is not a history that is there: the steps are printed, and cost nothing."""
    _git(tmp_path)
    real = Path.read_text

    def refuse(self, *args, **kwargs):
        if self.name == "HEAD":
            raise PermissionError("denied")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", refuse)
    assert ini.git_state(tmp_path) == ("empty", None)


def test_an_empty_repository_on_the_configured_branch_is_not_told_to_init_or_rename(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    target = tmp_path / "proj"
    _git(target)
    assert _new(source, answers, target) == 0
    assert _steps(_closing(capsys)) == [
        "make hooks",
        "git add -A",
        "git commit -s",
        "git remote add origin <the repository's URL>",
        "git push -u origin main",
        APPLY_STEP,
    ]


@pytest.mark.parametrize("head", ["ref: refs/heads/master\n", "garbage\n"])
def test_an_empty_repository_on_another_branch_renames_it_before_the_push(
    head: str, source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    """``git init`` without ``-b`` may have made ``master``: the first commit lands there, and a push of ``main``
    would find no such ref. A branch that cannot be told is renamed too, which is harmless when it was right."""
    target = tmp_path / "proj"
    _git(target, head)
    assert _new(source, answers, target) == 0
    steps = _steps(_closing(capsys))
    assert not any(s.startswith("git init") for s in steps)
    assert steps[steps.index("git commit -s") + 1] == "git branch -M main"
    assert steps.index("git branch -M main") < steps.index("git push -u origin main")


def test_the_last_step_has_a_person_require_the_checks_after_the_first_ci_run(
    source: Path, answers: Path, tmp_path: Path, capsys
) -> None:
    target = tmp_path / "proj"
    assert ini.main(["new", "--answers", str(answers), "--target", str(target)], source=source, runner=_Runner()) == 0
    last = [ln for ln in _closing(capsys) if re.match(r"\s*[0-9]+\. ", ln)][-1]
    assert "uv run python tools/required_checks.py --apply" in last
    assert "a person, never an agent" in last and "once the first CI run has finished" in last
    # #473: --apply speaks to github.com only, and the step says so, with what to do elsewhere
    assert "on github.com: uv run python tools/required_checks.py --apply;" in last
    assert "on another forge, import .github/rulesets/default-branch.json by hand" in last
    assert (ROOT / ".github/rulesets/default-branch.json").is_file()  # the file the step names is the template's


def test_a_repository_with_commits_is_given_no_git_steps(source: Path, answers: Path, tmp_path: Path, capsys) -> None:
    """``make regenerate`` runs ``init new`` over a repository that has a history; it is not told to make one."""
    target = tmp_path / "proj"
    git = _git(target)
    (git / "refs" / "heads" / "main").write_text(SHA + "\n", encoding="utf-8")
    assert _new(source, answers, target) == 0
    lines = _closing(capsys)
    assert "  uv sync: passed" in lines and _steps(lines) == []


def test_a_dry_run_gives_no_closing_steps(source: Path, answers: Path, tmp_path: Path, capsys) -> None:
    assert _run(source, tmp_path / "proj", answers, "--dry-run") == 0
    lines = _closing(capsys)
    assert _steps(lines) == [] and not any("uv sync:" in ln for ln in lines)


# --------------------------------------------------------------------------- an older Python (#373)
def test_a_python_without_tomllib_is_told_the_version_it_needs_not_a_traceback(tmp_path: Path) -> None:
    """Python 3.10 has no ``tomllib``. The stand-in hides it from this Python, and runs the script as its own file."""
    stand_in = tmp_path / "old_python.py"
    stand_in.write_text(
        "import runpy, sys\n"
        "class Hide:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name == 'tomllib':\n"
        "            raise ModuleNotFoundError(\"No module named 'tomllib'\")\n"
        "sys.modules.pop('tomllib', None)\n"
        "sys.meta_path.insert(0, Hide())\n"
        "sys.argv = [sys.argv[1], 'new', '--dry-run']\n"
        "runpy.run_path(sys.argv[0], run_name='__main__')\n",
        encoding="utf-8",
    )
    ran = subprocess.run(
        [sys.executable, str(stand_in), str(ROOT / "tools" / "init.py")],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert ran.returncode == 1, ran.stdout + ran.stderr
    assert "Python 3.11" in ran.stderr and "uv run --python 3.11" in ran.stderr
    assert "Traceback" not in ran.stderr and "ModuleNotFoundError" not in ran.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="an executable bit is a POSIX file mode")
def test_a_payload_file_that_is_executable_is_written_executable(source: Path, answers: Path, tmp_path: Path) -> None:
    _write(source, "README.md", "# {{name}}\n")
    (source / "README.md").chmod(0o755)  # as a launcher's .sh is in the payload's git index
    target = tmp_path / "proj"
    assert _run(source, target, answers) == 0
    assert (target / "README.md").stat().st_mode & 0o111, "the executable bit was lost"
    assert not (target / "AGENTS.md").stat().st_mode & 0o111  # a file that is not executable stays so


def test_write_atomic_sets_the_executable_bit_only_when_asked(tmp_path: Path) -> None:
    ini.write_atomic(tmp_path / "run.sh", b"exec true\n", executable=True)
    ini.write_atomic(tmp_path / "notes.md", b"x\n")
    if sys.platform != "win32":
        assert (tmp_path / "run.sh").stat().st_mode & 0o111 and not (tmp_path / "notes.md").stat().st_mode & 0o111
    assert (tmp_path / "run.sh").read_bytes() == b"exec true\n"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows keeps no executable bit")
def test_write_atomic_makes_an_existing_file_executable_when_asked(tmp_path: Path) -> None:
    # Copilot's review of a downstream update: the old file's mode was copied over the new executable bit.
    hook = tmp_path / "hook.sh"
    hook.write_bytes(b"old\n")
    hook.chmod(0o644)
    ini.write_atomic(hook, b"new\n", executable=True)
    assert hook.stat().st_mode & 0o111 and hook.read_bytes() == b"new\n"


def test_a_launchers_sh_is_planned_executable_even_from_a_checkout_without_modes(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    _write(
        source,
        "framework-manifest.toml",
        MANIFEST + '\n[[rule]]\npattern = "launchers/*"\nmodule = "core"\nkind = "project-owned"\n',
    )
    _write(source, "launchers/your-project-name.sh", 'exec uv run your-project-name "$@"\n')
    (source / "launchers/your-project-name.sh").chmod(0o644)  # as a Windows checkout reports it
    _write(source, "launchers/your-project-name.cmd", "uv run your-project-name %*\n")
    project = fc.load_answers(answers)
    plan = ini.plan_new(source, tmp_path / "proj", project, today="2026-11-04")
    assert "launchers/example-project.sh" in plan.executable
    assert "launchers/example-project.cmd" not in plan.executable


# --------------------------------------------------------------------------- the day the journal's intent rules start
def _new_on(source: Path, target: Path, answers: Path, today: str | None) -> int:
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    return ini.main(argv, source=source, today=today, probe=_no_harness)


@pytest.mark.parametrize(
    ("today", "day"), [("2026-10-16", "2026-10-17"), ("2026-12-31", "2027-01-01"), ("2028-02-28", "2028-02-29")]
)
def test_a_new_framework_toml_starts_the_journal_rules_the_day_after_the_run(
    source: Path, answers: Path, tmp_path: Path, today: str, day: str
) -> None:
    target = tmp_path / "made"
    assert _new_on(source, target, answers, today) == 0
    text = (target / "framework.toml").read_text(encoding="utf-8")
    assert f'[checks]\nhandoff_max_lines = 150\njournal_rules_from = "{day}"\n' in text
    assert text.count("journal_rules_from") == 1
    made = fc.load_framework(target / "framework.toml")
    assert made == dataclasses.replace(
        fc.load_framework(source / "framework.toml"),
        journal_rules_from=day,
        stream_rules_from=day,
        lane_rules_from=day,
        deferral_rules_from=day,
    )
    assert f"journal rules from {day}" in _last_record(target)  # the run's record says which day it seeded


def test_without_a_day_given_the_journal_rules_start_the_day_after_the_utc_day(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    utc = datetime.datetime.now(datetime.UTC).date
    before = utc()
    assert _new_on(source, tmp_path / "made", answers, None) == 0
    one = datetime.timedelta(days=1)
    days = {(before + one).isoformat(), (utc() + one).isoformat()}  # two, should midnight pass during the run
    assert fc.load_framework(tmp_path / "made" / "framework.toml").journal_rules_from in days


def test_the_roster_and_the_journal_rules_day_are_both_seeded(source: Path, tmp_path: Path) -> None:
    target = tmp_path / "made"
    assert _new_on(source, target, _with_login(tmp_path), "2026-10-16") == 0
    config = fc.load_framework(target / "framework.toml")
    assert config.journal_rules_from == "2026-10-17" and [p.login for p in config.people] == ["ada"]


def test_a_second_run_on_a_later_day_does_not_move_the_journal_rules_day(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    target = tmp_path / "made"
    assert _new_on(source, target, answers, "2026-10-16") == 0
    before = _snapshot(target)
    assert _new_on(source, target, answers, "2026-11-20") == 0
    assert _snapshot(target) == before


def test_a_kept_framework_toml_gets_no_journal_rules_day(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "made"
    target.mkdir()
    (target / "framework.toml").write_text(_framework_text(), encoding="utf-8")
    assert _new_on(source, target, answers, "2026-10-16") == 0
    assert "journal_rules_from" not in (target / "framework.toml").read_text(encoding="utf-8")
    assert "journal rules from" not in _last_record(target)
    plan = ini.plan_new(source, target, fc.load_answers(answers), "2026-10-16")
    assert b"journal_rules_from" not in plan.template["framework.toml"]  # what the template would write there


def test_a_repository_rendered_a_new_framework_toml_gets_the_day_after_that_run_not_after_its_first(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    target = tmp_path / "made"
    assert _new_on(source, target, answers, "2026-10-16") == 0
    (target / "framework.toml").unlink()
    assert _new_on(source, target, answers, "2026-11-20") == 0
    assert fc.load_framework(target / "framework.toml").journal_rules_from == "2026-11-21"
    assert json.loads((target / "framework.lock").read_text(encoding="utf-8"))["initialised"] == "2026-10-16"


def test_every_caller_of_the_plan_gets_the_day_in_a_framework_toml_it_creates(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    """``adopt`` and the update's child call ``plan_new`` without ``seed_roster``: the day is seeded all the same."""
    plan = ini.plan_new(source, tmp_path / "made", fc.load_answers(answers), "2026-10-16")
    assert b'journal_rules_from = "2026-10-17"\n' in plan.contents["framework.toml"]
    off = ini.plan_new(source, tmp_path / "made", fc.load_answers(answers), "2026-10-16", {"journal": "off"})
    assert b'journal_rules_from = "2026-10-17"\n' in off.contents["framework.toml"]


def test_the_last_day_there_is_has_no_day_after_it_and_is_refused(source: Path, answers: Path, tmp_path: Path) -> None:
    with pytest.raises(fc.ConfigError) as caught:
        ini.plan_new(source, tmp_path / "made", fc.load_answers(answers), "9999-12-31")
    assert caught.value.field == "today"


def test_a_payload_whose_checks_table_cannot_take_the_line_is_refused_not_seeded_without_it(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    text = (source / "framework.toml").read_text(encoding="utf-8")
    inline = text.replace("[checks]\nhandoff_max_lines = 150\n", "").replace(
        "[framework]\n", "checks = { handoff_max_lines = 150 }\n\n[framework]\n"
    )
    assert fc.parse_framework_text(inline) == fc.parse_framework_text(text)  # the same configuration, another spelling
    (source / "framework.toml").write_text(inline, encoding="utf-8")
    with pytest.raises(fc.ConfigError) as caught:
        ini.plan_new(source, tmp_path / "made", fc.load_answers(answers), "2026-10-16")
    assert caught.value.field == "checks.journal_rules_from"


# --------------------------------------------------------------------------- the day the stream rules start
@pytest.mark.parametrize("journal", ["on", "off", "planned"])
def test_a_new_framework_toml_starts_the_stream_rules_the_same_day_as_the_journal_rules(
    source: Path, answers: Path, tmp_path: Path, journal: str
) -> None:
    (source / "framework.toml").write_text(_framework_text(journal=journal), encoding="utf-8")
    target = tmp_path / "made"
    assert _new_on(source, target, answers, "2026-12-11") == 0
    text = (target / "framework.toml").read_text(encoding="utf-8")
    assert (
        '[checks]\nhandoff_max_lines = 150\njournal_rules_from = "2026-12-12"\nstream_rules_from = "2026-12-12"\n'
        in text
    )
    assert text.count("stream_rules_from") == 1
    made = fc.load_framework(target / "framework.toml")
    assert made == dataclasses.replace(
        fc.load_framework(source / "framework.toml"),
        journal_rules_from="2026-12-12",
        stream_rules_from="2026-12-12",
        lane_rules_from="2026-12-12",
        deferral_rules_from="2026-12-12",
    )
    assert "journal rules from 2026-12-12; stream rules from 2026-12-12" in _last_record(target)


def test_every_caller_of_the_plan_gets_the_stream_rules_day_in_a_framework_toml_it_creates(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    plan = ini.plan_new(source, tmp_path / "made", fc.load_answers(answers), "2026-10-16", {"journal": "off"})
    assert b'journal_rules_from = "2026-10-17"\nstream_rules_from = "2026-10-17"\n' in plan.contents["framework.toml"]


def test_a_kept_framework_toml_gets_no_stream_rules_day(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "made"
    target.mkdir()
    (target / "framework.toml").write_text(_framework_text(), encoding="utf-8")
    assert _new_on(source, target, answers, "2026-10-16") == 0
    assert "stream_rules_from" not in (target / "framework.toml").read_text(encoding="utf-8")
    assert "stream rules from" not in _last_record(target)


def test_a_payload_whose_checks_table_cannot_take_the_stream_line_is_refused_naming_it(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    text = (source / "framework.toml").read_text(encoding="utf-8")
    assert text.count("[checks]\nhandoff_max_lines = 150\n") == 1
    taken = text.replace(
        "[checks]\nhandoff_max_lines = 150\n", '[checks]\nhandoff_max_lines = 150\nstream_rules_from = "off"\n'
    )
    (source / "framework.toml").write_text(taken, encoding="utf-8")
    with pytest.raises(fc.ConfigError) as caught:
        ini.plan_new(source, tmp_path / "made", fc.load_answers(answers), "2026-10-16")
    assert caught.value.field == "checks.stream_rules_from" and "cannot be added" in str(caught.value)


# --------------------------------------------------------------------------- the day the lane rules start
@pytest.mark.parametrize("journal", ["on", "off"])
def test_a_new_framework_toml_starts_the_lane_rules_the_same_day_as_the_other_two(
    source: Path, answers: Path, tmp_path: Path, journal: str
) -> None:
    (source / "framework.toml").write_text(_framework_text(journal=journal), encoding="utf-8")
    target = tmp_path / "made"
    assert _new_on(source, target, answers, "2026-12-15") == 0
    text = (target / "framework.toml").read_text(encoding="utf-8")
    assert (
        'journal_rules_from = "2026-12-16"\nstream_rules_from = "2026-12-16"\nlane_rules_from = "2026-12-16"\n' in text
    )
    assert text.count("lane_rules_from") == 1
    assert fc.load_framework(target / "framework.toml").lane_rules_from == "2026-12-16"
    assert "journal rules from 2026-12-16; stream rules from 2026-12-16; lane rules from 2026-12-16" in _last_record(
        target
    )


def test_a_kept_framework_toml_gets_no_lane_rules_day(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "made"
    target.mkdir()
    (target / "framework.toml").write_text(_framework_text(), encoding="utf-8")
    assert _new_on(source, target, answers, "2026-10-16") == 0
    assert "lane_rules_from" not in (target / "framework.toml").read_text(encoding="utf-8")
    assert "lane rules from" not in _last_record(target)


def test_a_payload_whose_checks_table_cannot_take_the_lane_line_is_refused_naming_it(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    text = (source / "framework.toml").read_text(encoding="utf-8")
    taken = text.replace(
        "[checks]\nhandoff_max_lines = 150\n", '[checks]\nhandoff_max_lines = 150\nlane_rules_from = "off"\n'
    )
    assert taken != text
    (source / "framework.toml").write_text(taken, encoding="utf-8")
    with pytest.raises(fc.ConfigError) as caught:
        ini.plan_new(source, tmp_path / "made", fc.load_answers(answers), "2026-10-16")
    assert caught.value.field == "checks.lane_rules_from" and "cannot be added" in str(caught.value)


# --------------------------------------------------------------------------- the harnesses a new repository enables
HARNESS_RULES = """
[[rule]]
pattern = "CLAUDE.md"
module = "harness-adapters"
kind = "managed"

[[rule]]
pattern = ".claude/skills/*"
module = "harness-adapters"
kind = "managed"

[[rule]]
pattern = ".github/copilot-instructions.md"
module = "harness-adapters"
kind = "managed"

[[rule]]
pattern = ".claude/settings.json"
module = "harness-adapters"
kind = "project-owned"

[[rule]]
pattern = ".claude/hooks/*"
module = "harness-adapters"
kind = "managed"
"""


def _with_harnesses(source: Path) -> Path:
    """The synthetic payload with the harness-adapters module on, two harnesses enabled and their generated files."""
    text = _framework_text(**{"harness-adapters": "on"})
    assert text.count("enabled = []\n") == 1
    _write(source, "framework.toml", text.replace("enabled = []\n", 'enabled = ["claude", "copilot"]\n'))
    _write(source, "framework-manifest.toml", MANIFEST + HARNESS_RULES)
    _write(source, "CLAUDE.md", "@AGENTS.md\n")
    _write(source, ".claude/skills/one/SKILL.md", "a mirrored skill\n")
    _write(source, ".github/copilot-instructions.md", "read AGENTS.md\n")
    _write(source, ".claude/settings.json", "{}\n")
    _write(source, ".claude/hooks/guard.py", "print('a hook')\n")
    return source


class _Probe:
    """A fake ``<command> --version``: the commands named answer, a shim exits 127, anything else is not found."""

    def __init__(self, answering: tuple[str, ...] = (), shims: tuple[str, ...] = ()) -> None:
        self.answering = answering
        self.shims = shims
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], cwd: Path) -> ini.RunResult | None:
        self.calls.append(argv)
        if argv[0] in self.answering:
            return ini.RunResult(0, f"{argv[0]} 1.0.0")
        if argv[0] in self.shims:
            return ini.RunResult(127, f"{argv[0]} was not found. Run {argv[0]} in a terminal to install it")
        return None


def _new_probed(source: Path, target: Path, answers: Path, probe: _Probe) -> int:
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    return ini.main(argv, source=source, probe=probe)


def test_a_new_repository_enables_only_the_harnesses_whose_command_answers(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    """#476: the copilot shim an editor puts on the path exits 127, so copilot is left out, with its file."""
    _with_harnesses(source)
    target = tmp_path / "made"
    probe = _Probe(answering=("claude",), shims=("copilot",))
    assert _new_probed(source, target, answers, probe) == 0
    assert probe.calls == [["claude", "--version"], ["copilot", "--version"]]
    assert fc.load_framework(target / "framework.toml").harnesses == ("claude",)
    assert (target / "CLAUDE.md").is_file() and (target / ".claude" / "skills" / "one" / "SKILL.md").is_file()
    assert not (target / ".github" / "copilot-instructions.md").exists()
    lock = json.loads((target / "framework.lock").read_text(encoding="utf-8"))["files"]
    assert "CLAUDE.md" in lock and ".github/copilot-instructions.md" not in lock
    said = _last_record(target)
    assert "copilot --version exited 127" in said and "left out" in said
    seeded = (target / "framework.toml").read_text(encoding="utf-8")
    assert seeded.count("enabled = ") == 1 and 'enabled = ["claude"]\n' in seeded


def test_a_second_run_over_a_repository_that_left_a_harness_out_changes_nothing(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    """The second run reads the target's own framework.toml, which no longer enables the harness left out, so its
    generated file stays unwritten: a harness that is not enabled gets no adapter and no skills mirror, on any run."""
    _with_harnesses(source)
    target = tmp_path / "made"
    assert _new_probed(source, target, answers, _Probe(answering=("claude",))) == 0
    first = _snapshot(target)
    probe = _Probe(answering=("claude", "copilot"))
    assert _new_probed(source, target, answers, probe) == 0
    assert probe.calls == [] and _snapshot(target) == first
    assert "harness copilot is not enabled" in _last_record(target)


def test_a_harness_whose_command_is_not_found_is_left_out_with_its_mirror(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    _with_harnesses(source)
    target = tmp_path / "made"
    assert _new_probed(source, target, answers, _Probe(answering=("copilot",))) == 0
    assert fc.load_framework(target / "framework.toml").harnesses == ("copilot",)
    assert not (target / "CLAUDE.md").exists() and not (target / ".claude" / "skills").exists()
    assert (target / ".github" / "copilot-instructions.md").is_file()
    assert "claude: not on the path" in _last_record(target)


def test_a_command_that_exits_zero_and_says_nothing_answers(source: Path, answers: Path, tmp_path: Path) -> None:
    """Exit 0 is the answer, as the doctor reads it; the record says the command said nothing."""
    _with_harnesses(source)
    target = tmp_path / "made"

    def silent(argv: list[str], cwd: Path) -> ini.RunResult | None:
        return ini.RunResult(0, "") if argv[0] == "claude" else None

    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    assert ini.main(argv, source=source, probe=silent) == 0
    assert fc.load_framework(target / "framework.toml").harnesses == ("claude",)
    assert "claude: claude answered (no output)" in _last_record(target)


def test_a_harness_left_out_keeps_its_settings_file_and_its_hook(source: Path, answers: Path, tmp_path: Path) -> None:
    """Only the adapter and the skills mirror are left out with a harness. Its settings file is the project's (its
    hooks wiring and keys beyond the permission rules sync_adapters writes), so it stays, and so does its hook; the
    harness can be enabled later with `make adapters` (review round 2, finding 1)."""
    _with_harnesses(source)
    target = tmp_path / "made"
    assert _new_probed(source, target, answers, _Probe(answering=("copilot",))) == 0
    assert (target / ".claude" / "settings.json").is_file() and not (target / "CLAUDE.md").exists()
    assert (target / ".claude" / "hooks" / "guard.py").is_file()
    assert set(ini.harness_files(("claude",))) == {"CLAUDE.md", ".claude/skills/"}


@only_in_the_template
def test_a_harness_left_out_can_be_enabled_later_with_make_adapters(tmp_path: Path) -> None:
    """The path init's note gives: a repository made where only copilot answers, then claude enabled in
    framework.toml and `make adapters` (sync_adapters --write). The adapters check passes and the settings file still
    wires the hooks the repository's own hook tests expect."""
    import contextlib

    import sync_adapters

    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps(ANSWERS), encoding="utf-8")
    target = tmp_path / "proj"
    argv = ["new", "--answers", str(answers), "--target", str(target), "--no-sync", "--no-checks"]
    assert ini.main(argv, source=ROOT, probe=_Probe(answering=("copilot",))) == 0
    toml = target / "framework.toml"
    text = toml.read_text(encoding="utf-8")
    assert text.count('enabled = ["copilot"]') == 1, text
    toml.write_text(text.replace('enabled = ["copilot"]', 'enabled = ["claude", "copilot"]'), encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()):
        assert sync_adapters.main(["--write", "--root", str(target)]) == 0
    assert [str(f) for f in sync_adapters.run_checks(target)] == []
    settings = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
    shipped = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert "hooks" in shipped and settings.get("hooks") == shipped["hooks"]
    assert (target / "CLAUDE.md").is_file()


def test_when_no_harness_answers_the_payloads_list_is_kept(source: Path, answers: Path, tmp_path: Path) -> None:
    _with_harnesses(source)
    target = tmp_path / "made"
    assert _new_probed(source, target, answers, _Probe(shims=("copilot",))) == 0
    assert fc.load_framework(target / "framework.toml").harnesses == ("claude", "copilot")
    assert (target / "CLAUDE.md").is_file() and (target / ".github" / "copilot-instructions.md").is_file()
    assert "no harness command answered" in _last_record(target)


def test_a_repository_with_its_own_framework_toml_is_not_probed_and_keeps_its_harnesses(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    """Only a new repository changes: a target that has a framework.toml decides its harnesses itself."""
    _with_harnesses(source)
    target = tmp_path / "made"
    target.mkdir()
    (target / "framework.toml").write_bytes((source / "framework.toml").read_bytes())
    probe = _Probe(answering=("claude",), shims=("copilot",))
    assert _new_probed(source, target, answers, probe) == 0
    assert probe.calls == []
    assert fc.load_framework(target / "framework.toml").harnesses == ("claude", "copilot")
    assert (target / ".github" / "copilot-instructions.md").is_file()


def test_the_plan_alone_probes_nothing_and_seeds_the_payloads_harnesses(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    """``plan_new`` is told the harnesses; adopt and the sync check, which call it, never run a harness's command."""
    _with_harnesses(source)
    plan = ini.plan_new(source, tmp_path / "made", fc.load_answers(answers), "2026-10-16")
    assert b'enabled = ["claude", "copilot"]' in plan.contents["framework.toml"]
    assert ".github/copilot-instructions.md" in plan.contents


def test_a_payload_whose_harness_list_spans_lines_is_refused_naming_it(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    _with_harnesses(source)
    text = (source / "framework.toml").read_text(encoding="utf-8")
    spread = text.replace('enabled = ["claude", "copilot"]\n', 'enabled = [\n  "claude",\n  "copilot",\n]\n')
    assert spread != text
    (source / "framework.toml").write_text(spread, encoding="utf-8")
    with pytest.raises(fc.ConfigError) as caught:
        ini.plan_new(source, tmp_path / "made", fc.load_answers(answers), "2026-10-16", harnesses=("claude",))
    assert caught.value.field == "harnesses.enabled" and "cannot be set" in str(caught.value)


SHIPPED_TOML = _framework_text(**{"harness-adapters": "on"}).replace(
    "enabled = []\n", 'enabled = ["claude", "copilot"]\n'
)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("\n", "\r\n"),  # a CRLF payload keeps its endings
        ('enabled = ["claude", "copilot"]\n', 'enabled = ["claude", "copilot"]  # the two\n'),  # a comment kept
        ("[harnesses]\n", "[harnesses]  # the agents\n"),  # a header with a comment is still the header
    ],
    ids=["crlf", "a comment on the list", "a comment on the header"],
)
def test_the_seeded_harness_line_keeps_the_payloads_own_form(before: str, after: str) -> None:
    text = SHIPPED_TOML.replace(before, after)
    assert text != SHIPPED_TOML
    seeded, note = ini._seed_harnesses(text.encode("utf-8"), ("claude",), ("copilot",))
    assert fc.parse_framework_text(seeded.decode("utf-8")).harnesses == ("claude",)
    expected = text.replace('enabled = ["claude", "copilot"]', 'enabled = ["claude"]')
    assert seeded.decode("utf-8") == expected  # only the list changed: its line ending and any comment are kept
    assert note == "harnesses enabled: claude; left out: copilot"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("[harnesses]\n", "# [harnesses]\n"),
        ('[harnesses]\nenabled = ["claude", "copilot"]\n', ""),
        ('enabled = ["claude", "copilot"]\n', ""),
    ],
    ids=["a commented header", "no table", "no enabled line"],
)
def test_a_payload_without_a_harness_list_to_set_is_refused_naming_the_file(before: str, after: str) -> None:
    text = SHIPPED_TOML.replace(before, after)
    assert text != SHIPPED_TOML
    with pytest.raises(fc.ConfigError) as caught:
        ini._seed_harnesses(text.encode("utf-8"), ("claude",), ("copilot",))
    assert caught.value.field == "harnesses.enabled" and "the seeded framework.toml" in str(caught.value)


def test_the_real_probe_runs_the_command_and_says_none_when_it_cannot_start(tmp_path: Path) -> None:
    answered = ini.probe_version([sys.executable, "--version"], tmp_path)
    assert answered is not None and answered.code == 0 and "Python" in answered.output
    failed = ini.probe_version([sys.executable, "-c", "raise SystemExit(127)"], tmp_path)
    assert failed is not None and failed.code == 127
    assert ini.probe_version([str(tmp_path / "no-such-command")], tmp_path) is None


def test_a_new_framework_toml_starts_the_deferral_rules_the_same_day_as_the_other_three(
    source: Path, answers: Path, tmp_path: Path
) -> None:
    target = tmp_path / "made"
    assert _new_on(source, target, answers, "2026-12-15") == 0
    text = (target / "framework.toml").read_text(encoding="utf-8")
    assert 'lane_rules_from = "2026-12-16"\ndeferral_rules_from = "2026-12-16"\n' in text
    assert text.count("deferral_rules_from") == 1
    assert fc.load_framework(target / "framework.toml").deferral_rules_from == "2026-12-16"
    assert "lane rules from 2026-12-16; deferral rules from 2026-12-16" in _last_record(target)


def test_a_kept_framework_toml_gets_no_deferral_rules_day(source: Path, answers: Path, tmp_path: Path) -> None:
    target = tmp_path / "made"
    target.mkdir()
    (target / "framework.toml").write_text(_framework_text(), encoding="utf-8")
    assert _new_on(source, target, answers, "2026-10-16") == 0
    assert "deferral_rules_from" not in (target / "framework.toml").read_text(encoding="utf-8")
    assert "deferral rules from" not in _last_record(target)
