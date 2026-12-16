//! HogNoise's C interface: the `hog_noise` crate's `Sampler` behind `extern "C"` functions, a header generated from
//! them (`include/hog_noise.h`), and a header-only C++ wrapper (`include/hog_noise.hpp`).
//!
//! The contract is the C interface's spec, `Docs/superpowers/specs/2026-12-16-a-c-interface.md`: S1 names every
//! function, the order of its checks and its messages. Every export returns a status, never unwinds into C, and
//! writes nothing when it refuses.

mod error;

pub use error::{HogNoiseStatus, hog_noise_last_error, hog_noise_version};
