//! The fractals over the single-octave noises (`scalar.py`'s `fractal2` and `fractal3`), for the types this
//! build has ported: `NONE`, `FBM`, `RIDGED`, `PING_PONG`, `BILLOW` and `RIGID_MULTI`; and the fractals with their
//! gradient (`fractal2_with_gradient` and `fractal3_with_gradient`), for `NONE`, `FBM`, `RIDGED` and `BILLOW`.

use crate::gradient::{noise_gradient2, noise_gradient3, sign, transform2_gradient};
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
    pub(crate) slope_damping: f64,
}

/// The term octave `index` adds to the total from its noise `n`, and the weight its amplitude takes, if any (all
/// but RigidMulti's). `fbm_weight` is the FBm weight's argument: `scalar.py`'s 2D FBm clamps `n + 1` to 2 (line
/// 1773) and its 3D FBm does not (line 1840); the slope-damped fractal takes FBm's. `slope` is the slope-damped
/// fractal's squared length of its octave gradients summed so far, this octave's among them.
fn octave(
    o: &Octaves,
    index: i64,
    n: f64,
    amp: f64,
    fbm_weight: f64,
    slope: f64,
) -> (f64, Option<f64>) {
    match o.fractal {
        FractalType::Fbm => (n * amp, Some(lerp(1.0, fbm_weight * 0.5, o.weighted))),
        // Quilez's: each octave over 1 + k |d|^2, `amp * n` first, not FBm's `n * amp`
        FractalType::SlopeDamped => (
            amp * n / (1.0 + o.slope_damping * slope),
            Some(lerp(1.0, fbm_weight * 0.5, o.weighted)),
        ),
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
    // The slope-damped fractal's octave gradients summed (vectorized._fractal's d)
    let (mut dx, mut dy) = (0.0, 0.0);
    for index in 0..o.octaves {
        let n = single2(noise, seed, x, y);
        if o.fractal == FractalType::SlopeDamped {
            // The same seed as n's, in the caller's axes: 2D takes the gradient back through the skew (the spec's F2)
            let (gx, gy) = noise_gradient2(noise.noise_type, seed, x, y);
            let (gx, gy) = transform2_gradient(noise.noise_type, gx, gy);
            dx += gx;
            dy += gy;
        }
        seed += 1;
        let slope = dx * dx + dy * dy;
        let (term, weight) = octave(o, index, n, amp, py_min(n + 1.0, 2.0), slope);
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

/// The octave loop `fractal2_with_gradient` and `fractal3_with_gradient` share, over `N` axes: `fractal2/3`'s value,
/// operation for operation, and its gradient, for FBm, Ridged and Billow.
///
/// The clamp is the dimensions' one difference, taken from `N` and not from the caller: `scalar.py`'s 2D FBm clamps
/// its weight's `n + 1` to 2 and takes the weight's derivative only below the clamp (`if n + 1.0 < 2.0`); its 3D FBm
/// does neither. Each component's arithmetic is the `scalar.py` line's, component by component.
fn with_gradient<const N: usize>(
    o: &Octaves,
    seed: i64,
    point: [f64; N],
    value: impl Fn(i64, [f64; N]) -> f64,
    gradient: impl Fn(i64, [f64; N]) -> [f64; N],
) -> (f64, [f64; N]) {
    let (mut seed, mut point) = (seed, point);
    let clamp = N == 2;
    let w = o.weighted;
    let mut total = 0.0;
    let mut amp = o.bounding;
    let mut dt = [0.0; N];
    let mut da = [0.0; N];
    let mut scale = 1.0;
    for _ in 0..o.octaves {
        let mut n = value(seed, point);
        let mut dn = gradient(seed, point).map(|c| c * scale);
        seed += 1;
        let step = match o.fractal {
            FractalType::Fbm => {
                total += n * amp;
                for k in 0..N {
                    dt[k] = dt[k] + dn[k] * amp + n * da[k];
                }
                // At the clamp the clamped branch is taken: its derivative is 0
                let below = !clamp || n + 1.0 < 2.0;
                let weight = if clamp { py_min(n + 1.0, 2.0) } else { n + 1.0 };
                let step = lerp(1.0, weight * 0.5, w);
                for k in 0..N {
                    let dw = if below { dn[k] * 0.5 } else { 0.0 };
                    da[k] = da[k] * step + amp * (dw * w);
                }
                step
            }
            FractalType::Ridged => {
                // abs at exactly 0 gives 0
                let sign = sign(n);
                n = n.abs();
                for d in &mut dn {
                    *d *= sign;
                }
                total += (n * -2.0 + 1.0) * amp;
                for k in 0..N {
                    dt[k] = dt[k] + (dn[k] * -2.0) * amp + (n * -2.0 + 1.0) * da[k];
                }
                let step = lerp(1.0, 1.0 - n, w);
                for k in 0..N {
                    da[k] = da[k] * step - amp * (dn[k] * w);
                }
                step
            }
            FractalType::Billow => {
                let sign = sign(n);
                n = n.abs() * 2.0 - 1.0;
                for d in &mut dn {
                    *d = *d * sign * 2.0;
                }
                total += n * amp;
                for k in 0..N {
                    dt[k] = dt[k] + dn[k] * amp + n * da[k];
                }
                let step = lerp(1.0, (n + 1.0) * 0.5, w);
                for k in 0..N {
                    da[k] = da[k] * step + amp * (dn[k] * 0.5 * w);
                }
                step
            }
            other => unreachable!("the gradient call refuses the fractal {other:?}"),
        };
        amp *= step;
        for c in &mut point {
            *c *= o.lacunarity;
        }
        scale *= o.lacunarity;
        amp *= o.gain;
        for d in &mut da {
            *d *= o.gain;
        }
    }
    (total, dt)
}

/// scalar.py: `fractal2_with_gradient`: `fractal2`'s value, operation for operation, and its gradient; None, FBm,
/// Billow and Ridged only.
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
    let (total, [dx, dy]) = with_gradient(
        o,
        seed,
        [x, y],
        |s, [x, y]| single2(noise, s, x, y),
        |s, [x, y]| {
            let (gx, gy) = noise_gradient2(noise.noise_type, s, x, y);
            [gx, gy]
        },
    );
    (total, dx, dy)
}

/// scalar.py: `fractal3_with_gradient`: the 3D `fractal2_with_gradient`.
pub(crate) fn fractal3_with_gradient(
    noise: &Noise,
    o: &Octaves,
    seed: i64,
    x: f64,
    y: f64,
    z: f64,
) -> (f64, f64, f64, f64) {
    if o.fractal == FractalType::None {
        let (gx, gy, gz) = noise_gradient3(noise.noise_type, seed, x, y, z);
        return (single3(noise, seed, x, y, z), gx, gy, gz);
    }
    let (total, [dx, dy, dz]) = with_gradient(
        o,
        seed,
        [x, y, z],
        |s, [x, y, z]| single3(noise, s, x, y, z),
        |s, [x, y, z]| {
            let (gx, gy, gz) = noise_gradient3(noise.noise_type, s, x, y, z);
            [gx, gy, gz]
        },
    );
    (total, dx, dy, dz)
}

/// scalar.py: `fractal3`.
pub(crate) fn fractal3(noise: &Noise, o: &Octaves, seed: i64, x: f64, y: f64, z: f64) -> f64 {
    if o.fractal == FractalType::None {
        return single3(noise, seed, x, y, z);
    }
    let (mut seed, mut x, mut y, mut z) = (seed, x, y, z);
    let mut total = 0.0;
    let mut amp = first_amp(o);
    // The slope-damped fractal's octave gradients summed (vectorized._fractal's d)
    let (mut dx, mut dy, mut dz) = (0.0, 0.0, 0.0);
    for index in 0..o.octaves {
        let n = single3(noise, seed, x, y, z);
        if o.fractal == FractalType::SlopeDamped {
            // The same seed as n's, in the noise's own axes: 3D does not undo its rotation (the spec's F2)
            let (gx, gy, gz) = noise_gradient3(noise.noise_type, seed, x, y, z);
            dx += gx;
            dy += gy;
            dz += gz;
        }
        seed += 1;
        let slope = (dx * dx + dy * dy) + dz * dz;
        let (term, weight) = octave(o, index, n, amp, n + 1.0, slope);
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cellular::Cell;
    use crate::gradient::transform3_gradient;
    use crate::params::{CellularDistance, CellularReturn, NoiseType, Transform3D};

    const NOISE: Noise = Noise {
        noise_type: NoiseType::OpenSimplex2,
        cell: Cell {
            distance: CellularDistance::Euclidean,
            ret: CellularReturn::Distance,
            jitter: 1.0,
            lookup: NoiseType::OpenSimplex2,
            lookup_frequency: 0.2,
        },
    };

    /// One octave of the slope-damped fractal, unweighted: `(amp * n) / (1 + k |g|^2)` with the octave's gradient.
    const ONE: Octaves = Octaves {
        fractal: FractalType::SlopeDamped,
        octaves: 1,
        lacunarity: 2.0,
        gain: 0.5,
        weighted: 0.0,
        ping_pong: 2.0,
        bounding: 0.75,
        slope_damping: 1.0,
    };

    fn damped(n: f64, slope: f64) -> f64 {
        ONE.bounding * n / (1.0 + ONE.slope_damping * slope)
    }

    #[test]
    fn the_slope_damped_octave_takes_2d_s_gradient_transformed_and_3d_s_untransformed() {
        let (seed, x, y, z) = (1337, 0.37, -1.21, 2.05);

        let n = single2(&NOISE, seed, x, y);
        let (gx, gy) = noise_gradient2(NOISE.noise_type, seed, x, y);
        let (tx, ty) = transform2_gradient(NOISE.noise_type, gx, gy);
        let (transformed, raw) = (damped(n, tx * tx + ty * ty), damped(n, gx * gx + gy * gy));
        assert_ne!(
            transformed.to_bits(),
            raw.to_bits(),
            "the point tells the two apart in 2D"
        );
        assert_eq!(
            fractal2(&NOISE, &ONE, seed, x, y).to_bits(),
            transformed.to_bits(),
            "2D"
        );

        // The 3D transforms are rotations, which keep |g|: transformed or not, the damping differs only by rounding.
        // So 3D is held to the untransformed gradient at every point of a set, and the set must hold a point where
        // the rounding tells the two apart under each rotation.
        let rotations = [
            Transform3D::DefaultOpenSimplex2,
            Transform3D::ImproveXyPlanes,
            Transform3D::ImproveXzPlanes,
        ];
        let mut apart = [false; 3];
        for i in 0..64 {
            let step = f64::from(i);
            let (x, y, z) = (x + 0.173 * step, y - 0.291 * step, z + 0.057 * step);
            let n = single3(&NOISE, seed, x, y, z);
            let (gx, gy, gz) = noise_gradient3(NOISE.noise_type, seed, x, y, z);
            let raw = damped(n, (gx * gx + gy * gy) + gz * gz);
            let got = fractal3(&NOISE, &ONE, seed, x, y, z);
            assert_eq!(got.to_bits(), raw.to_bits(), "3D, point {i}");
            for (r, rotation) in rotations.into_iter().enumerate() {
                let (tx, ty, tz) = transform3_gradient(rotation, gx, gy, gz);
                let transformed = damped(n, (tx * tx + ty * ty) + tz * tz);
                apart[r] |= transformed.to_bits() != raw.to_bits();
            }
        }
        assert_eq!(
            apart, [true; 3],
            "a point where each rotation's rounding shows"
        );
    }

    /// Two weighted FBm octaves over a noise that returns 1.5 with a gradient of 1 on every axis, so `n + 1` is past
    /// the clamp. No hog case reaches it: this is the only thing holding 2D's clamp and 3D's lack of one.
    #[test]
    fn the_fbm_gradient_loop_clamps_its_weight_in_2d_and_not_in_3d() {
        const FBM: Octaves = Octaves {
            fractal: FractalType::Fbm,
            octaves: 2,
            weighted: 1.0,
            bounding: 1.0,
            ..ONE
        };
        // 2D: the weight clamps to 2, so the step is 1 and its derivative 0. Octave 0: total 1.5, dt 1. Octave 1
        // (amp 0.5, dn 2): total 1.5 + 0.75, dt 1 + 2 * 0.5.
        let (total, dt) = with_gradient(&FBM, 0, [0.0; 2], |_, _| 1.5, |_, _| [1.0; 2]);
        assert_eq!((total, dt), (2.25, [2.0; 2]), "2D clamps");
        // 3D: the weight is 2.5, so the step is 1.25 and da 0.5. Octave 1 (amp 0.625, da 0.25, dn 2): total
        // 1.5 + 0.9375, dt 1 + 2 * 0.625 + 1.5 * 0.25.
        let (total, dt) = with_gradient(&FBM, 0, [0.0; 3], |_, _| 1.5, |_, _| [1.0; 3]);
        assert_eq!((total, dt), (2.4375, [2.625; 3]), "3D does not");
    }
}
