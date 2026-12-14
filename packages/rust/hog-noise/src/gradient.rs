//! The noises' gradients (`scalar.py`'s *gradients* section): each smooth noise's derivative with respect to its
//! input, and the gradient's transforms back to the caller's axes.
//!
//! Each `<noise>_gradient` is the twin of `scalar.py`'s, expression for expression: it gives the derivative only, and
//! the value a call writes is always the value kernel's own. The scale constants are the twins' own literals.

use crate::fns::{FNS_F3, FNS_G3, FNS_G33, FNS_PRIME_X, FNS_PRIME_Y, FNS_PRIME_Z, fns_hash};
use crate::hash::{
    F2, G2, PRIME_X, PRIME_Y, R3, cubic_lerp, fast_floor, hash2, interp_hermite, interp_quintic,
    lerp, val_coord2, wrap32,
};
use crate::params::{NoiseType, Transform3D};
use crate::tables::GRADIENTS_2D;

/// scalar.py: `_grad_vec2`: the gradient `_grad_coord2` dots with, its table widened to `f64`.
fn grad_vec2(seed: i64, xp: i64, yp: i64) -> (f64, f64) {
    let mut h = hash2(seed, xp, yp);
    h ^= h >> 15;
    h &= 127 << 1;
    let h = h as usize;
    (f64::from(GRADIENTS_2D[h]), f64::from(GRADIENTS_2D[h | 1]))
}

/// scalar.py: `_fns_grad_sign3`: `_fns_grad_coord`'s edge vector itself, signs and all.
fn fns_grad_sign3(seed: i64, xp: i64, yp: i64, zp: i64) -> (f64, f64, f64) {
    let h = fns_hash(seed, xp, yp, zp);
    let a = h & 13;
    let su = if h & 1 != 0 { -1.0 } else { 1.0 };
    let sv = if h & 2 != 0 { -1.0 } else { 1.0 };
    let u_x = a < 8;
    let v_y = a < 2;
    let v_x = !v_y && a == 12;
    let gx = (if u_x { su } else { 0.0 }) + (if v_x { sv } else { 0.0 });
    let gy = (if u_x { 0.0 } else { su }) + (if v_y { sv } else { 0.0 });
    let gz = if v_y || v_x { 0.0 } else { sv };
    (gx, gy, gz)
}

/// scalar.py: `_kernel_term2`: one corner's derivative of `a^4 (g . d)`, or zeros where the mask is false.
fn kernel_term2(mask: bool, a: f64, gv: (f64, f64), dx: f64, dy: f64) -> (f64, f64) {
    if !mask {
        return (0.0, 0.0);
    }
    let (gvx, gvy) = gv;
    let g = dx * gvx + dy * gvy;
    let a3 = (a * a) * a;
    (a3 * (a * gvx - 8.0 * g * dx), a3 * (a * gvy - 8.0 * g * dy))
}

/// scalar.py: `_kernel_term3`.
fn kernel_term3(mask: bool, a: f64, gv: (f64, f64, f64), d: (f64, f64, f64)) -> (f64, f64, f64) {
    if !mask {
        return (0.0, 0.0, 0.0);
    }
    let (gvx, gvy, gvz) = gv;
    let (dx, dy, dz) = d;
    let g = dx * gvx + dy * gvy + dz * gvz;
    let a3 = (a * a) * a;
    (
        a3 * (a * gvx - 8.0 * g * dx),
        a3 * (a * gvy - 8.0 * g * dy),
        a3 * (a * gvz - 8.0 * g * dz),
    )
}

/// scalar.py: `_d_interp_hermite`.
fn d_interp_hermite(t: f64) -> f64 {
    t * (6.0 - 6.0 * t)
}

/// scalar.py: `_d_interp_quintic`.
fn d_interp_quintic(t: f64) -> f64 {
    t * t * (t * (t * 30.0 - 60.0) + 30.0)
}

/// scalar.py: `_d_cubic_lerp`.
fn d_cubic_lerp(a: f64, b: f64, c: f64, d: f64, t: f64) -> f64 {
    let p = (d - c) - (a - b);
    t * t * 3.0 * p + t * 2.0 * ((a - b) - p) + (c - a)
}

/// A corner's two components added to the running sum, as `gx = gx + tx` does.
fn add2(g: (f64, f64), t: (f64, f64)) -> (f64, f64) {
    (g.0 + t.0, g.1 + t.1)
}

/// The 3D `add2`.
fn add3(g: (f64, f64, f64), t: (f64, f64, f64)) -> (f64, f64, f64) {
    (g.0 + t.0, g.1 + t.1, g.2 + t.2)
}

/// scalar.py: `simplex2_gradient`.
fn simplex2_gradient(seed: i64, x: f64, y: f64) -> (f64, f64) {
    let i = fast_floor(x);
    let j = fast_floor(y);
    let xi = x - i as f64;
    let yi = y - j as f64;
    let t = (xi + yi) * G2;
    let x0 = xi - t;
    let y0 = yi - t;
    let ip = wrap32(i.wrapping_mul(PRIME_X));
    let jp = wrap32(j.wrapping_mul(PRIME_Y));
    let ip1 = wrap32(ip + PRIME_X);
    let jp1 = wrap32(jp + PRIME_Y);

    let a = 0.5 - x0 * x0 - y0 * y0;
    let mut g = kernel_term2(a > 0.0, a, grad_vec2(seed, ip, jp), x0, y0);

    let x2 = x0 + (2.0 * G2 - 1.0);
    let y2 = y0 + (2.0 * G2 - 1.0);
    let c = 0.5 - x2 * x2 - y2 * y2;
    g = add2(
        g,
        kernel_term2(c > 0.0, c, grad_vec2(seed, ip1, jp1), x2, y2),
    );

    let (x1, y1, ipn, jpn) = if y0 > x0 {
        (x0 + G2, y0 + (G2 - 1.0), ip, jp1)
    } else {
        (x0 + (G2 - 1.0), y0 + G2, ip1, jp)
    };
    let b = 0.5 - x1 * x1 - y1 * y1;
    g = add2(
        g,
        kernel_term2(b > 0.0, b, grad_vec2(seed, ipn, jpn), x1, y1),
    );

    let s = (g.0 + g.1) * G2;
    ((g.0 - s) * 99.83685446303647, (g.1 - s) * 99.83685446303647)
}

/// scalar.py: `simplex2s_gradient`.
fn simplex2s_gradient(seed: i64, x: f64, y: f64) -> (f64, f64) {
    let i = fast_floor(x);
    let j = fast_floor(y);
    let xi = x - i as f64;
    let yi = y - j as f64;
    let ip = wrap32(i.wrapping_mul(PRIME_X));
    let jp = wrap32(j.wrapping_mul(PRIME_Y));
    let ip1 = wrap32(ip + PRIME_X);
    let jp1 = wrap32(jp + PRIME_Y);
    let t = (xi + yi) * G2;
    let x0 = xi - t;
    let y0 = yi - t;

    let a0 = (2.0 / 3.0) - x0 * x0 - y0 * y0;
    let mut g = kernel_term2(true, a0, grad_vec2(seed, ip, jp), x0, y0);

    let x1 = x0 - (1.0 - 2.0 * G2);
    let y1 = y0 - (1.0 - 2.0 * G2);
    let a1 = (2.0 / 3.0) - x1 * x1 - y1 * y1;
    g = add2(g, kernel_term2(true, a1, grad_vec2(seed, ip1, jp1), x1, y1));

    let xmyi = xi - yi;
    let upper = t > G2;
    let (x2, y2, i2, j2) = if upper {
        if xi + xmyi > 1.0 {
            (
                x0 + (3.0 * G2 - 2.0),
                y0 + (3.0 * G2 - 1.0),
                wrap32(ip + (PRIME_X << 1)),
                jp1,
            )
        } else {
            (x0 + G2, y0 + (G2 - 1.0), ip, jp1)
        }
    } else if xi + xmyi < 0.0 {
        (x0 + (1.0 - G2), y0 - G2, wrap32(ip - PRIME_X), jp)
    } else {
        (x0 + (G2 - 1.0), y0 + G2, ip1, jp)
    };
    let a2 = (2.0 / 3.0) - x2 * x2 - y2 * y2;
    g = add2(
        g,
        kernel_term2(a2 > 0.0, a2, grad_vec2(seed, i2, j2), x2, y2),
    );

    let (x3, y3, i3, j3) = if upper {
        if yi - xmyi > 1.0 {
            (
                x0 + (3.0 * G2 - 1.0),
                y0 + (3.0 * G2 - 2.0),
                ip1,
                wrap32(jp + (PRIME_Y << 1)),
            )
        } else {
            (x0 + (G2 - 1.0), y0 + G2, ip1, jp)
        }
    } else if yi < xmyi {
        (x0 - G2, y0 - (G2 - 1.0), ip, wrap32(jp - PRIME_Y))
    } else {
        (x0 + G2, y0 + (G2 - 1.0), ip, jp1)
    };
    let a3 = (2.0 / 3.0) - x3 * x3 - y3 * y3;
    g = add2(
        g,
        kernel_term2(a3 > 0.0, a3, grad_vec2(seed, i3, j3), x3, y3),
    );

    let s = (g.0 + g.1) * G2;
    ((g.0 - s) * 18.24196194486065, (g.1 - s) * 18.24196194486065)
}

/// scalar.py: `perlin2_gradient`.
fn perlin2_gradient(seed: i64, x: f64, y: f64) -> (f64, f64) {
    let x0 = fast_floor(x);
    let y0 = fast_floor(y);
    let xd0 = x - x0 as f64;
    let yd0 = y - y0 as f64;
    let xd1 = xd0 - 1.0;
    let yd1 = yd0 - 1.0;
    let xs = interp_quintic(xd0);
    let ys = interp_quintic(yd0);
    let dxs = d_interp_quintic(xd0);
    let dys = d_interp_quintic(yd0);
    let x0 = wrap32(x0.wrapping_mul(PRIME_X));
    let y0 = wrap32(y0.wrapping_mul(PRIME_Y));
    let x1 = wrap32(x0 + PRIME_X);
    let y1 = wrap32(y0 + PRIME_Y);
    let (ax, ay) = grad_vec2(seed, x0, y0);
    let (bx, by) = grad_vec2(seed, x1, y0);
    let (cx, cy) = grad_vec2(seed, x0, y1);
    let (ex, ey) = grad_vec2(seed, x1, y1);
    let ga = xd0 * ax + yd0 * ay;
    let gb = xd1 * bx + yd0 * by;
    let gc = xd0 * cx + yd1 * cy;
    let ge = xd1 * ex + yd1 * ey;
    let xf0 = lerp(ga, gb, xs);
    let xf1 = lerp(gc, ge, xs);
    let dx0 = lerp(ax, bx, xs) + (gb - ga) * dxs;
    let dx1 = lerp(cx, ex, xs) + (ge - gc) * dxs;
    let dy0 = lerp(ay, by, xs);
    let dy1 = lerp(cy, ey, xs);
    let gx = lerp(dx0, dx1, ys);
    let gy = lerp(dy0, dy1, ys) + (xf1 - xf0) * dys;
    (gx * 1.4247691104677813, gy * 1.4247691104677813)
}

/// scalar.py: `value2_gradient`.
fn value2_gradient(seed: i64, x: f64, y: f64) -> (f64, f64) {
    let x0 = fast_floor(x);
    let y0 = fast_floor(y);
    let xs = interp_hermite(x - x0 as f64);
    let ys = interp_hermite(y - y0 as f64);
    let dxs = d_interp_hermite(x - x0 as f64);
    let dys = d_interp_hermite(y - y0 as f64);
    let x0 = wrap32(x0.wrapping_mul(PRIME_X));
    let y0 = wrap32(y0.wrapping_mul(PRIME_Y));
    let x1 = wrap32(x0 + PRIME_X);
    let y1 = wrap32(y0 + PRIME_Y);
    let va = val_coord2(seed, x0, y0);
    let vb = val_coord2(seed, x1, y0);
    let vc = val_coord2(seed, x0, y1);
    let ve = val_coord2(seed, x1, y1);
    let xf0 = lerp(va, vb, xs);
    let xf1 = lerp(vc, ve, xs);
    let gx = lerp((vb - va) * dxs, (ve - vc) * dxs, ys);
    let gy = (xf1 - xf0) * dys;
    (gx, gy)
}

/// scalar.py: `_cubic_row_with_d2`: one row's value and d/dx.
fn cubic_row_with_d2(seed: i64, xp: [i64; 4], yp: i64, xs: f64) -> (f64, f64) {
    let a = val_coord2(seed, xp[0], yp);
    let b = val_coord2(seed, xp[1], yp);
    let c = val_coord2(seed, xp[2], yp);
    let d = val_coord2(seed, xp[3], yp);
    (cubic_lerp(a, b, c, d, xs), d_cubic_lerp(a, b, c, d, xs))
}

/// scalar.py: `value_cubic2_gradient`.
fn value_cubic2_gradient(seed: i64, x: f64, y: f64) -> (f64, f64) {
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
    let xp = [x0, x1, x2, x3];
    let (r0, d0) = cubic_row_with_d2(seed, xp, y0, xs);
    let (r1, d1) = cubic_row_with_d2(seed, xp, y1, xs);
    let (r2, d2) = cubic_row_with_d2(seed, xp, y2, xs);
    let (r3, d3) = cubic_row_with_d2(seed, xp, y3, xs);
    let gx = cubic_lerp(d0, d1, d2, d3, ys);
    let gy = d_cubic_lerp(r0, r1, r2, r3, ys);
    (gx * (1.0 / (1.5 * 1.5)), gy * (1.0 / (1.5 * 1.5)))
}

/// scalar.py: `_classic_term`: a corner of classic Simplex, masked where `t` is negative.
fn classic_term(
    seed: i64,
    t: f64,
    gi: i64,
    gj: i64,
    gk: i64,
    d: (f64, f64, f64),
) -> (f64, f64, f64) {
    kernel_term3(t >= 0.0, t, fns_grad_sign3(seed, gi, gj, gk), d)
}

/// scalar.py: `simplex_classic3_gradient`. `int(xf)` of numpy's floor is `as i64`, and its product with a prime
/// wraps, as `simplex_classic3`'s does.
fn simplex_classic3_gradient(seed: i64, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
    let f = FNS_F3 * ((x + y) + z);
    let xf = (x + f).floor();
    let yf = (y + f).floor();
    let zf = (z + f).floor();
    let i = wrap32((xf as i64).wrapping_mul(FNS_PRIME_X));
    let j = wrap32((yf as i64).wrapping_mul(FNS_PRIME_Y));
    let k = wrap32((zf as i64).wrapping_mul(FNS_PRIME_Z));
    let g = FNS_G3 * ((xf + yf) + zf);
    let x0 = x - (xf - g);
    let y0 = y - (yf - g);
    let z0 = z - (zf - g);

    let x_ge_y = x0 >= y0;
    let y_ge_z = y0 >= z0;
    let x_ge_z = x0 >= z0;
    let i1 = x_ge_y && x_ge_z;
    let j1 = !x_ge_y && y_ge_z;
    let k1 = !x_ge_z && !y_ge_z;
    let i2 = x_ge_y || x_ge_z;
    let j2 = !x_ge_y || y_ge_z;
    let k2 = !(x_ge_z && y_ge_z);

    let less_one = |v: f64, step: bool| if step { v - 1.0 } else { v };
    let x1 = less_one(x0, i1) + FNS_G3;
    let y1 = less_one(y0, j1) + FNS_G3;
    let z1 = less_one(z0, k1) + FNS_G3;
    let x2 = less_one(x0, i2) + FNS_F3;
    let y2 = less_one(y0, j2) + FNS_F3;
    let z2 = less_one(z0, k2) + FNS_F3;
    let x3 = x0 + FNS_G33;
    let y3 = y0 + FNS_G33;
    let z3 = z0 + FNS_G33;

    let t0 = ((0.6 - x0 * x0) - y0 * y0) - z0 * z0;
    let t1 = ((0.6 - x1 * x1) - y1 * y1) - z1 * z1;
    let t2 = ((0.6 - x2 * x2) - y2 * y2) - z2 * z2;
    let t3 = ((0.6 - x3 * x3) - y3 * y3) - z3 * z3;
    let ip1 = wrap32(i + FNS_PRIME_X);
    let jp1 = wrap32(j + FNS_PRIME_Y);
    let kp1 = wrap32(k + FNS_PRIME_Z);
    let pick = |step: bool, plus: i64, base: i64| if step { plus } else { base };

    let mut g = classic_term(seed, t3, ip1, jp1, kp1, (x3, y3, z3));
    g = add3(
        g,
        classic_term(
            seed,
            t2,
            pick(i2, ip1, i),
            pick(j2, jp1, j),
            pick(k2, kp1, k),
            (x2, y2, z2),
        ),
    );
    g = add3(
        g,
        classic_term(
            seed,
            t1,
            pick(i1, ip1, i),
            pick(j1, jp1, j),
            pick(k1, kp1, k),
            (x1, y1, z1),
        ),
    );
    g = add3(g, classic_term(seed, t0, i, j, k, (x0, y0, z0)));
    (32.0 * g.0, 32.0 * g.1, 32.0 * g.2)
}

/// scalar.py: `simplex_classic2_gradient`: the 3D gradient at z = 0, its two first components.
fn simplex_classic2_gradient(seed: i64, x: f64, y: f64) -> (f64, f64) {
    let (gx, gy, _gz) = simplex_classic3_gradient(seed, x, y, 0.0);
    (gx, gy)
}

/// scalar.py: `noise_gradient2`: the gradient of `noise_single2` for the six smooth noises; (0, 0) for any other,
/// which the gradient call refuses first.
pub(crate) fn noise_gradient2(noise: NoiseType, seed: i64, x: f64, y: f64) -> (f64, f64) {
    match noise {
        NoiseType::OpenSimplex2 => simplex2_gradient(seed, x, y),
        NoiseType::OpenSimplex2S => simplex2s_gradient(seed, x, y),
        NoiseType::Perlin => perlin2_gradient(seed, x, y),
        NoiseType::ValueCubic => value_cubic2_gradient(seed, x, y),
        NoiseType::Value => value2_gradient(seed, x, y),
        NoiseType::SimplexClassic => simplex_classic2_gradient(seed, x, y),
        NoiseType::WhiteNoise | NoiseType::Cellular => (0.0, 0.0),
    }
}

/// scalar.py: `_transform2_gradient`: the skew's transpose, for the simplex family; identity for every other noise.
pub(crate) fn transform2_gradient(noise: NoiseType, gx: f64, gy: f64) -> (f64, f64) {
    if noise == NoiseType::OpenSimplex2 || noise == NoiseType::OpenSimplex2S {
        let t = (gx + gy) * F2;
        return (gx + t, gy + t);
    }
    (gx, gy)
}

/// scalar.py: `_transform3_gradient`: each rotation's transpose, with `_transform3`'s constants as written.
pub(crate) fn transform3_gradient(
    transform: Transform3D,
    gx: f64,
    gy: f64,
    gz: f64,
) -> (f64, f64, f64) {
    match transform {
        Transform3D::ImproveXyPlanes => {
            let s = (gx + gy) * -0.211324865405187;
            let c = gz * 0.577350269189626;
            (gx + s + c, gy + s + c, (gz - gx - gy) * 0.577350269189626)
        }
        Transform3D::ImproveXzPlanes => {
            let s = (gx + gz) * -0.211324865405187;
            let c = gy * 0.577350269189626;
            (gx + s + c, (gy - gx - gz) * 0.577350269189626, gz + s + c)
        }
        Transform3D::DefaultOpenSimplex2 => {
            let r = (gx + gy + gz) * R3;
            (r - gx, r - gy, r - gz)
        }
        Transform3D::None => (gx, gy, gz),
    }
}
