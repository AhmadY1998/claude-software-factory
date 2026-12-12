---
source: github.com/affaan-m/ECC
path: skills/postgres-patterns/SKILL.md
lines: 22-31, 45-62, 78-80, 97-97, 107-111, 148-148
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: Supabase team
---
Postgres indexing for builders and code reviewers (derived from Supabase Agent Skills, MIT).
- `WHERE col = v` or `col > v`: B-tree (default), `CREATE INDEX idx ON t (col)`.
- `WHERE a = x AND b > y`: composite `(a, b)`, equality columns first, then range columns.
- `jsonb @>` and full-text `tsv @@`: GIN, `USING gin (col)`. Time-series ranges: BRIN, `USING brin (col)`.
- Covering: `CREATE INDEX idx ON users (email) INCLUDE (name, created_at)` can serve that SELECT without a table lookup.
- Partial: `CREATE INDEX idx ON users (email) WHERE deleted_at IS NULL` is smaller.
- Keyset pagination instead of OFFSET: `WHERE id > $last_id ORDER BY id LIMIT 20`.
- On a live table use `CREATE INDEX CONCURRENTLY`, which cannot run inside a transaction block.
- Index foreign keys used in joins and cascading deletes. A composite key needs one index whose leading columns are all of its columns; INCLUDE columns, unusable indexes and separate single-column indexes do not cover it.
- Slow queries: `pg_stat_statements` ordered by `mean_exec_time` (column name from PostgreSQL 13).
