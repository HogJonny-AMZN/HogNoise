//! `Sampler`: a checked parameter record and its calls (the Rust spec's *The interface*).
//!
//! Every capability of the hog set is ported, so `Sampler::new` refuses only what `NoiseParams::new` refuses.

use std::fmt;

use crate::cellular::Cell;
use crate::fractal::{Octaves, fractal2, fractal2_with_gradient, fractal3, fractal3_with_gradient};
use crate::gradient::{transform2_gradient, transform3_gradient};
use crate::hash::wrap32;
use crate::noise::Noise;
use crate::params::{
    DERIVATIVES_DESIGN, DomainWarpType, FractalType, NoiseParams, NoiseType, ParamsError,
    PerturbType,
};
use crate::perturb::{Perturb, perturb2, perturb3};
use crate::transform::{transform2, transform3};
use crate::warp::{Warp, warp2, warp3};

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

/// A gradient call refused, before anything is written: Python's `NotImplementedError`, then its `ValueError`, in
/// that order.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum GradientError {
    /// The configuration has no gradient: `hog_noise`'s message, word for word, after the call's name.
    NoGradient(String),
    /// The slices disagree: `out` is one value per point and `out_gradient` `dims` per point, row-major.
    Length(LengthError),
}

impl fmt::Display for GradientError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            GradientError::NoGradient(message) => f.write_str(message),
            GradientError::Length(e) => e.fmt(f),
        }
    }
}

impl std::error::Error for GradientError {}

impl From<LengthError> for GradientError {
    fn from(e: LengthError) -> Self {
        GradientError::Length(e)
    }
}

fn same_lengths(lengths: &[(&'static str, usize)]) -> Result<(), LengthError> {
    if lengths.iter().all(|(_, l)| *l == lengths[0].1) {
        Ok(())
    } else {
        Err(LengthError {
            lengths: lengths.to_vec(),
        })
    }
}

/// The gradient call's check: each coordinate slice and `out` one value per point, `out_gradient` one per axis per
/// point. A miss names every slice, `out_gradient` by its own length.
fn gradient_lengths(
    axes: &[(&'static str, usize)],
    out: usize,
    out_gradient: usize,
) -> Result<(), LengthError> {
    let n = axes[0].1;
    if axes.iter().all(|(_, l)| *l == n)
        && out == n
        && Some(out_gradient) == n.checked_mul(axes.len())
    {
        return Ok(());
    }
    let mut lengths = axes.to_vec();
    lengths.extend([("out", out), ("out_gradient", out_gradient)]);
    Err(LengthError { lengths })
}

/// vectorized.py: `gradient_refusal`, on the noise's own fractal (`noise_fractal_type`): why `params` has no
/// gradient, in its order, or `None`.
fn gradient_refusal(params: &NoiseParams) -> Option<String> {
    let noise = params.noise_type;
    let fractal = params.noise_fractal_type();
    if noise == NoiseType::WhiteNoise {
        return Some(
            "white noise has no derivative: it hashes its coordinates' bits, so it never will have one".into(),
        );
    }
    if params.domain_warp != DomainWarpType::None {
        return Some(format!(
            "the gradient through a domain warp comes in stage 3 of {DERIVATIVES_DESIGN}"
        ));
    }
    if params.perturb != PerturbType::None {
        return Some(format!(
            "the gradient through a perturb comes in stage 3 of {DERIVATIVES_DESIGN}"
        ));
    }
    if noise == NoiseType::Cellular {
        return Some(format!(
            "the gradient of cellular noise comes in stage 4 of {DERIVATIVES_DESIGN}"
        ));
    }
    if fractal == FractalType::SlopeDamped {
        return Some(format!(
            "the gradient of the slope-damped fractal needs second derivatives, which no stage of \
             {DERIVATIVES_DESIGN} plans"
        ));
    }
    if !GRADIENT_FRACTALS.contains(&fractal) {
        return Some(format!(
            "the gradient of PingPong and RigidMulti is not yet planned ({DERIVATIVES_DESIGN})"
        ));
    }
    if !GRADIENT_NOISES.contains(&noise) {
        return Some(format!("noise type {} has no gradient", noise.value()));
    }
    None
}

/// vectorized.py: `_GRADIENT_FRACTALS`.
const GRADIENT_FRACTALS: &[FractalType] = &[
    FractalType::None,
    FractalType::Fbm,
    FractalType::Billow,
    FractalType::Ridged,
];

/// vectorized.py: `_GRADIENT_NOISES`.
const GRADIENT_NOISES: &[NoiseType] = &[
    NoiseType::OpenSimplex2,
    NoiseType::OpenSimplex2S,
    NoiseType::Perlin,
    NoiseType::Value,
    NoiseType::ValueCubic,
    NoiseType::SimplexClassic,
];

/// A checked parameter record, ready to sample.
#[derive(Clone, Debug)]
pub struct Sampler {
    params: NoiseParams,
    /// The record's seed, wrapped to 32 bits once, as every `scalar.py` driver wraps it on entry.
    seed: i64,
    noise: Noise,
    warp: Warp,
    perturb: Perturb,
    octaves: Octaves,
}

impl Sampler {
    /// A sampler for `params`, checked and normalised by `NoiseParams::new` again.
    ///
    /// # Errors
    ///
    /// Whatever `NoiseParams::new` refuses.
    pub fn new(params: &NoiseParams) -> Result<Sampler, ParamsError> {
        // The fields are public, so a record can skip `NoiseParams::new`: check and normalise it here (idempotent).
        let params = &params.clone().new()?;
        Ok(Sampler {
            params: params.clone(),
            seed: wrap32(params.seed),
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
                slope_damping: params.slope_damping,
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
    ///
    /// # Errors
    ///
    /// A `LengthError` when `xs`, `ys`, `zs` and `out` differ in length; `out` is then untouched.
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
    ///
    /// # Errors
    ///
    /// A `LengthError` when `xs`, `ys` and `out` differ in length; `out` is then untouched.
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

    /// `sample_points`' values, bit for bit, into `out`, and their gradient with respect to the caller's
    /// coordinates into `out_gradient`: d/dx, d/dy, d/dz per point, row-major, each rounded to `f32`.
    ///
    /// # Errors
    ///
    /// [`GradientError::NoGradient`] for a configuration with no gradient, checked first; then
    /// [`GradientError::Length`] when `xs`, `ys`, `zs` and `out` differ in length or `out_gradient` is not three
    /// times theirs. Neither writes anything.
    pub fn sample_points_with_gradient(
        &self,
        xs: &[f32],
        ys: &[f32],
        zs: &[f32],
        out: &mut [f32],
        out_gradient: &mut [f32],
    ) -> Result<(), GradientError> {
        self.refuse_gradient("sample_points_with_gradient")?;
        gradient_lengths(
            &[("xs", xs.len()), ("ys", ys.len()), ("zs", zs.len())],
            out.len(),
            out_gradient.len(),
        )?;
        let frequency = self.params.frequency as f32;
        let freq64 = f64::from(frequency);
        let transform = self.params.transform_3d();
        for (i, o) in out.iter_mut().enumerate() {
            let (x, y, z) = (
                (xs[i] * frequency) as f64,
                (ys[i] * frequency) as f64,
                (zs[i] * frequency) as f64,
            );
            let (x, y, z) = transform3(transform, x, y, z);
            let (value, gx, gy, gz) =
                fractal3_with_gradient(&self.noise, &self.octaves, self.seed, x, y, z);
            let (gx, gy, gz) = transform3_gradient(transform, gx, gy, gz);
            *o = value as f32;
            out_gradient[3 * i] = (gx * freq64) as f32;
            out_gradient[3 * i + 1] = (gy * freq64) as f32;
            out_gradient[3 * i + 2] = (gz * freq64) as f32;
        }
        Ok(())
    }

    /// The 2D [`Sampler::sample_points_with_gradient`]: `out_gradient` holds d/dx and d/dy per point.
    ///
    /// # Errors
    ///
    /// As the 3D call's, with `out_gradient` twice the points.
    pub fn sample_points_with_gradient_2d(
        &self,
        xs: &[f32],
        ys: &[f32],
        out: &mut [f32],
        out_gradient: &mut [f32],
    ) -> Result<(), GradientError> {
        self.refuse_gradient("sample_points_with_gradient_2d")?;
        gradient_lengths(
            &[("xs", xs.len()), ("ys", ys.len())],
            out.len(),
            out_gradient.len(),
        )?;
        let frequency = self.params.frequency as f32;
        let freq64 = f64::from(frequency);
        let noise_type = self.params.noise_type;
        for (i, o) in out.iter_mut().enumerate() {
            let (x, y) = ((xs[i] * frequency) as f64, (ys[i] * frequency) as f64);
            let (x, y) = transform2(noise_type, x, y);
            let (value, gx, gy) =
                fractal2_with_gradient(&self.noise, &self.octaves, self.seed, x, y);
            let (gx, gy) = transform2_gradient(noise_type, gx, gy);
            *o = value as f32;
            out_gradient[2 * i] = (gx * freq64) as f32;
            out_gradient[2 * i + 1] = (gy * freq64) as f32;
        }
        Ok(())
    }

    /// scalar.py's callers: `samplers.refuse_gradient`, with `vectorized.gradient_refusal_for`'s reason.
    fn refuse_gradient(&self, call: &str) -> Result<(), GradientError> {
        match gradient_refusal(&self.params) {
            Some(reason) => Err(GradientError::NoGradient(format!(
                "{call}: no gradient for this configuration: {reason}"
            ))),
            None => Ok(()),
        }
    }

    /// The noise on a grid, C order (`x` outermost): cell `[ix, iy, iz]` at `((start + i) as f64 * scale) as f32`.
    pub fn sample_grid(&self, start: [i64; 3], shape: [usize; 3], scales: [f64; 3]) -> Vec<f32> {
        let mut out = vec![0.0; shape[0] * shape[1] * shape[2]];
        self.fill_grid(start, shape, scales, &mut out);
        out
    }

    /// [`Sampler::sample_grid`] into `out`, which holds one value per cell.
    ///
    /// # Errors
    ///
    /// A [`LengthError`] listing `("cells", the shape's product)` and `("out", out.len())` when they differ; `out` is
    /// then untouched.
    pub fn sample_grid_into(
        &self,
        start: [i64; 3],
        shape: [usize; 3],
        scales: [f64; 3],
        out: &mut [f32],
    ) -> Result<(), LengthError> {
        // A product past usize::MAX saturates there, which no slice of f32 can be long enough to match
        let cells = shape[0].saturating_mul(shape[1]).saturating_mul(shape[2]);
        if cells != out.len() {
            return Err(LengthError {
                lengths: vec![("cells", cells), ("out", out.len())],
            });
        }
        self.fill_grid(start, shape, scales, out);
        Ok(())
    }

    /// The grid's values into `out`, whose length is the shape's product.
    fn fill_grid(&self, start: [i64; 3], shape: [usize; 3], scales: [f64; 3], out: &mut [f32]) {
        // A shape with no cells writes nothing; its outer axes are not walked for nothing
        if out.is_empty() {
            return;
        }
        let axis = |a: usize, i: usize| ((start[a] + i as i64) as f64 * scales[a]) as f32;
        let mut cells = out.iter_mut();
        for ix in 0..shape[0] {
            let x = axis(0, ix);
            for iy in 0..shape[1] {
                let y = axis(1, iy);
                for iz in 0..shape[2] {
                    if let Some(cell) = cells.next() {
                        *cell = self.point_3d(x, y, axis(2, iz)) as f32;
                    }
                }
            }
        }
    }

    /// The domain warp alone at each 3D point: the warped raw coordinates, three per point, row-major, each rounded
    /// to `f32` (scalar.py: `warp_3d`).
    ///
    /// # Errors
    ///
    /// A [`LengthError`] when `xs`, `ys` and `zs` differ in length, before anything is computed.
    pub fn warp_points(&self, xs: &[f32], ys: &[f32], zs: &[f32]) -> Result<Vec<f32>, LengthError> {
        same_lengths(&[("xs", xs.len()), ("ys", ys.len()), ("zs", zs.len())])?;
        let mut out = vec![0.0; 3 * xs.len()];
        self.fill_warp3(xs, ys, zs, &mut out);
        Ok(out)
    }

    /// [`Sampler::warp_points`] into `out`, three values per point.
    ///
    /// # Errors
    ///
    /// A [`LengthError`] listing `xs`, `ys`, `zs` and then `out` when the inputs differ in length or `out` is not
    /// three times theirs; `out` is then untouched.
    pub fn warp_points_into(
        &self,
        xs: &[f32],
        ys: &[f32],
        zs: &[f32],
        out: &mut [f32],
    ) -> Result<(), LengthError> {
        let n = xs.len();
        if ys.len() != n || zs.len() != n || n.checked_mul(3) != Some(out.len()) {
            return Err(LengthError {
                lengths: vec![
                    ("xs", n),
                    ("ys", ys.len()),
                    ("zs", zs.len()),
                    ("out", out.len()),
                ],
            });
        }
        self.fill_warp3(xs, ys, zs, out);
        Ok(())
    }

    /// The 3D warp of each point into `out`, three per point; the four lengths agree.
    fn fill_warp3(&self, xs: &[f32], ys: &[f32], zs: &[f32], out: &mut [f32]) {
        for (i, o) in out.as_chunks_mut::<3>().0.iter_mut().enumerate() {
            let (x, y, z) = self.warp3(f64::from(xs[i]), f64::from(ys[i]), f64::from(zs[i]));
            *o = [x as f32, y as f32, z as f32];
        }
    }

    /// The domain warp alone at each 2D point: two per point, row-major (scalar.py: `warp_2d`).
    ///
    /// # Errors
    ///
    /// A [`LengthError`] when `xs` and `ys` differ in length, before anything is computed.
    pub fn warp_points_2d(&self, xs: &[f32], ys: &[f32]) -> Result<Vec<f32>, LengthError> {
        same_lengths(&[("xs", xs.len()), ("ys", ys.len())])?;
        let mut out = vec![0.0; 2 * xs.len()];
        self.fill_warp2(xs, ys, &mut out);
        Ok(out)
    }

    /// [`Sampler::warp_points_2d`] into `out`, two values per point.
    ///
    /// # Errors
    ///
    /// A [`LengthError`] listing `xs`, `ys` and then `out` when the inputs differ in length or `out` is not twice
    /// theirs; `out` is then untouched.
    pub fn warp_points_2d_into(
        &self,
        xs: &[f32],
        ys: &[f32],
        out: &mut [f32],
    ) -> Result<(), LengthError> {
        let n = xs.len();
        if ys.len() != n || n.checked_mul(2) != Some(out.len()) {
            return Err(LengthError {
                lengths: vec![("xs", n), ("ys", ys.len()), ("out", out.len())],
            });
        }
        self.fill_warp2(xs, ys, out);
        Ok(())
    }

    /// The 2D warp of each point into `out`, two per point; the three lengths agree.
    fn fill_warp2(&self, xs: &[f32], ys: &[f32], out: &mut [f32]) {
        for (i, o) in out.as_chunks_mut::<2>().0.iter_mut().enumerate() {
            let (x, y) = self.warp2(f64::from(xs[i]), f64::from(ys[i]));
            *o = [x as f32, y as f32];
        }
    }

    /// scalar.py: `warp2`, on a raw point widened, at the wrapped seed.
    fn warp2(&self, x: f64, y: f64) -> (f64, f64) {
        warp2(&self.warp, self.seed, x, y)
    }

    /// scalar.py: `warp3`, on a raw point widened, at the wrapped seed.
    fn warp3(&self, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
        warp3(&self.warp, self.seed, x, y, z)
    }

    /// scalar.py: `sample_2d`'s body for one point, before its rounding to `f32`: the warp on the raw point, then
    /// the frequency, the noise's transform and the fractal.
    fn point_2d(&self, x: f32, y: f32) -> f64 {
        let p = &self.params;
        let frequency = p.frequency as f32;
        let (x, y) = if self.warp.warp_type == DomainWarpType::None {
            ((x * frequency) as f64, (y * frequency) as f64)
        } else {
            let (xw, yw) = self.warp2(f64::from(x), f64::from(y));
            (xw * self.warp.frequency, yw * self.warp.frequency)
        };
        let (x, y) = if self.perturb.perturb_type == PerturbType::None {
            (x, y)
        } else {
            perturb2(&self.perturb, self.seed, x, y)
        };
        let (x, y) = transform2(p.noise_type, x, y);
        fractal2(&self.noise, &self.octaves, self.seed, x, y)
    }

    /// scalar.py: `sample_one_3d` (and `sample_3d`'s body for one point), before its rounding to `f32`.
    fn point_3d(&self, x: f32, y: f32, z: f32) -> f64 {
        let p = &self.params;
        let frequency = p.frequency as f32;
        let (x, y, z) = if self.warp.warp_type == DomainWarpType::None {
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
        let (x, y, z) = if self.perturb.perturb_type == PerturbType::None {
            (x, y, z)
        } else {
            perturb3(&self.perturb, self.seed, x, y, z)
        };
        let (x, y, z) = transform3(p.transform_3d(), x, y, z);
        fractal3(&self.noise, &self.octaves, self.seed, x, y, z)
    }
}
