---
source: github.com/affaan-m/ECC
path: skills/react-performance/SKILL.md
lines: 39-101, 108-126, 131-145, 157-170, 204-222, 239-241, 322-352, 378-380, 415-425, 433-439, 458-464, 470-478
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: Vercel Labs
---
React/Next.js performance checks for code reviewers. Flag these on hot paths or where a measurement shows the cost; skip micro-optimisations.
- Waterfalls: independent `await`s run in sequence. Use `Promise.all`, start promises early and await late, and check cheap sync conditions before awaiting remote data.
- Server Components: sibling awaits in one component serialize; split them into child components so they fetch in parallel.
- Barrel imports pull the whole module graph into first-load JS: import directly, or list the package in Next.js `optimizePackageImports`.
- Heavy client-only components: `next/dynamic`. Third-party scripts load after hydration (`next/script` with `afterInteractive` or `lazyOnload`).
- `React.cache()` dedupes within one request only; data that does not vary per request needs a cross-request cache.
- Pass Client Components only the fields they need; data rendered into several Client Components is serialized once per consumer.
- Re-renders: hoist default non-primitive props (`items ?? []` breaks `memo`); use primitive effect deps; subscribe to derived booleans, not raw store values; never define components inside components.
- Use `memo` only where profiling shows an expensive render with mostly equal props; `useMemo` on simple primitives is overhead.
- `{count && <Badge />}` renders `0`; use a ternary.
- Long lists: `content-visibility: auto` lets the browser skip offscreen rows.
- `suppressHydrationWarning` only on known-divergent leaf nodes, never on a tree with children.
