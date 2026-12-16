//! Every record case of `spec/params.cases.json` through the C interface's record exports and
//! `hog_noise_sampler_new`, called from Rust through the `rlib` (the C interface's spec, S9).
//!
//! With no getters, only the statuses and messages are compared; the normalised values stay the Rust crate's test.

use std::ffi::{CStr, CString};
use std::path::PathBuf;
use std::ptr;

use hog_noise_c::{
    HogNoiseParams, HogNoiseSampler, HogNoiseStatus, hog_noise_last_error, hog_noise_params_free,
    hog_noise_params_new, hog_noise_params_set_float, hog_noise_params_set_int,
    hog_noise_params_set_str, hog_noise_sampler_free, hog_noise_sampler_new,
};
use serde_json::Value;

/// The cases with a value C cannot express (neither an integer, a number nor a string), skipped by name.
const INEXPRESSIBLE: &[&str] = &["bool_for_int"];

fn cases() -> Value {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../spec/params.cases.json");
    let text = std::fs::read_to_string(&path).unwrap_or_else(|e| panic!("{}: {e}", path.display()));
    serde_json::from_str(&text).unwrap_or_else(|e| panic!("{}: {e}", path.display()))
}

/// This thread's message.
fn message() -> String {
    // SAFETY: hog_noise_last_error returns a NUL-terminated string valid until this thread's next status call.
    unsafe { CStr::from_ptr(hog_noise_last_error()) }
        .to_string_lossy()
        .into_owned()
}

/// Where a case was refused.
#[derive(Debug, PartialEq)]
enum Stage {
    Setter,
    SamplerNew,
}

/// One value through its setter: a JSON integer to `set_int`, any other number to `set_float`, a field the case's
/// `nonfinite` names to `set_float` with its decoded value, any other string to `set_str`.
#[expect(
    clippy::unwrap_used,
    reason = "a test helper: a panic here is the calling test's failure"
)]
fn set(params: *mut HogNoiseParams, name: &str, value: &Value, nonfinite: bool) -> HogNoiseStatus {
    let c_name = CString::new(name).unwrap();
    // SAFETY: params is a live record; the names and values are NUL-terminated and outlive the call.
    unsafe {
        if nonfinite {
            let decoded = match value.as_str() {
                Some("NaN") => f64::NAN,
                Some("Infinity") => f64::INFINITY,
                Some("-Infinity") => f64::NEG_INFINITY,
                other => panic!("{name}: {other:?} is no non-finite spelling"),
            };
            return hog_noise_params_set_float(params, c_name.as_ptr(), decoded);
        }
        match value {
            Value::Number(n) if n.is_i64() => {
                hog_noise_params_set_int(params, c_name.as_ptr(), n.as_i64().unwrap())
            }
            Value::Number(n) => {
                hog_noise_params_set_float(params, c_name.as_ptr(), n.as_f64().unwrap())
            }
            Value::String(s) => {
                let c_value = CString::new(s.as_str()).unwrap();
                hog_noise_params_set_str(params, c_name.as_ptr(), c_value.as_ptr())
            }
            other => panic!("{name}: {other} is not expressible in C"),
        }
    }
}

/// A case's record built through the setters, then a sampler from it: `Ok`, or where and how it was refused.
#[expect(
    clippy::unwrap_used,
    reason = "a test helper: a panic here is the calling test's failure"
)]
fn run(case: &Value) -> Result<(), (Stage, HogNoiseStatus, String)> {
    let nonfinite: Vec<&str> = case["nonfinite"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_str().unwrap())
        .collect();
    let mut params: *mut HogNoiseParams = ptr::null_mut();
    // SAFETY: out points at a live pointer.
    let status = unsafe { hog_noise_params_new(&mut params) };
    assert_eq!(status, HogNoiseStatus::HogNoiseOk);
    for (name, value) in case["input"].as_object().unwrap() {
        let status = set(params, name, value, nonfinite.contains(&name.as_str()));
        if status != HogNoiseStatus::HogNoiseOk {
            let refused = (Stage::Setter, status, message());
            // SAFETY: params came from hog_noise_params_new and is freed once.
            unsafe { hog_noise_params_free(params) };
            return Err(refused);
        }
    }
    let mut sampler: *mut HogNoiseSampler = ptr::null_mut();
    // SAFETY: params is live; out points at a live pointer.
    let status = unsafe { hog_noise_sampler_new(params, &mut sampler) };
    // SAFETY: params came from hog_noise_params_new and is freed once; the sampler owns a copy.
    unsafe { hog_noise_params_free(params) };
    if status != HogNoiseStatus::HogNoiseOk {
        return Err((Stage::SamplerNew, status, message()));
    }
    assert!(!sampler.is_null(), "an OK sampler_new wrote its handle");
    // SAFETY: sampler came from hog_noise_sampler_new and is freed once.
    unsafe { hog_noise_sampler_free(sampler) };
    Ok(())
}

#[expect(
    clippy::unwrap_used,
    reason = "a test helper: a panic here is the calling test's failure"
)]
fn has_a_boolean(case: &Value) -> bool {
    case["input"]
        .as_object()
        .unwrap()
        .values()
        .any(Value::is_boolean)
}

#[test]
fn every_record_case_through_the_exports_but_the_inexpressible_named_one() {
    let cases = cases();
    let (accepted, refused) = (
        cases["accepted"].as_array().unwrap(),
        cases["refused"].as_array().unwrap(),
    );
    let ids: Vec<&str> = accepted
        .iter()
        .chain(refused)
        .map(|c| c["id"].as_str().unwrap())
        .collect();
    for id in INEXPRESSIBLE {
        assert!(
            ids.contains(id),
            "INEXPRESSIBLE names {id}, which the file does not hold"
        );
    }
    for case in accepted.iter().chain(refused) {
        let id = case["id"].as_str().unwrap();
        assert!(
            !has_a_boolean(case) || INEXPRESSIBLE.contains(&id),
            "{id} gives a boolean, which INEXPRESSIBLE does not name"
        );
    }

    let mut failures = Vec::new();
    let mut ran = 0;
    for case in accepted {
        let id = case["id"].as_str().unwrap();
        ran += 1;
        if let Err((stage, status, text)) = run(case) {
            failures.push(format!(
                "{id}: accepted, but {stage:?} gave {status:?} ({text})"
            ));
        }
    }
    for case in refused {
        let id = case["id"].as_str().unwrap();
        if INEXPRESSIBLE.contains(&id) {
            println!("skipped {id}: a boolean value, which C cannot express");
            continue;
        }
        ran += 1;
        let want = match case["kind"].as_str().unwrap() {
            "invalid" => HogNoiseStatus::HogNoiseInvalid,
            "unsupported" => HogNoiseStatus::HogNoiseUnsupported,
            other => panic!("{id}: kind {other}"),
        };
        match run(case) {
            Ok(()) => failures.push(format!("{id}: refused as {want:?}, but OK")),
            Err((stage, status, text)) => {
                if status != want {
                    failures.push(format!(
                        "{id}: refused as {want:?}, but {status:?} ({text})"
                    ));
                }
                if id == "unknown_field" {
                    if stage != Stage::Setter || text != "not_a_field: unknown field" {
                        failures.push(format!("{id}: {stage:?} said {text:?}"));
                    }
                } else if let Some(field) = case["field"].as_str()
                    && !text.starts_with(&format!("{field}: "))
                {
                    failures.push(format!("{id}: the message {text:?} does not name {field}"));
                }
            }
        }
    }
    assert!(failures.is_empty(), "{}", failures.join("\n"));
    assert_eq!(ran, 55, "every record case but the inexpressible one");
}
