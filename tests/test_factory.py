"""Tests for the factory orchestrator (scripts/factory.py) and the site validator.

Run from the repo root:  python3 -m pytest tests/ -q

Live mode is tested end to end with tests/fake_claude.py standing in for
the `claude` CLI, so no tokens are spent and the tests run offline.
"""
import json
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import factory as factory_mod  # noqa: E402
import validate_site  # noqa: E402

FAKE_CLAUDE = ROOT / "tests" / "fake_claude.py"


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------

def _ignore(directory, names):
    rel = Path(directory).resolve().relative_to(ROOT)
    skip = {".git", "__pycache__", ".worktrees", ".pytest_cache"}
    if rel == Path("factory"):
        skip |= {"jobs", "board.json", ".board.lock", ".merge.lock"}
    return [n for n in names if n in skip]


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True,
                          text=True).stdout.strip()


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    """A throwaway git repo with the factory tree copied in."""
    repo = tmp_path / "repo"
    shutil.copytree(ROOT, repo, ignore=_ignore)
    monkeypatch.setattr(factory_mod, "ROOT", repo)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "test@factory.local")
    git(repo, "config", "user.name", "Factory Test")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "initial")
    return repo


@pytest.fixture()
def fake_claude(tmp_path, monkeypatch):
    """Point the live runner at tests/fake_claude.py and log its calls."""
    FAKE_CLAUDE.chmod(FAKE_CLAUDE.stat().st_mode | stat.S_IXUSR)
    log = tmp_path / "claude-calls.jsonl"
    monkeypatch.setenv("FACTORY_CLAUDE_BIN", str(FAKE_CLAUDE))
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(log))
    for var in ("FAKE_SPEC_EDITS_CODE", "FAKE_BUILDER_COMMITS", "FAKE_BUILDER_BREAKS",
                "FAKE_REVIEW_FAIL_ONCE", "FAKE_APPROVER", "FAKE_FAIL_AGENT", "FAKE_STDOUT_ONLY"):
        monkeypatch.delenv(var, raising=False)

    def calls():
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text().splitlines()]
    return calls


def set_config(repo, **changes):
    path = repo / "factory" / "config.json"
    config = json.loads(path.read_text())
    config.update(changes)
    path.write_text(json.dumps(config, indent=2))
    git(repo, "commit", "-qam", "config")


def board(repo):
    return json.loads((repo / "factory" / "board.json").read_text())


# --------------------------------------------------------------------------
# Pure helpers
# --------------------------------------------------------------------------

def test_slugify():
    assert factory_mod.slugify("Obsidian Course Unpaywall!") == "obsidian-course-unpaywall"
    assert factory_mod.slugify("Add a 404 page") == "add-a-404-page"
    assert factory_mod.slugify("!!!") == "feature"
    assert not factory_mod.slugify("x " * 40).endswith("-")


def test_next_job_number():
    assert factory_mod.next_job_number({"jobs": []}) == 1
    assert factory_mod.next_job_number({"jobs": [{"id": "001-a"}, {"id": "003-c"}]}) == 4
    # Leftover job dirs or branches from a deleted board.json are respected.
    assert factory_mod.next_job_number({"jobs": []}, ["007-old"]) == 8


def test_parse_verdict_last_line_wins_and_ignores_echoes():
    text = ("End with VERDICT: PASS or VERDICT: CHANGES_REQUIRED.\n"
            "VERDICT: CHANGES_REQUIRED\n\nafter rework:\n**VERDICT: PASS**\n")
    assert factory_mod.parse_verdict(text) == "PASS"
    assert factory_mod.parse_verdict("`VERDICT: CHANGES_REQUIRED`") == "CHANGES_REQUIRED"
    assert factory_mod.parse_verdict("Looks good, VERDICT: PASS maybe") is None
    assert factory_mod.parse_verdict("") is None


def test_parse_decision():
    assert factory_mod.parse_decision("# D\n\nDECISION: MERGE\n") == "MERGE"
    assert factory_mod.parse_decision("DECISION: MERGE or DECISION: ESCALATE") is None
    assert factory_mod.parse_decision("**DECISION: ESCALATE**") == "ESCALATE"


def test_summarize_findings():
    text = "# Review\n\n## Findings\n\n- Blocking: app.js:12 leaks a token\n- other\n\nVERDICT: PASS"
    assert factory_mod.summarize_findings(text) == "Blocking: app.js:12 leaks a token"
    assert factory_mod.summarize_findings("no findings section") == ""


def test_escalation_detection(repo):
    hits = factory_mod.touches_escalation_area
    assert hits(["demo-site/content.json"], "Obsidian course unpaywall") == ["course", "unpaywall"]
    assert hits(["src/billing.py"], "change Stripe billing") == ["stripe", "billing"]
    assert hits(["demo-site/app.js"], "fix a typo") == []
    assert hits(["src/auth/login.js"], "fix login") == ["auth"]
    assert hits([], "Add authentication") == ["auth"]
    # Word-start matching: no hit inside another word.
    assert hits([], "Show a gmail icon") == []
    # Spec prose never escalates by itself ...
    assert hits(["demo-site/app.js"], "Add a 404 page", "## Out of scope\n- deploy config") == []
    # ... but an explicit business-decision flag does.
    assert hits([], "Add a 404 page", "## Assumptions\n- Business decision: price is $5") \
        == ["business decision"]


# --------------------------------------------------------------------------
# Site validator
# --------------------------------------------------------------------------

def test_validator_passes_on_demo_site():
    errors, _ = validate_site.validate(ROOT / "demo-site")
    assert errors == []


def test_validator_catches_unpaywalled_video_and_bad_html(tmp_path):
    site = tmp_path / "site"
    shutil.copytree(ROOT / "demo-site", site)
    content = json.loads((site / "content.json").read_text())
    content["course"]["lessons"][3]["videoPaywalled"] = False
    content["course"]["lessons"][4]["id"] = content["course"]["lessons"][5]["id"]
    (site / "content.json").write_text(json.dumps(content))
    (site / "broken.html").write_text("<html><body><div><p>hi</div></body></html>")
    (site / "linked.html").write_text(
        '<!DOCTYPE html><html lang="en"><head><title>x</title></head>'
        '<body><a href="missing.html">x</a></body></html>')
    errors, _ = validate_site.validate(site)
    joined = "\n".join(errors)
    assert "videoPaywalled must stay true" in joined
    assert "duplicate id" in joined
    assert "broken.html: missing <!DOCTYPE html>" in joined
    assert "</div> closes <p>" in joined
    assert "broken local reference 'missing.html'" in joined


def test_validator_cli_exit_codes(tmp_path):
    ok = subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_site.py"),
                         str(ROOT / "demo-site")], capture_output=True, text=True)
    assert ok.returncode == 0, ok.stdout
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "content.json").write_text("{nope")
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_site.py"),
                             str(bad)], capture_output=True, text=True)
    assert result.returncode == 1
    assert "not valid JSON" in result.stdout


# --------------------------------------------------------------------------
# Dry-run builder patches
# --------------------------------------------------------------------------

def test_dry_run_build_unpaywall(tmp_path):
    site = tmp_path / "wt" / "demo-site"
    site.mkdir(parents=True)
    content = {"course": {"lessons": [
        {"id": "lesson-01", "publicContent": False, "videoPaywalled": True},
        {"id": "lesson-02", "publicContent": False, "videoPaywalled": True},
    ]}}
    (site / "content.json").write_text(json.dumps(content))
    build_md, changed = factory_mod.dry_run_build("Obsidian course unpaywall", "001-x",
                                                  tmp_path / "wt")
    updated = json.loads((site / "content.json").read_text())
    assert all(lesson["publicContent"] for lesson in updated["course"]["lessons"])
    assert all(lesson["videoPaywalled"] for lesson in updated["course"]["lessons"])
    assert changed == ["demo-site/content.json"]
    assert "publicContent" in build_md


def test_dry_run_build_is_idempotent(tmp_path):
    site = tmp_path / "wt" / "demo-site"
    shutil.copytree(ROOT / "demo-site", site)
    factory_mod.dry_run_build("Add a copy button to code blocks", "x", tmp_path / "wt")
    once = (site / "app.js").read_text()
    factory_mod.dry_run_build("Add a copy button to code blocks", "x", tmp_path / "wt")
    assert (site / "app.js").read_text() == once
    assert once.count("function addCopyButtons") == 1
    errors, _ = validate_site.validate(site)
    assert errors == []


def test_dry_run_build_unknown_feature_is_honest(tmp_path):
    (tmp_path / "wt" / "demo-site").mkdir(parents=True)
    build_md, changed = factory_mod.dry_run_build("Teleport the user to the moon", "002-x",
                                                  tmp_path / "wt")
    assert changed == []
    assert "no code was changed" in build_md


# --------------------------------------------------------------------------
# End to end, dry-run
# --------------------------------------------------------------------------

def test_full_dry_run_loop_escalates_then_human_merges(repo):
    job = factory_mod.create_job("Obsidian course unpaywall", dry_run=True)
    assert job["id"] == "001-obsidian-course-unpaywall"
    assert job["phase"] == "needs-human"  # course access escalates
    assert job["decision"] == "ESCALATE"
    jdir = repo / "factory" / "jobs" / job["id"]
    for name in ("spec.md", "build.md", "decision.md", "round-1/validation.md",
                 "round-1/review-code.md"):
        assert (jdir / name).exists(), name
    assert "RESULT: PASS" in (jdir / "round-1" / "validation.md").read_text()
    assert "round-1/review-security.md" in board(repo)["jobs"][0]["files"]

    assert factory_mod.main(["approve", "001"]) == 0  # unique prefix works
    assert board(repo)["jobs"][0]["phase"] == "merged"
    assert "Merge factory 001-obsidian-course-unpaywall" in git(repo, "log", "--oneline")
    assert "factory/001" not in git(repo, "branch")
    assert not (repo / ".worktrees" / job["id"]).exists()
    content = json.loads((repo / "demo-site" / "content.json").read_text())
    assert all(lesson["publicContent"] for lesson in content["course"]["lessons"])


def test_full_dry_run_auto_merge(repo):
    job = factory_mod.create_job("Add a 404 page", dry_run=True)
    assert (job["phase"], job["decision"]) == ("merged", "MERGE")
    assert (repo / "demo-site" / "404.html").exists()
    assert [h["phase"] for h in job["history"]] == [
        "spec", "build", "review", "approve", "ready", "merged"]


def test_next_twice_in_a_row(repo):
    """Regression: `next` used to dirty backlog.md and block the next job."""
    assert factory_mod.main(["next", "--dry-run"]) == 0
    assert factory_mod.main(["next", "--dry-run"]) == 0
    items = factory_mod.read_backlog_items()
    assert [i["done"] for i in items] == [True, True, False]
    assert items[0]["job"].startswith("001-")
    jobs = board(repo)["jobs"]
    assert [j["phase"] for j in jobs] == ["merged", "merged"]
    content = json.loads((repo / "demo-site" / "content.json").read_text())
    assert all(lesson["readingTimeMinutes"] >= 1 for lesson in content["course"]["lessons"])
    assert "addCopyButtons" in (repo / "demo-site" / "app.js").read_text()


def test_rework_loop_then_merge(repo):
    job = factory_mod.create_job("Add a 404 page", dry_run=True, simulate_rework=1)
    assert job["phase"] == "merged"
    assert len(job["rounds"]) == 2
    assert job["rounds"][0]["reviews"][3]["verdict"] == "CHANGES_REQUIRED"
    assert all(r["verdict"] == "PASS" for r in job["rounds"][1]["reviews"])


def test_rounds_exhausted_escalates_and_human_rework_recovers(repo):
    job = factory_mod.create_job("Add a 404 page", dry_run=True, simulate_rework=99)
    assert job["phase"] == "needs-human"
    assert len(job["rounds"]) == 3  # MAX_RESUMES = 2 -> three rounds
    decision = (repo / "factory" / "jobs" / job["id"] / "decision.md").read_text()
    assert "MAX_RESUMES (2) is exhausted" in decision

    assert factory_mod.main(["rework", job["id"], "Keep it short", "--dry-run"]) == 0
    job = factory_mod.get_job(job["id"])
    assert job["phase"] == "merged"
    assert len(job["rounds"]) == 4
    assert (repo / "factory" / "jobs" / job["id"] / "rework-1.md").exists()


def test_validation_gate_skips_reviewers(repo):
    set_config(repo, validate=["python3 -c \"import sys; print('boom'); sys.exit(3)\""])
    job = factory_mod.create_job("Add a 404 page", dry_run=True)
    assert job["phase"] == "needs-human"
    assert all(rnd["reviews"] == [{"reviewer": "validation", "verdict": "CHANGES_REQUIRED",
                                   "notes": "Validation failed; reviewers skipped. See validation.md."}]
               for rnd in job["rounds"])
    jdir = repo / "factory" / "jobs" / job["id"]
    assert not (jdir / "round-1" / "review-code.md").exists()
    assert "boom" in (jdir / "round-1" / "validation.md").read_text()


def test_merge_conflict_is_aborted_and_reported(repo):
    job = factory_mod.create_job("Obsidian course unpaywall", dry_run=True)
    assert job["phase"] == "needs-human"
    # Someone changes the same file on main meanwhile.
    content = repo / "demo-site" / "content.json"
    content.write_text(content.read_text().replace('"publicContent": false', '"publicContent": null', 1))
    git(repo, "commit", "-qam", "conflicting change")
    assert factory_mod.main(["approve", job["id"]]) == 1
    assert git(repo, "status", "--porcelain") == ""  # merge aborted, tree clean
    assert factory_mod.get_job(job["id"])["phase"] == "needs-human"


def test_dirty_checkout_blocks_merge_but_not_jobs(repo):
    (repo / "demo-site" / "styles.css").write_text("body { color: red; }\n")
    job = factory_mod.create_job("Add a 404 page", dry_run=True)
    assert job["phase"] == "needs-human"  # built and approved, merge blocked
    assert "not clean" in job["mergeError"]
    git(repo, "checkout", "--", "demo-site/styles.css")
    assert factory_mod.main(["approve", job["id"]]) == 0


def test_drop(repo):
    job = factory_mod.create_job("Obsidian course unpaywall", dry_run=True)
    assert factory_mod.main(["drop", job["id"]]) == 0
    assert factory_mod.get_job(job["id"])["phase"] == "dropped"
    assert "factory/" not in git(repo, "branch")
    assert factory_mod.main(["approve", job["id"]]) == 1


def test_parallel_jobs_share_one_board(repo):
    script = repo / "scripts" / "factory.py"
    features = ["Add a 404 page", "Add a copy button to code blocks", "Teleport to the moon"]
    procs = [subprocess.Popen([sys.executable, str(script), "new", f, "--dry-run"],
                              cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for f in features]
    for proc in procs:
        out, err = proc.communicate(timeout=120)
        assert proc.returncode == 0, out + err
    jobs = board(repo)["jobs"]
    assert sorted(j["id"][:3] for j in jobs) == ["001", "002", "003"]
    assert all(j["phase"] == "merged" for j in jobs)
    assert (repo / "demo-site" / "404.html").exists()
    assert "addCopyButtons" in (repo / "demo-site" / "app.js").read_text()


def test_status_and_cli_errors(repo, capsys):
    assert factory_mod.main(["status"]) == 0
    assert "No jobs yet" in capsys.readouterr().out
    factory_mod.create_job("Obsidian course unpaywall", dry_run=True)
    assert factory_mod.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "needs-human" in out and "Waiting on a human" in out
    assert factory_mod.main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["jobs"][0]["mode"] == "dry-run"
    assert factory_mod.main(["approve", "999-nope"]) == 1
    assert "Unknown job id" in capsys.readouterr().err


# --------------------------------------------------------------------------
# End to end, live mode against the fake `claude` CLI
# --------------------------------------------------------------------------

def test_live_loop_with_rework_and_parallel_reviewers(repo, fake_claude, monkeypatch):
    monkeypatch.setenv("FAKE_REVIEW_FAIL_ONCE", "code")
    monkeypatch.setenv("FAKE_BUILDER_COMMITS", "0")  # orchestrator must commit leftovers
    monkeypatch.setenv("FAKE_SPEC_EDITS_CODE", "1")  # must be discarded
    monkeypatch.setenv("FAKE_STDOUT_ONLY", "specwriter")  # stdout fallback
    job = factory_mod.create_job("Add a 404 page", dry_run=False)
    assert job["phase"] == "merged", job.get("error")
    assert len(job["rounds"]) == 2
    assert job["changedFiles"] == ["demo-site/404.html"]
    assert (repo / "demo-site" / "404.html").exists()
    assert "vandalised" not in (repo / "demo-site" / "index.html").read_text()
    assert any("specwriter edited code" in h["note"] for h in job["history"])
    spec = (repo / "factory" / "jobs" / job["id"] / "spec.md").read_text()
    assert spec.startswith("# Spec")

    calls = fake_claude()
    agents = [c["agent"] for c in calls]
    assert agents[0] == "specwriter" and agents[-1] == "approver"
    assert agents.count("builder") == 2 and agents.count("review-code") == 2
    builder = next(c for c in calls if c["agent"] == "builder")
    assert builder["argv"][:3] == ["-p", "--model", "opus"]
    assert "--add-dir" in builder["argv"]
    assert builder["cwd"].endswith(f".worktrees/{job['id']}")
    reviewer_models = {c["agent"]: c["argv"][2] for c in calls if c["agent"].startswith("review-")}
    assert reviewer_models == {"review-security": "opus", "review-ux": "sonnet",
                               "review-ui": "sonnet", "review-code": "sonnet"}
    logs = list((repo / "factory" / "jobs" / job["id"] / "logs").glob("*.log"))
    assert len(logs) == len(calls)


def test_live_guardrail_overrides_approver_merge(repo, fake_claude):
    job = factory_mod.create_job("Add a 404 page for the course", dry_run=False)
    assert (job["phase"], job["decision"]) == ("needs-human", "ESCALATE")
    decision = (repo / "factory" / "jobs" / job["id"] / "decision.md").read_text()
    assert "Orchestrator guardrail" in decision
    assert factory_mod.parse_decision(decision) == "ESCALATE"


def test_live_missing_decision_escalates(repo, fake_claude, monkeypatch):
    monkeypatch.setenv("FAKE_APPROVER", "NONE")
    job = factory_mod.create_job("Add a 404 page", dry_run=False)
    assert job["decision"] == "ESCALATE"
    assert "no DECISION line" in (repo / "factory" / "jobs" / job["id"] / "decision.md").read_text()


def test_live_validation_failure_feeds_rework(repo, fake_claude, monkeypatch):
    monkeypatch.setenv("FAKE_BUILDER_BREAKS", "1")
    job = factory_mod.create_job("Add a 404 page", dry_run=False)
    assert job["phase"] == "merged", job.get("error")
    assert job["rounds"][0]["reviews"][0]["reviewer"] == "validation"
    reviewers_round1 = [c for c in fake_claude() if c["agent"].startswith("review-")
                        and c["round"] == 1]
    assert reviewers_round1 == []  # no tokens spent reviewing a broken build
    content = json.loads((repo / "demo-site" / "content.json").read_text())
    assert content["course"]["lessons"]


def test_live_agent_crash_marks_job_failed_then_rework_recovers(repo, fake_claude, monkeypatch):
    monkeypatch.setenv("FAKE_FAIL_AGENT", "builder")
    assert factory_mod.main(["new", "Add a 404 page"]) == 1
    job = board(repo)["jobs"][0]
    assert job["phase"] == "failed"
    assert "simulated crash" in job["error"]
    monkeypatch.delenv("FAKE_FAIL_AGENT")
    assert factory_mod.main(["rework", job["id"], "try again"]) == 0
    assert factory_mod.get_job(job["id"])["phase"] == "merged"


def test_missing_claude_cli_fails_cleanly(repo, monkeypatch):
    monkeypatch.setenv("FACTORY_CLAUDE_BIN", "definitely-not-a-real-binary")
    job = factory_mod.create_job("Add a 404 page", dry_run=False)
    assert job["phase"] == "failed"
    assert "--dry-run" in job["error"]
