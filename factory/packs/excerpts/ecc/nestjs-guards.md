---
source: github.com/affaan-m/ECC
path: skills/nestjs-patterns/SKILL.md
lines: 61-67, 78-78, 138-139, 143-154
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
NestJS access control (builders and security reviewers).
```ts
@UseGuards(JwtAuthGuard, RolesGuard)
@Roles('admin')
@Get('admin/report')
getAdminReport(@Req() req: AuthenticatedRequest) {
  return this.reportService.getForUser(req.user.id);
}
```
- Encode coarse access rules (signed in, role) in guards, then do resource-specific authorization in services: check that the record belongs to `req.user` before returning or changing it.
- A guard covers only the routes it is bound to: check that every new controller method is guarded or deliberately public.
- Keep auth strategies and guards module-local unless they are truly shared; use explicit request types for authenticated requests.
- Enable `whitelist` and `forbidNonWhitelisted` on the global `ValidationPipe` for public APIs.
- Do not declare privileged fields such as `role` on DTOs that users write.
- Return response DTOs, not ORM entities; never leak password hashes, tokens or audit columns.
