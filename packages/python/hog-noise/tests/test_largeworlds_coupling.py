"""
HogNoise: the names LargeWorlds' node graph stores in its users' files, held so a change fails here first.
Package: packages/python/hog-noise/tests/test_largeworlds_coupling

LargeWorlds' `noise.field` node exposes every `NoiseParams` field under its own name, and saves each enum member by
its first key in the `*_NAMES` map below (`rotation_3d` by its lower-cased member name). A saved graph breaks when a
field or a key is renamed or removed, or when a member's first key changes: those are one-way doors, the owner's to
decide (the handoff, *What the owner has said that still holds*). A new field or a new key is a two-way door: update
the pinned lists here and tell LargeWorlds' session, whose own test fails on a field its node lacks.
"""

import dataclasses

import pytest

from hog_noise import (
    CELLULAR_DISTANCE_NAMES,
    CELLULAR_RETURN_NAMES,
    DOMAIN_WARP_NAMES,
    FRACTAL_TYPE_NAMES,
    NOISE_TYPE_NAMES,
    PERTURB_NAMES,
    NoiseParams,
    Rotation3D,
    make_sampler,
)

FIELDS = {
    "seed",
    "frequency",
    "noise_type",
    "fractal_type",
    "octaves",
    "lacunarity",
    "gain",
    "weighted_strength",
    "ping_pong_strength",
    "rotation_3d",
    "cellular_distance",
    "cellular_return",
    "cellular_jitter",
    "domain_warp",
    "domain_warp_amp",
    "perturb",
    "perturb_amp",
    "perturb_frequency",
    "perturb_octaves",
    "perturb_lacunarity",
    "perturb_gain",
    "perturb_normalise_length",
    "cellular_lookup_type",
    "cellular_lookup_frequency",
    "slope_damping",
}

# Every key each map had on 2026-12-13, to its member's name, in the map's order: the first key per member is the
# name a saved graph holds.
MAPS = {
    "NOISE_TYPE_NAMES": (
        NOISE_TYPE_NAMES,
        {
            "simplex": "OPEN_SIMPLEX2",
            "opensimplex2": "OPEN_SIMPLEX2",
            "simplex_smooth": "OPEN_SIMPLEX2S",
            "opensimplex2s": "OPEN_SIMPLEX2S",
            "perlin": "PERLIN",
            "value": "VALUE",
            "cubic": "VALUE_CUBIC",
            "value_cubic": "VALUE_CUBIC",
            "cellular": "CELLULAR",
            "whitenoise": "WHITE_NOISE",
            "white_noise": "WHITE_NOISE",
            "simplex_classic": "SIMPLEX_CLASSIC",
            "classic_simplex": "SIMPLEX_CLASSIC",
            "fns_simplex": "SIMPLEX_CLASSIC",
        },
    ),
    "PERTURB_NAMES": (
        PERTURB_NAMES,
        {
            "none": "NONE",
            "off": "NONE",
            "gradient": "GRADIENT",
            "gradientfractal": "GRADIENT_FRACTAL",
            "gradient_fractal": "GRADIENT_FRACTAL",
            "normalise": "NORMALISE",
            "normalize": "NORMALISE",
            "gradient_normalise": "GRADIENT_NORMALISE",
            "gradientfractal_normalise": "GRADIENT_FRACTAL_NORMALISE",
            "gradient_fractal_normalise": "GRADIENT_FRACTAL_NORMALISE",
        },
    ),
    "DOMAIN_WARP_NAMES": (
        DOMAIN_WARP_NAMES,
        {
            "none": "NONE",
            "off": "NONE",
            "opensimplex2": "OPEN_SIMPLEX2",
            "simplex": "OPEN_SIMPLEX2",
            "opensimplex2reduced": "OPEN_SIMPLEX2_REDUCED",
            "opensimplex2_reduced": "OPEN_SIMPLEX2_REDUCED",
            "simplex_reduced": "OPEN_SIMPLEX2_REDUCED",
            "basicgrid": "BASIC_GRID",
            "basic_grid": "BASIC_GRID",
        },
    ),
    "FRACTAL_TYPE_NAMES": (
        FRACTAL_TYPE_NAMES,
        {
            "none": "NONE",
            "fbm": "FBM",
            "ridged": "RIDGED",
            "rigidmulti": "RIGID_MULTI",
            "rigid_multi": "RIGID_MULTI",
            "pingpong": "PING_PONG",
            "ping_pong": "PING_PONG",
            "billow": "BILLOW",
            "domain_warp_progressive": "DOMAIN_WARP_PROGRESSIVE",
            "domain_warp_independent": "DOMAIN_WARP_INDEPENDENT",
            "slope_damped": "SLOPE_DAMPED",
            "slopedamped": "SLOPE_DAMPED",
        },
    ),
    "CELLULAR_DISTANCE_NAMES": (
        CELLULAR_DISTANCE_NAMES,
        {
            "euclidean": "EUCLIDEAN",
            "euclideansq": "EUCLIDEAN_SQ",
            "euclidean_sq": "EUCLIDEAN_SQ",
            "manhattan": "MANHATTAN",
            "hybrid": "HYBRID",
            "natural": "NATURAL",
        },
    ),
    "CELLULAR_RETURN_NAMES": (
        CELLULAR_RETURN_NAMES,
        {
            "cellvalue": "CELL_VALUE",
            "cell_value": "CELL_VALUE",
            "distance": "DISTANCE",
            "distance2": "DISTANCE2",
            "distance2add": "DISTANCE2_ADD",
            "distance2sub": "DISTANCE2_SUB",
            "distance2mul": "DISTANCE2_MUL",
            "distance2div": "DISTANCE2_DIV",
            "noiselookup": "NOISE_LOOKUP",
            "noise_lookup": "NOISE_LOOKUP",
            "distance2cave": "DISTANCE2_CAVE",
        },
    ),
}

ROTATIONS = {"NONE", "IMPROVE_XY_PLANES", "IMPROVE_XZ_PLANES"}


def _first_keys(pairs) -> dict[str, str]:
    """Each member's name to the first key that maps to it, in the map's order."""
    first: dict[str, str] = {}
    for key, member in pairs:
        first.setdefault(member, key)
    return first


def test_noise_params_has_exactly_the_fields_the_node_exposes():
    fields = {f.name for f in dataclasses.fields(NoiseParams)}
    assert fields == FIELDS, (
        f"added {sorted(fields - FIELDS)}, removed {sorted(FIELDS - fields)}: a removal is the owner's call; "
        "an addition goes here and to LargeWorlds' session"
    )


@pytest.mark.parametrize("name", sorted(MAPS))
def test_no_key_is_removed_or_points_elsewhere(name):
    live, pinned = MAPS[name]
    moved = {
        k: (v, live[k].name if k in live else None) for k, v in pinned.items() if k not in live or live[k].name != v
    }
    assert not moved, f"{name}: key, pinned member, member now (None: removed): {moved}"


@pytest.mark.parametrize("name", sorted(MAPS))
def test_each_members_first_key_is_the_one_saved_graphs_hold(name):
    live, pinned = MAPS[name]
    now = _first_keys((k, m.name) for k, m in live.items())
    was = _first_keys(pinned.items())
    assert now == was, f"{name}: the first key per member changed, which breaks saved graphs"


def test_rotation_members_keep_their_names():
    assert {m.name for m in Rotation3D} == ROTATIONS


def test_the_calls_the_node_makes_exist():
    """`make_sampler` gives a sampler and its selection; the node calls `sample_grid` and `sample_points` on the first.

    The numpy rung, so the test compiles nothing and needs no GPU: the calls are the same on every rung.
    """
    sampler, _selection = make_sampler(NoiseParams(), backend="numpy")
    assert callable(sampler.sample_grid) and callable(sampler.sample_points)


def test_first_keys_reads_a_reordered_map_as_a_change():
    """`_first_keys` itself: an alias moved ahead of the first key changes the member's first key."""
    assert _first_keys([("simplex", "A"), ("opensimplex2", "A")]) == {"A": "simplex"}
    assert _first_keys([("opensimplex2", "A"), ("simplex", "A")]) == {"A": "opensimplex2"}
