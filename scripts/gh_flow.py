#!/usr/bin/env python3
"""Deterministic helpers for the GitHub delivery workflow (/ship and friends).

The skills in .claude/skills/ call these instead of improvising, so the same
rules hold on a laptop, in a git hook, and in CI.

Usage:
    python3 scripts/gh_flow.py lint-commit --file .git/COMMIT_EDITMSG
    python3 scripts/gh_flow.py lint-commit "feat(demo-site): add a 404 page"
    python3 scripts/gh_flow.py lint-range origin/main..HEAD
    python3 scripts/gh_flow.py lint-title "fix(factory): lock the board"
    python3 scripts/gh_flow.py branch-name --issue 12 --title "Add a 404 page" [--type feat]
    python3 scripts/gh_flow.py bump [--from v0.3.1] [--to HEAD]
    python3 scripts/gh_flow.py changelog [--from v0.3.1] [--to HEAD] [--version v0.4.0]

Commit convention: Conventional Commits 1.0 (https://www.conventionalcommits.org):

    <type>(<scope>)!: <subject>

    <body: why, wrapped at 100>

    Refs #12
    BREAKING CHANGE: <what breaks>
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

TYPES = {
    "feat": "Features",
    "fix": "Bug fixes",
    "perf": "Performance",
    "refactor": "Refactoring",
    "docs": "Documentation",
    "test": "Tests",
    "build": "Build",
    "ci": "CI",
    "style": "Style",
    "chore": "Chores",
    "revert": "Reverts",
}
HEADER_MAX = 72
BODY_LINE_MAX = 100
# Words ending in -ed/-ing that are fine as an imperative first word.
NOT_PAST_TENSE = {"embed", "speed", "shred", "bring", "string", "spring", "swing", "unembed"}
HEADER_RE = re.compile(
    r"^(?P<type>[a-z]+)(?:\((?P<scope>[^()\s]+)\))?(?P<breaking>!)?: (?P<subject>.+)$")
SCOPE_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]*$")
ISSUE_REF_RE = re.compile(r"(?:#|GH-)(\d+)")
# Messages git or GitHub write themselves are not linted.
GENERATED_RE = re.compile(r"^(Merge (branch|pull request|remote-tracking branch) |Revert \"|"
                          r"fixup! |squash! |amend! |Initial commit$)")


@dataclass
class Commit:
    type: str
    scope: str | None
    subject: str
    breaking: bool
    body: str = ""
    sha: str = ""
    issues: list[str] = field(default_factory=list)
    pr: str | None = None  # the "(#13)" GitHub appends to a squash-merge subject


# --------------------------------------------------------------------------
# Linting
# --------------------------------------------------------------------------

def strip_comments(message: str) -> str:
    """Drop the `#` lines git adds to the editor template, and the scissors."""
    lines = []
    for line in message.splitlines():
        if line.startswith("# ------------------------ >8 ------------------------"):
            break
        if not line.startswith("#"):
            lines.append(line.rstrip())
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    return "\n".join(lines)


def lint_header(header: str) -> list[str]:
    errors = []
    if len(header) > HEADER_MAX:
        errors.append(f"header is {len(header)} characters; keep it at most {HEADER_MAX}")
    match = HEADER_RE.match(header)
    if not match:
        errors.append("header must look like `type(scope): subject`, e.g. "
                      "`feat(demo-site): add a 404 page`")
        return errors
    if match["type"] not in TYPES:
        errors.append(f"unknown type {match['type']!r}; use one of: {', '.join(TYPES)}")
    if match["scope"] is not None and not SCOPE_RE.match(match["scope"]):
        errors.append(f"scope {match['scope']!r} must be lowercase, e.g. `demo-site`")
    subject = match["subject"]
    if subject != subject.strip():
        errors.append("subject has leading or trailing spaces")
    if subject.endswith("."):
        errors.append("subject must not end with a period")
    if subject[:1].isupper() and not subject[:2].isupper():  # allow acronyms: "CSP", "API"
        errors.append("subject must start lowercase (imperative mood: `add`, not `Added`/`Add`)")
    first_word = subject.split()[0].lower() if subject.split() else ""
    if re.match(r"^[a-z]{3,}(ed|ing)$", first_word) and first_word not in NOT_PAST_TENSE:
        errors.append(f"use the imperative mood: `{first_word}` reads like past tense or a gerund")
    return errors


def lint_message(message: str) -> list[str]:
    message = strip_comments(message)
    if not message:
        return ["commit message is empty"]
    lines = message.splitlines()
    header = lines[0]
    if GENERATED_RE.match(header):
        return []
    errors = lint_header(header)
    if len(lines) > 1 and lines[1].strip():
        errors.append("leave one blank line between the header and the body")
    for number, line in enumerate(lines[2:], start=3):
        if len(line) > BODY_LINE_MAX and not re.match(r"^\s*(https?://|\S+:\s*https?://)", line):
            errors.append(f"line {number} is {len(line)} characters; wrap the body at {BODY_LINE_MAX}")
    if HEADER_RE.match(header) and HEADER_RE.match(header)["breaking"]:
        if not re.search(r"^BREAKING[ -]CHANGE: .+", message, re.M):
            errors.append("a `!` breaking header needs a `BREAKING CHANGE: <what breaks>` footer")
    return errors


def parse_commit(message: str, sha: str = "") -> Commit | None:
    message = strip_comments(message)
    if not message:
        return None
    header, _, body = message.partition("\n")
    match = HEADER_RE.match(header)
    if not match or match["type"] not in TYPES:
        return None
    breaking = bool(match["breaking"]) or bool(re.search(r"^BREAKING[ -]CHANGE: ", body, re.M))
    subject, pr = match["subject"], None
    squash = re.match(r"^(?P<subject>.+?) \(#(?P<pr>\d+)\)$", subject)
    if squash:
        subject, pr = squash["subject"], squash["pr"]
    issues = sorted(set(ISSUE_REF_RE.findall(body)) - {pr}, key=int)
    return Commit(match["type"], match["scope"], subject, breaking, body.strip(), sha, issues, pr)


# --------------------------------------------------------------------------
# Git helpers
# --------------------------------------------------------------------------

def git(*args: str) -> str:
    result = subprocess.run(["git", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"error: git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def commits_in(rev_range: str) -> list[tuple[str, str]]:
    """(sha, message) pairs, oldest first, excluding merge commits."""
    out = git("log", "--no-merges", "--reverse", "--format=%H%x00%B%x1e", rev_range)
    pairs = []
    for record in out.split("\x1e"):
        record = record.strip("\n")
        if record:
            sha, _, message = record.partition("\x00")
            pairs.append((sha, message))
    return pairs


def last_tag(ref: str = "HEAD") -> str | None:
    result = subprocess.run(["git", "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", ref],
                            capture_output=True, text=True)
    return result.stdout.strip() or None if result.returncode == 0 else None


def range_from(start: str | None, end: str) -> str:
    return f"{start}..{end}" if start else end


# --------------------------------------------------------------------------
# Versioning and changelog
# --------------------------------------------------------------------------

def parse_version(tag: str) -> tuple[int, int, int]:
    match = re.match(r"^v?(\d+)\.(\d+)\.(\d+)$", tag)
    if not match:
        raise SystemExit(f"error: {tag!r} is not a vMAJOR.MINOR.PATCH tag")
    return int(match[1]), int(match[2]), int(match[3])


def next_version(current: str | None, commits: list[Commit]) -> str | None:
    """Semver bump from conventional commits. None when nothing releasable.

    While the major version is 0, a breaking change bumps the minor version
    (semver's "anything may change" phase), as most tools do.
    """
    if current is None:
        return "v0.1.0" if commits else None
    major, minor, patch = parse_version(current)
    if any(c.breaking for c in commits):
        return f"v{major}.{minor + 1}.0" if major == 0 else f"v{major + 1}.0.0"
    if any(c.type == "feat" for c in commits):
        return f"v{major}.{minor + 1}.0"
    if any(c.type in ("fix", "perf", "revert") for c in commits):
        return f"v{major}.{minor}.{patch + 1}"
    return None


def render_changelog(version: str, commits: list[Commit], repo_url: str | None = None) -> str:
    def issue_link(number: str) -> str:
        return f"[#{number}]({repo_url}/issues/{number})" if repo_url else f"#{number}"

    def line(c: Commit) -> str:
        scope = f"**{c.scope}:** " if c.scope else ""
        links = ([f"[#{c.pr}]({repo_url}/pull/{c.pr})" if repo_url else f"#{c.pr}"] if c.pr else [])
        links += [issue_link(i) for i in c.issues]
        refs = f" ({', '.join(links)})" if links else ""
        sha = f" `{c.sha[:7]}`" if c.sha else ""
        return f"- {scope}{c.subject}{refs}{sha}"

    out = [f"## {version}", ""]
    breaking = [c for c in commits if c.breaking]
    if breaking:
        out += ["### ⚠ Breaking changes", ""] + [line(c) for c in breaking] + [""]
    for type_, title in TYPES.items():
        group = [c for c in commits if c.type == type_ and not c.breaking]
        if group:
            out += [f"### {title}", ""] + [line(c) for c in group] + [""]
    if len(out) == 2:
        out += ["No user-facing changes.", ""]
    return "\n".join(out)


def repo_web_url() -> str | None:
    result = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True)
    url = result.stdout.strip()
    match = re.search(r"github\.com[:/](?P<path>[^/\s]+/[^/\s]+?)(?:\.git)?$", url)
    return f"https://github.com/{match['path']}" if match else None


# --------------------------------------------------------------------------
# Branch names
# --------------------------------------------------------------------------

def branch_name(issue: int, title: str, type_: str = "feat") -> str:
    if type_ not in TYPES:
        raise SystemExit(f"error: unknown type {type_!r}")
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    slug = slug[:40].rstrip("-") or "work"
    return f"{type_}/{issue}-{slug}"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def report(errors: list[str], label: str) -> int:
    if errors:
        print(f"✗ {label}")
        for error in errors:
            print(f"  - {error}")
        return 1
    print(f"✓ {label}")
    return 0


def cmd_lint_commit(args: argparse.Namespace) -> int:
    if args.file:
        message = Path(args.file).read_text(encoding="utf-8")
    elif args.message == "-" or args.message is None:
        message = sys.stdin.read()
    else:
        message = args.message
    header = strip_comments(message).split("\n", 1)[0]
    return report(lint_message(message), header or "(empty message)")


def cmd_lint_range(args: argparse.Namespace) -> int:
    status = 0
    commits = commits_in(args.range)
    for sha, message in commits:
        header = strip_comments(message).split("\n", 1)[0]
        status |= report(lint_message(message), f"{sha[:7]} {header}")
    if not commits:
        print(f"no commits in {args.range}")
    return status


def cmd_lint_title(args: argparse.Namespace) -> int:
    return report(lint_header(args.title.strip()), args.title)


def cmd_branch_name(args: argparse.Namespace) -> int:
    print(branch_name(args.issue, args.title, args.type))
    return 0


def _commits(args: argparse.Namespace) -> tuple[str | None, list[Commit]]:
    start = args.start or last_tag(args.end)
    parsed = [parse_commit(m, sha) for sha, m in commits_in(range_from(start, args.end))]
    return start, [c for c in parsed if c]


def cmd_bump(args: argparse.Namespace) -> int:
    start, commits = _commits(args)
    version = next_version(start, commits)
    if version is None:
        print("no releasable changes", file=sys.stderr)
        return 3
    print(version)
    return 0


def cmd_changelog(args: argparse.Namespace) -> int:
    start, commits = _commits(args)
    version = args.version or next_version(start, commits) or "Unreleased"
    print(render_changelog(version, commits, repo_web_url()))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("lint-commit", help="lint one commit message")
    p.add_argument("message", nargs="?", help="the message, or - for stdin")
    p.add_argument("--file", help="read the message from a file (git commit-msg hook)")
    p.set_defaults(func=cmd_lint_commit)

    p = sub.add_parser("lint-range", help="lint every non-merge commit in a range")
    p.add_argument("range", help="e.g. origin/main..HEAD")
    p.set_defaults(func=cmd_lint_range)

    p = sub.add_parser("lint-title", help="lint a PR title (it becomes the squash commit)")
    p.add_argument("title")
    p.set_defaults(func=cmd_lint_title)

    p = sub.add_parser("branch-name", help="branch name for an issue")
    p.add_argument("--issue", type=int, required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--type", default="feat")
    p.set_defaults(func=cmd_branch_name)

    for name, func, helptext in (("bump", cmd_bump, "next semver tag from commits"),
                                 ("changelog", cmd_changelog, "markdown release notes")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("--from", dest="start", help="start tag (default: latest v* tag)")
        p.add_argument("--to", dest="end", default="HEAD")
        if name == "changelog":
            p.add_argument("--version", help="heading to use (default: the bumped version)")
        p.set_defaults(func=func)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
