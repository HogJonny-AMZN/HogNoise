"""
HogNoise tools: write the C# port's ``Tables.g.cs`` from ``spec/tables/``, and check that the committed one is current.
Package: hog_noise_tools.gen_csharp_tables

    make csharp-tables                           # == uv run hog-noise-csharp-tables, after make spec
    uv run hog-noise-csharp-tables --check       # exit 1, naming the file, when it is not what a run would write

What gets written is the C# port's spec's (*The tables*, S4): ``internal static class Tables`` with one
``internal static readonly float[]`` per table, each built once from a ``uint[]`` of the values' bit patterns, so no
float's text is parsed and every bit is the spec's. Each table file is checked against ``spec/manifest.json``'s sha256
and its count first, and a refusal writes nothing. The file is built in memory, written to a temporary name beside it
and replaced, UTF-8 without a BOM, LF, with a final newline, so every platform writes the same bytes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging as _logging
import os
import struct
import sys
from pathlib import Path

from hog_noise_tools.repo import REPO_ROOT

_MODULE_NAME = "hog_noise_tools.gen_csharp_tables"
__version__ = "0.1.0"
__updated__ = "2026-12-21"
_LOGGER = _logging.getLogger(_MODULE_NAME)

SPEC_DIR = REPO_ROOT / "spec"
OUT_FILE = REPO_ROOT / "packages" / "csharp" / "HogNoise" / "src" / "Tables.g.cs"
MANIFEST = "manifest.json"
COMMAND = "hog-noise-csharp-tables"

#: Each table of the spec, its C# name and its count of float32 values, in the manifest's binding order.
TABLES: dict[str, tuple[str, int]] = {
    "gradients_2d": ("Gradients2D", 256),
    "gradients_3d": ("Gradients3D", 256),
    "rand_vecs_2d": ("RandVecs2D", 512),
    "rand_vecs_3d": ("RandVecs3D", 1024),
}
#: Bit patterns a line, in the file.
PER_LINE = 8


class TablesError(Exception):
    """The command refused; nothing was written."""


def _read(path: Path, name: str) -> bytes:
    """The file's bytes. Missing only when the read says no such file: ``exists()`` is False for a path it cannot
    resolve too (a cycle of links), which is unreadable, not missing."""
    try:
        return path.read_bytes()
    except FileNotFoundError as exc:
        raise TablesError(f"{name}: missing") from exc
    except OSError as exc:
        raise TablesError(f"{name}: unreadable ({type(exc).__name__}: {exc.strerror or exc})") from exc


#: Windows' device names, upper case, which no part of a table path may be (the C# harness's ``Devices``).
_DEVICES = frozenset(
    ["CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"]
    + [f"{port}{n}" for port in ("COM", "LPT") for n in [*"123456789", "\u00b9", "\u00b2", "\u00b3"]]
)


def _inside(spec_dir: Path, file: str) -> Path:
    """The manifest's ``file`` under ``spec_dir``, refused before it is read when it is empty, uses ``\\``, is absolute,
    has a ``:`` (a drive, or a stream), has a ``..``, names a device, or resolves through a link to outside
    ``spec_dir`` (as the C# harness's ``Inside`` does for ``vectors/``)."""
    parts = file.split("/")
    # ':' is a drive or an NTFS stream; a device name opens the device on Windows, whatever follows its first '.'
    device = any(part.split(".")[0].rstrip(" ").upper() in _DEVICES for part in parts)
    if not file or "\\" in file or ":" in file or file.startswith("/") or ".." in parts or device:
        raise TablesError(f"{MANIFEST}: {file!r}: a table path is relative, uses '/', and stays inside spec/")
    path = spec_dir / file
    try:
        real = path.resolve()
        root = spec_dir.resolve()
    except (OSError, RuntimeError):
        return path  # a path that cannot be resolved is the read's to report, as unreadable
    if not real.is_relative_to(root):
        raise TablesError(f"{MANIFEST}: {file}: resolves outside spec/, so it stays inside only by name")
    return path


def _manifest(spec_dir: Path) -> dict:
    data = _read(spec_dir / MANIFEST, MANIFEST)
    try:
        manifest = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TablesError(f"{MANIFEST}: unreadable ({exc})") from exc
    if not isinstance(manifest, dict):
        raise TablesError(f"{MANIFEST}: unreadable (not a JSON object)")
    for key in ("tables", "files"):
        if not isinstance(manifest.get(key, {}), dict):
            raise TablesError(f"{MANIFEST}: '{key}' is not an object")
    return manifest


def _bits(spec_dir: Path, manifest: dict, name: str, count: int) -> tuple[int, ...]:
    """The table's values as their bit patterns, after its file's length and sha256 are checked."""
    entry = manifest.get("tables", {}).get(name)
    if not isinstance(entry, dict) or not isinstance(entry.get("file"), str):
        raise TablesError(f"{MANIFEST}: does not list {name}")
    file = entry["file"]
    digest = manifest.get("files", {}).get(file)
    if not isinstance(digest, str):
        raise TablesError(f"{MANIFEST}: has no sha256 for {file}")
    data = _read(_inside(spec_dir, file), file)
    if len(data) != 4 * count:
        raise TablesError(f"{file}: {len(data)} bytes, not {4 * count} (four bytes times {count:,})")
    found = hashlib.sha256(data).hexdigest()
    if found != digest:
        raise TablesError(f"{file}: sha256 {found} is not the manifest's {digest}")
    return struct.unpack(f"<{count}I", data)


def build(spec_dir: Path) -> bytes:
    """``Tables.g.cs``'s bytes from the tables under ``spec_dir``.

    :raises TablesError: When the manifest or a table file is missing, unreadable, of the wrong length or not its
        sha256.
    """
    manifest = _manifest(spec_dir)
    lines = [
        f"// Generated by {COMMAND} from spec/tables/, FastNoiseLite's tables: do not edit; run make csharp-tables.",
        "using System;",
        "",
        "namespace HogNoise",
        "{",
        "    /// <summary>FastNoiseLite's lookup tables as float32, each built once from its bit patterns.</summary>",
        "    internal static class Tables",
        "    {",
    ]
    for name, (field, count) in TABLES.items():
        bits = _bits(spec_dir, manifest, name, count)
        layout = manifest["tables"][name].get("layout", "")
        lines += [
            f"        /// <summary>spec/tables/{name}.f32: {count:,} values, {layout}.</summary>",
            f"        internal static readonly float[] {field} = FromBits(new uint[]",
            "        {",
        ]
        for start in range(0, count, PER_LINE):
            row = ", ".join(f"0x{b:08X}u" for b in bits[start : start + PER_LINE])
            lines.append(f"            {row},")
        lines += ["        });", ""]
    lines += [
        "        private static float[] FromBits(uint[] bits)",
        "        {",
        "            var values = new float[bits.Length];",
        "            for (int i = 0; i < bits.Length; i++)",
        "            {",
        "                values[i] = BitConverter.Int32BitsToSingle(unchecked((int)bits[i]));",
        "            }",
        "            return values;",
        "        }",
        "    }",
        "}",
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def check(spec_dir: Path, out_file: Path) -> list[str]:
    """One line per problem with ``out_file`` against what a run would write from ``spec_dir``; empty when current."""
    try:
        expected = build(spec_dir)
    except TablesError as exc:
        return [str(exc)]
    try:
        found = _read(out_file, out_file.name)
    except TablesError as exc:
        return [str(exc)]
    return [] if found == expected else [f"{out_file.name}: differs from what {COMMAND} writes"]


def write(out_file: Path, data: bytes) -> None:
    """Write ``data`` to ``out_file`` through a temporary name beside it, replaced; no temporary file is left.

    :raises TablesError: When the file cannot be written; it is unchanged.
    """
    temp = out_file.with_name(f".{out_file.name}.tmp")
    try:
        temp.write_bytes(data)
        os.replace(temp, out_file)
    except OSError as exc:
        raise TablesError(f"cannot write {out_file.name}: {exc}") from exc
    finally:
        temp.unlink(missing_ok=True)
    _LOGGER.info(f"{out_file}: {len(data):,} bytes")


def main(argv: list[str] | None = None) -> int:
    """Write ``Tables.g.cs``, or with ``--check`` print each problem and exit 1 if there is any."""
    parser = argparse.ArgumentParser(prog=COMMAND, description=(__doc__ or "").strip().split("\n")[0])
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 naming the file when out of date")
    args = parser.parse_args(argv)
    _logging.basicConfig(level=_logging.INFO, format="%(message)s")
    if args.check:
        problems = check(SPEC_DIR, OUT_FILE)
        for line in problems:
            print(f"csharp tables: {line}")
        if not problems:
            _LOGGER.info(f"{OUT_FILE} is current")
        return 1 if problems else 0
    try:
        write(OUT_FILE, build(SPEC_DIR))
    except TablesError as exc:
        print(f"{COMMAND}: refused, nothing written: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
