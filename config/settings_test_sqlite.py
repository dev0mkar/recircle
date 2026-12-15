"""
Fallback test settings: run the test suite on an in-memory SQLite database.

Use ONLY when the MySQL user cannot create the `test_recircle_db` database:

    python manage.py test core --settings=config.settings_test_sqlite

Results from this run are SQLite results, not MySQL results. Row locking
(select_for_update) is a no-op on SQLite, so the MySQL-only concurrency tests
are skipped here. Run the normal command (`python manage.py test core`) against
MySQL for the full verification once the test database privilege is granted.
"""

from config.settings import *  # noqa: F401,F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

# Test client speaks plain HTTP; never redirect it to HTTPS.
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

# Same algorithm (pbkdf2_sha256) with fewer iterations, only for tests.
# Production hashing (settings.py) is unchanged.
PASSWORD_HASHERS = [
    "config.test_hashers.FastPBKDF2PasswordHasher",
]

# Tests trigger CSRF failures and 403s on purpose; only show real errors.
LOGGING["handlers"]["console"]["level"] = "ERROR"
