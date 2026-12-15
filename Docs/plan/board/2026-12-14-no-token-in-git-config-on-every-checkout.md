# No job token left in git config by any checkout

**Section:** icebox
**Owner:** none
**State:** Draft: Iceboxed
**Cost:** 0.25 d (`persist-credentials: false` on the seven checkouts, then each workflow's run read green)
**Verdict:** Good, cheap: the jobs that run a pull request's code have no reason to hold the token
**Raised:** [PR #112](https://github.com/HogJonny-AMZN/HogNoise/pull/112)'s deliberate review

ai-first-template 0.16.0 put `persist-credentials: false` on both checkouts in `ci.yml`
([ai-first-template #523](https://github.com/HogJonny-AMZN/ai-first-template/issues/523),
[#542](https://github.com/HogJonny-AMZN/ai-first-template/issues/542)). HogNoise's own workflows still keep the job token
in git config: [`tests.yml`](../../../.github/workflows/tests.yml) at one checkout,
[`hosts.yml`](../../../.github/workflows/hosts.yml) and [`shaders.yml`](../../../.github/workflows/shaders.yml) at
three each. None of them pushes, so none needs it.

It could also be done in [the fold of `tests.yml` into `ci.yml`](2026-11-01-fold-tests-yml-into-ci-yml.md), which
removes one of the seven.
