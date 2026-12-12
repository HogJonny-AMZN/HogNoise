//! `Sampler::sample`, which no vector case calls: it is `sample_points` for one point, unrounded.

use hog_noise::{FractalType, NoiseParams, NoiseType, Sampler};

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
