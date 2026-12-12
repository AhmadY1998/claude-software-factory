---
source: github.com/affaan-m/ECC
path: skills/prisma-patterns/SKILL.md
lines: 99-106, 114-119, 182-199, 262-266, 278-278, 280-296, 374-382
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
Prisma checks for code reviewers.
- `updateMany` and `deleteMany` return `{ count: n }`, never rows; flag code that reads records from the result.
- If you need the updated rows, use `updateManyAndReturn` (Prisma 6.2+, PostgreSQL/CockroachDB/SQLite; check the version) or `update` per row with the eligibility condition in its `where`; never select IDs and then update them without rechecking eligibility in the update's `where`.
- Backfills and other bulk updates carry the eligibility condition in their `where`, so a rerun touches only rows that still need it.
- Interactive `prisma.$transaction(async (tx) => ...)`: every query inside uses `tx`, never the outer `prisma` client.
- Array form for independent writes; interactive form only when a later step depends on an earlier result.
- No external calls (email, HTTP) inside an interactive transaction: they can outlast its timeout and close it. Call them outside; raise `timeout` only for genuine bulk work.
- Cursor pagination: `orderBy` ends with a unique field (`{ id: 'desc' }`) as tiebreak, `take: limit + 1` then pop to detect a next page, `cursor: { id }, skip: 1`.
- Offset pagination only where users jump to arbitrary pages (admin tables).
- `deleteMany` needs an explicit `where` (e.g. `{ authorId: userId }`); Prisma permits an unfiltered call, which deletes every row.
