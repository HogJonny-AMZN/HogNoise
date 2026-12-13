//! Every case in `vectors/` (the Rust spec's *The proof*): a hog case bit for bit, an original case by its rule, and a
//! case the crate refuses allowed only for a capability `tests/pending.rs` lists. Prints one line per failure and a
//! count per verdict.

mod common;
#[path = "pending.rs"]
mod pending;

use common::{load, run, summarise, vectors_dir};

#[test]
fn every_case_in_the_vectors_passes_its_rule_or_is_pending() {
    let vectors = load(&vectors_dir()).unwrap_or_else(|e| panic!("vectors/: {e}"));
    let results: Vec<(String, common::Verdict)> = vectors
        .cases
        .iter()
        .map(|case| {
            (
                case.id.clone(),
                run(case, &vectors.point_sets[&case.point_set]),
            )
        })
        .collect();
    let summary = summarise(&results, pending::PENDING);
    for failure in &summary.failures {
        println!("FAIL {failure}");
    }
    println!("vectors: {} cases: {}", results.len(), summary.line());
    assert!(
        summary.failures.is_empty(),
        "{} failures; the first: {}",
        summary.failures.len(),
        summary.failures[0]
    );
}
