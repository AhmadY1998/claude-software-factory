---
source: github.com/affaan-m/ECC
path: skills/react-patterns/SKILL.md
lines: 88-93
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
Next.js 15+ request APIs are async; await them (builders and code reviewers).
- Pages get `params` and `searchParams` props as Promises; layouts, route handlers and `generateMetadata` get `params` as a Promise (route handlers read the query from `request.nextUrl.searchParams`). `cookies()`, `headers()` and `draftMode()` are async.
- Version-scoped: Next 15 still allows sync access with a deprecation warning; Next 16 removes it. Flag any synchronous use of the unresolved value (property reads, spreading, `Object.keys`, iterating `headers()`/`cookies()`); `await`, `React.use()` in a Client Component, or passing the promise on to a consumer that resolves it are all valid.
```tsx
export default async function ProductPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const product = await db.product.findUnique({ where: { id } });
  return product ? <ProductView product={product} /> : notFound();
}
```
