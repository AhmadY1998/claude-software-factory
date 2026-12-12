---
source: github.com/affaan-m/ECC
path: skills/django-celery/SKILL.md
lines: 229-235, 237-244, 375-380, 384-384, 389-397
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
Django + Celery: publish tasks only after the database commits.
- A task published inside a transaction can run before its rows are visible, or stay queued after rollback.
- Celery 5.4+: `delay_on_commit()` / `apply_async_on_commit()` are methods of `celery.contrib.django.task.DjangoTask` (a custom task base must subclass it); otherwise `transaction.on_commit(lambda: task.delay(pk))`.
```python
@transaction.atomic
def create_user(validated_username: str):
    user = User.objects.create(username=validated_username)
    send_welcome_email.delay_on_commit(user.pk)
```
- Default `@pytest.mark.django_db` (like Django `TestCase`) rolls each test back, so on-commit callbacks never run unless captured (`django_capture_on_commit_callbacks`; `TestCase`: `self.captureOnCommitCallbacks()`); `django_db(transaction=True)` really commits and runs them.
- Assert nothing is sent before the callbacks run, the recipient after, and nothing on rollback:
```python
with django_capture_on_commit_callbacks() as callbacks:  # CELERY_TASK_ALWAYS_EAGER = True, locmem mail
    response = client.post('/api/users/', {'email': 'new@example.com', 'password': 'strongpass123'})
assert response.status_code == 201 and mail.outbox == []  # nothing sent before commit
for callback in callbacks: callback()
assert [m.to for m in mail.outbox] == [['new@example.com']]
class Rollback(Exception): pass
with django_capture_on_commit_callbacks() as callbacks, suppress(Rollback), transaction.atomic():
    create_user('ann'); raise Rollback  # rolled back
assert callbacks == []
assert len(mail.outbox) == 1  # unchanged
```
- Eager mode proves task choice and arguments, not serialization, routing, retries or worker delivery.
