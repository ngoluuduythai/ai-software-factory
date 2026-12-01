# AGENTS.md

Factory: see `.claude/skills/factory/SKILL.md`. Run `/factory` to start a
job, `/factory next` for the next backlog item, `/factory approve <job-id>`
to merge a finished job.

Delivery through GitHub: see `docs/WORKFLOW.md`. Run `/ship <requirement>`
for requirement → issue → PR → review → test → deploy, or one step alone:
`/grill-me`, `/create-issue`, `/implement-issue`, `/commit`, `/pr-review`,
`/test`, `/deploy`. Commits are Conventional Commits
(`python3 scripts/gh_flow.py lint-commit`).
