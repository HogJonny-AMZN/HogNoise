# A Rust coding standard: python.md translated for the Rust crate

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** Landed 2026-12-13: [rust.md](../../standards/rust.md) in [PR #101](https://github.com/HogJonny-AMZN/HogNoise/pull/101); its `[lints]` table and `clippy.toml`, with the crate brought to them, in [PR #104](https://github.com/HogJonny-AMZN/HogNoise/pull/104) after increment 2
**Cost:** 0.5 d, the lints' fixes in their own pull request after increment 2
**Verdict:** Good: the crate grows by about 1,500 lines in increment 2, and the standard is cheapest before them
**Raised:** [the session journal, 2026-12-13](../../journal/2026-12/2026-12-13-HogJonny-AMZN-0652.md): the owner, *"can we mimic the python coding standards but translated for other languages (like rust?)"*, then *"yes, write rust.md now and board it, also file upstream"*

`python.md` holds the Python code to one standard; the Rust crate had only the Rust spec's arithmetic rules. This
translates `python.md` section by section: its principles kept, its tool settings swapped for Rust's own defaults.
Doc comments with `# Errors` and `# Panics` stand in for reST fields, typed errors for exceptions, and no logging in a
library crate. Most of it is held by machine: a `[lints]` table and `clippy.toml`, which the gate already runs
through `tests/test_rust_crate.py`. Proposed to the template as a module beside `python-uv`.
