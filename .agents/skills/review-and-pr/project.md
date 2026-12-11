# review-and-pr: this project's additions

## When the automated review does not come: the fresh-eyes review

The owner's choice (2026-12-11): **Copilot is always tried first, and its answer decides the path.** Copilot's review
credits ran out for December. Rather than switch the review off and on by hand, a pull request takes whichever path the
forge's answer shows, and the fallback ends without anyone touching it when the credits return.

1. **Open the pull request as the skill says.** Copilot is requested on its own.
2. **Once CI has finished, read Copilot's review**, the reviews from `copilot-pull-request-reviewer[bot]`:

   ```bash
   gh api repos/<owner>/<repo>/pulls/<n>/reviews --jq '.[] | select(.user.login == "copilot-pull-request-reviewer[bot]") | .body'
   ```

   - **It reviewed:** assess it as *Assessing an automated review* says.
   - **It refused:** its body says it was "unable to review this pull request", for whatever reason. On
     [PR #90](https://github.com/HogJonny-AMZN/HogNoise/pull/90) the reason was "insufficient remaining quota".
     Take the fallback.
   - **Nothing from it 30 minutes after the pull request opened:** take the fallback.
3. **The fallback is the `deliberate-review` skill**, run by a fresh reviewer with no part in writing the change
   (a subagent on Claude Opus will do). It is given the diff and the changed files in full and may run code, but never
   the author's reasoning, and it changes nothing. Its scope is what Copilot's would be: what the pull request changes
   by hand. A managed file the update renders is the template's, and anything found in one goes upstream as an issue.
4. **Its findings are handled as Copilot's are**: fixed with a test, refuted with evidence, or filed with a number.
   Its score table and each finding's outcome go in the pull request's *Review* section, since there is no thread to
   reply on.
5. **The *Review* section names the path that ran**: "Copilot: reviewed", or "Copilot: refused (quota); fresh-eyes review
   instead", or "Copilot: no review in 30 minutes; fresh-eyes review instead".

This adds to the skill and weakens nothing in it: a deliberate review the definition of done asks for on a significant
increment still runs, whichever path the automated review took.
