---
source: github.com/affaan-m/ECC
path: skills/react-performance/SKILL.md
lines: 187-202, 235-241
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: Vercel Labs
---
Next.js server actions and route handlers: authorization rules for builders and security reviewers.
- Every `"use server"` function is a public endpoint. Authenticate AND authorize inside the action; never rely on the calling Client Component's gating.
- Route handlers (`route.ts`) are public endpoints too and get the same checks; a middleware or proxy check does not replace them.
- Validate every ID from form data, params or the body (schema parse or `typeof` check, never `String()` coercion), then check that the session user owns the record (or holds the role) before reading or writing it.
- Define actions in a `"use server"` module and import them into Client Components.
```ts
"use server";
export async function deleteUser(formData: FormData) {
  const session = await getSession(); if (!session?.user) throw new Error("Unauthorized");
  const targetId = formData.get("id");
  if (typeof targetId !== "string" || targetId === "") throw new Error("Bad request");
  if (session.user.role !== "admin" && session.user.id !== targetId) throw new Error("Forbidden");
  await db.user.delete({ where: { id: targetId } });
}
```
- Server module state is shared across all requests (a race between users): use request-scoped storage. Pass Client Components only the fields they need.
