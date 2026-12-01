---
name: opening-a-pr
description: Open a ready (non-draft) pull request from a clean worktree branch - small landable commits, a commitlint-valid Conventional Commit title, and a one-minute briefing body (Why, What changed, Scope, Tradeoffs, Blast Radius, Verification). Use at the end of /feature, or when the user says "open a PR". Ported from pstack's Opening a PR playbook.
---

# Opening a PR

Adapted from pstack's *Opening a PR* playbook. Invoked at the end of every
building skill.

1. **Clean branch.** Work from a git worktree off trunk with nothing
   unrelated in it. `git status` is clean; the branch is rebased on the
   latest `origin/main` (it is still yours, so rebasing is fine here).
2. **Small, landable commits.** Every commit passes commitlint and stands on
   its own:
   ```bash
   npx --yes -p @commitlint/cli@21.2.4 -p @commitlint/config-conventional@21.2.4 \
     commitlint --from origin/main --to HEAD
   ```
3. **Last pass over the diff** (`git diff origin/main...HEAD`): remove debug
   output, commented-out code, stray TODOs, unrelated formatting, and comments
   that narrate what the code plainly does. Run the validation commands again
   if you changed anything.
4. **Title:** `type(scope): subject`, naming a real symbol when one carries
   the change (`fix(factory): lock save_job against parallel writers`). It
   becomes the squash commit, so lint it:
   ```bash
   echo "<title>" | npx --yes -p @commitlint/cli@21.2.4 -p @commitlint/config-conventional@21.2.4 commitlint
   ```
5. **Body:** a one-minute briefing under 40 lines, with these `##` headings in
   order, dropping empty ones:
   - `## Why` — the goal, from the ticket, and `Closes #<n>`.
   - `## What changed` — the behaviour, not a file list.
   - `## Scope` — what this PR deliberately does not do.
   - `## Tradeoffs` — only rejected alternatives a reviewer would otherwise ask about.
   - `## Blast Radius` — who and what this can break; escalation-list items touched.
   - `## Verification` — each acceptance criterion → the test, command or
     screenshot that proves it.
6. **Open it ready, not draft:**
   ```bash
   git push -u origin "$BRANCH"
   gh pr create --base main --head "$BRANCH" --title "<title>" --body-file .ship/pr-body.md
   ```
   Copy `risk:escalation` from the ticket to the PR when present. Stack
   follow-ups by base branch (`--base <parent-branch>`).
7. **Stop.** Opening a PR does not start a babysit. Report the PR link; under
   `/ship`, the next step is `/babysit <pr>`.
