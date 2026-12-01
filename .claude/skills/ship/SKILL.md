---
name: ship
description: Take a requirement all the way to production through GitHub - clarify it (grill-me), file the issue, implement it on a branch, commit by convention, open and review the PR, test, merge and deploy. Use when the user says "ship", "/ship", gives a feature request and wants it delivered end to end, or wants to resume a delivery with "/ship #<issue>".
---

# Ship: requirement → production

One command runs the whole delivery workflow. Each step is its own skill, so
any step can also be run alone.

```
requirement
  → /grill-me          clarify until there is nothing left to guess   [gate: user confirms the brief]
  → /create-issue      GitHub issue(s) with acceptance criteria          label status:ready
  → /implement-issue   branch, tests first, code, validation, draft PR   label status:in-progress
      ↳ /commit         every commit is a lint-checked Conventional Commit
  → /pr-review         4 reviewers in parallel, fix loop (max 2 rounds)  label status:in-review
  → /test              full suite + smoke test + acceptance check, CI green
  → /deploy            squash-merge, GitHub Pages deploy, live smoke test, release
                                                                      [gate: user confirms merge]
                                                                      label status:deployed
```

## How to run it

- `/ship <requirement>` — start from a new requirement.
- `/ship #<n>` — resume an existing issue. Read its `status:*` label and
  continue from the matching step (table below). An issue without one starts
  at `/implement-issue` once its body has acceptance criteria, otherwise at
  `/grill-me` with the issue as the requirement.
- `/ship --auto …` — the user pre-approves the merge gate. Nothing else
  changes: the brief gate stays, because only the user knows what they meant.

| Issue label | Resume at |
|---|---|
| (none, or no acceptance criteria) | `/grill-me` |
| `status:ready` | `/implement-issue` |
| `status:in-progress` | `/implement-issue` (it finds the existing branch and PR) |
| `status:in-review` | `/pr-review` |
| `status:needs-human` | stop; show the human what is blocking (see below) |
| `status:deployed` | nothing to do; report the release |

## Rules

1. **Run the steps in order, each to completion.** Load each skill with the
   Skill tool and follow it; do not paraphrase a step from memory.
2. **Two gates, never skipped silently.**
   - After `/grill-me`: show the brief and wait for the user's "yes".
   - Before `/deploy` merges: show the PR, the review verdicts, the test
     report and the CI status, and wait for "yes" — unless the user said
     `--auto`, "auto-deploy", or the equivalent in this conversation.
3. **Escalate instead of guessing.** Stop the line, add `status:needs-human`
   and say exactly what the human must decide, when:
   - the brief has an open `Business decision:` item;
   - the change touches the escalation list in `factory/config.json`
     (`escalateOn`: billing, course access, auth, deploy config, production
     data, new dependencies, …) — the PR gets `risk:escalation`, and only an
     explicit human "yes" merges it, even with `--auto`;
   - review still has blocking findings after 2 rework rounds;
   - tests or CI keep failing after 2 fix attempts;
   - the live smoke test fails after deploy (roll back first, see `/deploy`).
4. **GitHub is the state.** Labels, the issue, and the PR carry the state, so
   any session (or the GitHub Action in `.github/workflows/claude.yml`) can
   resume. Do not keep state anywhere else.
5. **Report at each step** in one or two lines: what was done, the link
   (issue, PR, run, release), and what comes next.

## Finish

End with a short summary in the user's language:

- the issue, PR, merge commit, release and live URL;
- review rounds needed and what they caught;
- anything left for a human.

## Prerequisites (check once, at the start)

- `gh auth status` succeeds and `gh repo view` shows the repo.
- The labels exist: if `gh label list` lacks `status:ready`, run
  `scripts/setup-github.sh` (it is idempotent), or tell the user to.
- The working tree is clean, or the user's in-progress work is stashed with
  their consent.
