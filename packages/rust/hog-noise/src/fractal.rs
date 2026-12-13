//! The fractals over the single-octave noises (`scalar.py`'s `fractal2` and `fractal3`), for the types this
//! build has ported: `NONE`, `FBM`, `RIDGED` and `PING_PONG`.

use crate::hash::{lerp, ping_pong, py_min};
use crate::noise::{single2, single3};
use crate::params::{FractalType, NoiseType};

/// The fractal settings `scalar.py`'s drivers pass as kernel arguments.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Octaves {
    pub(crate) fractal: FractalType,
    pub(crate) octaves: i64,
    pub(crate) lacunarity: f64,
    pub(crate) gain: f64,
    pub(crate) weighted: f64,
    pub(crate) ping_pong: f64,
    pub(crate) bounding: f64,
}

/// The octave's weight from its noise `n`, and the term it adds to the total, for one fractal type.
/// `fbm_weight` is the FBm weight's argument: `scalar.py`'s 2D FBm clamps `n + 1` to 2 (line 1773) and
/// its 3D FBm does not (line 1840).
fn octave(o: &Octaves, n: f64, amp: f64, fbm_weight: f64) -> (f64, f64) {
    match o.fractal {
        FractalType::Fbm => (n * amp, lerp(1.0, fbm_weight * 0.5, o.weighted)),
        FractalType::Ridged => {
            let n = n.abs();
            ((n * -2.0 + 1.0) * amp, lerp(1.0, 1.0 - n, o.weighted))
        }
        FractalType::PingPong => {
            let n = ping_pong((n + 1.0) * o.ping_pong);
            ((n - 0.5) * 2.0 * amp, lerp(1.0, n, o.weighted))
        }
        other => unreachable!("Sampler::new refuses the fractal {other:?}"),
    }
}

/// scalar.py: `fractal2`.
pub(crate) fn fractal2(noise: NoiseType, o: &Octaves, seed: i64, x: f64, y: f64) -> f64 {
    if o.fractal == FractalType::None {
        return single2(noise, seed, x, y);
    }
    let (mut seed, mut x, mut y) = (seed, x, y);
    let mut total = 0.0;
    let mut amp = o.bounding;
    for _ in 0..o.octaves {
        let n = single2(noise, seed, x, y);
        seed += 1;
        let (term, weight) = octave(o, n, amp, py_min(n + 1.0, 2.0));
        total += term;
        amp *= weight;
        x *= o.lacunarity;
        y *= o.lacunarity;
        amp *= o.gain;
    }
    total
}

/// scalar.py: `fractal3`.
pub(crate) fn fractal3(noise: NoiseType, o: &Octaves, seed: i64, x: f64, y: f64, z: f64) -> f64 {
    if o.fractal == FractalType::None {
        return single3(noise, seed, x, y, z);
    }
    let (mut seed, mut x, mut y, mut z) = (seed, x, y, z);
    let mut total = 0.0;
    let mut amp = o.bounding;
    for _ in 0..o.octaves {
        let n = single3(noise, seed, x, y, z);
        seed += 1;
        let (term, weight) = octave(o, n, amp, n + 1.0);
        total += term;
        amp *= weight;
        x *= o.lacunarity;
        y *= o.lacunarity;
        z *= o.lacunarity;
        amp *= o.gain;
    }
    total
}
