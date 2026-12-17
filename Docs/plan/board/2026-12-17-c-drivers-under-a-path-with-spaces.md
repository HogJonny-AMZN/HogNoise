# The C drivers under a path with spaces

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed; the limit is written down in `testing-project.md`, *The Rust crate*
**Cost:** 0.5 d: a quoted or length-prefixed path word in the case list, read by the C and C++ drivers, and a test that runs them under a folder with a space
**Verdict:** Fair: a clone under a path with a space fails `make check`'s Rust stage loudly, naming the path; nobody has hit it, and cloning elsewhere avoids it
**Raised:** [the session journal, 2026-12-17](../../journal/2026-12/2026-12-17-HogJonny-AMZN-0055.md): the builder's report on [PR #119](https://github.com/HogJonny-AMZN/HogNoise/pull/119), *Not covered*

`hog-noise-c`'s drivers test writes a case list whose words are separated by spaces (the C interface's spec, S8), and
refuses any path holding whitespace before it runs a driver (`tests/common/mod.rs`). So the test fails where the clone
or its `target/` sits under a folder with a space in its name, as `C:/Users/<name with a space>/` can on Windows.
The fix is a path word the drivers can read with spaces in it, in both drivers and their shared reader, with a test
that runs the hog set from such a folder.

## Activity log

- 2026-12-17 02:40 | @HogJonny-AMZN | Draft | Boarded from the builder's *Not covered* on PR #119; the limit written into `testing-project.md`.
