---
name: implement-issue
description: Implement a GitHub issue end to end on its own branch - read the acceptance criteria, write tests first, build, validate, commit by convention, push and open a draft PR that closes the issue. Use when the user says "implement issue #N", "work on #N", "fix #N", or as step 3 of /ship.
---

# Implement issue

## 1. Read and check the issue

```bash
gh issue view <n> --json number,title,body,labels,state,comments
```

Stop and say why, without writing code, if:
- the issue is closed, or labelled `status:needs-human`;
- it has no acceptance criteria → run `/grill-me` on it first;
- it says `Blocked by #<m>` and #m is still open.

Read the comments: later decisions there override the body.

## 2. Branch

```bash
git fetch origin main
BRANCH=$(python3 scripts/gh_flow.py branch-name --issue <n> --title "<title>" --type <feat|fix|…>)
git switch -c "$BRANCH" origin/main      # or `git switch "$BRANCH"` if it already exists
gh issue edit <n> --add-label status:in-progress --remove-label status:ready
```

If a branch or an open PR for the issue already exists
(`gh pr list --search "<n> in:body" --state open`), continue on it instead of
starting over. To work in parallel with your main checkout, use
`git worktree add .worktrees/<branch> -b <branch> origin/main`.

Enable the commit hook once per clone: `git config core.hooksPath .githooks`.

## 3. Plan

Map every acceptance criterion to (a) the code that will satisfy it and
(b) the test or check that proves it. Write the map down; it goes in the PR
body. Read the files you will change and match their conventions (see the
"Repo conventions" block in `.claude/skills/factory/SKILL.md`).

## 4. Tests first, then code

For each criterion:
1. Write the test that proves it, and run it to see it **fail** for the right
   reason. Tests live in `tests/` (pytest); a criterion that only a browser
   can show gets a check in `scripts/smoke_test.py` or a precise manual step.
2. Write the smallest change that makes it pass.
3. Commit with `/commit` — one logical change per commit, `Refs #<n>`.

Never weaken or delete an existing test to make yours pass. If an existing
test is wrong, say so in the PR and fix it in its own commit.

## 5. Validate

Run everything the CI runs, and fix what fails before going on:

```bash
python3 -m pytest tests -q
python3 scripts/validate_site.py demo-site
python3 scripts/smoke_test.py --serve demo-site
python3 scripts/gh_flow.py lint-range origin/main..HEAD
```

## 6. Push and open a draft PR

```bash
git push -u origin "$BRANCH"
gh pr create --draft --base main --head "$BRANCH" \
  --title "<type>(<scope>): <subject>" --body-file .ship/<slug>/pr.md
```

- **Title** is a Conventional Commit header (it becomes the squash commit);
  check it: `python3 scripts/gh_flow.py lint-title "<title>"`.
- **Body** follows `.github/pull_request_template.md`: summary, `Closes #<n>`,
  the criterion → test map, how it was validated, risk.
- Copy the issue's `risk:escalation` label to the PR if it has one.

## 7. Hand over

Report the branch and the draft PR link. Under `/ship`, continue with
`/pr-review <pr>`.

## Rules

- Scope is the issue. Anything else you notice becomes a new issue
  (`/create-issue`), not part of this branch.
- No new dependencies, deploy-config changes, or data migrations unless the
  issue says so explicitly; these are on the escalation list.
- Never commit secrets, `.env` files, or generated build output.
