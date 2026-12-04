#!/usr/bin/env python3
"""Pick the next ticket an agent can build, and print its number (or nothing).

Eligible: open, labelled `ready-for-agent`, not `in-progress` / `risk:escalation`
/ `needs-info`, and no open native "blocked by" issue. Lowest number first.
Prints nothing when work is already in flight (an `in-progress` issue exists),
so the agents run one ticket at a time.

    python3 scripts/pick_next.py [--repo owner/name]
"""
import argparse, json, subprocess, sys

SKIP = {"in-progress", "risk:escalation", "needs-info", "needs-triage", "wontfix"}


def gh(*args):
    out = subprocess.run(["gh", "api", *args], capture_output=True, text=True)
    if out.returncode:
        sys.exit(out.stderr.strip() or "gh api failed")
    return json.loads(out.stdout or "null")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=None)
    repo = ap.parse_args().repo or json.loads(subprocess.check_output(
        ["gh", "repo", "view", "--json", "nameWithOwner"]))["nameWithOwner"]

    def issues(label):
        return [i for i in gh(f"repos/{repo}/issues?state=open&labels={label}&per_page=100")
                if "pull_request" not in i]

    if issues("in-progress"):
        return  # one ticket at a time
    for i in sorted(issues("ready-for-agent"), key=lambda i: i["number"]):
        if SKIP & {l["name"] for l in i["labels"]}:
            continue
        blockers = gh(f"repos/{repo}/issues/{i['number']}/dependencies/blocked_by")
        if any(b["state"] == "open" for b in blockers):
            continue
        print(i["number"])
        return


if __name__ == "__main__":
    main()
