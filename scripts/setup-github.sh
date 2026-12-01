#!/usr/bin/env bash
# One-time (idempotent) GitHub setup for the /ship delivery workflow.
#
#   scripts/setup-github.sh             labels, merge settings, Pages, production environment, hook
#   scripts/setup-github.sh --protect   also protect main: PRs only, CI must pass
#   scripts/setup-github.sh --dry-run   print what would change, change nothing
#
# Needs: gh (authenticated, admin on the repo), git.
set -euo pipefail

PROTECT=0
DRY=0
for arg in "$@"; do
  case "$arg" in
    --protect) PROTECT=1 ;;
    --dry-run) DRY=1 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

run() {
  if [ "$DRY" = 1 ]; then printf 'would run:'; printf ' %q' "$@"; echo; else "$@"; fi
}

cd "$(git rev-parse --show-toplevel)"
REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner)
echo "Setting up $REPO"

# --- Labels: one state machine from triage to production -------------------
# (docs/agents/triage-labels.md; `bug` and `enhancement` are GitHub defaults)
while IFS='|' read -r name color description; do
  [ -z "$name" ] && continue
  run gh label create "$name" --color "$color" --description "$description" --force >/dev/null
  echo "  label $name"
done <<'LABELS'
bug|d73a4a|Something is broken
enhancement|a2eeef|New feature or improvement
needs-triage|fbca04|Maintainer needs to evaluate this issue
needs-info|d4c5f9|Waiting on the reporter for more information
ready-for-agent|0e8a16|Fully specified, ready for an AFK agent
ready-for-human|1d76db|Needs human implementation
wontfix|ffffff|Will not be actioned
in-progress|5319e7|Claimed: someone is building it
risk:escalation|b60205|Touches the escalation list: a human must approve landing it
claude:implement|7057ff|Ask Claude (GitHub Action) to build this ticket
claude:review|7057ff|Ask Claude (GitHub Action) for an independent verdict on this PR
LABELS

# --- Merge settings: squash only, PR title becomes the commit ----------------
run gh api -X PATCH "repos/$REPO" \
  -F allow_squash_merge=true -F allow_merge_commit=false -F allow_rebase_merge=false \
  -F delete_branch_on_merge=true -F allow_update_branch=true \
  -f squash_merge_commit_title=PR_TITLE -f squash_merge_commit_message=PR_BODY >/dev/null
echo "  merge: squash only, PR title as commit, delete merged branches"

# --- GitHub Pages, published by .github/workflows/deploy.yml -----------------
if gh api "repos/$REPO/pages" >/dev/null 2>&1; then
  run gh api -X PUT "repos/$REPO/pages" -f build_type=workflow >/dev/null
else
  run gh api -X POST "repos/$REPO/pages" -f build_type=workflow >/dev/null \
    || echo "  ! could not enable Pages (private repos need a paid plan): enable it in Settings → Pages → Source: GitHub Actions"
fi
echo "  pages: built by GitHub Actions"

# --- Production environment: deploys wait for a human -------------------------
# deploy.yml deploys through the `github-pages` environment. Required reviewers
# pause every production deploy until someone approves it in the Actions UI;
# only `main` may deploy. (Required reviewers need a public repo or a paid plan.)
ME=$(gh api user -q .id)
envfile=$(mktemp)
cat > "$envfile" <<JSON
{
  "wait_timer": 0,
  "prevent_self_review": false,
  "reviewers": [{"type": "User", "id": $ME}],
  "deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}
}
JSON
if run gh api -X PUT "repos/$REPO/environments/github-pages" --input "$envfile" >/dev/null; then
  run gh api -X POST "repos/$REPO/environments/github-pages/deployment-branch-policies" \
    -f name=main -f type=branch >/dev/null 2>&1 || true   # already there is fine
  echo "  environment github-pages: approval by you, main only"
else
  echo "  ! could not protect the github-pages environment (required reviewers need a public repo"
  echo "    or a paid plan): set it in Settings → Environments → github-pages"
fi
rm -f "$envfile"

if [ "$PROTECT" = 1 ]; then
  protection=$(mktemp)
  cat > "$protection" <<'JSON'
{
  "required_status_checks": {"strict": true, "contexts": ["Tests and site checks", "Conventional Commits"]},
  "enforce_admins": false,
  "required_pull_request_reviews": null,
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
JSON
  run gh api -X PUT "repos/$REPO/branches/main/protection" --input "$protection" >/dev/null
  rm -f "$protection"
  echo "  main: PR checks required, no force pushes"
fi

# --- Local commit hook ---------------------------------------------------------
run git config core.hooksPath .githooks
echo "  git hook: commit-msg runs commitlint"

# --- Secrets for the Claude GitHub Action (never set by this script) ----------
if ! gh secret list 2>/dev/null | grep -qE '^(CLAUDE_CODE_OAUTH_TOKEN|ANTHROPIC_API_KEY)\b'; then
  cat <<'EOF'

Next, for the Claude GitHub Action (.github/workflows/claude.yml), add ONE secret:
  claude setup-token                                 # prints a token for your Claude plan
  gh secret set CLAUDE_CODE_OAUTH_TOKEN              # paste it when asked
or, with an API key:  gh secret set ANTHROPIC_API_KEY
and install the Claude GitHub App on the repo (inside Claude Code: /install-github-app).
EOF
fi
echo "Done."
