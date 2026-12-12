---
source: github.com/affaan-m/ECC
path: skills/prisma-patterns/SKILL.md
lines: 88-97
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
Prisma response shaping, for security reviewers.
- Never return raw Prisma models from an API: they carry `passwordHash`, `deletedAt` and other internal fields.
- BAD: `return await prisma.user.findUniqueOrThrow({ where: { id } });`
- GOOD: `findUniqueOrThrow({ where: { id }, select: { id: true, name: true, email: true } })`, or map to an explicit DTO `{ id, name, email }`.
