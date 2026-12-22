---
name: review-and-pr
description: Open a pull request the way this repository expects, and assess an automated review on one (fix valid findings, refute wrong ones with evidence, reply on every thread). Use when work is ready to push, when asked to open a pull request, or when a person says a review is waiting.
---

# review-and-pr

**This project's additions** go in `project.md` in this skill's folder, when it has any. When that file is there, read
it before you follow this skill: an extension adds rules and never weakens these. To relax or contradict a rule here,
override this file in `framework.toml` with a reason that names the rule.

Commands for the forge are shown for GitHub (`gh`). On another forge you need the same six operations: list a pull request's
inline comments, list its review bodies and issue-level comments, reply on a thread, resolve a thread, read the checks, and
find the repository's default branch.

**When the forge's command line is there and cannot sign in** (an expired or missing token, a sandbox without one):
say so once and do not ask for a token. `git push` has its own credentials and usually still works. Push the branch,
write the filled description to a file, and give the person the branch's compare page and that file, so they open the
pull request in a browser. What needed the command line was then not done by you: say in the description and in your
reply that the checks and the reviews were not read, and read them from what the person pastes back.

## Before the pull request

1. **The gate.** `make check` (or `uv run python tools/check.py` where there is no make), run **unpiped** and its verdict
   read: a pipe after the command that decides swallows its exit code. If the project has no gate yet, say so in the pull
   request and do not claim a pass.
2. **Docs in the same pull request**, the ones [the definition of done](../../../Docs/standards/definition-of-done.md) lists
   (the board, the plan task ticked with its verification, the spec, the journal, the handoff, the ledger if the process
   failed). Do not keep a second list here.
3. **A pull request that lands a ticket opens first, as a draft.** The ticket's `State: Landed` names the pull request
   (`landed-rows`, which holds landed tickets to it and which the pre-commit hook runs), and the number exists only once it is open: commit the work with
   the ticket still in flight, push, `gh pr create --draft`, then mark the ticket landed with the number, run the review,
   and `gh pr ready` after it. A later commit is staged and committed as step 5 says and pushed; the pull request
   already exists, so its description is brought up to date with `gh pr edit <n> --body-file <file>` rather than
   created again, and its checks are read (step 7) before `gh pr ready`.
4. **The tier.** Run `uv run python tools/review_policy.py tier` after the last commit, and again at the head being
   marked ready: it reads commits only, and says so on standard error when the tree holds work not committed. Could-not-tell is `significant`. Raise it, never lower
   it, for a contract change or anything you judge significant. `ordinary` and `significant` get the `deliberate-review`
   skill on the draft, before the pull request is marked ready, its table in *Review*.
5. **Stage named paths**, not `git add -A`, and read `git status` first: a generated file or an unrelated reformat does not
   belong in the commit. **Commit with a person's identity, never an agent's**: `git commit -s` when `project.json` has `signoff` true, no
   attribution line for an AI. Write the commit message to a file in its own command, not chained to an assertion that could
   abort before writing it, or the commit reads a missing file.
6. **Push, then open the pull request** against the repository's own default branch (read it; do not assume it: `AGENTS.md`
   names it, or `git symbolic-ref refs/remotes/origin/HEAD`, or `gh repo view --json defaultBranchRef`). Give the body from
   `.github/pull_request_template.md` filled in, not typed over it: `gh pr create --base <default> --title "..."
   --body-file <file>`. Every two-way-door decision goes in *Decisions* (at most eight), what was verified, what is still open;
   an open gate is stated, never implied. **The description carries the record:** the pull request changes the ticket its
   Board line names, its State or its progress (a criterion ticked, a log line); each question a person must answer is under *Open questions* as
   `Q1 (@login): ...`, answered `A1 (@login): ...` before the merge; `Review round:` says which round it is in, and
   `Person time (minutes)` each person's minutes. Read it as CI's `commits` job will, before opening:
   `uv run python tools/check_commit_msg.py --range <default>..HEAD --pr-body <file>`. **The checklist at its end stays in the description**, never deleted: tick a
   box only after checking it against the head commit, and read the boxes again after every push that changes the
   head. A box that cannot be true in this repository stays unticked, with the reason on its line, such as
   `(not run: no CI for this repository)`. **An issue the pull request fixes is named with `Closes #N`**, one line per
   issue, so the merge closes it; "answers #N" leaves it open after the fix lands. **Every pull request, issue and file
   the description mentions is a link that opens**: a pull request or an issue by its address, a file by its address on
   this branch (on GitHub, `https://<host>/<owner>/<repo>/blob/<branch>/<path>`), the Board line included. A relative
   link in a description opens nothing, since it is not resolved against the repository's files. A pull request or
   an issue linked once may be bare after it, and so may the pull request's own number; `Closes #N` stays bare.
   **Every number and every "cannot" in
   the body comes from a command run on the commit it names**, pasted, not recalled; read them again after each fix
   commit (the framework ledger's entry 46, *A fact in a pull request description written from memory*).
7. **Read CI** on the pull request after pushing (`gh pr checks <n> --watch`): a claim of green comes after the run.
   If the watch exits non-zero, read the checks once more without `--watch` before calling it a failure: the forge
   erroring mid-watch exits the same way as a failed check.

## Review rounds

**Review rounds.** A round is one review of the pull request, the deliberate one or a second reviewer's (the automated
one, asked for or not, or another model), and the fixes it asks for; the description's `Review round:` line says which round it is in, counted from 1. A round fails
when its review asks for a change: `Review result: FAIL` from the deliberate review, or a valid finding from a
second reviewer. After the third round that fails, the work goes to a person on the roster, by name, with a summary of what
was tried (each round's findings, the fixes, and what still fails), never a fourth round by the same author: the pull
request stays a draft until that person says how it goes on. This closes the gap
[#376](https://github.com/HogJonny-AMZN/ai-first-template/issues/376) names, a review loop nothing ends.

## A second reviewer, and remedied

For `significant`, once the deliberate review's fixes are pushed and CI is green, a second AI reviewer is encouraged:
run `uv run python tools/review_policy.py request <n>` (`waiting` means run it again when CI is done, `failed` means fix
CI first, `already` and `refused` mean nothing more is asked), or brief another model, a local one included, as the
deliberate review is briefed, and put its findings in *Review* under its name. Nothing waits for the second reviewer.
`request` writes to the forge, as opening a pull request does, and runs where the session may do that; nothing is asked
for again after a push.

For every tier, every review that comes before the merge, asked for or not, is assessed as the next section says, and
*Review* updated. Before merging, or asking a person to merge, run `uv run python tools/review_policy.py remedied <n>` and answer each
line it prints. Beside *Review* and the threads, it reads the checklist against the template at the head (every box
there, each ticked or with its reason in parentheses), that *Verified* names the head when the `make check` box is
ticked, that *Decisions* has at most eight rows when its box is ticked, and that the tier *Review* names is not below
the tier worked out at the head. It reads ticks, not whether they are true.

## Assessing an automated review

**Look for the review without being asked.** After a push, and after marking a pull request ready, read the automated
review's threads and its body; reply on every thread and resolve each one whose finding is fixed or mitigated, without waiting to be told that a
review has landed.

```bash
gh api --paginate repos/<owner>/<repo>/pulls/<n>/comments --jq '.[] | "\(.id) \(.path):\(.line)\n\(.body)\n"'
gh api repos/<owner>/<repo>/pulls/<n>/reviews --jq '.[].body'      # review bodies: some findings are only there
gh api repos/<owner>/<repo>/issues/<n>/comments --jq '.[].body'    # issue-level comments
gh pr checks <n> --watch
```

A watch that exits non-zero is read once more without `--watch` before it is called a failure (*Read CI*, above).

Read the review body for a "suppressed comments" section, if the reviewer has one, and assess those with the threads.

For each finding: decide valid or not **from the code, not from the comment's confidence**. Automated reviewers are right
about most things and wrong about some; the one that is wrong is wrong with the same confidence. Then:

- **Valid:** fix it, and test the fix.
- **Wrong:** refute it with evidence (a test, a spec line, a measured number), never with an assertion. A refuted
  finding's thread stays open, with its reply, for the person who merges: the refutation is theirs to accept.
- **Valid but out of scope:** open a tracker issue before the pull request merges and put its number in the reply; never
  write "follow-up" with no number. When opening it waits on a person's go, the reply does not wait: give the
  assessment and the evidence, say what waits on whom and where the pull request records it, and leave the thread open, with its reply, for the
  person who merges.
  Add the issue's number in a further reply once it exists.

Reply on the thread, then resolve it once its finding is fixed or mitigated and the fix pushed and verified on the branch:

```bash
gh api -X POST repos/<owner>/<repo>/pulls/<n>/comments/<id>/replies -f body="..."
gh api graphql -f query='mutation{resolveReviewThread(input:{threadId:"<thread id>"}){thread{isResolved}}}'
```

A reply states what was done, or why not, and names the commit only after the commit exists. A reply links what it
mentions the same way as the description does (*Before the pull request*, step 6). A claim in a reply is made after
the evidence exists. **Every thread gets a reply before the merge**, a wrong finding as much as a valid one: list the
threads again after the last push (`gh api graphql` with `reviewThreads { isResolved }`) and answer any left open. An
unanswered thread is a finding nobody decided. **A thread whose finding is fixed or mitigated, with the fix pushed, is resolved; one that
declines or defers stays open**, its reply saying why, for the person who merges. Update the pull request body (the test count, the *Review* section, any decision you added), and wait for
CI on the fix commit. A CI failure the reviewer did not mention is still yours.

Before merging, or asking a person to merge, a pull request that others are stacked on, retarget the stack to the default
branch (`gh pr edit <n> --base <default>`): deleting the branch closes a pull request based on it, and a closed pull request
cannot be reopened or retargeted.

Do not touch a pull request, branch or review you did not create in this session without asking whose it is.

A person on the roster merges and deletes the branch (their own work included), and may merge anything; an agent never
merges unless the repository's merge policy names it, under its condition (`framework_config.py merge-policy` prints it).
