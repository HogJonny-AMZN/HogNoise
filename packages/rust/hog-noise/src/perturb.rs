//! FastNoiseSIMD's gradient perturb (`scalar.py`'s *gradient perturb* section): its `PERTURB_SWITCH` on the
//! frequency-scaled point, with its own frequency and octaves, and the normalise modes that rescale the point.

use crate::fns::{FNS_PRIME_X, FNS_PRIME_Y, FNS_PRIME_Z, fns_grad_vec};
use crate::hash::{interp_quintic, lerp, wrap32};
use crate::params::PerturbType;

/// The perturb settings `scalar.py`'s `perturb3` takes, beside the seed and the point.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Perturb {
    /// `perturb`.
    pub(crate) perturb_type: PerturbType,
    /// The **noise's** `fractal_bounding`, which a fractal perturb's amplitude takes.
    pub(crate) bounding: f64,
    /// `perturb_amp`.
    pub(crate) amp: f64,
    /// `perturb_frequency`.
    pub(crate) frequency: f64,
    /// `perturb_octaves`.
    pub(crate) octaves: i64,
    /// `perturb_lacunarity`.
    pub(crate) lacunarity: f64,
    /// `perturb_gain`.
    pub(crate) gain: f64,
    /// `perturb_normalise_length` times the noise's frequency as `f32`, widened.
    pub(crate) normalise: f64,
}

/// The lattice coordinate along one axis: numpy's `floor`, then `int()` times the prime, wrapped. `as i64`
/// saturates where numba's `int` is undefined, and the product wraps, so an extreme coordinate cannot panic.
fn primed(floor: f64, prime: i64) -> i64 {
    wrap32((floor as i64).wrapping_mul(prime))
}

/// scalar.py: `_perturb_single3`: one octave, the point plus its interpolated random vector times `amp`.
fn perturb_single3(seed: i64, amp: f64, freq: f64, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
    let xf = x * freq;
    let yf = y * freq;
    let zf = z * freq;
    let xs = xf.floor();
    let ys = yf.floor();
    let zs = zf.floor();
    let x0 = primed(xs, FNS_PRIME_X);
    let y0 = primed(ys, FNS_PRIME_Y);
    let z0 = primed(zs, FNS_PRIME_Z);
    let x1 = wrap32(x0 + FNS_PRIME_X);
    let y1 = wrap32(y0 + FNS_PRIME_Y);
    let z1 = wrap32(z0 + FNS_PRIME_Z);
    let xs = interp_quintic(xf - xs);
    let ys = interp_quintic(yf - ys);
    let zs = interp_quintic(zf - zs);

    let (x000, y000, z000) = fns_grad_vec(seed, x0, y0, z0);
    let (x001, y001, z001) = fns_grad_vec(seed, x0, y0, z1);
    let (x010, y010, z010) = fns_grad_vec(seed, x0, y1, z0);
    let (x011, y011, z011) = fns_grad_vec(seed, x0, y1, z1);
    let (x100, y100, z100) = fns_grad_vec(seed, x1, y0, z0);
    let (x101, y101, z101) = fns_grad_vec(seed, x1, y0, z1);
    let (x110, y110, z110) = fns_grad_vec(seed, x1, y1, z0);
    let (x111, y111, z111) = fns_grad_vec(seed, x1, y1, z1);

    // The bilinear lerp of one z plane's four corners
    let plane =
        |c00: f64, c10: f64, c01: f64, c11: f64| lerp(lerp(c00, c10, xs), lerp(c01, c11, xs), ys);
    let x0y = plane(x000, x100, x010, x110);
    let y0y = plane(y000, y100, y010, y110);
    let z0y = plane(z000, z100, z010, z110);
    let x1y = plane(x001, x101, x011, x111);
    let y1y = plane(y001, y101, y011, y111);
    let z1y = plane(z001, z101, z011, z111);
    (
        lerp(x0y, x1y, zs) * amp + x,
        lerp(y0y, y1y, zs) * amp + y,
        lerp(z0y, z1y, zs) * amp + z,
    )
}

/// scalar.py: `perturb3`: the point `x, y, z`, frequency-scaled, perturbed. The seed falls by one per octave from
/// `wrap32(seed - 1)`, and the types compare by **value**, as scalar.py's `ptype >= PERTURB_NORMALISE` does.
pub(crate) fn perturb3(p: &Perturb, seed: i64, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
    // The reference's SetPerturbAmp: its random vectors are ten bits wide, +-511.5
    let amp = p.amp / 511.5;
    let (mut x, mut y, mut z) = (x, y, z);
    match p.perturb_type {
        PerturbType::Gradient | PerturbType::GradientNormalise => {
            (x, y, z) = perturb_single3(wrap32(seed - 1), amp, p.frequency, x, y, z);
        }
        PerturbType::GradientFractal | PerturbType::GradientFractalNormalise => {
            let mut seed_f = wrap32(seed - 1);
            let mut freq_f = p.frequency;
            let mut amp_f = amp * p.bounding;
            (x, y, z) = perturb_single3(seed_f, amp_f, freq_f, x, y, z);
            for _ in 1..p.octaves {
                freq_f *= p.lacunarity;
                seed_f = wrap32(seed_f - 1);
                amp_f *= p.gain;
                (x, y, z) = perturb_single3(seed_f, amp_f, freq_f, x, y, z);
            }
        }
        PerturbType::None | PerturbType::Normalise => {}
    }
    if p.perturb_type.value() >= PerturbType::Normalise.value() {
        // The reference's approximate rsqrt made NaN of the origin; a zero-length point stays where it is
        let length = (x * x + y * y + z * z).sqrt();
        let inv = if length > 0.0 {
            p.normalise / length
        } else {
            0.0
        };
        x *= inv;
        y *= inv;
        z *= inv;
    }
    (x, y, z)
}

/// scalar.py: `perturb2`: the 3D perturb at z = 0, its z dropped.
pub(crate) fn perturb2(p: &Perturb, seed: i64, x: f64, y: f64) -> (f64, f64) {
    let (x, y, _z) = perturb3(p, seed, x, y, 0.0);
    (x, y)
}

#[cfg(test)]
mod tests {
    use super::*;

    // Every expected value below is scalar.py's own, from its jitted `perturb3` with these arguments.

    fn settings(perturb_type: PerturbType, bounding: f64) -> Perturb {
        Perturb {
            perturb_type,
            bounding,
            amp: 1.0,
            frequency: 0.5,
            octaves: 3,
            lacunarity: 2.0,
            gain: 0.5,
            normalise: 0.01,
        }
    }

    fn bits(v: (f64, f64, f64)) -> [u64; 3] {
        [v.0.to_bits(), v.1.to_bits(), v.2.to_bits()]
    }

    #[test]
    fn the_origin_normalises_to_the_origin_not_nan() {
        let p = settings(PerturbType::Normalise, 1.0);
        assert_eq!(
            bits(perturb3(&p, 1337, 0.0, 0.0, 0.0)),
            bits((0.0, 0.0, 0.0))
        );
        assert_eq!(
            bits(perturb3(&p, 1337, 3.0, 4.0, 0.0)),
            bits((0.006, 0.008, 0.0))
        );
    }

    #[test]
    fn the_gradient_perturbs_match_scalar_py() {
        let p = settings(PerturbType::Gradient, 1.0);
        assert_eq!(
            bits(perturb3(&p, 1337, 1.25, -2.5, 0.75)),
            bits((1.2398250163338198, -2.707044864568474, 1.2370649044906807))
        );
        // GRADIENT_FRACTAL_NORMALISE (5): three octaves from amp * bounding, then the normalise
        let p = settings(PerturbType::GradientFractalNormalise, 0.5714285714285714);
        assert_eq!(
            bits(perturb3(&p, 1337, 1.25, -2.5, 0.75)),
            bits((
                0.0035563766752791247,
                -0.008469130837827098,
                0.003952974550297116
            ))
        );
    }
}
