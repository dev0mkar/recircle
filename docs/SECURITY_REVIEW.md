# ReCircle Security Review

Scope: the code in this repository as of 15 December 2026. This is a self-review done during development, not an independent audit or penetration test.

## Controls in place

### Authentication and sessions

- **Password storage:**
  - Passwords are hashed with Django's PBKDF2 hasher (`make_password`) and never stored or logged in plain text.
  - Hashes are upgraded automatically on login when Django's default changes.
  - Registration and password change apply Django's password validators.
- **Login:**
  - Every login and registration creates a new session key (`cycle_key`) and a new CSRF token. This prevents session fixation.
  - The error message for a wrong password and an unknown user is the same, so the form does not reveal whether an account exists.
  - Throttling: 5 failed attempts per account and 50 per IP address in 15 minutes. Counters are keyed by hashed identifiers.
- **Sessions:**
  - The session stores `rc_auth_hash`, an HMAC of the password hash. Changing the password logs out every other session; the current one gets the new hash.
  - Deactivated users are logged out on their next request.
  - Logout is POST only and flushes the session.
- **Cookies:** the session and CSRF cookies are `SameSite=Lax`, and the session cookie is `HttpOnly`. In production (`DEBUG=False`) both are `Secure` by default.
- **Redirects:** the `next` redirect is checked with `url_has_allowed_host_and_scheme` (`core/utils.py`), so it cannot send users to another site.

### Authorization

- **Views:** every signed-in view uses `login_required` or `admin_required`. Admin pages return 403 to students.
- **Identity from the session only:** owner and requester identity always come from `request.current_user`. Forms have no fields for owner, requester, admin flag, item status or request status.
- **Object-level checks in the service layer:**
  - Only the owner can edit, delete, accept, reject, hand over or confirm a return.
  - Only participants can view a request; others get 404.
  - Offering an item you do not own in an exchange raises 403.
- **Admin safety:** an admin cannot deactivate themselves or the last active admin. Admin accounts cannot request items.
- **Creating admins:** the only way is `promote_admin` on the server, or promotion by an existing admin. Nothing is hardcoded.

### Data integrity and race conditions

- **Locking:** state changes run in `transaction.atomic()` with `select_for_update()`. Rows are locked in a fixed order (items by primary key, then the request) to avoid deadlocks, and the rules are re-checked after locking.
- **Verified on MySQL:** concurrent accepts, duplicate requests and crossing exchanges behave correctly (end-to-end script). The MySQL test-runner versions are blocked; see `TESTING_REPORT.md`.
- **Database constraints:** CHECK constraints reject invalid statuses and inconsistent exchange or lend data. `PROTECT` foreign keys keep history intact.

### Input and output

- **CSRF:** CSRF protection is on for every form. There is no `csrf_exempt` anywhere, and state-changing views accept POST only (`require_POST`).
- **XSS:** templates auto-escape. No `|safe`, `mark_safe` or `innerHTML` in project code; a test confirms item text with HTML is escaped.
- **SQL:** all queries use the Django ORM with parameters; there is no raw SQL.
- **Uploads:**
  - Pillow reads the file to find its real format. Only JPEG, PNG and WEBP are accepted, whatever the file extension says.
  - Limits: at most 5 MB and 40 megapixels (decompression-bomb guard).
  - Files are saved under random UUID names with an extension chosen by the server. Nginx serves them with `nosniff` and a restrictive CSP.
- **Sensitive POST data:** password views use `sensitive_post_parameters`, so passwords are hidden from error reports. Admin pages load users with `.only(...)`, which leaves `password_hash` out, and a test checks it never appears.

### HTTP headers and transport

- **Always on:** `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`.
- **No caching of private pages:** signed-in pages send `Cache-Control: no-cache, no-store, must-revalidate, private` (`never_cache`).
- **Production (`DEBUG=False`):**
  - HTTPS redirect and secure cookies are on by default.
  - HSTS is configurable.
  - `SECURE_PROXY_SSL_HEADER` is enabled only when `USE_X_FORWARDED_PROTO=True`.
- **Client IP:** `X-Forwarded-For` is ignored unless `TRUSTED_PROXY_COUNT` is set. With a count of 1 only the entry added by Nginx is used, so clients cannot fake their IP to dodge the throttle.

### Secrets

- **Settings:** all credentials come from environment variables or `.env`; `.env` is git-ignored, and `.env.example` contains placeholders only.
- **Git:** no secrets, `venv`, media, staticfiles or database dumps were committed.
- **Errors:** custom 403, 404 and 500 pages show no stack traces or settings.

## Findings and limitations

| # | Finding | Severity | Status / action |
|---|---|---|---|
| 1 | **The local development `SECRET_KEY` is weak.** `check --deploy` warns W009 (fewer than 50 characters or too few unique characters) when run with the development `.env`. | High if reused in production | Generate a new key for any real deployment: `python -c "import secrets; print(secrets.token_urlsafe(64))"`. The key's value is not shown here. Not changed automatically: replacing it would sign out every current development session. |
| 2 | HSTS is 0 in the development `.env` (`check --deploy` W004). | Info | Correct for local HTTP. Set it in production as the deployment guide describes. |
| 3 | EXIF metadata (for example GPS position) in uploaded photos is not removed. | Medium (privacy) | Future work: re-encode images with Pillow on upload. Users should avoid photos with location data. |
| 4 | Login throttling uses the cache. With the default LocMem cache, each process keeps its own counters, and a restart resets them. | Medium | Set `REDIS_URL` in production (supported, documented). |
| 5 | Email addresses of both participants are shown on the request page once a request is accepted. | Low (by design) | Needed to arrange the handover; shown only to the two participants. |
| 6 | No email verification or password-reset email. | Medium | Out of scope for this version (the app sends no email). An admin can deactivate misused accounts. |
| 7 | No Content-Security-Policy header on app pages, because Bootstrap is loaded from a CDN. | Low | Future: self-host Bootstrap and add a CSP. Uploaded media already has a strict CSP via Nginx. |
| 8 | No antivirus scan of uploaded files. | Low | Images are decoded by Pillow and served with `nosniff`; scanning would be an extra layer. |
| 9 | Django's `/admin/` site is still routed. | Low | It uses Django's own `auth_user` table, which has no accounts unless someone creates one with `createsuperuser`. It can be removed or restricted by IP in Nginx. |

## Verification

- Automated: `test_security.py` (7 tests), plus authorization tests in `test_items`, `test_sharing`, `test_admin` and `test_auth`.
- Manual: the end-to-end script checks 403 and 404 for cross-user access, and that the user detail page does not contain the password hash.
- Static search: no `csrf_exempt`, `mark_safe`, `|safe`, raw SQL or `innerHTML`.
- `manage.py check --deploy` with production-style values: no issues.
