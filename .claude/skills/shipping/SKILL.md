---
name: shipping
description: Land verified pull requests - get an independent PASS/FAIL verdict per PR from a verifier that did not write the code, re-check the verdict still covers the code (patch-id), squash-merge bottom-up only the contiguous verified run, read the merge back, then hand off to /deploy. Use only on an explicit "merge", "land", "ship" or "/shipping". Ported from pstack's Shipping playbook.
---

# Shipping

**You own what lands. Verify each PR independently, land only the verified run from the root, then keep your hands off the stack.**

Adapted from pstack's *Shipping* playbook. Run it only when the owner said
"merge", "land" or "ship" (or `/ship --auto` in this conversation).

## 1. An independent verdict per PR

Green CI and an approving bot review are not verdicts: neither runs the
change the way a user would, and an author checks what it meant to build.

For each PR, spawn a **fresh subagent that did not write the code** with this
task:

> Verify PR #<pr> at head `<sha>`. Check it out (`gh pr checkout <pr>`). Run
> `/pr-review <pr>` (security, code, UX, UI reviewers + every acceptance
> criterion with evidence) and `/test <pr>` (validation commands, browser on
> the changed surface, base against head). Post one PR comment:
> first line `<!-- ship-verdict sha=<full head sha> -->`, then
> `**Verdict: PASS**`, `**Verdict: PASS+NOTES**` or `**Verdict: FAIL**`, then
> the evidence. Do not push, fix or merge anything.

`FAIL` goes back to `/feature` (rework on the branch) and `/babysit`, then a
fresh verdict.

## 2. Land only the contiguous verified run from the bottom

For a stack, walk up from the lowest unmerged PR and stop at the first one
without `PASS` or `PASS+NOTES`. The PRs below it are the run; the top one is
the ceiling. A verified PR above an unverified one waits. A single PR is a
stack of one.

## 3. Check the verdict still describes the code

```bash
python3 .claude/ship/pr_status.py <pr>     # must say [ready], verdict on the current head
```

If the verdict was posted for an older head, compare the patches:

```bash
python3 .claude/ship/pr_status.py patch-id origin/main <verdict-sha>
python3 .claude/ship/pr_status.py patch-id origin/main <head-sha>
```

Equal patch-ids: the verdict stands (a rebase moved it, nothing changed).
Different: get a fresh verdict for the new code (step 1).

## 4. Gates before the merge

- `risk:escalation` on the PR → only the owner's explicit "yes" in this
  conversation lands it, even under `--auto`.
- Every required check green, no `conflict`, no `threads`, not `gated`.

## 5. Land bottom-up, one PR at a time

```bash
gh pr merge <pr> --squash --delete-branch --subject "<title> (#<pr>)"
gh pr view <pr> --json state,mergedAt,baseRefName    # read it back
```

A merge command can report success when a merge queue only queued it, and a
requested auto-merge is not a merge. A landed PR reads `MERGED` with `main`
as its base. Arm `--auto` only on a PR whose verdict covers its current
head. After a lower PR lands, retarget the next one to `main`
(`gh pr edit <next> --base main`), move its patch onto the merge result,
push with `--force-with-lease`, and re-check its verdict with patch-id
(step 3) before merging it.

## 6. Leave the stack alone while it lands

The step-5 move is the only change to a branch or base. If a merge stalls,
find out why (`pr_status.py`, `gh run list`) before changing anything.
Stop at the ceiling: extending the run needs new verdicts.

## 7. Hand off to deploy

Merging to `main` starts whatever deploys this repo ("Production" in
`docs/agents/ship.md`). Continue with `/deploy`; with Kind `none` it only
closes the loop on the ticket.

**Reply:** the verified run and its ceiling, each PR's verdict and who
produced it, what landed and how you confirmed it, and what the next gap
needs.
