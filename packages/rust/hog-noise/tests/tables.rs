//! The embedded tables are the port spec's: each table's bytes hash to `spec/manifest.json`'s sha256 for its file,
//! and its length is the manifest's `count`.

use std::fs;
use std::path::PathBuf;

use hog_noise::tables::{GRADIENTS_2D, GRADIENTS_3D, RAND_VECS_2D, RAND_VECS_3D};
use sha2::{Digest, Sha256};

fn spec_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../spec")
}

fn manifest() -> serde_json::Value {
    let path = spec_dir().join("manifest.json");
    let text = fs::read_to_string(&path).unwrap_or_else(|e| panic!("{}: {e}", path.display()));
    serde_json::from_str(&text).unwrap_or_else(|e| panic!("{}: {e}", path.display()))
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn check(name: &str, table: &[f32]) {
    let manifest = manifest();
    let entry = &manifest["tables"][name];
    let file = entry["file"]
        .as_str()
        .unwrap_or_else(|| panic!("{name}: no file in spec/manifest.json"));
    let count = entry["count"]
        .as_u64()
        .unwrap_or_else(|| panic!("{name}: no count in spec/manifest.json"));
    assert_eq!(table.len() as u64, count, "{name}: the manifest's count");
    let bytes: Vec<u8> = table.iter().flat_map(|v| v.to_le_bytes()).collect();
    let want = manifest["files"][file]
        .as_str()
        .unwrap_or_else(|| panic!("{file}: no sha256 in spec/manifest.json"));
    assert_eq!(
        hex(&Sha256::digest(&bytes)),
        want,
        "{name}: the sha256 of {file}"
    );
}

#[test]
fn gradients_2d_is_the_spec_table() {
    check("gradients_2d", &GRADIENTS_2D);
}

#[test]
fn gradients_3d_is_the_spec_table() {
    check("gradients_3d", &GRADIENTS_3D);
}

#[test]
fn rand_vecs_2d_is_the_spec_table() {
    check("rand_vecs_2d", &RAND_VECS_2D);
}

#[test]
fn rand_vecs_3d_is_the_spec_table() {
    check("rand_vecs_3d", &RAND_VECS_3D);
}
