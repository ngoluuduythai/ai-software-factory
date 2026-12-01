---
name: pr-review
description: Review a GitHub pull request four ways in parallel (security, code, UX, UI) plus an acceptance-criteria check, post the review on the PR, and drive the fix loop until it passes or escalates. Use when the user says "review PR #N", "/pr-review", or as step 4 of /ship.
---

# PR review

## 1. Gather the context

```bash
gh pr view <pr> --json number,title,body,headRefName,baseRefName,labels,isDraft,files
gh pr diff <pr>
gh issue view <issue> --json title,body,comments     # the issue from "Closes #<n>"
```

Check out the PR branch (`gh pr checkout <pr>`) so reviewers can run things.
Lint the title: `python3 scripts/gh_flow.py lint-title "<title>"`.

## 2. Review four ways, in parallel

Spawn the four reviewer agents from `.claude/agents/` **in one message**, so
they run in parallel: `review-security`, `review-code`, `review-ux`,
`review-ui`. Give each the same task, adapted from the factory:

> Review pull request #<pr> (`<title>`) in this checkout, branch `<head>`.
> The diff is `git diff origin/<base>...HEAD`. The issue's acceptance
> criteria are: <paste>. Do not edit code. Write your review to
> `.ship/pr-<pr>/round-<r>/review-<name>.md` with Findings (each: blocking or
> advisory, `file:line`, what to change), Checks performed, and exactly one
> final line `VERDICT: PASS` or `VERDICT: CHANGES_REQUIRED`.

A reviewer whose area the PR does not touch (e.g. UI for a CI change) passes
with a note. If an agent is unavailable, do that review yourself with its
agent file as the checklist.

## 3. Check the acceptance criteria yourself

For every criterion in the issue: point to the test or the code that
satisfies it, and run that test. A criterion with no evidence is a blocking
finding.

## 4. Decide and post

- Verdict per reviewer: the **last** `VERDICT:` line of its file; a missing
  line counts as `CHANGES_REQUIRED`.
- The PR passes only if all four pass and every criterion has evidence.

Post one review with everything, newest round first:

```bash
gh pr review <pr> --comment --body-file .ship/pr-<pr>/round-<r>/summary.md
```

Use `--request-changes` when there are blocking findings and the PR is not
yours. GitHub does not let an author approve their own PR, so for your own
PRs use `--comment` and state the verdict in the first line. Put precise
line comments on the diff when they help:
`gh api repos/{owner}/{repo}/pulls/<pr>/comments -f body=… -f path=… -F line=… -f side=RIGHT -f commit_id=<head sha>`.

Summary format:

```markdown
**Review round <r>: PASS | CHANGES REQUIRED**

| Reviewer | Verdict | Blocking findings |
|---|---|---|
| security | PASS | – |
| code | CHANGES_REQUIRED | 1 |
| ux | PASS | – |
| ui | PASS | – |

### Blocking
- `demo-site/app.js:42` (code): … → change …

### Advisory
- …

### Acceptance criteria
- [x] <criterion> — `tests/test_x.py::test_y`
- [ ] <criterion> — no evidence
```

## 5. Fix loop

On blocking findings: fix them on the same branch (the `/implement-issue`
rules apply), commit each fix with `/commit` (`fix(<scope>): …`, `Refs #<n>`),
push, and review again as round r+1 — all four reviewers, since a fix can
break something else.

**At most 2 rework rounds** (3 review rounds in total, like the factory's
`maxResumes`). If round 3 still has blocking findings: label the PR and
issue `status:needs-human`, post the open findings, and stop.

## 6. On pass

```bash
gh pr ready <pr>
gh pr edit <pr> --add-label status:in-review
gh issue edit <issue> --add-label status:in-review --remove-label status:in-progress
```

If the diff touches the escalation list in `factory/config.json`, also add
`risk:escalation` to the PR: it will need a human "yes" before `/deploy`
merges it. Under `/ship`, continue with `/test`.
