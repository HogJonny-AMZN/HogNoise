//! The sampling exports against S1's rules (the C interface's spec, S9): every null argument, zero and overflowing
//! lengths, the grid's checks, a configuration with no gradient, a field set twice, the single point, the message,
//! and one sampler read from many threads. Output buffers start as a sentinel and are checked unchanged after every
//! refusal.

use std::ffi::{CStr, CString};
use std::path::PathBuf;
use std::ptr::{self, NonNull};

use hog_noise::{NoiseParams, Sampler};
use hog_noise_c::{
    HogNoiseParams, HogNoiseSampler, HogNoiseStatus, hog_noise_last_error, hog_noise_params_free,
    hog_noise_params_new, hog_noise_params_set_int, hog_noise_params_set_str, hog_noise_sample,
    hog_noise_sample_grid, hog_noise_sample_points, hog_noise_sample_points_2d,
    hog_noise_sample_points_with_gradient, hog_noise_sample_points_with_gradient_2d,
    hog_noise_sampler_free, hog_noise_sampler_new, hog_noise_version, hog_noise_warp_points,
    hog_noise_warp_points_2d,
};

use HogNoiseStatus::{
    HogNoiseBadLength, HogNoiseInvalid, HogNoiseNoGradient, HogNoiseNullArgument, HogNoiseOk,
};

/// A value no call writes: a NaN with a payload.
const SENTINEL: f32 = f32::from_bits(0x7fc0_dead);
const SENTINEL_F64: f64 = f64::from_bits(0x7ff8_0000_dead_beef);

const fn send_sync<T: Send + Sync>() {}
const fn send<T: Send>() {}
const _: () = {
    send_sync::<HogNoiseSampler>();
    send::<HogNoiseParams>();
};

/// This thread's message.
fn message() -> String {
    // SAFETY: hog_noise_last_error returns a NUL-terminated string valid until this thread's next status call.
    unsafe { CStr::from_ptr(hog_noise_last_error()) }
        .to_string_lossy()
        .into_owned()
}

/// A value for `make`: an integer or a member name.
enum Field {
    Int(i64),
    Str(&'static str),
}

/// A sampler made through the exports from these fields, set in order.
#[expect(
    clippy::unwrap_used,
    reason = "a test helper: a panic here is the calling test's failure"
)]
fn make(fields: &[(&str, Field)]) -> *mut HogNoiseSampler {
    let mut params: *mut HogNoiseParams = ptr::null_mut();
    // SAFETY: the pointers are live and the strings NUL-terminated for each call; each handle is freed once.
    unsafe {
        assert_eq!(hog_noise_params_new(&mut params), HogNoiseOk);
        for (name, value) in fields {
            let c_name = CString::new(*name).unwrap();
            let status = match value {
                Field::Int(i) => hog_noise_params_set_int(params, c_name.as_ptr(), *i),
                Field::Str(s) => {
                    let c_value = CString::new(*s).unwrap();
                    hog_noise_params_set_str(params, c_name.as_ptr(), c_value.as_ptr())
                }
            };
            assert_eq!(status, HogNoiseOk, "{name}: {}", message());
        }
        let mut sampler: *mut HogNoiseSampler = ptr::null_mut();
        assert_eq!(hog_noise_sampler_new(params, &mut sampler), HogNoiseOk);
        hog_noise_params_free(params);
        sampler
    }
}

fn free(sampler: *mut HogNoiseSampler) {
    // SAFETY: a handle from make, freed once.
    unsafe { hog_noise_sampler_free(sampler) };
}

/// The buffers every call reads and writes, the outputs filled with the sentinel.
struct Buffers {
    xs: Vec<f32>,
    ys: Vec<f32>,
    zs: Vec<f32>,
    out: Vec<f32>,
    gradient: Vec<f32>,
    single: f64,
    start: [i64; 3],
    shape: [usize; 3],
    scales: [f64; 3],
}

impl Buffers {
    fn new(n: usize) -> Buffers {
        let points = |k: f32| (0..n).map(|i| k * i as f32 + 0.25).collect();
        Buffers {
            xs: points(1.5),
            ys: points(-2.0),
            zs: points(0.75),
            out: vec![SENTINEL; 3 * n],
            gradient: vec![SENTINEL; 3 * n],
            single: SENTINEL_F64,
            start: [0, 0, 0],
            shape: [n, 1, 1],
            scales: [1.0; 3],
        }
    }

    fn untouched(&self) -> bool {
        self.out
            .iter()
            .chain(&self.gradient)
            .all(|v| v.to_bits() == SENTINEL.to_bits())
            && self.single.to_bits() == SENTINEL_F64.to_bits()
    }
}

/// Every sampling call by its C name, with the arguments rule 1 checks, in order.
const CALLS: [(&str, &[&str]); 8] = [
    ("hog_noise_sample", &["sampler", "out"]),
    (
        "hog_noise_sample_points",
        &["sampler", "xs", "ys", "zs", "out"],
    ),
    (
        "hog_noise_sample_points_2d",
        &["sampler", "xs", "ys", "out"],
    ),
    (
        "hog_noise_sample_points_with_gradient",
        &["sampler", "xs", "ys", "zs", "out", "out_gradient"],
    ),
    (
        "hog_noise_sample_points_with_gradient_2d",
        &["sampler", "xs", "ys", "out", "out_gradient"],
    ),
    (
        "hog_noise_sample_grid",
        &["sampler", "start", "shape", "scales", "out"],
    ),
    (
        "hog_noise_warp_points",
        &["sampler", "xs", "ys", "zs", "out"],
    ),
    ("hog_noise_warp_points_2d", &["sampler", "xs", "ys", "out"]),
];

/// Call `name` on `n` points (the grid: `shape` and an `out_len` of `n`), with the argument `null` passed as null.
fn call(
    name: &str,
    null: &str,
    sampler: *const HogNoiseSampler,
    b: &mut Buffers,
    n: usize,
) -> HogNoiseStatus {
    fn pick<T>(null: &str, argument: &str, p: *const T) -> *const T {
        if null == argument { ptr::null() } else { p }
    }
    fn pick_mut<T>(null: &str, argument: &str, p: *mut T) -> *mut T {
        if null == argument { ptr::null_mut() } else { p }
    }
    let s = pick(null, "sampler", sampler);
    let (xs, ys, zs) = (
        pick(null, "xs", b.xs.as_ptr()),
        pick(null, "ys", b.ys.as_ptr()),
        pick(null, "zs", b.zs.as_ptr()),
    );
    let out = pick_mut(null, "out", b.out.as_mut_ptr());
    let gradient = pick_mut(null, "out_gradient", b.gradient.as_mut_ptr());
    // SAFETY: each pointer is null or a live buffer at least as long as the call reads or writes.
    unsafe {
        match name {
            "hog_noise_sample" => {
                hog_noise_sample(s, 1.0, 2.0, 3.0, pick_mut(null, "out", &mut b.single))
            }
            "hog_noise_sample_points" => hog_noise_sample_points(s, xs, ys, zs, n, out),
            "hog_noise_sample_points_2d" => hog_noise_sample_points_2d(s, xs, ys, n, out),
            "hog_noise_sample_points_with_gradient" => {
                hog_noise_sample_points_with_gradient(s, xs, ys, zs, n, out, gradient)
            }
            "hog_noise_sample_points_with_gradient_2d" => {
                hog_noise_sample_points_with_gradient_2d(s, xs, ys, n, out, gradient)
            }
            "hog_noise_sample_grid" => hog_noise_sample_grid(
                s,
                pick(null, "start", b.start.as_ptr()),
                pick(null, "shape", b.shape.as_ptr()),
                pick(null, "scales", b.scales.as_ptr()),
                out,
                n,
            ),
            "hog_noise_warp_points" => hog_noise_warp_points(s, xs, ys, zs, n, out),
            "hog_noise_warp_points_2d" => hog_noise_warp_points_2d(s, xs, ys, n, out),
            other => panic!("no call {other}"),
        }
    }
}

#[test]
fn every_null_argument_of_every_call_is_refused_and_nothing_is_written() {
    let sampler = make(&[]);
    let mut failures = Vec::new();
    for (name, arguments) in CALLS {
        for argument in arguments {
            let mut b = Buffers::new(3);
            let status = call(name, argument, sampler, &mut b, 3);
            let want = format!("{name}: {argument} is null");
            if status != HogNoiseNullArgument || message() != want || !b.untouched() {
                failures.push(format!(
                    "{name} with {argument} null: {status:?}, {:?}, written: {}",
                    message(),
                    !b.untouched()
                ));
            }
        }
    }
    free(sampler);
    assert!(failures.is_empty(), "{}", failures.join("\n"));
}

#[test]
fn the_record_calls_refuse_their_null_arguments() {
    let name = c"octaves";
    let mut params: *mut HogNoiseParams = ptr::null_mut();
    // SAFETY: every pointer is null or live; the record is freed once.
    unsafe {
        assert_eq!(hog_noise_params_new(ptr::null_mut()), HogNoiseNullArgument);
        assert_eq!(message(), "hog_noise_params_new: out is null");
        assert_eq!(hog_noise_params_new(&mut params), HogNoiseOk);
        assert_eq!(
            hog_noise_params_set_int(ptr::null_mut(), name.as_ptr(), 3),
            HogNoiseNullArgument
        );
        assert_eq!(message(), "hog_noise_params_set_int: params is null");
        assert_eq!(
            hog_noise_params_set_int(params, ptr::null(), 3),
            HogNoiseNullArgument
        );
        assert_eq!(message(), "hog_noise_params_set_int: name is null");
        assert_eq!(
            hog_noise_params_set_str(params, c"bogus".as_ptr(), ptr::null()),
            HogNoiseNullArgument,
            "rule 1 comes before the name's check"
        );
        assert_eq!(message(), "hog_noise_params_set_str: value is null");
        assert_eq!(
            hog_noise_params_set_str(params, c"noise_type".as_ptr(), c"\xff".as_ptr()),
            HogNoiseInvalid
        );
        assert_eq!(message(), "noise_type: not UTF-8");
        let mut sampler: *mut HogNoiseSampler = ptr::null_mut();
        assert_eq!(
            hog_noise_sampler_new(ptr::null(), &mut sampler),
            HogNoiseNullArgument
        );
        assert_eq!(message(), "hog_noise_sampler_new: params is null");
        assert_eq!(
            hog_noise_sampler_new(params, ptr::null_mut()),
            HogNoiseNullArgument
        );
        assert_eq!(message(), "hog_noise_sampler_new: out is null");
        assert!(sampler.is_null(), "nothing written on a refusal");
        hog_noise_params_free(params);
    }
}

#[test]
fn a_length_of_zero_with_null_buffers_is_ok_and_reads_nothing() {
    let sampler = make(&[]);
    // SAFETY: n is 0, so no buffer is read or written.
    unsafe {
        let (n, f) = (0, ptr::null::<f32>());
        let o = ptr::null_mut::<f32>();
        assert_eq!(hog_noise_sample_points(sampler, f, f, f, n, o), HogNoiseOk);
        assert_eq!(hog_noise_sample_points_2d(sampler, f, f, n, o), HogNoiseOk);
        assert_eq!(
            hog_noise_sample_points_with_gradient(sampler, f, f, f, n, o, o),
            HogNoiseOk
        );
        assert_eq!(
            hog_noise_sample_points_with_gradient_2d(sampler, f, f, n, o, o),
            HogNoiseOk
        );
        assert_eq!(hog_noise_warp_points(sampler, f, f, f, n, o), HogNoiseOk);
        assert_eq!(hog_noise_warp_points_2d(sampler, f, f, n, o), HogNoiseOk);
    }
    free(sampler);
}

#[test]
fn a_length_that_overflows_or_passes_isize_max_bytes_is_refused_before_anything_is_read() {
    let sampler = make(&[]);
    let d = NonNull::<f32>::dangling();
    let (f, o) = (d.as_ptr().cast_const(), d.as_ptr());
    // SAFETY: rule 2 refuses before a buffer is read or written, which is what this proves.
    unsafe {
        let n = usize::MAX / 3 + 1;
        assert_eq!(
            hog_noise_sample_points_with_gradient(sampler, f, f, f, n, o, o),
            HogNoiseBadLength,
            "3n overflows"
        );
        assert_eq!(
            hog_noise_warp_points(sampler, f, f, f, n, o),
            HogNoiseBadLength
        );
        let n = isize::MAX as usize / 4 + 1;
        assert_eq!(
            hog_noise_sample_points(sampler, f, f, f, n, o),
            HogNoiseBadLength,
            "4n bytes pass isize::MAX"
        );
    }
    free(sampler);
}

#[test]
fn the_grid_refuses_a_wrong_out_len_an_overflowing_shape_and_a_start_past_i64_max() {
    let sampler = make(&[]);
    let grid = |start: [i64; 3], shape: [usize; 3], out: &mut Vec<f32>, out_len: usize| {
        // SAFETY: start, shape and scales are three elements; out is live and at least out_len long, or rule 2
        // refuses before it is touched.
        unsafe {
            hog_noise_sample_grid(
                sampler,
                start.as_ptr(),
                shape.as_ptr(),
                [1.0; 3].as_ptr(),
                out.as_mut_ptr(),
                out_len,
            )
        }
    };
    let untouched = |out: &[f32]| out.iter().all(|v| v.to_bits() == SENTINEL.to_bits());

    let mut out = vec![SENTINEL; 8];
    assert_eq!(grid([0; 3], [2, 3, 1], &mut out, 5), HogNoiseBadLength);
    assert_eq!(
        message(),
        "hog_noise_sample_grid: out_len is 5, the shape needs 6"
    );
    assert_eq!(grid([0; 3], [2, 3, 1], &mut out, 7), HogNoiseBadLength);
    assert_eq!(
        grid([0; 3], [usize::MAX, 2, 1], &mut out, 2),
        HogNoiseBadLength
    );
    assert_eq!(
        grid([i64::MAX, 0, 0], [2, 1, 1], &mut out, 2),
        HogNoiseBadLength
    );
    // A shape past INT64_MAX is refused whatever its start, with its message, and an empty grid with it
    let past = 1usize << 63;
    assert_eq!(grid([0; 3], [past, 0, 1], &mut out, 0), HogNoiseBadLength);
    assert_eq!(
        message(),
        format!("hog_noise_sample_grid: shape [0] is {past}, past INT64_MAX")
    );
    assert_eq!(
        grid([-5, 0, 0], [1, past, 1], &mut out, past),
        HogNoiseBadLength
    );
    assert!(untouched(&out), "nothing written on a refusal");
    assert_eq!(grid([i64::MAX, 0, 0], [1, 1, 1], &mut out, 1), HogNoiseOk);
    assert!(!untouched(&out[..1]), "the one cell written");
    free(sampler);
}

#[test]
fn a_gradient_of_a_configuration_with_none_is_refused_even_at_zero_points() {
    let sampler = make(&[("noise_type", Field::Str("WHITE_NOISE"))]);
    for n in [3, 0] {
        let mut b = Buffers::new(3);
        assert_eq!(
            call(
                "hog_noise_sample_points_with_gradient",
                "",
                sampler,
                &mut b,
                n
            ),
            HogNoiseNoGradient,
            "3D at {n}"
        );
        assert!(message().contains("no gradient"), "{}", message());
        assert_eq!(
            call(
                "hog_noise_sample_points_with_gradient_2d",
                "",
                sampler,
                &mut b,
                n
            ),
            HogNoiseNoGradient,
            "2D at {n}"
        );
        assert!(b.untouched(), "nothing written at {n}");
    }
    free(sampler);
}

#[test]
fn a_field_set_twice_takes_its_second_value() {
    let twice = make(&[
        ("fractal_type", Field::Str("FBM")),
        ("octaves", Field::Int(5)),
        ("octaves", Field::Int(2)),
    ]);
    let once = make(&[
        ("fractal_type", Field::Str("FBM")),
        ("octaves", Field::Int(2)),
    ]);
    let (mut a, mut b) = (Buffers::new(16), Buffers::new(16));
    assert_eq!(
        call("hog_noise_sample_points", "", twice, &mut a, 16),
        HogNoiseOk
    );
    assert_eq!(
        call("hog_noise_sample_points", "", once, &mut b, 16),
        HogNoiseOk
    );
    let bits = |v: &[f32]| v[..16].iter().map(|x| x.to_bits()).collect::<Vec<_>>();
    assert!(
        !bits(&a.out).contains(&SENTINEL.to_bits()),
        "every point written"
    );
    assert_eq!(bits(&a.out), bits(&b.out));
    free(twice);
    free(once);
}

#[test]
fn hog_noise_sample_is_sampler_sample_and_the_other_calls_do_what_they_say() {
    let sampler = make(&[]);
    let rust = Sampler::new(&NoiseParams::default()).unwrap();
    for (x, y, z) in [(0.5, -1.25, 3.0), (100.0, 7.5, -0.125), (-3e4, 2e3, 1.0)] {
        let mut out = SENTINEL_F64;
        // SAFETY: the sampler is live and out is a live f64.
        let status = unsafe { hog_noise_sample(sampler, x, y, z, &mut out) };
        assert_eq!(status, HogNoiseOk);
        assert_eq!(
            out.to_bits(),
            rust.sample(x, y, z).to_bits(),
            "at {x}, {y}, {z}"
        );
    }
    free(sampler);
    // SAFETY: NULL is allowed and does nothing; version returns a static string.
    unsafe {
        hog_noise_params_free(ptr::null_mut());
        hog_noise_sampler_free(ptr::null_mut());
        assert_eq!(
            CStr::from_ptr(hog_noise_version()).to_str().unwrap(),
            env!("CARGO_PKG_VERSION")
        );
    }
}

#[test]
fn the_message_is_set_by_a_refusal_cleared_by_a_success_and_kept_per_thread() {
    let sampler = make(&[]);
    let mut b = Buffers::new(3);
    assert_eq!(
        call("hog_noise_sample_points", "xs", sampler, &mut b, 3),
        HogNoiseNullArgument
    );
    let refused = message();
    assert_eq!(refused, "hog_noise_sample_points: xs is null");
    // SAFETY: neither reads an argument.
    unsafe {
        hog_noise_version();
        hog_noise_last_error();
    }
    assert_eq!(message(), refused, "last_error and version leave it");
    let address = sampler as usize;
    std::thread::spawn(move || {
        let sampler = address as *const HogNoiseSampler;
        let mut b = Buffers::new(3);
        assert_eq!(
            call("hog_noise_sample_points", "ys", sampler, &mut b, 3),
            HogNoiseNullArgument
        );
        assert_eq!(
            call("hog_noise_sample_points", "", sampler, &mut b, 3),
            HogNoiseOk
        );
        assert_eq!(message(), "");
    })
    .join()
    .unwrap();
    assert_eq!(
        message(),
        refused,
        "another thread's calls leave this one's"
    );
    assert_eq!(
        call("hog_noise_sample_points", "", sampler, &mut b, 3),
        HogNoiseOk
    );
    assert_eq!(message(), "", "a success clears it");
    free(sampler);
}

/// `vectors/points/scatter_<axis>.f32`, raw little-endian `f32`.
fn scatter(axis: char) -> Vec<f32> {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join(format!("../../../vectors/points/scatter_{axis}.f32"));
    let bytes = std::fs::read(&path).unwrap_or_else(|e| panic!("{}: {e}", path.display()));
    bytes
        .as_chunks::<4>()
        .0
        .iter()
        .map(|c| f32::from_le_bytes(*c))
        .collect()
}

#[test]
fn one_sampler_read_from_eight_threads_gives_the_single_threaded_bits() {
    let sampler = make(&[
        ("fractal_type", Field::Str("FBM")),
        ("octaves", Field::Int(4)),
    ]);
    let (xs, ys, zs) = (scatter('x'), scatter('y'), scatter('z'));
    let n = xs.len();
    assert_eq!(n, 4096, "scatter_3d");
    let sample = |sampler: *const HogNoiseSampler| {
        let mut out = vec![SENTINEL; n];
        // SAFETY: the sampler is live; the buffers are n long.
        let status = unsafe {
            hog_noise_sample_points(
                sampler,
                xs.as_ptr(),
                ys.as_ptr(),
                zs.as_ptr(),
                n,
                out.as_mut_ptr(),
            )
        };
        assert_eq!(status, HogNoiseOk);
        out.iter().map(|v| v.to_bits()).collect::<Vec<_>>()
    };
    let alone = sample(sampler);
    assert!(!alone.contains(&SENTINEL.to_bits()), "every point written");
    // SAFETY: the sampler is live until it is freed below, after every thread has joined.
    let shared: &HogNoiseSampler = unsafe { &*sampler };
    std::thread::scope(|scope| {
        let threads: Vec<_> = (0..8)
            .map(|_| scope.spawn(|| sample(ptr::from_ref(shared))))
            .collect();
        for thread in threads {
            assert!(thread.join().unwrap() == alone, "a thread's bits differ");
        }
    });
    free(sampler);
}
