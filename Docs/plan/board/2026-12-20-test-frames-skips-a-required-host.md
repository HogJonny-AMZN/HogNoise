# test_frames' fixtures fail, not skip, a host HOG_NOISE_REQUIRE_HOST names

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed; CI cannot go green on these skips alone
**Cost:** 0.5 d: `test_metal.py`'s `_unavailable` moves to a shared `conftest.py` helper in `tests/hosts`, and `test_frames.py`'s two fixtures use it, with its test
**Verdict:** Icebox: CI is safe, since `test_hosts.py` fails the same missing host under `HOG_NOISE_REQUIRE_HOST`; the gap is local runs and the frames-only coverage
**Raised:** [PR #129](https://github.com/HogJonny-AMZN/HogNoise/pull/129), the coordinator's review; boarded by the coordinator session

`test_frames.py`'s `opened` and `fresh` fixtures skip on `HostUnavailable` even when `HOG_NOISE_REQUIRE_HOST` names
the host: the project ledger's P-37 gap, for every host. [PR #129](https://github.com/HogJonny-AMZN/HogNoise/pull/129)
closed it for `test_metal.py` alone, with a helper that reads the variable when it is called, and a test that catches
`BaseException` so that a skip escaping `pytest.raises` is seen as the wrong outcome.

## Activity log

- 2026-12-20 02:37 | @HogJonny-AMZN | Draft | Boarded from PR #129's coordinator review, at the coordinator's call, as the tracker before the merge.
