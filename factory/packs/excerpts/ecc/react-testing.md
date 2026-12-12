---
source: github.com/affaan-m/ECC
path: skills/react-testing/SKILL.md
lines: 24-36, 53-55, 70-72, 91-93, 108-108, 112-112, 133-138, 223-224, 239-245, 249-255, 312-317
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
React behaviour tests (builders and code reviewers).
- Test what the user sees and does: render with the production providers, interact through accessible queries (role, label) and `userEvent`, assert visible output and observable side effects (callback fired, request sent).
- Do not inspect component state, props passed to children or which hooks were called; do not assert render counts or DOM structure users cannot see.
- Query by `getByRole` or `getByLabelText` first; `getByTestId` is the escape hatch. `queryBy*` asserts absence; `findBy*` waits for elements that appear after async work.
- `await` every `userEvent` call; call `userEvent.setup()` once per test; prefer `userEvent` to `fireEvent`.
- Never `setTimeout` + assertion: use `findBy*`, `waitFor` or `waitForElementToBeRemoved`.
- Stub HTTP at the network layer with MSW and `onUnhandledRequest: "error"`, so the component, hooks and fetch library run as in production.
- Test hooks through their public API with `renderHook`; wrap state changes in `act`.
- Run `axe` on interactive components (labels, ARIA, alt text, heading order). JSDOM has no real CSS engine: check contrast and layout in a real browser.
- Avoid DOM snapshots of components: they break on styling changes and test structure, not behaviour.
Anti-patterns:
- `container.querySelector(...)`: bypasses accessible queries, so tests pass where real users fail.
- Mocking React or framework hooks; replacing child components by default (only when a child has heavy side effects).
- Ignoring `act()` warnings (they signal real bugs); sharing mutable state across tests.
