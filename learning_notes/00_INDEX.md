# ReCircle: Learning Notes (Index)

> Ye notes **ReCircle ke actual code** par based hain (8 Dec 2026 ki state).
> Har snippet project ki real file se liya gaya hai. Generic tutorial code nahi hai.
> Jahan "Future improvement" likha hai, wo **abhi implement nahi hua** hai.

## Kaise padhein

| Plan | Files | Time |
|---|---|---|
| Fast revision | `13_TODAYS_QUICK_REVISION.md` | ~30 min |
| First full study | 01 → 11, in order | ~2 hours (har chapter ka "Notebook" section pehle, details baad mein) |
| Self-test | `12_INTERVIEW_AND_PRACTICE.md` | Jitna time lage; answers alag section mein hain |

## Chapters

| # | File | Kya milega | Study time |
|---|---|---|---|
| 01 | [01_PROJECT_FOUNDATION.md](01_PROJECT_FOUNDATION.md) | venv, project vs app, folder structure, `settings.py`, `.env`, `requirements.txt`, static/media, MySQL config | 15 min |
| 02 | [02_DJANGO_ARCHITECTURE.md](02_DJANGO_ARCHITECTURE.md) | MVT, URL routing, template inheritance, `config/urls.py`, `core/urls.py`, templates | 15 min |
| 03 | [03_DATABASE_AND_ORM.md](03_DATABASE_AND_ORM.md) | `User` model, migrations, ORM queries, `users` vs `auth_user` | 15 min |
| 04 | [04_FORMS_AND_VALIDATION.md](04_FORMS_AND_VALIDATION.md) | `RegistrationForm`, `LoginForm`, `clean_*()`, `cleaned_data`, password validators | 15 min |
| 05 | [05_REGISTRATION_AND_LOGIN.md](05_REGISTRATION_AND_LOGIN.md) | `core/views.py`, registration + login logic, hashing, auto-login, redirects | 15 min |
| 06 | [06_SESSIONS_AND_COOKIES.md](06_SESSIONS_AND_COOKIES.md) | session vs cookie, `django_session`, `rc_user_id`, logout, session fixation | 10 min |
| 07 | [07_MIDDLEWARE_AND_DECORATORS.md](07_MIDDLEWARE_AND_DECORATORS.md) | `CurrentUserMiddleware`, `login_required`, `admin_required`, `guest_only` | 15 min |
| 08 | [08_SERVICE_LAYER.md](08_SERVICE_LAYER.md) | `core/services/auth_service.py`, function by function | 10 min |
| 09 | [09_SECURITY_AND_RATE_LIMITING.md](09_SECURITY_AND_RATE_LIMITING.md) | CSRF, PBKDF2, enumeration, open redirect, rate limiting, production checklist | 15 min |
| 10 | [10_TESTING_AND_DEBUGGING.md](10_TESTING_AND_DEBUGGING.md) | `core/tests.py` (47 tests), test client, SQLite vs MySQL, debugging | 10 min |
| 11 | [11_COMPLETE_REQUEST_FLOWS.md](11_COMPLETE_REQUEST_FLOWS.md) | Startup → register → login → dashboard → admin → throttling → logout, file by file | 15 min |
| 12 | [12_INTERVIEW_AND_PRACTICE.md](12_INTERVIEW_AND_PRACTICE.md) | Django vs custom comparison table + 50 questions/exercises + answers | self-paced |
| 13 | [13_TODAYS_QUICK_REVISION.md](13_TODAYS_QUICK_REVISION.md) | 30-minute summary + **Project Status** | 30 min |

## File → Chapter map (code dhoondhne ke liye)

| Project file | Main chapter |
|---|---|
| `manage.py`, `config/settings.py`, `config/wsgi.py`, `.env.example`, `requirements.txt`, `.gitignore` | 01 |
| `config/urls.py`, `core/urls.py`, `templates/base.html`, `templates/auth/*.html`, `templates/dashboard/*.html` | 02 |
| `core/models.py`, `core/migrations/0001_initial.py`, `core/apps.py` | 03 |
| `core/forms.py` | 04 |
| `core/views.py` | 05 |
| `core/middleware.py`, `core/decorators.py` | 07 |
| `core/services/auth_service.py` | 08 (security parts: 09) |
| `core/tests.py` | 10 |

## Conventions in these notes

- **CI4 equivalent**: CodeIgniter 4 mein same concept ka naam/jagah.
- **Implemented** = project mein abhi code hai. **Future improvement** = sirf suggestion.
- Secrets (SECRET_KEY, DB password, session ids) notes mein kahin nahi hain; placeholders jaise `<your-secret-key>` use kiye hain.
- Line numbers 8 Dec 2026 ki file state ke hain; code badlega to line numbers shift honge, function names se search karo.
