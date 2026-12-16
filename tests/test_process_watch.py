"""
Framework: tests of ``process_watch``, which says what a process the tests still see listed on Windows is (issue
475).
Package: tests/test_process_watch
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import process_watch as pw  # noqa: E402

pytestmark = pytest.mark.skipif(os.name != "nt", reason="a process's creation time and exit code are read on Windows")


@pytest.fixture
def sleeper():
    """A process that lives until the test ends it."""
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    yield process
    process.kill()
    process.wait()


def test_a_process_still_running_is_said_to_be_running(sleeper: subprocess.Popen) -> None:
    said = pw.describe(sleeper.pid, time.time() + 60)
    assert "still running" in said and "a reused id" not in said, said


def test_a_process_made_after_the_test_began_is_a_reused_id(sleeper: subprocess.Popen) -> None:
    """Nothing of a test's own is made after its tree was ended: a process made later at that id is another."""
    said = pw.describe(sleeper.pid, time.time() - 60)
    assert "a reused id" in said, said


def test_a_process_that_exited_but_is_held_open_is_said_to_have_exited(sleeper: subprocess.Popen) -> None:
    """An ended process stays openable while a handle to it is held: a process that ended after the wait gave up."""
    held = pw._open(sleeper.pid)
    assert held
    try:
        sleeper.kill()
        sleeper.wait()
        said = pw.describe(sleeper.pid, time.time() + 60)
    finally:
        ctypes.WinDLL("kernel32").CloseHandle(held)
    assert "exited with code 1" in said, said


def test_a_process_that_has_ended_is_never_said_to_be_running() -> None:
    """Once it has ended, its id is free (no process has it), still held open by something else on the machine for a
    moment (has exited: 40 in 500 with other processes being made, issue 475), or another process's (a reused id,
    made after it ended). Never still running."""
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    process._handle.Close()  # type: ignore[attr-defined]  # Popen holds its child open after the wait
    said = pw.describe(process.pid, time.time())
    assert any(case in said for case in ("no process has this id", "has exited", "a reused id")), said


class _Kernel:
    """A kernel32 whose calls fail as told: ``fails`` names the call that returns 0, with ``error`` set."""

    def __init__(self, fails: str, error: int) -> None:
        self.fails, self.error = fails, error

    def _answer(self, name: str, ok: object) -> object:
        if name == self.fails:
            ctypes.set_last_error(self.error)
            return 0
        return ok

    def OpenProcess(self, *args: object) -> object:  # noqa: N802  # the Windows API's names
        return self._answer("OpenProcess", 1234)

    def GetProcessTimes(self, *args: object) -> object:  # noqa: N802
        return self._answer("GetProcessTimes", 1)

    def GetExitCodeProcess(self, *args: object) -> object:  # noqa: N802
        return self._answer("GetExitCodeProcess", 1)

    def CloseHandle(self, *args: object) -> object:  # noqa: N802
        return 1


@pytest.mark.parametrize(
    ("fails", "error", "said"),
    [
        ("OpenProcess", 87, "no process has this id"),
        ("OpenProcess", 5, "a process has this id, and reading it was refused (error 5)"),
        ("OpenProcess", 6, "cannot be opened (error 6)"),
        ("GetProcessTimes", 5, "its times cannot be read (error 5)"),
        ("GetExitCodeProcess", 5, "its exit code cannot be read (error 5)"),
    ],
)
def test_a_reading_that_fails_says_which_and_never_that_the_process_is_gone(
    monkeypatch: pytest.MonkeyPatch, fails: str, error: int, said: str
) -> None:
    """Only "no such id" (error 87) is an absence; a refusal, or another failure, is said as what it was."""
    monkeypatch.setattr(pw, "_kernel32", lambda: _Kernel(fails, error))
    got = pw.describe(4321, time.time())
    assert said in got, got
    if error != 87:
        assert "no process has this id" not in got, got


def test_off_windows_it_says_it_describes_on_windows_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pw, "os", type("Os", (), {"name": "posix"}))
    assert pw.describe(4321, time.time()) == "4321: described on Windows only"
