# ReCircle Testing Report

Report date: 15 December 2026. Environment: Windows 11, Python 3.13.14, Django 5.2.18, MySQL 8.4.13 (port 3307).

## Summary

| Test layer | Database | Result |
|---|---|---|
| Unit and integration tests, 213 runnable | SQLite in memory (`config.settings_test_sqlite`) | **Passed**: 218 found, 213 run OK, 5 skipped (the MySQL-only tests) |
| Full test suite on MySQL | MySQL | **Blocked**: `recircle_user` may not create `test_recircle_db` (see below) |
| Row-locking concurrency tests (5) | MySQL only | **Not run** by the test runner (same blocker). The same race scenarios **passed** in the end-to-end script against the development MySQL database. |
| End-to-end HTTP script `tools/e2e_http_check.py` | Development MySQL | **Passed**: 35 of 35 checks |
| Visual check at 1280 px and 390 px (mobile) | Development MySQL | **Passed** after one fix (mobile overflow, commit `971f636`) |
| `manage.py check` | n/a | No issues |
| `manage.py check --deploy` with production-style values | n/a | No issues. With the development `.env`: 2 warnings, explained in the security review. |

## Test files

| File | Tests | Covers |
|---|---|---|
| `test_auth.py` | 47 | Registration, login, logout, throttling, sessions, redirects (the original auth tests, unchanged in behaviour) |
| `test_categories.py` | 13 | Admin category add, edit, toggle; duplicates; access control |
| `test_items.py` | 34 | Create, edit, delete or archive; image type and size validation; ownership; CSRF |
| `test_explore.py` | 13 | Visibility rules, search, filters, sort, pagination, item detail |
| `test_sharing.py` | 41 | Request creation rules, accept, reject, cancel, handover, return, permissions |
| `test_workflows.py` | 15 | Complete donation, exchange and lending flows, competing requests |
| `test_student.py` | 17 | Dashboard statistics, profile edit, password change, other sessions invalidated |
| `test_admin.py` | 21 | Admin dashboard, users, items, requests, reports, last-admin protection |
| `test_pages.py` | 5 | Custom 403, 404 and 500 pages; every student and admin sidebar link resolves |
| `test_security.py` | 7 | Client IP with and without a trusted proxy, security headers, HttpOnly session cookie, no-cache on signed-in pages, HTML escaping of item text |
| `test_concurrency.py` | 5 | Real `SELECT ... FOR UPDATE` races: two accepts, duplicate requests, crossing exchanges, accept versus owner delete, two borrowers (MySQL only, skipped on SQLite) |
| **Total** | **218** | |

Shared helpers live in `core/tests/helpers.py`. Test users are created only inside the test database, which is destroyed after each run.

## How to run

```bash
# Fast run without MySQL test privileges (about 1 second)
python manage.py test core --settings=config.settings_test_sqlite

# Full run on MySQL, including the concurrency tests (needs the grant below)
python manage.py test core

# End-to-end against a running dev server
python manage.py runserver 127.0.0.1:8765 --noreload
python tools/e2e_http_check.py http://127.0.0.1:8765
```

The SQLite settings use a fast password hasher (1,000 PBKDF2 iterations) only for tests. The run went from 116 seconds to about 1 second; production hashing is unchanged.

## Blocker: MySQL test database

Running `python manage.py test core` fails before any test runs:

```
Got an error creating the test database: (1044, "Access denied for user 'recircle_user'@'localhost' to database 'test_recircle_db'")
```

The account has `ALL PRIVILEGES ON recircle_db.*` only. A MySQL administrator can allow the test database with:

```sql
GRANT ALL PRIVILEGES ON `test_recircle_db`.* TO 'recircle_user'@'localhost';
```

This grants nothing on other databases. The privilege was not added automatically. Until it is, the SQLite results above must not be read as MySQL results.

## End-to-end run (development MySQL)

The last run used the prefix `e2e7ff20c_` and passed 35 of 35 checks. The script registers three throwaway students with that prefix and removes only their rows at the end.

Checks performed:

- **Registration:** three registrations land on the dashboard.
- **Access and Explore:**
  - A guest opening `/dashboard/` is redirected to login.
  - Explore is public.
  - Items can be found by search.
- **Listings and uploads:**
  - Donate, exchange and lend items are created as `available`.
  - The uploaded PNG is stored under `items/` with a `.png` name and is served in development.
- **Donation:** accept → item `reserved`; handover → item `given`, request completed.
- **Exchange:** accept → both items `reserved`; handover → both `given`, owners unchanged.
- **Lending:**
  - Today's date is rejected as a return date.
  - Handover → item `lent`.
  - A non-participant gets 404 on the loan request.
  - Return → item `available`, request completed.
- **Dashboards:** dashboard numbers match database counts; the requester's dashboard shows 2 requests sent.
- **Permissions:**
  - A student gets 403 on admin pages.
  - A student gets 404 when editing or deleting someone else's item.
  - An admin can open every admin page; the user detail page does not contain the password hash.
  - Logout ends the session.
- **MySQL races** (threads with separate connections):
  - Two concurrent accepts: exactly one succeeds.
  - Two concurrent duplicate requests: one is created.
  - Two crossing exchanges (A offers X for Y while B offers Y for X): one is accepted and there is no deadlock.
- **Cleanup:** other users are untouched, and item and request counts are back to their values before the run.

After cleanup the development database held its original 2 users, 0 items and 0 requests.

## Visual and responsive check

Pages were rendered and captured with headless Chrome at 1280 px and inside a 390 px iframe. A plain `--window-size=390` cannot be used because Chrome enforces a minimum window width of about 500 px, so those captures look wider than a phone.

Found and fixed: on mobile, the student dashboard and My Items pages overflowed horizontally. Bootstrap columns would not shrink below their content width because of the sidebar strip. Adding `min-width: 0` to `.rc-app > .row > *` fixed it (commit `971f636`). After the fix the dashboard, My Items (the table scrolls inside its panel), request detail and reports pages fit 390 px.

## Static checks

- No `csrf_exempt`, `|safe`, `mark_safe`, raw SQL (`raw(`, `extra(`, `cursor()`) or `innerHTML` in the app code.
- Every POST form contains `{% csrf_token %}`; state-changing views accept POST only.
- `collectstatic` succeeded (135 files). The generated folder was removed afterwards and is ignored by git.

## Not tested

- Real email delivery: the app sends no email.
- Load and performance testing.
- Browsers other than Chrome. Only Bootstrap 5 features with broad support are used.
- A real production server (Gunicorn, Nginx, TLS). The configuration files are written and the settings pass `check --deploy`, but nothing has been deployed.
