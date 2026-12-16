//! The sampler: `hog_noise_sampler`, made from a record, and its calls (the C interface's spec, S1).

use hog_noise::{NoiseParams, ParamValue, Sampler};

use crate::error::{HogNoiseStatus, Refusal, guard, guard_void};
use crate::params::HogNoiseParams;

/// A checked record's sampler: read-only, safe to share between threads. Opaque to C.
pub struct HogNoiseSampler {
    pub(crate) inner: Sampler,
}

/// Check the record and make its sampler, writing the handle to `*out`; free it with `hog_noise_sampler_free`. The
/// sampler owns a copy, so the record may change or be freed after.
///
/// Refused, writing nothing: `HOG_NOISE_NULL_ARGUMENT` when `params` or `out` is null; `HOG_NOISE_INVALID` for a
/// value that never makes sense, and `HOG_NOISE_UNSUPPORTED` for a combination not built, each with the field and
/// why in the message (`"octaves: ..."`).
///
/// # Safety
///
/// `params` is null or a live record no other thread is writing; `out` is null or points at a writable
/// `hog_noise_sampler *`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_sampler_new(
    params: *const HogNoiseParams,
    out: *mut *mut HogNoiseSampler,
) -> HogNoiseStatus {
    const C_NAME: &str = "hog_noise_sampler_new";
    guard(C_NAME, || {
        // SAFETY: the caller keeps the record live and unwritten for the call; as_ref gives None for null.
        let record = unsafe { params.as_ref() }.ok_or_else(|| Refusal::null(C_NAME, "params"))?;
        if out.is_null() {
            return Err(Refusal::null(C_NAME, "out"));
        }
        let fields: Vec<(&str, ParamValue)> = record
            .fields
            .iter()
            .map(|(name, value)| (name.as_str(), value.clone()))
            .collect();
        let inner = Sampler::new(&NoiseParams::from_fields(&fields)?)?;
        let sampler = Box::into_raw(Box::new(HogNoiseSampler { inner }));
        // SAFETY: out is not null and the caller promises it is writable.
        unsafe { *out = sampler };
        Ok(())
    })
}

/// Free a sampler made by `hog_noise_sampler_new`. `NULL` does nothing.
///
/// # Safety
///
/// `sampler` is null or a handle from `hog_noise_sampler_new` not yet freed, and no other call is using it.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_sampler_free(sampler: *mut HogNoiseSampler) {
    guard_void("hog_noise_sampler_free", || {
        if !sampler.is_null() {
            // SAFETY: the caller promises a live handle from hog_noise_sampler_new, freed once.
            drop(unsafe { Box::from_raw(sampler) });
        }
    });
}

/// The sampler `sampler` points at, or rule 1's refusal.
///
/// # Safety
///
/// `sampler` is null or a live handle from `hog_noise_sampler_new`.
unsafe fn handle<'a>(
    c_name: &str,
    sampler: *const HogNoiseSampler,
) -> Result<&'a Sampler, Refusal> {
    // SAFETY: the caller promises null or a live handle; as_ref gives None for null.
    let sampler = unsafe { sampler.as_ref() };
    sampler
        .map(|s| &s.inner)
        .ok_or_else(|| Refusal::null(c_name, "sampler"))
}

/// Rule 1 for a buffer: null is refused when its length is not 0.
fn present<T>(c_name: &str, argument: &str, ptr: *const T, n: usize) -> Result<(), Refusal> {
    if ptr.is_null() && n != 0 {
        return Err(Refusal::null(c_name, argument));
    }
    Ok(())
}

/// Rule 2: `k * n` elements, refused when the product overflows `size_t`.
fn count(c_name: &str, k: usize, n: usize) -> Result<usize, Refusal> {
    n.checked_mul(k)
        .ok_or_else(|| Refusal::length(c_name, "n", &format!("is {n}, and {k}n overflows size_t")))
}

/// Rule 2's byte bound: `len` elements of `T` stay within `isize::MAX` bytes, as `from_raw_parts` needs.
fn within_isize<T>(c_name: &str, argument: &str, len: usize) -> Result<(), Refusal> {
    if len > isize::MAX.unsigned_abs() / size_of::<T>() {
        return Err(Refusal::length(
            c_name,
            argument,
            &format!("is {len} elements, past isize::MAX bytes"),
        ));
    }
    Ok(())
}

/// An input buffer of `len` elements: empty for a length of 0, whatever the pointer; else rule 1 then rule 2's
/// byte bound.
///
/// # Safety
///
/// When `len` is not 0, `ptr` is null or points at `len` readable elements that outlive the call.
unsafe fn slice<'a, T>(
    c_name: &str,
    argument: &str,
    ptr: *const T,
    len: usize,
) -> Result<&'a [T], Refusal> {
    if len == 0 {
        return Ok(&[]);
    }
    present(c_name, argument, ptr, len)?;
    within_isize::<T>(c_name, argument, len)?;
    // SAFETY: not null, len elements readable (the caller's promise) and within isize::MAX bytes (checked).
    Ok(unsafe { std::slice::from_raw_parts(ptr, len) })
}

/// An output buffer of `len` elements, as [`slice`].
///
/// # Safety
///
/// When `len` is not 0, `ptr` is null or points at `len` writable elements, used by nothing else for the call.
unsafe fn slice_mut<'a, T>(
    c_name: &str,
    argument: &str,
    ptr: *mut T,
    len: usize,
) -> Result<&'a mut [T], Refusal> {
    if len == 0 {
        return Ok(&mut []);
    }
    present(c_name, argument, ptr.cast_const(), len)?;
    within_isize::<T>(c_name, argument, len)?;
    // SAFETY: not null, len elements writable and unaliased (the caller's promise), within isize::MAX bytes.
    Ok(unsafe { std::slice::from_raw_parts_mut(ptr, len) })
}

/// Three elements from a pointer that is never empty, or rule 1's refusal.
///
/// # Safety
///
/// `ptr` is null or points at three readable elements.
unsafe fn three<T: Copy>(c_name: &str, argument: &str, ptr: *const T) -> Result<[T; 3], Refusal> {
    if ptr.is_null() {
        return Err(Refusal::null(c_name, argument));
    }
    // SAFETY: not null, and the caller promises three readable elements.
    Ok(unsafe { [*ptr, *ptr.add(1), *ptr.add(2)] })
}

/// The noise at one point, unrounded, written to `*out` (`Sampler::sample`).
///
/// Refused, writing nothing: `HOG_NOISE_NULL_ARGUMENT` when `sampler` or `out` is null.
///
/// # Safety
///
/// `sampler` is null or a live handle; `out` is null or points at a writable `double`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_sample(
    sampler: *const HogNoiseSampler,
    x: f64,
    y: f64,
    z: f64,
    out: *mut f64,
) -> HogNoiseStatus {
    const C_NAME: &str = "hog_noise_sample";
    guard(C_NAME, || {
        // SAFETY: the caller promises null or a live handle.
        let sampler = unsafe { handle(C_NAME, sampler) }?;
        if out.is_null() {
            return Err(Refusal::null(C_NAME, "out"));
        }
        let value = sampler.sample(x, y, z);
        // SAFETY: out is not null and the caller promises it is writable.
        unsafe { *out = value };
        Ok(())
    })
}

/// The noise at each of `n` 3D points, rounded to `float`, into `out` (`n` long).
///
/// Refused, writing nothing: `HOG_NOISE_NULL_ARGUMENT` for a null `sampler`, or a null buffer when `n` is not 0;
/// `HOG_NOISE_BAD_LENGTH` when a buffer's bytes would pass `PTRDIFF_MAX`. A buffer is never read when `n` is 0.
///
/// # Safety
///
/// `sampler` is null or a live handle; `xs`, `ys` and `zs` hold `n` readable floats and `out` `n` writable ones
/// that overlap none of them, or `n` is 0.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_sample_points(
    sampler: *const HogNoiseSampler,
    xs: *const f32,
    ys: *const f32,
    zs: *const f32,
    n: usize,
    out: *mut f32,
) -> HogNoiseStatus {
    const C: &str = "hog_noise_sample_points";
    guard(C, || {
        // SAFETY: the caller keeps the promises above.
        unsafe {
            let sampler = handle(C, sampler)?;
            present(C, "xs", xs, n)?;
            present(C, "ys", ys, n)?;
            present(C, "zs", zs, n)?;
            present(C, "out", out.cast_const(), n)?;
            let (xs, ys, zs) = (
                slice(C, "xs", xs, n)?,
                slice(C, "ys", ys, n)?,
                slice(C, "zs", zs, n)?,
            );
            sampler.sample_points(xs, ys, zs, slice_mut(C, "out", out, n)?)?;
        }
        Ok(())
    })
}

/// The noise at each of `n` 2D points, rounded to `float`, into `out` (`n` long).
///
/// Refused, writing nothing: as `hog_noise_sample_points`.
///
/// # Safety
///
/// As `hog_noise_sample_points`, without `zs`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_sample_points_2d(
    sampler: *const HogNoiseSampler,
    xs: *const f32,
    ys: *const f32,
    n: usize,
    out: *mut f32,
) -> HogNoiseStatus {
    const C: &str = "hog_noise_sample_points_2d";
    guard(C, || {
        // SAFETY: the caller keeps the promises above.
        unsafe {
            let sampler = handle(C, sampler)?;
            present(C, "xs", xs, n)?;
            present(C, "ys", ys, n)?;
            present(C, "out", out.cast_const(), n)?;
            let (xs, ys) = (slice(C, "xs", xs, n)?, slice(C, "ys", ys, n)?);
            sampler.sample_points_2d(xs, ys, slice_mut(C, "out", out, n)?)?;
        }
        Ok(())
    })
}

/// The noise at each of `n` 3D points into `out` (`n` long), and its gradient into `out_gradient` (`3n` long, three
/// per point).
///
/// Refused, writing nothing: as `hog_noise_sample_points`, and also `HOG_NOISE_BAD_LENGTH` when `3n` overflows
/// `size_t`, and `HOG_NOISE_NO_GRADIENT` for a configuration with no gradient, even when `n` is 0.
///
/// # Safety
///
/// As `hog_noise_sample_points`; `out_gradient` holds `3n` writable floats overlapping no other buffer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_sample_points_with_gradient(
    sampler: *const HogNoiseSampler,
    xs: *const f32,
    ys: *const f32,
    zs: *const f32,
    n: usize,
    out: *mut f32,
    out_gradient: *mut f32,
) -> HogNoiseStatus {
    const C: &str = "hog_noise_sample_points_with_gradient";
    guard(C, || {
        // SAFETY: the caller keeps the promises above.
        unsafe {
            let sampler = handle(C, sampler)?;
            present(C, "xs", xs, n)?;
            present(C, "ys", ys, n)?;
            present(C, "zs", zs, n)?;
            present(C, "out", out.cast_const(), n)?;
            present(C, "out_gradient", out_gradient.cast_const(), n)?;
            let three_n = count(C, 3, n)?;
            let (xs, ys, zs) = (
                slice(C, "xs", xs, n)?,
                slice(C, "ys", ys, n)?,
                slice(C, "zs", zs, n)?,
            );
            let out = slice_mut(C, "out", out, n)?;
            let gradient = slice_mut(C, "out_gradient", out_gradient, three_n)?;
            sampler.sample_points_with_gradient(xs, ys, zs, out, gradient)?;
        }
        Ok(())
    })
}

/// The noise at each of `n` 2D points into `out` (`n` long), and its gradient into `out_gradient` (`2n` long, two
/// per point).
///
/// Refused, writing nothing: as `hog_noise_sample_points_with_gradient`, with `2n`.
///
/// # Safety
///
/// As `hog_noise_sample_points_with_gradient`, without `zs`, with `out_gradient` `2n` long.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_sample_points_with_gradient_2d(
    sampler: *const HogNoiseSampler,
    xs: *const f32,
    ys: *const f32,
    n: usize,
    out: *mut f32,
    out_gradient: *mut f32,
) -> HogNoiseStatus {
    const C: &str = "hog_noise_sample_points_with_gradient_2d";
    guard(C, || {
        // SAFETY: the caller keeps the promises above.
        unsafe {
            let sampler = handle(C, sampler)?;
            present(C, "xs", xs, n)?;
            present(C, "ys", ys, n)?;
            present(C, "out", out.cast_const(), n)?;
            present(C, "out_gradient", out_gradient.cast_const(), n)?;
            let two_n = count(C, 2, n)?;
            let (xs, ys) = (slice(C, "xs", xs, n)?, slice(C, "ys", ys, n)?);
            let out = slice_mut(C, "out", out, n)?;
            let gradient = slice_mut(C, "out_gradient", out_gradient, two_n)?;
            sampler.sample_points_with_gradient_2d(xs, ys, out, gradient)?;
        }
        Ok(())
    })
}

/// The noise on a grid, C order (`x` outermost), into `out`: cell `[ix, iy, iz]` at `(start + i) * scale` on each
/// axis. `start`, `shape` and `scales` each point at three elements.
///
/// Refused, writing nothing: `HOG_NOISE_NULL_ARGUMENT` for a null `sampler`, `start`, `shape` or `scales`, or a null
/// `out` when `out_len` is not 0; `HOG_NOISE_BAD_LENGTH` when the shape's product overflows `size_t`, a `shape[a]`
/// passes `INT64_MAX`, an axis's last point `start[a] + shape[a] - 1` passes `INT64_MAX`, or `out_len` is not the
/// product (`"hog_noise_sample_grid: out_len is 5, the shape needs 6"`).
///
/// # Safety
///
/// `sampler` is null or a live handle; `start`, `shape` and `scales` are null or hold three readable elements;
/// `out` holds `out_len` writable floats, or `out_len` is 0.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_sample_grid(
    sampler: *const HogNoiseSampler,
    start: *const i64,
    shape: *const usize,
    scales: *const f64,
    out: *mut f32,
    out_len: usize,
) -> HogNoiseStatus {
    const C: &str = "hog_noise_sample_grid";
    guard(C, || {
        // SAFETY: the caller keeps the promises above.
        unsafe {
            let sampler = handle(C, sampler)?;
            let (start, shape, scales) = (
                three(C, "start", start)?,
                three(C, "shape", shape)?,
                three(C, "scales", scales)?,
            );
            present(C, "out", out.cast_const(), out_len)?;
            let cells = shape[0]
                .checked_mul(shape[1])
                .and_then(|p| p.checked_mul(shape[2]))
                .ok_or_else(|| {
                    Refusal::length(
                        C,
                        "shape",
                        &format!("is {shape:?}, whose product overflows size_t"),
                    )
                })?;
            // S1 rule 2: an axis longer than INT64_MAX is refused whatever its start
            if let Some(a) = (0..3).find(|&a| i64::try_from(shape[a]).is_err()) {
                return Err(Refusal::length(
                    C,
                    "shape",
                    &format!("[{a}] is {}, past INT64_MAX", shape[a]),
                ));
            }
            for a in 0..3 {
                let past = || {
                    Refusal::length(
                        C,
                        "shape",
                        &format!(
                            "[{a}] is {}, from start {}: past INT64_MAX",
                            shape[a], start[a]
                        ),
                    )
                };
                if shape[a] >= 1 {
                    let last = i64::try_from(shape[a] - 1).map_err(|_| past())?;
                    start[a].checked_add(last).ok_or_else(past)?;
                }
            }
            if out_len != cells {
                return Err(Refusal::length(
                    C,
                    "out_len",
                    &format!("is {out_len}, the shape needs {cells}"),
                ));
            }
            sampler.sample_grid_into(start, shape, scales, slice_mut(C, "out", out, out_len)?)?;
        }
        Ok(())
    })
}

/// The domain warp alone at each of `n` 3D points: the warped coordinates into `out` (`3n` long, three per point).
///
/// Refused, writing nothing: as `hog_noise_sample_points`, and also `HOG_NOISE_BAD_LENGTH` when `3n` overflows
/// `size_t`.
///
/// # Safety
///
/// As `hog_noise_sample_points`, with `out` `3n` long.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_warp_points(
    sampler: *const HogNoiseSampler,
    xs: *const f32,
    ys: *const f32,
    zs: *const f32,
    n: usize,
    out: *mut f32,
) -> HogNoiseStatus {
    const C: &str = "hog_noise_warp_points";
    guard(C, || {
        // SAFETY: the caller keeps the promises above.
        unsafe {
            let sampler = handle(C, sampler)?;
            present(C, "xs", xs, n)?;
            present(C, "ys", ys, n)?;
            present(C, "zs", zs, n)?;
            present(C, "out", out.cast_const(), n)?;
            let three_n = count(C, 3, n)?;
            let (xs, ys, zs) = (
                slice(C, "xs", xs, n)?,
                slice(C, "ys", ys, n)?,
                slice(C, "zs", zs, n)?,
            );
            sampler.warp_points_into(xs, ys, zs, slice_mut(C, "out", out, three_n)?)?;
        }
        Ok(())
    })
}

/// The domain warp alone at each of `n` 2D points: `out` is `2n` long, two per point.
///
/// Refused, writing nothing: as `hog_noise_warp_points`, with `2n`.
///
/// # Safety
///
/// As `hog_noise_warp_points`, without `zs`, with `out` `2n` long.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_warp_points_2d(
    sampler: *const HogNoiseSampler,
    xs: *const f32,
    ys: *const f32,
    n: usize,
    out: *mut f32,
) -> HogNoiseStatus {
    const C: &str = "hog_noise_warp_points_2d";
    guard(C, || {
        // SAFETY: the caller keeps the promises above.
        unsafe {
            let sampler = handle(C, sampler)?;
            present(C, "xs", xs, n)?;
            present(C, "ys", ys, n)?;
            present(C, "out", out.cast_const(), n)?;
            let two_n = count(C, 2, n)?;
            let (xs, ys) = (slice(C, "xs", xs, n)?, slice(C, "ys", ys, n)?);
            sampler.warp_points_2d_into(xs, ys, slice_mut(C, "out", out, two_n)?)?;
        }
        Ok(())
    })
}
