//! The noises' gradients (`scalar.py`'s *gradients* section): each smooth noise's derivative with respect to its
//! input, and the gradient's transforms back to the caller's axes.
//!
//! Each `<noise>_gradient` is the twin of `scalar.py`'s, expression for expression: it gives the derivative only, and
//! the value a call writes is always the value kernel's own. The scale constants are the twins' own literals.

use crate::hash::{F2, R3};
use crate::params::{NoiseType, Transform3D};

/// scalar.py: `_transform2_gradient`: the skew's transpose, for the simplex family; identity for every other noise.
pub(crate) fn transform2_gradient(noise: NoiseType, gx: f64, gy: f64) -> (f64, f64) {
    if noise == NoiseType::OpenSimplex2 || noise == NoiseType::OpenSimplex2S {
        let t = (gx + gy) * F2;
        return (gx + t, gy + t);
    }
    (gx, gy)
}

/// scalar.py: `_transform3_gradient`: each rotation's transpose, with `_transform3`'s constants as written.
pub(crate) fn transform3_gradient(
    transform: Transform3D,
    gx: f64,
    gy: f64,
    gz: f64,
) -> (f64, f64, f64) {
    match transform {
        Transform3D::ImproveXyPlanes => {
            let s = (gx + gy) * -0.211324865405187;
            let c = gz * 0.577350269189626;
            (gx + s + c, gy + s + c, (gz - gx - gy) * 0.577350269189626)
        }
        Transform3D::ImproveXzPlanes => {
            let s = (gx + gz) * -0.211324865405187;
            let c = gy * 0.577350269189626;
            (gx + s + c, (gy - gx - gz) * 0.577350269189626, gz + s + c)
        }
        Transform3D::DefaultOpenSimplex2 => {
            let r = (gx + gy + gz) * R3;
            (r - gx, r - gy, r - gz)
        }
        Transform3D::None => (gx, gy, gz),
    }
}
