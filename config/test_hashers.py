"""Test-only password hasher. Never reference this from config/settings.py."""

from django.contrib.auth.hashers import PBKDF2PasswordHasher


class FastPBKDF2PasswordHasher(PBKDF2PasswordHasher):
    # Same "pbkdf2_sha256" algorithm and hash format, far fewer iterations,
    # so the test suite runs in seconds instead of minutes.
    iterations = 1000
