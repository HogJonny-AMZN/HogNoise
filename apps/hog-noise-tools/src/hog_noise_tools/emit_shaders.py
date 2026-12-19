"""
HogNoise tools: write naga's HLSL, GLSL and SPIR-V of noise.wgsl, the MSL emitter's Metal, the tables and the manifest
into hog_noise/shaders/.
Package: hog_noise_tools.emit_shaders

    make shaders                      # == uv run hog-noise-emit-shaders
    HOG_NOISE_NAGA=/path/to/naga make shaders
    HOG_NOISE_MSL=/path/to/hog-noise-msl make shaders

The naga that writes them is pinned (``apps/hog-noise-tools/naga-version.txt``, the stage 3 spec's decision 2): a
different version is refused before anything runs. The MSL emitter (``packages/rust/hog-noise-msl``, run through
``cargo run`` unless ``HOG_NOISE_MSL`` names a built one) is built from naga's library at the same pin, and is refused
the same way (the Metal spec's S3). Every file is built in a temporary folder beside the destination; a naga or MSL
emitter failure, an empty output, or a binding table that cannot be read whole from what they wrote refuses with nothing
written (ledger P-13). Only then is each file replaced, one atomic replace per file, the manifest last, and an emitted
file the run no longer writes is removed. A failure while replacing is reported as partial, naming what was replaced.
Text is written LF, and every hash is ``shaders.sha256``.
"""

from __future__ import annotations

import argparse
import json
import logging as _logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from hog_noise import shaders, tables
from hog_noise_tools.repo import APP_ROOT, REPO_ROOT

_MODULE_NAME = "hog_noise_tools.emit_shaders"
__version__ = "0.1.0"
__updated__ = "2026-11-18"
_LOGGER = _logging.getLogger(_MODULE_NAME)

NAGA_ENV = "HOG_NOISE_NAGA"
PIN_FILE = APP_ROOT / "naga-version.txt"
GLSL_PROFILE = "core430"
WGSL = shaders.path("wgsl")
DEST = shaders.path("hlsl").parent
WORKGROUP_SIZE = 64
DISPATCH = "point_index = gid.x + gid.y * 65535 * 64"
#: Seconds one naga call may take; it writes each file in well under one.
TIMEOUT = 300
#: Names this emitter owns in the destination; anything else there (README.md, __init__.py) is left alone.
_OWNED = re.compile(r"^(noise\.[\w.]+|tables\.f32|manifest\.json)$")
#: A WGSL resource declaration, its two attributes in either order and with any whitespace (WGSL allows both).
_WGSL_BINDING = re.compile(
    r"(?:@group\s*\(\s*(?P<g1>\d+)\s*\)\s*@binding\s*\(\s*(?P<b1>\d+)\s*\)"
    r"|@binding\s*\(\s*(?P<b2>\d+)\s*\)\s*@group\s*\(\s*(?P<g2>\d+)\s*\))"
    r"\s*var(?:<[^>]*>)?\s+(?P<name>\w+)"
)
#: Every ``@binding`` attribute, read or not: the count the declarations read must reach.
_WGSL_BINDING_ATTR = re.compile(r"@binding\b")


class EmitError(RuntimeError):
    """The emitter refused; nothing was written."""


class PartialWrite(EmitError):
    """Replacing the files failed part way: the destination holds a mixed set until the next run."""


def pinned_version() -> str:
    """The naga-cli version the shaders are written with."""
    return PIN_FILE.read_text(encoding="utf-8").strip()


def default_naga() -> list[str]:
    """``HOG_NOISE_NAGA`` if set, else ``naga`` on PATH."""
    return [os.environ.get(NAGA_ENV) or "naga"]


def check_naga(naga: Sequence[str], pin: str) -> None:
    """Refuse a naga that is missing or not the pinned version, saying how to install the pinned one."""
    install = f"cargo install naga-cli --version {pin} --locked"
    try:
        done = subprocess.run([*naga, "--version"], capture_output=True, text=True, check=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        raise EmitError(f"cannot run naga ({' '.join(naga)}): {exc}; {install}") from exc
    found = done.stdout.strip()
    if not found.split():
        raise EmitError(f"{' '.join(naga)} printed no version for --version; {install}")
    if found.split()[-1] != pin:
        raise EmitError(
            f"naga {found} at {' '.join(naga)}, but the pin is {pin}: {install} --root <folder>, then set {NAGA_ENV} "
            f"to its bin/naga"
        )
    _LOGGER.info(f"naga {pin} at {' '.join(naga)}")


MSL_ENV = "HOG_NOISE_MSL"
#: Seconds the MSL emitter may take: a cold ``cargo run --release`` builds naga first. The limit ends the process
#: ``subprocess`` started; through ``cargo run`` that is cargo, and ``hog-noise-msl``, its child, may outlive it
#: (``run_msl_command`` keeps it from holding the refusal back). ``HOG_NOISE_MSL`` naming a built binary is the way
#: to a limit that ends the emitter itself.
BUILD_TIMEOUT = 1800
METAL_FILE = "noise.metal"
#: The MSL emitter's manifest ``command``.
METAL_COMMAND = f"hog-noise-msl noise.wgsl {METAL_FILE}"
_METAL_LANGUAGE = re.compile(r"// language: metal(\d+)\.(\d+)")
_METAL_SLOT = re.compile(r"\[\[buffer\((\d+)\)\]\]")
_METAL_SIZES = re.compile(r"\b_buffer_sizes\s*\[\[buffer\((\d+)\)\]\]")
_METAL_SIZES_STRUCT = re.compile(r"struct\s+_mslBufferSizes\s*\{(?P<body>[^}]*)\}")
_METAL_SIZES_FIELD = re.compile(r"\buint\s+(size(\d+))\s*;")


def default_msl() -> list[str]:
    """``HOG_NOISE_MSL`` if set, else the workspace's ``hog-noise-msl`` through ``cargo run`` (the Metal spec's S3)."""
    if os.environ.get(MSL_ENV):
        return [os.environ[MSL_ENV]]
    return ["cargo", "run", "--locked", "--release", "-q", "-p", "hog-noise-msl", "--"]


def run_msl_command(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """Run the MSL emitter with its output in temporary files, not pipes, within ``BUILD_TIMEOUT``.

    After a timeout ``subprocess.run`` kills the process it started and, on Windows, then reads its pipes to the end;
    a child holding them (``hog-noise-msl`` under ``cargo run``) would keep the refusal back until it exited. Files
    have no end to wait for, so the timeout refuses on time on every system.

    :raises subprocess.TimeoutExpired: When the emitter runs past ``BUILD_TIMEOUT``.
    :raises OSError: When it cannot start.
    """
    with (
        tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as out,
        tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as err,
    ):
        done = subprocess.run(
            list(argv), stdout=out, stderr=err, text=True, check=False, timeout=BUILD_TIMEOUT, cwd=REPO_ROOT
        )
        out.seek(0)
        err.seek(0)
        return subprocess.CompletedProcess(done.args, done.returncode, out.read(), err.read())


def check_msl(msl: Sequence[str], pin: str) -> None:
    """Refuse an MSL emitter that cannot start, fails, prints no version, or is built from another naga than ``pin``."""
    command = " ".join(msl)
    try:
        done = run_msl_command([*msl, "--version"])
    except subprocess.TimeoutExpired as exc:
        raise EmitError(f"the MSL emitter ({command}) did not answer --version in {BUILD_TIMEOUT} s") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise EmitError(
            f"cannot run the MSL emitter ({command}): {exc}; install Rust (rustup, https://rustup.rs) for cargo, or "
            f"set {MSL_ENV} to a built hog-noise-msl"
        ) from exc
    if done.returncode != 0:
        raise EmitError(f"the MSL emitter ({command}) failed for --version (rc {done.returncode}): {done.stderr[:400]}")
    found = done.stdout.strip()
    if not found.split():
        raise EmitError(f"the MSL emitter ({command}) printed no version for --version")
    if found.split()[-1] != pin:
        raise EmitError(f"the MSL emitter ({command}) is built from naga {found.split()[-1]}, but the pin is {pin}")
    _LOGGER.info(f"{found} at {command}")


def kernel_params(text: str, entry_point: str) -> str:
    """Kernel ``entry_point``'s parameter list in ``noise.metal``: from ``kernel void <name>(`` to the first ``) {``.

    :raises EmitError: When there is no such kernel, or its list never closes.
    """
    found = re.search(rf"\bkernel\s+void\s+{re.escape(entry_point)}\s*\(", text)
    if found is None:
        raise EmitError(f"no kernel void {entry_point}( in {METAL_FILE}")
    end = text.find(") {", found.end())
    if end < 0:
        raise EmitError(f"kernel {entry_point}'s parameter list never closes in {METAL_FILE}")
    return text[found.end() : end]


def msl_bindings(text: str, declared: list[tuple[int, int, str]]) -> dict[int, int]:
    """Each binding's ``[[buffer(n)]]`` slot, read from every ``<name> [[buffer(n)]]`` in the kernels' parameter lists.

    :raises EmitError: When a binding is in no kernel, or at more than one slot (ledger P-13).
    """
    params = "\n".join(kernel_params(text, ep) for ep in shaders.ENTRY_POINTS)
    slots = {}
    for _, binding, name in declared:
        found = sorted({int(m) for m in re.findall(rf"\b{re.escape(name)}\s*\[\[buffer\((\d+)\)\]\]", params)})
        if not found:
            raise EmitError(f"binding {binding} ({name}): no [[buffer(n)]] in {METAL_FILE}")
        if len(found) > 1:
            raise EmitError(f"binding {binding} ({name}) is at more than one slot: {found}")
        slots[binding] = found[0]
    return slots


def msl_facts(text: str) -> dict[str, Any]:
    """The manifest's top-level ``msl`` block, read from ``noise.metal``: its language version, the sizes buffer's slot
    and fields, and each entry point's kernel; every kernel's slots are checked distinct.

    :raises EmitError: When the language line, the sizes struct or a kernel is missing, a kernel takes one slot twice,
        or the sizes buffer is at different slots (ledger P-13).
    """
    language = _METAL_LANGUAGE.match(text)
    if language is None:
        raise EmitError(f"{METAL_FILE}'s first line is not // language: metal<major>.<minor>")
    sizes_struct = _METAL_SIZES_STRUCT.search(text)
    if sizes_struct is None:
        raise EmitError(f"no struct _mslBufferSizes in {METAL_FILE}")
    fields = [{"field": f, "binding": int(n)} for f, n in _METAL_SIZES_FIELD.findall(sizes_struct["body"])]
    members = [m for m in sizes_struct["body"].split(";") if m.strip()]
    if not fields or len(fields) != len(members):
        raise EmitError(
            f"_mslBufferSizes has {len(members)} members, {len(fields)} read as uint size<n>: a sizes buffer the "
            f"manifest cannot describe whole"
        )
    sizes: set[int] = set()
    for ep in shaders.ENTRY_POINTS:
        params = kernel_params(text, ep)
        taken = [int(n) for n in _METAL_SLOT.findall(params)]
        twice = sorted({n for n in taken if taken.count(n) > 1})
        if twice:
            raise EmitError(f"kernel {ep}: slot {twice[0]} twice")
        found = {int(n) for n in _METAL_SIZES.findall(params)}
        if not found:
            raise EmitError(f"kernel {ep} takes no _buffer_sizes in {METAL_FILE}")
        sizes |= found
    if len(sizes) != 1:
        raise EmitError(f"the sizes buffer is at more than one slot: {sorted(sizes)}")
    return {
        "lang_version": f"{language[1]}.{language[2]}",
        "sizes_buffer": {"buffer": sizes.pop(), "fields": fields},
        "entry_points": {ep: ep for ep in shaders.ENTRY_POINTS},
    }


def jobs() -> list[tuple[str, list[str]]]:
    """Each emitted file and the naga arguments that write it, the output path last."""
    out: list[tuple[str, list[str]]] = [("noise.hlsl", []), ("noise.spv", [])]
    out += [
        (f"noise.{ep}.comp", ["--profile", GLSL_PROFILE, "--entry-point", ep, "--shader-stage", "compute"])
        for ep in shaders.ENTRY_POINTS
    ]
    return out


def expected_files() -> set[str]:
    """Every file one run writes: naga's shaders, the MSL emitter's, the tables and the manifest."""
    return {name for name, _ in jobs()} | {METAL_FILE, shaders.TABLES_FILE, shaders.MANIFEST_FILE}


def strip_comments(wgsl: str) -> str:
    """The WGSL without its comments, read left to right as WGSL reads them: ``//`` to the line's end, ``/* */`` nested.

    Each comment becomes one space, so the tokens either side stay apart. An unterminated block comment runs to the end.
    """
    out: list[str] = []
    i, depth, n = 0, 0, len(wgsl)
    while i < n:
        pair = wgsl[i : i + 2]
        if depth:
            if pair in ("/*", "*/"):
                depth += 1 if pair == "/*" else -1
                i += 2
                if not depth:
                    out.append(" ")
            else:
                i += 1
        elif pair == "/*":
            depth, i = 1, i + 2
        elif pair == "//":
            end = wgsl.find("\n", i)
            i = n if end < 0 else end
            out.append(" ")
        else:
            out.append(wgsl[i])
            i += 1
    return "".join(out)


def wgsl_bindings(wgsl: str) -> list[tuple[int, int, str]]:
    """``(group, binding, name)`` for every resource the WGSL declares, comments ignored.

    :raises EmitError: When a ``@binding`` attribute is not part of a declaration this reader understands: a binding
        dropped from the manifest is refused, not written (ledger P-13).
    """
    code = strip_comments(wgsl)
    read = [(int(m["g1"] or m["g2"]), int(m["b1"] or m["b2"]), m["name"]) for m in _WGSL_BINDING.finditer(code)]
    attrs = len(_WGSL_BINDING_ATTR.findall(code))
    if attrs != len(read):
        raise EmitError(f"{attrs} @binding attributes, {len(read)} read: a declaration the emitter cannot parse")
    return read


def declared_bindings() -> list[tuple[int, int, str]]:
    """The WGSL's bindings; read before naga runs, so a source with none is refused at once.

    :raises EmitError: When the WGSL declares no binding (ledger P-13: an input that yields nothing).
    """
    declared = wgsl_bindings(WGSL.read_text(encoding="utf-8"))
    if not declared:
        raise EmitError(f"no @group/@binding declaration found in {WGSL.name}")
    return declared


def bindings(build: Path, declared: list[tuple[int, int, str]]) -> list[dict[str, Any]]:
    """The binding table per language, read from what was emitted, so a naga rename shows in the manifest's diff.

    :raises EmitError: When a binding has no HLSL register or no GLSL block in any entry point: a table a host cannot
        use is refused, not written (ledger P-13).
    """
    hlsl = (build / "noise.hlsl").read_text(encoding="utf-8")
    metal = msl_bindings((build / METAL_FILE).read_text(encoding="utf-8"), declared)
    glsl = {ep: (build / f"noise.{ep}.comp").read_text(encoding="utf-8") for ep in shaders.ENTRY_POINTS}
    rows = []
    for group, binding, name in declared:
        register = re.search(rf"\b{name}\s*:\s*register\(([btu]\d+)\)", hlsl)
        var = f"_group_{group}_binding_{binding}_cs"
        blocks = {}
        for ep, text in glsl.items():
            # naga writes `layout(std140) uniform Params_block_0Compute { Params _group_0_binding_0_cs; };`: the
            # variable is the block's one member, and an entry point that does not use a binding has no block for it.
            found = re.search(rf"(\w+)\s*\{{[^}}]*\b{var}\b", text)
            if found:
                blocks[ep] = found.group(1)
        if register is None or not blocks:
            missing = "no HLSL register" if register is None else "no GLSL block in any entry point"
            raise EmitError(f"binding {binding} ({name}): {missing} in what naga wrote")
        rows.append({
            "binding": binding, "wgsl": name, "hlsl": register.group(1),
            "glsl": {"variable": var, "blocks": blocks}, "spirv": {"set": group, "binding": binding},
            "msl": {"buffer": metal[binding]},
        })  # fmt: skip
    return rows


def build(naga: Sequence[str], pin: str, folder: Path, msl: Sequence[str]) -> dict[str, Any]:
    """Write every file into ``folder`` and return the manifest; raise ``EmitError`` on any failure or empty file."""
    declared = declared_bindings()
    files: dict[str, Any] = {}
    for name, args in jobs():
        out = folder / name
        cmd = [*naga, *args, str(WGSL), str(out)]
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=TIMEOUT)
        except (OSError, subprocess.SubprocessError) as exc:
            raise EmitError(f"naga could not write {name}: {exc}") from exc
        if done.returncode != 0:
            raise EmitError(f"naga failed writing {name} (rc {done.returncode}): {done.stderr.strip()[:400]}")
        if not out.is_file() or out.stat().st_size == 0:
            raise EmitError(f"naga wrote {name} empty or not at all")
        text = not name.endswith(".spv")
        if text:
            out.write_bytes(out.read_bytes().replace(b"\r\n", b"\n"))
        data = out.read_bytes()
        command = " ".join(["naga", *args, "noise.wgsl", name])
        files[name] = {"command": command, "text": text, "sha256": shaders.sha256(data, text=text), "bytes": len(data)}
        _LOGGER.info(f"{name}: {len(data):,} bytes")
    files[METAL_FILE] = run_msl(msl, folder / METAL_FILE)
    metal = msl_facts((folder / METAL_FILE).read_text(encoding="utf-8"))
    table = tables.binding_table().astype("<f4").tobytes()
    (folder / shaders.TABLES_FILE).write_bytes(table)
    files[shaders.TABLES_FILE] = {
        "command": "hog_noise.tables.binding_table(), float32 little-endian", "text": False,
        "sha256": shaders.sha256(table, text=False), "bytes": len(table),
    }  # fmt: skip
    return {
        "generator": _MODULE_NAME,
        "naga": pin,
        "wgsl": {
            "path": WGSL.relative_to(REPO_ROOT).as_posix(),
            "sha256": shaders.sha256(WGSL.read_bytes(), text=True),
        },
        "glsl_profile": GLSL_PROFILE,
        "workgroup_size": WORKGROUP_SIZE,
        "dispatch": DISPATCH,
        "files": files,
        "bindings": bindings(folder, declared),
        "msl": metal,
    }


def run_msl(msl: Sequence[str], out: Path) -> dict[str, Any]:
    """Write ``noise.metal`` to ``out`` with the MSL emitter, LF, and return its manifest entry.

    :raises EmitError: When the emitter cannot start or fails, or writes the file empty or not at all.
    """
    cmd = [*msl, str(WGSL), str(out)]
    try:
        done = run_msl_command(cmd)
    except subprocess.TimeoutExpired as exc:
        raise EmitError(f"the MSL emitter did not finish writing {out.name} in {BUILD_TIMEOUT} s") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise EmitError(f"the MSL emitter could not write {out.name}: {exc}") from exc
    if done.returncode != 0:
        raise EmitError(
            f"the MSL emitter failed writing {out.name} (rc {done.returncode}): {done.stderr.strip()[:400]}"
        )
    if not out.is_file() or out.stat().st_size == 0:
        raise EmitError(f"the MSL emitter wrote {out.name} empty or not at all")
    out.write_bytes(out.read_bytes().replace(b"\r\n", b"\n"))
    data = out.read_bytes()
    _LOGGER.info(f"{out.name}: {len(data):,} bytes")
    return {"command": METAL_COMMAND, "text": True, "sha256": shaders.sha256(data, text=True), "bytes": len(data)}


def install(folder: Path, dest: Path, written: set[str]) -> None:
    """Replace ``dest``'s emitted files from ``folder``, the manifest last, then remove the stale ones.

    :raises PartialWrite: When a replace or a removal fails, naming the files already replaced.
    """
    order = sorted(written - {shaders.MANIFEST_FILE}) + [shaders.MANIFEST_FILE]
    done: list[str] = []
    try:
        for name in order:
            os.replace(folder / name, dest / name)
            done.append(name)
        for stale in (p for p in dest.iterdir() if p.is_file() and _OWNED.match(p.name) and p.name not in written):
            stale.unlink()
            _LOGGER.info(f"removed {stale.name}: no longer emitted")
    except OSError as exc:
        raise PartialWrite(
            f"{exc}; replaced {len(done)} of {len(order)} ({', '.join(done) or 'none'}): the folder is a mixed set, "
            f"rerun make shaders"
        ) from exc


def emit(
    naga: Sequence[str], dest: Path = DEST, pin: str | None = None, msl: Sequence[str] | None = None
) -> dict[str, Any]:
    """Check naga and the MSL emitter, build everything beside ``dest``, then replace ``dest``'s emitted files."""
    pin = pin or pinned_version()
    check_naga(naga, pin)
    msl = default_msl() if msl is None else msl
    check_msl(msl, pin)
    folder = Path(tempfile.mkdtemp(prefix=".emit-", dir=dest.parent))
    try:
        manifest = build(naga, pin, folder, msl)
        text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
        (folder / shaders.MANIFEST_FILE).write_bytes(text.encode("utf-8"))
        written = set(manifest["files"]) | {shaders.MANIFEST_FILE}
        install(folder, dest, written)
        _LOGGER.info(f"wrote {len(written)} files to {dest} with naga {pin}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return manifest


def main(argv: list[str] | None = None) -> int:
    """Emit the shaders; exit 1 with the reason when the emitter refuses or stops part way."""
    parser = argparse.ArgumentParser(prog="hog-noise-emit-shaders", description=(__doc__ or "").split("\n\n")[0])
    parser.parse_args(argv)
    _logging.basicConfig(level=_logging.INFO, format="%(message)s")
    try:
        emit(default_naga())
    except PartialWrite as exc:
        print(f"emit-shaders: stopped part way: {exc}", file=sys.stderr)
        return 1
    except EmitError as exc:
        print(f"emit-shaders: refused, nothing written: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
