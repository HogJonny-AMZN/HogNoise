//! `Sampler::sample`, which no vector case calls: it is `sample_points` for one point, unrounded.

use hog_noise::{ErrorKind, FractalType, NoiseParams, NoiseType, Sampler};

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

#[test]
fn with_no_warp_warp_points_is_the_raw_points_row_major_and_a_length_mismatch_is_refused() {
    // scalar.py: warp2 and warp3, WARP_NONE: the raw point, not the BasicGrid fallback. A record with a warp is
    // refused at Sampler::new until the warp is ported, so this is the one path a sampler reaches until then.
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
