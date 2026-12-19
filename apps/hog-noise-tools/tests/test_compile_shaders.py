"""
HogNoise tools: the compile script runs each language's own compiler on every emitted file.
Package: apps/hog-noise-tools/tests/test_compile_shaders
"""

import subprocess

import pytest

from hog_noise import shaders
from hog_noise_tools import compile_shaders as c


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def run(argv, **kwargs):
        seen.append([str(a) for a in argv])
        return subprocess.CompletedProcess(argv, 0, "version 1\n", "")

    monkeypatch.setattr(c.subprocess, "run", run)
    monkeypatch.setattr(c, "find", lambda name: f"/bin/{name}")
    return seen


def test_hlsl_compiles_every_entry_point_in_both_compilers(calls):
    assert c.main(["hlsl"]) == 0
    for ep in shaders.ENTRY_POINTS:
        assert any(a[0] == "/bin/fxc" and "cs_5_0" in a and ep in a for a in calls)
        assert any(a[0] == "/bin/dxc" and "cs_6_0" in a and ep in a for a in calls)


def test_glsl_validates_every_file_and_spirv_is_validated(calls):
    assert c.main(["glsl", "spirv"]) == 0
    assert sum(a[0] == "/bin/glslangValidator" and a[-1].endswith(".comp") for a in calls) == 5
    assert any(a[0] == "/bin/spirv-val" and a[-1].endswith("noise.spv") for a in calls)


def test_a_missing_compiler_fails_and_names_it(monkeypatch, capsys):
    monkeypatch.setattr(c, "find", lambda name: None)
    assert c.main(["spirv"]) == 2
    assert "spirv-val not found" in capsys.readouterr().err


def test_a_compile_error_fails_with_its_output(monkeypatch, calls, caplog):
    def run(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 1, "", "error X3000: syntax error")

    monkeypatch.setattr(c.subprocess, "run", run)
    with caplog.at_level("INFO", logger=c._MODULE_NAME):
        assert c.main(["hlsl"]) == 1
    assert any(r.levelname == "ERROR" and "X3000" in r.getMessage() for r in caplog.records)


def test_every_failure_is_counted_not_only_the_first(monkeypatch, calls, caplog, capsys):
    def run(argv, **kwargs):
        failed = "--version" not in argv and "sample_grid" in argv
        return subprocess.CompletedProcess(argv, int(failed), "", "error X3000" if failed else "")

    monkeypatch.setattr(c.subprocess, "run", run)
    with caplog.at_level("INFO", logger=c._MODULE_NAME):
        assert c.main(["hlsl"]) == 1
    lines = [r.getMessage() for r in caplog.records]
    assert sum(m.startswith("FAIL") for m in lines) == 2 and sum(m.startswith("ok  ") for m in lines) == 8
    assert "2 of 10 failed" in capsys.readouterr().out


def test_a_compiler_that_cannot_start_is_missing_not_a_crash(monkeypatch, calls, capsys):
    def run(argv, **kwargs):
        raise OSError("exec format error")

    monkeypatch.setattr(c.subprocess, "run", run)
    assert c.main(["spirv"]) == 2
    assert "spirv-val at /bin/spirv-val cannot run" in capsys.readouterr().err


def test_metal_compiles_the_shipped_file_then_links_it(calls):
    assert c.main(["metal"]) == 0
    assert calls[0] == ["/bin/xcrun", "-sdk", "macosx", "metal", "--version"]
    compiled = [a for a in calls if "--version" not in a]
    source = str(shaders.path("metal"))
    air, lib = compiled[0][-1], compiled[1][-1]
    assert air.endswith("out.air") and lib.endswith("out.metallib")
    assert compiled == [
        [
            "/bin/xcrun",
            "-sdk",
            "macosx",
            "metal",
            f"-std={c.METAL_STD}",
            "-Werror",
            "-Wno-unused-const-variable",
            "-c",
            source,
            "-o",
            air,
        ],
        ["/bin/xcrun", "-sdk", "macosx", "metallib", air, "-o", lib],
    ]


def test_a_failed_metal_compile_stops_the_chain_before_metallib(monkeypatch, calls, caplog, capsys):
    # metallib reads the .air the compile writes: run after a failed compile it fails again on a missing file, and the
    # one failure is counted twice (PR #127's first metal job: "2 of 2 failed")
    seen = []

    def run(argv, **kwargs):
        seen.append(list(argv))
        if "--version" in argv:
            return subprocess.CompletedProcess(argv, 0, "Apple metal version 1\n", "")
        if "metal" in argv:
            return subprocess.CompletedProcess(argv, 1, "", "error: unused variable [-Werror]")
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(c.subprocess, "run", run)
    with caplog.at_level("INFO", logger=c._MODULE_NAME):
        assert c.main(["metal"]) == 1
    assert not any("metallib" in argv for argv in seen)
    lines = [r.getMessage() for r in caplog.records]
    assert sum(m.startswith("FAIL") for m in lines) == 1
    assert any(m.startswith("skip") and "metallib" in m for m in lines)
    assert "1 of 1 failed" in capsys.readouterr().out


def test_a_metal_version_call_that_fails_is_a_missing_toolchain(monkeypatch, calls, capsys):
    def run(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 1, "", "error: cannot execute tool 'metal'")

    monkeypatch.setattr(c.subprocess, "run", run)
    assert c.main(["metal"]) == 2
    assert "xcodebuild -downloadComponent MetalToolchain" in capsys.readouterr().err


def test_metal_tool_is_none_without_xcrun_and_when_its_version_call_fails(monkeypatch, calls):
    assert c.metal_tool() == "/bin/xcrun"
    monkeypatch.setattr(c, "find", lambda name: None)
    assert c.metal_tool() is None
    monkeypatch.setattr(c, "find", lambda name: f"/bin/{name}")
    monkeypatch.setattr(c.subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, 1, "", ""))
    assert c.metal_tool() is None

    def cannot_start(argv, **kwargs):
        raise OSError("no such file")

    monkeypatch.setattr(c.subprocess, "run", cannot_start)
    assert c.metal_tool() is None


def test_the_metal_standard_is_the_manifests_language_version():
    assert f"macos-metal{shaders.manifest()['msl']['lang_version']}" == c.METAL_STD


def test_a_hung_compile_is_a_failure(monkeypatch, calls, caplog):
    def run(argv, **kwargs):
        if "--version" in argv:
            return subprocess.CompletedProcess(argv, 0, "v1\n", "")
        raise subprocess.TimeoutExpired(argv, kwargs.get("timeout"))

    monkeypatch.setattr(c.subprocess, "run", run)
    with caplog.at_level("INFO", logger=c._MODULE_NAME):
        assert c.main(["spirv"]) == 1
    assert any(r.levelname == "ERROR" and "timed out" in r.getMessage() for r in caplog.records)
