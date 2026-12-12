---
source: github.com/affaan-m/ECC
path: skills/nestjs-patterns/SKILL.md
lines: 205-223
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
NestJS tests (builders and code reviewers).
- Add request-level tests for guards, validation pipes and exception filters: boot the real module and send HTTP requests to `app.getHttpServer()`.
```ts
const moduleRef = await Test.createTestingModule({ imports: [UsersModule] }).compile();
app = moduleRef.createNestApplication();
app.useGlobalPipes(new ValidationPipe({ whitelist: true, forbidNonWhitelisted: true, transform: true }));
await app.init();
```
- Reuse the same global pipes and filters in tests that you use in production.
- Unit-test providers for real; replace only their dependencies (repositories, HTTP clients) with fakes. Never mock the provider being tested.
- Cover each guard's deny path: a request without credentials, with the wrong role or for another user's record is refused.
