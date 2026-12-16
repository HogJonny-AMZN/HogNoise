//! The sampler: `hog_noise_sampler`, made from a record, and its calls (the C interface's spec, S1).

use hog_noise::{NoiseParams, ParamValue, Sampler};

use crate::error::{HogNoiseStatus, Refusal, guard, guard_void};
use crate::params::HogNoiseParams;

/// A checked record's sampler: read-only, safe to share between threads. Opaque to C.
pub struct HogNoiseSampler {
    #[expect(dead_code, reason = "Task 4's sampling exports read it")]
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
