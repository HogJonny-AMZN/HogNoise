# The warm-start test counted one cache miss in CI

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed
**Cost:** 0.5 d (name the missing dispatcher in the failure, then find why one kernel recompiled: a shared or stale cache)
**Verdict:** Good, cheap: a flake that blocks a merge until a re-run
**Raised:** [issue #103](https://github.com/HogJonny-AMZN/HogNoise/issues/103), from [PR #102](https://github.com/HogJonny-AMZN/HogNoise/pull/102)'s CI

`test_warm_start_loads_every_kernel_from_the_cache` failed once on 2026-12-13, on the "3.11 + numpy 1.26" leg of
[PR #102](https://github.com/HogJonny-AMZN/HogNoise/pull/102)'s CI at `168837e`
([run 49089238549](https://github.com/HogJonny-AMZN/HogNoise/actions/runs/49089238549)): "the second process compiled:
1 cache misses, 10 hits (2.12 s)". That commit changed no Python, the same leg had passed at the previous head, and a
re-run of the failed job passed.

It is a new form, neither the 2026-11-21 crash nor the time bound that
[the earlier ticket](2026-11-21-warm-start-test-crashes-blind-under-xdist.md) closed by counting numba's cache. The cache
was warm (10 hits), and one kernel recompiled. A cold cache gives 116 misses and 0 hits. The likely causes are a stale
index entry for one source file, or another worker writing the same `NUMBA_CACHE_DIR`. Both are guesses.

The first step is to name the dispatcher and signature that missed, in the failure message. After that, isolate the
cache per test, or explain the race and keep the exact assertion. Allowing one miss without a cause would hide the real
regression this test exists for: a kernel that stops caching.
