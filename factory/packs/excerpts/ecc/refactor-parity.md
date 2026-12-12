---
source: github.com/affaan-m/ECC
path: skills/ai-regression-testing/SKILL.md
lines: 253-264, 275-277
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
Refactor parity: behaviour stays the same; prove the old and new paths agree.
- Every path serving the same request returns the same shape; a field added to one path only is a regression.
```ts
// FAIL: field added to one path only
if (isSandboxMode()) return { data: { id, email, name } };
return { data: { id, email, name, notification_settings } };
// PASS: both paths return the same shape
if (isSandboxMode()) return { data: { id, email, name, notification_settings: null } };
return { data: { id, email, name, notification_settings } };
```
- Assert every required field on the real response:
```ts
for (const field of REQUIRED_FIELDS) expect(json.data).toHaveProperty(field);
```
- Before refactoring, add characterisation tests pinning today's outputs and side effects for the inputs the change touches; they pass before and after, unchanged.
