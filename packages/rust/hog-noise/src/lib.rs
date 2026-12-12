//! HogNoise in Rust: a CPU port of `hog_noise`, held bit for bit to the hog vector set.
//!
//! The contract is the Rust port's spec, `Docs/superpowers/specs/2026-12-12-rust-port.md`, and the port spec,
//! `spec/PORTING.md`.

#![forbid(unsafe_code)]

pub mod params;
pub mod sampler;
pub mod tables;

pub use sampler::{LengthError, Sampler};

pub use params::{
    CellularDistance, CellularReturn, DomainWarpType, ErrorKind, FractalType, NoiseParams,
    NoiseType, Number, ParamValue, ParamsError, PerturbType, Rotation3D, Transform3D,
};
