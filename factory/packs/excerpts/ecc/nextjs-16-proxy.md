---
source: github.com/affaan-m/ECC
path: skills/nextjs-turbopack/SKILL.md
lines: 14-15, 23-23, 43-50
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
Next.js 16 file and bundler facts (builders and code reviewers).
- Next.js 16 introduces `proxy.ts` for what `middleware.ts` did. The change follows the Next.js version, not the bundler.
- In 16, `middleware.ts` is deprecated, not removed, and is still supported for the Edge runtime: do not flag it as broken; at most note the deprecation.
- Put `proxy.ts` at the project root, or at `src/proxy.ts` when the app uses `src/app`.
- Do not flag `proxy.ts` as a misnamed or missing middleware file in Next.js 16 projects. Do not ask for a rename to `middleware.ts`.
- From Next.js 16, `next dev` runs Turbopack unless disabled. Use webpack (`--webpack`) only for a Turbopack bug or a webpack-only plugin.
