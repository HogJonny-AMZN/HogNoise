//! The skews and rotations applied to a frequency-scaled point before the noise (`scalar.py`'s
//! `_transform2` and `_transform3`).

use crate::hash::{F2, R3};
use crate::params::{NoiseType, Transform3D};

/// scalar.py: `_transform2`. The simplex family's skew; identity for every other noise.
pub(crate) fn transform2(noise: NoiseType, x: f64, y: f64) -> (f64, f64) {
    if noise == NoiseType::OpenSimplex2 || noise == NoiseType::OpenSimplex2S {
        let t = (x + y) * F2;
        return (x + t, y + t);
    }
    (x, y)
}

/// scalar.py: `_transform3`.
pub(crate) fn transform3(transform: Transform3D, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
    match transform {
        Transform3D::ImproveXyPlanes => {
            let xy = x + y;
            let s2 = xy * -0.211324865405187;
            let z = z * 0.577350269189626;
            let x = x + (s2 - z);
            let y = y + s2 - z;
            let z = z + xy * 0.577350269189626;
            (x, y, z)
        }
        Transform3D::ImproveXzPlanes => {
            let xz = x + z;
            let s2 = xz * -0.211324865405187;
            let y = y * 0.577350269189626;
            let x = x + (s2 - y);
            let z = z + (s2 - y);
            let y = y + xz * 0.577350269189626;
            (x, y, z)
        }
        Transform3D::DefaultOpenSimplex2 => {
            let r = (x + y + z) * R3;
            (r - x, r - y, r - z)
        }
        Transform3D::None => (x, y, z),
    }
}
