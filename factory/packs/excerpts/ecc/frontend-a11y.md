---
source: github.com/affaan-m/ECC
path: skills/frontend-a11y/SKILL.md
lines: 218-218, 430-431, 433-433, 435-437
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
- Every `<input>`, `<select>` and `<textarea>` has a connected `<label>`; icon-only buttons have an `aria-label`.
- Link each field error to its input with `aria-describedby`; announce ordinary status and feedback politely (`role="status"`, `aria-live="polite"`); keep `role="alert"` for urgent messages that need attention at once.
- Modals restore focus on close; dynamic content updates use a live region; animations respect `prefers-reduced-motion`.
- Tab through the page and check whether sticky UI fully covers any focused control. [WCAG 2.2 SC 2.4.11](https://www.w3.org/TR/WCAG22/#focus-not-obscured-minimum)
- Measure pointer targets against 24 × 24 CSS pixels and verify any claimed exception. [WCAG 2.2 SC 2.5.8](https://www.w3.org/TR/WCAG22/#target-size-minimum)
- Try each drag action using a pointer without dragging and verify any claimed exception. [WCAG 2.2 SC 2.5.7](https://www.w3.org/TR/WCAG22/#dragging-movements)
