//! The parameter record: `hog_noise_params` and its setters (the C interface's spec, S1: *The setters*).

use std::ffi::{CStr, c_char};

use hog_noise::ParamValue;
use hog_noise::params::FIELD_ORDER;

use crate::error::{HogNoiseStatus, Refusal, guard, guard_void};

/// A record of named field values, in first-set order, that `hog_noise_sampler_new` checks. Opaque to C.
pub struct HogNoiseParams {
    pub(crate) fields: Vec<(String, ParamValue)>,
}

impl HogNoiseParams {
    /// Record a value: a name set again replaces its value in place.
    fn set(&mut self, name: String, value: ParamValue) {
        match self.fields.iter_mut().find(|(n, _)| *n == name) {
            Some((_, v)) => *v = value,
            None => self.fields.push((name, value)),
        }
    }
}

/// The record `params` points at, or rule 1's refusal.
///
/// # Safety
///
/// `params` is null or points at a live record no other thread is using.
unsafe fn record<'a>(
    c_name: &str,
    params: *mut HogNoiseParams,
) -> Result<&'a mut HogNoiseParams, Refusal> {
    // SAFETY: the caller keeps the record live and unshared; as_mut gives None for null.
    unsafe { params.as_mut() }.ok_or_else(|| Refusal::null(c_name, "params"))
}

/// The C string `text` points at, or rule 1's refusal naming `argument`.
///
/// # Safety
///
/// `text` is null or points at a NUL-terminated string that outlives the call.
pub(crate) unsafe fn c_text<'a>(
    c_name: &str,
    argument: &str,
    text: *const c_char,
) -> Result<&'a CStr, Refusal> {
    if text.is_null() {
        return Err(Refusal::null(c_name, argument));
    }
    // SAFETY: not null, and the caller promises a NUL-terminated string that outlives the call.
    Ok(unsafe { CStr::from_ptr(text) })
}

/// A field's name, checked to be UTF-8 and one of `FIELD_ORDER`'s.
fn field_name(name: &CStr) -> Result<String, Refusal> {
    let lossy = name.to_string_lossy();
    match name.to_str() {
        Ok(text) if FIELD_ORDER.contains(&text) => Ok(text.to_owned()),
        Ok(_) => Err(Refusal::invalid(format!("{lossy}: unknown field"))),
        Err(_) => Err(Refusal::invalid(format!("{lossy}: not UTF-8"))),
    }
}

/// A number setter's body: rule 1 for the record and the name, then the name's checks, then the record.
///
/// # Safety
///
/// As each setter's.
unsafe fn set(
    c_name: &str,
    params: *mut HogNoiseParams,
    name: *const c_char,
    value: ParamValue,
) -> Result<(), Refusal> {
    // SAFETY: the setter's caller keeps the record live and unshared, and gives a NUL-terminated name or null.
    let (record, name) = unsafe { (record(c_name, params)?, c_text(c_name, "name", name)?) };
    record.set(field_name(name)?, value);
    Ok(())
}

/// Make an empty record and write its handle to `*out`; free it with `hog_noise_params_free`.
///
/// Refused, writing nothing: `HOG_NOISE_NULL_ARGUMENT` when `out` is null.
///
/// # Safety
///
/// `out` is null or points at a writable `hog_noise_params *`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_params_new(out: *mut *mut HogNoiseParams) -> HogNoiseStatus {
    guard("hog_noise_params_new", || {
        if out.is_null() {
            return Err(Refusal::null("hog_noise_params_new", "out"));
        }
        let params = Box::into_raw(Box::new(HogNoiseParams { fields: Vec::new() }));
        // SAFETY: out is not null and the caller promises it is writable.
        unsafe { *out = params };
        Ok(())
    })
}

/// Free a record made by `hog_noise_params_new`. `NULL` does nothing.
///
/// # Safety
///
/// `params` is null or a handle from `hog_noise_params_new` not yet freed, and no other call is using it.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_params_free(params: *mut HogNoiseParams) {
    guard_void("hog_noise_params_free", || {
        if !params.is_null() {
            // SAFETY: the caller promises a live handle from hog_noise_params_new, freed once.
            drop(unsafe { Box::from_raw(params) });
        }
    });
}

/// Set an integer field (or a float field from an integer, as a JSON integer sets it). A name set again replaces
/// its value. Nothing is checked against the field's type until `hog_noise_sampler_new`.
///
/// Refused, recording nothing: `HOG_NOISE_NULL_ARGUMENT` when `params` or `name` is null; `HOG_NOISE_INVALID` when
/// `name` is not UTF-8 or not a field (`"<name>: unknown field"`).
///
/// # Safety
///
/// `params` is null or a live record no other thread is using; `name` is null or NUL-terminated.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_params_set_int(
    params: *mut HogNoiseParams,
    name: *const c_char,
    value: i64,
) -> HogNoiseStatus {
    const C_NAME: &str = "hog_noise_params_set_int";
    // SAFETY: the caller keeps the promises above.
    guard(C_NAME, || unsafe {
        set(C_NAME, params, name, ParamValue::Int(value))
    })
}

/// Set a float field, a non-finite value included. A name set again replaces its value.
///
/// Refused, recording nothing: as `hog_noise_params_set_int`.
///
/// # Safety
///
/// As `hog_noise_params_set_int`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_params_set_float(
    params: *mut HogNoiseParams,
    name: *const c_char,
    value: f64,
) -> HogNoiseStatus {
    const C_NAME: &str = "hog_noise_params_set_float";
    // SAFETY: the caller keeps the promises above.
    guard(C_NAME, || unsafe {
        set(C_NAME, params, name, ParamValue::Float(value))
    })
}

/// Set a field by name: an enum's member name, upper case (`"PERLIN"`). A name set again replaces its value.
///
/// Refused, recording nothing: as `hog_noise_params_set_int`, and also `HOG_NOISE_NULL_ARGUMENT` when `value` is
/// null and `HOG_NOISE_INVALID` when it is not UTF-8 (`"<name>: not UTF-8"`).
///
/// # Safety
///
/// As `hog_noise_params_set_int`; `value` is null or NUL-terminated.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_params_set_str(
    params: *mut HogNoiseParams,
    name: *const c_char,
    value: *const c_char,
) -> HogNoiseStatus {
    const C_NAME: &str = "hog_noise_params_set_str";
    guard(C_NAME, || {
        // Rule 1 for every argument, then the name's checks, then the value's
        // SAFETY: the caller keeps the record live and unshared, and gives NUL-terminated strings or null.
        let (record, name, value) = unsafe {
            (
                record(C_NAME, params)?,
                c_text(C_NAME, "name", name)?,
                c_text(C_NAME, "value", value)?,
            )
        };
        let name = field_name(name)?;
        let text = value
            .to_str()
            .map_err(|_| Refusal::invalid(format!("{name}: not UTF-8")))?;
        record.set(name, ParamValue::Str(text.to_owned()));
        Ok(())
    })
}
