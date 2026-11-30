"""
Tests for hog_noise: the derivatives' stage 1, the gradient of the smooth noises on the CPU.
Package: packages/python/hog-noise/tests/test_gradients

Docs/superpowers/specs/2026-11-28-derivatives-stage-1.md. No original library has derivatives, so a gradient is proven
by its own value: against a Richardson-extrapolated central difference of the float64 reference (`prove_gradient`).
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
    samplers,
    scalar,
    vectorized,
)

N = 512
_RNG = np.random.RandomState(20261128)
AXES = tuple(_RNG.uniform(-4096, 4096, N).astype(np.float32) for _ in range(3))

SMOOTH = (
    NoiseType.OPEN_SIMPLEX2,
    NoiseType.OPEN_SIMPLEX2S,
    NoiseType.PERLIN,
    NoiseType.VALUE,
    NoiseType.VALUE_CUBIC,
    NoiseType.SIMPLEX_CLASSIC,
)
FRACTALS = (FractalType.NONE, FractalType.FBM, FractalType.BILLOW, FractalType.RIDGED)


def _configs():
    """The spec's gradient cases: each smooth noise and fractal, weighted strength on two, the rotations on two."""
    for dims in (2, 3):
        for nt in SMOOTH:
            for ft in FRACTALS:
                yield pytest.param(
                    dims, NoiseParams(noise_type=nt, fractal_type=ft, octaves=4), id=f"{dims}d-{nt.name}-{ft.name}"
                )
            if nt in (NoiseType.OPEN_SIMPLEX2, NoiseType.PERLIN):
                for ft in FRACTALS[1:]:
                    p = NoiseParams(noise_type=nt, fractal_type=ft, octaves=4, weighted_strength=0.5)
                    yield pytest.param(dims, p, id=f"{dims}d-{nt.name}-{ft.name}-weighted")
    for rot in (Rotation3D.IMPROVE_XY_PLANES, Rotation3D.IMPROVE_XZ_PLANES):
        for nt in (NoiseType.PERLIN, NoiseType.OPEN_SIMPLEX2S):
            p = NoiseParams(noise_type=nt, fractal_type=FractalType.FBM, octaves=4, rotation_3d=rot)
            yield pytest.param(3, p, id=f"3d-{nt.name}-FBM-{rot.name}")


CONFIGS = list(_configs())


def driver_args(params: NoiseParams, dims: int, value: bool = False) -> list:
    """The drivers' scalars, frequency as float32; 2D takes no transforms; only value drivers take slope_damping."""
    k = params.kernel_args()
    args = [k[0], np.float32(k[1]), *k[2:27]]  # the gradient drivers take no slope_damping
    if dims == 2:
        del args[13]  # transform_3d
        del args[16]  # warp_transform_3d, after the first delete
    return [*args, k[27]] if value else args


def numpy_with_gradient(params: NoiseParams, dims: int):
    values = np.empty(N, np.float32)
    gradient = np.empty((N, dims), np.float32)
    driver = vectorized.sample_2d_with_gradient if dims == 2 else vectorized.sample_3d_with_gradient
    driver(*AXES[:dims], values, gradient, *driver_args(params, dims))
    return values, gradient


def numpy_values(params: NoiseParams, dims: int):
    values = np.empty(N, np.float32)
    driver = vectorized.sample_2d if dims == 2 else vectorized.sample_3d
    driver(*AXES[:dims], values, *driver_args(params, dims, value=True))
    return values


def test_the_spec_names_64_gradient_configurations():
    """6 noises x 4 fractals x 2 dims, weighted strength on 2 noises x 3 fractals x 2 dims, 2 rotations x 2 noises."""
    assert len(CONFIGS) == 48 + 12 + 4


@pytest.mark.parametrize(("dims", "params"), CONFIGS)
def test_the_numpy_gradient_call_returns_sample_points_values_bit_for_bit(dims, params):
    values, _gradient = numpy_with_gradient(params, dims)
    assert np.array_equal(values, numpy_values(params, dims))


@pytest.mark.parametrize(("dims", "params"), CONFIGS)
def test_the_numpy_gradient_matches_the_float64_reference_s_difference(dims, params):
    _values, gradient = numpy_with_gradient(params, dims)
    worst, not_judged = vectorized.prove_gradient(params, AXES[:dims], gradient)
    assert worst <= vectorized.PROOF_BOUND
    assert not_judged <= vectorized.PROOF_MAX_NOT_JUDGED * N


@pytest.mark.parametrize(
    "broken",
    [
        pytest.param(lambda g: g * 1.001, id="a gradient 0.1 percent long"),
        pytest.param(lambda g: g[:, ::-1].copy(), id="two axes swapped"),
        pytest.param(lambda g: g * np.array([1.0, 0.0, 1.0])[: g.shape[1]], id="one axis dropped"),
        pytest.param(lambda g: np.full_like(g, np.nan), id="every point NaN"),
        pytest.param(lambda g: np.where(np.arange(len(g))[:, None] % 2 == 0, np.nan, g), id="every other point NaN"),
        pytest.param(lambda g: np.where(np.arange(len(g))[:, None] == 7, np.inf, g), id="one point infinite"),
    ],
)
def test_the_proof_fails_a_gradient_that_is_slightly_wrong(broken):
    """The instrument, proven: the proof gives the other answer for a gradient that is not the value's, NaN included."""
    params = NoiseParams(noise_type=NoiseType.PERLIN, fractal_type=FractalType.FBM, octaves=4)
    _values, gradient = numpy_with_gradient(params, 3)
    worst, _not_judged = vectorized.prove_gradient(params, AXES, broken(gradient))
    assert worst > vectorized.PROOF_BOUND


@pytest.mark.parametrize("shape", [(N - 1, 3), (N, 2), (N,)], ids=str)
def test_the_proof_refuses_a_gradient_of_the_wrong_shape(shape):
    params = NoiseParams(noise_type=NoiseType.PERLIN, fractal_type=FractalType.FBM, octaves=4)
    with pytest.raises(ValueError, match=r"prove_gradient: gradient .* expected \(512, 3\)"):
        vectorized.prove_gradient(params, AXES, np.zeros(shape, np.float32))


def test_the_float64_reference_computes_the_same_noise_as_the_float32_rung():
    """It differs from the rung only by the float32 coordinate's rounding: close, not equal."""
    params = NoiseParams(noise_type=NoiseType.OPEN_SIMPLEX2, fractal_type=FractalType.FBM, octaves=4)
    reference = vectorized.sample_points_float64(params, *AXES)
    assert np.abs(reference - numpy_values(params, 3)).max() < 1e-4


@pytest.mark.parametrize(
    ("params", "says"),
    [
        (NoiseParams(noise_type=NoiseType.WHITE_NOISE), "never"),
        (NoiseParams(noise_type=NoiseType.CELLULAR), "stage 4"),
        (NoiseParams(domain_warp=DomainWarpType.OPEN_SIMPLEX2), "stage 3"),
        (NoiseParams(perturb=PerturbType.GRADIENT), "stage 3"),
        (NoiseParams(fractal_type=FractalType.PING_PONG), "not yet planned"),
        (NoiseParams(fractal_type=FractalType.RIGID_MULTI), "not yet planned"),
        (
            NoiseParams(fractal_type=FractalType.DOMAIN_WARP_PROGRESSIVE, domain_warp=DomainWarpType.OPEN_SIMPLEX2),
            "stage 3",
        ),
    ],
)
def test_a_configuration_without_a_gradient_is_refused_naming_why(params, says):
    reason = vectorized.gradient_refusal_for(params)
    assert reason is not None and says in reason
    with pytest.raises(NotImplementedError, match=says):
        numpy_with_gradient(params, 3)
    with pytest.raises(NotImplementedError, match=says):
        vectorized.sample_points_float64(params, *AXES)


def test_every_smooth_noise_and_stage_1_fractal_has_a_gradient():
    for nt in SMOOTH:
        for ft in FRACTALS:
            assert vectorized.gradient_refusal(int(nt), int(ft), 0, 0) is None


def numba_with_gradient(params: NoiseParams, dims: int):
    values = np.empty(N, np.float32)
    gradient = np.empty((N, dims), np.float32)
    driver = scalar.sample_2d_with_gradient if dims == 2 else scalar.sample_3d_with_gradient
    driver(*AXES[:dims], values, gradient, *driver_args(params, dims))
    return values, gradient


@pytest.mark.skipif(not HAVE_NUMBA, reason="numba not installed; the tight test needs both rungs")
@pytest.mark.parametrize(("dims", "params"), CONFIGS)
def test_the_numba_and_numpy_gradients_agree_bit_for_bit(dims, params):
    numba_values, numba_gradient = numba_with_gradient(params, dims)
    numpy_values_, numpy_gradient = numpy_with_gradient(params, dims)
    assert np.array_equal(numba_values, numpy_values_)
    assert np.array_equal(numba_gradient, numpy_gradient)


@pytest.mark.skipif(not HAVE_NUMBA, reason="numba not installed")
@pytest.mark.parametrize(("dims", "params"), CONFIGS)
def test_the_numba_gradient_call_returns_sample_points_values_bit_for_bit(dims, params):
    values, _gradient = numba_with_gradient(params, dims)
    expected = np.empty(N, np.float32)
    driver = scalar.sample_2d if dims == 2 else scalar.sample_3d
    driver(*AXES[:dims], expected, *driver_args(params, dims, value=True))
    assert np.array_equal(values, expected)


# -------------------------------------------------------------------------
# the call, on each sampler
_RUNGS = ["numpy"] + (["numba"] if HAVE_NUMBA else []) + (["fastnoiselite"] if samplers._have_fastnoiselite() else [])


def _call(sampler, dims: int):
    values = np.empty(N, np.float32)
    gradient = np.empty((N, dims), np.float32)
    if dims == 2:
        sampler.sample_points_with_gradient_2d(*AXES[:2], values, gradient)
    else:
        sampler.sample_points_with_gradient(*AXES, values, gradient)
    return values, gradient


def _own_values(sampler, dims: int):
    values = np.empty(N, np.float32)
    if dims == 2:
        sampler.sample_points_2d(*AXES[:2], values)
    else:
        sampler.sample_points(*AXES, values)
    return values


@pytest.mark.parametrize("rung", _RUNGS)
@pytest.mark.parametrize("dims", [2, 3])
@pytest.mark.parametrize("fractal", [FractalType.FBM, FractalType.BILLOW], ids=["fbm", "billow"])
def test_each_rung_s_gradient_call_gives_its_own_values_and_the_numpy_gradient(rung, dims, fractal):
    """The binding has no derivatives: its values are its own, its gradient the numpy rung's (logged once)."""
    params = NoiseParams(noise_type=NoiseType.PERLIN, fractal_type=fractal, octaves=3)
    sampler = make_sampler(params, backend=rung)[0]
    values, gradient = _call(sampler, dims)
    assert np.array_equal(values, _own_values(sampler, dims))
    assert np.array_equal(gradient, numpy_with_gradient(params, dims)[1])


def test_the_default_sampler_has_the_gradient_call():
    values, gradient = _call(make_sampler(NoiseParams(fractal_type=FractalType.FBM))[0], 3)
    assert np.isfinite(gradient).all() and np.abs(gradient).max() > 0.0


@pytest.mark.parametrize("rung", _RUNGS)
def test_a_sampler_refuses_a_configuration_without_a_gradient_before_any_work(rung):
    sampler = make_sampler(NoiseParams(noise_type=NoiseType.CELLULAR), backend=rung)[0]
    values = np.full(N, 7.0, np.float32)
    gradient = np.full((N, 3), 7.0, np.float32)
    with pytest.raises(NotImplementedError, match=f"{rung}: no gradient for this configuration: .*stage 4"):
        sampler.sample_points_with_gradient(*AXES, values, gradient)
    with pytest.raises(NotImplementedError, match="stage 4"):
        sampler.sample_points_with_gradient_2d(*AXES[:2], values, gradient[:, :2].copy())
    assert (values == 7.0).all() and (gradient == 7.0).all()


@pytest.mark.parametrize(
    ("call", "says"),
    [
        pytest.param(
            lambda s, v, g3, g2: s.sample_points_with_gradient(*AXES, v, g2),
            r"\(512, 3\)",
            id="2-column gradient to the 3D call",
        ),
        pytest.param(
            lambda s, v, g3, g2: s.sample_points_with_gradient_2d(*AXES[:2], v, g3),
            r"\(512, 2\)",
            id="3-column gradient to the 2D call",
        ),
        pytest.param(
            lambda s, v, g3, g2: s.sample_points_with_gradient(AXES[0], AXES[1], AXES[2][:-1], v, g3),
            "511",
            id="a short axis",
        ),
        pytest.param(
            lambda s, v, g3, g2: s.sample_points_with_gradient(*AXES, v.astype(np.float64), g3),
            "float64",
            id="a float64 out",
        ),
        pytest.param(
            lambda s, v, g3, g2: s.sample_points_with_gradient(*AXES, v, g3.astype(np.float64)),
            "float64",
            id="a float64 gradient",
        ),
    ],
)
def test_a_gradient_call_with_mismatched_arrays_is_refused_naming_the_shapes(call, says):
    # Zeros, not np.empty: two cases cast an array, and uninitialised bits can be a signalling NaN that warns.
    sampler = make_sampler(NoiseParams(), backend="numpy")[0]
    values = np.zeros(N, np.float32)
    with pytest.raises(ValueError, match=says):
        call(sampler, values, np.zeros((N, 3), np.float32), np.zeros((N, 2), np.float32))


@pytest.mark.parametrize("which", ["out", "out_gradient"])
def test_a_read_only_array_is_refused_the_same_on_every_rung(which):
    """numba raised a TypingError for a read-only out_gradient where numpy said what was wrong (the build's review)."""
    for rung in _RUNGS:
        sampler = make_sampler(NoiseParams(fractal_type=FractalType.FBM), backend=rung)[0]
        values = np.empty(N, np.float32)
        gradient = np.empty((N, 3), np.float32)
        (values if which == "out" else gradient).flags.writeable = False
        with pytest.raises(ValueError, match=f"{which} is read-only"):
            sampler.sample_points_with_gradient(*AXES, values, gradient)


@pytest.mark.skipif(not HAVE_NUMBA, reason="numba not installed; the tight test needs both rungs")
@pytest.mark.parametrize("rotation", [Rotation3D.IMPROVE_XY_PLANES, Rotation3D.IMPROVE_XZ_PLANES], ids=str)
def test_the_rungs_agree_bit_for_bit_under_the_rotations_off_the_vectors_points(rotation):
    """
    The build's review found numpy's rotation adding (x + s2) - z where FastNoiseLite, numba and the WGSL add
    x + (s2 - z): 17 and 27 values in 400,000 differed here, and none on the vectors' own points.
    """
    rng = np.random.RandomState(31)
    axes = tuple(rng.uniform(-60000, 60000, 20000).astype(np.float32) for _ in range(3))
    params = NoiseParams(
        seed=99,
        frequency=0.0031,
        noise_type=NoiseType.PERLIN,
        fractal_type=FractalType.FBM,
        octaves=6,
        lacunarity=3.1,
        rotation_3d=rotation,
    )
    results = []
    for rung in ("numpy", "numba"):
        sampler = make_sampler(params, backend=rung)[0]
        values = np.empty(len(axes[0]), np.float32)
        gradient = np.empty((len(axes[0]), 3), np.float32)
        sampler.sample_points_with_gradient(*axes, values, gradient)
        plain = sampler.sample_points(*axes, np.empty(len(axes[0]), np.float32))
        results.append((values, gradient, plain))
    (v0, g0, p0), (v1, g1, p1) = results
    assert np.array_equal(p0, p1) and np.array_equal(v0, v1) and np.array_equal(g0, g1)


@pytest.mark.parametrize("method", ["sample_points_with_gradient", "sample_points_with_gradient_2d"])
def test_the_wgpu_rung_refuses_both_gradient_calls_naming_stage_5(method):
    with pytest.raises(NotImplementedError, match="stage 5"):
        getattr(gpu.GpuSampler, method)(None, *([None] * (5 if method.endswith("gradient") else 4)))
