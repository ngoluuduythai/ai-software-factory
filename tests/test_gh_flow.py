"""Tests for the delivery-workflow helpers: .claude/ship/gh_flow.py and scripts/smoke_test.py."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / ".claude" / "ship"))

import gh_flow  # noqa: E402
import smoke_test  # noqa: E402


# --------------------------------------------------------------------------
# Commit linting
# --------------------------------------------------------------------------

@pytest.mark.parametrize("message", [
    "feat(demo-site): add a 404 page",
    "fix: handle an empty backlog",
    "docs: embed the workflow diagram",
    "feat: add CSP header",
    "ci(deploy): smoke-test the live site\n\nPages can take a minute to propagate.\n\nRefs #12",
    "feat(api)!: drop the v1 board format\n\nBREAKING CHANGE: board.json v1 is no longer read",
    "Merge branch 'main' into feat/12-x",
    "Merge pull request #3 from owner/feat/3-x",
    'Revert "feat: add a thing"',
    "# only comments\nfeat: add x\n# trailing comment",
])
def test_valid_messages(message):
    assert gh_flow.lint_message(message) == []


@pytest.mark.parametrize("message, expected", [
    ("Added stuff", "type(scope): subject"),
    ("feature: add x", "unknown type"),
    ("feat(Demo Site): add x", "type(scope): subject"),
    ("feat(Demo): add x", "must be lowercase"),
    ("feat: add x.", "must not end with a period"),
    ("feat: Add x", "must start lowercase"),
    ("fix: updated the header", "imperative mood"),
    ("fix: adding the header", "imperative mood"),
    ("feat: " + "x" * 80, "at most 72"),
    ("feat: add x\nbody right away", "blank line"),
    ("feat: add x\n\n" + "y" * 120, "wrap the body"),
    ("", "empty"),
])
def test_invalid_messages(message, expected):
    errors = gh_flow.lint_message(message)
    assert any(expected in e for e in errors), errors


def test_long_urls_in_body_are_allowed():
    assert gh_flow.lint_message("docs: link the spec\n\nhttps://example.com/" + "a" * 120) == []


def test_git_scissors_template_is_ignored():
    msg = ("fix: lock the board\n\n# Please enter the commit message\n"
           "# ------------------------ >8 ------------------------\ndiff --git a b\n" + "x" * 200)
    assert gh_flow.lint_message(msg) == []


def test_parse_commit():
    c = gh_flow.parse_commit("feat(site)!: drop old urls\n\nCloses #12, refs #3\n\n"
                             "BREAKING CHANGE: old links 404", "abc1234")
    assert (c.type, c.scope, c.subject, c.breaking) == ("feat", "site", "drop old urls", True)
    assert c.issues == ["3", "12"]
    assert c.pr is None
    assert gh_flow.parse_commit("not conventional") is None


def test_parse_squash_commit_splits_off_the_pr_number():
    c = gh_flow.parse_commit("feat(demo-site): add a 404 page (#13)\n\nCloses #12")
    assert (c.subject, c.pr, c.issues) == ("add a 404 page", "13", ["12"])
    text = gh_flow.render_changelog("v1", [c], "https://github.com/o/r")
    assert "add a 404 page ([#13](https://github.com/o/r/pull/13), " \
           "[#12](https://github.com/o/r/issues/12))" in text


def test_branch_name():
    assert gh_flow.branch_name(12, "Add a 404 page!") == "feat/12-add-a-404-page"
    assert gh_flow.branch_name(7, "Fix: board.json race", "fix") == "fix/7-fix-board-json-race"
    assert gh_flow.branch_name(1, "!!!") == "feat/1-work"
    assert len(gh_flow.branch_name(1, "word " * 30).split("/", 1)[1]) <= 42
    with pytest.raises(SystemExit):
        gh_flow.branch_name(1, "x", "feature")


# --------------------------------------------------------------------------
# Versioning and changelog
# --------------------------------------------------------------------------

def C(type_, breaking=False, scope=None, subject="x", issues=()):
    return gh_flow.Commit(type_, scope, subject, breaking, issues=list(issues))


@pytest.mark.parametrize("current, commits, expected", [
    (None, [C("chore")], "v0.1.0"),
    (None, [], None),
    ("v1.2.3", [C("fix")], "v1.2.4"),
    ("v1.2.3", [C("fix"), C("feat")], "v1.3.0"),
    ("v1.2.3", [C("feat", breaking=True)], "v2.0.0"),
    ("v0.4.1", [C("fix", breaking=True)], "v0.5.0"),
    ("v1.2.3", [C("docs"), C("chore"), C("ci")], None),
    ("1.2.3", [C("perf")], "v1.2.4"),
])
def test_next_version(current, commits, expected):
    assert gh_flow.next_version(current, commits) == expected


def test_render_changelog_groups_and_links():
    text = gh_flow.render_changelog("v0.2.0", [
        C("feat", scope="demo-site", subject="add a 404 page", issues=["12"]),
        C("fix", subject="lock the board"),
        C("feat", breaking=True, subject="drop v1 board"),
        C("chore", subject="bump deps"),
    ], "https://github.com/o/r")
    assert text.startswith("## v0.2.0")
    assert text.index("Breaking changes") < text.index("### Features") < text.index("### Bug fixes")
    assert "- **demo-site:** add a 404 page ([#12](https://github.com/o/r/issues/12))" in text
    assert text.count("drop v1 board") == 1  # breaking commits are listed once
    assert "No user-facing changes" in gh_flow.render_changelog("v1", [], None)


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def commit(message):
        (tmp_path / "f.txt").write_text(message)
        subprocess.run(["git", "add", "-A"], check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm",
                        message], check=True)

    subprocess.run(["git", "init", "-q", "-b", "main"], check=True)
    subprocess.run(["git", "remote", "add", "origin", "git@github.com:acme/site.git"], check=True)
    return commit


def test_bump_and_changelog_from_git(repo, capsys):
    repo("chore: initial commit")
    subprocess.run(["git", "tag", "v0.1.0"], check=True)
    repo("fix(factory): lock the board\n\nRefs #4")
    repo("feat(demo-site): add a 404 page\n\nCloses #12")
    repo("Merge branch 'x'")  # not conventional, but generated: ignored
    assert gh_flow.main(["bump"]) == 0
    assert capsys.readouterr().out.strip() == "v0.2.0"
    assert gh_flow.main(["changelog"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("## v0.2.0")
    assert "[#12](https://github.com/acme/site/issues/12)" in out
    assert "lock the board" in out


def test_bump_reports_nothing_releasable(repo, capsys):
    repo("chore: initial commit")
    subprocess.run(["git", "tag", "v1.0.0"], check=True)
    repo("docs: fix a typo in the readme")
    assert gh_flow.main(["bump"]) == 3


def test_lint_range_cli(repo, capsys):
    repo("chore: initial commit")
    base = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    repo("feat: add x")
    repo("WIP stuff")
    assert gh_flow.main(["lint-range", f"{base}..HEAD"]) == 1
    out = capsys.readouterr().out
    assert "✓" in out and "✗" in out and "WIP stuff" in out


def test_commit_msg_hook(tmp_path):
    hook = ROOT / ".githooks" / "commit-msg"
    msg = tmp_path / "MSG"
    msg.write_text("feat: add x\n")
    env = {**os.environ, "FACTORY_NO_NPX": "1"}  # the stdlib fallback path
    assert subprocess.run([str(hook), str(msg)], cwd=ROOT, env=env).returncode == 0
    msg.write_text("added x\n")
    result = subprocess.run([str(hook), str(msg)], cwd=ROOT, env=env, capture_output=True, text=True)
    assert result.returncode == 1
    assert "type(scope): subject" in result.stdout + result.stderr


# --------------------------------------------------------------------------
# Smoke test
# --------------------------------------------------------------------------

def test_smoke_test_passes_on_demo_site():
    assert smoke_test.main(["--serve", str(ROOT / "demo-site")]) == 0


def test_smoke_test_catches_unpaywalled_video_and_missing_asset(tmp_path, capsys):
    site = tmp_path / "site"
    shutil.copytree(ROOT / "demo-site", site)
    content = json.loads((site / "content.json").read_text())
    content["course"]["lessons"][0]["videoPaywalled"] = False
    (site / "content.json").write_text(json.dumps(content))
    (site / "app.js").unlink()
    assert smoke_test.main(["--serve", str(site)]) == 1
    out = capsys.readouterr().out
    assert "videos served without paywall: lesson-01" in out
    assert "app.js -> 404" in out


def test_smoke_test_unreachable_host_fails_fast(capsys):
    assert smoke_test.main(["http://127.0.0.1:9/", "--retries", "1", "--delay", "0"]) == 1
    assert "could not reach" in capsys.readouterr().out


def test_smoke_test_expect_404_page_like_github_pages(tmp_path):
    """GitHub Pages answers unknown paths with 404.html and status 404."""
    import functools
    import http.server
    import threading
    sys.path.insert(0, str(ROOT / "scripts"))
    import factory

    site = tmp_path / "site"
    shutil.copytree(ROOT / "demo-site", site)

    class PagesHandler(smoke_test.QuietHandler):
        def send_error(self, code, message=None, explain=None):
            page = site / "404.html"
            if code != 404 or not page.exists():
                return super().send_error(code, message, explain)
            body = page.read_bytes()
            self.send_response(404)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(PagesHandler, directory=str(site)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        # Without a 404 page the host's generic "File not found" page does not count.
        errors = smoke_test.check_site(base, expect_404_page=True)
        assert errors == ["the 404 response is not the site's own 'not found' page"]
        (site / "404.html").write_text(factory.NOT_FOUND_HTML)
        assert smoke_test.check_site(base, expect_404_page=True) == []
    finally:
        server.shutdown()
        server.server_close()
