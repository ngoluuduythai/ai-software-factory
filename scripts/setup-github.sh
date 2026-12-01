#!/usr/bin/env bash
# One-time (idempotent) GitHub setup for the /ship delivery workflow.
#
#   scripts/setup-github.sh             labels, merge settings, Pages, local commit hook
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

# --- Labels: GitHub is the workflow's state machine --------------------------
while IFS='|' read -r name color description; do
  [ -z "$name" ] && continue
  run gh label create "$name" --color "$color" --description "$description" --force >/dev/null
  echo "  label $name"
done <<'LABELS'
type:feature|1d76db|New behaviour
type:bug|d73a4a|Something is broken
type:chore|cfd3d7|Maintenance
type:docs|0075ca|Documentation only
status:ready|0e8a16|Clarified, acceptance criteria agreed: can be implemented
status:in-progress|fbca04|Being implemented on a branch
status:in-review|5319e7|PR open and under review/test
status:needs-human|e99695|Blocked on a human decision
status:deployed|0e8a16|Merged and live
risk:escalation|b60205|Touches the escalation list: a human must approve the merge
claude:implement|7057ff|Ask Claude (GitHub Action) to implement this issue
claude:review|7057ff|Ask Claude (GitHub Action) to review this PR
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

# --- Branch protection (opt-in) ----------------------------------------------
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
echo "  git hook: commit-msg lints Conventional Commits"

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
