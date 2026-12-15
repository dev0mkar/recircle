from datetime import timedelta
from unittest import mock

from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone

from core.models import Item, SharingRequest
from core.services import sharing_service
from core.services.sharing_service import SharingError

from .helpers import RcTestCase, make_item, make_request, make_user

Status = SharingRequest.Status


def tomorrow(days=1):
    return timezone.localdate() + timedelta(days=days)


class RequestCreationTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user("owner")
        self.asha = make_user("asha")
        self.book = make_item(self.owner, title="Physics book")

    def post_request(self, item, **data):
        return self.client.post(reverse("core:request_create", args=[item.pk]), data)

    def test_guest_is_sent_to_login_and_back_to_item(self):
        response = self.post_request(self.book, message="hi")
        self.assertTrue(response.url.startswith(reverse("core:login")))
        self.assertFalse(SharingRequest.objects.exists())
        detail = self.client.get(reverse("core:item_detail", args=[self.book.pk]))
        self.assertContains(detail, "Log in to request")

    def test_donation_request_created_with_server_side_identity(self):
        self.login(self.asha)
        response = self.post_request(self.book, message="Can I have it?",
                                     requester=self.owner.pk, sharing_type="lend", status="accepted")
        req = SharingRequest.objects.get()
        self.assertRedirects(response, reverse("core:request_detail", args=[req.pk]))
        self.assertEqual(req.requester, self.asha)
        self.assertEqual(req.sharing_type, "donate")
        self.assertEqual(req.status, Status.PENDING)
        self.assertEqual(req.message, "Can I have it?")
        self.book.refresh_from_db()
        self.assertEqual(self.book.status, Item.Status.AVAILABLE)

    def test_detail_page_shows_correct_button_label(self):
        self.login(self.asha)
        self.assertContains(self.client.get(reverse("core:item_detail", args=[self.book.pk])), "Request donation")
        lend = make_item(self.owner, title="Calc", sharing_type="lend")
        self.assertContains(self.client.get(reverse("core:item_detail", args=[lend.pk])), "Request to borrow")

    def test_cannot_request_own_item(self):
        self.login(self.owner)
        self.post_request(self.book)
        self.assertFalse(SharingRequest.objects.exists())
        self.assertNotContains(self.client.get(reverse("core:item_detail", args=[self.book.pk])), "Request donation")

    def test_cannot_request_unavailable_or_archived_item(self):
        self.login(self.asha)
        for change in ({"status": Item.Status.RESERVED}, {"status": Item.Status.LENT},
                       {"status": Item.Status.GIVEN}, {"status": Item.Status.AVAILABLE, "is_archived": True}):
            Item.objects.filter(pk=self.book.pk).update(**change)
            self.post_request(self.book)
        self.assertFalse(SharingRequest.objects.exists())

    def test_duplicate_active_request_prevented(self):
        self.login(self.asha)
        self.post_request(self.book)
        response = self.post_request(self.book)
        self.assertEqual(SharingRequest.objects.count(), 1)
        self.assertRedirects(response, reverse("core:item_detail", args=[self.book.pk]))
        detail = self.client.get(reverse("core:item_detail", args=[self.book.pk]))
        self.assertContains(detail, "View your request")

    def test_can_request_again_after_rejection(self):
        make_request(self.book, self.asha, status=Status.REJECTED)
        self.login(self.asha)
        self.post_request(self.book)
        self.assertEqual(SharingRequest.objects.filter(status=Status.PENDING).count(), 1)

    def test_admin_cannot_request(self):
        admin = make_user("boss", is_admin=True)
        with self.assertRaises(SharingError):
            sharing_service.create_request(requester=admin, item_id=self.book.pk)

    def test_get_on_request_url_redirects_to_item(self):
        self.login(self.asha)
        self.assertRedirects(self.client.get(reverse("core:request_create", args=[self.book.pk])),
                             reverse("core:item_detail", args=[self.book.pk]))

    def test_csrf_required(self):
        client = self.csrf_client(self.asha)
        self.assertEqual(client.post(reverse("core:request_create", args=[self.book.pk])).status_code, 403)


class LendingRequestValidationTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user("owner")
        self.asha = make_user("asha")
        self.calc = make_item(self.owner, title="Casio", sharing_type=Item.SharingType.LEND)
        self.login(self.asha)

    def post(self, return_date):
        return self.client.post(reverse("core:request_create", args=[self.calc.pk]),
                                {"return_date": return_date})

    def test_return_date_required(self):
        response = self.post("")
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "This field is required", status_code=400)
        self.assertFalse(SharingRequest.objects.exists())

    def test_past_and_today_rejected(self):
        for value in (timezone.localdate() - timedelta(days=1), timezone.localdate()):
            response = self.post(value.isoformat())
            self.assertContains(response, "must be after today", status_code=400)
        self.assertFalse(SharingRequest.objects.exists())

    def test_too_far_rejected(self):
        response = self.post(tomorrow(sharing_service.MAX_LOAN_DAYS + 1).isoformat())
        self.assertContains(response, "at most 90 days", status_code=400)

    def test_valid_date_accepted(self):
        self.post(tomorrow(14).isoformat())
        req = SharingRequest.objects.get()
        self.assertEqual(req.return_date, tomorrow(14))
        self.assertEqual(req.sharing_type, "lend")

    def test_service_rejects_bad_date_even_without_form(self):
        with self.assertRaises(SharingError):
            sharing_service.create_request(requester=self.asha, item_id=self.calc.pk, return_date=None)


class ExchangeRequestValidationTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user("owner")
        self.asha = make_user("asha")
        self.target = make_item(self.owner, title="Owner bag", sharing_type="exchange")
        self.mine = make_item(self.asha, title="Asha bag", sharing_type="exchange")

    def test_offer_must_be_own_available_exchange_item(self):
        not_mine = make_item(self.owner, title="Owner other", sharing_type="exchange")
        donate_item = make_item(self.asha, title="Asha donate", sharing_type="donate")
        reserved = make_item(self.asha, title="Asha reserved", sharing_type="exchange",
                             status=Item.Status.RESERVED)
        with self.assertRaises(PermissionDenied):
            sharing_service.create_request(requester=self.asha, item_id=self.target.pk,
                                           offered_item_id=not_mine.pk)
        for bad in (donate_item, reserved):
            with self.assertRaises(SharingError):
                sharing_service.create_request(requester=self.asha, item_id=self.target.pk,
                                               offered_item_id=bad.pk)
        with self.assertRaises(SharingError):
            sharing_service.create_request(requester=self.asha, item_id=self.target.pk)
        self.assertFalse(SharingRequest.objects.exists())

    def test_form_only_lists_own_exchange_items(self):
        self.login(self.asha)
        response = self.client.get(reverse("core:item_detail", args=[self.target.pk]))
        self.assertContains(response, "Asha bag")
        self.assertContains(response, "Request exchange")
        response = self.client.post(reverse("core:request_create", args=[self.target.pk]),
                                    {"offered_item": self.target.pk})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(SharingRequest.objects.exists())

    def test_needs_exchange_listing_message(self):
        self.login(make_user("ravi"))
        response = self.client.get(reverse("core:item_detail", args=[self.target.pk]))
        self.assertContains(response, "List an item for exchange")

    def test_valid_exchange_request(self):
        self.login(self.asha)
        self.client.post(reverse("core:request_create", args=[self.target.pk]), {"offered_item": self.mine.pk})
        req = SharingRequest.objects.get()
        self.assertEqual(req.offered_item, self.mine)
        self.assertEqual(req.sharing_type, "exchange")


class RequestListAndAccessTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user("owner", name="Owner Person")
        self.asha = make_user("asha", name="Asha Rao")
        self.intruder = make_user("intruder")
        self.item = make_item(self.owner, title="Drawing kit")
        self.req = make_request(self.item, self.asha)

    def test_sent_and_received_lists(self):
        self.login(self.asha)
        self.assertContains(self.client.get(reverse("core:sent_requests")), "Drawing kit")
        self.assertNotContains(self.client.get(reverse("core:received_requests")), "Drawing kit")
        self.client.post(reverse("core:logout"))
        self.login(self.owner)
        received = self.client.get(reverse("core:received_requests"))
        self.assertContains(received, "Asha Rao")
        self.assertContains(received, reverse("core:request_accept", args=[self.req.pk]))

    def test_status_filter(self):
        make_request(make_item(self.owner, title="Old one"), self.asha, status=Status.REJECTED)
        self.login(self.asha)
        response = self.client.get(reverse("core:sent_requests"), {"status": "rejected"})
        self.assertContains(response, "Old one")
        self.assertNotContains(response, "Drawing kit")

    def test_detail_only_for_participants(self):
        self.login(self.intruder)
        self.assertEqual(self.client.get(reverse("core:request_detail", args=[self.req.pk])).status_code, 404)

    def test_email_shared_only_after_acceptance(self):
        self.login(self.asha)
        url = reverse("core:request_detail", args=[self.req.pk])
        self.assertNotContains(self.client.get(url), self.owner.email)
        sharing_service.accept_request(owner=self.owner, request_id=self.req.pk)
        self.assertContains(self.client.get(url), self.owner.email)

    def test_intruder_cannot_change_status(self):
        self.login(self.intruder)
        for name in ("request_accept", "request_reject", "request_cancel", "request_handover", "request_return"):
            response = self.client.post(reverse(f"core:{name}", args=[self.req.pk]))
            self.assertEqual(response.status_code, 403, name)
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, Status.PENDING)

    def test_requester_cannot_accept_or_reject_own_request(self):
        self.login(self.asha)
        self.assertEqual(self.client.post(reverse("core:request_accept", args=[self.req.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("core:request_reject", args=[self.req.pk])).status_code, 403)
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, Status.PENDING)

    def test_owner_cannot_cancel_pending_request(self):
        self.login(self.owner)
        self.client.post(reverse("core:request_cancel", args=[self.req.pk]))
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, Status.PENDING)

    def test_requester_can_cancel_pending(self):
        self.login(self.asha)
        self.client.post(reverse("core:request_cancel", args=[self.req.pk]))
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, Status.CANCELLED)

    def test_owner_can_reject(self):
        self.login(self.owner)
        self.client.post(reverse("core:request_reject", args=[self.req.pk]))
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, Status.REJECTED)

    def test_actions_require_post(self):
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse("core:request_accept", args=[self.req.pk])).status_code, 405)

    def test_missing_request_is_404(self):
        self.login(self.owner)
        self.assertEqual(self.client.post(reverse("core:request_accept", args=[99999])).status_code, 404)

    def test_next_redirect_back_to_list_and_unsafe_next_ignored(self):
        self.login(self.owner)
        response = self.client.post(reverse("core:request_reject", args=[self.req.pk]),
                                    {"next": "https://evil.example/"})
        self.assertRedirects(response, reverse("core:request_detail", args=[self.req.pk]))
        other = make_request(make_item(self.owner, title="Another"), self.asha)
        response = self.client.post(reverse("core:request_reject", args=[other.pk]),
                                    {"next": reverse("core:received_requests")})
        self.assertRedirects(response, reverse("core:received_requests"))


class InvalidTransitionTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user("owner")
        self.asha = make_user("asha")
        self.item = make_item(self.owner)
        self.req = make_request(self.item, self.asha)

    def test_closed_requests_cannot_change(self):
        for closed in (Status.REJECTED, Status.CANCELLED, Status.COMPLETED):
            SharingRequest.objects.filter(pk=self.req.pk).update(status=closed)
            with self.assertRaises(SharingError):
                sharing_service.accept_request(owner=self.owner, request_id=self.req.pk)
            with self.assertRaises(SharingError):
                sharing_service.reject_request(owner=self.owner, request_id=self.req.pk)
            with self.assertRaises(SharingError):
                sharing_service.cancel_request(user=self.asha, request_id=self.req.pk)
            with self.assertRaises(SharingError):
                sharing_service.confirm_handover(owner=self.owner, request_id=self.req.pk)

    def test_handover_requires_acceptance(self):
        with self.assertRaises(SharingError):
            sharing_service.confirm_handover(owner=self.owner, request_id=self.req.pk)

    def test_return_only_for_active_loans(self):
        with self.assertRaises(SharingError):
            sharing_service.confirm_return(owner=self.owner, request_id=self.req.pk)

    def test_cannot_accept_twice(self):
        sharing_service.accept_request(owner=self.owner, request_id=self.req.pk)
        with self.assertRaises(SharingError):
            sharing_service.accept_request(owner=self.owner, request_id=self.req.pk)

    def test_cannot_accept_for_inactive_requester(self):
        self.asha.is_active = False
        self.asha.save()
        with self.assertRaises(SharingError):
            sharing_service.accept_request(owner=self.owner, request_id=self.req.pk)

    def test_error_message_shown_on_invalid_action(self):
        SharingRequest.objects.filter(pk=self.req.pk).update(status=Status.REJECTED)
        self.login(self.owner)
        response = self.client.post(reverse("core:request_accept", args=[self.req.pk]), follow=True)
        self.assertContains(response, "Only pending requests can be accepted.")


class ConflictResolutionTests(RcTestCase):
    """Accept karne par same item ki baaki requests ka kya hota hai."""

    def setUp(self):
        super().setUp()
        self.owner = make_user("owner")
        self.asha = make_user("asha")
        self.ravi = make_user("ravi")

    def test_accepting_one_rejects_other_pending_requests_for_same_item(self):
        item = make_item(self.owner)
        first = make_request(item, self.asha)
        second = make_request(item, self.ravi)
        sharing_service.accept_request(owner=self.owner, request_id=first.pk)
        second.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(second.status, Status.REJECTED)
        self.assertEqual(item.status, Item.Status.RESERVED)
        with self.assertRaises(SharingError):
            sharing_service.accept_request(owner=self.owner, request_id=second.pk)

    def test_accepting_exchange_closes_requests_involving_either_item(self):
        target = make_item(self.owner, title="Target", sharing_type="exchange")
        offered = make_item(self.asha, title="Offered", sharing_type="exchange")
        exchange = SharingRequest.objects.create(item=target, requester=self.asha, sharing_type="exchange",
                                                 offered_item=offered)
        ravi_wants_offered = SharingRequest.objects.create(
            item=offered, requester=self.ravi, sharing_type="exchange",
            offered_item=make_item(self.ravi, title="Ravi thing", sharing_type="exchange"))
        other_target = make_item(make_user("neha"), title="Neha thing", sharing_type="exchange")
        asha_offers_elsewhere = SharingRequest.objects.create(
            item=other_target, requester=self.asha, sharing_type="exchange", offered_item=offered)

        sharing_service.accept_request(owner=self.owner, request_id=exchange.pk)

        ravi_wants_offered.refresh_from_db()
        asha_offers_elsewhere.refresh_from_db()
        self.assertEqual(ravi_wants_offered.status, Status.REJECTED)
        self.assertEqual(asha_offers_elsewhere.status, Status.CANCELLED)

    def test_offered_item_taken_elsewhere_blocks_acceptance(self):
        target = make_item(self.owner, title="Target", sharing_type="exchange")
        offered = make_item(self.asha, title="Offered", sharing_type="exchange")
        exchange = SharingRequest.objects.create(item=target, requester=self.asha, sharing_type="exchange",
                                                 offered_item=offered)
        Item.objects.filter(pk=offered.pk).update(status=Item.Status.RESERVED)
        with self.assertRaises(SharingError):
            sharing_service.accept_request(owner=self.owner, request_id=exchange.pk)
        target.refresh_from_db()
        self.assertEqual(target.status, Item.Status.AVAILABLE)

    def test_failure_rolls_back_everything(self):
        item = make_item(self.owner)
        first = make_request(item, self.asha)
        second = make_request(item, self.ravi)
        with mock.patch("core.services.sharing_service.close_pending_requests",
                        side_effect=RuntimeError("database went away")):
            with self.assertRaises(RuntimeError):
                sharing_service.accept_request(owner=self.owner, request_id=first.pk)
        first.refresh_from_db()
        second.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(first.status, Status.PENDING)
        self.assertIsNone(first.accepted_at)
        self.assertEqual(second.status, Status.PENDING)
        self.assertEqual(item.status, Item.Status.AVAILABLE)
