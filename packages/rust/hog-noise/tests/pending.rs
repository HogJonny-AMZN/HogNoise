//! The pending list: the capabilities this crate has not ported yet, refused at `Sampler::new` (or, for an output,
//! by having no entry point) and allowed to be. `tests/vectors.rs` fails on an entry no case is refused for, so the list
//! can only shrink; increment 3 empties it (the Rust spec's R3).

/// Each entry is `noise:<NAME>`, `fractal:<NAME>`, `warp`, `perturb` or `output:<name>`.
pub const PENDING: &[&str] = &[
    "noise:OPEN_SIMPLEX2",
    "noise:OPEN_SIMPLEX2S",
    "noise:CELLULAR",
    "noise:PERLIN",
    "noise:VALUE_CUBIC",
    "noise:VALUE",
    "noise:WHITE_NOISE",
    "noise:SIMPLEX_CLASSIC",
    "fractal:FBM",
    "fractal:RIDGED",
    "fractal:PING_PONG",
    "fractal:DOMAIN_WARP_PROGRESSIVE",
    "fractal:DOMAIN_WARP_INDEPENDENT",
    "fractal:BILLOW",
    "fractal:RIGID_MULTI",
    "fractal:SLOPE_DAMPED",
    "warp",
    "perturb",
    "output:warp",
    "output:gradient",
];

#[test]
fn every_pending_entry_is_well_formed_and_named_once() {
    let mut seen = std::collections::BTreeSet::new();
    for entry in PENDING {
        let ok = ["noise:", "fractal:", "output:"]
            .iter()
            .any(|p| entry.starts_with(p) && entry.len() > p.len())
            || *entry == "warp"
            || *entry == "perturb";
        assert!(
            ok,
            "{entry}: not noise:<NAME>, fractal:<NAME>, warp, perturb or output:<name>"
        );
        assert!(seen.insert(entry), "{entry}: listed twice");
    }
}
