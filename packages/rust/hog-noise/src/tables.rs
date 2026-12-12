//! FastNoiseLite's lookup tables (MIT, Jordan Peck and contributors), as the port spec writes them: `spec/tables/`,
//! raw little-endian float32, decoded at compile time. `tests/tables.rs` holds them to `spec/manifest.json`.

/// Decode `N` little-endian float32 values from `bytes`; the length must be exactly `4 * N`.
const fn decode<const N: usize>(bytes: &[u8]) -> [f32; N] {
    assert!(bytes.len() == 4 * N, "a table file is 4 bytes per value");
    let mut out = [0.0f32; N];
    let mut i = 0;
    while i < N {
        let b = [
            bytes[4 * i],
            bytes[4 * i + 1],
            bytes[4 * i + 2],
            bytes[4 * i + 3],
        ];
        out[i] = f32::from_bits(u32::from_le_bytes(b));
        i += 1;
    }
    out
}

/// `spec/tables/gradients_2d.f32`: x, y pairs.
pub static GRADIENTS_2D: [f32; 256] =
    decode(include_bytes!("../../../../spec/tables/gradients_2d.f32"));
/// `spec/tables/gradients_3d.f32`: x, y, z, 0 quadruples.
pub static GRADIENTS_3D: [f32; 256] =
    decode(include_bytes!("../../../../spec/tables/gradients_3d.f32"));
/// `spec/tables/rand_vecs_2d.f32`: x, y pairs.
pub static RAND_VECS_2D: [f32; 512] =
    decode(include_bytes!("../../../../spec/tables/rand_vecs_2d.f32"));
/// `spec/tables/rand_vecs_3d.f32`: x, y, z, 0 quadruples.
pub static RAND_VECS_3D: [f32; 1024] =
    decode(include_bytes!("../../../../spec/tables/rand_vecs_3d.f32"));
