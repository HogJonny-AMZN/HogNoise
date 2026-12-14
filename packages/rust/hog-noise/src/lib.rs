//! HogNoise in Rust: a CPU port of `hog_noise`, held bit for bit to the hog vector set.
//!
//! The contract is the Rust port's spec, `Docs/superpowers/specs/2026-12-12-rust-port.md`, and the port spec,
//! `spec/PORTING.md`.

#![forbid(unsafe_code)]

mod cellular;
mod fns;
mod fractal;
mod gradient;
mod hash;
mod noise;
pub mod params;
mod perturb;
pub mod sampler;
mod simplex;
pub mod tables;
mod transform;
mod warp;

pub use sampler::{GradientError, LengthError, Sampler};

/// The README's example, compiled and run by `cargo test` so it cannot drift.
#[cfg(doctest)]
#[doc = include_str!("../README.md")]
pub struct ReadmeDoctests;

pub use params::{
    CellularDistance, CellularReturn, DomainWarpType, ErrorKind, FractalType, NoiseParams,
    NoiseType, Number, ParamValue, ParamsError, PerturbType, Rotation3D, Transform3D,
};
