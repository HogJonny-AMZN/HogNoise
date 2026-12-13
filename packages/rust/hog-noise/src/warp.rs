//! The domain warp (`scalar.py`'s *domain warp* section): FastNoiseLite's `DomainWarp`, applied to the raw
//! coordinates before the frequency, in its three types and its three fractals.
//!
//! The tables are `f32`, widened to `f64` where they meet the arithmetic, as `scalar.py`'s `_rv2/3` and its mixed
//! `f64 * f32` products do. Every integer step a saturated `as i64` can reach wraps.

#![allow(
    clippy::excessive_precision,
    reason = "the constants are scalar.py's, digit for digit"
)]

use crate::hash::{
    F2, G2, PRIME_X, PRIME_Y, PRIME_Z, fast_floor, fast_round, hash2, hash3, interp_hermite, lerp,
    wrap32,
};
use crate::params::{DomainWarpType, Transform3D};
use crate::tables::{GRADIENTS_2D, GRADIENTS_3D, RAND_VECS_2D, RAND_VECS_3D};
use crate::transform::transform3;

/// The warp settings `scalar.py`'s `warp2` and `warp3` take, beside the seed and the point.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Warp {
    /// `domain_warp`.
    pub(crate) warp_type: DomainWarpType,
    /// `warp_fractal()`: 0 single, 1 progressive, anything else independent.
    pub(crate) fractal: i32,
    /// `warp_transform_3d()`, the warp's own 3D transform.
    pub(crate) transform: Transform3D,
    /// `domain_warp_amp * fractal_bounding`, `kernel_args`' `warp_amp`.
    pub(crate) amp: f64,
    /// The frequency as `f32`, widened.
    pub(crate) frequency: f64,
    /// The noise's octaves, lacunarity and gain, which the warp fractals use.
    pub(crate) octaves: i64,
    pub(crate) lacunarity: f64,
    pub(crate) gain: f64,
}

/// scalar.py: `WARP_SINGLE`.
const WARP_SINGLE: i32 = 0;
/// scalar.py: `WARP_PROGRESSIVE`.
const WARP_PROGRESSIVE: i32 = 1;

/// scalar.py: `_grad_out2`, the table values widened.
fn grad_out2(seed: i64, xp: i64, yp: i64) -> (f64, f64) {
    let h = (hash2(seed, xp, yp) & (255 << 1)) as usize;
    (f64::from(RAND_VECS_2D[h]), f64::from(RAND_VECS_2D[h | 1]))
}

/// scalar.py: `_grad_out3`, the table values widened.
fn grad_out3(seed: i64, xp: i64, yp: i64, zp: i64) -> (f64, f64, f64) {
    let h = (hash3(seed, xp, yp, zp) & (255 << 2)) as usize;
    (
        f64::from(RAND_VECS_3D[h]),
        f64::from(RAND_VECS_3D[h | 1]),
        f64::from(RAND_VECS_3D[h | 2]),
    )
}

/// scalar.py: `_grad_dual2`.
fn grad_dual2(seed: i64, xp: i64, yp: i64, xd: f64, yd: f64) -> (f64, f64) {
    let h = hash2(seed, xp, yp);
    let i1 = (h & (127 << 1)) as usize;
    let i2 = ((h >> 7) & (255 << 1)) as usize;
    let v = xd * f64::from(GRADIENTS_2D[i1]) + yd * f64::from(GRADIENTS_2D[i1 | 1]);
    (
        v * f64::from(RAND_VECS_2D[i2]),
        v * f64::from(RAND_VECS_2D[i2 | 1]),
    )
}

/// scalar.py: `_grad_dual3`.
#[allow(clippy::too_many_arguments, reason = "scalar.py's signature")]
fn grad_dual3(seed: i64, xp: i64, yp: i64, zp: i64, xd: f64, yd: f64, zd: f64) -> (f64, f64, f64) {
    let h = hash3(seed, xp, yp, zp);
    let i1 = (h & (63 << 2)) as usize;
    let i2 = ((h >> 6) & (255 << 2)) as usize;
    let v = xd * f64::from(GRADIENTS_3D[i1])
        + yd * f64::from(GRADIENTS_3D[i1 | 1])
        + zd * f64::from(GRADIENTS_3D[i1 | 2]);
    (
        v * f64::from(RAND_VECS_3D[i2]),
        v * f64::from(RAND_VECS_3D[i2 | 1]),
        v * f64::from(RAND_VECS_3D[i2 | 2]),
    )
}

/// scalar.py: `_rv2`: the table value widened **before** the lerp.
fn rv2(i: i64) -> f64 {
    f64::from(RAND_VECS_2D[i as usize])
}

/// scalar.py: `_rv3`.
fn rv3(i: i64) -> f64 {
    f64::from(RAND_VECS_3D[i as usize])
}

/// scalar.py: `_warp_basic_grid2`.
fn basic_grid2(seed: i64, amp: f64, freq: f64, x: f64, y: f64) -> (f64, f64) {
    let xf = x * freq;
    let yf = y * freq;
    let x0 = fast_floor(xf);
    let y0 = fast_floor(yf);
    let xs = interp_hermite(xf - x0 as f64);
    let ys = interp_hermite(yf - y0 as f64);
    let x0 = wrap32(x0.wrapping_mul(PRIME_X));
    let y0 = wrap32(y0.wrapping_mul(PRIME_Y));
    let x1 = wrap32(x0 + PRIME_X);
    let y1 = wrap32(y0 + PRIME_Y);

    let h0 = hash2(seed, x0, y0) & (255 << 1);
    let h1 = hash2(seed, x1, y0) & (255 << 1);
    let lx0x = lerp(rv2(h0), rv2(h1), xs);
    let ly0x = lerp(rv2(h0 | 1), rv2(h1 | 1), xs);
    let h0 = hash2(seed, x0, y1) & (255 << 1);
    let h1 = hash2(seed, x1, y1) & (255 << 1);
    let lx1x = lerp(rv2(h0), rv2(h1), xs);
    let ly1x = lerp(rv2(h0 | 1), rv2(h1 | 1), xs);
    (lerp(lx0x, lx1x, ys) * amp, lerp(ly0x, ly1x, ys) * amp)
}

/// scalar.py: `_warp_basic_grid3`.
fn basic_grid3(seed: i64, amp: f64, freq: f64, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
    let xf = x * freq;
    let yf = y * freq;
    let zf = z * freq;
    let x0 = fast_floor(xf);
    let y0 = fast_floor(yf);
    let z0 = fast_floor(zf);
    let xs = interp_hermite(xf - x0 as f64);
    let ys = interp_hermite(yf - y0 as f64);
    let zs = interp_hermite(zf - z0 as f64);
    let x0 = wrap32(x0.wrapping_mul(PRIME_X));
    let y0 = wrap32(y0.wrapping_mul(PRIME_Y));
    let z0 = wrap32(z0.wrapping_mul(PRIME_Z));
    let x1 = wrap32(x0 + PRIME_X);
    let y1 = wrap32(y0 + PRIME_Y);
    let z1 = wrap32(z0 + PRIME_Z);

    // The four lerps along x of one z plane, then along y: scalar.py's (lx, ly, lz) at y0 and y1
    let plane = |z: i64| {
        let h0 = hash3(seed, x0, y0, z) & (255 << 2);
        let h1 = hash3(seed, x1, y0, z) & (255 << 2);
        let lx0x = lerp(rv3(h0), rv3(h1), xs);
        let ly0x = lerp(rv3(h0 | 1), rv3(h1 | 1), xs);
        let lz0x = lerp(rv3(h0 | 2), rv3(h1 | 2), xs);
        let h0 = hash3(seed, x0, y1, z) & (255 << 2);
        let h1 = hash3(seed, x1, y1, z) & (255 << 2);
        let lx1x = lerp(rv3(h0), rv3(h1), xs);
        let ly1x = lerp(rv3(h0 | 1), rv3(h1 | 1), xs);
        let lz1x = lerp(rv3(h0 | 2), rv3(h1 | 2), xs);
        (
            lerp(lx0x, lx1x, ys),
            lerp(ly0x, ly1x, ys),
            lerp(lz0x, lz1x, ys),
        )
    };
    let (lx0y, ly0y, lz0y) = plane(z0);
    let (lx1y, ly1y, lz1y) = plane(z1);
    (
        lerp(lx0y, lx1y, zs) * amp,
        lerp(ly0y, ly1y, zs) * amp,
        lerp(lz0y, lz1y, zs) * amp,
    )
}

/// scalar.py: `_warp_simplex_grad2`: `x, y` skewed already; `grad_only` is the Reduced variant.
fn simplex_grad2(seed: i64, amp: f64, freq: f64, x: f64, y: f64, grad_only: bool) -> (f64, f64) {
    let x = x * freq;
    let y = y * freq;
    let i = fast_floor(x);
    let j = fast_floor(y);
    let xi = x - i as f64;
    let yi = y - j as f64;
    let t = (xi + yi) * G2;
    let x0 = xi - t;
    let y0 = yi - t;
    let i = wrap32(i.wrapping_mul(PRIME_X));
    let j = wrap32(j.wrapping_mul(PRIME_Y));
    let grad = |ip: i64, jp: i64, xd: f64, yd: f64| {
        if grad_only {
            grad_out2(seed, ip, jp)
        } else {
            grad_dual2(seed, ip, jp, xd, yd)
        }
    };

    let mut vx = 0.0;
    let mut vy = 0.0;
    let a = 0.5 - x0 * x0 - y0 * y0;
    if a > 0.0 {
        let aaaa = (a * a) * (a * a);
        let (xo, yo) = grad(i, j, x0, y0);
        vx += aaaa * xo;
        vy += aaaa * yo;
    }

    let c = (2.0 * (1.0 - 2.0 * G2) * (1.0 / G2 - 2.0)) * t
        + ((-2.0 * (1.0 - 2.0 * G2) * (1.0 - 2.0 * G2)) + a);
    if c > 0.0 {
        let x2 = x0 + (2.0 * G2 - 1.0);
        let y2 = y0 + (2.0 * G2 - 1.0);
        let cccc = (c * c) * (c * c);
        let (xo, yo) = grad(wrap32(i + PRIME_X), wrap32(j + PRIME_Y), x2, y2);
        vx += cccc * xo;
        vy += cccc * yo;
    }

    let (x1, y1, ip, jp) = if y0 > x0 {
        (x0 + G2, y0 + (G2 - 1.0), i, wrap32(j + PRIME_Y))
    } else {
        (x0 + (G2 - 1.0), y0 + G2, wrap32(i + PRIME_X), j)
    };
    let b = 0.5 - x1 * x1 - y1 * y1;
    if b > 0.0 {
        let bbbb = (b * b) * (b * b);
        let (xo, yo) = grad(ip, jp, x1, y1);
        vx += bbbb * xo;
        vy += bbbb * yo;
    }

    (vx * amp, vy * amp)
}

/// scalar.py: `_warp_simplex_grad3`: `x, y, z` rotated already; `grad_only` is the Reduced variant.
#[allow(clippy::too_many_arguments, reason = "scalar.py's signature")]
fn simplex_grad3(
    seed: i64,
    amp: f64,
    freq: f64,
    x: f64,
    y: f64,
    z: f64,
    grad_only: bool,
) -> (f64, f64, f64) {
    let x = x * freq;
    let y = y * freq;
    let z = z * freq;
    let mut i = fast_round(x);
    let mut j = fast_round(y);
    let mut k = fast_round(z);
    let mut x0 = x - i as f64;
    let mut y0 = y - j as f64;
    let mut z0 = z - k as f64;

    // int() truncates toward zero, as `as i64` does
    let mut x_nsign = ((-x0 - 1.0) as i64) | 1;
    let mut y_nsign = ((-y0 - 1.0) as i64) | 1;
    let mut z_nsign = ((-z0 - 1.0) as i64) | 1;

    let mut ax0 = x_nsign as f64 * -x0;
    let mut ay0 = y_nsign as f64 * -y0;
    let mut az0 = z_nsign as f64 * -z0;

    i = wrap32(i.wrapping_mul(PRIME_X));
    j = wrap32(j.wrapping_mul(PRIME_Y));
    k = wrap32(k.wrapping_mul(PRIME_Z));

    let mut seed = seed;
    let mut vx = 0.0;
    let mut vy = 0.0;
    let mut vz = 0.0;
    let mut a = (0.6 - x0 * x0) - (y0 * y0 + z0 * z0);
    for step in 0..2 {
        let grad = |ip: i64, jp: i64, kp: i64, xd: f64, yd: f64, zd: f64| {
            if grad_only {
                grad_out3(seed, ip, jp, kp)
            } else {
                grad_dual3(seed, ip, jp, kp, xd, yd, zd)
            }
        };
        if a > 0.0 {
            let aaaa = (a * a) * (a * a);
            let (xo, yo, zo) = grad(i, j, k, x0, y0, z0);
            vx += aaaa * xo;
            vy += aaaa * yo;
            vz += aaaa * zo;
        }

        let mut b = a + 1.0;
        let (mut i1, mut j1, mut k1) = (i, j, k);
        let (mut x1, mut y1, mut z1) = (x0, y0, z0);
        if ax0 >= ay0 && ax0 >= az0 {
            x1 += x_nsign as f64;
            b -= x_nsign as f64 * 2.0 * x1;
            i1 = wrap32(i1.wrapping_sub(x_nsign.wrapping_mul(PRIME_X)));
        } else if ay0 > ax0 && ay0 >= az0 {
            y1 += y_nsign as f64;
            b -= y_nsign as f64 * 2.0 * y1;
            j1 = wrap32(j1.wrapping_sub(y_nsign.wrapping_mul(PRIME_Y)));
        } else {
            z1 += z_nsign as f64;
            b -= z_nsign as f64 * 2.0 * z1;
            k1 = wrap32(k1.wrapping_sub(z_nsign.wrapping_mul(PRIME_Z)));
        }

        if b > 0.0 {
            let bbbb = (b * b) * (b * b);
            let (xo, yo, zo) = grad(i1, j1, k1, x1, y1, z1);
            vx += bbbb * xo;
            vy += bbbb * yo;
            vz += bbbb * zo;
        }

        if step == 1 {
            break;
        }

        ax0 = 0.5 - ax0;
        ay0 = 0.5 - ay0;
        az0 = 0.5 - az0;
        x0 = x_nsign as f64 * ax0;
        y0 = y_nsign as f64 * ay0;
        z0 = z_nsign as f64 * az0;
        a += (0.75 - ax0) - (ay0 + az0);
        i = wrap32(i + ((x_nsign >> 1) & PRIME_X));
        j = wrap32(j + ((y_nsign >> 1) & PRIME_Y));
        k = wrap32(k + ((z_nsign >> 1) & PRIME_Z));
        x_nsign = x_nsign.wrapping_neg();
        y_nsign = y_nsign.wrapping_neg();
        z_nsign = z_nsign.wrapping_neg();
        seed = wrap32(seed + 1293373);
    }

    (vx * amp, vy * amp, vz * amp)
}

/// scalar.py: `_warp_transform2`: the OpenSimplex2 warps' skew; identity for BasicGrid.
fn warp_transform2(warp_type: DomainWarpType, x: f64, y: f64) -> (f64, f64) {
    if warp_type == DomainWarpType::OpenSimplex2 || warp_type == DomainWarpType::OpenSimplex2Reduced
    {
        let t = (x + y) * F2;
        return (x + t, y + t);
    }
    (x, y)
}

/// scalar.py: `_do_warp2`: one octave's displacement.
fn do_warp2(
    warp_type: DomainWarpType,
    seed: i64,
    amp: f64,
    freq: f64,
    x: f64,
    y: f64,
) -> (f64, f64) {
    match warp_type {
        DomainWarpType::OpenSimplex2 => {
            simplex_grad2(seed, amp * 38.283687591552734375, freq, x, y, false)
        }
        DomainWarpType::OpenSimplex2Reduced => simplex_grad2(seed, amp * 16.0, freq, x, y, true),
        DomainWarpType::BasicGrid | DomainWarpType::None => basic_grid2(seed, amp, freq, x, y),
    }
}

/// scalar.py: `_do_warp3`: one octave's displacement.
fn do_warp3(
    warp_type: DomainWarpType,
    seed: i64,
    amp: f64,
    freq: f64,
    x: f64,
    y: f64,
    z: f64,
) -> (f64, f64, f64) {
    match warp_type {
        DomainWarpType::OpenSimplex2 => {
            simplex_grad3(seed, amp * 32.69428253173828125, freq, x, y, z, false)
        }
        DomainWarpType::OpenSimplex2Reduced => {
            simplex_grad3(seed, amp * 7.71604938271605, freq, x, y, z, true)
        }
        DomainWarpType::BasicGrid | DomainWarpType::None => basic_grid3(seed, amp, freq, x, y, z),
    }
}

/// scalar.py: `warp2`: the raw point `x, y`, warped. `NONE` returns it unchanged, not BasicGrid's fallback.
pub(crate) fn warp2(w: &Warp, seed: i64, x: f64, y: f64) -> (f64, f64) {
    if w.warp_type == DomainWarpType::None {
        return (x, y);
    }
    if w.fractal == WARP_SINGLE {
        let (xs, ys) = warp_transform2(w.warp_type, x, y);
        let (dx, dy) = do_warp2(w.warp_type, seed, w.amp, w.frequency, xs, ys);
        return (x + dx, y + dy);
    }
    let (mut x, mut y, mut seed, mut amp, mut freq) = (x, y, seed, w.amp, w.frequency);
    if w.fractal == WARP_PROGRESSIVE {
        // Each octave re-transforms the running warped point
        for _ in 0..w.octaves {
            let (xs, ys) = warp_transform2(w.warp_type, x, y);
            let (dx, dy) = do_warp2(w.warp_type, seed, amp, freq, xs, ys);
            x += dx;
            y += dy;
            seed = wrap32(seed + 1);
            amp *= w.gain;
            freq *= w.lacunarity;
        }
        return (x, y);
    }
    // Independent: the original point transformed once
    let (xs, ys) = warp_transform2(w.warp_type, x, y);
    for _ in 0..w.octaves {
        let (dx, dy) = do_warp2(w.warp_type, seed, amp, freq, xs, ys);
        x += dx;
        y += dy;
        seed = wrap32(seed + 1);
        amp *= w.gain;
        freq *= w.lacunarity;
    }
    (x, y)
}

/// scalar.py: `warp3`, with the warp's own 3D transform.
pub(crate) fn warp3(w: &Warp, seed: i64, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
    if w.warp_type == DomainWarpType::None {
        return (x, y, z);
    }
    if w.fractal == WARP_SINGLE {
        let (xs, ys, zs) = transform3(w.transform, x, y, z);
        let (dx, dy, dz) = do_warp3(w.warp_type, seed, w.amp, w.frequency, xs, ys, zs);
        return (x + dx, y + dy, z + dz);
    }
    let (mut x, mut y, mut z) = (x, y, z);
    let (mut seed, mut amp, mut freq) = (seed, w.amp, w.frequency);
    if w.fractal == WARP_PROGRESSIVE {
        for _ in 0..w.octaves {
            let (xs, ys, zs) = transform3(w.transform, x, y, z);
            let (dx, dy, dz) = do_warp3(w.warp_type, seed, amp, freq, xs, ys, zs);
            x += dx;
            y += dy;
            z += dz;
            seed = wrap32(seed + 1);
            amp *= w.gain;
            freq *= w.lacunarity;
        }
        return (x, y, z);
    }
    let (xs, ys, zs) = transform3(w.transform, x, y, z);
    for _ in 0..w.octaves {
        let (dx, dy, dz) = do_warp3(w.warp_type, seed, amp, freq, xs, ys, zs);
        x += dx;
        y += dy;
        z += dz;
        seed = wrap32(seed + 1);
        amp *= w.gain;
        freq *= w.lacunarity;
    }
    (x, y, z)
}
