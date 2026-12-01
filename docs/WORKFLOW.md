# Delivery workflow: requirement → production on GitHub

The factory (`/factory`) builds features locally and merges them into your
checkout. This workflow does the same job **through GitHub**: every
requirement becomes an issue, every change a reviewed pull request, every
merge a deploy and a release. Each step is a Claude Code skill in
`.claude/skills/`, and `/ship` runs them all in order.

```mermaid
flowchart TD
    R([Requirement]) --> G["/grill-me<br/>one question at a time,<br/>recommended answer each"]
    G --> B{{"Brief confirmed?<br/>(gate)"}}
    B -- no --> G
    B -- yes --> I["/create-issue<br/>acceptance criteria, labels,<br/>vertical slices"]
    I --> M["/implement-issue<br/>branch, tests first, code,<br/>validate, draft PR"]
    M -. every commit .-> C["/commit<br/>Conventional Commits,<br/>lint + hook"]
    M --> V["/pr-review<br/>security · code · ux · ui<br/>in parallel"]
    V -- "blocking (≤ 2 rework rounds)" --> M
    V -- pass --> T["/test<br/>pytest · validator · smoke ·<br/>browser · CI · criteria→evidence"]
    T -- fail --> M
    T -- pass --> D{{"Merge?<br/>(gate, or --auto)"}}
    D -- yes --> P["/deploy<br/>squash-merge"]
    P --> W["deploy.yml<br/>Pages + live smoke test"]
    P --> L["release.yml<br/>semver tag + notes"]
    W -- smoke fails --> RB["rollback:<br/>redeploy last tag,<br/>revert PR"]
    V -. "3rd round still blocking" .-> H([status:needs-human])
    T -. "2 failed fixes" .-> H
```

## The steps

| Step | Skill | Output on GitHub | Label after |
|---|---|---|---|
| Clarify | `/grill-me` | `.ship/<slug>/brief.md` (local), confirmed by you | — |
| File | `/create-issue` | Issue(s) with acceptance criteria | `status:ready` |
| Build | `/implement-issue` | Branch `feat/<n>-<slug>`, draft PR `Closes #n` | `status:in-progress` |
| Commit | `/commit` | Conventional Commits, `Refs #n` | — |
| Review | `/pr-review` | One PR review per round, line comments | `status:in-review` |
| Test | `/test` | Test report comment, CI green | — |
| Ship | `/deploy` | Squash merge, Pages deploy, release `vX.Y.Z` | `status:deployed` |

Run it all: `/ship <requirement>`. Resume anything: `/ship #<issue>` — the
`status:*` label says where it stopped. Pre-approve the merge with
`/ship --auto …` (escalation-risk PRs still need your explicit yes).

## What enforces what

The skills tell Claude what to do; these make sure it happened:

| Rule | Enforced by |
|---|---|
| Conventional Commit messages | `.githooks/commit-msg` (local), `scripts/gh_flow.py lint-commit` |
| PR title = squash commit = changelog line | CI job *Conventional Commits* (`lint-title`) |
| Tests, site validity, the videos-stay-paywalled invariant | CI job *Tests and site checks* |
| Main only changes through green PRs | Branch protection (`setup-github.sh --protect`) |
| One commit per PR on main | Repo merge settings: squash only, PR title (`setup-github.sh`) |
| Production actually works after deploy | `deploy.yml` smoke job against the live URL |
| Versions follow the changes | `release.yml`: `gh_flow.py bump` + `changelog` |
| Risky changes get a human | `escalateOn` in `factory/config.json`, `risk:escalation` label, merge gate |

## Running it on GitHub without a terminal

`.github/workflows/claude.yml` runs the same skills with the Claude Code
GitHub Action:

1. Open an issue with the **Feature request** form, then add the label
   `claude:implement`. Claude implements it, opens a draft PR, and reviews it.
2. Mark a PR **Ready for review** (or label it `claude:review`): Claude runs
   `/pr-review` and `/test` and posts both.
3. Comment `@claude <instruction>` on any issue or PR to steer it (only
   owners, members and collaborators can).
4. **You merge.** `deploy.yml` publishes and smoke-tests; `release.yml` tags
   the version; the issue closes itself.

## One-time setup

```bash
gh auth login
scripts/setup-github.sh --dry-run     # see what it will change
scripts/setup-github.sh --protect     # labels, squash-only merges, Pages, hook, branch protection
```

For the GitHub Action, add one secret: `claude setup-token`, then
`gh secret set CLAUDE_CODE_OAUTH_TOKEN` (or `gh secret set ANTHROPIC_API_KEY`),
and install the Claude GitHub App (`/install-github-app` in Claude Code).

Pull requests opened with the default `GITHUB_TOKEN` do not trigger other
workflows. The Claude GitHub App's token does, so install the app if you want
CI to run on PRs that Claude opens from the Action.

## Helpers

```bash
python3 scripts/gh_flow.py lint-commit "feat(demo-site): add a 404 page"
python3 scripts/gh_flow.py lint-range origin/main..HEAD
python3 scripts/gh_flow.py lint-title "fix(factory): lock the board"
python3 scripts/gh_flow.py branch-name --issue 12 --title "Add a 404 page"   # feat/12-add-a-404-page
python3 scripts/gh_flow.py bump                                              # v0.4.0
python3 scripts/gh_flow.py changelog                                         # release notes
python3 scripts/smoke_test.py --serve demo-site                              # local
python3 scripts/smoke_test.py https://<owner>.github.io/<repo>/ --expect-404-page
```

## Adapting it to another repo

Change three things and keep the shape:

1. The validation commands in the skills, `ci.yml`, and the factory config
   (`validate`) — for example `npm run lint && npm test`.
2. What `deploy.yml` publishes (or replace it with your platform's deploy
   step, keeping the live smoke test after it).
3. `escalateOn` in `factory/config.json` — the list of changes a human must
   always approve.
