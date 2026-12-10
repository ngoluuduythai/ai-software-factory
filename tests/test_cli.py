"""The one-command installer: `npx github:ngoluuduythai/ai-software-factory` (bin/cli.mjs).

Every test runs the CLI with Node against a throwaway git repo. Skipped without Node.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "bin" / "cli.mjs"
SKILLS = ["ship", "grill-with-docs", "grilling", "domain-modeling", "to-spec", "to-tickets", "triage",
          "feature", "tdd", "codebase-design", "commit", "opening-a-pr", "babysit", "pr-review",
          "test", "shipping", "deploy"]
AGENTS = ["builder", "review-security", "review-code", "review-ux", "review-ui"]

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}


def cli(repo, *args, check=True):
    result = subprocess.run(["node", str(CLI), "--no-labels", *args], cwd=repo, capture_output=True, text=True,
                            env={**os.environ, **GIT_ENV})
    if check:
        assert result.returncode == 0, result.stdout + result.stderr
    return result


def make_repo(path, files=None, remote="https://github.com/acme/english-class.git"):
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=path, check=True)
    if remote:
        subprocess.run(["git", "remote", "add", "origin", remote], cwd=path, check=True)
    for name, content in (files or {}).items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(content)
    return path


NEXT_APP = {
    "package.json": json.dumps({
        "name": "english-class",
        "scripts": {"dev": "next dev", "build": "next build", "lint": "next lint", "test": "vitest"},
        "dependencies": {"next": "15.0.0", "react": "19.0.0"},
        "devDependencies": {"vitest": "2.0.0"},
    }),
    "package-lock.json": "{}",
    "vercel.json": "{}",
}


@pytest.fixture()
def repo(tmp_path):
    return make_repo(tmp_path / "english-class", NEXT_APP)


# ------------------------------------------------------------------------ install

def test_install_sets_up_a_next_app(repo):
    out = cli(repo).stdout
    for skill in SKILLS:
        head = (repo / ".claude/skills" / skill / "SKILL.md").read_text().split("---")[1]
        assert f"name: {skill}" in head, skill
    for agent in AGENTS:
        assert (repo / ".claude/agents" / f"{agent}.md").is_file()
    assert not (repo / ".claude/skills/factory").exists()  # needs the source repo's orchestrator
    assert not (repo / ".claude/agents/approver.md").exists()
    for helper in ("gh_flow.py", "pr_status.py", "labels.txt", "upstream/LICENSE-pstack"):
        assert (repo / ".claude/ship" / helper).is_file(), helper
    ship = (repo / "docs/agents/ship.md").read_text()
    assert "npm ci" in ship  # setup, from package-lock.json
    assert "npm run lint\nnpm test -- --run\nnpm run build" in ship  # vitest must not watch
    assert "Command: `npm run dev`\nURL: http://localhost:3000" in ship
    assert "Kind: `platform` (Vercel" in ship
    assert "Default branch: `main`" in ship
    for f in ("issue-tracker.md", "triage-labels.md", "domain.md"):
        assert (repo / "docs/agents" / f).is_file()
    assert "docs/agents/ship.md" in (repo / "AGENTS.md").read_text()
    assert (repo / "CLAUDE.md").read_text().strip() == "@AGENTS.md"
    assert {".ship/", ".worktrees/"} <= set((repo / ".gitignore").read_text().split())
    assert not (repo / ".githooks").exists() and not (repo / "commitlint.config.mjs").exists()  # opt-in
    assert "Nothing was committed" in out and "Next.js" in out
    assert subprocess.run(["git", "log"], cwd=repo, capture_output=True).returncode != 0  # no commit


def test_rerun_updates_skills_but_never_touches_config(repo):
    cli(repo)
    (repo / "docs/agents/ship.md").write_text("my config")
    (repo / ".claude/skills/ship/SKILL.md").write_text("stale")
    agents_md = (repo / "AGENTS.md").read_text()
    out = cli(repo).stdout
    assert (repo / "docs/agents/ship.md").read_text() == "my config"
    assert (repo / ".claude/skills/ship/SKILL.md").read_text() != "stale"  # updated
    assert (repo / "AGENTS.md").read_text() == agents_md
    assert (repo / "CLAUDE.md").read_text().strip() == "@AGENTS.md"  # block not duplicated
    assert "(exists, left alone)" in out


def test_appends_to_an_existing_claude_md_once(repo):
    (repo / "CLAUDE.md").write_text("# Mine\n")
    cli(repo)
    cli(repo)
    text = (repo / "CLAUDE.md").read_text()
    assert text.startswith("# Mine") and text.count("## Agent skills") == 1
    assert not (repo / "AGENTS.md").exists()


def test_an_agents_md_alone_gets_the_block_and_a_claude_md_that_imports_it(repo):
    (repo / "AGENTS.md").write_text("<!-- BEGIN:nextjs-agent-rules -->\nRead the docs.\n<!-- END:nextjs-agent-rules -->\n")
    cli(repo)
    cli(repo)
    agents = (repo / "AGENTS.md").read_text()
    assert agents.startswith("<!-- BEGIN:nextjs") and agents.count("## Agent skills") == 1
    assert (repo / "CLAUDE.md").read_text() == "@AGENTS.md\n"


def test_keeps_a_skill_of_the_same_name_that_it_did_not_install(repo):
    (repo / ".claude/skills/commit").mkdir(parents=True)
    (repo / ".claude/skills/commit/SKILL.md").write_text("my own commit skill")
    out = cli(repo).stdout
    assert "--force" in out
    assert (repo / ".claude/skills/commit/SKILL.md").read_text() == "my own commit skill"
    cli(repo, "--force")
    assert "name: commit" in (repo / ".claude/skills/commit/SKILL.md").read_text()


def test_removes_what_an_older_version_installed_and_this_one_does_not(repo):
    cli(repo)
    manifest = repo / ".claude/ship/manifest.json"
    data = json.loads(manifest.read_text())
    (repo / ".claude/skills/retired").mkdir()
    data["files"].append(".claude/skills/retired")
    manifest.write_text(json.dumps(data))
    cli(repo)
    assert not (repo / ".claude/skills/retired").exists()


def test_dry_run_changes_nothing(repo):
    out = cli(repo, "--dry-run").stdout
    assert "Dry run: nothing was changed" in out
    assert sorted(p.name for p in repo.iterdir()) == [".git", "package-lock.json", "package.json", "vercel.json"]


def test_uninstall_removes_only_what_it_installed(repo):
    (repo / ".claude/skills/mine").mkdir(parents=True)
    (repo / ".claude/skills/mine/SKILL.md").write_text("keep me")
    cli(repo)
    out = cli(repo, "uninstall").stdout
    assert "Removed" in out
    assert (repo / ".claude/skills/mine/SKILL.md").read_text() == "keep me"
    assert not (repo / ".claude/skills/ship").exists() and not (repo / ".claude/agents").exists()
    assert not (repo / ".claude/ship").exists()
    assert (repo / "docs/agents/ship.md").is_file()  # config stays


def test_hooks_option_enforces_conventional_commits(repo):
    cli(repo, "--hooks")
    assert (repo / ".githooks/commit-msg").stat().st_mode & 0o111
    hooks = subprocess.run(["git", "config", "core.hooksPath"], cwd=repo, capture_output=True, text=True)
    assert hooks.stdout.strip() == ".githooks"
    env = {**os.environ, **GIT_ENV, "FACTORY_NO_NPX": "1"}
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    bad = subprocess.run(["git", "commit", "-qm", "Added stuff."], cwd=repo, capture_output=True, text=True, env=env)
    assert bad.returncode != 0 and "type(scope): subject" in bad.stdout + bad.stderr
    good = subprocess.run(["git", "commit", "-qm", "chore: add the ship skill set"], cwd=repo,
                          capture_output=True, text=True, env=env)
    assert good.returncode == 0, good.stdout + good.stderr


def test_release_option_uses_the_default_branch(tmp_path):
    repo = make_repo(tmp_path / "r", {"index.html": "<title>x</title>"})
    subprocess.run(["git", "checkout", "-qb", "master"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "chore: start"], cwd=repo, check=True,
                   env={**os.environ, **GIT_ENV})
    subprocess.run(["git", "branch", "-qD", "main"], cwd=repo, capture_output=True)
    cli(repo, "--release")
    flow = (repo / ".github/workflows/release.yml").read_text()
    assert "branches: [master]" in flow and ".claude/ship/gh_flow.py" in flow
    assert "Default branch: `master`" in (repo / "docs/agents/ship.md").read_text()


def test_refuses_outside_a_git_repo_and_in_the_source_repo(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    result = cli(plain, check=False)
    assert result.returncode == 1 and "inside a git repository" in result.stderr
    result = cli(ROOT, check=False)
    assert result.returncode == 1 and "another repo" in result.stderr


# ------------------------------------------------------------------------ detection

@pytest.mark.parametrize("files, expect", [
    ({"pyproject.toml": "[project]\nname='x'\n[tool.ruff]\n", "tests/test_x.py": ""},
     ["python3 -m pip install -e .", "ruff check .", "python3 -m pytest -q", "Kind: `none`"]),
    ({"package.json": json.dumps({"scripts": {"test": "echo \"Error: no test specified\" && exit 1",
                                              "build": "vite build", "dev": "vite"},
                                  "devDependencies": {"vite": "5"}}), "pnpm-lock.yaml": "",
      "netlify.toml": ""},
     ["pnpm install --frozen-lockfile", "pnpm build", "Command: `pnpm dev`", "URL: http://localhost:5173",
      "(Netlify"]),
    ({"package.json": json.dumps({"scripts": {"test": "jest", "start": "node server.js"}}), "yarn.lock": "",
      ".github/workflows/deploy.yml": "on: push\njobs:\n  d:\n    environment: production\n"},
     ["yarn install --frozen-lockfile", "yarn test", "Kind: `workflow`", "Workflow: `deploy.yml`",
      "Environment: `production`", "URL: <fill in"]),
    ({"index.html": "<title>x</title>",
      ".github/workflows/pages.yml": "jobs:\n  d:\n    steps:\n      - uses: actions/deploy-pages@v4\n"},
     ["static site", "python3 -m http.server 8000", "Kind: `workflow` (GitHub Pages)",
      "Environment: `github-pages`"]),
    ({"go.mod": "module x"}, ["go vet ./...", "go test ./...", "Preview", "None: this repo has no page"]),
])
def test_detects_the_stack(tmp_path, files, expect):
    repo = make_repo(tmp_path / "r", files)
    cli(repo)
    ship = (repo / "docs/agents/ship.md").read_text()
    for text in expect:
        assert text in ship, (text, ship)
    assert "npm test" not in ship or "jest" in json.dumps(files)  # npm's placeholder test is skipped


def test_warns_when_there_is_no_github_remote(tmp_path):
    repo = make_repo(tmp_path / "r", {"go.mod": "module x"}, remote=None)
    out = cli(repo).stdout
    assert "no GitHub remote" in out and "marked ! above" in out


# ------------------------------------------------------------------------ the package itself

def test_installed_skills_are_repo_agnostic():
    """Nothing from the demo repo leaks into the skills other repos get."""
    leaks = re.compile(r"demo-site|validate_site|smoke_test|github-pages|ship-init|~/\.claude/ship|"
                       r"(?<![\w.])scripts/(gh_flow|pr_status)|@commitlint/cli|stripe|course access")
    for path in [*(ROOT / ".claude/skills" / s for s in SKILLS), *(ROOT / ".claude/agents" / f"{a}.md" for a in AGENTS)]:
        for md in ([path] if path.is_file() else path.rglob("*.md")):
            hit = leaks.search(md.read_text())
            assert not hit, f"{md.relative_to(ROOT)}: {hit.group(0)}"


def test_every_helper_the_skills_name_is_shipped():
    named = set()
    for md in (ROOT / ".claude/skills").rglob("*.md"):
        named |= set(re.findall(r"\.claude/ship/([\w.]+\.(?:py|txt))", md.read_text()))
    assert named and all((ROOT / ".claude/ship" / n).is_file() for n in named), named


@pytest.mark.skipif(shutil.which("npm") is None, reason="needs npm")
def test_package_ships_the_skills_and_not_the_factory():
    out = subprocess.run(["npm", "pack", "--dry-run", "--json"], cwd=ROOT, capture_output=True, text=True, check=True)
    files = {f["path"] for f in json.loads(out.stdout)[0]["files"]}
    assert "bin/cli.mjs" in files and ".claude/ship/gh_flow.py" in files
    assert all(f".claude/skills/{s}/SKILL.md" in files for s in SKILLS)
    assert all(f".claude/agents/{a}.md" in files for a in AGENTS)
    assert not any(f.startswith((".claude/skills/factory", "demo-site", "factory/", "tests/")) for f in files)
