---
source: github.com/nextlevelbuilder/ui-ux-pro-max-skill
path: .claude/skills/ui-ux-pro-max/SKILL.md
lines: 165-165, 176-176, 178-178, 189-189, 192-192
commit: 10c940056cce709c05df020b40e7113d62b3a30e
licence: MIT
credit: none
---
The cache lives only in the main checkout. Use the main checkout's absolute path below. Never run factory/bin/uiux from the job worktree.

```bash
"<main checkout>/factory/bin/uiux" lookup ux <words>
"<main checkout>/factory/bin/uiux" lookup icons <words>
"<main checkout>/factory/bin/uiux" lookup stack <stack> <words>
```

Results are suggestions. The approved design system and the engineering standards floor override them.
Style, colour and typography searches and the design-system generator are for Shape only.
If the lookup reports an unsynced core or refuses, continue without the lookup and say so in the report.
