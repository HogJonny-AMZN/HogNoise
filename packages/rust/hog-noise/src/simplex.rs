//! OpenSimplex2 and OpenSimplex2S, 2D and 3D (`scalar.py`'s `simplex2`, `simplex2s`, `opensimplex2_3` and
//! `opensimplex2s_3`).
//!
//! The point is already skewed (2D, `transform2`) or rotated (3D, `transform3`). Where `scalar.py` mixes
//! an `int` into a float expression the `i64` is widened to `f64` at that place, and the order of
//! operations is `scalar.py`'s throughout.

#![expect(
    clippy::excessive_precision,
    reason = "the constants are scalar.py's, digit for digit"
)]

use crate::hash::{
    G2, PRIME_X, PRIME_Y, PRIME_Z, fast_floor, fast_round, grad_coord2, grad_coord3, wrap32,
};

/// `(a * a) * (a * a)`, the falloff every simplex corner uses.
fn falloff(a: f64) -> f64 {
    (a * a) * (a * a)
}

/// scalar.py: `simplex2`.
pub(crate) fn simplex2(seed: i64, x: f64, y: f64) -> f64 {
    let i = fast_floor(x);
    let j = fast_floor(y);
    let xi = x - i as f64;
    let yi = y - j as f64;
    let t = (xi + yi) * G2;
    let x0 = xi - t;
    let y0 = yi - t;
    let i = wrap32(i.wrapping_mul(PRIME_X));
    let j = wrap32(j.wrapping_mul(PRIME_Y));

    let a = 0.5 - x0 * x0 - y0 * y0;
    let n0 = if a <= 0.0 {
        0.0
    } else {
        falloff(a) * grad_coord2(seed, i, j, x0, y0)
    };

    let c = (2.0 * (1.0 - 2.0 * G2) * (1.0 / G2 - 2.0)) * t
        + ((-2.0 * (1.0 - 2.0 * G2) * (1.0 - 2.0 * G2)) + a);
    let n2 = if c <= 0.0 {
        0.0
    } else {
        let x2 = x0 + (2.0 * G2 - 1.0);
        let y2 = y0 + (2.0 * G2 - 1.0);
        falloff(c) * grad_coord2(seed, wrap32(i + PRIME_X), wrap32(j + PRIME_Y), x2, y2)
    };

    let n1 = if y0 > x0 {
        let x1 = x0 + G2;
        let y1 = y0 + (G2 - 1.0);
        let b = 0.5 - x1 * x1 - y1 * y1;
        if b <= 0.0 {
            0.0
        } else {
            falloff(b) * grad_coord2(seed, i, wrap32(j + PRIME_Y), x1, y1)
        }
    } else {
        let x1 = x0 + (G2 - 1.0);
        let y1 = y0 + G2;
        let b = 0.5 - x1 * x1 - y1 * y1;
        if b <= 0.0 {
            0.0
        } else {
            falloff(b) * grad_coord2(seed, wrap32(i + PRIME_X), j, x1, y1)
        }
    };

    (n0 + n1 + n2) * 99.83685446303647
}

/// scalar.py: `simplex2s`.
pub(crate) fn simplex2s(seed: i64, x: f64, y: f64) -> f64 {
    let i = fast_floor(x);
    let j = fast_floor(y);
    let xi = x - i as f64;
    let yi = y - j as f64;

    let i = wrap32(i.wrapping_mul(PRIME_X));
    let j = wrap32(j.wrapping_mul(PRIME_Y));
    let i1 = wrap32(i + PRIME_X);
    let j1 = wrap32(j + PRIME_Y);

    let t = (xi + yi) * G2;
    let x0 = xi - t;
    let y0 = yi - t;

    let a0 = (2.0 / 3.0) - x0 * x0 - y0 * y0;
    let mut value = falloff(a0) * grad_coord2(seed, i, j, x0, y0);

    let a1 = (2.0 * (1.0 - 2.0 * G2) * (1.0 / G2 - 2.0)) * t
        + ((-2.0 * (1.0 - 2.0 * G2) * (1.0 - 2.0 * G2)) + a0);
    let x1 = x0 - (1.0 - 2.0 * G2);
    let y1 = y0 - (1.0 - 2.0 * G2);
    value += falloff(a1) * grad_coord2(seed, i1, j1, x1, y1);

    // One corner: its offset, its falloff when positive, added in scalar.py's order.
    let mut corner = |xp: i64, yp: i64, x: f64, y: f64| {
        let a = (2.0 / 3.0) - x * x - y * y;
        if a > 0.0 {
            value += falloff(a) * grad_coord2(seed, xp, yp, x, y);
        }
    };

    let xmyi = xi - yi;
    if t > G2 {
        if xi + xmyi > 1.0 {
            corner(
                wrap32(i + (PRIME_X << 1)),
                j1,
                x0 + (3.0 * G2 - 2.0),
                y0 + (3.0 * G2 - 1.0),
            );
        } else {
            corner(i, j1, x0 + G2, y0 + (G2 - 1.0));
        }
        if yi - xmyi > 1.0 {
            corner(
                i1,
                wrap32(j + (PRIME_Y << 1)),
                x0 + (3.0 * G2 - 1.0),
                y0 + (3.0 * G2 - 2.0),
            );
        } else {
            corner(i1, j, x0 + (G2 - 1.0), y0 + G2);
        }
    } else {
        if xi + xmyi < 0.0 {
            corner(wrap32(i - PRIME_X), j, x0 + (1.0 - G2), y0 - G2);
        } else {
            corner(i1, j, x0 + (G2 - 1.0), y0 + G2);
        }
        if yi < xmyi {
            corner(i, wrap32(j - PRIME_Y), x0 - G2, y0 - (G2 - 1.0));
        } else {
            corner(i, j1, x0 + G2, y0 + (G2 - 1.0));
        }
    }

    value * 18.24196194486065
}

/// scalar.py: `opensimplex2_3`. Its second lattice is at `~seed`.
pub(crate) fn opensimplex2_3(seed: i64, x: f64, y: f64, z: f64) -> f64 {
    let mut seed = seed;
    let i = fast_round(x);
    let j = fast_round(y);
    let k = fast_round(z);
    let mut x0 = x - i as f64;
    let mut y0 = y - j as f64;
    let mut z0 = z - k as f64;

    let mut x_nsign = ((-1.0 - x0) as i64) | 1;
    let mut y_nsign = ((-1.0 - y0) as i64) | 1;
    let mut z_nsign = ((-1.0 - z0) as i64) | 1;

    let mut ax0 = x_nsign as f64 * -x0;
    let mut ay0 = y_nsign as f64 * -y0;
    let mut az0 = z_nsign as f64 * -z0;

    let mut i = wrap32(i.wrapping_mul(PRIME_X));
    let mut j = wrap32(j.wrapping_mul(PRIME_Y));
    let mut k = wrap32(k.wrapping_mul(PRIME_Z));

    let mut value = 0.0;
    let mut a = (0.6 - x0 * x0) - (y0 * y0 + z0 * z0);
    for step in 0..2 {
        if a > 0.0 {
            value += falloff(a) * grad_coord3(seed, i, j, k, x0, y0, z0);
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
            value += falloff(b) * grad_coord3(seed, i1, j1, k1, x1, y1, z1);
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
        seed = !seed;
    }

    value * 32.69428253173828125
}

/// scalar.py: `opensimplex2s_3`: two offset rotated cube grids, the second at `seed2`.
pub(crate) fn opensimplex2s_3(seed: i64, x: f64, y: f64, z: f64) -> f64 {
    let i = fast_floor(x);
    let j = fast_floor(y);
    let k = fast_floor(z);
    let xi = x - i as f64;
    let yi = y - j as f64;
    let zi = z - k as f64;

    let i = wrap32(i.wrapping_mul(PRIME_X));
    let j = wrap32(j.wrapping_mul(PRIME_Y));
    let k = wrap32(k.wrapping_mul(PRIME_Z));
    let seed2 = wrap32(seed + 1293373);

    // 0 or -1 per axis: which half of the cell the point sits in (truncation toward zero).
    let x_nmask = (-0.5 - xi) as i64;
    let y_nmask = (-0.5 - yi) as i64;
    let z_nmask = (-0.5 - zi) as i64;

    let x0 = xi + x_nmask as f64;
    let y0 = yi + y_nmask as f64;
    let z0 = zi + z_nmask as f64;
    let a0 = 0.75 - x0 * x0 - y0 * y0 - z0 * z0;
    let mut value = falloff(a0)
        * grad_coord3(
            seed,
            wrap32(i + (x_nmask & PRIME_X)),
            wrap32(j + (y_nmask & PRIME_Y)),
            wrap32(k + (z_nmask & PRIME_Z)),
            x0,
            y0,
            z0,
        );

    let x1 = xi - 0.5;
    let y1 = yi - 0.5;
    let z1 = zi - 0.5;
    let a1 = 0.75 - x1 * x1 - y1 * y1 - z1 * z1;
    value += falloff(a1)
        * grad_coord3(
            seed2,
            wrap32(i + PRIME_X),
            wrap32(j + PRIME_Y),
            wrap32(k + PRIME_Z),
            x1,
            y1,
            z1,
        );

    let x_flip0 = ((x_nmask | 1) << 1) as f64 * x1;
    let y_flip0 = ((y_nmask | 1) << 1) as f64 * y1;
    let z_flip0 = ((z_nmask | 1) << 1) as f64 * z1;
    let x_flip1 = (-2i64).wrapping_sub(x_nmask << 2) as f64 * x1 - 1.0;
    let y_flip1 = (-2i64).wrapping_sub(y_nmask << 2) as f64 * y1 - 1.0;
    let z_flip1 = (-2i64).wrapping_sub(z_nmask << 2) as f64 * z1 - 1.0;
    let (xs, ys, zs) = (
        (x_nmask | 1) as f64,
        (y_nmask | 1) as f64,
        (z_nmask | 1) as f64,
    );
    let py2 = wrap32(PRIME_Y << 1);
    let pz2 = wrap32(PRIME_Z << 1);

    let mut skip5 = false;
    let a2 = x_flip0 + a0;
    if a2 > 0.0 {
        let x2 = x0 - xs;
        value += falloff(a2)
            * grad_coord3(
                seed,
                wrap32(i + (!x_nmask & PRIME_X)),
                wrap32(j + (y_nmask & PRIME_Y)),
                wrap32(k + (z_nmask & PRIME_Z)),
                x2,
                y0,
                z0,
            );
    } else {
        let a3 = y_flip0 + z_flip0 + a0;
        if a3 > 0.0 {
            let y3 = y0 - ys;
            let z3 = z0 - zs;
            value += falloff(a3)
                * grad_coord3(
                    seed,
                    wrap32(i + (x_nmask & PRIME_X)),
                    wrap32(j + (!y_nmask & PRIME_Y)),
                    wrap32(k + (!z_nmask & PRIME_Z)),
                    x0,
                    y3,
                    z3,
                );
        }

        let a4 = x_flip1 + a1;
        if a4 > 0.0 {
            let x4 = xs + x1;
            value += falloff(a4)
                * grad_coord3(
                    seed2,
                    wrap32(i + (x_nmask & (PRIME_X * 2))),
                    wrap32(j + PRIME_Y),
                    wrap32(k + PRIME_Z),
                    x4,
                    y1,
                    z1,
                );
            skip5 = true;
        }
    }

    let mut skip9 = false;
    let a6 = y_flip0 + a0;
    if a6 > 0.0 {
        let y6 = y0 - ys;
        value += falloff(a6)
            * grad_coord3(
                seed,
                wrap32(i + (x_nmask & PRIME_X)),
                wrap32(j + (!y_nmask & PRIME_Y)),
                wrap32(k + (z_nmask & PRIME_Z)),
                x0,
                y6,
                z0,
            );
    } else {
        let a7 = x_flip0 + z_flip0 + a0;
        if a7 > 0.0 {
            let x7 = x0 - xs;
            let z7 = z0 - zs;
            value += falloff(a7)
                * grad_coord3(
                    seed,
                    wrap32(i + (!x_nmask & PRIME_X)),
                    wrap32(j + (y_nmask & PRIME_Y)),
                    wrap32(k + (!z_nmask & PRIME_Z)),
                    x7,
                    y0,
                    z7,
                );
        }

        let a8 = y_flip1 + a1;
        if a8 > 0.0 {
            let y8 = ys + y1;
            value += falloff(a8)
                * grad_coord3(
                    seed2,
                    wrap32(i + PRIME_X),
                    wrap32(j + (y_nmask & py2)),
                    wrap32(k + PRIME_Z),
                    x1,
                    y8,
                    z1,
                );
            skip9 = true;
        }
    }

    let mut skip_d = false;
    let aa = z_flip0 + a0;
    if aa > 0.0 {
        let za = z0 - zs;
        value += falloff(aa)
            * grad_coord3(
                seed,
                wrap32(i + (x_nmask & PRIME_X)),
                wrap32(j + (y_nmask & PRIME_Y)),
                wrap32(k + (!z_nmask & PRIME_Z)),
                x0,
                y0,
                za,
            );
    } else {
        let ab = x_flip0 + y_flip0 + a0;
        if ab > 0.0 {
            let xb = x0 - xs;
            let yb = y0 - ys;
            value += falloff(ab)
                * grad_coord3(
                    seed,
                    wrap32(i + (!x_nmask & PRIME_X)),
                    wrap32(j + (!y_nmask & PRIME_Y)),
                    wrap32(k + (z_nmask & PRIME_Z)),
                    xb,
                    yb,
                    z0,
                );
        }

        let ac = z_flip1 + a1;
        if ac > 0.0 {
            let zc = zs + z1;
            value += falloff(ac)
                * grad_coord3(
                    seed2,
                    wrap32(i + PRIME_X),
                    wrap32(j + PRIME_Y),
                    wrap32(k + (z_nmask & pz2)),
                    x1,
                    y1,
                    zc,
                );
            skip_d = true;
        }
    }

    if !skip5 {
        let a5 = y_flip1 + z_flip1 + a1;
        if a5 > 0.0 {
            let y5 = ys + y1;
            let z5 = zs + z1;
            value += falloff(a5)
                * grad_coord3(
                    seed2,
                    wrap32(i + PRIME_X),
                    wrap32(j + (y_nmask & py2)),
                    wrap32(k + (z_nmask & pz2)),
                    x1,
                    y5,
                    z5,
                );
        }
    }

    if !skip9 {
        let a9 = x_flip1 + z_flip1 + a1;
        if a9 > 0.0 {
            let x9 = xs + x1;
            let z9 = zs + z1;
            value += falloff(a9)
                * grad_coord3(
                    seed2,
                    wrap32(i + (x_nmask & (PRIME_X * 2))),
                    wrap32(j + PRIME_Y),
                    wrap32(k + (z_nmask & pz2)),
                    x9,
                    y1,
                    z9,
                );
        }
    }

    if !skip_d {
        let ad = x_flip1 + y_flip1 + a1;
        if ad > 0.0 {
            let xd = xs + x1;
            let yd = ys + y1;
            value += falloff(ad)
                * grad_coord3(
                    seed2,
                    wrap32(i + (x_nmask & wrap32(PRIME_X << 1))),
                    wrap32(j + (y_nmask & py2)),
                    wrap32(k + PRIME_Z),
                    xd,
                    yd,
                    z1,
                );
        }
    }

    value * 9.046026385208288
}
