"""
HogNoise tools: the C# port's ``Tables.g.cs`` is what ``spec/tables/`` holds, and ``--check`` names any drift.
Package: apps/hog-noise-tools/tests/test_gen_csharp_tables
"""

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from hog_noise_tools import gen_csharp_tables as g

COUNTS = {"gradients_2d": 256, "gradients_3d": 256, "rand_vecs_2d": 512, "rand_vecs_3d": 1024}
NAMES = {
    "gradients_2d": "Gradients2D",
    "gradients_3d": "Gradients3D",
    "rand_vecs_2d": "RandVecs2D",
    "rand_vecs_3d": "RandVecs3D",
}
TEMP = ".Tables.g.cs.tmp"


@pytest.fixture
def spec(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of the repository's ``spec/`` and a place for ``Tables.g.cs``, which the module reads and writes."""
    folder = tmp_path / "spec"
    shutil.copytree(g.REPO_ROOT / "spec", folder)
    (tmp_path / "src").mkdir()
    monkeypatch.setattr(g, "SPEC_DIR", folder)
    monkeypatch.setattr(g, "OUT_FILE", tmp_path / "src" / "Tables.g.cs")
    return folder


def _out() -> Path:
    return g.OUT_FILE


def _refused(capsys: pytest.CaptureFixture[str], message: str) -> None:
    """The command exits 1 with ``message`` on stderr, and writes nothing: no file and no temporary file."""
    assert g.main([]) == 1
    err = capsys.readouterr().err
    assert message in err, err
    assert not _out().exists(), "a refusal writes nothing"
    assert not (_out().parent / TEMP).exists(), "a refusal leaves no temporary file"


# --- the command writes the file, the same bytes every run, and --check holds it -------------------------------------


def test_the_command_writes_the_file_and_a_second_run_writes_the_same_bytes(spec: Path) -> None:
    assert g.main([]) == 0
    first = _out().read_bytes()
    assert first, "Tables.g.cs is empty"
    assert g.main([]) == 0
    assert _out().read_bytes() == first


def test_check_passes_on_what_the_command_wrote(spec: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert g.main([]) == 0
    assert g.main(["--check"]) == 0, capsys.readouterr().out


def test_check_exits_1_naming_the_file_when_it_is_missing(spec: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert g.main(["--check"]) == 1
    assert "Tables.g.cs: missing" in capsys.readouterr().out
    assert not _out().exists(), "--check writes nothing"


def test_check_exits_1_naming_the_file_when_one_byte_differs(spec: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert g.main([]) == 0
    data = bytearray(_out().read_bytes())
    data[-2] ^= 1
    _out().write_bytes(bytes(data))
    assert g.main(["--check"]) == 1
    assert "Tables.g.cs: differs from what hog-noise-csharp-tables writes" in capsys.readouterr().out
    assert _out().read_bytes() == bytes(data), "--check writes nothing"


def test_the_file_is_utf8_without_a_bom_with_lf_and_a_final_newline(spec: Path) -> None:
    assert g.main([]) == 0
    data = _out().read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in data
    assert data.endswith(b"\n") and not data.endswith(b"\n\n")
    data.decode("utf-8")


def test_each_tables_bits_in_the_file_are_its_f32_files(spec: Path) -> None:
    assert g.main([]) == 0
    text = _out().read_text(encoding="utf-8")
    for name, count in COUNTS.items():
        found = re.search(rf"{NAMES[name]} = FromBits\(new uint\[\]\s*\{{(.*?)\}}\);", text, re.DOTALL)
        assert found, f"{NAMES[name]} not in the file"
        bits = [int(h, 16) for h in re.findall(r"0x([0-9A-F]{8})u", found.group(1))]
        raw = (spec / "tables" / f"{name}.f32").read_bytes()
        assert bits == list(struct.unpack(f"<{count}I", raw)), name


def test_the_repositorys_tables_file_is_current() -> None:
    assert g.check(g.SPEC_DIR, g.OUT_FILE) == [], "Tables.g.cs is out of date: run `make csharp-tables` and commit it"


# --- each refusal exits 1 with its message and writes nothing ---------------------------------------------------------


def test_a_missing_table_file_is_refused(spec: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (spec / "tables" / "rand_vecs_2d.f32").unlink()
    _refused(capsys, "tables/rand_vecs_2d.f32: missing")


def test_an_unreadable_table_file_is_refused(spec: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = spec / "tables" / "gradients_3d.f32"
    path.unlink()
    path.mkdir()
    _refused(capsys, "tables/gradients_3d.f32: unreadable")


def _directory_link(link: Path, target: Path) -> None:
    """A directory link: a symbolic link, or on Windows without the privilege one needs, a junction, which needs none;
    every system makes one, so no test here skips for want of it."""
    try:
        os.symlink(target, link, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        made = subprocess.run(
            ["cmd.exe", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True, check=False
        )
        assert made.returncode == 0, f"mklink /J {link} {target}: {made.stdout}{made.stderr}"


def test_a_path_through_a_cycle_of_links_is_unreadable_not_missing(
    spec: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.rmtree(spec / "tables")
    _directory_link(spec / "tables", spec / "other")
    _directory_link(spec / "other", spec / "tables")
    _refused(capsys, "tables/gradients_2d.f32: unreadable")


def _listing(spec: Path, file: str) -> None:
    """The manifest with gradients_2d's file at ``file``, its digest the real table's."""
    path = spec / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    digest = manifest["files"]["tables/gradients_2d.f32"]
    manifest["tables"]["gradients_2d"]["file"] = file
    manifest["files"][file] = digest
    path.write_text(json.dumps(manifest), encoding="utf-8")


@pytest.mark.parametrize("file", ["../outside.f32", "tables/../../outside.f32", "tables\\gradients_2d.f32", "", "ABS"])
def test_a_table_path_that_leaves_spec_is_refused_before_it_is_read(
    spec: Path, capsys: pytest.CaptureFixture[str], file: str
) -> None:
    # The same bytes outside, so only the path can refuse it
    outside = spec.parent / "outside.f32"
    shutil.copyfile(spec / "tables" / "gradients_2d.f32", outside)
    file = outside.as_posix() if file == "ABS" else file
    _listing(spec, file)
    _refused(capsys, "stays inside spec/")


def test_a_table_path_through_a_link_out_of_spec_is_refused(spec: Path, capsys: pytest.CaptureFixture[str]) -> None:
    outside = spec.parent / "elsewhere"
    outside.mkdir()
    shutil.copyfile(spec / "tables" / "gradients_2d.f32", outside / "gradients_2d.f32")
    _directory_link(spec / "out", outside)
    _listing(spec, "out/gradients_2d.f32")
    _refused(capsys, "resolves outside spec/")


def test_a_table_path_through_a_link_inside_spec_is_read(spec: Path) -> None:
    # The control for the test above
    _directory_link(spec / "in", spec / "tables")
    _listing(spec, "in/gradients_2d.f32")
    assert g.main([]) == 0


def test_a_table_path_through_a_dangling_link_is_missing(spec: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _directory_link(spec / "gone", spec / "nothing-here")
    _listing(spec, "gone/gradients_2d.f32")
    _refused(capsys, "gone/gradients_2d.f32: missing")


# A device name opens the device, not a file, on Windows, wherever it stands and whatever its extension, and ':' opens
# an NTFS stream; a manifest path means the same on every system, so each is refused on every one, as the C# harness's
# Inside refuses them for vectors/
@pytest.mark.parametrize(
    "file",
    [
        "tables/NUL",
        "tables/con.f32",
        "tables/Com1.f32",
        "lpt9/x.f32",
        "tables/aux .f32",
        "tables/CONIN$",
        "tables/conout$.f32",
        "tables/COM\u00b9.f32",
        "tables/lpt\u00b3",
        "tables/gradients_2d.f32:s",
    ],
)
def test_a_table_path_naming_a_device_or_a_stream_is_refused_before_it_is_read(
    spec: Path, capsys: pytest.CaptureFixture[str], file: str
) -> None:
    _listing(spec, file)
    _refused(capsys, "stays inside spec/")


@pytest.mark.parametrize("name", ["console.f32", "com10.f32", "nulls.f32"])
def test_a_table_name_that_only_starts_like_a_device_is_a_file(spec: Path, name: str) -> None:
    shutil.copyfile(spec / "tables" / "gradients_2d.f32", spec / "tables" / name)
    _listing(spec, f"tables/{name}")
    assert g.main([]) == 0


@pytest.mark.parametrize("name", list(COUNTS))
def test_a_table_file_of_the_wrong_length_is_refused(spec: Path, capsys: pytest.CaptureFixture[str], name: str) -> None:
    path = spec / "tables" / f"{name}.f32"
    path.write_bytes(path.read_bytes()[:-4])
    _refused(capsys, f"tables/{name}.f32: {4 * COUNTS[name] - 4} bytes, not {4 * COUNTS[name]}")


def test_a_table_file_whose_sha256_is_not_the_manifests_is_refused(
    spec: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = spec / "tables" / "gradients_2d.f32"
    data = bytearray(path.read_bytes())
    data[0] ^= 1
    path.write_bytes(bytes(data))
    _refused(capsys, f"tables/gradients_2d.f32: sha256 {hashlib.sha256(bytes(data)).hexdigest()} is not the manifest's")


def test_a_missing_manifest_is_refused(spec: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (spec / "manifest.json").unlink()
    _refused(capsys, "manifest.json: missing")


def test_a_manifest_not_listing_a_table_is_refused(spec: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = spec / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    del manifest["tables"]["rand_vecs_3d"]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    _refused(capsys, "manifest.json: does not list rand_vecs_3d")


def test_a_manifest_listing_a_table_with_no_digest_is_refused(spec: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = spec / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    del manifest["files"]["tables/gradients_3d.f32"]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    _refused(capsys, "manifest.json: has no sha256 for tables/gradients_3d.f32")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{not json", "manifest.json: unreadable (Expecting property name"),
        ('["a", "list"]', "manifest.json: unreadable (not a JSON object)"),
        ('{"tables": ["a"], "files": {}}', "manifest.json: 'tables' is not an object"),
        ('{"tables": {}, "files": ["a"]}', "manifest.json: 'files' is not an object"),
    ],
    ids=["not-json", "a-list", "tables-a-list", "files-a-list"],
)
def test_a_malformed_manifest_is_refused_naming_what_is_wrong(
    spec: Path, capsys: pytest.CaptureFixture[str], text: str, message: str
) -> None:
    (spec / "manifest.json").write_text(text, encoding="utf-8")
    _refused(capsys, message)


def test_check_reports_an_output_it_cannot_read(spec: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # A folder where the file should be: it exists, and reading it fails, so it is unreadable, not missing
    _out().mkdir()
    assert g.main(["--check"]) == 1
    out = capsys.readouterr().out
    assert "Tables.g.cs: unreadable (" in out, out


def test_check_reports_a_refusal_and_exits_1(spec: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (spec / "manifest.json").unlink()
    assert g.main(["--check"]) == 1
    assert "manifest.json: missing" in capsys.readouterr().out


def test_a_failure_while_writing_leaves_no_temporary_file(
    spec: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_src: object, _dst: object) -> None:
        raise PermissionError("access denied")

    monkeypatch.setattr(os, "replace", refuse)
    _refused(capsys, "access denied")
