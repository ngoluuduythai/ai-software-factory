# AGENTS.md

Factory: see `.claude/skills/factory/SKILL.md`. Run `/factory` to start a
job, `/factory next` for the next backlog item, `/factory approve <job-id>`
to merge a finished job.

Delivery through GitHub: see `docs/WORKFLOW.md`. `/ship` runs it end to end:

```
/grill-with-docs → /to-spec → /to-tickets → (/triage for raw issues)
  → /feature → /opening-a-pr → /babysit → /shipping → /deploy
```

Install the skill set into any other repo with
`npx github:ngoluuduythai/ai-software-factory` (`bin/cli.mjs`); per-repo config
lives in `docs/agents/ship.md`. Skills under `.claude/skills/` (except
`factory`) and helpers under `.claude/ship/` are what it ships: keep them free
of anything specific to this repo (`tests/test_cli.py` checks).

Commits and PR titles are Conventional Commits, checked by commitlint
(`commitlint.config.mjs`; hook in `.githooks/`). Production deploys go through
the `github-pages` GitHub Actions environment, which needs a human approval.

## Agent skills

### Issue tracker

GitHub Issues on this repo, via `gh`, with native sub-issues and blocking. See `docs/agents/issue-tracker.md`.

### Triage labels

Canonical defaults (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`) plus `in-progress` and `risk:escalation`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root, created when first needed. See `docs/agents/domain.md`.
