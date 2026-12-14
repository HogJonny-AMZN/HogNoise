//! The pending list: the capabilities this crate has not ported yet, allowed to be refused. Increment 3 ported the last
//! of the hog set, so it is empty (the Rust spec's R3). `tests/vectors.rs` fails on an entry no case is refused for, so
//! the list can only shrink, and on a case refused for a capability it does not list: a feature `scalar.py` gains
//! later comes in with its port, or with an entry here and an output the crate has no entry point for.

/// Each entry is `output:<name>`. Only an output can be pending: `Sampler::new` refusing a case fails it whatever this
/// list says, so a noise, a fractal, a warp or a perturb comes in with its port.
pub const PENDING: &[&str] = &[];

#[test]
fn every_pending_entry_is_well_formed_and_named_once() {
    let mut seen = std::collections::BTreeSet::new();
    for entry in PENDING {
        let ok = entry.len() > "output:".len() && entry.starts_with("output:");
        assert!(ok, "{entry}: not output:<name>");
        assert!(seen.insert(entry), "{entry}: listed twice");
    }
}
