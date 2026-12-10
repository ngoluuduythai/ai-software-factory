"""Tests for .claude/ship/pr_status.py: the babysit/shipping decision order, offline."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude" / "ship"))

import pr_status  # noqa: E402

HEAD = "a" * 40


def pr(**overrides):
    base = {
        "number": 7, "url": "https://github.com/o/r/pull/7", "state": "OPEN", "mergedAt": None,
        "isDraft": False, "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN",
        "reviewDecision": None, "headRefOid": HEAD, "headRefName": "feat/7-x",
        "baseRefName": "main", "comments": [],
        "statusCheckRollup": [
            {"__typename": "CheckRun", "name": "Tests and site checks", "status": "COMPLETED",
             "conclusion": "SUCCESS"},
            {"__typename": "StatusContext", "context": "netlify", "state": "SUCCESS"},
        ],
    }
    base.update(overrides)
    return base


def thread(path="demo-site/app.js", line=12):
    return pr_status.Thread(path, line, "reviewer", "Escape this value", "https://x")


def run(name, conclusion=None, status="COMPLETED"):
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion}


def test_ready_when_everything_is_clean():
    status = pr_status.assess(pr(), [])
    assert status.state == "ready"
    assert "shipping" in status.next_step.lower()
    assert pr_status.EXIT.get(status.state, 10) == 0


@pytest.mark.parametrize("overrides, state", [
    ({"state": "MERGED", "mergedAt": "2026-12-01T00:00:00Z"}, "merged"),
    ({"state": "CLOSED"}, "closed"),
    ({"mergeable": "CONFLICTING"}, "conflict"),
    ({"mergeStateStatus": "DIRTY"}, "conflict"),
    ({"statusCheckRollup": [run("ci", "FAILURE")]}, "ci-failing"),
    ({"statusCheckRollup": [run("ci", "TIMED_OUT")]}, "ci-failing"),
    ({"statusCheckRollup": [{"context": "legacy", "state": "ERROR"}]}, "ci-failing"),
    ({"statusCheckRollup": [run("ci", None, "IN_PROGRESS")]}, "ci-pending"),
    ({"statusCheckRollup": [{"context": "legacy", "state": "PENDING"}]}, "ci-pending"),
    ({"isDraft": True}, "gated"),
    ({"reviewDecision": "CHANGES_REQUESTED"}, "gated"),
    ({"statusCheckRollup": [run("lint", "SKIPPED"), run("x", "NEUTRAL")]}, "ready"),
])
def test_states(overrides, state):
    assert pr_status.assess(pr(**overrides), []).state == state


def test_order_conflict_before_threads_before_ci():
    """pstack's order: conflicts, then threads, then CI."""
    everything = pr(mergeable="CONFLICTING", statusCheckRollup=[run("ci", "FAILURE")])
    assert pr_status.assess(everything, [thread()]).state == "conflict"
    assert pr_status.assess(pr(statusCheckRollup=[run("ci", "FAILURE")]), [thread()]).state == "threads"
    failing_and_pending = pr(statusCheckRollup=[run("a", "FAILURE"), run("b", None, "QUEUED")])
    status = pr_status.assess(failing_and_pending, [])
    assert status.state == "ci-failing"
    assert status.failed == ["a"] and status.pending == ["b"]


def test_conflict_says_who_rebases_and_forbids_force_push():
    status = pr_status.assess(pr(mergeable="CONFLICTING"), [])
    assert "feat/7-x needs a rebase onto main" in status.next_step
    assert "force-push" in status.next_step


def test_parse_threads_skips_resolved_and_outdated():
    nodes = [
        {"isResolved": True, "isOutdated": False, "path": "a", "line": 1, "comments": {"nodes": []}},
        {"isResolved": False, "isOutdated": True, "path": "b", "line": 2, "comments": {"nodes": []}},
        {"isResolved": False, "isOutdated": False, "path": "c.js", "line": 3,
         "comments": {"nodes": [{"author": {"login": "bot"}, "body": "Please\n  fix", "url": "u"}]}},
    ]
    threads = pr_status.parse_threads(nodes)
    assert [(t.path, t.author, t.excerpt) for t in threads] == [("c.js", "bot", "Please fix")]


def test_verdict_is_read_from_the_newest_marked_comment():
    comments = [
        {"body": f"<!-- ship-verdict sha={'b' * 40} -->\n**Verdict: FAIL**"},
        {"body": "unrelated: PASS"},
        {"body": f"<!-- ship-verdict sha={HEAD} -->\n**Verdict: PASS+NOTES**\n- note"},
        {"body": "thanks!"},
    ]
    verdict = pr_status.assess(pr(comments=comments), []).verdict
    assert (verdict.result, verdict.current) == ("PASS+NOTES", True)
    stale = pr_status.assess(pr(comments=comments[:2]), []).verdict
    assert (stale.result, stale.current) == ("FAIL", False)
    assert pr_status.assess(pr(), []).verdict is None


def test_render_mentions_threads_and_verdict_freshness():
    comments = [{"body": f"<!-- ship-verdict sha={'c' * 40} -->\nVerdict: PASS"}]
    text = pr_status.render(pr_status.assess(pr(comments=comments), [thread()]))
    assert "[threads]" in text and "demo-site/app.js:12" in text
    assert "OLD head ccccccc" in text


def test_patch_id_is_stable_across_a_rebase(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def git(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q", "-b", "main")
    (tmp_path / "a.txt").write_text("1\n")
    git("add", "-A")
    git("commit", "-qm", "chore: base")
    git("switch", "-qc", "feat")
    (tmp_path / "b.txt").write_text("feature\n")
    git("add", "-A")
    git("commit", "-qm", "feat: add b")
    before = pr_status.patch_id("main", "feat")
    git("switch", "-q", "main")
    (tmp_path / "c.txt").write_text("unrelated\n")
    git("add", "-A")
    git("commit", "-qm", "chore: unrelated")
    git("switch", "-q", "feat")
    git("rebase", "-q", "main")
    assert pr_status.patch_id("main", "feat") == before  # same patch, new sha
    (tmp_path / "b.txt").write_text("changed\n")
    git("commit", "-qam", "fix: change b")
    assert pr_status.patch_id("main", "feat") != before
