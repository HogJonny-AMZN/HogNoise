//! The noises' gradients (`scalar.py`'s *gradients* section): each smooth noise's derivative with respect to its
//! input, and the gradient's transforms back to the caller's axes.
//!
//! Each `<noise>_gradient` is the twin of `scalar.py`'s, expression for expression: it gives the derivative only, and
//! the value a call writes is always the value kernel's own. The scale constants are the twins' own literals.
//!
//! Every corner's lattice coordinates are computed before its mask is applied, as `scalar.py`'s are, so an integer
//! step an extreme coordinate can reach is `wrapping_*` here even where the value kernel's twin, which skips a
//! masked corner, leaves it plain.

#![expect(
    clippy::excessive_precision,
    reason = "the constants are scalar.py's, digit for digit"
)]

use crate::fns::{FNS_F3, FNS_G3, FNS_G33, FNS_PRIME_X, FNS_PRIME_Y, FNS_PRIME_Z, fns_hash};
use crate::hash::{
    F2, G2, PRIME_X, PRIME_Y, PRIME_Z, R3, cubic_lerp, fast_floor, fast_round, hash2, hash3,
    interp_hermite, interp_quintic, lerp, val_coord2, val_coord3, wrap32,
};
use crate::params::{NoiseType, Transform3D};
use crate::tables::{GRADIENTS_2D, GRADIENTS_3D};

/// scalar.py: `_grad_vec2`: the gradient `_grad_coord2` dots with, its table widened to `f64`.
fn grad_vec2(seed: i64, xp: i64, yp: i64) -> (f64, f64) {
    let mut h = hash2(seed, xp, yp);
    h ^= h >> 15;
    h &= 127 << 1;
    let h = h as usize;
    (f64::from(GRADIENTS_2D[h]), f64::from(GRADIENTS_2D[h | 1]))
}

/// scalar.py: `_grad_vec3`: the gradient `_grad_coord3` dots with, its table widened to `f64`.
fn grad_vec3(seed: i64, xp: i64, yp: i64, zp: i64) -> (f64, f64, f64) {
    let mut h = hash3(seed, xp, yp, zp);
    h ^= h >> 15;
    h &= 63 << 2;
    let h = h as usize;
    (
        f64::from(GRADIENTS_3D[h]),
        f64::from(GRADIENTS_3D[h | 1]),
        f64::from(GRADIENTS_3D[h | 2]),
    )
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

/// scalar.py: `_sign`: 0.0 at exactly 0.0, and for NaN, which neither comparison holds for.
pub(crate) fn sign(n: f64) -> f64 {
    if n > 0.0 {
        return 1.0;
    }
    if n < 0.0 {
        return -1.0;
    }
    0.0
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

/// scalar.py: `opensimplex2_3_gradient`. Its second lattice is at `~seed`; `int(-1.0 - x0) | 1` truncates.
fn opensimplex2_3_gradient(seed: i64, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
    let mut seed = seed;
    let i = fast_round(x);
    let j = fast_round(y);
    let k = fast_round(z);
    let mut x0 = x - i as f64;
    let mut y0 = y - j as f64;
    let mut z0 = z - k as f64;

    let mut xns = ((-1.0 - x0) as i64) | 1;
    let mut yns = ((-1.0 - y0) as i64) | 1;
    let mut zns = ((-1.0 - z0) as i64) | 1;

    let mut ax0 = xns as f64 * -x0;
    let mut ay0 = yns as f64 * -y0;
    let mut az0 = zns as f64 * -z0;

    let mut ip = wrap32(i.wrapping_mul(PRIME_X));
    let mut jp = wrap32(j.wrapping_mul(PRIME_Y));
    let mut kp = wrap32(k.wrapping_mul(PRIME_Z));

    let mut g = (0.0, 0.0, 0.0);
    let mut a = (0.6 - x0 * x0) - (y0 * y0 + z0 * z0);
    for step in 0..2 {
        let gv = grad_vec3(seed, ip, jp, kp);
        g = add3(g, kernel_term3(a > 0.0, a, gv, (x0, y0, z0)));

        let mx = ax0 >= ay0 && ax0 >= az0;
        let my = !mx && ay0 > ax0 && ay0 >= az0;
        let mz = !mx && !my;
        let x1 = x0 + if mx { xns as f64 } else { 0.0 };
        let y1 = y0 + if my { yns as f64 } else { 0.0 };
        let z1 = z0 + if mz { zns as f64 } else { 0.0 };
        let b = a + 1.0
            - (if mx { xns as f64 * 2.0 * x1 } else { 0.0 })
            - (if my { yns as f64 * 2.0 * y1 } else { 0.0 })
            - (if mz { zns as f64 * 2.0 * z1 } else { 0.0 });
        let i1 = if mx {
            wrap32(ip.wrapping_sub(xns.wrapping_mul(PRIME_X)))
        } else {
            ip
        };
        let j1 = if my {
            wrap32(jp.wrapping_sub(yns.wrapping_mul(PRIME_Y)))
        } else {
            jp
        };
        let k1 = if mz {
            wrap32(kp.wrapping_sub(zns.wrapping_mul(PRIME_Z)))
        } else {
            kp
        };
        let gv = grad_vec3(seed, i1, j1, k1);
        g = add3(g, kernel_term3(b > 0.0, b, gv, (x1, y1, z1)));

        if step == 1 {
            break;
        }

        ax0 = 0.5 - ax0;
        ay0 = 0.5 - ay0;
        az0 = 0.5 - az0;
        x0 = xns as f64 * ax0;
        y0 = yns as f64 * ay0;
        z0 = zns as f64 * az0;
        a = a + (0.75 - ax0) - (ay0 + az0);
        ip = wrap32(ip + ((xns >> 1) & PRIME_X));
        jp = wrap32(jp + ((yns >> 1) & PRIME_Y));
        kp = wrap32(kp + ((zns >> 1) & PRIME_Z));
        xns = xns.wrapping_neg();
        yns = yns.wrapping_neg();
        zns = zns.wrapping_neg();
        seed = !seed;
    }

    let scale = 32.69428253173828125;
    (g.0 * scale, g.1 * scale, g.2 * scale)
}

/// scalar.py: `_os2s_add`: one masked corner of `opensimplex2s_3_gradient`, added to the sum.
fn os2s_add(
    g: (f64, f64, f64),
    mask: bool,
    a: f64,
    seed: i64,
    lattice: (i64, i64, i64),
    d: (f64, f64, f64),
) -> (f64, f64, f64) {
    let gv = grad_vec3(seed, lattice.0, lattice.1, lattice.2);
    add3(g, kernel_term3(mask, a, gv, d))
}

/// scalar.py: `opensimplex2s_3_gradient`: two offset rotated cube grids, the second at `seed2`.
fn opensimplex2s_3_gradient(seed: i64, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
    let i = fast_floor(x);
    let j = fast_floor(y);
    let k = fast_floor(z);
    let xi = x - i as f64;
    let yi = y - j as f64;
    let zi = z - k as f64;

    let ip = wrap32(i.wrapping_mul(PRIME_X));
    let jp = wrap32(j.wrapping_mul(PRIME_Y));
    let kp = wrap32(k.wrapping_mul(PRIME_Z));
    let seed2 = wrap32(seed + 1293373);

    let xn = (-0.5 - xi) as i64;
    let yn = (-0.5 - yi) as i64;
    let zn = (-0.5 - zi) as i64;
    let xn1 = xn | 1;
    let yn1 = yn | 1;
    let zn1 = zn | 1;
    let px_n = xn & PRIME_X;
    let py_n = yn & PRIME_Y;
    let pz_n = zn & PRIME_Z;
    let px_p = !xn & PRIME_X;
    let py_p = !yn & PRIME_Y;
    let pz_p = !zn & PRIME_Z;
    let px2 = xn & (PRIME_X * 2);
    let py2 = yn & wrap32(PRIME_Y << 1);
    let pz2 = zn & wrap32(PRIME_Z << 1);
    let ip1 = wrap32(ip + PRIME_X);
    let jp1 = wrap32(jp + PRIME_Y);
    let kp1 = wrap32(kp + PRIME_Z);
    let (xn1f, yn1f, zn1f) = (xn1 as f64, yn1 as f64, zn1 as f64);

    let mut g = (0.0, 0.0, 0.0);

    let x0 = xi + xn as f64;
    let y0 = yi + yn as f64;
    let z0 = zi + zn as f64;
    let a0 = 0.75 - x0 * x0 - y0 * y0 - z0 * z0;
    let lattice = (wrap32(ip + px_n), wrap32(jp + py_n), wrap32(kp + pz_n));
    g = os2s_add(g, true, a0, seed, lattice, (x0, y0, z0));

    let x1 = xi - 0.5;
    let y1 = yi - 0.5;
    let z1 = zi - 0.5;
    let a1 = 0.75 - x1 * x1 - y1 * y1 - z1 * z1;
    g = os2s_add(g, true, a1, seed2, (ip1, jp1, kp1), (x1, y1, z1));

    let x_flip0 = (xn1 << 1) as f64 * x1;
    let y_flip0 = (yn1 << 1) as f64 * y1;
    let z_flip0 = (zn1 << 1) as f64 * z1;
    let x_flip1 = (-2i64).wrapping_sub(xn << 2) as f64 * x1 - 1.0;
    let y_flip1 = (-2i64).wrapping_sub(yn << 2) as f64 * y1 - 1.0;
    let z_flip1 = (-2i64).wrapping_sub(zn << 2) as f64 * z1 - 1.0;

    let a2 = x_flip0 + a0;
    let m2 = a2 > 0.0;
    let lattice = (wrap32(ip + px_p), wrap32(jp + py_n), wrap32(kp + pz_n));
    g = os2s_add(g, m2, a2, seed, lattice, (x0 - xn1f, y0, z0));
    let a3 = y_flip0 + z_flip0 + a0;
    let m3 = !m2 && a3 > 0.0;
    let lattice = (wrap32(ip + px_n), wrap32(jp + py_p), wrap32(kp + pz_p));
    g = os2s_add(g, m3, a3, seed, lattice, (x0, y0 - yn1f, z0 - zn1f));
    let a4 = x_flip1 + a1;
    let m4 = !m2 && a4 > 0.0;
    let lattice = (wrap32(ip + px2), jp1, kp1);
    g = os2s_add(g, m4, a4, seed2, lattice, (xn1f + x1, y1, z1));

    let a6 = y_flip0 + a0;
    let m6 = a6 > 0.0;
    let lattice = (wrap32(ip + px_n), wrap32(jp + py_p), wrap32(kp + pz_n));
    g = os2s_add(g, m6, a6, seed, lattice, (x0, y0 - yn1f, z0));
    let a7 = x_flip0 + z_flip0 + a0;
    let m7 = !m6 && a7 > 0.0;
    let lattice = (wrap32(ip + px_p), wrap32(jp + py_n), wrap32(kp + pz_p));
    g = os2s_add(g, m7, a7, seed, lattice, (x0 - xn1f, y0, z0 - zn1f));
    let a8 = y_flip1 + a1;
    let m8 = !m6 && a8 > 0.0;
    let lattice = (ip1, wrap32(jp.wrapping_add(py2)), kp1);
    g = os2s_add(g, m8, a8, seed2, lattice, (x1, yn1f + y1, z1));

    let aa = z_flip0 + a0;
    let ma = aa > 0.0;
    let lattice = (wrap32(ip + px_n), wrap32(jp + py_n), wrap32(kp + pz_p));
    g = os2s_add(g, ma, aa, seed, lattice, (x0, y0, z0 - zn1f));
    let ab = x_flip0 + y_flip0 + a0;
    let mb = !ma && ab > 0.0;
    let lattice = (wrap32(ip + px_p), wrap32(jp + py_p), wrap32(kp + pz_n));
    g = os2s_add(g, mb, ab, seed, lattice, (x0 - xn1f, y0 - yn1f, z0));
    let ac = z_flip1 + a1;
    let mc = !ma && ac > 0.0;
    let lattice = (ip1, jp1, wrap32(kp.wrapping_add(pz2)));
    g = os2s_add(g, mc, ac, seed2, lattice, (x1, y1, zn1f + z1));

    let a5 = y_flip1 + z_flip1 + a1;
    let m5 = !m4 && a5 > 0.0;
    let lattice = (
        ip1,
        wrap32(jp.wrapping_add(py2)),
        wrap32(kp.wrapping_add(pz2)),
    );
    g = os2s_add(g, m5, a5, seed2, lattice, (x1, yn1f + y1, zn1f + z1));
    let a9 = x_flip1 + z_flip1 + a1;
    let m9 = !m8 && a9 > 0.0;
    let lattice = (wrap32(ip + px2), jp1, wrap32(kp.wrapping_add(pz2)));
    g = os2s_add(g, m9, a9, seed2, lattice, (xn1f + x1, y1, zn1f + z1));
    let ad = x_flip1 + y_flip1 + a1;
    let md = !mc && ad > 0.0;
    let lattice = (
        wrap32(ip.wrapping_add(xn & wrap32(PRIME_X << 1))),
        wrap32(jp.wrapping_add(py2)),
        kp1,
    );
    g = os2s_add(g, md, ad, seed2, lattice, (xn1f + x1, yn1f + y1, z1));

    let scale = 9.046026385208288;
    (g.0 * scale, g.1 * scale, g.2 * scale)
}

/// scalar.py: `_perlin3_edge`: one edge along x of `perlin3`, as its value, d/dx, d/dy and d/dz. Its arguments are
/// grouped: the edge's two x lattice coordinates, its y and z ones, the two x offsets, the y and z offsets, and the
/// x interpolant with its derivative.
fn perlin3_edge(
    seed: i64,
    x_lattice: (i64, i64),
    yz_lattice: (i64, i64),
    xd: (f64, f64),
    yzd: (f64, f64),
    xs: (f64, f64),
) -> [f64; 4] {
    let (xa, xb) = x_lattice;
    let (yp, zp) = yz_lattice;
    let (xd0, xd1) = xd;
    let (yd, zd) = yzd;
    let (xs, dxs) = xs;
    let (vx0, vy0, vz0) = grad_vec3(seed, xa, yp, zp);
    let (vx1, vy1, vz1) = grad_vec3(seed, xb, yp, zp);
    let g0 = xd0 * vx0 + yd * vy0 + zd * vz0;
    let g1 = xd1 * vx1 + yd * vy1 + zd * vz1;
    [
        lerp(g0, g1, xs),
        lerp(vx0, vx1, xs) + (g1 - g0) * dxs,
        lerp(vy0, vy1, xs),
        lerp(vz0, vz1, xs),
    ]
}

/// scalar.py: `_trilinear_gradient`: four edges along x, each its value, d/dx, d/dy and d/dz, interpolated over y
/// then z.
fn trilinear_gradient(
    e00: [f64; 4],
    e10: [f64; 4],
    e01: [f64; 4],
    e11: [f64; 4],
    s: (f64, f64, f64, f64),
    scale: f64,
) -> (f64, f64, f64) {
    let [v00, x00, y00, z00] = e00;
    let [v10, x10, y10, z10] = e10;
    let [v01, x01, y01, z01] = e01;
    let [v11, x11, y11, z11] = e11;
    let (ys, zs, dys, dzs) = s;
    let f0v = lerp(v00, v10, ys);
    let f0x = lerp(x00, x10, ys);
    let f0y = lerp(y00, y10, ys);
    let f0z = lerp(z00, z10, ys);
    let f1v = lerp(v01, v11, ys);
    let f1x = lerp(x01, x11, ys);
    let f1y = lerp(y01, y11, ys);
    let f1z = lerp(z01, z11, ys);
    let f0y = f0y + (v10 - v00) * dys;
    let f1y = f1y + (v11 - v01) * dys;
    let gx = lerp(f0x, f1x, zs);
    let gy = lerp(f0y, f1y, zs);
    let gz = lerp(f0z, f1z, zs) + (f1v - f0v) * dzs;
    (gx * scale, gy * scale, gz * scale)
}

/// scalar.py: `perlin3_gradient`.
fn perlin3_gradient(seed: i64, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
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
    let dxs = d_interp_quintic(xd0);
    let dys = d_interp_quintic(yd0);
    let dzs = d_interp_quintic(zd0);
    let x0 = wrap32(x0.wrapping_mul(PRIME_X));
    let y0 = wrap32(y0.wrapping_mul(PRIME_Y));
    let z0 = wrap32(z0.wrapping_mul(PRIME_Z));
    let x1 = wrap32(x0 + PRIME_X);
    let y1 = wrap32(y0 + PRIME_Y);
    let z1 = wrap32(z0 + PRIME_Z);
    let (xd, xs) = ((xd0, xd1), (xs, dxs));
    let e00 = perlin3_edge(seed, (x0, x1), (y0, z0), xd, (yd0, zd0), xs);
    let e10 = perlin3_edge(seed, (x0, x1), (y1, z0), xd, (yd1, zd0), xs);
    let e01 = perlin3_edge(seed, (x0, x1), (y0, z1), xd, (yd0, zd1), xs);
    let e11 = perlin3_edge(seed, (x0, x1), (y1, z1), xd, (yd1, zd1), xs);
    trilinear_gradient(
        e00,
        e10,
        e01,
        e11,
        (ys, zs, dys, dzs),
        0.964921414852142333984375,
    )
}

/// scalar.py: `_value3_edge`: one edge along x of `value3`, as its value and d/dx, d/dy and d/dz being 0.
fn value3_edge(seed: i64, xa: i64, xb: i64, yp: i64, zp: i64, xs: f64, dxs: f64) -> [f64; 4] {
    let v0 = val_coord3(seed, xa, yp, zp);
    let v1 = val_coord3(seed, xb, yp, zp);
    [lerp(v0, v1, xs), (v1 - v0) * dxs, 0.0, 0.0]
}

/// scalar.py: `value3_gradient`.
fn value3_gradient(seed: i64, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
    let x0 = fast_floor(x);
    let y0 = fast_floor(y);
    let z0 = fast_floor(z);
    let xs = interp_hermite(x - x0 as f64);
    let ys = interp_hermite(y - y0 as f64);
    let zs = interp_hermite(z - z0 as f64);
    let dxs = d_interp_hermite(x - x0 as f64);
    let dys = d_interp_hermite(y - y0 as f64);
    let dzs = d_interp_hermite(z - z0 as f64);
    let x0 = wrap32(x0.wrapping_mul(PRIME_X));
    let y0 = wrap32(y0.wrapping_mul(PRIME_Y));
    let z0 = wrap32(z0.wrapping_mul(PRIME_Z));
    let x1 = wrap32(x0 + PRIME_X);
    let y1 = wrap32(y0 + PRIME_Y);
    let z1 = wrap32(z0 + PRIME_Z);
    let e00 = value3_edge(seed, x0, x1, y0, z0, xs, dxs);
    let e10 = value3_edge(seed, x0, x1, y1, z0, xs, dxs);
    let e01 = value3_edge(seed, x0, x1, y0, z1, xs, dxs);
    let e11 = value3_edge(seed, x0, x1, y1, z1, xs, dxs);
    trilinear_gradient(e00, e10, e01, e11, (ys, zs, dys, dzs), 1.0)
}

/// scalar.py: `_cubic_row_with_d3`: one row's value and d/dx.
fn cubic_row_with_d3(seed: i64, xp: [i64; 4], yp: i64, zp: i64, xs: f64) -> (f64, f64) {
    let a = val_coord3(seed, xp[0], yp, zp);
    let b = val_coord3(seed, xp[1], yp, zp);
    let c = val_coord3(seed, xp[2], yp, zp);
    let d = val_coord3(seed, xp[3], yp, zp);
    (cubic_lerp(a, b, c, d, xs), d_cubic_lerp(a, b, c, d, xs))
}

/// scalar.py: `_cubic_plane_with_d3`: one z plane of `value_cubic3`, as its value, d/dx and d/dy.
fn cubic_plane_with_d3(
    seed: i64,
    xp: [i64; 4],
    yp: [i64; 4],
    zp: i64,
    xs: f64,
    ys: f64,
) -> (f64, f64, f64) {
    let (r0, d0) = cubic_row_with_d3(seed, xp, yp[0], zp, xs);
    let (r1, d1) = cubic_row_with_d3(seed, xp, yp[1], zp, xs);
    let (r2, d2) = cubic_row_with_d3(seed, xp, yp[2], zp, xs);
    let (r3, d3) = cubic_row_with_d3(seed, xp, yp[3], zp, xs);
    (
        cubic_lerp(r0, r1, r2, r3, ys),
        cubic_lerp(d0, d1, d2, d3, ys),
        d_cubic_lerp(r0, r1, r2, r3, ys),
    )
}

/// scalar.py: `value_cubic3_gradient`.
fn value_cubic3_gradient(seed: i64, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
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
    let x2 = wrap32(x1 + PRIME_X);
    let x3 = wrap32(x1 + wrap32(PRIME_X << 1));
    let y0 = wrap32(y1 - PRIME_Y);
    let y2 = wrap32(y1 + PRIME_Y);
    let y3 = wrap32(y1 + wrap32(PRIME_Y << 1));
    let z0 = wrap32(z1 - PRIME_Z);
    let z2 = wrap32(z1 + PRIME_Z);
    let z3 = wrap32(z1 + wrap32(PRIME_Z << 1));
    let (xp, yp) = ([x0, x1, x2, x3], [y0, y1, y2, y3]);
    let (p0, px0, py0) = cubic_plane_with_d3(seed, xp, yp, z0, xs, ys);
    let (p1, px1, py1) = cubic_plane_with_d3(seed, xp, yp, z1, xs, ys);
    let (p2, px2, py2) = cubic_plane_with_d3(seed, xp, yp, z2, xs, ys);
    let (p3, px3, py3) = cubic_plane_with_d3(seed, xp, yp, z3, xs, ys);
    let scale = 1.0 / (1.5 * 1.5 * 1.5);
    let gx = cubic_lerp(px0, px1, px2, px3, zs);
    let gy = cubic_lerp(py0, py1, py2, py3, zs);
    let gz = d_cubic_lerp(p0, p1, p2, p3, zs);
    (gx * scale, gy * scale, gz * scale)
}

/// scalar.py: `noise_gradient3`: the 3D `noise_gradient2`.
pub(crate) fn noise_gradient3(
    noise: NoiseType,
    seed: i64,
    x: f64,
    y: f64,
    z: f64,
) -> (f64, f64, f64) {
    match noise {
        NoiseType::OpenSimplex2 => opensimplex2_3_gradient(seed, x, y, z),
        NoiseType::OpenSimplex2S => opensimplex2s_3_gradient(seed, x, y, z),
        NoiseType::Perlin => perlin3_gradient(seed, x, y, z),
        NoiseType::ValueCubic => value_cubic3_gradient(seed, x, y, z),
        NoiseType::Value => value3_gradient(seed, x, y, z),
        NoiseType::SimplexClassic => simplex_classic3_gradient(seed, x, y, z),
        NoiseType::WhiteNoise | NoiseType::Cellular => (0.0, 0.0, 0.0),
    }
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
