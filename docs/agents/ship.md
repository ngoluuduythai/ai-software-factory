# /ship configuration

Read by the /ship skills (/feature, /test, /pr-review, /shipping, /deploy). In other
repos `npx github:ngoluuduythai/ai-software-factory` writes a first draft of this file.

## Branch

Default branch: `main`

## Setup

Run in every new worktree before validating.

```bash
python3 -m pip install --quiet pytest
```

## Validation

Commands that must pass before a PR opens and before it lands. One per line.

```bash
python3 -m pytest tests -q
python3 scripts/validate_site.py demo-site
python3 scripts/smoke_test.py --serve demo-site
```

## Preview

Command: `python3 -m http.server -d demo-site 8765`
URL: http://localhost:8765

## Escalation

A change that touches any of these needs a human "yes" before it lands
(label it `risk:escalation`): stripe, billing, course access, unpaywall,
certificate, auth, firestore.rules, deploy or hosting config, email,
production data, new dependency, any business decision.

(`factory/config.json` `escalateOn` is the same list for the local factory loop.)

## Production

Kind: `workflow` (GitHub Pages)
Workflow: `deploy.yml`
Environment: `github-pages` (a required reviewer approves every deploy)
Live URL: the repo's GitHub Pages URL (`gh api repos/{owner}/{repo}/pages -q .html_url`)
Smoke test: `python3 scripts/smoke_test.py <live url> --retries 6 --delay 10 --expect-404-page`
