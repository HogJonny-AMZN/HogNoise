"""
HogNoise tools: the shader emitter refuses before it writes (ledger P-13), and says so when replacing stops part way.
Package: apps/hog-noise-tools/tests/test_emit_shaders
"""

import json
import sys

import pytest

from hog_noise import shaders
from hog_noise_tools import emit_shaders as e

# A fake naga: prints a version, or writes the file it is asked for. Unless `bare`, the HLSL names a register and each
# GLSL file a block for every binding noise.wgsl declares, as naga does, so the binding table reads whole.
FAKE = """
import pathlib, sys
args = sys.argv[1:]
if args == ["--version"]:
    print("{version}")
    sys.exit(0)
out = pathlib.Path(args[-1])
if out.name in {fail!r}:
    sys.exit(3)
body = "// " + out.name + "\\r\\n"
if not {bare!r}:
    for group, binding, name in {declared!r}:
        var = "_group_%d_binding_%d_cs" % (group, binding)
        body += "%s : register(t%d);\\r\\n" % (name, binding) if out.suffix == ".hlsl" else ""
        body += "B%d {{ float %s; }};\\r\\n" % (binding, var) if out.suffix == ".comp" else ""
out.write_bytes(b"" if out.name in {empty!r} else body.encode())
"""


def fake_naga(tmp_path, version="29.0.2", fail=(), empty=(), bare=False):
    script = tmp_path / "fake_naga.py"
    declared = e.wgsl_bindings(e.WGSL.read_text(encoding="utf-8"))
    source = FAKE.format(version=version, fail=list(fail), empty=list(empty), bare=bare, declared=declared)
    script.write_text(source, encoding="utf-8")
    return [sys.executable, str(script)]


# A fake MSL emitter (the plan's P4): prints `hog-noise-msl 0.1.0 naga <version>` for --version (an empty line when the
# version is empty), or exits `rc`, or writes `body` to its last argument, CRLF, as FAKE does.
FAKE_MSL = """
import pathlib, sys
args = sys.argv[1:]
if args == ["--version"]:
    print({line!r})
    sys.exit(0)
if {rc!r}:
    sys.stderr.write("the fake failed")
    sys.exit({rc!r})
pathlib.Path(args[-1]).write_bytes({body!r}.replace("\\n", "\\r\\n").encode())
"""

#: The runtime-sized bindings of the trial's shape, whose lengths the sizes buffer holds
SIZED = (2, 3, 4, 5)


def metal_body(declared, drop_binding=None, drop_entry=None, second_slot=None, clash=None, sizes_slot=None,
               no_language=False):  # fmt: skip
    """The trial's ``noise.metal`` shape for ``declared``, every kernel taking every binding at ``[[buffer(n)]]`` and
    the sizes buffer after the last, with at most one change per refusal test:

    - ``drop_binding``: that binding in no kernel;
    - ``drop_entry``: that entry point's kernel left out;
    - ``second_slot``: that binding at slot 20 in the last kernel;
    - ``clash``: ``(kernel, binding name, slot)``, the binding at another's slot in that kernel alone;
    - ``sizes_slot``: ``(kernel, slot)``, the sizes buffer there in that kernel alone;
    - ``no_language``: no ``// language:`` first line.
    """
    sizes = max((b for _, b, _ in declared), default=-1) + 1
    lines = [] if no_language else ["// language: metal2.1"]
    lines += ["#include <metal_stdlib>", "", "struct _mslBufferSizes {"]
    lines += [f"    uint size{n};" for n in SIZED] + ["};", ""]
    kernels = [ep for ep in shaders.ENTRY_POINTS if ep != drop_entry]
    for ep in kernels:
        params = ["  metal::uint3 gid [[thread_position_in_grid]]"]
        for _, binding, name in declared:
            if name == drop_binding:
                continue
            slot = binding
            if name == second_slot and ep == kernels[-1]:
                slot = 20
            if clash and clash[0] == ep and clash[1] == name:
                slot = clash[2]
            params.append(f", device float const& {name} [[buffer({slot})]]")
        k = sizes_slot[1] if sizes_slot and sizes_slot[0] == ep else sizes
        params.append(f", constant _mslBufferSizes& _buffer_sizes [[buffer({k})]]")
        lines += [f"kernel void {ep}(", *params, ") {", "}", ""]
    return "\n".join(lines)


def fake_msl(tmp_path, version="29.0.2", body=None, rc=0):
    script = tmp_path / "fake_msl.py"
    if body is None:
        body = metal_body(the_wgsls_bindings())
    line = f"hog-noise-msl 0.1.0 naga {version}" if version else ""
    script.write_text(FAKE_MSL.format(line=line, rc=rc, body=body), encoding="utf-8")
    return [sys.executable, str(script)]


def the_wgsls_bindings():
    return e.wgsl_bindings(e.WGSL.read_text(encoding="utf-8"))


@pytest.fixture
def dest(tmp_path):
    d = tmp_path / "shaders"
    d.mkdir()
    (d / "README.md").write_text("hand-written", encoding="utf-8")
    (d / "noise.hlsl").write_text("old", encoding="utf-8")
    return d


def snapshot(d):
    return {p.name: p.read_bytes() for p in d.iterdir()}


def test_a_wrong_naga_version_refuses_and_writes_nothing(tmp_path, dest):
    before = snapshot(dest)
    with pytest.raises(
        e.EmitError, match=r"naga 30\.0\.1 .* the pin is 29\.0\.2.*cargo install naga-cli --version 29\.0\.2"
    ):
        e.emit(fake_naga(tmp_path, version="30.0.1"), dest, pin="29.0.2", msl=fake_msl(tmp_path))
    assert snapshot(dest) == before


def test_a_naga_that_prints_no_version_refuses_and_writes_nothing(tmp_path, dest):
    before = snapshot(dest)
    with pytest.raises(e.EmitError, match=r"printed no version.*cargo install naga-cli --version 29\.0\.2"):
        e.emit(fake_naga(tmp_path, version=""), dest, pin="29.0.2", msl=fake_msl(tmp_path))
    assert snapshot(dest) == before


def test_a_missing_naga_refuses_and_says_how_to_install_it(tmp_path, dest):
    before = snapshot(dest)
    with pytest.raises(e.EmitError, match=r"cannot run naga.*cargo install naga-cli --version 29\.0\.2"):
        e.emit([str(tmp_path / "no-such-naga")], dest, pin="29.0.2", msl=fake_msl(tmp_path))
    assert snapshot(dest) == before


def test_a_naga_failure_on_one_file_leaves_every_file_as_it_was(tmp_path, dest):
    before = snapshot(dest)
    with pytest.raises(e.EmitError, match=r"noise\.sample_grid\.comp"):
        e.emit(fake_naga(tmp_path, fail=["noise.sample_grid.comp"]), dest, pin="29.0.2", msl=fake_msl(tmp_path))
    assert snapshot(dest) == before


def test_an_empty_output_refuses_like_a_failure(tmp_path, dest):
    before = snapshot(dest)
    with pytest.raises(e.EmitError, match=r"noise\.spv.*empty"):
        e.emit(fake_naga(tmp_path, empty=["noise.spv"]), dest, pin="29.0.2", msl=fake_msl(tmp_path))
    assert snapshot(dest) == before


def test_a_refusal_leaves_no_build_folder_behind(tmp_path, dest):
    with pytest.raises(e.EmitError):
        e.emit(fake_naga(tmp_path, fail=["noise.spv"]), dest, pin="29.0.2", msl=fake_msl(tmp_path))
    assert not list(tmp_path.glob(".emit-*"))


def test_a_run_writes_every_file_lf_with_its_manifest_and_keeps_the_readme(tmp_path, dest):
    e.emit(fake_naga(tmp_path), dest, pin="29.0.2", msl=fake_msl(tmp_path))
    names = {p.name for p in dest.iterdir()}
    assert names == e.expected_files() | {"README.md"}
    assert b"\r\n" not in (dest / "noise.hlsl").read_bytes()
    assert (dest / "README.md").read_text(encoding="utf-8") == "hand-written"
    m = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
    assert m["naga"] == "29.0.2"
    assert set(m["files"]) | {"manifest.json"} == e.expected_files()
    assert [r["binding"] for r in m["bindings"]] == list(range(7))
    for name, entry in m["files"].items():
        data = (dest / name).read_bytes()
        assert entry["sha256"] == shaders.sha256(data, text=entry["text"]) and entry["bytes"] == len(data)


def test_running_twice_changes_nothing(tmp_path, dest):
    naga = fake_naga(tmp_path)
    e.emit(naga, dest, pin="29.0.2", msl=fake_msl(tmp_path))
    first = snapshot(dest)
    e.emit(naga, dest, pin="29.0.2", msl=fake_msl(tmp_path))
    assert snapshot(dest) == first


def test_a_stale_emitted_file_is_removed(tmp_path, dest):
    (dest / "noise.retired_entry.comp").write_text("old", encoding="utf-8")
    e.emit(fake_naga(tmp_path), dest, pin="29.0.2", msl=fake_msl(tmp_path))
    assert not (dest / "noise.retired_entry.comp").exists()


def test_a_binding_table_naga_did_not_write_refuses_and_writes_nothing(tmp_path, dest):
    before = snapshot(dest)
    with pytest.raises(e.EmitError, match=r"binding 0 \(P\): no HLSL register"):
        e.emit(fake_naga(tmp_path, bare=True), dest, pin="29.0.2", msl=fake_msl(tmp_path))
    assert snapshot(dest) == before


def test_a_wgsl_declaring_no_binding_refuses(monkeypatch, tmp_path, dest):
    source = tmp_path / "empty.wgsl"
    source.write_text("// @group(0) @binding(0) var<uniform> P : Params; is a comment\n", encoding="utf-8")
    monkeypatch.setattr(e, "WGSL", source)
    before = snapshot(dest)
    with pytest.raises(e.EmitError, match=r"no @group/@binding declaration found in empty\.wgsl"):
        e.emit(fake_naga(tmp_path), dest, pin="29.0.2", msl=fake_msl(tmp_path))
    assert snapshot(dest) == before


def test_bindings_are_read_in_either_attribute_order_and_never_from_comments():
    wgsl = (
        "@group(0) @binding(0) var<uniform> P : Params;\n"
        "@binding(1) @group(0) var<storage, read> T : array<f32>;\n"
        "// @group(0) @binding(9) var<uniform> Gone : Params;\n"
    )
    assert e.wgsl_bindings(wgsl) == [(0, 0, "P"), (0, 1, "T")]


def test_bindings_are_read_with_whitespace_inside_the_attributes():
    wgsl = (
        "@group( 0 ) @binding( 6 ) var<uniform> G : Grid;\n"
        "@group (0)\n@binding (1)\nvar<storage, read> T : array<f32>;\n"
    )
    assert e.wgsl_bindings(wgsl) == [(0, 6, "G"), (0, 1, "T")]


def test_bindings_are_never_read_from_block_comments_nested_or_not():
    wgsl = (
        "/* @group(0) @binding(8) var<uniform> A : Params; */\n"
        "/* outer /* inner */ @group(0) @binding(9) var<uniform> B : Params; */\n"
        "/* a // line comment inside */ @group(0) @binding(0) var<uniform> P : Params;\n"
    )
    assert e.wgsl_bindings(wgsl) == [(0, 0, "P")]


def test_a_binding_the_reader_cannot_parse_is_refused_not_dropped():
    wgsl = "@group(0) @binding(0) var<uniform> P : Params;\n@binding(1) @group(0) @align(16) var<uniform> Q : Params;\n"
    with pytest.raises(e.EmitError, match=r"2 @binding attributes, 1 read"):
        e.wgsl_bindings(wgsl)


def test_a_failure_while_replacing_is_partial_names_what_was_replaced_and_leaves_the_manifest(
    monkeypatch, tmp_path, dest
):
    old_manifest = b'{"old": true}\n'
    (dest / "manifest.json").write_bytes(old_manifest)
    real = e.os.replace
    calls = []

    def replace(src, dst):
        calls.append(dst)
        if len(calls) == 2:
            raise PermissionError("held by another process")
        real(src, dst)

    monkeypatch.setattr(e.os, "replace", replace)
    with pytest.raises(e.PartialWrite, match=r"replaced 1 of 10 \(noise\.hlsl\).*rerun make shaders"):
        e.emit(fake_naga(tmp_path), dest, pin="29.0.2", msl=fake_msl(tmp_path))
    assert (dest / "manifest.json").read_bytes() == old_manifest
    assert not list(tmp_path.glob(".emit-*"))


def test_main_says_partial_not_nothing_written(monkeypatch, capsys):
    def stop(naga):
        raise e.PartialWrite("replaced 1 of 9")

    monkeypatch.setattr(e, "emit", stop)
    assert e.main([]) == 1
    assert "stopped part way" in capsys.readouterr().err


def test_the_pin_is_one_line_in_one_file():
    assert e.pinned_version() == "29.0.2"


# S3's thirteen tests, in S3's order: the MSL emitter is checked before anything is built, and its noise.metal is read
# whole for the manifest, or nothing is written.


def test_1_a_wrong_msl_emitter_version_refuses_and_writes_nothing(tmp_path, dest):
    before = snapshot(dest)
    with pytest.raises(e.EmitError, match=r"naga 30\.0\.1.*the pin is 29\.0\.2"):
        e.emit(fake_naga(tmp_path), dest, pin="29.0.2", msl=fake_msl(tmp_path, version="30.0.1"))
    assert snapshot(dest) == before


def test_2_an_msl_emitter_that_prints_no_version_refuses(tmp_path, dest):
    before = snapshot(dest)
    with pytest.raises(e.EmitError, match=r"printed no version"):
        e.emit(fake_naga(tmp_path), dest, pin="29.0.2", msl=fake_msl(tmp_path, version=""))
    assert snapshot(dest) == before


def test_3_a_missing_msl_emitter_refuses_naming_rustup_and_the_variable(tmp_path, dest):
    before = snapshot(dest)
    with pytest.raises(e.EmitError, match=r"cannot run the MSL emitter.*rustup.*HOG_NOISE_MSL"):
        e.emit(fake_naga(tmp_path), dest, pin="29.0.2", msl=[str(tmp_path / "no-such-msl")])
    assert snapshot(dest) == before


def test_4_an_msl_emitter_that_fails_refuses_and_writes_nothing(tmp_path, dest):
    before = snapshot(dest)
    with pytest.raises(e.EmitError, match=r"noise\.metal \(rc 3\): the fake failed"):
        e.emit(fake_naga(tmp_path), dest, pin="29.0.2", msl=fake_msl(tmp_path, rc=3))
    assert snapshot(dest) == before


def test_an_msl_emitter_whose_version_call_fails_refuses_with_its_stderr(tmp_path, dest):
    # Beyond S3's thirteen: check_msl's non-zero exit, which FAKE_MSL's --version (always 0) cannot reach
    script = tmp_path / "failing_version.py"
    script.write_text("import sys\nsys.stderr.write('no toolchain')\nsys.exit(5)\n", encoding="utf-8")
    before = snapshot(dest)
    with pytest.raises(e.EmitError, match=r"failed for --version \(rc 5\): no toolchain"):
        e.emit(fake_naga(tmp_path), dest, pin="29.0.2", msl=[sys.executable, str(script)])
    assert snapshot(dest) == before


def test_5_an_empty_noise_metal_refuses(tmp_path, dest):
    before = snapshot(dest)
    with pytest.raises(e.EmitError, match=r"noise\.metal empty"):
        e.emit(fake_naga(tmp_path), dest, pin="29.0.2", msl=fake_msl(tmp_path, body=""))
    assert snapshot(dest) == before


def refused(tmp_path, dest, match, **change):
    """``emit`` with the fake MSL emitter's body changed by ``change`` refuses matching ``match``, writing nothing."""
    before = snapshot(dest)
    body = metal_body(the_wgsls_bindings(), **change)
    with pytest.raises(e.EmitError, match=match):
        e.emit(fake_naga(tmp_path), dest, pin="29.0.2", msl=fake_msl(tmp_path, body=body))
    assert snapshot(dest) == before


def test_6_a_binding_missing_from_noise_metal_refuses(tmp_path, dest):
    refused(tmp_path, dest, r"binding 6 \(G\): no \[\[buffer\(n\)\]\] in noise\.metal", drop_binding="G")


def test_7_an_entry_point_missing_from_noise_metal_refuses(tmp_path, dest):
    refused(tmp_path, dest, r"no kernel void sample_grid\( in noise\.metal", drop_entry="sample_grid")


def test_8_two_slots_for_one_binding_refuse(tmp_path, dest):
    refused(tmp_path, dest, r"binding 2 \(XS\) is at more than one slot: \[2, 20\]", second_slot="XS")


def test_9_a_clash_inside_one_kernel_refuses(tmp_path, dest):
    refused(tmp_path, dest, r"kernel sample_points_3d: slot 0 twice", clash=("sample_points_3d", "T", 0))


def test_10_two_sizes_slots_refuse(tmp_path, dest):
    refused(tmp_path, dest, r"the sizes buffer is at more than one slot: \[7, 9\]", sizes_slot=("sample_grid", 9))


def test_11_a_missing_language_line_refuses(tmp_path, dest):
    refused(tmp_path, dest, r"noise\.metal's first line is not // language: metal<major>\.<minor>", no_language=True)


def test_12_a_run_writes_noise_metal_lf_with_its_manifest_rows_and_block(tmp_path, dest):
    e.emit(fake_naga(tmp_path), dest, pin="29.0.2", msl=fake_msl(tmp_path))
    assert b"\r\n" not in (dest / "noise.metal").read_bytes()
    m = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
    assert m["files"]["noise.metal"]["command"] == "hog-noise-msl noise.wgsl noise.metal"
    assert m["files"]["noise.metal"]["text"] is True
    for row in m["bindings"]:
        assert row["msl"] == {"buffer": row["binding"]}, row
    assert m["msl"] == {
        "lang_version": "2.1",
        "sizes_buffer": {"buffer": 7, "fields": [{"field": f"size{n}", "binding": n} for n in SIZED]},
        "entry_points": {ep: ep for ep in shaders.ENTRY_POINTS},
    }


def test_13_default_msl_is_the_variable_when_set_and_cargo_run_when_not(monkeypatch):
    monkeypatch.setenv("HOG_NOISE_MSL", "/opt/hog-noise-msl")
    assert e.default_msl() == ["/opt/hog-noise-msl"]
    monkeypatch.delenv("HOG_NOISE_MSL")
    assert e.default_msl() == ["cargo", "run", "--locked", "--release", "-q", "-p", "hog-noise-msl", "--"]
