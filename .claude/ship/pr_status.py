#!/usr/bin/env python3
"""What does this pull request need next? One answer, in a fixed order.

A small port of the decision order in pstack's `watch-pr` policy
(https://github.com/backnotprop/pstack, MIT): conflicts first, then review
threads, then CI, then the merge gates. Used by /babysit and /shipping.

Usage:
    python3 .claude/ship/pr_status.py 42                # one status pass (babysit `check` mode)
    python3 .claude/ship/pr_status.py 42 --watch        # poll until CI settles (`drive` mode)
    python3 .claude/ship/pr_status.py 42 --json
    python3 .claude/ship/pr_status.py patch-id <base> <head>   # verdict still covers the code?

States, in the order they are checked:

    merged       done
    closed       closed without merging: stop
    conflict     the branch conflicts with its base: report which branch needs a rebase, stop
    threads      unresolved review threads: answer or fix them
    ci-failing   a check failed (or GitHub refuses the merge on a failed head)
    ci-pending   checks still running: wait
    gated        draft, or a reviewer requested changes: a human's call
    ready        merge-ready. Babysitting stops here; merging is /shipping's job

Exit codes: 0 ready or merged, 10 needs action, 11 still pending, 1 closed or error.

The PASS/FAIL verdict an independent verifier posts (see /shipping) is read
from the newest PR comment carrying `<!-- ship-verdict sha=<head sha> -->`.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field

PR_FIELDS = ("number,url,state,mergedAt,isDraft,mergeable,mergeStateStatus,reviewDecision,"
             "headRefOid,headRefName,baseRefName,statusCheckRollup,comments")
FAILED_CONCLUSIONS = {"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE"}
FAILED_STATES = {"FAILURE", "ERROR"}
PENDING_STATES = {"PENDING", "EXPECTED"}
VERDICT_RE = re.compile(r"<!--\s*ship-verdict\s+sha=(?P<sha>[0-9a-f]{7,40})\s*-->", re.I)
VERDICT_LINE_RE = re.compile(r"\b(PASS\+NOTES|PASS|FAIL)\b")
EXIT = {"merged": 0, "ready": 0, "closed": 1, "ci-pending": 11}

THREADS_QUERY = """
query($owner: String!, $repo: String!, $number: Int!) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $number) {
      reviewThreads(first: 100) {
        nodes {
          isResolved
          isOutdated
          path
          line
          comments(first: 1) { nodes { author { login } body url } }
        }
      }
    }
  }
}
"""


@dataclass
class Check:
    name: str
    outcome: str  # passed | failed | pending


@dataclass
class Thread:
    path: str
    line: int | None
    author: str
    excerpt: str
    url: str


@dataclass
class Verdict:
    result: str  # PASS | PASS+NOTES | FAIL
    sha: str
    current: bool  # posted for the current head commit


@dataclass
class Status:
    state: str
    summary: str
    next_step: str
    pr: int
    url: str = ""
    head: str = ""
    head_branch: str = ""
    base_branch: str = ""
    failed: list[str] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)
    threads: list[Thread] = field(default_factory=list)
    verdict: Verdict | None = None


# --------------------------------------------------------------------------
# Pure decision logic (unit-tested without GitHub)
# --------------------------------------------------------------------------

def classify_checks(rollup: list[dict]) -> list[Check]:
    checks = []
    for item in rollup or []:
        name = item.get("name") or item.get("context") or "check"
        if item.get("__typename") == "StatusContext" or "state" in item and "status" not in item:
            state = (item.get("state") or "").upper()
            outcome = ("failed" if state in FAILED_STATES else
                       "pending" if state in PENDING_STATES or not state else "passed")
        else:
            status = (item.get("status") or "").upper()
            conclusion = (item.get("conclusion") or "").upper()
            outcome = ("pending" if status != "COMPLETED" else
                       "failed" if conclusion in FAILED_CONCLUSIONS else "passed")
        checks.append(Check(name, outcome))
    return checks


def latest_verdict(comments: list[dict], head: str) -> Verdict | None:
    for comment in reversed(comments or []):
        body = comment.get("body") or ""
        marker = VERDICT_RE.search(body)
        if not marker:
            continue
        result = VERDICT_LINE_RE.search(body[marker.end():]) or VERDICT_LINE_RE.search(body)
        if not result:
            continue
        sha = marker["sha"].lower()
        return Verdict(result.group(1), sha, bool(head) and head.lower().startswith(sha))
    return None


def assess(pr: dict, threads: list[Thread]) -> Status:
    number = pr.get("number", 0)
    base = {"pr": number, "url": pr.get("url", ""), "head": pr.get("headRefOid") or "",
            "head_branch": pr.get("headRefName", ""), "base_branch": pr.get("baseRefName", "")}
    verdict = latest_verdict(pr.get("comments", []), base["head"])

    if pr.get("state") == "MERGED" or pr.get("mergedAt"):
        return Status("merged", "Merged.", "Nothing to do.", verdict=verdict, **base)
    if pr.get("state") == "CLOSED":
        return Status("closed", "Closed without merging.", "Stop; ask the owner.",
                      verdict=verdict, **base)

    checks = classify_checks(pr.get("statusCheckRollup", []))
    failed = [c.name for c in checks if c.outcome == "failed"]
    pending = [c.name for c in checks if c.outcome == "pending"]
    common = {"failed": failed, "pending": pending, "verdict": verdict, **base}

    if pr.get("mergeable") == "CONFLICTING" or pr.get("mergeStateStatus") in ("DIRTY", "CONFLICTING"):
        return Status("conflict", f"{base['head_branch']} conflicts with {base['base_branch']}.",
                      f"Report that {base['head_branch']} needs a rebase onto "
                      f"{base['base_branch']} (and a drift sweep for moved callers), then stop. "
                      "Do not rebase or force-push.", **common)
    open_threads = list(threads)
    if open_threads:
        return Status("threads", f"{len(open_threads)} unresolved review thread(s).",
                      "Verify each comment against the code; fix real findings, push, then "
                      "reply citing the commit. Dismiss noise with a concrete disproof.",
                      threads=open_threads, **common)
    if failed:
        return Status("ci-failing", f"Failing: {', '.join(failed)}.",
                      "Read the failed logs. A flake earns one re-run; only the diff's own "
                      "failures get a commit.", **common)
    if pending:
        return Status("ci-pending", f"Waiting on: {', '.join(pending)}.",
                      "Wait for the checks.", **common)
    if pr.get("isDraft"):
        return Status("gated", "Draft PR.", "Mark it ready (`gh pr ready`) when it is.", **common)
    if pr.get("reviewDecision") == "CHANGES_REQUESTED":
        return Status("gated", "A reviewer requested changes.",
                      "Address the review, then ask the reviewer to look again.", **common)
    return Status("ready", "Merge-ready: no conflicts, no open threads, CI green.",
                  "Stop. Landing it is /shipping's job, on the owner's explicit request.",
                  **common)


# --------------------------------------------------------------------------
# GitHub access
# --------------------------------------------------------------------------

def gh_json(*args: str) -> dict:
    result = subprocess.run(["gh", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"error: gh {' '.join(args[:3])} failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


def fetch_threads(owner: str, repo: str, number: int) -> list[Thread]:
    data = gh_json("api", "graphql", "-f", f"query={THREADS_QUERY}", "-F", f"owner={owner}",
                   "-F", f"repo={repo}", "-F", f"number={number}")
    nodes = data["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
    return parse_threads(nodes)


def parse_threads(nodes: list[dict]) -> list[Thread]:
    threads = []
    for node in nodes:
        if node.get("isResolved") or node.get("isOutdated"):
            continue
        first = (node.get("comments", {}).get("nodes") or [{}])[0]
        body = " ".join((first.get("body") or "").split())
        threads.append(Thread(node.get("path") or "", node.get("line"),
                              (first.get("author") or {}).get("login", "?"),
                              body[:160], first.get("url", "")))
    return threads


def read_status(pr_ref: str) -> Status:
    pr = gh_json("pr", "view", pr_ref, "--json", PR_FIELDS)
    match = re.search(r"github\.com/([^/]+)/([^/]+)/pull/", pr.get("url", ""))
    threads = fetch_threads(match[1], match[2], pr["number"]) if match and pr["state"] == "OPEN" else []
    return assess(pr, threads)


def patch_id(base: str, head: str) -> str:
    diff = subprocess.run(["git", "diff", f"{base}...{head}"], capture_output=True, check=True)
    out = subprocess.run(["git", "patch-id", "--stable"], input=diff.stdout,
                         capture_output=True, check=True)
    return out.stdout.decode().split(" ")[0] if out.stdout else ""


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def render(status: Status) -> str:
    lines = [f"PR #{status.pr} [{status.state}] {status.summary}", f"  next: {status.next_step}"]
    for thread in status.threads:
        where = f"{thread.path}:{thread.line}" if thread.line else thread.path
        lines.append(f"  - {where} ({thread.author}): {thread.excerpt}")
    if status.verdict:
        freshness = "current head" if status.verdict.current else f"OLD head {status.verdict.sha[:7]}"
        lines.append(f"  verdict: {status.verdict.result} ({freshness})")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["patch-id"]:
        if len(argv) != 3:
            print("usage: pr_status.py patch-id <base> <head>", file=sys.stderr)
            return 2
        print(patch_id(argv[1], argv[2]))
        return 0
    parser = argparse.ArgumentParser(description="What does this PR need next?")
    parser.add_argument("pr", help="PR number, URL or branch")
    parser.add_argument("--watch", action="store_true", help="poll while CI is pending")
    parser.add_argument("--interval", type=float, default=30)
    parser.add_argument("--timeout", type=float, default=3600)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    deadline = time.monotonic() + args.timeout
    while True:
        status = read_status(args.pr)
        if not (args.watch and status.state == "ci-pending" and time.monotonic() < deadline):
            break
        if not args.json:
            print(f"… {status.summary} (next poll in {args.interval:g}s)", flush=True)
        time.sleep(args.interval)
    print(json.dumps(asdict(status), indent=2) if args.json else render(status))
    return EXIT.get(status.state, 10)


if __name__ == "__main__":
    raise SystemExit(main())
