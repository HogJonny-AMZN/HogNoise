//! The single-octave noises (`scalar.py`'s *single-octave noise* sections) and their dispatch.
//!
//! Each function takes the seed already wrapped and a point already scaled by the frequency and
//! transformed, as `scalar.py`'s do, and follows its order of operations.

#![expect(
    clippy::excessive_precision,
    reason = "the constants are scalar.py's, digit for digit"
)]

use crate::cellular::{Cell, cellular2, cellular3};
use crate::fns::{simplex_classic2, simplex_classic3, white_noise2, white_noise3};
use crate::hash::{
    PRIME_X, PRIME_Y, PRIME_Z, cubic_lerp, fast_floor, grad_coord2, grad_coord3, interp_hermite,
    interp_quintic, lerp, val_coord2, val_coord3, wrap32,
};
use crate::params::{NoiseType, Transform3D};
use crate::simplex::{opensimplex2_3, opensimplex2s_3, simplex2, simplex2s};
use crate::transform::{transform2, transform3};

/// A noise as `scalar.py`'s `noise_single2/3` take it: its type, and the cellular settings, which only cellular
/// reads.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Noise {
    pub(crate) noise_type: NoiseType,
    pub(crate) cell: Cell,
}

/// scalar.py: `noise_single2`.
pub(crate) fn single2(noise: &Noise, seed: i64, x: f64, y: f64) -> f64 {
    match noise.noise_type {
        NoiseType::Cellular => cellular2(&noise.cell, seed, x, y),
        other => smooth2(other, seed, x, y),
    }
}

/// scalar.py: `noise_single3`.
pub(crate) fn single3(noise: &Noise, seed: i64, x: f64, y: f64, z: f64) -> f64 {
    match noise.noise_type {
        NoiseType::Cellular => cellular3(&noise.cell, seed, x, y, z),
        other => smooth3(other, seed, x, y, z),
    }
}

/// scalar.py: `_lookup_single2`: the noise a NoiseLookup cell samples, transformed by its own type first.
pub(crate) fn lookup_single2(noise: NoiseType, seed: i64, x: f64, y: f64) -> f64 {
    let (x, y) = transform2(noise, x, y);
    smooth2(noise, seed, x, y)
}

/// scalar.py: `_lookup_single3`: the OpenSimplex2 types take `TRANSFORM_DEFAULT_OS2`, the rest none.
pub(crate) fn lookup_single3(noise: NoiseType, seed: i64, x: f64, y: f64, z: f64) -> f64 {
    let (x, y, z) = if noise == NoiseType::OpenSimplex2 || noise == NoiseType::OpenSimplex2S {
        transform3(Transform3D::DefaultOpenSimplex2, x, y, z)
    } else {
        (x, y, z)
    };
    smooth3(noise, seed, x, y, z)
}

/// Every noise but cellular, which gives 0.0: `noise_single2`'s other branches, and `_lookup_single2`'s.
fn smooth2(noise: NoiseType, seed: i64, x: f64, y: f64) -> f64 {
    match noise {
        NoiseType::OpenSimplex2 => simplex2(seed, x, y),
        NoiseType::OpenSimplex2S => simplex2s(seed, x, y),
        NoiseType::Perlin => perlin2(seed, x, y),
        NoiseType::ValueCubic => value_cubic2(seed, x, y),
        NoiseType::Value => value2(seed, x, y),
        NoiseType::WhiteNoise => white_noise2(seed, x, y),
        NoiseType::SimplexClassic => simplex_classic2(seed, x, y),
        NoiseType::Cellular => 0.0,
    }
}

/// Every noise but cellular, which gives 0.0: `noise_single3`'s other branches, and `_lookup_single3`'s.
fn smooth3(noise: NoiseType, seed: i64, x: f64, y: f64, z: f64) -> f64 {
    match noise {
        NoiseType::OpenSimplex2 => opensimplex2_3(seed, x, y, z),
        NoiseType::OpenSimplex2S => opensimplex2s_3(seed, x, y, z),
        NoiseType::Perlin => perlin3(seed, x, y, z),
        NoiseType::ValueCubic => value_cubic3(seed, x, y, z),
        NoiseType::Value => value3(seed, x, y, z),
        NoiseType::WhiteNoise => white_noise3(seed, x, y, z),
        NoiseType::SimplexClassic => simplex_classic3(seed, x, y, z),
        NoiseType::Cellular => 0.0,
    }
}

/// scalar.py: `perlin2`.
fn perlin2(seed: i64, x: f64, y: f64) -> f64 {
    let x0 = fast_floor(x);
    let y0 = fast_floor(y);
    let xd0 = x - x0 as f64;
    let yd0 = y - y0 as f64;
    let xd1 = xd0 - 1.0;
    let yd1 = yd0 - 1.0;
    let xs = interp_quintic(xd0);
    let ys = interp_quintic(yd0);
    let x0 = wrap32(x0.wrapping_mul(PRIME_X));
    let y0 = wrap32(y0.wrapping_mul(PRIME_Y));
    let x1 = wrap32(x0 + PRIME_X);
    let y1 = wrap32(y0 + PRIME_Y);
    let xf0 = lerp(
        grad_coord2(seed, x0, y0, xd0, yd0),
        grad_coord2(seed, x1, y0, xd1, yd0),
        xs,
    );
    let xf1 = lerp(
        grad_coord2(seed, x0, y1, xd0, yd1),
        grad_coord2(seed, x1, y1, xd1, yd1),
        xs,
    );
    lerp(xf0, xf1, ys) * 1.4247691104677813
}

/// scalar.py: `perlin3`.
fn perlin3(seed: i64, x: f64, y: f64, z: f64) -> f64 {
    let x0 = fast_floor(x);
    let y0 = fast_floor(y);
    let z0 = fast_floor(z);
    let xd0 = x - x0 as f64;
    let yd0 = y - y0 as f64;
    let zd0 = z - z0 as f64;
    let xd1 = xd0 - 1.0;
    let yd1 = yd0 - 1.0;
    let zd1 = zd0 - 1.0;
    let xs = interp_quintic(xd0);
    let ys = interp_quintic(yd0);
    let zs = interp_quintic(zd0);
    let x0 = wrap32(x0.wrapping_mul(PRIME_X));
    let y0 = wrap32(y0.wrapping_mul(PRIME_Y));
    let z0 = wrap32(z0.wrapping_mul(PRIME_Z));
    let x1 = wrap32(x0 + PRIME_X);
    let y1 = wrap32(y0 + PRIME_Y);
    let z1 = wrap32(z0 + PRIME_Z);
    let g = |xp, yp, zp, xd, yd, zd| grad_coord3(seed, xp, yp, zp, xd, yd, zd);
    let xf00 = lerp(
        g(x0, y0, z0, xd0, yd0, zd0),
        g(x1, y0, z0, xd1, yd0, zd0),
        xs,
    );
    let xf10 = lerp(
        g(x0, y1, z0, xd0, yd1, zd0),
        g(x1, y1, z0, xd1, yd1, zd0),
        xs,
    );
    let xf01 = lerp(
        g(x0, y0, z1, xd0, yd0, zd1),
        g(x1, y0, z1, xd1, yd0, zd1),
        xs,
    );
    let xf11 = lerp(
        g(x0, y1, z1, xd0, yd1, zd1),
        g(x1, y1, z1, xd1, yd1, zd1),
        xs,
    );
    let yf0 = lerp(xf00, xf10, ys);
    let yf1 = lerp(xf01, xf11, ys);
    lerp(yf0, yf1, zs) * 0.964921414852142333984375
}

/// scalar.py: `value2`.
fn value2(seed: i64, x: f64, y: f64) -> f64 {
    let x0 = fast_floor(x);
    let y0 = fast_floor(y);
    let xs = interp_hermite(x - x0 as f64);
    let ys = interp_hermite(y - y0 as f64);
    let x0 = wrap32(x0.wrapping_mul(PRIME_X));
    let y0 = wrap32(y0.wrapping_mul(PRIME_Y));
    let x1 = wrap32(x0 + PRIME_X);
    let y1 = wrap32(y0 + PRIME_Y);
    let xf0 = lerp(val_coord2(seed, x0, y0), val_coord2(seed, x1, y0), xs);
    let xf1 = lerp(val_coord2(seed, x0, y1), val_coord2(seed, x1, y1), xs);
    lerp(xf0, xf1, ys)
}

/// scalar.py: `value3`.
fn value3(seed: i64, x: f64, y: f64, z: f64) -> f64 {
    let x0 = fast_floor(x);
    let y0 = fast_floor(y);
    let z0 = fast_floor(z);
    let xs = interp_hermite(x - x0 as f64);
    let ys = interp_hermite(y - y0 as f64);
    let zs = interp_hermite(z - z0 as f64);
    let x0 = wrap32(x0.wrapping_mul(PRIME_X));
    let y0 = wrap32(y0.wrapping_mul(PRIME_Y));
    let z0 = wrap32(z0.wrapping_mul(PRIME_Z));
    let x1 = wrap32(x0 + PRIME_X);
    let y1 = wrap32(y0 + PRIME_Y);
    let z1 = wrap32(z0 + PRIME_Z);
    let xf00 = lerp(
        val_coord3(seed, x0, y0, z0),
        val_coord3(seed, x1, y0, z0),
        xs,
    );
    let xf10 = lerp(
        val_coord3(seed, x0, y1, z0),
        val_coord3(seed, x1, y1, z0),
        xs,
    );
    let xf01 = lerp(
        val_coord3(seed, x0, y0, z1),
        val_coord3(seed, x1, y0, z1),
        xs,
    );
    let xf11 = lerp(
        val_coord3(seed, x0, y1, z1),
        val_coord3(seed, x1, y1, z1),
        xs,
    );
    let yf0 = lerp(xf00, xf10, ys);
    let yf1 = lerp(xf01, xf11, ys);
    lerp(yf0, yf1, zs)
}

/// scalar.py: `value_cubic2`.
fn value_cubic2(seed: i64, x: f64, y: f64) -> f64 {
    let x1 = fast_floor(x);
    let y1 = fast_floor(y);
    let xs = x - x1 as f64;
    let ys = y - y1 as f64;
    let x1 = wrap32(x1.wrapping_mul(PRIME_X));
    let y1 = wrap32(y1.wrapping_mul(PRIME_Y));
    let x0 = wrap32(x1 - PRIME_X);
    let y0 = wrap32(y1 - PRIME_Y);
    let x2 = wrap32(x1 + PRIME_X);
    let y2 = wrap32(y1 + PRIME_Y);
    let x3 = wrap32(x1 + wrap32(PRIME_X << 1));
    let y3 = wrap32(y1 + wrap32(PRIME_Y << 1));
    let row = |yp| {
        cubic_lerp(
            val_coord2(seed, x0, yp),
            val_coord2(seed, x1, yp),
            val_coord2(seed, x2, yp),
            val_coord2(seed, x3, yp),
            xs,
        )
    };
    cubic_lerp(row(y0), row(y1), row(y2), row(y3), ys) * (1.0 / (1.5 * 1.5))
}

/// scalar.py: `_value_cubic3_row`.
#[expect(
    clippy::too_many_arguments,
    reason = "scalar.py's signature, argument for argument"
)]
fn value_cubic3_row(
    seed: i64,
    x0: i64,
    x1: i64,
    x2: i64,
    x3: i64,
    yp: i64,
    zp: i64,
    xs: f64,
) -> f64 {
    cubic_lerp(
        val_coord3(seed, x0, yp, zp),
        val_coord3(seed, x1, yp, zp),
        val_coord3(seed, x2, yp, zp),
        val_coord3(seed, x3, yp, zp),
        xs,
    )
}

/// scalar.py: `_value_cubic3_plane`.
fn value_cubic3_plane(seed: i64, xp: [i64; 4], yp: [i64; 4], zp: i64, xs: f64, ys: f64) -> f64 {
    let [x0, x1, x2, x3] = xp;
    cubic_lerp(
        value_cubic3_row(seed, x0, x1, x2, x3, yp[0], zp, xs),
        value_cubic3_row(seed, x0, x1, x2, x3, yp[1], zp, xs),
        value_cubic3_row(seed, x0, x1, x2, x3, yp[2], zp, xs),
        value_cubic3_row(seed, x0, x1, x2, x3, yp[3], zp, xs),
        ys,
    )
}

/// scalar.py: `value_cubic3`.
fn value_cubic3(seed: i64, x: f64, y: f64, z: f64) -> f64 {
    let x1 = fast_floor(x);
    let y1 = fast_floor(y);
    let z1 = fast_floor(z);
    let xs = x - x1 as f64;
    let ys = y - y1 as f64;
    let zs = z - z1 as f64;
    let x1 = wrap32(x1.wrapping_mul(PRIME_X));
    let y1 = wrap32(y1.wrapping_mul(PRIME_Y));
    let z1 = wrap32(z1.wrapping_mul(PRIME_Z));
    let x0 = wrap32(x1 - PRIME_X);
    let y0 = wrap32(y1 - PRIME_Y);
    let z0 = wrap32(z1 - PRIME_Z);
    let x2 = wrap32(x1 + PRIME_X);
    let y2 = wrap32(y1 + PRIME_Y);
    let z2 = wrap32(z1 + PRIME_Z);
    let x3 = wrap32(x1 + wrap32(PRIME_X << 1));
    let y3 = wrap32(y1 + wrap32(PRIME_Y << 1));
    let z3 = wrap32(z1 + wrap32(PRIME_Z << 1));
    let xp = [x0, x1, x2, x3];
    let yp = [y0, y1, y2, y3];
    cubic_lerp(
        value_cubic3_plane(seed, xp, yp, z0, xs, ys),
        value_cubic3_plane(seed, xp, yp, z1, xs, ys),
        value_cubic3_plane(seed, xp, yp, z2, xs, ys),
        value_cubic3_plane(seed, xp, yp, z3, xs, ys),
        zs,
    ) * (1.0 / (1.5 * 1.5 * 1.5))
}
