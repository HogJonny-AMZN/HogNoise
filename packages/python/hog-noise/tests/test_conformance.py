"""
HogNoise: the conformance harness, on small vectors built here and on the committed ones.
Package: packages/python/hog-noise/tests/test_conformance
"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from hog_noise_repo import VECTORS as VECTORS_ROOT

from hog_noise import FractalType, NoiseParams, conformance, vectorized
from hog_noise.conformance import Bound


def make_vectors(root: Path, cases: list[dict], values: dict[str, np.ndarray], *, coords=None) -> Path:
    """A minimal vectors folder: one 3D point set ``p3`` and one 2D ``p2``, and the given cases and value files."""
    xs, ys, zs = coords or (
        np.array([10.0, -1000.0, 0.0, 5.0], np.float32),
        np.array([0.0, 2.0, 300.0, -1.0], np.float32),
        np.array([-3.0, 4.0, 0.5, 2000.0], np.float32),
    )
    files = {"points/x.f32": xs, "points/y.f32": ys, "points/z.f32": zs, **values}
    digests = {}
    for rel, array in files.items():
        data = np.asarray(array, "<f4").tobytes()
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(data)
        digests[rel] = hashlib.sha256(data).hexdigest()
    manifest = {
        "format": conformance.FORMAT,
        "point_sets": {
            "p3": {"dims": 3, "count": len(xs), "axes": ["points/x.f32", "points/y.f32", "points/z.f32"]},
            "p2": {"dims": 2, "count": len(xs), "axes": ["points/x.f32", "points/z.f32"]},
        },
        "cases": cases,
        "files": digests,
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return root


def a_case(case_id: str, file: str, *, point_set="p3", output="noise", compare=None, params=None) -> dict:
    return {
        "id": case_id,
        "set": case_id.split("/")[0],
        "source": {"library": "test", "feature": case_id.split("/")[2]},
        "params": params or {"seed": 1, "frequency": 0.01},
        "point_set": point_set,
        "output": output,
        "file": file,
        "compare": compare or {"kind": "points", "bound": {"scale": 0.0, "coordinate_scaled": False}},
    }


def test_a_plain_bound_is_the_same_at_every_point():
    allowed = Bound(1e-3).per_point(0.01, (np.array([0.0, 5000.0], np.float32),))
    assert allowed.tolist() == [1e-3, 1e-3]


def test_a_coordinate_scaled_bound_grows_with_each_points_own_magnitude():
    xs = np.array([10.0, -1000.0, 0.0], np.float32)
    ys = np.array([0.0, 0.0, 300.0], np.float32)
    allowed = Bound(2.0, coordinate_scaled=True).per_point(0.01, (xs, ys))
    assert allowed.tolist() == pytest.approx([2.0, 20.0, 6.0])  # max(1, max|axis| * f) per point


def test_a_negative_bound_is_refused():
    with pytest.raises(ValueError):
        Bound(-1e-6)


def test_the_normalised_difference_at_a_zero_bound_is_zero_or_infinity_never_nan():
    ratio = conformance.normalised_difference(np.array([0.0, 1e-9]), np.array([0.0, 0.0]))
    assert ratio.tolist() == [0.0, float("inf")]
    assert conformance.normalised_difference(np.array([5e-4]), np.array([1e-3])).tolist() == [0.5]


def test_load_reads_point_sets_and_cases(tmp_path):
    root = make_vectors(tmp_path, [a_case("hog/t/f/p3", "hog/f.f32")], {"hog/f.f32": np.arange(4, dtype=np.float32)})
    v = conformance.load(root)
    assert v.point_sets["p2"].dims == 2 and v.point_sets["p3"].axes[2].tolist() == [-3.0, 4.0, 0.5, 2000.0]
    case = v.case("hog/t/f/p3")
    assert case.values.tolist() == [0.0, 1.0, 2.0, 3.0] and case.params.seed == 1


def test_a_coordinate_changed_in_place_fails_load(tmp_path):
    root = make_vectors(tmp_path, [a_case("hog/t/f/p3", "hog/f.f32")], {"hog/f.f32": np.zeros(4, np.float32)})
    data = bytearray((root / "points/x.f32").read_bytes())
    data[0:4] = np.array([11.0], "<f4").tobytes()  # same size, one value changed
    (root / "points/x.f32").write_bytes(bytes(data))
    with pytest.raises(conformance.ConformanceError, match="points/x.f32"):
        conformance.load(root)


def test_a_file_without_a_digest_or_of_the_wrong_size_fails_load(tmp_path):
    root = make_vectors(tmp_path, [a_case("hog/t/f/p3", "hog/f.f32")], {"hog/f.f32": np.zeros(3, np.float32)})
    with pytest.raises(conformance.ConformanceError, match="3 float32 values, expected 4"):
        conformance.load(root)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    del manifest["files"]["hog/f.f32"]
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(conformance.ConformanceError, match="no digest"):
        conformance.load(root)


def test_a_warp_file_holds_count_times_dims_values(tmp_path):
    case = a_case("hog/t/w/p2/warp", "hog/w.f32", point_set="p2", output="warp")
    root = make_vectors(tmp_path, [case], {"hog/w.f32": np.arange(8, dtype=np.float32)})
    assert conformance.load(root).case("hog/t/w/p2/warp").values.shape == (4, 2)


# -------------------------------------------------------------------------
# format 2: the gradient output (Docs/superpowers/specs/2026-11-28-derivatives-stage-1.md)
_SMOOTH = {"seed": 1, "frequency": 0.01, "noise_type": "PERLIN", "fractal_type": "FBM", "octaves": 3}


def _gradient_folder(root: Path) -> Path:
    """A noise case and a gradient case on ``p3``, the gradient the numpy rung's own."""
    from hog_noise import NoiseParams, make_sampler

    xs, ys, zs = (
        np.array([10.0, -1000.0, 0.0, 5.0], np.float32),
        np.array([0.0, 2.0, 300.0, -1.0], np.float32),
        np.array([-3.0, 4.0, 0.5, 2000.0], np.float32),
    )
    sampler = make_sampler(NoiseParams.from_dict(_SMOOTH), backend="numpy")[0]
    values, gradient = sampler.sample_points_with_gradient(
        xs, ys, zs, np.empty(4, np.float32), np.empty((4, 3), np.float32)
    )
    cases = [
        a_case("hog/t/f/p3", "hog/f.f32", params=_SMOOTH),
        a_case("hog/t/f/p3/gradient", "hog/f.gradient.f32", output="gradient", params=_SMOOTH),
    ]
    return make_vectors(root, cases, {"hog/f.f32": values, "hog/f.gradient.f32": gradient.ravel()})


def test_a_gradient_file_holds_count_times_dims_values(tmp_path):
    case = conformance.load(_gradient_folder(tmp_path)).case("hog/t/f/p3/gradient")
    assert case.output == "gradient" and case.values.shape == (4, 3)


def test_a_format_1_manifest_is_refused_at_once_naming_both_formats(tmp_path):
    root = _gradient_folder(tmp_path)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    manifest["format"] = 1
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(conformance.ConformanceError, match="manifest format 1, this reads 2"):
        conformance.load(root)


def test_an_output_of_no_known_kind_is_still_refused(tmp_path):
    case = a_case("hog/t/f/p3/curl", "hog/f.f32", output="curl")
    root = make_vectors(tmp_path, [case], {"hog/f.f32": np.zeros(4, np.float32)})
    with pytest.raises(conformance.ConformanceError, match="unknown output 'curl'"):
        conformance.load(root)


def test_outputs_loads_only_those_cases(tmp_path):
    root = _gradient_folder(tmp_path)
    assert [c.id for c in conformance.load(root, outputs=conformance.TOLERANCE_OUTPUTS).cases] == ["hog/t/f/p3"]
    assert [c.id for c in conformance.load(root, outputs=("gradient",)).cases] == ["hog/t/f/p3/gradient"]
    with pytest.raises(ValueError, match="outputs="):
        conformance.load(root, outputs="noise")
    with pytest.raises(ValueError, match="outputs="):
        conformance.load(root, outputs=("noise", "curl"))


def test_a_gradient_case_passes_through_the_gradient_rendering_and_is_skipped_without_one(tmp_path):
    vectors = conformance.load(_gradient_folder(tmp_path))
    sample, warp = conformance.renderings("numpy")
    judged = conformance.check(sample, vectors, warp=warp, gradient=conformance.gradient_rendering("numpy"))
    assert judged.ok and judged.complete, judged.table()
    unjudged = conformance.check(sample, vectors, warp=warp)
    result = next(r for r in unjudged.results if r.id == "hog/t/f/p3/gradient")
    assert result.status == "skipped" and result.detail == "no gradient entry point"


def test_a_gradient_case_that_differs_fails(tmp_path):
    root = _gradient_folder(tmp_path)
    vectors = conformance.load(root)
    off = lambda params, xs, ys, zs: conformance.gradient_rendering("numpy")(params, xs, ys, zs) * 1.0001  # noqa: E731
    report = conformance.check(conformance.renderings("numpy")[0], vectors, gradient=off)
    assert not report.ok


@pytest.mark.parametrize(
    ("field", "value", "says"),
    [
        ("output", "gradiant", "unknown output 'gradiant'"),
        ("output", None, "unknown output None"),
        ("output", ["noise"], r"unknown output \['noise'\]"),
        ("set", 7, "its 'set' is 7, not a string"),
        ("set", None, "its 'set' is None, not a string"),
    ],
)
@pytest.mark.parametrize(
    "filters",
    [{}, {"sets": "hog"}, {"sets": "original"}, {"outputs": conformance.TOLERANCE_OUTPUTS}, {"outputs": ("gradient",)}],
    ids=["no filter", "sets=hog", "sets=original", "outputs=tolerance", "outputs=gradient"],
)
def test_a_malformed_case_is_refused_by_a_filtered_load_as_by_a_full_one(tmp_path, field, value, says, filters):
    """The build's review: a filter read a case's set or output before anything checked it, and skipped what it was."""
    root = _gradient_folder(tmp_path)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if value is None:
        del manifest["cases"][1][field]
    else:
        manifest["cases"][1][field] = value
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(conformance.ConformanceError, match=f"hog/t/f/p3/gradient: {says}"):
        conformance.load(root, **filters)


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"noise_type": "CELLULAR"}, "NotImplementedError: .*cellular"),
        ({"domain_warp": "OPEN_SIMPLEX2"}, "NotImplementedError: .*domain warp"),
        ({"noise_type": "WHITE_NOISE"}, "ValueError: .*white noise"),
        ({"slope_damping": -1.0}, "ValueError: slope_damping"),
    ],
    ids=["cellular", "warp", "white noise", "negative k"],
)
def test_a_slope_damped_record_construction_refuses_is_a_conformance_error_naming_the_case(tmp_path, changes, error):
    """The build's review on #78: a NotImplementedError escaped `load` bare, naming no case."""
    params = {"seed": 1, "frequency": 0.01, "fractal_type": "SLOPE_DAMPED", **changes}
    root = make_vectors(tmp_path, [a_case("hog/t/sd/p3", "hog/sd.f32", params=params)], {"hog/sd.f32": np.zeros(4)})
    with pytest.raises(conformance.ConformanceError, match=f"hog/t/sd/p3: malformed \\({error}"):
        conformance.load(root)


def test_a_tolerance_meeting_a_gradient_case_says_to_load_the_tolerance_outputs(tmp_path):
    vectors = conformance.load(_gradient_folder(tmp_path))
    tolerance = conformance.Tolerance("numpy", {}, {})
    with pytest.raises(ValueError, match="outputs=TOLERANCE_OUTPUTS"):
        conformance.check(conformance.renderings("numpy")[0], vectors, tolerance=tolerance)


def _name_outside(root: Path, rel: str, outside: Path) -> None:
    """Point the one case at ``rel`` and give it the digest of a real file outside the folder."""
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    manifest["cases"][0]["file"] = rel
    manifest["files"][rel] = hashlib.sha256(outside.read_bytes()).hexdigest()
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


@pytest.mark.parametrize("rel", ["../outside.f32", "/tmp/outside.f32", "C:/outside.f32", r"hog\..\..\outside.f32"])
def test_a_manifest_path_that_leaves_the_folder_is_refused_before_it_is_read(tmp_path, rel):
    """testing.md, Error paths: a path that leaves the root is refused before use. Its digest matching proves
    nothing, since the manifest supplies both."""
    outside = tmp_path / "outside.f32"
    outside.write_bytes(np.zeros(4, "<f4").tobytes())
    root = make_vectors(tmp_path / "v", [a_case("hog/t/f/p3", "hog/f.f32")], {"hog/f.f32": np.zeros(4, np.float32)})
    _name_outside(root, rel, outside)
    with pytest.raises(conformance.ConformanceError, match="inside the folder"):
        conformance.load(root)


def test_a_symlink_out_of_the_folder_is_refused(tmp_path):
    outside = tmp_path / "outside.f32"
    outside.write_bytes(np.zeros(4, "<f4").tobytes())
    root = make_vectors(tmp_path / "v", [a_case("hog/t/f/p3", "hog/f.f32")], {"hog/f.f32": np.zeros(4, np.float32)})
    try:
        (root / "hog" / "link.f32").symlink_to(outside)
    except OSError:
        pytest.skip("this system cannot make a symlink here")
    _name_outside(root, "hog/link.f32", outside)
    with pytest.raises(conformance.ConformanceError, match="resolves outside"):
        conformance.load(root)


def _values(case_values):
    """A sample callable that returns fixed values whatever it is asked."""

    def sample(params, xs, ys, zs):
        return np.asarray(case_values, np.float32)

    return sample


def test_points_pass_and_fail_by_the_bound_and_report_the_ratio(tmp_path):
    ref = np.array([0.1, 0.2, 0.3, 0.4], np.float32)
    bound = {"kind": "points", "bound": {"scale": 1e-3, "coordinate_scaled": False}}
    root = make_vectors(tmp_path, [a_case("original/t/f/p3", "o/f.f32", compare=bound)], {"o/f.f32": ref})
    ok = conformance.check(_values(ref + np.float32(5e-4)), root, reference="original")
    assert ok.ok and ok.results[0].status == "pass" and ok.results[0].max_normalised == pytest.approx(0.5, rel=1e-3)
    bad = conformance.check(_values(ref + np.float32(2e-3)), root, reference="original")
    assert not bad.ok and bad.results[0].status == "fail"


def test_bound_zero_reports_zero_on_a_pass_and_infinity_on_a_fail(tmp_path):
    ref = np.array([0.1, 0.2, 0.3, 0.4], np.float32)
    root = make_vectors(tmp_path, [a_case("hog/t/f/p3", "h/f.f32")], {"h/f.f32": ref})
    assert conformance.check(_values(ref), root).results[0].max_normalised == 0.0
    nudged = ref.copy()
    nudged[2] = np.nextafter(nudged[2], np.float32(1.0))  # one ulp
    result = conformance.check(_values(nudged), root).results[0]
    assert result.status == "fail" and result.max_normalised == float("inf")


def test_a_coordinate_scaled_bound_is_per_point_not_per_band(tmp_path):
    """The spike's flaw: a difference inside the bound at the band's far edge, outside its own point's."""
    ref = np.zeros(4, np.float32)
    ours = np.array([0.05, 0.0, 0.0, 0.0], np.float32)  # at x = 10, where f = 0.01 allows 0.01 * max(1, 0.1)
    root = make_vectors(tmp_path, [a_case("hog/t/f/p3", "h/f.f32")], {"h/f.f32": ref})
    loose = conformance.check(_values(ours), root, bound=Bound(0.01, coordinate_scaled=True))
    assert not loose.ok, "per point, 0.05 > 0.01 at x = 10, though the set's largest point would allow 0.2"


def test_min_correlation_and_within_are_checked_too(tmp_path):
    ref = np.array([0.1, 0.2, 0.3, 0.4], np.float32)
    rule = {
        "kind": "points",
        "bound": {"scale": 1.0, "coordinate_scaled": False},
        "min_correlation": 0.99,
        "within": {"scale": 1e-4, "fraction": 0.75},
    }
    root = make_vectors(tmp_path, [a_case("original/t/f/p3", "o/f.f32", compare=rule)], {"o/f.f32": ref})
    assert conformance.check(_values(ref[::-1]), root, reference="original").results[0].status == "fail"  # corr -1
    two_off = ref + np.array([0, 0, 1e-3, 1e-3], np.float32)
    assert conformance.check(_values(two_off), root, reference="original").results[0].status == "fail"  # 50% within


def test_a_scaled_within_holds_each_point_to_its_own_allowance(tmp_path):
    """Acceptance 3: a point above its own allowance but below the set's largest fails, so an allowance applied to the
    whole set instead of per point is caught. make_vectors' points have max |axis| 10, 1000, 300 and 2000; at f = 0.01
    a scale of 1e-3 allows 1e-3, 1e-2, 3e-3 and 2e-2."""
    ref = np.zeros(4, np.float32)
    rule = {
        "kind": "points",
        "bound": {"scale": 1.0, "coordinate_scaled": False},
        "within": {"scale": 1e-3, "coordinate_scaled": True, "fraction": 1.0},
    }
    root = make_vectors(tmp_path, [a_case("original/t/f/p3", "o/f.f32", compare=rule)], {"o/f.f32": ref})
    above_its_own = np.array([5e-3, 0.0, 0.0, 0.0], np.float32)
    assert conformance.check(_values(above_its_own), root, reference="original").results[0].status == "fail"
    each_inside = np.array([5e-4, 9e-3, 2e-3, 1.5e-2], np.float32)
    assert conformance.check(_values(each_inside), root, reference="original").results[0].status == "pass"


def test_an_absolute_within_is_unchanged(tmp_path):
    ref = np.zeros(4, np.float32)
    rule = {
        "kind": "points",
        "bound": {"scale": 1.0, "coordinate_scaled": False},
        "within": {"scale": 1e-3, "fraction": 1.0},
    }
    root = make_vectors(tmp_path, [a_case("original/t/f/p3", "o/f.f32", compare=rule)], {"o/f.f32": ref})
    scaled_would_pass = np.array([5e-4, 9e-3, 2e-3, 1.5e-2], np.float32)
    assert conformance.check(_values(scaled_would_pass), root, reference="original").results[0].status == "fail"


def test_a_withins_coordinate_scaled_must_be_true_or_false(tmp_path):
    rule = {
        "kind": "points",
        "bound": {"scale": 1.0, "coordinate_scaled": False},
        "within": {"scale": 1e-3, "coordinate_scaled": "yes", "fraction": 1.0},
    }
    root = make_vectors(
        tmp_path, [a_case("original/t/f/p3", "o/f.f32", compare=rule)], {"o/f.f32": np.zeros(4, np.float32)}
    )
    with pytest.raises(conformance.ConformanceError, match="within.coordinate_scaled"):
        conformance.load(root)


def test_shape_checks_range_mean_std_ratio_and_finite(tmp_path):
    ref = np.array([-0.5, 0.0, 0.5, 0.25], np.float32)
    rule = {"kind": "shape", "range": [-1.05, 1.05], "mean_within": 0.2, "std_within": 0.2, "finite": True}
    root = make_vectors(tmp_path, [a_case("original/t/f/p3", "o/f.f32", compare=rule)], {"o/f.f32": ref})
    assert conformance.check(_values(ref * 1.1), root, reference="original").ok
    assert not conformance.check(_values(ref * 3), root, reference="original").ok  # out of range
    assert not conformance.check(_values([0, np.nan, 0, 0]), root, reference="original").ok


def test_advisory_never_fails_and_carries_the_review_rule(tmp_path):
    ref = np.linspace(-1, 1, 4).astype(np.float32)
    rule = {"kind": "advisory"}
    root = make_vectors(tmp_path, [a_case("original/t/f/p3", "o/f.f32", compare=rule)], {"o/f.f32": ref})
    report = conformance.check(_values(ref[::-1]), root, reference="original")  # anti-correlated
    result = report.results[0]
    assert report.ok and result.kind == "advisory" and result.needs_review and result.verdict is None
    within_tight = conformance.check(_values(ref), root, reference="original").results[0]
    assert within_tight.status == "exact" and not within_tight.needs_review


def test_a_low_correlation_within_tight_still_needs_review(tmp_path):
    """compare.ComparisonStats.needs_review: correlation below 0.99 is review, even inside `tight`."""
    ref = np.array([1e-5, 0.0, 1e-5, 0.0], np.float32)
    advisory = {"kind": "advisory"}
    root = make_vectors(tmp_path, [a_case("original/t/f/p3", "o/f.f32", compare=advisory)], {"o/f.f32": ref})
    result = conformance.check(_values(ref[::-1]), root, reference="original").results[0]
    assert result.status in ("float32", "tight") and result.needs_review


def test_not_implemented_is_unsupported_and_a_missing_warp_is_skipped(tmp_path):
    cases = [a_case("hog/t/f/p3", "h/f.f32"), a_case("hog/t/w/p2/warp", "h/w.f32", point_set="p2", output="warp")]
    root = make_vectors(tmp_path, cases, {"h/f.f32": np.zeros(4, np.float32), "h/w.f32": np.zeros(8, np.float32)})

    def partial(params, xs, ys, zs):
        raise NotImplementedError("not in this port")

    report = conformance.check(partial, root)
    assert report.ok and not report.complete
    assert sorted(r.status for r in report.results) == ["skipped", "unsupported"]


def test_select_and_reference_choose_the_cases(tmp_path):
    cases = [a_case("hog/t/f/p3", "h/f.f32"), a_case("original/t/f/p3", "o/f.f32")]
    root = make_vectors(tmp_path, cases, {"h/f.f32": np.zeros(4, np.float32), "o/f.f32": np.zeros(4, np.float32)})
    zero = _values(np.zeros(4, np.float32))
    assert [r.id for r in conformance.check(zero, root, reference="both").results] == ["hog/t/f/p3", "original/t/f/p3"]
    assert [r.id for r in conformance.check(zero, root, select="original/*", reference="both").results] == [
        "original/t/f/p3"
    ]
    assert "| hog/t/f/p3 | points | pass |" in conformance.check(zero, root).table()


def test_the_numpy_rendering_samples_2d_and_3d_and_warps(tmp_path):
    from hog_noise import NoiseParams, NumpySampler

    sample, warp = conformance.renderings("numpy")
    p = NoiseParams(seed=3)
    xs = np.array([1.0, 2.0], np.float32)
    zs = np.array([5.0, 6.0], np.float32)
    assert np.array_equal(sample(p, xs, zs, None), NumpySampler(p).sample_points_2d(xs, zs, np.empty(2, np.float32)))
    assert warp(p, xs, zs, None).shape == (2, 2)


def test_the_command_line_exits_one_on_a_failure(tmp_path):
    ref = np.array([9.0, 9.0, 9.0, 9.0], np.float32)  # no noise reaches 9
    root = make_vectors(tmp_path, [a_case("hog/t/f/p3", "h/f.f32")], {"h/f.f32": ref})
    run = subprocess.run(
        [sys.executable, "-m", "hog_noise.conformance", str(root), "--rendering", "numpy"],
        capture_output=True,
        text=True,
    )
    assert run.returncode == 1 and "| hog/t/f/p3 | points | fail |" in run.stdout, run.stderr


def _grid_folder(tmp_path: Path):
    """A hog case on a 3 x 2 x 1 grid point set with a ``from``, its values the numpy rendering's own."""
    from hog_noise import NoiseParams, NumpySampler
    from hog_noise.samplers import grid_points

    start, shape, scales = (-1, 0, 2), (3, 2, 1), (1.0, 0.5, 2.0)
    params = NoiseParams(seed=1, frequency=0.01)
    ref = NumpySampler(params).sample_grid(start, shape, scales).ravel()
    root = make_vectors(
        tmp_path,
        [a_case("hog/t/g/p3", "h/g.f32", params=params.to_dict())],
        {"h/g.f32": ref},
        coords=grid_points(start, shape, scales),
    )
    manifest = _manifest(root)
    manifest["point_sets"]["p3"]["from"] = {
        "start": list(start),
        "shape": list(shape),
        "scales": list(scales),
        "order": "C",
    }
    _rewrite(root, manifest)
    return root


def test_a_grid_point_set_goes_through_grid_when_it_is_given(tmp_path):
    root = _grid_folder(tmp_path)
    grid = conformance.grid_rendering("numpy")
    calls = []

    def counting(params, start, shape, scales):
        calls.append((start, shape, scales))
        return grid(params, start, shape, scales)

    def no_points(params, xs, ys, zs):
        raise AssertionError("a grid point set is sampled through grid when grid is given")

    report = conformance.check(no_points, root, grid=counting)
    assert report.ok and report.complete, report.table()
    assert calls == [((-1, 0, 2), (3, 2, 1), (1.0, 0.5, 2.0))]


def test_without_grid_a_grid_point_set_is_sampled_point_by_point(tmp_path):
    sample, _ = conformance.renderings("numpy")
    assert conformance.check(sample, _grid_folder(tmp_path)).ok


def test_the_grid_path_fails_a_transposed_grid(tmp_path):
    """Acceptance 3: the grid path can say no."""
    root = _grid_folder(tmp_path)
    grid = conformance.grid_rendering("numpy")
    sample, _ = conformance.renderings("numpy")

    def transposed(params, start, shape, scales):
        return grid(params, start, shape, scales).transpose(1, 0, 2)

    assert not conformance.check(sample, root, grid=transposed).ok


def test_the_grid_path_fails_a_grid_of_the_wrong_shape_or_order(tmp_path):
    """Right values, wrong shape: flattening alone would pass it. Right shape, wrong order: the values catch it."""
    root = _grid_folder(tmp_path)
    grid = conformance.grid_rendering("numpy")
    sample, _ = conformance.renderings("numpy")

    def flat(params, start, shape, scales):
        return grid(params, start, shape, scales).ravel()

    def flipped(params, start, shape, scales):
        return grid(params, start, shape, scales)[::-1]

    report = conformance.check(sample, root, grid=flat)
    assert not report.ok and "grid shape (6,), expected (3, 2, 1)" in report.results[0].detail
    assert not conformance.check(sample, root, grid=flipped).ok


@pytest.mark.parametrize(
    "origin, says",
    [
        ({"start": [0, 0], "shape": [2, 2, 1], "scales": [1, 1, 1], "order": "C"}, "from.start"),
        ({"start": [0, 0, 0], "shape": [2, 2, 2], "scales": [1, 1, 1], "order": "C"}, "from.shape"),
        ({"start": [0, 0, 0], "shape": [-1, -4, 1], "scales": [1, 1, 1], "order": "C"}, "from.shape"),
        ({"start": [0, 0, 0], "shape": [4, 1, 0], "scales": [1, 1, 1], "order": "C"}, "from.shape"),
        ({"start": [0, 0, 0], "shape": [2, 2, 1], "scales": [1, "1", 1], "order": "C"}, "from.scales"),
        ({"start": [0, 0, 0], "shape": [2, 2, 1], "scales": [1, 1, 1], "order": "K"}, "from.order"),
    ],
)
def test_a_malformed_from_fails_at_load(tmp_path, origin, says):
    root = make_vectors(tmp_path, [a_case("hog/t/f/p3", "h/f.f32")], {"h/f.f32": np.zeros(4, np.float32)})
    manifest = _manifest(root)
    manifest["point_sets"]["p3"]["from"] = origin
    _rewrite(root, manifest)
    with pytest.raises(conformance.ConformanceError, match=says):
        conformance.load(root)


# -------------------------------------------------------------------------
# on the committed vectors: acceptance 3, 4 and 5
REAL = VECTORS_ROOT


@pytest.fixture(scope="module")
def real():
    return conformance.load(REAL)


def test_the_hog_set_has_the_48_hog_only_value_cases_the_64_gradient_cases_and_the_24_slope_damped(real):
    """The GPU port's spec, *The vectors grow*: 46 FastNoiseSIMD features in 2D and the odd grid twice; the
    derivatives' stage 1 spec's gradient cases, every one hog-only (no original has derivatives); and stage 2's
    slope-damped cases, counted apart, every one hog-only noise under the library ``slope_damped`` (no original has
    the fractal), each proven within its bound when it was generated."""
    damped = [c for c in real.cases if c.params.fractal_type == FractalType.SLOPE_DAMPED]
    assert len(damped) == 24 and sum(c.point_set == "scatter_3d" for c in damped) == 14
    assert all(c.set == "hog" and c.output == "noise" and c.source.get("hog_only") for c in damped)
    assert {c.source["library"] for c in damped} == {"slope_damped"}
    assert all(c.source["proof"]["worst"] <= vectorized.SLOPE_DAMPED_BOUND for c in damped)
    hog_only = [
        c
        for c in real.cases
        if c.source.get("hog_only") and c.output != "gradient" and c.params.fractal_type != FractalType.SLOPE_DAMPED
    ]
    assert sum(c.point_set == "scatter_2d" and c.id.startswith("hog/fns/") for c in hog_only) == 46
    assert sorted(c.id for c in hog_only if c.point_set == "genasgrid_0.7_1.0_1.3") == [
        "hog/fnl/genasgrid_opensimplex2_fbm_scales_0.7_1.0_1.3/genasgrid_0.7_1.0_1.3",
        "hog/fns/genasgrid_simplex_fbm_scales_0.7_1.0_1.3/genasgrid_0.7_1.0_1.3",
    ]
    assert len(hog_only) == 48
    gradients = [c for c in real.cases if c.output == "gradient"]
    assert len(gradients) == 64 and all(c.source.get("hog_only") and c.set == "hog" for c in gradients)


def test_the_cases_a_gpu_run_leaves_out_are_exactly_the_slope_damped_ones(real):
    """
    The slope-damped fractal's T5, by count and by id: the cases `gpu_deferred` holds for are the ones whose manifest
    record names the slope-damped fractal, read from the JSON and not through `gpu_deferred`, and every one is a hog
    case (no original has the fractal).
    """
    manifest = json.loads((REAL / "manifest.json").read_text(encoding="utf-8"))
    slope_damped = sorted(c["id"] for c in manifest["cases"] if c["params"].get("fractal_type") == "SLOPE_DAMPED")
    deferred = sorted(c.id for c in real.cases if conformance.gpu_deferred(c))
    assert len(deferred) == len(slope_damped)
    assert deferred == slope_damped
    assert all(real.case(case_id).set == "hog" for case_id in deferred)


def test_a_seed_off_by_one_fails_hog(real):
    sample, _ = conformance.renderings("numpy")

    def off(params, xs, ys, zs):
        return sample(params.replace(seed=params.seed + 1), xs, ys, zs)

    report = conformance.check(off, real, select="hog/fns/whitenoise_none/*")
    assert len(report.results) == 3 and not report.ok


def test_one_value_nudged_by_1e_5_fails_the_white_noise_original(real):
    sample, _ = conformance.renderings("numpy")

    def nudged(params, xs, ys, zs):
        out = sample(params, xs, ys, zs).copy()
        out[17] += np.float32(1e-5)
        return out

    report = conformance.check(nudged, real, reference="original", select="original/fns/whitenoise_none/scatter_3d")
    assert len(report.results) == 1 and not report.ok


def test_one_ulp_fails_hog_at_bound_zero(real):
    sample, _ = conformance.renderings("numpy")

    def ulp(params, xs, ys, zs):
        out = sample(params, xs, ys, zs).copy()
        out[0] = np.nextafter(out[0], np.float32(np.inf))
        return out

    report = conformance.check(ulp, real, select="hog/fnl/perlin_fbm/scatter_3d")
    assert len(report.results) == 1 and report.results[0].max_normalised == float("inf")


def test_a_partial_port_reports_unsupported_not_failed(real):
    """Acceptance 4: a port of 2D OpenSimplex2 only."""
    from hog_noise import NoiseType

    sample, _ = conformance.renderings("numpy")

    def os2_2d(params, xs, ys, zs):
        if zs is not None or params.noise_type is not NoiseType.OPEN_SIMPLEX2:
            raise NotImplementedError("2D OpenSimplex2 only")
        return sample(params, xs, ys, zs)

    report = conformance.check(os2_2d, real, reference="both")
    assert report.ok and not report.complete and report.count("unsupported") > 0 and report.count("pass") > 0
    table = report.table()  # unsupported advisory rows have no statistics; the table still renders
    assert "| advisory | unsupported |" in table


def test_a_reader_with_no_numpy_gets_the_same_numbers(real):
    """Acceptance 5: json, hashlib and array only."""
    import array

    manifest = json.loads((REAL / "manifest.json").read_text(encoding="utf-8"))
    case = next(c for c in manifest["cases"] if c["id"] == "original/fns/whitenoise_none/scatter_3d")
    raw = (REAL / case["file"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == manifest["files"][case["file"]]
    values = array.array("f")
    values.frombytes(raw)
    if sys.byteorder == "big":
        values.byteswap()
    assert values.tolist() == real.case(case["id"]).values.tolist()


# -------------------------------------------------------------------------
# review on #16: a malformed folder is a ConformanceError naming what is wrong (testing.md, Error paths)
def _manifest(root: Path) -> dict:
    return json.loads((root / "manifest.json").read_text(encoding="utf-8"))


def _rewrite(root: Path, manifest: dict) -> None:
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def _one_case_folder(tmp_path: Path) -> Path:
    return make_vectors(tmp_path, [a_case("hog/t/f/p3", "hog/f.f32")], {"hog/f.f32": np.zeros(4, np.float32)})


def test_a_missing_manifest_or_one_that_is_not_json_is_a_conformance_error(tmp_path):
    with pytest.raises(conformance.ConformanceError, match="manifest.json"):
        conformance.load(tmp_path)
    (tmp_path / "manifest.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(conformance.ConformanceError, match="not JSON"):
        conformance.load(tmp_path)


@pytest.mark.parametrize(
    "break_it, says",
    [
        (lambda m: m.pop("files"), "files"),
        (lambda m: m["point_sets"]["p3"].update(count="4"), "count is '4'"),
        # True == 1 would pass an int check and fail later on size; only the bool guard names it
        (lambda m: m["point_sets"]["p3"].update(count=True), "count is True"),
        (lambda m: m["cases"][0]["compare"].pop("kind"), "hog/t/f/p3"),
        (lambda m: m["cases"][0].update(params={"octaves": 3.9}), "hog/t/f/p3"),
        (lambda m: m["cases"][0].update(params=[]), "hog/t/f/p3"),
        (lambda m: m["cases"][0].pop("point_set"), "hog/t/f/p3"),
        (lambda m: m["cases"][0].update(id=["x"]), "id"),
        (lambda m: m["cases"][0]["compare"].pop("bound"), "bound"),
        (lambda m: m["cases"][0]["compare"]["bound"].update(scale="x"), "scale"),
        (lambda m: m["cases"][0].update(compare={"kind": "shape", "range": [1]}), "range"),
        (lambda m: m["cases"][0].update(compare={"kind": "points", "bound": {"scale": 0.0}, "within": 1}), "within"),
    ],
)
def test_a_malformed_manifest_is_a_conformance_error_naming_the_part(tmp_path, break_it, says):
    root = _one_case_folder(tmp_path)
    manifest = _manifest(root)
    break_it(manifest)
    _rewrite(root, manifest)
    with pytest.raises(conformance.ConformanceError, match=says):
        conformance.load(root)


def test_a_named_file_that_is_missing_is_a_conformance_error(tmp_path):
    root = _one_case_folder(tmp_path)
    (root / "hog" / "f.f32").unlink()
    with pytest.raises(conformance.ConformanceError, match="hog/f.f32"):
        conformance.load(root)


def test_every_f32_file_is_in_the_map_and_every_digest_names_a_used_file(tmp_path):
    """The spec: `files` maps every .f32 file in the folder."""
    root = _one_case_folder(tmp_path)
    (root / "hog" / "stray.f32").write_bytes(np.zeros(4, "<f4").tobytes())
    with pytest.raises(conformance.ConformanceError, match="stray.f32"):
        conformance.load(root)
    (root / "hog" / "stray.f32").unlink()
    manifest = _manifest(root)
    manifest["files"]["hog/unused.f32"] = "0" * 64
    _rewrite(root, manifest)
    with pytest.raises(conformance.ConformanceError, match="unused.f32"):
        conformance.load(root)


def test_load_can_read_one_set_without_the_others_files(tmp_path):
    """What regenerating the hog set needs: the originals, whatever state the hog files are in."""
    cases = [a_case("hog/t/f/p3", "hog/f.f32"), a_case("original/t/f/p3", "o/f.f32")]
    root = make_vectors(tmp_path, cases, {"hog/f.f32": np.zeros(4, np.float32), "o/f.f32": np.ones(4, np.float32)})
    (root / "hog" / "f.f32").unlink()
    with pytest.raises(conformance.ConformanceError):
        conformance.load(root)
    only = conformance.load(root, sets=("original",))
    assert [c.id for c in only.cases] == ["original/t/f/p3"]


def test_a_rejected_verdict_is_reported_and_still_needs_review(tmp_path):
    """Spec acceptance 3: only `accepted` exempts. The verdict is reported as written, and a `rejected` one is not
    accepted, so the suite still draws the sheet and xfails. (`needs_review` comes from the statistics alone.)"""
    ref = np.linspace(-1, 1, 4).astype(np.float32)
    advisory = {"kind": "advisory"}
    root = make_vectors(tmp_path, [a_case("original/t/f/p3", "o/f.f32", compare=advisory)], {"o/f.f32": ref})
    (root / "accepted.json").write_text(json.dumps({"f": {"verdict": "rejected", "by": "x", "date": "d"}}))
    result = conformance.check(_values(ref[::-1]), root, reference="original").results[0]
    assert result.verdict == "rejected" and result.needs_review
    from hog_noise import compare

    assert not compare.Verdicts(root / "accepted.json").is_accepted("f"), "the suite draws the sheet and xfails"


def test_a_wrong_shaped_output_fails_the_report_whatever_the_kind(tmp_path):
    advisory = {"kind": "advisory"}
    root = make_vectors(tmp_path, [a_case("original/t/f/p3", "o/f.f32", compare=advisory)], {"o/f.f32": np.zeros(4)})
    report = conformance.check(_values(np.zeros(3, np.float32)), root, reference="original")
    assert report.results[0].status == "fail" and not report.ok


@pytest.mark.parametrize(
    "args, says",
    [(["--rendering", "no_such_rendering"], "unknown --rendering 'no_such_rendering'"), ([], "manifest.json")],
)
def test_the_command_line_reports_a_bad_rendering_or_folder_and_exits_two(tmp_path, args, says):
    folder = str(_one_case_folder(tmp_path)) if args else str(tmp_path / "missing")
    run = subprocess.run([sys.executable, "-m", "hog_noise.conformance", folder, *args], capture_output=True, text=True)
    assert run.returncode == 2 and "Traceback" not in run.stderr, run.stderr
    assert says in run.stderr


def test_a_rendering_builds_one_sampler_per_distinct_parameters(monkeypatch):
    from hog_noise import NoiseParams, samplers

    built = []
    real = samplers.make_sampler

    def counting(params, backend=None):
        built.append(params)
        return real(params, backend=backend)

    monkeypatch.setattr(samplers, "make_sampler", counting)
    sample, _ = conformance.renderings("numpy")
    xs = np.array([1.0, 2.0], np.float32)
    for _ in range(3):
        sample(NoiseParams(seed=1), xs, xs, xs)
    sample(NoiseParams(seed=2), xs, xs, xs)
    assert len(built) == 2


def test_sets_takes_a_bare_name_as_one_set(tmp_path):
    cases = [a_case("hog/t/f/p3", "hog/f.f32"), a_case("original/t/f/p3", "o/f.f32")]
    root = make_vectors(tmp_path, cases, {"hog/f.f32": np.zeros(4, np.float32), "o/f.f32": np.ones(4, np.float32)})
    assert [c.id for c in conformance.load(root, sets="hog").cases] == ["hog/t/f/p3"]
    assert [c.id for c in conformance.load(root, sets="orig").cases] == [], "a name, not a substring"


# -------------------------------------------------------------------------
# Copilot on #17: the last malformed shapes
@pytest.mark.parametrize(
    "break_it, says",
    [
        (lambda m: m["point_sets"]["p2"].update(dims=1, axes=["points/x.f32"]), "2 or 3"),
        (lambda m: m["point_sets"]["p3"].update(dims=4, axes=["points/x.f32"] * 4), "2 or 3"),
        (lambda m: m["cases"][0]["compare"]["bound"].update(scale=-1.0), "scale"),
        (lambda m: m["cases"][0]["compare"].update(within={"scale": 1e-4, "fraction": 1.5}), "fraction"),
        (lambda m: m["cases"][0].update(source=None), "source"),
        (lambda m: m["cases"][0].update(source=[]), "source"),
    ],
)
def test_the_last_malformed_shapes_fail_at_load(tmp_path, break_it, says):
    root = _one_case_folder(tmp_path)
    manifest = _manifest(root)
    break_it(manifest)
    _rewrite(root, manifest)
    with pytest.raises(conformance.ConformanceError, match=says):
        conformance.load(root)


def test_a_manifest_that_is_not_utf8_is_a_conformance_error(tmp_path):
    (tmp_path / "manifest.json").write_bytes(b'{"format": 1, "x": "\xff\xfe"}')
    with pytest.raises(conformance.ConformanceError, match="UTF-8"):
        conformance.load(tmp_path)


def test_a_path_with_a_nul_is_refused_before_it_is_used(tmp_path):
    """Copilot on #17: a JSON-escaped NUL reached path resolution as a raw ValueError."""
    root = _one_case_folder(tmp_path)
    manifest = _manifest(root)
    bad = "points/x\u0000.f32"
    manifest["point_sets"]["p3"]["axes"][0] = bad
    manifest["files"][bad] = manifest["files"]["points/x.f32"]
    _rewrite(root, manifest)
    with pytest.raises(conformance.ConformanceError, match="inside the folder"):
        conformance.load(root)


@pytest.mark.parametrize("value", [[], 1, "yes", None])
def test_a_shape_rules_finite_must_be_true_or_false(tmp_path, value):
    """Copilot on #17: `"finite": []` loaded and silently switched the finiteness check off."""
    root = _one_case_folder(tmp_path)
    manifest = _manifest(root)
    manifest["cases"][0]["compare"] = {"kind": "shape", "finite": value}
    _rewrite(root, manifest)
    with pytest.raises(conformance.ConformanceError, match="finite"):
        conformance.load(root)


def write_tolerance(root: Path, rules: list, /, **top) -> Path:
    """A tolerance file in ``root``; ``top`` replaces its top-level keys, ``rules`` among them."""
    data = {
        "format": conformance.TOLERANCE_FORMAT,
        "rendering": "test",
        "range": {"frequency": [0.01], "noise_coordinate_max": 20.0},
        "rules": rules,
    }
    data.update(top)
    path = root / "tolerance.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


CONTINUOUS = {"feature": "t/f", "kind": "continuous", "bound": {"scale": 1e-3, "coordinate_scaled": True}}


def test_a_continuous_rule_judges_its_features_cases_and_names_itself(tmp_path):
    ref = np.zeros(4, np.float32)
    root = make_vectors(tmp_path, [a_case("hog/t/f/p3", "h/f.f32")], {"h/f.f32": ref})
    v = conformance.load(root)
    tol = conformance.Tolerance.load(write_tolerance(root, [CONTINUOUS]), v)
    ok = conformance.check(_values(np.array([5e-4, 9e-3, 2e-3, 1.5e-2], np.float32)), v, tolerance=tol)
    assert ok.ok and ok.results[0].rule == "continuous", ok.table()
    assert "| continuous |" in ok.table()
    bad = conformance.check(_values(np.array([2e-3, 0, 0, 0], np.float32)), v, tolerance=tol)
    assert not bad.ok


def test_a_continuous_rule_with_within_holds_a_fraction_to_its_tight_bound(tmp_path):
    """
    Two tiers (the fresh-sample bounds): every point within the outer bound, and ``fraction`` of them within the tight
    one. One point of four is past the tight bound: a fraction of 0.75 holds it, 0.8 fails, and an outer bound below
    that point fails whatever the fraction.
    """
    root = make_vectors(tmp_path, [a_case("hog/t/f/p3", "h/f.f32")], {"h/f.f32": np.zeros(4, np.float32)})
    v = conformance.load(root)
    ours = _values(np.array([0.0, 5e-4, 0.0, 5e-3], np.float32))

    def rule(fraction, outer=1e-2):
        return {
            "feature": "t/f",
            "kind": "continuous",
            "bound": {"scale": outer, "coordinate_scaled": False},
            "within": {"scale": 1e-3, "coordinate_scaled": False, "fraction": fraction},
        }

    def judge(r):
        return conformance.check(ours, v, tolerance=conformance.Tolerance.load(write_tolerance(root, [r]), v))

    held = judge(rule(0.75))
    assert held.ok and held.results[0].rule == "continuous", held.table()
    above = judge(rule(0.8))
    assert (
        not above.ok
        and "1 of 4 points past the tight bound 0.001 (0.750000 within), below a fraction of 0.8"
        in above.results[0].detail
    )
    past = judge(rule(0.75, outer=4e-3))
    assert not past.ok and "1 of 4 points past the bound" in past.results[0].detail


def test_a_case_no_rule_covers_fails_with_no_tolerance_rule(tmp_path):
    """Acceptance 3: a feature with no rule cannot pass by default."""
    cases = [a_case("hog/t/f/p3", "h/f.f32"), a_case("hog/t/g/p3", "h/g.f32")]
    root = make_vectors(tmp_path, cases, {"h/f.f32": np.zeros(4, np.float32), "h/g.f32": np.zeros(4, np.float32)})
    v = conformance.load(root)
    report = conformance.check(
        _values(np.zeros(4, np.float32)),
        v,
        tolerance=conformance.Tolerance.load(write_tolerance(root, [CONTINUOUS]), v),
    )
    by_id = {r.id: r for r in report.results}
    assert by_id["hog/t/f/p3"].status == "pass"
    assert by_id["hog/t/g/p3"].status == "fail" and by_id["hog/t/g/p3"].detail == "no tolerance rule"


def test_a_discrete_rule_counts_flips_against_its_fraction(tmp_path):
    """Acceptance 3: one point of four flipped; a fraction of 0.75 holds it, one set above what was measured fails."""
    ref = np.array([0.1, 0.2, 0.3, 0.4], np.float32)
    flipped = ref + np.array([0.0, 0.0, 0.0, 1.0], np.float32)
    root = make_vectors(tmp_path, [a_case("hog/t/f/p3", "h/f.f32")], {"h/f.f32": ref})
    v = conformance.load(root)

    def rule(fraction):
        return {
            "feature": "t/f",
            "kind": "discrete",
            "bound": {"scale": 2.0, "coordinate_scaled": False},
            "within": {"scale": 1e-3, "coordinate_scaled": True, "fraction": fraction},
            "min_correlation": 0.5,
        }

    held = conformance.check(
        _values(flipped), v, tolerance=conformance.Tolerance.load(write_tolerance(root, [rule(0.75)]), v)
    )
    assert held.ok and held.results[0].rule == "discrete", held.table()
    above = conformance.check(
        _values(flipped), v, tolerance=conformance.Tolerance.load(write_tolerance(root, [rule(0.8)]), v)
    )
    assert not above.ok


def test_separate_noise_and_warp_rules_load_and_each_judges_its_output(tmp_path):
    cases = [a_case("hog/t/f/p3", "h/f.f32"), a_case("hog/t/f/p2/warp", "h/w.f32", point_set="p2", output="warp")]
    root = make_vectors(tmp_path, cases, {"h/f.f32": np.zeros(4, np.float32), "h/w.f32": np.zeros(8, np.float32)})
    v = conformance.load(root)
    rules = [
        dict(CONTINUOUS, output="noise"),
        {
            "feature": "t/f",
            "output": "warp",
            "kind": "continuous",
            "bound": {"scale": 1e-3, "coordinate_scaled": False},
        },
    ]
    tol = conformance.Tolerance.load(write_tolerance(root, rules), v)
    assert tol.rule_for(v.case("hog/t/f/p2/warp"))["bound"]["coordinate_scaled"] is False
    assert tol.rule_for(v.case("hog/t/f/p3"))["bound"]["coordinate_scaled"] is True


@pytest.mark.parametrize(
    "rules, top, says",
    [
        ([dict(CONTINUOUS, feature="t/nope")], {}, "names no hog feature"),
        ([CONTINUOUS, dict(CONTINUOUS, output="warp")], {}, "already has a rule"),
        ([CONTINUOUS, CONTINUOUS], {}, "already has a rule"),
        ([dict(CONTINUOUS, output="both")], {}, "output 'both'"),
        ([dict(CONTINUOUS, kind="loose")], {}, "kind 'loose'"),
        ([dict(CONTINUOUS, min_correlation=0.9)], {}, "a continuous rule takes no min_correlation"),
        ([dict(CONTINUOUS, kind="discrete")], {}, "a discrete rule needs"),
        ([dict(CONTINUOUS, bound={"scale": -1.0})], {}, "bound.scale"),
        (["t/f"], {}, "not an object"),
        ([CONTINUOUS], {"format": 1}, "tolerance format 1"),
        ([CONTINUOUS], {"rules": {}}, "a 'rules' list"),
    ],
)
def test_a_malformed_tolerance_fails_at_load_naming_the_part(tmp_path, rules, top, says):
    root = make_vectors(tmp_path, [a_case("hog/t/f/p3", "h/f.f32")], {"h/f.f32": np.zeros(4, np.float32)})
    v = conformance.load(root)
    with pytest.raises(conformance.ConformanceError, match=says):
        conformance.Tolerance.load(write_tolerance(root, rules, **top), v)


# -------------------------------------------------------------------------
# the slope-damped fractal's T5: one function says which cases a GPU run leaves out until stage 5
SLOPE_DAMPED = {"seed": 1, "frequency": 0.01, "noise_type": "PERLIN", "fractal_type": "SLOPE_DAMPED"}


@pytest.mark.parametrize("fractal_type", list(FractalType), ids=lambda t: t.name)
def test_gpu_deferred_is_true_for_the_slope_damped_fractal_alone(fractal_type):
    case = conformance.Case(
        id="hog/t/f/p3",
        set="hog",
        source={},
        params=NoiseParams(fractal_type=fractal_type),
        point_set="p3",
        output="noise",
        file="h/f.f32",
        compare={"kind": "points"},
        values=np.zeros(4, np.float32),
    )
    assert conformance.gpu_deferred(case) is (fractal_type == FractalType.SLOPE_DAMPED)


def _with_a_deferred_case(tmp_path):
    """A hog set of one feature the GPU runs, ``t/f``, and one slope-damped feature it defers, ``slope_damped/s``."""
    cases = [a_case("hog/t/f/p3", "h/f.f32"), a_case("hog/slope_damped/s/p3", "h/s.f32", params=SLOPE_DAMPED)]
    root = make_vectors(tmp_path, cases, {"h/f.f32": np.zeros(4, np.float32), "h/s.f32": np.zeros(4, np.float32)})
    return root, conformance.load(root, outputs=conformance.TOLERANCE_OUTPUTS)


def test_a_run_judged_by_a_tolerance_leaves_the_deferred_cases_out(tmp_path):
    """The wgpu run and the host runs: no rule is needed for a deferred case, and the report is complete without it."""
    root, v = _with_a_deferred_case(tmp_path)
    tol = conformance.Tolerance.load(write_tolerance(root, [CONTINUOUS]), v)
    report = conformance.check(_values(np.zeros(4, np.float32)), v, tolerance=tol)
    assert [r.id for r in report.results] == ["hog/t/f/p3"]
    assert report.ok and report.complete, report.table()
    # without a tolerance, a CPU run judges it by its own bound
    assert [r.id for r in conformance.check(_values(np.zeros(4, np.float32)), v).results] == [
        "hog/slope_damped/s/p3",
        "hog/t/f/p3",
    ]


def test_a_tolerance_rule_cannot_name_a_feature_the_gpu_defers(tmp_path):
    root, v = _with_a_deferred_case(tmp_path)
    with pytest.raises(conformance.ConformanceError, match="'slope_damped/s' names no hog feature the GPU runs"):
        conformance.Tolerance.load(write_tolerance(root, [CONTINUOUS, dict(CONTINUOUS, feature="slope_damped/s")]), v)


def test_a_tolerance_judges_the_hog_set_alone_and_takes_no_bound(tmp_path):
    root = make_vectors(tmp_path, [a_case("hog/t/f/p3", "h/f.f32")], {"h/f.f32": np.zeros(4, np.float32)})
    v = conformance.load(root)
    tol = conformance.Tolerance.load(write_tolerance(root, [CONTINUOUS]), v)
    zero = _values(np.zeros(4, np.float32))
    with pytest.raises(ValueError, match="hog set alone"):
        conformance.check(zero, v, reference="both", tolerance=tol)
    with pytest.raises(ValueError, match="hog set alone"):
        conformance.check(zero, v, bound=Bound(1.0), tolerance=tol)


def test_the_command_line_takes_a_tolerance(tmp_path):
    from hog_noise import NoiseParams, NumpySampler

    case = a_case("hog/t/f/p3", "h/f.f32")
    xs, ys, zs = (
        np.array(v, np.float32) for v in ([10.0, -1000.0, 0.0, 5.0], [0.0, 2.0, 300.0, -1.0], [-3.0, 4.0, 0.5, 2000.0])
    )
    ref = NumpySampler(NoiseParams.from_dict(case["params"])).sample_points(xs, ys, zs, np.empty(4, np.float32))
    root = make_vectors(tmp_path, [case], {"h/f.f32": ref})
    path = write_tolerance(root, [CONTINUOUS], rendering="numpy")
    run = subprocess.run(
        [sys.executable, "-m", "hog_noise.conformance", str(root), "--rendering", "numpy", "--tolerance", str(path)],
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0 and "| continuous |" in run.stdout, run.stderr
    bad = subprocess.run(
        [sys.executable, "-m", "hog_noise.conformance", str(root), "--tolerance", str(path), "--bound", "1"],
        capture_output=True,
        text=True,
    )
    assert bad.returncode == 2 and "hog set alone" in bad.stderr


def test_the_command_line_refuses_another_renderings_tolerance(tmp_path, capsys):
    """``--rendering numpy --tolerance tolerance/wgpu.json`` ran and passed, judging numpy by wgpu's rules."""
    root = make_vectors(tmp_path, [a_case("hog/t/f/p3", "h/f.f32")], {"h/f.f32": np.zeros(4, np.float32)})
    path = write_tolerance(root, [CONTINUOUS], rendering="wgpu")
    with pytest.raises(SystemExit) as exit_:
        conformance.main([str(root), "--rendering", "numpy", "--tolerance", str(path)])
    assert exit_.value.code == 2
    assert "is for the 'wgpu' rendering, not 'numpy'" in capsys.readouterr().err


@pytest.mark.parametrize("kind", ["missing", "not json", "a directory"])
def test_a_tolerance_file_that_cannot_be_read_is_a_conformance_error(tmp_path, kind):
    """The three ways the file is not there to read: none is an empty tolerance."""
    root = make_vectors(tmp_path / "v", [a_case("hog/t/f/p3", "h/f.f32")], {"h/f.f32": np.zeros(4, np.float32)})
    v = conformance.load(root)
    path = tmp_path / "tolerance.json"
    if kind == "not json":
        path.write_text('{"format": 1, "rules": [', encoding="utf-8")
    elif kind == "a directory":
        path.mkdir()
    with pytest.raises(conformance.ConformanceError, match="cannot be read as JSON"):
        conformance.Tolerance.load(path, v)
