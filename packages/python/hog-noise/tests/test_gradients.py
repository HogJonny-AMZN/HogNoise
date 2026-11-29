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


def driver_args(params: NoiseParams, dims: int) -> list:
    """The drivers' scalars, frequency as float32; the 2D drivers take no transforms."""
    k = params.kernel_args()
    args = [k[0], np.float32(k[1]), *k[2:]]
    if dims == 2:
        del args[13]  # transform_3d
        del args[16]  # warp_transform_3d, after the first delete
    return args


def numpy_with_gradient(params: NoiseParams, dims: int):
    values = np.empty(N, np.float32)
    gradient = np.empty((N, dims), np.float32)
    driver = vectorized.sample_2d_with_gradient if dims == 2 else vectorized.sample_3d_with_gradient
    driver(*AXES[:dims], values, gradient, *driver_args(params, dims))
    return values, gradient


def numpy_values(params: NoiseParams, dims: int):
    values = np.empty(N, np.float32)
    driver = vectorized.sample_2d if dims == 2 else vectorized.sample_3d
    driver(*AXES[:dims], values, *driver_args(params, dims))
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
    ],
)
def test_the_proof_fails_a_gradient_that_is_slightly_wrong(broken):
    """The instrument, proven: the proof gives the other answer for a gradient that is not the value's."""
    params = NoiseParams(noise_type=NoiseType.PERLIN, fractal_type=FractalType.FBM, octaves=4)
    _values, gradient = numpy_with_gradient(params, 3)
    worst, _not_judged = vectorized.prove_gradient(params, AXES, broken(gradient))
    assert worst > vectorized.PROOF_BOUND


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
    k = params.kernel_args()
    reason = vectorized.gradient_refusal(k[2], k[3], k[14], k[20])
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
    driver(*AXES[:dims], expected, *driver_args(params, dims))
    assert np.array_equal(values, expected)
