# hog-noise (Rust)

A CPU port of HogNoise's Python package `hog_noise` to Rust, held bit for bit to the hog cases in
[`vectors/`](../../../vectors/README.md). It is HogNoise's first [port](../../../spec/PORTING.md): the same noise, not a
new one, and right only where it gives the vectors' numbers.

No dependencies at run time, no `unsafe`, one thread. It is not on crates.io (`publish = false`); use it from this
repository by path or by git.

## What it covers

| Feature | State |
| --- | --- |
| The parameter record: every field, its defaults, its refusals and derived values | all of it |
| Every noise: OpenSimplex2, OpenSimplex2S, Perlin, Value, ValueCubic, cellular (every distance and return, Cave and NoiseLookup among them), white noise, classic Simplex; 2D and 3D, with the 3D rotations | ported |
| The fractals: none, FBm, Ridged, PingPong, Billow, RigidMulti | ported |
| The domain warp: BasicGrid, OpenSimplex2, OpenSimplex2Reduced; single, progressive and independent | ported |
| The perturbs: gradient, gradient fractal, and their normalise modes | ported |
| The gradients and the slope-damped fractal | the next increment |

A parameter record that needs something not yet ported is refused by `Sampler::new` with an `Unsupported` error that
names it (`fractal:SLOPE_DAMPED`). It never gives a wrong answer instead. The gradient calls are not there yet.

## Using it

```rust
use hog_noise::{FractalType, NoiseParams, NoiseType, Sampler};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let params = NoiseParams {
        seed: 1337,
        frequency: 0.01,
        noise_type: NoiseType::OpenSimplex2,
        fractal_type: FractalType::Fbm,
        octaves: 4,
        ..NoiseParams::default()
    }
    .new()?; // normalises and refuses as Python's NoiseParams does

    let sampler = Sampler::new(&params)?;

    // Many points: f32 in, f32 out, a length mismatch refused before anything is written.
    let (xs, ys, zs) = (vec![0.0, 1.5, 3.0], vec![0.0; 3], vec![0.0; 3]);
    let mut out = vec![0.0f32; 3];
    sampler.sample_points(&xs, &ys, &zs, &mut out)?; // and sample_points_2d without zs

    // A grid, C order (x outermost): cell [ix, iy, iz] at ((start + i) as f64 * scale) as f32.
    let field: Vec<f32> = sampler.sample_grid([0, 0, 0], [256, 256, 1], [1.0, 1.0, 1.0]);

    // One point, as f64 and unrounded, as Python's `sample` returns it.
    let value: f64 = sampler.sample(10.0, 20.0, 30.0);

    // The domain warp alone: the warped raw coordinates, three per point, row-major (two with warp_points_2d).
    let warped: Vec<f32> = sampler.warp_points(&xs, &ys, &zs)?;
    Ok(())
}
```

`NoiseParams::from_fields` reads the record from name and value pairs, the vectors' form, refusing what Python's
`NoiseParams.from_dict` refuses; `to_fields` is its inverse.

## The contract

Each function is a port of the `scalar.py` function its doc comment names, with the same operations on the same
types in the same order: 64-bit integers wrapped to 32 where Python wraps them, `f64` after the frequency multiply,
FastNoiseLite's rounding quirks kept (`fast_floor(-1.0)` is -2). That is what "bit for bit" rests on, and the tests
prove it case by case.

A coordinate that is NaN, infinite or past about 2^63 after the frequency multiply gives a number, since Rust's `as`
saturates where Python would raise; nothing promises which number.

## Its tests

From the repository's root:

```bash
cargo test --locked             # and --release: both must pass
cargo clippy --all-targets --locked -- -D warnings
cargo fmt --check
```

`tests/vectors.rs` runs every case in `vectors/`. It checks each file's sha256 first, then:

- a hog case passes when every value's bits are equal;
- an original case is judged as `hog_noise.conformance` judges it;
- a case for an unported feature must be refused under a name in `tests/pending.rs`. An entry there that no case is
  refused for fails as stale, so that list only shrinks.

`tests/record_cases.rs` holds the record to `spec/params.cases.json`, and `tests/tables.rs` holds the tables to
`spec/manifest.json`. The repository's gate (`make check`) runs all of these through `tests/test_rust_crate.py`, and CI
runs them on Ubuntu and Windows.

The toolchain is pinned by `rust-toolchain.toml` at the root.

## Licence

MIT, see [LICENSE](LICENSE). The lookup tables, embedded from `spec/tables/`, are FastNoiseLite's, as
[NOTICE](NOTICE) says.
