"""
HogNoise prototype: what the slope-damped fractal's candidate formulas look like, before one is chosen.
Package: Spikes/slope_damped/prototype

Evidence, not product (Docs/design/2026-11-30-slope-damped-fractal.md). Each candidate is composed from stage 1's
public gradient call, one call per octave (fractal none, the octave's frequency, the octave's seed), so nothing here
needs a new kernel. The composed FBm is first checked against the sampler's own FBm, so the composition is known to
be the fractal loop before any damping is added to it.

    uv run python -I Spikes/slope_damped/prototype.py <output folder>

Writes one PNG per candidate (a hillshaded heightfield) and summary.json into the output folder, and prints the
summary. The folder must not be inside the repository: the pictures are for the design's review, not committed.
"""

import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from hog_noise import FractalType, NoiseParams, NoiseType, make_sampler

_LOGGER = logging.getLogger("hog_noise.spikes.slope_damped")

SIZE = 512  # pixels a side
EXTENT = 2048.0  # world units a side
FREQUENCY = 0.002
OCTAVES = 8
LACUNARITY = 2.0
GAIN = 0.5
SEED = 1337
NOISE = NoiseType.OPEN_SIMPLEX2
HEIGHT_SCALE = 120.0  # world units per unit of noise, for the hillshade only


def _grid() -> tuple[np.ndarray, np.ndarray]:
    """The pixel centres as flat float32 x and z arrays."""
    axis = (np.arange(SIZE, dtype=np.float64) + 0.5) * (EXTENT / SIZE)
    xs, zs = np.meshgrid(axis, axis, indexing="xy")
    return xs.ravel().astype(np.float32), zs.ravel().astype(np.float32)


def _octaves(xs: np.ndarray, zs: np.ndarray, three_d: bool) -> list[tuple[np.ndarray, np.ndarray]]:
    """Each octave's value and its gradient in the octave's own noise units (caller axes), from stage 1's call."""
    out = []
    n = xs.size
    for octave in range(OCTAVES):
        frequency = FREQUENCY * LACUNARITY**octave
        params = NoiseParams(seed=SEED + octave, frequency=frequency, noise_type=NOISE, fractal_type=FractalType.NONE)
        sampler, _ = make_sampler(params)
        values = np.empty(n, np.float32)
        if three_d:
            gradient = np.empty((n, 3), np.float32)
            sampler.sample_points_with_gradient(xs, np.zeros_like(xs), zs, values, gradient)
        else:
            gradient = np.empty((n, 2), np.float32)
            sampler.sample_points_with_gradient_2d(xs, zs, values, gradient)
        out.append((values.astype(np.float64), gradient.astype(np.float64) / frequency))
    return out


def _bounding() -> float:
    """FastNoiseLite's fractal bounding for these settings (`NoiseParams.fractal_bounding`)."""
    return NoiseParams(gain=GAIN, octaves=OCTAVES).fractal_bounding


def _compose(octaves, form: str, strength: float, axes: tuple[int, ...]) -> np.ndarray:
    """
    The fractal sum over precomputed octaves.

    :param form: ``fbm``; ``A``, the octaves' own gradients summed unweighted (Quilez's form); ``B``, the gradient of
        the sum so far, in base noise units.
    :param strength: k in ``amp * n / (1 + k |d|^2)``.
    :param axes: the gradient components that enter ``|d|^2``.
    """
    total = np.zeros_like(octaves[0][0])
    d = np.zeros((total.size, len(axes)))
    amp = _bounding()
    for octave, (values, own_gradient) in enumerate(octaves):
        g = own_gradient[:, axes]
        if form == "fbm":
            total += values * amp
        else:
            d += g if form == "A" else g * (amp * LACUNARITY**octave)
            total += values * amp / (1.0 + strength * np.einsum("ij,ij->i", d, d))
        amp *= GAIN
    return total


def _hillshade(height: np.ndarray) -> Image.Image:
    """A greyscale hillshade of one heightfield, lit from the north-west."""
    h = height.reshape(SIZE, SIZE) * HEIGHT_SCALE
    cell = EXTENT / SIZE
    dz_dy, dz_dx = np.gradient(h, cell)
    normal = np.stack([-dz_dx, -dz_dy, np.ones_like(h)], axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    light = np.array([-1.0, -1.0, 1.5])
    light /= np.linalg.norm(light)
    shade = np.clip(normal @ light, 0.0, 1.0)
    return Image.fromarray((shade * 255.0).astype(np.uint8), mode="L")


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if len(argv) != 1:
        _LOGGER.error("usage: prototype.py <output folder outside the repository>")
        return 2
    folder = Path(argv[0]).resolve()
    if Path(__file__).resolve().parents[2] in folder.parents:
        _LOGGER.error(f"refusing to write inside the repository: {folder}")
        return 2
    folder.mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    xs, zs = _grid()
    octaves_2d = _octaves(xs, zs, three_d=False)
    octaves_3d = _octaves(xs, zs, three_d=True)

    # The instrument: the composed FBm is the sampler's own FBm.
    fbm_params = NoiseParams(
        seed=SEED, frequency=FREQUENCY, noise_type=NOISE, fractal_type=FractalType.FBM,
        octaves=OCTAVES, lacunarity=LACUNARITY, gain=GAIN,
    )  # fmt: skip
    sampler, _ = make_sampler(fbm_params)
    reference = np.empty(xs.size, np.float32)
    sampler.sample_points_2d(xs, zs, reference)
    composed = _compose(octaves_2d, "fbm", 0.0, (0, 1))
    worst = float(np.max(np.abs(composed - reference)))
    _LOGGER.info(f"composed FBm against the sampler's FBm, 2D: worst {worst:.3g}")
    if worst > 1e-4:
        _LOGGER.error("the composition is not the fractal loop; nothing below means anything")
        return 1

    candidates = {
        "fbm_2d": (octaves_2d, "fbm", 0.0, (0, 1)),
        "A_k0.5_2d": (octaves_2d, "A", 0.5, (0, 1)),
        "A_k1_2d": (octaves_2d, "A", 1.0, (0, 1)),
        "A_k2_2d": (octaves_2d, "A", 2.0, (0, 1)),
        "B_k1_2d": (octaves_2d, "B", 1.0, (0, 1)),
        "B_k4_2d": (octaves_2d, "B", 4.0, (0, 1)),
        "fbm_3d_y0": (octaves_3d, "fbm", 0.0, (0, 2)),
        "A_k1_3d_y0_all_axes": (octaves_3d, "A", 1.0, (0, 1, 2)),
        "A_k1_3d_y0_xz_only": (octaves_3d, "A", 1.0, (0, 2)),
    }
    summary = {"composition_worst_abs": worst, "settings": {
        "size": SIZE, "extent": EXTENT, "frequency": FREQUENCY, "octaves": OCTAVES, "lacunarity": LACUNARITY,
        "gain": GAIN, "seed": SEED, "noise": NOISE.name, "height_scale": HEIGHT_SCALE,
    }, "candidates": {}}  # fmt: skip
    for name, (octaves, form, strength, axes) in candidates.items():
        height = _compose(octaves, form, strength, axes)
        image = _hillshade(height)
        ImageDraw.Draw(image).text((6, 6), name, fill=255)
        image.save(folder / f"{name}.png")
        summary["candidates"][name] = {
            "min": float(height.min()), "max": float(height.max()), "std": float(height.std()),
        }  # fmt: skip
        _LOGGER.info(f"{name}: range [{height.min():.3f}, {height.max():.3f}], std {height.std():.3f}")
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    _LOGGER.info(f"wrote {len(candidates)} pictures to {folder} in {time.perf_counter() - started:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
