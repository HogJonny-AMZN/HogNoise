//! Forwards the target and host triples to the crate's tests, which build the C and C++ drivers with the `cc`
//! crate: at test run time `TARGET` and `HOST` are unset (the C interface's spec, S7).

fn main() {
    for (from, to) in [
        ("TARGET", "HOG_NOISE_C_TARGET"),
        ("HOST", "HOG_NOISE_C_HOST"),
    ] {
        let value = std::env::var(from).unwrap_or_default();
        println!("cargo:rustc-env={to}={value}");
    }
    println!("cargo:rerun-if-changed=build.rs");
}
