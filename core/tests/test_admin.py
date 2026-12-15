from datetime import timedelta
from io import StringIO

from django.core.management import CommandError, call_command
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from core.models import Item, SharingRequest, User
from core.services import admin_service, sharing_service

from .helpers import RcTestCase, make_category, make_item, make_request, make_user

Status = SharingRequest.Status

ADMIN_GET_URLS = [
    ("core:admin_dashboard", []),
    ("core:admin_users", []),
    ("core:admin_items", []),
    ("core:admin_requests", []),
    ("core:admin_reports", []),
    ("core:admin_categories", []),
]


class AdminAccessTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.student = make_user("stu")
        self.item = make_item(self.student)
        self.req = make_request(self.item, make_user("other"))

    def all_urls(self):
        urls = [reverse(name, args=args) for name, args in ADMIN_GET_URLS]
        urls += [reverse("core:admin_user_detail", args=[self.student.pk]),
                 reverse("core:admin_request_detail", args=[self.req.pk])]
        return urls

    def test_guest_redirected_to_login(self):
        for url in self.all_urls():
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertTrue(response.url.startswith(reverse("core:login")), url)

    def test_student_forbidden_everywhere(self):
        self.login(self.student)
        for url in self.all_urls():
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post(reverse("core:admin_user_toggle", args=[self.student.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("core:admin_item_archive", args=[self.item.pk])).status_code, 403)
        self.item.refresh_from_db()
        self.assertFalse(self.item.is_archived)

    def test_admin_can_open_every_page(self):
        self.login(make_user("boss", is_admin=True))
        for url in self.all_urls():
            self.assertEqual(self.client.get(url).status_code, 200, url)


class AdminDashboardTests(RcTestCase):
    def test_stats_match_database(self):
        admin = make_user("boss", is_admin=True)
        asha, ravi = make_user("asha"), make_user("ravi")
        make_user("gone", is_active=False)
        donate = make_item(asha, title="Book")
        make_item(asha, title="Pen")
        lend = make_item(ravi, title="Calc", sharing_type="lend")
        target = make_item(asha, title="Bag", sharing_type="exchange")
        offered = make_item(ravi, title="Box", sharing_type="exchange")

        d = make_request(donate, ravi)
        sharing_service.accept_request(owner=asha, request_id=d.pk)
        sharing_service.confirm_handover(owner=asha, request_id=d.pk)
        e = SharingRequest.objects.create(item=target, requester=ravi, sharing_type="exchange", offered_item=offered)
        sharing_service.accept_request(owner=asha, request_id=e.pk)
        sharing_service.confirm_handover(owner=asha, request_id=e.pk)
        loan = make_request(lend, asha, return_date=timezone.localdate() + timedelta(days=3))
        sharing_service.accept_request(owner=ravi, request_id=loan.pk)
        sharing_service.confirm_handover(owner=ravi, request_id=loan.pk)
        make_request(make_item(ravi, title="Ruler"), asha)  # pending

        self.login(admin)
        stats = self.client.get(reverse("core:admin_dashboard")).context["stats"]
        self.assertEqual(stats["total_students"], 3)
        self.assertEqual(stats["active_students"], 2)
        self.assertEqual(stats["total_items"], 6)
        self.assertEqual(stats["available_items"], 2)   # Pen, Ruler
        self.assertEqual(stats["donations_completed"], 1)
        self.assertEqual(stats["exchanges_completed"], 1)
        self.assertEqual(stats["active_loans"], 1)
        self.assertEqual(stats["pending_requests"], 1)
        self.assertEqual(stats["completed_transactions"], 2)


class UserManagementTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_user("boss", name="Boss Admin", is_admin=True)
        self.asha = make_user("asha", name="Asha Rao")
        self.ravi = make_user("ravi", name="Ravi Kumar", is_active=False)
        self.login(self.admin)

    def test_search_and_filters(self):
        url = reverse("core:admin_users")
        self.assertContains(self.client.get(url, {"q": "asha"}), "Asha Rao")
        self.assertNotContains(self.client.get(url, {"q": "asha"}), "Ravi Kumar")
        inactive = self.client.get(url, {"status": "inactive"})
        self.assertContains(inactive, "Ravi Kumar")
        self.assertNotContains(inactive, "Asha Rao")
        admins = self.client.get(url, {"role": "admin"})
        self.assertContains(admins, "Boss Admin")
        self.assertNotContains(admins, "Asha Rao")

    def test_password_hash_never_rendered(self):
        for url in (reverse("core:admin_users"), reverse("core:admin_user_detail", args=[self.asha.pk])):
            response = self.client.get(url)
            self.assertNotContains(response, self.asha.password_hash)
            self.assertNotContains(response, "pbkdf2")

    def test_deactivate_signs_user_out_and_closes_pending_requests(self):
        asha_client = self.login(self.asha, Client())
        their_item = make_item(self.asha, title="Asha item")
        incoming = make_request(their_item, make_user("neha"))
        outgoing = make_request(make_item(make_user("omar"), title="Omar item"), self.asha)

        response = self.client.post(reverse("core:admin_user_toggle", args=[self.asha.pk]))
        self.assertRedirects(response, reverse("core:admin_user_detail", args=[self.asha.pk]))
        self.asha.refresh_from_db()
        incoming.refresh_from_db()
        outgoing.refresh_from_db()
        self.assertFalse(self.asha.is_active)
        self.assertEqual(incoming.status, Status.REJECTED)
        self.assertEqual(outgoing.status, Status.CANCELLED)
        self.assertEqual(asha_client.get(reverse("core:dashboard")).status_code, 302)
        # Their listing disappears from Explore
        self.assertNotContains(Client().get(reverse("core:explore")), "Asha item")

    def test_activate(self):
        self.client.post(reverse("core:admin_user_toggle", args=[self.ravi.pk]))
        self.ravi.refresh_from_db()
        self.assertTrue(self.ravi.is_active)

    def test_cannot_deactivate_self(self):
        response = self.client.post(reverse("core:admin_user_toggle", args=[self.admin.pk]), follow=True)
        self.assertContains(response, "cannot deactivate your own account")
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_cannot_deactivate_last_active_admin(self):
        with self.assertRaises(admin_service.AdminActionError):
            admin_service.set_user_active(actor=make_user("other_admin_actor"), user_id=self.admin.pk, active=False)
        second = make_user("boss2", is_admin=True)
        admin_service.set_user_active(actor=self.admin, user_id=second.pk, active=False)
        second.refresh_from_db()
        self.assertFalse(second.is_active)

    def test_toggle_requires_post_and_csrf(self):
        self.assertEqual(self.client.get(reverse("core:admin_user_toggle", args=[self.asha.pk])).status_code, 405)
        client = self.csrf_client(self.admin)
        self.assertEqual(client.post(reverse("core:admin_user_toggle", args=[self.asha.pk])).status_code, 403)
        self.asha.refresh_from_db()
        self.assertTrue(self.asha.is_active)

    def test_no_privilege_change_via_toggle_payload(self):
        self.client.post(reverse("core:admin_user_toggle", args=[self.asha.pk]), {"is_admin": "on"})
        self.asha.refresh_from_db()
        self.assertFalse(self.asha.is_admin)


class PromoteAdminCommandTests(RcTestCase):
    def test_promotes_existing_user(self):
        asha = make_user("asha")
        out = StringIO()
        call_command("promote_admin", "ASHA", stdout=out)
        asha.refresh_from_db()
        self.assertTrue(asha.is_admin)
        self.assertIn("is now an administrator", out.getvalue())
        call_command("promote_admin", "asha", stdout=out)
        self.assertIn("already an administrator", out.getvalue())

    def test_unknown_user_is_error_and_nothing_created(self):
        before = User.objects.count()
        with self.assertRaises(CommandError):
            call_command("promote_admin", "nobody", stdout=StringIO())
        self.assertEqual(User.objects.count(), before)

    def test_inactive_user_not_promoted(self):
        make_user("gone", is_active=False)
        with self.assertRaises(CommandError):
            call_command("promote_admin", "gone", stdout=StringIO())


class AdminItemTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_user("boss", is_admin=True)
        self.asha = make_user("asha")
        self.login(self.admin)

    def test_list_filters(self):
        make_item(self.asha, title="Live book", category=make_category("Books"))
        make_item(self.asha, title="Removed pen", is_archived=True)
        make_item(self.asha, title="Lent calc", sharing_type="lend", status=Item.Status.LENT)
        url = reverse("core:admin_items")
        default = self.client.get(url)
        self.assertContains(default, "Live book")
        self.assertNotContains(default, "Removed pen")
        self.assertContains(self.client.get(url, {"archived": "yes"}), "Removed pen")
        lent = self.client.get(url, {"status": "lent"})
        self.assertContains(lent, "Lent calc")
        self.assertNotContains(lent, "Live book")
        self.assertContains(self.client.get(url, {"q": "asha"}), "Live book")

    def test_admin_remove_archives_and_closes_requests(self):
        item = make_item(self.asha, title="Bad listing")
        pending = make_request(item, make_user("ravi"))
        self.client.post(reverse("core:admin_item_archive", args=[item.pk]))
        item.refresh_from_db()
        pending.refresh_from_db()
        self.assertTrue(item.is_archived)
        self.assertEqual(pending.status, Status.REJECTED)
        self.assertTrue(Item.objects.filter(pk=item.pk).exists())

    def test_admin_cannot_remove_item_in_active_agreement(self):
        item = make_item(self.asha)
        req = make_request(item, make_user("ravi"))
        sharing_service.accept_request(owner=self.asha, request_id=req.pk)
        response = self.client.post(reverse("core:admin_item_archive", args=[item.pk]), follow=True)
        self.assertContains(response, "active sharing agreement")
        item.refresh_from_db()
        self.assertFalse(item.is_archived)


class AdminRequestMonitoringTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_user("boss", is_admin=True)
        self.asha, self.ravi = make_user("asha"), make_user("ravi")
        self.login(self.admin)

    def test_filter_by_status_type_and_overdue(self):
        donate = make_request(make_item(self.asha, title="Donate thing"), self.ravi)
        lend_item = make_item(self.asha, title="Lend thing", sharing_type="lend")
        loan = make_request(lend_item, self.ravi, return_date=timezone.localdate() + timedelta(days=3))
        sharing_service.accept_request(owner=self.asha, request_id=loan.pk)
        sharing_service.confirm_handover(owner=self.asha, request_id=loan.pk)
        SharingRequest.objects.filter(pk=loan.pk).update(return_date=timezone.localdate() - timedelta(days=1))

        url = reverse("core:admin_requests")
        pending = self.client.get(url, {"status": "pending"})
        self.assertContains(pending, "Donate thing")
        self.assertNotContains(pending, "Lend thing")
        self.assertContains(self.client.get(url, {"sharing_type": "lend"}), "Lend thing")
        overdue = self.client.get(url, {"overdue": "yes"})
        self.assertContains(overdue, "Lend thing")
        self.assertNotContains(overdue, "Donate thing")
        detail = self.client.get(reverse("core:admin_request_detail", args=[donate.pk]))
        self.assertContains(detail, "Read-only")
        self.assertNotContains(detail, reverse("core:request_accept", args=[donate.pk]))

    def test_admin_cannot_use_student_actions(self):
        req = make_request(make_item(self.asha), self.ravi)
        self.assertEqual(self.client.post(reverse("core:request_accept", args=[req.pk])).status_code, 403)
        req.refresh_from_db()
        self.assertEqual(req.status, Status.PENDING)


class ReportsTests(RcTestCase):
    def test_reports_aggregate_real_data(self):
        admin = make_user("boss", is_admin=True)
        asha, ravi = make_user("asha"), make_user("ravi")
        make_item(asha, title="B1", category=make_category("Books"))
        make_item(asha, title="B2", category=make_category("Books"))
        make_item(asha, title="Archived", category=make_category("Books"), is_archived=True)
        lend_item = make_item(ravi, title="C1", category=make_category("Calculators"), sharing_type="lend")
        loan = make_request(lend_item, asha, return_date=timezone.localdate() + timedelta(days=2))
        sharing_service.accept_request(owner=ravi, request_id=loan.pk)
        sharing_service.confirm_handover(owner=ravi, request_id=loan.pk)

        self.login(admin)
        context = self.client.get(reverse("core:admin_reports")).context
        by_category = {row["label"]: row["count"] for row in context["by_category"]}
        self.assertEqual(by_category["Books"], 2)
        self.assertEqual(by_category["Calculators"], 1)
        by_type = {row["label"]: row["count"] for row in context["by_type"]}
        self.assertEqual(by_type, {"Donate": 2, "Exchange": 0, "Lend": 1})
        by_status = {row["label"]: row["count"] for row in context["by_status"]}
        self.assertEqual(by_status["Accepted"], 1)
        self.assertEqual(context["active_loans"], 1)
        self.assertEqual(len(context["monthly"]), 6)
        self.assertEqual(context["monthly"][-1]["created"], 1)
        self.assertEqual(sum(row["created"] for row in context["monthly"]), 1)
