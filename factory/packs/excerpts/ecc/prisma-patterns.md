---
source: github.com/affaan-m/ECC
path: skills/prisma-patterns/SKILL.md
lines: 88-97, 99-120, 178-199, 262-266, 278-297, 374-382
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---

### DTO mapping
Never return raw Prisma entities from API responses — map to response DTOs to control exposed fields:

```ts
const user = await prisma.user.findUniqueOrThrow({ where: { id } });
return { id: user.id, name: user.name, email: user.email };
```

### Transaction Form Selection
- Independent operations: array form.
- Later step depends on an earlier result: interactive form.
- Keep external calls (email, HTTP) outside interactive transactions.

```ts
// Interactive form — use tx client only, never the outer prisma client
const post = await prisma.$transaction(async (tx) => {
  const user = await tx.user.findUniqueOrThrow({ where: { id } });
  if (user.role !== 'ADMIN') throw new Error('Forbidden');
  return tx.post.create({ data: { title, authorId: user.id } });
});
```

### Cursor Pagination


```ts
async function getPosts(cursor?: string, limit = 20) {
  if (!Number.isInteger(limit) || limit < 1 || limit > 100) {
    throw new RangeError('limit must be an integer from 1 to 100');
  }
  const items = await prisma.post.findMany({
    where: { published: true },
    orderBy: [{ createdAt: 'desc' }, { id: 'desc' }],
    take: limit + 1,
    ...(cursor && { cursor: { id: cursor }, skip: 1 }),
  });
  const hasNextPage = items.length > limit;
  if (hasNextPage) items.pop();
  return { items, nextCursor: hasNextPage ? items[items.length - 1].id : null };
}
```

Fetch `limit + 1` and pop to detect `hasNextPage` without an extra count query.
Always include a unique field (e.g. `id`) as a secondary `orderBy` to prevent unstable pagination when multiple rows share the same timestamp.

### Bulk results
`updateMany` and `deleteMany` return `{ count: n }`.

If you need the updated rows, use `updateManyAndReturn` (Prisma 6.2+, PostgreSQL/CockroachDB/SQLite; check the version) or `update` per row with the eligibility condition in its `where`. Never select IDs and then update them without rechecking eligibility in the update's `where`.

### Bulk deletion
Prisma permits unfiltered `deleteMany`. Always include an explicit `where` as a safeguard.

```ts
await prisma.post.deleteMany({ where: { authorId: userId } });
```
