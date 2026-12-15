# The Rust crate's sample_grid can panic at an extreme start or shape

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed
**Cost:** 0.5 d (find what Python's `sample_grid` does at the extremes, match it, and test at `i64::MAX` in debug)
**Verdict:** Good: rust.md holds that extreme input never panics, and this is the one place in the crate where it can
**Raised:** [PR #104](https://github.com/HogJonny-AMZN/HogNoise/pull/104)'s deliberate review, finding 8; [issue #106](https://github.com/HogJonny-AMZN/HogNoise/issues/106)
**Waits on:** [the PyO3 rung](2026-12-11-rust-port-pyo3-rung.md)

`Sampler::sample_grid` (`packages/rust/hog-noise/src/sampler.rs`) can panic for inputs the API accepts:

- `start[a] + i as i64` overflows when `start[a]` is near `i64::MAX`: a panic in debug, a silent wrap in release;
- the capacity `shape[0] * shape[1] * shape[2]` overflows `usize` for a large shape: a panic in debug, a wrap in
  release;
- `Vec::with_capacity` of that product panics with "capacity overflow" in release too, whenever its bytes pass
  `isize::MAX`, wrapped or not.

The function has no `# Panics` section, and `missing_panics_doc` does not see arithmetic overflow, so the lints do
not catch it. The crate's other entry points are probed at ±inf, NaN and ±1e30 (`tests/sampler.rs`), but
`sample_grid` takes integers and was never probed at their limits.

Iceboxed rather than *Next*: nothing calls the crate until the PyO3 rung. The fix is to decide what Python's
`sample_grid` does at those extremes and port that. rust.md asks for arithmetic that cannot overflow on an input
the API accepts (`checked_*`, `wrapping_*` or `saturating_*`). The shape may need a refusal rather than a
`checked_mul`.
