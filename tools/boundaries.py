"""
Framework: the boundary check: the layer rules of every workspace member's ``src/``, read from the source and never
by importing it.
Package: tools/boundaries

The root ``pyproject.toml`` names the workspace's members (``[tool.uv.workspace] members``; see
``Docs/standards/layout.md``).
``framework.toml`` has an optional ``[layers]`` table naming their import packages from the lowest layer to the highest
(``order``), the pure ones (``pure``: the standard library and themselves only) and those deliberately outside the order
(``unlayered``). This tool reads every ``.py`` file under each member's ``src/`` with ``ast`` (importing would run
project code and needs the environment) and reports, as ``[rule] path:line: detail``:

``higher-layer``   a package imports one after it in ``order``
``impure``         a pure package imports anything outside the standard library and itself
``unlisted``       a package of a member is neither in ``order`` nor in ``unlayered``
``missing``        a name in ``order`` is no member's package
``cycle``          modules of one package import each other in a ring that ``[layers] accepted_rings`` does not
                   list, or that list names a ring that is not there
``outside``        a member's module imports from ``tools/`` or ``tests/``, which are not part of the product
``relative-escape`` a relative import that climbs out of its top-level package
``no-layers``      the members have packages and ``framework.toml`` has no ``[layers]`` table
``app-import``     a package root (``packages/``) imports an app root's package (``apps/``)
``app-to-app``     an app root imports another app root's package
``experiment-import`` an app or a package imports an experiment's package (``experiments/``)
``undeclared``     a member imports another member's package that its manifest does not depend on (a
                   member named in any extra, ``[project.optional-dependencies]``, is depended on: the
                   import of one an install may leave out is the importer's to guard)
``duplicate``      two members provide a package of the same name
``unreached``      a ``src/`` with Python under ``apps/``, ``packages/`` or ``experiments/`` that no member reaches
``legacy-src``     a root ``src/`` holds a package: the layout before 0.7.0
``legacy-root``    the root manifest builds a project (``[project]``), or a folder at the root holds a package: the flat
                   layout before 0.7.0
``no-authors``     an app or package manifest has no ``[project] authors``, or an entry without a name or an
                   email (an experiment needs none)
``launcher-command`` a launcher's ``uv run`` line names a command no member's manifest installs
                   (``[project.scripts]``, ``[project.gui-scripts]``), or cannot be read for its command
``launcher-pair``  a launcher has no file of the same name for the other platform (``.cmd`` and ``.sh``)
``launcher-mode``  a ``.sh`` in ``launchers/`` that git records as not executable
``unparsable``     a file that cannot be read or parsed, a folder that cannot be listed, or a symlink that loops or
                   leads to a folder the walk does not follow (a check that could not see a file must not pass for
                   one that saw it)

**What counts as an import**: every ``import`` and ``from ... import`` statement anywhere in a file, including one
inside a function, under ``try`` or under ``if TYPE_CHECKING:`` (a layer rule that ignores a late import is not a
rule). A relative import is resolved against the file's own package. The standard library is the running
interpreter's list plus the modules removed in 3.12 and 3.13 (the floor is 3.11), and a member's package that shares a
stdlib name is project code. A ``cycle`` is looked for among the modules of one package: two unlayered packages that
import each other are not reported. A late import (inside a function, under ``try``, under
``if __name__ == "__main__":``) runs, so it closes a ring like any other. An import in the body of
``if TYPE_CHECKING:`` or ``if <name>.TYPE_CHECKING:`` does not run, so it closes none: it is left out of ``cycle``
alone, and every other rule still counts it. The name is trusted, not traced to ``typing``: a module that sets
its own ``TYPE_CHECKING`` has its block left out too. An ``else`` branch, ``if not TYPE_CHECKING:`` and a flag
under another name are ordinary imports.
**Accepted rings.** ``[[layers.accepted_rings]]`` lists rings the project keeps, each as the ``modules`` the
finding names and a ``reason``. A group of modules that depend on each other and equals an entry is not a
finding, whatever imports run among them; an entry that equals no group is one (the ring is gone, or a module
joined or left it), so the list only shrinks. Where something was not read (a module that does not parse, a
package that is there twice, a member's ``src/`` that cannot be read or that the workspace does not reach), no
entry is called gone and the part of an accepted ring that was read is not called a new ring: what the rest
imports was not seen.
**Launchers.** A ``.cmd`` or ``.sh`` in ``launchers/`` with a ``uv run`` line is read for the command it runs,
and for its twin on the other platform; a file with no such line is the repository's own script and is not read
(``_launchers``).
**What it cannot see**: ``importlib.import_module`` and ``__import__`` with a computed name, and a module reached
through a path edit; a project that needs those has left what a static check can hold.

Run standalone (exit code 0 clean, 1 findings, 2 the configuration or the arguments are unusable)::

    uv run python tools/boundaries.py [-v] [--root PATH]

``tests/test_boundaries.py`` runs it on fixtures that break each rule and on the repository's own members.
"""

from __future__ import annotations

import argparse
import ast
import logging as _logging
import os
import re
import stat
import subprocess
import sys
import tomllib
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import framework_config as fc
import framework_sync as fsync
import log_setup

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.boundaries"
__version__ = "0.3.1"
__updated__ = "2026-12-17"
_LOGGER = _logging.getLogger(_MODULE_NAME)

ROOT = Path(__file__).resolve().parent.parent

#: Names a ``src/`` module may not import: the tools and the tests are not part of the product.
NOT_PRODUCT = frozenset({"tools", "tests"})
#: Standard-library modules removed in Python 3.12 and 3.13. The library floor is 3.11, where they still exist, so the
#: answer must not change with the interpreter that runs the check.
_REMOVED_STDLIB = frozenset(
    "aifc asynchat asyncore audioop cgi cgitb chunk crypt distutils imghdr imp lib2to3 mailcap msilib nis nntplib "
    "ossaudiodev pipes smtpd sndhdr spwd sunau telnetlib uu xdrlib".split()
)
_STDLIB = frozenset(sys.stdlib_module_names) | _REMOVED_STDLIB | {"__future__"}
_SKIPPED_DIRS = frozenset({"__pycache__"})
#: Folders at the root that may hold an ``__init__.py`` without being a package left outside the members: the member
#: roots (``apps``, ``packages``, ``experiments``), the framework's own (``tools``, ``tests``, ``scripts``,
#: ``launchers``, ``Docs``; an adopted repository may have a ``tests/__init__.py``), and ``src``, which ``legacy-src``
#: reports.
_FRAMEWORK_DIRS = frozenset(
    {"apps", "packages", "experiments", "tools", "tests", "scripts", "launchers", "docs", "src"}
)  # case-folded: compared with a folder's name case-folded
#: Where a ``legacy-src`` or ``legacy-root`` finding sends the reader.
_MOVE_GUIDE = '(Docs/standards/updating.md, "0.7.0: the repository layout")'


@dataclass(frozen=True)
class Finding:
    """One broken rule: which, where (a path relative to the repository and a 1-based line, 0 for none), and why."""

    rule: str
    path: str
    line: int
    detail: str

    def __str__(self) -> str:
        where = f"{self.path}:{self.line}" if self.line else self.path
        return f"[{self.rule}] {where}: {self.detail}"


@dataclass(frozen=True)
class _Import:
    top: str  # the top-level name imported ("" for a relative import that stays inside the package)
    module: str  # the dotted module it names, resolved ("" when unresolvable)
    line: int
    names: tuple[str, ...] = ()  # what a ``from`` import takes: ``from core import b`` may mean the module core.b
    typing_only: bool = False  # in the body of ``if TYPE_CHECKING:``: it does not run, so it closes no ring


def _unreadable(path: Path, base: Path, error: OSError) -> Finding:
    return Finding(
        "unparsable", path.relative_to(base).as_posix(), 0, f"cannot be read, so it was not checked: {error}"
    )


def _is_environment(folder: Path) -> bool:
    """``node_modules``, or a virtual environment (it holds ``pyvenv.cfg``): installed packages, not the repository's
    code. One that cannot be read is not called one, so the walk enters it and reports what it cannot list."""
    if folder.name == "node_modules":
        return True
    try:
        return fc.path_kind(folder / "pyvenv.cfg") == "file"
    except OSError:
        return False


def _tree(
    top: Path,
    base: Path,
    findings: list[Finding],
    *,
    hidden: bool = True,
    links: bool = True,
    environments: bool = True,
) -> Iterator[tuple[Path, list[str], list[str]]]:
    """``os.walk`` over ``top``, each folder's names sorted and ``_SKIPPED_DIRS`` pruned; hidden folders too unless
    ``hidden``, and ``node_modules`` and virtual environments (a folder holding ``pyvenv.cfg``) unless
    ``environments``. A folder it cannot list, and a link below ``top`` that loops or cannot be read (``os.walk`` lists
    it among the files), is an ``unparsable`` finding: what the walk could not see must not pass. So is a linked folder
    that resolves, which the walk does not enter, unless ``links`` is False: a walk that only looks for folders passes
    those over. A Windows junction is a link here too; ``os.walk`` would otherwise follow it, round a loop if it is one.
    """
    problems: list[OSError] = []
    for dirpath, dirnames, filenames in os.walk(top, onerror=problems.append):
        here = Path(dirpath)
        linked: set[str] = set()
        for name in sorted([*dirnames, *filenames]):
            path = here / name
            if name in _SKIPPED_DIRS or (not hidden and name.startswith(".")):
                continue
            try:
                if not fc.is_link(path):
                    continue
            except OSError as e:  # its kind cannot be read: not entered, and said so
                linked.add(name)
                findings.append(_unreadable(path, base, e))
                continue
            linked.add(name)
            try:
                if fc.path_kind(path) == "dir" and links:
                    findings.append(Finding("unparsable", path.relative_to(base).as_posix(), 0, _NOT_FOLLOWED))
            except OSError as e:  # a loop: there, and nothing can be read through it
                findings.append(_unreadable(path, base, e))
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in _SKIPPED_DIRS
            and d not in linked  # never entered, a junction included
            and (hidden or not d.startswith("."))
            and (environments or not _is_environment(here / d))
        )
        yield here, dirnames, sorted(filenames)
    for error in problems:
        where = (
            Path(error.filename).relative_to(base).as_posix() if error.filename else top.relative_to(base).as_posix()
        )
        findings.append(Finding("unparsable", where, 0, f"cannot be listed, so it was not checked: {error}"))


_NOT_FOLLOWED = "is a symlinked folder, which is not followed"


def _walk(src: Path, findings: list[Finding], base: Path) -> dict[str, list[Path]] | None:
    """``{top-level name: [its .py files]}``: a directory is a package, a ``.py`` file at the top is a module.
    ``None`` when ``src`` itself cannot be listed (a finding says so, and no other rule can be judged)."""
    found: dict[str, list[Path]] = {}
    try:
        entries = sorted(src.iterdir())
    except OSError as e:
        findings.append(Finding("unparsable", src.relative_to(base).as_posix(), 0, f"cannot be listed: {e}"))
        return None
    for entry in entries:
        if entry.name.startswith(".") or entry.name in _SKIPPED_DIRS or entry.name.endswith(".egg-info"):
            _LOGGER.info(f"skipped {entry.relative_to(base).as_posix()}: not a package")
            continue
        try:
            kind = fc.path_kind(entry)
        except OSError as e:
            findings.append(_unreadable(entry, base, e))
            continue
        if kind == "dir":  # a symlinked package is read through its link, as os.walk reads the folder it starts at
            files = [here / f for here, _, names in _tree(entry, base, findings) for f in names if f.endswith(".py")]
            if files:
                found[entry.name] = files
        elif entry.suffix == ".py" and entry.stem != "__init__":
            found[entry.stem] = [entry]
    return found


def _module_name(file: Path, src: Path) -> tuple[str, ...]:
    """The dotted module a file is, as parts: ``src/core/a.py`` is ``("core", "a")``; an ``__init__`` is its package."""
    parts = list(file.relative_to(src).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return tuple(parts)


def _imports(
    tree: ast.AST, module: tuple[str, ...], is_package: bool, rel: str, findings: list[Finding]
) -> list[_Import]:
    """Every import in ``tree``, resolved. ``module`` is the file's dotted name; ``is_package``: an ``__init__``.
    The walk keeps its own queue (no recursion, so a deep tree is no error) and carries whether a node is inside
    the body of an ``if TYPE_CHECKING:`` (``_is_typing_guard``)."""
    found: list[_Import] = []
    package = module if is_package else module[:-1]
    queue: deque[tuple[ast.AST, bool]] = deque([(tree, False)])
    while queue:
        node, typing_only = queue.popleft()
        if isinstance(node, ast.If) and _is_typing_guard(node.test):
            queue.extend((child, True) for child in node.body)
            queue.extend((child, typing_only) for child in node.orelse)  # the else branch is what runs
            continue
        queue.extend((child, typing_only) for child in ast.iter_child_nodes(node))
        if isinstance(node, ast.Import):
            found += [_Import(a.name.split(".")[0], a.name, node.lineno, typing_only=typing_only) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            taken = tuple(a.name for a in node.names)
            if node.level == 0:
                name = node.module or ""
                found.append(_Import(name.split(".")[0], name, node.lineno, taken, typing_only))
                continue
            climb = node.level - 1
            if climb >= len(package):  # climbs out of the top-level package
                findings.append(
                    Finding(
                        "relative-escape", rel, node.lineno, f"{'.' * node.level} climbs out of its top-level package"
                    )
                )
                continue
            base = package[: len(package) - climb]
            named = tuple(node.module.split(".")) if node.module else ()
            found.append(_Import("", ".".join((*base, *named)), node.lineno, taken, typing_only))
    return found


def _is_typing_guard(test: ast.expr) -> bool:
    """``TYPE_CHECKING`` or ``<name>.TYPE_CHECKING`` and nothing else: ``not``, ``and`` and a renamed flag are not
    recognised, so their imports count. The name is not traced to ``typing``: a module that binds
    ``TYPE_CHECKING`` itself and makes it true at run time has a ring this does not see."""
    if isinstance(test, ast.Name):
        return test.id == "TYPE_CHECKING"
    return isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING" and isinstance(test.value, ast.Name)


def _resolve_module(module: str, names: set[str]) -> str:
    """Narrow ``a.b.c`` to the longest prefix that is a module of the scanned packages."""
    parts = module.split(".")
    while parts and ".".join(parts) not in names:
        parts.pop()
    return ".".join(parts)


def _edges(item: _Import, known: set[str]) -> list[str]:
    """The modules an import reaches: ``from core import b`` reaches ``core.b`` when that is a module, else ``core``."""
    submodules = [f"{item.module}.{n}" for n in item.names if f"{item.module}.{n}" in known]
    if submodules and len(submodules) == len(item.names):
        return submodules
    narrowed = _resolve_module(item.module, known)
    return [*submodules, *([narrowed] if narrowed else [])]


def _ring(component: list[str], graph: dict[str, set[str]]) -> list[str]:
    """A real ring through the first module of ``component``: the shortest path back to it along actual imports."""
    start = component[0]
    members = set(component)
    paths = {child: [start, child] for child in sorted(graph[start] & members)}
    queue = list(paths)
    while queue:
        node = queue.pop(0)
        if start in graph[node]:
            return paths[node]
        for child in sorted(graph[node] & members):
            if child not in paths:
                paths[child] = [*paths[node], child]
                queue.append(child)
    return component  # unreachable for a strongly connected component of more than one module


def _cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """The strongly connected components of more than one module (iterative Tarjan, so depth never limits it)."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    result: list[list[str]] = []
    counter = 0
    for start in sorted(graph):
        if start in index:
            continue
        work = [(start, iter(sorted(graph[start])))]
        index[start] = low[start] = counter
        counter += 1
        stack.append(start)
        on_stack.add(start)
        while work:
            node, children = work[-1]
            advanced = False
            for child in children:
                if child not in graph:
                    continue
                if child not in index:
                    index[child] = low[child] = counter
                    counter += 1
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(graph[child]))))
                    advanced = True
                    break
                if child in on_stack:
                    low[node] = min(low[node], index[child])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                component = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == node:
                        break
                if len(component) > 1:
                    result.append(sorted(component))
    return sorted(result)


@dataclass(frozen=True)
class _Owner:
    """The workspace member a package belongs to: its folder, its kind (``app``, ``package`` or ``experiment``, from the
    folder's first part) and the distribution names its manifest depends on, its extras' names included."""

    path: str
    kind: str
    dependencies: tuple[str, ...]
    name: str


_KINDS = {"apps": "app", "packages": "package", "experiments": "experiment"}
#: The folders a member lives under: a ``src/`` with Python below one of them must be reached by a member.
MEMBER_ROOTS = tuple(_KINDS)


def scan(src: Path, layers: fc.LayersConfig | None, base: Path | None = None) -> list[Finding]:
    """Every finding for the packages under ``src`` against ``layers``; paths are relative to ``base`` (``src``'s
    parent). A missing ``src/`` has nothing to hold and no findings."""
    base = base or src.parent
    try:
        kind = fc.path_kind(src)
    except OSError as e:
        return [_unreadable(src, base, e)]
    if kind == "missing":
        return []
    if kind != "dir":
        return [Finding("unparsable", src.relative_to(base).as_posix(), 0, "is not a folder, so it was not checked")]
    return _scan_roots([src], layers, base, None)


def _member_rules(
    top: str, target: str, owners: dict[str, _Owner], by_name: dict[str, _Owner], rel: str, line: int
) -> list[Finding]:
    """The rules between members, for one import of ``target`` by package ``top``."""
    mine, theirs = owners.get(top), owners.get(target)
    if mine is None or theirs is None or mine.path == theirs.path:
        return []
    found = []
    if theirs.kind == "experiment" and mine.kind in ("app", "package"):
        found.append(
            Finding(
                "experiment-import",
                rel,
                line,
                f"'{top}' imports '{target}', an experiment; nothing under apps/ or packages/ depends on one",
            )
        )
    if mine.kind == "package" and theirs.kind == "app":
        found.append(
            Finding("app-import", rel, line, f"'{top}' imports '{target}', an app; a package never imports an app")
        )
    elif mine.kind == "app" and theirs.kind == "app":
        found.append(
            Finding(
                "app-to-app", rel, line, f"'{top}' imports '{target}', another app; move what they share into a package"
            )
        )
    if theirs.name not in mine.dependencies and by_name.get(theirs.name) == theirs:  # by value: one per package
        found.append(
            Finding(
                "undeclared",
                rel,
                line,
                f"'{top}' imports '{target}', a member its manifest does not depend on: "
                f"add it to {mine.path}/pyproject.toml",
            )
        )
    return found


#: The findings that mean some source was not read, so an accepted ring in it cannot be called gone.
_NOT_READ = frozenset({"unparsable", "duplicate"})
#: The same, among the findings ``scan_workspace`` makes before the roots are scanned.
_NOT_REACHED = frozenset({"unreached", "legacy-src"})


def _scan_roots(
    srcs: list[Path],
    layers: fc.LayersConfig | None,
    base: Path,
    owners: dict[str, _Owner] | None,
    unseen: bool = False,
) -> list[Finding]:
    """The rules over the packages of every root in ``srcs``. ``owners`` (package to member) turns on the rules between
    members and words ``missing`` and ``no-layers`` for a workspace. ``unseen``: the caller knows of a root that is
    not among ``srcs`` (it could not be read, or no member reaches it), so no accepted ring is called gone."""
    findings: list[Finding] = []
    packages: dict[str, list[Path]] = {}
    roots: dict[str, Path] = {}  # package -> the src/ it is in
    for src in srcs:
        walked = _walk(src, findings, base)
        if walked is None:  # a root it could not list: no rule can be judged against what it did not see
            return sorted(findings, key=lambda f: (f.path, f.line, f.rule))
        for name, files in walked.items():
            if name in roots:
                findings.append(
                    Finding(
                        "duplicate",
                        f"{src.relative_to(base).as_posix()}/{name}",
                        0,
                        f"'{name}' is also a package of {roots[name].parent.relative_to(base).as_posix()}; "
                        "one install would hide the other",
                    )
                )
                continue
            packages[name] = files
            roots[name] = src
    if layers is None:
        if packages:
            if owners is None:
                where, detail = (
                    srcs[0].relative_to(base).as_posix(),
                    "has packages and framework.toml has no [layers] table",
                )
            else:
                where, detail = "framework.toml", "the workspace's members have packages and there is no [layers] table"
            findings.append(Finding("no-layers", where, 0, detail))
        return sorted(findings, key=lambda f: (f.path, f.line, f.rule))
    order = {name: i for i, name in enumerate(layers.order)}
    for name in sorted(packages):
        if name not in order and name not in layers.unlayered:
            findings.append(
                Finding(
                    "unlisted",
                    f"{roots[name].relative_to(base).as_posix()}/{name}",
                    0,
                    "is in neither layers.order nor layers.unlayered of framework.toml",
                )
            )
    for name in layers.order:
        if name not in packages:
            if owners is None:
                where, detail = srcs[0].relative_to(base).as_posix(), "which is not a package of src/"
            else:
                where, detail = "framework.toml", "which is not a package of any workspace member"
            findings.append(Finding("missing", where, 0, f"layers.order names '{name}', {detail}"))
    by_name = {o.name: o for o in (owners or {}).values()}
    modules: dict[tuple[str, ...], Path] = {}
    for name, files in packages.items():
        for file in files:
            modules[_module_name(file, roots[name])] = file
    known = {".".join(m) for m in modules}
    graph: dict[str, set[str]] = {}
    for module, file in sorted(modules.items()):
        rel = file.relative_to(base).as_posix()
        top = module[0] if module else file.stem
        try:
            tree = ast.parse(file.read_bytes(), filename=rel)
        except (SyntaxError, ValueError, RecursionError, MemoryError, OSError) as e:
            line = getattr(e, "lineno", None) or 0
            findings.append(
                Finding("unparsable", rel, line, f"cannot be read, so it was not checked: {type(e).__name__}: {e}")
            )
            continue
        for item in _imports(tree, module, file.name == "__init__.py", rel, findings):
            target = item.top or (item.module.split(".")[0] if item.module else "")
            if target in NOT_PRODUCT:
                findings.append(
                    Finding("outside", rel, item.line, f"imports '{target}', which is not part of the product")
                )
            if target in order and top in order and order[target] > order[top]:
                findings.append(
                    Finding(
                        "higher-layer",
                        rel,
                        item.line,
                        f"'{top}' imports '{target}', a higher layer (order: {', '.join(layers.order)})",
                    )
                )
            if top in layers.pure and target != top and (target not in _STDLIB or target in packages):
                findings.append(
                    Finding(
                        "impure",
                        rel,
                        item.line,
                        f"pure layer '{top}' imports '{target}', which is not the standard library",
                    )
                )
            if owners is not None:
                findings += _member_rules(top, target, owners, by_name, rel, item.line)
            if target == top and not item.typing_only:
                for edge in _edges(item, known):
                    if edge != ".".join(module):
                        graph.setdefault(".".join(module), set()).add(edge)
        graph.setdefault(".".join(module), set())
    # Could-not-tell is not the same answer as gone: a module that did not parse has no imports to see, the second
    # copy of a package was not read at all, and the caller may know of a root it could not pass.
    blind = unseen or any(f.rule in _NOT_READ for f in findings)
    accepted = {frozenset(ring.modules): ring for ring in layers.accepted_rings}
    matched: set[frozenset[str]] = set()
    for component in _cycles(graph):
        group = frozenset(component)
        if group in accepted:
            matched.add(group)
            _LOGGER.info(f"accepted ring, not a finding: {', '.join(component)} ({accepted[group].reason})")
            continue
        if blind and any(group < entry for entry in accepted):
            _LOGGER.info(f"part of an accepted ring, the rest not read, so not judged: {', '.join(component)}")
            continue
        ring = _ring(component, graph)
        first = modules[tuple(component[0].split("."))].relative_to(base).as_posix()
        more = (
            f" (one ring of {len(component)} modules that depend on each other: {', '.join(component)})"
            if len(ring) < len(component)
            else ""
        )
        findings.append(
            Finding("cycle", first, 0, "modules import each other in a ring: " + " -> ".join([*ring, ring[0]]) + more)
        )
    stale = [ring.modules for ring in layers.accepted_rings if frozenset(ring.modules) not in matched]
    if stale and blind:
        _LOGGER.info(f"{len(stale)} accepted ring(s) not judged: a module or a package could not be read")
    elif stale:
        at = "framework.toml" if owners is not None or not srcs else srcs[0].relative_to(base).as_posix()
        findings += [
            Finding(
                "cycle",
                at,
                0,
                f"layers.accepted_rings lists a ring that is not there now ({', '.join(sorted(ring))}): it is gone "
                "or its modules changed; remove the entry or correct it",
            )
            for ring in stale
        ]
    where = ", ".join(s.relative_to(base).as_posix() for s in srcs)
    _LOGGER.info(f"scanned {len(modules)} module(s) in {len(packages)} package(s) of {where}")
    return sorted(findings, key=lambda f: (f.path, f.line, f.rule, f.detail))


def _legacy_src(root: Path) -> list[Finding]:
    """A root ``src/`` holding a package: the layout before 0.7.0, which no workspace member reaches."""
    src = root / "src"
    try:
        if fc.path_kind(src) != "dir":
            return []
    except OSError as e:
        return [_unreadable(src, root, e)]
    findings: list[Finding] = []
    found = _walk(src, findings, root) or {}
    return findings + [
        Finding(
            "legacy-src",
            f"src/{name}",
            0,
            "a root src/ with packages; 0.7.0 moves them into apps/ and packages/ "
            '(Docs/standards/updating.md, "0.7.0: the repository layout")',
        )
        for name in sorted(found)
    ]


def legacy_root(root: Path) -> list[Finding]:
    """The flat shape before 0.7.0: a root manifest that builds a project, and a package folder at the root.

    The 0.7.0 root is virtual (``layout.md``): its ``pyproject.toml`` has no ``[project]``, in any form, so a
    ``project`` key that is not a table is reported too. A folder at the root holding an ``__init__.py`` file is a
    package that no member reaches, unless it is one of ``_FRAMEWORK_DIRS`` in any case (``Tests`` is ``tests`` on a
    filesystem that ignores case) or hidden. A root, or a folder, that cannot be read is ``unparsable``: a check that
    could not see must not pass. ``init adopt`` reports its layout debt from this function, so its report and the gate
    name the same folders.

    **What it cannot see:** a namespace package (a folder of modules with no ``__init__.py``) and a lone module at the
    root are not reported; under a virtual root, a repository holding only those passes.

    :param root: The repository.
    :return: The findings, unsorted.
    :raises fc.ConfigError: the root manifest is there and cannot be read or parsed.
    """
    findings: list[Finding] = []
    manifest = root / "pyproject.toml"
    try:
        has_manifest = fc.path_kind(manifest) == "file"
    except OSError as e:  # there and unreadable is not "no manifest", which would read as a virtual root
        raise fc.ConfigError("pyproject.toml", f"the root manifest cannot be read: {e}") from e
    if has_manifest:
        try:
            with manifest.open("rb") as handle:
                builds = "project" in tomllib.load(handle)
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
            raise fc.ConfigError("pyproject.toml", f"the root manifest cannot be read: {e}") from e
        _LOGGER.info(f"root manifest: {'builds a project' if builds else 'virtual'}")
        if builds:
            findings.append(
                Finding(
                    "legacy-root",
                    "pyproject.toml",
                    0,
                    "the root manifest builds a project; the 0.7.0 root is virtual (Docs/standards/layout.md): "
                    f"remove [project], moving any package it builds into a member {_MOVE_GUIDE}",
                )
            )
    try:
        entries = sorted(root.iterdir())
    except OSError as e:
        detail = f"the root cannot be listed, so no package at the root was looked for: {e}"
        return [*findings, Finding("unparsable", ".", 0, detail)]
    for entry in entries:
        if entry.name.startswith(".") or entry.name.casefold() in _FRAMEWORK_DIRS:
            _LOGGER.info(f"skipped {entry.name}: the framework's own, or hidden")
            continue
        try:  # stat, not is_dir/is_file, which answer False for a symlink loop and raise nothing
            package = stat.S_ISDIR(entry.stat().st_mode) and stat.S_ISREG((entry / "__init__.py").stat().st_mode)
        except (FileNotFoundError, NotADirectoryError):
            package = False  # a dangling link, or no __init__.py: nothing at the root to report
        except OSError as e:
            findings.append(Finding("unparsable", entry.name, 0, f"cannot be read, so it was not checked: {e}"))
            continue
        if package:
            _LOGGER.info(f"{entry.name}: a package at the root")
            detail = f"a package at the root; 0.7.0 moves it into a member {_MOVE_GUIDE}"
            findings.append(Finding("legacy-root", entry.name, 0, detail))
    return findings


def _unreached(root: Path, members: tuple[fc.Member, ...]) -> list[Finding]:
    """A ``src/`` with Python under ``apps/``, ``packages/`` or ``experiments/`` whose folder is no member."""
    reached = {m.path for m in members}
    findings: list[Finding] = []
    for top in MEMBER_ROOTS:
        try:
            if fc.path_kind(root / top) != "dir":
                continue
        except OSError as e:
            findings.append(_unreadable(root / top, root, e))
            continue
        srcs: list[Path] = []
        with_python: set[Path] = set()
        # hidden folders (an environment) and caches are not code of the repository; a folder it cannot list is a
        # finding, never a src/ silently unseen (rglob would skip it without a word)
        for here, _, names in _tree(root / top, root, findings, hidden=False, links=False, environments=False):
            if here.name == "src":
                srcs.append(here)
            if any(name.endswith(".py") for name in names):
                with_python.add(here)
        for src in sorted(srcs):
            folder = src.parent.relative_to(root).as_posix()
            if folder in reached or any(folder.startswith(f"{member}/src/") for member in reached):
                continue  # a member, or inside a member's own src/: the search for Python below is not needed
            if any(found == src or src in found.parents for found in with_python):
                findings.append(
                    Finding(
                        "unreached",
                        src.relative_to(root).as_posix(),
                        0,
                        f'a src/ no workspace member reaches: add "{folder}" to [tool.uv.workspace] members',
                    )
                )
    return findings


def _no_authors(members: tuple[fc.Member, ...]) -> list[Finding]:
    """An app or package member whose manifest names no authors, or an author without a name or an email. An
    experiment needs none (the owner, 2026-11-06), nor does a member outside ``apps/`` and ``packages/``."""
    findings = []
    for member in members:
        if _KINDS.get(member.path.split("/")[0]) not in ("app", "package"):
            continue
        where = f"{member.path}/pyproject.toml"
        if not member.authors:
            detail = (
                "[project] authors is missing or empty: name the people who wrote this member, each with name and "
                "email (Docs/standards/layout.md)"
            )
            findings.append(Finding("no-authors", where, 0, detail))
        for number, author in enumerate(member.authors, start=1):
            if not author.table:
                findings.append(
                    Finding("no-authors", where, 0, f"[project] authors entry {number} is not a table (name and email)")
                )
                continue
            missing = [field for field, value in (("name", author.name), ("email", author.email)) if value is None]
            if missing:
                detail = f"[project] authors entry {number} has no {' or '.join(missing)}"
                findings.append(Finding("no-authors", where, 0, detail))
    return findings


# -------------------------------------------------------------------------
# launchers/
LAUNCHERS_DIR = "launchers"
#: A launcher is a line or a few; a file larger than this is not read as one, and says so.
LAUNCHER_MAX_BYTES = 64 * 1024
GIT_TIMEOUT = 30
#: The program a launcher runs: ``uv`` or ``uvw`` (the Windows executable with no console), with or without a folder
#: before it and ``.exe`` after it.
_UV_NAMES = frozenset({"uv", "uvw"})
#: A line that is only a comment, in either shell.
_LAUNCHER_COMMENT_RE = re.compile(r"[ \t]*(?:#|::|@?rem(?:[ \t.]|$))", re.IGNORECASE)
#: A word before ``uv`` that makes the rest of its command text to print, not a command to run.
_PRINTERS = ("echo", "printf")
#: The options of ``uv`` and ``uv run`` this reads past (uv 0.13). Each of ``_UV_VALUE_OPTIONS`` takes the next word
#: as its value (or ``--option=value``); each of ``_UV_FLAGS`` takes none. Any other option stops the reading, and the
#: line is a finding that says so, because the word after an option this does not know may be its value and not the
#: command. ``--module``, ``--script`` and ``--gui-script`` are left out on purpose: after them the word is not a
#: command a member installs.
_UV_VALUE_OPTIONS = frozenset(
    {
        "--project", "--directory", "--package", "--extra", "--group", "--python", "-p", "--no-extra", "--no-group",
        "--only-group", "--env-file", "--with", "-w", "--config-file", "--cache-dir", "--color",
    }
)  # fmt: skip
_UV_FLAGS = frozenset(
    {
        "--all-extras", "--no-dev", "--only-dev", "--no-default-groups", "--all-groups", "--no-editable", "--exact",
        "--no-env-file", "--isolated", "--active", "--no-sync", "--locked", "--frozen", "--all-packages", "--no-cache",
        "-n", "--refresh", "--managed-python", "--no-managed-python", "--no-python-downloads", "-q", "--quiet", "-v",
        "--verbose", "--offline", "--no-progress", "--no-config",
    }
)  # fmt: skip
_LAUNCHER_FORM = "`uv run --project <folder> <name>` (Docs/standards/layout.md, Launchers)"

GitRunner = Callable[..., "subprocess.CompletedProcess[str]"]


#: What quotes a word: both in a ``.sh``; in a ``.cmd`` only the double quote (an apostrophe is a character).
_SH_QUOTES = "\"'"
_CMD_QUOTES = '"'


def _scan(text: str, split_commands: bool, quotes: str) -> tuple[list[str], bool]:
    """``text`` cut into pieces outside quotes (those of ``quotes``) and outside ``$(...)``, and whether a quote
    was still open at its end.

    With ``split_commands`` the pieces are the commands of the line: it is cut at ``;``, ``&``, ``|``, ``(``, ``)``,
    ``<`` and ``>``, and ends at a ``#`` that starts a word (a comment). Without, the pieces are the words of one
    command, cut at spaces and tabs, each without the quotes around it: ``--project "$(dirname "$0")/.." name "$@"``
    is four words. Enough for the one line a launcher is; it is not a shell."""
    pieces: list[str] = []
    piece, quote, depth, seen = "", "", 0, False
    index = 0
    while index < len(text):
        char = text[index]
        if text.startswith("$(", index):
            depth += 1
            piece += "$("
            index += 2
            seen = True
            continue
        if char == ")" and depth:
            depth -= 1
        elif depth:
            pass
        elif char in quotes and quote in ("", char):
            quote = "" if quote else char
            seen = True
            index += 1
            if split_commands:
                piece += char
            continue
        elif not quote and split_commands and char == "#" and (not piece or piece[-1] in " \t"):
            break
        elif not quote and char in (";&|()<>" if split_commands else " \t"):
            if seen:
                pieces.append(piece)
            piece, seen = "", False
            index += 1
            continue
        piece += char
        seen = True
        index += 1
    if seen:
        pieces.append(piece)
    return pieces, bool(quote)


def _scan_line(text: str, split_commands: bool, quotes: str = _SH_QUOTES) -> list[str]:
    """The pieces of ``_scan`` alone."""
    return _scan(text, split_commands, quotes)[0]


def _words(text: str, quotes: str = _SH_QUOTES) -> list[str]:
    """The words of one command (``_scan``)."""
    return _scan_line(text, split_commands=False, quotes=quotes)


def _is_uv(word: str) -> bool:
    """``uv`` or ``uvw``, with or without a folder and ``.exe``, and with or without the ``@`` that keeps a
    ``.cmd`` from echoing the command."""
    name = word.lstrip("@").replace("\\", "/").rsplit("/", 1)[-1].casefold()
    return name.removesuffix(".exe") in _UV_NAMES


def _past_options(words: list[str], index: int) -> int | None:
    """The index of the first word at or after ``index`` that is not an option this knows or an option's value;
    ``None`` when an option it does not know is met first."""
    while index < len(words):
        word = words[index]
        if word in _UV_VALUE_OPTIONS:
            index += 2
        elif word in _UV_FLAGS or (word.startswith("-") and "=" in word and word.split("=", 1)[0] in _UV_VALUE_OPTIONS):
            index += 1
        elif word.startswith("-") and word != "--":
            return None
        else:
            break
    return index


def _command(words: list[str]) -> str | None:
    """The command among the words after ``run``: the first that is not an option or an option's value, or the word
    after ``--``. ``None`` when it cannot be told: an option this does not know, no word at all, or a word made of a
    variable (``%1``, ``$TOOL``)."""
    index = _past_options(words, 0)
    if index is not None and index < len(words) and words[index] == "--":
        index += 1
    if index is None or index >= len(words):
        return None
    word = words[index]
    return None if not word or word.startswith("-") or any(char in word for char in "%$`") else word


def launcher_command(rest: str) -> str | None:
    """The command a ``uv run`` line runs, from the text after ``run`` (``_command``)."""
    return _command(_words(rest))


#: A command that is not ``uv run`` at all: not read, and not a finding.
_NOT_UV_RUN = "\0"


def _uv_run(words: list[str]) -> str | None:
    """What one command runs through ``uv run``: the command's name, ``None`` when it is a ``uv run`` whose command
    cannot be told, ``_NOT_UV_RUN`` when it is something else (no ``uv``, a ``uv`` printed by ``echo``, ``uv sync``,
    ``uv tool run``). The options between ``uv`` and ``run`` are read past like those after it."""
    at = next((index for index, word in enumerate(words) if _is_uv(word)), None)
    if at is None or any(word.lstrip("@").casefold().startswith(_PRINTERS) for word in words[:at]):
        return _NOT_UV_RUN
    index = _past_options(words, at + 1)
    if index is None:  # an option it does not know: a `run` after it is a line it could not read
        return None if any(word.casefold() == "run" for word in words[at + 1 :]) else _NOT_UV_RUN
    if index >= len(words) or words[index].casefold() != "run":
        return _NOT_UV_RUN
    return _command(words[index + 1 :])


#: A comment of a ``.sh``: it ends with its line, whatever the line's last character.
_SH_COMMENT_RE = re.compile(r"[ \t]*#")


def launcher_lines(text: str, *, cmd: bool = False) -> list[tuple[int, str | None]]:
    """Each ``uv run`` command of a launcher's text as its 1-based line number and the command it runs (``None``: it
    cannot be told). A file with none is not a launcher in the standard form, and is not read further.

    A line is what a shell reads as one: it ends at a line feed (a form feed or a Unicode separator ends nothing),
    and a line that ends in its shell's character (``\\`` in a ``.sh``, ``^`` in a ``.cmd``) goes on in the next
    with nothing put between (a word may go on too), under the number of its first; a ``#`` comment does not go
    on. A line may hold several commands (``uv sync && uv run x``, ``if exist f (uv run x) else (uv run y)``), and
    each is read. A here-document's body is read as commands too: the reader is not a shell.

    ``cmd``: the text is a ``.cmd``'s, where an apostrophe quotes nothing and a quote left open ends with its
    line. In a ``.sh`` a quote left open reads on past the line, so a ``uv run`` in such a line cannot be told.
    """
    quotes = _CMD_QUOTES if cmd else _SH_QUOTES
    go_on = "^" if cmd else "\\"  # each shell's own: a .sh's ^ and a .cmd's \ are text (#464)
    found: list[tuple[int, str | None]] = []
    lines = [line.rstrip("\r") for line in text.removeprefix("﻿").split("\n")]
    index = 0
    while index < len(lines):
        number, line = index + 1, lines[index]
        # at the end of the file it goes on into nothing
        while line.endswith(go_on) and not _SH_COMMENT_RE.match(line):
            index += 1
            line = line[:-1] + (lines[index] if index < len(lines) else "")
        index += 1
        if _LAUNCHER_COMMENT_RE.match(line):
            continue
        commands, left_open = _scan(line, True, quotes)
        for command in commands:
            ran = _uv_run(_words(command, quotes))
            if ran != _NOT_UV_RUN:
                found.append((number, None if left_open and not cmd else ran))
    return found


def _recorded_modes(root: Path, run: GitRunner) -> dict[str, str] | str | None:
    """The mode git records for each file under ``launchers/``, by its path as git records it (the folder is
    found by the disk's rules, which on Windows and macOS ignore case, so git is asked the same way, and
    ``_mode_of`` folds the case only to find a path the disk spells another way). ``None`` where
    ``root`` has no ``.git`` (a tree before its first ``git init``, a test's fixture, or a folder inside a larger
    checkout), so nothing is asked and a parent repository is never read by mistake. A string is why git could not
    be asked: "could not tell" is its own answer and never an empty mapping (project ledger P-45).

    The answer is pinned by the arguments and not left to a person's settings: ``-z`` gives each path whole and
    unquoted, the output is decoded as UTF-8 with replacement (project ledger P-47), and the variables that aim git
    at another repository (``GIT_DIR`` and the rest, set inside a hook or a ``git rebase --exec``) are not passed on.
    An answer that does not end in the NUL that closes its last record was cut short, and is not read.
    """
    try:
        if fc.path_kind(root / ".git") == "missing":
            _LOGGER.info(f"no .git in {root}: the recorded mode of each .sh was not asked")
            return None
    except OSError as e:
        return f"{type(e).__name__}: {e}"
    argv = ["git", "ls-files", "--stage", "-z", "--", f":(icase){LAUNCHERS_DIR}"]
    env = {key: value for key, value in os.environ.items() if key not in fsync.GIT_LOCATION_KEYS}
    try:
        done = run(
            argv, cwd=root, env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=GIT_TIMEOUT
        )
    except (OSError, subprocess.SubprocessError) as e:
        return f"{type(e).__name__}: {e}"
    if done.returncode != 0:
        return f"git exited {done.returncode}: {(done.stderr or '').strip()[:200]}"
    answer = done.stdout or ""
    if answer and not answer.endswith("\0"):
        return f"an answer of git's that was cut short: {answer[-80:]!r}"
    modes: dict[str, str] = {}
    for record in answer.split("\0"):
        head, tab, path = record.partition("\t")
        fields = head.split()
        if not record:
            continue
        if not tab or len(fields) != 3:
            return f"an answer of git's that is not `<mode> <object> <stage>` and a path: {record[:80]!r}"
        modes[path] = fields[0]
    _LOGGER.info(f"asked git for the recorded modes under {LAUNCHERS_DIR}/: {len(modes)} path(s)")
    return modes


def _launcher_text(path: Path, rel: str, root: Path, findings: list[Finding]) -> str | None:
    """The text of one file of ``launchers/``, or ``None`` with a finding where it could not be read as a launcher: a
    link to nothing, something that is not a file, a file over the size limit, a file that cannot be opened. ``None``
    with no finding for a folder, which is not read."""
    try:
        kind = fc.path_kind(path)
        if kind == "dir":
            return None
        if kind != "file":
            detail = "is a link to nothing" if kind == "missing" else "is not a file"
            findings.append(Finding("unparsable", rel, 0, f"{detail}, so it was not checked"))
            return None
        if path.stat().st_size > LAUNCHER_MAX_BYTES:
            detail = f"is larger than {LAUNCHER_MAX_BYTES} bytes, so it was not read as a launcher"
            findings.append(Finding("unparsable", rel, 0, detail))
            return None
        return path.read_bytes().decode("utf-8", errors="replace")
    except OSError as e:
        findings.append(_unreadable(path, root, e))
        return None


def _mode_of(modes: dict[str, str], rel: str) -> str | None:
    """The mode recorded for ``rel``: its own record when git has one, else the one record whose path differs from it
    only in case (the disk found it by its own rules), else ``None``. Two records that differ only in case are two
    files on a disk that keeps case, and neither decides the other (#464)."""
    if rel in modes:
        return modes[rel]
    folded = [mode for path, mode in modes.items() if path.casefold() == rel.casefold()]
    return folded[0] if len(folded) == 1 else None


def _launcher_modes(root: Path, shells: list[str], run: GitRunner) -> list[Finding]:
    """``launcher-mode`` for each of ``shells`` (paths of the ``.sh`` files): what git records, not what the disk
    says, because the bit that matters is the one a clone gets."""
    modes = _recorded_modes(root, run) if shells else None
    if isinstance(modes, str):
        detail = f"could not ask git which mode each .sh is recorded with, so none was checked: {modes}"
        return [Finding("launcher-mode", LAUNCHERS_DIR, 0, detail)]
    findings: list[Finding] = []
    for rel in shells if modes is not None else []:
        mode = _mode_of(modes, rel)
        if mode is None:
            _LOGGER.info(f"{rel}: git does not track it, so no mode is recorded to check")
        elif mode not in ("100755", "120000"):  # a link has no bit
            detail = (
                f"is recorded as {mode}, not executable, so it fails with 'Permission denied' on Linux and "
                f"macOS: git add --chmod=+x {rel}"
            )
            findings.append(Finding("launcher-mode", rel, 0, detail))
    return findings


def _is_file(path: Path) -> bool:
    """Whether ``path`` is a file, or a link to one, read with ``stat()``; one that cannot be read is not passed over
    as one: ``_launcher_text`` names it."""
    try:
        return fc.path_kind(path) == "file"
    except OSError:
        return True


def _launchers(root: Path, members: tuple[fc.Member, ...], run: GitRunner) -> list[Finding]:
    """The rules of ``launchers/`` (Docs/standards/layout.md, *Launchers*).

    A ``.cmd`` or ``.sh`` directly in the folder (the suffix in any case) with a ``uv run`` line is a launcher in
    the standard form. Each such line names a command some member's manifest installs (``launcher-command``; a line
    whose command cannot be told is the same finding, because a check that could not read a line must not pass it),
    and the file has its twin for the other platform (``launcher-pair``; the twin is looked for by name, and what it
    holds is its own file's affair). Every ``.sh`` there, standard or not, is recorded by git as executable
    (``launcher-mode``), where the tree is a checkout.

    **Not read:** a file with no ``uv run`` line (a repository's own script: what it runs is its own affair), any
    other suffix, and anything in a subfolder. Whether a command has a launcher is not asked: not every command wants
    one.
    """
    folder = root / LAUNCHERS_DIR
    findings: list[Finding] = []
    try:
        if fc.path_kind(folder) != "dir":
            return []
        names = sorted(entry.name for entry in folder.iterdir())
    except OSError as e:
        return [_unreadable(folder, root, e)]
    installed = {script for member in members for script in member.scripts}
    folded = {name.casefold() for name in names if _is_file(folder / name)}  # a folder is no twin (#464)
    scripts = [name for name in names if name.casefold().endswith((".cmd", ".sh"))]
    for name in scripts:
        rel = f"{LAUNCHERS_DIR}/{name}"
        text = _launcher_text(folder / name, rel, root, findings)
        if text is None:
            continue
        lines = launcher_lines(text, cmd=name.casefold().endswith(".cmd"))
        if not lines:
            _LOGGER.info(f"{rel}: no uv run line, so it is the repository's own script and was not read")
            continue
        _LOGGER.info(f"{rel}: a launcher, {len(lines)} uv run line(s)")
        for number, command in lines:
            if command is None:
                detail = f"cannot tell which command this line runs; a launcher is {_LAUNCHER_FORM}"
                findings.append(Finding("launcher-command", rel, number, detail))
            elif command not in installed:
                have = ", ".join(sorted(installed)) or "none"
                detail = (
                    f"runs `{command}`, which no workspace member installs ([project.scripts] or "
                    f"[project.gui-scripts]; installed: {have}); remove the launcher, name a command that exists, or "
                    "move a script that is not a launcher out of launchers/"
                )
                findings.append(Finding("launcher-command", rel, number, detail))
        stem, _, suffix = name.rpartition(".")
        twin = f"{stem}.{'sh' if suffix.casefold() == 'cmd' else 'cmd'}"
        if twin.casefold() not in folded:
            detail = f"has no {twin} beside it: a launcher is a pair, one file for each platform"
            findings.append(Finding("launcher-pair", rel, 0, detail))
    shells = [f"{LAUNCHERS_DIR}/{name}" for name in scripts if name.casefold().endswith(".sh")]
    return findings + _launcher_modes(root, shells, run)


def scan_workspace(root: Path, layers: fc.LayersConfig | None, run: GitRunner = subprocess.run) -> list[Finding]:
    """Every finding for the repository at ``root``: a leftover root ``src/``, a root manifest that builds a project or
    a package at the root (the flat shape), a member ``src/`` the workspace does not reach, an app or package manifest
    without its authors, the launchers (``run`` asks git for their recorded modes), and the rules over the ``src/``
    of every workspace member, within packages and between members."""
    members = fc.workspace_members(root)
    owners = {
        package: _Owner(m.path, _KINDS.get(m.path.split("/")[0], "other"), m.dependencies + m.extras, m.name)
        for m in members
        for package in m.packages
    }
    findings = _legacy_src(root) + legacy_root(root) + _unreached(root, members) + _no_authors(members)
    # a src/ nobody reaches, and a folder the search for one could not look into: a ring may be in either.
    # Asked before the launchers are read, which hold no module.
    unseen = any(f.rule in _NOT_REACHED | _NOT_READ for f in findings)
    findings += _launchers(root, members, run)
    srcs = []
    for member in members:
        src = root / member.path / "src"
        try:
            if fc.path_kind(src) == "dir":
                srcs.append(src)
        except OSError as e:
            findings.append(_unreadable(src, root, e))
            unseen = True
    # No members is a repository not yet moved (legacy-src or legacy-root says so); members with no src/ still answer.
    if members:
        findings += _scan_roots(srcs, layers, root, owners, unseen)
    # two walks can meet the same unreadable path (a loop inside a member's src/): it is one finding
    return sorted(set(findings), key=lambda f: (f.path, f.line, f.rule, f.detail))


def main(argv: list[str] | None = None) -> int:
    """Check the workspace's members against the repository's ``[layers]``; returns 0 clean, 1 findings, 2 unusable."""
    for stream in (sys.stdout, sys.stderr):  # a finding naming a non-ASCII file must not crash the report
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=ROOT, help="the repository (default: this one)")
    parser.add_argument("-v", "--verbose", action="store_true", help="log what was scanned to standard error")
    args = parser.parse_args(argv)
    log_setup.configure(args.verbose)
    root = args.root.resolve()
    if not root.is_dir():
        print(f"boundaries: cannot run: {root} is not a directory", file=sys.stderr)
        return 2
    try:
        config = fc.load_framework(root / "framework.toml")
    except fc.ConfigError as e:
        print(f"boundaries: cannot run: {e}", file=sys.stderr)
        return 2
    try:
        found = scan_workspace(root, config.layers)
        members = fc.workspace_members(root)
    except fc.ConfigError as e:
        print(f"boundaries: cannot run: {e}", file=sys.stderr)
        return 2
    for finding in found:
        print(finding)
    if found:
        print(f"boundaries: {len(found)} finding(s)")
        return 1
    print("boundaries: clean" if members else "boundaries: no workspace members, nothing to check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
