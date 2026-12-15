"""
Framework: start a command so that every process under it can be ended together, and end them.
Package: tools/process_tree

A command run with a time limit may start processes of its own: git starts helpers, and on Windows a program is
often a wrapper that starts the real one. Ending the first process alone leaves the rest running and holding its
pipes. ``start`` gives the command a group of its own, and ``end`` ends the group:

* on POSIX, a session of its own, and the group is killed;
* on Windows, a process group and a job object. Ending the job ends every process in it, a grandchild whose parent
  already exited and one started a moment before included. A walk of the tree by parent (``taskkill /T``) reads the
  tree once and misses both (issue 520); it is used only when a job cannot be made.

The command starts suspended and is put in its job before it runs, so nothing it starts is born outside the job: a
wrapper such as a virtual environment's ``python.exe`` starts the real program at once, sooner than a job assigned
after the start could catch it.
"""

from __future__ import annotations

import ctypes
import logging as _logging
import os
import subprocess
import weakref
from typing import Any

_MODULE_NAME = "tools.process_tree"
__version__ = "0.1.0"
__updated__ = "2026-12-13"
_LOGGER = _logging.getLogger(_MODULE_NAME)

#: Each started process's job, on Windows; a process with none is ended by the walk.
_JOBS: weakref.WeakKeyDictionary[subprocess.Popen[Any], int] = weakref.WeakKeyDictionary()

_CREATE_SUSPENDED = 0x00000004


def _kernel32() -> Any:
    """Windows' kernel32, with the calls this module makes typed."""
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    calls = {
        "CreateJobObjectW": ((ctypes.c_void_p, wintypes.LPCWSTR), wintypes.HANDLE),
        "AssignProcessToJobObject": ((wintypes.HANDLE, wintypes.HANDLE), wintypes.BOOL),
        "TerminateJobObject": ((wintypes.HANDLE, wintypes.UINT), wintypes.BOOL),
        "CloseHandle": ((wintypes.HANDLE,), wintypes.BOOL),
    }
    for name, (argtypes, restype) in calls.items():
        getattr(k, name).argtypes = argtypes
        getattr(k, name).restype = restype
    return k


def _ntdll() -> Any:
    """Windows' ntdll, with ``NtResumeProcess`` typed: it returns an ``NTSTATUS``, 0 for success."""
    from ctypes import wintypes

    n = ctypes.WinDLL("ntdll")
    n.NtResumeProcess.argtypes = (wintypes.HANDLE,)
    n.NtResumeProcess.restype = ctypes.c_long
    return n


def _resume(process: subprocess.Popen[Any]) -> None:
    """Resume the suspended ``process`` through its own handle.

    ``NtResumeProcess`` is not in the documented Win32 API, but it has been stable since Windows XP, and psutil
    resumes a process with it. The documented way, a Toolhelp snapshot to find the thread, lists every thread on
    the machine: about 100 ms on each command started, on a busy machine.

    :raises OSError: the process could not be resumed."""
    status = _ntdll().NtResumeProcess(int(process._handle))  # type: ignore[attr-defined]
    if status != 0:
        raise OSError(f"could not resume {process.pid}: NtResumeProcess returned 0x{status & 0xFFFFFFFF:08X}")


def _contain(k: Any, process: subprocess.Popen[Any]) -> None:
    """Put the suspended ``process`` in a job of its own; on a failure, warn and leave it out (the walk ends it).

    The job has no limit, not even ending its processes when its handle closes: a helper a command leaves running
    on purpose when it finishes in time (git's background maintenance) is not ended by this. A failure is a warning,
    not a debug line: without a job, ending the command misses processes, as in issue 520."""
    job = k.CreateJobObjectW(None, None)
    if not job:
        _LOGGER.warning(f"no job for {process.pid}: CreateJobObject failed ({ctypes.get_last_error()})")
        return
    if not k.AssignProcessToJobObject(job, int(process._handle)):  # type: ignore[attr-defined]
        _LOGGER.warning(f"no job for {process.pid}: AssignProcessToJobObject failed ({ctypes.get_last_error()})")
        k.CloseHandle(job)
        return
    _JOBS[process] = job
    weakref.finalize(process, k.CloseHandle, job)


def start(argv: list[str], **kwargs: Any) -> subprocess.Popen[Any]:
    """``subprocess.Popen(argv, **kwargs)`` in a group of its own (and, on Windows, a job), for ``end``.

    :raises OSError: the program could not start (``FileNotFoundError`` when it is not installed), or, on Windows,
        could not be resumed after it was put in its job. Whatever is raised after the command is made, a Ctrl-C
        included, ends it first: a suspended command left behind would hold its pipes for ever."""
    if os.name != "nt":
        return subprocess.Popen(argv, **kwargs, start_new_session=True)
    flags = kwargs.pop("creationflags", 0) | subprocess.CREATE_NEW_PROCESS_GROUP | _CREATE_SUSPENDED
    process = subprocess.Popen(argv, **kwargs, creationflags=flags)
    try:
        _contain(_kernel32(), process)
        _resume(process)
    except BaseException:
        end(process)
        raise
    return process


def _walk(process: subprocess.Popen[Any]) -> None:
    """End ``process``'s tree as it stands now: its group on POSIX, a walk by parent on Windows."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(process.pid)],
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=30,
                check=False,
            )
        else:
            os.killpg(process.pid, 9)  # SIGKILL, by number: signal.SIGKILL does not exist on Windows
    except (OSError, subprocess.TimeoutExpired) as e:
        _LOGGER.warning(f"could not end the process tree of {process.args[0]} ({process.pid}): {e}")


def end(process: subprocess.Popen[Any]) -> None:
    """End ``process`` and every process under it, then reap it. A tree already gone is not an error."""
    job = _JOBS.get(process)
    if job is None or not _kernel32().TerminateJobObject(job, 1):
        if job is not None:
            _LOGGER.warning(f"could not end the job of {process.args[0]} ({process.pid}): walking its tree instead")
        _walk(process)
    try:
        process.kill()
    except OSError:
        pass
    try:
        process.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        _LOGGER.warning(f"{process.args[0]} ({process.pid}) still holds its output after being ended")
