# Triage Labels

The skills speak in terms of five canonical triage roles. This file maps those
roles to the label strings in this repo (created by `scripts/setup-github.sh`).

| Label in mattpocock/skills | Label in our tracker | Meaning                                  |
| -------------------------- | -------------------- | ---------------------------------------- |
| `needs-triage`             | `needs-triage`       | Maintainer needs to evaluate this issue  |
| `needs-info`               | `needs-info`         | Waiting on reporter for more information |
| `ready-for-agent`          | `ready-for-agent`    | Fully specified, ready for an AFK agent  |
| `ready-for-human`          | `ready-for-human`    | Requires human implementation            |
| `wontfix`                  | `wontfix`            | Will not be actioned                     |

Created by `scripts/setup-github.sh` and `ship-init` from `scripts/labels.txt`.

Category roles use GitHub's default labels: `bug` and `enhancement`.

## Labels the rest of the workflow adds

| Label | Set by | Meaning |
|---|---|---|
| `in-progress` | `/feature` | An agent or person has claimed the ticket; nobody else starts it |
| `risk:escalation` | `/to-spec`, `/to-tickets`, `/feature`, `/shipping` | Touches `escalateOn` in `factory/config.json`; a human must say yes before it lands |
| `claude:implement` | a human | The Claude GitHub Action runs `/feature` on the ticket |
| `claude:review` | a human | The Claude GitHub Action verifies the PR (`/pr-review` + `/test`) |

There is one state machine, from triage to production:

```
needs-triage ─┬─> needs-info ──(reply)──> needs-triage
              ├─> wontfix
              ├─> ready-for-human
              └─> ready-for-agent ─> in-progress ─> PR open ─> PR merged (ticket closed) ─> deployed
```

Tickets made by `/to-spec` and `/to-tickets` start at `ready-for-agent`;
`/triage` is only for issues that arrive raw.
