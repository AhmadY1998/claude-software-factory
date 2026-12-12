---
source: github.com/affaan-m/ECC
path: skills/typescript-patterns/SKILL.md
lines: 25-25, 45-45, 55-57, 96-96, 133-157, 217-232, 237-237, 251-254, 310-310, 320-326, 332-332, 346-346, 562-562, 566-567, 572-572
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
TypeScript types at boundaries (builders and code reviewers).
- `strict: true` is the baseline; `noUncheckedIndexedAccess` makes array and record access possibly undefined. Code that fails under strict is a migration task, not a reason to turn it off.
- `any` disables checking exactly where bugs hide, at the boundary with untrusted data. Never use `any` as a speed hack: take `unknown` and narrow it.
- Validate at the boundary, trust inside: API handlers, message consumers and file loaders parse untrusted data once with a schema (for example Zod) or a type guard, then carry the refined type through the domain.
```ts
const userInputSchema = z.object({ age: z.number().int().min(0).max(150) })
export type UserInput = z.infer<typeof userInputSchema>
const input: UserInput = userInputSchema.parse(rawBody) // once, at the edge
```
- Read I/O as `unknown` (`const data: unknown = await response.json()`), then a type predicate (`value is User`) or an assertion function (`asserts value is T`) before use.
- `as` casts that bypass a check you did not perform are bugs: validate, then cast, and keep the cast inside the module that validates.
- Exported functions get explicit parameter and return types; locals use inference.
- Model multi-shape values as discriminated unions; end the `switch` with `assertNever(value: never)` so a missing branch fails to compile.
- Catch as `unknown`, narrow with `instanceof Error`, rewrap with `new Error(message, { cause })`. No silent `catch {}`.
- Expected failures (validation, not-found, conflict) go in a `Result` union; exceptions are for the unexpected.
- Keep typescript-eslint recommended-type-checked (`no-unsafe-*` rules) on; slowness is a project-structure signal, not a reason to disable it.
