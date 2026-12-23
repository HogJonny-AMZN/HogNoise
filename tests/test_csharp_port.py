"""The gate's way in to the C# port (the C# port's spec, S6).

``tools/check.py``'s stages are the template's, so the C# tests reach ``make check`` and both required CI legs through
this test: it restores in locked mode, checks the format, and builds with warnings as errors and tests in Debug and
Release, from the repository's root. ``HOG_NOISE_REQUIRE_DOTNET=1``, set in ci.yml's check job, makes a missing
``dotnet`` a failure there.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REQUIRE_DOTNET = "HOG_NOISE_REQUIRE_DOTNET"
SOLUTION = "HogNoise.sln"
# NuGet's code for a source it could not reach: offline with no package cache (the spec's *The gate*)
UNREACHABLE = "NU1301"
QUIET = {"DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1"}
# What the SDK's dotnet format says when it lost its own `dotnet --version` probe's output: it reads the child's output
# by asynchronous redirection, and on a loaded machine can wait for the exit before the redirection starts. Narrowed in
# https://github.com/dotnet/format/pull/2000 (2023) and still open in https://github.com/dotnet/sdk/issues/44957 on
# SDK 8. Restore has found dotnet on PATH by then, so the sentence means the race, and format runs once more
LOST_CLI = "Unable to locate dotnet CLI. Ensure that it is on the PATH."
ISSUE = "https://github.com/dotnet/sdk/issues/44957"

# The end-to-end test, by the id ci.yml's check job deselects from its parallel run and runs alone after it: beside
# the parallel suite on a 4-core runner, its builds and test runs stretched short tests 14 to 37 times, the worst 140
END_TO_END = (
    "tests/test_csharp_port.py::"
    "test_the_csharp_port_restores_formats_builds_and_passes_its_tests_in_both_configurations"
)

COMMANDS: tuple[tuple[str, ...], ...] = (
    ("dotnet", "restore", SOLUTION, "--locked-mode"),
    ("dotnet", "format", SOLUTION, "--verify-no-changes", "--no-restore"),
    ("dotnet", "build", SOLUTION, "-c", "Debug", "--no-restore", "-warnaserror"),
    ("dotnet", "test", SOLUTION, "-c", "Debug", "--no-build"),
    ("dotnet", "build", SOLUTION, "-c", "Release", "--no-restore", "-warnaserror"),
    ("dotnet", "test", SOLUTION, "-c", "Release", "--no-build"),
)


def run_the_library(root: Path = ROOT) -> list[str]:
    """Run each of ``COMMANDS`` from ``root``, in order, and return the commands run.

    Where it runs, ``HOG_NOISE_REQUIRE_DOTNET`` decides, as ``HOG_NOISE_REQUIRE_CARGO`` does for the Rust crate:

    - ``HOG_NOISE_REQUIRE_DOTNET=1`` (ci.yml's check job, on both runners): everything runs, and a missing ``dotnet``
      fails.
    - ``CI`` set without it (tests.yml's legs): skipped, naming the job that runs it.
    - Elsewhere (unset or ``0``, a person's machine): runs where ``dotnet`` is on ``PATH``, and skips where it is not.

    It fails, naming the command and its output, on a nonzero exit and on a ``dotnet`` that cannot be started. A
    restore that cannot reach NuGet (``NU1301``: no network and no package cache) skips with NuGet's message where
    ``dotnet`` is not required, and fails where it is.
    """
    value = os.environ.get(REQUIRE_DOTNET, "")
    if value not in ("", "0", "1"):
        pytest.fail(f"{REQUIRE_DOTNET} is {value!r}: set it to 1, or 0, or leave it unset")
    required = value == "1"
    if not required and os.environ.get("CI"):
        pytest.skip(f"the C# tests run in ci.yml's check job ({REQUIRE_DOTNET})")
    if shutil.which("dotnet") is None:
        if required:
            pytest.fail(f"dotnet not on PATH, and {REQUIRE_DOTNET}=1 requires it")
        pytest.skip("dotnet not on PATH")
    env = {**os.environ, **QUIET}
    ran: list[str] = []
    for argv in COMMANDS:
        command = " ".join(argv)
        result = _run(argv, root, env)
        before = ""
        if argv[1] == "format" and result.returncode != 0 and LOST_CLI in f"{result.stdout}\n{result.stderr}":
            # The SDK's race, not the code's format: once more, and a second loss fails showing both runs' output
            before = f"{result.stdout}\n{result.stderr}\n(the first run; the second:)\n"
            warnings.warn(
                f"{command} lost its dotnet CLI probe ({ISSUE}); running it once more", UserWarning, stacklevel=2
            )
            result = _run(argv, root, env)
        if result.returncode != 0:
            said = f"{before}{result.stdout}\n{result.stderr}"
            if argv == COMMANDS[0] and not required and UNREACHABLE in said:
                lines = [line.strip() for line in said.splitlines() if UNREACHABLE in line]
                pytest.skip(f"{command} could not reach NuGet: {lines[0]}")
            pytest.fail(f"{command} exited {result.returncode}:\n{said}")
        if argv[1] == "test":
            _every_test_ran(command, result.stdout)
        ran.append(command)
    return ran


def _run(argv: tuple[str, ...], root: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Run one command from ``root``, failing the test, naming it, when it cannot start."""
    try:
        return subprocess.run(
            argv, cwd=root, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
        )
    except OSError as exc:
        pytest.fail(f"{' '.join(argv)}: could not start ({exc.strerror or exc})")


def _every_test_ran(command: str, out: str) -> None:
    """Fail a ``dotnet test`` that exited 0 without running every test: a solution that lost its test project prints
    no summary at all, and a skipped test hides a missing case (csharp.md, *Tests*)."""
    totals = [int(n) for n in re.findall(r"Total:\s+(\d+)", out)]
    skipped = sum(int(n) for n in re.findall(r"Skipped:\s+(\d+)", out))
    if not totals:
        pytest.fail(f"{command} exited 0 but printed no test summary:\n{out}")
    if sum(totals) == 0:
        pytest.fail(f"{command} ran no tests:\n{out}")
    if skipped:
        pytest.fail(f"{command} skipped {skipped}:\n{out}")


def test_the_csharp_port_restores_formats_builds_and_passes_its_tests_in_both_configurations() -> None:
    assert run_the_library() == [" ".join(argv) for argv in COMMANDS]


# ---- the structure (the spec's *The gate*): the library's files, its project's properties, the solution, CI's step

LIBRARY = ROOT / "packages" / "csharp" / "HogNoise"
PROJECT = LIBRARY / "src" / "HogNoise.csproj"
CI = ROOT / ".github" / "workflows" / "ci.yml"

# Each property src/HogNoise.csproj must set, and its value (the spec's *The library and its tests*)
PROPERTIES = {
    "TargetFramework": "netstandard2.1",
    "LangVersion": "9.0",
    "Nullable": "enable",
    "TreatWarningsAsErrors": "true",
    "AnalysisLevel": "latest-recommended",
    "GenerateDocumentationFile": "true",
    "IsPackable": "false",
    "RestorePackagesWithLockFile": "true",
}
DEBUG_ONLY = ("CheckForOverflowUnderflow", "true")
NEVER = ("AllowUnsafeBlocks", "PackageReference")


def _elements(text: str, name: str) -> list[tuple[str, str]]:
    """Each ``<name ...>value</name>`` (or self-closed) of a project file's text, as (its attributes, its value)."""
    pattern = re.compile(rf"<{name}(\s[^>]*)?(?:/>|>(.*?)</{name}>)", re.DOTALL)
    return [(m.group(1) or "", (m.group(2) or "").strip()) for m in pattern.finditer(text)]


def project_findings(text: str) -> list[str]:
    """What a ``HogNoise.csproj``'s text lacks or holds against the spec: one line per finding, none when it matches.

    A property is set when an element with no condition of its own has the value; ``CheckForOverflowUnderflow`` must be
    ``true`` under a condition of its own naming ``Debug``, and set nowhere else. A condition on a ``PropertyGroup`` is
    not read, so each conditioned property carries its own."""
    found = []
    for name, value in PROPERTIES.items():
        if not any(attrs.strip() == "" and v == value for attrs, v in _elements(text, name)):
            found.append(f"{name} is not {value}")
    name, value = DEBUG_ONLY
    elements = _elements(text, name)
    if not any("Debug" in attrs and "Condition" in attrs and v == value for attrs, v in elements):
        found.append(f"{name} is not {value} in Debug")
    if any("Debug" not in attrs for attrs, _v in elements):
        found.append(f"{name} is set outside Debug")
    found += [f"{name} is present" for name in NEVER if _elements(text, name)]
    return found


GOOD_PROJECT = (
    '<Project Sdk="Microsoft.NET.Sdk">\n  <PropertyGroup>\n'
    + "".join(f"    <{k}>{v}</{k}>\n" for k, v in PROPERTIES.items())
    + "    <CheckForOverflowUnderflow Condition=\"'$(Configuration)' == 'Debug'\">true</CheckForOverflowUnderflow>\n"
    + "  </PropertyGroup>\n</Project>\n"
)


@pytest.mark.parametrize(
    ("text", "found"),
    [
        (GOOD_PROJECT, []),
        (GOOD_PROJECT.replace("netstandard2.1", "net8.0"), ["TargetFramework is not netstandard2.1"]),
        (GOOD_PROJECT.replace("<LangVersion>9.0", "<LangVersion>10.0"), ["LangVersion is not 9.0"]),
        (GOOD_PROJECT.replace("    <Nullable>enable</Nullable>\n", ""), ["Nullable is not enable"]),
        (
            GOOD_PROJECT.replace("<TreatWarningsAsErrors>true", "<TreatWarningsAsErrors>false"),
            ["TreatWarningsAsErrors is not true"],
        ),
        (GOOD_PROJECT.replace("latest-recommended", "latest"), ["AnalysisLevel is not latest-recommended"]),
        (
            GOOD_PROJECT.replace("<GenerateDocumentationFile>true", "<GenerateDocumentationFile>false"),
            ["GenerateDocumentationFile is not true"],
        ),
        (GOOD_PROJECT.replace("<IsPackable>false", "<IsPackable>true"), ["IsPackable is not false"]),
        (
            GOOD_PROJECT.replace("    <RestorePackagesWithLockFile>true</RestorePackagesWithLockFile>\n", ""),
            ["RestorePackagesWithLockFile is not true"],
        ),
        (
            GOOD_PROJECT.replace("'Debug'\">true<", "'Debug'\">false<"),
            ["CheckForOverflowUnderflow is not true in Debug"],
        ),
        (
            GOOD_PROJECT.replace("'Debug'", "'Release'"),
            ["CheckForOverflowUnderflow is not true in Debug", "CheckForOverflowUnderflow is set outside Debug"],
        ),
        (
            GOOD_PROJECT.replace(
                "</Project>", "<PropertyGroup><AllowUnsafeBlocks>true</AllowUnsafeBlocks></PropertyGroup></Project>"
            ),
            ["AllowUnsafeBlocks is present"],
        ),
        (
            GOOD_PROJECT.replace(
                "</Project>", '<ItemGroup><PackageReference Include="X" Version="1" /></ItemGroup></Project>'
            ),
            ["PackageReference is present"],
        ),
        (
            GOOD_PROJECT.replace(
                "<Nullable>enable</Nullable>", "<Nullable Condition=\"'$(X)' == ''\">enable</Nullable>"
            ),
            ["Nullable is not enable"],
        ),
    ],
)
def test_project_findings_names_each_gap(text: str, found: list[str]) -> None:
    assert project_findings(text) == found


def test_the_librarys_project_holds_the_specs_properties() -> None:
    assert project_findings(PROJECT.read_text(encoding="utf-8")) == [], f"{PROJECT}: the C# port's spec, *The gate*"


def test_the_library_has_its_readme() -> None:
    assert (LIBRARY / "README.md").is_file(), f"{LIBRARY} has no README.md"


@pytest.mark.parametrize("name", ["LICENSE", "NOTICE"])
def test_the_library_carries_the_roots_licence_and_notice_byte_for_byte(name: str) -> None:
    path = LIBRARY / name
    assert path.is_file() and path.read_bytes() == (ROOT / name).read_bytes(), f"copy the root's {name} to {path}"


def solution_findings(data: bytes) -> list[str]:
    """What is wrong with a solution file's bytes: a BOM, or a carriage return (``dotnet sln add`` writes both)."""
    found = []
    if data.startswith(b"\xef\xbb\xbf"):
        found.append("starts with a BOM")
    if b"\r" in data:
        found.append("has a CR: its line ends are not LF")
    return found


@pytest.mark.parametrize(
    ("data", "found"),
    [
        (b"Microsoft Visual Studio Solution File\nGlobal\nEndGlobal\n", []),
        (b"\xef\xbb\xbfMicrosoft Visual Studio Solution File\n", ["starts with a BOM"]),
        (b"Microsoft Visual Studio Solution File\r\n", ["has a CR: its line ends are not LF"]),
        (b"\xef\xbb\xbfA\r\n", ["starts with a BOM", "has a CR: its line ends are not LF"]),
    ],
)
def test_solution_findings_names_each_gap(data: bytes, found: list[str]) -> None:
    assert solution_findings(data) == found


def test_the_solution_has_no_bom_and_lf_line_ends() -> None:
    path = ROOT / SOLUTION
    assert solution_findings(path.read_bytes()) == [], f"{path}: save it without its BOM and with LF (the spec's S7)"


def _blocks(lines: list[str], indent: int, opener: str) -> list[list[str]]:
    """The blocks of ``lines`` that open with ``opener`` at ``indent`` spaces, each to the next line at that indent or
    less that is not blank or a comment."""
    blocks: list[list[str]] = []
    current: list[str] | None = None
    for line in lines:
        stripped = line.strip()
        depth = len(line) - len(line.lstrip(" "))
        if stripped and not stripped.startswith("#") and depth <= indent:
            current = None
            if depth == indent and stripped.startswith(opener):
                current = [line]
                blocks.append(current)
                continue
        if current is not None:
            current.append(line)
    return blocks


def ci_findings(text: str) -> list[str]:
    """What ``ci.yml``'s ``check`` job lacks: an ``actions/setup-dotnet`` step reading ``global.json`` with the NuGet
    cache; a tests step setting ``HOG_NOISE_REQUIRE_DOTNET`` to ``"1"`` and deselecting the end-to-end test by its id;
    and a ``C# port`` step after it that runs that test alone (``uv run pytest -q -n 0 <id>``, nothing after the id),
    with ``if: ${{ !cancelled() }}`` and the same variable. A comment line counts for none of them, and inside a
    folded ``run:`` a ``#`` line is the command's text, as YAML reads it, so it hides what follows. It holds one
    spelling: ``--deselect=<id>``, ``-n0`` or ``if: always()`` are findings too. One line per finding."""
    jobs = _blocks(text.splitlines(), 2, "check:")
    if not jobs:
        return ["no check job"]
    steps = _blocks(jobs[0], 6, "- ")
    found = []
    dotnet = [s for s in steps if any(re.search(r"uses:\s*actions/setup-dotnet@v\d+", line) for line in s)]
    if not dotnet:
        found.append("no actions/setup-dotnet step")
    else:
        body = "\n".join(dotnet[0])
        if not re.search(r"global-json-file:\s*global\.json\s*$", body, re.MULTILINE):
            found.append("setup-dotnet does not read global.json")
        if not re.search(r"cache:\s*true\s*$", body, re.MULTILINE):
            found.append("setup-dotnet does not cache NuGet's packages")
    tests = [s for s in steps if re.search(r"-\s*name:\s*Tests\s*$", s[0])]
    if not tests or not _sets_require(tests[0]):
        found.append(f'the tests step does not set {REQUIRE_DOTNET}: "1"')
    deselect = rf"--deselect {re.escape(END_TO_END)}(\s|$)"
    if tests and not re.search(deselect, _run_of(tests[0]).split(" #")[0]):
        found.append("the tests step runs the C# end-to-end test beside the parallel suite: deselect it there")
    alone = [s for s in steps if re.search(r"-\s*name:\s*C# port\s*$", s[0])]
    if not alone:
        found.append("no C# port step running the end-to-end test alone")
        return found
    if tests and steps.index(alone[0]) < steps.index(tests[0]):
        found.append("the C# port step comes before the tests step: move it after")
    if _run_of(alone[0]) != f"uv run pytest -q -n 0 {END_TO_END}":
        found.append("the C# port step does not run the end-to-end test alone (pytest -q -n 0 and its id)")
    if not any(re.search(r"if:\s*\$\{\{\s*!cancelled\(\)\s*\}\}\s*$", line) for line in _live(alone[0])):
        found.append("the C# port step does not run when the tests step failed (if: ${{ !cancelled() }})")
    if not _sets_require(alone[0]):
        found.append(f'the C# port step does not set {REQUIRE_DOTNET}: "1"')
    return found


def _live(step: list[str]) -> list[str]:
    """A step's lines but its comments, which run nothing."""
    return [line for line in step if not line.strip().startswith("#")]


def _sets_require(step: list[str]) -> bool:
    return any(re.search(rf'^\s*{REQUIRE_DOTNET}:\s*"1"\s*$', line) for line in _live(step))


def _run_of(step: list[str]) -> str:
    """The command a step's ``run:`` holds, each run of whitespace one space, so a folded ``run: >-`` reads as the one
    line it runs. Inside the scalar a ``#`` line is text of the command, as YAML reads it, not a comment."""
    for at, line in enumerate(step):
        key = re.match(r"^(\s*)run:\s*(.*)$", line)
        if key:
            indent, body = len(key.group(1)), [key.group(2)]
            for more in step[at + 1 :]:
                if more.strip() and len(more) - len(more.lstrip()) <= indent:
                    break
                body.append(more)
            return " ".join(" ".join(body).split()).removeprefix(">-").strip()
    return ""


GOOD_CI = """jobs:
  check:
    steps:
      - uses: actions/checkout@v7
      # the C# port's SDK
      - name: .NET SDK
        uses: actions/setup-dotnet@v6
        with:
          global-json-file: global.json
          cache: true
          cache-dependency-path: packages/csharp/**/packages.lock.json

      - name: Tests
        env:
          HOG_NOISE_REQUIRE_CARGO: "1"
          HOG_NOISE_REQUIRE_DOTNET: "1"
        run: >-
          uv run pytest -q
          --deselect END_TO_END

      # alone, after the parallel run
      - name: C# port
        if: ${{ !cancelled() }}
        env:
          HOG_NOISE_REQUIRE_DOTNET: "1"
        run: >-
          uv run pytest -q -n 0
          END_TO_END
  commits:
    steps:
      - name: Tests
        env:
          HOG_NOISE_REQUIRE_DOTNET: "1"
""".replace("END_TO_END", END_TO_END)


def _c_sharp_step_first(text: str) -> str:
    """``text`` with its check job's ``C# port`` step moved before its tests step."""
    head, tests = text.split("      - name: Tests\n", 1)
    tests, rest = tests.split("      # alone, after the parallel run\n", 1)
    alone, tail = rest.split("  commits:", 1)
    return f"{head}{alone}\n      - name: Tests\n{tests}  commits:{tail}"


@pytest.mark.parametrize(
    ("text", "found"),
    [
        (GOOD_CI, []),
        (GOOD_CI.replace("actions/setup-dotnet@v6", "actions/setup-node@v6"), ["no actions/setup-dotnet step"]),
        (
            GOOD_CI.replace("global-json-file: global.json", "dotnet-version: 8.0.x"),
            ["setup-dotnet does not read global.json"],
        ),
        (GOOD_CI.replace("cache: true", "cache: false"), ["setup-dotnet does not cache NuGet's packages"]),
        (
            GOOD_CI.replace('          HOG_NOISE_REQUIRE_DOTNET: "1"\n        run', "        run", 1),
            ['the tests step does not set HOG_NOISE_REQUIRE_DOTNET: "1"'],
        ),
        (
            GOOD_CI.replace(
                'HOG_NOISE_REQUIRE_DOTNET: "1"\n        run', 'HOG_NOISE_REQUIRE_DOTNET: "0"\n        run', 1
            ),
            ['the tests step does not set HOG_NOISE_REQUIRE_DOTNET: "1"'],
        ),
        (GOOD_CI.replace("  check:", "  build:"), ["no check job"]),
        (
            GOOD_CI.replace(f"          --deselect {END_TO_END}\n", ""),
            ["the tests step runs the C# end-to-end test beside the parallel suite: deselect it there"],
        ),
        (
            GOOD_CI.replace("      # alone, after the parallel run\n      - name: C# port\n", "      - name: Later\n"),
            ["no C# port step running the end-to-end test alone"],
        ),
        (
            GOOD_CI.replace("uv run pytest -q -n 0\n", "uv run pytest -q\n"),
            ["the C# port step does not run the end-to-end test alone (pytest -q -n 0 and its id)"],
        ),
        (
            GOOD_CI.replace("        if: ${{ !cancelled() }}\n", ""),
            ["the C# port step does not run when the tests step failed (if: ${{ !cancelled() }})"],
        ),
        (
            GOOD_CI.replace(
                '          HOG_NOISE_REQUIRE_DOTNET: "1"\n        run: >-\n          uv run pytest -q -n 0',
                "        run: >-\n          uv run pytest -q -n 0",
            ),
            ['the C# port step does not set HOG_NOISE_REQUIRE_DOTNET: "1"'],
        ),
        (
            GOOD_CI.replace(f"          --deselect {END_TO_END}\n", f"        # --deselect {END_TO_END}\n"),
            ["the tests step runs the C# end-to-end test beside the parallel suite: deselect it there"],
        ),
        (
            GOOD_CI.replace(
                '          HOG_NOISE_REQUIRE_DOTNET: "1"\n        run: >-\n          uv run pytest -q -n 0',
                '          # HOG_NOISE_REQUIRE_DOTNET: "1"\n        run: >-\n          uv run pytest -q -n 0',
            ),
            ['the C# port step does not set HOG_NOISE_REQUIRE_DOTNET: "1"'],
        ),
        (
            GOOD_CI.replace(f"          {END_TO_END}\n  commits:", f"          {END_TO_END} tests\n  commits:"),
            ["the C# port step does not run the end-to-end test alone (pytest -q -n 0 and its id)"],
        ),
        (
            GOOD_CI.replace(f"          {END_TO_END}\n  commits:", f"          {END_TO_END} tests:\n  commits:"),
            ["the C# port step does not run the end-to-end test alone (pytest -q -n 0 and its id)"],
        ),
        (
            GOOD_CI.replace(f"          --deselect {END_TO_END}\n", f"          --deselect {END_TO_END}_typo\n"),
            ["the tests step runs the C# end-to-end test beside the parallel suite: deselect it there"],
        ),
        (
            GOOD_CI.replace(
                f"          --deselect {END_TO_END}\n", f"          # off\n          --deselect {END_TO_END}\n"
            ),
            ["the tests step runs the C# end-to-end test beside the parallel suite: deselect it there"],
        ),
        (
            GOOD_CI.replace(
                f"          {END_TO_END}\n  commits:", f"          # off\n          {END_TO_END}\n  commits:"
            ),
            ["the C# port step does not run the end-to-end test alone (pytest -q -n 0 and its id)"],
        ),
        (_c_sharp_step_first(GOOD_CI), ["the C# port step comes before the tests step: move it after"]),
    ],
)
def test_ci_findings_names_each_gap(text: str, found: list[str]) -> None:
    assert ci_findings(text) == found


def test_cis_check_job_installs_the_pinned_sdk_and_requires_dotnet() -> None:
    assert ci_findings(CI.read_text(encoding="utf-8")) == [], "ci.yml: the C# port's spec, *CI*"


# The spec's S5: Python's min and max are PyMin and PyMax; none of these is used, their NaN rules or rounding not
# Python's
BANNED_MATH = ("Math.Min", "Math.Max", "Math.Clamp", "Math.Pow", "MathF")
_BANNED = re.compile(r"\b(" + "|".join(re.escape(name) for name in BANNED_MATH) + r")\b")


def banned_math(text: str) -> list[str]:
    """Each ``line N: <name>`` of a C# source's text that calls one of ``BANNED_MATH``, comments aside."""
    found = []
    for number, line in enumerate(text.splitlines(), start=1):
        code = line.split("//", 1)[0]
        found += [f"line {number}: {m.group(1)}" for m in _BANNED.finditer(code)]
    return found


@pytest.mark.parametrize("name", BANNED_MATH)
def test_banned_math_finds_each(name: str) -> None:
    call = f"{name}(1.0)" if name != "MathF" else "MathF.Sqrt(1.0f)"
    assert banned_math(f"var a = 1;\nvar b = {call};\n") == [f"line 2: {name}"]


@pytest.mark.parametrize(
    "text",
    [
        "var a = Hash.PyMin(x, y);\n",
        "var a = Math.Sqrt(x) + Math.Abs(y) + Math.Floor(z);\n",
        "/// <remarks>not Math.Min, whose NaN rule is not Python's</remarks>\n",
        "var a = b; // Math.Max would differ at NaN\n",
        "var MathFoo = 1; var Math_Min = 2;\n",
    ],
)
def test_banned_math_finds_nothing_in_a_line_with_none(text: str) -> None:
    assert banned_math(text) == []


def test_no_library_source_calls_banned_math() -> None:
    src = LIBRARY / "src"
    assert src.is_dir(), f"no {src}"
    # dotnet's bin/ and obj/ hold generated sources, which are not the port's
    sources = sorted(p for p in src.rglob("*.cs") if not {"bin", "obj"} & set(p.relative_to(src).parts))
    found = [
        f"{p.relative_to(ROOT).as_posix()}: {f}" for p in sources for f in banned_math(p.read_text(encoding="utf-8"))
    ]
    assert found == [], "PyMin and PyMax, not Math.Min, Math.Max, Math.Clamp, Math.Pow or MathF (the spec's S5)"


# ---- the error paths: a nonzero exit, a dotnet that cannot start, a restore that cannot reach NuGet


def _outcome() -> tuple[str, str]:
    """Run the library and return ("fail" or "skip" or "ran", the message): a skip where a failure was expected must
    fail the test, not skip it, which ``pytest.raises`` alone would let through."""
    try:
        run_the_library()
    except pytest.fail.Exception as exc:
        return "fail", str(exc)
    except pytest.skip.Exception as exc:
        return "skip", str(exc)
    return "ran", ""


# What dotnet test 8 prints at the end of a run that ran and passed
SUMMARY = "Passed!  - Failed:     0, Passed:   268, Skipped:     0, Total:   268, Duration: 5 s - HogNoise.Tests.dll"


def _said(argv) -> str:
    """A fake command's output: a test command's ends with dotnet test's summary, as a real run's does."""
    return f"\n{SUMMARY}" if argv[1] == "test" else ""


def _fake_run(returncodes: list[int], calls: list[tuple[str, ...]], said: str = ""):
    def run(argv, **_kwargs):
        calls.append(tuple(argv))
        code = returncodes.pop(0)
        out = f"out of {argv[1]}{said}{_said(argv)}"
        return subprocess.CompletedProcess(argv, code, stdout=out, stderr=f"err of {argv[1]}")

    return run


@pytest.mark.parametrize(
    ("printed", "named"),
    [
        ("", "printed no test summary"),
        (
            "Passed!  - Failed:     0, Passed:     0, Skipped:     0, Total:     0, Duration: 1 ms - x.dll",
            "ran no tests",
        ),
        ("Passed!  - Failed:     0, Passed:   267, Skipped:     1, Total:   268, Duration: 5 s - x.dll", "skipped 1"),
    ],
    ids=["no-summary", "none-ran", "one-skipped"],
)
def test_a_test_run_that_exits_0_without_running_every_test_fails(
    monkeypatch: pytest.MonkeyPatch, printed: str, named: str
) -> None:
    # A solution that lost its test project exits 0 and prints nothing; a skipped test hides a case as surely
    def run(argv, **_kwargs):
        return subprocess.CompletedProcess(argv, 0, stdout=printed if argv[1] == "test" else "", stderr="")

    monkeypatch.setattr(shutil, "which", lambda _name: "dotnet")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv(REQUIRE_DOTNET, "1")
    kind, message = _outcome()
    assert kind == "fail", message
    assert f"dotnet test {SOLUTION} -c Debug --no-build" in message and named in message, message


def test_a_nonzero_exit_fails_naming_the_command_and_its_output(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(shutil, "which", lambda _name: "dotnet")
    monkeypatch.setattr(subprocess, "run", _fake_run([0, 0, 1, 0, 0, 0], calls))
    monkeypatch.setenv(REQUIRE_DOTNET, "1")
    kind, message = _outcome()
    assert kind == "fail", message
    assert f"dotnet build {SOLUTION} -c Debug --no-restore -warnaserror exited 1" in message
    assert "out of build" in message and "err of build" in message
    assert calls == list(COMMANDS[:3]), "a failure stops the run: nothing after it runs"


def _format_failing(times: int, said: str, calls: list[tuple[str, ...]], code: int = 4):
    """A fake run whose ``dotnet format`` fails ``times`` times, exiting ``code`` and printing ``said``, then passes;
    every other command passes."""
    left = [times]

    def run(argv, **_kwargs):
        calls.append(tuple(argv))
        if argv[1] == "format" and left[0] > 0:
            left[0] -= 1
            return subprocess.CompletedProcess(argv, code, stdout="", stderr=said)
        return subprocess.CompletedProcess(argv, 0, stdout=_said(argv), stderr="")

    return run


def test_a_format_that_lost_its_cli_probe_runs_once_more(monkeypatch: pytest.MonkeyPatch) -> None:
    # The SDK's own dotnet format can lose its `dotnet --version` probe's output on a loaded machine (dotnet/sdk#44957)
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(shutil, "which", lambda _name: "dotnet")
    monkeypatch.setattr(subprocess, "run", _format_failing(1, f"\n{LOST_CLI}\n", calls))
    monkeypatch.setenv(REQUIRE_DOTNET, "1")
    # A retry that passes still says so, in pytest's warnings summary, so the race cannot recur unseen
    with pytest.warns(UserWarning, match=r"dotnet format .* lost its dotnet CLI probe .*dotnet/sdk/issues/44957"):
        assert run_the_library() == [" ".join(argv) for argv in COMMANDS]
    assert calls == [COMMANDS[0], COMMANDS[1], *COMMANDS[1:]], "format ran twice, and everything after it once"


def test_a_format_that_loses_its_cli_probe_twice_fails_with_both_outputs(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(shutil, "which", lambda _name: "dotnet")
    monkeypatch.setattr(subprocess, "run", _format_failing(2, f"\n{LOST_CLI}\n", calls))
    monkeypatch.setenv(REQUIRE_DOTNET, "1")
    with pytest.warns(UserWarning, match="lost its dotnet CLI probe"):
        kind, message = _outcome()
    assert kind == "fail", message
    assert f"dotnet format {SOLUTION} --verify-no-changes --no-restore exited 4" in message, message
    assert message.count(LOST_CLI) == 2, f"both runs' output is shown: {message}"
    assert calls == [COMMANDS[0], COMMANDS[1], COMMANDS[1]], "no third run, and nothing after format"


@pytest.mark.parametrize(
    ("said", "code"),
    [("Formatting error: whitespace in Sampler.cs", 2), (f"\n{LOST_CLI}\n", 0)],
    ids=["another-failure", "the-sentence-on-a-pass"],
)
def test_format_runs_once_more_only_for_the_lost_cli_probe(
    monkeypatch: pytest.MonkeyPatch, said: str, code: int
) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(shutil, "which", lambda _name: "dotnet")
    monkeypatch.setattr(subprocess, "run", _format_failing(1, said, calls, code))
    monkeypatch.setenv(REQUIRE_DOTNET, "1")
    kind, message = _outcome()
    if code == 0:
        assert kind == "ran", message
        assert calls == list(COMMANDS), "a format that passed is not run again"
    else:
        assert kind == "fail", message
        assert calls == [COMMANDS[0], COMMANDS[1]], "a format failure of another kind is not run again"


def test_no_other_command_runs_once_more_for_the_lost_cli_sentence(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []

    def run(argv, **_kwargs):
        calls.append(tuple(argv))
        if argv[1] == "build":
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr=LOST_CLI)
        return subprocess.CompletedProcess(argv, 0, stdout=_said(argv), stderr="")

    monkeypatch.setattr(shutil, "which", lambda _name: "dotnet")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv(REQUIRE_DOTNET, "1")
    kind, message = _outcome()
    assert kind == "fail", message
    assert calls == list(COMMANDS[:3]), "only format's probe is known to race"


def test_every_command_runs_from_the_root_in_order_quietly(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: list[tuple[tuple[str, ...], Path, dict[str, str]]] = []

    def run(argv, cwd, env, **_kwargs):
        seen.append((tuple(argv), cwd, env))
        return subprocess.CompletedProcess(argv, 0, stdout=_said(argv), stderr="")

    monkeypatch.setattr(shutil, "which", lambda _name: "dotnet")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv(REQUIRE_DOTNET, "1")
    monkeypatch.setenv("HOG_NOISE_KEPT", "kept")
    assert run_the_library(tmp_path) == [" ".join(argv) for argv in COMMANDS]
    assert [(argv, cwd) for argv, cwd, _env in seen] == [(argv, tmp_path) for argv in COMMANDS]
    for argv, _cwd, env in seen:
        assert {k: env.get(k) for k in QUIET} == QUIET, f"{' '.join(argv)}: telemetry and the logo are off"
        assert env.get("HOG_NOISE_KEPT") == "kept", f"{' '.join(argv)}: the environment is kept, not replaced"


def test_a_dotnet_that_cannot_start_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(argv, **_kwargs):
        raise FileNotFoundError("no such file")

    monkeypatch.setattr(shutil, "which", lambda _name: "dotnet")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv(REQUIRE_DOTNET, "1")
    assert _outcome() == ("fail", f"dotnet restore {SOLUTION} --locked-mode: could not start (no such file)")


def test_a_restore_that_cannot_reach_nuget_skips_with_its_message_where_dotnet_is_not_required(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, ...]] = []
    said = f"\nerror {UNREACHABLE}: Unable to load the service index for source https://api.nuget.org/v3/index.json."
    monkeypatch.setattr(shutil, "which", lambda _name: "dotnet")
    monkeypatch.setattr(subprocess, "run", _fake_run([1], calls, said))
    monkeypatch.delenv(REQUIRE_DOTNET, raising=False)
    monkeypatch.delenv("CI", raising=False)
    kind, message = _outcome()
    assert kind == "skip", message
    assert f"error {UNREACHABLE}: Unable to load the service index" in message
    assert calls == [COMMANDS[0]]


def test_a_restore_that_cannot_reach_nuget_fails_where_dotnet_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    said = f"\nerror {UNREACHABLE}: Unable to load the service index for source https://api.nuget.org/v3/index.json."
    monkeypatch.setattr(shutil, "which", lambda _name: "dotnet")
    monkeypatch.setattr(subprocess, "run", _fake_run([1], calls, said))
    monkeypatch.setenv(REQUIRE_DOTNET, "1")
    kind, message = _outcome()
    assert kind == "fail", message
    assert f"dotnet restore {SOLUTION} --locked-mode exited 1" in message and UNREACHABLE in message


def test_a_restore_failing_otherwise_fails_where_dotnet_is_not_required(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    said = "\nerror NU1004: The packages lock file is inconsistent with the project dependencies."
    monkeypatch.setattr(shutil, "which", lambda _name: "dotnet")
    monkeypatch.setattr(subprocess, "run", _fake_run([1], calls, said))
    monkeypatch.delenv(REQUIRE_DOTNET, raising=False)
    monkeypatch.delenv("CI", raising=False)
    kind, message = _outcome()
    assert kind == "fail", message
    assert "NU1004" in message


# ---- where it runs: HOG_NOISE_REQUIRE_DOTNET=1 requires it, CI without it skips, and locally it runs where dotnet is


def _all_pass(calls: list[tuple[str, ...]]):
    def run(argv, **_kwargs):
        calls.append(tuple(argv))
        return subprocess.CompletedProcess(argv, 0, stdout=_said(argv), stderr="")

    return run


def test_where_dotnet_is_required_a_missing_dotnet_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    monkeypatch.setenv(REQUIRE_DOTNET, "1")
    monkeypatch.delenv("CI", raising=False)
    assert _outcome() == ("fail", f"dotnet not on PATH, and {REQUIRE_DOTNET}=1 requires it")


def test_where_dotnet_is_required_everything_runs_in_ci_too(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(shutil, "which", lambda _name: "dotnet")
    monkeypatch.setattr(subprocess, "run", _all_pass(calls))
    monkeypatch.setenv(REQUIRE_DOTNET, "1")
    monkeypatch.setenv("CI", "true")
    run_the_library()
    assert calls == list(COMMANDS)


@pytest.mark.parametrize("found", ["dotnet", None])
def test_in_ci_without_the_requirement_it_skips_naming_the_job_that_runs_it(
    monkeypatch: pytest.MonkeyPatch, found: str | None
) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(shutil, "which", lambda _name: found)
    monkeypatch.setattr(subprocess, "run", _all_pass(calls))
    monkeypatch.delenv(REQUIRE_DOTNET, raising=False)
    monkeypatch.setenv("CI", "true")
    assert _outcome() == ("skip", f"the C# tests run in ci.yml's check job ({REQUIRE_DOTNET})")
    assert calls == [], "a leg that does not require dotnet builds nothing, even where the runner has one"


@pytest.mark.parametrize("value", ["", "0"])
def test_locally_a_missing_dotnet_skips_with_the_reason(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    monkeypatch.setenv(REQUIRE_DOTNET, value)
    monkeypatch.delenv("CI", raising=False)
    assert _outcome() == ("skip", "dotnet not on PATH")


def test_locally_with_dotnet_everything_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(shutil, "which", lambda _name: "dotnet")
    monkeypatch.setattr(subprocess, "run", _all_pass(calls))
    monkeypatch.delenv(REQUIRE_DOTNET, raising=False)
    monkeypatch.delenv("CI", raising=False)
    run_the_library()
    assert calls == list(COMMANDS)


@pytest.mark.parametrize("value", ["true", "yes", "2"])
def test_a_require_value_other_than_0_or_1_fails_rather_than_skipping(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(REQUIRE_DOTNET, value)
    monkeypatch.setenv("CI", "true")
    assert _outcome() == ("fail", f"{REQUIRE_DOTNET} is {value!r}: set it to 1, or 0, or leave it unset")
