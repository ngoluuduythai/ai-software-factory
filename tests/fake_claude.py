#!/usr/bin/env python3
"""A stand-in for the `claude` CLI, used by the live-mode tests.

It reads the prompt from stdin like `claude -p`, works out which agent it is
from the agent definition's first heading, and writes the output file the
orchestrator asked for. Behaviour is steered by environment variables:

FAKE_CLAUDE_LOG            append one JSON line per call (agent, argv, cwd)
FAKE_SPEC_EDITS_CODE=1     the specwriter also edits code (must be discarded)
FAKE_BUILDER_COMMITS=0     the builder leaves its change uncommitted
FAKE_BUILDER_BREAKS=1      round 1 writes invalid JSON (validation must fail)
FAKE_REVIEW_FAIL_ONCE=code that reviewer asks for changes in round 1 only
FAKE_APPROVER=MERGE|ESCALATE|NONE  the approver's decision line
FAKE_FAIL_AGENT=builder    that agent exits 1
FAKE_STDOUT_ONLY=specwriter that agent prints its file instead of writing it
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROLES = {"Specwriter": "specwriter", "Builder": "builder", "Approver": "approver",
         "Security Reviewer": "review-security", "UX Reviewer": "review-ux",
         "UI Design Reviewer": "review-ui", "Code Reviewer": "review-code"}


def main() -> int:
    prompt = sys.stdin.read()
    heading = re.search(r"^# (.+)$", prompt, re.M).group(1).strip()
    agent = ROLES[heading]
    output = Path(re.search(r"Write your output file to exactly this path: (.+)$",
                            prompt, re.M).group(1).strip())
    round_match = re.search(r"round (\d+)", prompt)
    round_number = int(round_match.group(1)) if round_match else 1
    cwd = Path.cwd()
    if os.environ.get("FAKE_CLAUDE_LOG"):
        with open(os.environ["FAKE_CLAUDE_LOG"], "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"agent": agent, "argv": sys.argv[1:], "cwd": str(cwd),
                                 "round": round_number}) + "\n")
    if os.environ.get("FAKE_FAIL_AGENT") == agent:
        print("simulated crash", file=sys.stderr)
        return 1

    if agent == "specwriter":
        text = "# Spec\n\n## Feature\n\nAdd a 404 page.\n\n## Acceptance criteria\n\n- [ ] 404.html exists\n"
        if os.environ.get("FAKE_SPEC_EDITS_CODE") == "1":
            (cwd / "demo-site" / "index.html").write_text("vandalised", encoding="utf-8")
    elif agent == "builder":
        site = cwd / "demo-site"
        if os.environ.get("FAKE_BUILDER_BREAKS") == "1" and round_number == 1:
            (site / "content.json").write_text("{ not json", encoding="utf-8")
        else:
            root_commit = subprocess.run(["git", "rev-list", "--max-parents=0", "HEAD"],
                                         cwd=cwd, capture_output=True, text=True).stdout.split()[0]
            subprocess.run(["git", "checkout", root_commit, "--", "demo-site/content.json"],
                           cwd=cwd, capture_output=True)
            (site / "404.html").write_text(
                '<!DOCTYPE html>\n<html lang="en">\n<head><meta charset="utf-8">'
                "<title>Not found</title></head>\n<body><main><h1>Not found</h1>"
                '<p><a href="index.html">Home</a></p></main></body>\n</html>\n',
                encoding="utf-8")
        if os.environ.get("FAKE_BUILDER_COMMITS", "1") == "1":
            subprocess.run(["git", "add", "-A"], cwd=cwd, check=True)
            subprocess.run(["git", "-c", "user.name=fake", "-c", "user.email=f@x",
                            "commit", "-qm", "Add 404 page"], cwd=cwd, capture_output=True)
        text = f"# Build\n\n## Summary\n\nRound {round_number}.\n"
    elif agent.startswith("review-"):
        name = agent[len("review-"):]
        fail = os.environ.get("FAKE_REVIEW_FAIL_ONCE") == name and round_number == 1
        verdict = "CHANGES_REQUIRED" if fail else "PASS"
        # Echo the instruction text too: the parser must ignore it.
        text = (f"# Review\n\n## Findings\n\n- {'Blocking: fix it' if fail else 'None'}\n\n"
                "I was asked to end with VERDICT: PASS or VERDICT: CHANGES_REQUIRED.\n\n"
                f"**VERDICT: {verdict}**\n")
    else:
        choice = os.environ.get("FAKE_APPROVER", "MERGE")
        text = "# Decision\n\n" + (f"DECISION: {choice}\n" if choice != "NONE" else "Looks fine.\n")

    if os.environ.get("FAKE_STDOUT_ONLY") == agent:
        print(text)
    else:
        output.write_text(text, encoding="utf-8")
        print(f"Wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
