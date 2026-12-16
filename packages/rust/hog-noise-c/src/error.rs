//! The status every call returns, the thread's message, and the guards that keep a panic from crossing into C (the
//! C interface's spec, S1: *The message*, *The guards*).

use std::cell::RefCell;
use std::ffi::{CStr, CString, c_char};
use std::panic::{AssertUnwindSafe, catch_unwind};

use hog_noise::{ErrorKind, GradientError, LengthError, params::ParamsError};

/// What a call did: `HOG_NOISE_OK`, or why it refused and wrote nothing.
#[repr(C)]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum HogNoiseStatus {
    /// The call did what it says.
    HogNoiseOk = 0,
    /// A value that never makes sense: an unknown field, a value out of range, text that is not UTF-8.
    HogNoiseInvalid = 1,
    /// A combination HogNoise has not built.
    HogNoiseUnsupported = 2,
    /// A gradient asked of a configuration that has none.
    HogNoiseNoGradient = 3,
    /// A null pointer where one is needed.
    HogNoiseNullArgument = 4,
    /// Lengths that disagree, overflow, or pass what a buffer can hold.
    HogNoiseBadLength = 5,
    /// A panic inside the call, caught; an output buffer's contents are unspecified.
    HogNoisePanic = 6,
}

thread_local! {
    /// This thread's message: the last status-returning call's refusal, or `""` after a success.
    static MESSAGE: RefCell<CString> = RefCell::new(CString::default());
}

/// Set this thread's message. An interior NUL becomes U+FFFD, so the C string always builds.
#[cfg_attr(
    not(test),
    expect(dead_code, reason = "the exports of Tasks 3 and 4 use it")
)]
pub(crate) fn set_message(text: &str) {
    let text = CString::new(text.replace('\0', "\u{FFFD}")).unwrap_or_default();
    MESSAGE.with(|m| *m.borrow_mut() = text);
}

/// This thread's message, valid until its next status-returning call.
fn message() -> *const c_char {
    MESSAGE.with(|m| m.borrow().as_ptr())
}

/// A call refused: its status and its message.
#[derive(Debug, PartialEq, Eq)]
#[cfg_attr(
    not(test),
    expect(dead_code, reason = "the exports of Tasks 3 and 4 use it")
)]
pub(crate) struct Refusal {
    pub(crate) status: HogNoiseStatus,
    pub(crate) message: String,
}

#[cfg_attr(
    not(test),
    expect(dead_code, reason = "the exports of Tasks 3 and 4 use it")
)]
impl Refusal {
    /// S1's rule 1: `"<C function>: <argument> is null"`.
    pub(crate) fn null(c_name: &str, argument: &str) -> Refusal {
        Refusal {
            status: HogNoiseStatus::HogNoiseNullArgument,
            message: format!("{c_name}: {argument} is null"),
        }
    }

    /// S1's rule 2: `"<C function>: <argument> <what is wrong>"`, as `"hog_noise_sample_grid: out_len is 16384, the
    /// shape needs 16385"`.
    pub(crate) fn length(c_name: &str, argument: &str, what: &str) -> Refusal {
        Refusal {
            status: HogNoiseStatus::HogNoiseBadLength,
            message: format!("{c_name}: {argument} {what}"),
        }
    }

    /// A value that is not valid: `"<message>"` as given.
    pub(crate) fn invalid(message: String) -> Refusal {
        Refusal {
            status: HogNoiseStatus::HogNoiseInvalid,
            message,
        }
    }
}

impl From<ParamsError> for Refusal {
    fn from(e: ParamsError) -> Refusal {
        let status = match e.kind {
            ErrorKind::Invalid => HogNoiseStatus::HogNoiseInvalid,
            ErrorKind::Unsupported => HogNoiseStatus::HogNoiseUnsupported,
        };
        Refusal {
            status,
            message: e.to_string(),
        }
    }
}

impl From<GradientError> for Refusal {
    fn from(e: GradientError) -> Refusal {
        let status = match e {
            GradientError::NoGradient(_) => HogNoiseStatus::HogNoiseNoGradient,
            GradientError::Length(_) => HogNoiseStatus::HogNoiseBadLength,
        };
        Refusal {
            status,
            message: e.to_string(),
        }
    }
}

impl From<LengthError> for Refusal {
    fn from(e: LengthError) -> Refusal {
        Refusal {
            status: HogNoiseStatus::HogNoiseBadLength,
            message: e.to_string(),
        }
    }
}

/// A panic's payload as text: a `&str` or `String` as it is, anything else named so.
#[cfg_attr(
    not(test),
    expect(dead_code, reason = "the exports of Tasks 3 and 4 use it")
)]
fn payload_text(payload: &(dyn std::any::Any + Send)) -> &str {
    payload
        .downcast_ref::<&str>()
        .copied()
        .or_else(|| payload.downcast_ref::<String>().map(String::as_str))
        .unwrap_or("a payload that is not text")
}

/// `"<C function>: panicked: <payload>"`.
#[cfg_attr(
    not(test),
    expect(dead_code, reason = "the exports of Tasks 3 and 4 use it")
)]
fn panicked(c_name: &str, payload: &(dyn std::any::Any + Send)) -> String {
    format!("{c_name}: panicked: {}", payload_text(payload))
}

/// Run a status-returning export's body: `HOG_NOISE_OK` with the message `""`, or the refusal's status and
/// message, or `HOG_NOISE_PANIC` with the message naming the function. A panic never crosses into C.
#[cfg_attr(
    not(test),
    expect(dead_code, reason = "the exports of Tasks 3 and 4 use it")
)]
pub(crate) fn guard(
    c_name: &'static str,
    body: impl FnOnce() -> Result<(), Refusal>,
) -> HogNoiseStatus {
    match catch_unwind(AssertUnwindSafe(body)) {
        Ok(Ok(())) => {
            set_message("");
            HogNoiseStatus::HogNoiseOk
        }
        Ok(Err(refusal)) => {
            set_message(&refusal.message);
            refusal.status
        }
        Err(payload) => {
            set_message(&panicked(c_name, payload.as_ref()));
            HogNoiseStatus::HogNoisePanic
        }
    }
}

/// Run a `_free`'s body: a panic is swallowed, with the message set; a success leaves the message alone.
#[cfg_attr(
    not(test),
    expect(dead_code, reason = "the exports of Tasks 3 and 4 use it")
)]
pub(crate) fn guard_void(c_name: &'static str, body: impl FnOnce()) {
    if let Err(payload) = catch_unwind(AssertUnwindSafe(body)) {
        set_message(&panicked(c_name, payload.as_ref()));
    }
}

/// Run a string call's body: on a panic, a static `""`, with the message left alone.
pub(crate) fn guard_str(body: impl FnOnce() -> *const c_char) -> *const c_char {
    catch_unwind(AssertUnwindSafe(body)).unwrap_or(c"".as_ptr())
}

/// `hog-noise-c`'s version, NUL-terminated.
const VERSION: &CStr =
    match CStr::from_bytes_with_nul(concat!(env!("CARGO_PKG_VERSION"), "\0").as_bytes()) {
        Ok(version) => version,
        Err(_) => panic!("CARGO_PKG_VERSION holds a NUL"),
    };

/// The message of this thread's last refused call, or `""` after a success: valid until this thread's next call
/// that returns a status. Never sets the message.
///
/// # Safety
///
/// None to keep: it reads no argument. The pointer is not to be freed, nor used after this thread's next call that
/// returns a status.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_last_error() -> *const c_char {
    guard_str(message)
}

/// This crate's version, as `"0.1.0"`: static and NUL-terminated. Never sets the message.
///
/// # Safety
///
/// None to keep: it reads no argument. The pointer is static and not to be freed.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn hog_noise_version() -> *const c_char {
    guard_str(|| VERSION.as_ptr())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// This thread's message as Rust text.
    fn text() -> String {
        // SAFETY: `message` points at this thread's CString, alive until the next set_message on this thread.
        unsafe { CStr::from_ptr(message()) }
            .to_string_lossy()
            .into_owned()
    }

    #[test]
    fn guard_catches_a_panic_and_names_the_function() {
        let status = guard("hog_noise_test", || panic!("boom"));
        assert_eq!(status, HogNoiseStatus::HogNoisePanic);
        assert_eq!(text(), "hog_noise_test: panicked: boom");
    }

    #[test]
    fn guard_passes_a_refusal_through_and_clears_the_message_on_success() {
        let status = guard("hog_noise_test", || {
            Err(Refusal::null("hog_noise_test", "out"))
        });
        assert_eq!(status, HogNoiseStatus::HogNoiseNullArgument);
        assert_eq!(text(), "hog_noise_test: out is null");
        assert_eq!(
            guard("hog_noise_test", || Ok(())),
            HogNoiseStatus::HogNoiseOk
        );
        assert_eq!(text(), "");
    }

    #[test]
    fn guard_void_swallows_a_panic_and_sets_the_message() {
        set_message("");
        guard_void("hog_noise_test_free", || panic!("{}", String::from("boom")));
        assert_eq!(text(), "hog_noise_test_free: panicked: boom");
    }

    #[test]
    fn the_refusals_texts_are_s1_s() {
        let r = Refusal::length(
            "hog_noise_sample_grid",
            "out_len",
            "is 16384, the shape needs 16385",
        );
        assert_eq!(r.status, HogNoiseStatus::HogNoiseBadLength);
        assert_eq!(
            r.message,
            "hog_noise_sample_grid: out_len is 16384, the shape needs 16385"
        );
        let r = Refusal::invalid("octavez: unknown field".to_owned());
        assert_eq!(r.status, HogNoiseStatus::HogNoiseInvalid);
        assert_eq!(r.message, "octavez: unknown field");
    }

    #[test]
    fn guard_str_gives_a_static_empty_string_on_a_panic() {
        set_message("kept");
        let p = guard_str(|| panic!("boom"));
        assert!(!p.is_null());
        // SAFETY: guard_str returns a static NUL-terminated string.
        assert_eq!(unsafe { CStr::from_ptr(p) }.to_bytes(), b"");
        assert_eq!(text(), "kept", "guard_str sets nothing");
    }

    #[test]
    fn set_message_turns_an_interior_nul_into_the_replacement_character() {
        set_message("a\0b");
        assert_eq!(text(), "a\u{FFFD}b");
    }
}
