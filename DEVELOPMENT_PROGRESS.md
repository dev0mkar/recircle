# ReCircle: Development Progress

Resume file. Updated after each major feature. Newest information at the top of each section.

## Current phase

Phase 5: Explore, search, filters, item details.

## Environment facts (verified 15 Dec 2026)

- Python 3.13.14, Django 5.2.18, MySQL 8.4.13 (port 3307, InnoDB, READ-COMMITTED), Pillow 12.3.0
- MySQL user `recircle_user` has `ALL PRIVILEGES ON recircle_db.*` only.
- **Blocker (MySQL tests):** `python manage.py test core` fails with
  `(1044, "Access denied for user 'recircle_user'@'localhost' to database 'test_recircle_db'")`.
  Fix (run as a MySQL admin account, scoped to the test database only):

  ```sql
  GRANT ALL PRIVILEGES ON `test_recircle_db`.* TO 'recircle_user'@'localhost';
  ```

  Until then tests run on SQLite with `python manage.py test core --settings=config.settings_test_sqlite`.
  These are reported as SQLite results, never as MySQL results.
- Dev database: migrations 0001–0003 applied on MySQL; 7 default categories seeded. 2 pre-existing users (1 admin) untouched.

## Completed features

| # | Feature | Commit | Tests |
|---|---|---|---|
| 1 | mysqlclient requirement | `3901dc3` | – |
| 2 | Auth service, middleware, decorators (pre-existing work, committed) | `ea1343f` | 47 auth tests |
| 3 | Registration, login, logout, dashboards (pre-existing) | `ef05621` | " |
| 4 | Auth test suite + SQLite fallback test settings | `f96dc50` | 47/47 OK (SQLite) |
| 5 | Foundation learning notes (pre-existing) | `a714191` | – |
| 6 | Category, Item, SharingRequest models + migration 0002 | `b618032` | migrate OK on MySQL |
| 7 | Default category seeding (migration 0003 + `seed_categories`) | `63cb988` | idempotent on MySQL |
| 8 | Refactor: views/ and tests/ packages | `86ab05e` | 47/47 OK |
| 9 | Reusable app layout, sidebar, UI components | `95de542` | 47/47 OK |
| 10 | Admin category management | `64a00c8` | 60/60 OK (SQLite) |
| 11 | Item management + secure image uploads | `c4cbf7d` | 94/94 OK (SQLite) |

## Pending

- Explore + search/filter/sort/pagination
- Sharing requests (create, sent/received, accept/reject/cancel)
- Donation, exchange, lending workflows, overdue indicators
- Student dashboard stats, profile, password change (session invalidation)
- Admin dashboard stats, user management, admin items, request monitoring, reports, promote_admin command
- Error pages, navigation fixes (Explore placeholders in base.html/home.html)
- MySQL concurrency tests (TransactionTestCase, skipped on SQLite)
- Deployment settings + docs, README, learning notes

## Decisions

- Request type is copied from the item (`SharingRequest.sharing_type`) so history stays correct.
- Lending: accept -> item `reserved`; handover -> item `lent` (request stays `accepted`, `handed_over_at` set); return -> item `available`, request `completed`.
- Accepting a request: rejects other pending requests for the involved items; cancels pending requests that offered the involved items.
- Deleting an item with any request history archives it (`is_archived`); without history it is deleted with its image.
- Categories are never deleted, only deactivated (PROTECT FK).
- MySQL does not support conditional unique constraints, so "one active request per requester per item" is enforced in the service layer under a row lock on the item.

## Errors encountered

- Long heredoc shell commands are refused on this Windows shell: write files with the editor tools instead.
- `python` (without venv path) hangs on Windows Store alias: always use `venv/Scripts/python.exe`.
