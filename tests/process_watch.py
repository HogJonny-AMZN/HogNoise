"""
Framework: what a process the tests still see listed on Windows is, for a failure's message (issue 475).
Package: tests/process_watch

A test that waits for a process to end looks for its id with ``tasklist``, which matches the id alone. When the wait
fails under load, "still listed" cannot tell three things apart: the process itself, still running; the process
ended a moment after the wait gave up; or another process given the same id. ``describe`` says which,
from the process's exit code and its creation time against when the tree it was in was ended: nothing of
the test's own is made after that.
"""

from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes

#: ``PROCESS_QUERY_LIMITED_INFORMATION``: enough to read the times and the exit code of another user's process too.
_QUERY = 0x1000
#: What ``OpenProcess`` sets when no process has the id, and when one has it but may not be read.
_ERROR_INVALID_PARAMETER = 87
_ERROR_ACCESS_DENIED = 5
#: The exit code a process still running reports.
_STILL_ACTIVE = 259
#: Seconds between the Windows epoch (1601) and the Unix one (1970).
_EPOCH_GAP = 11_644_473_600


def _kernel32() -> ctypes.WinDLL:
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.GetProcessTimes.argtypes = (wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4))
    k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    return k


def _open(pid: int) -> int | None:
    """A handle to ``pid`` that may read its times and exit code, or ``None``; the caller closes it."""
    return _kernel32().OpenProcess(_QUERY, False, pid) or None


def describe(pid: int, ended: float) -> str:
    """What ``pid`` is now, for a failure's message: ``ended`` is when its tree was ended, as ``time.time()``.

    Never raises: a reading that fails is said as such."""
    if os.name != "nt":
        return f"{pid}: described on Windows only"
    k = _kernel32()
    handle = _open(pid)
    if handle is None:
        error = ctypes.get_last_error()
        if error == _ERROR_INVALID_PARAMETER:
            return f"{pid}: no process has this id"
        if error == _ERROR_ACCESS_DENIED:  # an unreadable process is not a missing one
            return f"{pid}: a process has this id, and reading it was refused (error {error})"
        return f"{pid} cannot be opened (error {error})"
    try:
        made, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
        code = wintypes.DWORD()
        if not k.GetProcessTimes(handle, *(ctypes.byref(t) for t in (made, exited, kernel, user))):
            return f"{pid}: its times cannot be read (error {ctypes.get_last_error()})"
        if not k.GetExitCodeProcess(handle, ctypes.byref(code)):
            return f"{pid}: its exit code cannot be read (error {ctypes.get_last_error()})"
    finally:
        k.CloseHandle(handle)
    at = ((made.dwHighDateTime << 32) | made.dwLowDateTime) / 10_000_000 - _EPOCH_GAP
    when = f"made {at - ended:+.1f} s from the end of its tree, {time.time() - at:.1f} s ago"
    if at > ended:
        state = "still running" if code.value == _STILL_ACTIVE else f"exited with code {code.value}"
        return f"{pid} is a reused id: another process, {when}, {state}"
    if code.value == _STILL_ACTIVE:
        return f"{pid} is still running, {when}"
    # tasklist stops listing a process once it has ended, a handle to it held or not (measured for issue 475)
    return f"{pid} has exited with code {code.value}, {when}: it ended after the wait for it gave up"
