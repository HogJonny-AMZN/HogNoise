# The gate says when the wgpu tests skipped

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed
**Cost:** ¼ d: a line in `tools/check.py`'s tests stage counting skips whose reason names `wgpu`, a test for it, and the testing standard's note
**Verdict:** Fair: it mechanises [P-41](../../standards/failure-modes-project.md), and the local gate's verdict should say which rungs ran; but CI's GPU legs already fail on a missing `wgpu`, so nothing can merge unseen without it
**Raised:** [C# increment 2's full gate](../../journal/2026-12/2026-12-22-HogJonny-AMZN-0420.md#increment-2-in-build-and-what-its-close-out-taught), whose pass count fell 32 against the 0.18.0 gate's with no test lost, 2026-12-22

A gate run in a worktree whose `.venv` never had the root `gpu` group skips the `wgpu` tests, and its verdict reads
the same as one that ran them. This has the tests stage print, beside its pass count, how many tests skipped
because `wgpu` is not installed, with the command that installs it (`uv run --group gpu`). A warning, not a
failure: a machine with no GPU is a supported place to run the gate.
