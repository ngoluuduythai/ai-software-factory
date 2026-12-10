# Delivery workflow: requirement → production on GitHub

`/ship` takes a requirement to production through GitHub. It combines three
sources, each used for the part it is strongest at:

| Phase | From | Skills |
|---|---|---|
| **Define** | [Matt Pocock's skills](https://github.com/mattpocock/skills) (vendored verbatim) | `grill-with-docs` (`grilling` + `domain-modeling`), `to-spec`, `to-tickets`, `triage`, `tdd` |
| **Build and land** | [pstack](https://github.com/backnotprop/pstack) playbooks (ported to Claude Code + `gh`) | `feature`, `opening-a-pr`, `babysit`, `shipping` |
| **Glue and production** | this repo | `ship`, `commit` (commitlint), `pr-review`, `test`, `deploy` (platform or GitHub Actions workflow) |

What came from where, and what was changed, is in
[`.claude/ship/upstream/README.md`](../.claude/ship/upstream/README.md).

An interactive version of this page, with every component, who enforces each
rule and the label state machine, is in [`ship-map.html`](ship-map.html). It is
a single file: download it and open it in a browser (GitHub shows HTML files
as source).

```mermaid
flowchart TD
    R([Requirement]) --> G["/grill-with-docs<br/>rounds of questions,<br/>GLOSSARY.md + ADRs"]
    X([Raw issue / bug report]) --> TR["/triage<br/>verify, grill, brief"]
    G --> S["/to-spec<br/>spec issue: stories,<br/>decisions, test seams"]
    S --> TK["/to-tickets<br/>tracer bullets +<br/>native blocking edges"]
    TR -- ready-for-agent --> F
    TK -- "frontier: no open blockers" --> F["/feature<br/>claim, shape, delegate<br/>test-first, verify"]
    F -. every commit .-> C["/commit<br/>commitlint"]
    F --> O["/opening-a-pr<br/>ready PR, briefing body"]
    O --> B["/babysit drive<br/>conflicts → threads → CI"]
    B -- conflict --> H([human rebases])
    B -- merge-ready --> SH["/shipping<br/>independent verdict,<br/>patch-id, squash bottom-up"]
    SH -- FAIL --> F
    SH -- landed --> D["Deploy workflow"]
    D --> E{{"github-pages environment<br/>required reviewer"}}
    E -- approved --> L["live smoke test"]
    L -- fails --> RB["/deploy rollback:<br/>redeploy last good sha"]
    SH --> REL["Release workflow<br/>semver tag + notes"]
```

## The steps

| Step | Skill | Leaves on GitHub | Label |
|---|---|---|---|
| Clarify | `/grill-with-docs` | `GLOSSARY.md`, `docs/adr/*` (committed) | — |
| Specify | `/to-spec` | Spec issue | `ready-for-agent` |
| Slice | `/to-tickets` | Ticket issues with native "blocked by" edges | `ready-for-agent` |
| Intake | `/triage` | Agent brief or triage notes on raw issues | `needs-triage` → one state |
| Build | `/feature` | Branch `feat/<n>-<slug>`, small commits | `in-progress` |
| Open | `/opening-a-pr` | Ready PR: Why / What changed / Scope / Tradeoffs / Blast Radius / Verification | — |
| Babysit | `/babysit` | Fix commits, thread replies citing them | — |
| Land | `/shipping` | `<!-- ship-verdict -->` comment, squash merge | — |
| Deploy | `/deploy` | Deployment in `github-pages`, release `vX.Y.Z` | issue closed |

## The gates, and who enforces them

| Gate | Enforced by |
|---|---|
| Shared understanding before a spec | `/grill-with-docs` waits for your confirmation |
| Ticket breakdown approved | `/to-tickets` quizzes you before publishing |
| Commits and PR title are Conventional Commits | **commitlint** (`commitlint.config.mjs`) in `.githooks/commit-msg` and the CI job *Conventional Commits* |
| Tests, site validity, the videos-stay-paywalled invariant | CI job *Tests and site checks* (required by branch protection) |
| An agent never merges while babysitting | `/babysit` rules; `.claude/ship/pr_status.py` stops at `ready` |
| Landing needs an independent verdict on the current code | `/shipping`: a verifier that did not write it posts PASS/FAIL; `pr_status.py patch-id` |
| Risky changes need a human | `escalateOn` in `factory/config.json` → `risk:escalation` → explicit yes |
| **Production needs a human** | **GitHub Actions environment `github-pages`**: required reviewer, `main` only |
| Production actually works | `deploy.yml` smoke job against the live URL |

The last two are enforced by GitHub itself, not by a prompt: even
`/ship --auto`, the GitHub Action, or someone clicking Merge cannot put code
in production without the environment reviewer's approval.

## On GitHub, without a terminal

`.github/workflows/claude.yml` runs the same skills with the Claude Code
GitHub Action:

1. File an issue with the **Feature request** form (`needs-triage`), run
   `/triage` on it (or label it yourself), and add `claude:implement` to a
   `ready-for-agent` ticket: Claude runs `/feature` → `/opening-a-pr` →
   `/babysit`.
2. Every new PR gets an **independent verdict** from a fresh Claude run
   (`/pr-review` + `/test`), posted as a `ship-verdict` comment. Re-run it
   with the `claude:review` label.
3. `@claude <instruction>` in a comment steers it (owners, members and
   collaborators only).
4. **You land it** (Merge button, or `/shipping` in a terminal), then
   **approve the production deployment**. Release and issue closing follow.

## Use it in any repo: one command

```bash
cd your-repo
npx github:ngoluuduythai/ai-software-factory
```

It runs `bin/cli.mjs` straight from GitHub (Node 18+, nothing to clone) and
sets up the repo you are in:

| | What it does |
|---|---|
| skills | Copies 17 skills to `.claude/skills/`, the builder and 4 reviewers to `.claude/agents/`, and `gh_flow.py`, `pr_status.py`, `labels.txt` to `.claude/ship/`. They live in the repo, so they work on the web and for every collaborator. A skill of yours with the same name is kept (`--force` replaces it). |
| `docs/agents/ship.md` | Written from what it detects: setup (`npm ci`, `pnpm install`, `pip install`…), validation (lint, typecheck, test, build), preview (`npm run dev` → `http://localhost:3000`), escalation, production (`none`, `platform` such as Vercel/Netlify, or a `workflow`). |
| `docs/agents/*.md` | Issue tracker, triage labels, domain docs. |
| `AGENTS.md` / `CLAUDE.md` | A short `## Agent skills` block pointing at the config. |
| GitHub labels | Created with `gh` when it is logged in (`--no-labels` skips; `/ship` creates them later). |

It never overwrites a config file and never commits. Run it again to update
the skills; `--dry-run` previews; `uninstall` removes what it installed.
Opt-ins: `--hooks` (a Conventional Commits commit hook) and `--release` (a
semver release workflow). Not installed: `/factory` (needs this repo's
orchestrator), CI, branch protection and environments, which are per-repo
choices; see below for the ones this repo uses.

## One-time setup of this repo

```bash
gh auth login
scripts/setup-github.sh --dry-run
scripts/setup-github.sh --protect
```

It creates the labels, makes merges squash-only with the PR title as the
commit, enables Pages from Actions, **configures the `github-pages`
environment (you as required reviewer, `main` only)**, protects `main`, and
turns on the commitlint hook. Required reviewers on environments need a
public repo or a paid GitHub plan.

Until then nothing breaks: the Deploy workflow skips with a notice while
Pages is off, and the Claude workflow skips while no token secret is set.

For the Claude GitHub Action: `claude setup-token`, then
`gh secret set CLAUDE_CODE_OAUTH_TOKEN` (or `ANTHROPIC_API_KEY`), and install
the Claude GitHub App (`/install-github-app` in Claude Code). PRs opened with
the default `GITHUB_TOKEN` do not trigger other workflows; the app's token
does.

## Staging

GitHub Pages hosts one site per repo, so this demo has a single environment,
production. To add staging, give it its own host (another Pages repo,
Netlify, Cloudflare Pages, a container platform), add a `staging` job before
`deploy` in `deploy.yml` with `environment: staging` and no reviewer, run the
smoke test against it, and make the production job `needs: staging`. Keep
the reviewer on production only.

## Helpers

```bash
python3 .claude/ship/pr_status.py 42 [--watch] [--json]     # babysit: what does the PR need next?
python3 .claude/ship/pr_status.py patch-id origin/main <sha> # shipping: does the verdict still cover it?
python3 .claude/ship/gh_flow.py branch-name --issue 12 --title "Add a 404 page"
python3 .claude/ship/gh_flow.py bump && python3 .claude/ship/gh_flow.py changelog
python3 scripts/smoke_test.py --serve demo-site
python3 scripts/smoke_test.py https://<owner>.github.io/<repo>/ --expect-404-page
```

## Adapting it to another repo

Run the command above in it, then read `docs/agents/ship.md`: fill in the live
URL, and correct anything the detection got wrong. That file is the only
per-repo configuration the skills read.
