"""
Framework: tests for tools/framework_sync.py (the sync check: is every managed file as the lock says).
Package: tests/test_framework_sync

Each rule has a fixture repository that breaks exactly that rule and requires the finding with its path, and the fixture
unbroken has none. The lock is built with ``init.lock_hash``, the function ``init`` writes it with, so the check and the
initialiser cannot disagree about what "as locked" means.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import framework_config as fc  # noqa: E402
import framework_sync as fs  # noqa: E402
import init as ini  # noqa: E402

FILES = {
    "AGENTS.md": "# Entry\n",
    "tools/one.py": "print('one')\n",
    "Docs/standards/python.md": "# Python\n",
}


def _framework(version: str = "0.1.0", overrides: tuple[tuple[str, str], ...] = ()) -> str:
    modules = {name: "planned" for name in fc.MODULES}
    modules.update({"core": "on", "python-uv": "on", "devblog": "off"})
    data = {
        "framework": {"template_version": version},
        "modules": modules,
        "harnesses": {"enabled": []},
        "checks": {"handoff_max_lines": 150},
        "overrides": [{"target": t, "reason": r} for t, r in overrides],
    }
    return fc.dump_framework(fc.parse_framework(data))


def _repo(
    tmp_path: Path,
    files: dict[str, str] | None = None,
    *,
    overrides: tuple[tuple[str, str], ...] = (),
    lock_version: str = "0.1.0",
    toml_version: str = "0.1.0",
) -> Path:
    """A repository whose lock describes ``files`` exactly as they are written."""
    written = FILES if files is None else files
    for rel, text in written.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    lock = {
        "template_version": lock_version,
        "initialised": "2026-10-15",
        "files": {rel: ini.lock_hash(text.encode("utf-8")) for rel, text in written.items()},
    }
    (tmp_path / "framework.lock").write_text(json.dumps(lock), encoding="utf-8")
    (tmp_path / "framework.toml").write_text(_framework(toml_version, overrides), encoding="utf-8")
    return tmp_path


def _check(root: Path) -> list[str]:
    return [str(f) for f in fs.check(root)]


# ---- a repository as locked passes
def test_a_repository_whose_files_are_as_locked_has_no_findings(tmp_path: Path) -> None:
    assert _check(_repo(tmp_path)) == []


def test_line_endings_alone_are_not_an_edit(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "AGENTS.md").write_bytes(b"# Entry\r\n")
    assert _check(root) == []


# ---- edited
def test_an_edited_managed_file_is_found_with_its_path(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "tools/one.py").write_text("print('changed')\n", encoding="utf-8")
    assert _check(root) == [
        "[edited] tools/one.py: differs from the lock; fix it in the template "
        "(or list it under [[overrides]] with a reason)"
    ]


def test_a_locked_path_that_is_now_a_directory_is_an_edit(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "tools/one.py").unlink()
    (root / "tools/one.py").mkdir()
    assert _check(root) == ["[edited] tools/one.py: is not a file"]


def test_an_unreadable_locked_file_is_a_finding_not_a_crash(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _repo(tmp_path)
    real = Path.read_bytes

    def refuse(self: Path) -> bytes:
        if self.name == "one.py":
            raise PermissionError(13, "denied")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", refuse)
    found = _check(root)
    assert len(found) == 1
    assert found[0].startswith("[unreadable] tools/one.py: cannot be read")


# ---- missing
def test_a_locked_file_that_is_gone_is_missing(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "Docs/standards/python.md").unlink()
    assert _check(root) == [
        "[missing] Docs/standards/python.md: is in the lock and not on disk; restore it, "
        "or list it under [[overrides]] with a reason"
    ]


# ---- overrides
def test_an_override_with_a_reason_accepts_an_edit_and_a_deletion(tmp_path: Path) -> None:
    overrides = (("tools/one.py", "pinned to a fork"), ("AGENTS.md", "this project writes its own"))
    root = _repo(tmp_path, overrides=overrides)
    (root / "tools/one.py").write_text("print('mine')\n", encoding="utf-8")
    (root / "AGENTS.md").unlink()
    assert _check(root) == []


def test_an_override_for_a_file_that_equals_the_lock_is_stale(tmp_path: Path) -> None:
    root = _repo(tmp_path, overrides=(("tools/one.py", "was different once"),))
    assert _check(root) == [
        "[override-stale] tools/one.py: the file equals the lock, so the override can be removed "
        "(reason was: was different once)"
    ]


def test_an_override_for_a_setting_is_left_alone(tmp_path: Path) -> None:
    """An override can also name a setting (``handoff_max_lines``); the config loader owns that rule."""
    root = _repo(tmp_path, overrides=(("handoff_max_lines", "a long handoff"),))
    assert _check(root) == []


# ---- the lock itself
def test_no_lock_is_a_corpus_finding_never_a_pass(tmp_path: Path) -> None:
    (tmp_path / "framework.toml").write_text(_framework(), encoding="utf-8")
    assert _check(tmp_path) == [
        "[corpus] framework.lock: there is no lock, so there is nothing to compare with (run init new)"
    ]


def test_an_empty_lock_is_a_corpus_finding(tmp_path: Path) -> None:
    root = _repo(tmp_path, files={})
    assert _check(root) == ["[corpus] framework.lock: the lock lists no files, so nothing was checked"]


def test_an_unreadable_lock_is_a_lock_finding(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "framework.lock").write_text("{broken", encoding="utf-8")
    found = _check(root)
    assert len(found) == 1
    assert found[0].startswith("[lock] framework.lock: cannot be read")


def test_a_lock_and_framework_toml_that_disagree_on_the_template_version_are_found(tmp_path: Path) -> None:
    root = _repo(tmp_path, lock_version="0.1.0", toml_version="0.2.0")
    assert _check(root) == [
        "[lock] framework.lock: locked at template 0.1.0 and framework.toml says 0.2.0; "
        "run init (or --update) to bring them together"
    ]


def test_findings_are_sorted_by_path_then_rule(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "tools/one.py").write_text("x\n", encoding="utf-8")
    (root / "AGENTS.md").unlink()
    (root / "Docs/standards/python.md").write_text("x\n", encoding="utf-8")
    assert [f.split(":")[0] for f in _check(root)] == [
        "[missing] AGENTS.md",
        "[edited] Docs/standards/python.md",
        "[edited] tools/one.py",
    ]


# ---- the command line
def test_the_command_line_exits_zero_clean_one_on_findings_and_two_when_it_cannot_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    assert fs.main(["--check", "--root", str(root)]) == 0
    assert "sync check: clean" in capsys.readouterr().out
    (root / "tools/one.py").write_text("x\n", encoding="utf-8")
    assert fs.main(["--check", "--root", str(root)]) == 1
    out = capsys.readouterr().out
    assert "[edited] tools/one.py" in out and "1 finding(s)" in out
    assert fs.main(["--check", "--root", str(tmp_path / "nowhere")]) == 2
    assert "not a directory" in capsys.readouterr().out
    (root / "framework.toml").write_text("not = [valid", encoding="utf-8")
    assert fs.main(["--check", "--root", str(root)]) == 2
    assert "cannot run" in capsys.readouterr().out


def test_the_command_line_requires_a_mode(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        fs.main([])
    assert caught.value.code == 2
    capsys.readouterr()


def test_the_script_runs_standalone(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "framework_sync.py"), "--check", "--root", str(root)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "sync check: clean" in result.stdout


# ---- this repository
@pytest.mark.skipif(
    not (ROOT / "framework.lock").exists(), reason="the payload has no lock; a repository made from it does"
)
def test_this_repositorys_own_managed_files_are_as_locked() -> None:
    assert _check(ROOT) == []


# ---- survivors of the first mutation table
def test_the_lock_finding_sorts_among_the_file_findings_by_path(tmp_path: Path) -> None:
    root = _repo(tmp_path, lock_version="0.1.0", toml_version="0.2.0")
    (root / "tools/one.py").write_text("x\n", encoding="utf-8")
    (root / "AGENTS.md").write_text("x\n", encoding="utf-8")
    assert [f.split(":")[0] for f in _check(root)] == [
        "[edited] AGENTS.md",
        "[lock] framework.lock",
        "[edited] tools/one.py",
    ]


def test_a_locked_symlink_to_nowhere_is_an_edit_not_a_missing_file(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "tools/one.py").unlink()
    try:
        (root / "tools/one.py").symlink_to(root / "nowhere")
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")
    assert _check(root) == ["[edited] tools/one.py: is a symlink, and init writes a regular file"]


# ---- what the first review found
def _write_lock(root: Path, files: dict[str, str]) -> None:
    lock = {"template_version": "0.1.0", "initialised": "2026-10-15", "files": files}
    (root / "framework.lock").write_text(json.dumps(lock), encoding="utf-8")


@pytest.mark.parametrize(
    "key",
    ["../outside.md", "/etc/passwd", "a\\b.md", "a//b.md", ".", "", "a/./b.md", "C:/x.md", "line\nbreak.md", "dir/"],
    ids=[
        "parent",
        "absolute",
        "backslash",
        "double-slash",
        "dot",
        "empty",
        "dot-segment",
        "drive",
        "newline",
        "trailing",
    ],
)
def test_a_lock_key_that_is_not_a_normalised_relative_path_is_a_lock_finding(tmp_path: Path, key: str) -> None:
    root = _repo(tmp_path)
    _write_lock(root, {key: ini.lock_hash(b"x"), "AGENTS.md": ini.lock_hash(b"# Entry\n")})
    found = _check(root)
    assert len(found) == 1
    assert found[0].startswith("[lock] framework.lock:")
    assert "not a normalised relative path" in found[0]


def test_a_managed_file_replaced_by_a_symlink_to_identical_content_is_an_edit(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "elsewhere.py").write_text("print('one')\n", encoding="utf-8")
    (root / "tools/one.py").unlink()
    try:
        (root / "tools/one.py").symlink_to(root / "elsewhere.py")
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")
    assert _check(root) == ["[edited] tools/one.py: is a symlink, and init writes a regular file"]


def test_a_locked_file_reached_through_a_symlinked_folder_that_leaves_the_repository_is_an_edit(tmp_path: Path) -> None:
    root = _repo(tmp_path / "repo", files={"AGENTS.md": "# Entry\n", "Docs/a.md": "# A\n"})
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "a.md").write_text("# A\n", encoding="utf-8")
    (root / "Docs/a.md").unlink()
    (root / "Docs").rmdir()
    try:
        (root / "Docs").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")
    assert _check(root) == ["[edited] Docs/a.md: resolves outside the repository"]


def test_an_override_accepts_a_symlink_on_purpose(tmp_path: Path) -> None:
    root = _repo(tmp_path, overrides=(("tools/one.py", "linked to the shared copy"),))
    (root / "elsewhere.py").write_text("print('one')\n", encoding="utf-8")
    (root / "tools/one.py").unlink()
    try:
        (root / "tools/one.py").symlink_to(root / "elsewhere.py")
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")
    assert _check(root) == []


def test_an_override_in_force_is_reported_with_its_reason_though_the_check_passes(tmp_path: Path) -> None:
    root = _repo(tmp_path, overrides=(("tools/one.py", "pinned to a fork"),))
    (root / "tools/one.py").write_text("print('mine')\n", encoding="utf-8")
    result = fs.report(root)
    assert result.findings == []
    assert result.honoured == [("tools/one.py", "pinned to a fork")]


def test_the_command_line_lists_the_overrides_in_force_and_still_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path, overrides=(("tools/one.py", "pinned to a fork"),))
    (root / "tools/one.py").write_text("print('mine')\n", encoding="utf-8")
    assert fs.main(["--check", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "override in force: tools/one.py: pinned to a fork" in out
    assert "sync check: clean (1 override in force)" in out


def test_an_override_that_names_no_locked_file_and_no_setting_is_unknown(tmp_path: Path) -> None:
    root = _repo(tmp_path, overrides=(("tools/typo.py", "meant tools/one.py"), ("framework.lock", "no")))
    assert _check(root) == [
        "[override-unknown] framework.lock: names no locked file and no setting; fix the name or remove it",
        "[override-unknown] tools/typo.py: names no locked file and no setting; fix the name or remove it",
    ]


def test_a_directory_that_cannot_be_read_is_unreadable_not_missing_and_an_override_does_not_hide_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _repo(tmp_path, overrides=(("tools/one.py", "pinned"),))
    real = fs.os.lstat

    def denied(path, *args, **kwargs):
        if str(path).endswith("one.py"):
            raise PermissionError(13, "denied")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(fs.os, "lstat", denied)
    found = _check(root)
    assert len(found) == 1
    assert found[0].startswith("[unreadable] tools/one.py: cannot be read, so it was not checked")


def test_a_lock_nested_deeply_enough_to_overflow_the_parser_is_a_lock_finding_not_a_traceback(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "framework.lock").write_text("[" * 200000, encoding="utf-8")
    found = _check(root)
    assert len(found) == 1
    assert found[0].startswith("[lock] framework.lock: cannot be read")


def test_a_folder_that_cannot_be_resolved_is_unreadable_and_the_other_files_are_still_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Before Python 3.13 a symlink loop makes ``Path.resolve`` raise ``RuntimeError``; the check must not abort."""
    root = _repo(tmp_path, overrides=(("tools/one.py", "pinned"),))
    (root / "AGENTS.md").write_text("changed\n", encoding="utf-8")
    real = Path.resolve

    def loop(self: Path, *args, **kwargs):
        if self.name == "tools":
            raise RuntimeError("Symlink loop from " + str(self))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", loop)
    found = _check(root)
    assert [f.split(":")[0] for f in found] == [
        "[edited] AGENTS.md",
        "[unreadable] tools/one.py",
    ]  # an override does not hide it
    assert "cannot be resolved" in found[1]


def test_a_real_symlink_loop_is_a_finding_not_a_traceback(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "tools/one.py").unlink()
    (root / "tools").rmdir()
    try:
        (root / "tools").symlink_to("tools", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")
    found = _check(root)
    assert any(f.startswith("[") and "tools/one.py" in f for f in found)
    assert not any("AGENTS.md" in f for f in found)


@pytest.mark.parametrize("handler", ["onexc", "onerror"])
def test_remove_tree_logs_a_failure_that_is_not_a_delete_and_never_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, handler: str
) -> None:
    """rmtree reports a folder it cannot open with ``os.open`` as the function; calling that again with the name
    alone raises ``TypeError``, which the ``OSError`` handler does not take (the same fault as the gate's, #385)."""
    import os

    error = PermissionError(13, "Permission denied")

    def rmtree(path: Path, **kwargs: object) -> None:
        if "onexc" in kwargs:
            kwargs["onexc"](os.open, str(path), error)  # type: ignore[operator]
        else:
            kwargs["onerror"](os.open, str(path), (PermissionError, error, None))  # type: ignore[operator]

    monkeypatch.setattr(fs.shutil, "rmtree", rmtree)
    if handler == "onerror":
        monkeypatch.setattr(fs.sys, "version_info", (3, 11, 0))
    fs.remove_tree(tmp_path)


# ---- a lock key this system cannot encode is a finding (#413)
SURROGATE = "tools/" + chr(0xD800) + ".py"  # a lone surrogate: no POSIX system can turn it into a file name
NULL = "tools/a" + chr(0) + "b.py"


def _locked_also(root: Path, key: str) -> None:
    """Add ``key`` to the lock of ``root``, beside the files that are really there."""
    lock = json.loads((root / "framework.lock").read_text(encoding="utf-8"))
    lock["files"][key] = ini.lock_hash(b"x")
    (root / "framework.lock").write_text(json.dumps(lock), encoding="utf-8")


def test_a_lock_key_the_system_cannot_encode_is_one_unreadable_finding_and_exit_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On a POSIX system ``os.lstat`` raises ``UnicodeEncodeError`` (a ``ValueError``) for a lone surrogate. Windows
    stores the name and answers "not found", so there the test substitutes the raise POSIX makes."""
    root = _repo(tmp_path)
    _locked_also(root, SURROGATE)
    if sys.platform == "win32":
        real = fs.os.lstat

        def lstat(path: object, *args: object, **kwargs: object) -> object:
            if chr(0xD800) in str(path):
                raise UnicodeEncodeError("utf-8", str(path), 0, 1, "surrogates not allowed")
            return real(path, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(fs.os, "lstat", lstat)
    found = fs.check(root)
    assert [(f.rule, f.path) for f in found] == [("unreadable", SURROGATE)]
    assert "cannot be read by this system, so it was not checked" in found[0].detail
    assert fs.main(["--check", "--root", str(root)]) == 1


def test_a_null_character_in_a_lock_key_is_refused_where_the_lock_is_read(tmp_path: Path) -> None:
    """The lock's reader refuses a control character in a key, so this one never reaches a file read."""
    root = _repo(tmp_path)
    _locked_also(root, NULL)
    found = fs.check(root)
    assert [(f.rule, f.path) for f in found] == [("lock", "framework.lock")]
    assert fs.main(["--check", "--root", str(root)]) == 1


def test_a_path_with_a_null_character_is_unreadable_if_one_reaches_the_file_read(tmp_path: Path) -> None:
    """No substitute here: every system raises ``ValueError`` for an embedded null character."""
    root = _repo(tmp_path)
    found, accepted = fs._file(root, root.resolve(), NULL, ini.lock_hash(b"x"), "pinned")
    assert [(f.rule, f.path) for f in found] == [("unreadable", NULL)]
    assert accepted is None  # an override does not hide it


@pytest.mark.parametrize("step", ["resolve", "lstat", "read_bytes"])
def test_a_value_error_from_any_read_of_a_locked_file_is_unreadable_and_the_others_are_still_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    root = _repo(tmp_path)
    (root / "AGENTS.md").write_text("changed\n", encoding="utf-8")
    error = ValueError("embedded null character")
    if step == "resolve":
        real_resolve = Path.resolve

        def resolve(self: Path, *args: object, **kwargs: object) -> Path:
            if self.name == "tools":
                raise error
            return real_resolve(self, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(Path, "resolve", resolve)
    elif step == "lstat":
        real_lstat = fs.os.lstat

        def lstat(path: object, *args: object, **kwargs: object) -> object:
            if str(path).endswith("one.py"):
                raise error
            return real_lstat(path, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(fs.os, "lstat", lstat)
    else:
        real_read = Path.read_bytes

        def read_bytes(self: Path) -> bytes:
            if self.name == "one.py":
                raise error
            return real_read(self)

        monkeypatch.setattr(Path, "read_bytes", read_bytes)
    found = fs.check(root)
    assert [(f.rule, f.path) for f in found] == [("edited", "AGENTS.md"), ("unreadable", "tools/one.py")]


# ---- the merge policy
def _with_policy(root: Path, who: str, module: str) -> Path:
    """``root``'s framework.toml with one ``[[merge_policy]]`` table appended, as a person would write it."""
    table = f'\n[[merge_policy]]\nwho = "{who}"\nmodule = "{module}"\nwhen = "its review passed"\nreason = "r"\n'
    with (root / "framework.toml").open("a", encoding="utf-8") as handle:
        handle.write(table)
    return root


def test_a_merge_policy_for_a_template_module_that_is_off_is_a_finding(tmp_path: Path) -> None:
    root = _with_policy(_repo(tmp_path), "devblog-bot", "devblog")
    assert _check(root) == [
        "[merge-policy-off] framework.toml: merge_policy[0] lets 'devblog-bot' merge while the template module "
        "'devblog' is on, and it is off: turn the module on or remove the policy"
    ]


def test_a_merge_policy_for_a_planned_template_module_is_a_finding_too(tmp_path: Path) -> None:
    root = _with_policy(_repo(tmp_path), "journal-bot", "journal")  # the fixture's journal is planned
    assert [f.rule for f in fs.check(root)] == ["merge-policy-off"]


def test_a_merge_policy_in_force_is_no_finding_and_is_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _with_policy(_with_policy(_repo(tmp_path), "coordinator", "ai-studio"), "uv-bot", "python-uv")
    assert _check(root) == []
    assert fs.main(["--check", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "merge policy in force: coordinator (ai-studio): its review passed" in out
    assert "merge policy in force: uv-bot (python-uv): its review passed" in out
    assert "sync check: clean" in out


# ---- a module that is on, with none of its managed files locked (#483)
MANIFEST = """[[rule]]
pattern = "tools/render_process_map.py"
module = "process-map"
kind = "managed"

[[rule]]
pattern = "Docs/knowledge/*"
module = "process-map"
kind = "project-owned"

[[rule]]
pattern = "apps/*"
module = "specimens"
kind = "project-owned"

[[rule]]
pattern = "*"
module = "core"
kind = "managed"
"""


def _with_modules(root: Path, on: tuple[str, ...], overrides: tuple[tuple[str, str], ...] = ()) -> Path:
    """Rewrite ``framework.toml`` with ``on`` switched on, beside the fixture's own modules."""
    modules = dict(fc.parse_framework(_toml(root)).modules)
    modules.update({name: "on" for name in on})
    text = fc.dump_framework(
        fc.parse_framework(
            {
                "framework": {"template_version": "0.1.0"},
                "modules": modules,
                "harnesses": {"enabled": []},
                "checks": {"handoff_max_lines": 150},
                "overrides": [{"target": t, "reason": r} for t, r in overrides],
            }
        )
    )
    (root / "framework.toml").write_text(text, encoding="utf-8")
    return root


def _toml(root: Path) -> dict[str, object]:
    import tomllib

    return tomllib.loads((root / "framework.toml").read_text(encoding="utf-8"))


def _locked_manifest(tmp_path: Path, extra: dict[str, str] | None = None, manifest: str = MANIFEST) -> Path:
    return _repo(tmp_path, {**FILES, ini.MANIFEST_NAME: manifest, **(extra or {})})


def test_a_module_on_with_none_of_its_managed_files_locked_is_found_and_names_the_procedure(tmp_path: Path) -> None:
    root = _with_modules(_locked_manifest(tmp_path), ("process-map",))
    (found,) = fs.check(root)
    assert (found.rule, found.path) == ("module-absent", "framework.toml")
    assert "process-map" in found.detail and "Turning a module on" in found.detail


def test_a_module_on_with_one_of_its_managed_files_locked_is_not_found(tmp_path: Path) -> None:
    root = _locked_manifest(tmp_path, {"tools/render_process_map.py": "print('map')\n"})
    assert _check(_with_modules(root, ("process-map",))) == []


def test_a_module_that_is_off_or_planned_needs_none_of_its_files(tmp_path: Path) -> None:
    root = _locked_manifest(tmp_path)
    assert fc.parse_framework(_toml(root)).modules.get("process-map") == "planned"
    assert _check(root) == []


def test_a_module_whose_rules_are_all_project_owned_is_not_checked(tmp_path: Path) -> None:
    assert _check(_with_modules(_locked_manifest(tmp_path), ("specimens",))) == []


def test_a_locked_file_counts_for_the_first_rule_that_matches_it_as_init_classifies(tmp_path: Path) -> None:
    manifest = MANIFEST.replace('[[rule]]\npattern = "tools/render_process_map.py"', '[[rule]]\npattern = "tools/x.py"')
    manifest = '[[rule]]\npattern = "tools/x.py"\nmodule = "core"\nkind = "managed"\n\n' + manifest
    root = _locked_manifest(tmp_path, {"tools/x.py": "x = 1\n"}, manifest)
    (found,) = fs.check(_with_modules(root, ("process-map",)))
    assert found.rule == "module-absent"


def test_each_module_on_without_its_files_is_its_own_finding(tmp_path: Path) -> None:
    manifest = MANIFEST + '\n[[rule]]\npattern = "devblog/*"\nmodule = "devblog"\nkind = "managed"\n'
    root = _with_modules(_locked_manifest(tmp_path, manifest=manifest), ("process-map", "devblog"))
    found = fs.check(root)
    assert [(f.rule, f.path) for f in found] == [("module-absent", "framework.toml")] * 2
    assert "devblog" in found[0].detail and "process-map" in found[1].detail


def test_a_locked_manifest_that_cannot_be_read_as_one_is_a_finding_never_a_pass(tmp_path: Path) -> None:
    reason = "the project keeps its own manifest; rule: framework-manifest.toml is the template's"
    root = _locked_manifest(tmp_path)
    (root / ini.MANIFEST_NAME).write_text("[[rule]]\npattern = 1\n", encoding="utf-8")
    found = fs.check(_with_modules(root, ("process-map",), ((ini.MANIFEST_NAME, reason),)))
    assert [(f.rule, f.path) for f in found] == [("unreadable", ini.MANIFEST_NAME)]
    assert "no module was checked" in found[0].detail


def test_an_edited_manifest_that_cannot_be_read_is_one_finding_not_two(tmp_path: Path) -> None:
    root = _with_modules(_locked_manifest(tmp_path), ("process-map",))
    (root / ini.MANIFEST_NAME).write_text("not toml [", encoding="utf-8")
    assert [(f.rule, f.path) for f in fs.check(root)] == [("edited", ini.MANIFEST_NAME)]


def test_a_manifest_deleted_under_an_override_skips_the_module_check_without_a_finding(tmp_path: Path) -> None:
    reason = "the project keeps no manifest; rule: framework-manifest.toml is the template's"
    root = _locked_manifest(tmp_path)
    (root / ini.MANIFEST_NAME).unlink()
    assert _check(_with_modules(root, ("process-map",), ((ini.MANIFEST_NAME, reason),))) == []


def test_a_lock_without_a_manifest_has_no_module_check(tmp_path: Path) -> None:
    assert _check(_with_modules(_repo(tmp_path), ("process-map",))) == []


def test_the_command_line_exits_one_on_a_module_without_its_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _with_modules(_locked_manifest(tmp_path), ("process-map",))
    assert fs.main(["--check", "--root", str(root)]) == 1
    assert "[module-absent] framework.toml" in capsys.readouterr().out


PROJECT = {
    "name": "Example Project",
    "slug": "example-project",
    "owner": {"name": "Ada Example", "email": "ada@example.org"},
    "default_branch": "main",
    "signoff": True,
    "hygiene": [],
}


KEEP_MANIFEST = "the project keeps its own manifest; rule: framework-manifest.toml is the template's"


def test_a_pattern_with_the_day_token_matches_the_rendered_file_it_locked(tmp_path: Path) -> None:
    manifest = '[[rule]]\npattern = "notes/{{today}}.md"\nmodule = "process-map"\nkind = "parametrised"\n\n' + MANIFEST
    root = _locked_manifest(tmp_path, {"notes/2026-10-15.md": "# notes\n"}, manifest)
    assert _check(_with_modules(root, ("process-map",))) == []


def test_a_pattern_with_the_slug_placeholders_matches_the_rendered_file_it_locked(tmp_path: Path) -> None:
    manifest = (
        '[[rule]]\npattern = "notes/your-project-name.md"\nmodule = "process-map"\nkind = "parametrised"\n\n'
        '[[rule]]\npattern = "devblog/your_project_name.md"\nmodule = "devblog"\nkind = "parametrised"\n\n' + MANIFEST
    )
    files = {"notes/example-project.md": "# notes\n", "devblog/example_project.md": "# lanes\n"}
    root = _locked_manifest(tmp_path, files, manifest)
    (root / "project.json").write_text(json.dumps(PROJECT), encoding="utf-8")
    assert _check(_with_modules(root, ("process-map", "devblog"))) == []


def test_without_a_readable_project_json_the_placeholders_are_matched_as_written(tmp_path: Path) -> None:
    manifest = '[[rule]]\npattern = "notes/your-project-name.md"\nmodule = "process-map"\nkind = "parametrised"\n\n'
    root = _locked_manifest(tmp_path, {"notes/your-project-name.md": "# notes\n"}, manifest + MANIFEST)
    (root / "project.json").write_text("{not json", encoding="utf-8")
    assert _check(_with_modules(root, ("process-map",))) == []


def test_a_folder_in_place_of_the_manifest_is_unreadable_not_read(tmp_path: Path) -> None:
    root = _locked_manifest(tmp_path)
    (root / ini.MANIFEST_NAME).unlink()
    (root / ini.MANIFEST_NAME).mkdir()
    found = fs.check(_with_modules(root, ("process-map",), ((ini.MANIFEST_NAME, KEEP_MANIFEST),)))
    assert [(f.rule, f.path) for f in found] == [("unreadable", ini.MANIFEST_NAME)]
    assert "not a regular file" in found[0].detail


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="a named pipe needs os.mkfifo, which this system lacks")
def test_a_named_pipe_in_place_of_the_manifest_is_unreadable_and_never_waited_on(tmp_path: Path) -> None:
    root = _locked_manifest(tmp_path)
    (root / ini.MANIFEST_NAME).unlink()
    os.mkfifo(root / ini.MANIFEST_NAME)
    _with_modules(root, ("process-map",), ((ini.MANIFEST_NAME, KEEP_MANIFEST),))
    result: list[list[fs.Finding]] = []
    worker = threading.Thread(target=lambda: result.append(fs.check(root)), daemon=True)
    worker.start()
    worker.join(timeout=10)
    if worker.is_alive():  # unblock the reader so the daemon thread can end, then fail
        with open(root / ini.MANIFEST_NAME, "w", encoding="utf-8"):
            pass
        pytest.fail("the check waited on a named pipe in place of the manifest")
    assert [(f.rule, f.path) for f in result[0]] == [("unreadable", ini.MANIFEST_NAME)]


class _Stream(io.TextIOWrapper):
    """A text stream over bytes in a legacy code page, a terminal or not, as a console or a redirect gives."""

    def __init__(self, *, tty: bool, encoding: str = "cp1252") -> None:
        super().__init__(io.BytesIO(), encoding=encoding, errors="strict", newline="\n")
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty

    def written(self) -> bytes:
        self.flush()
        return self.buffer.getvalue()  # type: ignore[attr-defined]


class _ClosedTty(_Stream):
    def isatty(self) -> bool:
        raise ValueError("I/O operation on closed file")


def test_a_report_redirected_to_a_file_is_written_as_utf8_whatever_the_code_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)  # a shell that sets it is the person's choice (issue 517)
    stream = _Stream(tty=False)
    fs.set_up_stream(stream)
    stream.write("### <PREFIX>-<n> \u00b7 <title>\n")
    assert stream.written() == "### <PREFIX>-<n> \u00b7 <title>\n".encode("utf-8")  # issue 489, finding 2


def test_a_report_to_a_terminal_keeps_the_terminals_encoding() -> None:
    stream = _Stream(tty=True)
    fs.set_up_stream(stream)
    stream.write("\u00b7\u2192\n")  # the arrow has no cp1252 byte, so it is escaped, never a crash
    assert stream.written() == b"\xb7\\u2192\n"


def test_a_stream_that_cannot_say_whether_it_is_a_terminal_is_left_as_it_is() -> None:
    stream = _ClosedTty(tty=False)
    fs.set_up_stream(stream)
    assert stream.encoding == "cp1252"
    fs.set_up_stream(io.StringIO())  # no reconfigure at all: nothing to do, and no error


def test_main_sets_up_both_streams_before_it_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)  # issue 517
    out, err = _Stream(tty=False), _Stream(tty=False)
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    assert fs.main(["--check", "--root", str(tmp_path / "nowhere")]) == 2
    assert (out.encoding, err.encoding) == ("utf-8", "utf-8")


def test_an_encoding_the_person_set_is_kept_on_a_redirect(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    stream = _Stream(tty=False)
    fs.set_up_stream(stream)
    assert stream.encoding == "cp1252"  # PYTHONIOENCODING is the person's own choice, and wins
    stream.write("\u2192\n")
    assert stream.written() == b"\\u2192\n"  # still escaped, never a crash


def test_the_script_redirected_to_a_file_writes_utf8(tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    missing = tmp_path / "nowhere\u00b7x"
    report = tmp_path / "report.txt"
    with report.open("wb") as out:
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "framework_sync.py"), "--check", "--root", str(missing)],
            stdout=out,
            stderr=subprocess.STDOUT,
            env=env,
            check=False,
        )
    assert result.returncode == 2
    assert "nowhere\u00b7x".encode("utf-8") in report.read_bytes()  # issue 489: not one code-page byte
