"""
HogNoise tools: compile every emitted shader with its own language's compiler, printing each compiler's version.
Package: hog_noise_tools.compile_shaders

    uv run hog-noise-compile-shaders hlsl            # fxc cs_5_0 and dxc cs_6_0, every entry point (Windows)
    uv run hog-noise-compile-shaders glsl spirv      # glslangValidator per file, spirv-val (Ubuntu)
    uv run hog-noise-compile-shaders metal           # metal -Werror -Wno-unused-const-variable, metallib (macOS)

A compiler is found on PATH, or for fxc and dxc in the newest Windows SDK's x64 folder. Exit 0 when every file compiles,
1 when one does not (its output printed), 2 when a compiler is missing.
"""

from __future__ import annotations

import argparse
import logging as _logging
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from hog_noise import shaders

_MODULE_NAME = "hog_noise_tools.compile_shaders"
__version__ = "0.1.0"
__updated__ = "2026-11-25"
_LOGGER = _logging.getLogger(_MODULE_NAME)

SDK_BIN = Path("C:/Program Files (x86)/Windows Kits/10/bin")
#: Seconds one compile may take; each takes a few.
TIMEOUT = 300
NEEDS = {"hlsl": ("fxc", "dxc"), "glsl": ("glslangValidator",), "spirv": ("spirv-val",), "metal": ("xcrun",)}
#: Apple's Metal standard, the one the MSL emitter's ``LANG_VERSION`` writes; a test holds it to the manifest's.
METAL_STD = "macos-metal2.1"
#: Warnings as errors, but for module constants no kernel reads, which naga writes all of.
METAL_WARNINGS = ("-Werror", "-Wno-unused-const-variable")
#: The languages whose calls are a chain, each reading what the one before wrote: a failure skips the rest.
CHAINED = frozenset({"metal"})
#: What a missing Metal toolchain says: since Xcode 26 it is a component Xcode downloads apart.
METAL_TOOLCHAIN = "the Metal toolchain is not installed: xcodebuild -downloadComponent MetalToolchain"


def metal_tool() -> str | None:
    """``xcrun``, when ``xcrun -sdk macosx metal --version`` runs: None when either is missing. It logs that version
    line, so a caller does not run it again; the Metal host uses it too (the Metal spec's S5)."""
    xcrun = find("xcrun")
    if xcrun is None:
        return None
    try:
        done = subprocess.run(
            [xcrun, "-sdk", "macosx", "metal", "--version"], capture_output=True, text=True, check=False, timeout=60
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    first = next(iter((done.stdout or done.stderr).strip().splitlines()), "")
    _LOGGER.info(f"xcrun: {xcrun}: metal: {first}")
    return xcrun


def metal_commands(xcrun: str, source: str, air: str, lib: str) -> list[list[str]]:
    """Apple's two calls for ``source``, in order: compile to ``air`` with warnings as errors, then link ``lib``.

    One warning is let through: naga writes every WGSL module constant, and those no kernel reads are
    ``-Wunused-const-variable`` (PR #127's first ``metal`` job); every other warning still fails the compile (S5).
    """
    return [
        [xcrun, "-sdk", "macosx", "metal", f"-std={METAL_STD}", *METAL_WARNINGS, "-c", source, "-o", air],
        [xcrun, "-sdk", "macosx", "metallib", air, "-o", lib],
    ]


#: Each HLSL compiler's arguments before ``-E <entry point> -Fo <out> <source>``: the profiles this gate proves, which
#: the HLSL hosts compile with too (``hog_noise_tools.hosts.hlsl``).
HLSL_ARGS = {"fxc": ("-nologo", "-T", "cs_5_0"), "dxc": ("-T", "cs_6_0")}


def find(name: str) -> str | None:
    """``name`` on PATH, else (fxc, dxc) in the newest Windows SDK's ``x64`` folder."""
    on_path = shutil.which(name)
    if on_path or name not in ("fxc", "dxc") or not SDK_BIN.is_dir():
        return on_path
    found = sorted(SDK_BIN.glob(f"10.*/x64/{name}.exe"))
    return str(found[-1]) if found else None


def commands(language: str, tool: dict[str, str], out: Path) -> list[list[str]]:
    """Every compiler call for ``language``."""
    if language == "hlsl":
        src = str(shaders.path("hlsl"))
        return [
            [tool[name], *HLSL_ARGS[name], "-E", ep, "-Fo", str(out), src]
            for name in ("fxc", "dxc")
            for ep in shaders.ENTRY_POINTS
        ]
    if language == "glsl":
        return [[tool["glslangValidator"], str(shaders.path("glsl", ep))] for ep in shaders.ENTRY_POINTS]
    if language == "metal":
        source = str(shaders.path("metal"))
        return metal_commands(tool["xcrun"], source, str(out.with_suffix(".air")), str(out.with_suffix(".metallib")))
    return [[tool["spirv-val"], str(shaders.path("spirv"))]]


def main(argv: list[str] | None = None) -> int:
    """Compile the named languages; see the module's docstring for the exit codes."""
    parser = argparse.ArgumentParser(prog="hog-noise-compile-shaders", description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("languages", nargs="+", choices=sorted(NEEDS))
    args = parser.parse_args(argv)
    _logging.basicConfig(level=_logging.INFO, format="%(message)s")
    tool: dict[str, str] = {}
    for name in (n for lang in args.languages for n in NEEDS[lang]):
        found = find(name)
        if found is None:
            print(f"compile-shaders: {name} not found on PATH or in the Windows SDK", file=sys.stderr)
            return 2
        if name == "xcrun":
            # Its version is metal's, through xcrun (S5): a failure there is a missing toolchain, not a compile error
            xcrun = metal_tool()
            if xcrun is None:
                print(f"compile-shaders: {METAL_TOOLCHAIN}", file=sys.stderr)
                return 2
            tool[name] = xcrun
            continue
        # fxc has no version option and prints only a complaint; its path, the SDK's folder, names its build.
        try:
            version = subprocess.run([found, "--version"], capture_output=True, text=True, check=False, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"compile-shaders: {name} at {found} cannot run: {exc}", file=sys.stderr)
            return 2
        tool[name] = found
        first = next(iter((version.stdout or version.stderr).strip().splitlines()), "")
        _LOGGER.info(f"{name}: {found}: {first}")
    failed = total = 0
    with tempfile.TemporaryDirectory() as tmp:
        for lang in args.languages:
            broken = False
            for cmd in commands(lang, tool, Path(tmp) / "out.bin"):
                shown = " ".join([Path(cmd[0]).name, *cmd[1:]])
                if broken:
                    _LOGGER.info(f"skip {shown}: the call before it failed")
                    continue
                total += 1
                try:
                    done = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=TIMEOUT)
                    output, ok = f"{done.stdout}{done.stderr}", done.returncode == 0
                except (OSError, subprocess.SubprocessError) as exc:
                    output, ok = str(exc), False
                if ok:
                    _LOGGER.info(f"ok   {shown}")
                else:
                    failed += 1
                    _LOGGER.error(f"FAIL {shown}\n{output}")
                    broken = lang in CHAINED
    print(f"compile-shaders: {failed} of {total} failed" if failed else f"compile-shaders: {total} of {total} compiled")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
