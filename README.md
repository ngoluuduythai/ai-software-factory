# AI Software Factory

A simple, visual software factory built with Claude Code — a rebuild of
the system from the video **"Build Your Own AI Software Factory with
Claude Code"** (ZazenCodes, 28:02, https://youtu.be/ctoaIC4LHmI).

Give it a feature request. A team of agents writes the spec, builds the
whole feature, reviews it four ways, reworks it until the reviews pass,
and then either merges it into `main` or hands it to a human for review.
All state is markdown files and one JSON board; a dashboard shows the
whole system at a glance.

## Use it in any repo: one command

```bash
cd your-repo
npx github:ngoluuduythai/ai-software-factory
```

Then, in Claude Code in that repo: `/ship <what you want built>`.

That one command, run inside any git repo (Node 18+; nothing to clone or install first):

- copies the `/ship` skills, the builder and four reviewer subagents, and two small helper
  scripts into the repo's `.claude/`, so they work for everyone who opens the repo in Claude
  Code, on a laptop or on the web;
- writes `docs/agents/ship.md` from what it finds: how to install dependencies, the
  lint/test/build commands, how to start the app for a browser check, and how the repo deploys
  (Vercel, Netlify, a GitHub Actions workflow, or nothing). Next.js, Vite, Astro, SvelteKit,
  Nuxt, plain Node, Python, Go, Rust and static sites are recognised;
- adds a short block to `AGENTS.md`/`CLAUDE.md` and creates the GitHub labels (with `gh`).

It never commits and never overwrites your config. Run it again to update the skills.
`--dry-run` previews, `uninstall` removes what it installed, `--hooks` adds a Conventional
Commits commit hook, `--release` adds a semver release workflow. `/ship` then needs `gh`
(logged in) and Python 3.10+ on the machine; the command tells you if either is missing.

## The loop

```
feature
   |
   v
spec-writer (opus)
   |
   v
builder (opus) <----+
   |                |
validation gate     |   (deterministic, run by the orchestrator)
   |                |
   +--> security (opus)
   +--> ux (sonnet)
   +--> ui design (sonnet)
   +--> code (sonnet)
   |                |
   +---- rework -----+
   |
   v
approver (opus) --> guardrail --> MERGE into main
              \--> ESCALATE to human review
```

| Step | Agent | Model | Output |
|---|---|---|---|
| Spec | `specwriter` | Opus | `factory/jobs/<id>/spec.md` |
| Build | `builder` | Opus | Code on `factory/<id>` + `build.md` |
| Gate | orchestrator | — | `round-<n>/validation.md` (`validate` commands) |
| Review | `review-security` | Opus | `round-<n>/review-security.md` |
| Review | `review-ux` | Sonnet | `round-<n>/review-ux.md` |
| Review | `review-ui` | Sonnet | `round-<n>/review-ui.md` |
| Review | `review-code` | Sonnet | `round-<n>/review-code.md` |
| Approve | `approver` | Opus | `decision.md`: `MERGE` or `ESCALATE` |

A job gets at most three review rounds (`MAX_RESUMES = 2` in
`factory/config.json`). If round 3 still has changes, the orchestrator
writes an `ESCALATE` decision itself and the job waits for a human.

## What the orchestrator enforces itself

Agents are good at the work but should not be trusted with the rules. The
orchestrator (`scripts/factory.py`) checks these deterministically, whatever
an agent writes:

| Check | What happens |
|---|---|
| **Validation gate** | After every build it runs the `validate` commands in the worktree. For the demo that is `scripts/validate_site.py`: content shape, the *videos stay paywalled* invariant, well-formed HTML, local links, CSS, `node --check`. A failure goes straight back to the builder; no reviewer tokens are spent on a broken build. |
| **Strict verdicts** | Only the last `VERDICT:` / `DECISION:` line counts. A missing line means `CHANGES_REQUIRED` / `ESCALATE`, never a silent pass. |
| **Escalation guardrail** | The escalation list is matched (at word starts) against the feature request and every changed path, plus any `Business decision:` flag in the spec. A hit turns the approver's `MERGE` into `ESCALATE`, with the reason appended to `decision.md`. |
| **Read-only roles** | Specwriter, reviewers and approver run inside the worktree; any code they edit there is discarded and logged. |
| **Real changed files** | Changed files come from `git diff <base>..HEAD` on the job branch, and anything the builder left uncommitted is committed for it. |
| **Safe state** | `board.json` is written atomically under a file lock, so parallel jobs never overwrite each other. Merges are serialized, and a conflicting merge is aborted, leaving `main` clean. |
| **Failures are visible** | A crashed or timed-out agent moves the job to `failed` with the error on the board; `rework` retries it. Every agent call's stdout/stderr is kept in `factory/jobs/<id>/logs/`. |

## Delivery through GitHub: `/ship`

Besides the local factory loop, the repo ships a full GitHub workflow as
Claude Code skills — see [docs/WORKFLOW.md](docs/WORKFLOW.md), or open the
interactive [flow map](docs/ship-map.html) (a single HTML file: download it and open
it in a browser):

```
define  /grill-with-docs → /to-spec → /to-tickets   (+ /triage for raw issues)   Matt Pocock's skills
build   /feature → /opening-a-pr → /babysit                                      pstack playbooks
land    /shipping → /deploy                                                       pstack + GitHub environments
```

Commits and PR titles are Conventional Commits. In this repo production deploys
go through the `github-pages` **GitHub Actions environment**, which waits for a
human reviewer, then smoke-test the live site; a release is tagged from the
commits. Set it up once with `scripts/setup-github.sh --protect`. Other repos
deploy however they already do (`docs/agents/ship.md`, "Production").

## Diagrams

The video's diagrams, redrawn in Mermaid — see
[docs/DIAGRAMS.md](docs/DIAGRAMS.md):

- the full video mind map, the factory line, and the basic agentic
  loop, all verbatim from the on-screen frames;
- a history timeline, a job lifecycle, a state-files data flow, and a
  job-001 sequence diagram, reconstructed from the narration.

GitHub renders the `.mmd` files in `docs/diagrams/` natively.

## Quickstart

### In Claude Code (live, as in the video)

1. Open this repo in Claude Code and restart it so it loads the new
   agents from `.claude/agents/`.
2. Run `/factory` and describe your feature, or `/factory next` to take
   the next item from `factory/backlog.md`.
3. Watch the board: `python3 scripts/factory.py serve`, then open
   http://localhost:8000/dashboard.html (it refreshes itself).
4. When a job lands in `needs-human`, merge it with
   `/factory approve <job-id>`.

### Without Claude Code (dry-run)

The same loop runs end to end with simulated agents:

```sh
python3 scripts/factory.py new --dry-run "Obsidian course unpaywall"
python3 scripts/factory.py status
python3 scripts/factory.py approve 001          # a unique id prefix is enough
python3 scripts/factory.py new --dry-run --simulate-rework 1 "Add a 404 page"
```

Dry-run exercises everything the live loop does — worktree, branch, job
files, validation gate, board, review rounds, guardrail, decision, merge —
except the agents themselves. `--simulate-rework N` makes the code
reviewer ask for changes in the first N rounds, so you can watch the
rework loop (and, with N ≥ 3, the escalation when rounds run out). For the demo site it also applies a real deterministic patch
for known feature kinds (unpaywall, copy button, 404 page, reading time).
`build.md` always says when an output was simulated.

### Headless live mode

`python3 scripts/factory.py new "feature"` (no `--dry-run`) runs every
agent with `claude -p` inside the job worktree, prompt on stdin, model from
`factory/config.json`, reviewers in parallel. `claudeArgs` in the config
holds the extra CLI flags (by default `--dangerously-skip-permissions`,
because a headless agent cannot answer permission prompts — the agents
only run inside a throwaway worktree, but review that choice for your
repo). Set `FACTORY_CLAUDE_BIN` to use a different binary.

### Live requirements

- Claude Code CLI installed and authenticated (`claude --version`).
- A Claude Pro or Max plan (the video runs everything inside the plan;
  no API tokens are used anywhere in this repo).
- Git, Python 3.10+, and `python3 -m http.server` for the dashboard.

## Commands

| Command | What it does |
|---|---|
| `python3 scripts/factory.py new "feature" [--dry-run]` | Start a job from a feature request |
| `python3 scripts/factory.py next [--dry-run]` | Start the next unchecked `factory/backlog.md` item |
| `python3 scripts/factory.py approve <job-id>` | Merge a `needs-human` (or `ready`) job into `main` with `--no-ff`, delete its branch and worktree |
| `python3 scripts/factory.py rework <job-id> "note" [--dry-run]` | Save a human note as `rework-<k>.md`, start a new builder, review again, decide again. Also retries `failed` jobs |
| `python3 scripts/factory.py drop <job-id>` | Abandon a job: delete its branch and worktree, keep its files |
| `python3 scripts/factory.py status [--json]` | Show every job, its phase, mode, decision and per-round verdicts |
| `python3 scripts/factory.py serve [--port 8000]` | Serve the dashboard (`dashboard` is an alias) |

Job ids accept any unique prefix (`approve 003`).

Inside Claude Code the same commands are `/factory …`, `/factory next`,
`/factory approve …`, `/factory rework …`.

## Repo layout

```
.claude/
  skills/factory/SKILL.md   The orchestrator skill (the video's bootstrap prompt, verbatim)
  agents/                   specwriter, builder, 4 reviewers, approver
factory/
  config.json               Models, MAX_RESUMES, validate commands, escalation list, claude flags
  backlog.md                Three starter items from the video
  board.example.json        Empty board template (board.json itself is gitignored)
  dashboard.html            Self-contained live board: 7 columns, per-round verdict dots, job drawer with timeline and files
  jobs/                     Runtime state, gitignored (created per job)
scripts/
  factory.py                CLI orchestrator: new / next / approve / rework / drop / status / serve
  validate_site.py          The demo site's validation gate (stdlib only)
  factory.sh                Thin wrapper for scripts/factory.py
demo-site/                  Demo target: a static course site (25 lessons)
examples/
  jobs/001-obsidian-course-unpaywall/   The video's sample job, completed
docs/ship-map.html          Interactive map of the /ship flow (open in a browser)
docs/VIDEO_MAP.md           Every part traced to a video timestamp
docs/DIAGRAMS.md            Every diagram, with timestamps
docs/diagrams/              Mermaid redraws of the video's diagrams
tests/test_factory.py       Unit, end-to-end dry-run and fake-CLI live-mode tests
tests/fake_claude.py        A stand-in `claude` binary for the live-mode tests
tests/test_gh_flow.py       Commit lint, branch names, semver bump, changelog, smoke test
tests/test_pr_status.py     The babysit/shipping decision order, verdicts, patch-id
tests/test_commitlint.py    commitlint and the offline fallback agree
tests/test_cli.py           The installer: detection, idempotence, uninstall, what the package ships
.claude/skills/             factory, ship + the delivery skills (see docs/WORKFLOW.md)
bin/cli.mjs                 The installer: `npx github:ngoluuduythai/ai-software-factory`
package.json                What the installer copies into other repos (its `files`)
.claude/ship/               Helpers the skills call (installed with them), plus upstream licenses
docs/agents/                Issue tracker, triage labels and domain-doc config for the skills
.github/                    Issue forms, PR template, CI, Deploy, Release, Claude workflows
commitlint.config.mjs       Commit rules (hook: git config core.hooksPath .githooks)
.claude/ship/gh_flow.py     Branch names, semver bump, changelog, offline commit lint
.claude/ship/pr_status.py   What a PR needs next (conflict / threads / CI / ready), patch-id
.claude/ship/labels.txt     The label vocabulary (installer, /ship and setup-github.sh)
scripts/smoke_test.py       HTTP smoke test of the demo site, local (--serve) or live
scripts/setup-github.sh     Labels, squash-only merges, Pages, production environment, branch protection
```

## The demo site and the sample job

`demo-site/` stands in for the video's real site (zazencodes.com, Vue +
Firebase), which is not public. It is a static course site with 25
lessons for the "Obsidian Agent Setup" course. Each lesson has a
`publicContent` flag (lesson text public or not) and `videoPaywalled`
(always `true`: videos stay behind purchase).

Job `001-obsidian-course-unpaywall` is the video's first job, rebuilt
here as a completed example under `examples/jobs/`: the lesson pages stop
being paywalled, only the videos stay paywalled. All four reviews pass,
and the approver still escalates — course access is on the escalation
list — exactly as in the video. Run it live yourself with:

```sh
python3 scripts/factory.py new --dry-run "Obsidian course unpaywall"
```

## Decisions (from the video, t=440s)

- **Max 2 rounds.** "Max 2 rounds" means the builder can be resumed
  twice, so a job gets at most three review rounds. Change `MAX_RESUMES`
  in `factory/config.json` if you meant two rounds total.
- **Your checkout, then worktrees.** The first version built in the same
  checkout; the final version runs each job in a git worktree at
  `.worktrees/<job-id>` on branch `factory/<job-id>`, so several jobs run
  in parallel without touching each other's files.
- **Rework.** `/factory rework` saves your note as `rework-<k>.md` and
  starts a new builder, since the original builder may belong to an
  earlier session. Within a run, each new round resumes the same builder.
- **What the approver escalates.** Anything touching Stripe, course
  access, certificates, auth, `firestore.rules`, deploy or hosting
  config, sending email, production data, or new dependencies — and any
  spec assumption that is really a business decision. (In this demo repo
  the list is adapted with `course` and `unpaywall`, because the demo
  target is itself a course site; see `factory/config.json`.)
- **Merging.** Jobs merge locally with `--no-ff` and the branch is
  deleted afterwards. Merging only runs when the main checkout is clean
  and on main; `factory/board.json` and `factory/jobs/` changes (and
  the backlog checkboxes `next` ticks) never block a merge, because the
  factory rewrites them on every run.
- **State is markdown.** The metadata feeding the dashboard is plain
  markdown files. You can read them in any editor, and future agents or
  systems can use them too. `factory/board.json` and `factory/jobs/` are
  gitignored, so job state survives branch switches and never lands in a
  commit.

## What is verbatim, what is reconstructed

- **Verbatim:** the bootstrap prompt in `.claude/skills/factory/SKILL.md`,
  read off the video frame at t=290s, including the one-sentence spec and
  the orchestrator paragraph. The decisions text (t=440s) and the job 001
  build summary (t=898s) are also quoted from the screen.
- **Reconstructed:** the seven agent files, `scripts/factory.py`, the
  dashboard code, and the job 001 spec and review texts. The video shows
  these agents working but never shows their full prompt text, so each
  file was written from the role the video describes for that agent.
- **Adapted:** the demo site and its repo conventions replace the video's
  Vue + Firebase site. See `docs/VIDEO_MAP.md` for the full mapping.

## History in one paragraph

The software factory was first described by Bob Beamer at GE in 1968: a
computer-driven programming environment with standardized tools plus
historical information for management and measurement. The 2000s added
reusable patterns, models, and frameworks; the 2010s and 2020s added real
CI/CD pipelines and GitHub Actions. The new part is automating relatively
unstructured cognitive work between defined stages — including writing all
the code — with agents.

## Cost

Subagents cost more tokens: every handoff passes context back and forth.
The video runs everything inside the Claude plan, with no API tokens.
Treat token cost as the price of the quality the loop buys, and keep the
factory small — that is the whole point of the design.

## Future ideas (from the video, t=1445s)

- Use GitHub Issues as the factory input, so anyone can submit a feature.
- Trigger the factory from Slack or other tools.
- Connect app metrics (for example Sentry) so production bugs flow into
  the factory with context.
- Keep watching after deploy: if a shipped feature breaks something, the
  factory can roll it back as part of the same loop.

## Tests

```sh
python3 -m pytest tests/ -q
```

No dependencies beyond pytest; every test runs in a throwaway git repo.
The suite covers:

- verdict and decision parsing, escalation matching, the site validator;
- dry-run end to end: escalate-then-approve, auto-merge, `next` twice in a
  row, the rework loop, rounds running out, human rework, the validation
  gate, merge conflicts, a dirty checkout, `drop`, and three jobs running
  in parallel processes against one board;
- live mode end to end against `tests/fake_claude.py`: prompt on stdin,
  per-agent models, parallel reviewers, the stdout fallback, discarding a
  specwriter's code edits, committing builder leftovers, the guardrail
  overriding an approver `MERGE`, a missing decision line, validation
  failure feeding rework, and an agent crash followed by a rework.
