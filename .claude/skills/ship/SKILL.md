---
name: ship
description: Take a requirement all the way to production through GitHub - grill it with docs, write the spec, cut tracer-bullet tickets, build each ticket, open the PR, babysit it to merge-ready, land it with an independent verdict, and deploy through the approved production environment. Use when the user says "ship", "/ship", wants a feature delivered end to end, or resumes with "/ship #<issue>".
---

# Ship: requirement → production

One command, three phases. Each step is its own skill and can run alone.

```
DEFINE (Matt Pocock's skills)
  /grill-with-docs   interview in rounds; GLOSSARY.md + ADRs as decisions land   [gate: shared understanding]
  /to-spec           spec issue: problem, user stories, decisions, test seams     → ready-for-agent
  /to-tickets        tracer-bullet tickets with native blocking edges             [gate: breakdown approved]
  /triage            only for issues that arrive raw (bug reports, requests)

BUILD (pstack playbooks, per ticket on the frontier)
  /feature           claim, shape, delegate test-first, verify on the real surface   → in-progress
    ↳ /commit         every commit passes the Conventional Commits lint
  /opening-a-pr      ready PR, Conventional title, briefing body, Closes #n
  /babysit drive     conflicts → threads → CI, until merge-ready; never merges

LAND (pstack + GitHub environments)
  /shipping          independent PASS/FAIL verdict, patch-id check, squash-merge bottom-up
                                                                                [gate: "land it", risk:escalation]
  /deploy            the repo's deploy (platform or workflow) → live smoke → close the ticket
                                                                                [gate: environment reviewer, if any]
```

## Running it

- `/ship <requirement>` — start at `/grill-with-docs`.
- `/ship #<n>` — resume. Look at the issue and its PRs and pick the step:

  | What you find | Resume at |
  |---|---|
  | `needs-triage`, no label, or an external report | `/triage` |
  | `needs-info` / `ready-for-human` / `wontfix` | stop and report: a human's move |
  | A spec issue with no tickets | `/to-tickets` |
  | `ready-for-agent`, no open blocker, not `in-progress` | `/feature` |
  | `in-progress`, no PR yet | `/feature` (continue on its branch) |
  | An open PR | `/babysit`, then `/shipping` when it is ready |
  | Closed by a merged PR | `/deploy` (check it is live and released) |

- `/ship --auto …` — pre-approves *landing* (`/shipping`) for PRs without
  `risk:escalation`. It does not skip the grilling, the ticket breakdown, or
  the production environment approval, which GitHub enforces.

## Rules

1. **Load each skill with the Skill tool and follow it**; do not paraphrase a
   step from memory.
2. **Work the frontier.** After `/to-tickets`, build the tickets whose
   blockers are all closed, one `/feature` each. Independent tickets may run
   in parallel worktrees; tickets that write the same files do not.
3. **Gates are not optional.**
   - `/grill-with-docs` ends only when the user confirms the shared
     understanding; `/to-tickets` publishes only after the user approves the
     breakdown.
   - `/shipping` lands only on the user's "merge"/"land"/"ship" (or
     `--auto`), and never lands `risk:escalation` without an explicit yes.
   - A production deploy that waits for an environment reviewer is the
     human's to approve. Never approve a pending deployment yourself.
4. **Stop and hand over** (`ready-for-human` on the ticket, with the reason)
   when: a business decision is open; `/babysit` reports a conflict; a
   verdict is `FAIL` twice in a row; or the live smoke test fails after
   `/deploy` rolled back.
5. **GitHub is the state.** Labels, issues, PRs, verdict comments and
   deployments carry it, so any session can resume.
6. **This repo's facts live in `docs/agents/ship.md`**: the default branch
   (where a skill says `main`, use it), setup, validation, preview,
   escalation and production. The helper scripts are in `.claude/ship/`.
7. **Report each step** in one or two lines with its link (issue, PR, run,
   deployment, release).

## Finish

Summarise in the user's language: the spec and tickets, each PR and its
verdict, what landed, the production deployment and release, and anything
still waiting on a human.

## Prerequisites (check once)

- `gh auth status` works and `gh repo view` shows this repo, and
  `python3 --version` is 3.10 or newer (the helpers in `.claude/ship/`).
- `docs/agents/ship.md` exists. Otherwise this repo has not been set up: ask
  the user to run `npx github:ngoluuduythai/ai-software-factory` in it.
- The labels exist (`gh label list | grep ready-for-agent`). Otherwise create
  them, skipping the `claude:` ones:
  ```bash
  grep -v '^claude:' .claude/ship/labels.txt | while IFS='|' read -r n c d; do
    gh label create "$n" --color "$c" --description "$d" --force; done
  ```
