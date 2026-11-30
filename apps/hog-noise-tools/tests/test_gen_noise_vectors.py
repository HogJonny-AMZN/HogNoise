"""
HogNoise: the vector writer and the rules that make a captured array a case.
Package: apps/hog-noise-tools/tests/test_gen_noise_vectors
"""

import json
from pathlib import Path

import numpy as np
import pytest

from hog_noise import FractalType, NoiseType, conformance
from hog_noise_tools import gen_noise_vectors as gen


def coords():
    rng = np.random.RandomState(1)
    xs, ys, zs = (rng.uniform(-100, 100, 4096).astype(np.float32) for _ in range(3))
    g = np.linspace(-10, 10, 128, dtype=np.float32)
    gx, gz = np.meshgrid(g, g)
    return {"xs": xs, "ys": ys, "zs": zs, "grid_x": gx.ravel(), "grid_z": gz.ravel()}


def _no_proven_cases(monkeypatch):
    monkeypatch.setattr(gen, "GRADIENT_CASES", ())
    monkeypatch.setattr(gen, "SLOPE_DAMPED_CASES", ())


@pytest.fixture(autouse=True)
def no_proven_cases(monkeypatch):
    """
    The value cases' tests count and name every hog case; the gradient cases and the slope-damped cases, each proven
    when generated, have tests of their own, below.
    """
    _no_proven_cases(monkeypatch)


def _two_gradient_cases(monkeypatch):
    two = tuple(c for c in gen._gradient_cases() if c[0] in ("perlin_fbm", "open_simplex2_ridged_weighted"))[:2]
    monkeypatch.setattr(gen, "GRADIENT_CASES", two)
    return two


def test_the_gradient_cases_are_the_spec_s_64():
    cases = gen._gradient_cases()
    assert len(cases) == 64 and len({(f, ps) for f, ps, _ in cases}) == 64
    assert sum(ps == "scatter_3d" for _f, ps, _p in cases) == 34


def test_the_gradient_cases_are_proven_written_and_pass_through_the_harness(tmp_path, monkeypatch):
    _two_features(tmp_path)
    two = _two_gradient_cases(monkeypatch)
    gen.generate_hog(tmp_path)
    v = conformance.load(tmp_path)
    gradients = [c for c in v.cases if c.output == "gradient"]
    assert [c.id for c in gradients] == sorted(f"hog/hog/{f}/{ps}/gradient" for f, ps, _ in two)
    assert all(c.source["hog_only"] and c.source["proof"]["worst"] <= 2e-6 for c in gradients)
    sample, warp = conformance.renderings("numpy")
    report = conformance.check(sample, v, warp=warp, gradient=conformance.gradient_rendering("numpy"))
    assert report.ok and report.complete, report.table()


def test_a_gradient_that_fails_its_proof_is_not_written_and_the_folder_is_as_it_was(tmp_path, monkeypatch):
    _two_features(tmp_path)
    before = (tmp_path / "manifest.json").read_bytes()
    _two_gradient_cases(monkeypatch)
    monkeypatch.setattr(gen.vectorized, "prove_gradient", lambda params, axes, gradient: (1e-3, 0))
    with pytest.raises(gen.GradientProofError, match="worst relative error 1.00e-03 against a bound of 2e-06"):
        gen.generate_hog(tmp_path)
    assert (tmp_path / "manifest.json").read_bytes() == before
    assert not list(tmp_path.parent.glob(f"{tmp_path.name}.hog-*")), "no staging folder left behind"


def _two_slope_damped_cases(monkeypatch):
    names = ("open_simplex2_k1", "perlin_k1_improve_xz_planes")
    two = tuple(
        c for c in gen._slope_damped_cases() if (c[0], c[1]) in {(names[0], "scatter_2d"), (names[1], "scatter_3d")}
    )
    monkeypatch.setattr(gen, "SLOPE_DAMPED_CASES", two)
    return two


def test_the_slope_damped_cases_are_the_spec_s_24():
    """Six smooth noises at k = 1, OpenSimplex2 at k = 0.5 and 2, weighted 0.5 on two, in 2D and 3D; two rotations
    on two noises in 3D only (the slope-damped fractal's spec, *The vectors*)."""
    cases = gen._slope_damped_cases()
    assert len(cases) == 24 and len({(f, ps) for f, ps, _ in cases}) == 24
    assert sum(ps == "scatter_3d" for _f, ps, _p in cases) == 14
    assert {p.fractal_type for _f, _ps, p in cases} == {FractalType.SLOPE_DAMPED}
    assert sorted({p.slope_damping for _f, _ps, p in cases}) == [0.5, 1.0, 2.0]


def test_the_slope_damped_cases_are_proven_written_and_pass_through_the_harness(tmp_path, monkeypatch):
    _two_features(tmp_path)
    two = _two_slope_damped_cases(monkeypatch)
    gen.generate_hog(tmp_path)
    v = conformance.load(tmp_path)
    damped = [c for c in v.cases if c.source.get("library") == "slope_damped"]
    assert [c.id for c in damped] == sorted(f"hog/slope_damped/{f}/{ps}" for f, ps, _ in two)
    assert len(two) == 2
    assert all(c.output == "noise" and c.source["hog_only"] for c in damped)
    assert all(0.0 <= c.source["proof"]["worst"] <= 1.2e-7 for c in damped)
    assert all(conformance.gpu_deferred(c) for c in damped)
    sample, warp = conformance.renderings("numpy")
    report = conformance.check(sample, v, warp=warp, select="hog/slope_damped/*")
    assert report.ok and report.complete and len(report.results) == 2, report.table()


def test_a_slope_damped_case_that_fails_its_proof_is_not_written_and_the_folder_is_as_it_was(tmp_path, monkeypatch):
    _two_features(tmp_path)
    before = (tmp_path / "manifest.json").read_bytes()
    _two_slope_damped_cases(monkeypatch)
    monkeypatch.setattr(gen.vectorized, "prove_slope_damped", lambda params, axes, values: 1e-3)
    with pytest.raises(
        gen.SlopeDampedProofError,
        match=r"slope_damped/open_simplex2_k1 on scatter_2d: .* error 1.00e-03 against a bound of 1.2e-07",
    ):
        gen.generate_hog(tmp_path)
    assert (tmp_path / "manifest.json").read_bytes() == before
    assert not list(tmp_path.parent.glob(f"{tmp_path.name}.hog-*")), "no staging folder left behind"


def test_a_slope_damped_proof_that_is_nan_is_refused_too(tmp_path, monkeypatch):
    _two_features(tmp_path)
    before = (tmp_path / "manifest.json").read_bytes()
    _two_slope_damped_cases(monkeypatch)
    monkeypatch.setattr(gen.vectorized, "prove_slope_damped", lambda params, axes, values: float("nan"))
    with pytest.raises(gen.SlopeDampedProofError, match="worst relative error nan"):
        gen.generate_hog(tmp_path)
    assert (tmp_path / "manifest.json").read_bytes() == before


def test_fns_simplex_is_classic_except_in_the_billow_shape_variant():
    record = {"noise_type": "simplex", "fractal_type": "billow", "seed": 12345, "frequency": 0.01, "octaves": 4}
    assert gen.params_for("fns", "simplex_billow", record).noise_type is NoiseType.SIMPLEX_CLASSIC
    assert gen.params_for("fns", "simplex_billow", record, "shape").noise_type is NoiseType.OPEN_SIMPLEX2
    assert gen.params_for("fnl", "simplex_fbm", dict(record, fractal_type="fbm")).noise_type is NoiseType.OPEN_SIMPLEX2


def test_the_rules_carry_todays_limits():
    assert gen.compare_for("fns", "simplex_fbm", "scatter_3d") == {
        "kind": "points",
        "bound": {"scale": 2e-4, "coordinate_scaled": False},
        "min_correlation": 0.9999,
    }
    assert gen.compare_for("fns", "simplex_fbm", "grid_3d")["bound"]["scale"] == 2e-4
    assert gen.compare_for("fns", "simplex_billow", "scatter_3d", "shape")["kind"] == "shape"
    assert gen.compare_for("fnl", "perlin_fbm", "grid_3d") == {"kind": "advisory"}
    assert gen.compare_for("fnl", "warp_basicgrid_none", "warp_2d")["bound"]["scale"] == 4e-3
    assert gen.compare_for("fns", "perlin_fbm", "scatter_3d") == {"kind": "advisory"}  # read by no test today


def test_simplex_billow_scatter_gives_two_cases_on_one_file():
    record = {"noise_type": "simplex", "fractal_type": "billow", "seed": 12345, "frequency": 0.01, "octaves": 4}
    cases = gen.original_cases("fns", "simplex_billow", record, ["scatter_3d", "grid_3d"])
    ids = [c["id"] for c in cases]
    assert ids == [
        "original/fns/simplex_billow/scatter_3d",
        "original/fns/simplex_billow/scatter_3d#shape",
        "original/fns/simplex_billow/grid_y0",
    ]
    assert cases[0]["file"] == cases[1]["file"] == "original/fns/simplex_billow.scatter_3d.f32"


def test_written_vectors_load(tmp_path):
    record = {"noise_type": "perlin", "fractal_type": "fbm", "seed": 1, "frequency": 0.01, "octaves": 3}
    arrays = {"scatter_3d": np.zeros(4096, np.float32), "grid_3d": np.ones(16384, np.float32)}
    gen.write_originals(tmp_path, [("fns", "perlin_fbm", record, arrays)], coords())
    v = conformance.load(tmp_path)
    assert v.case("original/fns/perlin_fbm/grid_y0").values.max() == 1.0
    assert v.point_sets["grid_y0"].axes[1].tolist() == [0.0] * 16384
    assert v.point_sets["genasgrid_1.0_0.5_2.0"].count == 16384


def test_an_unmapped_record_is_an_error_not_a_skip(tmp_path):
    record = {"noise_type": "noise_of_the_spheres", "fractal_type": "none", "seed": 1, "frequency": 0.01}
    with pytest.raises(ValueError):
        gen.write_originals(tmp_path, [("fns", "x", record, {"scatter_3d": np.zeros(4096, np.float32)})], coords())


def test_the_hog_set_is_one_case_per_distinct_parameters_point_set_and_output(tmp_path):
    record = {"noise_type": "simplex", "fractal_type": "billow", "seed": 12345, "frequency": 0.01, "octaves": 4}
    arrays = {"scatter_3d": np.zeros(4096, np.float32)}
    twin = dict(record, noise_type="perlin")
    captured = [
        ("fns", "simplex_billow", record, arrays),
        ("fns", "perlin_billow", twin, arrays),
        ("fns", "perlin_billow2", twin, arrays),
    ]
    gen.write_originals(tmp_path, captured, coords())
    gen.generate_hog(tmp_path)
    v = conformance.load(tmp_path)
    hog = [c.id for c in v.cases if c.set == "hog"]
    assert hog == [
        "hog/fnl/genasgrid_opensimplex2_fbm_scales_0.7_1.0_1.3/genasgrid_0.7_1.0_1.3",  # hog-only: the odd grid
        "hog/fns/genasgrid_simplex_fbm_scales_0.7_1.0_1.3/genasgrid_0.7_1.0_1.3",
        "hog/fns/perlin_billow/scatter_2d",  # hog-only: FastNoiseSIMD in 2D; perlin_billow2's twin gets none
        "hog/fns/perlin_billow/scatter_3d",  # perlin_billow2 has the same parameters: no second case
        "hog/fns/simplex_billow/scatter_2d",  # the #shape variant gets no 2D twin
        "hog/fns/simplex_billow/scatter_3d",
        "hog/fns/simplex_billow/scatter_3d#shape",
    ]
    sample, warp = conformance.renderings("numpy")
    assert conformance.check(sample, v, warp=warp).ok


def _two_features(tmp_path):
    record = {"noise_type": "perlin", "fractal_type": "fbm", "seed": 1, "frequency": 0.01, "octaves": 3}
    arrays = {"scatter_3d": np.zeros(4096, np.float32)}
    captured = [("fns", "perlin_fbm", record, arrays), ("fns", "value_fbm", dict(record, noise_type="value"), arrays)]
    gen.write_originals(tmp_path, captured, coords())
    gen.generate_hog(tmp_path)
    return captured


def test_hog_only_cases_are_marked_and_the_odd_grid_is_a_point_set(tmp_path):
    _two_features(tmp_path)
    v = conformance.load(tmp_path)
    hog_only = sorted(c.id for c in v.cases if c.source.get("hog_only"))
    assert hog_only == [
        "hog/fnl/genasgrid_opensimplex2_fbm_scales_0.7_1.0_1.3/genasgrid_0.7_1.0_1.3",
        "hog/fns/genasgrid_simplex_fbm_scales_0.7_1.0_1.3/genasgrid_0.7_1.0_1.3",
        "hog/fns/perlin_fbm/scatter_2d",
        "hog/fns/value_fbm/scatter_2d",
    ]
    assert v.case("hog/fns/perlin_fbm/scatter_2d").source["from_case"] == "original/fns/perlin_fbm/scatter_3d"
    assert v.point_sets["genasgrid_0.7_1.0_1.3"].origin["scales"] == [0.7, 1.0, 1.3]
    sample, warp = conformance.renderings("numpy")
    assert conformance.check(sample, v, warp=warp, grid=conformance.grid_rendering("numpy")).ok


def _without_the_odd_grid(tmp_path):
    """A folder as it was before the hog-only grid: originals only, no grid point set, no grid files."""
    _two_features(tmp_path)
    for axis in "xyz":
        (tmp_path / f"points/genasgrid_0.7_1.0_1.3_{axis}.f32").unlink()
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    manifest["point_sets"].pop("genasgrid_0.7_1.0_1.3")
    manifest["cases"] = [c for c in manifest["cases"] if c["set"] == "original"]
    manifest["files"] = {
        k: v for k, v in manifest["files"].items() if not k.startswith(("hog/", "points/genasgrid_0.7"))
    }
    for f in (tmp_path / "hog").rglob("*.f32"):
        f.unlink()
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_a_failed_regeneration_removes_the_grid_files_it_wrote(tmp_path, monkeypatch):
    _without_the_odd_grid(tmp_path)

    def broken(*args):
        raise RuntimeError("the swap fell over")

    # The swap runs after the grid's axis files are written, so this proves they are removed, not never written
    monkeypatch.setattr(gen, "_swap_in", broken)
    with pytest.raises(RuntimeError):
        gen.generate_hog(tmp_path)
    assert not list((tmp_path / "points").glob("genasgrid_0.7*")), "no grid file left that the manifest does not list"
    assert conformance.load(tmp_path)  # the folder still loads


def test_a_cleanup_that_cannot_read_the_manifest_keeps_the_original_error(tmp_path, monkeypatch, caplog):
    """The cleanup reads the manifest; when that fails too, the swap's error is raised and the cleanup's is logged."""
    _without_the_odd_grid(tmp_path)

    def broken(*args):
        (tmp_path / "manifest.json").write_text("{half a manifest", encoding="utf-8")
        raise RuntimeError("the swap fell over")

    monkeypatch.setattr(gen, "_swap_in", broken)
    with pytest.raises(RuntimeError, match="the swap fell over"):
        gen.generate_hog(tmp_path)
    errors = [r for r in caplog.records if r.levelname == "ERROR" and "cannot read the manifest" in r.getMessage()]
    assert len(errors) == 1, caplog.text
    # not knowing whether the manifest lists them, the cleanup keeps the grid files rather than guess
    assert len(list((tmp_path / "points").glob("genasgrid_0.7*"))) == 3


def test_a_grid_file_written_part_way_is_removed_too(tmp_path, monkeypatch):
    """A write that fails part way (a full disk) leaves a partial file, which must not outlive the run."""
    # Not only the axis files removed: a manifest that still lists them fails generate_hog's opening load first
    _without_the_odd_grid(tmp_path)
    real_write = gen.write_f32

    def partial(root, rel, values):
        if rel.startswith("points/genasgrid_0.7"):
            (root / rel).write_bytes(b"\x00\x00")
            raise OSError("no space left on device")
        real_write(root, rel, values)

    monkeypatch.setattr(gen, "write_f32", partial)
    with pytest.raises(OSError):
        gen.generate_hog(tmp_path)
    assert not list((tmp_path / "points").glob("genasgrid_0.7*"))
    assert conformance.load(tmp_path)  # the folder still loads


def test_a_regeneration_that_fails_part_way_leaves_the_folder_as_it_was(tmp_path, monkeypatch):
    """Review on #16: the hog folder was deleted before anything new was written, so a crash left it unloadable."""
    _two_features(tmp_path)
    before = (tmp_path / "manifest.json").read_bytes()
    sample, warp = conformance.renderings("numpy")
    calls = []

    def flaky(params, xs, ys, zs):
        calls.append(params)
        if len(calls) == 2:
            raise RuntimeError("the kernel fell over")
        return sample(params, xs, ys, zs)

    monkeypatch.setattr(gen.conformance, "renderings", lambda name: (flaky, warp))
    with pytest.raises(RuntimeError):
        gen.generate_hog(tmp_path)
    assert (tmp_path / "manifest.json").read_bytes() == before
    assert len(conformance.load(tmp_path).cases) == 8, "the folder still loads, hog set and all"
    assert not list(tmp_path.parent.glob(f"{tmp_path.name}.hog-*")), "no staging folder left behind"
    monkeypatch.undo()
    _no_proven_cases(monkeypatch)  # the undo took the autouse fixture's patches too
    assert len(gen.generate_hog(tmp_path)) == 6


def test_a_rerun_regenerates_even_when_the_hog_files_are_gone(tmp_path):
    _two_features(tmp_path)
    for f in (tmp_path / "hog").rglob("*.f32"):
        f.unlink()
    assert len(gen.generate_hog(tmp_path)) == 6
    conformance.load(tmp_path)


def test_new_captures_cannot_move_the_coordinates_kept_cases_were_sampled_on(tmp_path):
    """Review on #16: the FastNoiseSIMD originals rely on the point files never changing under them."""
    captured = _two_features(tmp_path)
    moved = coords()
    moved["xs"] = moved["xs"] + np.float32(1.0)
    with pytest.raises(ValueError, match="scatter_x.f32"):
        gen.write_originals(tmp_path, captured[:1], moved)
    gen.write_originals(tmp_path, captured[:1], coords())  # the same coordinates: fine
    gen.write_originals(tmp_path, captured, moved)  # every original captured again on the new ones: fine


@pytest.mark.parametrize("step", ["move the old aside", "move the new in", "write the manifest"])
def test_a_swap_that_fails_raises_and_leaves_the_folder_loadable(tmp_path, monkeypatch, step):
    """Review on #17: a delete that failed silently (a Windows handle) once reported success over a folder that would
    not load. Each step of the swap now raises, and the old hog set is put back."""
    _two_features(tmp_path)
    before = (tmp_path / "manifest.json").read_bytes()
    real_rename, real_publish = Path.rename, gen._publish_manifest
    renames = []

    def failing_rename(self, target):
        renames.append(self.name)
        if (step == "move the old aside" and len(renames) == 1) or (step == "move the new in" and len(renames) == 2):
            raise PermissionError(f"held open: {self}")
        return real_rename(self, target)

    def failing_manifest(*args, **kwargs):
        raise OSError("disk full")

    # New values that differ from the committed ones, so a half-done swap (new files, old manifest) cannot load
    sample, warp = conformance.renderings("numpy")

    def shifted(params, xs, ys, zs):
        return sample(params, xs, ys, zs) + np.float32(1.0)

    monkeypatch.setattr(gen.conformance, "renderings", lambda name: (shifted, warp))
    monkeypatch.setattr(Path, "rename", failing_rename)
    if step == "write the manifest":
        monkeypatch.setattr(gen, "_publish_manifest", failing_manifest)
    with pytest.raises(OSError):
        gen.generate_hog(tmp_path)
    monkeypatch.undo()
    _no_proven_cases(monkeypatch)  # the undo took the autouse fixture's patches too
    assert (tmp_path / "manifest.json").read_bytes() == before
    assert len(conformance.load(tmp_path).cases) == 8, "the old hog set is back and the folder loads"
    assert not list(tmp_path.parent.glob(f"{tmp_path.name}.hog-*")), "nothing left beside the folder"
    assert real_publish is gen._publish_manifest


def test_once_the_manifest_is_published_a_later_error_does_not_roll_back(tmp_path, monkeypatch):
    """Copilot on #17: the commit is the manifest's replace; an error after it (a log handler) must not restore the
    old hog files under the new manifest."""
    _two_features(tmp_path)
    sample, warp = conformance.renderings("numpy")

    def shifted(params, xs, ys, zs):
        return sample(params, xs, ys, zs) + np.float32(1.0)

    def raising_info(msg, *args, **kwargs):
        if msg.startswith("manifest:"):
            raise RuntimeError("a log handler fell over")

    monkeypatch.setattr(gen.conformance, "renderings", lambda name: (shifted, warp))
    monkeypatch.setattr(gen._LOGGER, "info", raising_info)
    with pytest.raises(RuntimeError):
        gen.generate_hog(tmp_path)
    monkeypatch.undo()
    _no_proven_cases(monkeypatch)  # the undo took the autouse fixture's patches too
    conformance.load(tmp_path)  # the new manifest and the new files agree


def test_a_failed_rollback_keeps_the_backup_and_says_where(tmp_path, monkeypatch, caplog):
    """Copilot on #17: if putting the old set back fails too, the staging folder holding it is kept, not deleted."""
    _two_features(tmp_path)
    real_rename = Path.rename
    calls = []

    def flaky(self, target):
        calls.append(self.name)
        if len(calls) >= 3:  # the old set is aside and the new one in; every rollback rename fails
            raise PermissionError(f"held open: {self}")
        return real_rename(self, target)

    def failing_publish(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "rename", flaky)
    monkeypatch.setattr(gen, "_publish_manifest", failing_publish)
    with pytest.raises(RuntimeError, match="previous hog set is in"):
        gen.generate_hog(tmp_path)
    monkeypatch.undo()
    _no_proven_cases(monkeypatch)  # the undo took the autouse fixture's patches too
    kept = list(tmp_path.parent.glob(f"{tmp_path.name}.hog-*"))
    assert len(kept) == 1 and (kept[0] / "old-hog").is_dir(), "the backup survives"
    assert str(kept[0]) in caplog.text


def test_a_missing_coordinate_file_is_checked_against_the_manifest_not_skipped(tmp_path):
    """Copilot on #17: with the point file gone, the old check skipped verification and wrote the new coordinates."""
    captured = _two_features(tmp_path)
    (tmp_path / "points" / "scatter_x.f32").unlink()
    moved = coords()
    moved["xs"] = moved["xs"] + np.float32(1.0)
    with pytest.raises(ValueError, match="scatter_x.f32"):
        gen.write_originals(tmp_path, captured[:1], moved)
    gen.write_originals(tmp_path, captured[:1], coords())  # the manifest's own coordinates: restored, fine


def test_a_recapture_with_fewer_arrays_removes_the_files_it_drops(tmp_path):
    """Copilot on #17: the dropped grid_3d file stayed on disk and the folder's inventory check refused it."""
    record = {"noise_type": "perlin", "fractal_type": "fbm", "seed": 1, "frequency": 0.01, "octaves": 3}
    both = {"scatter_3d": np.zeros(4096, np.float32), "grid_3d": np.ones(16384, np.float32)}
    gen.write_originals(tmp_path, [("fns", "perlin_fbm", record, both)], coords())
    dropped = tmp_path / "original" / "fns" / "perlin_fbm.grid_y0.f32"
    assert dropped.exists()
    gen.write_originals(tmp_path, [("fns", "perlin_fbm", record, {"scatter_3d": both["scatter_3d"]})], coords())
    assert not dropped.exists()
    gen.generate_hog(tmp_path)
    assert [c.id for c in conformance.load(tmp_path).cases if c.set == "original"] == [
        "original/fns/perlin_fbm/scatter_3d"
    ]


def test_a_dropped_case_naming_a_path_outside_the_folder_deletes_nothing(tmp_path):
    """Copilot on #17: the removal of a dropped case's file trusted the old manifest's path."""
    root = tmp_path / "v"
    record = {"noise_type": "perlin", "fractal_type": "fbm", "seed": 1, "frequency": 0.01, "octaves": 3}
    both = {"scatter_3d": np.zeros(4096, np.float32), "grid_3d": np.ones(16384, np.float32)}
    gen.write_originals(root, [("fns", "perlin_fbm", record, both)], coords())
    victim = tmp_path / "victim.f32"
    victim.write_bytes(b"keep me")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    grid = next(c for c in manifest["cases"] if c["point_set"] == "grid_y0")
    grid["file"] = "../victim.f32"
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(conformance.ConformanceError, match="inside the folder"):
        gen.write_originals(root, [("fns", "perlin_fbm", record, {"scatter_3d": both["scatter_3d"]})], coords())
    assert victim.read_bytes() == b"keep me"
