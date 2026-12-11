# review-and-pr: this project's additions

## Which AI review a pull request gets, and what happens when Copilot does not review

The owner's choice (2026-12-11): **AI reviews are expensive** (Copilot cost about $2 to $3.60 a review in December),
so a pull request gets one only where it earns it. Until the template's review policy lands
([ai-first-template #491](https://github.com/HogJonny-AMZN/ai-first-template/issues/491)), this is the rule here:

| Pull request | AI review |
| --- | --- |
| Records-only, a template update, docs, a status fix | **None.** Do not ask for one and run no fallback. If Copilot reviews anyway, assess it as the skill says. |
| Code | **Copilot first**, then its answer decides the path (below). |

For a code pull request:

1. **Once CI has finished, read Copilot's review**, the reviews from `copilot-pull-request-reviewer[bot]`:

   ```bash
   gh api repos/<owner>/<repo>/pulls/<n>/reviews --jq '.[] | select(.user.login == "copilot-pull-request-reviewer[bot]") | .body'
   ```

   - **It reviewed:** assess it as *Assessing an automated review* says.
   - **It refused:** its body says it was "unable to review this pull request", for whatever reason. On
     [PR #90](https://github.com/HogJonny-AMZN/HogNoise/pull/90) the reason was "insufficient remaining quota".
     Take the fallback.
   - **Nothing from it 30 minutes after the pull request opened:** take the fallback.
2. **The fallback is the `deliberate-review` skill**, run by a fresh reviewer with no part in writing the change. It is
   given the diff and the changed files and may run code, but never the author's reasoning, and it changes nothing. Its
   scope is what the pull request changes by hand. Anything found in a managed file goes upstream as an issue.
3. **Its findings are handled as Copilot's are**: fixed with a test, refuted with evidence, or filed with a number. Its
   table and each finding's outcome go in the pull request's *Review* section, since there is no thread to reply on.

**The *Review* section names the path that ran**:
- "none (records-only)";
- "Copilot: reviewed";
- "Copilot: refused (quota); fresh-eyes review instead";
- "Copilot: no review in 30 minutes; fresh-eyes review instead".

This adds to the skill and weakens nothing in it. A deliberate review the definition of done asks for on a significant
increment still runs, whichever path the automated review took.
