---
name: deploy
description: Merge a reviewed, green PR and deploy it - squash-merge with a Conventional Commit title, watch the GitHub Pages deploy workflow, smoke-test the live site, tag a semver release with generated notes, and roll back if production breaks. Use when the user says "deploy", "merge and deploy", "release", "/deploy", or as the last step of /ship.
---

# Deploy

Merging to `main` deploys to production (GitHub Pages, via
`.github/workflows/deploy.yml`). Treat it as an outward-facing action.

## 1. Preconditions — all must hold

```bash
gh pr view <pr> --json state,isDraft,mergeable,labels,title,body,headRefOid
gh pr checks <pr>
```

- PR is open, not a draft, `mergeable` is `MERGEABLE`.
- Every required check is green.
- The latest `/pr-review` round is PASS and the `/test` report is PASS for
  the current head commit (look at the PR comments; if a commit landed after
  them, run them again).
- No `status:needs-human` label.
- **`risk:escalation`** on the PR: only a human's explicit "yes" in this
  conversation merges it — `--auto` does not cover it.

If anything fails, stop and say which precondition failed.

## 2. Confirm

Show the user: the PR title and link, the review verdicts, the test report,
the CI status, and what will deploy. Wait for "yes", unless the user already
pre-approved the merge (`/ship --auto`, "auto-deploy") in this conversation.

## 3. Merge

```bash
python3 scripts/gh_flow.py lint-title "<title>"
gh pr merge <pr> --squash --delete-branch \
  --subject "<title> (#<pr>)" --body "Closes #<issue>"
```

Squash keeps `main` one Conventional Commit per PR, which the changelog and
the version bump rely on. If GitHub refuses (branch protection, conflicts),
do not force anything: update the branch (`gh pr update-branch <pr>`), wait
for CI, and try again.

## 4. Watch the deploy

```bash
RUN=$(gh run list --workflow deploy.yml --branch main --limit 1 --json databaseId -q '.[0].databaseId')
gh run watch "$RUN" --exit-status
```

The workflow validates the site, publishes `demo-site/` to Pages, then
smoke-tests the live URL itself. If the run only shows up after a few
seconds, list again. A change that does not touch `demo-site/` does not
deploy; skip to step 6.

## 5. Verify production yourself

```bash
URL=$(gh api repos/{owner}/{repo}/pages -q .html_url)
python3 scripts/smoke_test.py "$URL" --retries 6 --delay 10 [--expect-404-page]
```

Then open the changed page at the live URL in a browser and check the
acceptance criteria that are visible there.

## 6. Release

`.github/workflows/release.yml` tags the release on every push to `main`:
it bumps the semver from the Conventional Commits since the last `v*` tag
and writes the notes. Check it:

```bash
gh run watch "$(gh run list --workflow release.yml --branch main --limit 1 --json databaseId -q '.[0].databaseId')" --exit-status
gh release view --json tagName,url
```

Only `feat`, `fix`, `perf`, `revert` and breaking changes make a release; a
docs- or chore-only merge makes none, and that is expected. If the repo has
no release workflow, do the same by hand:

```bash
git fetch origin main --tags
VERSION=$(python3 scripts/gh_flow.py bump --to origin/main)        # exit 3: nothing releasable
python3 scripts/gh_flow.py changelog --to origin/main --version "$VERSION" > .ship/release-notes.md
gh release create "$VERSION" --target main --title "$VERSION" --notes-file .ship/release-notes.md
```

## 7. Close the loop

```bash
gh issue edit <issue> --add-label status:deployed --remove-label status:in-review
gh issue comment <issue> --body "Deployed in <version> (<release url>), live at <url>."
```

The issue closes itself through `Closes #<issue>`; check that it did.

## Rollback — when the live smoke test or a live check fails

1. **Restore production first.** Redeploy the last good release:
   `gh workflow run deploy.yml -f ref=<previous tag>`, watch it, and smoke-test.
2. **Then fix `main`.** Open a revert PR for the squash commit
   (`git revert <sha>` on a `revert/<pr>` branch,
   `revert: <original subject>`), and take it through `/pr-review`, `/test`
   and this skill.
3. Label the issue `status:needs-human`, reopen it, and report what broke,
   what you rolled back to, and the revert PR.

Never force-push `main`, never delete tags or releases to "undo", and never
disable a check to get a deploy through.
