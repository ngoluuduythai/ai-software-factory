---
name: commit
description: Commit staged or working changes as small, lint-checked Conventional Commits (type(scope) subject, why-body, issue footer). Use when the user says "commit", "/commit", asks for a commit message, or whenever another workflow skill needs to commit.
---

# Commit by convention

Format (Conventional Commits 1.0), enforced by **commitlint** with
`commitlint.config.mjs` — in the `.githooks/commit-msg` hook and in CI.
Rules on top of `@commitlint/config-conventional`: header ≤ 72 characters,
lowercase scope, imperative subject ("add", not "added"/"adding").

```
<type>(<scope>)<!>: <subject>

<body: why this change, what it affects; wrap at 100>

Refs #<issue>
BREAKING CHANGE: <what breaks and how to migrate>   (only with `!`)
```

## Steps

1. **Look before you commit.** `git status`, `git diff`, `git diff --staged`.
   Never commit what you have not read.
2. **Split by intent.** One commit = one logical change that builds and passes
   tests on its own. A refactor, a bug fix and a new feature are three
   commits. Stage precisely with `git add <paths>`. To stage only part of a
   file without an interactive prompt, write the wanted hunks to a patch and
   `git apply --cached <patch>`. Check the result with `git diff --staged`.
3. **Choose the type:**

   | type | use for |
   |---|---|
   | `feat` | new behaviour a user can see or call |
   | `fix` | a bug fix |
   | `perf` | faster, same behaviour |
   | `refactor` | restructure, same behaviour |
   | `test` | tests only |
   | `docs` | documentation only |
   | `build` / `ci` | build system / CI workflows |
   | `style` | formatting only |
   | `chore` | maintenance that fits nothing above |
   | `revert` | reverting an earlier commit |

4. **Choose the scope:** the area changed, lowercase — in this repo
   `demo-site`, `factory`, `dashboard`, `skills`, `agents`, `ci`, `deploy`,
   `docs`, `tests`. Omit it when the change is repo-wide.
5. **Write the subject:** imperative, lowercase start, no period, header ≤ 72
   characters: `add a 404 page`, not `Added 404 page.`
6. **Write the body** when the why is not obvious from the subject: the
   problem, the reason for this approach, side effects. Not a list of files.
7. **Footer:** `Refs #<n>` for the issue being worked on. Leave `Closes #<n>`
   to the PR body, so the issue closes when the PR merges, not before. Add
   `BREAKING CHANGE:` whenever the header has `!`.
8. **Lint, then commit** with the message in a file:
   ```bash
   npx --yes -p @commitlint/cli@21.2.4 -p @commitlint/config-conventional@21.2.4 \
     commitlint --edit .ship/commit-msg.txt
   git commit -F .ship/commit-msg.txt
   ```
   Without Node, `python3 scripts/gh_flow.py lint-commit --file .ship/commit-msg.txt`
   applies the same rules. Fix every lint error and lint again. Never bypass the hook with
   `--no-verify`.
9. **Never commit** secrets, credentials, `.env` files, large binaries, or
   generated output. If one is staged, unstage it and tell the user.

Add any attribution trailers the session or the user's settings require at
the very end of the message, after the issue footer.

## Examples

```
feat(demo-site): add a 404 page

Visitors who follow a stale link got the host's bare error page with no way
back. The page uses root-absolute links so it works at any missing URL.

Refs #12
```

```
fix(factory): stop next from blocking on the backlog checkbox

`next` ticks a tracked file, so the clean-tree check failed on every
second run. The factory's own files no longer count as dirty.

Refs #7
```
