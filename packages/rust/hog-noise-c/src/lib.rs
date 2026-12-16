//! HogNoise's C interface: the `hog_noise` crate's `Sampler` behind `extern "C"` functions, a header generated from
//! them (`include/hog_noise.h`), and a header-only C++ wrapper (`include/hog_noise.hpp`).
//!
//! The contract is the C interface's spec, `Docs/superpowers/specs/2026-12-16-a-c-interface.md`: S1 names every
//! function, the order of its checks and its messages. Every export returns a status, never unwinds into C, and
//! writes nothing when it refuses.

mod error;
mod params;
mod sampler;

pub use error::{HogNoiseStatus, hog_noise_last_error, hog_noise_version};
pub use params::{
    HogNoiseParams, hog_noise_params_free, hog_noise_params_new, hog_noise_params_set_float,
    hog_noise_params_set_int, hog_noise_params_set_str,
};
pub use sampler::{
    HogNoiseSampler, hog_noise_sample, hog_noise_sample_grid, hog_noise_sample_points,
    hog_noise_sample_points_2d, hog_noise_sample_points_with_gradient,
    hog_noise_sample_points_with_gradient_2d, hog_noise_sampler_free, hog_noise_sampler_new,
    hog_noise_warp_points, hog_noise_warp_points_2d,
};
