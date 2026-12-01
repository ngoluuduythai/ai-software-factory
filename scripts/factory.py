#!/usr/bin/env python3
"""AI Software Factory orchestrator.

Runs the loop from .claude/skills/factory/SKILL.md without an interactive
Claude Code session:

    feature -> specwriter -> builder -> validation gate -> 4 reviewers in
    parallel -> rework (at most MAX_RESUMES resumes) -> approver
    -> escalation guardrail -> MERGE into main, or ESCALATE to a human.

Two modes:

- Live mode (default): each stage runs the `claude` CLI in print mode
  (`claude -p`, prompt on stdin) with the matching agent definition from
  `.claude/agents/` prepended to the task. Every agent runs inside the
  job's git worktree, so nothing ever touches your main checkout.
- Dry-run mode (`--dry-run`): every agent is simulated. For the demo site
  the builder applies a real deterministic patch for known feature kinds
  (unpaywall, copy button, 404 page, reading time). Everything else is
  real: worktree, branch, validation, board, rounds, decision, merge.

What the orchestrator enforces itself, whatever an agent says:

- Validation gate: the repo's validation commands (`validate` in
  factory/config.json) run in the worktree after every build. A failing
  validation sends the job straight back to the builder; reviewers never
  spend tokens on a broken build.
- Read-only roles: if the specwriter, a reviewer or the approver edits
  code in the worktree, the edit is discarded and logged.
- Escalation guardrail: if the feature request, a changed path, or a
  flagged business decision in the spec matches the escalation list, the
  job escalates even when the approver said MERGE.
- Verdicts are parsed strictly: the last `VERDICT:` / `DECISION:` line
  wins, and a missing one counts as CHANGES_REQUIRED / ESCALATE.

Usage:
    python3 scripts/factory.py new "feature description" [--dry-run]
    python3 scripts/factory.py next [--dry-run]
    python3 scripts/factory.py approve <job-id>
    python3 scripts/factory.py rework <job-id> "human note" [--dry-run]
    python3 scripts/factory.py drop <job-id>
    python3 scripts/factory.py status [--json]
    python3 scripts/factory.py serve [--port 8000]

State lives in factory/board.json (written only by this script, under a
file lock, so parallel jobs are safe) and factory/jobs/<job-id>/ (one
markdown file per stage artifact). Both are gitignored.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import functools
import http.server
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Phases, in board order. `ready` is the short gap between a MERGE decision
# and the merge itself; `dropped` jobs are kept on the board for history.
PHASES = ("spec", "build", "review", "approve", "ready", "needs-human",
          "failed", "merged", "dropped")
OPEN_PHASES = ("needs-human", "failed", "ready")

VERDICT_RE = re.compile(r"^VERDICT:\s*(PASS|CHANGES_REQUIRED)\s*$")
DECISION_RE = re.compile(r"^DECISION:\s*(MERGE|ESCALATE)\s*$")
BUSINESS_DECISION_RE = re.compile(r"business decision\s*:", re.IGNORECASE)


class FactoryError(RuntimeError):
    """An error the CLI reports as `error: ...` with exit code 1."""


# --------------------------------------------------------------------------
# Paths (computed from ROOT at call time, so tests can point ROOT elsewhere)
# --------------------------------------------------------------------------

def factory_dir() -> Path:
    return ROOT / "factory"


def board_path() -> Path:
    return factory_dir() / "board.json"


def lock_path(name: str = "board") -> Path:
    return factory_dir() / f".{name}.lock"


def jobs_dir() -> Path:
    return factory_dir() / "jobs"


def job_dir(job_id: str) -> Path:
    return jobs_dir() / job_id


def backlog_path() -> Path:
    return factory_dir() / "backlog.md"


def agents_dir() -> Path:
    return ROOT / ".claude" / "agents"


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_config() -> dict:
    config = json.loads((factory_dir() / "config.json").read_text(encoding="utf-8"))
    config.setdefault("mainBranch", "main")
    config.setdefault("branchPrefix", "factory/")
    config.setdefault("worktreeDir", ".worktrees")
    config.setdefault("maxResumes", 2)
    # A job gets one first round plus one round per resume. maxRounds is
    # derived so the two settings can never disagree.
    config["maxRounds"] = int(config["maxResumes"]) + 1
    config.setdefault("reviewers", ["security", "ux", "ui", "code"])
    config.setdefault("escalateOn", [])
    config.setdefault("validate", [])
    config.setdefault("stageTimeoutSeconds", 1800)
    config.setdefault("claudeArgs", ["--dangerously-skip-permissions"])
    return config


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:50].rstrip("-") or "feature"


def run(cmd: list[str], cwd: Path | None = None, check: bool = True,
        timeout: float | None = None) -> subprocess.CompletedProcess:
    result = subprocess.run(cmd, cwd=str(cwd or ROOT), capture_output=True,
                            text=True, timeout=timeout)
    if check and result.returncode != 0:
        raise FactoryError(f"command failed ({result.returncode}): {' '.join(cmd)}\n"
                           f"{(result.stderr or result.stdout).strip()}")
    return result


def git(*args: str, cwd: Path | None = None, check: bool = True) -> str:
    return run(["git", *args], cwd=cwd, check=check).stdout.strip()


@contextlib.contextmanager
def file_lock(name: str = "board"):
    """Exclusive inter-process lock (POSIX flock; a no-op elsewhere)."""
    path = lock_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+") as handle:
        try:
            import fcntl
        except ImportError:  # pragma: no cover - Windows
            fcntl = None
        if fcntl:
            fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl:
                fcntl.flock(handle, fcntl.LOCK_UN)


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


def read_agent_definition(name: str) -> str:
    """Return an agent file with its YAML frontmatter stripped."""
    text = (agents_dir() / f"{name}.md").read_text(encoding="utf-8")
    if text.startswith("---"):
        text = text.split("---", 2)[2]
    return text.strip()


def _strip_markup(line: str) -> str:
    return line.strip().strip("*_`> ").replace("**", "").replace("`", "").strip()


def parse_verdict(text: str) -> str | None:
    """Return PASS / CHANGES_REQUIRED from the last VERDICT line, or None."""
    found = None
    for line in text.splitlines():
        match = VERDICT_RE.match(_strip_markup(line))
        if match:
            found = match.group(1)
    return found


def parse_decision(text: str) -> str | None:
    """Return MERGE / ESCALATE from the last DECISION line, or None."""
    found = None
    for line in text.splitlines():
        match = DECISION_RE.match(_strip_markup(line))
        if match:
            found = match.group(1)
    return found


def summarize_findings(text: str) -> str:
    """The first finding bullet of a review, for the board and the CLI."""
    in_findings = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            in_findings = "finding" in stripped.lower()
            continue
        if in_findings and re.match(r"^([-*]|\d+\.)\s+", stripped):
            return re.sub(r"^([-*]|\d+\.)\s+", "", stripped)[:200]
    return ""


# --------------------------------------------------------------------------
# Board (single JSON file, locked read-modify-write per job)
# --------------------------------------------------------------------------

def load_board() -> dict:
    path = board_path()
    if not path.exists():
        return {"version": 2, "jobs": []}
    return json.loads(path.read_text(encoding="utf-8"))


def save_board(board: dict) -> None:
    board["version"] = 2
    board["updated"] = now_iso()
    atomic_write(board_path(), json.dumps(board, indent=2) + "\n")


def save_job(job: dict) -> None:
    """Write one job into board.json without clobbering parallel jobs."""
    job["updated"] = now_iso()
    with file_lock():
        board = load_board()
        for index, existing in enumerate(board["jobs"]):
            if existing["id"] == job["id"]:
                board["jobs"][index] = job
                break
        else:
            board["jobs"].append(job)
        save_board(board)


def get_job(job_id: str) -> dict:
    board = load_board()
    matches = [j for j in board["jobs"] if j["id"] == job_id]
    if not matches:
        # Allow a unique prefix, e.g. `approve 003`.
        matches = [j for j in board["jobs"] if j["id"].startswith(job_id)]
    if len(matches) != 1:
        raise FactoryError(f"Unknown job id: {job_id}" if not matches else
                           f"Ambiguous job id {job_id!r}: "
                           + ", ".join(j["id"] for j in matches))
    return matches[0]


def set_phase(job: dict, phase: str, note: str = "") -> None:
    assert phase in PHASES, phase
    job["phase"] = phase
    job.setdefault("history", []).append({"at": now_iso(), "phase": phase, "note": note})
    save_job(job)


def list_job_files(job: dict) -> None:
    """Record which job files exist, so the dashboard can show them all."""
    base = job_dir(job["id"])
    if base.exists():
        job["files"] = sorted(str(p.relative_to(base)).replace(os.sep, "/")
                              for p in base.rglob("*.md"))


# --------------------------------------------------------------------------
# Job ids and backlog
# --------------------------------------------------------------------------

def next_job_number(board: dict, extra_ids: list[str] | None = None) -> int:
    ids = [job["id"] for job in board.get("jobs", [])] + list(extra_ids or [])
    numbers = [int(m.group(1)) for i in ids if (m := re.match(r"^(\d+)-", i))]
    return (max(numbers) if numbers else 0) + 1


def existing_job_ids_outside_board() -> list[str]:
    """Job ids that still exist as directories or branches (e.g. a deleted board)."""
    ids = [p.name for p in jobs_dir().glob("*") if p.is_dir()] if jobs_dir().exists() else []
    prefix = load_config()["branchPrefix"]
    out = git("branch", "--list", f"{prefix}*", "--format=%(refname:short)", check=False)
    ids += [b[len(prefix):] for b in out.splitlines() if b.startswith(prefix)]
    return ids


BACKLOG_ITEM_RE = re.compile(r"^- \[( |x|X)\] (.+?)(?:\s*<!-- job:(\S+) -->)?\s*$")


def read_backlog_items() -> list[dict]:
    items = []
    for line in backlog_path().read_text(encoding="utf-8").splitlines():
        match = BACKLOG_ITEM_RE.match(line)
        if match:
            items.append({"done": match.group(1) != " ", "text": match.group(2),
                          "job": match.group(3)})
    return items


def write_backlog_items(items: list[dict]) -> None:
    lines = backlog_path().read_text(encoding="utf-8").splitlines()
    out, index = [], 0
    for line in lines:
        if BACKLOG_ITEM_RE.match(line):
            item = items[index]
            index += 1
            suffix = f" <!-- job:{item['job']} -->" if item.get("job") else ""
            out.append(f"- [{'x' if item['done'] else ' '}] {item['text']}{suffix}")
        else:
            out.append(line)
    atomic_write(backlog_path(), "\n".join(out) + "\n")


def peek_next_backlog_item() -> str:
    for item in read_backlog_items():
        if not item["done"]:
            return item["text"]
    raise FactoryError("Backlog is empty: add an item to factory/backlog.md first.")


def mark_backlog_item_done(text: str, job_id: str | None = None) -> None:
    items = read_backlog_items()
    for item in items:
        if not item["done"] and item["text"] == text:
            item["done"] = True
            item["job"] = job_id
            break
    write_backlog_items(items)


# --------------------------------------------------------------------------
# Git checks
# --------------------------------------------------------------------------

def ignored_change_prefixes() -> tuple[str, ...]:
    # Files the factory itself rewrites never block a merge.
    worktrees = load_config()["worktreeDir"].strip("/") + "/"
    return ("factory/board.json", "factory/jobs/", "factory/backlog.md",
            "factory/.", worktrees)


def is_ignored_change(status_line: str) -> bool:
    path = status_line[3:].strip().strip('"')
    if " -> " in path:  # rename
        path = path.split(" -> ", 1)[1].strip('"')
    return path.startswith(ignored_change_prefixes())


def require_clean_tree() -> None:
    out = run(["git", "status", "--porcelain"], check=False).stdout  # unstripped
    dirty = [line for line in out.splitlines() if line.strip() and not is_ignored_change(line)]
    if dirty:
        raise FactoryError("Main checkout is not clean. Commit or stash first:\n"
                           + "\n".join(dirty))


def require_on_main() -> None:
    main = load_config()["mainBranch"]
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if branch != main:
        raise FactoryError(f"Must be on {main} to merge, currently on {branch!r}.")


def worktree_dirty_files(worktree: Path) -> list[str]:
    out = run(["git", "status", "--porcelain", "--untracked-files=all"],
              cwd=worktree, check=False).stdout  # unstripped: column 0 matters
    files = []
    for line in out.splitlines():
        path = line[3:].strip().strip('"')
        if " -> " in path:
            path = path.split(" -> ", 1)[1].strip('"')
        if path:
            files.append(path)
    return sorted(files)


def commit_leftovers(worktree: Path, message: str) -> bool:
    """Commit anything the builder left uncommitted. Returns True if it did."""
    if not worktree_dirty_files(worktree):
        return False
    git("add", "-A", cwd=worktree)
    git("-c", "user.name=AI Software Factory", "-c", "user.email=factory@localhost",
        "commit", "-q", "-m", message, cwd=worktree)
    return True


def discard_changes(worktree: Path) -> list[str]:
    """Undo edits a read-only agent made in the worktree."""
    dirty = worktree_dirty_files(worktree)
    if dirty:
        git("reset", "-q", "--hard", cwd=worktree)
        git("clean", "-qfd", cwd=worktree)
    return dirty


def changed_files(job: dict) -> list[str]:
    """Every path the job branch changes relative to where it started."""
    worktree = Path(job["worktree"])
    committed = git("diff", "--name-only", f"{job['base']}..HEAD", cwd=worktree, check=False)
    files = set(committed.splitlines()) | set(worktree_dirty_files(worktree))
    return sorted(f for f in files if f)


# --------------------------------------------------------------------------
# Escalation guardrail and validation gate
# --------------------------------------------------------------------------

def touches_escalation_area(changed: list[str], feature: str, spec_text: str = "") -> list[str]:
    """Match the escalation list against the request, changed paths and spec.

    Keywords match at a word start (so `auth` hits `auth.js` and
    `authentication`, but `email` does not hit `gmail`). Only the feature
    request and changed paths are scanned for keywords, never the spec's
    prose: spec templates mention words like "deploy" under Out of scope.
    From the spec, only an explicit `Business decision:` flag counts.
    """
    haystack = (" ".join(changed) + "\n" + feature).lower()
    hits = []
    for keyword in load_config()["escalateOn"]:
        pattern = r"(?<![a-z0-9])" + re.escape(keyword.lower())
        if re.search(pattern, haystack):
            hits.append(keyword)
    if BUSINESS_DECISION_RE.search(spec_text) and "business decision" not in hits:
        hits.append("business decision")
    return hits


def run_validation(worktree: Path) -> tuple[bool, str]:
    """Run every configured validation command in the worktree."""
    config = load_config()
    lines, ok = [], True
    for command in config["validate"]:
        argv = shlex.split(command)
        if argv and argv[0] in ("python3", "python"):
            argv[0] = sys.executable
        try:
            result = run(argv, cwd=worktree, check=False, timeout=600)
            output = (result.stdout + result.stderr).strip()
            status = "ok" if result.returncode == 0 else f"FAILED (exit {result.returncode})"
            ok = ok and result.returncode == 0
        except (OSError, subprocess.TimeoutExpired) as exc:
            output, status, ok = str(exc), "FAILED (could not run)", False
        lines.append(f"## `{command}` — {status}\n\n```\n{output[-4000:] or '(no output)'}\n```\n")
    if not config["validate"]:
        lines.append("No validation commands configured (`validate` in factory/config.json).\n")
    return ok, "\n".join(lines)


# --------------------------------------------------------------------------
# Live stage runner (Claude Code CLI)
# --------------------------------------------------------------------------

def run_claude_stage(agent: str, task: str, job: dict, output: Path) -> str:
    """Run one agent through `claude -p` inside the job worktree.

    The agent is told to write `output`. If it did not (or wrote nothing),
    its final message is saved there instead. Returns the output text.
    """
    claude = shutil.which(os.environ.get("FACTORY_CLAUDE_BIN", "claude"))
    if claude is None:
        raise FactoryError(
            "The `claude` CLI is not installed. Install Claude Code "
            "(https://claude.com/product/claude-code) and authenticate, "
            "or re-run with --dry-run to simulate the agents.")
    config = load_config()
    model = config["models"].get(agent, "sonnet")
    prompt = (f"{read_agent_definition(agent)}\n\n---\n\n# Task\n\n{task}\n\n"
              f"Write your output file to exactly this path: {output}\n")
    cmd = [claude, "-p", "--model", model, "--output-format", "text",
           "--add-dir", str(job_dir(job["id"])), *config["claudeArgs"]]
    started = time.time()
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(cmd, input=prompt, cwd=job["worktree"], capture_output=True,
                                text=True, timeout=config["stageTimeoutSeconds"])
    except subprocess.TimeoutExpired as exc:
        raise FactoryError(f"Agent {agent!r} timed out after {exc.timeout}s") from exc
    log = job_dir(job["id"]) / "logs" / f"{int(started * 1000)}-{agent}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(f"$ {' '.join(cmd)}\n\n--- stdout ---\n{result.stdout}\n"
                   f"--- stderr ---\n{result.stderr}\n", encoding="utf-8")
    if result.returncode != 0:
        raise FactoryError(f"Agent {agent!r} failed (exit {result.returncode}); see {log}:\n"
                           f"{(result.stderr or result.stdout).strip()[-1000:]}")
    if not (output.exists() and output.stat().st_mtime >= started - 1
            and output.read_text(encoding="utf-8").strip()):
        output.write_text(result.stdout, encoding="utf-8")
    return output.read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# Dry-run simulators
# --------------------------------------------------------------------------

def dry_run_spec(feature: str, job_id: str) -> str:
    return f"""# Spec — {job_id}

## Feature

{feature}

## Goal

Build the requested feature in the demo site, validated and reviewed,
following the factory loop.

## Acceptance criteria

- [ ] The feature behaves as described above.
- [ ] Existing demo-site pages still load and the paywall rules still hold:
      lesson text may be public, videos stay behind purchase.
- [ ] `demo-site/content.json` stays valid JSON.
- [ ] `python3 scripts/validate_site.py demo-site` passes.
- [ ] No unrelated files are changed.

## Out of scope

- Any feature not named in the request.
- Production data, secrets, deploy or hosting config.

## Assumptions

- The demo site in `demo-site/` is the target repo for this job.
- Dry-run mode: the builder applies a deterministic patch for known
  feature kinds only; anything else is specified here and left for a
  live builder.

## Files likely to change

- `demo-site/content.json`
- `demo-site/app.js`
- `demo-site/404.html` (only for the 404-page feature)
"""


COPY_BUTTON_JS = """
// Copy button for code blocks (factory job).
function addCopyButtons() {
  document.querySelectorAll("pre > code").forEach((block) => {
    const pre = block.parentElement;
    if (pre.querySelector(".copy-button")) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "copy-button";
    button.textContent = "Copy";
    button.setAttribute("aria-label", "Copy code to clipboard");
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(block.textContent);
        button.textContent = "Copied";
      } catch (err) {
        button.textContent = "Copy failed";
      }
      setTimeout(() => { button.textContent = "Copy"; }, 1500);
    });
    pre.insertBefore(button, block);
  });
}
document.addEventListener("lessons-rendered", addCopyButtons);
"""

NOT_FOUND_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Page not found — Obsidian Agent Setup</title>
<link rel="stylesheet" href="styles.css">
</head>
<body>
<main>
  <h1>Page not found</h1>
  <p class="lede">That page does not exist, or it moved.</p>
  <p><a href="index.html">Back to the course</a></p>
</main>
</body>
</html>
"""


def dry_run_build(feature: str, job_id: str, worktree: Path) -> tuple[str, list[str]]:
    """Apply a real deterministic patch for known demo features.

    Returns (build.md text, list of changed paths relative to the repo root).
    Every patch is idempotent, so rework rounds can re-run it safely.
    """
    lowered = feature.lower()
    changed: list[str] = []
    actions: list[str] = []
    site = worktree / "demo-site"
    content_path = site / "content.json"

    def edit_content(fn) -> None:
        content = json.loads(content_path.read_text(encoding="utf-8"))
        for lesson in content["course"]["lessons"]:
            fn(lesson)
        content_path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
        if "demo-site/content.json" not in changed:
            changed.append("demo-site/content.json")

    if "unpaywall" in lowered or "public" in lowered:
        def unpaywall(lesson: dict) -> None:
            lesson["publicContent"] = True
            lesson["videoPaywalled"] = True
        edit_content(unpaywall)
        actions.append("Set publicContent=true for every lesson in "
                       "demo-site/content.json; videos stay paywalled.")
    if "copy button" in lowered or ("copy" in lowered and "code" in lowered):
        app_js = site / "app.js"
        text = app_js.read_text(encoding="utf-8")
        if "addCopyButtons" not in text:
            app_js.write_text(text.rstrip("\n") + "\n" + COPY_BUTTON_JS, encoding="utf-8")
        changed.append("demo-site/app.js")
        actions.append("Added an accessible Copy button to every `pre > code` block "
                       "in demo-site/app.js, wired to the `lessons-rendered` event.")
    if "404" in lowered or "not found" in lowered:
        (site / "404.html").write_text(NOT_FOUND_HTML, encoding="utf-8")
        changed.append("demo-site/404.html")
        actions.append("Created demo-site/404.html in the site's existing style. Its links "
                       "are relative; the Deploy workflow adds a <base href> for the Pages path.")
    if "reading time" in lowered:
        def reading_time(lesson: dict) -> None:
            words = len(lesson.get("text", "").split())
            lesson["readingTimeMinutes"] = max(1, round(words / 200))
        edit_content(reading_time)
        actions.append("Added readingTimeMinutes (200 words per minute, at least 1) "
                       "to every lesson in demo-site/content.json.")
    if not actions:
        actions.append("Dry-run simulation only: no deterministic patch exists "
                       "for this feature kind, so no code was changed. Run the "
                       "job live for a real implementation.")

    changes = "\n".join(f"- `{path}`" for path in changed) or "- (none)"
    action_lines = "\n".join(f"- {a}" for a in actions)
    build_md = f"""# Build — {job_id}

## Summary

Dry-run build for: {feature}

{action_lines}

## Changes

{changes}

## Validation

- The orchestrator runs the validation gate after this build; see
  `validation.md` in the round directory.
- DRY RUN: no live Claude agent ran; this build was produced by the
  deterministic dry-run builder in `scripts/factory.py`.

## Notes

- Videos stay paywalled even when lesson text is made public.
- Re-run the job live (`python3 scripts/factory.py new "..."`) for a
  real Claude-built implementation.
"""
    return build_md, changed


DRY_RUN_FOCUS = {
    "security": "injection, auth, secrets, production data, dependencies",
    "ux": "the changed flow walked as a signed-out user",
    "ui": "layout, hierarchy, spacing, and consistency at desktop and phone width",
    "code": "correctness, edge cases, readability, and repo conventions",
}


def dry_run_review(reviewer: str, job_id: str, changes_required: bool = False) -> str:
    focus = DRY_RUN_FOCUS.get(reviewer, "the changed files")
    if changes_required:
        findings = ("- Blocking (simulated): rework requested to exercise the "
                    "rework loop. Re-run the build and review again.")
        verdict = "CHANGES_REQUIRED"
    else:
        findings = "- None blocking. (Dry-run simulation: no live reviewer ran.)"
        verdict = "PASS"
    return f"""# {reviewer.title()} Review — {job_id}

## Findings

{findings}

## Checks performed

- {focus}.
- Verified the changed files listed in `build.md` exist and the
  validation gate passed.

VERDICT: {verdict}
"""


# --------------------------------------------------------------------------
# The loop
# --------------------------------------------------------------------------

def stage_spec(job: dict) -> str:
    jdir = job_dir(job["id"])
    spec_path = jdir / "spec.md"
    set_phase(job, "spec", f"job created ({job['mode']})")
    if job["mode"] == "dry-run":
        spec_path.write_text(dry_run_spec(job["feature"], job["id"]), encoding="utf-8")
    else:
        run_claude_stage("specwriter", (
            f"Job id: {job['id']}\n"
            f"You are in the job's git worktree (branch {job['branch']}); inspect "
            f"the repo here. Do not change any code.\n\n"
            f"Feature request:\n\n{job['feature']}\n"), job, spec_path)
        discarded = discard_changes(Path(job["worktree"]))
        if discarded:
            note_event(job, f"specwriter edited code; discarded: {', '.join(discarded)}")
    return spec_path.read_text(encoding="utf-8")


def note_event(job: dict, note: str) -> None:
    job.setdefault("history", []).append({"at": now_iso(), "phase": job["phase"], "note": note})
    save_job(job)


def stage_build(job: dict, round_number: int, rework_context: str) -> None:
    jdir = job_dir(job["id"])
    worktree = Path(job["worktree"])
    set_phase(job, "build", f"round {round_number}")
    if job["mode"] == "dry-run":
        build_md, _ = dry_run_build(job["feature"], job["id"], worktree)
        (jdir / "build.md").write_text(build_md, encoding="utf-8")
    else:
        run_claude_stage("builder", (
            f"Job id: {job['id']} — round {round_number}.\n"
            f"Spec: {jdir / 'spec.md'}\n"
            f"Your worktree is the current directory, on branch {job['branch']}. "
            f"Implement the whole feature here, validate it, and commit it on "
            f"this branch with a short one-line message.\n"
            f"The orchestrator runs these validation commands after you: "
            f"{', '.join(load_config()['validate']) or '(none configured)'}."
            f"{rework_context}\n"), job, jdir / "build.md")
    commit_leftovers(worktree, f"factory {job['id']}: round {round_number}")
    job["changedFiles"] = changed_files(job)
    save_job(job)


def stage_review(job: dict, round_number: int, simulate_changes: bool) -> list[dict]:
    jdir = job_dir(job["id"])
    round_dir = jdir / f"round-{round_number}"
    round_dir.mkdir(parents=True, exist_ok=True)
    reviewers = load_config()["reviewers"]
    set_phase(job, "review", f"round {round_number}")

    def review(reviewer: str) -> dict:
        path = round_dir / f"review-{reviewer}.md"
        if job["mode"] == "dry-run":
            changes = simulate_changes and reviewer == "code"
            text = dry_run_review(reviewer, job["id"], changes)
            path.write_text(text, encoding="utf-8")
        else:
            text = run_claude_stage(f"review-{reviewer}", (
                f"Job id: {job['id']} — review round {round_number}.\n"
                f"Spec: {jdir / 'spec.md'}\nBuild notes: {jdir / 'build.md'}\n"
                f"Validation output: {round_dir / 'validation.md'}\n"
                f"Your worktree is the current directory, on branch {job['branch']}. "
                f"Review the diff with `git diff {job['base']}..HEAD`. Do not edit "
                f"code. Changed files: {', '.join(job.get('changedFiles', [])) or '(none)'}.\n"
                f"End your file with exactly one line: VERDICT: PASS or "
                f"VERDICT: CHANGES_REQUIRED.\n"), job, path)
        verdict = parse_verdict(text)
        return {"reviewer": reviewer, "verdict": verdict or "CHANGES_REQUIRED",
                "notes": summarize_findings(text) if verdict else "No VERDICT line found."}

    if job["mode"] == "dry-run":
        results = [review(r) for r in reviewers]
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(reviewers)) as pool:
            results = list(pool.map(review, reviewers))
        discarded = discard_changes(Path(job["worktree"]))
        if discarded:
            note_event(job, f"a reviewer edited code; discarded: {', '.join(discarded)}")
    return results


def rework_context_for(job: dict, round_number: int, human_notes: list[Path]) -> str:
    """The findings the builder must fix, as file paths plus a summary."""
    lines = []
    if round_number > 1 or human_notes:
        prev = job["rounds"][-1] if job.get("rounds") else None
        if prev:
            round_dir = job_dir(job["id"]) / f"round-{prev['round']}"
            for review in prev["reviews"]:
                if review["verdict"] != "PASS":
                    name = ("validation.md" if review["reviewer"] == "validation"
                            else f"review-{review['reviewer']}.md")
                    lines.append(f"- {review['reviewer']}: {review['notes']} "
                                 f"(full text: {round_dir / name})")
        for note in human_notes:
            lines.append(f"- human rework note: {note}")
    if not lines:
        return ""
    return ("\n\nThis is a rework round. Fix every finding below, then update "
            "build.md:\n" + "\n".join(lines))


def run_rounds(job: dict, rounds_allowed: int, simulate_rework: int,
               human_notes: list[Path] | None = None) -> bool:
    """Build, validate and review until every check passes. True on success."""
    human_notes = human_notes or []
    worktree = Path(job["worktree"])
    first = len(job.get("rounds", [])) + 1
    for round_number in range(first, first + rounds_allowed):
        context = rework_context_for(job, round_number,
                                     human_notes if round_number == first else [])
        stage_build(job, round_number, context)

        round_dir = job_dir(job["id"]) / f"round-{round_number}"
        round_dir.mkdir(parents=True, exist_ok=True)
        ok, report = run_validation(worktree)
        (round_dir / "validation.md").write_text(
            f"# Validation — {job['id']} round {round_number}\n\n{report}\n"
            f"RESULT: {'PASS' if ok else 'FAIL'}\n", encoding="utf-8")
        if ok:
            simulate = (round_number - first) < simulate_rework
            reviews = stage_review(job, round_number, simulate)
        else:
            reviews = [{"reviewer": "validation", "verdict": "CHANGES_REQUIRED",
                        "notes": "Validation failed; reviewers skipped. See validation.md."}]
        job.setdefault("rounds", []).append({"round": round_number, "reviews": reviews})
        list_job_files(job)
        save_job(job)
        if all(r["verdict"] == "PASS" for r in reviews):
            return True
    return False


def stage_approve(job: dict) -> str:
    jdir = job_dir(job["id"])
    set_phase(job, "approve")
    spec_text = (jdir / "spec.md").read_text(encoding="utf-8") if (jdir / "spec.md").exists() else ""
    hits = touches_escalation_area(job.get("changedFiles", []), job["feature"], spec_text)
    decision_path = jdir / "decision.md"
    if job["mode"] == "dry-run":
        decision = "ESCALATE" if hits else "MERGE"
        reasons = ("Touches an escalation area: " + ", ".join(hits) + "."
                   if hits else "All reviews passed and the change touches no escalation area.")
        checklist = ("- Confirm the change to " + ", ".join(hits) + " is intended before merging.\n"
                     if hits else "- None.\n")
        decision_path.write_text(
            f"# Decision — {job['id']}\n\nDECISION: {decision}\n\n## Reasons\n\n{reasons}\n\n"
            f"## Human checklist\n\n{checklist}", encoding="utf-8")
    else:
        rounds = len(job.get("rounds", []))
        text = run_claude_stage("approver", (
            f"Job id: {job['id']}.\nJob directory: {jdir} (spec.md, build.md, "
            f"round-1 .. round-{rounds} with validation.md and review-*.md).\n"
            f"Your worktree is the current directory, on branch {job['branch']}; "
            f"the diff is `git diff {job['base']}..HEAD`. Do not edit code.\n"
            f"Changed files: {', '.join(job.get('changedFiles', [])) or '(none)'}.\n"
            f"Write decision.md with exactly one line DECISION: MERGE or "
            f"DECISION: ESCALATE, then your reasons and a human checklist.\n"),
            job, decision_path)
        discard_changes(Path(job["worktree"]))
        parsed = parse_decision(text)
        decision = parsed or "ESCALATE"
        guard = []
        if parsed is None:
            guard.append("the approver wrote no DECISION line")
        if decision == "MERGE" and hits:
            decision = "ESCALATE"
            guard.append("the job touches an escalation area: " + ", ".join(hits))
        if guard:
            with decision_path.open("a", encoding="utf-8") as fh:
                fh.write("\n\n## Orchestrator guardrail\n\nOverridden to "
                         f"DECISION: ESCALATE because {'; '.join(guard)}.\n\n"
                         "DECISION: ESCALATE\n")
    job["decision"] = decision
    job["escalationHits"] = hits
    list_job_files(job)
    save_job(job)
    return decision


def finish(job: dict, decision: str) -> dict:
    if decision == "MERGE":
        set_phase(job, "ready", "approver: MERGE")
        try:
            merge_job(job)
        except FactoryError as exc:
            job["mergeError"] = str(exc)
            set_phase(job, "needs-human", "auto-merge failed: " + str(exc).splitlines()[0])
    else:
        set_phase(job, "needs-human", "approver: ESCALATE")
    return job


def escalate_exhausted(job: dict) -> dict:
    config = load_config()
    last = job["rounds"][-1]
    failing = [r for r in last["reviews"] if r["verdict"] != "PASS"]
    (job_dir(job["id"]) / "decision.md").write_text(
        f"# Decision — {job['id']}\n\nDECISION: ESCALATE\n\n## Reasons\n\n"
        f"Round {last['round']} still has CHANGES_REQUIRED findings, and "
        f"MAX_RESUMES ({config['maxResumes']}) is exhausted.\n\n"
        + "".join(f"- {r['reviewer']}: {r['notes']}\n" for r in failing)
        + f"\n## Human checklist\n\n- Read the round-{last['round']} findings.\n"
        f"- Rework with `python3 scripts/factory.py rework {job['id']} \"note\"`, "
        f"or drop the job with `python3 scripts/factory.py drop {job['id']}`.\n",
        encoding="utf-8")
    job["decision"] = "ESCALATE"
    list_job_files(job)
    set_phase(job, "needs-human", "rounds exhausted")
    return job


def drive(job: dict, simulate_rework: int = 0, human_notes: list[Path] | None = None,
          with_spec: bool = True) -> dict:
    """Run the job from spec (or from a rework) to a decision. Never raises
    for agent failures: the job moves to `failed` with the error instead."""
    try:
        if with_spec:
            stage_spec(job)
        rounds_allowed = load_config()["maxRounds"]
        if not run_rounds(job, rounds_allowed, simulate_rework, human_notes):
            return escalate_exhausted(job)
        return finish(job, stage_approve(job))
    except Exception as exc:  # noqa: BLE001 - a job must never be left mid-phase
        job["error"] = str(exc) if isinstance(exc, FactoryError) else f"{type(exc).__name__}: {exc}"
        list_job_files(job)
        set_phase(job, "failed", str(exc).splitlines()[0][:200])
        return job


def create_job(feature: str, dry_run: bool, simulate_rework: int = 0,
               claim_backlog: bool = False) -> dict:
    """Allocate an id, create the worktree, and run the whole loop."""
    config = load_config()
    feature = feature.strip()
    if not feature:
        raise FactoryError("The feature description is empty.")
    main = config["mainBranch"]
    if not git("rev-parse", "--verify", "--quiet", f"refs/heads/{main}", check=False):
        raise FactoryError(f"Branch {main!r} does not exist; set mainBranch in factory/config.json.")
    with file_lock():
        if claim_backlog:
            feature = peek_next_backlog_item()
        board = load_board()
        number = next_job_number(board, existing_job_ids_outside_board())
        job_id = f"{number:03d}-{slugify(feature)}"
        branch = f"{config['branchPrefix']}{job_id}"
        worktree = ROOT / config["worktreeDir"] / job_id
        base = git("rev-parse", main)
        git("worktree", "add", "-q", "-b", branch, str(worktree), base)
        job = {
            "id": job_id, "title": feature, "feature": feature,
            "mode": "dry-run" if dry_run else "live",
            "phase": "spec", "branch": branch, "base": base, "worktree": str(worktree),
            "rounds": [], "changedFiles": [], "decision": None, "files": [],
            "history": [],
            "created": now_iso(), "updated": now_iso(),
        }
        board["jobs"].append(job)
        save_board(board)
        if claim_backlog:
            mark_backlog_item_done(feature, job_id)
    job_dir(job_id).mkdir(parents=True, exist_ok=True)
    return drive(job, simulate_rework)


def merge_job(job: dict) -> None:
    """Merge a job branch into main with --no-ff and delete branch + worktree."""
    with file_lock("merge"):
        require_on_main()
        require_clean_tree()
        worktree = Path(job["worktree"])
        if worktree.exists():
            commit_leftovers(worktree, f"factory {job['id']}: final changes")
        result = run(["git", "merge", "--no-ff", job["branch"], "-m",
                      f"Merge factory {job['id']}: {job['title']}"], check=False)
        if result.returncode != 0:
            run(["git", "merge", "--abort"], check=False)
            raise FactoryError(f"Merge of {job['branch']} failed and was aborted:\n"
                               f"{(result.stdout + result.stderr).strip()}")
        if worktree.exists():
            git("worktree", "remove", "--force", str(worktree))
        git("branch", "-d", job["branch"])
        job["mergedCommit"] = git("rev-parse", "HEAD")
        job.pop("mergeError", None)
        set_phase(job, "merged")


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def print_job(job: dict) -> None:
    print(f"Job {job['id']}: phase={job['phase']} decision={job.get('decision')}")
    if job["phase"] == "needs-human":
        print(f"  waiting on you: python3 scripts/factory.py approve {job['id']}")
        print(f"              or: python3 scripts/factory.py rework {job['id']} \"note\"")
    if job["phase"] == "failed":
        print(f"  error: {job.get('error', '').splitlines()[0] if job.get('error') else '?'}")
        print(f"  retry with: python3 scripts/factory.py rework {job['id']} \"note\"")


def cmd_new(args: argparse.Namespace) -> int:
    job = create_job(args.feature, args.dry_run, args.simulate_rework)
    print_job(job)
    return 0 if job["phase"] != "failed" else 1


def cmd_next(args: argparse.Namespace) -> int:
    # The item is claimed under the board lock inside create_job, so two
    # parallel `next` runs never take the same item.
    print(f"Next backlog item: {peek_next_backlog_item()}")
    job = create_job("(backlog)", args.dry_run, args.simulate_rework, claim_backlog=True)
    print_job(job)
    return 0 if job["phase"] != "failed" else 1


def cmd_approve(args: argparse.Namespace) -> int:
    job = get_job(args.job_id)
    if job["phase"] not in ("needs-human", "ready"):
        raise FactoryError(f"Job {job['id']} is in phase {job['phase']!r}; only "
                           "needs-human or ready jobs can be approved.")
    job.setdefault("history", []).append({"at": now_iso(), "phase": job["phase"],
                                          "note": "approved by a human"})
    merge_job(job)
    print(f"Job {job['id']} merged into {load_config()['mainBranch']}.")
    return 0


def cmd_rework(args: argparse.Namespace) -> int:
    job = get_job(args.job_id)
    if job["phase"] not in OPEN_PHASES:
        raise FactoryError(f"Job {job['id']} is in phase {job['phase']!r}; only "
                           "needs-human, failed or ready jobs can be reworked.")
    if not Path(job["worktree"]).exists():
        raise FactoryError(f"The worktree for {job['id']} is gone; start a new job instead.")
    jdir = job_dir(job["id"])
    jdir.mkdir(parents=True, exist_ok=True)
    k = len(list(jdir.glob("rework-*.md"))) + 1
    note_path = jdir / f"rework-{k}.md"
    note_path.write_text(f"# Rework note {k} — {job['id']}\n\n{args.note}\n", encoding="utf-8")
    if args.dry_run:
        job["mode"] = "dry-run"
    job.pop("error", None)
    job["decision"] = None
    print(f"Saved {note_path.relative_to(ROOT)}; starting a new builder.")
    needs_spec = not (jdir / "spec.md").exists()
    job = drive(job, args.simulate_rework, [note_path], with_spec=needs_spec)
    print_job(job)
    return 0 if job["phase"] != "failed" else 1


def cmd_drop(args: argparse.Namespace) -> int:
    job = get_job(args.job_id)
    if job["phase"] in ("merged", "dropped"):
        raise FactoryError(f"Job {job['id']} is already {job['phase']}.")
    worktree = Path(job["worktree"])
    if worktree.exists():
        git("worktree", "remove", "--force", str(worktree))
    git("branch", "-D", job["branch"], check=False)
    set_phase(job, "dropped", "dropped by a human")
    print(f"Job {job['id']} dropped; its branch and worktree are deleted. "
          f"Job files stay in factory/jobs/{job['id']}/.")
    return 0


def round_summary(job: dict) -> str:
    return " ".join(
        "".join("P" if r["verdict"] == "PASS" else ("V" if r["reviewer"] == "validation" else "C")
                for r in rnd["reviews"])
        for rnd in job.get("rounds", []))


def cmd_status(args: argparse.Namespace) -> int:
    board = load_board()
    if args.json:
        print(json.dumps(board, indent=2))
        return 0
    if not board["jobs"]:
        print('No jobs yet. Run: python3 scripts/factory.py new "feature" --dry-run')
        return 0
    width = max(len(j["id"]) for j in board["jobs"]) + 2
    print(f"{'ID':<{width}} {'PHASE':<12} {'MODE':<8} {'DECISION':<9} ROUNDS (P pass, C changes, V validation)")
    for job in board["jobs"]:
        print(f"{job['id']:<{width}} {job['phase']:<12} {job.get('mode', 'live'):<8} "
              f"{str(job.get('decision') or '-'):<9} {round_summary(job)}")
    waiting = [j for j in board["jobs"] if j["phase"] in ("needs-human", "failed")]
    if waiting:
        print(f"\nWaiting on a human: {', '.join(j['id'] for j in waiting)}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(factory_dir()))
    with http.server.ThreadingHTTPServer((args.host, args.port), handler) as server:
        print(f"Dashboard: http://{args.host}:{args.port}/dashboard.html  (Ctrl+C to stop)")
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI Software Factory orchestrator")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_run_flags(p: argparse.ArgumentParser) -> None:
        p.add_argument("--dry-run", action="store_true",
                       help="simulate the agents (no Claude calls)")
        p.add_argument("--simulate-rework", type=int, default=0, metavar="N",
                       help="dry-run only: the code reviewer asks for changes in the first N rounds")

    p_new = sub.add_parser("new", help="start a job from a feature description")
    p_new.add_argument("feature")
    add_run_flags(p_new)
    p_new.set_defaults(func=cmd_new)

    p_next = sub.add_parser("next", help="start the next backlog item")
    add_run_flags(p_next)
    p_next.set_defaults(func=cmd_next)

    p_approve = sub.add_parser("approve", help="merge a needs-human job into main")
    p_approve.add_argument("job_id")
    p_approve.set_defaults(func=cmd_approve)

    p_rework = sub.add_parser("rework", help="save a human note and run new build rounds")
    p_rework.add_argument("job_id")
    p_rework.add_argument("note")
    add_run_flags(p_rework)
    p_rework.set_defaults(func=cmd_rework)

    p_drop = sub.add_parser("drop", help="abandon a job: delete its branch and worktree")
    p_drop.add_argument("job_id")
    p_drop.set_defaults(func=cmd_drop)

    p_status = sub.add_parser("status", help="show all jobs")
    p_status.add_argument("--json", action="store_true")
    p_status.set_defaults(func=cmd_status)

    for name in ("serve", "dashboard"):
        p_serve = sub.add_parser(name, help="serve the dashboard")
        p_serve.add_argument("--port", type=int, default=8000)
        p_serve.add_argument("--host", default="127.0.0.1")
        p_serve.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    if getattr(args, "simulate_rework", 0) and not args.dry_run:
        parser.error("--simulate-rework only works with --dry-run")
    try:
        return args.func(args)
    except FactoryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
