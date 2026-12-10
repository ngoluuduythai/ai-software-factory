"""commitlint (commitlint.config.mjs) and the offline fallback agree.

Skipped when Node/npx or the npm registry is unavailable.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude" / "ship"))

import gh_flow  # noqa: E402

COMMITLINT = ["npx", "--yes", "-p", "@commitlint/cli@21.2.4",
              "-p", "@commitlint/config-conventional@21.2.4", "commitlint"]

CORPUS = [
    "feat(demo-site): add a 404 page",
    "fix: handle an empty backlog",
    "docs: embed the workflow diagram",
    "ci(deploy): smoke-test the live site\n\nPages can take a minute.\n\nRefs #12",
    "feat(api)!: drop the v1 board format\n\nBREAKING CHANGE: board.json v1 is no longer read",
    "Added stuff",
    "feature: add x",
    "feat(Demo): add x",
    "feat: add x.",
    "feat: Add x",
    "fix: updated the header",
    "fix: adding the header",
    "feat: " + "x" * 80,
    "feat: add x\n\n" + "y" * 120,
    "chore: bump commitlint to 21.2.4",
    "feat!: drop the old board",
]


def commitlint_passes(message: str) -> bool:
    result = subprocess.run(COMMITLINT, input=message, cwd=ROOT, capture_output=True, text=True,
                            timeout=180)
    if result.returncode not in (0, 1):
        pytest.skip(f"commitlint did not run: {result.stderr.strip()[:200]}")
    return result.returncode == 0


@pytest.fixture(scope="module", autouse=True)
def need_npx():
    if not shutil.which("npx"):
        pytest.skip("npx not installed")
    try:
        commitlint_passes("chore: warm the npx cache")
    except subprocess.TimeoutExpired:
        pytest.skip("npm registry unreachable")


@pytest.mark.parametrize("message", CORPUS)
def test_commitlint_and_fallback_agree(message):
    assert commitlint_passes(message) == (gh_flow.lint_message(message) == []), message
