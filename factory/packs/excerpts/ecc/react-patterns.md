---
source: github.com/affaan-m/ECC
path: skills/react-patterns/SKILL.md
lines: 44-44, 48-48, 58-61, 66-81, 110-114, 126-128, 178-178, 244-244, 249-252
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
React component rules for builders.
- Render is a pure function of props and state: derive values during render. Derived state in `useEffect` adds a render, can desync and hides the data flow.
- Effects, mutations, network calls and subscriptions live in event handlers or `useEffect`, never in the render body.
- Hooks at the top level only, never conditional; clean up every subscription, interval and listener; use the functional updater (`setX(prev => prev + 1)`) when new state depends on old.
- Do not memoize by default: add `useMemo`/`useCallback` only when a profiler or a dependency chain proves it matters.
- State location: one component → `useState`; parent and a few descendants → lift to the nearest common ancestor; distant branches with low-frequency reads (theme, auth, locale) → Context; high-frequency shared updates → an external store; server data → TanStack Query, SWR or RSC fetch.
- Avoid `useEffect` + `fetch` for application data: race conditions, no cache, no retry.
- Server → Client: pass serializable props or `children`. Never import a Server Component from a Client Component file; compose through `children`.
- Client → Server: call Server Actions imported from a `"use server"` module, through `<form action>` or event handlers; each action authorizes its own inputs.
- Place Suspense boundaries close to the data. Error boundaries catch render errors, not errors in event handlers or async code.
- Give list items stable `key` props (database id, not array index).
Accessibility:
- Render semantic HTML (`<button>`, `<a>`, `<nav>`, `<main>`) before reaching for `role` attributes.
- Every interactive element is reachable by keyboard.
- Form inputs need labels: `<label htmlFor>`, or `aria-label` when only an icon labels them visually.
- Manage focus on route changes and modal open/close.
