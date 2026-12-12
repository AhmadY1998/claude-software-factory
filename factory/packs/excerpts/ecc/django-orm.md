---
source: github.com/affaan-m/ECC
path: skills/django-patterns/SKILL.md
lines: 187-187, 208-218, 241-247, 263-266, 401-401, 486-506, 509-521, 664-682, 694-698
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
Django ORM traps for builders and code reviewers.
## N+1 queries
- A loop that reads `product.category.name` runs one query per row.
- `select_related('category')` for foreign keys and one-to-one (one JOIN); `prefetch_related('tags')` for many-to-many and reverse relations (one extra query).
- Put them in QuerySet methods (`ProductQuerySet.with_category()`, `objects = ProductQuerySet.as_manager()`) and in DRF viewset querysets: `Product.objects.select_related('category').prefetch_related('tags')`.
- Reviewers: check list views and serializers that read related fields.
## Transactions
- Multi-write operations run under `@transaction.atomic`: the order, its items and the cart clear commit or roll back together.
- Keep external calls (payment gateway, email) out of the atomic block.
- Trigger post-write side effects with `transaction.on_commit(...)`.
## Constraints and indexes
- Enforce invariants in the database, not only in validators:
Django 5.1+ names this keyword `condition`; older versions use `check`, which 5.1 deprecates, so check the project's Django version.
- `models.CheckConstraint(condition=models.Q(price__gte=0), name='price_non_negative')`
- Index the columns you filter and sort by: `models.Index(fields=['category', 'is_active'])`, `models.Index(fields=['-created_at'])`.
- `unique=True` already creates an index; do not add a second one on the same field.
