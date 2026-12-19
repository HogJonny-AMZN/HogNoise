"""The gate's way in to the Rust crate (the Rust port's spec, R5).

``tools/check.py``'s stages are the template's, so the Rust tests reach ``make check`` and both required CI legs
through this test: it runs ``cargo fmt``, ``cargo clippy`` and ``cargo test`` in both profiles from the repository's
root. ``HOG_NOISE_REQUIRE_CARGO=1``, set in ci.yml's check job, makes a missing ``cargo`` a failure there.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REQUIRE_CARGO = "HOG_NOISE_REQUIRE_CARGO"

COMMANDS: tuple[tuple[str, ...], ...] = (
    ("cargo", "fmt", "--check"),
    ("cargo", "clippy", "--all-targets", "--locked", "--", "-D", "warnings"),
    ("cargo", "test", "--locked"),
    ("cargo", "test", "--release", "--locked"),
)


def run_the_crate(root: Path = ROOT) -> list[str]:
    """Run each of ``COMMANDS`` from ``root``, in order, and return the commands run.

    Where it runs, ``HOG_NOISE_REQUIRE_CARGO`` decides, as ``HOG_NOISE_REQUIRE_GPU`` does for the GPU tests:

    - ``HOG_NOISE_REQUIRE_CARGO=1`` (ci.yml's check job, on both runners): everything runs, and a missing ``cargo``
      fails.
    - ``CI`` set without it (tests.yml's legs): skipped, naming the job that runs it. The runners have rustup's
      ``cargo`` on ``PATH``, and the arithmetic does not vary with Python or numpy, so two systems are the proof.
    - Elsewhere (a person's machine): runs where ``cargo`` is on ``PATH``, and skips where it is not.

    It fails, naming the command and its output, on a nonzero exit and on a ``cargo`` that cannot be started.
    """
    value = os.environ.get(REQUIRE_CARGO, "")
    if value not in ("", "0", "1"):
        pytest.fail(f"{REQUIRE_CARGO} is {value!r}: set it to 1, or 0, or leave it unset")
    required = value == "1"
    if not required and os.environ.get("CI"):
        pytest.skip(f"the Rust tests run in ci.yml's check job ({REQUIRE_CARGO})")
    if shutil.which("cargo") is None:
        if required:
            pytest.fail(f"cargo not on PATH, and {REQUIRE_CARGO}=1 requires it")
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


RUST = ROOT / "packages" / "rust"
CRATE = RUST / "hog-noise"
# The crates the gate holds: the Rust crate, and the C interface over it (the C interface's spec, S9)
CRATES = ("hog-noise", "hog-noise-c", "hog-noise-msl")


@pytest.mark.parametrize("crate", CRATES)
def test_each_crate_has_its_readme(crate: str) -> None:
    assert (RUST / crate / "README.md").is_file(), f"{crate} has no README.md"


@pytest.mark.parametrize("crate", CRATES)
@pytest.mark.parametrize("name", ["LICENSE", "NOTICE"])
def test_each_crate_carries_the_roots_licence_and_notice_byte_for_byte(crate: str, name: str) -> None:
    path = RUST / crate / name
    assert path.is_file() and path.read_bytes() == (ROOT / name).read_bytes(), f"copy the root's {name} to {path}"


@pytest.mark.parametrize("crate", CRATES)
def test_each_crate_is_not_published(crate: str) -> None:
    manifest = (RUST / crate / "Cargo.toml").read_text(encoding="utf-8")
    assert tomllib.loads(manifest)["package"].get("publish") is False, f"{crate} is not on crates.io (RP9)"


def runtime_dependency_tables(manifest: str) -> list[str]:
    """The tables of a ``Cargo.toml`` that declare dependencies the built crate links: ``dependencies`` and
    ``build-dependencies``, at the top or under any ``target.<cfg>``."""
    parsed = tomllib.loads(manifest)
    kinds = ("dependencies", "build-dependencies")
    found = [kind for kind in kinds if kind in parsed]
    for cfg, table in parsed.get("target", {}).items():
        found += [f"target.{cfg}.{kind}" for kind in kinds if kind in table]
    return found


def test_the_crate_has_no_runtime_dependency() -> None:
    manifest = (CRATE / "Cargo.toml").read_text(encoding="utf-8")
    assert runtime_dependency_tables(manifest) == [], (
        "the crate has no runtime dependency (the Rust port's design, RP4)"
    )


# The MSL emitter's naga is the shaders' pin (the Metal spec, S7): with the crate's S2.7 test, its NAGA_VERSION too
NAGA_PIN = ROOT / "apps" / "hog-noise-tools" / "naga-version.txt"


def locked_version(lock: str, name: str) -> str | None:
    """The version of the package ``name`` in a ``Cargo.lock``'s text, or None when it is not locked."""
    versions = [p["version"] for p in tomllib.loads(lock).get("package", []) if p.get("name") == name]
    return versions[0] if versions else None


def test_the_msl_emitters_naga_is_the_pin() -> None:
    lock = (ROOT / "Cargo.lock").read_text(encoding="utf-8")
    pin = NAGA_PIN.read_text(encoding="utf-8").strip()
    assert locked_version(lock, "naga") == pin, f"Cargo.lock's naga is not {NAGA_PIN.name}'s {pin}"


# The C interface's one runtime dependency: the Rust crate, by path (the C interface's design, CI5)
C_DEPENDENCIES = {"hog-noise": {"path": "../hog-noise"}}


def c_dependency_findings(manifest: str) -> list[str]:
    """What ``hog-noise-c``'s ``Cargo.toml`` links beyond ``C_DEPENDENCIES``: one line per finding, none when it
    links only the Rust crate by path."""
    parsed = tomllib.loads(manifest)
    found = [f"{table} is declared" for table in runtime_dependency_tables(manifest) if table != "dependencies"]
    dependencies = parsed.get("dependencies", {})
    if dependencies != C_DEPENDENCIES:
        found.append(f"dependencies are {dependencies}, not {C_DEPENDENCIES}")
    return found


def test_the_c_interface_links_only_the_rust_crate() -> None:
    manifest = (RUST / "hog-noise-c" / "Cargo.toml").read_text(encoding="utf-8")
    assert c_dependency_findings(manifest) == [], "hog-noise-c's one dependency is hog-noise, by path"


C_GOOD_DEPENDENCIES = '[dependencies]\nhog-noise = { path = "../hog-noise" }\n[dev-dependencies]\ncc = "1"\n'


@pytest.mark.parametrize(
    ("manifest", "found"),
    [
        (C_GOOD_DEPENDENCIES, []),
        (
            C_GOOD_DEPENDENCIES.replace("[dev-dependencies]", 'libc = "0.2"\n[dev-dependencies]'),
            [f"dependencies are {{'hog-noise': {{'path': '../hog-noise'}}, 'libc': '0.2'}}, not {C_DEPENDENCIES}"],
        ),
        (
            C_GOOD_DEPENDENCIES.replace('{ path = "../hog-noise" }', '"0.1"'),
            [f"dependencies are {{'hog-noise': '0.1'}}, not {C_DEPENDENCIES}"],
        ),
        (C_GOOD_DEPENDENCIES + '[build-dependencies]\ncc = "1"\n', ["build-dependencies is declared"]),
        (
            C_GOOD_DEPENDENCIES + "[target.'cfg(windows)'.dependencies]\nwinapi = \"0.3\"\n",
            ["target.cfg(windows).dependencies is declared"],
        ),
        ("", [f"dependencies are {{}}, not {C_DEPENDENCIES}"]),
    ],
)
def test_c_dependency_findings_names_each_extra(manifest: str, found: list[str]) -> None:
    assert c_dependency_findings(manifest) == found


@pytest.mark.parametrize(
    ("manifest", "found"),
    [
        ('[dependencies]\nserde = "1"\n', ["dependencies"]),
        ('[dependencies.serde]\nversion = "1"\n', ["dependencies"]),
        ("[target.'cfg(windows)'.dependencies]\nwinapi = \"0.3\"\n", ["target.cfg(windows).dependencies"]),
        ('[build-dependencies]\ncc = "1"\n', ["build-dependencies"]),
        ('[dev-dependencies]\nsha2 = "0.11"\n', []),
        ("[target.'cfg(unix)'.dev-dependencies]\nx = \"1\"\n", []),
    ],
)
def test_runtime_dependency_tables_finds_each_form(manifest: str, found: list[str]) -> None:
    assert runtime_dependency_tables(manifest) == found


# Docs/standards/rust.md, "The lints": each lint and the level that holds it (the gate's -D warnings fails a "warn").
RUST_LINTS = {"unsafe_code": "forbid", "missing_docs": "warn"}
CLIPPY_LINTS = (
    "missing_errors_doc",
    "missing_panics_doc",
    "unwrap_used",
    "expect_used",
    "print_stdout",
    "print_stderr",
    "dbg_macro",
    "todo",
    "unimplemented",
    "uninlined_format_args",
    "allow_attributes_without_reason",
    "allow_attributes",
)
NEVER_ENABLED = ("suboptimal_flops", "imprecise_flops")
ENFORCING = ("warn", "deny", "forbid")
CLIPPY_IN_TESTS = ("allow-unwrap-in-tests", "allow-expect-in-tests", "allow-print-in-tests", "allow-dbg-in-tests")


# hog-noise-c's table (the C interface's spec, S6): hog-noise's without unsafe_code, which must be absent, and with
# unsafe_op_in_unsafe_fn and clippy's two unsafe documentation lints
C_RUST_LINTS = {"missing_docs": "warn", "unsafe_op_in_unsafe_fn": "deny"}
C_CLIPPY_LINTS = (*CLIPPY_LINTS, "undocumented_unsafe_blocks", "missing_safety_doc")
C_ABSENT_RUST_LINTS = ("unsafe_code",)

# Each crate's expected table: its rust lints and levels, its clippy lints, and the rust lints it must not set
LINT_TABLES: dict[str, tuple[dict[str, str], tuple[str, ...], tuple[str, ...]]] = {
    "hog-noise": (RUST_LINTS, CLIPPY_LINTS, ()),
    "hog-noise-c": (C_RUST_LINTS, C_CLIPPY_LINTS, C_ABSENT_RUST_LINTS),
    "hog-noise-msl": (RUST_LINTS, CLIPPY_LINTS, ()),
}


def lint_findings(manifest: str, clippy_toml: str, crate: str = "hog-noise") -> list[str]:
    """What a crate's ``Cargo.toml`` and the root's ``clippy.toml`` lack against the crate's table (rust.md's *The
    lints*, and S6 for ``hog-noise-c``), or hold that it never enables: one line per finding, none when they match."""
    rust_lints, clippy_lints, absent = LINT_TABLES[crate]
    lints = tomllib.loads(manifest).get("lints", {})
    rust, clippy = lints.get("rust", {}), lints.get("clippy", {})
    found = [f"lints.rust.{name} is not {level}" for name, level in rust_lints.items() if rust.get(name) != level]
    found += [f"lints.rust.{name} is set" for name in absent if name in rust]
    found += [f"lints.clippy.{name} is not enforced" for name in clippy_lints if clippy.get(name) not in ENFORCING]
    found += [f"lints.clippy.{name} is enabled" for name in NEVER_ENABLED if clippy.get(name, "allow") != "allow"]
    settings = tomllib.loads(clippy_toml)
    found += [f"clippy.toml: {key} is not true" for key in CLIPPY_IN_TESTS if settings.get(key) is not True]
    return found


@pytest.mark.parametrize("crate", CRATES)
def test_each_crate_holds_its_lint_table(crate: str) -> None:
    manifest = (RUST / crate / "Cargo.toml").read_text(encoding="utf-8")
    clippy_toml = (ROOT / "clippy.toml").read_text(encoding="utf-8")
    assert lint_findings(manifest, clippy_toml, crate) == [], f"{crate}: Docs/standards/rust.md, 'The lints'"


GOOD_CLIPPY_TOML = "".join(f"{key} = true\n" for key in CLIPPY_IN_TESTS)
GOOD_MANIFEST = '[lints.rust]\nunsafe_code = "forbid"\nmissing_docs = "warn"\n[lints.clippy]\n' + "".join(
    f'{name} = "warn"\n' for name in CLIPPY_LINTS
)


@pytest.mark.parametrize(
    ("manifest", "clippy_toml", "found"),
    [
        (GOOD_MANIFEST, GOOD_CLIPPY_TOML, []),
        (
            "",
            GOOD_CLIPPY_TOML,
            [f"lints.rust.{n} is not {lv}" for n, lv in RUST_LINTS.items()]
            + [f"lints.clippy.{n} is not enforced" for n in CLIPPY_LINTS],
        ),
        (
            GOOD_MANIFEST.replace('todo = "warn"', 'todo = "allow"'),
            GOOD_CLIPPY_TOML,
            ["lints.clippy.todo is not enforced"],
        ),
        (
            GOOD_MANIFEST.replace('unsafe_code = "forbid"', 'unsafe_code = "deny"'),
            GOOD_CLIPPY_TOML,
            ["lints.rust.unsafe_code is not forbid"],
        ),
        (GOOD_MANIFEST + 'suboptimal_flops = "warn"\n', GOOD_CLIPPY_TOML, ["lints.clippy.suboptimal_flops is enabled"]),
        (GOOD_MANIFEST + 'imprecise_flops = "allow"\n', GOOD_CLIPPY_TOML, []),
        (
            GOOD_MANIFEST,
            GOOD_CLIPPY_TOML.replace("allow-dbg-in-tests = true", ""),
            ["clippy.toml: allow-dbg-in-tests is not true"],
        ),
    ],
)
def test_lint_findings_names_each_gap(manifest: str, clippy_toml: str, found: list[str]) -> None:
    assert lint_findings(manifest, clippy_toml) == found


C_GOOD_MANIFEST = '[lints.rust]\nmissing_docs = "warn"\nunsafe_op_in_unsafe_fn = "deny"\n[lints.clippy]\n' + "".join(
    f'{name} = "warn"\n' for name in C_CLIPPY_LINTS
)


@pytest.mark.parametrize(
    ("manifest", "found"),
    [
        (C_GOOD_MANIFEST, []),
        (
            "",
            [f"lints.rust.{n} is not {lv}" for n, lv in C_RUST_LINTS.items()]
            + [f"lints.clippy.{n} is not enforced" for n in C_CLIPPY_LINTS],
        ),
        (
            C_GOOD_MANIFEST.replace("[lints.clippy]", 'unsafe_code = "forbid"\n[lints.clippy]'),
            ["lints.rust.unsafe_code is set"],
        ),
        (
            C_GOOD_MANIFEST.replace('unsafe_op_in_unsafe_fn = "deny"', 'unsafe_op_in_unsafe_fn = "warn"'),
            ["lints.rust.unsafe_op_in_unsafe_fn is not deny"],
        ),
        (
            C_GOOD_MANIFEST.replace('undocumented_unsafe_blocks = "warn"\n', ""),
            ["lints.clippy.undocumented_unsafe_blocks is not enforced"],
        ),
        (
            C_GOOD_MANIFEST.replace('missing_safety_doc = "warn"', 'missing_safety_doc = "allow"'),
            ["lints.clippy.missing_safety_doc is not enforced"],
        ),
        (
            GOOD_MANIFEST,
            ["lints.rust.unsafe_op_in_unsafe_fn is not deny", "lints.rust.unsafe_code is set"]
            + [f"lints.clippy.{n} is not enforced" for n in ("undocumented_unsafe_blocks", "missing_safety_doc")],
        ),
    ],
)
def test_lint_findings_names_each_gap_in_the_c_interface(manifest: str, found: list[str]) -> None:
    assert lint_findings(manifest, GOOD_CLIPPY_TOML, "hog-noise-c") == found


# clippy::allow_attributes sees an outer #[allow] (and a cfg_attr'd one) but not an inner #![allow]: this holds those.
INNER_ALLOW = re.compile(r"#!\s*\[\s*(?:cfg_attr\s*\(.*?,\s*)?allow\s*\(")


def inner_allows(rust_sources: dict[str, str]) -> list[str]:
    """Each ``path:line`` of the given Rust sources that opens an inner ``#![allow(...)]``, comments aside."""
    found = []
    for path, text in sorted(rust_sources.items()):
        for number, line in enumerate(text.splitlines(), start=1):
            code = line.split("//", 1)[0]
            if INNER_ALLOW.search(code):
                found.append(f"{path}:{number}")
    return found


@pytest.mark.parametrize("crate", CRATES)
def test_no_inner_allow_in_either_crate(crate: str) -> None:
    sources = {p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8") for p in (RUST / crate).rglob("*.rs")}
    assert sources, f"no Rust source under {RUST / crate}"
    assert inner_allows(sources) == [], "an inner suppression is #![expect(..., reason)] (Docs/standards/rust.md)"


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ('#![expect(dead_code, reason = "x")]\n', []),
        ('#![allow(dead_code, reason = "x")]\n', ["a.rs:1"]),
        ("//! doc\n#![allow(\n    dead_code,\n)]\n", ["a.rs:2"]),
        ("#! [ allow(dead_code)]\n", ["a.rs:1"]),
        ("#![cfg_attr(test, allow(dead_code))]\n", ["a.rs:1"]),
        ('#[allow(dead_code, reason = "x")]\n', []),
        ("// #![allow(dead_code)] in a comment\n", []),
    ],
)
def test_inner_allows_finds_each_form(text: str, found: list[str]) -> None:
    assert inner_allows({"a.rs": text}) == found


# ---- the error paths, where cargo is required: a nonzero exit, a cargo that cannot start


def _outcome() -> tuple[str, str]:
    """Run the crate and return ("fail" or "skip" or "ran", the message): a skip where a failure was expected must
    fail the test, not skip it, which ``pytest.raises`` alone would let through."""
    try:
        run_the_crate()
    except pytest.fail.Exception as exc:
        return "fail", str(exc)
    except pytest.skip.Exception as exc:
        return "skip", str(exc)
    return "ran", ""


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
    monkeypatch.setenv(REQUIRE_CARGO, "1")
    kind, message = _outcome()
    assert kind == "fail", message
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
    monkeypatch.setenv(REQUIRE_CARGO, "1")
    assert run_the_crate(tmp_path) == [" ".join(argv) for argv in COMMANDS]
    assert seen == [(argv, tmp_path) for argv in COMMANDS]


def test_a_cargo_that_cannot_start_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(argv, **_kwargs):
        raise PermissionError("access denied")

    monkeypatch.setattr(shutil, "which", lambda _name: "cargo")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv(REQUIRE_CARGO, "1")
    assert _outcome() == ("fail", "cargo fmt --check: could not start (access denied)")


# ---- where it runs: HOG_NOISE_REQUIRE_CARGO=1 requires it, CI without it skips, and locally it runs where cargo is


def _all_pass(calls: list[tuple[str, ...]]):
    def run(argv, **_kwargs):
        calls.append(tuple(argv))
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    return run


def test_where_cargo_is_required_a_missing_cargo_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    monkeypatch.setenv(REQUIRE_CARGO, "1")
    monkeypatch.delenv("CI", raising=False)
    assert _outcome() == ("fail", f"cargo not on PATH, and {REQUIRE_CARGO}=1 requires it")


def test_where_cargo_is_required_everything_runs_in_ci_too(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(shutil, "which", lambda _name: "cargo")
    monkeypatch.setattr(subprocess, "run", _all_pass(calls))
    monkeypatch.setenv(REQUIRE_CARGO, "1")
    monkeypatch.setenv("CI", "true")
    run_the_crate()
    assert calls == list(COMMANDS)


@pytest.mark.parametrize("found", ["cargo", None])
def test_in_ci_without_the_requirement_it_skips_naming_the_job_that_runs_it(
    monkeypatch: pytest.MonkeyPatch, found: str | None
) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(shutil, "which", lambda _name: found)
    monkeypatch.setattr(subprocess, "run", _all_pass(calls))
    monkeypatch.delenv(REQUIRE_CARGO, raising=False)
    monkeypatch.setenv("CI", "true")
    assert _outcome() == ("skip", f"the Rust tests run in ci.yml's check job ({REQUIRE_CARGO})")
    assert calls == [], "a leg that does not require cargo builds nothing, even where rustup's shim is on PATH"


def test_locally_a_missing_cargo_skips_with_the_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    monkeypatch.delenv(REQUIRE_CARGO, raising=False)
    monkeypatch.delenv("CI", raising=False)
    assert _outcome() == ("skip", "cargo not on PATH")


def test_locally_with_cargo_everything_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(shutil, "which", lambda _name: "cargo")
    monkeypatch.setattr(subprocess, "run", _all_pass(calls))
    monkeypatch.delenv(REQUIRE_CARGO, raising=False)
    monkeypatch.delenv("CI", raising=False)
    run_the_crate()
    assert calls == list(COMMANDS)


@pytest.mark.parametrize("value", ["true", "yes", "2"])
def test_a_require_value_other_than_0_or_1_fails_rather_than_skipping(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(REQUIRE_CARGO, value)
    monkeypatch.setenv("CI", "true")
    assert _outcome() == ("fail", f"{REQUIRE_CARGO} is {value!r}: set it to 1, or 0, or leave it unset")
