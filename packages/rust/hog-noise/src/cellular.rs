//! Cellular (Worley) noise (`scalar.py`'s *cellular* section): every distance and return, FastNoiseSIMD's
//! NoiseLookup and Cave among them.
//!
//! A cell index comes from `fast_round`, a saturated `as i64` at an extreme coordinate, so the 3 x 3 (x 3) scan is
//! written as three offsets added with `wrapping_add`, not as a `Range`, and each product with a prime wraps.

use crate::hash::{PRIME_X, PRIME_Y, PRIME_Z, fast_round, hash2, hash3, py_max, py_min, wrap32};
use crate::noise::{lookup_single2, lookup_single3};
use crate::params::{CellularDistance, CellularReturn, NoiseType};
use crate::tables::{RAND_VECS_2D, RAND_VECS_3D};

/// The cellular settings `scalar.py`'s kernels take: `cell_dist`, `cell_ret`, `cell_jitter`, `lookup_type` and
/// `lookup_freq`.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Cell {
    pub(crate) distance: CellularDistance,
    pub(crate) ret: CellularReturn,
    pub(crate) jitter: f64,
    pub(crate) lookup: NoiseType,
    pub(crate) lookup_frequency: f64,
}

/// What a scan finds: the two nearest distances, the nearest cell's hash, and its jittered point.
struct Nearest<const D: usize> {
    distance0: f64,
    distance1: f64,
    closest_hash: i64,
    cell: [f64; D],
}

/// One candidate's distance, by the metric: `axes` are the offsets from the point to the jittered cell point.
fn distance<const D: usize>(metric: CellularDistance, axes: [f64; D]) -> f64 {
    let manhattan = || axes.iter().skip(1).fold(axes[0].abs(), |s, a| s + a.abs());
    let euclidean = || {
        axes.iter()
            .skip(1)
            .fold(axes[0] * axes[0], |s, a| s + a * a)
    };
    match metric {
        CellularDistance::Manhattan => manhattan(),
        CellularDistance::Hybrid => manhattan() + euclidean(),
        CellularDistance::Natural => manhattan() * euclidean(),
        CellularDistance::Euclidean | CellularDistance::EuclideanSq => euclidean(),
    }
}

impl<const D: usize> Nearest<D> {
    fn new() -> Self {
        Self {
            distance0: 1e10,
            distance1: 1e10,
            closest_hash: 0,
            cell: [0.0; D],
        }
    }

    /// scalar.py's scan body for one candidate: `distance1 = max(min(distance1, new), distance0)`, then the nearest.
    fn consider(&mut self, new_distance: f64, h: i64, cell: [f64; D]) {
        self.distance1 = py_max(py_min(self.distance1, new_distance), self.distance0);
        if new_distance < self.distance0 {
            self.distance0 = new_distance;
            self.closest_hash = h;
            self.cell = cell;
        }
    }
}

/// The first primed coordinate of a scan, `wrap32((r - 1) * prime)`, wrapping where `r` is saturated.
fn first_primed(r: i64, prime: i64) -> i64 {
    wrap32(r.wrapping_sub(1).wrapping_mul(prime))
}

/// scalar.py: `_cellular2_scan`.
fn scan2(cell: &Cell, seed: i64, x: f64, y: f64) -> Nearest<2> {
    let xr = fast_round(x);
    let yr = fast_round(y);
    let mut nearest = Nearest::new();
    let jitter = 0.43701595 * cell.jitter;
    let mut x_primed = first_primed(xr, PRIME_X);
    let y_primed_base = first_primed(yr, PRIME_Y);
    for dx in -1..=1 {
        let xi = xr.wrapping_add(dx) as f64;
        let mut y_primed = y_primed_base;
        for dy in -1..=1 {
            let yi = yr.wrapping_add(dy) as f64;
            let h = hash2(seed, x_primed, y_primed);
            let idx = (h & (255 << 1)) as usize;
            let rx = f64::from(RAND_VECS_2D[idx]) * jitter;
            let ry = f64::from(RAND_VECS_2D[idx | 1]) * jitter;
            let vec_x = (xi - x) + rx;
            let vec_y = (yi - y) + ry;
            nearest.consider(
                distance(cell.distance, [vec_x, vec_y]),
                h,
                [xi + rx, yi + ry],
            );
            y_primed = wrap32(y_primed + PRIME_Y);
        }
        x_primed = wrap32(x_primed + PRIME_X);
    }
    nearest
}

/// scalar.py: `_cellular3_scan`.
fn scan3(cell: &Cell, seed: i64, x: f64, y: f64, z: f64) -> Nearest<3> {
    let xr = fast_round(x);
    let yr = fast_round(y);
    let zr = fast_round(z);
    let mut nearest = Nearest::new();
    let jitter = 0.39614353 * cell.jitter;
    let mut x_primed = first_primed(xr, PRIME_X);
    let y_primed_base = first_primed(yr, PRIME_Y);
    let z_primed_base = first_primed(zr, PRIME_Z);
    for dx in -1..=1 {
        let xi = xr.wrapping_add(dx) as f64;
        let mut y_primed = y_primed_base;
        for dy in -1..=1 {
            let yi = yr.wrapping_add(dy) as f64;
            let mut z_primed = z_primed_base;
            for dz in -1..=1 {
                let zi = zr.wrapping_add(dz) as f64;
                let h = hash3(seed, x_primed, y_primed, z_primed);
                let idx = (h & (255 << 2)) as usize;
                let rx = f64::from(RAND_VECS_3D[idx]) * jitter;
                let ry = f64::from(RAND_VECS_3D[idx | 1]) * jitter;
                let rz = f64::from(RAND_VECS_3D[idx | 2]) * jitter;
                let vec_x = (xi - x) + rx;
                let vec_y = (yi - y) + ry;
                let vec_z = (zi - z) + rz;
                nearest.consider(
                    distance(cell.distance, [vec_x, vec_y, vec_z]),
                    h,
                    [xi + rx, yi + ry, zi + rz],
                );
                z_primed = wrap32(z_primed + PRIME_Z);
            }
            y_primed = wrap32(y_primed + PRIME_Y);
        }
        x_primed = wrap32(x_primed + PRIME_X);
    }
    nearest
}

/// `_cellular_finish`'s first step: under Euclidean, the square root of `distance0` for a return of `DISTANCE` or
/// more, and of `distance1` too for `DISTANCE2` or more. scalar.py compares the return types by **value**
/// (`NOISE_LOOKUP` is 7, `DISTANCE2_CAVE` 8), so this does, never by the enum's order.
fn finish_distances(
    metric: CellularDistance,
    ret: CellularReturn,
    distance0: f64,
    distance1: f64,
) -> (f64, f64) {
    if metric == CellularDistance::Euclidean && ret.value() >= CellularReturn::Distance.value() {
        let distance0 = distance0.sqrt();
        if ret.value() >= CellularReturn::Distance2.value() {
            return (distance0, distance1.sqrt());
        }
        return (distance0, distance1);
    }
    (distance0, distance1)
}

/// scalar.py: `_cellular_finish`.
fn finish(
    metric: CellularDistance,
    ret: CellularReturn,
    distance0: f64,
    distance1: f64,
    closest_hash: i64,
) -> f64 {
    let (distance0, distance1) = finish_distances(metric, ret, distance0, distance1);
    match ret {
        CellularReturn::CellValue => closest_hash as f64 * (1.0 / 2147483648.0),
        CellularReturn::Distance => distance0 - 1.0,
        CellularReturn::Distance2 => distance1 - 1.0,
        CellularReturn::Distance2Add => (distance1 + distance0) * 0.5 - 1.0,
        CellularReturn::Distance2Sub => distance1 - distance0 - 1.0,
        CellularReturn::Distance2Mul => distance1 * distance0 * 0.5 - 1.0,
        CellularReturn::Distance2Div => distance0 / distance1 - 1.0,
        CellularReturn::NoiseLookup | CellularReturn::Distance2Cave => 0.0,
    }
}

/// One of Cave's two fields: the scan finished as `DISTANCE2_DIV`.
fn cave_part<const D: usize>(cell: &Cell, n: &Nearest<D>) -> f64 {
    finish(
        cell.distance,
        CellularReturn::Distance2Div,
        n.distance0,
        n.distance1,
        n.closest_hash,
    )
}

/// scalar.py: `cellular2`.
pub(crate) fn cellular2(cell: &Cell, seed: i64, x: f64, y: f64) -> f64 {
    if cell.ret == CellularReturn::Distance2Cave {
        // FastNoiseSIMD: the lesser of two Distance2Div fields, the second half a cell over and one seed on
        let n = scan2(cell, seed, x, y);
        let c0 = cave_part(cell, &n);
        let n = scan2(cell, wrap32(seed + 1), x + 0.5, y + 0.5);
        let c1 = cave_part(cell, &n);
        return py_min(c0, c1);
    }
    let n = scan2(cell, seed, x, y);
    if cell.ret == CellularReturn::NoiseLookup {
        // FastNoiseSIMD: the lookup noise at the nearest cell point, at its own frequency and the same seed
        let f = cell.lookup_frequency;
        return lookup_single2(cell.lookup, seed, n.cell[0] * f, n.cell[1] * f);
    }
    finish(
        cell.distance,
        cell.ret,
        n.distance0,
        n.distance1,
        n.closest_hash,
    )
}

/// scalar.py: `cellular3`.
pub(crate) fn cellular3(cell: &Cell, seed: i64, x: f64, y: f64, z: f64) -> f64 {
    if cell.ret == CellularReturn::Distance2Cave {
        let n = scan3(cell, seed, x, y, z);
        let c0 = cave_part(cell, &n);
        let n = scan3(cell, wrap32(seed + 1), x + 0.5, y + 0.5, z + 0.5);
        let c1 = cave_part(cell, &n);
        return py_min(c0, c1);
    }
    let n = scan3(cell, seed, x, y, z);
    if cell.ret == CellularReturn::NoiseLookup {
        let f = cell.lookup_frequency;
        return lookup_single3(
            cell.lookup,
            seed,
            n.cell[0] * f,
            n.cell[1] * f,
            n.cell[2] * f,
        );
    }
    finish(
        cell.distance,
        cell.ret,
        n.distance0,
        n.distance1,
        n.closest_hash,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finish_compares_the_return_type_by_value() {
        use CellularDistance::{Euclidean, EuclideanSq};
        use CellularReturn::{CellValue, Distance, Distance2Cave, NoiseLookup};
        // NOISE_LOOKUP (7) and DISTANCE2_CAVE (8) are past DISTANCE2 (2): both distances' roots under Euclidean
        assert_eq!(
            finish_distances(Euclidean, NoiseLookup, 4.0, 9.0),
            (2.0, 3.0)
        );
        assert_eq!(
            finish_distances(Euclidean, Distance2Cave, 4.0, 9.0),
            (2.0, 3.0)
        );
        // CELL_VALUE (0) is below DISTANCE (1): neither; DISTANCE takes the first alone
        assert_eq!(finish_distances(Euclidean, CellValue, 4.0, 9.0), (4.0, 9.0));
        assert_eq!(finish_distances(Euclidean, Distance, 4.0, 9.0), (2.0, 9.0));
        // EUCLIDEAN_SQ never takes a root
        assert_eq!(
            finish_distances(EuclideanSq, NoiseLookup, 4.0, 9.0),
            (4.0, 9.0)
        );
        // A return with no branch of its own gives 0.0, as scalar.py's last line does
        assert_eq!(finish(Euclidean, NoiseLookup, 4.0, 9.0, 7), 0.0);
        assert_eq!(finish(Euclidean, CellValue, 4.0, 9.0, -1073741824), -0.5);
    }
}
