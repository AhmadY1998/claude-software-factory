# Authoring skill packs

Each entry in `manifest.json` names an excerpt, an integer priority, and one or
more stages from `skill_packs.caps` in `factory/config.json`. Run
`factory/bin/skill-path pack <job> <stage>` to see the selected paths. Selection
walks matching entries by descending priority, then by ID. It skips any
excerpt that exceeds the stage's remaining line budget and keeps walking.

A base entry uses `"when": {}` or omits `when`. Both forms select marked and
legacy jobs. Use `"when": [{}]` to select every marked job. For a conditional
entry, keys in an object must all match and objects in an array are alternatives.
For example, `"when": {"stacks": ["vue", "vite"]}` matches either stack.

Place an excerpt with ID `<namespace>:<name>` at
`excerpts/<namespace>/<name>.md`. Record `source`, `path`, `lines`, `commit`,
`licence`, and `credit` in its front matter. Put the source, pin, and licence
in `THIRD_PARTY_NOTICES.md`, and add any named credit under `Credits`. Run
`factory/bin/skill-path --check-excerpts` before reviewing the selection.

`pocock:<name>` resolves an installed plugin skill and uses zero lines of the
excerpt budget. If a selected Pocock skill is missing, the whole pack fails
with exit status 1 and no paths on stdout. Use the namespaced ID for direct
lookup. `factory/bin/skill-path ../to-tickets` fails with `unknown excerpt`.
