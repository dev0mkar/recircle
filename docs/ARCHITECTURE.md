# ReCircle Architecture

ReCircle is a single Django project (`config`) with one application (`core`). It renders HTML on the server and stores data in MySQL. There is no separate frontend build and no JavaScript framework: Bootstrap 5 comes from a CDN, and `static/js/app.js` holds two small helpers (confirmation prompts and auto-submitting filter selects).

## Layers

| Layer | Location | Responsibility |
|---|---|---|
| Settings | `config/settings.py` | Reads every environment-specific value from `.env` (database, secret key, hosts, cookies, HTTPS, cache, logging). |
| URL routing | `config/urls.py`, `core/urls.py` | Maps paths to view functions. All app routes are namespaced `core:`. |
| Middleware | `core/middleware.py` | `CurrentUserMiddleware` loads the signed-in ReCircle user into `request.current_user`. |
| Decorators | `core/decorators.py` | `login_required`, `admin_required` and `guest_only` guard views. |
| Views | `core/views/` | Thin function-based views split by area: `public`, `auth`, `student`, `items`, `sharing`, `admin_panel`. They validate forms, call services and render templates. |
| Forms | `core/forms.py` | Input validation. Forms never accept owner, requester, admin flag, item status or request status from the browser. |
| Services | `core/services/` | Business rules and every state change: `auth_service`, `item_service`, `sharing_service`, `dashboard_service`, `admin_service`. |
| Models | `core/models.py` | `User`, `Category`, `Item`, `SharingRequest`, with database CHECK constraints and indexes. |
| Templates | `templates/` | `layouts/app.html` (signed-in shell), `components/` (reusable partials), and pages by area. |
| Static | `static/` | `css/dashboard.css`, `js/app.js`, placeholder image. |

## Architecture diagram

```mermaid
flowchart TD
    Browser["Browser (Bootstrap 5 UI)"] -->|HTTPS| Nginx
    Nginx -->|"/static/, /media/"| Files[("Static and media files")]
    Nginx -->|proxy| Gunicorn["Gunicorn (WSGI)"]
    Gunicorn --> Django

    subgraph Django["Django project: config + core"]
        MW["Middleware: security, sessions, CSRF, CurrentUserMiddleware"] --> URLs["core/urls.py"]
        URLs --> Dec["Decorators: login_required / admin_required / guest_only"]
        Dec --> Views["core/views/*"]
        Views --> Forms["core/forms.py"]
        Views --> Services["core/services/*"]
        Services --> Models["core/models.py"]
        Views --> Templates["templates/*"]
    end

    Models --> MySQL[("MySQL 8 InnoDB")]
    MW --> Sessions[("django_session table")]
    Services --> Cache[("Cache: LocMem or Redis (login throttling)")]
```

In development `runserver` replaces Nginx and Gunicorn, and Django serves media files itself (only when `DEBUG=True`).

## Request lifecycle

1. Django's `SecurityMiddleware`, `SessionMiddleware` and `CsrfViewMiddleware` run first.
2. `CurrentUserMiddleware` calls `auth_service.get_session_user(request)`:
   - It reads `rc_user_id` from the session and loads that `User`.
   - It compares the stored `rc_auth_hash` with an HMAC of the user's current password hash. A mismatch (the password was changed elsewhere) or an inactive account flushes the session.
   - The result is stored in `request.current_user` (or `None`).
3. The view's decorator decides access:
   - `login_required` redirects guests to the login page with a safe `next` parameter.
   - `admin_required` returns 403 for signed-in students.
   - `guest_only` sends signed-in users to their dashboard.
4. The view validates input with a form and calls a service function.
5. The service runs inside `transaction.atomic()`, locks the rows it changes, re-checks the rules, and writes.
6. A service raises `ItemError`, `SharingError` or `AdminActionError` for a rule violation. The view turns it into a flash message and redirects back. `PermissionDenied` becomes the 403 page.

## Authentication design

ReCircle uses its own `users` table and its own session keys instead of `django.contrib.auth`. This was the existing design and is kept unchanged.

- Passwords are hashed with Django's `make_password` (PBKDF2 by default) and checked with `check_password`.
- At login (and right after registration) the session key is rotated (`cycle_key`) and the CSRF token is rotated.
- Session keys: `rc_user_id` (user id) and `rc_auth_hash` (HMAC of the password hash).
- Changing a password stores the new hash in the current session, so other sessions of that user are logged out on their next request.
- Login throttling uses the cache: 5 failures per account and 50 per IP address within 15 minutes.
- `request.user` (Django's) is never used for ReCircle users. The Django admin at `/admin/` remains separate and is not part of the ReCircle UI.

## Service layer rules

Every write that touches item availability or request status goes through `sharing_service` or `item_service`. The pattern is:

```python
with transaction.atomic():
    sharing_request, items = _lock_request(request_id)  # SELECT ... FOR UPDATE
    _require_owner(sharing_request, owner)              # who is acting
    if sharing_request.status != Status.PENDING:        # re-check after the lock
        raise SharingError("Only pending requests can be accepted.")
    ...                                                 # write
```

- Items are always locked in ascending primary-key order, then the request row (`select_for_update(of=("self",))`). A fixed order prevents deadlocks when two exchanges involve the same pair of items in opposite directions.
- Rules are checked after the lock is held, so two simultaneous "accept" clicks cannot both succeed.
- Accepting a request closes the competing ones: pending requests for the same items are rejected, and pending requests that offered those items in an exchange are cancelled.

## Folder structure

```
config/            settings, test settings, urls, wsgi
core/
  models.py        User, Category, Item, SharingRequest
  forms.py         all forms
  services/        business logic
  views/           function-based views by area
  tests/           unit, integration and concurrency tests
  templatetags/    rc_tags (query_with, initials)
  management/      seed_categories, promote_admin
  migrations/      0001 users, 0002 catalog and requests, 0003 default categories
templates/         layouts, components, pages, error pages
static/            css, js, images
deploy/            gunicorn.service, nginx-recircle.conf, backup_mysql.sh
tools/             e2e_http_check.py
docs/              this documentation
learning_notes/    Hinglish study notes
```

## Design decisions

| Decision | Reason |
|---|---|
| Keep the custom `User` model and session auth | It was the approved existing design; replacing it would break existing accounts. |
| Function-based views plus services | Views stay short and readable; rules live in one place and are tested directly. |
| Soft archive (`Item.is_archived`) when history exists | `PROTECT` foreign keys keep request history intact; archived items disappear from listings. |
| Status fields with CHECK constraints | The database refuses invalid values even if code has a bug. |
| Monthly report grouping in Python | MySQL's timezone tables are not loaded in this environment, so `TruncMonth` with `USE_TZ=True` fails. |
| No REST API, no SPA | Not required for the scope; fewer moving parts for a mini project. |
