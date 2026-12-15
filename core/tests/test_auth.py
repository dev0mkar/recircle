from unittest import mock

from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse

from core.models import User
from core.services import auth_service
from core.services.auth_service import SESSION_USER_KEY

STRONG_PASSWORD = "Shelf-Lamp-42"


class RcTestCase(TestCase):
    """Har test se pehle cache saaf: login-failure counters ek test se dusre mein na jaayein."""

    def setUp(self):
        cache.clear()


def make_user(username="asha", email="asha@college.edu", password=STRONG_PASSWORD, **extra):
    return User.objects.create(
        name=extra.pop("name", "Asha Rao"),
        username=username,
        email=email,
        password_hash=make_password(password),
        **extra,
    )


class RegistrationTests(RcTestCase):
    url = reverse("core:register")

    def post(self, **overrides):
        data = {
            "name": "  Rahul   Sharma ",
            "username": "rahul_s",
            "email": "Rahul@College.EDU",
            "password": STRONG_PASSWORD,
            "confirm_password": STRONG_PASSWORD,
        }
        data.update(overrides)
        return self.client.post(self.url, data)

    def test_page_renders(self):
        self.assertContains(self.client.get(self.url), "csrfmiddlewaretoken")

    def test_creates_user_with_hashed_password_and_logs_in(self):
        response = self.post()
        self.assertRedirects(response, reverse("core:dashboard"))

        user = User.objects.get(username="rahul_s")
        self.assertEqual(user.name, "Rahul Sharma")
        self.assertEqual(user.email, "rahul@college.edu")
        self.assertFalse(user.is_admin)
        self.assertNotEqual(user.password_hash, STRONG_PASSWORD)
        self.assertTrue(user.password_hash.startswith("pbkdf2_sha256$"))
        self.assertTrue(check_password(STRONG_PASSWORD, user.password_hash))
        self.assertEqual(self.client.session[SESSION_USER_KEY], user.pk)

    def test_duplicate_username_case_insensitive(self):
        make_user(username="Rahul_S", email="other@college.edu")
        response = self.post()
        self.assertContains(response, "That username is already taken.")
        self.assertEqual(User.objects.count(), 1)

    def test_duplicate_email_case_insensitive(self):
        make_user(username="other", email="rahul@college.edu")
        response = self.post()
        self.assertContains(response, "An account with this email already exists.")
        self.assertEqual(User.objects.count(), 1)

    def test_password_mismatch(self):
        response = self.post(confirm_password="Different-99")
        self.assertContains(response, "Passwords do not match.")
        self.assertFalse(User.objects.exists())

    def test_weak_password_rejected(self):
        for weak in ["short1", "12345678", "password"]:
            response = self.post(password=weak, confirm_password=weak)
            self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_invalid_username_rejected(self):
        response = self.post(username="bad name!")
        self.assertContains(response, "Use only letters, numbers, dots and underscores.")
        self.assertFalse(User.objects.exists())

    def test_submitted_values_kept_but_password_not_echoed(self):
        response = self.post(confirm_password="Different-99")
        self.assertContains(response, 'value="rahul_s"')
        self.assertNotContains(response, STRONG_PASSWORD)


class LoginTests(RcTestCase):
    url = reverse("core:login")

    def setUp(self):
        super().setUp()
        self.user = make_user()

    def test_login_with_username(self):
        response = self.client.post(self.url, {"identifier": "asha", "password": STRONG_PASSWORD})
        self.assertRedirects(response, reverse("core:dashboard"))
        self.assertEqual(self.client.session[SESSION_USER_KEY], self.user.pk)

    def test_login_with_email_case_insensitive(self):
        response = self.client.post(self.url, {"identifier": "ASHA@college.edu", "password": STRONG_PASSWORD})
        self.assertRedirects(response, reverse("core:dashboard"))

    def test_wrong_password_and_unknown_user_give_same_message(self):
        for identifier, password in [("asha", "wrong-pass-1"), ("nobody", STRONG_PASSWORD)]:
            response = self.client.post(self.url, {"identifier": identifier, "password": password})
            self.assertContains(response, "Incorrect username/email or password.")
            self.assertNotIn(SESSION_USER_KEY, self.client.session)

    def test_inactive_user_cannot_login(self):
        self.user.is_active = False
        self.user.save()
        response = self.client.post(self.url, {"identifier": "asha", "password": STRONG_PASSWORD})
        self.assertContains(response, "This account has been deactivated.")
        self.assertNotIn(SESSION_USER_KEY, self.client.session)

    def test_session_key_rotates_on_login(self):
        self.client.get(self.url)
        self.client.session.save()
        before = self.client.session.session_key
        self.client.post(self.url, {"identifier": "asha", "password": STRONG_PASSWORD})
        self.assertNotEqual(before, self.client.session.session_key)

    def test_safe_next_is_followed(self):
        response = self.client.post(
            self.url + "?next=/dashboard/",
            {"identifier": "asha", "password": STRONG_PASSWORD, "next": "/dashboard/"},
        )
        self.assertRedirects(response, "/dashboard/")

    def test_external_next_is_ignored(self):
        response = self.client.post(
            self.url, {"identifier": "asha", "password": STRONG_PASSWORD, "next": "https://evil.example/"}
        )
        self.assertRedirects(response, reverse("core:dashboard"))

    def test_logged_in_user_redirected_away_from_auth_pages(self):
        self.client.post(self.url, {"identifier": "asha", "password": STRONG_PASSWORD})
        self.assertRedirects(self.client.get(self.url), reverse("core:dashboard"))
        self.assertRedirects(self.client.get(reverse("core:register")), reverse("core:dashboard"))

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(self.url, {"identifier": "asha", "password": STRONG_PASSWORD})
        self.assertEqual(response.status_code, 403)


class LogoutTests(RcTestCase):
    def setUp(self):
        super().setUp()
        make_user()
        self.client.post(reverse("core:login"), {"identifier": "asha", "password": STRONG_PASSWORD})

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(reverse("core:logout")).status_code, 405)
        self.assertIn(SESSION_USER_KEY, self.client.session)

    def test_post_logs_out(self):
        response = self.client.post(reverse("core:logout"))
        self.assertRedirects(response, reverse("core:home"))
        self.assertNotIn(SESSION_USER_KEY, self.client.session)
        self.assertRedirects(
            self.client.get(reverse("core:dashboard")),
            reverse("core:login") + "?next=/dashboard/",
        )


class AccessControlTests(RcTestCase):
    def login(self, user):
        self.client.post(reverse("core:login"), {"identifier": user.username, "password": STRONG_PASSWORD})

    def test_anonymous_redirected_to_login(self):
        for name in ["core:dashboard", "core:admin_dashboard"]:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.url.startswith(reverse("core:login") + "?next="))

    def test_student_sees_student_dashboard_but_not_admin(self):
        self.login(make_user())
        response = self.client.get(reverse("core:dashboard"))
        self.assertTemplateUsed(response, "dashboard/student.html")
        self.assertContains(response, "Asha Rao")
        self.assertEqual(self.client.get(reverse("core:admin_dashboard")).status_code, 403)

    def test_admin_routed_to_admin_dashboard(self):
        self.login(make_user(username="boss", email="boss@college.edu", is_admin=True))
        self.assertRedirects(self.client.get(reverse("core:dashboard")), reverse("core:admin_dashboard"))
        response = self.client.get(reverse("core:admin_dashboard"))
        self.assertTemplateUsed(response, "dashboard/admin.html")

    def test_deactivated_user_session_is_ended(self):
        user = make_user()
        self.login(user)
        User.objects.filter(pk=user.pk).update(is_active=False)
        response = self.client.get(reverse("core:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(SESSION_USER_KEY, self.client.session)

    def test_navbar_reflects_login_state(self):
        self.assertContains(self.client.get(reverse("core:home")), f'href="{reverse("core:login")}"')
        self.login(make_user())
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, reverse("core:logout"))
        self.assertNotContains(response, f'href="{reverse("core:login")}"')


# ---------------------------------------------------------------------------
# Login rate limiting
# ---------------------------------------------------------------------------

class LoginThrottleTests(RcTestCase):
    url = reverse("core:login")
    THROTTLED = "Too many login attempts. Please wait a few minutes and try again."

    def setUp(self):
        super().setUp()
        self.user = make_user()

    def attempt(self, identifier="asha", password="wrong-pass-1", ip="10.0.0.1", **extra):
        return self.client.post(
            self.url, {"identifier": identifier, "password": password}, REMOTE_ADDR=ip, **extra
        )

    def fail(self, times, **kwargs):
        for _ in range(times):
            response = self.attempt(**kwargs)
            self.assertContains(response, "Incorrect username/email or password.")

    def test_account_blocked_after_five_failures_even_with_correct_password(self):
        self.fail(5)
        response = self.attempt(password=STRONG_PASSWORD)
        self.assertContains(response, self.THROTTLED)
        self.assertNotIn(SESSION_USER_KEY, self.client.session)

    def test_username_and_email_share_one_account_counter(self):
        self.fail(3, identifier="asha")
        self.fail(2, identifier="ASHA@college.edu")
        self.assertContains(self.attempt(identifier="asha", password=STRONG_PASSWORD), self.THROTTLED)

    def test_identifier_is_normalized(self):
        self.fail(5, identifier="  AsHa ")
        self.assertContains(self.attempt(identifier="asha", password=STRONG_PASSWORD), self.THROTTLED)

    def test_unknown_account_gets_same_generic_throttle_message(self):
        self.fail(5, identifier="ghost@college.edu")
        self.assertContains(self.attempt(identifier="ghost@college.edu"), self.THROTTLED)

    def test_successful_login_clears_account_counter(self):
        self.fail(4)
        self.assertRedirects(self.attempt(password=STRONG_PASSWORD), reverse("core:dashboard"))
        self.client.post(reverse("core:logout"))
        self.fail(4)  # agar counter saaf na hota to ye block ho jaate
        self.assertRedirects(self.attempt(password=STRONG_PASSWORD), reverse("core:dashboard"))

    def test_counter_expires_and_account_is_not_locked(self):
        self.fail(5)
        self.assertContains(self.attempt(password=STRONG_PASSWORD), self.THROTTLED)

        import time
        later = time.time() + auth_service.LOGIN_WINDOW_SECONDS + 1
        with mock.patch("django.core.cache.backends.locmem.time.time", return_value=later):
            response = self.attempt(password=STRONG_PASSWORD)
        self.assertRedirects(response, reverse("core:dashboard"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

    @mock.patch.object(auth_service, "MAX_FAILURES_PER_IP", 3)
    def test_ip_limit_blocks_other_accounts_from_same_ip_only(self):
        make_user(username="ravi", email="ravi@college.edu")
        self.fail(1, identifier="a1")
        self.fail(1, identifier="a2")
        self.fail(1, identifier="a3")
        # Same IP, alag (sahi) account bhi ab ruka hua hai...
        self.assertContains(self.attempt(identifier="ravi", password=STRONG_PASSWORD), self.THROTTLED)
        # ...lekin dusre IP se wahi account login kar sakta hai.
        response = self.attempt(identifier="ravi", password=STRONG_PASSWORD, ip="10.0.0.2")
        self.assertRedirects(response, reverse("core:dashboard"))

    @mock.patch.object(auth_service, "MAX_FAILURES_PER_IP", 3)
    def test_forwarded_for_header_is_not_trusted(self):
        for i in range(3):
            self.fail(1, identifier=f"x{i}", HTTP_X_FORWARDED_FOR=f"203.0.113.{i}")
        response = self.attempt(identifier="y", HTTP_X_FORWARDED_FOR="198.51.100.7")
        self.assertContains(response, self.THROTTLED)

    def test_cache_keys_do_not_contain_raw_identifier_or_ip(self):
        self.fail(1, identifier="asha@college.edu")
        keys = list(cache._cache.keys())
        self.assertTrue(keys)
        self.assertFalse(any("asha" in k or "10.0.0.1" in k for k in keys))


# ---------------------------------------------------------------------------
# Security verification
# ---------------------------------------------------------------------------

class SecurityTests(RcTestCase):
    register_data = {
        "name": "Meenakshi Iyer",
        "username": "meena",
        "email": "meena@college.edu",
        "password": STRONG_PASSWORD,
        "confirm_password": STRONG_PASSWORD,
    }

    def register(self, **overrides):
        return self.client.post(reverse("core:register"), {**self.register_data, **overrides})

    def test_session_rotates_on_auto_login_after_registration(self):
        self.client.get(reverse("core:register"))
        self.client.session.save()
        before = self.client.session.session_key
        self.assertRedirects(self.register(), reverse("core:dashboard"))
        self.assertNotEqual(before, self.client.session.session_key)
        self.assertIn(SESSION_USER_KEY, self.client.session)

    def test_password_similar_to_full_name_rejected(self):
        response = self.register(password="Meenakshi!", confirm_password="Meenakshi!")
        self.assertContains(response, "The password is too similar to the name.")
        self.assertFalse(User.objects.exists())

    def test_password_similar_to_username_rejected_even_if_username_taken(self):
        make_user(username="meena", email="other@college.edu")
        response = self.register(password="meena2026", confirm_password="meena2026")
        self.assertContains(response, "The password is too similar to the username.")

    def test_password_similar_to_email_rejected(self):
        response = self.register(
            email="sunflower.k@college.edu", password="sunflower.k", confirm_password="sunflower.k"
        )
        self.assertContains(response, "The password is too similar to the email.")

    def test_database_unique_constraint_raises_duplicate_error(self):
        auth_service.register_user(name="A", username="dup", email="dup@college.edu", password="x")
        with self.assertRaises(auth_service.DuplicateUserError):
            auth_service.register_user(name="B", username="dup", email="dup2@college.edu", password="x")
        with self.assertRaises(auth_service.DuplicateUserError):
            auth_service.register_user(name="C", username="dup3", email="dup@college.edu", password="x")
        self.assertEqual(User.objects.count(), 1)

    def test_concurrent_duplicate_registration_shows_error_and_does_not_log_in(self):
        # Race: form ki uniqueness check pass ho gayi, lekin save se pehle kisi
        # aur request ne wahi username le liya -> DB IntegrityError.
        real_register = auth_service.register_user

        def racing_register(**kwargs):
            make_user(username=kwargs["username"], email=kwargs["email"])
            return real_register(**kwargs)

        with mock.patch.object(auth_service, "register_user", side_effect=racing_register):
            response = self.register()
        self.assertContains(response, "That username or email was just taken.")
        self.assertNotIn(SESSION_USER_KEY, self.client.session)
        self.assertEqual(User.objects.count(), 1)

    def test_passwords_never_redisplayed(self):
        secret = "Unique-Secret-937"
        register = self.register(password=secret, confirm_password=secret + "x")
        login = self.client.post(reverse("core:login"), {"identifier": "nobody", "password": secret})
        for response in (register, login):
            self.assertNotContains(response, secret)
            self.assertNotContains(response, 'type="password" value=')

    def test_password_fields_are_marked_sensitive_for_error_reports(self):
        login = self.client.post(reverse("core:login"), {"identifier": "x", "password": "y"})
        register = self.register(confirm_password="mismatch")
        self.assertEqual(login.wsgi_request.sensitive_post_parameters, ("password",))
        self.assertEqual(register.wsgi_request.sensitive_post_parameters, ("password", "confirm_password"))

    def test_admin_privilege_cannot_be_submitted(self):
        self.register(is_admin="on", is_active="false", user_id="999")
        user = User.objects.get(username="meena")
        self.assertFalse(user.is_admin)
        self.assertTrue(user.is_active)
        self.assertNotEqual(user.pk, 999)

    def test_inactive_user_loses_access_on_next_request(self):
        self.register()
        User.objects.filter(username="meena").update(is_active=False)
        response = self.client.get(reverse("core:dashboard"))
        self.assertRedirects(response, reverse("core:login") + "?next=/dashboard/")
        self.assertNotIn(SESSION_USER_KEY, self.client.session)

    def test_deleted_user_loses_access(self):
        self.register()
        User.objects.all().delete()
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 302)

    def test_unsafe_next_values_rejected(self):
        make_user()
        for bad in ["https://evil.example/", "//evil.example/", "/\\evil.example", "javascript:alert(1)"]:
            client = Client()
            response = client.post(
                reverse("core:login"), {"identifier": "asha", "password": STRONG_PASSWORD, "next": bad}
            )
            self.assertRedirects(response, reverse("core:dashboard"), msg_prefix=bad)

    def test_csrf_enforced_on_register_and_logout(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(reverse("core:register"), self.register_data).status_code, 403)
        self.assertEqual(client.post(reverse("core:logout")).status_code, 403)
        self.assertFalse(User.objects.exists())


class LandingCtaTests(RcTestCase):
    def test_cta_for_guests_and_members(self):
        guest = self.client.get(reverse("core:home"))
        self.assertContains(guest, "Become a member")
        self.assertNotContains(guest, "Go to dashboard")

        make_user()
        self.client.post(reverse("core:login"), {"identifier": "asha", "password": STRONG_PASSWORD})
        member = self.client.get(reverse("core:home"))
        self.assertContains(member, "Go to dashboard")
        self.assertNotContains(member, "Become a member")
