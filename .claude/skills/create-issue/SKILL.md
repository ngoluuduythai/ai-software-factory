---
name: create-issue
description: Turn a clarified requirement (a /grill-me brief, or a precise request) into well-formed GitHub issues with acceptance criteria, labels and dependencies. Use when the user asks to create, file or open an issue or ticket, or as step 2 of /ship.
---

# Create issue

## Input

A brief from `/grill-me` (`.ship/<slug>/brief.md`), or a request precise
enough to have testable acceptance criteria. If it has none, run
`/grill-me` first — an issue without acceptance criteria is not ready.

## Steps

1. **Check for duplicates.** `gh issue list --state all --search "<keywords>"`.
   If one matches, show it and ask whether to reuse, update, or file anyway.
2. **Size it.** One issue = one pull request a reviewer can read in one
   sitting (roughly ≤ 400 changed lines). If the brief is bigger, split it
   into **vertical slices**, each shippable and testable on its own, and say
   which slice blocks which.
3. **Write the body** to `.ship/<slug>/issue-<k>.md` with the template below.
4. **Pick labels** (create any that are missing with
   `scripts/setup-github.sh`, which is idempotent):
   - one type: `type:feature`, `type:bug`, `type:chore`, `type:docs`;
   - `status:ready` — or `status:needs-human` if a `Business decision:` is
     still open;
   - `risk:escalation` if it touches the escalation list in
     `factory/config.json`;
   - `claude:implement` only if the user wants the GitHub Action
     (`.github/workflows/claude.yml`) to implement it in CI.
5. **Create it:**
   ```bash
   gh issue create --title "<imperative title>" --body-file .ship/<slug>/issue-1.md \
     --label "type:feature,status:ready"
   ```
   For split work, create the blockers first so later bodies can say
   `Blocked by #<n>`, then create a tracking issue that lists the slices
   as a task list.
6. **Report** the issue URL(s) and number(s). Under `/ship`, continue with
   `/implement-issue <n>` (the first unblocked slice).

## Issue body template

```markdown
## Problem
<from the brief>

## Goal
<from the brief>

## Acceptance criteria
- [ ] ...

## Out of scope
- ...

## Decisions and assumptions
- ...

## Technical notes
- Files likely to change: ...
- Validation: `python3 -m pytest tests -q`, `python3 scripts/validate_site.py demo-site`
- Risk: none | <escalation keywords>

## Dependencies
- Blocked by #<n> | none
```

## Rules

- Title: imperative and specific ("Add a 404 page", not "404 stuff"). It
  becomes the PR title's subject, so keep it under ~60 characters.
- Copy acceptance criteria verbatim from the confirmed brief. Do not add
  scope the user did not agree to.
- Never put secrets, customer data or internal hostnames in an issue.
