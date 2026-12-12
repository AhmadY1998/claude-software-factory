---
source: github.com/affaan-m/ECC
path: skills/postgres-patterns/SKILL.md
lines: 64-67, 148-148
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: Supabase team
---
Postgres row-level security review, for security reviewers (derived from Supabase Agent Skills, MIT).
```sql
CREATE POLICY orders_owner ON orders
  USING (user_id = (SELECT current_setting('app.current_user_id', true)::bigint));
```
- Wrap the identity lookup in `SELECT` so it is evaluated once per query, not once per row.
- The app sets the identity inside each transaction (`SELECT set_config('app.current_user_id', $1, true)`), with `$1` taken by trusted server code from the authenticated principal, never from request input, and no client-controlled SQL able to set it; transaction-local scope means a pooled connection cannot carry it into another request; when unset, the policy matches no rows or errors.
- Without RLS, the same owner filter is enforced in every app query that touches the table; check each one.
- Policies apply only after `ALTER TABLE orders ENABLE ROW LEVEL SECURITY`; the table owner bypasses them unless `FORCE ROW LEVEL SECURITY` is set, and superusers and `BYPASSRLS` roles always bypass them, so the app must not connect as any of these.
