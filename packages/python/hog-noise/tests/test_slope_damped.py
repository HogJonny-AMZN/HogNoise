"""
Tests for hog_noise: the derivatives' stage 2, the slope-damped fractal.
Package: packages/python/hog-noise/tests/test_slope_damped

Docs/superpowers/specs/2026-11-30-slope-damped-fractal.md. No original library has this fractal, so its value is
proven by its parts: at ``k = 0`` it is FBm bit for bit (acceptance 1), and at any ``k`` it is a float64 composition
of the per-octave value and gradient twins, made apart from the kernel (acceptance 2, `prove_slope_damped`).
"""

import numpy as np
import pytest

from hog_noise import (
    HAVE_NUMBA,
    DomainWarpType,
    FractalType,
    NoiseParams,
    NoiseType,
    PerturbType,
    Rotation3D,
    gpu,
    make_sampler,
    parse_fractal_type,
    samplers,
    vectorized,
)
from hog_noise.samplers import grid_points

_NEEDS_NUMBA = pytest.mark.skipif(not HAVE_NUMBA, reason="numba not installed; this is the compiled rung's test")

#: The rungs that have the type.
RUNGS = ["numpy", pytest.param("numba", marks=_NEEDS_NUMBA)]

#: The vectors' scatter points (`gen_noise_vectors.coordinates`): RandomState(7), x and z within 4,096, y within 256.
_RNG = np.random.RandomState(7)
_XS = _RNG.uniform(-4096, 4096, 4096).astype(np.float32)
_YS = _RNG.uniform(-256, 256, 4096).astype(np.float32)
_ZS = _RNG.uniform(-4096, 4096, 4096).astype(np.float32)
VECTOR_POINTS = {2: (_XS, _ZS), 3: (_XS, _YS, _ZS)}

#: A second sample far from them (P-32): its own generator, coordinates up to 60,000 on every axis.
_FAR = np.random.RandomState(2026)
_FAR_AXES = tuple(_FAR.uniform(-60000, 60000, 8192).astype(np.float32) for _ in range(3))
FAR_POINTS = {2: (_FAR_AXES[0], _FAR_AXES[2]), 3: _FAR_AXES}

SMOOTH = (
    NoiseType.OPEN_SIMPLEX2,
    NoiseType.OPEN_SIMPLEX2S,
    NoiseType.PERLIN,
    NoiseType.VALUE,
    NoiseType.VALUE_CUBIC,
    NoiseType.SIMPLEX_CLASSIC,
)


def _params(nt: NoiseType, **changes) -> NoiseParams:
    return NoiseParams(
        seed=12345, frequency=0.01, noise_type=nt, fractal_type=FractalType.SLOPE_DAMPED, octaves=4, **changes
    )


def _configs():
    """The spec's 24: six smooth noises at k = 1, k = 0.5 and 2, weighted strength 0.5, the two 3D rotations."""
    for dims in (2, 3):
        for nt in SMOOTH:
            yield pytest.param(dims, _params(nt), id=f"{dims}d-{nt.name}")
        for k in (0.5, 2.0):
            yield pytest.param(
                dims, _params(NoiseType.OPEN_SIMPLEX2, slope_damping=k), id=f"{dims}d-OPEN_SIMPLEX2-k{k}"
            )
        for nt in (NoiseType.OPEN_SIMPLEX2, NoiseType.PERLIN):
            yield pytest.param(dims, _params(nt, weighted_strength=0.5), id=f"{dims}d-{nt.name}-weighted")
    for rot in (Rotation3D.IMPROVE_XY_PLANES, Rotation3D.IMPROVE_XZ_PLANES):
        for nt in (NoiseType.PERLIN, NoiseType.OPEN_SIMPLEX2S):
            yield pytest.param(3, _params(nt, rotation_3d=rot), id=f"3d-{nt.name}-{rot.name}")


CONFIGS = list(_configs())

#: Acceptance 1's second sample: other seeds, frequencies, lacunarities and octaves than the vectors'.
FAR_VARIANTS = [
    pytest.param({"seed": 777, "frequency": 0.003, "lacunarity": 1.7, "octaves": 5}, id="seed777-f0.003-lac1.7"),
    pytest.param({"seed": 777, "frequency": 0.02, "lacunarity": 2.3, "octaves": 5}, id="seed777-f0.02-lac2.3"),
]


def sample(params: NoiseParams, axes, rung: str = "numpy") -> np.ndarray:
    sampler = make_sampler(params, backend=rung)[0]
    out = np.empty(len(axes[0]), np.float32)
    if len(axes) == 2:
        return sampler.sample_points_2d(*axes, out)
    return sampler.sample_points(*axes, out)


def test_the_spec_names_24_configurations():
    """6 noises x 2 dims, two more k x 2 dims, weighted on 2 noises x 2 dims, 2 rotations x 2 noises in 3D."""
    assert len(CONFIGS) == 12 + 4 + 4 + 4


# -------------------------------------------------------------------------
# acceptance 1: k = 0 is FBm, bit for bit
@pytest.mark.parametrize("rung", RUNGS)
@pytest.mark.parametrize(("dims", "params"), CONFIGS)
def test_k_0_is_fbm_bit_for_bit_on_the_vectors_points(rung, dims, params):
    axes = VECTOR_POINTS[dims]
    damped = sample(params.replace(slope_damping=0.0), axes, rung)
    fbm = sample(params.replace(fractal_type=FractalType.FBM), axes, rung)
    assert np.array_equal(damped, fbm)


@pytest.mark.parametrize("rung", RUNGS)
@pytest.mark.parametrize("variant", FAR_VARIANTS)
@pytest.mark.parametrize(("dims", "params"), CONFIGS)
def test_k_0_is_fbm_bit_for_bit_on_a_second_sample_far_from_them(rung, dims, params, variant):
    axes = FAR_POINTS[dims]
    damped = sample(params.replace(slope_damping=0.0, **variant), axes, rung)
    fbm = sample(params.replace(fractal_type=FractalType.FBM, **variant), axes, rung)
    assert np.array_equal(damped, fbm)


# -------------------------------------------------------------------------
# acceptance 2: the value is the composition's
@pytest.mark.parametrize("rung", RUNGS)
@pytest.mark.parametrize(("dims", "params"), CONFIGS)
def test_the_value_is_the_composition_s_within_its_bound(rung, dims, params):
    axes = VECTOR_POINTS[dims]
    assert vectorized.prove_slope_damped(params, axes, sample(params, axes, rung)) <= vectorized.SLOPE_DAMPED_BOUND


@pytest.mark.parametrize("rung", RUNGS)
@pytest.mark.parametrize("variant", FAR_VARIANTS)
@pytest.mark.parametrize(("dims", "params"), CONFIGS)
def test_the_value_is_the_composition_s_on_a_second_sample_far_from_them(rung, dims, params, variant):
    axes = FAR_POINTS[dims]
    params = params.replace(**variant)
    assert vectorized.prove_slope_damped(params, axes, sample(params, axes, rung)) <= vectorized.SLOPE_DAMPED_BOUND


@pytest.mark.parametrize("rung", RUNGS)
@pytest.mark.parametrize(("dims", "params"), CONFIGS)
def test_the_damping_is_live(rung, dims, params):
    """k = 1 and k = 0 differ, so a test that passes is not passing on FBm."""
    axes = VECTOR_POINTS[dims]
    damped = sample(params.replace(slope_damping=1.0), axes, rung)
    assert not np.array_equal(damped, sample(params.replace(slope_damping=0.0), axes, rung))


# -------------------------------------------------------------------------
# acceptance 4: the numba rung equals the numpy base, bit for bit (fastmath off, the same float64 expressions)
@_NEEDS_NUMBA
@pytest.mark.parametrize(("dims", "params"), CONFIGS)
def test_numba_equals_numpy_bit_for_bit_on_the_vectors_points(dims, params):
    axes = VECTOR_POINTS[dims]
    assert np.array_equal(sample(params, axes, "numba"), sample(params, axes, "numpy"))


@_NEEDS_NUMBA
@pytest.mark.parametrize("variant", FAR_VARIANTS)
@pytest.mark.parametrize(("dims", "params"), CONFIGS)
def test_numba_equals_numpy_bit_for_bit_on_a_second_sample_far_from_them(dims, params, variant):
    axes = FAR_POINTS[dims]
    params = params.replace(**variant)
    assert np.array_equal(sample(params, axes, "numba"), sample(params, axes, "numpy"))


# -------------------------------------------------------------------------
# acceptance 4, the binding: no original library has this fractal, so the binding hands it to the numpy base
_NEEDS_BINDING = pytest.mark.skipif(
    not samplers._have_fastnoiselite(), reason="pyfastnoiselite not installed; the binding rung is optional"
)
#: The rungs the grid and single-point tests run on: the binding's grid and `sample` go through the same hand-off.
GRID_RUNGS = [*RUNGS, pytest.param("fastnoiselite", marks=_NEEDS_BINDING)]


@_NEEDS_BINDING
@pytest.mark.parametrize(("dims", "params"), CONFIGS)
def test_the_binding_returns_the_numpy_base_s_values(dims, params):
    axes = VECTOR_POINTS[dims]
    assert np.array_equal(sample(params, axes, "fastnoiselite"), sample(params, axes, "numpy"))


#: The grid's and the single point's configurations: 3D, where both reach `scalar.fractal3`, one per transform kind.
GRID_CONFIGS = [
    pytest.param(_params(NoiseType.OPEN_SIMPLEX2), id="OPEN_SIMPLEX2"),
    pytest.param(_params(NoiseType.PERLIN, rotation_3d=Rotation3D.IMPROVE_XZ_PLANES), id="PERLIN-IMPROVE_XZ_PLANES"),
]


@pytest.mark.parametrize("rung", GRID_RUNGS)
@pytest.mark.parametrize("params", GRID_CONFIGS)
def test_sample_grid_equals_the_points_it_stands_for(rung, params):
    """`sample_grid`'s contract (test_kernels): exact against `sample_points` over the same float32 coordinates."""
    start, shape, scales = (-64, 3, -64), (40, 2, 48), (1.0, 0.5, 2.0)
    sampler = make_sampler(params, backend=rung)[0]
    grid = sampler.sample_grid(start, shape, scales)
    xs, ys, zs = grid_points(start, shape, scales)
    assert np.array_equal(grid.ravel(), sampler.sample_points(xs, ys, zs, np.empty(len(xs), np.float32)))
    assert np.array_equal(grid, make_sampler(params, backend="numpy")[0].sample_grid(start, shape, scales))


@pytest.mark.parametrize("rung", RUNGS)
@pytest.mark.parametrize("params", GRID_CONFIGS)
def test_the_single_point_sample_rounds_to_the_numpy_base(rung, params):
    """
    The scalar entry, `sample_one_3d` on both rungs (compiled when numba is installed), at points float32 holds
    exactly: its float64, rounded to float32 as the batch drivers store it, is the numpy base's value.
    """
    xs, ys, zs = (np.array(v, np.float32) for v in ((12.5, -300.25, 4000.0), (-3.25, 0.0, 77.5), (7.0, -2048.0, 0.5)))
    base = sample(params, (xs, ys, zs), "numpy")
    sampler = make_sampler(params, backend=rung)[0]
    single = np.array([sampler.sample(float(x), float(y), float(z)) for x, y, z in zip(xs, ys, zs, strict=True)])
    assert np.array_equal(single.astype(np.float32), base)


@pytest.mark.parametrize(
    "broken",
    [
        pytest.param(lambda v: v * (1.0 + 1e-6), id="one part in a million"),
        pytest.param(lambda v: np.where(np.arange(len(v)) == 7, np.nan, v), id="one point NaN"),
        pytest.param(lambda v: np.where(np.arange(len(v)) == 7, np.inf, v), id="one point infinite"),
    ],
)
def test_the_proof_fails_values_that_are_slightly_wrong(broken):
    params = _params(NoiseType.PERLIN)
    values = sample(params, VECTOR_POINTS[3])
    assert vectorized.prove_slope_damped(params, VECTOR_POINTS[3], broken(values.astype(np.float64))) > (
        vectorized.SLOPE_DAMPED_BOUND
    )


def test_the_proof_refuses_another_fractal_and_values_of_the_wrong_shape():
    axes = VECTOR_POINTS[3]
    with pytest.raises(ValueError, match="expected the slope-damped one"):
        vectorized.prove_slope_damped(_params(NoiseType.PERLIN).replace(fractal_type=FractalType.FBM), axes, _XS)
    with pytest.raises(ValueError, match=r"values \(4095,\), expected \(4096,\)"):
        vectorized.prove_slope_damped(_params(NoiseType.PERLIN), axes, _XS[:-1])


# -------------------------------------------------------------------------
# acceptance 5, construction and the gradient call: each refusal names its feature and stage
@pytest.mark.parametrize(
    ("changes", "error", "says"),
    [
        pytest.param({"noise_type": NoiseType.WHITE_NOISE}, ValueError, "white noise.*never", id="white noise"),
        pytest.param(
            {"domain_warp": DomainWarpType.OPEN_SIMPLEX2}, NotImplementedError, "domain warp.*stage 3", id="warp"
        ),
        pytest.param({"perturb": PerturbType.GRADIENT}, NotImplementedError, "perturb.*stage 3", id="perturb"),
        pytest.param({"noise_type": NoiseType.CELLULAR}, NotImplementedError, "cellular.*stage 4", id="cellular"),
    ],
)
def test_construction_refuses_what_has_no_gradient_naming_the_feature_and_stage(changes, error, says):
    with pytest.raises(error, match=f"slope-damped fractal.*{says}"):
        NoiseParams(fractal_type=FractalType.SLOPE_DAMPED, **changes)


@pytest.mark.parametrize("k", [-1.0, -1e-3, float("nan"), float("inf"), float("-inf")])
@pytest.mark.parametrize("fractal", [FractalType.SLOPE_DAMPED, FractalType.FBM])
def test_a_negative_or_non_finite_strength_is_refused_naming_the_field(k, fractal):
    """The build's review: k = -1 gave values to -1269 and NaN gave every value NaN; refused under any fractal."""
    with pytest.raises(ValueError, match=r"slope_damping must be finite and at least 0; got"):
        NoiseParams(fractal_type=fractal, slope_damping=k)


@pytest.mark.parametrize("k", [0.0, 1e-9, 1.0, 1e6])
def test_a_finite_strength_of_zero_or_more_is_kept(k):
    assert NoiseParams(fractal_type=FractalType.SLOPE_DAMPED, slope_damping=k).slope_damping == k


def test_construction_refuses_in_the_gradient_call_s_order():
    """White noise before the warp, the warp before the perturb, as `gradient_refusal` orders them."""
    with pytest.raises(ValueError, match="white noise"):
        NoiseParams(
            fractal_type=FractalType.SLOPE_DAMPED,
            noise_type=NoiseType.WHITE_NOISE,
            domain_warp=DomainWarpType.OPEN_SIMPLEX2,
        )
    with pytest.raises(NotImplementedError, match="domain warp"):
        NoiseParams(
            fractal_type=FractalType.SLOPE_DAMPED,
            noise_type=NoiseType.CELLULAR,
            domain_warp=DomainWarpType.OPEN_SIMPLEX2,
            perturb=PerturbType.GRADIENT,
        )


def test_the_gradient_call_refuses_this_fractal_naming_second_derivatives():
    reason = vectorized.gradient_refusal_for(_params(NoiseType.PERLIN))
    assert reason is not None and "second derivatives" in reason and "slope-damped" in reason


# -------------------------------------------------------------------------
# acceptance 5, the GPU and T4: the wgpu rung and pack_params refuse the type, naming it and stage 5, with no device
def test_the_wgpu_rung_refuses_this_fractal_before_any_device(monkeypatch):
    """The refusal comes before the device: `_Gpu.get` would fail the test, so it holds with or without wgpu."""

    def no_device(cls):
        pytest.fail("GpuSampler reached for the device before refusing the slope-damped fractal")

    monkeypatch.setattr(gpu._Gpu, "get", classmethod(no_device))
    with pytest.raises(NotImplementedError, match="slope-damped fractal.*stage 5.*numba and numpy rungs have it"):
        gpu.GpuSampler(_params(NoiseType.PERLIN))


def test_pack_params_refuses_this_fractal_and_packs_every_other():
    """T4: the documented way a shader host fills the uniform refuses type 8, which the shader would run as PingPong."""
    params = _params(NoiseType.PERLIN)
    with pytest.raises(NotImplementedError, match="slope-damped fractal.*stage 5.*numba and numpy rungs have it"):
        gpu.pack_params(params)
    assert len(gpu.pack_params(params.replace(fractal_type=FractalType.FBM))) == 112


@pytest.mark.parametrize("name", ["slope_damped", "SlopeDamped", "SLOPE_DAMPED"])
def test_the_type_parses_by_its_names(name):
    assert parse_fractal_type(name) == FractalType.SLOPE_DAMPED == 8
