# Upstream skills

The delivery workflow (`/ship`) combines skills from two MIT-licensed projects
with this repo's own. This file records what came from where, so updates stay
easy.

## Vendored verbatim: Matt Pocock's skills

Source: https://github.com/mattpocock/skills at commit
`fe3b143d813e0d9f0b22531e4e4c5f239745d643`. License: `LICENSE-mattpocock-skills`.

| Skill | Upstream path |
|---|---|
| `grilling` | `skills/productivity/grilling` |
| `domain-modeling` | `skills/engineering/domain-modeling` |
| `grill-with-docs` | `skills/engineering/grill-with-docs` |
| `to-spec` | `skills/engineering/to-spec` |
| `to-tickets` | `skills/engineering/to-tickets` |
| `triage` | `skills/engineering/triage` |
| `tdd` | `skills/engineering/tdd` |
| `codebase-design` | `skills/engineering/codebase-design` (vocabulary `tdd` consults) |

Only one change: `disable-model-invocation: true` is removed from
`grill-with-docs`, `to-spec`, `to-tickets` and `triage`, so `/ship` can chain
them. You still start them yourself; `/ship` only calls them after you ran it.
The Codex-only `agents/openai.yaml` files are not copied.

`tdd` also points at a `code-review` skill: Claude Code's built-in `/code-review`
serves that role here.

Their per-repo configuration (what `/setup-matt-pocock-skills` would write) is
already in `docs/agents/` and the `## Agent skills` block of `AGENTS.md`.

To update: copy the folders again from a newer commit, re-apply the one-line
change, and update the commit above.

## Ported and rewritten: pstack playbooks

Source: https://github.com/backnotprop/pstack, `skills/poteto-mode/playbooks/`
(`feature.md`, `opening-a-pr.md`, `babysit.md`, `shipping.md`) and
`scripts/watch-pr/policy.ts`. License: `LICENSE-pstack`.

These are playbooks inside `poteto-mode`, written for Cursor: they call
`cursor-team-kit` (`/deslop`, `control-ui`, `control-cli`), Cursor cloud agents
as verifiers, the Origin CLI, a Bun/TypeScript PR watcher and pstack's
principle skills. They do not run standalone, so the skills `feature`,
`opening-a-pr`, `babysit` and `shipping` here keep their rules and order and
replace each dependency with this repo's tools:

| pstack dependency | Here |
|---|---|
| `/deslop` before commit | `/commit` (commitlint) + the validation commands |
| `control-ui` / `control-cli` verification | `scripts/smoke_test.py`, Playwright, `/test` |
| Cursor cloud agent verifier posting PASS/FAIL | a fresh subagent running `/pr-review` + `/test` |
| `scripts/watch-pr` (TypeScript) | `scripts/pr_status.py` (same decision order) |
| Origin CLI / Graphite | `gh` only |
| principle skills, `architect`, `arena` | inline rules in each skill |
