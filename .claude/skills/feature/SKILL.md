---
name: feature
description: Build one ready-for-agent ticket as its owner - trace the subsystem, name the data shape, plan the throughput checkpoint, delegate the code to a builder subagent test-first, verify on the real surface, and leave small ordered commits, then open the PR. Use for "/feature #N", "build #N", "implement #N", or as the build step of /ship. Ported from pstack's Feature playbook.
---

# Feature

**You own the design. Plan, review, verify. Delegate implementation. Stay in the lead.**

Adapted from pstack's *Feature* playbook (`.claude/ship/upstream/README.md`).

## 0. Claim the ticket

```bash
gh issue view <n> --json number,title,body,labels,comments,state
gh api repos/{owner}/{repo}/issues/<n> --jq .issue_dependencies_summary.blocked_by   # must be 0
```

Start only when the ticket is open, labelled `ready-for-agent` (or the user
named it explicitly), has no open blocker, and nobody holds `in-progress`.
Then claim it: `gh issue edit <n> --add-label in-progress --add-assignee @me`.
Read the parent spec if the ticket says `Part of #<m>`, plus `GLOSSARY.md` and
the ADRs per `docs/agents/domain.md`. Open by restating the goal and the
smallest change that meets it.

Work on a fresh branch off trunk, with nothing unrelated in it. One ticket
at a time: a branch in this checkout, where dependencies and env files
already are (`git status` must be clean first; never stash or discard the
user's changes, ask instead):

```bash
git fetch origin main
BRANCH=$(python3 .claude/ship/gh_flow.py branch-name --issue <n> --title "<title>" --type <feat|fix|...>)
git switch -c "$BRANCH" origin/main
```

Only when tickets run in parallel, give each its own worktree
(`git worktree add ".worktrees/$BRANCH" -b "$BRANCH" origin/main`), run the
**Setup** commands from `docs/agents/ship.md` inside it, and copy the
untracked env files the app needs (`.env`, `.env.local`, …) from the main
checkout; never commit them. Run validation inside each worktree, and
`git worktree remove` it once its PR is open: test runners and linters in
the main checkout can pick up files under `.worktrees/`.

If a Setup command fails for a reason that is not this ticket's (a
peer-dependency conflict, a missing tool), try the nearest fix (for example
`npm ci --legacy-peer-deps`), and once it works, correct Setup in
`docs/agents/ship.md` in its own commit so the next run does not hit it.

## 1. Trace the affected subsystem

Read the code paths the ticket touches, end to end, and the tests around
them. Name the seams the spec chose for testing; prefer the highest existing
one.

## 2. Shape it before code exists

Name the data shape first: the state machine instead of scattered booleans,
the table or registry instead of branching, the typed model instead of
repeated shape assumptions. When the change crosses a function or module
boundary, decide the interface now. When the design is contested (two
reasonable shapes, a reviewer would argue), write both down and pick one with
the reason; if it stays contested, grill the user (`/grilling`) before
building.

## 3. Write the throughput checkpoint

Four todo items. A dimension that does not apply keeps its item with
`n/a: <reason>`, never silently dropped:

- **Blocking first steps.** Gates that run before any fan-out (a prefactor,
  a schema, a shared helper).
- **Independent workstreams.** Disjoint files or layers that can run in
  parallel. Shared writes serialize.
- **Shared mutable state.** Prefer splitting the target so workers never
  write the same file; serialize only for a real invariant.
- **Smallest safe decomposition.** If one worker is best, say why.

## 4. Delegate the code

Hand the implementation to a `builder` subagent (`.claude/agents/builder.md`),
one per independent workstream, each with:

- the checkout or worktree path and the branch, and the files it owns;
- the data shape and interfaces from step 2;
- the acceptance criteria it must make true, and the seam to test them at;
- the rule: **red → green → refactor** with `/tdd`, commit each verified unit
  with `/commit` (`Refs #<n>`), and run the validation commands before
  reporting.

Code-coupled work (one feature, one migration) goes to a single owner. Do not
reply "standing by" while it runs; review what comes back. If a delegate
cannot be spawned, write the code yourself with the same separation: build,
then review your own diff as a reviewer would before committing.

## 5. Verify on the matching surface

"It compiles" and "the tests I wrote pass" are not verification. Verify
against the real artifact:

Run the repo's **validation commands**, listed in `docs/agents/ship.md`
under "Validation". If that file or section is missing, take them from what CI
runs (`.github/workflows/*.yml`), `package.json` scripts, a `Makefile` or the
README, say which you chose, and offer to record them in `docs/agents/ship.md`.

For anything a user sees, start the app with the **Preview** command from
`docs/agents/ship.md`, drive it in a browser (Playwright, desktop and phone
width) and look at it. Inconclusive or wrong-surface evidence is not a
pass: say so. Every acceptance criterion gets its evidence; keep the list,
it goes in the PR body.

## 6. Small, ordered commits

Each commit is one landable unit that builds and passes on its own,
sequenced so the history proves itself (prefactor → behaviour → tests that
pin it → docs). Rewrite the branch into that shape before opening the PR if
needed (it is yours and unpublished). Larger follow-ups become stacked
branches or new tickets, not more scope here.

## 7. Escalation check

If the diff touches anything on the escalation list (`docs/agents/ship.md`,
"Escalation"; by default: billing, auth, secrets, deploy/hosting config,
sending email, production data, new dependencies), label the ticket
`risk:escalation`; `/shipping` will need a human yes.

## 8. Open the PR

Run `/opening-a-pr`. Opening a PR does not start a babysit.

**Reply:** what you built, what you chose and why, the throughput
checkpoint, the evidence per criterion, open decisions. Use a table for
design alternatives.
