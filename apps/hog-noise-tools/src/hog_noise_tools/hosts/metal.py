"""
HogNoise tools: the Metal host. ``noise.metal`` compiled by Apple's ``metal`` and ``metallib``, loaded with
``newLibraryWithData`` by a persistent Objective-C++ harness, ``apps/hog-noise-tools/hosts/metal``, on the default
Metal device: on CI's macOS runner, Apple's paravirtual GPU.
Package: hog_noise_tools.hosts.metal

The harness reads no file. This module hashes ``noise.metal`` and the tables against the manifest, compiles the source
to a ``metallib`` with increment 1's compile gate (``compile_shaders.metal_commands``), and sends the library down the
harness's standard input once per entry point, as every harness takes one program per entry point; each dispatch is
one request and one reply (``harness``, and the frames in ``frames.h``). The harness is built by ``build.sh``
(clang++), by hand or by CI, never by this module.
"""

from __future__ import annotations

import logging as _logging
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from hog_noise import shaders
from hog_noise_tools import compile_shaders
from hog_noise_tools.hosts import HostUnavailable, verified, verified_tables
from hog_noise_tools.hosts.harness import FRAMES, Harness, built
from hog_noise_tools.repo import APP_ROOT

_MODULE_NAME = "hog_noise_tools.hosts.metal"
__version__ = "0.1.0"
__updated__ = "2026-12-19"
_LOGGER = _logging.getLogger(_MODULE_NAME)

HARNESS_DIR = APP_ROOT / "hosts" / "metal"
SOURCE = HARNESS_DIR / "metal_host.mm"
EXE = HARNESS_DIR / "metal_host"
NAME = "metal"
#: What a missing toolchain says: since Xcode 26 it is a component Xcode downloads apart.
NO_TOOLCHAIN = "Xcode's Metal toolchain is not here: xcodebuild -downloadComponent MetalToolchain"


def harness() -> Path:
    """
    The built harness. Never built here: CI builds it; by hand, ``build.sh``.

    :raises HostUnavailable: Not macOS, not built, or older than its source or ``frames.h``, naming the build script.
    """
    if sys.platform != "darwin":
        raise HostUnavailable("Metal needs macOS")
    return built(EXE, (SOURCE, FRAMES), HARNESS_DIR / "build.sh")


def compile_metallib(source: str) -> bytes:
    """
    ``source`` compiled by Apple's ``metal`` and linked by ``metallib``, as the compile gate does, in a folder of its
    own.

    :raises HostUnavailable: Xcode's Metal toolchain is not here.
    :raises RuntimeError: A call timed out, refused the source with its output, or wrote nothing: a finding, never a
        skip.
    """
    xcrun = compile_shaders.metal_tool()
    if xcrun is None:
        raise HostUnavailable(NO_TOOLCHAIN)
    with tempfile.TemporaryDirectory(prefix="hog-noise-metal-") as tmp:
        src = Path(tmp) / shaders.file_name("metal")
        src.write_text(source, encoding="utf-8", newline="\n")
        air, lib = Path(tmp) / "noise.air", Path(tmp) / "noise.metallib"
        commands = compile_shaders.metal_commands(xcrun, str(src), str(air), str(lib))
        for cmd, out, tool in zip(commands, (air, lib), ("metal", "metallib"), strict=True):
            try:
                done = subprocess.run(cmd, capture_output=True, text=True, timeout=compile_shaders.TIMEOUT)
            except subprocess.TimeoutExpired as e:
                raise RuntimeError(f"{tool} did not finish within {compile_shaders.TIMEOUT} s") from e
            said = (done.stdout + done.stderr).strip()
            tail = f": {said}" if said else ""
            if done.returncode != 0:
                raise RuntimeError(f"{tool} refused {src.name}{tail}")
            if not out.is_file():
                raise RuntimeError(f"{tool} exited 0 and wrote no {out.name}{tail}")
        program = lib.read_bytes()
    _LOGGER.info(f"metal: {xcrun} compiled and linked {len(program)} bytes")
    return program


def open_host() -> Harness:
    """
    ``noise.metal`` on the default Metal device.

    :raises HostUnavailable: As `harness` and `compile_metallib`, or no Metal device here.
    :raises RuntimeError: The compiler or Metal refused the program or a pipeline: a finding, never a skip.
    """
    exe = harness()
    _LOGGER.info(f"{NAME}: harness {exe}")
    lib = compile_metallib(verified("metal"))
    return Harness(NAME, [str(exe), "--api", "metal"], [lib] * len(shaders.ENTRY_POINTS), verified_tables())


if __name__ == "__main__":
    _logging.basicConfig(level=_logging.INFO)
    from hog_noise import NoiseParams
    from hog_noise_tools.hosts import HostSampler

    xs = np.linspace(-100, 100, 5, dtype=np.float32)
    host = open_host()
    s = HostSampler(NoiseParams(frequency=0.01), host)
    print(host.target, np.round(s.sample_points(xs, xs, np.zeros(5, np.float32), np.empty(5, np.float32)), 5))
    host.close()
