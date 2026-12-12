---
source: github.com/affaan-m/ECC
path: skills/vite-patterns/SKILL.md
lines: 76-76, 99-99, 152-152, 170-170, 181-192, 200-204, 210-210, 397-398
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
Vite env exposure (builders and security reviewers).
- Only vars with the `envPrefix` (default `VITE_`) reach client code as `import.meta.env.*`, and each is statically inlined into the client bundle at build time. Minification, encoding and disabling source maps do not hide it.
- Only public values (API URLs, feature flags, public keys) go in `VITE_` vars. Secrets (API tokens, database URLs, private keys) stay server-side behind an API.
- Never widen `envPrefix` to a prefix that secret vars use.
- `loadEnv(mode, process.cwd(), '')` loads ALL env vars, and anything passed on through `define` is inlined into client code. Load only what you mean to publish:
```ts
const env = loadEnv(mode, process.cwd()) // VITE_ prefixed only
```
- Keep production `sourcemap: false` unless the maps go to an error tracker and are deleted locally afterward.
- Gitignore `.env.local` and `.env.*.local` (local secret overrides).
- `vite build` transpiles but does not type-check: run `tsc --noEmit` (or `vite-plugin-checker`) in CI.
