"""
Framework: the ruleset that names the checks a merge requires, compared with the forge and applied to it.
Package: tools/required_checks

A forge setting is not a file, so nothing in a repository says whether a pull request with a red leg can be merged.
``.github/rulesets/default-branch.json`` is the ruleset as a file the repository owns, and this tool is what stands
between that file and the forge (github.com; nothing else is spoken to):

* ``--check`` (the default) reads the file, finds the ruleset of the file's ``name`` on the forge, compares the two,
  and asks whether every check the file requires has reported on a real commit: the head of the open pull request of
  the branch in hand, or else the head of the default branch. It changes nothing.
* ``--apply`` runs the same steps, then creates the ruleset or updates it by its id, and reads it back. **A person
  runs it, never an agent**: it asks the person to type the repository's ``owner/name`` first (``--yes`` skips the
  question, and an agent passes ``--yes`` no more than it runs ``--apply``). ``--force`` goes past a required check
  that no commit has reported yet.
* ``--print`` prints the file and where the forge's settings import it. It calls neither ``git`` nor ``gh``.

Only ``target``, ``enforcement``, ``conditions``, ``bypass_actors`` and ``rules`` are compared, as values and never
as text: the forge orders keys its own way and adds fields (``FORGE_ADDS``). No answer of the forge is read as "there
is no ruleset": a 404 is also a repository this sign-in cannot see, a 403 a rate limit or a missing scope, so a call
that fails is "could not ask". The spec is ``Docs/superpowers/specs/a-red-ci-leg-cannot-be-merged.md`` in the
template. Run standalone (exit code 0 in place, or printed; 1 absent or different, a required check not reported,
not confirmed, or no file; 2 could not tell or could not act)::

    uv run python tools/required_checks.py [--check | --apply [--yes] [--force] | --print] [-v] [--root PATH]
"""

from __future__ import annotations

import argparse
import json
import logging as _logging
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO
from urllib.parse import quote

import framework_config as fc
import log_setup
import process_tree as pt

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.required_checks"
__version__ = "0.1.0"
__updated__ = "2026-12-07"
_LOGGER = _logging.getLogger(_MODULE_NAME)

ROOT = Path(__file__).resolve().parent.parent
#: The ruleset file, from the repository's root.
RULESET = ".github/rulesets/default-branch.json"
#: The only forge this tool speaks to.
HOST = "github.com"
#: Seconds ``git`` or ``gh`` may take before it counts as not answering; the limit holds for its child processes.
TIMEOUT = 30
#: A ruleset rule that asks the forge's automated review on every pull request; refused, since a review is asked for
#: by ``review_policy.py request`` on a ``significant`` pull request only (0.15.4).
AUTOMATED_REVIEW_RULE = "copilot_code_review"
#: The parts of a ruleset that are compared.
COMPARED = ("target", "enforcement", "conditions", "bypass_actors", "rules")
#: The fields the forge adds at the top of a ruleset it is given (read back from a real one, 2026-12-06). None is
#: among ``COMPARED``, so none is compared.
FORGE_ADDS = frozenset(
    {"id", "node_id", "source_type", "source", "created_at", "updated_at", "current_user_can_bypass", "_links"}
)
#: The fields the forge adds inside a rule's ``parameters``, by the rule's type, each with the value the forge gives
#: it when the file says nothing: the only place below the top where the same reading found one. It is passed over
#: where the file does not set it and the forge holds that value. It is a setting, so any other value is a
#: difference, and a field the file sets is compared.
FORGE_ADDS_IN_PARAMETERS: dict[str, dict[str, object]] = {"required_status_checks": {"do_not_enforce_on_create": False}}
#: What ``gh --jq`` is asked for of a page of rulesets, and of a page of check runs. A check run's name is taken
#: whatever its state: queued, in progress, skipped or failed, it has reported.
LIST_JQ = ".[] | {id, name}"
RUNS_JQ = ".check_runs[].name"
_APPLY = "uv run python tools/required_checks.py --apply   (a person, never an agent)"
_IMPORT = "To import it by hand: the repository's Settings, Rules, Rulesets, New ruleset, Import a ruleset."

_OWNER = r"[A-Za-z0-9][A-Za-z0-9-]{0,38}"
#: A repository's name is at most this long; a remote may add ``.git`` to it.
NAME_MAX = 100
_NAME = rf"[A-Za-z0-9_.][A-Za-z0-9_.-]{{0,{NAME_MAX + len('.git') - 1}}}"
#: A host name: dot-separated labels of letters, digits and inner hyphens. No port, and never a leading ``-``,
#: which ``gh --hostname`` would read as an option.
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_HOST = rf"{_LABEL}(?:\.{_LABEL})*"
#: The three forms of a remote on a forge. No port, no query, and exactly two parts in the path.
_REMOTE_RES = (
    re.compile(rf"https://(?:[^@/\s]+@)?(?P<host>{_HOST})/(?P<owner>{_OWNER})/(?P<name>{_NAME})/?"),
    re.compile(rf"git@(?P<host>{_HOST}):(?P<owner>{_OWNER})/(?P<name>{_NAME})"),
    re.compile(rf"ssh://git@(?P<host>{_HOST})/(?P<owner>{_OWNER})/(?P<name>{_NAME})/?"),
)
_SHA_RE = re.compile(r"[0-9a-f]{40}")
#: ``gh`` prints the forge's refusal as ``gh: <message> (HTTP <status>)``; without it, these mark a network fault.
_HTTP_RE = re.compile(r"\(HTTP \d{3}\)")
_NETWORK_RE = re.compile(
    r"error connecting|dial tcp|no such host|connection re(?:set|fused)|timed? ?out|unexpected EOF|TLS handshake",
    re.IGNORECASE,
)
_PLAN_RE = re.compile(r"\b(?:upgrade|plans?)\b", re.IGNORECASE)

#: A sign-in inside an address, and a character a console would act on: neither is repeated from what git, gh or
#: the forge said.
_SIGN_IN_RE = re.compile(r"://[^/@\s]+@")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

Runner = Callable[..., "subprocess.CompletedProcess[str]"]
Say = Callable[[str], None]


class Stop(Exception):
    """The run ends here: ``code`` is the exit code and ``message`` what the person is told."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(code, message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Checked:
    """What ``--check``'s steps found.

    ``ruleset_id`` is the id of the one ruleset of the file's name, or ``None`` when the forge has none (a call that
    failed raises, and is never this ``None``). ``differs`` says the file and that ruleset differ, or that there is
    none. ``unreported`` holds the required contexts no check of the commit read has, in the file's order.
    ``uncompared`` says the file requires checks and the commit read had no run at all, so no name was compared:
    ``--apply`` stops on it as on an unreported one (#464)."""

    ruleset_id: int | None
    differs: bool
    unreported: tuple[str, ...]
    uncompared: bool = False
    #: An automated-review rule in the file or in force on the default branch (0.15.4): exit 1.
    automated_review: bool = False


# -------------------------------------------------------------------------
# running git and gh
def run_ended(
    argv: list[str], *, input: str | None, timeout: float, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    """Run ``argv`` in a process group of its own, with ``input`` on its standard input (nothing when ``None``), and
    give its exit code and what it wrote, as UTF-8 text.

    :raises subprocess.TimeoutExpired: it did not finish in ``timeout`` seconds; its whole process tree was ended
        first.
    :raises OSError: the program could not start (``FileNotFoundError`` when it is not installed)."""
    process = pt.start(
        argv,
        stdin=subprocess.DEVNULL if input is None else subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    try:
        out, said = process.communicate(input, timeout=timeout)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):  # the child is in its own group: Ctrl-C does not reach it
        pt.end(process)
        raise
    return subprocess.CompletedProcess(argv, process.returncode, out, said)


def _call(run: Runner, argv: list[str], input: str | None = None) -> subprocess.CompletedProcess[str]:
    """``argv`` run through ``run`` with the timeout, and ``gh`` told never to ask a question."""
    _LOGGER.info(f"running {' '.join(argv)}")
    # An inherited GIT_DIR or GIT_WORK_TREE would make `git -C <root>` answer for another repository (#464).
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")}
    return run(argv, input=input, timeout=TIMEOUT, env={**env, "GH_PROMPT_DISABLED": "1"})


def _git(run: Runner, root: Path, what: str, *args: str) -> str:
    """What git under ``root`` answers to ``args``; ``Stop`` (exit 2) when it cannot run, is slow or fails.

    :param what: what was being read, for the message."""
    try:
        done = _call(run, ["git", "-C", str(root), *args])
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Stop(2, f"cannot read {what}: git could not run or did not answer ({e})") from e
    if done.returncode != 0:
        said = _plain(done.stderr) or f"git exited {done.returncode} and said nothing"
        raise Stop(2, f"cannot read {what}: {said}")
    return done.stdout


def _plain(said: str) -> str:
    """What a program said, safe to print: no sign-in from an address, and no control character but a line break."""
    return _CONTROL_RE.sub("?", _SIGN_IN_RE.sub("://***@", said.replace("\r\n", "\n"))).strip()


def _quoted(name: object) -> str:
    """A name the forge or the file gave, as it is printed: in backticks, with anything a console would act on
    written as an escape."""
    return f"`{_text(name)[1:-1] if isinstance(name, str) else _text(name)}`"


def _is_network_fault(done: subprocess.CompletedProcess[str]) -> bool:
    return not _HTTP_RE.search(done.stderr) and bool(_NETWORK_RE.search(done.stderr))


def _gh(run: Runner, args: list[str], *, write: str | None = None) -> str:
    """What ``gh`` answers to ``args``, with ``write`` (a body) on its standard input when given.

    A read that times out or meets a network fault is tried once more; a write never is, since one that arrived and
    then timed out would be sent twice.

    :raises Stop: exit 2, "could not ask the forge", with the forge's own words: ``gh`` could not run, did not
        answer, or exited non-zero. Never an empty answer in place of a failure.
    """
    argv = ["gh", *args]
    shown = " ".join(argv[:4])
    for attempt in (1, 2):
        last = write is not None or attempt == 2
        try:
            done = _call(run, argv, write)
        except subprocess.TimeoutExpired as e:
            if not last:
                _LOGGER.info(f"{shown} did not answer in {TIMEOUT} seconds: asking once more")
                continue
            arrived = ". It was not sent again, and it may have arrived: run --check" if write is not None else ""
            raise Stop(2, f"could not ask the forge ({shown}): gh did not answer in {TIMEOUT} seconds{arrived}") from e
        except OSError as e:
            raise Stop(2, f"could not ask the forge ({shown}): cannot run gh: {e}") from e
        if done.returncode == 0:
            return done.stdout
        if not last and _is_network_fault(done):
            _LOGGER.info(f"{shown} met a network fault: asking once more")
            continue
        said = _plain(done.stderr) or f"gh exited {done.returncode} and said nothing"
        plan = (
            "\nThe forge speaks of a plan: this repository's plan may not offer rulesets."
            if _PLAN_RE.search(done.stderr)
            else ""
        )
        again = "\nIt was not sent again: run --check to see what the forge has." if write is not None else ""
        raise Stop(2, f"could not ask the forge ({shown}):\n{said}{plan}{again}")
    raise AssertionError("unreachable: the second attempt returns or raises")


def _api(run: Runner, path: str, *more: str, method: str | None = None, write: str | None = None) -> str:
    """``gh api`` of ``path`` on github.com: ``--hostname`` always, since it outranks ``GH_HOST``."""
    verb = ["-X", method] if method is not None else []
    return _gh(run, ["api", *verb, path, "--hostname", HOST, *more], write=write)


def _bad(what: str, answer: str) -> Stop:
    _LOGGER.info(f"the answer was: {answer[:500]!r}")
    return Stop(2, f"could not ask the forge: {what} (run with -v to see the answer)")


def _one_line(answer: str, what: str) -> str:
    lines = answer.split()
    if len(lines) != 1 or answer.strip() != lines[0]:
        raise _bad(f"its answer for {what} is not one word", answer)
    return lines[0]


# -------------------------------------------------------------------------
# the file
def read_file(root: Path) -> tuple[str, dict[str, Any]]:
    """The ruleset file under ``root``: its text (without a byte-order mark) and its content.

    :raises Stop: exit 1 when there is no file; exit 2, naming the fault, for a folder, a link to nothing, a link out
        of ``root``, a file that cannot be read, or one that is not a ruleset this tool can use.
    """
    path = root / RULESET
    try:
        kind = fc.path_kind(path)
        if kind == "missing":
            if fc.is_link(path):
                raise Stop(2, f"{RULESET} is a link to nothing")
            raise Stop(1, f"there is no {RULESET} under {root}: nothing says which checks a merge requires")
        if kind != "file":
            raise Stop(2, f"{RULESET} is not a file")
        if not path.resolve().is_relative_to(root.resolve()):
            raise Stop(2, f"{RULESET} is a link to a file outside the repository")
        raw = path.read_bytes()
    except OSError as e:
        raise Stop(2, f"cannot read {RULESET}: {e}") from e
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise Stop(2, f"{RULESET} is not UTF-8 ({e})") from e
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as e:  # a file nested deeply overflows the parser
        raise Stop(2, f"{RULESET} is not JSON ({e})") from e
    if not isinstance(data, dict):
        raise Stop(2, f"{RULESET} is not an object")
    if not isinstance(data.get("name"), str) or not data["name"].strip():
        raise Stop(2, f"{RULESET} has no name")
    if not isinstance(data.get("rules"), list):
        raise Stop(2, f"in {RULESET}, rules is not a list")
    lacking = [part for part in COMPARED if part not in data]
    if lacking:
        raise Stop(
            2,
            f"{RULESET} has no {' and no '.join(lacking)}: the forge would fill it in, and the two could never be "
            'compared (for nobody able to bypass, write "bypass_actors": [])',
        )
    if not all(isinstance(rule, dict) for rule in data["rules"]):
        raise Stop(2, f"{RULESET} has a rule that is not an object")
    required_contexts(data)
    _LOGGER.info(f"read {path}: {len(data['rules'])} rules, named {data['name']!r}")
    return text, data


def required_contexts(data: dict[str, Any]) -> list[str]:
    """The contexts the file's ``required_status_checks`` rules require, in the file's order, each once.

    :raises Stop: exit 2 when such a rule is not in the shape the forge documents."""
    contexts: list[str] = []
    for rule in data["rules"]:
        if rule.get("type") != "required_status_checks":
            continue
        parameters = rule.get("parameters")
        checks = parameters.get("required_status_checks") if isinstance(parameters, dict) else None
        if not isinstance(checks, list) or not all(
            isinstance(check, dict) and isinstance(check.get("context"), str) and check["context"] for check in checks
        ):
            raise Stop(2, f"in {RULESET}, the required checks cannot be read: each is an object with a context")
        contexts += [check["context"] for check in checks if check["context"] not in contexts]
    return contexts


# -------------------------------------------------------------------------
# the repository
def parse_forge_remote(answer: str) -> tuple[str, str, str]:
    """The ``(host, owner, name)`` of a remote in one of its three forms, on any host; the host in lower case.

    :raises Stop: exit 2 for anything else: a port, a host that is not a host name, more or fewer than two parts, a
        part that starts with ``-``, more than one line. The address is not repeated: it may hold a sign-in.
    """
    url = answer.rstrip("\r\n")
    for pattern in _REMOTE_RES:
        match = pattern.fullmatch(url)
        if match is None:
            continue
        name = match["name"].removesuffix(".git")
        if name and len(name) <= NAME_MAX and name not in (".", "..") and not name.endswith(".git"):
            return match["host"].lower(), match["owner"], name
    raise Stop(2, "origin is not a remote in a form this reads (https, git@ or ssh://git@, then host/owner/name)")


def parse_remote(answer: str) -> tuple[str, str]:
    """The ``(owner, name)`` of a github.com remote in one of its three forms: this tool writes rulesets, and speaks
    to github.com alone (#473).

    :raises Stop: exit 2 for anything else: another host, and whatever ``parse_forge_remote`` refuses.
    """
    try:
        host, owner, name = parse_forge_remote(answer)
    except Stop:
        host = owner = name = ""
    if host != HOST:
        raise Stop(2, f"origin is not a {HOST} remote: nothing can be checked here")
    return owner, name


def _at_the_top(run: Runner, root: Path) -> None:
    """``Stop`` (exit 2) when ``root`` is not the top of its repository: a folder inside another checkout would read
    the ruleset file here and the other's ``origin``, so ``--apply`` would change the other's ruleset (#464)."""
    top = _git(run, root, "the top of this repository", "rev-parse", "--show-toplevel").rstrip("\r\n")
    if os.path.normcase(Path(top).resolve()) != os.path.normcase(root.resolve()):
        raise Stop(2, f"{_text(str(root))} is not the top of a repository: git's top is {_text(top)}; pass that")


def repository(run: Runner, root: Path) -> tuple[str, str]:
    """The ``(owner, name)`` ``origin`` names; ``Stop`` (exit 2) when git cannot say, it is not on github.com, or
    ``root`` is not the top of its repository."""
    owner, name = parse_remote(_git(run, root, "this repository's origin", "remote", "get-url", "origin"))
    _at_the_top(run, root)
    _LOGGER.info(f"origin is {owner}/{name} on {HOST}")
    return owner, name


def forge_repository(run: Runner, root: Path) -> tuple[str, str, str]:
    """The ``(host, owner, name)`` ``origin`` names, on whichever host it is: for a tool that only reads the forge
    through ``gh`` with that host. ``Stop`` (exit 2) as ``repository`` stops, except for another host."""
    host, owner, name = parse_forge_remote(_git(run, root, "this repository's origin", "remote", "get-url", "origin"))
    _at_the_top(run, root)
    _LOGGER.info(f"origin is {owner}/{name} on {host}")
    return host, owner, name


# -------------------------------------------------------------------------
# the comparison
def _canonical(value: Any, key: str = "") -> Any:
    """``value`` with the two lists whose order means nothing sorted: ``rules`` by type, required checks by context."""
    if isinstance(value, dict):
        return {k: _canonical(v, k) for k, v in value.items()}
    if isinstance(value, list):
        items = [_canonical(item) for item in value]
        if key in ("rules", "required_status_checks"):
            by = "type" if key == "rules" else "context"
            items.sort(key=lambda item: (str(item.get(by)) if isinstance(item, dict) else "", _text(item)))
        return items
    return value


def _without_added(live: Any, ours: Any) -> Any:
    """The forge's ``rules`` without the fields it adds inside a rule's ``parameters``, wherever the file's rule of
    the same type does not set them. Anything not in that shape is given back as it is."""
    if not isinstance(live, list):
        return live
    mine = _named(ours, "type") or {}
    rules = []
    for rule in live:
        kind = rule.get("type") if isinstance(rule, dict) else None
        added = FORGE_ADDS_IN_PARAMETERS.get(kind) if isinstance(kind, str) else None
        if added and isinstance(rule.get("parameters"), dict):
            set_here = mine.get(kind, {}).get("parameters")
            kept = set_here if isinstance(set_here, dict) else {}
            parameters = {
                k: v
                for k, v in rule["parameters"].items()
                if k in kept or k not in added or _text(v) != _text(added[k])
            }
            rule = {**rule, "parameters": parameters}
        rules.append(rule)
    return rules


def _text(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


def _named(items: Any, key: str) -> dict[str, Any] | None:
    """``items`` by each one's ``key``, or ``None`` when they are not objects each with its own."""
    if not isinstance(items, list):
        return None
    names = [item.get(key) if isinstance(item, dict) else None for item in items]
    if not all(isinstance(name, str) for name in names) or len(set(names)) != len(names):
        return None
    return dict(zip(names, items, strict=True))


def _rule_lines(ours: Any, theirs: Any) -> list[str]:
    """The differences between two ``rules`` lists, in words where they can be put in words."""
    mine, live = _named(ours, "type"), _named(theirs, "type")
    if mine is None or live is None:
        return [f"rules differ: the file has {_text(ours)}; the forge has {_text(theirs)}"]
    lines = [f"the file has the rule {_quoted(name)}; the forge does not" for name in mine if name not in live]
    lines += [f"the forge has the rule {_quoted(name)}; the file does not" for name in live if name not in mine]
    for name in (n for n in mine if n in live and _text(mine[n]) != _text(live[n])):
        a, b = mine[name].get("parameters"), live[name].get("parameters")
        if name == "required_status_checks" and isinstance(a, dict) and isinstance(b, dict):
            wanted = _named(a.get("required_status_checks"), "context")
            there = _named(b.get("required_status_checks"), "context")
            if wanted is not None and there is not None:
                lines += [f"the file requires {_quoted(c)}; the forge does not" for c in wanted if c not in there]
                lines += [f"the forge requires {_quoted(c)}; the file does not" for c in there if c not in wanted]
                a = {k: v for k, v in a.items() if k != "required_status_checks" or set(wanted) == set(there)}
                b = {k: v for k, v in b.items() if k != "required_status_checks" or set(wanted) == set(there)}
        for key in sorted(set(a or {}) | set(b or {})) if isinstance(a, dict) and isinstance(b, dict) else ():
            if _text(a.get(key)) != _text(b.get(key)):
                lines.append(
                    f"the rule {_quoted(name)} differs in {_text(key)[1:-1]}: the file has {_text(a.get(key))}; "
                    f"the forge has {_text(b.get(key))}"
                )
        if not (isinstance(a, dict) and isinstance(b, dict)) or {k for k in mine[name] if k != "parameters"} != {
            k for k in live[name] if k != "parameters"
        }:
            lines.append(
                f"the rule {_quoted(name)} differs: the file has {_text(mine[name])}; the forge has {_text(live[name])}"
            )
    return lines


def differences(ours: dict[str, Any], live: dict[str, Any]) -> tuple[list[str], list[str]]:
    """The file compared with the forge's ruleset on ``COMPARED``: one line a differing part, and the notes.

    A note is said and is not a difference: the forge's answer lacks ``bypass_actors`` (a reader who is not an admin
    may not be shown them), so that part was not compared."""
    lines: list[str] = []
    notes: list[str] = []
    for part in COMPARED:
        if part == "bypass_actors" and part not in live:
            notes.append("the forge's answer has no bypass_actors (this sign-in may not be shown them): not compared")
            continue
        mine = _canonical(ours.get(part), part)
        theirs = _canonical(live.get(part), part)
        if part == "rules":
            theirs = _without_added(theirs, mine)
        if _text(mine) == _text(theirs):  # as text: to Python, false equals 0 and 5 equals 5.0
            continue
        if part == "rules":
            lines += _rule_lines(mine, theirs) or [
                f"rules differ: the file has {_text(mine)}; the forge has {_text(theirs)}"
            ]
        else:
            lines.append(f"{part} differs: the file has {_text(mine)}; the forge has {_text(theirs)}")
    return lines, notes


# -------------------------------------------------------------------------
# asking the forge
def find_ruleset(run: Runner, repo: str, name: str) -> int | None:
    """The id of the repository's one ruleset named ``name``, or ``None`` when the forge lists none of that name.

    :raises Stop: exit 2 when the forge could not be asked, answered something else, or lists more than one."""
    answer = _api(run, f"repos/{repo}/rulesets?includes_parents=false", "--paginate", "--jq", LIST_JQ)
    ids: list[int] = []
    for line in answer.splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError as e:
            raise _bad("its list of rulesets is not JSON", answer) from e
        if (
            not isinstance(item, dict)
            or type(item.get("id")) is not int  # a bool is an int to isinstance
            or not isinstance(item.get("name"), str)
        ):
            raise _bad("its list of rulesets has an item without an id and a name", answer)
        if item["name"] == name:
            ids.append(item["id"])
    if len(ids) > 1:
        listed = ", ".join(str(i) for i in ids)
        raise Stop(
            2, f'{repo} has {len(ids)} rulesets named "{name}" (ids {listed}): this tool cannot say which is meant'
        )
    _LOGGER.info(f"{repo}: the ruleset named {name!r} is {ids[0] if ids else 'not there'}")
    return ids[0] if ids else None


def read_ruleset(run: Runner, repo: str, ruleset_id: int) -> dict[str, Any]:
    """The ruleset ``ruleset_id`` as the forge gives it; ``Stop`` (exit 2) when it could not be read (gone since it
    was listed, too) or is not a ruleset."""
    answer = _api(run, f"repos/{repo}/rulesets/{ruleset_id}")
    try:
        data = json.loads(answer)
    except ValueError as e:
        raise _bad(f"ruleset {ruleset_id} is not JSON", answer) from e
    if not isinstance(data, dict) or not isinstance(data.get("rules"), list):
        raise _bad(f"ruleset {ruleset_id} has no rules", answer)
    if data.get("id") != ruleset_id or type(data.get("id")) is not int:
        raise _bad(f"asked for ruleset {ruleset_id}, it gave another", answer)
    return data


def commit_to_compare(run: Runner, root: Path, repo: str) -> tuple[str, str]:
    """The commit whose checks are read, and what it is in words: the head of the open pull request of the branch in
    hand, or else the head of the default branch.

    :raises Stop: exit 2 when git or the forge could not say."""
    default = _one_line(_api(run, f"repos/{repo}", "--jq", ".default_branch"), "the default branch")
    branch = _git(run, root, "the branch in hand", "branch", "--show-current").strip()
    if branch and branch != default:
        answer = _gh(
            run,
            ["pr", "list", "-R", f"{HOST}/{repo}", "--head", branch, "--state", "open", "--limit", "100"]
            + ["--json", "number,headRefOid,headRepositoryOwner,headRepository"],
        )
        try:
            pulls = json.loads(answer)
        except ValueError as e:
            raise _bad("its list of pull requests is not JSON", answer) from e
        if not isinstance(pulls, list) or not all(
            isinstance(pull, dict)
            and type(pull.get("number")) is int
            and isinstance(pull.get("headRefOid"), str)
            and _SHA_RE.fullmatch(pull["headRefOid"])
            and isinstance(pull.get("headRepositoryOwner"), dict)
            and isinstance(pull["headRepositoryOwner"].get("login"), str)
            and isinstance(pull.get("headRepository"), dict)
            and isinstance(pull["headRepository"].get("name"), str)
            for pull in pulls
        ):
            raise _bad(
                "its list of pull requests has an item without a number, a head commit and a head repository", answer
            )
        # --head matches a branch name in any fork: only this repository's own branch is the branch in hand (#464)
        ours = [
            pull
            for pull in pulls
            if f"{pull['headRepositoryOwner']['login']}/{pull['headRepository']['name']}".lower() == repo.lower()
        ]
        if len(ours) > 1:
            numbers = ", ".join(f"#{pull['number']}" for pull in ours)
            raise Stop(2, f"{branch} has {len(ours)} open pull requests ({numbers}): cannot tell which commit to read")
        if ours:
            return ours[0]["headRefOid"], f"the pull request #{ours[0]['number']}"
    sha = _one_line(_api(run, f"repos/{repo}/commits/{quote(default, safe='')}", "--jq", ".sha"), "its head commit")
    if not _SHA_RE.fullmatch(sha):
        raise _bad("the default branch's head is not a commit id", sha)
    return sha, "the default branch"


def check(run: Runner, root: Path, data: dict[str, Any], repo: str, say: Say, *, hint: bool = True) -> Checked:
    """``--check``'s steps, each said through ``say`` as it finds something: the ruleset of the file's name, its
    comparison with the file, and whether each required check has reported on the commit read. Every step runs.
    ``hint`` adds how to make an absent ruleset, which ``--apply`` has no need to be told.

    :raises Stop: exit 2 when a step could not tell."""
    name = data["name"]
    ruleset_id = find_ruleset(run, repo, name)
    if ruleset_id is None:
        make = f". To make it: {_APPLY}" if hint else ""
        say(f"no ruleset named {_text(name)} on {repo}: nothing requires a CI leg before a merge{make}")
        differs = True
    else:
        lines, notes = differences(data, read_ruleset(run, repo, ruleset_id))
        for line in [*lines, *notes]:
            say(line)
        differs = bool(lines)
    contexts = required_contexts(data)
    unreported: list[str] = []
    uncompared = False
    if contexts:
        sha, where = commit_to_compare(run, root, repo)
        answer = _api(run, f"repos/{repo}/commits/{sha}/check-runs", "--paginate", "--jq", RUNS_JQ)
        # A name is compared exactly as the forge gives it: `ubuntu-latest ` is not `ubuntu-latest`.
        names = {line.removesuffix("\r") for line in answer.split("\n")} - {""}
        _LOGGER.info(f"{where} at {sha}: {len(names)} check names")
        if not names:
            say(f"no CI run on {sha[:7]} yet: the legs were not compared")
            uncompared = True
        for context in (c for c in contexts if names and c not in names):
            unreported.append(context)
            say(
                f"{_quoted(context)} is required and {where} at {sha[:7]} has no check of that name: "
                "with this ruleset on, such a commit cannot merge"
            )
    automated = review_rules(run, data, repo, say)
    return Checked(ruleset_id, differs, tuple(unreported), uncompared, automated)


def _review_rules_in(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in data.get("rules", []) if isinstance(r, dict) and r.get("type") == AUTOMATED_REVIEW_RULE]


def review_rules(run: Runner, data: dict[str, Any], repo: str, say: Say) -> bool:
    """Whether an automated-review rule is in the file or in force on the default branch, each one said.

    :raises Stop: exit 2 when the forge cannot give the branch's rules."""
    found = False
    if _review_rules_in(data):
        say(
            f"{RULESET} has a rule of type {AUTOMATED_REVIEW_RULE}, which asks the automated review on every pull "
            "request: remove it; a review is asked for by tools/review_policy.py request"
        )
        found = True
    default = _one_line(_api(run, f"repos/{repo}", "--jq", ".default_branch"), "the default branch")
    answer = _api(run, f"repos/{repo}/rules/branches/{quote(default, safe='')}", "--paginate")
    pages, at, decoder = [], 0, json.JSONDecoder()  # --paginate prints one array a page, back to back
    try:
        while answer[at:].strip():
            at += len(answer[at:]) - len(answer[at:].lstrip())
            page, at = decoder.raw_decode(answer, at)
            pages.append(page)
    except ValueError as e:
        raise _bad("its rules for the default branch are not JSON", answer) from e
    if not pages:  # --paginate prints [] for no rules, so nothing at all is no answer
        raise _bad("it gave no answer for the default branch's rules", answer)
    rules = [r for page in pages for r in (page if isinstance(page, list) else [None])]
    if not all(isinstance(r, dict) for r in rules):
        raise _bad("its rules for the default branch are not a list of rules", answer)
    for rule in rules:
        if rule.get("type") == AUTOMATED_REVIEW_RULE:
            say(
                f"a rule of type {AUTOMATED_REVIEW_RULE} is in force on {_quoted(default)}: ruleset "
                f"{_text(rule.get('ruleset_id'))} from {_text(rule.get('ruleset_source'))}; "
                "remove it there (a person's step)"
            )
            found = True
    return found


def _confirmed(repo: str, stdin: TextIO | None, say: Say) -> bool:
    """Whether a person typed ``repo`` exactly, on a terminal."""
    try:
        asked = stdin is not None and stdin.isatty()
    except (OSError, ValueError):  # a closed stream raises ValueError
        asked = False
    if stdin is None or not asked:
        say("standard input is not a terminal, so nobody can be asked: nothing was sent")
        return False
    say(f"To send this to {repo}, type the repository's name ({repo}) and press Enter:")
    try:
        typed = stdin.readline()
    except (OSError, ValueError) as e:
        say(f"the terminal could not be read ({e}): nothing was sent")
        return False
    if typed.rstrip("\r\n") != repo:
        say(f"that is not {repo}: nothing was sent")
        return False
    return True


def apply(
    run: Runner,
    root: Path,
    text: str,
    data: dict[str, Any],
    repo: str,
    say: Say,
    *,
    stdin: TextIO | None,
    yes: bool,
    force: bool,
) -> int:
    """``--apply``: ``--check``'s steps, then the file sent to the forge and read back; the exit code.

    :raises Stop: exit 2 when a step could not tell, or the forge refused the write."""
    if _review_rules_in(data):
        say(
            f"nothing was sent: {RULESET} has a rule of type {AUTOMATED_REVIEW_RULE}, which asks the automated review "
            "on every pull request. Remove it from the file first"
        )
        return 1
    found = check(run, root, data, repo, say, hint=False)
    if (found.unreported or found.uncompared) and not force:
        say(
            "nothing was sent: a required check that never reports blocks every merge. Correct the name in "
            f"{RULESET}; or, where the name is right and its run has not been made yet, pass --force"
        )
        return 1
    if not found.differs:
        say(f'the ruleset "{data["name"]}" is in place on {repo}: nothing to send')
        return 0
    say(f"the ruleset to send to {repo}:\n{text.rstrip()}")
    if not yes and not _confirmed(repo, stdin, say):
        return 1
    if found.ruleset_id is None:
        answer = _api(run, f"repos/{repo}/rulesets", "--input", "-", method="POST", write=text)
    else:
        answer = _api(run, f"repos/{repo}/rulesets/{found.ruleset_id}", "--input", "-", method="PUT", write=text)
    try:
        sent = json.loads(answer)
    except ValueError:
        sent = None
    if not isinstance(sent, dict) or type(sent.get("id")) is not int:
        _LOGGER.info(f"the answer to the write was: {answer[:500]!r}")
        raise Stop(2, "the forge accepted the ruleset and its answer has no id to read it back by: run --check")
    if found.ruleset_id is not None and sent["id"] != found.ruleset_id:
        raise Stop(
            2,
            f"the forge was sent ruleset {found.ruleset_id} and answered with ruleset {sent['id']}: run --check",
        )
    lines, notes = differences(data, read_ruleset(run, repo, sent["id"]))
    for line in notes:
        say(line)
    if lines:
        say(f"the forge accepted the ruleset and gives back something else (ruleset {sent['id']}):")
        for line in lines:
            say(line)
        return 1
    say(f'the ruleset "{data["name"]}" is in place on {repo} (ruleset {sent["id"]})')
    return 0


# -------------------------------------------------------------------------
# the run
def main(
    argv: list[str] | None = None,
    run: Runner = run_ended,
    *,
    stdin: TextIO | None = sys.stdin,
    which: Callable[[str], str | None] = shutil.which,
) -> int:
    for stream in (sys.stdout, sys.stderr):  # a ruleset's name may hold what this console cannot encode
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="compare the file with the forge (the default)")
    mode.add_argument("--apply", action="store_true", help="send the file to the forge: a person, never an agent")
    mode.add_argument("--print", action="store_true", dest="show", help="print the file and where to import it")
    parser.add_argument("--yes", action="store_true", help="with --apply: do not ask for the repository's name")
    parser.add_argument("--force", action="store_true", help="with --apply: go past a required check not yet reported")
    parser.add_argument("--root", type=Path, default=ROOT, help="the repository (default: this one)")
    parser.add_argument("-v", "--verbose", action="store_true", help="log what was read and asked to standard error")
    args = parser.parse_args(argv)
    if (args.yes or args.force) and not args.apply:
        parser.error("--yes and --force go with --apply")
    log_setup.configure(args.verbose)
    prefix = "apply" if args.apply else "check"

    def say(line: str) -> None:
        print(f"{prefix}: {line}")

    try:
        text, data = read_file(args.root)
        if args.show:
            print(text, end="" if text.endswith("\n") else "\n")
            print(_IMPORT)
            return 0
        owner, name = repository(run, args.root)
        if which("gh") is None:
            raise Stop(2, "gh is not on the path: install the GitHub command line and sign in (gh auth login)")
        repo = f"{owner}/{name}"
        if args.apply:
            return apply(run, args.root, text, data, repo, say, stdin=stdin, yes=args.yes, force=args.force)
        found = check(run, args.root, data, repo, say)
        if found.differs or found.unreported or found.automated_review:
            return 1
        say(f'the ruleset "{data["name"]}" is in place on {repo}')
        return 0
    except Stop as e:
        if e.code == 1:
            print(f"{'print' if args.show else prefix}: {e.message}")
        else:
            print(f"{'print' if args.show else prefix}: {e.message}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
