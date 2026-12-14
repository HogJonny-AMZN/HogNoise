//! The fractals over the single-octave noises (`scalar.py`'s `fractal2` and `fractal3`), for the types this
//! build has ported: `NONE`, `FBM`, `RIDGED`, `PING_PONG`, `BILLOW` and `RIGID_MULTI`.

use crate::gradient::noise_gradient2;
use crate::hash::{lerp, ping_pong, py_min};
use crate::noise::{Noise, single2, single3};
use crate::params::FractalType;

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

/// The term octave `index` adds to the total from its noise `n`, and the weight its amplitude takes, if any (all
/// but RigidMulti's). `fbm_weight` is the FBm weight's argument: `scalar.py`'s 2D FBm clamps `n + 1` to 2 (line
/// 1773) and its 3D FBm does not (line 1840).
fn octave(o: &Octaves, index: i64, n: f64, amp: f64, fbm_weight: f64) -> (f64, Option<f64>) {
    match o.fractal {
        FractalType::Fbm => (n * amp, Some(lerp(1.0, fbm_weight * 0.5, o.weighted))),
        FractalType::Ridged => {
            let n = n.abs();
            ((n * -2.0 + 1.0) * amp, Some(lerp(1.0, 1.0 - n, o.weighted)))
        }
        // FastNoiseSIMD: 1 - |n|, the first octave added and the rest subtracted, its amplitude moved by gain alone
        FractalType::RigidMulti => {
            let n = 1.0 - n.abs();
            (if index == 0 { n * amp } else { -n * amp }, None)
        }
        // FastNoiseSIMD: |n| * 2 - 1, weighted by (n + 1) * 0.5 unclamped, in both dimensions
        FractalType::Billow => {
            let n = n.abs() * 2.0 - 1.0;
            (n * amp, Some(lerp(1.0, (n + 1.0) * 0.5, o.weighted)))
        }
        FractalType::PingPong => {
            let n = ping_pong((n + 1.0) * o.ping_pong);
            ((n - 0.5) * 2.0 * amp, Some(lerp(1.0, n, o.weighted)))
        }
        other => unreachable!("Sampler::new refuses the fractal {other:?}"),
    }
}

/// The amplitude the first octave takes: RigidMulti's is 1.0, every other fractal's the bounding.
fn first_amp(o: &Octaves) -> f64 {
    if o.fractal == FractalType::RigidMulti {
        1.0
    } else {
        o.bounding
    }
}

/// scalar.py: `fractal2`.
pub(crate) fn fractal2(noise: &Noise, o: &Octaves, seed: i64, x: f64, y: f64) -> f64 {
    if o.fractal == FractalType::None {
        return single2(noise, seed, x, y);
    }
    let (mut seed, mut x, mut y) = (seed, x, y);
    let mut total = 0.0;
    let mut amp = first_amp(o);
    for index in 0..o.octaves {
        let n = single2(noise, seed, x, y);
        seed += 1;
        let (term, weight) = octave(o, index, n, amp, py_min(n + 1.0, 2.0));
        total += term;
        if let Some(weight) = weight {
            amp *= weight;
        }
        x *= o.lacunarity;
        y *= o.lacunarity;
        amp *= o.gain;
    }
    total
}

/// scalar.py: `fractal2_with_gradient`. Only `NONE` so far; the others are a stub of zeros.
pub(crate) fn fractal2_with_gradient(
    noise: &Noise,
    o: &Octaves,
    seed: i64,
    x: f64,
    y: f64,
) -> (f64, f64, f64) {
    if o.fractal == FractalType::None {
        let (gx, gy) = noise_gradient2(noise.noise_type, seed, x, y);
        return (single2(noise, seed, x, y), gx, gy);
    }
    (fractal2(noise, o, seed, x, y), 0.0, 0.0)
}

/// scalar.py: `fractal3_with_gradient`. A stub: the value, and a gradient of zeros.
pub(crate) fn fractal3_with_gradient(
    noise: &Noise,
    o: &Octaves,
    seed: i64,
    x: f64,
    y: f64,
    z: f64,
) -> (f64, f64, f64, f64) {
    (fractal3(noise, o, seed, x, y, z), 0.0, 0.0, 0.0)
}

/// scalar.py: `fractal3`.
pub(crate) fn fractal3(noise: &Noise, o: &Octaves, seed: i64, x: f64, y: f64, z: f64) -> f64 {
    if o.fractal == FractalType::None {
        return single3(noise, seed, x, y, z);
    }
    let (mut seed, mut x, mut y, mut z) = (seed, x, y, z);
    let mut total = 0.0;
    let mut amp = first_amp(o);
    for index in 0..o.octaves {
        let n = single3(noise, seed, x, y, z);
        seed += 1;
        let (term, weight) = octave(o, index, n, amp, n + 1.0);
        total += term;
        if let Some(weight) = weight {
            amp *= weight;
        }
        x *= o.lacunarity;
        y *= o.lacunarity;
        z *= o.lacunarity;
        amp *= o.gain;
    }
    total
}
