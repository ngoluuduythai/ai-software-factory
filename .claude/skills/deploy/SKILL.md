---
name: deploy
description: Take merged code to production the way this repo deploys (a platform like Vercel or Netlify, or a GitHub Actions deploy workflow) - find the deploy of the merge commit, hand any environment approval to a human, smoke-test the live site, close the loop on the ticket, and roll back when production breaks. Use after /shipping, or when the user says "deploy", "is it live", "roll back".
---

# Deploy

How this repo reaches production is under **Production** in
`docs/agents/ship.md`. Its `Kind` picks the path:

| Kind | Who deploys | What you do |
|---|---|---|
| `none` | nothing | Skip to step 5: close the loop, say nothing deploys. |
| `platform` | Vercel, Netlify, Render, … on every push to the default branch | Find its deploy of the merge commit, then verify. |
| `workflow` | a GitHub Actions workflow (`Workflow:`), maybe gated by an environment (`Environment:`) | Find the run, hand over the approval, then verify. |

If the section is missing, look for a deploy workflow in
`.github/workflows/` or a platform file (`vercel.json`, `netlify.toml`, …),
say what you found, and offer to record it in `docs/agents/ship.md`.

You never approve a deployment. An environment gate is the human's; that is
the point of it.

## 1. Find the deploy of the merge commit

`SHA` is the squash commit `/shipping` read back.

**`platform`**: the platform reports back to GitHub on the commit:

```bash
gh api "repos/{owner}/{repo}/deployments?sha=$SHA" -q '.[] | {id, environment, created_at}'
gh api "repos/{owner}/{repo}/deployments/<id>/statuses" -q '.[0] | {state, environment_url, log_url}'
gh api "repos/{owner}/{repo}/commits/$SHA/status" -q '.statuses[] | {context, state, target_url}'
```

Wait (re-check every 30 seconds, at most 15 minutes) for the production
deployment to reach `success`. `failure` or `error`: read its log URL,
report it, and treat it as a broken deploy (Rollback below). Nothing after
15 minutes: say so and give the user the platform's dashboard as the place
to look.

**`workflow`**:

```bash
gh run list --workflow <workflow> --branch <default branch> --limit 3 \
  --json databaseId,headSha,status,conclusion,url
```

Pick the run whose `headSha` is the merge commit. When it shows `waiting`,
tell the user exactly this and wait:

> Production deploy of `<short sha>` (`<PR title>`) is waiting for your
> approval: `<run url>` → **Review deployments** → `<environment>` → Approve.

Then `gh run watch <run-id> --exit-status`. If the reviewer rejects it,
report that and stop: nothing is live, nothing to roll back.

## 2. Verify production

Use the **Live URL** from `docs/agents/ship.md` (or the `environment_url` of
the deployment):

```bash
for i in 1 2 3 4 5 6; do code=$(curl -fsS -o /dev/null -w '%{http_code}' "$URL") && [ "$code" = 200 ] && break; sleep 10; done; echo "$code"
```

Run the repo's own **Smoke test** if it names one. Then open the changed
page at the live URL in a browser (Playwright, desktop and phone width) and
check the acceptance criteria that are visible there.

## 3. The deployment record

For `workflow` with an environment:

```bash
gh api "repos/{owner}/{repo}/deployments?environment=<environment>&per_page=1" -q '.[0] | {sha, created_at, id}'
```

The newest deployment's `sha` must be the merge commit.

## 4. Release (only if the repo has one)

If `.github/workflows/release.yml` exists, it tags a semver release from the
Conventional Commits on every push to the default branch:
`gh release view --json tagName,url,publishedAt`. Only `feat`, `fix`,
`perf`, `revert` and breaking changes make a release.

## 5. Close the loop

The ticket closed itself through `Closes #<n>`; check it did, remove
`in-progress`, and comment where it is live:

```bash
gh issue edit <n> --remove-label in-progress
gh issue comment <n> --body "Live at <url> (deploy of <short sha>)."
```

With Kind `none`, comment "Merged in <short sha>; this repo has no deploy."

## Rollback: when the live check fails

1. **Restore production first.**
   - `platform`: the platform's own rollback (Vercel "Instant Rollback",
     Netlify "Publish deploy" on the previous one) is a dashboard action for
     the user: tell them which deploy was the last good one. Meanwhile do 2.
   - `workflow`: find the last good deployment and redeploy its commit if
     the workflow accepts a ref (`gh workflow run <workflow> -f ref=<good sha>`);
     it still waits for the approval.
2. **Then fix the default branch.** Open a revert PR for the squash commit
   (`git revert <sha>` on a `revert/<pr>` branch, title
   `revert: <original subject>`) and take it through `/opening-a-pr`,
   `/babysit` and `/shipping`. On a platform, merging it redeploys.
3. Reopen the ticket, label it `ready-for-human`, and report what broke,
   what you rolled back to, and the revert PR.

Never force-push the default branch, never delete tags, releases or
deployments to "undo", and never edit an environment's protection rules to
get a deploy through.
