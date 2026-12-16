//! What no vector case holds: `Sampler::sample` (`sample_points` for one point, unrounded), the weights no hog case
//! uses, the refusals, the values a gradient call writes, and extreme coordinates.

mod common;

use hog_noise::{ErrorKind, FractalType, NoiseParams, NoiseType, Sampler};

#[test]
fn the_values_a_gradient_call_writes_are_sample_points_bit_for_bit_for_every_gradient_case() {
    // A gradient file holds the gradient only; these are the values Python's docstring promises
    let vectors = common::load(&common::vectors_dir()).unwrap_or_else(|e| panic!("vectors/: {e}"));
    let mut checked = 0;
    for case in vectors.cases.iter().filter(|c| c.output == "gradient") {
        let ps = &vectors.point_sets[&case.point_set];
        let sampler = Sampler::new(&case.params).unwrap();
        let a = &ps.axes;
        let (mut with, mut without) = (vec![0.0f32; ps.count], vec![0.0f32; ps.count]);
        let mut gradient = vec![0.0f32; ps.dims * ps.count];
        if ps.dims == 3 {
            sampler
                .sample_points_with_gradient(&a[0], &a[1], &a[2], &mut with, &mut gradient)
                .unwrap();
            sampler
                .sample_points(&a[0], &a[1], &a[2], &mut without)
                .unwrap();
        } else {
            sampler
                .sample_points_with_gradient_2d(&a[0], &a[1], &mut with, &mut gradient)
                .unwrap();
            sampler
                .sample_points_2d(&a[0], &a[1], &mut without)
                .unwrap();
        }
        let off = (0..ps.count).find(|&i| with[i].to_bits() != without[i].to_bits());
        assert_eq!(off, None, "{}: the values differ at that point", case.id);
        checked += 1;
    }
    assert_eq!(checked, 64, "the gradient cases");
}

/// The first hog case whose output and point set match, with its point set.
fn first_hog(
    vectors: &common::Vectors,
    pick: impl Fn(&common::Case, &common::PointSet) -> bool,
) -> (common::Case, common::PointSet) {
    vectors
        .cases
        .iter()
        .filter(|c| c.set == "hog")
        .map(|c| (c, &vectors.point_sets[&c.point_set]))
        .find(|(c, ps)| pick(c, ps))
        .map(|(c, ps)| (c.clone(), ps.clone()))
        .unwrap_or_else(|| panic!("no hog case of that kind"))
}

/// The first index where two outputs differ in their bits, or their lengths if those differ.
fn first_off(a: &[f32], b: &[f32]) -> Option<usize> {
    if a.len() != b.len() {
        return Some(a.len().min(b.len()));
    }
    (0..a.len()).find(|&i| a[i].to_bits() != b[i].to_bits())
}

/// A value no call writes: a NaN with a payload.
const SENTINEL: f32 = f32::from_bits(0x7fc0_dead);

#[test]
fn the_into_calls_write_their_vec_versions_bits_on_a_hog_case_of_each() {
    let vectors = common::load(&common::vectors_dir()).unwrap_or_else(|e| panic!("vectors/: {e}"));

    let (case, ps) = first_hog(&vectors, |c, ps| c.output == "noise" && ps.from.is_some());
    let sampler = Sampler::new(&case.params).unwrap();
    let g = ps.from.clone().unwrap();
    let mut out = vec![SENTINEL; ps.count];
    sampler
        .sample_grid_into(g.start, g.shape, g.scales, &mut out)
        .unwrap();
    assert_eq!(
        first_off(&out, &sampler.sample_grid(g.start, g.shape, g.scales)),
        None,
        "{}: sample_grid_into",
        case.id
    );

    let (case, ps) = first_hog(&vectors, |c, ps| c.output == "warp" && ps.dims == 3);
    let sampler = Sampler::new(&case.params).unwrap();
    let a = &ps.axes;
    let mut out = vec![SENTINEL; 3 * ps.count];
    sampler
        .warp_points_into(&a[0], &a[1], &a[2], &mut out)
        .unwrap();
    let want = sampler.warp_points(&a[0], &a[1], &a[2]).unwrap();
    assert_eq!(
        first_off(&out, &want),
        None,
        "{}: warp_points_into",
        case.id
    );

    let (case, ps) = first_hog(&vectors, |c, ps| c.output == "warp" && ps.dims == 2);
    let sampler = Sampler::new(&case.params).unwrap();
    let a = &ps.axes;
    let mut out = vec![SENTINEL; 2 * ps.count];
    sampler.warp_points_2d_into(&a[0], &a[1], &mut out).unwrap();
    let want = sampler.warp_points_2d(&a[0], &a[1]).unwrap();
    assert_eq!(
        first_off(&out, &want),
        None,
        "{}: warp_points_2d_into",
        case.id
    );
}

#[test]
fn the_into_calls_refuse_a_wrong_out_length_and_leave_out_untouched() {
    let sampler = Sampler::new(&NoiseParams::default()).unwrap();
    let untouched = |out: &[f32]| out.iter().all(|v| v.to_bits() == SENTINEL.to_bits());

    let mut out = vec![SENTINEL; 5];
    let e = sampler
        .sample_grid_into([0, 0, 0], [2, 3, 1], [1.0; 3], &mut out)
        .unwrap_err();
    assert_eq!(e.lengths, [("cells", 6), ("out", 5)]);
    assert!(untouched(&out), "sample_grid_into wrote on a refusal");

    let (xs, ys, zs) = ([1.0f32, 2.0], [3.0f32, 4.0], [5.0f32, 6.0]);
    let mut out = vec![SENTINEL; 5];
    let e = sampler
        .warp_points_into(&xs, &ys, &zs, &mut out)
        .unwrap_err();
    assert_eq!(e.lengths, [("xs", 2), ("ys", 2), ("zs", 2), ("out", 5)]);
    assert!(untouched(&out), "warp_points_into wrote on a refusal");

    let mut out = vec![SENTINEL; 3];
    let e = sampler.warp_points_2d_into(&xs, &ys, &mut out).unwrap_err();
    assert_eq!(e.lengths, [("xs", 2), ("ys", 2), ("out", 3)]);
    assert!(untouched(&out), "warp_points_2d_into wrote on a refusal");
}

#[test]
fn sample_is_sample_points_unrounded() {
    let params = NoiseParams {
        noise_type: NoiseType::OpenSimplex2,
        fractal_type: FractalType::Fbm,
        octaves: 3,
        ..NoiseParams::default()
    }
    .new()
    .unwrap();
    let sampler = Sampler::new(&params).unwrap();
    let (xs, ys, zs): (Vec<f32>, Vec<f32>, Vec<f32>) = (0..64)
        .map(|i| {
            let f = i as f32;
            (f * 3.7 - 90.0, f * -1.3 + 5.0, f * 0.61)
        })
        .fold(
            (vec![], vec![], vec![]),
            |(mut a, mut b, mut c), (x, y, z)| {
                a.push(x);
                b.push(y);
                c.push(z);
                (a, b, c)
            },
        );
    let mut out = vec![0.0f32; xs.len()];
    sampler.sample_points(&xs, &ys, &zs, &mut out).unwrap();
    for i in 0..xs.len() {
        let one = sampler.sample(xs[i] as f64, ys[i] as f64, zs[i] as f64);
        assert_eq!((one as f32).to_bits(), out[i].to_bits(), "point {i}");
    }
}

/// The bits `sample_points` and `sample_points_2d` give for Perlin under `fractal` at 3 octaves, frequency 0.05.
#[expect(
    clippy::unwrap_used,
    reason = "a test helper: a panic here is the calling test's failure"
)]
fn weighted_bits(fractal: FractalType, weighted: f64) -> ([u32; 4], [u32; 4]) {
    let params = NoiseParams {
        noise_type: NoiseType::Perlin,
        fractal_type: fractal,
        octaves: 3,
        weighted_strength: weighted,
        frequency: 0.05,
        ..NoiseParams::default()
    }
    .new()
    .unwrap();
    let sampler = Sampler::new(&params).unwrap();
    let (xs, ys, zs) = (
        [1.25f32, -7.5, 40.0, 0.3],
        [-2.5f32, 3.75, -11.0, 0.9],
        [0.75f32, 19.0, 2.5, -4.4],
    );
    let (mut three, mut two) = ([0.0f32; 4], [0.0f32; 4]);
    sampler.sample_points(&xs, &ys, &zs, &mut three).unwrap();
    sampler.sample_points_2d(&xs, &ys, &mut two).unwrap();
    (three.map(f32::to_bits), two.map(f32::to_bits))
}

#[test]
fn billow_weights_its_amplitude_and_rigid_multi_ignores_the_weight_as_scalar_py_does() {
    // No hog case has a weighted Billow or RigidMulti, so these bits are the numpy rendering's (scalar.py), taken
    // with make_sampler(params, "numpy") on the same record and points.
    assert_eq!(
        weighted_bits(FractalType::Billow, 0.5),
        (
            [0xbf0ce397, 0xbe93425a, 0xbe730f57, 0xbeb37832],
            [0xbf18ac4b, 0xbf262c6c, 0xbe240f77, 0xbf29c6d5]
        ),
        "Billow, weighted 0.5"
    );
    let rigid = (
        [0x3e6aba36, 0x3e553a77, 0x3e659bbd, 0x3e9bc6fb],
        [0x3ec507b4, 0x3edc65c3, 0xbe42ac2c, 0x3e77f61d],
    );
    assert_eq!(
        weighted_bits(FractalType::RigidMulti, 0.0),
        rigid,
        "RigidMulti, unweighted"
    );
    assert_eq!(
        weighted_bits(FractalType::RigidMulti, 0.5),
        rigid,
        "RigidMulti, weighted 0.5"
    );
}

#[test]
fn with_no_warp_warp_points_is_the_raw_points_row_major_and_a_length_mismatch_is_refused() {
    // scalar.py: warp2 and warp3, WARP_NONE: the raw point, not the BasicGrid fallback a warped record's unknown
    // type falls to; and a length mismatch refused before anything is computed.
    let sampler = Sampler::new(&NoiseParams::default()).unwrap();
    let (xs, ys, zs) = ([1.5f32, -2.25], [3.0f32, 1e30], [-0.0f32, 7.0]);
    let three = sampler.warp_points(&xs, &ys, &zs).unwrap();
    assert_eq!(three, [1.5, 3.0, -0.0, -2.25, 1e30, 7.0]);
    assert_eq!(three[2].to_bits(), (-0.0f32).to_bits(), "a raw -0 stays -0");
    assert_eq!(
        sampler.warp_points_2d(&xs, &ys).unwrap(),
        [1.5, 3.0, -2.25, 1e30]
    );
    let short = sampler.warp_points(&xs, &ys, &zs[..1]).unwrap_err();
    assert_eq!(short.lengths, [("xs", 2), ("ys", 2), ("zs", 1)]);
    assert!(sampler.warp_points_2d(&xs[..1], &ys).is_err());
}

#[test]
fn a_record_with_a_warp_is_accepted_and_warp_points_moves_the_point() {
    // Until increment 2's Task 6 this record was refused as `warp`; the vectors hold the warp's values
    let params = NoiseParams {
        domain_warp: hog_noise::DomainWarpType::BasicGrid,
        domain_warp_amp: 30.0,
        ..NoiseParams::default()
    };
    let sampler = Sampler::new(&params).unwrap();
    let warped = sampler.warp_points_2d(&[12.5], &[-7.25]).unwrap();
    assert_eq!(warped.len(), 2);
    assert_ne!(warped, [12.5, -7.25]);
}

#[test]
fn a_record_that_skipped_new_is_checked_and_normalised_by_sampler_new() {
    let raw = NoiseParams {
        fractal_type: FractalType::Fbm,
        octaves: 0,
        ..NoiseParams::default()
    };
    let normalised = NoiseParams {
        octaves: 1,
        ..raw.clone()
    };
    let (a, b) = (
        Sampler::new(&raw).unwrap(),
        Sampler::new(&normalised).unwrap(),
    );
    assert_eq!(a.params().octaves, 1);
    assert_eq!(
        a.sample(10.0, 20.0, 30.0).to_bits(),
        b.sample(10.0, 20.0, 30.0).to_bits()
    );
    let invalid = NoiseParams {
        slope_damping: f64::NAN,
        ..NoiseParams::default()
    };
    assert_eq!(Sampler::new(&invalid).unwrap_err().kind, ErrorKind::Invalid);
}

/// Sample `params` at ±inf, NaN, ±1e30 and 3e38, on every axis and on one, in 3D and 2D: a debug build panics on
/// an integer step that overflows, so returning at all is the test.
#[expect(
    clippy::unwrap_used,
    reason = "a test helper: a panic here is the calling test's failure"
)]
fn probe_extremes(params: NoiseParams) {
    let extremes = [
        f64::INFINITY,
        f64::NEG_INFINITY,
        f64::NAN,
        1e30,
        -1e30,
        3e38,
    ];
    let sampler = Sampler::new(&params).unwrap();
    for v in extremes {
        let _ = sampler.sample(v, v, v);
        let _ = sampler.sample(v, 0.0, 0.0);
        let mut out = [0.0f32];
        sampler
            .sample_points_2d(&[v as f32], &[v as f32], &mut out)
            .unwrap();
        sampler
            .sample_points_2d(&[v as f32], &[0.0], &mut out)
            .unwrap();
    }
}

#[test]
fn an_extreme_coordinate_gives_a_number_without_a_panic_in_any_build() {
    let noises = [
        NoiseType::OpenSimplex2,
        NoiseType::OpenSimplex2S,
        NoiseType::Perlin,
        NoiseType::ValueCubic,
        NoiseType::Value,
        NoiseType::WhiteNoise,
        NoiseType::SimplexClassic,
    ];
    let fractals = [
        FractalType::None,
        FractalType::Fbm,
        FractalType::Ridged,
        FractalType::PingPong,
        FractalType::Billow,
        FractalType::RigidMulti,
    ];
    for noise_type in noises {
        for fractal_type in fractals {
            probe_extremes(NoiseParams {
                noise_type,
                fractal_type,
                octaves: 3,
                ..NoiseParams::default()
            });
        }
    }
}

#[test]
fn an_extreme_coordinate_gives_every_warp_a_number() {
    use hog_noise::DomainWarpType;
    let warps = [
        DomainWarpType::BasicGrid,
        DomainWarpType::OpenSimplex2,
        DomainWarpType::OpenSimplex2Reduced,
    ];
    // FBm is the single warp; the two warp fractals take the noise's octaves
    let fractals = [
        FractalType::Fbm,
        FractalType::DomainWarpProgressive,
        FractalType::DomainWarpIndependent,
    ];
    for domain_warp in warps {
        for fractal_type in fractals {
            let params = NoiseParams {
                domain_warp,
                fractal_type,
                octaves: 3,
                ..NoiseParams::default()
            };
            probe_extremes(params.clone());
            let sampler = Sampler::new(&params).unwrap();
            for v in [
                f32::INFINITY,
                f32::NEG_INFINITY,
                f32::NAN,
                1e30,
                -1e30,
                3e38,
            ] {
                sampler.warp_points(&[v], &[v], &[v]).unwrap();
                sampler.warp_points(&[v], &[0.0], &[0.0]).unwrap();
                sampler.warp_points_2d(&[v], &[v]).unwrap();
                sampler.warp_points_2d(&[v], &[0.0]).unwrap();
            }
        }
    }
}

#[test]
fn an_extreme_coordinate_gives_every_perturb_a_number() {
    use hog_noise::PerturbType;
    for perturb in [
        PerturbType::Gradient,
        PerturbType::GradientFractal,
        PerturbType::Normalise,
        PerturbType::GradientNormalise,
        PerturbType::GradientFractalNormalise,
    ] {
        probe_extremes(NoiseParams {
            noise_type: NoiseType::SimplexClassic,
            fractal_type: FractalType::Fbm,
            perturb,
            ..NoiseParams::default()
        });
    }
}

#[test]
fn an_extreme_coordinate_gives_cellular_a_number_under_every_distance_and_return() {
    use hog_noise::{CellularDistance, CellularReturn};
    let distances = [
        CellularDistance::Euclidean,
        CellularDistance::EuclideanSq,
        CellularDistance::Manhattan,
        CellularDistance::Hybrid,
        CellularDistance::Natural,
    ];
    let returns = [
        CellularReturn::CellValue,
        CellularReturn::Distance,
        CellularReturn::Distance2,
        CellularReturn::Distance2Add,
        CellularReturn::Distance2Sub,
        CellularReturn::Distance2Mul,
        CellularReturn::Distance2Div,
        CellularReturn::NoiseLookup,
        CellularReturn::Distance2Cave,
    ];
    for cellular_distance in distances {
        for cellular_return in returns {
            probe_extremes(NoiseParams {
                noise_type: NoiseType::Cellular,
                cellular_distance,
                cellular_return,
                ..NoiseParams::default()
            });
        }
    }
}

/// The six noises with a gradient.
const GRADIENT_NOISES: [NoiseType; 6] = [
    NoiseType::OpenSimplex2,
    NoiseType::OpenSimplex2S,
    NoiseType::Perlin,
    NoiseType::ValueCubic,
    NoiseType::Value,
    NoiseType::SimplexClassic,
];

#[test]
fn an_extreme_coordinate_panics_no_slope_damped_fractal_over_any_noise_it_takes() {
    // White noise and cellular are refused under it by NoiseParams::new, as Python refuses them
    for noise_type in GRADIENT_NOISES {
        for weighted_strength in [0.0, 0.5] {
            probe_extremes(NoiseParams {
                noise_type,
                fractal_type: FractalType::SlopeDamped,
                octaves: 3,
                weighted_strength,
                ..NoiseParams::default()
            });
        }
    }
}

#[test]
fn an_extreme_coordinate_panics_no_gradient_in_any_build() {
    let extremes = [
        f32::INFINITY,
        f32::NEG_INFINITY,
        f32::NAN,
        1e30,
        -1e30,
        3e38,
    ];
    let fractals = [
        FractalType::None,
        FractalType::Fbm,
        FractalType::Ridged,
        FractalType::Billow,
    ];
    for noise_type in GRADIENT_NOISES {
        for fractal_type in fractals {
            let sampler = Sampler::new(&NoiseParams {
                noise_type,
                fractal_type,
                octaves: 3,
                weighted_strength: 0.5,
                ..NoiseParams::default()
            })
            .unwrap();
            let (mut out, mut g3, mut g2) = ([0.0f32], [0.0f32; 3], [0.0f32; 2]);
            for v in extremes {
                for (x, y, z) in [(v, v, v), (v, 0.0, 0.0), (0.0, v, 0.0), (0.0, 0.0, v)] {
                    sampler
                        .sample_points_with_gradient(&[x], &[y], &[z], &mut out, &mut g3)
                        .unwrap();
                    sampler
                        .sample_points_with_gradient_2d(&[x], &[y], &mut out, &mut g2)
                        .unwrap();
                }
            }
        }
    }
}

const DESIGN: &str = "Docs/design/2026-11-28-analytic-derivatives.md";

/// What each gradient call gives for `params` on two points with slices of the right lengths, 3D then 2D.
#[expect(
    clippy::unwrap_used,
    reason = "a test helper: a panic here is the calling test's failure"
)]
fn gradient_calls(params: NoiseParams) -> [Result<(), hog_noise::GradientError>; 2] {
    let sampler = Sampler::new(&params.new().unwrap()).unwrap();
    let (xs, ys, zs) = ([1.5f32, -20.25], [3.0f32, 7.5], [0.5f32, -4.0]);
    let (mut out, mut g3, mut g2) = ([0.0f32; 2], [0.0f32; 6], [0.0f32; 4]);
    [
        sampler.sample_points_with_gradient(&xs, &ys, &zs, &mut out, &mut g3),
        sampler.sample_points_with_gradient_2d(&xs, &ys, &mut out, &mut g2),
    ]
}

#[test]
fn the_gradient_calls_refuse_each_configuration_python_refuses_with_its_message() {
    use hog_noise::{DomainWarpType, GradientError, PerturbType};
    let cases = [
        (
            NoiseParams {
                noise_type: NoiseType::WhiteNoise,
                ..NoiseParams::default()
            },
            "white noise has no derivative: it hashes its coordinates' bits, so it never will have one"
                .to_owned(),
        ),
        (
            NoiseParams {
                domain_warp: DomainWarpType::BasicGrid,
                ..NoiseParams::default()
            },
            format!("the gradient through a domain warp comes in stage 3 of {DESIGN}"),
        ),
        (
            NoiseParams {
                perturb: PerturbType::Gradient,
                ..NoiseParams::default()
            },
            format!("the gradient through a perturb comes in stage 3 of {DESIGN}"),
        ),
        (
            NoiseParams {
                noise_type: NoiseType::Cellular,
                ..NoiseParams::default()
            },
            format!("the gradient of cellular noise comes in stage 4 of {DESIGN}"),
        ),
        (
            NoiseParams {
                fractal_type: FractalType::SlopeDamped,
                ..NoiseParams::default()
            },
            format!(
                "the gradient of the slope-damped fractal needs second derivatives, which no stage of {DESIGN} plans"
            ),
        ),
        (
            NoiseParams {
                fractal_type: FractalType::PingPong,
                ..NoiseParams::default()
            },
            format!("the gradient of PingPong and RigidMulti is not yet planned ({DESIGN})"),
        ),
        (
            NoiseParams {
                fractal_type: FractalType::RigidMulti,
                ..NoiseParams::default()
            },
            format!("the gradient of PingPong and RigidMulti is not yet planned ({DESIGN})"),
        ),
    ];
    for (params, reason) in cases {
        let [three, two] = gradient_calls(params);
        for (got, call) in [
            (three, "sample_points_with_gradient"),
            (two, "sample_points_with_gradient_2d"),
        ] {
            let want = format!("{call}: no gradient for this configuration: {reason}");
            assert_eq!(
                got,
                Err(GradientError::NoGradient(want.clone())),
                "{reason}"
            );
            assert_eq!(got.unwrap_err().to_string(), want);
        }
    }
}

#[test]
fn the_gradient_refusal_takes_python_s_order() {
    use hog_noise::{DomainWarpType, GradientError, PerturbType};
    // Each record has two reasons; the first in gradient_refusal's order is the one given
    let cases = [
        (
            NoiseParams {
                noise_type: NoiseType::WhiteNoise,
                domain_warp: DomainWarpType::BasicGrid,
                ..NoiseParams::default()
            },
            "white noise",
        ),
        (
            NoiseParams {
                domain_warp: DomainWarpType::BasicGrid,
                perturb: PerturbType::Gradient,
                ..NoiseParams::default()
            },
            "through a domain warp",
        ),
        (
            NoiseParams {
                noise_type: NoiseType::Cellular,
                perturb: PerturbType::Gradient,
                ..NoiseParams::default()
            },
            "through a perturb",
        ),
        (
            NoiseParams {
                noise_type: NoiseType::Cellular,
                fractal_type: FractalType::PingPong,
                ..NoiseParams::default()
            },
            "of cellular noise",
        ),
    ];
    for (params, first) in cases {
        for got in gradient_calls(params) {
            assert!(
                matches!(&got, Err(GradientError::NoGradient(m)) if m.contains(first)),
                "{first}: {got:?}"
            );
        }
    }
    // A domain-warp fractal leaves the noise single-octave (noise_fractal_type), so only its warp refuses it
    let progressive = NoiseParams {
        fractal_type: FractalType::DomainWarpProgressive,
        domain_warp: DomainWarpType::BasicGrid,
        ..NoiseParams::default()
    };
    for got in gradient_calls(progressive) {
        assert!(
            matches!(&got, Err(GradientError::NoGradient(m)) if m.contains("through a domain warp")),
            "{got:?}"
        );
    }
}

#[test]
fn the_gradient_calls_refuse_before_checking_lengths_and_check_lengths_before_writing() {
    use hog_noise::GradientError;
    let white = Sampler::new(&NoiseParams {
        noise_type: NoiseType::WhiteNoise,
        ..NoiseParams::default()
    })
    .unwrap();
    let (mut out, mut g) = ([0.0f32; 1], [0.0f32; 1]);
    assert!(matches!(
        white.sample_points_with_gradient(&[1.0, 2.0], &[1.0], &[], &mut out, &mut g),
        Err(GradientError::NoGradient(_))
    ));
    assert!(matches!(
        white.sample_points_with_gradient_2d(&[1.0, 2.0], &[1.0], &mut out, &mut g),
        Err(GradientError::NoGradient(_))
    ));

    let sampler = Sampler::new(&NoiseParams::default()).unwrap();
    let (xs, ys, zs) = ([1.5f32, 2.5], [3.0f32, 4.0], [5.0f32, 6.0]);
    let sentinel = 7.0f32;
    // out_gradient is dims values per point: one short, one long, and the right count for the other dimension
    for g_len in [5, 7, 4] {
        let (mut out, mut g) = ([sentinel; 2], vec![sentinel; g_len]);
        let got = sampler.sample_points_with_gradient(&xs, &ys, &zs, &mut out, &mut g);
        let Err(GradientError::Length(e)) = got else {
            panic!("3D, out_gradient of {g_len}: {got:?}");
        };
        assert_eq!(
            e.lengths,
            [
                ("xs", 2),
                ("ys", 2),
                ("zs", 2),
                ("out", 2),
                ("out_gradient", g_len)
            ]
        );
        assert!(out.iter().chain(&g).all(|v| *v == sentinel), "3D wrote");
    }
    for g_len in [3, 5, 6] {
        let (mut out, mut g) = ([sentinel; 2], vec![sentinel; g_len]);
        let got = sampler.sample_points_with_gradient_2d(&xs, &ys, &mut out, &mut g);
        assert!(
            matches!(got, Err(GradientError::Length(_))),
            "2D, out_gradient of {g_len}: {got:?}"
        );
        assert!(out.iter().chain(&g).all(|v| *v == sentinel), "2D wrote");
    }
    // A coordinate or out of the wrong length
    let (mut out, mut g) = ([sentinel; 2], [sentinel; 6]);
    assert!(matches!(
        sampler.sample_points_with_gradient(&xs, &ys, &zs[..1], &mut out, &mut g),
        Err(GradientError::Length(_))
    ));
    let (mut out1, mut g4) = ([sentinel; 1], [sentinel; 4]);
    assert!(matches!(
        sampler.sample_points_with_gradient_2d(&xs, &ys, &mut out1, &mut g4),
        Err(GradientError::Length(_))
    ));
}
