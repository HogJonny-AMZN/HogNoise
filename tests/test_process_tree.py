"""
Framework: tests that a command run with a time limit is ended with every process under it, by each tool that runs
one (issue 520).
Package: tests/test_process_tree

Each runner is the tool's own, run on real processes. On Windows a walk of the tree by parent (``taskkill /T``)
reads the tree once, so it misses a grandchild whose parent already exited and one started after the walk read the
tree; these tests start both kinds and require them ended.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check_docs as cd  # noqa: E402
import framework_sync as fs  # noqa: E402
import process_tree as pt  # noqa: E402
import process_watch as pw  # noqa: E402
import records_only as ro  # noqa: E402
import render_streams as rs  # noqa: E402
import required_checks as rc  # noqa: E402
from pins import proven  # noqa: E402

# Every input of these tests is a managed file and they read nothing a repository wrote: where the lock says
# those files are the release's, the release has run them (Docs/standards/testing.md).
pytestmark = proven("tests/test_process_tree.py", "tests/process_watch.py")

#: Seconds before each runner's limit ends the child: room for its set-up under a loaded run (two Python starts in
#: a row, under 3 s seen with every core busy), with the grandchild's own time to live far beyond it.
LIMIT = 8


def _running(pids: list[int]) -> list[int]:
    """Those of ``pids`` still running: one listing of every process, so a long list is not one call each."""
    if os.name == "nt":
        listed = subprocess.run(["tasklist", "/NH", "/FO", "CSV"], capture_output=True, text=True, check=True).stdout
        found = {int(m) for m in re.findall(r'^"[^"]*","(\d+)"', listed, re.M)}
        return [pid for pid in pids if pid in found]
    return [pid for pid in pids if _alive_posix(pid)]


def _alive_posix(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:  # ended and not yet reaped still has an entry; gone between the two reads is gone (issue 546)
        return "zombie" not in Path(f"/proc/{pid}/status").read_text(encoding="utf-8").split("State:")[1].split("\n")[0]
    except FileNotFoundError:
        return False
    except (OSError, IndexError):
        return True


def _left(pids: list[int], ended: float) -> list[str]:
    """What each of ``pids`` still running after up to 10 s is (``process_watch.describe``, on Windows; ``ended``
    is when its tree was ended); each is then ended, so a failed run leaves nothing behind."""
    for _ in range(100):
        left = _running(pids)
        if not left:
            return []
        time.sleep(0.1)
    said = [pw.describe(pid, ended) if os.name == "nt" else str(pid) for pid in left]
    for pid in left:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, check=False)
        else:
            os.kill(pid, 9)
    return said


def _required_checks(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(subprocess.TimeoutExpired):
        rc.run_ended(argv, input=None, timeout=LIMIT, env=dict(os.environ))


def _render_streams(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rs.cd, "GIT_TIMEOUT", LIMIT)
    with pytest.raises(TimeoutError):
        rs.run(argv, None)


def _framework_sync(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    assert fs._run_bounded(argv, ROOT, dict(os.environ), LIMIT) is None


def _records_only(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ro, "GIT_TIMEOUT", LIMIT)
    with pytest.raises(subprocess.TimeoutExpired):
        ro.run_git(argv)


RUNNERS: dict[str, Callable[[list[str], pytest.MonkeyPatch], None]] = {
    "required_checks": _required_checks,
    "render_streams": _render_streams,
    "framework_sync": _framework_sync,
    "records_only": _records_only,
}
assert cd.GIT_TIMEOUT > LIMIT  # the limit set here is shorter than the real one, so it is the one met


@pytest.mark.parametrize("runner", sorted(RUNNERS))
def test_a_timeout_ends_a_grandchild_whose_parent_already_exited(
    runner: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The child's helper starts a grandchild and exits at once, as a wrapper or a detached helper does: the
    grandchild then has no parent in the tree, and the walk from the child cannot reach it."""
    note = tmp_path / "pid"
    helper = (
        "import subprocess, sys\n"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
        f"open({str(note)!r}, 'w').write(str(p.pid))\n"
    )
    child = (
        "import subprocess, sys, time\n"
        f"subprocess.run([sys.executable, '-c', {helper!r}], check=True)\n"
        "time.sleep(120)\n"
    )
    began = time.monotonic()
    RUNNERS[runner]([sys.executable, "-c", child], monkeypatch)
    ended = time.time()
    assert time.monotonic() - began < 60
    assert note.exists(), f"the helper had not started the grandchild in {LIMIT} s: the run was too slow"
    assert _left([int(note.read_text())], ended) == []


@pytest.mark.skipif(os.name != "nt", reason="the job, and the start that waits for it, are Windows'")
def test_the_command_has_not_run_when_it_is_put_in_its_job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A virtual environment's ``python.exe`` starts the real interpreter at once: a command that ran before it was
    put in its job could start a process outside the job, which ending the job then leaves running. Held for a
    second at the moment it is put in its job, the command must not have written its first line yet."""
    note = tmp_path / "ran"
    real = pt._contain
    seen: list[bool] = []

    def contain(*args: object) -> None:
        time.sleep(1)
        seen.append(note.exists())
        real(*args)

    monkeypatch.setattr(pt, "_contain", contain)
    process = pt.start([sys.executable, "-c", f"open({str(note)!r}, 'w').close()"], stdin=subprocess.DEVNULL)
    assert process.wait(timeout=60) == 0
    assert (seen, note.exists()) == ([False], True)  # not run while being contained, and run after


class _Kernel:
    """Windows' kernel32 with some calls replaced, the rest the real ones."""

    def __init__(self, real: object, **replaced: Callable[..., object]) -> None:
        self.real, self.replaced = real, replaced

    def __getattr__(self, name: str) -> object:
        return self.replaced[name] if name in self.replaced else getattr(self.real, name)


def _made(monkeypatch: pytest.MonkeyPatch) -> list[subprocess.Popen[bytes]]:
    """The processes ``pt.start`` makes from here on, kept so a test can look at one ``start`` did not return."""
    made: list[subprocess.Popen[bytes]] = []

    class Kept(subprocess.Popen):  # type: ignore[type-arg]
        def __init__(self, *args: object, **kwargs: object) -> None:
            super().__init__(*args, **kwargs)  # type: ignore[arg-type]
            made.append(self)

    monkeypatch.setattr(pt.subprocess, "Popen", Kept)
    return made


SLEEP = [sys.executable, "-c", "import time; time.sleep(120)"]
windows_only = pytest.mark.skipif(os.name != "nt", reason="the job, and the start that waits for it, are Windows'")


def _interrupted(*_: object) -> None:
    raise KeyboardInterrupt


def _broken(*_: object) -> None:
    raise RuntimeError("broken")


@windows_only
@pytest.mark.parametrize(
    ("where", "fake", "raised"),
    [
        ("_contain", _interrupted, KeyboardInterrupt),
        ("_contain", _broken, RuntimeError),
        ("_resume", _interrupted, KeyboardInterrupt),
    ],
)
def test_a_start_stopped_before_the_command_runs_ends_it(
    where: str, fake: Callable[..., None], raised: type[BaseException], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Anything raised between making the suspended command and resuming it, a Ctrl-C included, ends the command:
    left suspended, it would hold its pipes for ever, and in a group of its own no Ctrl-C reaches it."""
    made = _made(monkeypatch)
    monkeypatch.setattr(pt, where, fake)
    with pytest.raises(raised):
        pt.start(SLEEP, stdin=subprocess.DEVNULL)
    assert made[0].returncode is not None  # the command; a walk that ends it starts taskkill after it


@windows_only
def test_a_resume_that_fails_is_raised_and_the_command_ended(monkeypatch: pytest.MonkeyPatch) -> None:
    made = _made(monkeypatch)
    monkeypatch.setattr(pt, "_ntdll", lambda: _Kernel(None, NtResumeProcess=lambda handle: -1073741790))
    with pytest.raises(OSError, match="0xC0000022"):
        pt.start(SLEEP, stdin=subprocess.DEVNULL)
    assert made[0].returncode is not None  # the command; a walk that ends it starts taskkill after it


@windows_only
def test_a_start_does_not_list_every_thread_on_the_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """A snapshot of every thread costs about 100 ms on a busy machine, on every command a tool runs."""
    real = pt._kernel32()

    def listed(*_: object) -> None:
        raise AssertionError("a snapshot of every thread was taken")

    monkeypatch.setattr(pt, "_kernel32", lambda: _Kernel(real, CreateToolhelp32Snapshot=listed))
    process = pt.start([sys.executable, "-c", "pass"], stdin=subprocess.DEVNULL)
    assert process.wait(timeout=60) == 0


@windows_only
@pytest.mark.parametrize(("call", "answer"), [("CreateJobObjectW", None), ("AssignProcessToJobObject", 0)])
def test_a_command_with_no_job_is_warned_of_and_ended_by_the_walk(
    call: str, answer: object, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """With no job, only the walk ends the tree, and the walk misses processes (issue 520): that is said."""
    real = pt._kernel32()
    monkeypatch.setattr(pt, "_kernel32", lambda: _Kernel(real, **{call: lambda *_: answer}))
    with caplog.at_level("WARNING", logger=pt._MODULE_NAME):
        process = pt.start(SLEEP, stdin=subprocess.DEVNULL)
    assert process not in pt._JOBS
    assert any(f"{call.removesuffix('W')} failed" in r.getMessage() for r in caplog.records if r.levelname == "WARNING")
    pt.end(process)
    assert process.returncode is not None


@windows_only
def test_a_job_that_cannot_be_ended_is_warned_of_and_walked(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    process = pt.start(SLEEP, stdin=subprocess.DEVNULL)
    assert process in pt._JOBS
    real = pt._kernel32()
    monkeypatch.setattr(pt, "_kernel32", lambda: _Kernel(real, TerminateJobObject=lambda *_: 0))
    with caplog.at_level("WARNING", logger=pt._MODULE_NAME):
        pt.end(process)
    assert process.returncode is not None
    assert any("walking its tree instead" in r.getMessage() for r in caplog.records)


def test_a_timeout_ends_grandchildren_started_while_the_tree_is_ended(tmp_path: Path) -> None:
    """A child that starts a grandchild every few milliseconds, through the timeout and the ending: one started
    after a walk read the tree escapes it (issue 520, 20 of 20 runs of a probe, with no load)."""
    note = tmp_path / "pids"
    child = (
        "import subprocess, sys, time\n"
        f"f = open({str(note)!r}, 'a')\n"
        "while True:\n"
        "    p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
        "    f.write(f'{p.pid}\\n')\n"
        "    f.flush()\n"
        "    time.sleep(0.02)\n"
    )
    with pytest.raises(subprocess.TimeoutExpired):
        rc.run_ended([sys.executable, "-c", child], input=None, timeout=2, env=dict(os.environ))
    ended = time.time()
    pids = [int(x) for x in note.read_text().split()]
    assert pids, "the child started no grandchild in 2 s: the run was too slow"
    assert _left(pids, ended) == []
