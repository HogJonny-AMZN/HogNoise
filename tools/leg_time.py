"""
Framework: says how much of its time limit a CI leg used, and warns when it nears the limit.
Package: tools/leg_time

A leg that passes says nothing about how close it came to its ``timeout-minutes``, and a leg that reaches it is
cancelled mid-run, which the tests report as an interrupt and not as "too slow". The job's first step writes the time
it started, in whole seconds since the epoch, to ``LEG_STARTED``; this tool runs as its last step and prints how many
of the job's minutes the leg used. At ``WARN_SHARE`` of the limit or more it prints the line as a warning the forge
shows on the run, so a limit is raised, or the job made faster, before a run is cancelled.

It never fails the leg: the time is a signal, and the leg's own steps decide whether it passed. A start it cannot read
(missing, not whole seconds, after now) is said, as a warning of its own, and never read as a time. The line is also
added to the job's summary when ``GITHUB_STEP_SUMMARY`` names a file.

Run standalone (exit code 0 whatever the time; 2 for a limit that is not a whole number of minutes above zero)::

    uv run python tools/leg_time.py --limit-minutes 25
"""

from __future__ import annotations

import argparse
import logging as _logging
import os
import re
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path

# -------------------------------------------------------------------------
# module global scope
_MODULE_NAME = "tools.leg_time"
__version__ = "0.1.0"
__updated__ = "2026-12-14"
_LOGGER = _logging.getLogger(_MODULE_NAME)

#: The share of the limit at which the line becomes a warning.
WARN_SHARE = 0.8
#: The variable the job's first step writes its start to.
STARTED = "LEG_STARTED"
#: Whole seconds since the epoch, in ASCII digits: a sign, a blank, an exponent or another script's digits is not one.
_SECONDS_RE = re.compile(r"[0-9]{1,12}", re.ASCII)
#: The most characters of an unreadable start that reach the job's log.
_SHOWN_MAX = 40
# -------------------------------------------------------------------------


def _minutes(text: str) -> int:
    """A whole number of minutes above zero, for argparse."""
    if not re.fullmatch(r"[0-9]{1,4}", text, re.ASCII) or int(text) == 0:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number of minutes above zero")
    return int(text)


def started(environ: Mapping[str, str]) -> tuple[int | None, str]:
    """The leg's start in seconds since the epoch, or ``None`` and why it cannot be read."""
    value = environ.get(STARTED)
    if value is None:
        return None, f"{STARTED} is not set"
    if not _SECONDS_RE.fullmatch(value):
        return None, f"{STARTED} is {ascii(value[:_SHOWN_MAX])}, not whole seconds"
    return int(value), ""


def verdict(start: int | None, why: str, now: float, limit: int) -> tuple[str, str]:
    """The line for the log, and the plain line for the summary (empty when nothing was measured)."""
    if start is None:
        return f"::warning title=Time not measured::{why}: this leg's time against its limit is not known", ""
    elapsed = now - start
    if elapsed < 0:
        return f"::warning title=Time not measured::{STARTED} is after now: this leg's time is not known", ""
    plain = f"this leg took {elapsed / 60:.1f} of its {limit} minutes ({elapsed / (limit * 60):.0%})"
    if elapsed >= WARN_SHARE * limit * 60:
        advice = "raise timeout-minutes, or make the job faster, before a run is cancelled at the limit"
        return f"::warning title=Near its time limit::{plain}: {advice}", plain
    return plain, plain


def main(
    argv: list[str] | None = None,
    now: Callable[[], float] = time.time,
    environ: Mapping[str, str] | None = None,
) -> int:
    """Print the leg's time against its limit, as a warning near it; add it to the job's summary. Always 0."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit-minutes", type=_minutes, required=True, help="the job's timeout-minutes")
    args = parser.parse_args(argv)
    env = os.environ if environ is None else environ
    start, why = started(env)
    line, plain = verdict(start, why, now(), args.limit_minutes)
    print(line)
    summary = env.get("GITHUB_STEP_SUMMARY")
    if plain and summary:
        try:
            with Path(summary).open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(plain + "\n")
        except OSError as error:
            print(
                f"leg time: GITHUB_STEP_SUMMARY could not be written: {ascii(summary)} ({type(error).__name__})",
                file=sys.stderr,
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
