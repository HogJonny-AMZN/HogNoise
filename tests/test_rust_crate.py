"""The gate's way in to the Rust crate (the Rust port's spec, R5).

``tools/check.py``'s stages are the template's, so the Rust tests reach ``make check`` and both required CI legs
through this test: it runs ``cargo fmt``, ``cargo clippy`` and ``cargo test`` in both profiles from the repository's
root. Without ``cargo`` it skips locally, and fails where ``CI`` is set: CI never skips the Rust tests.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

COMMANDS: tuple[tuple[str, ...], ...] = (
    ("cargo", "fmt", "--check"),
    ("cargo", "clippy", "--all-targets", "--locked", "--", "-D", "warnings"),
    ("cargo", "test", "--locked"),
    ("cargo", "test", "--release", "--locked"),
)


def run_the_crate(root: Path = ROOT) -> list[str]:
    """Run each of ``COMMANDS`` from ``root``, in order, and return the commands run.

    Skips when ``cargo`` is not on ``PATH`` and ``CI`` is not set; fails, naming the command and its output, on a
    nonzero exit, on a ``cargo`` that cannot be started, and on a missing ``cargo`` where ``CI`` is set.
    """
    if shutil.which("cargo") is None:
        if os.environ.get("CI"):
            pytest.fail("cargo not on PATH, and CI is set: CI never skips the Rust tests")
        pytest.skip("cargo not on PATH")
    ran: list[str] = []
    for argv in COMMANDS:
        command = " ".join(argv)
        try:
            result = subprocess.run(
                argv, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
            )
        except OSError as exc:
            pytest.fail(f"{command}: could not start ({exc})")
        if result.returncode != 0:
            pytest.fail(f"{command} exited {result.returncode}:\n{result.stdout}\n{result.stderr}")
        ran.append(command)
    return ran


def test_the_rust_crate_passes_fmt_clippy_and_its_tests_in_both_profiles() -> None:
    assert run_the_crate() == [" ".join(argv) for argv in COMMANDS]


CRATE = ROOT / "packages" / "rust" / "hog-noise"


@pytest.mark.parametrize("name", ["LICENSE", "NOTICE"])
def test_the_crate_carries_the_roots_licence_and_notice_byte_for_byte(name: str) -> None:
    assert (CRATE / name).read_bytes() == (ROOT / name).read_bytes(), f"copy the root's {name} to {CRATE / name}"


def test_the_crate_has_no_runtime_dependency_and_is_not_published() -> None:
    manifest = (CRATE / "Cargo.toml").read_text(encoding="utf-8")
    lines = [line.strip() for line in manifest.splitlines()]
    assert "[dependencies]" not in lines, "the crate has no runtime dependency (the Rust port's design, RP4)"
    assert "publish = false" in lines, "the crate is not on crates.io (RP9)"


# ---- the error paths: a nonzero exit, a cargo that cannot start, a missing cargo, CI set without cargo


def _fake_run(returncodes: list[int], calls: list[tuple[str, ...]]):
    def run(argv, **_kwargs):
        calls.append(tuple(argv))
        code = returncodes.pop(0)
        return subprocess.CompletedProcess(argv, code, stdout=f"out of {argv[1]}", stderr=f"err of {argv[1]}")

    return run


def test_a_nonzero_exit_fails_naming_the_command_and_its_output(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(shutil, "which", lambda _name: "cargo")
    monkeypatch.setattr(subprocess, "run", _fake_run([0, 101, 0, 0], calls))
    with pytest.raises(pytest.fail.Exception) as failed:
        run_the_crate()
    message = str(failed.value)
    assert "cargo clippy --all-targets --locked -- -D warnings exited 101" in message
    assert "out of clippy" in message and "err of clippy" in message
    assert calls == list(COMMANDS[:2]), "a failure stops the run: nothing after it runs"


def test_every_command_runs_from_the_root_in_order(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: list[tuple[tuple[str, ...], Path]] = []

    def run(argv, cwd, **_kwargs):
        seen.append((tuple(argv), cwd))
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr(shutil, "which", lambda _name: "cargo")
    monkeypatch.setattr(subprocess, "run", run)
    assert run_the_crate(tmp_path) == [" ".join(argv) for argv in COMMANDS]
    assert seen == [(argv, tmp_path) for argv in COMMANDS]


def test_a_cargo_that_cannot_start_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(argv, **_kwargs):
        raise PermissionError("access denied")

    monkeypatch.setattr(shutil, "which", lambda _name: "cargo")
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(pytest.fail.Exception, match=r"cargo fmt --check: could not start \(access denied\)"):
        run_the_crate()


def test_a_missing_cargo_skips_with_the_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    monkeypatch.delenv("CI", raising=False)
    with pytest.raises(pytest.skip.Exception, match="cargo not on PATH"):
        run_the_crate()


def test_a_missing_cargo_fails_where_ci_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    monkeypatch.setenv("CI", "true")
    with pytest.raises(pytest.fail.Exception, match="CI never skips the Rust tests"):
        run_the_crate()
