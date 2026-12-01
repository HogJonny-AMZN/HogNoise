# The warm-start test crashed once under parallel tests, and hid why

**Section:** now
**Owner:** @HogJonny-AMZN
**State:** Landed 2026-12-01 in [PR #80](https://github.com/HogJonny-AMZN/HogNoise/pull/80) (`5ffa868`, 23:45 UTC): the time bound replaced by numba's cache counts, on the owner's "Go with your best recommendations" (2026-12-01). Before it, the first step landed 2026-11-23 in [PR #45](https://github.com/HogJonny-AMZN/HogNoise/pull/45), on the owner's "take them" (2026-11-23): the first step, the child's stdout and stderr kept in the failure (`_run_child`), its instrument proven by a mutant that drops the stderr and fails; the cause is looked for only if it fails again
**Cost:** 0.5 d (keep the child's stderr in the failure, then find the cause: likely two workers writing numba's cache at once)
**Verdict:** Good, cheap: taken by the owner's "take them" (2026-11-23)
**Raised:** [the session journal, 2026-11-21](../../journal/2026-11/2026-11-21-HogJonny-AMZN-0543.md)

`packages/python/hog-noise/tests/test_kernels.py::test_warm_start_from_cache_is_fast` failed once in `make check` on
2026-11-21 (Windows, `-n auto`, 3,100 passed beside it). The first subprocess, the one that primes numba's cache, exited
1. The test runs it with `check=True` and `capture_output=True`, so the failure shows the command and not its stderr.
Run alone, it passed in 1.5 s. The first step is to keep the child's output in the assertion message. The likely cause
is another worker compiling into the same numba cache at the same moment; that is a guess, not a measurement. Not built
now because the session was on the GPU records.

**It failed again, 2026-11-30, the other way: its time bound.** In `make check` on a branch from `5d5fdd2` (a fresh
worktree, docs and a spike only, so no kernel changed), the second child, the one loading from the cache, took 9.09 s
against the test's `elapsed < 5.0`; 3,688 passed beside it, and the suite took 238 s where it had taken 90 s the day
before on another worktree, so the machine was loaded. Run alone, twice, it passed: 68.8 s with the cache cold, then
14.5 s. The child did not crash, so the first step's stderr had nothing to show. This is the class of LargeWorlds' P-4:
a time bound that fails at one load is load-sensitive at all of them. Not fixed here; the fix is the owner's call
(the bound measured under `-n auto`, the test run serially, or the assertion turned into a logged measurement).

**Again the same day, in [PR #78](https://github.com/HogJonny-AMZN/HogNoise/pull/78)'s build:** 7.37 s against 5 s, in
a full `pytest` with every extra installed (4,197 passed beside it), straight after `uv sync --all-extras`; the
CPU-only gate before it had passed. Alone, twice: 2.8 s and 2.1 s. Two failures in one day, both under load and
neither in a kernel the test times.

**The fix, 2026-12-01, on the owner's "Go with your best recommendations".** None of the three options above as they
stood: the test, renamed `test_warm_start_loads_every_kernel_from_the_cache`, asks numba and not the clock. The second
process counts the cache hits and misses over `hog_noise`'s compiled dispatchers and must have no miss and at least one
hit; its time is logged, not asserted. The counts are what "loads from the cache, does not compile" means, and load
cannot move them. A new test, `test_the_cache_counts_tell_a_compile_from_a_load`, proves they give both answers on a
one-line cached kernel in a cache folder of its own: the first process counts 0 hits and 1 miss, the second 1 and 0.
Mutated so its second process read an empty `NUMBA_CACHE_DIR`, the warm-start test failed with 116 misses and 0 hits
(21.66 s); the file was restored from a copy. The 2026-11-21 crash is not addressed beyond the first step: if two
workers writing the cache at once was its cause, the child's stderr will say so next time.
