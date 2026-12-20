"""
HogNoise tools: the Metal host's own paths, beside test_hosts' acceptance: what is a skip (not macOS, no harness, no
Metal toolchain) and what is an error (Apple's compiler or Metal refusing the program), which must never be a skip.
Package: apps/hog-noise-tools/tests/hosts/test_metal
"""

import os
import subprocess

import pytest

from hog_noise import shaders
from hog_noise_tools import hosts
from hog_noise_tools.hosts import HostUnavailable, harness, metal, verified, verified_tables


def test_off_macos_the_host_is_unavailable(monkeypatch):
    monkeypatch.setattr(metal.sys, "platform", "linux")
    with pytest.raises(HostUnavailable, match="Metal needs macOS"):
        metal.harness()


def test_a_harness_never_built_is_unavailable_naming_the_build_script(monkeypatch, tmp_path):
    monkeypatch.setattr(metal.sys, "platform", "darwin")
    monkeypatch.setattr(metal, "EXE", tmp_path / "metal_host")
    with pytest.raises(HostUnavailable, match=r"not built: run .*build\.sh"):
        metal.harness()


@pytest.mark.parametrize("stale", ["SOURCE", "FRAMES"])
def test_a_harness_older_than_its_source_or_frames_h_is_unavailable(monkeypatch, tmp_path, stale):
    exe = tmp_path / "metal_host"
    sources = {"SOURCE": tmp_path / "metal_host.mm", "FRAMES": tmp_path / "frames.h"}
    for source in sources.values():
        source.write_text("// a source")
        os.utime(source, (1_000_000, 1_000_000))
    exe.write_bytes(b"")
    os.utime(exe, (2_000_000, 2_000_000))
    os.utime(sources[stale], (3_000_000, 3_000_000))
    monkeypatch.setattr(metal.sys, "platform", "darwin")
    monkeypatch.setattr(metal, "EXE", exe)
    for name, path in sources.items():
        monkeypatch.setattr(metal, name, path)
    with pytest.raises(HostUnavailable, match=rf"older than {sources[stale].name}: run .*build\.sh"):
        metal.harness()


def test_no_metal_toolchain_is_unavailable(monkeypatch):
    monkeypatch.setattr(metal.compile_shaders, "metal_tool", lambda: None)
    with pytest.raises(HostUnavailable, match="MetalToolchain"):
        metal.compile_metallib("kernel void k() {}")


def test_a_compile_that_fails_is_an_error_not_a_skip(monkeypatch):
    monkeypatch.setattr(metal.compile_shaders, "metal_tool", lambda: "/bin/xcrun")

    def run(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 1, "", "error: expected ';'")

    monkeypatch.setattr(metal.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="error: expected ';'") as caught:
        metal.compile_metallib("kernel void k() {")
    assert not isinstance(caught.value, HostUnavailable)


def test_a_failed_metal_call_skips_metallib(monkeypatch):
    """Apple's two calls are a chain: metallib on an .air never written would fail a second time for one fault."""
    monkeypatch.setattr(metal.compile_shaders, "metal_tool", lambda: "/bin/xcrun")
    ran = []

    def run(argv, **kwargs):
        ran.append(argv[3])
        return subprocess.CompletedProcess(argv, 1, "", "error: expected ';'")

    monkeypatch.setattr(metal.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="metal refused"):
        metal.compile_metallib("kernel void k() {")
    assert ran == ["metal"]


def test_a_compiler_that_exits_0_and_writes_nothing_is_an_error(monkeypatch):
    monkeypatch.setattr(metal.compile_shaders, "metal_tool", lambda: "/bin/xcrun")
    monkeypatch.setattr(metal.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", ""))
    with pytest.raises(RuntimeError, match=r"metal exited 0 and wrote no noise\.air$") as caught:
        metal.compile_metallib("kernel void k() {}")
    assert not isinstance(caught.value, HostUnavailable)


def test_a_compiler_past_its_timeout_is_an_error_naming_it(monkeypatch):
    def too_slow(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(metal.compile_shaders, "metal_tool", lambda: "/bin/xcrun")
    monkeypatch.setattr(metal.subprocess, "run", too_slow)
    with pytest.raises(RuntimeError, match=f"metal did not finish within {metal.compile_shaders.TIMEOUT} s") as caught:
        metal.compile_metallib("kernel void k() {}")
    assert not isinstance(caught.value, HostUnavailable)


def _unavailable(e: HostUnavailable):
    """A skip naming why Metal is not here, or a failure when HOG_NOISE_REQUIRE_HOST names metal (as test_hosts)."""
    required = {h.strip() for h in os.environ.get(hosts.REQUIRE_ENV, "").split(",")}
    if metal.NAME in required:
        pytest.fail(f"{hosts.REQUIRE_ENV} names {metal.NAME}, but {e}")
    pytest.skip(f"{metal.NAME}: {e}")


def test_a_required_metal_that_is_not_here_fails_rather_than_skips(monkeypatch):
    """P-37: under HOG_NOISE_REQUIRE_HOST naming metal, these tests' skips are failures, as test_hosts' are."""
    monkeypatch.setenv(hosts.REQUIRE_ENV, "glsl,metal")
    # BaseException, so a skip is caught here and seen as the wrong outcome, not reported as this test's own skip
    with pytest.raises(BaseException) as caught:
        _unavailable(HostUnavailable("no Mac"))
    assert caught.type is pytest.fail.Exception, caught.type
    assert str(caught.value) == "HOG_NOISE_REQUIRE_HOST names metal, but no Mac"


def test_metal_not_required_is_a_skip(monkeypatch):
    monkeypatch.setenv(hosts.REQUIRE_ENV, "spirv-naga")
    with pytest.raises(BaseException) as caught:
        _unavailable(HostUnavailable("no Mac"))
    assert caught.type is pytest.skip.Exception, caught.type
    assert str(caught.value) == "metal: no Mac"


@pytest.fixture
def built():
    try:
        return metal.harness()
    except HostUnavailable as e:
        _unavailable(e)


def _harness(exe, programs, api="metal"):
    return harness.Harness(metal.NAME, [str(exe), "--api", api], programs, verified_tables())


def test_bytes_that_are_not_a_metallib_are_an_error_not_a_skip(built):
    with pytest.raises(RuntimeError, match=r"newLibraryWithData \(sample_points_3d\) failed") as caught:
        _harness(built, [b"abc"] * len(shaders.ENTRY_POINTS))
    assert not isinstance(caught.value, HostUnavailable)


def test_a_library_without_the_named_function_is_an_error_naming_it(built):
    """P5: noise.metal with its sample_grid kernel renamed, compiled whole, so the library is valid but lacks it."""
    source = verified("metal")
    assert source.count("kernel void sample_grid(") == 1, "noise.metal has no one sample_grid kernel to rename"
    try:
        lib = metal.compile_metallib(source.replace("kernel void sample_grid(", "kernel void sample_gri_("))
    except HostUnavailable as e:
        _unavailable(e)
    with pytest.raises(RuntimeError, match=r"newFunctionWithName \(sample_grid\): no such function"):
        _harness(built, [lib] * len(shaders.ENTRY_POINTS))


def test_a_pipeline_that_allows_fewer_than_64_threads_is_refused_naming_it(built):
    """P3's negative control: sample_points_3d capped at 32 threads per threadgroup, below the README's 64."""
    source = verified("metal")
    kernel = "kernel void sample_points_3d("
    assert source.count(kernel) == 1, "noise.metal has no one sample_points_3d kernel to cap"
    try:
        lib = metal.compile_metallib(source.replace(kernel, "[[max_total_threads_per_threadgroup(32)]] " + kernel))
    except HostUnavailable as e:
        _unavailable(e)
    with pytest.raises(RuntimeError, match=r"sample_points_3d allows \d+ threads per threadgroup, not 64"):
        _harness(built, [lib] * len(shaders.ENTRY_POINTS))


def test_an_unknown_api_is_refused_by_the_harness(built):
    with pytest.raises(RuntimeError, match="unknown --api vulkan: metal"):
        _harness(built, [b""] * len(shaders.ENTRY_POINTS), api="vulkan")


def test_the_harness_ends_when_its_input_closes(built):
    try:
        host = metal.open_host()
    except HostUnavailable as e:
        _unavailable(e)
    process = host.process
    host.close()
    assert process.returncode == 0
