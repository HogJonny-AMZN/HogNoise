"""
HogNoise tools: the port spec under ``spec/`` is what ``hog_noise`` says, and ``--check`` names any drift.
Package: apps/hog-noise-tools/tests/test_gen_spec
"""

import dataclasses
import hashlib
import json
from enum import Enum
from pathlib import Path
from typing import Any

import pytest

from hog_noise import params as p
from hog_noise import shaders, tables
from hog_noise_tools import gen_spec as g

_ARRAYS = {
    "gradients_2d": tables.GRADIENTS_2D,
    "gradients_3d": tables.GRADIENTS_3D,
    "rand_vecs_2d": tables.RAND_VECS_2D,
    "rand_vecs_3d": tables.RAND_VECS_3D,
}


@pytest.fixture(scope="module")
def built() -> dict[str, bytes]:
    return g.build()


@pytest.fixture
def copy(tmp_path: Path, built: dict[str, bytes]) -> Path:
    """A ``spec/`` written whole from one build, as the committed one is."""
    folder = tmp_path / "spec"
    folder.mkdir()
    g.write(folder, built)
    return folder


# --- the committed spec is current (task 4): drift fails the gate, on both CI legs (S5) ------------------------------


def test_committed_spec_is_current() -> None:
    assert g.check(g.SPEC_DIR) == [], "spec/ is out of date: run `make spec` (uv run hog-noise-spec) and commit it"


# --- the tables and the manifest (task 1)-----------------------------------------------------------------------------


def test_a_second_build_gives_the_same_bytes(built: dict[str, bytes]) -> None:
    assert g.build() == built


def test_each_table_file_is_its_arrays_little_endian_float32(built: dict[str, bytes]) -> None:
    for name, array in _ARRAYS.items():
        assert built[f"tables/{name}.f32"] == array.astype("<f4").tobytes(), name


def test_the_tables_in_binding_order_are_the_shaders_tables_byte_for_byte(built: dict[str, bytes]) -> None:
    manifest = json.loads(built[g.MANIFEST])
    assert manifest["binding_order"] == list(g.TABLES)
    joined = b"".join(built[manifest["tables"][name]["file"]] for name in manifest["binding_order"])
    assert joined == shaders.tables()


def test_every_sha256_in_the_manifest_is_its_files(built: dict[str, bytes]) -> None:
    manifest = json.loads(built[g.MANIFEST])
    assert set(manifest["files"]) == set(built) - {g.MANIFEST}
    for name, digest in manifest["files"].items():
        assert hashlib.sha256(built[name]).hexdigest() == digest, name


def test_the_manifest_describes_each_table(built: dict[str, bytes]) -> None:
    manifest = json.loads(built[g.MANIFEST])
    assert manifest["format"] == 1
    for name, array in _ARRAYS.items():
        entry = manifest["tables"][name]
        assert entry["file"] == f"tables/{name}.f32"
        assert entry["count"] == array.size
        assert entry["source"] == "FastNoiseLite.h Lookup<float>"
        assert entry["layout"]


def test_the_text_files_are_lf_sorted_json_with_a_final_newline(built: dict[str, bytes]) -> None:
    for name, data in built.items():
        if name.endswith(".json"):
            text = data.decode("utf-8")
            assert "\r" not in text and text.endswith("\n"), name
            assert text == json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n", name


def test_check_is_empty_on_an_untouched_copy(copy: Path) -> None:
    assert g.check(copy) == []


def test_check_names_a_table_with_one_byte_changed(copy: Path) -> None:
    table = copy / "tables" / "gradients_3d.f32"
    data = bytearray(table.read_bytes())
    data[5] ^= 0x01
    table.write_bytes(bytes(data))
    problems = g.check(copy)
    assert len(problems) == 1 and "tables/gradients_3d.f32" in problems[0] and "differs" in problems[0]


def test_check_names_a_deleted_file(copy: Path) -> None:
    (copy / "params.cases.json").unlink()
    assert g.check(copy) == ["params.cases.json: missing"]


def test_check_says_once_when_the_folder_is_a_file(tmp_path: Path) -> None:
    folder = tmp_path / "spec"
    folder.write_text("not a folder\n", encoding="utf-8")
    problems = g.check(folder)
    assert len(problems) == 1 and "not a folder" in problems[0] and "missing" not in problems[0]


def test_check_reports_a_folder_it_cannot_list(copy: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(self: Path, pattern: str) -> Any:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "rglob", refuse)
    problems = g.check(copy)
    assert len(problems) == 1 and "cannot list" in problems[0] and "Permission denied" in problems[0]


def test_tables_out_of_binding_order_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(g, "TABLES", dict(reversed(list(g.TABLES.items()))))
    with pytest.raises(g.SpecError, match="binding"):
        g.build()


# --- writing: a failure says what it left (the review's finding 1) ---------------------------------------------------


def test_a_failure_while_staging_writes_nothing_and_leaves_no_temporary_file(
    tmp_path: Path, built: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "spec"
    real = Path.write_bytes
    calls: list[Path] = []

    def fail_second(self: Path, data: bytes) -> int:
        calls.append(self)
        if len(calls) == 2:
            real(self, data[:3])  # a part written before the disk filled
            raise OSError(28, "No space left on device")
        return real(self, data)

    monkeypatch.setattr(Path, "write_bytes", fail_second)
    with pytest.raises(g.SpecError, match="nothing written") as raised:
        g.write(folder, built)
    assert not isinstance(raised.value, g.PartialWrite)
    assert [p for p in folder.rglob("*") if p.is_file()] == []


def test_a_replace_that_fails_part_way_names_what_was_replaced(
    tmp_path: Path, built: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "spec"
    real = g.os.replace
    done: list[str] = []

    def fail_third(src: Path, dst: Path) -> None:
        if len(done) == 2:
            raise OSError(5, "Input/output error")
        real(src, dst)
        done.append(Path(dst).relative_to(folder).as_posix())

    monkeypatch.setattr(g.os, "replace", fail_third)
    with pytest.raises(g.PartialWrite) as raised:
        g.write(folder, built)
    message = str(raised.value)
    assert all(name in message for name in done) and "2 of 7" in message
    assert not (folder / g.MANIFEST).exists()  # the manifest is last, so the folder fails --check
    assert not [p for p in folder.rglob("*.tmp")]


def test_main_exits_1_saying_it_stopped_part_way(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(g, "SPEC_DIR", tmp_path / "spec")

    def fail(src: Path, dst: Path) -> None:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(g.os, "replace", fail)
    assert g.main([]) == 1
    assert "stopped part way" in capsys.readouterr().err


def test_main_logs_each_file_written_and_a_current_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(g, "SPEC_DIR", tmp_path / "spec")
    with caplog.at_level("INFO", logger="hog_noise_tools.gen_spec"):
        assert g.main([]) == 0
        assert g.main(["--check"]) == 0
    assert "tables/gradients_2d.f32: 1,024 bytes" in caplog.text
    assert "is current" in caplog.text


def test_check_names_a_stray_file(copy: Path) -> None:
    (copy / "extra.json").write_text("{}\n", encoding="utf-8")
    problems = g.check(copy)
    assert len(problems) == 1 and "extra.json" in problems[0] and "not generated" in problems[0]


def test_check_says_unreadable_not_missing_for_a_folder_where_a_file_should_be(copy: Path) -> None:
    table = copy / "tables" / "rand_vecs_3d.f32"
    table.unlink()
    table.mkdir()
    problems = g.check(copy)
    assert len(problems) == 1 and "tables/rand_vecs_3d.f32" in problems[0]
    assert "unreadable" in problems[0] and "missing" not in problems[0]


def test_check_leaves_porting_md_alone(copy: Path) -> None:
    (copy / "PORTING.md").write_text("# Porting\n", encoding="utf-8")
    assert g.check(copy) == []


def test_check_on_a_folder_that_is_not_there_names_every_file(tmp_path: Path, built: dict[str, bytes]) -> None:
    problems = g.check(tmp_path / "nowhere")
    assert len(problems) == len(built)


# --- params.schema.json (task 2) --------------------------------------------------------------------------------------

_ENUMS = (
    p.NoiseType,
    p.FractalType,
    p.Rotation3D,
    p.DomainWarpType,
    p.PerturbType,
    p.CellularDistance,
    p.CellularReturn,
    p.Transform3D,
)
_ALIASES = {
    "NoiseType": p.NOISE_TYPE_NAMES,
    "FractalType": p.FRACTAL_TYPE_NAMES,
    "DomainWarpType": p.DOMAIN_WARP_NAMES,
    "PerturbType": p.PERTURB_NAMES,
    "CellularDistance": p.CELLULAR_DISTANCE_NAMES,
    "CellularReturn": p.CELLULAR_RETURN_NAMES,
}


@pytest.fixture(scope="module")
def schema(built: dict[str, bytes]) -> dict[str, Any]:
    return json.loads(built["params.schema.json"])


def test_the_schema_is_an_object_of_the_fields_in_order_none_required(schema: dict[str, Any]) -> None:
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["type"] == "object" and schema["additionalProperties"] is False
    assert "required" not in schema
    # sort_keys puts the file's keys in order; the field order is its own list
    assert schema["x-field-order"] == [f.name for f in dataclasses.fields(p.NoiseParams)]
    assert set(schema["properties"]) == set(schema["x-field-order"])


def test_each_default_is_the_manifests_form(schema: dict[str, Any]) -> None:
    for name, value in p.NoiseParams().to_dict().items():
        assert schema["properties"][name]["default"] == value, name


def test_each_field_has_its_type_and_a_description(schema: dict[str, Any]) -> None:
    for field in dataclasses.fields(p.NoiseParams):
        prop = schema["properties"][field.name]
        assert prop["description"] and "\n" not in prop["description"], field.name
        if isinstance(field.default, Enum):
            assert prop["$ref"] == f"#/$defs/{type(field.default).__name__}", field.name
        elif isinstance(field.default, int):
            assert prop["type"] == "integer", field.name
        else:
            assert prop["type"] == "number", field.name


def test_slope_damping_has_a_minimum_of_0(schema: dict[str, Any]) -> None:
    assert schema["properties"]["slope_damping"]["minimum"] == 0


def test_each_enum_lists_its_names_in_value_order_with_values_and_aliases(schema: dict[str, Any]) -> None:
    assert set(schema["$defs"]) == {e.__name__ for e in _ENUMS}
    for enum in _ENUMS:
        entry = schema["$defs"][enum.__name__]
        assert entry["type"] == "string"
        assert entry["enum"] == [m.name for m in sorted(enum, key=int)]
        assert entry["x-values"] == {m.name: int(m) for m in enum}
        if enum.__name__ in _ALIASES:
            assert entry["x-aliases"] == {alias: m.name for alias, m in _ALIASES[enum.__name__].items()}
        else:
            assert "x-aliases" not in entry


def test_a_field_with_no_docstring_entry_is_refused_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = (p.NoiseParams.__doc__ or "").replace(":param gain:", ":param not_gain:")
    monkeypatch.setattr(p.NoiseParams, "__doc__", doc)
    with pytest.raises(g.SpecError, match="gain"):
        g.build()


# --- params.cases.json (task 3), read from the committed file ---------------------------------------------------------

_NONFINITE = {"NaN": float("nan"), "Infinity": float("inf"), "-Infinity": float("-inf")}


def _committed_cases() -> dict[str, Any]:
    return json.loads((g.SPEC_DIR / "params.cases.json").read_text(encoding="utf-8"))


def _decoded(entry: dict[str, Any]) -> dict[str, Any]:
    data = dict(entry["input"])
    for name in entry["nonfinite"]:
        data[name] = _NONFINITE[data[name]]
    return data


def test_every_accepted_case_normalises_and_derives_as_the_file_says() -> None:
    cases = _committed_cases()["accepted"]
    assert cases
    for entry in cases:
        record = p.NoiseParams.from_dict(_decoded(entry))
        assert record.to_dict() == entry["normalised"], entry["id"]
        derived = entry["derived"]
        assert record.fractal_bounding == derived["fractal_bounding"], entry["id"]
        assert record.transform_3d.name == derived["transform_3d"], entry["id"]
        assert record.warp_transform_3d.name == derived["warp_transform_3d"], entry["id"]
        assert record.noise_fractal_type.name == derived["noise_fractal_type"], entry["id"]
        assert record.warp_fractal == derived["warp_fractal"], entry["id"]
        assert list(record.kernel_args()) == derived["kernel_args"], entry["id"]


def test_every_refused_case_raises_its_kind_and_nothing_else() -> None:
    cases = _committed_cases()["refused"]
    assert cases
    for entry in cases:
        expected = {"invalid": ValueError, "unsupported": NotImplementedError}[entry["kind"]]
        other = NotImplementedError if expected is ValueError else ValueError
        with pytest.raises(expected) as raised:
            p.NoiseParams.from_dict(_decoded(entry))
        assert not isinstance(raised.value, other), entry["id"]


def test_every_enum_member_is_accepted_and_every_transform_derived_somewhere() -> None:
    cases = _committed_cases()["accepted"]
    seen: dict[str, set[str]] = {}
    for entry in cases:
        for field in dataclasses.fields(p.NoiseParams):
            if isinstance(field.default, Enum):
                seen.setdefault(type(field.default).__name__, set()).add(entry["normalised"][field.name])
    for enum in _ENUMS[:-1]:
        assert seen[enum.__name__] == {m.name for m in enum}, enum.__name__
    transforms = {e["derived"][k] for e in cases for k in ("transform_3d", "warp_transform_3d")}
    assert transforms == {m.name for m in p.Transform3D}
    assert {e["derived"]["warp_fractal"] for e in cases} == {0, 1, 2}
    assert any(e["input"].get("gain", 0) < 0 and e["normalised"]["octaves"] > 1 for e in cases)


#: Each refusal the spec's *Facts* lists, by the case that shows it, with its kind and field.
_FACTS = {
    "unknown_field": ("invalid", None),
    "enum_bad_name": ("invalid", "noise_type"),
    "enum_as_int": ("invalid", "noise_type"),
    "bool_for_int": ("invalid", "octaves"),
    "string_for_number": ("invalid", "frequency"),
    "float_for_int": ("invalid", "octaves"),
    "slope_damping_negative": ("invalid", "slope_damping"),
    "slope_damping_nan": ("invalid", "slope_damping"),
    "slope_damping_inf": ("invalid", "slope_damping"),
    "lookup_cellular": ("invalid", "cellular_lookup_type"),
    "sd_white": ("invalid", "noise_type"),
    "sd_warp": ("unsupported", "domain_warp"),
    "sd_perturb": ("unsupported", "perturb"),
    "sd_cellular": ("unsupported", "noise_type"),
}


def test_every_refusal_in_the_spec_appears_by_name() -> None:
    refused = {e["id"]: (e["kind"], e["field"]) for e in _committed_cases()["refused"]}
    assert {case: refused.get(case) for case in _FACTS} == _FACTS
    damping = [e for e in _committed_cases()["refused"] if e["field"] == "slope_damping"]
    assert sorted(str(e["input"]["slope_damping"]) for e in damping) == ["-1.0", "Infinity", "NaN"]


def test_a_refused_case_that_python_accepts_stops_the_generator_by_id(monkeypatch: pytest.MonkeyPatch) -> None:
    wrong = g.Case(id="planted_accepted", input={"octaves": 3}, kind="invalid", field="octaves")
    monkeypatch.setattr(g, "REFUSED", (*g.REFUSED, wrong))
    with pytest.raises(g.SpecError, match="planted_accepted"):
        g.build()


def test_a_case_whose_outcome_is_not_the_lists_stops_the_generator_by_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    wrong = g.Case(id="planted_wrong_kind", input={"octaves": True}, kind="unsupported", field="octaves")
    monkeypatch.setattr(g, "REFUSED", (*g.REFUSED, wrong))
    with pytest.raises(g.SpecError, match="planted_wrong_kind"):
        g.build()
    folder = tmp_path / "spec"
    monkeypatch.setattr(g, "SPEC_DIR", folder)
    assert g.main([]) == 1
    assert not folder.exists()
    assert "planted_wrong_kind" in capsys.readouterr().err


def test_an_accepted_case_that_python_refuses_stops_the_generator_by_id(monkeypatch: pytest.MonkeyPatch) -> None:
    wrong = g.Case(id="planted_refused", input={"slope_damping": -2.0})
    monkeypatch.setattr(g, "ACCEPTED", (*g.ACCEPTED, wrong))
    with pytest.raises(g.SpecError, match="planted_refused"):
        g.build()


def test_main_check_exits_1_with_the_reason_when_the_build_refuses(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse() -> dict[str, bytes]:
        raise g.SpecError("a planted refusal")

    monkeypatch.setattr(g, "build", refuse)
    assert g.main(["--check"]) == 1
    assert "a planted refusal" in capsys.readouterr().err


def test_main_check_exits_1_and_prints_each_problem(
    copy: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(g, "SPEC_DIR", copy)
    (copy / "extra.json").write_text("{}\n", encoding="utf-8")
    assert g.main(["--check"]) == 1
    assert "extra.json" in capsys.readouterr().out


def test_main_writes_the_folder_and_check_then_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(g, "SPEC_DIR", tmp_path / "spec")
    assert g.main([]) == 0
    assert g.main(["--check"]) == 0
