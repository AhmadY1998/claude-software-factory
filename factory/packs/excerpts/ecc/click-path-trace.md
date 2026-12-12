---
source: github.com/affaan-m/ECC
path: skills/click-path-audit/SKILL.md
lines: 30-42
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
- For every changed interactive control, identify its handler (onClick, onSubmit, onChange and so on) and trace every call in it, in order: what state each call reads, what state it writes, its side effects on shared state, and any state it resets or clears.
- Check that no later call undoes an earlier change, that the final state is what the user expects from the control's label, and that async calls cannot resolve in the wrong order.
- Trace through the code to the saved state the control promises and use the T5 browser-test evidence for what ran; never sign in or submit a form to check it.
