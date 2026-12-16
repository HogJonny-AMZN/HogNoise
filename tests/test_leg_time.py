"""
Framework: tests for tools/leg_time.py (CI says when a leg nears its time limit).
Package: tests/test_leg_time

``main`` is run with its clock, its environment and its output given, so no test waits and none reads the process's
own environment. That a workflow's step names its job's own limit is not tested here: a repository's workflow is
its own to shape, and the CI standard says to change the two numbers together.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import leg_time as lt  # noqa: E402

LIMIT = 25
START = 1_000_000


def run(
    capsys: pytest.CaptureFixture[str], elapsed: float, environ: dict[str, str] | None = None, *args: str
) -> tuple[int, str, str]:
    """Run ``main`` as a leg that started at ``START`` and ends ``elapsed`` seconds later; its code, out and err."""
    env = {"LEG_STARTED": str(START)} if environ is None else environ
    argv = list(args) or ["--limit-minutes", str(LIMIT)]
    code = lt.main(argv, now=lambda: START + elapsed, environ=env)
    out, err = capsys.readouterr()
    return code, out, err


# --------------------------------------------------------------------------- the verdict
def test_a_leg_well_inside_its_limit_says_its_time_and_warns_of_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, 10 * 60)
    assert code == 0
    assert "10.0 of its 25 minutes (40%)" in out
    assert "::warning" not in out


def test_a_leg_at_the_share_warns_with_its_time_and_what_to_do(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, lt.WARN_SHARE * LIMIT * 60)
    assert code == 0
    assert out.startswith("::warning title=Near its time limit::")
    assert f"{lt.WARN_SHARE * LIMIT:.1f} of its 25 minutes ({lt.WARN_SHARE:.0%})" in out
    assert "timeout-minutes" in out


def test_a_leg_a_second_under_the_share_does_not_warn(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = run(capsys, lt.WARN_SHARE * LIMIT * 60 - 1)
    assert "::warning" not in out


def test_a_leg_over_its_limit_still_warns_and_never_fails(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, 30 * 60)
    assert code == 0
    assert "::warning title=Near its time limit::" in out
    assert "30.0 of its 25 minutes (120%)" in out


# --------------------------------------------------------------------------- what cannot be told
@pytest.mark.parametrize(
    "value",
    [None, "", "abc", "-5", "1e9", " 12", "12 ", "1_000", "١٢٣", "0x10", "+12", "9" * 40],
    ids=lambda v: repr(v),
)
def test_a_start_that_is_not_a_time_is_said_and_never_read_as_a_time(
    capsys: pytest.CaptureFixture[str], value: str | None
) -> None:
    environ = {} if value is None else {"LEG_STARTED": value}
    code, out, _ = run(capsys, 60, environ)
    assert code == 0
    assert out.startswith("::warning title=Time not measured::")
    assert "minutes (" not in out


def test_a_start_after_now_is_not_read_as_a_time(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, -5)
    assert code == 0
    assert out.startswith("::warning title=Time not measured::")


def test_a_start_with_a_line_break_cannot_write_a_command_of_its_own(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = run(capsys, 60, {"LEG_STARTED": "1\n::error::forged"})
    assert out.count("\n") == 1
    assert "\n::error" not in out


@pytest.mark.parametrize("limit", ["0", "-1", "abc", "2.5", ""])
def test_a_limit_that_is_not_a_whole_number_of_minutes_is_refused(
    capsys: pytest.CaptureFixture[str], limit: str
) -> None:
    with pytest.raises(SystemExit) as raised:
        lt.main(["--limit-minutes", limit], now=lambda: START, environ={"LEG_STARTED": str(START)})
    assert raised.value.code == 2


def test_the_limit_is_required(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        lt.main([], now=lambda: START, environ={"LEG_STARTED": str(START)})
    assert raised.value.code == 2


# --------------------------------------------------------------------------- the job summary
def test_the_line_is_added_to_the_job_summary_when_there_is_one(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    summary = tmp_path / "summary.md"
    summary.write_text("before\n", encoding="utf-8")
    run(capsys, 10 * 60, {"LEG_STARTED": str(START), "GITHUB_STEP_SUMMARY": str(summary)})
    text = summary.read_text(encoding="utf-8")
    assert text.startswith("before\n")
    assert "10.0 of its 25 minutes (40%)" in text
    assert "::" not in text


def test_a_summary_that_cannot_be_written_is_said_and_the_leg_still_passes(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    code, out, err = run(capsys, 10 * 60, {"LEG_STARTED": str(START), "GITHUB_STEP_SUMMARY": str(tmp_path)})
    assert code == 0
    assert "10.0 of its 25 minutes" in out
    assert "GITHUB_STEP_SUMMARY could not be written" in err
    assert ascii(str(tmp_path)) in err
