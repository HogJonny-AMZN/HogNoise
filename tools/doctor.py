"""
Framework: make doctor: is this machine ready to work in the repository, one PASS, WARN or FAIL line per thing it needs.
Package: tools/doctor

It asks, in order: git and its version; ``uv`` at the template's floor (``[tool.uv] required-version`` in
``pyproject.toml``); the forge's command line (``gh``) signed in to the host of the ``origin`` remote; the git hooks
installed (``tools/install_hooks.py``'s status); the command line of each harness ``framework.toml`` enables; and each
module's own checks, which a module (a template module, or an installed layer) declares as data in ``framework.toml``:

.. code-block:: toml

    [[doctor_check]]
    name = "agent folders"                   # the line's name, after the module's: "ai-studio: agent folders"
    module = "ai-studio"                     # a template module: run while it is on; any other name: while declared
    command = ["python", "framework/doctor.py"]   # run in the repository's root, no shell; exit 0 passes
    level = "warn"                           # optional: what a failure is, "fail" (the default) or "warn"

``framework_config`` only lets the table through; this module validates it, and a refusal is one FAIL line naming
the field (``framework_config.ConfigError``), never a traceback, so the machine's lines still print.

What each outcome means, and why:

- **FAIL** is what stops work: git missing; ``uv`` missing or below the floor (it refuses the project); the hooks not
  installed in a checkout (a hook nobody installed enforces nothing); a module's check that fails; a ``framework.toml``
  that cannot be read.
- **WARN** is what work can go on without: the forge's CLI missing or not signed in (a pull request can be opened by
  hand, and the ``review-and-pr`` skill says how); no ``origin`` remote, or one on a disk; a harness's command line not
  on the path (it may run in an editor); a version or a floor that cannot be read; not a git checkout.

It changes nothing itself. **It runs the repository's declared commands:** each ``[[doctor_check]]`` ``command`` is
run as written, so whatever a clone's ``framework.toml`` declares runs on the machine. Run it only in a clone you
trust, as you would its tests. Every command goes through a probe the tests replace, so no test depends on the
machine's tools. Run standalone (exit code 0 no FAIL, 1 a FAIL)::

    uv run python tools/doctor.py [-v] [--root PATH]
"""

from __future__ import annotations

import argparse
import logging as _logging
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

import framework_config as fc
import install_hooks
import log_setup
import process_tree as pt
import ticket_schema

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.doctor"
__version__ = "0.1.2"
__updated__ = "2026-12-12"
_LOGGER = _logging.getLogger(_MODULE_NAME)

ROOT = Path(__file__).resolve().parent.parent

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
LEVELS = (PASS, WARN, FAIL)
#: The ``framework.toml`` table this module owns; ``framework_config`` accepts it and leaves it here.
TABLE = "doctor_check"
CHECK_KEYS = ("name", "module", "command", "level")
CHECK_REQUIRED = ("name", "module", "command")
CHECK_LEVELS = {"fail": FAIL, "warn": WARN}
#: Each harness's command line, by its key (``framework_config``, which ``init`` reads it from too).
HARNESS_CLIS = fc.HARNESS_CLIS
#: Seconds a probe may take: a hung command is a line, not a hung doctor.
TIMEOUT = 30

_VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_FLOOR_RE = re.compile(r">=\s*(\d+\.\d+\.\d+)")
_SCP_RE = re.compile(r"^[A-Za-z0-9._-]+@([A-Za-z0-9.-]+):")  # user@host:owner/repo
_URL_RE = re.compile(r"^(?:https?|ssh|git)://(?:[^@/]+@)?([A-Za-z0-9.-]+)(?::\d+)?/")
_SLUG_RE = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")


@dataclass(frozen=True)
class Answer:
    """What a command said: its exit code and its output (standard output, then standard error), stripped."""

    code: int
    out: str


#: Runs a command in a folder; returns None when it cannot be started (it is not installed).
Probe = Callable[[list[str], Path], "Answer | None"]


@dataclass(frozen=True)
class Line:
    """One line of the report: its level, what it is about, and what was found or what to do."""

    level: str
    name: str
    detail: str

    def __str__(self) -> str:
        return f"{self.level}  {self.name}: {self.detail}"


@dataclass(frozen=True)
class ModuleCheck:
    """A check a module declares: its name, its module, the command to run and what its failure counts as."""

    name: str
    module: str
    command: tuple[str, ...]
    level: str = FAIL


def run(argv: list[str], cwd: Path) -> Answer | None:
    """Run a command to completion and capture what it said; None when it cannot be started.

    It reads no input, and ``TIMEOUT`` holds for the whole tree: a command still running then is ended with every
    process it started (``process_tree``), so a child left holding the output pipes cannot keep the caller waiting.
    """
    try:
        process = pt.start(
            argv,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
        )
    except (OSError, ValueError) as e:  # ValueError: an argument the system cannot pass, such as a NUL in it
        _LOGGER.info(f"could not start {argv[0]!r}: {e}")
        return None
    try:
        out, said = process.communicate(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        pt.end(process)
        return Answer(124, f"timed out after {TIMEOUT}s")
    except BaseException:
        pt.end(process)
        raise
    return Answer(process.returncode, "\n".join(part.strip() for part in (out, said) if part.strip()))


def _last(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else "(no output)"


def _version(text: str) -> tuple[int, int, int] | None:
    found = _VERSION_RE.search(text)
    return (int(found[1]), int(found[2]), int(found[3])) if found else None


def _dotted(version: tuple[int, int, int]) -> str:
    return ".".join(str(part) for part in version)


# -------------------------------------------------------------------------
# the machine's lines
def check_git(probe: Probe, root: Path) -> Line:
    """git on the path, and its version."""
    answer = probe(["git", "--version"], root)
    if answer is None:
        return Line(FAIL, "git", "not on the path: install git; the hooks and every check that reads history need it")
    if answer.code != 0:
        return Line(FAIL, "git", f"git --version exited {answer.code}: {_last(answer.out)}")
    version = _version(answer.out)
    return (
        Line(PASS, "git", f"git {_dotted(version)}") if version else Line(WARN, "git", f"version unread: {answer.out}")
    )


def uv_floor(root: Path) -> tuple[int, int, int] | str:
    """The ``uv`` floor ``pyproject.toml`` names (``[tool.uv] required-version = ">=X.Y.Z"``), or why there is none."""
    try:
        data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        return f"pyproject.toml cannot be read ({type(e).__name__})"
    spec = data.get("tool", {}).get("uv", {}).get("required-version")
    found = _FLOOR_RE.fullmatch(spec.strip()) if isinstance(spec, str) else None
    if not found:
        return f"pyproject.toml names no floor this reads ([tool.uv] required-version = {spec!r})"
    version = _version(found[1])
    assert version is not None
    return version


def check_uv(probe: Probe, root: Path) -> Line:
    """``uv`` on the path, at or above the floor the repository names."""
    answer = probe(["uv", "--version"], root)
    if answer is None:
        return Line(FAIL, "uv", "not on the path: install uv; every command here is uv run ...")
    if answer.code != 0:
        return Line(FAIL, "uv", f"uv --version exited {answer.code}: {_last(answer.out)}")
    version = _version(answer.out)
    if version is None:
        return Line(WARN, "uv", f"version unread: {answer.out}")
    floor = uv_floor(root)
    if isinstance(floor, str):
        return Line(WARN, "uv", f"uv {_dotted(version)}, and {floor}")
    if version < floor:
        below = f"uv {_dotted(version)} is below the floor {_dotted(floor)}, which refuses the project"
        return Line(FAIL, "uv", f"{below}: uv self update")
    return Line(PASS, "uv", f"uv {_dotted(version)}, at or above the floor {_dotted(floor)}")


def remote_host(url: str) -> str | None:
    """The host of a remote's URL (``https://host/...``, ``ssh://user@host:port/...``, ``user@host:path``), or None for
    one on a disk (a path, a drive letter, ``file://``)."""
    url = url.strip()
    for pattern in (_URL_RE, _SCP_RE):
        found = pattern.match(url)
        if found and "." in found[1]:
            return found[1].lower()
    return None


def check_forge(probe: Probe, root: Path) -> Line:
    """The forge's CLI (``gh``), signed in to the host of the ``origin`` remote."""
    remote = probe(["git", "remote", "get-url", "origin"], root)
    if remote is None or remote.code != 0:
        return Line(WARN, "forge", "no remote named origin, so no host to be signed in to (git remote add origin ...)")
    host = remote_host(remote.out)
    if host is None:
        return Line(WARN, "forge", f"origin is not on a forge ({remote.out}), so no host to be signed in to")
    status = probe(["gh", "auth", "status", "--hostname", host], root)
    if status is None:
        advice = "without it, the review-and-pr skill says what to do"
        return Line(WARN, "forge", f"gh is not on the path: install it to open pull requests on {host}; {advice}")
    if status.code != 0:
        return Line(WARN, "forge", f"gh is not signed in to {host}: gh auth login --hostname {host}")
    return Line(PASS, "forge", f"gh signed in to {host}")


def check_hooks(root: Path, hooks_status: Callable[[Path], str]) -> Line:
    """The git hooks installed in this clone (``make hooks``)."""
    try:
        state = hooks_status(root)
    except install_hooks.HooksError as e:
        return Line(FAIL, "hooks", f"cannot tell: {e}")
    if state == "installed":
        return Line(PASS, "hooks", f"installed ({', '.join(install_hooks.HOOKS)})")
    if state == "not-git":
        return Line(WARN, "hooks", "not a git checkout, so no hooks to install")
    why = install_hooks.reason(state, root)  # a state make hooks does not fix says what does (#519)
    if why:
        return Line(FAIL, "hooks", f"{state}: {why}")
    return Line(FAIL, "hooks", f"{state}: run make hooks (uv run python tools/install_hooks.py)")


def check_harnesses(config: fc.FrameworkConfig, probe: Probe, root: Path) -> list[Line]:
    """One line per enabled harness: its command line on the path, with its version."""
    lines = []
    for key in config.harnesses:
        cli = HARNESS_CLIS[key]
        answer = probe([cli, "--version"], root)
        if answer is None or answer.code != 0:
            why = "not on the path" if answer is None else f"{cli} --version exited {answer.code}"
            lines.append(
                Line(WARN, f"harness {key}", f"{cli}: {why} (enabled in framework.toml; an editor may run it)")
            )
        else:
            lines.append(Line(PASS, f"harness {key}", f"{cli} {_last(answer.out)}"))
    return lines


# -------------------------------------------------------------------------
# each module's own checks
def parse_module_checks(data: Mapping[str, Any]) -> tuple[ModuleCheck, ...]:
    """The ``[[doctor_check]]`` tables of a decoded ``framework.toml``, in the order written.

    :raises fc.ConfigError: naming the field: not a list of tables, an unknown or missing key, a name or module that is
        not one line of text, a module that is not a module's name, a command that is not a non-empty list of strings,
        a level that is not ``fail`` or ``warn``, or one name twice in one module.
    """
    value = data.get(TABLE, [])
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise fc.ConfigError(TABLE, "must be a list of tables, each written under [[doctor_check]]")
    seen: set[tuple[str, str]] = set()
    checks: list[ModuleCheck] = []
    for index, item in enumerate(value):
        field = f"{TABLE}[{index}]"
        unknown = sorted(set(item) - set(CHECK_KEYS))
        missing = [key for key in CHECK_REQUIRED if key not in item]
        if unknown or missing:
            raise fc.ConfigError(field, f"unknown keys {unknown}, missing keys {missing}; allowed: {list(CHECK_KEYS)}")
        name, module = item["name"], item["module"]
        if not isinstance(name, str) or not name.strip() or "\n" in name:
            raise fc.ConfigError(f"{field}.name", "must be one line of text")
        if not isinstance(module, str) or not _SLUG_RE.fullmatch(module):
            raise fc.ConfigError(f"{field}.module", "must be a module's name, lower-case words joined by hyphens")
        command = item["command"]
        if not isinstance(command, list) or not command or not all(isinstance(a, str) and a for a in command):
            raise fc.ConfigError(
                f"{field}.command", "must be a non-empty list of strings: the program, then its arguments"
            )
        level = item.get("level", "fail")
        if level not in CHECK_LEVELS:
            raise fc.ConfigError(f"{field}.level", f"must be one of {list(CHECK_LEVELS)}")
        if (module, name.lower()) in seen:
            raise fc.ConfigError(f"{field}.name", f"'{name}' is declared twice for {module}")
        seen.add((module, name.lower()))
        checks.append(ModuleCheck(name, module, tuple(command), CHECK_LEVELS[level]))
    return tuple(checks)


def check_module(check: ModuleCheck, probe: Probe, root: Path) -> Line:
    """Run one declared check in the repository's root: exit 0 passes, anything else is its level."""
    name = f"{check.module}: {check.name}"
    answer = probe(list(check.command), root)
    if answer is None:
        return Line(check.level, name, f"could not start {check.command[0]}")
    if answer.code != 0:
        return Line(check.level, name, f"exit {answer.code}: {_last(answer.out)}")
    return Line(PASS, name, _last(answer.out))


# -------------------------------------------------------------------------
# the report
def diagnose(root: Path, probe: Probe = run, hooks_status: Callable[[Path], str] = install_hooks.status) -> list[Line]:
    """Every line of the report, in order. Never raises for what it finds: a problem is a line."""
    lines = [check_git(probe, root), check_uv(probe, root), check_forge(probe, root), check_hooks(root, hooks_status)]
    path = root / "framework.toml"
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        config = fc.parse_framework(data)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, fc.ConfigError) as e:
        return [*lines, Line(FAIL, "framework.toml", f"cannot be read, so the harnesses and modules are unknown: {e}")]
    lines += check_harnesses(config, probe, root)
    try:
        checks = parse_module_checks(data)
    except fc.ConfigError as e:
        return [*lines, Line(FAIL, "module checks", f"framework.toml: {e}")]
    for check in checks:
        if ticket_schema.applies(check.module, config.modules):
            lines.append(check_module(check, probe, root))
        else:
            state = "retired" if check.module in fc.RETIRED_MODULES else config.modules[check.module]
            _LOGGER.info(f"skipped {check.module}: {check.name}: the module is {state}")
    return lines


def main(
    argv: list[str] | None = None,
    probe: Probe = run,
    hooks_status: Callable[[Path], str] = install_hooks.status,
    out: TextIO | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=ROOT, help="the repository (default: this one)")
    parser.add_argument("-v", "--verbose", action="store_true", help="log what was asked to standard error")
    args = parser.parse_args(argv)
    log_setup.configure(args.verbose)
    stream = sys.stdout if out is None else out
    lines = diagnose(args.root.resolve(), probe, hooks_status)
    for line in lines:
        print(line, file=stream)
    counts = {level: sum(1 for line in lines if line.level == level) for level in LEVELS}
    print(f"doctor: {counts[PASS]} PASS, {counts[WARN]} WARN, {counts[FAIL]} FAIL", file=stream)
    return 1 if counts[FAIL] else 0


if __name__ == "__main__":
    sys.exit(main())
