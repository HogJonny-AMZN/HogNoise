//! The reference's 32-bit integer emulation, hashes and interpolation helpers (`scalar.py`'s first section).
//!
//! Integers are `i64` and reduced with [`wrap32`] at the places `scalar.py` reduces them; shifts on them
//! are arithmetic, as numba's are on `int64`. Floats are `f64`, in `scalar.py`'s order of operations, with
//! no fused multiply-add. The gradient tables are `f32`, widened to `f64` where they are read.

use crate::tables::{GRADIENTS_2D, GRADIENTS_3D};

pub(crate) const PRIME_X: i64 = 501_125_321;
pub(crate) const PRIME_Y: i64 = 1_136_930_381;
pub(crate) const PRIME_Z: i64 = 1_720_413_743;
pub(crate) const HASH_MUL: i64 = 0x27D4_EB2D;
pub(crate) const SQRT3: f64 = 1.7320508075688772935274463415059;
pub(crate) const F2: f64 = 0.5 * (SQRT3 - 1.0);
pub(crate) const G2: f64 = (3.0 - SQRT3) / 6.0;
pub(crate) const R3: f64 = 2.0 / 3.0;

/// scalar.py: `_wrap32`. Reduce an `i64` to the `i32` the reference would hold, two's complement.
pub(crate) fn wrap32(v: i64) -> i64 {
    v as i32 as i64
}

/// scalar.py: `_hash2`.
pub(crate) fn hash2(seed: i64, xp: i64, yp: i64) -> i64 {
    wrap32(wrap32(seed ^ xp ^ yp).wrapping_mul(HASH_MUL))
}

/// scalar.py: `_hash3`.
pub(crate) fn hash3(seed: i64, xp: i64, yp: i64, zp: i64) -> i64 {
    wrap32(wrap32(seed ^ xp ^ yp ^ zp).wrapping_mul(HASH_MUL))
}

/// scalar.py: `_val_coord2`.
pub(crate) fn val_coord2(seed: i64, xp: i64, yp: i64) -> f64 {
    val_from_hash(hash2(seed, xp, yp))
}

/// scalar.py: `_val_coord3`.
pub(crate) fn val_coord3(seed: i64, xp: i64, yp: i64, zp: i64) -> f64 {
    val_from_hash(hash3(seed, xp, yp, zp))
}

/// The tail `_val_coord2` and `_val_coord3` share.
fn val_from_hash(h: i64) -> f64 {
    let h = wrap32(h.wrapping_mul(h));
    let h = wrap32(h ^ wrap32(h.wrapping_shl(19)));
    h as f64 * (1.0 / 2147483648.0)
}

/// scalar.py: `_grad_coord2`.
pub(crate) fn grad_coord2(seed: i64, xp: i64, yp: i64, xd: f64, yd: f64) -> f64 {
    let mut h = hash2(seed, xp, yp);
    h ^= h >> 15;
    h &= 127 << 1;
    let h = h as usize;
    xd * GRADIENTS_2D[h] as f64 + yd * GRADIENTS_2D[h | 1] as f64
}

/// scalar.py: `_grad_coord3`.
#[allow(
    clippy::too_many_arguments,
    reason = "scalar.py's signature, argument for argument"
)]
pub(crate) fn grad_coord3(seed: i64, xp: i64, yp: i64, zp: i64, xd: f64, yd: f64, zd: f64) -> f64 {
    let mut h = hash3(seed, xp, yp, zp);
    h ^= h >> 15;
    h &= 63 << 2;
    let h = h as usize;
    xd * GRADIENTS_3D[h] as f64 + yd * GRADIENTS_3D[h | 1] as f64 + zd * GRADIENTS_3D[h | 2] as f64
}

/// scalar.py: `_fast_floor`. The reference's quirk, kept: `(int)f - 1` for any negative `f`, integral or not.
pub(crate) fn fast_floor(f: f64) -> i64 {
    let mut i = f as i64;
    if f < 0.0 {
        i = i.wrapping_sub(1);
    }
    i
}

/// scalar.py: `_fast_round`.
pub(crate) fn fast_round(f: f64) -> i64 {
    if f >= 0.0 {
        (f + 0.5) as i64
    } else {
        (f - 0.5) as i64
    }
}

/// scalar.py: `_lerp`.
pub(crate) fn lerp(a: f64, b: f64, t: f64) -> f64 {
    a + t * (b - a)
}

/// scalar.py: `_interp_hermite`.
pub(crate) fn interp_hermite(t: f64) -> f64 {
    t * t * (3.0 - 2.0 * t)
}

/// scalar.py: `_interp_quintic`.
pub(crate) fn interp_quintic(t: f64) -> f64 {
    t * t * t * (t * (t * 6.0 - 15.0) + 10.0)
}

/// scalar.py: `_cubic_lerp`.
pub(crate) fn cubic_lerp(a: f64, b: f64, c: f64, d: f64, t: f64) -> f64 {
    let p = (d - c) - (a - b);
    t * t * t * p + t * t * ((a - b) - p) + t * (c - a) + b
}

/// scalar.py: `_ping_pong`.
pub(crate) fn ping_pong(t: f64) -> f64 {
    let t = t - ((t * 0.5) as i64).wrapping_mul(2) as f64;
    if t < 1.0 { t } else { 2.0 - t }
}

/// Python's `min(a, b)` on two floats: `a` unless `b < a`.
pub(crate) fn py_min(a: f64, b: f64) -> f64 {
    if b < a { b } else { a }
}

/// Python's `max(a, b)` on two floats, as numba compiles it: `a` unless `b > a`.
pub(crate) fn py_max(a: f64, b: f64) -> f64 {
    if b > a { b } else { a }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn wrap32_reduces_twos_complement() {
        assert_eq!(wrap32(1 << 31), -(1 << 31));
        assert_eq!(wrap32(-(1 << 31)), -(1 << 31));
        assert_eq!(wrap32((1 << 31) - 1), (1 << 31) - 1);
        assert_eq!(wrap32(-(1 << 31) - 1), (1 << 31) - 1);
        assert_eq!(wrap32(1 << 32), 0);
        assert_eq!(wrap32(-1), -1);
    }

    #[test]
    fn fast_floor_keeps_the_reference_quirk() {
        assert_eq!(fast_floor(-1.0), -2);
        assert_eq!(fast_floor(-0.5), -1);
        assert_eq!(fast_floor(0.0), 0);
        assert_eq!(fast_floor(1.5), 1);
    }

    #[test]
    fn fast_round_rounds_half_away_from_zero() {
        assert_eq!(fast_round(0.5), 1);
        assert_eq!(fast_round(-0.5), -1);
        assert_eq!(fast_round(1.4), 1);
        assert_eq!(fast_round(-1.4), -1);
    }

    #[test]
    fn ping_pong_folds() {
        assert_eq!(ping_pong(0.25), 0.25);
        assert_eq!(ping_pong(1.5), 0.5);
        assert_eq!(ping_pong(2.25), 0.25);
    }

    #[test]
    fn py_min_returns_the_first_on_a_tie_or_nan() {
        assert_eq!(py_min(1.0, 2.0), 1.0);
        assert_eq!(py_min(2.0, 1.0), 1.0);
        assert!(py_min(f64::NAN, 1.0).is_nan());
        assert_eq!(py_min(1.0, f64::NAN), 1.0);
    }

    #[test]
    fn py_max_returns_the_first_on_a_tie_or_nan() {
        assert_eq!(py_max(1.0, 2.0), 2.0);
        assert_eq!(py_max(2.0, 1.0), 2.0);
        assert!(py_max(f64::NAN, 1.0).is_nan());
        assert_eq!(py_max(1.0, f64::NAN), 1.0);
        assert_eq!(py_max(0.0, -0.0).to_bits(), 0.0f64.to_bits());
        assert_eq!(py_max(-0.0, 0.0).to_bits(), (-0.0f64).to_bits());
    }

    #[test]
    fn interpolants_hit_their_ends() {
        assert_eq!(lerp(2.0, 4.0, 0.5), 3.0);
        assert_eq!(interp_hermite(1.0), 1.0);
        assert_eq!(interp_quintic(1.0), 1.0);
        assert_eq!(cubic_lerp(0.0, 1.0, 2.0, 3.0, 0.0), 1.0);
    }

    #[test]
    fn hashes_match_python_by_hand() {
        // _hash2(0, 1, 2): (0 ^ 1 ^ 2) * 0x27D4EB2D, wrapped: 3 * 668265261 = 2004795783 (fits).
        assert_eq!(hash2(0, 1, 2), 2_004_795_783);
        // 4 * 668265261 = 2673061044, wrapped: 2673061044 - 2^32 = -1621906252.
        assert_eq!(hash3(0, 1, 2, 7), -1_621_906_252);
        assert!((-1.0..1.0).contains(&val_coord2(1337, PRIME_X, PRIME_Y)));
        assert!(grad_coord2(1337, PRIME_X, PRIME_Y, 0.0, 0.0) == 0.0);
        assert!(grad_coord3(1337, PRIME_X, PRIME_Y, PRIME_Z, 0.0, 0.0, 0.0) == 0.0);
        assert!((-1.0..1.0).contains(&val_coord3(1337, PRIME_X, PRIME_Y, PRIME_Z)));
    }
}
