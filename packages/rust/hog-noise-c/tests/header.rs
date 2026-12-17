//! The header's drift test (the C interface's spec, S5): `include/hog_noise.h` is what `cbindgen` writes from the
//! crate's exports, byte for byte.
//!
//! `HOG_NOISE_WRITE_HEADER=1 cargo test -p hog-noise-c --test header` rewrites the file, then fails, so the test can
//! never pass by rewriting: run it again without the variable.

use std::path::PathBuf;

const REWRITE: &str = "HOG_NOISE_WRITE_HEADER=1 cargo test -p hog-noise-c --test header";

/// The header `cbindgen` writes from the crate and `cbindgen.toml`.
fn generated() -> Vec<u8> {
    let crate_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let config = cbindgen::Config::from_file(crate_dir.join("cbindgen.toml"))
        .unwrap_or_else(|e| panic!("cbindgen.toml: {e}"));
    let bindings = cbindgen::Builder::new()
        .with_crate(&crate_dir)
        .with_config(config)
        .generate()
        .unwrap_or_else(|e| panic!("cbindgen: {e}"));
    let mut header = Vec::new();
    bindings.write(&mut header);
    header
}

/// The first line where two texts differ, by number, with each side's line.
fn first_difference(ours: &str, theirs: &str) -> (usize, String, String) {
    let (mut a, mut b) = (ours.lines(), theirs.lines());
    let mut number = 1;
    loop {
        match (a.next(), b.next()) {
            (Some(x), Some(y)) if x == y => number += 1,
            (x, y) => {
                let show =
                    |l: Option<&str>| l.map_or("(the end of the file)".to_owned(), str::to_owned);
                return (number, show(x), show(y));
            }
        }
    }
}

#[test]
fn the_checked_in_header_is_what_cbindgen_writes_from_the_exports() {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("include/hog_noise.h");
    let header = generated();
    if std::env::var_os("HOG_NOISE_WRITE_HEADER").is_some() {
        std::fs::create_dir_all(path.parent().unwrap()).unwrap();
        std::fs::write(&path, &header).unwrap();
        panic!(
            "wrote {}: run the test again without HOG_NOISE_WRITE_HEADER",
            path.display()
        );
    }
    let checked_in = std::fs::read(&path)
        .unwrap_or_else(|e| panic!("{}: {e}; write it with {REWRITE}", path.display()));
    if checked_in != header {
        let (number, ours, theirs) = first_difference(
            &String::from_utf8_lossy(&header),
            &String::from_utf8_lossy(&checked_in),
        );
        panic!(
            "{} differs from what cbindgen writes, first at line {number}:\n  cbindgen:   {ours}\n  checked in: \
             {theirs}\nrewrite it with {REWRITE}",
            path.display()
        );
    }
}
