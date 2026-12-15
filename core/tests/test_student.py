from datetime import timedelta

from django.contrib.auth.hashers import check_password
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from core.models import Item, SharingRequest, User
from core.services import dashboard_service, sharing_service
from core.services.auth_service import SESSION_HASH_KEY, SESSION_USER_KEY

from .helpers import PASSWORD, RcTestCase, make_item, make_request, make_user

NEW_PASSWORD = "River-Desk-83"


class StudentDashboardTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.asha = make_user("asha", name="Asha Rao")
        self.ravi = make_user("ravi")

    def test_counts_come_from_database(self):
        # Asha: 3 live items (1 available, 1 given, 1 lent) + 1 archived (ignored)
        make_item(self.asha, title="Available one")
        given = make_item(self.asha, title="Given one")
        lent = make_item(self.asha, title="Lent one", sharing_type="lend")
        make_item(self.asha, title="Archived", is_archived=True)

        donation = make_request(given, self.ravi)
        sharing_service.accept_request(owner=self.asha, request_id=donation.pk)
        sharing_service.confirm_handover(owner=self.asha, request_id=donation.pk)

        loan = make_request(lent, self.ravi, return_date=timezone.localdate() + timedelta(days=5))
        sharing_service.accept_request(owner=self.asha, request_id=loan.pk)
        sharing_service.confirm_handover(owner=self.asha, request_id=loan.pk)

        make_request(make_item(self.asha, title="Wanted"), self.ravi)          # pending received
        make_request(make_item(self.ravi, title="Ravi item"), self.asha)        # sent by Asha

        stats = dashboard_service.student_stats(self.asha)
        self.assertEqual(stats["total_items"], 4)
        self.assertEqual(stats["available_items"], 2)
        self.assertEqual(stats["items_shared"], 1)
        self.assertEqual(stats["pending_received"], 1)
        self.assertEqual(stats["requests_sent"], 1)
        self.assertEqual(stats["items_lent_out"], 1)
        self.assertEqual(stats["items_borrowed"], 0)
        self.assertEqual(dashboard_service.student_stats(self.ravi)["items_borrowed"], 1)
        self.assertEqual(dashboard_service.student_stats(self.ravi)["items_received"], 1)

        self.login(self.asha)
        response = self.client.get(reverse("core:dashboard"))
        self.assertEqual(response.context["stats"], stats)
        self.assertContains(response, "Lent one")       # active sharing activity
        self.assertContains(response, "Wanted")         # recent received
        self.assertContains(response, "Ravi item")      # recent sent

    def test_new_student_sees_zeroes_and_empty_states(self):
        self.login(self.asha)
        response = self.client.get(reverse("core:dashboard"))
        self.assertTrue(all(value == 0 for value in response.context["stats"].values()))
        self.assertContains(response, "Add your first item")
        self.assertContains(response, "No active agreements")

    def test_sidebar_has_all_student_links(self):
        self.login(self.asha)
        response = self.client.get(reverse("core:dashboard"))
        for name in ("dashboard", "explore", "item_create", "my_items", "sent_requests",
                     "received_requests", "profile"):
            self.assertContains(response, f'href="{reverse("core:" + name)}"', msg_prefix=name)
        self.assertContains(response, reverse("core:logout"))


class ProfileTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.asha = make_user("asha", name="Asha Rao")
        self.login(self.asha)

    def post(self, **data):
        payload = {"name": "Asha Rao", "username": "asha", "email": "asha@college.edu"}
        payload.update(data)
        return self.client.post(reverse("core:profile"), payload)

    def test_profile_page_shows_info_and_stats(self):
        response = self.client.get(reverse("core:profile"))
        self.assertContains(response, "asha@college.edu")
        self.assertContains(response, "Sharing statistics")
        self.assertContains(response, self.asha.created_at.strftime("%Y"))

    def test_update_details(self):
        response = self.post(name="  Asha   R  ", username="asha_r", email="ASHA.R@College.edu")
        self.assertRedirects(response, reverse("core:profile"))
        self.asha.refresh_from_db()
        self.assertEqual((self.asha.name, self.asha.username, self.asha.email),
                         ("Asha R", "asha_r", "asha.r@college.edu"))
        # still logged in after username change
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 200)

    def test_duplicate_username_and_email_rejected(self):
        make_user("ravi", email="ravi@college.edu")
        response = self.post(username="RAVI", email="Ravi@college.edu")
        self.assertContains(response, "That username is already taken.", status_code=400)
        self.assertContains(response, "An account with this email already exists.", status_code=400)
        self.asha.refresh_from_db()
        self.assertEqual(self.asha.username, "asha")

    def test_invalid_values_do_not_leak_into_navbar_name(self):
        response = self.post(name="X", username="bad name!")
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Hi, Asha Rao", status_code=400, count=0)  # no dashboard header here
        self.assertContains(response, "@asha<", status_code=400)  # account panel still shows saved username

    def test_cannot_escalate_privileges(self):
        self.post(is_admin="on", is_active="", password_hash="x")
        self.asha.refresh_from_db()
        self.assertFalse(self.asha.is_admin)
        self.assertTrue(self.asha.is_active)
        self.assertTrue(check_password(PASSWORD, self.asha.password_hash))

    def test_guest_cannot_open_profile(self):
        self.client.post(reverse("core:logout"))
        self.assertEqual(self.client.get(reverse("core:profile")).status_code, 302)


class PasswordChangeTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.asha = make_user("asha", name="Asha Rao")
        self.login(self.asha)

    def change(self, current=PASSWORD, new=NEW_PASSWORD, confirm=None, client=None):
        return (client or self.client).post(reverse("core:password_change"), {
            "current_password": current,
            "new_password": new,
            "confirm_new_password": confirm if confirm is not None else new,
        })

    def test_wrong_current_password_rejected(self):
        response = self.change(current="Wrong-Pass-11")
        self.assertContains(response, "current password is incorrect", status_code=400)
        self.asha.refresh_from_db()
        self.assertTrue(check_password(PASSWORD, self.asha.password_hash))

    def test_mismatch_and_weak_and_same_password_rejected(self):
        self.assertContains(self.change(confirm="Other-Pass-99"), "Passwords do not match", status_code=400)
        self.assertContains(self.change(new="12345678"), "entirely numeric", status_code=400)
        self.assertContains(self.change(new="asharao1"), "too similar", status_code=400)
        self.assertContains(self.change(new=PASSWORD), "different from your current one", status_code=400)

    def test_success_rehashes_and_keeps_current_session_with_new_key(self):
        old_key = self.client.session.session_key
        response = self.change()
        self.assertRedirects(response, reverse("core:profile"))
        self.asha.refresh_from_db()
        self.assertTrue(check_password(NEW_PASSWORD, self.asha.password_hash))
        self.assertTrue(self.asha.password_hash.startswith("pbkdf2_sha256$"))
        self.assertNotEqual(self.client.session.session_key, old_key)
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 200)

    def test_other_sessions_are_signed_out(self):
        other_device = self.login(self.asha, Client())
        self.assertEqual(other_device.get(reverse("core:dashboard")).status_code, 200)
        self.change()
        response = other_device.get(reverse("core:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(SESSION_USER_KEY, other_device.session)

    def test_old_password_no_longer_works(self):
        self.change()
        self.client.post(reverse("core:logout"))
        bad = self.client.post(reverse("core:login"), {"identifier": "asha", "password": PASSWORD})
        self.assertEqual(bad.status_code, 200)
        good = self.client.post(reverse("core:login"), {"identifier": "asha", "password": NEW_PASSWORD})
        self.assertEqual(good.status_code, 302)

    def test_get_not_allowed_and_csrf_required(self):
        self.assertEqual(self.client.get(reverse("core:password_change")).status_code, 405)
        client = self.csrf_client(self.asha)
        self.assertEqual(self.change(client=client).status_code, 403)

    def test_session_without_auth_hash_is_rejected(self):
        session = self.client.session
        del session[SESSION_HASH_KEY]
        session.save()
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 302)

    def test_password_fields_are_sensitive(self):
        response = self.change(current="Wrong-Pass-11")
        self.assertEqual(response.wsgi_request.sensitive_post_parameters,
                         ("current_password", "new_password", "confirm_new_password"))
