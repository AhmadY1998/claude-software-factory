---
source: github.com/affaan-m/ECC
path: skills/change-impact/SKILL.md
lines: 9-9, 23-23, 55-58, 60-60, 62-62, 80-80, 84-84
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
Apply these change-impact questions only when the change crosses modules (callers, data shape, contracts, migrations, config, rollout); skip them otherwise.
Use evidence from real imports and calls, routes, schemas and config found with the Grep tool, not directory names. Mark what you cannot verify `unverified`.
1. Code: which entry points, direct callers, downstream consumers, generated artifacts and compatibility layers are affected?
2. Data: do schemas, migrations, historical data, serialization, caches or idempotency keys change?
3. Interfaces: do APIs, messages, file formats or CLIs change? Who are the consumers and providers?
4. Tests: which acceptance criteria, contract tests and regression commands prove the change correct?
5. Config: which settings, env vars or flags change, and with what effect?
6. Release: what are the deployment order, compatibility window, data recovery steps, rollback command and irreversible effects?
7. Does the planned scope solve the original problem in the issue?
8. Will it leave temporary code, compatibility logic, unfinished migration steps or follow-up issues? Name them.
