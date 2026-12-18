//! The MSL emitter: HogNoise's `noise.wgsl` as Metal Shading Language, through naga's library, with binding `n` at
//! `[[buffer(n)]]` and the sizes buffer after the last binding.
//!
//! The contract is the Metal spec, `Docs/superpowers/specs/2026-12-17-metal-shaders.md`, S1 and S2.

#![forbid(unsafe_code)]

/// The naga version this crate is built from: the shaders' pin, `apps/hog-noise-tools/naga-version.txt`.
pub const NAGA_VERSION: &str = "29.0.2";

/// The Metal Shading Language version written, as `(major, minor)`.
pub const LANG_VERSION: (u8, u8) = (2, 1);
