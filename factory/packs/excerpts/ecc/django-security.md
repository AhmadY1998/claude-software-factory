---
source: github.com/affaan-m/ECC
path: skills/django-security/SKILL.md
lines: 145-147, 153-160, 169-178, 236-241, 270-279, 293-302, 336-347, 365-372, 375-384, 392-392, 406-421, 432-433, 520-522
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
Django security for builders and security reviewers: object scoping, CSRF, templates, uploads.
## Object-level access
- Scope every queryset to the requester: `get_queryset()` returns `Post.objects.filter(author=self.request.user)`, so another user's ID gets 404.
- Cross-user edits go through an explicit check: `obj.author == user or user.has_perm('app.can_edit_others')`.
DRF runs `has_object_permission` only via `get_object()`, so list views need a filtered `get_queryset()` too.
- DRF object permissions compare the owner: `obj.author == request.user`; scope reads of private data as well as writes.
- Default `DEFAULT_PERMISSION_CLASSES` to `IsAuthenticated`; public endpoints opt out explicitly.
- Raw SQL takes parameters only: `User.objects.raw('SELECT * FROM users WHERE username = %s', [query])`; never interpolate input.
## CSRF
- CSRF protection is on by default; keep it. Forms carry `{% csrf_token %}`; fetch calls send `X-CSRFToken` from the `csrftoken` cookie.
- `CSRF_COOKIE_SECURE = True`, `CSRF_COOKIE_SAMESITE = 'Lax'`, an explicit `CSRF_TRUSTED_ORIGINS`; `CSRF_COOKIE_HTTPONLY = False` only so JS can read the token (session cookie stays HttpOnly).
- `@csrf_exempt` only for machine callers such as webhooks, which must then authenticate the request another way (e.g. a signature).
## Templates and HTML
- Auto-escaping is on: `{{ user_input }}` is escaped. `|safe` and `mark_safe()` only on trusted content, never on user input.
- Build HTML with `format_html('<span class="user">{}</span>', username)`; it escapes its arguments itself.
## Uploads
- Detect type from content (magic bytes via `python-magic` or `filetype`), require the extension to match the detected MIME, and cap the size; never trust the client's filename or Content-Type.
