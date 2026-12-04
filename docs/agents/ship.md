# /ship per-repo configuration

Read by `/feature`, `/test`, `/pr-review`, `/shipping` and `/deploy`. Edit it
to fit this repo; `ship-init` writes a first draft for new repos.

## Validation

Commands that must pass before a PR opens and before it lands. One per line.

```bash
python3 -m pytest tests -q
python3 scripts/validate_site.py demo-site
python3 scripts/smoke_test.py --serve demo-site --expect-404-page
```

## Escalation

A change that touches any of these needs a human "yes" before it lands
(label it `risk:escalation`): stripe, billing, course access, unpaywall,
certificate, auth, firestore.rules, deploy or hosting config, email,
production data, new dependency, any business decision.

(`factory/config.json` `escalateOn` is the same list for the local factory loop.)

## Production

Environment: `github-pages`. Deploy workflow: `deploy.yml`. Live URL: the
repo's GitHub Pages URL. Smoke test: `python3 scripts/smoke_test.py <url>`.
