"""
HogNoise tools: write the port spec under ``spec/`` from ``hog_noise``, and check that the committed one is current.
Package: hog_noise_tools.gen_spec

    make spec                          # == uv run hog-noise-spec
    uv run hog-noise-spec --check      # exit 1, naming each file, when spec/ is not what a run would write

What gets written is the spec's (``Docs/superpowers/specs/2026-12-12-language-neutral-spec.md``): the four tables as
little-endian float32, and a manifest of every generated file's sha256. Everything is built in memory first, so a
refusal writes nothing; then each file goes to a temporary name beside its destination and is replaced, the manifest
last. JSON is UTF-8, LF, ``indent=2``, ``sort_keys=True`` with a final newline, so every platform writes the same bytes.
``spec/PORTING.md`` is hand-written and left alone.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import logging as _logging
import os
import re
import sys
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hog_noise import params, tables
from hog_noise_tools.repo import REPO_ROOT

_MODULE_NAME = "hog_noise_tools.gen_spec"
__version__ = "0.1.0"
__updated__ = "2026-12-12"
_LOGGER = _logging.getLogger(_MODULE_NAME)

SPEC_DIR = REPO_ROOT / "spec"
MANIFEST = "manifest.json"
HAND_WRITTEN = frozenset({"PORTING.md"})
FORMAT = 1

#: The four tables in ``binding_table()``'s order, which is the ``binding_order`` a GPU host concatenates them in.
TABLES: dict[str, NDArray[np.float32]] = {
    "gradients_2d": tables.GRADIENTS_2D,
    "gradients_3d": tables.GRADIENTS_3D,
    "rand_vecs_2d": tables.RAND_VECS_2D,
    "rand_vecs_3d": tables.RAND_VECS_3D,
}
_LAYOUT = {
    "gradients_2d": "x, y pairs",
    "gradients_3d": "x, y, z, 0 quadruples",
    "rand_vecs_2d": "x, y pairs",
    "rand_vecs_3d": "x, y, z, 0 quadruples",
}
_SOURCE = "FastNoiseLite.h Lookup<float>"

#: The seven enums that are fields' types, then the one derived from them.
ENUMS: tuple[type[Enum], ...] = (
    params.NoiseType,
    params.FractalType,
    params.Rotation3D,
    params.DomainWarpType,
    params.PerturbType,
    params.CellularDistance,
    params.CellularReturn,
    params.Transform3D,
)
#: Each enum's caller-facing aliases, where it has them.
_ALIASES: dict[type[Enum], dict[str, Enum]] = {
    params.NoiseType: params.NOISE_TYPE_NAMES,
    params.FractalType: params.FRACTAL_TYPE_NAMES,
    params.DomainWarpType: params.DOMAIN_WARP_NAMES,
    params.PerturbType: params.PERTURB_NAMES,
    params.CellularDistance: params.CELLULAR_DISTANCE_NAMES,
    params.CellularReturn: params.CELLULAR_RETURN_NAMES,
}


@dataclasses.dataclass(frozen=True)
class Case:
    """A record case (the glossary's word): one input to ``NoiseParams.from_dict`` and what Python must do with it.

    ``input`` is as the file writes it: a non-finite number is the string ``"NaN"``, ``"Infinity"`` or
    ``"-Infinity"``, its field listed in ``nonfinite`` (the spec's S4). ``kind`` is ``None`` for an accepted input,
    else ``"invalid"`` (``ValueError``) or ``"unsupported"`` (``NotImplementedError``); ``field`` is the field a
    refusal is about, ``None`` for an unknown key.
    """

    id: str
    input: dict[str, Any]
    kind: str | None = None
    field: str | None = None
    nonfinite: tuple[str, ...] = ()


_SD = "SLOPE_DAMPED"
#: The accepted inputs the spec names: each normalisation, each transform and warp fractal, a negative gain.
_CORE: tuple[Case, ...] = (
    Case("defaults", {}),
    Case("octaves_zero", {"fractal_type": "FBM", "octaves": 0}),
    Case("octaves_negative", {"fractal_type": "FBM", "octaves": -3}),
    Case("perturb_octaves_zero", {"perturb": "GRADIENT_FRACTAL", "perturb_octaves": 0}),
    Case("int_in_float_field", {"frequency": 1}),
    Case("seed_past_int32_up", {"seed": 2**31}),
    Case("seed_past_int32_down", {"seed": -(2**31) - 1}),
    Case("gain_negative", {"fractal_type": "FBM", "octaves": 5, "gain": -0.5}),
    Case("transform_os2s", {"noise_type": "OPEN_SIMPLEX2S"}),
    Case("transform_perlin", {"noise_type": "PERLIN"}),
    Case("transform_xy", {"rotation_3d": "IMPROVE_XY_PLANES"}),
    Case("transform_xz", {"rotation_3d": "IMPROVE_XZ_PLANES"}),
    Case("warp_progressive", {"fractal_type": "DOMAIN_WARP_PROGRESSIVE", "domain_warp": "BASIC_GRID"}),
    Case("warp_independent", {"fractal_type": "DOMAIN_WARP_INDEPENDENT", "domain_warp": "OPEN_SIMPLEX2_REDUCED"}),
    Case("slope_damped", {"fractal_type": _SD, "slope_damping": 0}),
)


def _coverage(core: tuple[Case, ...]) -> tuple[Case, ...]:
    """One case per enum member no core case has, at the first field of its enum, the rest default (acceptance 4)."""
    fields = [f for f in dataclasses.fields(params.NoiseParams) if isinstance(f.default, Enum)]
    seen: dict[type[Enum], set[str]] = {}
    for case in core:
        for f in fields:
            seen.setdefault(type(f.default), set()).add(case.input.get(f.name, f.default.name))
    first: dict[type[Enum], str] = {}
    for f in fields:
        first.setdefault(type(f.default), f.name)
    return tuple(
        Case(f"{name}_{member.name.lower()}", {name: member.name})
        for enum, name in first.items()
        for member in sorted(enum, key=int)  # type: ignore[arg-type]
        if member.name not in seen[enum]
    )


ACCEPTED: tuple[Case, ...] = _CORE + _coverage(_CORE)
#: Every refusal the spec's *Facts* lists, once; ``slope_damping``'s three ways.
REFUSED: tuple[Case, ...] = (
    Case("unknown_field", {"not_a_field": 1}, "invalid", None),
    Case("enum_bad_name", {"noise_type": "OPEN_SIMPLEX3"}, "invalid", "noise_type"),
    Case("enum_alias_not_a_name", {"noise_type": "simplex"}, "invalid", "noise_type"),
    Case("enum_as_int", {"noise_type": 0}, "invalid", "noise_type"),
    Case("bool_for_int", {"octaves": True}, "invalid", "octaves"),
    Case("string_for_number", {"frequency": "0.01"}, "invalid", "frequency"),
    Case("float_for_int", {"octaves": 3.0}, "invalid", "octaves"),
    Case("slope_damping_negative", {"slope_damping": -1.0}, "invalid", "slope_damping"),
    Case("slope_damping_nan", {"slope_damping": "NaN"}, "invalid", "slope_damping", ("slope_damping",)),
    Case("slope_damping_inf", {"slope_damping": "Infinity"}, "invalid", "slope_damping", ("slope_damping",)),
    Case("lookup_cellular", {"cellular_lookup_type": "CELLULAR"}, "invalid", "cellular_lookup_type"),
    Case("sd_white", {"fractal_type": _SD, "noise_type": "WHITE_NOISE"}, "invalid", "noise_type"),
    Case("sd_warp", {"fractal_type": _SD, "domain_warp": "BASIC_GRID"}, "unsupported", "domain_warp"),
    Case("sd_perturb", {"fractal_type": _SD, "perturb": "GRADIENT"}, "unsupported", "perturb"),
    Case("sd_cellular", {"fractal_type": _SD, "noise_type": "CELLULAR"}, "unsupported", "noise_type"),
)
_NONFINITE = {"NaN": float("nan"), "Infinity": float("inf"), "-Infinity": float("-inf")}
_KINDS: dict[str, type[Exception]] = {"invalid": ValueError, "unsupported": NotImplementedError}

#: A ``:param name: text`` line of a docstring.
_PARAM = re.compile(r"^\s*:param\s+(?P<name>\w+):(?P<text>.*)$")


class SpecError(Exception):
    """The generator refused; nothing was written."""


def _json(data: Any) -> bytes:
    """``data`` as the spec's JSON bytes: sorted keys, two-space indent, LF, a final newline."""
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def _table_files() -> dict[str, bytes]:
    return {f"tables/{name}.f32": array.astype("<f4").tobytes() for name, array in TABLES.items()}


def param_descriptions(doc: str) -> dict[str, str]:
    """Each ``:param <name>:`` entry of a docstring, its continuation lines joined onto one line."""
    out: dict[str, str] = {}
    name: str | None = None
    for line in doc.splitlines():
        found = _PARAM.match(line)
        if found:
            name = found["name"]
            out[name] = found["text"].strip()
        elif name is not None and line.strip() and not line.lstrip().startswith(":"):
            out[name] = f"{out[name]} {line.strip()}"
        else:
            name = None
    return out


def _enum_def(enum: type[Enum]) -> dict[str, Any]:
    members = sorted(enum, key=int)  # type: ignore[arg-type]
    entry: dict[str, Any] = {
        "type": "string",
        "enum": [m.name for m in members],
        "x-values": {m.name: int(m) for m in members},  # type: ignore[call-overload]
    }
    aliases = _ALIASES.get(enum)
    if aliases is not None:
        entry["x-aliases"] = {alias: member.name for alias, member in aliases.items()}
    return entry


def schema() -> dict[str, Any]:
    """``NoiseParams`` as a JSON Schema (2020-12) of the manifest's form, the eight enums under ``$defs``.

    :raises SpecError: When a field has no ``:param`` entry in ``NoiseParams``' docstring, naming it.
    """
    described = param_descriptions(params.NoiseParams.__doc__ or "")
    fields = dataclasses.fields(params.NoiseParams)
    missing = [f.name for f in fields if not described.get(f.name)]
    if missing:
        raise SpecError(f"NoiseParams has no :param entry for {', '.join(missing)}: document the field")
    defaults = params.NoiseParams().to_dict()
    properties: dict[str, Any] = {}
    for field in fields:
        prop: dict[str, Any] = {"default": defaults[field.name], "description": described[field.name]}
        if isinstance(field.default, Enum):
            prop["$ref"] = f"#/$defs/{type(field.default).__name__}"
        else:
            prop["type"] = "integer" if isinstance(field.default, int) else "number"
        properties[field.name] = prop
    properties["slope_damping"]["minimum"] = 0
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "NoiseParams",
        "description": "A NoiseParams record in the manifest's form (NoiseParams.to_dict); a missing field takes its "
        "default. The refusals JSON Schema cannot say are in params.cases.json.",
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "x-field-order": [f.name for f in fields],
        "$defs": {enum.__name__: _enum_def(enum) for enum in ENUMS},
    }


def _decoded(case: Case) -> dict[str, Any]:
    data = dict(case.input)
    for name in case.nonfinite:
        data[name] = _NONFINITE[data[name]]
    return data


def _accepted(case: Case) -> dict[str, Any]:
    try:
        record = params.NoiseParams.from_dict(_decoded(case))
    except Exception as exc:  # any refusal of an accepted case stops the run, whatever its type
        raise SpecError(f"case {case.id}: expected accepted, Python raised {type(exc).__name__}: {exc}") from exc
    return {
        "id": case.id,
        "input": case.input,
        "nonfinite": list(case.nonfinite),
        "normalised": record.to_dict(),
        "derived": {
            "fractal_bounding": record.fractal_bounding,
            "transform_3d": record.transform_3d.name,
            "warp_transform_3d": record.warp_transform_3d.name,
            "noise_fractal_type": record.noise_fractal_type.name,
            "warp_fractal": record.warp_fractal,
            "kernel_args": list(record.kernel_args()),
        },
    }


def _refused(case: Case) -> dict[str, Any]:
    expected = _KINDS[case.kind or ""]
    try:
        params.NoiseParams.from_dict(_decoded(case))
    except (ValueError, NotImplementedError) as exc:
        if not isinstance(exc, expected) or any(
            isinstance(exc, other) for other in _KINDS.values() if other is not expected
        ):
            raise SpecError(f"case {case.id}: expected {case.kind}, Python raised {type(exc).__name__}: {exc}") from exc
    except Exception as exc:  # neither kind: a port could not mirror it
        raise SpecError(f"case {case.id}: expected {case.kind}, Python raised {type(exc).__name__}: {exc}") from exc
    else:
        raise SpecError(f"case {case.id}: expected {case.kind}, Python accepted it")
    return {
        "id": case.id,
        "input": case.input,
        "nonfinite": list(case.nonfinite),
        "kind": case.kind,
        "field": case.field,
    }


def cases() -> dict[str, Any]:
    """What Python does with each of `ACCEPTED` and `REFUSED`, every outcome checked against the list first.

    :raises SpecError: When an outcome is not the one the list expects, naming the case's ``id``.
    """
    return {"accepted": [_accepted(c) for c in ACCEPTED], "refused": [_refused(c) for c in REFUSED]}


def build() -> dict[str, bytes]:
    """Every generated file by its posix path under ``spec/``, the manifest included.

    :raises SpecError: When the tables in their binding order are not ``binding_table()``, the two copies would part;
        or when the schema cannot be written (`schema`).
    """
    files = _table_files()
    files["params.schema.json"] = _json(schema())
    files["params.cases.json"] = _json(cases())
    joined = b"".join(files[f"tables/{name}.f32"] for name in TABLES)
    if joined != tables.binding_table().astype("<f4").tobytes():
        raise SpecError("the four tables in TABLES' order are not binding_table(): the binding order has changed")
    manifest = {
        "format": FORMAT,
        "files": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())},
        "tables": {
            name: {"file": f"tables/{name}.f32", "count": int(array.size), "layout": _LAYOUT[name], "source": _SOURCE}
            for name, array in TABLES.items()
        },
        "binding_order": list(TABLES),
    }
    files[MANIFEST] = _json(manifest)
    return files


def check(spec_dir: Path) -> list[str]:
    """One line per problem with ``spec_dir`` against what a run would write; empty when it is current.

    A generated file is reported missing, unreadable (it is there but cannot be read as a file, a folder say) or
    different; any other file in the folder but ``PORTING.md`` is reported as not generated.
    """
    expected = build()
    if spec_dir.exists() and not spec_dir.is_dir():
        return [f"{spec_dir.name}: not a folder; it should hold the port spec"]
    problems: list[str] = []
    for name, data in expected.items():
        path = spec_dir / name
        if not path.exists():
            problems.append(f"{name}: missing")
            continue
        try:
            found = path.read_bytes()
        except OSError as exc:
            problems.append(f"{name}: unreadable ({type(exc).__name__}: {exc.strerror or exc})")
            continue
        if found != data:
            problems.append(f"{name}: differs from what hog-noise-spec writes")
    if spec_dir.is_dir():
        try:
            present = sorted(p for p in spec_dir.rglob("*") if p.is_file())
        except OSError as exc:
            problems.append(f"{spec_dir.name}/: cannot list ({type(exc).__name__}: {exc.strerror or exc})")
            present = []
        for path in present:
            name = path.relative_to(spec_dir).as_posix()
            if name not in expected and name not in HAND_WRITTEN:
                problems.append(f"{name}: not generated by hog-noise-spec; remove it, or add it to the generator")
    return problems


class PartialWrite(SpecError):
    """Replacing the files failed part way: ``spec/`` holds a mixed set, and fails ``--check``, until the next run."""


def write(spec_dir: Path, files: dict[str, bytes]) -> None:
    """Write ``files`` under ``spec_dir``: each to a temporary name beside it, then replaced, the manifest last.

    :raises SpecError: When a file cannot be staged; nothing is replaced and no temporary file is left.
    :raises PartialWrite: When a replace fails, naming the files already replaced. The manifest is replaced last, so
        a folder left part way fails ``--check``.
    """
    order = sorted(name for name in files if name != MANIFEST) + ([MANIFEST] if MANIFEST in files else [])
    staged: list[tuple[Path, Path, str]] = []
    done: list[str] = []
    try:
        try:
            for name in order:
                dest = spec_dir / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                temp = dest.with_name(f".{dest.name}.tmp")
                staged.append((temp, dest, name))  # before writing, so a half-written temporary file is removed too
                temp.write_bytes(files[name])
        except OSError as exc:
            raise SpecError(f"nothing written: cannot stage {staged[-1][2]}: {exc}") from exc
        try:
            for temp, dest, name in staged:
                os.replace(temp, dest)
                done.append(name)
                _LOGGER.info(f"{name}: {len(files[name]):,} bytes")
        except OSError as exc:
            raise PartialWrite(
                f"{exc}; replaced {len(done)} of {len(order)} ({', '.join(done) or 'none'}): spec/ is a mixed set, "
                f"rerun make spec"
            ) from exc
    finally:
        for temp, _, _ in staged:
            temp.unlink(missing_ok=True)
    _LOGGER.info(f"wrote {len(order)} files to {spec_dir}")


def main(argv: list[str] | None = None) -> int:
    """Write ``spec/``, or with ``--check`` print each problem and exit 1 if there is any."""
    parser = argparse.ArgumentParser(prog="hog-noise-spec", description=(__doc__ or "").strip().split("\n")[0])
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 naming each file out of date")
    args = parser.parse_args(argv)
    _logging.basicConfig(level=_logging.INFO, format="%(message)s")
    try:
        if args.check:
            problems = check(SPEC_DIR)
            for line in problems:
                print(f"spec: {line}")
            if not problems:
                _LOGGER.info(f"{SPEC_DIR} is current")
            return 1 if problems else 0
        write(SPEC_DIR, build())
    except PartialWrite as exc:
        print(f"hog-noise-spec: stopped part way: {exc}", file=sys.stderr)
        return 1
    except SpecError as exc:
        print(f"hog-noise-spec: refused, nothing written: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
