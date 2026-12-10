---
name: test
description: Prove a branch or PR works before it merges - run the repo's validation commands and a browser check, verify every acceptance criterion has evidence, wait for CI, and post a test report on the PR. Use when the user says "test", "/test", "run the tests", "is it ready", and inside /shipping's independent verifier.
---

# Test

The goal is evidence, not a green tick: every acceptance criterion of the
issue must point at something that ran and passed.

## 1. Run every local check

From the PR branch, with a clean tree:

Run every command under "Validation" in `docs/agents/ship.md` (if missing, take
them from CI, `package.json`, a `Makefile` or the README, and say which). Run
the **Setup** commands first if dependencies are not installed. Then the commit
checks:

```bash
python3 .claude/ship/gh_flow.py lint-range origin/main..HEAD
python3 .claude/ship/gh_flow.py lint-title "$(gh pr view <pr> --json title -q .title)"
```

## 2. Check it in a browser when the PR changes a page

Start the app with the **Preview** command in `docs/agents/ship.md` (in the
background; stop it when done) and drive it with Playwright (`require('playwright')`, Chromium): load each changed page at
1280×800 and at 390×844, and fail on any console error, failed request, or
horizontal scroll. Exercise the changed flow (click the new button, follow
the new link). Save screenshots under `.ship/pr-<pr>/` for the report.

## 3. Map criteria to evidence

For each acceptance criterion in the issue, record the test name, the check,
or the screenshot that proves it. A criterion without evidence fails the
test step: add the missing test (with `/commit`, `test(<scope>): …`) rather
than marking it done.

## 4. Wait for CI

```bash
gh pr checks <pr> --watch --fail-fast
```

The repo's CI workflow runs the same checks on a clean runner. If the PR has
no checks at all (`no checks reported`), say so in the report and rely on the
local run. A failure there that passes locally is still a failure: read the log
(`gh run view <run-id> --log-failed`), fix, push, wait again.

## 5. Report

Post the report on the PR (`gh pr comment <pr> --body-file
.ship/pr-<pr>/test-report.md`):

```markdown
**Test report: PASS | FAIL** — <head sha>

| Check | Result |
|---|---|
| <each validation command> | e.g. 72 passed |
| browser (desktop, phone) | no console errors |
| commit lint | 3/3 commits OK, title OK |
| CI | all checks green |

### Acceptance criteria
- [x] <criterion> — `tests/test_site.py::test_404_page` ✓
```

## Failure handling

Fix failures on the branch with `/commit` (`fix(...)` or `test(...)`), push,
and run this skill again. After 2 failed fix attempts on the same problem,
post the report with the failing output, label the ticket `ready-for-human`
with the reason, and stop. As part of `/shipping`'s verifier, do not fix
anything: report `FAIL` with the evidence. Never skip, mark expected-to-fail, or delete a failing test to get
green; never edit CI to stop it from running a check.

Under `/ship`, this runs inside `/shipping`'s independent verifier.
