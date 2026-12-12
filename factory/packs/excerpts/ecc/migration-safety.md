---
source: github.com/affaan-m/ECC
path: skills/database-migrations/SKILL.md
lines: 23-23, 25-26, 32-36, 57-61, 79-86, 102-110, 113-113, 130-135, 460-477, 499-499, 502-502
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
Migration safety for builders and code reviewers.
## Lock duration
- No table rewrite does not mean no lock: `ADD COLUMN` takes `ACCESS EXCLUSIVE`, held until the transaction ends. Keep the transaction short; set `lock_timeout` to bound the wait.
- Also set `statement_timeout`, so one slow statement cannot hold its lock open; retry on timeout (for a concurrent index, after the recovery step below).
- A volatile default (`clock_timestamp()`) rewrites the table; the PostgreSQL 11+ fast path covers non-volatile defaults only.
- On populated tables a new column is nullable or has a default compatible with its constraints: add nullable, backfill, then set NOT NULL.
## Indexes
- Existing tables: `CREATE INDEX CONCURRENTLY` (plain `CREATE INDEX` blocks writes). `CONCURRENTLY` cannot run inside a transaction block.
- A failed or cancelled `CREATE INDEX CONCURRENTLY` can leave an INVALID index: check `pg_index.indisvalid` for that name, `DROP INDEX CONCURRENTLY` it only if it exists and is invalid, then retry.
- Django: its own migration with `atomic = False`, using `AddIndexConcurrently` or `RunSQL`; in any tool, check it does not wrap the file in a transaction.
## Backfills that always terminate
- Data backfill is a separate migration from the schema change. Walk the primary key in bounded ranges, one commit per range, copying the current value in the same `UPDATE`:
```sql
BEGIN;
SET LOCAL lock_timeout = '2s';
UPDATE users SET display_name = username
WHERE id > :cursor AND id <= LEAST(:cursor + 10000, :max_id)
  AND display_name IS DISTINCT FROM username;
COMMIT;
```
- Capture `:max_id` (the high-water mark) before the first range, and stop at once when it is NULL (empty table); advance the cursor and stop once it reaches `:max_id` (dual writes cover newer rows). Never loop until no row matches the filter. Checkpoint only after commit; retry failed batches.
## Expand-contract (mixed-version deploys)
1. Expand: add the new column (nullable or default); deploy an app that reads old and writes both atomically.
2. Drain old-only writers; backfill; require zero mismatches before switching reads.
3. Deploy reads from new, still writing both through the rollback window.
4. Contract: after the window, move constraints and dependencies, deploy new-only, then drop the old column in a separate migration. Remove code references before any drop.
## Recovery
- Each migration states a tested way back or forward: a DOWN that was actually run, or a named forward fix, plus its irreversible effects (dropped or overwritten data). "No reverse needed" is not a plan.
- Never edit a migration that has run in production. Test against production-sized data: what works on 100 rows may lock on 10M.
