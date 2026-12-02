#!/usr/bin/env bash
# Set up the current git repo for the /ship skills. Run once per repo, after
# scripts/install.sh has installed the skills. Never overwrites a file that exists.
#
#   ship-init                 labels, docs/agents/*, AGENTS.md block, commitlint + hook, .gitignore
#   ship-init --dry-run       say what it would do, change nothing
#   ship-init --no-labels     skip creating GitHub labels (no gh, or no admin rights)
#   ship-init --with-release  also add the release workflow (semver tag + notes on every push to main)
#
# It does not commit: review `git status`, then commit with /commit.
set -euo pipefail

DRY=0; LABELS=1; RELEASE=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY=1 ;; --no-labels) LABELS=0 ;; --with-release) RELEASE=1 ;;
    -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -d "$HERE/../templates" ]; then SHIP="$(cd "$HERE/.." && pwd)"; else SHIP="${CLAUDE_HOME:-$HOME/.claude}/ship"; fi
[ -d "$SHIP/templates" ] || { echo "ship-init: skills are not installed ($SHIP/templates missing). Run scripts/install.sh first." >&2; exit 1; }

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "ship-init: run it inside a git repository" >&2; exit 1; }
cd "$ROOT"
echo "Setting up $(basename "$ROOT") for /ship$([ "$DRY" = 1 ] && echo ' (dry run)')"

wrote() { echo "  + $1"; }
kept()  { echo "  = $1 (exists, left alone)"; }

put() { # put <template> <dest> [mode]: copy unless the destination exists
  local src="$SHIP/templates/$1" dest="$2"
  if [ -e "$dest" ]; then kept "$dest"; return 0; fi
  if [ "$DRY" != 1 ]; then mkdir -p "$(dirname "$dest")"; cp -- "$src" "$dest"; [ -z "${3:-}" ] || chmod "$3" "$dest"; fi
  wrote "$dest"
}

# --- 1. GitHub labels ------------------------------------------------------------
if [ "$LABELS" = 1 ]; then
  if command -v gh >/dev/null && gh auth status >/dev/null 2>&1 && gh repo view >/dev/null 2>&1; then
    while IFS='|' read -r name color description; do
      [ -z "$name" ] && continue
      [ "$DRY" = 1 ] || gh label create "$name" --color "$color" --description "$description" --force >/dev/null
    done < "$SHIP/scripts/labels.txt"
    echo "  + GitHub labels ($(grep -c '|' "$SHIP/scripts/labels.txt"))"
  else
    echo "  ! skipped labels: gh is missing, not logged in, or this repo has no GitHub remote (re-run after 'gh auth login')"
  fi
fi

# --- 2. docs/agents: the config the skills read -----------------------------------
put issue-tracker.md docs/agents/issue-tracker.md
put triage-labels.md docs/agents/triage-labels.md
put domain.md docs/agents/domain.md

if [ -e docs/agents/ship.md ]; then kept docs/agents/ship.md; else
  VALIDATION=""
  if [ -f package.json ] && grep -q '"test"' package.json; then VALIDATION="npm test"; fi
  if [ -f package.json ] && grep -q '"lint"' package.json; then VALIDATION="${VALIDATION:+$VALIDATION
}npm run lint"; fi
  if [ -f pytest.ini ] || [ -f pyproject.toml ] || [ -d tests ]; then VALIDATION="${VALIDATION:+$VALIDATION
}python3 -m pytest -q"; fi
  if [ -f Makefile ] && grep -qE '^test:' Makefile; then VALIDATION="${VALIDATION:+$VALIDATION
}make test"; fi
  if [ -f go.mod ]; then VALIDATION="${VALIDATION:+$VALIDATION
}go test ./..."; fi
  if [ -f Cargo.toml ]; then VALIDATION="${VALIDATION:+$VALIDATION
}cargo test"; fi
  [ -n "$VALIDATION" ] || VALIDATION="# TODO: put this repo's test, lint and build commands here, one per line"
  DEPLOY_WF=$(find .github/workflows -maxdepth 1 -name 'deploy*.y*ml' 2>/dev/null | head -1 || true)
  if [ -n "$DEPLOY_WF" ]; then PROD="Environment: <name of the GitHub Actions environment>. Deploy workflow: $(basename "$DEPLOY_WF"). Live URL: <url>.
Smoke test: <command that checks the live site>."
  else PROD="None configured: there is nothing to deploy, so /deploy stops after /shipping. Describe the environment, workflow and live URL here when there is one."; fi
  if [ "$DRY" != 1 ]; then
    mkdir -p docs/agents
    cat > docs/agents/ship.md <<EOF
# /ship per-repo configuration

Read by \`/feature\`, \`/test\`, \`/pr-review\`, \`/shipping\` and \`/deploy\`. Edit it to fit
this repo. \`ship-init\` wrote a first draft from what it found.

## Validation

Commands that must pass before a PR opens and before it lands. One per line.

\`\`\`bash
$VALIDATION
\`\`\`

## Escalation

A change that touches any of these needs a human "yes" before it lands (label it
\`risk:escalation\`): billing or payments, auth, secrets, deploy or hosting config,
sending email, production data, a new dependency, any business decision.

## Production

$PROD
EOF
  fi
  wrote docs/agents/ship.md
fi

# --- 3. AGENTS.md / CLAUDE.md: tell Claude where the config is --------------------
# shellcheck disable=SC2016  # backticks are literal markdown
BLOCK='## Agent skills

### Issue tracker

GitHub Issues on this repo, via `gh`, with native sub-issues and blocking. See `docs/agents/issue-tracker.md`.

### Triage labels

Canonical defaults (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`) plus `in-progress` and `risk:escalation`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root, created when first needed. See `docs/agents/domain.md`.

### Ship

Validation commands, escalation list and production environment for `/ship`. See `docs/agents/ship.md`.
Commits and PR titles are Conventional Commits (commitlint, hook in `.githooks/`).'
TARGET=""
for f in CLAUDE.md AGENTS.md; do [ -f "$f" ] && { TARGET="$f"; break; }; done
if [ -n "$TARGET" ] && grep -q '^## Agent skills' "$TARGET"; then
  kept "$TARGET (## Agent skills block)"
else
  if [ "$DRY" != 1 ]; then
    if [ -z "$TARGET" ]; then
      printf '# AGENTS.md\n\n%s\n' "$BLOCK" > AGENTS.md; printf '@AGENTS.md\n' > CLAUDE.md
    else printf '\n%s\n' "$BLOCK" >> "$TARGET"; fi
  fi
  wrote "${TARGET:-AGENTS.md + CLAUDE.md} (## Agent skills)"
fi

# --- 4. Conventional Commits: commitlint config + git hook ------------------------
put commitlint.config.mjs commitlint.config.mjs
put commit-msg .githooks/commit-msg 755
CURRENT_HOOKS="$(git config --get core.hooksPath || true)"
if [ -z "$CURRENT_HOOKS" ]; then
  [ "$DRY" = 1 ] || git config core.hooksPath .githooks
  wrote "git config core.hooksPath .githooks"
elif [ "$CURRENT_HOOKS" != ".githooks" ]; then
  echo "  ! core.hooksPath is already '$CURRENT_HOOKS'; add the commit-msg hook there yourself"
fi

# --- 5. optional: release workflow ---------------------------------------------
if [ "$RELEASE" = 1 ]; then
  put release.yml .github/workflows/release.yml
  [ -e scripts/gh_flow.py ] || { [ "$DRY" = 1 ] || { mkdir -p scripts; cp "$SHIP/scripts/gh_flow.py" scripts/gh_flow.py; }; wrote scripts/gh_flow.py; }
fi

# --- 6. .gitignore ---------------------------------------------------------------
for entry in .ship/ .worktrees/; do
  if ! grep -qxF "$entry" .gitignore 2>/dev/null; then
    [ "$DRY" = 1 ] || printf '%s\n' "$entry" >> .gitignore
    wrote ".gitignore: $entry"
  fi
done

cat <<EOF

Done. Nothing was committed. Next:
  1. Open docs/agents/ship.md and check the validation commands.
  2. git status, then commit the new files (feat/chore: they pass commitlint).
  3. In Claude Code:  /ship <what you want built>
Production deploys, branch protection and a CI workflow are repo-specific: add them yourself
(or see docs/WORKFLOW.md in ai-software-factory for the ones this skill set was built with).
EOF
