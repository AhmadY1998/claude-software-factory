---
source: github.com/affaan-m/ECC
path: skills/nuxt4-patterns/SKILL.md
lines: 22-23, 25-26, 35-35
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
- The first render is deterministic: no `Date.now()`, `Math.random()`, browser-only APIs or storage reads in SSR-rendered template state; browser-only logic sits behind `onMounted()`, `import.meta.client`, `ClientOnly` or a `.client.vue` component.
- SSR-rendered markup is not driven by `route.fullPath` (URL fragments are client-only), and `ssr: false` is an escape hatch for truly browser-only areas, not a fix for mismatches.
- Data loaded lazily (`lazy: true`, `useLazyFetch()`, `useLazyAsyncData()`) handles `status === 'pending'` in the UI.
