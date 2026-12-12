---
source: github.com/affaan-m/ECC
path: skills/fastapi-patterns/SKILL.md
lines: 188-217, 268-284, 342-348, 389-389, 493-502, 507-514
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
FastAPI data scoping and auth plumbing, for builders and reviewers.
## Owner-scoped queries
- Queries for user-owned rows filter by the authenticated principal in the `where`, for the rows and the count:
```python
stmt = select(Item).where(Item.owner_id == current_user.id)
total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
items = (await db.scalars(stmt.order_by(Item.id).offset(skip).limit(limit))).all()
```
- Detail and update routes check ownership before any write (`if current_user.id != user_id: 403`, or load with the owner in the `where` and 404).
- Offset pagination needs a deterministic `order_by(Model.id)`; declare a typed `response_model` so hashes and internal fields never leave.
## Auth plumbing
- `get_current_user` decodes with an explicit `algorithms=[...]` list; decode errors and a missing `sub` give 401, as does a deleted user. Inactive users get 403 from a separate dependency.
- Tokens: PyJWT (`jwt.decode(token, key, algorithms=[...])`, catch `jwt.InvalidTokenError`). Passwords: a maintained Argon2 or bcrypt library.
## Schema and writes
- Schema changes go through migrations (e.g. Alembic) applied at deploy, not table creation at app startup.
- Uniqueness lives in a DB unique constraint: insert, no check-then-insert; on `IntegrityError` roll back, return 400/409 only when it names that constraint, re-raise anything else.
- Async routes use async SQLAlchemy (`await db.execute(select(...))`); sync DB calls block the event loop.
