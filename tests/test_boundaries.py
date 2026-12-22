"""
Framework: tests for tools/boundaries.py (the layer rules of src/, read from the source).
Package: tests/test_boundaries

Every rule has a fixture that breaks exactly that rule and requires the finding, with its file and line, and the fixture
unbroken passes. The last test holds the repository's own ``src/`` to its own ``[layers]``.
"""

from __future__ import annotations

import ast
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import boundaries as b  # noqa: E402
import framework_config as fc  # noqa: E402
import framework_sync as fsync  # noqa: E402

# Fixed text, not the repository's own framework.toml: this file is managed, and a project owns that one.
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
specimens = "on"
lanes = "off"
branch-ownership = "off"
devblog = "off"

[harnesses]
enabled = []

[checks]
handoff_max_lines = 150
"""

CLEAN = {
    "src/core/__init__.py": '"""Core."""\n',
    "src/core/tasks.py": (
        "from __future__ import annotations\n\nimport json\nfrom dataclasses import dataclass\n\n"
        "from core import rules\n\n\n@dataclass\nclass Task:\n    name: str\n"
    ),
    "src/core/rules.py": "def ok() -> bool:\n    return True\n",
    "src/app/__init__.py": '"""App."""\n',
    "src/app/service.py": (
        "from core.tasks import Task\n\nimport numpy\n\n\ndef make(name: str) -> Task:\n    return Task(name)\n"
    ),
}


def _repo(tmp_path: Path, files: dict[str, str] | None = None, **extra: str) -> Path:
    for rel, text in {**(CLEAN if files is None else files), **extra}.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    return tmp_path


def _layers(order=("core", "app"), pure=("core",), unlayered=()) -> fc.LayersConfig:
    return fc.LayersConfig(tuple(order), tuple(pure), tuple(unlayered))


def _scan(root: Path, layers: fc.LayersConfig | None = None) -> list[str]:
    return [str(f) for f in b.scan(root / "src", layers if layers is not None else _layers(), root)]


# ---- the unbroken project passes
def test_a_project_that_keeps_its_layers_has_no_findings(tmp_path: Path) -> None:
    assert _scan(_repo(tmp_path)) == []


def test_a_missing_src_has_nothing_to_hold(tmp_path: Path) -> None:
    assert _scan(tmp_path) == []


# ---- higher-layer
@pytest.mark.parametrize(
    ("source", "line"),
    [
        ("import app\n", 1),
        ("from app import service\n", 1),
        ("from app.service import make\n", 1),
        ("import app.service as s\n", 1),
        ("x = 1\n\n\ndef late():\n    from app import service\n", 5),  # inside a function: counted
        ("try:\n    import app\nexcept ImportError:\n    app = None\n", 2),  # under try
        (
            "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    from app import service\n",
            4,
        ),  # type-only: counted
    ],
)
def test_a_lower_layer_importing_a_higher_one_is_found_with_its_line(tmp_path: Path, source: str, line: int) -> None:
    root = _repo(tmp_path, **{"src/core/rules.py": source})
    found = _scan(root, _layers(pure=()))
    assert found == [
        f"[higher-layer] src/core/rules.py:{line}: 'core' imports 'app', a higher layer (order: core, app)"
    ]


def test_a_higher_layer_importing_a_lower_one_is_fine(tmp_path: Path) -> None:
    assert _scan(_repo(tmp_path), _layers(pure=())) == []


def test_the_layer_names_and_their_order_come_from_the_table(tmp_path: Path) -> None:
    """Reverse the order and the same import becomes the violation."""
    root = _repo(tmp_path)
    found = _scan(root, _layers(order=("app", "core"), pure=()))
    assert [f.split(":")[0] for f in found] == ["[higher-layer] src/app/service.py"]


# ---- impure
@pytest.mark.parametrize("module", ["numpy", "PySide6", "requests"])
def test_a_pure_layer_importing_a_third_party_package_is_found(tmp_path: Path, module: str) -> None:
    root = _repo(tmp_path, **{"src/core/rules.py": f"import {module}\n"})
    assert _scan(root) == [
        f"[impure] src/core/rules.py:1: pure layer 'core' imports '{module}', which is not the standard library"
    ]


@pytest.mark.parametrize(
    "line",
    [
        "import os",
        "import json",
        "from __future__ import annotations",
        "from typing import Any",
        "import core",
        "from core import tasks",
        "from . import tasks",
        "from .tasks import Task",
    ],
)
def test_a_pure_layer_may_import_the_standard_library_and_itself(tmp_path: Path, line: str) -> None:
    root = _repo(tmp_path, **{"src/core/rules.py": line + "\n"})
    assert not [f for f in _scan(root) if f.startswith("[impure]")]


def test_a_pure_layer_may_not_import_another_layer_even_a_lower_pure_one(tmp_path: Path) -> None:
    files = {"src/base/__init__.py": "", "src/core/__init__.py": "", "src/core/a.py": "import base\n"}
    root = _repo(tmp_path, files)
    found = _scan(root, _layers(order=("base", "core"), pure=("base", "core")))
    assert found == ["[impure] src/core/a.py:1: pure layer 'core' imports 'base', which is not the standard library"]


def test_an_impure_layer_may_use_third_party_packages(tmp_path: Path) -> None:
    assert not [f for f in _scan(_repo(tmp_path)) if "numpy" in f]  # app imports numpy and is not pure


# ---- unlisted and missing
def test_a_package_in_neither_list_is_found_and_listing_it_clears_the_finding(tmp_path: Path) -> None:
    root = _repo(tmp_path, **{"src/extra/__init__.py": "", "src/extra/x.py": "y = 1\n"})
    assert _scan(root) == ["[unlisted] src/extra: is in neither layers.order nor layers.unlayered of framework.toml"]
    assert _scan(root, _layers(unlayered=("extra",))) == []


def test_a_module_file_at_the_top_of_src_is_a_package_too(tmp_path: Path) -> None:
    root = _repo(tmp_path, **{"src/helper.py": "y = 1\n"})
    assert _scan(root) == ["[unlisted] src/helper: is in neither layers.order nor layers.unlayered of framework.toml"]


def test_a_name_in_order_with_no_package_is_found(tmp_path: Path) -> None:
    found = _scan(_repo(tmp_path), _layers(order=("core", "app", "ui")))
    assert found == ["[missing] src: layers.order names 'ui', which is not a package of src/"]


@pytest.mark.parametrize("entry", ["__pycache__/x.py", ".hidden/x.py", "pkg.egg-info/x.py", "__init__.py"])
def test_caches_hidden_entries_and_egg_info_are_not_packages(tmp_path: Path, entry: str) -> None:
    assert _scan(_repo(tmp_path, **{f"src/{entry}": "x = 1\n"})) == []


def test_a_folder_with_no_python_is_not_a_package(tmp_path: Path) -> None:
    assert _scan(_repo(tmp_path, **{"src/assets/logo.txt": "x"})) == []


# ---- cycle
def test_two_modules_importing_each_other_are_a_cycle(tmp_path: Path) -> None:
    root = _repo(tmp_path, **{"src/core/a.py": "from . import b\n", "src/core/b.py": "from . import a\n"})
    found = [f for f in _scan(root) if f.startswith("[cycle]")]
    assert found == ["[cycle] src/core/a.py: modules import each other in a ring: core.a -> core.b -> core.a"]


@pytest.mark.parametrize(
    ("a", "b_"),
    [
        ("import core.b\n", "import core.a\n"),
        ("from core import b\n", "from core import a\n"),
        ("from core.b import x\n", "from core.a import y\n"),
        ("from .b import x\n", "from .a import y\n"),
        ("def f():\n    import core.b\n", "import core.a\n"),  # a late import is still a ring
    ],
)
def test_every_spelling_of_the_ring_is_found(tmp_path: Path, a: str, b_: str) -> None:
    root = _repo(tmp_path, **{"src/core/a.py": a, "src/core/b.py": b_})
    assert any(f.startswith("[cycle]") for f in _scan(root))


def test_a_one_way_import_and_a_self_import_are_not_a_cycle(tmp_path: Path) -> None:
    root = _repo(tmp_path, **{"src/core/a.py": "from . import b\nimport core.a\n", "src/core/b.py": "x = 1\n"})
    assert not [f for f in _scan(root) if f.startswith("[cycle]")]


def test_a_ring_of_three_is_one_finding(tmp_path: Path) -> None:
    files = {"src/core/a.py": "import core.b\n", "src/core/b.py": "import core.c\n", "src/core/c.py": "import core.a\n"}
    found = [f for f in _scan(_repo(tmp_path, **files)) if f.startswith("[cycle]")]
    assert found == ["[cycle] src/core/a.py: modules import each other in a ring: core.a -> core.b -> core.c -> core.a"]


def test_a_long_ring_does_not_run_out_of_stack(tmp_path: Path) -> None:
    """The search is iterative: a ring of thousands of modules is still found, and does not raise RecursionError."""
    count = 1500
    files = {"src/core/__init__.py": ""}
    for i in range(count):
        files[f"src/core/m{i}.py"] = f"import core.m{(i + 1) % count}\n"
    found = [f for f in _scan(_repo(tmp_path, files), _layers(pure=())) if f.startswith("[cycle]")]
    assert len(found) == 1 and found[0].count("->") == count


# ---- outside
@pytest.mark.parametrize(
    "line", ["import tools.check", "from tools import check", "import tests", "from tests.helpers import x"]
)
def test_src_may_not_import_the_tools_or_the_tests(tmp_path: Path, line: str) -> None:
    root = _repo(tmp_path, **{"src/app/service.py": line + "\n"})
    found = _scan(root)
    assert (
        found
        and found[0].startswith("[outside] src/app/service.py:1: imports '")
        and "not part of the product" in found[0]
    )


# ---- relative-escape
def test_a_relative_import_that_climbs_out_of_its_package_is_found(tmp_path: Path) -> None:
    root = _repo(tmp_path, **{"src/core/rules.py": "from .. import app\n"})
    assert _scan(root) == ["[relative-escape] src/core/rules.py:1: .. climbs out of its top-level package"]


def test_a_relative_import_inside_a_subpackage_resolves_against_it(tmp_path: Path) -> None:
    files = {
        "src/core/sub/__init__.py": "",
        "src/core/sub/x.py": "from ..rules import ok\nfrom . import y\n",
        "src/core/sub/y.py": "",
    }
    assert _scan(_repo(tmp_path, **files)) == []


# ---- no-layers
def test_src_with_packages_and_no_layers_table_is_a_finding(tmp_path: Path) -> None:
    found = [str(f) for f in b.scan(_repo(tmp_path) / "src", None, tmp_path)]
    assert found == ["[no-layers] src: has packages and framework.toml has no [layers] table"]


def test_an_empty_src_and_no_layers_table_is_fine(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    assert b.scan(tmp_path / "src", None, tmp_path) == []


# ---- unparsable
def test_a_file_that_does_not_parse_is_a_finding_with_its_line(tmp_path: Path) -> None:
    root = _repo(tmp_path, **{"src/core/rules.py": "x = 1\ndef broken(:\n"})
    (finding,) = [f for f in _scan(root) if f.startswith("[unparsable]")]
    assert finding.startswith("[unparsable] src/core/rules.py:2: cannot be read, so it was not checked: SyntaxError")


def test_a_file_that_is_not_valid_text_is_a_finding_not_a_crash(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "src/core/rules.py").write_bytes(b"x = '\xff\xfe'\n# coding: ascii\n")
    assert any(f.startswith("[unparsable] src/core/rules.py") for f in _scan(root))


def test_a_source_too_deeply_nested_to_parse_is_a_finding(tmp_path: Path, monkeypatch) -> None:
    """Whether a given input trips the parser's limit depends on the platform; the rule is what happens when it does."""
    root = _repo(tmp_path)
    real = b.ast.parse

    def parse(source, *args, **kwargs):
        if kwargs.get("filename", "").endswith("rules.py"):
            raise RecursionError("depth")
        return real(source, *args, **kwargs)

    monkeypatch.setattr(b.ast, "parse", parse)
    assert any("RecursionError" in f for f in _scan(root))


def test_a_folder_that_cannot_be_listed_is_a_finding(tmp_path: Path, monkeypatch) -> None:
    root = _repo(tmp_path)
    real_walk = os.walk

    def denying(top, onerror=None, **kwargs):
        if onerror is not None and str(top).endswith("core"):
            onerror(PermissionError(13, "Permission denied", str(Path(top) / "locked")))
        yield from real_walk(top, **kwargs)

    monkeypatch.setattr(b.os, "walk", denying)
    found = _scan(root)
    assert any(f.startswith("[unparsable] src/core/locked: cannot be listed, so it was not checked") for f in found)


# ---- order of the report
def test_findings_are_sorted_by_path_then_line(tmp_path: Path) -> None:
    files = {"src/core/z.py": "import app\n", "src/core/a.py": "x = 1\nimport app\nimport app\n"}
    found = _scan(_repo(tmp_path, **files), _layers(pure=()))
    assert [f.split(" ")[1] for f in found] == ["src/core/a.py:2:", "src/core/a.py:3:", "src/core/z.py:1:"]


# ---- the command line: the workspace at --root
WS_LAYERS = 'order = ["acme_tools_core", "acme_tools"]\npure = ["acme_tools_core"]\n'


def _project(tmp_path: Path, layers: str | None = WS_LAYERS) -> Path:
    """A workspace (``_ws``) with a framework.toml; ``layers`` None leaves the table out."""
    _ws(tmp_path)
    table = f"\n[layers]\n{layers}" if layers is not None else ""
    (tmp_path / "framework.toml").write_text(FRAMEWORK + table, encoding="utf-8")
    return tmp_path


def test_main_exit_codes_and_messages(tmp_path: Path, capsys) -> None:
    root = _project(tmp_path)
    assert b.main(["--root", str(root)]) == 0
    assert "boundaries: clean" in capsys.readouterr().out
    (root / CORE / "src/acme_tools_core/rules.py").write_text("import numpy\n", encoding="utf-8")
    assert b.main(["--root", str(root)]) == 1
    out = capsys.readouterr().out
    assert f"[impure] {CORE}/src/acme_tools_core/rules.py:1:" in out and "boundaries: 1 finding(s)" in out
    assert b.main(["--root", str(tmp_path / "nowhere")]) == 2
    assert "is not a directory" in capsys.readouterr().err


def test_main_with_no_members_and_no_src_says_so_and_passes(tmp_path: Path, capsys) -> None:
    (tmp_path / "framework.toml").write_text(FRAMEWORK, encoding="utf-8")
    assert b.main(["--root", str(tmp_path)]) == 0
    assert "no workspace members, nothing to check" in capsys.readouterr().out


def test_main_on_a_repository_with_a_root_src_is_legacy_src(tmp_path: Path, capsys) -> None:
    (tmp_path / "framework.toml").write_text(FRAMEWORK, encoding="utf-8")
    _repo(tmp_path)  # today's tree: src/core, src/app, no workspace
    assert b.main(["--root", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "[legacy-src] src/app:" in out and "[legacy-src] src/core:" in out


def test_main_without_a_layers_table_but_with_members_is_a_finding(tmp_path: Path, capsys) -> None:
    root = _project(tmp_path, layers=None)
    assert b.main(["--root", str(root)]) == 1
    assert "[no-layers]" in capsys.readouterr().out


def test_main_with_an_unusable_configuration_is_exit_2(tmp_path: Path, capsys) -> None:
    assert b.main(["--root", str(tmp_path)]) == 2  # no framework.toml at all
    assert "cannot run" in capsys.readouterr().err
    _project(tmp_path, layers='order = ["core", "core"]\n')
    assert b.main(["--root", str(tmp_path)]) == 2
    assert "layers.order" in capsys.readouterr().err


def test_verbose_is_the_only_thing_that_makes_it_log(tmp_path: Path) -> None:
    root = _project(tmp_path)
    base = [sys.executable, str(ROOT / "tools" / "boundaries.py"), "--root", str(root)]
    quiet = subprocess.run(base, capture_output=True, text=True, check=False)
    loud = subprocess.run([*base, "-v"], capture_output=True, text=True, check=False)
    assert quiet.returncode == loud.returncode == 0
    assert quiet.stderr == "" and "scanned 4 module(s) in 2 package(s) of apps/acme-tools/src" in loud.stderr


def test_a_non_ascii_path_in_a_finding_does_not_crash_a_narrow_stdout(tmp_path: Path) -> None:
    root = _project(tmp_path)
    (root / CORE / "src" / "acme_tools_core" / ("caf" + chr(0xE9) + ".py")).write_text(
        "import numpy\n", encoding="utf-8"
    )
    ran = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "boundaries.py"), "--root", str(root)],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
    )
    assert ran.returncode == 1 and "Traceback" not in ran.stderr and "caf" + chr(92) + "xe9.py" in ran.stdout


def test_the_finding_format_has_the_rule_the_place_and_the_reason() -> None:
    assert str(b.Finding("impure", "src/core/a.py", 3, "bad")) == "[impure] src/core/a.py:3: bad"
    assert str(b.Finding("missing", "src", 0, "bad")) == "[missing] src: bad"


# ---- what is and is not read
def test_a_non_python_file_at_the_top_of_src_is_not_a_package(tmp_path: Path) -> None:
    assert _scan(_repo(tmp_path, **{"src/README.md": "# notes\n", "src/data.json": "{}"})) == []


def test_a_cache_folder_inside_a_package_is_not_read(tmp_path: Path) -> None:
    assert _scan(_repo(tmp_path, **{"src/core/__pycache__/stale.py": "import app\n"})) == []


def test_an_init_file_resolves_relative_imports_against_its_own_package(tmp_path: Path) -> None:
    root = _repo(tmp_path, **{"src/core/__init__.py": "from . import rules\nfrom .tasks import Task\n"})
    assert _scan(root) == []


def test_findings_are_in_line_order_within_a_file_not_in_the_order_the_tree_was_walked(tmp_path: Path) -> None:
    """``ast.walk`` meets a nested import after the top-level ones that follow it."""
    source = "def late():\n    import app\n\n\nimport app\n"
    found = _scan(_repo(tmp_path, **{"src/core/rules.py": source}), _layers(pure=()))
    assert [f.split(":")[1] for f in found] == ["2", "5"]


# ---- what the first review found
def test_a_package_with_a_leading_underscore_is_real_code_and_is_held_to_the_rules(tmp_path: Path) -> None:
    files = {"src/_core/x.py": "import app\n", "src/app/y.py": "x = 1\n"}
    found = _scan(_repo(tmp_path, files), _layers(order=("_core", "app"), pure=()))
    assert found == ["[higher-layer] src/_core/x.py:1: '_core' imports 'app', a higher layer (order: _core, app)"]


def test_a_package_with_a_leading_underscore_that_is_not_listed_is_found(tmp_path: Path) -> None:
    found = _scan(_repo(tmp_path, **{"src/_private/x.py": "x = 1\n"}))
    assert found == ["[unlisted] src/_private: is in neither layers.order nor layers.unlayered of framework.toml"]


def test_a_symlinked_folder_is_reported_not_silently_skipped(tmp_path: Path) -> None:
    root = _repo(tmp_path, **{"hidden/z.py": "import app\n"})
    try:
        (root / "src" / "core" / "linked").symlink_to(root / "hidden", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")
    found = _scan(root)
    assert found == ["[unparsable] src/core/linked: is a symlinked folder, which is not followed"]


def test_an_unreadable_src_is_a_finding_not_a_traceback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _repo(tmp_path)
    real = Path.iterdir

    def refuse(self: Path):
        if self.name == "src":
            raise PermissionError(13, "Permission denied", str(self))
        return real(self)

    monkeypatch.setattr(Path, "iterdir", refuse)
    found = _scan(root)
    assert len(found) == 1 and found[0].startswith("[unparsable] src: cannot be listed")


def test_a_src_that_is_a_file_is_a_finding(tmp_path: Path) -> None:
    (tmp_path / "src").write_text("not a folder", encoding="utf-8")
    assert _scan(tmp_path) == ["[unparsable] src: is not a folder, so it was not checked"]


def test_a_module_removed_from_a_later_python_is_still_standard_library(tmp_path: Path) -> None:
    """The floor is 3.11, where ``imp`` and ``distutils`` exist; the answer must not depend on the interpreter."""
    root = _repo(tmp_path, **{"src/core/rules.py": "import imp\nimport distutils\nimport telnetlib\n"})
    assert _scan(root) == []


def test_a_package_of_src_that_shares_a_stdlib_name_is_project_code(tmp_path: Path) -> None:
    files = {"src/queue/__init__.py": "", "src/core/rules.py": "import queue\n"}
    found = _scan(_repo(tmp_path, **files), _layers(order=("core", "app", "queue")))
    assert any(f.startswith("[impure] src/core/rules.py:1:") for f in found)


def test_a_ring_is_reported_along_the_imports_that_exist(tmp_path: Path) -> None:
    """a imports c, c imports b, b imports a: sorted order would print a -> b -> c, naming edges that do not exist."""
    files = {"src/core/a.py": "import core.c\n", "src/core/b.py": "import core.a\n", "src/core/c.py": "import core.b\n"}
    found = [f for f in _scan(_repo(tmp_path, **files)) if f.startswith("[cycle]")]
    assert found == ["[cycle] src/core/a.py: modules import each other in a ring: core.a -> core.c -> core.b -> core.a"]


def test_a_ring_with_a_chord_names_a_real_ring_and_says_how_many_modules_are_in_the_group(tmp_path: Path) -> None:
    files = {
        "src/core/a.py": "import core.b\nimport core.c\n",
        "src/core/b.py": "import core.c\n",
        "src/core/c.py": "import core.a\n",
    }
    found = [f for f in _scan(_repo(tmp_path, **files)) if f.startswith("[cycle]")]
    assert found == [
        "[cycle] src/core/a.py: modules import each other in a ring: core.a -> core.c -> core.a"
        " (one ring of 3 modules that depend on each other: core.a, core.b, core.c)"
    ]


def test_importing_a_module_and_a_name_from_the_package_init_keeps_the_edge_to_the_init(tmp_path: Path) -> None:
    files = {
        "src/core/__init__.py": "from core.a import thing\nname = 1\n",
        "src/core/a.py": "from core import b, name\n",
        "src/core/b.py": "x = 1\n",
    }
    found = [f for f in _scan(_repo(tmp_path, files)) if f.startswith("[cycle]")]
    assert found == ["[cycle] src/core/__init__.py: modules import each other in a ring: core -> core.a -> core"]


# ---- the repository's own workspace
def _own_layers() -> fc.LayersConfig | None:
    return fc.load_framework(ROOT / "framework.toml").layers


def test_the_repositorys_own_workspace_keeps_its_own_layers() -> None:
    """The check the rest of this file proves can fail, run on the members that are actually here."""
    found = [str(f) for f in b.scan_workspace(ROOT, _own_layers())]
    assert found == [], "\n".join(found)


def test_the_repositorys_own_layers_catch_the_lowest_package_importing_the_highest(tmp_path: Path) -> None:
    """Prove the live check can fail on this repository's own ``[layers]``: break its rule in a copy and require it."""
    layers = _own_layers()
    members = {p for m in fc.workspace_members(ROOT) for p in m.packages}
    if layers is None or len(layers.order) < 2 or not {layers.order[0], layers.order[-1]} <= members:
        pytest.skip("no two-package [layers] order over the members to break; members with no table fail already")
    copied = tmp_path / "copy"
    # any folder named target, bin or obj is a build's (cargo's, dotnet's) and is left out: a build running beside this
    # test can delete or lock a file mid-copy
    shutil.copytree(
        ROOT,
        copied,
        ignore=shutil.ignore_patterns(
            "__pycache__", ".venv", ".git", "logs", "*.egg-info", "Docs", "tools", "tests", "target", "bin", "obj"
        ),
    )
    lowest, highest = layers.order[0], layers.order[-1]
    owner = next(m for m in fc.workspace_members(copied) if lowest in m.packages)
    probe = copied / owner.path / "src" / lowest / "_probe.py"
    probe.write_text(f"import {highest}\n", encoding="utf-8")
    found = [str(f) for f in b.scan_workspace(copied, layers)]
    want = f"[higher-layer] {owner.path}/src/{lowest}/_probe.py:1: '{lowest}' imports '{highest}', a higher layer"
    assert any(f.startswith(want) for f in found), found


# ---- the workspace: every member's src/, and the rules between members
APP = "apps/acme-tools"
CORE = "packages/python/acme-tools-core"
EXTRA = "packages/python/acme-tools-extra"
REPORT = "apps/acme-report"


AUTHORS = 'authors = [{ name = "Ada Example", email = "ada@example.org" }]\n'


def _manifest(name: str, deps: tuple[str, ...] = (), authors: str = AUTHORS) -> str:
    listed = ", ".join(f'"{d}"' for d in deps)
    return f'[project]\nname = "{name}"\nversion = "0.1.0"\n{authors}dependencies = [{listed}]\n'


def _ws(tmp_path: Path, members: str = '["apps/*", "packages/python/*"]', **files: str) -> Path:
    """A workspace: the app depends on the core, both clean, plus whatever ``files`` adds or replaces."""
    base = {
        "pyproject.toml": f"[tool.uv.workspace]\nmembers = {members}\n",
        f"{APP}/pyproject.toml": _manifest("acme-tools", ("acme-tools-core",)),
        f"{APP}/src/acme_tools/__init__.py": '"""App."""\n',
        f"{APP}/src/acme_tools/cli.py": "from acme_tools_core.tasks import Task\n",
        f"{CORE}/pyproject.toml": _manifest("acme-tools-core"),
        f"{CORE}/src/acme_tools_core/__init__.py": '"""Core."""\n',
        f"{CORE}/src/acme_tools_core/tasks.py": "import json\n\n\nclass Task:\n    pass\n",
    }
    return _repo(tmp_path, {**base, **{k.replace("__", "/"): v for k, v in files.items()}})


def _ws_layers(order=("acme_tools_core", "acme_tools"), pure=("acme_tools_core",), unlayered=()) -> fc.LayersConfig:
    return fc.LayersConfig(tuple(order), tuple(pure), tuple(unlayered))


def _wscan(root: Path, layers: fc.LayersConfig | None = None) -> list[str]:
    return [str(f) for f in b.scan_workspace(root, layers if layers is not None else _ws_layers())]


def _put(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return root


# ---- no-authors: every app and package manifest names its authors (experiments are exempt)
MISSING = (
    "[project] authors is missing or empty: name the people who wrote this member, each with name and email "
    "(Docs/standards/layout.md)"
)


@pytest.mark.parametrize(
    ("authors", "expected"),
    [
        ("", [f"[no-authors] {APP}/pyproject.toml: {MISSING}"]),
        ("authors = []\n", [f"[no-authors] {APP}/pyproject.toml: {MISSING}"]),
        ('authors = "Ada"\n', [f"[no-authors] {APP}/pyproject.toml: {MISSING}"]),
        (
            'authors = [{ name = "Ada", email = "ada@example.org" }, { name = "Bob" }]\n',
            [f"[no-authors] {APP}/pyproject.toml: [project] authors entry 2 has no email"],
        ),
        (
            'authors = [{ email = "ada@example.org" }]\n',
            [f"[no-authors] {APP}/pyproject.toml: [project] authors entry 1 has no name"],
        ),
        (
            'authors = ["Ada", { name = " ", email = "" }]\n',
            [
                f"[no-authors] {APP}/pyproject.toml: [project] authors entry 1 is not a table (name and email)",
                f"[no-authors] {APP}/pyproject.toml: [project] authors entry 2 has no name or email",
            ],
        ),
    ],
    ids=["absent", "empty", "not-a-list", "no-email", "no-name", "neither"],
)
def test_a_member_manifest_without_whole_authors_is_a_finding(tmp_path: Path, authors: str, expected) -> None:
    root = _put(_ws(tmp_path), f"{APP}/pyproject.toml", _manifest("acme-tools", ("acme-tools-core",), authors))
    assert [f for f in _wscan(root) if f.startswith("[no-authors]")] == expected


def test_a_clean_workspace_has_no_authors_finding(tmp_path: Path) -> None:
    assert _wscan(_ws(tmp_path)) == []


def test_a_member_outside_apps_and_packages_needs_no_authors(tmp_path: Path) -> None:
    """The finding is for an app or a package, as the spec and layout.md say; another folder is not held to it."""
    root = _ws(tmp_path, '["apps/*", "packages/python/*", "libs/*"]')
    _put(root, "libs/x/pyproject.toml", _manifest("x", authors=""))
    _put(root, "libs/x/src/x/__init__.py", "")
    layers = _ws_layers(unlayered=("x",))
    assert [f for f in _wscan(root, layers) if f.startswith("[no-authors]")] == []


def test_an_experiment_needs_no_authors(tmp_path: Path) -> None:
    """The owner, 2026-11-06: "experiments should be exempt"."""
    root = _ws(tmp_path, '["apps/*", "packages/python/*", "experiments/*"]')
    _put(root, "experiments/probe/pyproject.toml", _manifest("probe", authors=""))
    _put(root, "experiments/probe/src/probe/__init__.py", "")
    layers = _ws_layers(unlayered=("probe",))
    assert [f for f in _wscan(root, layers) if f.startswith("[no-authors]")] == []


def test_a_workspace_that_keeps_its_rules_has_no_findings(tmp_path: Path) -> None:
    assert _wscan(_ws(tmp_path)) == []


def test_a_package_importing_an_app_is_app_import(tmp_path: Path) -> None:
    root = _put(_ws(tmp_path), f"{CORE}/src/acme_tools_core/tasks.py", "import json\nimport acme_tools\n")
    found = [f for f in _wscan(root, _ws_layers(pure=())) if f.startswith("[app-import]")]
    assert found == [
        f"[app-import] {CORE}/src/acme_tools_core/tasks.py:2: 'acme_tools_core' imports 'acme_tools', an app; "
        "a package never imports an app"
    ]


def test_an_app_importing_a_package_is_not_app_import(tmp_path: Path) -> None:
    assert not [f for f in _wscan(_ws(tmp_path)) if f.startswith("[app-import]")]  # the control: the allowed direction


def test_an_app_importing_another_app_is_app_to_app(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    _put(root, f"{REPORT}/pyproject.toml", _manifest("acme-report", ("acme-tools",)))
    _put(root, f"{REPORT}/src/acme_report/__init__.py", "")
    _put(root, f"{REPORT}/src/acme_report/main.py", "x = 1\n\n\n\nimport acme_tools\n")
    layers = _ws_layers(order=("acme_tools_core", "acme_tools", "acme_report"))
    found = [f for f in _wscan(root, layers) if f.startswith("[app-to-app]")]
    assert found == [
        f"[app-to-app] {REPORT}/src/acme_report/main.py:5: 'acme_report' imports 'acme_tools', another app; "
        "move what they share into a package"
    ]


def test_two_apps_that_each_import_only_packages_are_not_app_to_app(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    _put(root, f"{REPORT}/pyproject.toml", _manifest("acme-report", ("acme-tools-core",)))
    _put(root, f"{REPORT}/src/acme_report/__init__.py", "import acme_tools_core\n")
    layers = _ws_layers(order=("acme_tools_core", "acme_tools", "acme_report"))
    assert _wscan(root, layers) == []


def test_importing_a_member_the_manifest_does_not_declare_is_undeclared(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    _put(root, f"{EXTRA}/pyproject.toml", _manifest("acme-tools-extra"))
    _put(root, f"{EXTRA}/src/acme_tools_extra/__init__.py", "")
    _put(root, f"{APP}/src/acme_tools/store.py", "import json\nimport acme_tools_extra\n")
    layers = _ws_layers(order=("acme_tools_core", "acme_tools_extra", "acme_tools"))
    found = [f for f in _wscan(root, layers) if f.startswith("[undeclared]")]
    assert found == [
        f"[undeclared] {APP}/src/acme_tools/store.py:2: 'acme_tools' imports 'acme_tools_extra', a member its manifest "
        f"does not depend on: add it to {APP}/pyproject.toml"
    ]


def test_importing_a_declared_member_is_not_undeclared(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    _put(root, f"{EXTRA}/pyproject.toml", _manifest("acme-tools-extra"))
    _put(root, f"{EXTRA}/src/acme_tools_extra/__init__.py", "")
    _put(root, f"{APP}/pyproject.toml", _manifest("acme-tools", ("acme-tools-core", "Acme_Tools.Extra>=0.1")))
    _put(root, f"{APP}/src/acme_tools/store.py", "import acme_tools_extra\n")
    layers = _ws_layers(order=("acme_tools_core", "acme_tools_extra", "acme_tools"))
    assert _wscan(root, layers) == []


def _with_extras(tmp_path: Path, extras: str) -> list[str]:
    """The ``undeclared`` findings when the app imports the extra member and its manifest ends with ``extras``."""
    root = _ws(tmp_path)
    _put(root, f"{EXTRA}/pyproject.toml", _manifest("acme-tools-extra"))
    _put(root, f"{EXTRA}/src/acme_tools_extra/__init__.py", "")
    _put(root, f"{APP}/pyproject.toml", _manifest("acme-tools", ("acme-tools-core",)) + extras)
    _put(root, f"{APP}/src/acme_tools/store.py", "import acme_tools_extra\n")
    layers = _ws_layers(order=("acme_tools_core", "acme_tools_extra", "acme_tools"))
    return [f for f in _wscan(root, layers) if f.startswith("[undeclared]")]


@pytest.mark.parametrize(
    "extras",
    [
        '\n[project.optional-dependencies]\nfast = ["Acme_Tools.Extra>=0.1"]\n',
        '\n[project.optional-dependencies]\na = ["numba"]\nb = ["x", "acme-tools-extra[x]; os_name != \'nt\'"]\n',
    ],
)
def test_a_member_declared_in_an_extra_is_not_undeclared(tmp_path: Path, extras: str) -> None:
    # #349: an optional member-to-member dependency is declared, and its import is the importer's to guard
    assert _with_extras(tmp_path, extras) == []


@pytest.mark.parametrize(
    "extras",
    [
        '\n[project.optional-dependencies]\nfast = ["numba"]\n',  # an extra that names something else
        'optional-dependencies = "acme-tools-extra"\n',  # not a table
        '\n[project.optional-dependencies]\nfast = "acme-tools-extra"\n',  # a group that is not a list
        '\n[project.optional-dependencies]\nfast = [7, ["acme-tools-extra"]]\n',  # entries that are not text
        '\n[dependency-groups]\ndev = ["acme-tools-extra"]\n',  # a development group is not what the package needs
    ],
)
def test_an_extra_that_does_not_name_the_member_leaves_it_undeclared(tmp_path: Path, extras: str) -> None:
    assert len(_with_extras(tmp_path, extras)) == 1


def test_a_src_no_member_reaches_is_unreached(tmp_path: Path) -> None:
    root = _put(_ws(tmp_path), "apps/acme-web/backend/src/acme_web/__init__.py", "")
    _put(root, "apps/acme-web/backend/pyproject.toml", _manifest("acme-web"))
    found = [f for f in _wscan(root) if f.startswith("[unreached]")]
    assert found == [
        "[unreached] apps/acme-web/backend/src: a src/ no workspace member reaches: add "
        '"apps/acme-web/backend" to [tool.uv.workspace] members'
    ]


def test_a_nested_src_the_members_name_is_reached(tmp_path: Path) -> None:
    root = _ws(tmp_path, members='["apps/*", "packages/python/*", "apps/acme-web/*"]')
    _put(root, "apps/acme-web/backend/src/acme_web/__init__.py", "")
    _put(root, "apps/acme-web/backend/pyproject.toml", _manifest("acme-web"))
    layers = _ws_layers(order=("acme_tools_core", "acme_tools", "acme_web"))
    assert _wscan(root, layers) == []


def test_a_root_src_with_a_package_is_legacy_src(tmp_path: Path) -> None:
    root = _put(_ws(tmp_path), "src/core/__init__.py", "")
    found = [f for f in _wscan(root) if f.startswith("[legacy-src]")]
    assert found == [
        "[legacy-src] src/core: a root src/ with packages; 0.7.0 moves them into apps/ and packages/ "
        '(Docs/standards/updating.md, "0.7.0: the repository layout")'
    ]


def test_an_empty_root_src_is_not_legacy_src(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    (root / "src").mkdir()
    assert _wscan(root) == []


# ---- legacy-root: a root that builds a project, or a package at the root (the flat shape HogShade had)

ROOT_PROJECT = (
    "[legacy-root] pyproject.toml: the root manifest builds a project; the 0.7.0 root is virtual "
    "(Docs/standards/layout.md): remove [project], moving any package it builds into a member "
    '(Docs/standards/updating.md, "0.7.0: the repository layout")'
)


def _root_package(name: str) -> str:
    return (
        f"[legacy-root] {name}: a package at the root; 0.7.0 moves it into a member "
        '(Docs/standards/updating.md, "0.7.0: the repository layout")'
    )


def _legacy_root(root: Path) -> list[str]:
    return [f for f in _wscan(root) if f.startswith("[legacy-root]")]


FLAT_MANIFEST = (
    '[project]\nname = "acme-tools"\nversion = "0.1.0"\n\n'
    '[build-system]\nrequires = ["setuptools>=68"]\nbuild-backend = "setuptools.build_meta"\n\n'
    '[tool.setuptools.packages.find]\ninclude = ["acme_tools*"]\n'
)
WORKSPACE = '\n[tool.uv.workspace]\nmembers = ["apps/*", "packages/python/*"]\n'


def test_a_root_manifest_with_a_project_table_is_legacy_root(tmp_path: Path) -> None:
    root = _put(_ws(tmp_path), "pyproject.toml", FLAT_MANIFEST + WORKSPACE)
    assert _legacy_root(root) == [ROOT_PROJECT]


def test_a_root_project_with_no_members_is_legacy_root(tmp_path: Path) -> None:
    root = _put(tmp_path, "pyproject.toml", FLAT_MANIFEST)
    assert _legacy_root(root) == [ROOT_PROJECT]


def test_a_project_key_that_is_not_a_table_is_still_legacy_root(tmp_path: Path) -> None:
    root = _put(tmp_path, "pyproject.toml", 'project = "acme-tools"\n')
    assert _legacy_root(root) == [ROOT_PROJECT]


def test_a_package_at_the_root_is_legacy_root(tmp_path: Path) -> None:
    root = _put(_ws(tmp_path), "acme_legacy/__init__.py", "")
    assert _legacy_root(root) == [_root_package("acme_legacy")]


@pytest.mark.parametrize(
    "folder", ["apps", "packages", "experiments", "tools", "tests", "scripts", "launchers", "Docs", "src", ".venv"]
)
def test_the_frameworks_own_folders_and_hidden_ones_are_not_legacy_root(tmp_path: Path, folder: str) -> None:
    root = _put(_ws(tmp_path), f"{folder}/__init__.py", "")
    assert _legacy_root(root) == []


def test_a_root_folder_with_no_init_is_not_legacy_root(tmp_path: Path) -> None:
    root = _put(_ws(tmp_path), "content/shader.py", "")
    assert _legacy_root(root) == []


def test_an_init_that_is_a_folder_is_no_package(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    (root / "acme_data" / "__init__.py").mkdir(parents=True)
    assert _legacy_root(root) == []


@pytest.mark.parametrize("name", ["-x", "--output=x", "acme_café"])
def test_a_package_with_a_hostile_name_is_reported_by_its_name(tmp_path: Path, name: str, capsys) -> None:
    root = _put(_ws(tmp_path), f"{name}/__init__.py", "")
    _put(root, "framework.toml", FRAMEWORK)
    assert _legacy_root(root) == [_root_package(name)]
    assert b.main(["--root", str(root)]) == 1
    assert "[legacy-root]" in capsys.readouterr().out


@pytest.mark.parametrize("folder", ["Tests", "TOOLS", "docs"])
def test_the_frameworks_folders_in_another_case_are_not_legacy_root(tmp_path: Path, folder: str) -> None:
    root = _put(_ws(tmp_path), f"{folder}/__init__.py", "")
    assert _legacy_root(root) == []  # "Tests" is "tests" on a filesystem that ignores case; "docs" is "Docs"


def test_a_root_that_cannot_be_listed_is_a_finding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _ws(tmp_path)
    real = Path.iterdir

    def refuse(self: Path):
        if self == root:
            raise PermissionError(13, "Permission denied", str(self))
        return real(self)

    monkeypatch.setattr(Path, "iterdir", refuse)
    found = [str(f) for f in b._legacy_root(root)]
    assert len(found) == 1, found
    assert found[0].startswith(
        "[unparsable] .: the root cannot be listed, so no package at the root was looked for: [Errno 13]"
    )


def test_a_root_folder_that_cannot_be_read_is_a_finding_not_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    root = _put(_ws(tmp_path), "locked/__init__.py", "")
    _put(root, "framework.toml", FRAMEWORK)
    real = Path.stat

    def refuse(self: Path, **kwargs):
        if self == root / "locked" / "__init__.py":
            raise PermissionError(13, "Access is denied", str(self))
        return real(self, **kwargs)

    monkeypatch.setattr(Path, "stat", refuse)
    found = [str(f) for f in b._legacy_root(root)]
    assert len(found) == 1 and found[0].startswith("[unparsable] locked: cannot be read, so it was not checked"), found
    assert b.main(["--root", str(root)]) == 1
    assert "[unparsable] locked" in capsys.readouterr().out


def _loop(link: Path) -> None:
    """``link`` made a symlink to itself, or the test skipped where this account cannot make one."""
    try:
        link.symlink_to(link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")


def test_a_root_folder_that_is_a_symlink_loop_is_a_finding(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    _loop(root / "acme_loop")  # is_dir() says False for a loop and raises nothing: the check must not pass on it
    found = [str(f) for f in b._legacy_root(root)]
    assert len(found) == 1 and found[0].startswith("[unparsable] acme_loop: cannot be read"), found


def test_an_init_that_is_a_symlink_loop_is_a_finding(tmp_path: Path) -> None:
    root = _put(_ws(tmp_path), "acme_tools_flat/core.py", "")
    _loop(root / "acme_tools_flat" / "__init__.py")
    found = [str(f) for f in b._legacy_root(root)]
    assert len(found) == 1 and found[0].startswith("[unparsable] acme_tools_flat: cannot be read"), found


def test_a_dangling_symlink_at_the_root_is_no_package(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    try:
        (root / "gone").symlink_to(root / "nowhere", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")
    assert _legacy_root(root) == []


# ---- class A, swept (the scan of #86 to #139, item 6): every read the tool makes tells missing from unreadable
def _refuse_stat(monkeypatch: pytest.MonkeyPatch, target: Path) -> None:
    """``Path.stat`` of ``target`` refused, as an ACL that denies it would; every other path reads as it is."""
    real = Path.stat

    def stat(self: Path, *args: object, **kwargs: object) -> os.stat_result:
        if self == target:
            raise PermissionError(13, "Permission denied", str(self))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", stat)


def _refuse_listing(monkeypatch: pytest.MonkeyPatch, target: Path) -> None:
    """``os.scandir`` of ``target`` refused, so ``os.walk`` cannot list it; every other folder lists as it is."""
    real = os.scandir

    def scandir(path: object = ".") -> object:
        if Path(os.fspath(path)) == target:
            raise PermissionError(13, "Permission denied", os.fspath(path))
        return real(path)

    monkeypatch.setattr(os, "scandir", scandir)


def _unparsable(found: list[str], where: str) -> list[str]:
    return [f for f in found if f.startswith(f"[unparsable] {where}:")]


@pytest.mark.parametrize("refused", [f"{CORE}/src/acme_hidden", f"{CORE}/src"])
def test_a_member_src_or_entry_that_cannot_be_read_stops_the_run(
    tmp_path: Path, monkeypatch, capsys, refused: str
) -> None:
    """The workspace's own reading (``framework_config``) meets it first and refuses to run: exit 2, never a pass."""
    root = _put(_put(_ws(tmp_path), f"{CORE}/src/acme_hidden/x.py", ""), "framework.toml", FRAMEWORK)
    _refuse_stat(monkeypatch, root / refused)
    assert b.main(["--root", str(root)]) == 2
    assert "Permission denied" in capsys.readouterr().err


def test_a_member_src_entry_that_is_a_symlink_loop_is_a_finding(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    _loop(root / CORE / "src" / "acme_loop")
    assert _unparsable(_wscan(root), f"{CORE}/src/acme_loop"), _wscan(root)


def test_a_symlink_loop_inside_a_package_is_a_finding(tmp_path: Path) -> None:
    """``os.walk`` lists a looping link among the files, not the folders, so the folder rule alone misses it."""
    root = _ws(tmp_path)
    _loop(root / CORE / "src" / "acme_tools_core" / "deep")
    assert _unparsable(_wscan(root), f"{CORE}/src/acme_tools_core/deep"), _wscan(root)


def test_a_root_src_that_cannot_be_read_is_a_finding(tmp_path: Path, monkeypatch) -> None:
    root = _put(_ws(tmp_path), "src/acme_old/__init__.py", "")
    _refuse_stat(monkeypatch, root / "src")
    assert _unparsable(_wscan(root), "src"), _wscan(root)


def test_scan_of_a_src_that_cannot_be_read_is_a_finding(tmp_path: Path, monkeypatch) -> None:
    root = _repo(tmp_path)
    _refuse_stat(monkeypatch, root / "src")
    assert _unparsable(_scan(root), "src"), _scan(root)


def test_scan_of_a_src_that_is_a_symlink_loop_is_a_finding(tmp_path: Path) -> None:
    _loop(tmp_path / "src")
    assert _unparsable(_scan(tmp_path), "src"), _scan(tmp_path)


def test_a_root_manifest_that_cannot_be_read_cannot_run(tmp_path: Path, monkeypatch) -> None:
    root = _put(_ws(tmp_path), "pyproject.toml", FLAT_MANIFEST + WORKSPACE)
    _refuse_stat(monkeypatch, root / "pyproject.toml")
    with pytest.raises(fc.ConfigError, match="pyproject.toml"):
        b._legacy_root(root)


def test_a_folder_under_apps_that_cannot_be_listed_is_a_finding(tmp_path: Path, monkeypatch) -> None:
    root = _put(_ws(tmp_path), "apps/acme-sealed/src/acme_sealed/__init__.py", "")
    _refuse_listing(monkeypatch, root / "apps" / "acme-sealed")
    assert _unparsable(_wscan(root), "apps/acme-sealed"), _wscan(root)


def test_a_folder_whose_kind_cannot_be_read_is_one_finding_not_a_crash(tmp_path: Path, monkeypatch) -> None:
    """Whether an entry is a link is read with ``lstat``, which a folder that can be listed but not searched refuses on
    POSIX: a finding, and not entered (Copilot on #144; ledger P-16)."""
    root = _put(_ws(tmp_path), "apps/acme-sealed/src/acme_sealed/__init__.py", "")
    target = root / "apps" / "acme-sealed"
    real = Path.lstat

    def lstat(self: Path) -> os.stat_result:
        if self == target:
            raise PermissionError(13, "Permission denied", str(self))
        return real(self)

    monkeypatch.setattr(Path, "lstat", lstat)
    findings: list[b.Finding] = []
    list(b._tree(root / "apps", root, findings))
    assert [(f.rule, f.path) for f in findings] == [("unparsable", "apps/acme-sealed")], findings
    assert findings[0].detail.startswith("cannot be read, so it was not checked: [Errno 13]"), findings


def test_a_symlink_loop_under_packages_is_a_finding(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    _loop(root / "packages" / "python" / "acme-loop")
    assert _unparsable(_wscan(root), "packages/python/acme-loop"), _wscan(root)


def test_a_loop_two_walks_meet_is_one_finding(tmp_path: Path) -> None:
    """The member's own walk and the search for unreached src/ folders both pass a loop inside a member: one finding."""
    root = _ws(tmp_path)
    _loop(root / CORE / "src" / "acme_tools_core" / "deep")
    assert len(_unparsable(_wscan(root), f"{CORE}/src/acme_tools_core/deep")) == 1, _wscan(root)


def test_a_linked_folder_under_apps_is_passed_over_by_the_search_for_src(tmp_path: Path) -> None:
    """The search for unreached src/ folders looks for folders, so a link to one that resolves is not a finding."""
    root = _put(_ws(tmp_path), "elsewhere/notes.txt", "x\n")
    try:
        (root / "apps" / "shared").symlink_to(root / "elsewhere", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")
    assert _wscan(root) == []


def test_node_modules_and_a_virtual_environment_are_not_searched(tmp_path: Path) -> None:
    """Installed packages are not the repository's code: what cannot be read inside them is not a finding, and a
    src/ with Python inside them is not an unreached member (the deliberate review of the class A sweep)."""
    root = _put(_ws(tmp_path), "apps/web/node_modules/pkg/src/x.py", "")
    _put(root, "apps/tool/venv/pyvenv.cfg", "home = x\n")
    _put(root, "apps/tool/venv/lib/site-packages/dep/src/y.py", "")
    _loop(root / "apps" / "web" / "node_modules" / "loop")
    assert _wscan(root) == []


def test_scan_reports_an_entry_it_cannot_read(tmp_path: Path, monkeypatch) -> None:
    root = _repo(tmp_path)
    entry = next(p for p in sorted((root / "src").iterdir()) if p.is_dir())
    _refuse_stat(monkeypatch, entry)
    assert _unparsable(_scan(root), entry.relative_to(root).as_posix()), _scan(root)


def test_a_junction_loop_inside_a_package_is_one_finding_not_a_walk_round_it(tmp_path: Path) -> None:
    if sys.platform != "win32" or not hasattr(Path, "is_junction"):
        pytest.skip("a junction is a Windows folder link, recognised from Python 3.12")
    import _winapi  # noqa: PLC0415 - Windows only

    root = _ws(tmp_path)
    package = root / CORE / "src" / "acme_tools_core"
    _winapi.CreateJunction(str(package), str(package / "j"))
    found = _wscan(root)
    assert _unparsable(found, f"{CORE}/src/acme_tools_core/j") and not any("/j/j" in f for f in found), found


def test_the_sweep_leaves_a_clean_workspace_and_a_dangling_link_clean(tmp_path: Path) -> None:
    """The negative control: nothing above fires on a workspace it can read, and a dangling link is nothing there."""
    root = _ws(tmp_path)
    assert _wscan(root) == []
    try:
        (root / CORE / "src" / "acme_tools_core" / "gone").symlink_to(root / "nowhere", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create a symlink")
    assert _wscan(root) == []


def test_a_root_manifest_that_is_not_utf8_cannot_run(tmp_path: Path, capsys) -> None:
    _put(tmp_path, "framework.toml", FRAMEWORK)
    (tmp_path / "pyproject.toml").write_bytes(b'[project]\nname = "\xff"\n')
    assert b.main(["--root", str(tmp_path)]) == 2
    assert "cannot run" in capsys.readouterr().err


def test_legacy_root_logs_what_it_read_and_skipped(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root = _put(_put(_ws(tmp_path), "tests/__init__.py", ""), "acme_legacy/__init__.py", "")
    with caplog.at_level(logging.INFO, logger=b._MODULE_NAME):
        b._legacy_root(root)
    assert "root manifest: virtual" in caplog.text
    assert "skipped tests: the framework's own" in caplog.text
    assert "acme_legacy: a package at the root" in caplog.text


def test_main_fails_the_flat_shape_and_passes_it_once_moved(tmp_path: Path, capsys) -> None:
    flat = tmp_path / "flat"
    _put(flat, "framework.toml", FRAMEWORK)
    _put(flat, "pyproject.toml", FLAT_MANIFEST)
    _put(flat, "acme_tools/__init__.py", '"""Acme tools."""\n')
    _put(flat, "acme_tools/cli.py", "import json\n")
    assert b.main(["--root", str(flat)]) == 1
    out = capsys.readouterr().out
    assert ROOT_PROJECT in out and _root_package("acme_tools") in out

    moved = tmp_path / "moved"  # the layout section's steps: the package in a member, a virtual root
    _put(moved, "framework.toml", FRAMEWORK + '\n[layers]\norder = ["acme_tools"]\n')
    _put(moved, "pyproject.toml", '[tool.uv.workspace]\nmembers = ["packages/python/*"]\n')
    _put(moved, "packages/python/acme-tools/pyproject.toml", _manifest("acme-tools"))
    _put(moved, "packages/python/acme-tools/src/acme_tools/__init__.py", '"""Acme tools."""\n')
    _put(moved, "packages/python/acme-tools/src/acme_tools/cli.py", "import json\n")
    assert b.main(["--root", str(moved)]) == 0, capsys.readouterr().out


def test_todays_rules_hold_across_members(tmp_path: Path) -> None:
    root = _put(_ws(tmp_path), f"{CORE}/src/acme_tools_core/rules.py", "import numpy\n")
    found = _wscan(root, _ws_layers())
    assert found == [
        f"[impure] {CORE}/src/acme_tools_core/rules.py:1: pure layer 'acme_tools_core' imports 'numpy', "
        "which is not the standard library"
    ]
    assert [f for f in _wscan(_ws(tmp_path / "b"), _ws_layers(order=("acme_tools",))) if f.startswith("[unlisted]")]


def test_a_workspace_with_packages_and_no_layers_is_no_layers(tmp_path: Path) -> None:
    found = [str(f) for f in b.scan_workspace(_ws(tmp_path), None)]
    assert found == ["[no-layers] framework.toml: the workspace's members have packages and there is no [layers] table"]


def test_two_members_with_the_same_package_is_duplicate(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    _put(root, "packages/python/other/pyproject.toml", _manifest("other"))
    _put(root, "packages/python/other/src/acme_tools_core/__init__.py", "")
    found = [f for f in _wscan(root) if f.startswith("[duplicate]")]
    assert found == [
        "[duplicate] packages/python/other/src/acme_tools_core: 'acme_tools_core' is also a package of "
        f"{CORE}; one install would hide the other"
    ]


def test_a_namespace_package_and_a_top_level_module_are_held_to_the_member_rules(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    (root / CORE / "src/acme_tools_core/__init__.py").unlink()  # a namespace package now
    _put(root, f"{CORE}/src/acme_tools_core/tasks.py", "import acme_tools\n")
    found = _wscan(root, _ws_layers(pure=()))
    assert any(f.startswith("[app-import]") for f in found), found
    assert any(f.startswith("[undeclared]") for f in found), found


def test_an_app_importing_an_experiment_is_experiment_import(tmp_path: Path) -> None:
    root = _ws(tmp_path, members='["apps/*", "packages/python/*", "experiments/*"]')
    _put(root, "experiments/web/pyproject.toml", _manifest("web"))
    _put(root, "experiments/web/src/web/__init__.py", "")
    _put(root, f"{APP}/pyproject.toml", _manifest("acme-tools", ("acme-tools-core", "web")))
    _put(root, f"{APP}/src/acme_tools/web_bits.py", "import web\n")
    layers = _ws_layers(order=("acme_tools_core", "web", "acme_tools"))
    found = [f for f in _wscan(root, layers) if f.startswith("[experiment-import]")]
    assert found == [
        f"[experiment-import] {APP}/src/acme_tools/web_bits.py:1: 'acme_tools' imports 'web', an experiment; "
        "nothing under apps/ or packages/ depends on one"
    ]


def test_a_member_outside_the_known_roots_gets_no_app_rules(tmp_path: Path) -> None:
    root = _ws(tmp_path, members='["apps/*", "packages/python/*", "libs/*"]')
    _put(root, "libs/l/pyproject.toml", _manifest("l"))
    _put(root, "libs/l/src/l/__init__.py", "")
    _put(root, f"{APP}/pyproject.toml", _manifest("acme-tools", ("acme-tools-core", "l")))
    _put(root, f"{APP}/src/acme_tools/uses_l.py", "import l\n")
    layers = _ws_layers(order=("acme_tools_core", "l", "acme_tools"))
    assert not [f for f in _wscan(root, layers) if f.startswith(("[app-to-app]", "[app-import]"))]


def test_unreached_skips_dot_folders_and_folders_inside_a_member(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    _put(root, f"{APP}/.venv/Lib/site-packages/foo/src/foo/__init__.py", "")
    _put(root, f"{APP}/src/acme_tools/src/__init__.py", "")  # a subpackage called src, inside a member
    assert not [f for f in _wscan(root) if f.startswith("[unreached]")]


def test_main_on_a_malformed_workspace_is_exit_2(tmp_path: Path, capsys) -> None:
    (tmp_path / "framework.toml").write_text(FRAMEWORK, encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = "apps/*"\n', encoding="utf-8")
    assert b.main(["--root", str(tmp_path)]) == 2
    assert "cannot run" in capsys.readouterr().err


def test_undeclared_holds_for_every_package_of_a_member_with_two(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    _put(root, f"{EXTRA}/pyproject.toml", _manifest("acme-tools-extra"))
    _put(root, f"{EXTRA}/src/acme_tools_extra/__init__.py", "")
    _put(root, f"{EXTRA}/src/acme_tools_more/__init__.py", "")  # a second package of the same member
    _put(root, f"{APP}/src/acme_tools/uses.py", "import acme_tools_extra\nimport acme_tools_more\n")
    layers = _ws_layers(order=("acme_tools_core", "acme_tools_extra", "acme_tools_more", "acme_tools"))
    found = [f.split(": ")[0] for f in _wscan(root, layers) if f.startswith("[undeclared]")]
    assert found == [f"[undeclared] {APP}/src/acme_tools/uses.py:1", f"[undeclared] {APP}/src/acme_tools/uses.py:2"]


def test_a_root_src_that_cannot_be_listed_is_a_finding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _put(_ws(tmp_path), "src/core/__init__.py", "")
    real = Path.iterdir

    def refuse(self: Path):
        if self == root / "src":
            raise PermissionError("denied")
        return real(self)

    monkeypatch.setattr(Path, "iterdir", refuse)
    found = [f for f in _wscan(root) if f.startswith("[unparsable] src")]
    assert found and "cannot be listed" in found[0], found


def test_a_nested_member_left_out_of_the_list_is_unreached_even_under_a_listed_one(tmp_path: Path) -> None:
    root = _ws(tmp_path, members='["apps/*", "packages/python/*"]')
    _put(root, "apps/acme-tools/backend/src/acme_backend/__init__.py", "")  # a part under the listed app, not listed
    found = [f for f in _wscan(root) if f.startswith("[unreached]")]
    assert found == [
        "[unreached] apps/acme-tools/backend/src: a src/ no workspace member reaches: add "
        '"apps/acme-tools/backend" to [tool.uv.workspace] members'
    ]


def test_members_with_no_src_still_hold_layers_order_to_what_exists(tmp_path: Path) -> None:
    root = _repo(
        tmp_path,
        {
            "pyproject.toml": '[tool.uv.workspace]\nmembers = ["apps/*"]\n',
            f"{APP}/pyproject.toml": _manifest("acme-tools"),
        },
    )
    found = [f for f in _wscan(root) if f.startswith("[missing]")]
    assert len(found) == 2 and all("not a package of any workspace member" in f for f in found), found


def test_a_v_run_logs_with_the_tools_prefix(tmp_path: Path) -> None:
    """Every tool logs through log_setup: the time, the level and the module, at INFO with -v (logging in tiers)."""
    from test_log_setup import PROBE_LINE, tool_log_line

    line, level = tool_log_line(
        "boundaries", [a.replace("{empty}", str(tmp_path)) for a in ["-v", "--root", "{empty}"]]
    )
    assert PROBE_LINE.fullmatch(line), line
    assert level == 20


# ---- launchers/: the command exists, the pair is whole, the .sh is recorded executable (#358)
SH_LINE = 'exec uv run --project "$(dirname "$0")/.." {name} "$@"'
CMD_LINE = 'uv run --project "%~dp0.." {name} %*'
SCRIPTS = (
    '\n[project.scripts]\nacme-tools = "acme_tools.cli:main"\n'
    '\n[project.gui-scripts]\nacme-view = "acme_tools.ui:main"\n'
)


def _sh(name: str = "acme-tools") -> str:
    return f"#!/bin/sh\n# Runs {name}; uv run is named here and runs nothing.\n{SH_LINE.format(name=name)}\n"


def _cmd(name: str = "acme-tools") -> str:
    return f"@echo off\nrem Runs {name}; uv run is named here and runs nothing.\n{CMD_LINE.format(name=name)}\n"


def _launched(tmp_path: Path, **launchers: str) -> Path:
    """A workspace whose app installs ``acme-tools`` and ``acme-view``, with ``launchers`` (``a_sh`` is ``a.sh``,
    ``a__b_cmd`` is ``a-b.cmd``) written under ``launchers/``; none given means the clean pair."""
    root = _ws(tmp_path)
    _put(root, f"{APP}/pyproject.toml", _manifest("acme-tools", ("acme-tools-core",)) + SCRIPTS)
    files = launchers or {"acme__tools_sh": _sh(), "acme__tools_cmd": _cmd()}
    for key, body in files.items():
        stem, _, suffix = key.rpartition("_")
        _put(root, f"launchers/{stem.replace('__', '-')}.{suffix}", body)
    return root


def _refuse(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
    raise AssertionError(f"git was asked where there is no checkout: {args}")


def _lscan(root: Path, run=_refuse) -> list[str]:
    return [str(f) for f in b.scan_workspace(root, _ws_layers(), run)]


def test_a_launcher_pair_that_runs_an_installed_command_has_no_findings(tmp_path: Path) -> None:
    assert _lscan(_launched(tmp_path)) == []
    assert b.launcher_lines(_sh()) == [(3, "acme-tools")] and b.launcher_lines(_cmd()) == [(3, "acme-tools")]


def test_a_members_scripts_are_the_names_in_both_tables_and_a_table_that_is_not_one_is_none(tmp_path: Path) -> None:
    root = _launched(tmp_path)
    by_path = {m.path: m.scripts for m in fc.workspace_members(root)}
    assert by_path == {APP: ("acme-tools", "acme-view"), CORE: ()}
    _put(root, f"{APP}/pyproject.toml", _manifest("acme-tools", ("acme-tools-core",)) + 'scripts = "not a table"\n')
    assert {m.path: m.scripts for m in fc.workspace_members(root)}[APP] == ()


@pytest.mark.parametrize(
    ("line", "command"),
    [
        (SH_LINE.format(name="acme-tools"), "acme-tools"),
        (CMD_LINE.format(name="acme-tools"), "acme-tools"),
        ('start "" uvw run --project "%~dp0.." acme-view %*', "acme-view"),  # the desktop form
        ("uv run acme-tools %*", "acme-tools"),  # the form before --project was the standard
        ('exec uv run --project="$(dirname "$0")/.." acme-tools', "acme-tools"),
        ("UV.EXE RUN --project .. acme-tools", "acme-tools"),
        ('uv run "acme-tools"', "acme-tools"),
        ('uv run --project "a folder/.." acme-tools', "acme-tools"),
        ("uv  run\t--project\t..\tacme-tools", "acme-tools"),
        ("uv run -p 3.12 --extra gui --project .. acme-tools", "acme-tools"),
        ("uv sync && uv run acme-tools", "acme-tools"),
        ("    if exist x ( uv run acme-tools )", "acme-tools"),
        # could not be told: each of these is a finding, never a pass
        ("uv run --mystery acme-tools", None),  # an option this does not know may take the next word as its value
        ("uv run", None),
        ("uv run --project ..", None),
        ("uv run --project", None),
        ("uv run %TOOL% %*", None),
        ('uv run "$TOOL" "$@"', None),
        ("uv run `which tool`", None),
        ('uv run --project "never closed acme-tools', None),
        ('uv run ""', None),
    ],
)
def test_the_command_of_a_uv_run_line(line: str, command: str | None) -> None:
    assert b.launcher_lines(line) == [(1, command)]


@pytest.mark.parametrize(
    "line",
    [
        "# uv run nothing",
        "   # uv run nothing",
        "rem uv run nothing",
        "REM uv run nothing",
        "@rem uv run nothing",
        ":: uv run nothing",
        "echo uv run acme-tools to start it",
        "@echo uv run acme-tools",
        "echo. uv run acme-tools",
        "my-uv run acme-tools",  # another program whose name ends in uv
        "uvx run acme-tools",
        "uv runner acme-tools",
        "uv tool run acme-tools",
        "python -m acme_tools",
        "",
    ],
)
def test_a_line_that_runs_nothing_through_uv_run_is_not_read(line: str) -> None:
    assert b.launcher_lines(line) == []


def test_every_uv_run_line_of_a_file_is_read_with_its_own_line_number() -> None:
    text = "@echo off\r\nset APP_DEBUG=1\r\nuv run acme-tools %*\r\nif errorlevel 1 pause\r\nuv run gone %*\r\n"
    assert b.launcher_lines(text) == [(3, "acme-tools"), (5, "gone")]


def test_a_launcher_that_runs_a_command_nothing_installs_is_a_finding(tmp_path: Path) -> None:
    # The case the issue found: the mock project was removed and its launcher stayed.
    root = _launched(tmp_path, gone_sh=_sh("gone"), gone_cmd=_cmd("gone"))
    found = _lscan(root)
    assert [f.split(": ")[0] for f in found] == [
        "[launcher-command] launchers/gone.cmd:3",
        "[launcher-command] launchers/gone.sh:3",
    ]
    assert all("runs `gone`" in f and "installed: acme-tools, acme-view" in f for f in found), found


def test_a_command_differing_only_in_case_or_separator_is_not_the_installed_one(tmp_path: Path) -> None:
    root = _launched(tmp_path, a_sh=_sh("Acme-Tools"), a_cmd=_cmd("acme_tools"))
    assert [f.split(":")[0] for f in _lscan(root)] == [
        "[launcher-command] launchers/a.cmd",
        "[launcher-command] launchers/a.sh",
    ]


def test_a_workspace_that_installs_nothing_says_none(tmp_path: Path) -> None:
    root = _launched(tmp_path)
    _put(root, f"{APP}/pyproject.toml", _manifest("acme-tools", ("acme-tools-core",)))
    found = _lscan(root)
    assert len(found) == 2 and all("installed: none" in f for f in found), found


def test_a_line_whose_command_cannot_be_told_is_a_finding_and_not_a_pass(tmp_path: Path) -> None:
    body = "#!/bin/sh\nexec uv run --mystery acme-tools\n"
    root = _launched(tmp_path, a_sh=body, a_cmd=_cmd())
    found = _lscan(root)
    assert len(found) == 1 and found[0].startswith("[launcher-command] launchers/a.sh:2: cannot tell which command"), (
        found
    )
    assert "uv run --project <folder> <name>" in found[0]


@pytest.mark.parametrize(("have", "lacks"), [("sh", "cmd"), ("cmd", "sh")])
def test_a_launcher_without_its_twin_is_a_finding(tmp_path: Path, have: str, lacks: str) -> None:
    root = _launched(tmp_path, **{f"acme__tools_{have}": _sh() if have == "sh" else _cmd()})
    assert _lscan(root) == [
        f"[launcher-pair] launchers/acme-tools.{have}: has no acme-tools.{lacks} beside it: a launcher is a pair, one "
        "file for each platform"
    ]


def test_a_twin_is_the_same_name_exactly(tmp_path: Path) -> None:
    root = _launched(tmp_path, acme__tools_sh=_sh(), acme__tools__debug_cmd=_cmd())
    assert [f.split(":")[0] for f in _lscan(root)] == [
        "[launcher-pair] launchers/acme-tools-debug.cmd",
        "[launcher-pair] launchers/acme-tools.sh",
    ]


def test_a_debug_pair_and_a_desktop_pair_pass(tmp_path: Path) -> None:
    desktop = '@echo off\nstart "" uvw run --project "%~dp0.." acme-view %*\n'
    debug_cmd = '@echo off\nset ACME_DEBUG=1\nuv run --project "%~dp0.." acme-view %*\nif errorlevel 1 pause\n'
    debug_sh = "#!/bin/sh\n" + 'ACME_DEBUG=1 exec uv run --project "$(dirname "$0")/.." acme-view "$@"\n'
    root = _launched(
        tmp_path,
        acme__view_cmd=desktop,
        acme__view_sh=_sh("acme-view"),
        acme__view__debug_cmd=debug_cmd,
        acme__view__debug_sh=debug_sh,
    )
    assert _lscan(root) == []


def test_a_repositorys_own_script_with_no_uv_run_line_is_not_read(tmp_path: Path) -> None:
    # A control for the rules above: these would each be a finding if any file in the folder were taken for a launcher.
    own = '@echo off\nREM not through uv run\ncall "%~dp0..\\.venv\\Scripts\\python.exe" -m acme_tools.ui %*\n'
    root = _launched(tmp_path, start_cmd=own, setup_sh="#!/bin/sh\npython -m venv .venv\n")
    _put(root, "launchers/launch.bat", "uv run gone\n")  # another suffix
    _put(root, "launchers/README.md", "Run `uv run gone`.\n")
    _put(root, "launchers/captures/old.sh", "uv run gone\n")  # a subfolder
    (root / "launchers" / "folder.sh").mkdir()  # a folder with a launcher's name
    assert _lscan(root) == []


def test_no_launchers_folder_or_a_file_of_that_name_has_nothing_to_hold(tmp_path: Path) -> None:
    assert _lscan(_ws(tmp_path / "none")) == []
    assert _lscan(_put(_ws(tmp_path / "file"), "launchers", "uv run gone\n")) == []


def test_main_prints_a_launcher_finding_and_exits_1(tmp_path: Path, capsys) -> None:
    root = _project(tmp_path)
    _put(root, "launchers/gone.sh", _sh("gone"))
    _put(root, "launchers/gone.cmd", _cmd("gone"))
    assert b.main(["--root", str(root)]) == 1
    out = capsys.readouterr().out
    assert "[launcher-command] launchers/gone.sh:3: runs `gone`" in out and "boundaries: 2 finding(s)" in out


# ---- launchers/: what the folder can hold that is not a readable file (testing.md, Error paths)
def test_a_launchers_folder_that_cannot_be_listed_is_a_finding(tmp_path: Path, monkeypatch) -> None:
    root = _launched(tmp_path)
    real = Path.iterdir

    def denying(self: Path):
        if self.name == "launchers":
            raise PermissionError(13, "Permission denied", str(self))
        return real(self)

    monkeypatch.setattr(Path, "iterdir", denying)
    found = _lscan(root)
    assert len(found) == 1 and found[0].startswith("[unparsable] launchers: cannot be read, so it was not checked"), (
        found
    )


def test_a_launcher_that_cannot_be_read_is_a_finding(tmp_path: Path, monkeypatch) -> None:
    root = _launched(tmp_path)
    real = Path.read_bytes

    def denying(self: Path) -> bytes:
        if self.name == "acme-tools.sh":
            raise PermissionError(13, "Permission denied", str(self))
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", denying)
    found = _lscan(root)
    assert len(found) == 1 and found[0].startswith("[unparsable] launchers/acme-tools.sh: cannot be read"), found


def test_a_launcher_that_is_a_link_to_nothing_or_to_itself_is_a_finding(tmp_path: Path) -> None:
    root = _launched(tmp_path)
    try:
        (root / "launchers" / "dangling.sh").symlink_to(root / "launchers" / "nowhere.sh")
        (root / "launchers" / "loop.cmd").symlink_to(root / "launchers" / "loop.cmd")
    except OSError:
        pytest.skip("this account cannot create a symlink")
    found = _lscan(root)
    assert [f.split(": ")[0] for f in found] == [
        "[unparsable] launchers/dangling.sh",
        "[unparsable] launchers/loop.cmd",
    ], found
    assert all("not checked" in f for f in found)


def test_a_launcher_at_the_size_limit_is_read_and_one_byte_over_is_a_finding(tmp_path: Path) -> None:
    line = SH_LINE.format(name="gone") + "\n"
    at = "#" * (b.LAUNCHER_MAX_BYTES - len(line) - 1) + "\n" + line
    assert len(at.encode()) == b.LAUNCHER_MAX_BYTES
    root = _launched(tmp_path / "at", big_sh="", big_cmd=_cmd())
    (root / "launchers" / "big.sh").write_bytes(at.encode())  # bytes: text mode adds one per line on Windows
    assert [f.split(": ")[0] for f in _lscan(root)] == ["[launcher-command] launchers/big.sh:2"]
    over = _launched(tmp_path / "over", big_sh="", big_cmd=_cmd())
    (over / "launchers" / "big.sh").write_bytes(("#" + at).encode())
    found = _lscan(over)
    assert found == [
        f"[unparsable] launchers/big.sh: is larger than {b.LAUNCHER_MAX_BYTES} bytes, so it was not read as a launcher"
    ]


def test_bytes_that_are_not_text_around_a_line_do_not_hide_it(tmp_path: Path) -> None:
    root = _launched(tmp_path, a_cmd=_cmd())
    (root / "launchers" / "a.sh").write_bytes(b"#!/bin/sh\n# caf\xe9 \xff\xfe\nexec uv run gone\n")
    assert [f.split(": ")[0] for f in _lscan(root)] == ["[launcher-command] launchers/a.sh:3"]


# ---- launchers/: the mode git records for a .sh
def _git(root: Path, *args: str) -> None:
    """git in ``root`` and nowhere else: a ``GIT_DIR`` inherited from a hook would aim these writes at the
    repository the suite runs in."""
    env = {key: value for key, value in os.environ.items() if key not in fsync.GIT_LOCATION_KEYS}
    subprocess.run(["git", *args], cwd=root, env=env, check=True, capture_output=True)


def test_a_sh_recorded_as_not_executable_is_a_finding_until_its_bit_is_recorded(tmp_path: Path) -> None:
    root = _launched(tmp_path)
    _git(root, "init", "-q")
    _git(root, "config", "core.fileMode", "false")  # as on Windows: the index keeps what it is told, not the disk's bit
    _git(root, "add", "launchers")
    _git(root, "update-index", "--chmod=-x", "launchers/acme-tools.sh")
    found = _lscan(root, subprocess.run)
    assert found == [
        "[launcher-mode] launchers/acme-tools.sh: is recorded as 100644, not executable, so it fails with 'Permission "
        "denied' on Linux and macOS: git add --chmod=+x launchers/acme-tools.sh"
    ]
    _git(root, "add", "--chmod=+x", "launchers/acme-tools.sh")  # the finding's own fix, on the index alone: no commit
    assert _lscan(root, subprocess.run) == []


def test_a_sh_git_does_not_track_and_a_name_outside_ascii_are_read_without_a_finding(tmp_path: Path) -> None:
    root = _launched(tmp_path)
    _git(root, "init", "-q")
    assert _lscan(root, subprocess.run) == []  # nothing is recorded yet, so nothing is recorded wrongly
    own = "#!/bin/sh\necho not through the standard form\n"
    _put(root, "launchers/café tool.sh", own)
    _git(root, "config", "core.fileMode", "false")
    _git(root, "add", "launchers")
    _git(root, "update-index", "--chmod=-x", "launchers/café tool.sh", "launchers/acme-tools.sh")
    found = _lscan(root, subprocess.run)
    assert [f.split(": ")[0] for f in found] == [
        "[launcher-mode] launchers/acme-tools.sh",
        "[launcher-mode] launchers/café tool.sh",  # every .sh in the folder, a repository's own script included
    ]


def _answer(stdout: str = "", returncode: int = 0, stderr: str = ""):
    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert argv == ["git", "ls-files", "--stage", "-z", "--", ":(icase)launchers"], argv
        assert not set(fsync.GIT_LOCATION_KEYS) & set(kwargs["env"])  # type: ignore[call-overload]
        assert kwargs["encoding"] == "utf-8" and kwargs["errors"] == "replace" and kwargs["timeout"] == b.GIT_TIMEOUT
        return subprocess.CompletedProcess(argv, returncode, stdout, stderr)

    return run


def _checkout(tmp_path: Path) -> Path:
    root = _launched(tmp_path)
    (root / ".git").mkdir()
    return root


def test_the_modes_are_read_from_gits_answer_by_exact_path(tmp_path: Path) -> None:
    root = _checkout(tmp_path)
    sha = "0" * 40
    answer = (
        f"100644 {sha} 0\tlaunchers/acme-tools.cmd\0"
        f"100755 {sha} 0\tlaunchers/acme-tools.sh\0"
        f"100644 {sha} 0\tlaunchers/acme-tools.sh.bak\0"  # a longer name is another file
        f"100644 {sha} 0\tlaunchers/captures/acme-tools.sh\0"  # a subfolder's file is not the folder's
    )
    assert _lscan(root, _answer(answer)) == []
    assert _lscan(root, _answer(answer.replace("100755", "100644"))) == [
        "[launcher-mode] launchers/acme-tools.sh: is recorded as 100644, not executable, so it fails with 'Permission "
        "denied' on Linux and macOS: git add --chmod=+x launchers/acme-tools.sh"
    ]
    assert _lscan(root, _answer(answer.replace("100755", "120000"))) == []  # a link has no bit of its own
    assert _lscan(root, _answer("")) == []  # nothing tracked


def _raising(error: BaseException):
    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise error

    return run


@pytest.mark.parametrize(
    ("run", "why"),
    [
        (_raising(FileNotFoundError(2, "No such file or directory", "git")), "FileNotFoundError"),
        (_raising(subprocess.TimeoutExpired(["git"], 30)), "TimeoutExpired"),
        (_raising(PermissionError(13, "Permission denied", "git")), "PermissionError"),
        (_answer("", 128, "fatal: not a git repository\n"), "git exited 128: fatal: not a git repository"),
        (_answer("100644 launchers/acme-tools.sh\0"), "an answer of git's that is not"),
        (_answer("no tab at all\0"), "an answer of git's that is not"),
    ],
)
def test_a_git_that_cannot_be_asked_is_one_finding_and_never_a_pass(tmp_path: Path, run, why: str) -> None:
    found = _lscan(_checkout(tmp_path), run)
    assert len(found) == 1, found
    assert found[0].startswith("[launcher-mode] launchers: could not ask git") and why in found[0], found
    assert "none was checked" in found[0]


def test_git_is_not_asked_without_a_checkout_or_without_a_sh(tmp_path: Path) -> None:
    assert _lscan(_launched(tmp_path / "plain"), _refuse) == []  # no .git: a parent repository must not answer for it
    only_cmd = _checkout(tmp_path / "cmd")
    (only_cmd / "launchers" / "acme-tools.sh").unlink()
    found = _lscan(only_cmd, _refuse)
    assert [f.split(": ")[0] for f in found] == ["[launcher-pair] launchers/acme-tools.cmd"]


# ---- launchers/: what a shell reads as a command, and what it does not (the review of #358)
@pytest.mark.parametrize(
    ("text", "read"),
    [
        # the command ends where the shell ends it
        ("uv run acme-tools; echo done", [(1, "acme-tools")]),
        ("(uv run acme-tools)", [(1, "acme-tools")]),
        ("uv run acme-tools>log.txt", [(1, "acme-tools")]),
        ("uv run acme-tools&", [(1, "acme-tools")]),
        ("uv run acme-tools|tee log", [(1, "acme-tools")]),
        ("uv run acme-tools 2>&1", [(1, "acme-tools")]),
        # every command of a line is read
        ("if exist x (uv run acme-tools) else (uv run gone)", [(1, "acme-tools"), (1, "gone")]),
        ("echo starting; exec uv run gone", [(1, "gone")]),
        ("echo y | uv run gone", [(1, "gone")]),
        # single quotes are quotes
        ("uv run 'acme-tools'", [(1, "acme-tools")]),
        ("uv run --project '/my dir/..' acme-tools", [(1, "acme-tools")]),
        # a line that goes on in the next is one line, under its first number
        ("exec uv run \\\n  --project .. \\\n  acme-tools\n", [(1, "acme-tools")]),
        ("uv run \\", [(1, None)]),  # goes on into nothing
        # only a line feed ends a line: a form feed, a file separator, NEL and U+2028 do not start one inside a comment
        ("# comment\x0cuv run gone\n", []),
        ("# comment\x1cuv run gone\n", []),
        ("# comment\x85uv run gone\n", []),
        ("# comment\u2028uv run gone\n", []),
        # a byte-order mark does not hide the comment that follows it
        ("\ufeff:: uv run gone\nuv run acme-tools\n", [(2, "acme-tools")]),
        ("REM. uv run gone", []),
        ("x=1 # then uv run gone", []),
        ('printf "run uv run gone to start"', []),
        ('echo "uv run gone"', []),
        ("uv run acme-tools # not uv run gone", [(1, "acme-tools")]),
        ("uv run acme-tools#1", [(1, "acme-tools#1")]),  # a # inside a word is part of it
        # options between uv and run, and a program given by its path
        ("uv --project .. run gone", [(1, "gone")]),
        ("uv --directory=.. run gone", [(1, "gone")]),
        ("uv --quiet run acme-tools", [(1, "acme-tools")]),
        ('"uv" run acme-tools', [(1, "acme-tools")]),
        ('"C:\\Program Files\\uv\\uv.exe" run acme-tools', [(1, "acme-tools")]),
        ("/usr/local/bin/uv run acme-tools", [(1, "acme-tools")]),
        ("uv --mystery run acme-tools", [(1, None)]),  # could not be told, and says so
        ("uv --mystery sync", []),
        ("uv --project ..", []),
        ("%UV% run acme-tools", []),  # a program named by a variable is not read (layout.md says so)
        # -- ends the options; the flags that take no value are read past
        ("uv run --project .. -- acme-tools", [(1, "acme-tools")]),
        ("uv run -- acme-tools --flag", [(1, "acme-tools")]),
        ("uv run --", [(1, None)]),
        ("uv run -- --weird", [(1, None)]),
        ("uv run --frozen --no-sync -q --offline acme-tools", [(1, "acme-tools")]),
        ("uv run --with rich --env-file .env acme-tools", [(1, "acme-tools")]),
        # after these the word is not a command a member installs, so the line is not passed
        ("uv run -m acme_tools", [(1, None)]),
        ("uv run --script tool.py", [(1, None)]),
        ("uv run --gui-script acme-view", [(1, None)]),
        ("uv run pytest", [(1, "pytest")]),  # read as a launcher: the finding says where such a script belongs
    ],
)
def test_a_launchers_text_is_read_as_a_shell_would_cut_it(text: str, read: list[tuple[int, str | None]]) -> None:
    assert b.launcher_lines(text) == read


def test_the_options_read_past_are_two_lists_that_share_nothing_and_leave_the_three_out() -> None:
    assert not b._UV_VALUE_OPTIONS & b._UV_FLAGS
    assert not {"-m", "--module", "-s", "--script", "--gui-script", "--"} & (b._UV_VALUE_OPTIONS | b._UV_FLAGS)
    for flag in sorted(b._UV_FLAGS):
        assert b.launcher_lines(f"uv {flag} run {flag} acme-tools") == [(1, "acme-tools")], flag
    for option in sorted(b._UV_VALUE_OPTIONS):
        assert b.launcher_lines(f"uv run {option} gone acme-tools") == [(1, "acme-tools")], option
        assert b.launcher_lines(f"uv run {option}=gone acme-tools") == [(1, "acme-tools")], option


def test_a_suffix_in_another_case_is_the_same_suffix(tmp_path: Path) -> None:
    """Windows runs ``GONE.CMD``; a check that read only lower case would pass the folder unread."""
    root = _launched(tmp_path)
    _put(root, "launchers/GONE.SH", _sh("gone"))
    _put(root, "launchers/GONE.CMD", _cmd("gone"))
    _put(root, "launchers/view.Cmd", _cmd("acme-view"))
    _put(root, "launchers/view.sh", _sh("acme-view"))  # the twin of view.Cmd, whatever the case
    assert [f.split(": ")[0] for f in _lscan(root)] == [
        "[launcher-command] launchers/GONE.CMD:3",
        "[launcher-command] launchers/GONE.SH:3",
    ]
    (root / ".git").mkdir()
    answer = "".join(f"100644 {'0' * 40} 0\tlaunchers/{name}\0" for name in ("GONE.SH", "view.sh", "acme-tools.sh"))
    modes = [f.split(": ")[0] for f in _lscan(root, _answer(answer)) if f.startswith("[launcher-mode]")]
    assert modes == [
        "[launcher-mode] launchers/GONE.SH",
        "[launcher-mode] launchers/acme-tools.sh",
        "[launcher-mode] launchers/view.sh",
    ]


def test_git_is_asked_without_regard_to_case_as_the_disk_was(tmp_path: Path) -> None:
    """The folder is found by the disk's rules; an index that spells it ``Launchers/`` is the same folder there."""
    answer = f"100644 {'0' * 40} 0\tLaunchers/Acme-Tools.sh\0"
    found = _lscan(_checkout(tmp_path), _answer(answer))
    assert [f.split(": ")[0] for f in found] == ["[launcher-mode] launchers/acme-tools.sh"]


def test_git_is_not_told_where_another_repository_is(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Inside a hook or ``git rebase --exec`` these are set, and git would answer from that repository's index."""
    seen: dict[str, object] = {}

    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        seen.update(kwargs)
        return subprocess.CompletedProcess(argv, 0, "", "")

    for key in fsync.GIT_LOCATION_KEYS:
        monkeypatch.setenv(key, str(tmp_path / "elsewhere"))
    monkeypatch.setenv("ACME_KEPT", "1")
    assert _lscan(_checkout(tmp_path), run) == []
    env = seen["env"]
    assert isinstance(env, dict) and env.get("ACME_KEPT") == "1" and "PATH" in {key.upper() for key in env}
    assert not set(fsync.GIT_LOCATION_KEYS) & set(env)


def test_the_tests_own_git_is_not_aimed_elsewhere_either(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``_git`` writes (init, add, update-index): with ``GIT_DIR`` inherited it would write to that repository."""
    other = tmp_path / "other"
    other.mkdir()
    _git(other, "init", "-q")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    root = _launched(tmp_path / "mine")
    _git(root, "init", "-q")
    _git(root, "add", "launchers")
    assert (root / ".git" / "index").is_file() and not (other / ".git" / "index").exists()
    # and the check, run for real under the same variable, reads its own root's index
    _git(root, "update-index", "--chmod=-x", "launchers/acme-tools.sh")
    assert [f.split(": ")[0] for f in _lscan(root, subprocess.run)] == ["[launcher-mode] launchers/acme-tools.sh"]


def test_an_answer_cut_short_is_could_not_tell(tmp_path: Path) -> None:
    """The last record has no closing NUL: its path may be half a name, and a half name matches no file."""
    cut = f"100755 {'0' * 40} 0\tlaunchers/acme-tools.cmd\0100644 {'0' * 40} 0\tlaunchers/acme"
    found = _lscan(_checkout(tmp_path), _answer(cut))
    assert len(found) == 1 and "could not ask git" in found[0] and "cut short" in found[0], found


def test_a_launchers_folder_or_a_git_folder_whose_kind_cannot_be_read_is_a_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _checkout(tmp_path)
    with monkeypatch.context() as patched:
        _refuse_stat(patched, root / ".git")
        found = _lscan(root, _refuse)
    assert len(found) == 1 and found[0].startswith("[launcher-mode] launchers: could not ask git"), found
    assert "PermissionError" in found[0]
    _refuse_stat(monkeypatch, root / "launchers")
    found = [f for f in _lscan(root, _refuse) if " launchers" in f.split(": ")[0]]
    assert len(found) == 1 and found[0].startswith("[unparsable] launchers: "), found


def test_a_run_says_what_it_read_as_a_launcher_and_what_it_left(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = _launched(tmp_path)
    _put(root, "launchers/own.sh", "#!/bin/sh\necho the repository's own\n")
    with caplog.at_level(logging.INFO, logger=b._MODULE_NAME):
        assert _lscan(root) == []
    assert "launchers/acme-tools.sh: a launcher, 1 uv run line(s)" in caplog.text
    assert "launchers/own.sh: no uv run line, so it is the repository's own script and was not read" in caplog.text
    assert "the recorded mode of each .sh was not asked" in caplog.text
    caplog.clear()
    (root / ".git").mkdir()
    answer = f"100755 {'0' * 40} 0\tlaunchers/acme-tools.sh\0"
    with caplog.at_level(logging.INFO, logger=b._MODULE_NAME):
        assert _lscan(root, _answer(answer)) == []
    assert "asked git for the recorded modes under launchers/: 1 path(s)" in caplog.text
    assert "launchers/own.sh: git does not track it, so no mode is recorded to check" in caplog.text


def test_a_script_that_runs_something_no_member_installs_is_told_where_it_belongs(tmp_path: Path) -> None:
    root = _launched(tmp_path, tests_sh="#!/bin/sh\nexec uv run pytest\n", tests_cmd="uv run pytest %*\n")
    found = _lscan(root)
    assert len(found) == 2 and all("move a script that is not a launcher out of launchers/" in f for f in found), found


# ---- launchers/: each shell's own rules (the automated review of #430)
@pytest.mark.parametrize(
    ("text", "cmd", "read"),
    [
        # a quote left open in a .sh: the shell reads on past the line, so the command cannot be told
        ('uv run "acme-tools', False, [(1, None)]),
        ("uv run 'acme-tools", False, [(1, None)]),
        ('uv run --project "$(dirname "$0")/.." acme-tools "$@', False, [(1, None)]),
        ('uv run --project "$(dirname "$0")/.." acme-tools "$@"', False, [(1, "acme-tools")]),  # the control
        ('echo "starting', False, []),  # no uv run in it: still not a launcher's line
        # in a .cmd an apostrophe is a character, and a quote left open ends with its line
        ("echo don't & uv run gone", True, [(1, "gone")]),
        ("uv run 'acme-tools'", True, [(1, "'acme-tools'")]),
        ('uv run "acme-tools', True, [(1, "acme-tools")]),
        # @ before a command keeps it from being echoed, and is not part of its name
        ("@uv run gone", True, [(1, "gone")]),
        ("@uvw.exe run gone", True, [(1, "gone")]),
        ("@echo off\r\n@uv run --project .. gone %*\r\n", True, [(2, "gone")]),
        ("@echo uv run gone", True, []),
        # a # comment ends with its line, whatever its last character
        ("# note \\\nuv run gone\n", False, [(2, "gone")]),
        ("  # note \\\nuv run gone\n", False, [(2, "gone")]),
        ("uv run acme-tools \\\n  # not a comment here\n", False, [(1, "acme-tools")]),
        # a line that goes on is joined with nothing between: the word may go on too
        ("uv run go\\\nne\n", False, [(1, "gone")]),
        ("uv run acme-^\r\ntools %*\r\n", True, [(1, "acme-tools")]),
        ("uv run ^\r\n  --project .. ^\r\n  acme-tools %*\r\nuv run gone\r\n", True, [(1, "acme-tools"), (4, "gone")]),
        ("uv run \\\nacme-tools\n", False, [(1, "acme-tools")]),
        # each shell goes on with its own character only (#464): ^ in a .sh and \ in a .cmd are text
        ("echo ^\nuv run gone\n", False, [(2, "gone")]),
        ("echo \\\r\nuv run gone\r\n", True, [(2, "gone")]),
    ],
)
def test_each_shell_is_read_by_its_own_rules(text: str, cmd: bool, read: list[tuple[int, str | None]]) -> None:
    assert b.launcher_lines(text, cmd=cmd) == read


def test_a_cmd_whose_command_follows_an_at_sign_is_held_to_the_members_scripts(tmp_path: Path) -> None:
    quiet = '@echo off\r\n@uv run --project "%~dp0.." {name} %*\r\n'
    root = _launched(tmp_path / "gone", gone_cmd=quiet.format(name="gone"), gone_sh=_sh("gone"))
    found = _lscan(root)
    assert [f.split(": ")[0] for f in found] == [
        "[launcher-command] launchers/gone.cmd:2",
        "[launcher-command] launchers/gone.sh:3",
    ]
    # the control: the same file naming a command that is installed
    root = _launched(tmp_path / "here", acme__tools_cmd=quiet.format(name="acme-tools"), acme__tools_sh=_sh())
    assert _lscan(root) == []


def test_a_sh_with_a_quote_left_open_is_a_finding_and_a_cmd_with_an_apostrophe_is_not(tmp_path: Path) -> None:
    opened = '#!/bin/sh\nexec uv run --project .. "acme-tools\n'
    said = "@echo off\r\necho it's starting & uv run --project .. acme-tools %*\r\n"
    found = _lscan(_launched(tmp_path, acme__tools_sh=opened, acme__tools_cmd=said))
    assert len(found) == 1 and found[0].startswith("[launcher-command] launchers/acme-tools.sh:2: cannot tell"), found


# ---- cycle: an import under ``if TYPE_CHECKING:`` makes no ring, and a ring can be accepted (#332)
TYPING = "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n"
RING = {"src/core/a.py": "from . import b\n", "src/core/b.py": "from . import a\n"}
RING_FOUND = "[cycle] src/core/a.py: modules import each other in a ring: core.a -> core.b -> core.a"


def _rings(root: Path, layers: fc.LayersConfig | None = None) -> list[str]:
    return [f for f in _scan(root, layers) if f.startswith("[cycle]")]


def _accepting(*rings: tuple[str, ...]) -> fc.LayersConfig:
    kept = tuple(fc.AcceptedRing(ring, "kept for the test") for ring in rings)
    return fc.LayersConfig(("core", "app"), ("core",), (), kept)


@pytest.mark.parametrize(
    "a",
    [
        TYPING + "    from . import b\n",
        TYPING + "    import core.b\n",
        "import typing\n\nif typing.TYPE_CHECKING:\n    from core import b\n",
        "import typing as t\n\nif t.TYPE_CHECKING:\n    from core.b import x\n",
        TYPING + "    try:\n        from . import b\n    except ImportError:\n        b = None\n",
        TYPING + "    if True:\n        from . import b\n",
        TYPING + "    def f():\n        from . import b\n",
        "import sys\n\nif sys.platform == 'x':\n    pass\nelif TYPE_CHECKING:\n    from . import b\n",
    ],
)
def test_a_ring_that_only_a_typing_import_closes_is_not_a_ring(tmp_path: Path, a: str) -> None:
    """The import does not run, so nothing is imported in a ring. ``b`` imports ``a`` for real in each case."""
    root = _repo(tmp_path, **{"src/core/a.py": a, "src/core/b.py": "from . import a\n"})
    assert _rings(root) == []


@pytest.mark.parametrize(
    "a",
    [
        TYPING + "    x = 1\nelse:\n    from . import b\n",  # the else branch is what runs
        "from typing import TYPE_CHECKING\n\nif not TYPE_CHECKING:\n    from . import b\n",
        "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING and True:\n    from . import b\n",
        "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING or True:\n    from . import b\n",
        "from typing import TYPE_CHECKING as TC\n\nif TC:\n    from . import b\n",  # a renamed flag is not traced
        TYPING + "    x = 1\nelif True:\n    from . import b\n",
        TYPING + "    x = 1\nfrom . import b\n",  # after the block, not in it
        "def f():\n    from . import b\n",  # late: it runs
        'if __name__ == "__main__":\n    from . import b\n',
        "try:\n    from . import b\nexcept ImportError:\n    b = None\n",
    ],
)
def test_every_other_way_to_close_a_ring_still_counts(tmp_path: Path, a: str) -> None:
    """Anything that is not exactly ``if TYPE_CHECKING:`` or ``if <name>.TYPE_CHECKING:`` is an ordinary import."""
    root = _repo(tmp_path, **{"src/core/a.py": a, "src/core/b.py": "from . import a\n"})
    assert _rings(root) == [RING_FOUND]


def test_a_ring_made_of_typing_imports_on_both_sides_is_not_a_ring(tmp_path: Path) -> None:
    files = {"src/core/a.py": TYPING + "    from . import b\n", "src/core/b.py": TYPING + "    from . import a\n"}
    assert _rings(_repo(tmp_path, **files)) == []


def test_a_typing_import_still_counts_for_every_other_rule(tmp_path: Path) -> None:
    """Only ``cycle`` changes: a layer that names a higher one in its types still depends on it."""
    source = TYPING + "    from app import service\n    import numpy\n    import tests\n"
    found = _scan(_repo(tmp_path, **{"src/core/rules.py": source}))
    assert [f.split("]")[0] + "]" for f in found] == ["[higher-layer]", "[impure]", "[impure]", "[impure]", "[outside]"]


def test_a_deep_tree_under_a_typing_block_does_not_run_out_of_stack() -> None:
    """The walk that knows where an import sits keeps its own queue, like the one it replaces: a tree far deeper than
    the interpreter's stack (built by hand; the parser itself stops at a hundred levels of indentation) is read."""
    node: ast.stmt = ast.ImportFrom(module=None, names=[ast.alias(name="b")], level=1, lineno=7)
    for _ in range(sys.getrecursionlimit() * 3):
        node = ast.If(test=ast.Constant(value=True), body=[node], orelse=[])
    guard = ast.If(test=ast.Name(id="TYPE_CHECKING", ctx=ast.Load()), body=[node], orelse=[])
    found = b._imports(ast.Module(body=[guard], type_ignores=[]), ("core", "a"), False, "src/core/a.py", [])
    assert [(i.module, i.names, i.line, i.typing_only) for i in found] == [("core", ("b",), 7, True)]


# ---- [layers] accepted_rings
def test_an_accepted_ring_is_not_a_finding(tmp_path: Path) -> None:
    assert _rings(_repo(tmp_path, **RING)) == [RING_FOUND]
    assert _scan(_repo(tmp_path, **RING), _accepting(("core.a", "core.b"))) == []


def test_the_order_inside_an_entry_does_not_matter(tmp_path: Path) -> None:
    assert _scan(_repo(tmp_path, **RING), _accepting(("core.b", "core.a"))) == []


def test_a_ring_that_grew_is_a_finding_again_and_so_is_its_entry(tmp_path: Path) -> None:
    """The list only shrinks: a third module joining an accepted ring is not covered by the old entry."""
    files = {"src/core/a.py": "import core.b\n", "src/core/b.py": "import core.c\n", "src/core/c.py": "import core.a\n"}
    assert _rings(_repo(tmp_path, **files), _accepting(("core.a", "core.b"))) == [
        "[cycle] src: layers.accepted_rings lists a ring that is not there now (core.a, core.b): it is gone or its "
        "modules changed; remove the entry or correct it",
        "[cycle] src/core/a.py: modules import each other in a ring: core.a -> core.b -> core.c -> core.a",
    ]


def test_a_ring_that_lost_a_module_is_a_finding_again_and_so_is_its_entry(tmp_path: Path) -> None:
    found = _rings(_repo(tmp_path, **RING), _accepting(("core.a", "core.b", "core.rules")))
    assert found[1] == RING_FOUND and "(core.a, core.b, core.rules)" in found[0] and len(found) == 2


def test_an_entry_whose_ring_is_gone_is_a_finding(tmp_path: Path) -> None:
    """The ring was fixed and the entry stayed: while it stays, the same ring can come back unseen."""
    assert _rings(_repo(tmp_path), _accepting(("core.rules", "core.tasks"))) == [
        "[cycle] src: layers.accepted_rings lists a ring that is not there now (core.rules, core.tasks): it is gone "
        "or its modules changed; remove the entry or correct it"
    ]


def test_an_entry_naming_a_module_that_does_not_exist_is_a_finding(tmp_path: Path) -> None:
    found = _rings(_repo(tmp_path, **RING), _accepting(("core.a", "core.nowhere")))
    assert found[1] == RING_FOUND and "(core.a, core.nowhere)" in found[0] and len(found) == 2


def test_an_entry_whose_ring_only_a_typing_import_closed_is_gone(tmp_path: Path) -> None:
    """What a repository sees on the release that stops counting typing imports: the entry it no longer needs."""
    files = {"src/core/a.py": TYPING + "    from . import b\n", "src/core/b.py": "from . import a\n"}
    assert len(_rings(_repo(tmp_path, **files), _accepting(("core.a", "core.b")))) == 1


def test_of_two_rings_only_the_accepted_one_is_passed(tmp_path: Path) -> None:
    files = {**RING, "src/app/x.py": "from . import y\n", "src/app/y.py": "from . import x\n"}
    assert _rings(_repo(tmp_path, **files), _accepting(("app.x", "app.y"))) == [RING_FOUND]


def test_an_entry_accepts_every_import_among_its_modules(tmp_path: Path) -> None:
    """One entry is one group of modules that depend on each other, however many rings run through it."""
    files = {
        "src/core/a.py": "import core.b\nimport core.c\n",
        "src/core/b.py": "import core.c\n",
        "src/core/c.py": "import core.a\n",
    }
    assert _scan(_repo(tmp_path, **files), _accepting(("core.a", "core.b", "core.c"))) == []


def test_a_group_of_modules_is_named_in_full_so_that_it_can_be_listed(tmp_path: Path) -> None:
    files = {
        "src/core/a.py": "import core.b\nimport core.c\n",
        "src/core/b.py": "import core.c\n",
        "src/core/c.py": "import core.a\n",
    }
    assert _rings(_repo(tmp_path, **files)) == [
        "[cycle] src/core/a.py: modules import each other in a ring: core.a -> core.c -> core.a"
        " (one ring of 3 modules that depend on each other: core.a, core.b, core.c)"
    ]


def test_a_ring_through_a_package_init_is_accepted_by_the_package_name(tmp_path: Path) -> None:
    files = {"src/core/__init__.py": "from core.a import thing\n", "src/core/a.py": "from core import name\n"}
    assert _rings(_repo(tmp_path, files), _accepting(("core", "core.a"))) == []


def test_an_entry_is_not_called_gone_when_a_module_could_not_be_read(tmp_path: Path) -> None:
    """A module that does not parse has no imports the check can see, so its ring is not there to match. That is
    could-not-tell, and the entry is left alone: told to remove it, a person would meet the ring again on the fix."""
    files = {**RING, "src/core/b.py": "from . import a\ndef broken(:\n"}
    found = _scan(_repo(tmp_path, **files), _accepting(("core.a", "core.b")))
    assert [f.split("]")[0] + "]" for f in found] == ["[unparsable]"]


def test_an_entry_is_not_called_gone_when_a_package_is_there_twice(tmp_path: Path) -> None:
    """The second ``core`` is not read (``duplicate``), so what its modules import is not known either."""
    root = tmp_path
    for member in ("one", "two"):
        _repo(root / member, RING)
    found = b._scan_roots([root / "one" / "src", root / "two" / "src"], _accepting(("core.x", "core.y")), root, None)
    assert "duplicate" in {f.rule for f in found}
    assert not [f for f in found if "accepted_rings" in f.detail]


def test_a_stale_entry_in_a_workspace_is_reported_at_framework_toml(tmp_path: Path) -> None:
    root = _ws(tmp_path)
    ring = fc.AcceptedRing(("acme_tools.a", "acme_tools.b"), "kept for the test")
    layers = fc.LayersConfig(("acme_tools_core", "acme_tools"), (), (), (ring,))
    found = [str(f) for f in b.scan_workspace(root, layers) if f.rule == "cycle"]
    assert found == [
        "[cycle] framework.toml: layers.accepted_rings lists a ring that is not there now (acme_tools.a, "
        "acme_tools.b): it is gone or its modules changed; remove the entry or correct it"
    ]


def test_no_layers_table_is_the_same_finding_as_before(tmp_path: Path) -> None:
    found = [str(f) for f in b.scan(_repo(tmp_path, **RING) / "src", None, tmp_path)]
    assert found == ["[no-layers] src: has packages and framework.toml has no [layers] table"]


# ---- accepted rings: what was not read is not gone (the review of #332)
WS_RING = {f"{APP}/src/acme_tools/ra.py": "from . import rb\n", f"{APP}/src/acme_tools/rb.py": "from . import ra\n"}


def _ws_accepting(*modules: str) -> fc.LayersConfig:
    ring = fc.AcceptedRing(modules or ("acme_tools.ra", "acme_tools.rb"), "each registers the other")
    return fc.LayersConfig(("acme_tools_core", "acme_tools"), (), (), (ring,))


def test_an_accepted_ring_in_a_workspace_passes_and_its_reason_is_in_the_record(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = _ws(tmp_path, **WS_RING)
    assert [f for f in _wscan(root) if f.startswith("[cycle]")]  # the control: it is a ring
    with caplog.at_level(logging.INFO, logger=b._MODULE_NAME):
        assert _wscan(root, _ws_accepting()) == []
    assert "accepted ring, not a finding: acme_tools.ra, acme_tools.rb (each registers the other)" in caplog.text


def test_an_entry_is_not_called_gone_when_its_members_src_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The members were listed, and then the folder could not be read: nothing is known of the ring in it."""
    root = _ws(tmp_path, **WS_RING)
    members = fc.workspace_members(root)
    monkeypatch.setattr(fc, "workspace_members", lambda _root: members)  # the first read worked
    _refuse_stat(monkeypatch, root / APP / "src")  # the second does not
    found = _wscan(root, _ws_accepting())
    assert any(f.startswith(f"[unparsable] {APP}/src") for f in found), found
    assert not [f for f in found if "accepted_rings" in f], found


def test_an_entry_is_not_called_gone_when_the_workspace_does_not_reach_its_member(tmp_path: Path) -> None:
    """Told to add the member and to remove the entry, a person who did both would meet the ring again."""
    root = _ws(tmp_path, '["packages/python/*"]', **WS_RING)
    found = _wscan(root, _ws_accepting())
    assert any(f.startswith(f"[unreached] {APP}/src") for f in found), found
    assert not [f for f in found if "accepted_rings" in f], found


def test_the_read_part_of_an_accepted_ring_is_not_a_new_ring_while_the_rest_cannot_be_read(tmp_path: Path) -> None:
    files = {
        "src/core/a.py": "from . import b\n",
        "src/core/b.py": "from . import a\nfrom . import c\n",
        "src/core/c.py": "from . import a\ndef broken(:\n",
    }
    found = _scan(_repo(tmp_path / "blind", **files), _accepting(("core.a", "core.b", "core.c")))
    assert [f.split("]")[0] + "]" for f in found] == ["[unparsable]"], found
    # the control: with every module read, two of the three in a ring is a ring nobody accepted, and a stale entry
    files["src/core/c.py"] = "x = 1\n"
    found = _rings(_repo(tmp_path / "read", **files), _accepting(("core.a", "core.b", "core.c")))
    assert len(found) == 2 and found[1] == RING_FOUND, found
    # and a ring that is no part of the entry is still reported beside a module that cannot be read
    files["src/core/c.py"] = "def broken(:\n"
    found = _scan(_repo(tmp_path / "other", **files), _accepting(("core.x", "core.y")))
    assert [f.split("]")[0] + "]" for f in found] == ["[cycle]", "[unparsable]"], found


@pytest.mark.parametrize(
    ("a", "rings"),
    [
        # The name is trusted, not traced to typing: a project that sets the flag itself has said so.
        ("TYPE_CHECKING = True\n\nif TYPE_CHECKING:\n    from . import b\n", False),
        ("from . import cfg\n\nif cfg.TYPE_CHECKING:\n    from . import b\n", False),
        ("import typing_extensions\n\nif typing_extensions.TYPE_CHECKING:\n    from . import b\n", False),
        ("import x.y\n\nif x.y.TYPE_CHECKING:\n    from . import b\n", True),  # only <name>.TYPE_CHECKING is read
        ("TYPE_CHECKING = False\n\nwhile TYPE_CHECKING:\n    from . import b\n", True),
        ("from typing import TYPE_CHECKING\n\nif TYPE_CHECKING is True:\n    from . import b\n", True),
        ("from typing import TYPE_CHECKING\n\nif (t := TYPE_CHECKING):\n    from . import b\n", True),
    ],
)
def test_the_guard_is_the_name_and_nothing_wider(tmp_path: Path, a: str, rings: bool) -> None:
    root = _repo(tmp_path, **{"src/core/a.py": a, "src/core/b.py": "from . import a\n", "src/core/cfg.py": "X = 1\n"})
    assert bool(_rings(root)) is rings


def test_a_relative_import_that_leaves_its_package_is_still_found_under_the_guard(tmp_path: Path) -> None:
    root = _repo(tmp_path, **{"src/core/a.py": TYPING + "    from ... import b\n"})
    assert [f.split("]")[0] + "]" for f in _scan(root)] == ["[relative-escape]"]


def test_an_entry_is_not_called_gone_when_a_folder_that_is_no_member_cannot_be_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The search for a src/ nobody reaches could not look inside it: the ring may be there (the review of #431)."""
    root = _ws(tmp_path, '["packages/python/*"]', **WS_RING)
    _refuse_listing(monkeypatch, root / APP)
    found = _wscan(root, _ws_accepting())
    assert _unparsable(found, APP), found
    assert not [f for f in found if "accepted_rings" in f], found


def test_a_launcher_that_cannot_be_read_holds_no_entry_back(tmp_path: Path) -> None:
    """The control: launchers hold no module, so what was not read there says nothing about a ring."""
    root = _ws(tmp_path)
    _put(root, "launchers/big.sh", "x" * (b.LAUNCHER_MAX_BYTES + 1))
    found = _wscan(root, _ws_accepting())
    assert _unparsable(found, "launchers/big.sh"), found
    assert [f for f in found if "accepted_rings" in f], found


# -------------------------------------------------------------------------
# issue #464: what Copilot found in HogNoise's update to 0.15.2
def test_two_paths_that_differ_in_case_each_keep_their_own_recorded_mode(tmp_path: Path) -> None:
    """On a case-sensitive disk ``Run.sh`` and ``run.sh`` are two files; the later record must not decide both."""
    root = _checkout(tmp_path)
    sha = "0" * 40
    answer = f"100644 {sha} 0\tlaunchers/Run.sh\x00100755 {sha} 0\tlaunchers/run.sh\x00"
    found = [str(f) for f in b._launcher_modes(root, ["launchers/Run.sh", "launchers/run.sh"], _answer(answer))]
    assert [f.split(": ")[0] for f in found] == ["[launcher-mode] launchers/Run.sh"], found


def test_a_folder_named_as_the_twin_is_not_the_twin(tmp_path: Path) -> None:
    root = _launched(tmp_path, acme__tools_sh=_sh())
    (root / "launchers" / "acme-tools.cmd").mkdir()
    found = [f.split(": ")[0] for f in _lscan(root)]
    assert found == ["[launcher-pair] launchers/acme-tools.sh"], found
