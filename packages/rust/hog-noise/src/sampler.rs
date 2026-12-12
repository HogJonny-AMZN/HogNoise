//! `Sampler`: a checked parameter record and its calls (the Rust spec's *The interface*).
//!
//! A capability this crate has not ported yet is refused at `Sampler::new`, as `Unsupported`, by the names
//! `tests/pending.rs` uses: `noise:<NAME>`, `fractal:<NAME>`, `warp` and `perturb`.

use std::fmt;

use crate::params::{
    DomainWarpType, FractalType, NoiseParams, NoiseType, ParamsError, PerturbType,
};

/// The noise types this build has ported.
const NOISES_PORTED: &[NoiseType] = &[];

/// The fractal types this build has ported, beside `None`.
const FRACTALS_PORTED: &[FractalType] = &[];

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

/// The capabilities `params` needs that this build has not ported, in the order `noise`, `fractal`, `warp`,
/// `perturb`; empty when `Sampler::new` accepts it.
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
    if params.domain_warp != DomainWarpType::None {
        out.push("warp");
    }
    if params.perturb != PerturbType::None {
        out.push("perturb");
    }
    out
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
}

impl Sampler {
    /// A sampler for `params`, refusing as `Unsupported` what this build has not ported, naming each capability.
    pub fn new(params: &NoiseParams) -> Result<Sampler, ParamsError> {
        let missing = unported(params);
        if !missing.is_empty() {
            return Err(ParamsError::unsupported(
                None,
                format!(
                    "not ported to Rust yet: {} (the Rust port's increments)",
                    missing.join(", ")
                ),
            ));
        }
        Ok(Sampler {
            params: params.clone(),
        })
    }

    /// The record this sampler samples.
    pub fn params(&self) -> &NoiseParams {
        &self.params
    }

    /// The noise at one 3D point, as `f64`, unrounded.
    pub fn sample(&self, _x: f64, _y: f64, _z: f64) -> f64 {
        unreachable!("Sampler::new refuses every noise until one is ported")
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
        unreachable!("Sampler::new refuses every noise until one is ported")
    }

    /// The noise at each 2D point, rounded to `f32` into `out`.
    pub fn sample_points_2d(
        &self,
        xs: &[f32],
        ys: &[f32],
        out: &mut [f32],
    ) -> Result<(), LengthError> {
        same_lengths(&[("xs", xs.len()), ("ys", ys.len()), ("out", out.len())])?;
        unreachable!("Sampler::new refuses every noise until one is ported")
    }

    /// The noise on a grid, C order (`x` outermost): cell `[ix, iy, iz]` at `((start + i) as f64 * scale) as f32`.
    pub fn sample_grid(&self, _start: [i64; 3], _shape: [usize; 3], _scales: [f64; 3]) -> Vec<f32> {
        unreachable!("Sampler::new refuses every noise until one is ported")
    }
}
