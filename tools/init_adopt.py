"""
Framework: ``init adopt``: bring a repository that predates the template under it, without losing anything it owns.
Package: tools/init_adopt

    uv run payload/tools/init.py adopt --target ../old-project --answers answers.json              # the report
    uv run payload/tools/init.py adopt --target ../old-project --answers answers.json --apply      # do it

``adopt`` plans the same files ``init new`` would write and sorts the target's version of each into a state:

``identical``      the target already has what the template would write (rendered with the project's values)
``differs``        a managed or parametrised file the target has with other content (with how many lines differ)
``missing``        a managed or parametrised file the target lacks; it would be added
``seed-present``   a project-owned file the target has: never touched
``seed-absent``    a project-owned file the target lacks; it would be seeded
``skipped``        a file of a module that is not ``on``; nothing is written
``blocked``        a file where a directory belongs, a symlinked folder that leaves the target, a name that differs
                   only in capitalisation, an unknown token, no rule: ``--apply`` refuses

The target's own files that the payload has no rule for are not listed: they are the project's. The text report puts
the counts first and the ``differs`` files next, largest first; the rest is counted per folder unless ``-v`` lists
every file. ``--json`` gives every entry; ``--diff PATH`` shows how one file differs.

Without ``--apply`` nothing is written. With it, ``adopt`` adds the missing and seed-absent files, writes
``project.json``, the ``framework.toml`` the payload seeds (the target must not have one: merging two is a person's
work) and ``framework.lock``, and leaves every ``differs`` file exactly as it is, recording an **override** for each
in ``framework.toml`` with the reason ``adopted: differs from template <version>; reconcile``. ``--take PATH``
(repeatable), ``--take-python`` (every differing ``.py`` file) or ``--take-all`` overwrites a differing file with the
template's instead, and records no override. The
lock holds the **template's** hash for every managed and parametrised file, overridden ones included, so
``framework_sync.py --check`` passes on the day of adoption, each override is a visible to-do, and ``init new`` over
the result changes nothing.

A differing managed ``.py`` file that the template's own files use is **depended on**, and is never kept as an
override: the template's users were written against the template's version, so keeping the repository's would fail
them (a test at collection) while the sync check stays clean. The report names each, with its users (``imported by``,
``loaded by its path by``), and ``--apply`` refuses until each is taken (``--take PATH``, or ``--take-python`` for
every differing ``.py`` file at once, which keeps the documents). A user is a ``.py`` file that holds the template's
bytes after the adoption (managed and identical, missing, or taken; seeded because the repository lacks it). An import
between two differing files keeps both or takes both: kept, the pair is the repository's own; split, one meets the
template's version of the other. So taking a file that a kept differing file's own bytes use refuses too ("taking X
leaves Y, kept, importing the template's X"), and the report names the whole set to take in one pass, a chain
included. **In practice that is nearly every differing framework Python file**: the template's tests use nearly all
of its tools. That is the owner's call ("Keep it, say it"): some of the files it takes break when kept, by a
behaviour or a signature no static scan sees, and the rest are caution. A differing document is kept, and the
template's tests read many (the standards, the skills, ``AGENTS.md``), so a kept one can fail them: the report's
documents need a review too. ``judge`` works out the verdict once (``Verdict``: the set taken, what is depended
on, what cannot be told, what a take leaves) and the report, ``--json`` and ``--apply`` all read it.

The files are read with ``ast`` (``references``): every ``import`` and ``from ... import`` wherever it is written (one
under ``if TYPE_CHECKING:`` too, on purpose: the safe side), a relative one against its package under a ``src/``
folder; and a ``.py`` path only where it is used: a ``/`` chain's strings, a string given to a loader or a subprocess
(``spec_from_file_location``, ``run_path``, ``Path``, ``open``, ``subprocess.run``), and a string in an argv list. A
path in a docstring, a dict key, an f-string, a list of names or a command's text is a mention, not a use. A path is
matched at a ``/``, with ``\\`` read as ``/`` and a leading ``/``, ``./`` or ``../`` dropped (``path_matches``). The
template's bytes say what a file uses if taken; a differing file's own bytes say what it uses if kept. A module is
matched by its name (``module_names``): under a ``src/`` folder its dotted path, elsewhere its file's stem, or its
folder's and its stem (``tools/check_docs.py`` is ``check_docs`` or ``tools.check_docs``). A differing file the scan
cannot name (a ``conftest``, a package outside a ``src/`` folder, a file in a folder below another that holds the
template's Python, a name two of its files share), or whose own bytes do not parse, is reported as depended on too,
and refused the same way: could not tell is not no. **What it cannot see:** a module named by a computed string
(``importlib.import_module``, ``__import__``), a file run in a subprocess by a module name (``-m``) or a path built at
run time, a path built with ``joinpath`` or run through ``os.system``, a Python file run by a file that is not
Python (a ``Makefile``, a workflow, a hook's settings), a path written as data and used elsewhere (a list of names a
test walks), an import that a module of the same name elsewhere on the path (the repository's own, the standard
library's) answers first, the repository's own Python files (not managed) that import a file taken, and a differing
document the template's code reads.

A target in the layout before 0.7.0 has **layout debt**: code lives in workspace members (``apps/``,
``packages/<language>/``) since then, and the gate's boundary check fails on a root ``src/`` that holds packages
(``legacy-src``), on a package at the root and on a root manifest that builds a project (``legacy-root``). The report
names each, the packages by name, and the migration guide; the root's two come from the boundary check's own rule
(``boundaries.legacy_root``), so the report and the gate name the same folders. Adopting moves no code, which is the
repository's own reviewed change.

``--off MODULE`` (repeatable) leaves a module off in the ``framework.toml`` it writes, so its files are neither added
nor reported as debt. Turning ``specimens`` off also drops the seeded ``[layers]`` table (it names the mock members):
if the target already has workspace members the table is written from their packages, in alphabetical order as a
placeholder, and the report says to set the real order; a root ``src/`` is never the source of one.

``--apply`` refuses a target that is not the root of a clean git working tree, so that the adoption is one diff to
review; a target that already has a ``framework.toml`` or a ``framework.lock`` (adopted, made, or half adopted);
anything blocked; a depended-on file it would keep; and a path the target's ``.gitignore`` would hide from that diff.
It commits nothing, and it runs
neither ``uv sync`` nor the target's gate (the project's environment is the project's). It ends by running the sync
check on the result.

If a write fails part-way the lock has not been written; ``git status`` shows what was, ``git stash -u`` (or ``git
clean`` and ``git checkout .``) puts the tree back, and a re-run starts clean.

Exit codes: 0 reported or done; 1 refused (nothing written, or blocked files in a dry run); 2 the write failed, or the
result does not pass the sync check.
"""

from __future__ import annotations

import argparse
import ast
import dataclasses
import difflib
import json
import keyword
import logging as _logging
import os
import re
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import boundaries as bd
import check_docs as cd
import framework_config as fc
import init as ini

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.init_adopt"
__version__ = "0.3.0"
__updated__ = "2026-12-20"
_LOGGER = _logging.getLogger(_MODULE_NAME)
#: The ADR the payload seeds, and the index whose seed links it. A repository that already has an ADR number 1 is not
#: seeded a second one (two files with one id fail the ``adr-duplicate`` docs check); a seeded index gets no row for it.
ADR_SEED = "Docs/decisions/ADR-001-adopt-the-framework.md"
ADR_SEED_INDEX = "Docs/decisions/README.md"

STATES = ("identical", "differs", "missing", "seed-present", "seed-absent", "skipped", "blocked")
#: A file bigger than this is not diffed line by line; the report says it is large.
DIFF_LIMIT = 2 * 1024 * 1024
_PACKAGE_RE = re.compile(r"[a-z_][a-z0-9_]*")
#: The calls whose arguments are a path a file loads, opens or runs (``references``), by their name or attribute.
_LOADERS = frozenset({"spec_from_file_location", "run_path", "Path", "PurePath", "PurePosixPath", "open"})
#: The ``subprocess`` calls by the names they are imported as; any ``subprocess.<name>`` call counts too.
_RUNNERS = frozenset({"Popen", "check_call", "check_output"})
#: The first word of an argv list that runs Python: the ``.py`` elements of such a list are files it runs.
_PROGRAMS = frozenset({"python", "python3", "py", "uv", "uvx", "pytest"})


class AdoptRefused(Exception):
    """The adoption cannot proceed; the message says why and what to do. Nothing has been written."""


@dataclass(frozen=True)
class Entry:
    """One payload file as the target has it: its state, class and module, and for ``differs`` the lines that differ
    (``added``: lines the template has and the target lacks; ``removed``: the reverse)."""

    path: str
    state: str
    kind: str
    module: str
    detail: str = ""
    added: int | None = None
    removed: int | None = None


@dataclass(frozen=True)
class Uses:
    """Which ``.py`` files use each differing managed ``.py`` file: ``by`` maps the file to them, and ``by_path``
    holds each ``(user, used)`` pair where the use is a written path, not an import."""

    by: dict[str, tuple[str, ...]] = field(default_factory=dict)
    by_path: frozenset[tuple[str, str]] = frozenset()

    def by_user(self) -> dict[str, set[str]]:
        """Each user, and the differing files it uses."""
        found: dict[str, set[str]] = {}
        for used, users in self.by.items():
            for user in users:
                found.setdefault(user, set()).add(used)
        return found


@dataclass
class AdoptPlan:
    entries: list[Entry]
    plan: ini.Plan
    version: str  # the template version of the source
    modules_off: tuple[str, ...] = ()  # modules the adoption leaves off (``--off``)
    notes: list[str] = field(default_factory=list)
    layout_debt: tuple[str, ...] = ()  # the packages of a root ``src/``, which belong in workspace members
    layout_debt_root: tuple[str, ...] = ()  # the packages at the root (``legacy-root``), which belong there too
    layout_debt_manifest: bool = False  # the root ``pyproject.toml`` builds a project (``legacy-root``)
    #: Each differing managed ``.py`` file, and the ``.py`` files whose template bytes import it or load it by its
    #: path (managed, or seeded because absent), differing ones included: what each holds if it is taken.
    uses: Uses = field(default_factory=Uses)
    #: The same, read from the repository's bytes of each differing managed ``.py`` file: what each holds if kept.
    kept_uses: Uses = field(default_factory=Uses)
    #: Each differing managed ``.py`` file whose module the import scan cannot name, or whose own bytes do not parse,
    #: with why: what uses it, or what it uses, cannot be told, so ``--apply`` keeps none of them (``cannot_tell``).
    unnamed: dict[str, str] = field(default_factory=dict)

    @property
    def blocked(self) -> list[Entry]:
        return [e for e in self.entries if e.state == "blocked"]

    def counts(self) -> dict[str, int]:
        return {state: sum(1 for e in self.entries if e.state == state) for state in STATES}

    def differing(self) -> list[str]:
        return sorted(e.path for e in self.entries if e.state == "differs")

    def content_differs(self) -> set[str]:
        """The differing files whose bytes are not the template's: a symlink to the template's content is not one."""
        return {e.path for e in self.entries if e.state == "differs" and e.detail != "a symlink"}


def _diff_counts(current: bytes, template: bytes) -> tuple[int | None, int | None, str]:
    """``(added, removed, text)``: lines the template has that the file lacks, the reverse, and a short phrase."""
    if len(current) > DIFF_LIMIT or len(template) > DIFF_LIMIT:
        return None, None, "large file"
    try:
        old, new = current.decode("utf-8").splitlines(), template.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return None, None, "binary"
    added = removed = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new).get_opcodes():
        if tag in ("replace", "delete"):
            removed += i2 - i1
        if tag in ("replace", "insert"):
            added += j2 - j1
    return added, removed, f"+{added} -{removed}"


def _own_adr_number_1(target: Path, decisions: str) -> str | None:
    """The target's own ADR number 1 under ``decisions`` (any slug, any case, anywhere below), as a repository-relative
    path, or ``None``."""
    folder = target / decisions
    if not folder.is_dir():
        return None
    for path in sorted(folder.rglob("*.md")):
        ident = cd.adr_id(path.name)
        if path.is_file() and ident is not None and ident.kind == "number" and ident.number == 1:
            return path.relative_to(target).as_posix()
    return None


def _withhold_adr_seed(plan: ini.Plan, own: str) -> list[str]:
    """Withhold the seed ADR because the repository has its own ADR number 1 (``own``): its ``create`` becomes a
    ``keep`` with the note (or, when the seed's name clashes with ``own`` in capitalisation alone and ``plan_new``
    refused the placement, that one refusal is dropped and a ``keep`` is added); its bytes are not written; a seeded
    index loses its row; every other seeded file that links it links the decisions index instead, so no seeded link
    dangles. Returns the notes, empty when the seed was not going to be written anyway."""
    seed_name = ADR_SEED.rsplit("/", 1)[1]
    note = (
        f"the repository has its own ADR number 1 ({own}); {ADR_SEED} is not seeded: record the adoption in a dated ADR"
    )
    seed = next((a for a in plan.actions if a.path == ADR_SEED and a.op == "create"), None)
    clash = next(
        (r for r in plan.refusals if r.startswith(f"{ADR_SEED}: ") and "differs only in capitalisation" in r), None
    )
    if seed is not None:
        seed.op, seed.note = "keep", note
    elif clash is not None:
        plan.refusals.remove(clash)
        like = next((a for a in plan.actions if a.path == ADR_SEED_INDEX), None)
        kind, module = (like.kind, like.module) if like else ("project-owned", "core")
        plan.actions.append(ini.Action(ADR_SEED, "keep", kind, module, note))
    else:
        return []
    plan.contents.pop(ADR_SEED, None)
    notes = [note]
    if ADR_SEED_INDEX in plan.contents:
        text = plan.contents[ADR_SEED_INDEX].decode("utf-8")
        kept = [line for line in text.splitlines(keepends=True) if seed_name not in line]
        plan.contents[ADR_SEED_INDEX] = "".join(kept).encode("utf-8")
    # Only a project-owned seed is relinked: a managed or parametrised file must arrive as the template ships it,
    # because the lock holds the template's hash of it (this module names the seed in ADR_SEED).
    kinds = {action.path: action.kind for action in plan.actions}
    for path in sorted(plan.contents):
        if path in (ADR_SEED, ADR_SEED_INDEX) or seed_name.encode("utf-8") not in plan.contents[path]:
            continue
        if kinds.get(path) != "project-owned":
            continue
        plan.contents[path] = plan.contents[path].replace(seed_name.encode("utf-8"), b"README.md")
        notes.append(f"{path} links the decisions index where the seed linked {seed_name}")
    for line in notes:
        _LOGGER.info(line)
    return notes


def plan_adopt(
    source: Path,
    target: Path,
    project: fc.ProjectConfig,
    today: str | None = None,
    modules_off: tuple[str, ...] = (),
) -> AdoptPlan:
    """Sort every payload file of the target into a state; writes nothing.

    :raises AdoptRefused: the target already has a ``framework.toml`` or a ``framework.lock``.
    :raises fc.ConfigError: the project values or the target's configuration are invalid.
    :raises ini.ManifestError: the payload itself is broken.
    """
    for name in ("framework.toml", "framework.lock"):
        if (target / name).exists():
            raise AdoptRefused(
                f"{target} already has a {name}, so it is adopted, made, or half adopted. Use init new to bring a made "
                "repository up to date; after a failed adoption restore the tree (git stash -u, or git clean -fd and "
                "git checkout .) and run adopt again"
            )
    plan = ini.plan_new(source, target, project, today, {name: "off" for name in modules_off})
    notes: list[str] = []
    own = _own_adr_number_1(target, ADR_SEED.rsplit("/", 1)[0])
    if own is not None:
        notes += _withhold_adr_seed(plan, own)
    version = fc.load_framework(source / "framework.toml").template_version
    differing = {a.path for a in plan.actions if a.op == "refuse"}  # only a differing file is refused with an action
    entries: list[Entry] = []
    for action in plan.actions:
        if action.kind == "generated":
            continue
        managed = action.kind in ("managed", "parametrised")
        base = (action.path, action.kind, action.module)
        if action.path in differing:
            added, removed, text = _diff_counts((target / action.path).read_bytes(), plan.template[action.path])
            entries.append(Entry(action.path, "differs", action.kind, action.module, text, added, removed))
        elif managed and action.op == "unchanged" and (target / action.path).is_symlink():
            # its content matches, but the sync check calls a symlink an edit: it needs an override or to be taken
            entries.append(Entry(action.path, "differs", action.kind, action.module, "a symlink", 0, 0))
        elif action.op == "unchanged":
            entries.append(Entry(base[0], "identical", *base[1:]))
        elif action.op == "create":
            entries.append(Entry(base[0], "missing" if managed else "seed-absent", *base[1:]))
        elif action.op == "keep":
            entries.append(Entry(base[0], "seed-present", *base[1:], action.note))
        elif action.op == "skip":
            entries.append(Entry(base[0], "skipped", *base[1:], action.note))
        else:  # update, override, orphan: they need a lock or a framework.toml, which were refused above
            raise RuntimeError(f"adopt cannot classify the plan's action {action.op!r} for {action.path}")
    for message in plan.refusals:
        path, _, rest = message.partition(": ")
        if path in differing:
            continue  # the refusal that says "this file differs"
        owner = path if rest and " " not in path else "-"
        entries.append(Entry(owner, "blocked", "-", "-", rest if owner != "-" else message))
        _LOGGER.debug(f"blocked: {message}")
    entries.sort(key=lambda e: (e.path, e.state))
    _LOGGER.info(f"planned the adoption of {target}: {len(entries)} entries, {len(differing)} differ")
    root_packages, manifest_builds = _root_debt(target)
    uses, kept_uses, unnamed = _importers(plan, entries, differing, target)
    return AdoptPlan(
        entries=entries,
        plan=plan,
        version=version,
        modules_off=modules_off,
        notes=notes,
        layout_debt=tuple(_src_packages(target)),
        layout_debt_root=root_packages,
        layout_debt_manifest=manifest_builds,
        uses=uses,
        kept_uses=kept_uses,
        unnamed=unnamed,
    )


def module_names(paths: Iterable[str]) -> tuple[dict[str, tuple[str, ...]], dict[str, str]]:
    """``(named, unnamed)`` for the template's ``.py`` files ``paths``: the names an ``import`` reaches each by, and
    for each one the scan cannot name, why.

    Under a ``src/`` folder a file is named by its dotted path below the last ``src`` (``apps/x/src/pkg/mod.py`` is
    ``pkg.mod``; a package's ``__init__`` is the package). Elsewhere a file in a folder on the path is named by its
    stem, and by its folder's dotted path and its stem (``tools/check_docs.py`` is ``check_docs`` and
    ``tools.check_docs``). The scan cannot name a ``conftest`` (pytest loads it by its path), a package's ``__init__``
    or a module of a package outside a ``src/`` folder, a file in a folder below another that holds the given files
    too (which folder is on the path is not known), or a file that shares a name with another.
    """
    paths = sorted(set(paths))
    folders = {PurePosixPath(p).parent for p in paths}
    packages = {PurePosixPath(p).parent for p in paths if PurePosixPath(p).name == "__init__.py"}
    named: dict[str, tuple[str, ...]] = {}
    unnamed: dict[str, str] = {}
    for path in paths:
        pure = PurePosixPath(path)
        parts = pure.parent.parts
        if "src" in parts:
            package = _package_of(path)
            dotted = package if pure.stem == "__init__" else ".".join(filter(None, (package, pure.stem)))
            if dotted:
                named[path] = (dotted,)
            else:
                unnamed[path] = f"an __init__ directly in {pure.parent}/"
            continue
        outer = next((a for a in pure.parent.parents if a in folders and a.parts), None)
        if pure.stem == "conftest":
            unnamed[path] = "a conftest, which pytest loads by its path"
        elif pure.stem == "__init__":
            unnamed[path] = f"the __init__ of the package {pure.parent}/, outside a src/ folder"
        elif pure.parent in packages:
            unnamed[path] = f"a module of the package {pure.parent}/, outside a src/ folder"
        elif outer is not None:
            unnamed[path] = f"in a folder below {outer}/, which holds the template's Python too"
        else:
            named[path] = (pure.stem, ".".join((*parts, pure.stem))) if parts else (pure.stem,)
    owners: dict[str, list[str]] = {}
    for path, names in named.items():
        for name in names:
            owners.setdefault(name, []).append(path)
    for name, shared in sorted(owners.items()):
        for path in shared if len(shared) > 1 else ():
            named.pop(path, None)
            unnamed.setdefault(path, f"its name {name} is also {', '.join(p for p in shared if p != path)}'s")
    return named, unnamed


def _prefixes(dotted: str) -> list[str]:
    parts = dotted.split(".")
    return [".".join(parts[: n + 1]) for n in range(len(parts))]


def references(path: str, data: bytes, package: str | None = None) -> tuple[set[str], set[str]]:
    """``(modules, paths)``: every module name a Python file imports, and every ``.py`` path it loads, opens or runs.

    An import counts wherever it is written (a function, a ``try``): an import that runs needs the module. One under
    ``if TYPE_CHECKING:`` counts too, on purpose: it is the safe side, and a kept file a type check needs fails that
    check. ``import a.b`` names ``a`` and ``a.b``; ``from a import b`` names ``a`` and ``a.b`` too, for ``b`` may be a
    module. A relative import is read against ``package``, the importer's own package; outside one it names none (it
    cannot run).

    A path is read only where it is used: the string constants at the end of a ``/`` chain, joined
    (``ROOT / ".claude" / "hooks" / "no_inline_python.py"``); a string argument of a loader or a subprocess call
    (``spec_from_file_location``, ``run_path``, ``Path``, ``open``, ``subprocess.run``), or a string in a list it is
    given; and a string in an argv list (one that starts with ``sys.executable`` or a program such as ``uv`` or
    ``python``). Each word of such a string that ends in ``.py`` is a path, so a command line counts. A path written
    anywhere else is a mention, not a use: a docstring, a dict key, an f-string's fragment, a list of names, the text
    of a command in an assertion. A path is matched with ``\\`` read as ``/`` and a leading ``/``, ``./`` or ``../``
    dropped (``path_matches``).

    :raises ini.ManifestError: the file does not parse.
    """
    try:
        tree = ast.parse(data, filename=path)
    # NUL: ValueError on 3.11, SyntaxError from 3.12; too deep for the parser's own stack: MemoryError ("Parser stack
    # overflowed"), raised by the parser for that and caught here only around the parse.
    except (SyntaxError, ValueError, RecursionError, MemoryError) as e:
        raise ini.ManifestError(
            f"{path}: the template's copy does not parse, so its imports cannot be read: {e}"
        ) from e
    names: set[str] = set()
    paths: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            chain = _path_chain(node)
            if chain.endswith(".py"):
                paths.add(chain)
        elif isinstance(node, ast.Call) and _loads_or_runs(node):
            for arg in [*node.args, *(k.value for k in node.keywords)]:
                paths.update(_py_words(arg.elts if isinstance(arg, (ast.List, ast.Tuple)) else [arg]))
        elif isinstance(node, (ast.List, ast.Tuple)) and _is_argv(node):
            paths.update(_py_words(node.elts))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                names.update(_prefixes(alias.name))
        elif isinstance(node, ast.ImportFrom):
            base = node.module
            if node.level:
                outer = package.split(".") if package else []
                if node.level - 1 >= len(outer):
                    continue  # no package, or above the top one
                base = ".".join([*outer[: len(outer) - node.level + 1], *([node.module] if node.module else [])])
            if base:
                names.update(_prefixes(base))
                names.update(f"{base}.{alias.name}" for alias in node.names if alias.name != "*")
    return names, {written for written in map(_normal_path, paths) if written}


def _loads_or_runs(call: ast.Call) -> bool:
    """Whether ``call`` loads, opens or runs what its arguments name: a loader, ``open``, or a ``subprocess`` call."""
    func = call.func
    if isinstance(func, ast.Name):
        return func.id in _LOADERS or func.id in _RUNNERS
    if isinstance(func, ast.Attribute):
        return func.attr in _LOADERS or (isinstance(func.value, ast.Name) and func.value.id == "subprocess")
    return False


def _is_argv(node: ast.List | ast.Tuple) -> bool:
    """Whether a list or tuple is an argv that runs Python: it starts with ``sys.executable`` or a Python program,
    alone. A first item of several words is a command's text, so the list is a list of commands, a mention: an argv
    gives each word its own item."""
    if not node.elts:
        return False
    first = node.elts[0]
    if isinstance(first, ast.Attribute) and isinstance(first.value, ast.Name):
        return first.value.id == "sys" and first.attr == "executable"
    if isinstance(first, ast.Constant) and isinstance(first.value, str):
        return first.value.strip() in _PROGRAMS
    return False


def _py_words(nodes: Iterable[ast.expr]) -> set[str]:
    """The words that end in ``.py`` of the string constants among ``nodes``: a path, or a command line's paths."""
    found: set[str] = set()
    for node in nodes:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.update(word for word in node.value.split() if word.endswith(".py"))
    return found


def _normal_path(written: str) -> str:
    """A written path as it is matched: ``\\`` read as ``/``, no empty or ``.`` part, no leading ``..`` part."""
    parts = [part for part in written.replace("\\", "/").split("/") if part not in ("", ".")]
    while parts and parts[0] == "..":
        parts.pop(0)
    return "/".join(parts)


def _path_chain(node: ast.BinOp) -> str:
    """The string constants at the end of a ``/`` chain, joined with ``/``: ``ROOT / "a" / "b.py"`` is ``a/b.py``,
    ``Path("a") / "b.py"`` is too, and ``ROOT / name / "b.py"`` is ``b.py``."""
    strings: list[str] = []
    current: ast.expr = node
    while isinstance(current, ast.BinOp) and isinstance(current.op, ast.Div):
        right = current.right
        if not (isinstance(right, ast.Constant) and isinstance(right.value, str)):
            break
        strings.append(right.value)
        current = current.left
    else:
        if isinstance(current, ast.Call) and current.args:  # Path("a/b") / "c.py"
            current = current.args[0]
        if isinstance(current, ast.Constant) and isinstance(current.value, str):
            strings.append(current.value)
    return "/".join(reversed(strings))


def path_matches(written: Iterable[str], paths: Iterable[str]) -> set[str]:
    """The ``paths`` that a path ``written`` in a file names: the whole path, or its end at a ``/``. The ``paths`` are
    looked up by their file's name, so each written path is held against the few with its name."""
    by_name: dict[str, list[str]] = {}
    for path in paths:
        by_name.setdefault(path.rsplit("/", 1)[-1], []).append(path)
    found: set[str] = set()
    for tail in written:
        found.update(p for p in by_name.get(tail.rsplit("/", 1)[-1], ()) if p == tail or p.endswith("/" + tail))
    return found


def _package_of(path: str) -> str | None:
    """The package a file under a ``src/`` folder is in, which its relative imports are read against; else ``None``."""
    parts = PurePosixPath(path).parent.parts
    if "src" not in parts:
        return None
    return ".".join(parts[len(parts) - parts[::-1].index("src") :]) or None


def _importer_order(path: str) -> tuple[bool, str]:
    """Tools before tests: a tool that imports a file says more about what breaks than a test does."""
    pure = PurePosixPath(path)
    return "tests" in pure.parent.parts or pure.name.startswith("test_"), path


def _uses(
    files: Iterable[tuple[str, bytes]],
    candidates: list[str],
    modules: dict[str, str],
    unreadable: dict[str, str] | None = None,
) -> Uses:
    """Which of ``files`` use each of ``candidates``, by import (``modules`` names them) or by a written path. With
    ``unreadable``, a file that does not parse is recorded there, with why, rather than refusing the run.

    :raises ini.ManifestError: a file does not parse, and ``unreadable`` is ``None`` (the template's own bytes).
    """
    found: dict[str, set[str]] = {}
    by_path: set[tuple[str, str]] = set()
    for user, data in files:
        try:
            names, paths = references(user, data, _package_of(user))
        except ini.ManifestError as e:
            if unreadable is None:
                raise
            unreadable[user] = f"the repository's copy does not parse, so what it imports cannot be read: {e.__cause__}"
            continue
        imported = {modules[name] for name in names if name in modules}
        for used in (imported | path_matches(paths, candidates)) - {user}:
            found.setdefault(used, set()).add(user)
            if used not in imported:
                by_path.add((user, used))
    return Uses({path: tuple(sorted(found[path])) for path in sorted(found)}, frozenset(by_path))


def _kept_bytes(target: Path, paths: Iterable[str], unreadable: dict[str, str]) -> Iterator[tuple[str, bytes]]:
    """The repository's bytes of each file in ``paths``, read for its imports. The plan has read each before, but a
    file can become unreadable since: that one is recorded in ``unreadable``, with why, so it cannot be told about
    and is refused, and is not a traceback."""
    for path in paths:
        try:
            yield path, (target / path).read_bytes()
        except OSError as e:
            unreadable[path] = f"the repository's copy cannot be read, so what it imports cannot be read: {e}"


def _importers(
    plan: ini.Plan, entries: Iterable[Entry], differing: set[str], target: Path
) -> tuple[Uses, Uses, dict[str, str]]:
    """``(uses, kept_uses, unnamed)``: for each managed ``.py`` file whose content differs, the ``.py`` files that
    import it or load it by its path, read from the bytes each would hold if taken (the template's: managed and
    identical, missing or differing; seeded because absent) and, for the differing ones, from the bytes each holds if
    kept (the repository's); and each differing file the scan cannot name, or whose own bytes do not parse, with why.
    Nothing is read when no managed ``.py`` file differs.

    :raises ini.ManifestError: a template file does not parse.
    """
    entries = [e for e in entries if e.path.endswith(".py") and e.state != "skipped"]
    managed = [e for e in entries if e.kind in ("managed", "parametrised")]
    named, unnamed_all = module_names(e.path for e in managed)
    unnamed = {path: why for path, why in unnamed_all.items() if path in differing}
    modules: dict[str, str] = {name: path for path, names in named.items() if path in differing for name in names}
    candidates = [e.path for e in managed if e.path in differing]
    uses = kept_uses = Uses()
    if candidates:
        present = [e.path for e in managed if e.state in ("identical", "missing", "differs")]
        present += [e.path for e in entries if e.state == "seed-absent"]
        uses = _uses(((p, plan.template[p]) for p in present), candidates, modules)
        unreadable: dict[str, str] = {}
        kept_uses = _uses(_kept_bytes(target, candidates, unreadable), candidates, modules, unreadable)
        for path, why in unreadable.items():
            unnamed.setdefault(path, why)
        _LOGGER.info(
            f"read the imports of {len(present)} of the template's Python file(s): {len(uses.by)} differing file(s) "
            f"imported by them ({', '.join(uses.by) or 'none'}); and of the repository's {len(candidates)}: "
            f"{len(kept_uses.by)} imported by them"
        )
    if unnamed:
        _LOGGER.info(f"{len(unnamed)} differing Python file(s) the import scan cannot tell about: {', '.join(unnamed)}")
    return uses, kept_uses, unnamed


@dataclass(frozen=True)
class Closure:
    """What ``--apply`` must take (``must``); for each file there that ``take`` does not hold, how it was found and
    through which files (``how``: ``imported``, or ``left`` kept importing a file taken); and the files the walk
    started from (``starts``)."""

    must: set[str]
    how: dict[str, tuple[str, tuple[str, ...]]]
    starts: set[str]


def _to_take(adopt: AdoptPlan, take: Iterable[str]) -> Closure:
    """Every file that must be taken for no file to meet a version it was not written against.

    An import between two differing files keeps both or takes both: kept, the pair is the repository's own; split,
    one meets the template's version of the other. So the set is closed under two edges: a taken file's template
    bytes use a differing file (``adopt.uses``), and a kept file's own bytes use a taken one (``adopt.kept_uses``).
    The walk starts from what is taken, what the scan cannot tell about, and what the template's bytes of a file that
    does not differ use. Found breadth first, so each file's reason is the nearest one.
    """
    differing = adopt.content_differs()
    template_uses = adopt.uses.by_user()
    must = set(take) | set(adopt.unnamed)
    how: dict[str, tuple[str, tuple[str, ...]]] = {}
    for path, importers in sorted(adopt.uses.by.items()):
        theirs = tuple(i for i in importers if i not in differing)
        if path not in must and theirs:
            must.add(path)
            how[path] = ("imported", theirs)
    starts = set(must)
    queue = sorted(must)
    while queue:
        path = queue.pop(0)
        for importer in adopt.kept_uses.by.get(path, ()):
            if importer not in must:  # kept, its own bytes would use the template's ``path``
                must.add(importer)
                how[importer] = ("left", (path,))
                queue.append(importer)
        for imported in sorted(template_uses.get(path, ())):
            if imported not in must:  # the template's ``path`` would use the repository's ``imported``
                must.add(imported)
                how[imported] = ("imported", (path,))
                queue.append(imported)
    return Closure(must, how, starts)


@dataclass(frozen=True)
class Verdict:
    """What ``--apply`` with ``take`` would refuse to keep, found once (``judge``) and read by the report, the JSON
    and the apply: the files a file with the template's bytes uses (``depended``, each with those users), the files
    the scan cannot tell about (``unknown``, each with why), and the kept files whose own bytes use a file taken
    (``left``, each with the first such file); and the ``closure`` they come from."""

    take: frozenset[str]
    depended: dict[str, tuple[str, ...]]
    unknown: dict[str, str]
    left: dict[str, tuple[str, ...]]
    closure: Closure

    @property
    def refuses(self) -> bool:
        return bool(self.depended or self.unknown or self.left)


def judge(adopt: AdoptPlan, take: Iterable[str] = ()) -> Verdict:
    """What ``--apply`` with ``take`` would refuse to keep (``Verdict``): the closure is walked once."""
    taken = frozenset(take)
    closure = _to_take(adopt, taken)
    return Verdict(taken, _depended_on(adopt, taken, closure), _cannot_tell(adopt, taken), _left(closure), closure)


def log_closure(verdict: Verdict) -> None:
    """One INFO line: the files the set to take starts from, and how many files the closure adds to them."""
    closure = verdict.closure
    added = sorted(closure.must - closure.starts)
    named = f" ({', '.join(added)})" if added else ""
    _LOGGER.info(
        f"the set to take: {len(closure.starts)} starting file(s) ({', '.join(sorted(closure.starts)) or 'none'}), "
        f"and {len(added)} file(s) the closure adds to them{named}"
    )


def _depended_on(adopt: AdoptPlan, taken: frozenset[str], closure: Closure) -> dict[str, tuple[str, ...]]:
    """The differing files ``--apply`` would keep though a file with the template's bytes uses them, each with those
    users: a file not differing, one taken, or one the rest of the refusal takes."""
    differing = adopt.content_differs()
    found: dict[str, tuple[str, ...]] = {}
    for path, (kind, through) in sorted(closure.how.items()):
        if kind == "imported":
            direct = {i for i in adopt.uses.by[path] if i not in differing or i in taken}
            found[path] = tuple(sorted(direct | set(through), key=_importer_order))
    return found


def _left(closure: Closure) -> dict[str, tuple[str, ...]]:
    """The differing files ``--apply`` would keep though their own bytes use a file that is taken (or that the rest
    of the refusal takes), each with the first such file found: the repository's version would meet the template's."""
    return {path: through for path, (kind, through) in sorted(closure.how.items()) if kind == "left"}


def _cannot_tell(adopt: AdoptPlan, taken: frozenset[str]) -> dict[str, str]:
    """The differing files ``--apply`` would keep though the scan cannot tell what uses them or what they use (their
    module cannot be named, or their own bytes do not parse; ledger P-45: that is not a no), each with why."""
    return {path: why for path, why in adopt.unnamed.items() if path not in taken}


def _root_debt(target: Path) -> tuple[tuple[str, ...], bool]:
    """``(packages, builds)``: the packages at the target's root, and whether its root manifest builds a project, by
    the boundary check's own rule (``legacy-root``).

    :raises AdoptRefused: the root, a folder at it, or the root manifest cannot be read, so the debt cannot be told.
    """
    try:
        findings = bd.legacy_root(target)
    except fc.ConfigError as e:
        if isinstance(e.__cause__, UnicodeDecodeError):
            fix = "save it as UTF-8"
        elif isinstance(e.__cause__, OSError):
            fix = "make it readable"
        else:  # tomllib.TOMLDecodeError
            fix = "make it valid TOML"
        raise AdoptRefused(
            f"{target / 'pyproject.toml'}: {e.message}, so whether the root builds a project (legacy-root) cannot be "
            f"told: {fix}, then run adopt again"
        ) from e
    unreadable = [f for f in findings if f.rule != "legacy-root"]
    if unreadable:
        where = "; ".join(f"{f.path}: {f.detail}" for f in unreadable)
        raise AdoptRefused(f"the layout check could not read {target}: {where}")
    packages = tuple(sorted(f.path for f in findings if f.path != "pyproject.toml"))
    builds = any(f.path == "pyproject.toml" for f in findings)
    _LOGGER.info(
        f"the root's layout debt: {len(packages)} package(s), the manifest {'builds' if builds else 'does not'}"
    )
    return packages, builds


def _size(entry: Entry) -> int:
    return (entry.added or 0) + (entry.removed or 0)


def _folder(path: str) -> str:
    return path.split("/", 1)[0] + "/" if "/" in path else "(root)"


_MOVE_GUIDE = 'the migration guide is Docs/standards/updating.md, "0.7.0: the repository layout"'
#: How many of a depended-on file's importers the text report names before it counts the rest.
_IMPORTERS_SHOWN = 3


def _packages_debt(where: str, names: tuple[str, ...], rule: str) -> str:
    many = len(names) != 1
    return (
        f"{where} has {len(names)} package{'s' if many else ''} ({', '.join(names)}): the gate fails on "
        f"{'them' if many else 'it'} ({rule}) until {'each moves' if many else 'it moves'} into a member; {_MOVE_GUIDE}"
    )


def _importers_text(importers: tuple[str, ...]) -> str:
    shown = ", ".join(importers[:_IMPORTERS_SHOWN])
    rest = len(importers) - _IMPORTERS_SHOWN
    return f"{shown} and {rest} more" if rest > 0 else shown


def _uses_text(path: str, users: tuple[str, ...], uses: Uses) -> str:
    """``imported by A, B; loaded by its path by C``: how each of ``users`` uses ``path``, imports first."""
    loads = tuple(u for u in users if (u, path) in uses.by_path)
    imports = tuple(u for u in users if (u, path) not in uses.by_path)
    said = [f"imported by {_importers_text(imports)}"] if imports else []
    said += [f"loaded by its path by {_importers_text(loads)}"] if loads else []
    return "; ".join(said)


def _left_text(path: str, through: tuple[str, ...], adopt: AdoptPlan) -> str:
    """``taking X leaves Y, kept, importing the template's X`` (or loading it by its path)."""
    named = _importers_text(through)
    if all((path, t) in adopt.kept_uses.by_path for t in through):
        return f"taking {named} leaves {path}, kept, loading the template's {named} by its path"
    return f"taking {named} leaves {path}, kept, importing the template's {named}"


def _any_by_path(depended: dict[str, tuple[str, ...]], uses: Uses) -> bool:
    return any((u, path) in uses.by_path for path, users in depended.items() for u in users)


def format_report(adopt: AdoptPlan, verdict: Verdict, verbose: bool = False) -> list[str]:
    """The plan as text: the counts, what is blocked, the differing files largest first, the depended-on ones that
    ``--apply`` would refuse to keep (``verdict``), the rest per folder (or every file with ``verbose``), and the
    layout debt."""
    counts = adopt.counts()
    depended, unknown, left = verdict.depended, verdict.unknown, verdict.left
    if verdict.refuses:
        reasons = []
        if depended:
            many = len(depended) != 1
            reasons.append(
                f"{len(depended)} differing file{'s are' if many else ' is'} imported"
                f"{', or loaded by path,' if _any_by_path(depended, adopt.uses) else ''} by the template's own files"
            )
        if unknown:
            many = len(unknown) != 1
            reasons.append(
                f"{len(unknown)} differing Python file{'s' if many else ''} the import scan cannot name or read, so "
                f"whether the template's files use {'them' if many else 'it'} cannot be told"
            )
        if left:
            many = len(left) != 1
            reasons.append(
                f"{len(left)} differing file{'s' if many else ''} would be left, kept, importing the template's "
                "version of a file taken"
            )
        each = "each" if len(depended) + len(unknown) + len(left) != 1 else "it"
        summary = (
            f"--apply would refuse: {'; '.join(reasons)} (depended on, below); take {each} with --take PATH, or every "
            "differing Python file with --take-python"
        )
    else:
        taken = sum(1 for e in adopt.entries if e.state == "differs" and e.path in verdict.take)
        if taken:
            summary = (
                f"--apply would take {taken} differing file(s) from the template and record "
                f"{counts['differs'] - taken} override(s) for the rest, leaving them as they are"
            )
        else:
            summary = (
                f"--apply would record {counts['differs']} override(s) for the files that differ and leave them as "
                "they are"
            )
    lines = [
        f"{counts['identical']} identical, {counts['differs']} differ, {counts['missing']} missing, "
        f"{counts['seed-present']} seed-present, {counts['seed-absent']} seed-absent, {counts['skipped']} skipped, "
        f"{counts['blocked']} blocked",
        summary,
    ]
    width = max(len(s) for s in STATES)
    for entry in adopt.blocked:
        lines.append(f"{'blocked':<{width}}  {entry.path}: {entry.detail}")
    differing = sorted((e for e in adopt.entries if e.state == "differs"), key=lambda e: (-_size(e), e.path))
    if differing:
        lines.append("differing files, largest first (+ lines the template has, - lines this repository has):")
        lines += [f"{'differs':<{width}}  {e.path}  ({e.detail})" for e in differing]
    for path, importers in depended.items():
        lines.append(
            f"{'depended on':<{width}}  {path}: {_uses_text(path, importers, adopt.uses)}, the template's: --apply "
            f"refuses to keep it; take it with --take {path}"
        )
    for path, why in unknown.items():
        lines.append(
            f"{'depended on':<{width}}  {path}: whether the template's files use it cannot be told ({why}): "
            f"--apply refuses to keep it; take it with --take {path}"
        )
    for path, taken in left.items():
        lines.append(
            f"{'depended on':<{width}}  {path}: {_left_text(path, taken, adopt)}: --apply refuses to keep it; take it "
            f"with --take {path}"
        )
    for state in ("missing", "seed-absent", "identical", "seed-present", "skipped"):
        group = [e for e in adopt.entries if e.state == state]
        if not group:
            continue
        if verbose:
            lines += [f"{state:<{width}}  {e.path}" for e in group]
        else:
            folders: dict[str, int] = {}
            for entry in group:
                folders[_folder(entry.path)] = folders.get(_folder(entry.path), 0) + 1
            lines.append(
                f"{state:<{width}}  {len(group)}: " + ", ".join(f"{f} {n}" for f, n in sorted(folders.items()))
            )
    if adopt.layout_debt:
        lines.append(f"{'layout debt':<{width}}  {_packages_debt('src/', adopt.layout_debt, 'legacy-src')}")
    if adopt.layout_debt_root:
        lines.append(f"{'layout debt':<{width}}  {_packages_debt('the root', adopt.layout_debt_root, 'legacy-root')}")
    if adopt.layout_debt_manifest:
        lines.append(
            f"{'layout debt':<{width}}  pyproject.toml builds a project ([project]): the gate fails on it "
            f"(legacy-root) until the root is virtual, any package it builds moved into a member; {_MOVE_GUIDE}"
        )
    lines += [f"note: {note}" for note in adopt.notes]
    return lines


def report_data(adopt: AdoptPlan, verdict: Verdict) -> dict:
    """The plan as a JSON-ready document; ``depended_on``, ``depended_on_unknown`` and ``depended_on_left`` are what
    ``--apply`` would refuse to keep (``verdict``): the files the template's own use, those the scan cannot tell
    about, and the kept files whose own bytes use a file taken."""
    return {
        "template_version": adopt.version,
        "modules_off": list(adopt.modules_off),
        "entries": [dataclasses.asdict(e) for e in adopt.entries],
        "counts": adopt.counts(),
        "notes": list(adopt.notes),
        "layout_debt": list(adopt.layout_debt),
        "layout_debt_root": list(adopt.layout_debt_root),
        "layout_debt_manifest": adopt.layout_debt_manifest,
        "depended_on": {path: list(importers) for path, importers in verdict.depended.items()},
        "depended_on_unknown": dict(verdict.unknown),
        "depended_on_left": {path: list(taken) for path, taken in verdict.left.items()},
    }


def diff_text(adopt: AdoptPlan, target: Path, path: str) -> str:
    """How the target's ``path`` differs from the template's, as a unified diff (the template's side is ``+``).

    :raises AdoptRefused: ``path`` is not a differing file.
    """
    if path not in adopt.differing():
        raise AdoptRefused(
            f"--diff names {path}, which does not differ (differing: {', '.join(adopt.differing()) or 'none'})"
        )
    old = (target / path).read_bytes().decode("utf-8", errors="replace").splitlines(keepends=True)
    new = adopt.plan.template[path].decode("utf-8", errors="replace").splitlines(keepends=True)
    return "".join(difflib.unified_diff(old, new, f"{path} (this repository)", f"{path} (the template)"))


def _has_python(folder: Path) -> bool:
    """Whether any file under ``folder`` is a ``.py``. A folder that cannot be listed raises: ``Path.rglob`` would skip
    it silently, and a package left out of the layout scan is a report that is wrong (Copilot on #214)."""

    def fail(error: OSError) -> None:
        raise error

    return any(any(name.endswith(".py") for name in files) for _, _, files in os.walk(folder, onerror=fail))


def _src_packages(target: Path) -> list[str]:
    """The top-level packages and modules of the target's ``src/`` that can be named in a ``[layers]`` table."""
    src = target / "src"
    if not src.is_dir():
        return []
    names = set()
    try:
        for entry in src.iterdir():
            name = entry.stem if entry.is_file() else entry.name
            if entry.name.startswith(".") or entry.name == "__pycache__" or entry.name.endswith(".egg-info"):
                continue
            if (entry.is_dir() and _has_python(entry)) or (
                entry.is_file() and entry.suffix == ".py" and name != "__init__"
            ):
                names.add(name)
    except OSError as e:  # a refusal naming the folder, never a traceback (#209; ledger P-16)
        where = e.filename or src
        raise AdoptRefused(f"{where} could not be read for src/'s packages: {type(e).__name__}: {e}") from e
    return sorted(n for n in names if _PACKAGE_RE.fullmatch(n) and not keyword.iskeyword(n))


def apply_adopt(adopt: AdoptPlan, target: Path, verdict: Verdict) -> list[str]:
    """Write the adoption and return the lines that say what was done.

    Order: the added and seeded files, ``project.json``, ``framework.toml``, and ``framework.lock`` last, so a failure
    part-way leaves no lock claiming files that are not there. A file that appears after the plan was made is not
    replaced.

    :raises OSError: a write failed.
    :raises AdoptRefused: a depended-on file would be kept (``verdict``), or the payload seeds no ``framework.toml``;
        nothing has been written.
    :raises fc.ConfigError: the framework.toml to write is invalid.
    """
    take = set(verdict.take)
    depended, unknown, left = verdict.depended, verdict.unknown, verdict.left
    if verdict.refuses:
        named = [f"  {path} ({_uses_text(path, found, adopt.uses)})" for path, found in depended.items()]
        named += [f"  {path} (whether they use it cannot be told: {why})" for path, why in unknown.items()]
        named += [f"  {path} ({_left_text(path, found, adopt)})" for path, found in left.items()]
        takes = [f"--take {path}" for path in [*depended, *unknown, *left]]
        raise AdoptRefused(
            "nothing was written: these differ from the template, and the template's own files use them or may, so "
            "keeping this repository's version could fail those files:\n"
            + "\n".join(named)
            + "\nTake the template's, one a line:\n"
            + "\n".join(takes)
            + "\nor every differing Python file at once with --take-python (the documents are kept), or bring the "
            "repository's version level with the template's before adopting"
        )
    plan = adopt.plan
    writes = dict(plan.contents)
    for path in take:
        writes[path] = plan.template[path]
    left = [p for p in adopt.differing() if p not in take]
    if "framework.toml" not in writes:
        raise AdoptRefused("the payload seeds no framework.toml, so the overrides cannot be recorded")
    seeded = fc.parse_framework_text(writes["framework.toml"].decode("utf-8"))
    seeded = dataclasses.replace(seeded, modules={**seeded.modules, **{name: "off" for name in adopt.modules_off}})
    notes = []
    if "specimens" in adopt.modules_off and seeded.layers is not None:
        packages = sorted({p for member in fc.workspace_members(target) for p in member.packages})
        layers = fc.LayersConfig(order=tuple(packages)) if packages else None
        seeded = dataclasses.replace(seeded, layers=layers)
        if packages:
            notes.append(
                f"[layers] was written from the packages of the workspace's members ({', '.join(packages)}) in "
                "alphabetical order, a placeholder: set the real order (Docs/standards/python.md, Layers)"
            )
        elif adopt.layout_debt:
            notes.append("src/ is layout debt, so no [layers] was written from it: move its packages into members")
        else:
            notes.append("specimens is off and there are no workspace members, so no [layers] table was written")
    reason = f"adopted: differs from template {adopt.version}; reconcile"
    seeded = dataclasses.replace(seeded, overrides=tuple(fc.Override(path, reason) for path in left))
    writes["framework.toml"] = fc.dump_framework(seeded).encode("utf-8")
    generated = {name: text.encode("utf-8") for name, text in plan.generated.items() if name != "framework.lock"}
    ordered = [p for p in sorted(writes) if p != "framework.toml"] + sorted(generated) + ["framework.toml"]
    lines = []
    for path in ordered:
        data = generated[path] if path in generated else writes[path]
        created = path not in take
        ini.write_atomic(target / path, data, create_only=created, executable=path in plan.executable)
        lines.append(f"wrote {path}")
        verb = "took the template's" if path in take else "wrote"
        _LOGGER.info(f"{verb} {path} ({len(data)} bytes)")
    if "framework.lock" in plan.generated:
        ini.write_atomic(target / "framework.lock", plan.generated["framework.lock"].encode("utf-8"), create_only=True)
        lines.append("wrote framework.lock")
    for path in sorted(take):
        lines.append(f"took the template's {path}")
    for path in left:
        _LOGGER.info(f"override recorded: {path}: {reason}")
    lines.append(
        f"{len(left)} override(s) recorded in framework.toml: reconcile each "
        "(keep it, take the template's, or improve the template)"
    )
    lines += [f"note: {note}" for note in notes]
    return lines


def _git_problem(runner: ini.Runner, target: Path) -> str | None:
    """``None`` if ``target`` is the root of a git working tree with nothing uncommitted, else the reason it is not."""
    top = runner(["git", "rev-parse", "--show-toplevel"], target)
    if top.code != 0:
        return f"{target} is not a git working tree (git said: {top.output.strip()[:200]})"
    if Path(top.output.strip()).resolve() != target.resolve():
        return f"{target} is inside a larger git repository ({top.output.strip()}): adopt the repository's root"
    status = runner(
        [
            "git",
            "--no-optional-locks",
            "-c",
            "core.fsmonitor=",
            "status",
            "--porcelain",
            "--untracked-files=all",
            "--ignore-submodules=none",
        ],
        target,
    )
    if status.code != 0:
        return f"git status failed in {target}: {status.output.strip()[:200]}"
    if status.output.strip():
        return f"{target} has uncommitted changes; commit or stash them so that the adoption is one diff to review"
    return None


def _ignored(runner: ini.Runner, target: Path, paths: list[str]) -> tuple[list[str], str | None]:
    """``(paths, problem)``: the paths among ``paths`` that the target's ``.gitignore`` would hide from a commit (a file
    git already tracks is not hidden), and why git could not say, if it could not. Only exit code 1 means "none"."""
    if not paths:
        return [], None
    result = runner(["git", "check-ignore", "--", *paths], target)
    if result.code == 1:
        return [], None
    if result.code != 0:
        return [], f"git check-ignore failed ({result.code}): {result.output.strip()[:200]}"
    return [line.strip() for line in result.output.splitlines() if line.strip() in paths], None


def _written_paths(adopt: AdoptPlan, take: set[str]) -> list[str]:
    plan = adopt.plan
    return sorted({*plan.contents, *take, *plan.generated, "framework.toml"})


def run_adopt(
    args: argparse.Namespace,
    source: Path,
    runner: ini.Runner,
    say: ini.Say,
    warn: ini.Say,
    ask: Callable[[str], str],
    today: str | None = None,
) -> int:
    """Report or apply ``init adopt``; returns 0, 1 (refused) or 2 (the write failed or the result fails the check)."""
    target = Path(args.target).resolve()
    source = Path(source).resolve()
    if target == source or target.is_relative_to(source) or source.is_relative_to(target):
        warn("refused: --target and the payload must be different folders, neither inside the other")
        return ini.EXIT_REFUSED
    if not target.is_dir():
        warn(
            f"refused: --target {target} is not a folder; adopt is for an existing repository "
            "(use init new for a new one)"
        )
        return ini.EXIT_REFUSED
    if args.json and args.apply:
        warn("refused: --json is for the report; run --apply without it")
        return ini.EXIT_REFUSED
    try:
        template = fc.load_framework(source / "framework.toml")
        unknown = [name for name in (args.off or ()) if template.modules.get(name) != "on" or name == "core"]
        if unknown:
            offable = ", ".join(m for m, state in template.modules.items() if state == "on" and m != "core")
            warn(f"refused: --off names {', '.join(unknown)}, which is not a module that is on (can be off: {offable})")
            return ini.EXIT_REFUSED
        if args.answers:
            project = fc.load_answers(Path(args.answers))
        elif sys.stdin.isatty():
            project = ini.prompt_answers(ask, say)
        else:
            warn("refused: no --answers file and no terminal to ask on")
            return ini.EXIT_REFUSED
        adopt = plan_adopt(source, target, project, today, tuple(dict.fromkeys(args.off or ())))
    except AdoptRefused as e:
        warn(f"refused: {e}")
        return ini.EXIT_REFUSED
    except fc.ConfigError as e:
        warn(f"refused: {e}")
        return ini.EXIT_REFUSED
    except ini.ManifestError as e:
        warn(f"refused: the payload itself is broken (a template bug): {e}")
        return ini.EXIT_REFUSED
    except (EOFError, KeyboardInterrupt):
        warn("refused: the questions were not answered; nothing was written")
        return ini.EXIT_REFUSED

    if args.diff:
        try:
            say(diff_text(adopt, target, args.diff))
        except AdoptRefused as e:
            warn(f"refused: {e}")
            return ini.EXIT_REFUSED
        return ini.EXIT_OK
    take = set(args.take or ())
    differing = set(adopt.differing())
    if args.take_all:
        take = differing
    if args.take_python:
        take |= {path for path in differing if path.endswith(".py")}
    wrong = sorted(take - differing)
    if wrong:
        warn(
            f"refused: --take names {', '.join(wrong)}, which does not differ from the template "
            f"(differing: {', '.join(sorted(differing)) or 'none'})"
        )
        return ini.EXIT_REFUSED

    verdict = judge(adopt, take)
    log_closure(verdict)
    hidden, ignore_problem = _ignored(runner, target, _written_paths(adopt, take))
    if hidden:
        adopt.notes.append(f"the target's .gitignore would hide these from a commit: {', '.join(hidden)}")
    if args.json:
        say(json.dumps(report_data(adopt, verdict), indent=2))
    else:
        off = f", off: {', '.join(adopt.modules_off)}" if adopt.modules_off else ""
        say(f"init adopt {target} (template {adopt.version}{off})")
        for line in format_report(adopt, verdict, args.verbose):
            say(line)
    if not args.apply:
        if not args.json:
            say("dry run: nothing written")
        return ini.EXIT_REFUSED if adopt.blocked else ini.EXIT_OK

    if adopt.blocked:
        warn("refused: nothing was written; resolve the blocked files first")
        return ini.EXIT_REFUSED
    problem = _git_problem(runner, target)
    if problem:
        warn(f"refused: {problem}")
        return ini.EXIT_REFUSED
    if ignore_problem:
        warn(
            "refused: the .gitignore could not be checked, so the whole adoption cannot be promised in one commit: "
            f"{ignore_problem}"
        )
        return ini.EXIT_REFUSED
    if hidden:
        warn("refused: fix the .gitignore (or git add -f after the adoption) so the whole adoption is in one commit")
        return ini.EXIT_REFUSED
    try:
        lines = apply_adopt(adopt, target, verdict)
    except AdoptRefused as e:
        warn(f"refused: {e}")
        return ini.EXIT_REFUSED
    except fc.ConfigError as e:
        warn(f"the framework.toml to write is invalid, so nothing was locked: {e}")
        return ini.EXIT_FAILED
    except OSError as e:
        warn(
            f"the write failed: {e}. No lock was written. `git status` shows what was; restore the tree "
            "(git stash -u, or git clean -fd and git checkout .) and run adopt again"
        )
        return ini.EXIT_FAILED
    for line in lines:
        say(line)
    import framework_sync as sync

    try:
        result = sync.report(target)
    except (fc.ConfigError, OSError) as e:
        warn(f"the sync check could not run on the result: {e}")
        return ini.EXIT_FAILED
    for finding in result.findings:
        warn(str(finding))
    for path, why in result.honoured:
        say(f"override in force: {path}: {why}")
    say(f"sync check on the result: {'clean' if not result.findings else str(len(result.findings)) + ' finding(s)'}")
    say(
        "nothing was committed: review the diff, then commit it on a branch. "
        "uv sync and the gate are the project's to run."
    )
    _LOGGER.info(f"adopted {target}: {len(lines)} step(s), {len(result.honoured)} override(s)")
    return ini.EXIT_OK if not result.findings else ini.EXIT_FAILED
