# The Rust crate as a rung in Python, through PyO3

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed; the Rust port it waited on lands in [PR #108](https://github.com/HogJonny-AMZN/HogNoise/pull/108), so it is the owner's to decide again
**Cost:** 2 to 3 d (after the Rust port lands; most of it in building and testing wheels per platform)
**Verdict:** Good, if numba is not fast enough somewhere or a numba-free fast path is wanted. Adds a compiled extension against "numpy is the only dependency", so as an extra only
**Raised:** [the session journal, 2026-12-11](../../journal/2026-12/2026-12-11-HogJonny-AMZN-0519.md): option B of the Rust port, the owner: *"B and C follow-ups."*

A binding crate in the Rust workspace, built with maturin, offered to Python as a rung on the ladder behind an extra
(`[rust]`, say), checked by `hog_noise.conformance.check` like every rung. Its priority on the ladder against numba is
a question for its design: it may be override-only at first, like `wgpu`.
