//! `Sampler`: a checked parameter record and its calls (the Rust spec's *The interface*).
//!
//! A capability this crate has not ported yet is refused at `Sampler::new`, as `Unsupported`, by the names
//! `tests/pending.rs` uses: `fractal:<NAME>` (increment 3's slope-damped fractal is the one left).

use std::fmt;

use crate::cellular::Cell;
use crate::fractal::{Octaves, fractal2, fractal3};
use crate::hash::wrap32;
use crate::noise::Noise;
use crate::params::{
    DomainWarpType, FractalType, NoiseParams, NoiseType, ParamsError, PerturbType,
};
use crate::perturb::{Perturb, perturb2, perturb3};
use crate::transform::{transform2, transform3};
use crate::warp::{Warp, warp2, warp3};

/// The noise types this build has ported.
const NOISES_PORTED: &[NoiseType] = &[
    NoiseType::OpenSimplex2,
    NoiseType::OpenSimplex2S,
    NoiseType::Perlin,
    NoiseType::ValueCubic,
    NoiseType::Value,
    NoiseType::WhiteNoise,
    NoiseType::SimplexClassic,
    NoiseType::Cellular,
];

/// The fractal types this build has ported, beside `None`.
const FRACTALS_PORTED: &[FractalType] = &[
    FractalType::Fbm,
    FractalType::Ridged,
    FractalType::PingPong,
    FractalType::Billow,
    FractalType::RigidMulti,
    FractalType::DomainWarpProgressive,
    FractalType::DomainWarpIndependent,
];

fn noise_capability(noise: NoiseType) -> &'static str {
    match noise {
        NoiseType::OpenSimplex2 => "noise:OPEN_SIMPLEX2",
        NoiseType::OpenSimplex2S => "noise:OPEN_SIMPLEX2S",
        NoiseType::Cellular => "noise:CELLULAR",
        NoiseType::Perlin => "noise:PERLIN",
        NoiseType::ValueCubic => "noise:VALUE_CUBIC",
        NoiseType::Value => "noise:VALUE",
        NoiseType::WhiteNoise => "noise:WHITE_NOISE",
        NoiseType::SimplexClassic => "noise:SIMPLEX_CLASSIC",
    }
}

fn fractal_capability(fractal: FractalType) -> Option<&'static str> {
    match fractal {
        FractalType::None => None,
        FractalType::Fbm => Some("fractal:FBM"),
        FractalType::Ridged => Some("fractal:RIDGED"),
        FractalType::PingPong => Some("fractal:PING_PONG"),
        FractalType::DomainWarpProgressive => Some("fractal:DOMAIN_WARP_PROGRESSIVE"),
        FractalType::DomainWarpIndependent => Some("fractal:DOMAIN_WARP_INDEPENDENT"),
        FractalType::Billow => Some("fractal:BILLOW"),
        FractalType::RigidMulti => Some("fractal:RIGID_MULTI"),
        FractalType::SlopeDamped => Some("fractal:SLOPE_DAMPED"),
    }
}

/// The capabilities `params` needs that this build has not ported, in the order `noise`, `fractal`; empty when
/// `Sampler::new` accepts it.
///
/// Public for the crate's own vectors harness, which holds each name to what a case needs; not part of the spec's
/// interface, so hidden from its documentation.
#[doc(hidden)]
pub fn unported(params: &NoiseParams) -> Vec<&'static str> {
    let mut out = Vec::new();
    if !NOISES_PORTED.contains(&params.noise_type) {
        out.push(noise_capability(params.noise_type));
    }
    if let Some(name) = fractal_capability(params.fractal_type)
        && !FRACTALS_PORTED.contains(&params.fractal_type)
    {
        out.push(name);
    }
    out
}

/// The increment of the Rust port's spec that ports a capability: the slope-damped fractal is the third's, the rest
/// the second's.
fn increment(capability: &str) -> u8 {
    if capability == "fractal:SLOPE_DAMPED" {
        3
    } else {
        2
    }
}

/// Slices of different lengths given to one call; refused before anything is written.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct LengthError {
    /// Each slice's name and length, in the call's order.
    pub lengths: Vec<(&'static str, usize)>,
}

impl fmt::Display for LengthError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let parts: Vec<String> = self
            .lengths
            .iter()
            .map(|(n, l)| format!("{n} {l}"))
            .collect();
        write!(f, "the slices differ in length: {}", parts.join(", "))
    }
}

impl std::error::Error for LengthError {}

fn same_lengths(lengths: &[(&'static str, usize)]) -> Result<(), LengthError> {
    if lengths.iter().all(|(_, l)| *l == lengths[0].1) {
        Ok(())
    } else {
        Err(LengthError {
            lengths: lengths.to_vec(),
        })
    }
}

/// A checked parameter record, ready to sample.
#[derive(Clone, Debug)]
pub struct Sampler {
    params: NoiseParams,
    noise: Noise,
    warp: Warp,
    perturb: Perturb,
    octaves: Octaves,
}

impl Sampler {
    /// A sampler for `params`, refusing as `Unsupported` what this build has not ported, naming each capability.
    pub fn new(params: &NoiseParams) -> Result<Sampler, ParamsError> {
        // The fields are public, so a record can skip `NoiseParams::new`: check and normalise it here (idempotent).
        let params = &params.clone().new()?;
        let missing = unported(params);
        if !missing.is_empty() {
            let named: Vec<String> = missing
                .iter()
                .map(|c| format!("{c} (increment {})", increment(c)))
                .collect();
            return Err(ParamsError::unsupported(
                None,
                format!(
                    "not ported to Rust yet: {}, by the Rust port's spec",
                    named.join(", ")
                ),
            ));
        }
        Ok(Sampler {
            params: params.clone(),
            noise: Noise {
                noise_type: params.noise_type,
                cell: Cell {
                    distance: params.cellular_distance,
                    ret: params.cellular_return,
                    jitter: params.cellular_jitter,
                    lookup: params.cellular_lookup_type,
                    lookup_frequency: params.cellular_lookup_frequency,
                },
            },
            warp: Warp {
                warp_type: params.domain_warp,
                fractal: params.warp_fractal(),
                transform: params.warp_transform_3d(),
                amp: params.domain_warp_amp * params.fractal_bounding(),
                frequency: f64::from(params.frequency as f32),
                octaves: params.octaves,
                lacunarity: params.lacunarity,
                gain: params.gain,
            },
            perturb: Perturb {
                perturb_type: params.perturb,
                bounding: params.fractal_bounding(),
                amp: params.perturb_amp,
                frequency: params.perturb_frequency,
                octaves: params.perturb_octaves,
                lacunarity: params.perturb_lacunarity,
                gain: params.perturb_gain,
                normalise: params.perturb_normalise_length * f64::from(params.frequency as f32),
            },
            octaves: Octaves {
                fractal: params.noise_fractal_type(),
                octaves: params.octaves,
                lacunarity: params.lacunarity,
                gain: params.gain,
                weighted: params.weighted_strength,
                ping_pong: params.ping_pong_strength,
                bounding: params.fractal_bounding(),
            },
        })
    }

    /// The record this sampler samples.
    pub fn params(&self) -> &NoiseParams {
        &self.params
    }

    /// The noise at one 3D point, as `f64`, unrounded: the point is rounded to `f32` first, as every
    /// `hog_noise` driver's is.
    pub fn sample(&self, x: f64, y: f64, z: f64) -> f64 {
        self.point_3d(x as f32, y as f32, z as f32)
    }

    /// The noise at each 3D point, rounded to `f32` into `out`.
    pub fn sample_points(
        &self,
        xs: &[f32],
        ys: &[f32],
        zs: &[f32],
        out: &mut [f32],
    ) -> Result<(), LengthError> {
        same_lengths(&[
            ("xs", xs.len()),
            ("ys", ys.len()),
            ("zs", zs.len()),
            ("out", out.len()),
        ])?;
        for (i, o) in out.iter_mut().enumerate() {
            *o = self.point_3d(xs[i], ys[i], zs[i]) as f32;
        }
        Ok(())
    }

    /// The noise at each 2D point, rounded to `f32` into `out`.
    pub fn sample_points_2d(
        &self,
        xs: &[f32],
        ys: &[f32],
        out: &mut [f32],
    ) -> Result<(), LengthError> {
        same_lengths(&[("xs", xs.len()), ("ys", ys.len()), ("out", out.len())])?;
        for (i, o) in out.iter_mut().enumerate() {
            *o = self.point_2d(xs[i], ys[i]) as f32;
        }
        Ok(())
    }

    /// The noise on a grid, C order (`x` outermost): cell `[ix, iy, iz]` at `((start + i) as f64 * scale) as f32`.
    pub fn sample_grid(&self, start: [i64; 3], shape: [usize; 3], scales: [f64; 3]) -> Vec<f32> {
        let axis = |a: usize, i: usize| ((start[a] + i as i64) as f64 * scales[a]) as f32;
        let mut out = Vec::with_capacity(shape[0] * shape[1] * shape[2]);
        for ix in 0..shape[0] {
            let x = axis(0, ix);
            for iy in 0..shape[1] {
                let y = axis(1, iy);
                for iz in 0..shape[2] {
                    out.push(self.point_3d(x, y, axis(2, iz)) as f32);
                }
            }
        }
        out
    }

    /// The domain warp alone at each 3D point: the warped raw coordinates, three per point, row-major, each rounded
    /// to `f32` (scalar.py: `warp_3d`).
    ///
    /// # Errors
    ///
    /// A [`LengthError`] when `xs`, `ys` and `zs` differ in length, before anything is computed.
    pub fn warp_points(&self, xs: &[f32], ys: &[f32], zs: &[f32]) -> Result<Vec<f32>, LengthError> {
        same_lengths(&[("xs", xs.len()), ("ys", ys.len()), ("zs", zs.len())])?;
        let mut out = Vec::with_capacity(3 * xs.len());
        for i in 0..xs.len() {
            let (x, y, z) = self.warp3(f64::from(xs[i]), f64::from(ys[i]), f64::from(zs[i]));
            out.extend([x as f32, y as f32, z as f32]);
        }
        Ok(out)
    }

    /// The domain warp alone at each 2D point: two per point, row-major (scalar.py: `warp_2d`).
    ///
    /// # Errors
    ///
    /// A [`LengthError`] when `xs` and `ys` differ in length, before anything is computed.
    pub fn warp_points_2d(&self, xs: &[f32], ys: &[f32]) -> Result<Vec<f32>, LengthError> {
        same_lengths(&[("xs", xs.len()), ("ys", ys.len())])?;
        let mut out = Vec::with_capacity(2 * xs.len());
        for i in 0..xs.len() {
            let (x, y) = self.warp2(f64::from(xs[i]), f64::from(ys[i]));
            out.extend([x as f32, y as f32]);
        }
        Ok(out)
    }

    /// scalar.py: `warp2`, on a raw point widened, at the wrapped seed.
    fn warp2(&self, x: f64, y: f64) -> (f64, f64) {
        warp2(&self.warp, wrap32(self.params.seed), x, y)
    }

    /// scalar.py: `warp3`, on a raw point widened, at the wrapped seed.
    fn warp3(&self, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
        warp3(&self.warp, wrap32(self.params.seed), x, y, z)
    }

    /// scalar.py: `sample_2d`'s body for one point, before its rounding to `f32`: the warp on the raw point, then
    /// the frequency, the noise's transform and the fractal.
    fn point_2d(&self, x: f32, y: f32) -> f64 {
        let p = &self.params;
        let frequency = p.frequency as f32;
        let (x, y) = if p.domain_warp == DomainWarpType::None {
            ((x * frequency) as f64, (y * frequency) as f64)
        } else {
            let (xw, yw) = self.warp2(f64::from(x), f64::from(y));
            (xw * self.warp.frequency, yw * self.warp.frequency)
        };
        let (x, y) = if p.perturb == PerturbType::None {
            (x, y)
        } else {
            perturb2(&self.perturb, wrap32(p.seed), x, y)
        };
        let (x, y) = transform2(p.noise_type, x, y);
        fractal2(&self.noise, &self.octaves, wrap32(p.seed), x, y)
    }

    /// scalar.py: `sample_one_3d` (and `sample_3d`'s body for one point), before its rounding to `f32`.
    fn point_3d(&self, x: f32, y: f32, z: f32) -> f64 {
        let p = &self.params;
        let frequency = p.frequency as f32;
        let (x, y, z) = if p.domain_warp == DomainWarpType::None {
            (
                (x * frequency) as f64,
                (y * frequency) as f64,
                (z * frequency) as f64,
            )
        } else {
            let (xw, yw, zw) = self.warp3(f64::from(x), f64::from(y), f64::from(z));
            let f = self.warp.frequency;
            (xw * f, yw * f, zw * f)
        };
        let (x, y, z) = if p.perturb == PerturbType::None {
            (x, y, z)
        } else {
            perturb3(&self.perturb, wrap32(p.seed), x, y, z)
        };
        let (x, y, z) = transform3(p.transform_3d(), x, y, z);
        fractal3(&self.noise, &self.octaves, wrap32(p.seed), x, y, z)
    }
}
