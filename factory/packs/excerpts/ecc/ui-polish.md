---
source: github.com/affaan-m/ECC
path: skills/make-interfaces-feel-better/SKILL.md
lines: 38-40, 54-55, 123-125
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: linus707
---
- Optical alignment: geometric centering is not always visual centering. Icon buttons, play triangles, arrows, stars and asymmetric icons often need a small offset; fix the SVG when possible, otherwise adjust with a pixel-level margin or padding change.
- Use `font-variant-numeric: tabular-nums` for counters, timers, prices, tables and other updating numbers.
- Hit areas: interactive controls should have at least a 40x40px hit area, ideally 44x44px where the layout allows it. Expand with a pseudo-element when the visible icon is smaller, but do not let expanded hit areas overlap.
- 40-44px is a polish preference, not a pass or fail rule; the WCAG 2.2 24x24 CSS px minimum belongs to the UX review.
