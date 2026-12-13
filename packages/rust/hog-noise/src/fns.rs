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
#[cfg_attr(
    not(test),
    expect(dead_code, reason = "classic Simplex calls it, in the next task")
)]
pub(crate) fn fns_hash(seed: i64, xp: i64, yp: i64, zp: i64) -> i64 {
    let h = mixed(seed, xp, yp, zp);
    (h >> 13) ^ h
}

/// scalar.py: `_fns_grad_coord`: one of twelve edge vectors, by the hash.
#[allow(clippy::too_many_arguments, reason = "scalar.py's signature")]
#[cfg_attr(
    not(test),
    expect(dead_code, reason = "classic Simplex calls it, in the next task")
)]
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
