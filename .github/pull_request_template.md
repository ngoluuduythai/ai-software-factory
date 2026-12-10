<!-- Title: a Conventional Commit header, e.g. `feat(demo-site): add a 404 page`. It becomes the squash commit. -->

## Summary

<!-- What changed and why, in 2–4 sentences. -->

Closes #

## Acceptance criteria → evidence

| Criterion | Proof (test, check, screenshot) |
|---|---|
|  |  |

## Validation

- [ ] `python3 -m pytest tests -q`
- [ ] `python3 scripts/validate_site.py demo-site`
- [ ] `python3 scripts/smoke_test.py --serve demo-site`
- [ ] Commits and title pass `.claude/ship/gh_flow.py` lint

## Risk

<!-- "none", or which item of the escalation list it touches (billing, course access, auth,
deploy/hosting config, email, production data, new dependency). Add the `risk:escalation` label. -->

none
