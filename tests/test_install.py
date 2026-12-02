"""The one-command installer (scripts/install.sh) and per-repo setup (ship-init).

Everything runs against a throwaway CLAUDE_HOME and git repo; nothing touches the real ~/.claude.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "scripts" / "install.sh"
SKILLS = ["ship", "grill-with-docs", "grilling", "domain-modeling", "to-spec", "to-tickets", "triage",
          "tdd", "codebase-design", "feature", "commit", "opening-a-pr", "babysit", "shipping",
          "pr-review", "test", "deploy"]


@pytest.fixture()
def home(tmp_path):
    return tmp_path / "claude"


def run(cmd, home, cwd=ROOT, check=True, **env):
    result = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True,
                            env={**os.environ, "CLAUDE_HOME": str(home), **env})
    if check:
        assert result.returncode == 0, result.stdout + result.stderr
    return result


def test_install_puts_everything_in_place(home):
    out = run([INSTALL], home).stdout
    for skill in SKILLS:
        assert (home / "skills" / skill / "SKILL.md").is_file(), skill
    assert not (home / "skills" / "factory").exists()  # needs this repo's scripts/factory.py
    assert not (home / "skills" / "_upstream").exists()
    assert (home / "agents" / "review-security.md").is_file()
    assert (home / "ship" / "bin" / "ship-init").stat().st_mode & 0o111
    for helper in ("pr_status.py", "gh_flow.py", "smoke_test.py", "labels.txt"):
        assert (home / "ship" / "scripts" / helper).is_file()
    assert (home / "ship" / "UPSTREAM" / "LICENSE-mattpocock-skills").is_file()
    assert "Restart Claude Code" in out


def test_installed_skills_point_at_installed_helpers_not_the_repo(home):
    run([INSTALL], home)
    shipped = (home / "ship" / "scripts")
    for md in list((home / "skills").rglob("*.md")) + list((home / "agents").glob("*.md")):
        text = md.read_text()
        assert not re.search(r"(?<![/\w])scripts/(pr_status|gh_flow|smoke_test)\.py", text), md
    assert f"{shipped}/pr_status.py" in (home / "skills" / "babysit" / "SKILL.md").read_text()
    # Repo-specific commands are gone from the generic build skills.
    for skill in ("feature", "test"):
        assert "docs/agents/ship.md" in (home / "skills" / skill / "SKILL.md").read_text()


def test_vendored_skills_keep_their_frontmatter_names(home):
    run([INSTALL], home)
    for skill in SKILLS:
        head = (home / "skills" / skill / "SKILL.md").read_text().split("---")[1]
        assert f"name: {skill}" in head


def test_dry_run_changes_nothing(home):
    out = run([INSTALL, "--dry-run"], home).stdout
    assert "Dry run: nothing was changed" in out
    assert not home.exists()


def test_rerun_is_idempotent_and_backs_up_only_foreign_files(home):
    (home / "skills" / "commit").mkdir(parents=True)
    (home / "skills" / "commit" / "SKILL.md").write_text("my own commit skill")
    first = run([INSTALL], home).stdout
    assert "backed up your existing skills/commit" in first
    backups = list((home / "ship" / "backup").rglob("SKILL.md"))
    assert [b.read_text() for b in backups] == ["my own commit skill"]
    second = run([INSTALL], home).stdout
    assert "backed up" not in second  # our own files are replaced in place
    assert len(list((home / "ship" / "backup").rglob("SKILL.md"))) == 1


def test_uninstall_removes_only_what_it_installed(home):
    (home / "skills" / "mine").mkdir(parents=True)
    (home / "skills" / "mine" / "SKILL.md").write_text("keep me")
    run([INSTALL], home)
    out = run([INSTALL, "--uninstall"], home).stdout
    assert "Uninstalled" in out
    assert (home / "skills" / "mine" / "SKILL.md").read_text() == "keep me"
    assert not (home / "skills" / "ship").exists()
    assert not (home / "agents" / "builder.md").exists()
    assert not (home / "ship" / "manifest.txt").exists()


def test_no_agents_option(home):
    run([INSTALL, "--no-agents"], home)
    assert not (home / "agents").exists()


def test_installer_fetches_the_repo_when_run_without_a_clone(home, tmp_path):
    """`curl ... | bash` has no checkout beside it: it must clone SHIP_REPO itself."""
    bare = tmp_path / "remote"
    shutil.copytree(ROOT, bare, ignore=shutil.ignore_patterns(".git", "__pycache__", ".worktrees", ".pytest_cache"))
    git = ["git", "-C", str(bare), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", "-b", "main", str(bare)], check=True)
    subprocess.run([*git, "add", "-A"], check=True, capture_output=True)
    subprocess.run([*git, "commit", "-qm", "snapshot"], check=True, capture_output=True)
    piped = subprocess.run(f"cat {INSTALL} | bash", shell=True, cwd=tmp_path, capture_output=True,
                           text=True, env={**os.environ, "CLAUDE_HOME": str(home),
                                           "SHIP_REPO": str(bare), "SHIP_REF": "main"})
    assert piped.returncode == 0, piped.stdout + piped.stderr
    assert "Fetching" in piped.stdout
    assert (home / "skills" / "ship" / "SKILL.md").is_file()


# --------------------------------------------------------------------------- ship-init

@pytest.fixture()
def repo(tmp_path, home):
    run([INSTALL], home)
    r = tmp_path / "other-repo"
    r.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=r, check=True)
    (r / "package.json").write_text('{"scripts": {"test": "jest", "lint": "eslint ."}}')
    return r


def init(repo, home, *args):
    return run([home / "ship" / "bin" / "ship-init", "--no-labels", *args], home, cwd=repo)


def test_ship_init_sets_up_a_fresh_repo(repo, home):
    out = init(repo, home).stdout
    for f in ("docs/agents/issue-tracker.md", "docs/agents/triage-labels.md", "docs/agents/domain.md",
              "docs/agents/ship.md", "commitlint.config.mjs", ".githooks/commit-msg", "AGENTS.md", "CLAUDE.md"):
        assert (repo / f).is_file(), f
    ship = (repo / "docs/agents/ship.md").read_text()
    assert "npm test" in ship and "npm run lint" in ship  # detected from package.json
    assert "demo-site" not in ship and "course" not in ship  # nothing from the demo repo
    assert "None configured" in ship  # no deploy workflow found
    assert "docs/agents/ship.md" in (repo / "AGENTS.md").read_text()
    assert (repo / "CLAUDE.md").read_text().strip() == "@AGENTS.md"
    assert {".ship/", ".worktrees/"} <= set((repo / ".gitignore").read_text().split())
    hooks = subprocess.run(["git", "config", "core.hooksPath"], cwd=repo, capture_output=True, text=True)
    assert hooks.stdout.strip() == ".githooks"
    assert "Nothing was committed" in out
    status = subprocess.run(["git", "log", "--oneline"], cwd=repo, capture_output=True, text=True)
    assert status.returncode != 0  # no commits were made


def test_ship_init_never_overwrites_and_is_idempotent(repo, home):
    (repo / "docs" / "agents").mkdir(parents=True)
    (repo / "docs/agents/ship.md").write_text("my config")
    (repo / "CLAUDE.md").write_text("# Mine\n")
    init(repo, home)
    assert (repo / "docs/agents/ship.md").read_text() == "my config"
    claude = (repo / "CLAUDE.md").read_text()
    assert claude.startswith("# Mine") and claude.count("## Agent skills") == 1
    assert not (repo / "AGENTS.md").exists()  # edits the file that exists, creates no second one
    again = init(repo, home).stdout
    assert (repo / "CLAUDE.md").read_text() == claude
    assert "(exists, left alone)" in again


def test_ship_init_dry_run_and_release_option(repo, home):
    init(repo, home, "--dry-run")
    assert not (repo / "docs").exists() and not (repo / "AGENTS.md").exists()
    init(repo, home, "--with-release")
    assert (repo / ".github/workflows/release.yml").is_file()
    assert (repo / "scripts/gh_flow.py").is_file()  # release.yml calls it


def test_ship_init_outside_a_repo_or_without_install_fails_clearly(tmp_path, home):
    plain = tmp_path / "plain"
    plain.mkdir()
    run([INSTALL], home)
    result = run([home / "ship" / "bin" / "ship-init"], home, cwd=plain, check=False)
    assert result.returncode == 1 and "inside a git repository" in result.stderr
    empty = tmp_path / "empty-home"
    result = run([ROOT / "scripts" / "ship-init.sh"], empty, cwd=plain, check=False)
    assert result.returncode == 1 and "Run scripts/install.sh first" in result.stderr


def test_commit_hook_in_a_fresh_repo_uses_the_installed_fallback(repo, home):
    init(repo, home)
    env = {**os.environ, "CLAUDE_HOME": str(home), "FACTORY_NO_NPX": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    bad = subprocess.run(["git", "commit", "-qm", "Added stuff."], cwd=repo, capture_output=True, text=True, env=env)
    assert bad.returncode != 0 and "type(scope): subject" in bad.stdout + bad.stderr
    good = subprocess.run(["git", "commit", "-qm", "chore: set up ship"], cwd=repo, capture_output=True, text=True, env=env)
    assert good.returncode == 0, good.stdout + good.stderr
