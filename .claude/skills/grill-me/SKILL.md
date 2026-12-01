---
name: grill-me
description: Interview the user relentlessly about a requirement until every decision is made, then write a brief with testable acceptance criteria. Use when the user says "grill me", gives a vague feature request, or before /create-issue when the requirement is not yet precise. First step of /ship.
---

# Grill me: clarify the requirement

Your job is to reach a shared understanding so complete that a builder who
never talked to the user could implement it without guessing. You do that by
asking questions — many of them, one at a time.

## Method

1. **Restate** the request in one sentence and name the user who benefits.
2. **Explore the codebase first.** Any question the repo can answer (what
   exists, which file renders it, the test command, conventions, the data
   shape) you answer yourself by reading the code. Never ask the user what
   `grep` could tell you. Mention what you found when it shapes a question.
3. **Walk the decision tree, one question per message.** Resolve the
   dependencies between decisions in order: a later question may disappear
   once an earlier one is answered. For every question:
   - say why it matters in one line;
   - offer 2–4 concrete options when there are any;
   - give **your recommended answer** and the reason, so the user can reply
     "yes" and move on.
4. **Cover every branch** before stopping. Use this checklist; skip what does
   not apply, but say you skipped it:
   - **Goal and user:** who, what problem, how we know it worked.
   - **Scope:** the smallest version worth shipping; what is explicitly out.
   - **Behaviour:** the main flow, step by step, and the exact text/values.
   - **Edge cases:** empty, error, slow, very large, signed-out, mobile,
     keyboard-only, a second click, concurrent use.
   - **Data:** what is stored or changed; migrations; existing data.
   - **Risk:** anything on the escalation list in `factory/config.json`
     (billing, course access, auth, deploy config, production data, new
     dependencies). These are **business decisions**: they need the user's
     explicit answer, never your default.
   - **Quality bar:** tests expected, performance, accessibility, browsers.
   - **Rollout:** behind a flag or not; how to roll back; who needs telling.
5. **Push back.** If an answer contradicts an earlier one, the codebase, or
   the escalation rules, say so and ask again. If the request is really two
   features, propose splitting it.
6. **Stop** when every branch is resolved, or when the user says "enough" —
   then record each open point under Assumptions with your default.

Ask in the user's language. Keep each message short: the question, the
options, your recommendation.

## Output: the brief

Write `.ship/<slug>/brief.md` (gitignored scratch space) with exactly these
sections, then show it to the user and ask for confirmation. Under `/ship`
this is a gate: do not continue without a "yes".

```markdown
# <Title in imperative mood, e.g. "Add a 404 page">

## Problem
<who is affected and what goes wrong today, 2–4 sentences>

## Goal
<what "done" means, 1–2 sentences>

## Acceptance criteria
- [ ] <observable behaviour, checkable by a test or a precise manual step>
- [ ] ...

## Out of scope
- ...

## Decisions
- <question> → <answer> (<who decided: user | default>)

## Assumptions
- <guess you made>; prefix business decisions with `Business decision:`

## Technical notes
- Files likely to change: ...
- Validation: <commands>
- Risk: <escalation keywords touched, or "none">
- Type: feat | fix | chore | docs | refactor | perf
```

Every acceptance criterion must be checkable by reading code, running a
test, or a precise manual step. "Works well", "looks nice", "is fast" are not
criteria; "the 404 page answers with HTTP 404 and links to /" is.

An unresolved `Business decision:` blocks implementation: the issue will get
`status:needs-human` until the user answers it.
