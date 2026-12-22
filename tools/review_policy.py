"""
Framework: which AI review a pull request earns, asking the forge's automated review once, and whether a review is
posted and remedied.
Package: tools/review_policy

Three commands, each printing one line per outcome:

* ``tier [--base REF]``: the pull request's review tier from its diff, ``none``, ``ordinary`` or ``significant``,
  and the reason. What a person did not write by hand is set aside first: documents, tests, the locks, dependency
  tables, what ``make adapters`` writes (a skills mirror equal to its source, and the entries it generates in a
  harness's settings), what a template update brings, the template's own mirror and version lines (a file whose
  only change is its version: beside any other change the whole file is counted, issue 553), and, in the template
  or a fork of it, what a release whose tag the head has taken brings (a file equal to the tag's copy). Of what
  is left, 200 or more changed lines, or a new tool, is ``significant``; anything is ``ordinary``; nothing is
  ``none``. Commits only: read at a checkout's own head, a tree holding work not committed is said on stderr, the
  answer and exit unchanged.
* ``request NUMBER``: asks the forge for its automated review of the pull request, once, after its checks pass.
  A forge write, as opening a pull request is. Nothing waits for the review. A forge with no automated review
  to ask (a 404 from the request) is could-not-tell, never a pass.
* ``remedied NUMBER``: whether the review is posted and remedied, as far as the forge shows it: *Review* in the
  pull request's body names its tier and, for ``ordinary`` and ``significant``, holds a review; that tier is not
  below the one worked out at the pull request's head; the description's checklist has every box of
  ``.github/pull_request_template.md`` at the head, each ticked or with a reason in parentheses; a ticked ``make check``
  box has *Verified* naming the head, and a ticked *Decisions* box at most eight rows; every review thread has a
  reply. A head or base not in the clone is could not tell: nothing is fetched. Whether a finding was answered
  well, or a ticked box is true, is the merge's. It changes nothing.

``request`` and ``remedied`` read the forge through ``gh`` on the host ``origin`` names, github.com or an enterprise
server, always with ``--hostname``, which outranks ``GH_HOST`` (issue 565).

The specs are ``Docs/superpowers/specs/an-ai-review-is-asked-for-by-tier.md`` and, for what ``remedied`` reads
at the head, ``Docs/superpowers/specs/remedied-reads-the-checklist.md``, in the template. Run standalone (exit
code 0 an answer, 1 something to do first or something missing, 2 could not tell)::

    uv run python tools/review_policy.py tier [--base REF] [-v] [--root PATH]
    uv run python tools/review_policy.py request NUMBER [-v] [--root PATH]
    uv run python tools/review_policy.py remedied NUMBER [-v] [--root PATH]
"""

from __future__ import annotations

import argparse
import copy
import fnmatch
import json
import logging as _logging
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import framework_config as fc
import init
import log_setup
import process_tree as pt
import required_checks as rc
import sync_adapters as sa

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.review_policy"
__version__ = "0.2.0"
__updated__ = "2026-12-18"
_LOGGER = _logging.getLogger(_MODULE_NAME)

ROOT = Path(__file__).resolve().parent.parent
#: Seconds ``git`` or ``gh`` may take before it counts as not answering.
TIMEOUT = 30
#: Changed lines of code, after what is set aside, that make a pull request ``significant``.
SIGNIFICANT_LINES = 200
TIERS = ("none", "ordinary", "significant")
# the characters of a commit hash that name it in a finding and in *Verified*
SHORT = 7

# The forge's own facts. The managed documents say "the automated review"; its names live here and in the
# compatibility matrix, which the ``neutral`` check exempts.
#: The login a review request is addressed to, in the pull request's timeline.
TIMELINE_LOGIN = "Copilot"
#: The login a review comes from, in the REST reviews list.
REVIEW_LOGIN = "copilot-pull-request-reviewer[bot]"
#: The same login as GraphQL gives it, with no ``[bot]``.
GRAPHQL_LOGIN = "copilot-pull-request-reviewer"
#: The endpoint that asks for the automated review; a request with no quota is refused there, as a 422.
REQUEST_PATH = "repos/{repo}/pulls/{number}/copilot-code-review"
API_VERSION = "2026-03-10"
#: How a refused request answers: HTTP 422 with this key in its body.
REFUSAL_KEY = "failure_reason"
#: A check run's conclusions that do not block the request.
PASSING = ("success", "skipped", "neutral")

_HEX_RE = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
#: A release's number, as its tag ``v<number>`` is named (issue 505).
_RELEASE_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_STATUS_RE = re.compile(r"^HTTP/\S+ (\d{3})")
_COMMENT_RE = re.compile(r"<!--.*?(?:-->|\Z)", re.S)
_TIER_RE = re.compile(r"Tier:\s*(\S+)")
_BOX_RE = re.compile(r"- \[([ xX])\] (.*)")
_LABEL_END_RE = re.compile(r",|:| \(")
_PAREN_RE = re.compile(r"\([^()]*[^()\s][^()]*\)")
# the pull request template whose checklist remedied reads, at the pull request's head
TEMPLATE_PATH = ".github/pull_request_template.md"
# the mode ``ls-tree`` prints first for a symbolic link
LINK_MODE = b"120000 "
# the labels of the two boxes whose ticks remedied checks against the description
GATE_LABEL = "make check passes locally"
DECISIONS_LABEL = "Every two-way-door decision is in Decisions"
MOST_DECISIONS = 8

#: Tables whose change is a dependency bump, not code (rule 4).
DEPENDENCY_KEYS = (
    ("project", "dependencies"),
    ("project", "optional-dependencies"),
    ("dependency-groups",),
    ("build-system", "requires"),
    ("tool", "uv", "sources"),
)
#: The key a template update changes in ``framework.toml`` (rule 5).
UPDATE_KEYS = (("framework", "template_version"),)
#: The keys a release of the template changes (rule 6).
VERSION_KEYS = (("framework", "template_version"), ("project", "version"))
#: The folders a new tool is a direct child of.
TOOL_FOLDERS = ("tools", "payload/tools")
#: Where the template keeps its payload; its presence at the head marks the template itself (rule 6).
TEMPLATE_MANIFEST = "payload/framework-manifest.toml"

Runner = Callable[..., "subprocess.CompletedProcess[bytes]"]
Say = Callable[[str], None]


class Stop(Exception):
    """The run ends here: ``code`` is the exit code and ``message`` the one line printed."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(code, message)
        self.code = code
        self.message = message


def _unsure(why: str) -> Stop:
    return Stop(2, f"could not tell: {why}")


@dataclass(frozen=True)
class Change:
    """One path the diff changes: its ``git diff --name-status`` letter, and lines added and deleted."""

    path: str
    status: str
    added: int
    deleted: int


# -------------------------------------------------------------------------
# running git and gh
def run_ended(argv: list[str], *, input: bytes | None = None, timeout: float, env: dict[str, str]) -> Any:
    """Run ``argv`` in a process group of its own and give its exit code and its output as bytes.

    :raises subprocess.TimeoutExpired: it did not finish in ``timeout`` seconds; its process tree was ended first.
    :raises OSError: the program could not start (``FileNotFoundError`` when it is not installed)."""
    process = pt.start(
        argv,
        stdin=subprocess.DEVNULL if input is None else subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    try:
        out, said = process.communicate(input, timeout=timeout)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        pt.end(process)
        raise
    return subprocess.CompletedProcess(argv, process.returncode, out, said)


def _call(run: Runner, argv: list[str]) -> subprocess.CompletedProcess[bytes]:
    """``argv`` through ``run``, with the timeout, no inherited ``GIT_DIR``, and ``gh`` told never to ask."""
    _LOGGER.info(f"running {' '.join(argv)}")
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")}
    return run(argv, input=None, timeout=TIMEOUT, env={**env, "GH_PROMPT_DISABLED": "1"})


def _said(done: subprocess.CompletedProcess[bytes]) -> str:
    text = done.stderr.decode("utf-8", "replace").strip().splitlines()
    return text[0] if text else f"it exited {done.returncode} and said nothing"


def _git(
    run: Runner, root: Path, what: str, *args: str, ok: tuple[int, ...] = (0,)
) -> subprocess.CompletedProcess[bytes]:
    """git under ``root``; could-not-tell when it cannot run, is slow, or exits with a code not in ``ok``."""
    try:
        done = _call(run, ["git", "-C", str(root), *args])
    except (OSError, subprocess.TimeoutExpired) as e:
        raise _unsure(f"git could not read {what} ({e})") from e
    if done.returncode not in ok:
        raise _unsure(f"git could not read {what}: {_said(done)}")
    return done


def _text(run: Runner) -> Callable[..., subprocess.CompletedProcess[str]]:
    """``run`` as ``required_checks`` calls a runner: text in and out."""

    def call(argv: list[str], *, input: str | None, timeout: float, env: dict[str, str]) -> Any:
        done = run(argv, input=None if input is None else input.encode(), timeout=timeout, env=env)
        out = done.stdout.decode("utf-8", "replace")
        return subprocess.CompletedProcess(argv, done.returncode, out, done.stderr.decode("utf-8", "replace"))

    return call


# -------------------------------------------------------------------------
# tier: the two commits
def commits(run: Runner, root: Path, base: str | None, environ: Mapping[str, str]) -> tuple[str, str]:
    """``(merge base, head)``: the head is ``HEAD`` from the environment when it is a hash, else ``HEAD``; the base
    is ``base``, else ``BASE`` from the environment, else ``origin/<default branch>``. Every base-side read is at the
    merge base, so a base branch that moved since the fork changes nothing."""
    head_env, base_env = environ.get("HEAD"), environ.get("BASE")
    head = head_env if head_env is not None and _HEX_RE.fullmatch(head_env) else "HEAD"
    if base is None:
        if base_env is not None:
            if not _HEX_RE.fullmatch(base_env) or head == "HEAD":
                raise _unsure("BASE and HEAD must both be set, each a full commit hash")
            base = base_env
        elif head_env is not None:
            raise _unsure("HEAD is set without BASE")
        else:
            try:
                base = "origin/" + fc.load_project(root / "project.json").default_branch
            except fc.ConfigError as e:
                raise _unsure(f"project.json cannot say the default branch ({e})") from e
    resolved = [
        _git(run, root, f"the commit {ref!r}", "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")
        .stdout.decode()
        .strip()
        for ref in (base, head)
    ]
    found = _git(run, root, "the merge base", "merge-base", *resolved, ok=(0, 1)).stdout.decode().strip()
    if not found:
        raise _unsure(f"{base} and {head} have no merge base")
    return found, resolved[1]


# -------------------------------------------------------------------------
# tier: the changes
def _records(out: bytes) -> list[str]:
    return [part.decode("utf-8", "surrogateescape") for part in out.split(b"\0")]


def changes(run: Runner, root: Path, mb: str, head: str) -> list[Change]:
    """Every path changed between the merge base and the head, renames as a delete and an add."""
    diff = ["-c", "core.quotepath=off", "diff", "--no-renames", "--ignore-submodules=none", "-z"]
    numstat = _records(_git(run, root, "the diff", *diff, "--numstat", mb, head, "--").stdout)
    names = _records(_git(run, root, "the diff", *diff, "--name-status", mb, head, "--").stdout)
    counts: dict[str, tuple[int, int]] = {}
    for record in numstat:
        if not record:
            continue
        parts = record.split("\t", 2)
        if len(parts) != 3:
            raise _unsure(f"git's numstat is not three fields: {record!r}")
        added, deleted, path = parts
        try:
            counts[path] = (0, 0) if (added, deleted) == ("-", "-") else (int(added), int(deleted))
        except ValueError as e:
            raise _unsure(f"git's numstat has a count that is not a number: {record!r}") from e
    statuses = [n for n in names if n]
    if len(statuses) % 2:
        raise _unsure("git's name-status is not pairs of a letter and a path")
    found = []
    for letter, path in zip(statuses[::2], statuses[1::2], strict=True):
        if path not in counts:
            raise _unsure(f"git's numstat and name-status disagree about {path!r}")
        found.append(Change(path, letter[:1], *counts[path]))
    if len(found) != len(counts):
        raise _unsure("git's numstat and name-status list different paths")
    return found


class Commits:
    """Reads of files at the merge base and the head, each read once."""

    def __init__(self, run: Runner, root: Path, mb: str, head: str) -> None:
        self.run, self.root, self.mb, self.head = run, root, mb, head
        self._read: dict[tuple[str, str], bytes | None] = {}

    def bytes_at(self, commit: str, path: str) -> bytes | None:
        """The blob at ``path`` in ``commit``; ``None`` when there is no blob there (absent, or a submodule).

        An entry that is not ``<mode> <type> <hash>`` and a tab is could not tell, never an absence (issue 522).
        """
        key = (commit, path)
        if key not in self._read:
            listed = _git(self.run, self.root, f"{path} at {commit[:12]}", "ls-tree", "-z", commit, "--", path).stdout
            entry = listed.split(b"\0")[0]
            fields, tab, _ = entry.partition(b"\t")
            meta = fields.split()
            if entry and (not tab or len(meta) != 3 or not _HEX_RE.fullmatch(meta[2].decode("ascii", "replace"))):
                raise _unsure(f"git's ls-tree of {path} at {commit[:12]} is not of the shape asked for: {entry[:60]!r}")
            if not entry or meta[1] != b"blob":
                self._read[key] = None
            else:
                sha = meta[2].decode()
                self._read[key] = _git(self.run, self.root, f"{path} at {commit[:12]}", "cat-file", "blob", sha).stdout
        return self._read[key]

    def toml_at(self, commit: str, path: str) -> dict[str, Any] | None:
        """``path``'s TOML at ``commit``; ``None`` when it is absent or does not parse."""
        raw = self.bytes_at(commit, path)
        if raw is None:
            return None
        try:
            return tomllib.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, tomllib.TOMLDecodeError, RecursionError):
            return None


def _without(data: dict[str, Any], keys: tuple[tuple[str, ...], ...]) -> dict[str, Any]:
    left = copy.deepcopy(data)
    for key in keys:
        table: Any = left
        for part in key[:-1]:
            table = table.get(part) if isinstance(table, dict) else None
        if isinstance(table, dict):
            table.pop(key[-1], None)
    return left


def _differs_only_in(at: Commits, path: str, keys: tuple[tuple[str, ...], ...]) -> bool:
    before, after = at.toml_at(at.mb, path), at.toml_at(at.head, path)
    return before is not None and after is not None and _without(before, keys) == _without(after, keys)


def _json_at(at: Commits, commit: str, path: str) -> tuple[bool, object]:
    """``(read, value)``: ``path``'s JSON at ``commit``, ``(True, None)`` when it is absent, ``(False, None)`` when it
    does not parse."""
    raw = at.bytes_at(commit, path)
    if raw is None:
        return True, None
    try:
        return True, json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return False, None


def _without_generated(harness: sa.Harness, settings: dict[str, Any], *, denies: bool) -> dict[str, Any] | None:
    """``settings`` less what ``make adapters`` writes into them: the denies of ``harness`` (``denies``), or
    ``AGENTS.md`` among a shared adapter's context files; ``None`` when they are not of the shape it writes."""
    left = copy.deepcopy(settings)
    if denies:
        made = {f"{t}({c})" for t in harness.rule_tools for c in (*sa.MERGE_COMMANDS, *sa.FORCE_PUSH_COMMANDS)}
        table, key, wanted = left.get("permissions", {}), "deny", "permissions"
        rules = table.get(key, []) if isinstance(table, dict) else None
        if not isinstance(rules, list) or not all(isinstance(rule, str) for rule in rules):
            return None
        names = [rule for rule in rules if rule not in made]
    else:
        table, key, wanted = left.get("context", {}), "fileName", "context"
        if not isinstance(table, dict):
            return None
        names = table.get(key, [])
        names = [names] if isinstance(names, str) else names
        if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
            return None
        names = [name for name in names if name != "AGENTS.md"]
    if names:
        table[key] = names
    else:
        table.pop(key, None)
    if not table:
        left.pop(wanted, None)
    return left


def _generated_in(harness: sa.Harness, settings: dict[str, Any], *, denies: bool) -> set[str]:
    """The entries ``make adapters`` writes that ``settings`` holds (read after ``_without_generated`` took them)."""
    if denies:
        made = {f"{t}({c})" for t in harness.rule_tools for c in (*sa.MERGE_COMMANDS, *sa.FORCE_PUSH_COMMANDS)}
        return made & set(settings.get("permissions", {}).get("deny", []))
    names = settings.get("context", {}).get("fileName", [])
    return {"AGENTS.md"} & set([names] if isinstance(names, str) else names)


def _adapters_wrote(at: Commits, change: Change, ctx: Context) -> bool:
    """Whether ``change`` is what ``make adapters`` writes (issue 531): a skills mirror equal to its source, or a
    harness's settings that differ in nothing but the entries it generates and drop none of them. The project's own
    entries beside them count, a generated entry removed counts, and a mirror is counted through its source."""
    path = change.path
    rel = path.removeprefix("payload/") if ctx.template else path
    folder = path[: len(path) - len(rel)]
    for harness in sa.HARNESS_TABLE:
        if harness.mirror and rel.startswith(f"{harness.mirror}/"):
            source = f"{folder}{sa.SKILLS_SOURCE}{rel[len(harness.mirror) :]}"
            if change.status != "D":
                mine = at.bytes_at(at.head, path)
                return mine is not None and mine == at.bytes_at(at.head, source)
            was = at.bytes_at(at.mb, path)
            return at.bytes_at(at.head, source) is None and was is not None and was == at.bytes_at(at.mb, source)
        settings = rel == harness.permissions
        if settings or (harness.shared and rel == harness.adapter):
            if change.status == "D":
                return False
            (read_before, before), (read_after, after) = _json_at(at, at.mb, path), _json_at(at, at.head, path)
            before = {} if read_before and before is None else before
            if not isinstance(before, dict) or not isinstance(after, dict) or not read_after:
                return False
            try:
                mine, was = (_without_generated(harness, s, denies=settings) for s in (after, before))
                if mine is None or was is None or mine != was:
                    return False
            except RecursionError:  # it parsed, but is nested too deep to copy or compare: counted
                return False
            # a generated entry removed, a merge deny a [[merge_policy]] lifts included, is counted: it widens
            # what an agent may do
            return _generated_in(harness, before, denies=settings) <= _generated_in(harness, after, denies=settings)
    return False


def _version(data: dict[str, Any] | None) -> object:
    table = data.get("framework") if data else None
    return table.get("template_version") if isinstance(table, dict) else None


@dataclass
class Context:
    """What the set-aside rules need to know about the pull request as a whole."""

    update: bool
    template: bool
    lock_mb: dict[str, str]
    lock_head: dict[str, str] | None
    manifest: tuple[init.Rule, ...]
    #: The commit of the release the template, or a fork of it, takes here: its tag merged in by this pull request.
    release: str | None = None
    #: The commit of the release it had before, when that tag is here.
    previous: str | None = None


def _tagged(at: Commits, version: object) -> str | None:
    """The commit the tag ``v<version>`` names, when ``version`` is a release number and the tag is here; else
    ``None``, and the files it would have set aside are counted. A lookup git cannot answer is could-not-tell."""
    if not isinstance(version, str) or not _RELEASE_RE.fullmatch(version):
        return None
    ref = f"refs/tags/v{version}^{{commit}}"
    found = _git(at.run, at.root, f"the tag v{version}", "rev-parse", "--verify", "--quiet", ref, ok=(0, 1))
    if found.returncode:
        _LOGGER.info(f"the tag v{version} is not here; what it brings is counted")
        return None
    commit = found.stdout.decode().strip()
    if not _HEX_RE.fullmatch(commit):
        raise _unsure(f"git's answer for the tag v{version} is not a commit hash: {commit[:80]!r}")
    return commit


def _taken(at: Commits, commit: str, version: str) -> bool:
    """Whether the pull request takes the release at ``commit``: it is in the head's history, not in the merge base's
    (a release already taken, or a move back to one, is not taken again), and not a commit on the pull request's own
    first-parent line (a tag on its own work is not a release it takes)."""
    what = f"whether v{version} is taken"
    if _git(at.run, at.root, what, "merge-base", "--is-ancestor", commit, at.head, ok=(0, 1)).returncode:
        _LOGGER.info(f"v{version} is not in the head's history; what it brings is counted")
        return False
    if not _git(at.run, at.root, what, "merge-base", "--is-ancestor", commit, at.mb, ok=(0, 1)).returncode:
        _LOGGER.info(f"v{version} was taken before this pull request; nothing is set aside as its")
        return False
    own = _git(at.run, at.root, what, "rev-list", "--first-parent", f"{at.mb}..{at.head}").stdout.decode().split()
    if commit in own:
        _LOGGER.info(f"v{version} names a commit of this pull request's own; it is not a release taken")
        return False
    _LOGGER.info(f"v{version} at {commit[:12]} is taken here; a file equal to its copy is the release's")
    return True


def _lock(at: Commits, commit: str) -> dict[str, str] | None:
    raw = at.bytes_at(commit, "framework.lock")
    if raw is None:
        return None
    try:
        return init.parse_lock(raw.decode("utf-8"), f"framework.lock at {commit[:12]}")[1]
    except (fc.ConfigError, UnicodeDecodeError) as e:
        raise _unsure(f"framework.lock at {commit[:12]} cannot be parsed ({e})") from e


def context(at: Commits) -> Context:
    before, after = _version(at.toml_at(at.mb, "framework.toml")), _version(at.toml_at(at.head, "framework.toml"))
    update = before is not None and after is not None and before != after
    lock_mb, lock_head, manifest = {}, None, ()
    if update:
        lock_head = _lock(at, at.head)
        if lock_head is not None:
            lock_mb = _lock(at, at.mb) or {}
            raw = at.bytes_at(at.head, init.MANIFEST_NAME)
            if raw is None:  # a missing manifest, like a missing lock, sets nothing aside by rule 5
                lock_mb, lock_head = {}, None
            else:
                try:
                    manifest = init.parse_manifest(raw.decode("utf-8"), f"{init.MANIFEST_NAME} at the head")
                except (init.ManifestError, UnicodeDecodeError) as e:
                    raise _unsure(f"{init.MANIFEST_NAME} at the head cannot be parsed ({e})") from e
    template = at.bytes_at(at.head, TEMPLATE_MANIFEST) is not None
    release = previous = None
    if template and update:
        release = _tagged(at, after)
        if release is not None and not _taken(at, release, str(after)):
            release = None
        if release is not None:
            previous = _tagged(at, before)
    return Context(update, template, lock_mb, lock_head, manifest, release, previous)


def set_aside(at: Commits, change: Change, ctx: Context) -> str | None:
    """The rule that sets ``change`` aside as not written by hand, or ``None`` when it counts."""
    path = change.path
    parts = PurePosixPath(path).parts
    name = parts[-1]
    if path.endswith(".md"):
        return "a document"
    if "tests" in parts[:-1] or any(fnmatch.fnmatchcase(name, p) for p in ("test_*.py", "*_test.py", "conftest.py")):
        return "a test"
    if path == "framework.lock":
        return "the lock"
    if path == "uv.lock" or (name == "pyproject.toml" and _differs_only_in(at, path, DEPENDENCY_KEYS)):
        return "dependencies"
    if _adapters_wrote(at, change, ctx):
        return "what make adapters writes"
    if ctx.update and ctx.lock_head is not None:
        if path == "framework.toml" and _differs_only_in(at, path, UPDATE_KEYS):
            return "the update's version"
        if change.status != "D" and path in ctx.lock_head:
            raw = at.bytes_at(at.head, path)
            if raw is not None and init.lock_hash(raw) == ctx.lock_head[path]:
                return "what the update brings"
        if change.status == "D" and path in ctx.lock_mb and path not in ctx.lock_head:
            return "what the update removes"
        if change.status == "A":
            rule = init.classify(ctx.manifest, path)
            if rule is not None and rule.kind == "project-owned":
                return "a seed the update writes"
    if ctx.release is not None:
        if change.status != "D":
            mine = at.bytes_at(at.head, path)
            if mine is not None and mine == at.bytes_at(ctx.release, path):
                return "what the release brings"
        elif (
            ctx.previous is not None
            and at.bytes_at(ctx.release, path) is None
            and at.bytes_at(ctx.previous, path) is not None
        ):
            return "what the release removes"
    if ctx.template:
        if not path.startswith("payload/") and change.status != "D":
            mine = at.bytes_at(at.head, path)
            if mine is not None and mine == at.bytes_at(at.head, f"payload/{path}"):
                return "the payload's mirror"
        if (path in ("framework.toml", "payload/framework.toml") or name == "pyproject.toml") and _differs_only_in(
            at, path, VERSION_KEYS
        ):
            return "a release's version"
    return None


def decide(kept: list[Change]) -> tuple[str, str]:
    """The tier and its reason, from what was not set aside."""
    if not kept:
        return "none", "no code changed by hand"
    count = sum(c.added + c.deleted for c in kept)
    tools = [
        c.path
        for c in kept
        if c.status == "A" and c.path.endswith(".py") and str(PurePosixPath(c.path).parent) in TOOL_FOLDERS
    ]
    reasons = []
    if count >= SIGNIFICANT_LINES:
        reasons.append(f"{count} changed lines of code outside tests")
    if tools:
        reasons.append("a new tool: " + ", ".join(tools))
    if reasons:
        return "significant", "; ".join(reasons)
    return "ordinary", f"{count} changed lines of code"


def uncommitted(run: Runner, root: Path) -> str | None:
    """A warning when the working tree or the index holds work not committed (untracked files included, ignored
    ones not), or when git cannot say; ``None`` when it is clean. The answer reads commits only, so work read
    before its commit is not in it (issue 545)."""
    try:
        done = _call(run, ["git", "-C", str(root), "status", "--porcelain=v1", "-z", "--no-renames", "-uall"])
    except (OSError, subprocess.TimeoutExpired) as e:
        why = str(e)
    else:
        if done.returncode == 0:
            count = len([record for record in done.stdout.split(b"\0") if record])
            if count == 0:
                return None
            return f"tier: {count} {'path' if count == 1 else 'paths'} not committed; the answer covers commits only"
        why = _said(done)
    return f"tier: could not tell whether any path is not committed ({why}); the answer covers commits only"


def tier(run: Runner, root: Path, base: str | None, environ: Mapping[str, str], say: Say, warn: Say) -> int:
    mb, head = commits(run, root, base, environ)
    if not _HEX_RE.fullmatch(environ.get("HEAD") or ""):  # the checkout's own head, not a commit named for CI
        warning = uncommitted(run, root)
        if warning is not None:
            warn(warning)
    name, reason = worked_out(run, root, mb, head)
    say(f"{name}: {reason}")
    return 0


def worked_out(run: Runner, root: Path, base: str, head: str) -> tuple[str, str]:
    """The tier and its reason for ``head`` against its merge base with ``base``, both full hashes."""
    mb, head = commits(run, root, None, {"BASE": base, "HEAD": head})
    at = Commits(run, root, mb, head)
    found = changes(run, root, mb, head)
    ctx = context(at)
    kept = []
    for change in found:
        why = set_aside(at, change, ctx)
        _LOGGER.info(f"{change.path}: {why or 'counted'} ({change.added} and {change.deleted})")
        if why is None:
            kept.append(change)
    return decide(kept)


# -------------------------------------------------------------------------
# request and remedied
@dataclass(frozen=True)
class Origin:
    """The forge ``origin`` is on: its host, and the repository as ``owner/name``."""

    host: str
    repo: str


def _origin(run: Runner, root: Path) -> Origin:
    """The host and ``owner/name`` of ``origin``, read as ``required_checks`` reads a remote, on any host."""
    try:
        host, owner, name = rc.forge_repository(_text(run), root)
    except rc.Stop as e:
        raise _unsure(e.message) from e
    return Origin(host, f"{owner}/{name}")


def _gh(run: Runner, args: list[str], what: str) -> str:
    """A read from the forge, tried once more when it fails or times out; could-not-tell after the second."""
    argv = ["gh", *args]
    for attempt in (1, 2):
        try:
            done = _call(run, argv)
        except subprocess.TimeoutExpired as e:
            if attempt == 1:
                continue
            raise _unsure(f"the forge did not answer for {what} in {TIMEOUT} seconds") from e
        except OSError as e:
            raise _unsure(f"gh could not run ({e})") from e
        if done.returncode == 0:
            return done.stdout.decode("utf-8", "replace")
        if attempt == 2:
            raise _unsure(f"the forge could not give {what}: {_said(done)}")
    raise AssertionError("unreachable: the second attempt returns or raises")


def _documents(text: str, what: str) -> list[Any]:
    """Every JSON document in ``text``: ``gh --paginate`` prints one per page, back to back, and at least one even
    for an empty list, so an answer with none is could-not-tell, never "nothing there"."""
    decoder, found, at = json.JSONDecoder(), [], 0
    while True:
        while at < len(text) and text[at].isspace():
            at += 1
        if at == len(text):
            if not found:
                raise _unsure(f"the forge gave no answer for {what}")
            return found
        try:
            value, at = decoder.raw_decode(text, at)
        except ValueError as e:
            raise _unsure(f"the forge's answer for {what} is not JSON") from e
        found.append(value)


def _one(text: str, what: str) -> Any:
    found = _documents(text, what)
    if len(found) != 1:
        raise _unsure(f"the forge's answer for {what} is not one JSON document")
    return found[0]


def _pages_of_lists(text: str, what: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for page in _documents(text, what):
        if not isinstance(page, list) or not all(isinstance(i, dict) for i in page):
            raise _unsure(f"the forge's answer for {what} is not a list of objects")
        items.extend(page)
    return items


def _login(item: dict[str, Any], key: str) -> object:
    who = item.get(key)
    return who.get("login") if isinstance(who, dict) else None


def _api(origin: Origin, path: str) -> list[str]:
    return ["api", f"repos/{origin.repo}/{path}", "--hostname", origin.host]


def _head(run: Runner, origin: Origin, number: int) -> dict[str, Any]:
    pull = _one(_gh(run, _api(origin, f"pulls/{number}"), "the pull request"), "the pull request")
    if not isinstance(pull, dict):
        raise _unsure("the forge's answer for the pull request is not an object")
    return pull


def request(run: Runner, root: Path, number: int, say: Say) -> int:
    """Ask the forge's automated review of pull request ``number``, once, after its checks pass."""
    origin = _origin(run, root)
    pull = _head(run, origin, number)
    head = pull.get("head")
    sha = head.get("sha") if isinstance(head, dict) else None
    if not isinstance(sha, str) or not _HEX_RE.fullmatch(sha):
        raise _unsure("the forge's answer for the pull request has no head commit")
    runs: list[dict[str, Any]] = []
    path = f"commits/{sha}/check-runs?filter=latest&per_page=100"
    for page in _documents(_gh(run, [*_api(origin, path), "--paginate"], "the checks"), "the checks"):
        found = page.get("check_runs") if isinstance(page, dict) else None
        if not isinstance(found, list) or not all(isinstance(r, dict) for r in found):
            raise _unsure("the forge's answer for the checks is not a list of check runs")
        runs.extend(found)
    if not runs:
        say(f"waiting: no check has run on {sha[:12]}; run this again when CI is done")
        return 1
    running = [str(r.get("name")) for r in runs if r.get("status") != "completed"]
    if running:
        say(f"waiting: {', '.join(running)} not finished; run this again when CI is done")
        return 1
    failed = [str(r.get("name")) for r in runs if r.get("conclusion") not in PASSING]
    if failed:
        say(f"failed: {', '.join(failed)}")
        return 1
    reviews = _pages_of_lists(
        _gh(run, [*_api(origin, f"pulls/{number}/reviews"), "--paginate"], "the reviews"), "the reviews"
    )
    if any(_login(r, "user") == REVIEW_LOGIN for r in reviews):
        say("already: reviewed")
        return 1
    timeline = _pages_of_lists(
        _gh(run, [*_api(origin, f"issues/{number}/timeline"), "--paginate"], "the timeline"), "the timeline"
    )
    if any(
        e.get("event") == "review_requested" and _login(e, "requested_reviewer") == TIMELINE_LOGIN for e in timeline
    ):
        say("already: requested")
        return 1
    return _post(run, origin, number, say)


def _post(run: Runner, origin: Origin, number: int, say: Say) -> int:
    """The request itself: sent once, never again, whatever comes back."""
    argv = ["gh", "api", "--method", "POST", "--include", "-H", f"X-GitHub-Api-Version: {API_VERSION}"]
    argv += [REQUEST_PATH.format(repo=origin.repo, number=number), "--hostname", origin.host]
    try:
        done = _call(run, argv)
    except subprocess.TimeoutExpired as e:
        raise _unsure(f"the forge did not answer the request in {TIMEOUT} seconds; it was not sent again") from e
    except OSError as e:
        raise _unsure(f"gh could not run ({e})") from e
    out = done.stdout.decode("utf-8", "replace")
    status = _STATUS_RE.match(out)
    if status is None:
        raise _unsure(f"the forge's answer to the request has no status: {_said(done)}")
    code = int(status.group(1))
    if code == 201:
        say("requested")
        return 0
    if code == 422:
        reply = out.replace("\r\n", "\n").partition("\n\n")[2]
        try:
            reason = json.loads(reply).get(REFUSAL_KEY)
        except (ValueError, AttributeError):
            reason = None
        if isinstance(reason, str) and reason:
            say(f"refused: {reason}")
            return 0
        raise _unsure("the forge refused the request and gave no reason")
    if code == 404:  # the pull request was just read, so the 404 is the review to ask for, or the right to ask
        raise _unsure(
            f"the forge on {origin.host} has no automated review to ask for here, or no right to ask for it "
            "(HTTP 404): "
            "ask for one by hand, or write the review as owed"
        )
    if code == 409:
        raise _unsure("the forge says a request is already pending, though none was seen")
    raise _unsure(f"the forge answered the request with HTTP {code}")


#: The review threads of one pull request, paged by ``gh --paginate``, which follows only ``$endCursor``.
THREADS_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!,$endCursor:String){repository(owner:$owner,name:$name)"
    "{pullRequest(number:$number){reviewThreads(first:100,after:$endCursor){pageInfo{hasNextPage endCursor}"
    " nodes{path line comments(first:1){totalCount nodes{url}}}}}}}"
)


def _section(text: str, name: str) -> str | None:
    """The section ``## <name>`` of a pull request's body, to the next level-two heading, its HTML comments
    removed; ``None`` when it has no such heading."""
    found, kept = False, []
    for line in text.replace("\r\n", "\n").split("\n"):
        if found and line.startswith("## "):
            break
        if found:
            kept.append(line)
        elif line.rstrip() == f"## {name}":
            found = True
    return _COMMENT_RE.sub("", "\n".join(kept)) if found else None


def _review_section(text: str) -> str | None:
    """*Review* in a pull request's body, its HTML comments removed; ``None`` when it has no such heading."""
    return _section(text, "Review")


def _review_lines(text: str) -> list[str]:
    """*Review*'s lines that are not blank, code formatting and emphasis read through (issues 510, 515): the
    template shows the Tier: line in code."""
    plain = (line.replace("`", "").replace("*", "").strip() for line in (_review_section(text) or "").split("\n"))
    return [line for line in plain if line]


def _named_tier(text: str) -> str | None:
    """The tier *Review*'s first line names, or ``None`` when it names none."""
    lines = _review_lines(text)
    match = _TIER_RE.match(lines[0]) if lines else None
    name = match.group(1).strip(".,;:") if match else None
    return name if name in TIERS else None


def _review_findings(text: str) -> list[str]:
    lines = _review_lines(text)
    name = _named_tier(text)
    if name is None:
        return ["no tier: *Review* names no tier"]
    if name == "none":
        return []
    rest = [line for line in lines if not line.startswith(("Tier:", "raised:", "Reviewers:"))]
    if not rest:
        return ["not posted: *Review* has no review in it"]
    reviewers = [line.removeprefix("Reviewers:").strip().lower() for line in lines if line.startswith("Reviewers:")]
    if not reviewers or reviewers[0].startswith(("owed", "no ai review")):
        return ["not posted: the review is owed"]
    return []


def _threads(run: Runner, origin: Origin, number: int) -> list[dict[str, Any]]:
    owner, name = origin.repo.split("/", 1)
    args = ["api", "graphql", "--paginate", "--hostname", origin.host, "-f", f"owner={owner}", "-f", f"name={name}"]
    args += ["-F", f"number={number}", "-f", f"query={THREADS_QUERY}"]
    found: list[dict[str, Any]] = []
    for doc in _documents(_gh(run, args, "the review threads"), "the review threads"):
        try:
            nodes = doc["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
        except (KeyError, TypeError) as e:
            raise _unsure("the forge's answer for the review threads is not of the shape asked for") from e
        if not isinstance(nodes, list) or not all(isinstance(n, dict) for n in nodes):
            raise _unsure("the forge's answer for the review threads is not a list of threads")
        found.extend(nodes)
    return found


@dataclass(frozen=True)
class Box:
    """A checklist box: its label (its text up to the first ``,``, ``:`` or `` (``), its text and whether it is
    ticked."""

    label: str
    text: str
    ticked: bool


def _boxes(text: str) -> list[Box]:
    """The boxes in ``text``, its HTML comments removed: a line starting ``- [ ] ``, ``- [x] `` or ``- [X] ``, with
    each following line that is indented and not blank. The text is those lines after the ``- [ ] ``, joined by one
    space, backticks and asterisks removed and white space made one."""
    lines = _COMMENT_RE.sub("", text.replace("\r\n", "\n")).split("\n")
    found: list[Box] = []
    for i, line in enumerate(lines):
        match = _BOX_RE.match(line)
        if not match:
            continue
        parts = [match.group(2)]
        for following in lines[i + 1 :]:
            if not following.strip() or not following[0].isspace():
                break
            parts.append(following)
        joined = " ".join(" ".join(parts).replace("`", "").replace("*", "").split())
        found.append(Box(_LABEL_END_RE.split(joined, 1)[0].strip(), joined, match.group(1) != " "))
    return found


def _template(run: Runner, root: Path, head: str) -> list[Box] | None:
    """The boxes of the pull request template at ``head``; ``None`` when there is none there, or it has no box.

    A symbolic link at the template's path, or at its folder, is could not tell: read as a blob it is the link's
    text, and through a linked folder ``ls-tree`` lists nothing, so either would pass as no template.
    """
    for path in (TEMPLATE_PATH.rsplit("/", 1)[0], TEMPLATE_PATH):
        listed = _git(run, root, f"{path} at {head[:12]}", "ls-tree", "-z", head, "--", path).stdout
        if listed.startswith(LINK_MODE):
            raise _unsure(f"{path} at {head[:12]} is a symbolic link")
    raw = Commits(run, root, head, head).bytes_at(head, TEMPLATE_PATH)
    if raw is None:
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise _unsure(f"{TEMPLATE_PATH} at {head[:12]} is not UTF-8 text") from e
    return _boxes(text) or None


def _checklist(body: str) -> str:
    """The part of ``body`` the checklist is read from: after its last line that is exactly ``---``, or all of it."""
    lines = _COMMENT_RE.sub("", body).split("\n")
    rules = [i for i, line in enumerate(lines) if line.rstrip() == "---"]
    return "\n".join(lines[rules[-1] + 1 :]) if rules else "\n".join(lines)


def _has_reason(box: Box, template: Box) -> bool:
    """Whether ``box``'s text holds a parenthesis, in any wording, once each of ``template``'s own is set aside.

    Case is folded first, so the template's own parenthesis written in another case is still its own; an empty
    parenthesis, ``()``, is no reason.
    """
    left = box.text.casefold()
    for own in _PAREN_RE.findall(template.text.casefold()):
        left = left.replace(own, "", 1)
    return _PAREN_RE.search(left) is not None


def _matched(body: str, template: list[Box]) -> dict[int, Box]:
    """Each template box's description box, by the template box's index: a description box is the first template
    box whose label its text starts with, case folded, and each template box takes its first match."""
    found: dict[int, Box] = {}
    for box in _boxes(_checklist(body)):
        text = box.text.casefold()
        for i, own in enumerate(template):
            if own.label and text.startswith(own.label.casefold()):
                found.setdefault(i, box)
                break
    return found


def _checklist_findings(body: str, template: list[Box]) -> list[str]:
    """``no checklist``, or each template box missing (``no box``) and each left unticked with no reason
    (``unticked``)."""
    found = _matched(body, template)
    if not found:
        return [f"no checklist: the description has none of the {len(template)} boxes of {TEMPLATE_PATH}"]
    missing = []
    for i, own in enumerate(template):
        box = found.get(i)
        if box is None:
            missing.append(f"no box: {own.label}")
        elif not box.ticked and not _has_reason(box, own):
            missing.append(f"unticked: {own.label}")
    return missing


def _decisions(body: str) -> int:
    """The rows of *Decisions*' table, less its header and separator and any row whose cells are all blank."""
    rows = [line.strip() for line in (_section(body, "Decisions") or "").split("\n") if line.strip().startswith("|")]
    cells = [[cell.strip() for cell in row.strip("|").split("|")] for row in rows[1:]]
    return sum(1 for row in cells if any(row) and not all(set(cell) <= set(":-") and cell for cell in row))


def _tick_findings(body: str, template: list[Box], head: str) -> list[str]:
    """For the gate's box ticked, ``stale gate`` when *Verified* does not name the head; for the decisions' box
    ticked, ``too many decisions`` over ``MOST_DECISIONS`` rows. A box the template lacks is not checked."""
    found = _matched(body, template)
    ticked = {own.label for i, own in enumerate(template) if i in found and found[i].ticked}
    missing = []
    if GATE_LABEL in ticked and head[:SHORT] not in (_section(body, "Verified") or ""):
        missing.append(f"stale gate: *Verified* does not name the head, {head[:SHORT]}")
    if DECISIONS_LABEL in ticked and (count := _decisions(body)) > MOST_DECISIONS:
        missing.append(f"too many decisions: *Decisions* has {count} rows, more than {MOST_DECISIONS}")
    return missing


def _sha(pull: dict[str, Any], side: str) -> str | None:
    """The pull request's ``head`` or ``base`` commit, when the forge gives it as a full hash."""
    part = pull.get(side)
    sha = part.get("sha") if isinstance(part, dict) else None
    return sha if isinstance(sha, str) and _HEX_RE.fullmatch(sha) else None


def _tier_finding(body: str, run: Runner, root: Path, base: str, head: str) -> list[str]:
    """``low tier`` when *Review* names a tier below the one worked out at the head; ``significant`` named, or no
    tier named, is not worked out."""
    named = _named_tier(body)
    if named is None or named == TIERS[-1]:
        return []
    name, reason = worked_out(run, root, base, head)
    if TIERS.index(named) >= TIERS.index(name):
        return []
    return [f"low tier: *Review* says {named}; at the head, {head[:SHORT]}, it is {name}: {reason}"]


def remedied(run: Runner, root: Path, number: int, say: Say) -> int:
    """Whether pull request ``number``'s review is posted and remedied, as far as the forge shows it."""
    origin = _origin(run, root)
    pull = _head(run, origin, number)
    body = pull.get("body") or ""
    if not isinstance(body, str):
        raise _unsure("the pull request's body is not text")
    body = body.replace("\r\n", "\n")
    head, base = (_sha(pull, side) for side in ("head", "base"))
    if head is None or base is None:
        raise _unsure("the pull request's head or base is not a commit hash")
    for sha in (head, base):
        found = _git(run, root, f"the commit {sha}", "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}", ok=(0, 1))
        if found.returncode != 0:
            raise _unsure(f"{sha} is not in this clone; fetch it")
    missing = _review_findings(body) + _tier_finding(body, run, root, base, head)
    template = _template(run, root, head)
    if template is not None:
        missing += _checklist_findings(body, template) + _tick_findings(body, template, head)
    for thread in _threads(run, origin, number):
        comments = thread.get("comments")
        count = comments.get("totalCount") if isinstance(comments, dict) else None
        if not isinstance(count, int):
            raise _unsure("a review thread has no comment count")
        if count < 2:
            nodes = comments.get("nodes") if isinstance(comments, dict) else None
            url = nodes[0].get("url") if isinstance(nodes, list) and nodes and isinstance(nodes[0], dict) else "?"
            line = thread.get("line")
            where = f"{thread.get('path')}:{line}" if line is not None else f"{thread.get('path')}"
            missing.append(f"no reply: {where} {url}")
    for line in missing or ["remedied"]:
        say(line)
    return 1 if missing else 0


# -------------------------------------------------------------------------
# the command
def main(
    argv: list[str] | None = None,
    run: Runner = run_ended,
    *,
    environ: Mapping[str, str] | None = None,
    say: Say = print,
    warn: Say | None = None,
) -> int:
    """The command line. ``say`` prints the answer (stdout); ``warn`` a line beside it that changes no answer and no
    exit code (stderr by default)."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--root", type=Path, default=ROOT, help="the repository (default: this one)")
    shared.add_argument("-v", "--verbose", action="store_true", help="log what was read")
    named = commands.add_parser("tier", parents=[shared], help="the pull request's review tier")
    named.add_argument("--base", default=None, help="the base ref (default: BASE, else origin/<default branch>)")
    for name, text in (("request", "ask the automated review once"), ("remedied", "is the review posted and remedied")):
        sub = commands.add_parser(name, parents=[shared], help=text)
        sub.add_argument("number", type=int, help="the pull request's number")
    args = parser.parse_args(argv)
    log_setup.configure(args.verbose)
    shown = say
    say = lambda line: shown(rc._plain(line))  # noqa: E731  what git and the forge gave, safe to print
    try:
        if args.command == "tier":
            warned = warn if warn is not None else (lambda line: print(line, file=sys.stderr))
            return tier(
                run,
                args.root,
                args.base,
                os.environ if environ is None else environ,
                say,
                lambda line: warned(rc._plain(line)),
            )
        if args.command == "request":
            return request(run, args.root, args.number, say)
        return remedied(run, args.root, args.number, say)
    except Stop as e:
        say(e.message)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
