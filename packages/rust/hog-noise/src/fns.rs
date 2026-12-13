//! FastNoiseSIMD's hash and the noises that are its and not FastNoiseLite's (`scalar.py`'s *white noise* and
//! *classic simplex* sections): white noise, and the hashes classic Simplex and the perturbs share.
//!
//! The hashes are `i64` arithmetic reduced by `wrap32` at the places `scalar.py` reduces, as `hash.rs`'s are.

use crate::hash::wrap32;

/// scalar.py: `_FNS_PRIME_X`.
pub(crate) const FNS_PRIME_X: i64 = 1619;
/// scalar.py: `_FNS_PRIME_Y`.
pub(crate) const FNS_PRIME_Y: i64 = 31337;
/// scalar.py: `_FNS_PRIME_Z`.
pub(crate) const FNS_PRIME_Z: i64 = 6971;
/// scalar.py: `_FNS_HASH_MUL`.
pub(crate) const FNS_HASH_MUL: i64 = 60493;
/// scalar.py: `_FNS_HASH_TO_FLOAT`.
const FNS_HASH_TO_FLOAT: f64 = 1.0 / 2147483648.0;

/// The mixed hash `_fns_val_coord` and `_fns_hash` share: `h = seed ^ xp ^ yp ^ zp`, then `h * h * MUL * h`,
/// wrapped after each product. Each operand is in `i32`'s range, so each product fits in `i64`.
fn mixed(seed: i64, xp: i64, yp: i64, zp: i64) -> i64 {
    let h = wrap32(seed ^ xp ^ yp ^ zp);
    wrap32(wrap32(wrap32(h * h) * FNS_HASH_MUL) * h)
}

/// scalar.py: `_fns_val_coord`.
pub(crate) fn fns_val_coord(seed: i64, xp: i64, yp: i64, zp: i64) -> f64 {
    mixed(seed, xp, yp, zp) as f64 * FNS_HASH_TO_FLOAT
}

/// scalar.py: `_fns_bits`: `v`'s bits as `f32`, read as an `i32`, mixed as `b ^ (b >> 16)` (an arithmetic shift).
pub(crate) fn fns_bits(v: f64) -> i64 {
    let b = i64::from((v as f32).to_bits() as i32);
    b ^ (b >> 16)
}

/// scalar.py: `_fns_hash`.
pub(crate) fn fns_hash(seed: i64, xp: i64, yp: i64, zp: i64) -> i64 {
    let h = mixed(seed, xp, yp, zp);
    (h >> 13) ^ h
}

/// scalar.py: `_fns_grad_vec`, the perturb's: the mixed hash with no shift-xor, ten bits per axis, centred on 0.
pub(crate) fn fns_grad_vec(seed: i64, xp: i64, yp: i64, zp: i64) -> (f64, f64, f64) {
    let h = mixed(seed, xp, yp, zp);
    (
        (h & 1023) as f64 - 511.5,
        ((h >> 10) & 1023) as f64 - 511.5,
        ((h >> 20) & 1023) as f64 - 511.5,
    )
}

/// scalar.py: `_fns_grad_coord`: one of twelve edge vectors, by the hash.
#[allow(clippy::too_many_arguments, reason = "scalar.py's signature")]
pub(crate) fn fns_grad_coord(seed: i64, xp: i64, yp: i64, zp: i64, x: f64, y: f64, z: f64) -> f64 {
    let h = fns_hash(seed, xp, yp, zp);
    let a = h & 13;
    let mut u = if a < 8 { x } else { y };
    let mut v = if a < 2 {
        y
    } else if a == 12 {
        x
    } else {
        z
    };
    if h & 1 != 0 {
        u = -u;
    }
    if h & 2 != 0 {
        v = -v;
    }
    u + v
}

/// scalar.py: `white_noise3`: `x, y, z` frequency-scaled; their `f32` bits are hashed.
pub(crate) fn white_noise3(seed: i64, x: f64, y: f64, z: f64) -> f64 {
    fns_val_coord(
        seed,
        wrap32(fns_bits(x) * FNS_PRIME_X),
        wrap32(fns_bits(y) * FNS_PRIME_Y),
        wrap32(fns_bits(z) * FNS_PRIME_Z),
    )
}

/// scalar.py: `white_noise2`: the 3D function at z = 0, whose mixed bits are 0.
pub(crate) fn white_noise2(seed: i64, x: f64, y: f64) -> f64 {
    fns_val_coord(
        seed,
        wrap32(fns_bits(x) * FNS_PRIME_X),
        wrap32(fns_bits(y) * FNS_PRIME_Y),
        0,
    )
}

/// scalar.py: `_FNS_F3`.
const FNS_F3: f64 = 1.0 / 3.0;
/// scalar.py: `_FNS_G3`.
const FNS_G3: f64 = 1.0 / 6.0;
/// scalar.py: `_FNS_G33`.
const FNS_G33: f64 = (3.0 / 6.0) - 1.0;

/// `x - 1.0` when `step`, else `x`: a corner's offset along one axis.
fn less_one(x: f64, step: bool) -> f64 {
    if step { x - 1.0 } else { x }
}

/// `wrap32(i + prime)` when `step`, else `i`: a corner's hashed coordinate along one axis.
fn plus_prime(i: i64, prime: i64, step: bool) -> i64 {
    if step { wrap32(i + prime) } else { i }
}

/// One corner's term: `t^4 * grad` when `t = ((0.6 - x^2) - y^2) - z^2` is not negative, else nothing.
#[allow(
    clippy::too_many_arguments,
    reason = "scalar.py's corner, inlined there"
)]
fn corner(seed: i64, i: i64, j: i64, k: i64, x: f64, y: f64, z: f64) -> Option<f64> {
    let t = ((0.6 - x * x) - y * y) - z * z;
    if t >= 0.0 {
        let t = t * t;
        Some((t * t) * fns_grad_coord(seed, i, j, k, x, y, z))
    } else {
        None
    }
}

/// scalar.py: `simplex_classic3`, FastNoiseSIMD's `SimplexSingle`.
///
/// `int(xf)` of numpy's floor is `as i64` here, and its product with a prime wraps, so an infinite or huge
/// coordinate gives a number rather than a panic (numba's own `int` of one is undefined).
pub(crate) fn simplex_classic3(seed: i64, x: f64, y: f64, z: f64) -> f64 {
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

    let x1 = less_one(x0, i1) + FNS_G3;
    let y1 = less_one(y0, j1) + FNS_G3;
    let z1 = less_one(z0, k1) + FNS_G3;
    let x2 = less_one(x0, i2) + FNS_F3;
    let y2 = less_one(y0, j2) + FNS_F3;
    let z2 = less_one(z0, k2) + FNS_F3;
    let x3 = x0 + FNS_G33;
    let y3 = y0 + FNS_G33;
    let z3 = z0 + FNS_G33;

    // Summed in scalar.py's order: the far corner first, the origin's last
    let terms = [
        corner(
            seed,
            wrap32(i + FNS_PRIME_X),
            wrap32(j + FNS_PRIME_Y),
            wrap32(k + FNS_PRIME_Z),
            x3,
            y3,
            z3,
        ),
        corner(
            seed,
            plus_prime(i, FNS_PRIME_X, i2),
            plus_prime(j, FNS_PRIME_Y, j2),
            plus_prime(k, FNS_PRIME_Z, k2),
            x2,
            y2,
            z2,
        ),
        corner(
            seed,
            plus_prime(i, FNS_PRIME_X, i1),
            plus_prime(j, FNS_PRIME_Y, j1),
            plus_prime(k, FNS_PRIME_Z, k1),
            x1,
            y1,
            z1,
        ),
        corner(seed, i, j, k, x0, y0, z0),
    ];
    let mut total = 0.0;
    for t in terms.into_iter().flatten() {
        total += t;
    }
    32.0 * total
}

/// scalar.py: `simplex_classic2`: the retired library was 3D only, and its 2D use was z = 0.
pub(crate) fn simplex_classic2(seed: i64, x: f64, y: f64) -> f64 {
    simplex_classic3(seed, x, y, 0.0)
}

#[cfg(test)]
mod tests {
    use super::*;

    // Every expected value below is scalar.py's own, from its jitted functions.

    #[test]
    fn bits_mix_the_f32_pattern_with_its_arithmetic_shift() {
        // -1.0f32 is 0xBF800000, a negative i32; the arithmetic shift fills with ones, and the xor clears the sign
        assert_eq!(fns_bits(-1.0), 1082113920);
        assert_eq!(fns_bits(0.0), 0);
        assert_eq!(fns_bits(-0.0), 2147450880, "-0 has the sign bit, so not 0");
        assert_eq!(fns_bits(1.5), 1069563840);
        assert_eq!(
            fns_bits(1e300),
            2139127680,
            "past f32's range, the bits of infinity"
        );
    }

    #[test]
    fn the_hash_and_value_match_scalar_py() {
        // By hand: 1337 ^ 1619 ^ 31337 ^ 6971 = 25144; 25144 * 25144 = 632220736 (in range); * 60493 =
        // 38244928982848, wrapped -1754788032; * 25144 = -44122390276608, wrapped -191244800; >> 13 is -23346
        // (arithmetic), and -23346 ^ -191244800 = 191263438
        assert_eq!(fns_hash(1337, 1619, 31337, 6971), 191263438);
        assert_eq!(fns_hash(-5, 123456, -98765, 42), 1496144235);
        assert_eq!(
            fns_val_coord(1337, 1619, 31337, 6971).to_bits(),
            (-0.08905529975891113f64).to_bits()
        );
    }

    #[test]
    fn the_perturbs_vector_takes_ten_bits_per_axis_centred() {
        assert_eq!(fns_grad_vec(1337, 1619, 31337, 6971), (0.5, 117.5, 329.5));
        assert_eq!(fns_grad_vec(-5, 123456, -98765, 42), (488.5, -484.5, 109.5));
    }

    #[test]
    fn the_gradient_picks_scalar_pys_edge() {
        assert_eq!(
            fns_grad_coord(1337, 1619, 31337, 6971, 0.25, -0.5, 0.75),
            -0.75
        );
        assert_eq!(fns_grad_coord(-5, 123456, -98765, 42, 0.1, 0.2, 0.3), -0.5);
        assert_eq!(fns_grad_coord(0, 0, 0, 0, 1.0, 2.0, 3.0), 3.0);
    }

    #[test]
    fn white_noise_matches_scalar_py_and_2d_is_3d_at_z_0() {
        assert_eq!(
            white_noise3(1337, 0.5, -1.25, 3.0).to_bits(),
            0.6342896767891943f64.to_bits()
        );
        assert_eq!(
            white_noise2(1337, 0.5, -1.25).to_bits(),
            0.17087402427569032f64.to_bits()
        );
        assert_eq!(
            white_noise3(1337, 0.5, -1.25, 0.0).to_bits(),
            white_noise2(1337, 0.5, -1.25).to_bits()
        );
    }
}
