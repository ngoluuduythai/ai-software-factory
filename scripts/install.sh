#!/usr/bin/env bash
# Install the /ship skill set once, for every repo on this machine.
#
#   scripts/install.sh                run from a clone: install into ~/.claude
#   curl -fsSL https://raw.githubusercontent.com/ngoluuduythai/ai-software-factory/main/scripts/install.sh | bash
#                                     run without a clone: it fetches the repo itself
#   scripts/install.sh --dry-run      show what would change, change nothing
#   scripts/install.sh --uninstall    remove everything this script installed
#
# Options:  --ref <branch|tag>   fetch this ref when there is no clone (default: main)
#           --no-agents          do not install the reviewer/builder subagents
# Environment: CLAUDE_HOME (default ~/.claude), SHIP_REPO (clone URL).
#
# Installs:  <CLAUDE_HOME>/skills/<skill>/        the delivery skills (not /factory)
#            <CLAUDE_HOME>/agents/*.md            builder, reviewers, approver, specwriter
#            <CLAUDE_HOME>/ship/scripts/*.py      helpers the skills call
#            <CLAUDE_HOME>/ship/templates/        what `ship-init` writes into a repo
#            <CLAUDE_HOME>/ship/bin/ship-init     per-repo setup (run once in each repo)
# Anything of yours at the same path is moved to <CLAUDE_HOME>/ship/backup/ first.
set -euo pipefail

DRY=0; UNINSTALL=0; AGENTS=1; REF="${SHIP_REF:-main}"
REPO_URL="${SHIP_REPO:-https://github.com/ngoluuduythai/ai-software-factory}"
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --no-agents) AGENTS=0 ;;
    --ref) shift; REF="${1:?--ref needs a value}" ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

CLAUDE_HOME="${CLAUDE_HOME:-$HOME/.claude}"
SHIP="$CLAUDE_HOME/ship"
MANIFEST="$SHIP/manifest.txt"
STAMP=$(date +%Y%m%d-%H%M%S)

say() { printf '%s\n' "$*"; }
do_() { if [ "$DRY" = 1 ]; then printf 'would: %s\n' "$*"; else "$@"; fi; }

# --- uninstall -------------------------------------------------------------------
if [ "$UNINSTALL" = 1 ]; then
  [ -f "$MANIFEST" ] || { say "Nothing installed (no $MANIFEST)."; exit 0; }
  while IFS= read -r path; do
    [ -n "$path" ] || continue
    case "$path" in "$CLAUDE_HOME"/*) ;; *) echo "refusing to remove outside $CLAUDE_HOME: $path" >&2; continue ;; esac
    if [ -e "$path" ]; then do_ rm -rf -- "$path"; say "removed $path"; fi
  done < "$MANIFEST"
  do_ rm -f -- "$MANIFEST" "$SHIP/VERSION"
  [ "$DRY" = 1 ] || rmdir "$SHIP/bin" "$SHIP/scripts" "$SHIP/templates" "$SHIP" 2>/dev/null || true
  say "Uninstalled. Backups of anything it replaced (if any) are in $SHIP/backup/."
  exit 0
fi

# --- find the source: this clone, or fetch one -----------------------------------
SELF_DIR=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
  SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi
if [ -n "$SELF_DIR" ] && [ -d "$SELF_DIR/../.claude/skills/ship" ]; then
  SRC="$(cd "$SELF_DIR/.." && pwd)"
else
  command -v git >/dev/null || { echo "git is required to fetch $REPO_URL" >&2; exit 1; }
  TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
  say "Fetching $REPO_URL ($REF) ..."
  git clone --quiet --depth 1 --branch "$REF" "$REPO_URL" "$TMP/src"
  SRC="$TMP/src"
fi
VERSION_STR="$(git -C "$SRC" rev-parse --short HEAD 2>/dev/null || echo unknown) ($(date +%Y-%m-%d))"
say "Installing the /ship skill set into $CLAUDE_HOME"

# --- helpers ---------------------------------------------------------------------
NEW_MANIFEST="$(mktemp)"
OLD_MANIFEST_FILES=""
[ -f "$MANIFEST" ] && OLD_MANIFEST_FILES="$(cat "$MANIFEST")"

# Where installed docs should point the helper scripts.
# shellcheck disable=SC2088  # the literal ~ is intended: it is written into the skills
if [ "$CLAUDE_HOME" = "$HOME/.claude" ]; then SHIP_REF_PATH='~/.claude/ship'; else SHIP_REF_PATH="$SHIP"; fi

claim() { # claim <dest>: back up a foreign file/dir, record ownership
  local dest="$1"
  if [ -e "$dest" ] && ! printf '%s\n' "$OLD_MANIFEST_FILES" | grep -qxF -- "$dest"; then
    local bk="$SHIP/backup/$STAMP${dest#"$CLAUDE_HOME"}"
    do_ mkdir -p "$(dirname "$bk")"; do_ mv -- "$dest" "$bk"
    say "  backed up your existing ${dest#"$CLAUDE_HOME"/} -> ${bk#"$CLAUDE_HOME"/}"
  fi
  printf '%s\n' "$dest" >> "$NEW_MANIFEST"
}

# Point repo-relative helper paths at the installed copies.
rewrite() { # rewrite <file>
  [ "$DRY" = 1 ] && return 0
  sed -E -i "s#scripts/(pr_status|gh_flow|smoke_test)\.py#$SHIP_REF_PATH/scripts/\1.py#g" "$1"
}

install_tree() { # install_tree <src dir> <dest dir>
  local src="$1" dest="$2"
  claim "$dest"
  do_ rm -rf -- "$dest"; do_ mkdir -p "$(dirname "$dest")"; do_ cp -R -- "$src" "$dest"
  if [ "$DRY" != 1 ]; then
    find "$dest" -name '*.md' -type f | while IFS= read -r f; do rewrite "$f"; done
  fi
}

# --- skills (everything except /factory, which needs this repo's scripts/factory.py)
for d in "$SRC"/.claude/skills/*/; do
  name="$(basename "$d")"
  case "$name" in factory|_upstream) continue ;; esac
  install_tree "${d%/}" "$CLAUDE_HOME/skills/$name"
  say "  skill  /$name"
done

# --- subagents -----------------------------------------------------------------
if [ "$AGENTS" = 1 ]; then
  do_ mkdir -p "$CLAUDE_HOME/agents"
  for f in "$SRC"/.claude/agents/*.md; do
    dest="$CLAUDE_HOME/agents/$(basename "$f")"
    claim "$dest"; do_ cp -- "$f" "$dest"; [ "$DRY" = 1 ] || rewrite "$dest"
    say "  agent  $(basename "$f" .md)"
  done
fi

# --- helper scripts, templates, per-repo init ----------------------------------
do_ mkdir -p "$SHIP/scripts" "$SHIP/templates" "$SHIP/bin"
for f in pr_status.py gh_flow.py smoke_test.py labels.txt; do
  claim "$SHIP/scripts/$f"; do_ cp -- "$SRC/scripts/$f" "$SHIP/scripts/$f"
done
[ "$DRY" = 1 ] || chmod +x "$SHIP"/scripts/*.py
for pair in \
  "commitlint.config.mjs:commitlint.config.mjs" \
  ".githooks/commit-msg:commit-msg" \
  ".github/workflows/release.yml:release.yml" \
  "docs/agents/issue-tracker.md:issue-tracker.md" \
  "docs/agents/triage-labels.md:triage-labels.md" \
  "docs/agents/domain.md:domain.md"; do
  from="${pair%%:*}"; to="${pair##*:}"
  claim "$SHIP/templates/$to"; do_ cp -- "$SRC/$from" "$SHIP/templates/$to"
done
claim "$SHIP/bin/ship-init"; do_ cp -- "$SRC/scripts/ship-init.sh" "$SHIP/bin/ship-init"
[ "$DRY" = 1 ] || chmod +x "$SHIP/bin/ship-init" "$SHIP/templates/commit-msg"
claim "$SHIP/UPSTREAM"; do_ rm -rf -- "$SHIP/UPSTREAM"; do_ cp -R -- "$SRC/.claude/skills/_upstream" "$SHIP/UPSTREAM"
claim "$SHIP/VERSION"; [ "$DRY" = 1 ] || printf '%s\n' "$VERSION_STR" > "$SHIP/VERSION"

if [ "$DRY" != 1 ]; then
  sort -u "$NEW_MANIFEST" > "$MANIFEST"
fi
rm -f "$NEW_MANIFEST"

if [ "$DRY" = 1 ]; then echo; echo "Dry run: nothing was changed."; exit 0; fi
cat <<EOF

Installed ($VERSION_STR). Restart Claude Code so it loads the new skills.

Then, once in each repo you want to use it in:
  cd <your-repo> && $SHIP_REF_PATH/bin/ship-init
and in Claude Code:  /ship <what you want built>

Update: run this installer again.   Remove: scripts/install.sh --uninstall
EOF
