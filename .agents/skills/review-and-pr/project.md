# review-and-pr: this project's additions

## Which AI review a pull request gets

The owner's choice (2026-12-11): **AI reviews are expensive** (Copilot cost about $2 to $3.60 a review in December),
so a pull request gets one only where it earns it. This repository's own rule for that held until the template's review
policy landed ([ai-first-template #491](https://github.com/HogJonny-AMZN/ai-first-template/issues/491)), which came
with template 0.15.4. **The template's rule now holds, with nothing added here**: the review tier from
`uv run python tools/review_policy.py tier`, the review each tier asks for, and *posted and remedied*, all in
[the definition of done](../../../Docs/standards/definition-of-done.md), *Which review runs*.

What the old rule's paths become:

- **A records-only, template-update or docs pull request** is tier `none`: no AI review, as before.
- **Code** is tier `ordinary` or `significant`, and gets the deliberate review first, not Copilot. Copilot is asked for
  only on a `significant` one, once, with `tools/review_policy.py request <number>` after CI is green; a refusal, such
  as no quota, is that command's `refused: <reason>`, and nothing waits on it.
