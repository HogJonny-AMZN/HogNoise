//! The pending list: the capabilities this crate has not ported yet, allowed to be refused. Increment 3 ported the last
//! of the hog set, so it is empty (the Rust spec's R3). `tests/vectors.rs` fails on an entry no case is refused for, so
//! the list can only shrink, and on a case refused for a capability it does not list: a feature `scalar.py` gains
//! later comes in with its port, or with an entry here and an output the crate has no entry point for.

/// Each entry is `noise:<NAME>`, `fractal:<NAME>`, `warp`, `perturb` or `output:<name>`.
pub const PENDING: &[&str] = &[];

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
