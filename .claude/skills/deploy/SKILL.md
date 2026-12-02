---
name: deploy
description: Take merged code to production through the github-pages GitHub Actions environment - watch the Deploy run, hand the approval to a human reviewer, smoke-test the live site, confirm the release, close the loop on the ticket, and roll back from the environment's deployment history when production breaks. Use after /shipping, or when the user says "deploy", "is it live", "roll back".
---

# Deploy

Production is a **GitHub Actions environment**. In this repo it is
`github-pages`, deployed by `.github/workflows/deploy.yml`. Another repo names
its own environment and workflow under "Production" in `docs/agents/ship.md`;
if it has none, there is nothing to deploy: stop after `/shipping` and say so.
Every deploy is a deployment in that environment, and (in this repo)
`scripts/setup-github.sh` configures it so that:

- only `main` may deploy to it (deployment branch policy);
- every deploy **waits for a required reviewer** to approve it;
- its history (`gh api repos/{owner}/{repo}/deployments?environment=github-pages`)
  says exactly which commit is live, which is what rollback uses.

You never approve a deployment. The environment gate is the human's; that is
the point of it.

## 1. Find the run

```bash
gh run list --workflow deploy.yml --branch main --limit 3 \
  --json databaseId,headSha,status,conclusion,createdAt
```

Pick the run for the merge commit (`headSha`). A merge that did not touch
`demo-site/` does not deploy; skip to step 5.

## 2. Hand over the approval

When the run shows `waiting`, tell the user exactly this and wait:

> Production deploy of `<short sha>` (`<PR title>`) is waiting for your
> approval: `<run url>` → **Review deployments** → `github-pages` → Approve.

Then watch it: `gh run watch <run-id> --exit-status`. If the reviewer
rejects it, report that and stop: nothing is live, nothing to roll back.

## 3. Verify production

The workflow's `smoke` job already tested the live URL. Check it yourself too:

```bash
URL=$(gh api repos/{owner}/{repo}/pages -q .html_url)
python3 scripts/smoke_test.py "$URL" --retries 6 --delay 10 [--expect-404-page]
```

Then open the changed page at the live URL in a browser and check the
acceptance criteria that are visible there.

## 4. The deployment record

```bash
gh api "repos/{owner}/{repo}/deployments?environment=github-pages&per_page=1" \
  -q '.[0] | {sha, created_at, id}'
```

The newest deployment's `sha` must be the merge commit.

## 5. Release

`.github/workflows/release.yml` tags a semver release from the Conventional
Commits since the last `v*` tag on every push to `main`:

```bash
gh release view --json tagName,url,publishedAt
```

Only `feat`, `fix`, `perf`, `revert` and breaking changes make a release; a
docs- or chore-only merge makes none.

## 6. Close the loop

The ticket closed itself through `Closes #<n>`; check it did, remove
`in-progress`, and comment where it is live:

```bash
gh issue edit <n> --remove-label in-progress
gh issue comment <n> --body "Live at <url> in <version> (deployment of <short sha>)."
```

## Rollback — when the live check fails

1. **Restore production first.** Find the last deployment before the bad one
   whose run succeeded, and redeploy its commit (the run itself runs on
   `main`, so the branch policy allows it; it still waits for approval):
   ```bash
   gh api "repos/{owner}/{repo}/deployments?environment=github-pages&per_page=10" -q '.[] | {id, sha, created_at}'
   gh workflow run deploy.yml -f ref=<good sha>
   ```
   Ask the reviewer to approve it, watch it, smoke-test the live site.
2. **Then fix `main`.** Open a revert PR for the squash commit (`git revert
   <sha>` on a `revert/<pr>` branch, title `revert: <original subject>`) and
   take it through `/opening-a-pr`, `/babysit` and `/shipping`.
3. Reopen the ticket, label it `ready-for-human`, and report what broke,
   which deployment you rolled back to, and the revert PR.

Never force-push `main`, never delete tags, releases or deployments to
"undo", and never edit the environment's protection rules to get a deploy
through.
